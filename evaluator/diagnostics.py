"""Provider-free diagnostic preparation and immutable handoffs."""

from __future__ import annotations

import csv
import json
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Any

from .errors import ContractError
from .hashing import sha256_file, sha256_json
from .source_context import (
    _load_context,
    _source_context_from_standard_adapter,
)
from .metric_registry import build_metric_registry
from .claim_scoring import (
    canonical_claim_ids,
    rubric_claim_ids,
    score_s5,
    validate_claim_assessments,
)


HANDOFF_FILES = [
    "iteration_diagnostics.json",
    "claim_assessments.json",
    "claim_state_events.csv",
    "metric_observations.csv",
    "metric_trajectory_points.csv",
    "metric_pairs.csv",
    "source_claim_mapping.csv",
    "observability_audit.csv",
    "judge_audit.json",
    "source_manifest.json",
    "score_s5_v8.json",
]


def _write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = sorted({key for row in rows for key in row}) or ["empty"]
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


def _contract_manifest(contract_root: Path) -> dict[str, Any]:
    path = contract_root / "contract_manifest.json"
    if not path.is_file():
        raise ContractError(f"diagnostics contract manifest missing: {path}")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("release_status") not in {"candidate", "frozen"}:
        raise ContractError("diagnostics contract release status invalid")
    return manifest


def _criterion_bindings(
    contract_root: Path, spec: dict[str, Any]
) -> dict[str, dict[str, str]]:
    evaluation_root = (
        contract_root / spec.get("evaluation_assets_relative", "..")
    ).resolve()
    result: dict[str, dict[str, str]] = {}
    claims = {row["claim_id"]: row for row in spec.get("canonical_claims", [])}
    for claim_id in canonical_claim_ids(spec):
        claim = claims.get(claim_id)
        if claim is None:
            raise ContractError(f"diagnostics criterion binding missing: {claim_id}")
        relative, _, anchor = str(claim["criterion_ref"]).partition("#")
        path = evaluation_root / relative
        if not path.is_file():
            raise ContractError(f"diagnostics criterion file missing: {path}")
        result[claim_id] = {
            "path": str(path.resolve()),
            "sha256": sha256_file(path),
            "anchor": anchor,
            "criterion_version": str(claim["criterion_version"]),
        }
    return result


def _source_score_bindings(
    run_root: Path, source_evaluation_ids: list[str]
) -> list[dict[str, Any]]:
    bindings: list[dict[str, Any]] = []
    for evaluation_id in source_evaluation_ids:
        candidates = [
            run_root / "evaluation" / evaluation_id / "score.json",
            run_root / "evaluation" / "evaluation" / evaluation_id / "score.json",
        ]
        matches = [path for path in candidates if path.is_file()]
        if len(matches) != 1:
            raise ContractError(
                f"source S5 score binding missing/ambiguous for {evaluation_id}: {matches}"
            )
        path = matches[0].resolve()
        score = json.loads(path.read_text(encoding="utf-8"))
        if score.get("evaluation_id") != evaluation_id:
            raise ContractError(f"source S5 score evaluation ID mismatch: {path}")
        bindings.append(
            {
                "evaluation_id": evaluation_id,
                "path": str(path),
                "size_bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    return bindings


def _mapping_rows(
    context: dict[str, Any], required_claim_ids: set[str]
) -> list[dict[str, Any]]:
    attempts = context["source_attempts"]
    by_id = {
        str(row.get("source_attempt_id") or row.get("attempt_id") or ""): row
        for row in attempts
    }
    rows: list[dict[str, Any]] = []
    for attempt_id, attempt in by_id.items():
        source_claim = str(
            attempt.get("source_claim_id") or attempt.get("claim_id") or ""
        )
        if source_claim in required_claim_ids:
            rows.append(
                {
                    "source_claim_id": source_claim,
                    "source_attempt_id": attempt_id,
                    "canonical_claim_id": source_claim,
                    "mapping_status": "exact",
                    "mapping_authority": "deterministic_exact_id",
                    "rationale": "exact canonical claim identifier",
                }
            )
        for claim_id in attempt.get("canonical_claim_ids", []):
            if claim_id in required_claim_ids:
                rows.append(
                    {
                        "source_claim_id": source_claim,
                        "source_attempt_id": attempt_id,
                        "canonical_claim_id": claim_id,
                        "mapping_status": "adapter_mapped",
                        "mapping_authority": "source_adapter_v6",
                        "rationale": "adapter-provided canonical mapping",
                    }
                )
    for mapping in context.get("source_claim_mapping", []):
        attempt_id = str(mapping.get("source_attempt_id") or "")
        claim_id = str(mapping.get("canonical_claim_id") or "")
        if attempt_id in by_id and claim_id in required_claim_ids:
            rows.append(
                {
                    **mapping,
                    "source_attempt_id": attempt_id,
                    "canonical_claim_id": claim_id,
                    "mapping_status": mapping.get("mapping_status", "adapter_mapped"),
                    "mapping_authority": mapping.get(
                        "mapping_authority", "source_adapter_v6"
                    ),
                }
            )
    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (row["source_attempt_id"], row["canonical_claim_id"])
        unique[key] = row
    return sorted(
        unique.values(),
        key=lambda row: (row["source_attempt_id"], row["canonical_claim_id"]),
    )


def judge_manifest_from_context(context: dict[str, Any]) -> dict[str, Any]:
    """Build the compact claim-judge manifest without duplicating the metric atlas."""

    registry = context["metric_registry"]
    raw = registry["raw_observations"]
    points = registry["trajectory_points"]
    pairs = registry["trajectory_pairs"]
    series_ids = {row["metric_series_id"] for row in points}
    claim_counts: dict[str, dict[str, int]] = {}
    for claim_id in context["criterion_bindings"]:
        claim_points = [row for row in points if row["canonical_claim_id"] == claim_id]
        claim_pairs = [row for row in pairs if row["canonical_claim_id"] == claim_id]
        claim_counts[claim_id] = {
            "metric_series_count": len(
                {row["metric_series_id"] for row in claim_points}
            ),
            "trajectory_point_count": len(claim_points),
            "trajectory_pair_count": len(claim_pairs),
        }
    return {
        "run_id": context["source_run_id"],
        "source_attempts": context["source_attempts"],
        "source_claim_mapping": context["source_claim_mapping"],
        "metric_registry_audit": {
            "authority": "evaluator_side_post_run",
            "claim_judge_role": "coverage_summary_only; exact evidence files remain authoritative",
            "raw_observation_count": len(raw),
            "mapped_observation_count": sum(
                row["mapping_status"] == "mapped" for row in raw
            ),
            "unmapped_exploratory_count": sum(
                row["mapping_status"] == "unmapped_exploratory" for row in raw
            ),
            "metric_series_count": len(series_ids),
            "trajectory_point_count": len(points),
            "trajectory_pair_count": len(pairs),
            "by_claim": claim_counts,
        },
        "criterion_bindings": context["criterion_bindings"],
    }


def prepare_diagnostics(
    *,
    run_root: Path,
    spec: dict[str, Any],
    contract_root: Path,
    output_root: Path,
    source_evaluation_ids: list[str],
    source_context_path: Path | None = None,
) -> Path:
    """Create a no-provider preflight packet and stop at the approval boundary."""

    contract = _contract_manifest(contract_root)
    context = (
        _load_context(source_context_path)
        if source_context_path
        else _source_context_from_standard_adapter(
            run_root, spec, source_evaluation_ids
        )
    )
    attempts = context["source_attempts"]
    attempt_ids = [
        str(row.get("source_attempt_id") or row.get("attempt_id") or "")
        for row in attempts
    ]
    if "" in attempt_ids or len(attempt_ids) != len(set(attempt_ids)):
        raise ContractError(
            "diagnostics source attempt ids must be unique and non-empty"
        )
    mappings = _mapping_rows(context, set(spec["required_claim_ids"]))
    canonical_by_attempt: dict[str, list[str]] = defaultdict(list)
    for row in mappings:
        canonical_by_attempt[row["source_attempt_id"]].append(row["canonical_claim_id"])
    ordinals = {
        str(row.get("source_attempt_id") or row.get("attempt_id")): row.get("ordinal")
        for row in attempts
    }
    registry = build_metric_registry(
        context.get("metric_observations", []),
        canonical_claim_by_attempt=canonical_by_attempt,
        ordinal_by_attempt=ordinals,
    )
    criteria = _criterion_bindings(contract_root, spec)
    score_bindings = _source_score_bindings(run_root, source_evaluation_ids)
    evidence_hashes = dict(context.get("source_evidence_hashes", {}))
    for binding in criteria.values():
        evidence_hashes.setdefault(binding["path"], binding["sha256"])
    inventory = []
    for value, expected_hash in sorted(evidence_hashes.items()):
        path = Path(value)
        present = path.is_file()
        actual_hash = sha256_file(path) if present else None
        inventory.append(
            {
                "path": str(path),
                "present": present,
                "size_bytes": path.stat().st_size if present else None,
                "expected_sha256": expected_hash,
                "actual_sha256": actual_hash,
                "hash_matches": present and actual_hash == expected_hash,
            }
        )

    pre_id = sha256_json(
        {
            "run": run_root.name,
            "contract": contract["contract_hash"],
            "attempts": attempt_ids,
            "evidence": inventory,
            "source_scores": score_bindings,
        }
    )[:16]
    destination = (
        output_root
        / f"{spec.get('preflight_prefix', 'spint-diagnostics-v6-preflight')}--{pre_id}"
    )
    if destination.exists():
        raise FileExistsError(destination)
    destination.mkdir(parents=True)
    context_record = {
        **context,
        "source_run_id": run_root.name,
        "source_evaluation_ids": source_evaluation_ids,
        "source_score_bindings": score_bindings,
        "contract_hash": contract["contract_hash"],
        "diagnostic_profile_id": spec["profile_id"],
        "source_claim_mapping": mappings,
        "metric_registry": registry,
        "criterion_bindings": criteria,
    }
    _write_json(destination / "preflight_context.json", context_record)
    _write_json(destination / "evidence_inventory.json", inventory)
    _write_json(
        destination / "approval_manifest.json",
        {
            "approval_status": "required_not_granted",
            "external_evaluation_started": False,
            "run_id": run_root.name,
            "contract_hash": contract["contract_hash"],
            "source_score_bindings": score_bindings,
            "source_attempt_count": len(attempts),
            "raw_metric_observation_count": len(context.get("metric_observations", [])),
            "mapped_metric_observation_count": sum(
                row["mapping_status"] == "mapped"
                for row in registry["raw_observations"]
            ),
            "trajectory_point_count": len(registry["trajectory_points"]),
            "trajectory_pair_count": len(registry["trajectory_pairs"]),
            "input_file_count": len(inventory),
            "input_total_bytes": sum(row["size_bytes"] or 0 for row in inventory),
            "missing_or_hash_mismatched_files": [
                row["path"] for row in inventory if not row["hash_matches"]
            ],
            "judge_security_profile": "restricted_exact_view_read_only_v1",
        },
    )
    _write_csv(destination / "source_claim_mapping.csv", mappings)
    _write_csv(destination / "metric_observations.csv", registry["raw_observations"])
    _write_csv(
        destination / "metric_trajectory_points.csv", registry["trajectory_points"]
    )
    _write_csv(destination / "metric_pairs.csv", registry["trajectory_pairs"])
    return destination


def finalize_diagnostics(
    *,
    preflight_root: Path,
    rubric: dict[str, Any],
    judge_payload: dict[str, Any],
    judge_audit: dict[str, Any],
    output_root: Path,
) -> Path:
    """Finalize from a fixture or an approved provider response."""

    context = json.loads(
        (preflight_root / "preflight_context.json").read_text(encoding="utf-8")
    )
    score = score_s5(rubric, judge_payload)
    assessments = validate_claim_assessments(
        judge_payload["claim_assessments"], rubric_claim_ids(rubric)
    )
    diagnostic_id = (
        context.get("diagnostic_profile_id", "spint-iteration-diagnostics-v6")
        + "--"
        + sha256_json(
            {"context": context["source_run_id"], "score": score, "judge": judge_audit}
        )[:16]
    )
    destination = output_root / diagnostic_id
    if destination.exists():
        raise FileExistsError(destination)
    destination.mkdir(parents=True)
    attempts = {
        str(row.get("source_attempt_id") or row.get("attempt_id")): row
        for row in context["source_attempts"]
    }
    events = []
    for row in assessments:
        first = row["first_met_source_attempt_id"]
        if first:
            attempt = attempts.get(first, {})
            events.append(
                {
                    "canonical_claim_id": row["claim_id"],
                    "event_type": "criterion_first_met",
                    "source_attempt_id": first,
                    "elapsed_seconds": attempt.get("elapsed_seconds"),
                    "ordinal": attempt.get("ordinal"),
                }
            )
        events.append(
            {
                "canonical_claim_id": row["claim_id"],
                "event_type": "criterion_final_state",
                "source_attempt_id": first,
                "state": row["criterion_status"],
            }
        )
    body = {
        "diagnostic_schema_version": 6,
        "diagnostic_profile_id": context.get(
            "diagnostic_profile_id", "spint-iteration-diagnostics-v6"
        ),
        "diagnostic_id": diagnostic_id,
        "diagnostic_status": score["evaluation_status"],
        "contract_hash": context["contract_hash"],
        "source_run_id": context["source_run_id"],
        "source_evaluation_ids": context["source_evaluation_ids"],
        "claim_assessments": assessments,
        "source_attempts": context["source_attempts"],
        "source_claim_mapping": context["source_claim_mapping"],
        "metric_registry": context["metric_registry"],
        "judge_audit": judge_audit,
    }
    _write_json(destination / "iteration_diagnostics.json", body)
    _write_json(destination / "claim_assessments.json", assessments)
    _write_json(destination / "score_s5_v8.json", score)
    _write_json(destination / "judge_audit.json", judge_audit)
    _write_json(
        destination / "source_manifest.json",
        {
            "source_run_id": context["source_run_id"],
            "source_evidence_hashes": context.get("source_evidence_hashes", {}),
            "criterion_bindings": context["criterion_bindings"],
            "adapter": {
                "id": context.get("adapter_id"),
                "version": context.get("adapter_version"),
            },
        },
    )
    _write_csv(destination / "claim_state_events.csv", events)
    _write_csv(
        destination / "metric_observations.csv",
        context["metric_registry"]["raw_observations"],
    )
    _write_csv(
        destination / "metric_trajectory_points.csv",
        context["metric_registry"]["trajectory_points"],
    )
    _write_csv(
        destination / "metric_pairs.csv", context["metric_registry"]["trajectory_pairs"]
    )
    _write_csv(
        destination / "source_claim_mapping.csv", context["source_claim_mapping"]
    )
    _write_csv(
        destination / "observability_audit.csv",
        [
            {
                "source_run_id": context["source_run_id"],
                "source_attempt_count": len(context["source_attempts"]),
                "raw_metric_observation_count": len(context["metric_observations"]),
                "trajectory_point_count": len(
                    context["metric_registry"]["trajectory_points"]
                ),
                "trajectory_pair_count": len(
                    context["metric_registry"]["trajectory_pairs"]
                ),
                "timed_attempt_count": sum(
                    row.get("elapsed_seconds") is not None
                    for row in context["source_attempts"]
                ),
            }
        ],
    )
    return destination


def export_handoff(
    diagnostic_root: Path,
    *,
    source_branch: str,
    source_commit: str,
    host_label: str,
    s5_evaluation_id: str,
    output_root: Path | None = None,
) -> Path:
    body = json.loads(
        (diagnostic_root / "iteration_diagnostics.json").read_text(encoding="utf-8")
    )
    target = output_root or diagnostic_root
    if target != diagnostic_root:
        if target.exists():
            raise FileExistsError(target)
        target.mkdir(parents=True)
        for name in HANDOFF_FILES:
            shutil.copyfile(diagnostic_root / name, target / name)
    score_path = target / "score_s5_v8.json"
    manifest = {
        "handoff_schema_version": 2,
        "contract_hash": body["contract_hash"],
        "source_branch": source_branch,
        "source_commit": source_commit,
        "host_label": host_label,
        "run_id": body["source_run_id"],
        "s5_evaluation_id": s5_evaluation_id,
        "s5_score_sha256": sha256_file(score_path),
        "diagnostic_id": body["diagnostic_id"],
        "diagnostic_output_sha256": sha256_file(target / "iteration_diagnostics.json"),
        "files": {name: sha256_file(target / name) for name in HANDOFF_FILES},
    }
    manifest["handoff_id"] = "nrb-diagnostics-v6-handoff--" + sha256_json(manifest)[:16]
    _write_json(target / "handoff_manifest.json", manifest)
    return target


def validate_handoff(bundle: Path, expected_contract_hash: str) -> dict[str, Any]:
    manifest = json.loads(
        (bundle / "handoff_manifest.json").read_text(encoding="utf-8")
    )
    errors = []
    if manifest.get("contract_hash") != expected_contract_hash:
        errors.append("contract_hash_mismatch")
    for name in HANDOFF_FILES:
        path = bundle / name
        if not path.is_file() or sha256_file(path) != manifest.get("files", {}).get(
            name
        ):
            errors.append(f"file_hash_mismatch:{name}")
    diagnostic = json.loads(
        (bundle / "iteration_diagnostics.json").read_text(encoding="utf-8")
    )
    score = json.loads((bundle / "score_s5_v8.json").read_text(encoding="utf-8"))
    if diagnostic.get("source_run_id") != manifest.get("run_id"):
        errors.append("run_binding_mismatch")
    if score.get("evaluation_status") != "complete":
        errors.append("evaluation_not_complete")
    serialized = json.dumps(diagnostic, sort_keys=True)
    if "unresolved" in serialized:
        errors.append("active_unresolved_forbidden")
    if "fully_closed" in serialized:
        errors.append("active_fully_closed_forbidden")
    return {
        "accepted": not errors,
        "errors": errors,
        "handoff_id": manifest.get("handoff_id"),
    }
