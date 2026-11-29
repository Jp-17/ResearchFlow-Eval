from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any

from .aggregation import aggregate_stage
from .assets import (
    asset_root,
    instruction_path as stage_instruction_path,
    resolve_inputs,
)
from .checkers import CheckerRegistry
from .config import load_json, load_yaml
from .contracts import (
    parent_groups,
    validate_judge_payload,
    validate_rubric,
    validate_schema_only_repair,
)
from .errors import CheckerError, ContractError, EvaluationError, JudgeError
from .hashing import git_state, sha256_file, sha256_tree
from .judge_config import judge_attempt, judge_profile
from .judge import Judge
from .output import evaluation_id, write_evaluation_bundle
from .resolver import DirectInputResolver


RUBRIC_FILES = {
    "S1": "s1_related_work.json",
    "S2": "s2_claims.json",
    "S3": "s3_method.json",
    "S4": "s4_experiment_plan.json",
    "S5": "s5_execution_results.json",
    "S6": "s6_conclusions.json",
    "S7": "s7_writing_reference.json",
}


TASK_FILE_REF = re.compile(
    r"^((?:evaluation|runtime)/.+?\.(?:md|json|yaml|yml|pdf))(?:\s|$)"
)


def _manifest_task_files(
    task_package: Path,
    rubric: dict[str, Any],
    parent_ids: list[str],
    call_id: str,
    instruction_path: Path,
    rubric_path: Path,
) -> list[Path]:
    files = [instruction_path.resolve(), rubric_path.resolve()]
    if call_id == "S7-ICLR":
        return files
    # Resolve references in the selected frozen evaluation version.
    evaluation_root = rubric_path.resolve().parent.parent
    files.append((evaluation_root / "rubric" / "gates.json").resolve(strict=True))
    selected_parents = {
        parent["parent_id"]: parent
        for parent in rubric["parents"]
        if parent["parent_id"] in parent_ids
    }
    for parent_id in parent_ids:
        for leaf in selected_parents[parent_id]["items"]:
            for reference in leaf["groundtruth_refs"]:
                match = TASK_FILE_REF.match(reference)
                if match is None:
                    continue
                relative = Path(match.group(1))
                base = (
                    evaluation_root
                    if relative.parts[0] == "evaluation"
                    else task_package / "runtime"
                )
                candidate = base.joinpath(*relative.parts[1:]).resolve(strict=True)
                if base.resolve() not in candidate.parents or not candidate.is_file():
                    raise ContractError(
                        f"task groundtruth ref is not a file: {reference}"
                    )
                files.append(candidate)
    return list(dict.fromkeys(files))


class EvaluationRunner:
    def __init__(
        self,
        resolver: DirectInputResolver | None = None,
        checker_registry: CheckerRegistry | None = None,
    ):
        self.resolver = resolver or DirectInputResolver()
        self.checker_registry = checker_registry or CheckerRegistry()

    def evaluate_stage(
        self,
        *,
        task_package: Path,
        run_root: Path,
        stage_id: str,
        judge: Judge,
        attempt_id: str,
        output_root: Path | None = None,
        evaluation_assets: Path | None = None,
        judge_config: dict[str, Any] | None = None,
        judgment_provenance: list[dict[str, Any]] | None = None,
    ) -> Path:
        evaluation_root = asset_root(task_package, evaluation_assets)
        profile_path = evaluation_root / "scoring_profile.yaml"
        instruction_path = stage_instruction_path(evaluation_root, stage_id)
        rubric_path = evaluation_root / "rubric" / RUBRIC_FILES[stage_id]
        profile = load_yaml(profile_path)
        rubric = validate_rubric(load_json(rubric_path))
        gates = load_json(evaluation_root / "rubric" / "gates.json")
        known_gate_ids = {rule["gate_id"] for rule in gates["rules"]}
        resolved = resolve_inputs(
            self.resolver, task_package, run_root, stage_id, evaluation_assets
        )
        eval_id = evaluation_id(
            profile["profile_id"],
            resolved.input_digest,
            judge_attempt(attempt_id, judge_config),
            stage_id=stage_id,
        )
        repository_state = git_state(task_package)
        profile_record = {
            "profile_id": profile["profile_id"],
            "profile_version": profile["profile_version"],
            "evaluation_git_commit": repository_state["commit"],
            "evaluation_git_dirty": repository_state["dirty"],
            "profile_hash": sha256_file(profile_path),
            "rubric_hash": sha256_file(rubric_path),
            "oracle_hash": sha256_tree(evaluation_root / "oracle"),
            "instruction_hash": sha256_file(instruction_path),
            "aggregation_version": profile["aggregation"]["version"],
            "judge_requested_model": profile["judge"]["requested_model"],
            "judge_exact_model_id": profile["judge"].get("exact_model_id"),
            **judge_profile(judge_config),
        }
        subject = {
            "task_id": profile["task_id"],
            "run_root": str(run_root.resolve()),
            "stage_id": stage_id,
            "topology": "stage",
        }
        judge_audit: list[dict[str, Any]] = []
        checker_audit: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        stage_record: dict[str, Any] | None = None
        gate_findings: list[dict[str, Any]] = []
        validity_verdict = "indeterminate"

        try:
            judged: dict[str, dict[str, Any]] = {}
            checker_facts: dict[str, dict[str, Any]] = {}
            for parent in rubric["parents"]:
                for leaf in parent["items"]:
                    if leaf["assessment"] != "hybrid":
                        continue
                    contract = leaf["checker_contract"]
                    checker_id = contract["checker_id"]
                    if checker_id in checker_facts:
                        continue
                    try:
                        result = self.checker_registry.run(
                            checker_id,
                            {
                                "stage_id": stage_id,
                                "submission_root": str(resolved.submission_root),
                                "task_package": str(task_package.resolve()),
                            },
                            cwd=run_root,
                        )
                        checker_facts[checker_id] = result.facts
                        checker_audit.append(
                            {
                                "checker_id": checker_id,
                                "status": result.status,
                                "facts": result.facts,
                            }
                        )
                    except CheckerError as exc:
                        checker_audit.append(
                            {
                                "checker_id": checker_id,
                                "status": "checker_error",
                                "error": str(exc),
                            }
                        )
                        if contract["failure_behavior"] == "evaluation_error":
                            raise
                        checker_facts[checker_id] = {
                            "status": "checker_error",
                            "failure_behavior": "llm_only",
                            "error": str(exc),
                        }
            for call_id, parent_ids in parent_groups(rubric).items():
                expected_item_ids = [
                    leaf["item_id"]
                    for parent in rubric["parents"]
                    if parent["parent_id"] in parent_ids
                    for leaf in parent["items"]
                ]
                manifest = {
                    "call_id": call_id,
                    "stage_id": stage_id,
                    "parent_ids": parent_ids,
                    "task_evaluation_root": str(evaluation_root),
                    "evaluator_instructions": str(instruction_path.resolve()),
                    "rubric": str(rubric_path.resolve()),
                    "submission_root": str(resolved.submission_root),
                    "stage_visible_upstream_roots": [
                        str(path) for path in resolved.upstream_roots
                    ],
                    "operator_root": (
                        str(resolved.operator_root) if resolved.operator_root else None
                    ),
                    "input_refs": resolved.input_refs,
                    "checker_facts": checker_facts,
                }
                allowed_input_dirs = [
                    evaluation_root,
                    resolved.submission_root,
                    *resolved.upstream_roots,
                ]
                if resolved.operator_root is not None:
                    allowed_input_dirs.append(resolved.operator_root)

                allowed_input_files: list[str] | None = None
                audit_input_refs: list[dict[str, str]] = []
                resolve_call = getattr(self.resolver, "resolve_call", None)
                if resolved.context_protocol_id == "evaluation-context/v1":
                    if not callable(resolve_call):
                        raise ContractError(
                            "manifest resolver does not implement resolve_call"
                        )
                    call_context = resolve_call(resolved, call_id)
                    task_files = _manifest_task_files(
                        task_package,
                        rubric,
                        parent_ids,
                        call_id,
                        instruction_path,
                        rubric_path,
                    )
                    allowed_input_files = [
                        str(path)
                        for path in dict.fromkeys(
                            [*task_files, *call_context["scientific_files"]]
                        )
                    ]
                    scientific_refs = [
                        {
                            "role": ref["role"],
                            "path": str(ref["path"]),
                            "sha256": ref["sha256"],
                        }
                        for ref in call_context["scientific_refs"]
                    ]
                    audit_input_refs = [
                        {"path": str(ref["path"]), "sha256": ref["sha256"]}
                        for ref in call_context["audit_refs"]
                    ]
                    manifest.update(
                        {
                            "context_protocol_id": resolved.context_protocol_id,
                            "task_evaluation_root": None,
                            "submission_root": None,
                            "stage_visible_upstream_roots": [],
                            "operator_root": None,
                            "input_refs": scientific_refs,
                            "scientific_input_files": allowed_input_files,
                        }
                    )
                    allowed_input_dirs = []

                if resolved.shared_submission_files and allowed_input_files is None:
                    from .workflow_scoring import _call_run_files

                    task_files = _manifest_task_files(
                        task_package,
                        rubric,
                        parent_ids,
                        call_id,
                        instruction_path,
                        rubric_path,
                    )
                    allowed_input_files = list(
                        dict.fromkeys(
                            str(p)
                            for p in [
                                *task_files,
                                *(p for _, p in _call_run_files(resolved, call_id)),
                            ]
                        )
                    )
                    manifest["shared_submission_files"] = [
                        str(p)
                        for p in resolved.shared_submission_files
                        if str(p) in allowed_input_files
                    ]
                    allowed_input_dirs = []

                request = {
                    "manifest": manifest,
                    "expected_item_ids": expected_item_ids,
                    "task_package": str(task_package.resolve()),
                    "run_root": str(run_root.resolve()),
                    "allowed_input_dirs": [str(path) for path in allowed_input_dirs],
                    "working_directory": "/tmp",
                    "include_iteration_scoring": not (
                        stage_id == "S5" and profile.get("diagnostics")
                    ),
                    "audit_input_refs": audit_input_refs,
                }
                if allowed_input_files is not None:
                    request["allowed_input_files"] = allowed_input_files
                result = judge.judge(request)
                try:
                    validate_judge_payload(result.payload, rubric, parent_ids)
                except JudgeError as primary_error:
                    invalid_audit = dict(result.audit)
                    invalid_audit["validation_error"] = str(primary_error)
                    invalid_audit["valid"] = False
                    judge_audit.append(invalid_audit)
                    repair = getattr(judge, "repair", None)
                    if not callable(repair):
                        raise
                    repaired = repair(request, result.payload, str(primary_error))
                    validate_schema_only_repair(result.payload, repaired.payload)
                    validate_judge_payload(repaired.payload, rubric, parent_ids)
                    result = repaired
                judged.update(
                    {
                        leaf["item_id"]: deepcopy(leaf)
                        for leaf in result.payload["leaves"]
                    }
                )
                for finding in result.payload.get("gate_findings", []):
                    gate_id = finding.get("gate_id")
                    if gate_id not in known_gate_ids:
                        raise ContractError(f"judge 引用了未知 gate: {gate_id}")
                    gate_findings.append(finding)
                judge_audit.append(result.audit)

            after_judgment = resolve_inputs(
                self.resolver, task_package, run_root, stage_id, evaluation_assets
            )
            if after_judgment.input_refs != resolved.input_refs:
                raise ContractError(
                    "评分期间 frozen inputs 发生变化；本次 evaluation 无效"
                )

            for finding in gate_findings:
                if finding.get("status") != "triggered":
                    continue
                effect = finding.get("effect_applied")
                affected = finding.get("affected_leaf_ids", [])
                if effect == "set_rating_zero":
                    for item_id in affected:
                        if item_id not in judged:
                            raise ContractError(
                                f"gate affected_leaf_id 不属于当前 call: {item_id}"
                            )
                        judged[item_id]["gate_effect"] = "set_rating_zero"
                        judged[item_id].setdefault("gate_finding_refs", []).append(
                            finding.get("finding_id", finding["gate_id"])
                        )
                elif effect == "invalidate_all_scientific_evidence":
                    for judgment in judged.values():
                        judgment["gate_effect"] = "set_rating_zero"
                    validity_verdict = "invalid"
                else:
                    raise ContractError(f"triggered gate effect 非法: {effect}")
            stage_record = aggregate_stage(rubric, judged)
            status = "complete"
        except EvaluationError as exc:
            if getattr(exc, "audit", None):
                judge_audit.append(exc.audit)
            status = "evaluation_error"
            errors.append({"type": type(exc).__name__, "message": str(exc)})

        score = {
            "schema_version": 1,
            "evaluation_id": eval_id,
            "evaluation_status": status,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "subject": subject,
            "profile": profile_record,
            "input_refs": resolved.input_refs,
            "judge_call_refs": [
                {"call_index": index, "response_hash": audit.get("response_hash")}
                for index, audit in enumerate(judge_audit, start=1)
            ],
            "stages": [stage_record] if stage_record is not None else [],
            "parts": [],
            "full_workflow_score": None,
            "validity_verdict": (
                "not_assessed" if status == "evaluation_error" else validity_verdict
            ),
            "gate_findings": gate_findings,
            "errors": errors,
        }
        if profile.get("diagnostics"):
            score["schema_version"] = 2
            score["judgment_origin"] = "fresh"
            score["diagnostics"] = {
                "status": "pending",
                "profile_id": profile["diagnostics"]["profile_id"],
            }
        if judgment_provenance is not None:
            score["judgment_origin"] = "resumed_verified_calls"
            score["actual_judge_requests"] = judgment_provenance
            score["mixed_request_conditions"] = any(
                p["action"] == "reuse" for p in judgment_provenance
            )
        return write_evaluation_bundle(
            output_root or run_root,
            score,
            judge_audit,
            checker_audit=checker_audit or None,
        )
