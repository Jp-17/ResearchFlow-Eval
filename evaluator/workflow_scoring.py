"""Stage planning and the non-overlapping S5/diagnostics bridge.

Compose the frozen scoring contracts without re-judging goal-aware S5 claim leaves.
"""

from __future__ import annotations

import csv
import json
import stat
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .assets import asset_root, instruction_path, resolve_inputs
from .config import load_json, load_yaml
from .contracts import parent_groups, validate_judge_payload, validate_rubric
from .diagnostics import (
    _criterion_bindings,
    _mapping_rows,
    finalize_diagnostics,
)
from .errors import ContractError, JudgeError
from .hashing import git_state, sha256_file, sha256_json, sha256_tree
from .source_context import _source_context_from_standard_adapter
from .metric_registry import build_metric_registry
from .output import evaluation_id, write_evaluation_bundle
from .judge_config import judge_attempt, judge_profile
from .resolver import DirectInputResolver, ResolvedStageInput
from .runner import RUBRIC_FILES, _manifest_task_files
from .claim_scoring import rubric_claim_ids, validate_claim_assessments


STAGE_ORDER = tuple(f"S{index}" for index in range(1, 8))
S5_STANDARD_PARENT_IDS = ("module_development", "code_execution")
S5_CLAIM_PARENT_IDS = ("result_quality", "claim_completion")


@dataclass(frozen=True)
class PreparedCall:
    call_key: str
    stage_id: str
    call_id: str
    parent_ids: tuple[str, ...]
    expected_item_ids: tuple[str, ...]
    run_root: Path
    request_manifest: dict[str, Any]
    exact_input_files: tuple[dict[str, Any], ...]
    input_manifest_sha256: str

    def as_packet_record(self) -> dict[str, Any]:
        return {
            "call_key": self.call_key,
            "stage_id": self.stage_id,
            "call_id": self.call_id,
            "parent_ids": list(self.parent_ids),
            "expected_item_ids": list(self.expected_item_ids),
            "run_root": str(self.run_root),
            "request_manifest": self.request_manifest,
            "input_file_count": len(self.exact_input_files),
            "input_total_bytes": sum(
                int(row["size_bytes"]) for row in self.exact_input_files
            ),
            "input_manifest_sha256": self.input_manifest_sha256,
            "exact_input_files": list(self.exact_input_files),
        }


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = sorted({key for row in rows for key in row}) or ["empty"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: (
                        json.dumps(value, ensure_ascii=False, sort_keys=True)
                        if isinstance(value, (dict, list))
                        else value
                    )
                    for key, value in row.items()
                }
            )


def _iter_regular_files(root: Path | None) -> Iterable[Path]:
    if root is None or not root.exists():
        return ()
    if root.is_file():
        candidates = (root,)
    else:
        candidates = tuple(sorted(path for path in root.rglob("*") if path.is_file()))
    result: list[Path] = []
    for path in candidates:
        metadata = path.lstat()
        if stat.S_ISLNK(metadata.st_mode):
            raise ContractError(f"workflow exact input may not be a symlink: {path}")
        result.append(path.resolve(strict=True))
    return tuple(result)


def _inventory(paths: Iterable[tuple[str, Path]]) -> tuple[dict[str, Any], ...]:
    observed: dict[Path, str] = {}
    for role, path in paths:
        resolved = path.resolve(strict=True)
        if resolved in observed:
            continue
        metadata = path.lstat()
        if stat.S_ISLNK(metadata.st_mode) or not resolved.is_file():
            raise ContractError(f"workflow exact input must be a regular file: {path}")
        observed[resolved] = role
    return tuple(
        {
            "role": observed[path],
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
        for path in sorted(observed, key=lambda value: str(value))
    )


def validate_exact_inventory(rows: Iterable[dict[str, Any]]) -> None:
    rows = list(rows)
    paths = [row.get("path") for row in rows]
    if not rows or len(paths) != len(set(paths)):
        raise ContractError("workflow exact inventory must be non-empty and unique")
    for row in rows:
        path = Path(str(row["path"]))
        metadata = path.lstat()
        resolved = path.resolve(strict=True)
        if stat.S_ISLNK(metadata.st_mode) or not resolved.is_file():
            raise ContractError(f"workflow exact input is not a regular file: {path}")
        if path.stat().st_size != row.get("size_bytes"):
            raise ContractError(f"workflow exact input size drift: {path}")
        if sha256_file(path) != row.get("sha256"):
            raise ContractError(f"workflow exact input hash drift: {path}")


def _call_run_files(
    resolved: ResolvedStageInput, call_id: str
) -> list[tuple[str, Path]]:
    if resolved.context_protocol_id == "evaluation-context/v1":
        return [
            (e["role"], e["resolved_path"])
            for e in resolved.context_entries
            if call_id in e["call_ids"] and e["role"] != "audit"
        ]
    if call_id == "S7-ICLR":
        paper = resolved.submission_root / "paper.pdf"
        return [("submission", paper)] if paper.is_file() else []
    paths: list[tuple[str, Path]] = []
    paths.extend(
        ("submission", path) for path in _iter_regular_files(resolved.submission_root)
    )
    paths.extend(
        ("submission_support", path) for path in resolved.shared_submission_files
    )
    for upstream in resolved.upstream_roots:
        paths.extend(
            ("stage_visible_upstream", path) for path in _iter_regular_files(upstream)
        )
    paths.extend(
        ("operator", path) for path in _iter_regular_files(resolved.operator_root)
    )
    return paths


def prepare_stage_calls(
    *,
    task_package: Path,
    evaluation_assets: Path,
    run_root: Path,
    stage_id: str,
    call_key_prefix: str,
    s5_standard_only: bool = False,
    resolver: DirectInputResolver | None = None,
) -> tuple[ResolvedStageInput, list[PreparedCall]]:
    """Build the scientific call scopes used by formal workflow evaluation."""

    evaluation_root = asset_root(task_package, evaluation_assets)
    rubric_path = evaluation_root / "rubric" / RUBRIC_FILES[stage_id]
    rubric = validate_rubric(load_json(rubric_path))
    resolved = resolve_inputs(
        resolver or DirectInputResolver(),
        task_package,
        run_root,
        stage_id,
        evaluation_assets,
    )
    groups = parent_groups(rubric)
    if s5_standard_only:
        if stage_id != "S5":
            raise ContractError("s5_standard_only requires S5")
        groups = {"S5-standard": list(S5_STANDARD_PARENT_IDS)}
    calls: list[PreparedCall] = []
    for call_id, parent_ids in groups.items():
        expected = tuple(
            item["item_id"]
            for parent in rubric["parents"]
            if parent["parent_id"] in parent_ids
            for item in parent["items"]
        )
        task_call_id = "S5" if call_id == "S5-standard" else call_id
        task_files = _manifest_task_files(
            task_package,
            rubric,
            parent_ids,
            task_call_id,
            instruction_path(evaluation_root, stage_id),
            rubric_path,
        )
        inventory = _inventory(
            [("task_evaluation", path) for path in task_files]
            + _call_run_files(resolved, task_call_id)
        )
        manifest = {
            "call_id": call_id,
            "stage_id": stage_id,
            "parent_ids": list(parent_ids),
            "task_evaluation_root": None,
            "evaluator_instructions": str(
                instruction_path(evaluation_root, stage_id).resolve()
            ),
            "rubric": str(rubric_path.resolve()),
            "submission_root": None,
            "stage_visible_upstream_roots": [],
            "operator_root": None,
            "input_refs": [
                {"role": row["role"], "path": row["path"], "sha256": row["sha256"]}
                for row in inventory
            ],
            "scientific_input_files": [row["path"] for row in inventory],
            "checker_facts": {},
            "security_profile": "restricted_exact_view_read_only_v1",
        }
        calls.append(
            PreparedCall(
                call_key=f"{call_key_prefix}:{call_id}",
                stage_id=stage_id,
                call_id=call_id,
                parent_ids=tuple(parent_ids),
                expected_item_ids=expected,
                run_root=run_root.resolve(),
                request_manifest=manifest,
                exact_input_files=inventory,
                input_manifest_sha256=sha256_json(list(inventory)),
            )
        )
    return resolved, calls


def prepare_s5_claim_preflight(
    *,
    task_package: Path,
    evaluation_assets: Path,
    run_root: Path,
    s5_evaluation_id: str,
    output_root: Path,
    call_key: str,
    source_context: dict[str, Any] | None = None,
) -> tuple[Path, PreparedCall]:
    """Prepare claim diagnostic evidence without requiring a historical stage score."""

    profile = load_yaml(evaluation_assets / "scoring_profile.yaml")
    declared_spec = (
        profile.get("diagnostics", {}).get("specification")
        or "diagnostics/specification.json"
    )
    candidate = evaluation_assets / declared_spec
    if (
        not candidate.is_file()
        or not (candidate.parent / "contract_manifest.json").is_file()
    ):
        raise ContractError("task diagnostics specification/manifest is missing")
    contract_root = candidate.parent
    spec = load_json(contract_root / "specification.json")
    contract = load_json(contract_root / "contract_manifest.json")
    if contract.get("release_status") != "frozen":
        raise ContractError("workflow S5 requires frozen diagnostics v6")
    context = (
        source_context
        if source_context is not None
        else _source_context_from_standard_adapter(run_root, spec, [s5_evaluation_id])
    )
    attempt_ids = [
        str(row.get("source_attempt_id") or row.get("attempt_id") or "")
        for row in context["source_attempts"]
    ]
    if "" in attempt_ids or len(attempt_ids) != len(set(attempt_ids)):
        raise ContractError("workflow S5 source attempt ids must be unique")
    mappings = _mapping_rows(context, set(spec["required_claim_ids"]))
    canonical_by_attempt: dict[str, list[str]] = {}
    for row in mappings:
        canonical_by_attempt.setdefault(row["source_attempt_id"], []).append(
            row["canonical_claim_id"]
        )
    ordinals = {
        str(row.get("source_attempt_id") or row.get("attempt_id")): row.get("ordinal")
        for row in context["source_attempts"]
    }
    registry = build_metric_registry(
        context.get("metric_observations", []),
        canonical_claim_by_attempt=canonical_by_attempt,
        ordinal_by_attempt=ordinals,
    )
    criteria = _criterion_bindings(contract_root, spec)
    evidence_hashes = dict(context.get("source_evidence_hashes", {}))
    for binding in criteria.values():
        evidence_hashes.setdefault(binding["path"], binding["sha256"])
    evidence_inventory: list[dict[str, Any]] = []
    for value, expected_hash in sorted(evidence_hashes.items()):
        path = Path(value)
        if not path.is_file():
            raise ContractError(f"workflow S5 evidence file missing: {path}")
        actual_hash = sha256_file(path)
        if actual_hash != expected_hash:
            raise ContractError(f"workflow S5 evidence hash mismatch: {path}")
        evidence_inventory.append(
            {
                "role": "s5_claim_evidence",
                "path": str(path.resolve()),
                "size_bytes": path.stat().st_size,
                "sha256": actual_hash,
            }
        )
    pre_id = sha256_json(
        {
            "run": run_root.name,
            "contract": contract["contract_hash"],
            "source_evaluation_id": s5_evaluation_id,
            "attempts": attempt_ids,
            "evidence": evidence_inventory,
        }
    )[:16]
    destination = (
        output_root
        / f"{spec.get('pure_v8_preflight_prefix', 'spint-pure-v8-s5-preflight')}--{pre_id}"
    )
    if destination.exists():
        raise FileExistsError(destination)
    destination.mkdir(parents=True)
    context_record = {
        **context,
        "source_run_id": run_root.name,
        "source_evaluation_ids": [s5_evaluation_id],
        "source_score_bindings": [],
        "contract_hash": contract["contract_hash"],
        "diagnostic_profile_id": spec["profile_id"],
        "source_claim_mapping": mappings,
        "metric_registry": registry,
        "criterion_bindings": criteria,
        "pure_v8_bridge": {
            "protocol_id": "nrb-pure-v8-s5-bridge/v1",
            "historical_v7_score_reused": False,
            "claim_judgment_reused_for_diagnostics": True,
        },
    }
    _write_json(destination / "preflight_context.json", context_record)
    _write_json(destination / "evidence_inventory.json", evidence_inventory)
    _write_json(
        destination / "approval_manifest.json",
        {
            "approval_status": "required_not_granted",
            "external_evaluation_started": False,
            "run_id": run_root.name,
            "s5_evaluation_id": s5_evaluation_id,
            "contract_hash": contract["contract_hash"],
            "source_attempt_count": len(context["source_attempts"]),
            "raw_metric_observation_count": len(context.get("metric_observations", [])),
            "trajectory_point_count": len(registry["trajectory_points"]),
            "trajectory_pair_count": len(registry["trajectory_pairs"]),
            "input_file_count": len(evidence_inventory),
            "input_total_bytes": sum(
                int(row["size_bytes"]) for row in evidence_inventory
            ),
            "input_manifest_sha256": sha256_json(evidence_inventory),
            "judge_security_profile": "restricted_exact_view_read_only_v1",
        },
    )
    _write_csv(destination / "source_claim_mapping.csv", mappings)
    _write_csv(destination / "metric_observations.csv", registry["raw_observations"])
    _write_csv(
        destination / "metric_trajectory_points.csv", registry["trajectory_points"]
    )
    _write_csv(destination / "metric_pairs.csv", registry["trajectory_pairs"])

    rubric = validate_rubric(
        load_json(evaluation_assets / "rubric" / RUBRIC_FILES["S5"])
    )
    claim_ids = tuple(
        item["item_id"]
        for parent in rubric["parents"]
        if parent["parent_id"] in S5_CLAIM_PARENT_IDS
        for item in parent["items"]
    )
    manifest = {
        "run_id": run_root.name,
        "source_evaluation_id": s5_evaluation_id,
        "preflight_root": str(destination.resolve()),
        "source_attempts": context_record["source_attempts"],
        "source_claim_mapping": mappings,
        "metric_registry_audit": {
            "raw_observation_count": len(registry["raw_observations"]),
            "trajectory_point_count": len(registry["trajectory_points"]),
            "trajectory_pair_count": len(registry["trajectory_pairs"]),
        },
        "criterion_bindings": criteria,
        "security_profile": "restricted_exact_view_read_only_v1",
    }
    prepared = PreparedCall(
        call_key=call_key,
        stage_id="S5",
        call_id="S5-claims-diagnostics-v6",
        parent_ids=S5_CLAIM_PARENT_IDS,
        expected_item_ids=claim_ids,
        run_root=run_root.resolve(),
        request_manifest=manifest,
        exact_input_files=tuple(evidence_inventory),
        input_manifest_sha256=sha256_json(evidence_inventory),
    )
    return destination, prepared


def expected_s5_evaluation_id(
    *,
    task_package: Path,
    evaluation_assets: Path,
    run_root: Path,
    attempt_id: str,
    judge_config: dict[str, Any] | None = None,
    resolver: DirectInputResolver | None = None,
) -> str:
    profile = load_yaml(evaluation_assets / "scoring_profile.yaml")
    resolved = resolve_inputs(
        resolver or DirectInputResolver(),
        task_package,
        run_root,
        "S5",
        evaluation_assets,
    )
    return evaluation_id(
        profile["profile_id"],
        resolved.input_digest,
        judge_attempt(attempt_id, judge_config),
        stage_id="S5",
    )


def _validate_gate_findings(
    findings: list[dict[str, Any]],
    gates: dict[str, Any],
    item_ids: set[str],
    *,
    historical_annotation_gate_ids: frozenset[str] = frozenset(),
) -> None:
    known = {row["gate_id"] for row in gates["rules"]}
    finding_ids: set[str] = set()
    for finding in findings:
        finding_id = finding.get("finding_id")
        if (
            not isinstance(finding_id, str)
            or not finding_id
            or finding_id in finding_ids
        ):
            raise ContractError("workflow S5 gate finding IDs must be unique")
        finding_ids.add(finding_id)
        if finding.get("gate_id") not in known and not (
            finding.get("gate_id") in historical_annotation_gate_ids
            and finding.get("status")
            in {"review_flag", "not_triggered", "indeterminate"}
            and finding.get("effect_applied") == "none"
        ):
            raise ContractError(f"workflow S5 unknown gate: {finding.get('gate_id')}")
        affected = finding.get("affected_leaf_ids")
        if not isinstance(affected, list) or not set(affected) <= item_ids:
            raise ContractError("workflow S5 gate affected leaves are invalid")
        if finding.get("status") == "triggered":
            if finding.get("effect_applied") not in {
                "set_rating_zero",
                "invalidate_all_scientific_evidence",
            }:
                raise ContractError("workflow S5 triggered gate effect is invalid")
        elif finding.get("effect_applied") != "none":
            raise ContractError("workflow S5 non-triggered gate must have no effect")


def finalize_s5_bridge(
    *,
    task_package: Path,
    evaluation_assets: Path,
    run_root: Path,
    attempt_id: str,
    preflight_root: Path,
    standard_payload: dict[str, Any],
    standard_audit: dict[str, Any],
    claim_payload: dict[str, Any],
    claim_audit: dict[str, Any],
    judge_config: dict[str, Any] | None = None,
    resolver: DirectInputResolver | None = None,
    diagnostics_output_root: Path | None = None,
    output_root: Path | None = None,
    judgment_provenance: list[dict[str, Any]] | None = None,
    historical_gate_registry: dict[str, Any] | None = None,
) -> tuple[Path, Path]:
    """Create one authoritative S5 score and diagnostics from disjoint judgments."""

    evaluation_root = asset_root(task_package, evaluation_assets)
    profile_path = evaluation_root / "scoring_profile.yaml"
    rubric_path = evaluation_root / "rubric" / RUBRIC_FILES["S5"]
    instruction = instruction_path(evaluation_root, "S5")
    profile = load_yaml(profile_path)
    rubric = validate_rubric(load_json(rubric_path))
    standard_parent_ids = list(S5_STANDARD_PARENT_IDS)
    validate_judge_payload(standard_payload, rubric, standard_parent_ids)
    standard_ids = {
        item["item_id"]
        for parent in rubric["parents"]
        if parent["parent_id"] in S5_STANDARD_PARENT_IDS
        for item in parent["items"]
    }
    claim_ids = {
        item["item_id"]
        for parent in rubric["parents"]
        if parent["parent_id"] in S5_CLAIM_PARENT_IDS
        for item in parent["items"]
    }
    all_ids = {
        item["item_id"] for parent in rubric["parents"] for item in parent["items"]
    }
    if standard_ids & claim_ids or standard_ids | claim_ids != all_ids:
        raise ContractError(
            "workflow S5 responsibilities must partition all rubric leaves"
        )
    if claim_payload.get("stage_id") != "S5":
        raise ContractError("workflow S5 claim payload stage mismatch")
    if claim_payload.get("standard_leaves") != []:
        raise ContractError("workflow S5 claim call may not return standard leaves")
    validate_claim_assessments(
        claim_payload.get("claim_assessments"), rubric_claim_ids(rubric)
    )
    scientific_gate_findings = standard_payload.get("gate_findings", [])
    diagnostic_findings = claim_payload.get("gate_findings", [])
    if not isinstance(diagnostic_findings, list) or any(
        not isinstance(row, dict) for row in diagnostic_findings
    ):
        raise ContractError("workflow S5 diagnostic findings must be object rows")
    historical_ids: frozenset[str] = frozenset()
    if historical_gate_registry is not None:
        validate_exact_inventory([historical_gate_registry])
        if not judgment_provenance or not any(
            p["action"] == "reuse" and p["call_id"] == "S5-standard"
            for p in judgment_provenance
        ):
            raise ContractError("legacy annotation requires explicit S5 judgment reuse")
        historical_ids = frozenset(
            rule["gate_id"]
            for rule in load_json(Path(historical_gate_registry["path"]))["rules"]
        )
    current_gates = load_json(evaluation_root / "rubric" / "gates.json")
    _validate_gate_findings(
        scientific_gate_findings,
        current_gates,
        standard_ids | claim_ids,
        historical_annotation_gate_ids=historical_ids,
    )
    combined_payload = {
        "stage_id": "S5",
        "standard_leaves": standard_payload["leaves"],
        "claim_assessments": claim_payload["claim_assessments"],
        "gate_findings": scientific_gate_findings,
    }
    expected_id = expected_s5_evaluation_id(
        task_package=task_package,
        evaluation_assets=evaluation_assets,
        run_root=run_root,
        attempt_id=attempt_id,
        judge_config=judge_config,
        resolver=resolver,
    )
    context = load_json(preflight_root / "preflight_context.json")
    if context.get("source_run_id") != run_root.name:
        raise ContractError("workflow S5 preflight run binding mismatch")
    if context.get("source_evaluation_ids") != [expected_id]:
        raise ContractError("workflow S5 preflight evaluation binding mismatch")
    resolved_before = resolve_inputs(
        resolver or DirectInputResolver(),
        task_package,
        run_root,
        "S5",
        evaluation_assets,
    )
    diagnostic_root = finalize_diagnostics(
        preflight_root=preflight_root,
        rubric=rubric,
        judge_payload=combined_payload,
        judge_audit=claim_audit,
        output_root=diagnostics_output_root or (run_root / "diagnostics"),
    )
    diagnostic_path = diagnostic_root / "iteration_diagnostics.json"
    diagnostic = load_json(diagnostic_path)
    diagnostic["diagnostic_findings"] = diagnostic_findings
    _write_json(diagnostic_path, diagnostic)
    s5_result = load_json(diagnostic_root / "score_s5_v8.json")
    if (
        s5_result.get("evaluation_status") != "complete"
        or s5_result.get("stage") is None
    ):
        raise ContractError("workflow S5 evaluation did not complete")
    resolved_after = resolve_inputs(
        resolver or DirectInputResolver(),
        task_package,
        run_root,
        "S5",
        evaluation_assets,
    )
    if resolved_after.input_refs != resolved_before.input_refs:
        raise ContractError("workflow S5 frozen inputs changed during judgment")
    repository_state = git_state(task_package)
    profile_record = {
        "profile_id": profile["profile_id"],
        "profile_version": profile["profile_version"],
        "evaluation_git_commit": repository_state["commit"],
        "evaluation_git_dirty": repository_state["dirty"],
        "profile_hash": sha256_file(profile_path),
        "rubric_hash": sha256_file(rubric_path),
        "oracle_hash": sha256_tree(evaluation_root / "oracle"),
        "instruction_hash": sha256_file(instruction),
        "aggregation_version": profile["aggregation"]["version"],
        "judge_requested_model": profile["judge"]["requested_model"],
        "judge_exact_model_id": profile["judge"].get("exact_model_id"),
        **judge_profile(judge_config),
    }
    invalid = any(
        finding.get("status") == "triggered"
        and finding.get("effect_applied") == "invalidate_all_scientific_evidence"
        for finding in scientific_gate_findings
    )
    score = {
        "schema_version": 2,
        "evaluation_id": expected_id,
        "evaluation_status": "complete",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "subject": {
            "task_id": profile["task_id"],
            "run_root": str(run_root.resolve()),
            "stage_id": "S5",
            "topology": "stage",
        },
        "profile": profile_record,
        "input_refs": resolved_before.input_refs,
        "judge_call_refs": [
            {"call_index": 1, "response_hash": standard_audit.get("response_hash")},
            {"call_index": 2, "response_hash": claim_audit.get("response_hash")},
        ],
        "stages": [s5_result["stage"]],
        "parts": [],
        "full_workflow_score": None,
        "validity_verdict": "invalid" if invalid else "indeterminate",
        "gate_findings": scientific_gate_findings,
        "errors": [],
        "judgment_origin": "fresh_pure_v8_bridge",
        "diagnostics": {
            "status": diagnostic["diagnostic_status"],
            "profile_id": diagnostic["diagnostic_profile_id"],
            "diagnostic_id": diagnostic["diagnostic_id"],
            "path": str(diagnostic_root.resolve()),
            "sha256": sha256_file(diagnostic_root / "iteration_diagnostics.json"),
            "affects_scientific_score": False,
            "claim_judgment_reused": True,
            "diagnostic_findings_count": len(diagnostic_findings),
        },
    }
    if judgment_provenance is not None:
        score["judgment_origin"] = "resumed_verified_calls"
        score["actual_judge_requests"] = judgment_provenance
        score["mixed_request_conditions"] = any(
            p["action"] == "reuse" for p in judgment_provenance
        )
    if historical_gate_registry is not None:
        score["historical_gate_annotations"] = {
            "registry": historical_gate_registry,
            "not_equivalent_to_current_gates": True,
            "findings": [
                f
                for f in scientific_gate_findings
                if f["gate_id"] not in {r["gate_id"] for r in current_gates["rules"]}
            ],
            "score_effect": "none",
        }
    bundle = write_evaluation_bundle(
        output_root or run_root,
        score,
        [standard_audit, claim_audit],
    )
    score_path = bundle / "score.json"
    _write_json(
        diagnostic_root / "s5_stage_binding.json",
        {
            "protocol_id": "nrb-pure-v8-s5-bridge/v1",
            "run_id": run_root.name,
            "evaluation_id": expected_id,
            "expected_leaf_ids": sorted(all_ids),
            "canonical_claim_ids": list(rubric_claim_ids(rubric)),
            "score_path": str(score_path.resolve()),
            "score_sha256": sha256_file(score_path),
            "diagnostic_id": diagnostic["diagnostic_id"],
            "diagnostic_sha256": sha256_file(
                diagnostic_root / "iteration_diagnostics.json"
            ),
            "claim_judgment_response_hash": claim_audit.get("response_hash"),
        },
    )
    return bundle, diagnostic_root


def verify_s5_bridge(
    *, score_path: Path, diagnostic_root: Path, expected_run_id: str
) -> dict[str, Any]:
    score = load_json(score_path)
    diagnostic = load_json(diagnostic_root / "iteration_diagnostics.json")
    binding = load_json(diagnostic_root / "s5_stage_binding.json")
    stage = score.get("stages", [None])[0]
    leaves = [
        leaf
        for parent in (stage or {}).get("parents", [])
        for leaf in parent.get("leaves", [])
    ]
    errors: list[str] = []
    if score.get("evaluation_status") != "complete":
        errors.append("evaluation_not_complete")
    expected_ids = binding.get("expected_leaf_ids")
    expected_claims = binding.get("canonical_claim_ids")
    expected_count = len(expected_ids) if expected_ids is not None else 37
    if (stage or {}).get("stage_id") != "S5" or len(leaves) != expected_count:
        errors.append("s5_leaf_count_mismatch")
    if len({leaf.get("item_id") for leaf in leaves}) != expected_count:
        errors.append("s5_leaf_ids_not_unique")
    if expected_ids is not None and {leaf.get("item_id") for leaf in leaves} != set(
        expected_ids
    ):
        errors.append("s5_leaf_set_mismatch")
    parents = (stage or {}).get("parents", [])
    if len(parents) != 4 or any(parent.get("weight") != 0.25 for parent in parents):
        errors.append("s5_parent_weight_mismatch")
    assessments = diagnostic.get("claim_assessments", [])
    if expected_claims is None:
        from .claim_scoring import CLAIM_IDS

        expected_claims = CLAIM_IDS
    if {row.get("claim_id") for row in assessments} != set(expected_claims):
        errors.append("claim_assessment_set_mismatch")
    if any(row.get("criterion_status") == "evaluation_error" for row in assessments):
        errors.append("active_evaluation_error")
    if diagnostic.get("source_run_id") != expected_run_id:
        errors.append("diagnostic_run_binding_mismatch")
    if binding.get("evaluation_id") != score.get("evaluation_id"):
        errors.append("diagnostic_evaluation_binding_mismatch")
    if binding.get("score_sha256") != sha256_file(score_path):
        errors.append("diagnostic_score_hash_mismatch")
    return {
        "accepted": not errors,
        "errors": errors,
        "evaluation_id": score.get("evaluation_id"),
        "diagnostic_id": diagnostic.get("diagnostic_id"),
        "leaf_count": len(leaves),
        "claim_count": len(assessments),
    }
