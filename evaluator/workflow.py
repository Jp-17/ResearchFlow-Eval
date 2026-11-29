from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .aggregation import aggregate_workflow
from .assets import asset_root, instruction_path as stage_instruction_path
from .config import load_json, load_yaml
from .errors import ContractError
from .hashing import git_state, sha256_file, sha256_json
from .output import evaluation_id, write_evaluation_bundle
from .judge_config import judge_attempt, judge_profile
from .validation import require_formal_scoring_ready
from .runner import RUBRIC_FILES


SCORING_CONTRACT_SIGNATURE_FIELDS = (
    "profile_id",
    "profile_version",
    "profile_hash",
    "oracle_hash",
    "aggregation_version",
    "judge_requested_model",
    "judge_exact_model_id",
    "judge_config_sha256",
)

RUN_ENVIRONMENT_PROVENANCE_FIELDS = (
    "evaluation_git_commit",
    "evaluation_git_dirty",
)


def parse_stage_score_specs(values: list[str]) -> dict[str, Path]:
    observed: dict[str, Path] = {}
    for value in values:
        if "=" not in value:
            raise ContractError(f"--stage-score 必须是 STAGE=/path/score.json: {value}")
        stage_id, raw_path = value.split("=", 1)
        if stage_id in observed:
            raise ContractError(f"重复 stage score: {stage_id}")
        observed[stage_id] = Path(raw_path).resolve()
    expected = {f"S{index}" for index in range(1, 8)}
    if set(observed) != expected:
        raise ContractError(
            f"workflow 需要 S1-S7，missing={sorted(expected - set(observed))}, "
            f"extra={sorted(set(observed) - expected)}"
        )
    return observed


def _load_stage_score(path: Path, expected_stage_id: str) -> dict[str, Any]:
    try:
        score = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractError(f"无法读取 stage score {path}: {exc}") from exc
    if score.get("evaluation_status") != "complete":
        raise ContractError(f"stage score 未成功完成: {path}")
    stages = score.get("stages")
    if not isinstance(stages, list) or len(stages) != 1:
        raise ContractError(f"stage score 必须只含一个 stage: {path}")
    if stages[0].get("stage_id") != expected_stage_id:
        raise ContractError(
            f"stage score ID 不一致: expected={expected_stage_id}, "
            f"observed={stages[0].get('stage_id')}"
        )
    return score


def _scoring_contract_signature(profile: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(profile.get(field) for field in SCORING_CONTRACT_SIGNATURE_FIELDS)


def _stage_run_environment_provenance(
    stage_scores: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    return {
        stage_id: {
            field: score["profile"].get(field)
            for field in RUN_ENVIRONMENT_PROVENANCE_FIELDS
        }
        for stage_id, score in sorted(stage_scores.items())
    }


def _summarize_leaf_state(stages: list[dict[str, Any]]) -> dict[str, Any]:
    leaves = [
        leaf
        for stage in stages
        for parent in stage["parents"]
        for leaf in parent["leaves"]
    ]
    assessability = Counter(
        str(leaf.get("assessability", "missing")) for leaf in leaves
    )
    return {
        "leaf_count": len(leaves),
        "leaves_with_evidence_refs": sum(
            bool(leaf.get("evidence_refs")) for leaf in leaves
        ),
        "assessability_counts": dict(sorted(assessability.items())),
    }


def _claim_execution_protocol_id(task_package: Path) -> str:
    spec = load_yaml(task_package / "runtime" / "agent_space.yaml")
    protocol = spec.get("claim_execution_protocol")
    if not isinstance(protocol, dict):
        raise ContractError(
            "current workflow aggregation requires claim_execution_protocol"
        )
    protocol_id = protocol.get("protocol_id")
    if not isinstance(protocol_id, str) or not protocol_id:
        raise ContractError(
            "claim_execution_protocol.protocol_id must be a non-empty string"
        )
    return protocol_id


def aggregate_workflow_records(
    *,
    task_package: Path,
    stage_score_paths: dict[str, Path],
    output_root: Path,
    workflow_id: str,
    mode: str,
    topology: str,
    attempt_id: str,
    evaluation_assets: Path | None = None,
    diagnostic_path: Path | None = None,
    judge_config: dict[str, Any] | None = None,
) -> Path:

    evaluation_root = asset_root(task_package, evaluation_assets)
    profile = require_formal_scoring_ready(
        task_package, evaluation_assets=evaluation_assets
    )
    profile_path = evaluation_root / "scoring_profile.yaml"
    stage_scores = {
        stage_id: _load_stage_score(path, stage_id)
        for stage_id, path in sorted(stage_score_paths.items())
    }
    first_profile = stage_scores["S1"]["profile"]
    expected_judge = judge_profile(judge_config)
    if first_profile.get("judge_config_sha256") != expected_judge.get(
        "judge_config_sha256"
    ):
        raise ContractError("workflow judge config does not match stage scores")
    signature = _scoring_contract_signature(first_profile)
    for stage_id, score in stage_scores.items():
        stage_profile = score["profile"]
        if _scoring_contract_signature(stage_profile) != signature:
            raise ContractError(f"{stage_id} 与 S1 scoring contract 不一致")
        expected_rubric_hash = sha256_file(
            evaluation_root / "rubric" / RUBRIC_FILES[stage_id]
        )
        if stage_profile.get("rubric_hash") != expected_rubric_hash:
            raise ContractError(f"{stage_id} rubric hash 与 frozen asset 不一致")
        expected_instruction_hash = sha256_file(
            stage_instruction_path(evaluation_root, stage_id)
        )
        if stage_profile.get("instruction_hash") != expected_instruction_hash:
            raise ContractError(f"{stage_id} instruction hash 与 frozen asset 不一致")
    if first_profile["profile_id"] != profile["profile_id"]:
        raise ContractError("stage scores 与当前 frozen profile_id 不一致")
    if first_profile["profile_hash"] != sha256_file(profile_path):
        raise ContractError("stage scores 与当前 frozen profile hash 不一致")

    aggregation_repository_state = git_state(task_package)
    stages = [stage_scores[f"S{index}"]["stages"][0] for index in range(1, 8)]
    parts, workflow_score = aggregate_workflow(stages, profile)
    source_refs = [
        {
            "role": "stage_evaluation",
            "stage_id": stage_id,
            "evaluation_id": stage_scores[stage_id]["evaluation_id"],
            "path": str(stage_score_paths[stage_id]),
            "sha256": sha256_file(stage_score_paths[stage_id]),
            "run_root": stage_scores[stage_id]["subject"]["run_root"],
        }
        for stage_id in (f"S{index}" for index in range(1, 8))
    ]
    digest = sha256_json(source_refs)
    eval_id = evaluation_id(
        profile["profile_id"],
        digest,
        f"{workflow_id}-{judge_attempt(attempt_id, judge_config)}",
    )
    validity_values = {score["validity_verdict"] for score in stage_scores.values()}
    validity = (
        "invalid"
        if "invalid" in validity_values
        else "indeterminate"
        if "indeterminate" in validity_values
        else "valid"
    )
    stage_run_environment_provenance = _stage_run_environment_provenance(stage_scores)
    stage_commits = {
        value.get("evaluation_git_commit")
        for value in stage_run_environment_provenance.values()
    }
    stage_dirty_values = {
        value.get("evaluation_git_dirty")
        for value in stage_run_environment_provenance.values()
    }
    mixed_stage_run_environment_provenance = (
        len(stage_commits) > 1 or len(stage_dirty_values) > 1
    )

    profile_record = dict(first_profile)
    profile_record.pop("rubric_hash", None)
    if mixed_stage_run_environment_provenance:
        profile_record["evaluation_git_commit"] = "mixed"
        profile_record["evaluation_git_dirty"] = any(
            value.get("evaluation_git_dirty") is True
            for value in stage_run_environment_provenance.values()
        )
    profile_record["stage_rubric_hashes"] = {
        stage_id: stage_scores[stage_id]["profile"]["rubric_hash"]
        for stage_id in stage_scores
    }
    profile_record["stage_instruction_hashes"] = {
        stage_id: stage_scores[stage_id]["profile"]["instruction_hash"]
        for stage_id in stage_scores
    }
    profile_record["stage_run_environment_provenance"] = (
        stage_run_environment_provenance
    )
    profile_record["mixed_stage_run_environment_provenance"] = (
        mixed_stage_run_environment_provenance
    )
    gate_findings = [
        {**finding, "source_stage_id": stage_id}
        for stage_id, stage_score in stage_scores.items()
        for finding in stage_score.get("gate_findings", [])
    ]
    subject = {
        "task_id": profile["task_id"],
        "workflow_id": workflow_id,
        "mode": mode,
        "topology": topology,
        "source_run_ids": [Path(ref["run_root"]).name for ref in source_refs],
    }
    subject["claim_execution_protocol_id"] = _claim_execution_protocol_id(task_package)
    score = {
        "schema_version": profile.get("contract", {}).get("score_schema_version", 1),
        "evaluation_id": eval_id,
        "evaluation_status": "complete",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "subject": subject,
        "profile": profile_record,
        "input_refs": source_refs,
        "judge_call_refs": [
            {
                "stage_id": stage_id,
                "evaluation_id": stage_scores[stage_id]["evaluation_id"],
                "calls": stage_scores[stage_id].get("judge_call_refs", []),
            }
            for stage_id in stage_scores
        ],
        "stages": stages,
        "parts": parts,
        "full_workflow_score": workflow_score,
        "validity_verdict": validity,
        "coverage": _summarize_leaf_state(stages),
        "gate_findings": gate_findings,
        "errors": [],
    }
    if diagnostic_path is not None:
        diagnostic = load_json(diagnostic_path)
        diagnostic_spec = load_json(
            evaluation_root / profile["diagnostics"]["specification"]
        )
        expected_s5_evaluation = stage_scores["S5"]["evaluation_id"]
        expected_s5_run = Path(stage_scores["S5"]["subject"]["run_root"]).name
        diagnostic_schema = diagnostic.get("diagnostic_schema_version")
        if diagnostic_schema == 6:
            claim_rows = diagnostic.get("claim_assessments", [])
            binding_path = diagnostic_path.parent / "s5_stage_binding.json"
            binding = load_json(binding_path) if binding_path.is_file() else {}
            scientific_score_weight = 0
            checks = {
                "schema_version": diagnostic_schema
                == profile["diagnostics"]["schema_version"],
                "profile_id": diagnostic.get("diagnostic_profile_id")
                == profile["diagnostics"]["profile_id"],
                "scientific_score_weight": profile["diagnostics"].get(
                    "affects_scientific_score"
                )
                is False,
                "canonical_claim_set": {row.get("claim_id") for row in claim_rows}
                == set(diagnostic_spec["required_claim_ids"]),
                "claim_statuses_final": not any(
                    row.get("criterion_status") in {"evaluation_error", "unresolved"}
                    for row in claim_rows
                ),
                "source_s5_evaluation": diagnostic.get("source_evaluation_ids")
                == [expected_s5_evaluation],
                "source_run": diagnostic.get("source_run_id") == expected_s5_run,
                "source_s5_score": binding.get("score_sha256")
                == sha256_file(stage_score_paths["S5"]),
                "binding_evaluation": binding.get("evaluation_id")
                == expected_s5_evaluation,
                "binding_diagnostic": binding.get("diagnostic_id")
                == diagnostic.get("diagnostic_id"),
                "binding_diagnostic_hash": binding.get("diagnostic_sha256")
                == sha256_file(diagnostic_path),
            }
        else:
            scientific_score_weight = diagnostic.get("scientific_score_weight")
            checks = {
                "schema_version": diagnostic_schema
                == profile["diagnostics"]["schema_version"],
                "profile_id": diagnostic.get("diagnostic_profile_id")
                == profile["diagnostics"]["profile_id"],
                "scientific_score_weight": scientific_score_weight == 0,
                "canonical_claim_set": {
                    row.get("claim_id") for row in diagnostic.get("claims", [])
                }
                == set(diagnostic_spec["required_claim_ids"]),
                "source_s5_evaluation": expected_s5_evaluation
                in diagnostic.get("source_evaluation_ids", []),
                "source_run": diagnostic.get("source_run_id") == expected_s5_run,
                "source_s5_score": diagnostic.get("source_s5_score_sha256")
                == sha256_file(stage_score_paths["S5"]),
            }
            for source, expected_hash in diagnostic.get(
                "source_evidence_hashes", {}
            ).items():
                path = Path(source)
                checks[f"source_evidence:{source}"] = (
                    path.is_file() and sha256_file(path) == expected_hash
                )
        failed = sorted(name for name, passed in checks.items() if not passed)
        if failed:
            raise ContractError(f"diagnostics binding 校验失败: {failed}")
        diagnostic_record = {
            "diagnostic_id": diagnostic["diagnostic_id"],
            "diagnostic_status": diagnostic["diagnostic_status"],
            "scientific_score_weight": scientific_score_weight,
            "path": str(diagnostic_path),
            "sha256": sha256_file(diagnostic_path),
            "binding_checks": checks,
        }
        if "diagnostic_readiness" in diagnostic:
            diagnostic_record["diagnostic_readiness"] = diagnostic[
                "diagnostic_readiness"
            ]
        if "human_review_status" in diagnostic:
            diagnostic_record["human_review_status"] = diagnostic["human_review_status"]
        score["diagnostics"] = diagnostic_record
    aggregation_audit = {
        "kind": "deterministic_workflow_aggregation",
        "workflow_id": workflow_id,
        "aggregation_version": first_profile["aggregation_version"],
        "source_stage_scores": source_refs,
        "source_digest": digest,
        "aggregation_evaluator_repository_state": aggregation_repository_state,
        "invariants": {
            "all_seven_stages_complete": True,
            "single_frozen_scoring_contract": True,
            "explicit_stage_compatibility_verified": False,
            "mixed_stage_run_environment_provenance": mixed_stage_run_environment_provenance,
            "stage_run_environment_provenance_recorded": True,
            "experimental_execution_equals_s5": (
                parts[1]["scientific_score"]
                == stage_scores["S5"]["stages"][0]["scientific_score"]
            ),
            "no_stage_suite_score": True,
        },
    }
    return write_evaluation_bundle(
        output_root,
        score,
        judge_audit=None,
        aggregation_audit=aggregation_audit,
    )
