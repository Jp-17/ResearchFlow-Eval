from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .assets import asset_root
from .config import load_json, load_yaml
from .contracts import parent_groups, validate_rubric
from .errors import ContractError
from .runner import RUBRIC_FILES


def formal_scoring_blockers(profile: dict[str, Any]) -> list[str]:
    blockers = []
    judge = profile.get("judge", {})
    if profile.get("status") != "frozen":
        blockers.append("profile status is not frozen")
    if judge.get("exact_model_resolution") != "frozen":
        blockers.append("exact judge model resolution is not frozen")
    if not judge.get("exact_model_id"):
        blockers.append("exact judge model ID is missing")
    smoke = judge.get("structured_output_smoke")
    if not isinstance(smoke, dict) or not smoke.get("marker"):
        blockers.append("approved structured-output smoke is not recorded")
    return blockers


def require_formal_scoring_ready(
    task_package: Path,
    requested_model: str | None = None,
    evaluation_assets: Path | None = None,
) -> dict[str, Any]:
    profile = load_yaml(
        asset_root(task_package, evaluation_assets) / "scoring_profile.yaml"
    )
    blockers = formal_scoring_blockers(profile)
    expected_alias = profile.get("judge", {}).get("requested_model")
    if requested_model is not None and requested_model != expected_alias:
        blockers.append(
            f"requested model {requested_model!r} != frozen profile alias {expected_alias!r}"
        )
    if blockers:
        raise ContractError("formal scoring blocked: " + "; ".join(blockers))
    return profile


def _reference_path(reference: str) -> str | None:
    match = re.match(r"^(?:evaluation|runtime)/[^\s#]+", reference)
    return match.group(0) if match else None


def validate_task_package(
    task_package: Path, evaluation_assets: Path | None = None
) -> dict[str, Any]:
    evaluation_root = asset_root(task_package, evaluation_assets)
    profile = load_yaml(evaluation_root / "scoring_profile.yaml")
    gates = load_json(evaluation_root / "rubric" / "gates.json")
    known_gates = {rule["gate_id"] for rule in gates.get("rules", [])}
    if len(known_gates) != len(gates.get("rules", [])):
        raise ContractError("gate registry 含重复 gate_id")
    if any("severity" in rule for rule in gates.get("rules", [])):
        raise ContractError("authoritative gate rule 不得含 severity")

    stage_summaries = []
    all_item_ids: set[str] = set()
    observed_calls: list[str] = []
    for stage_id, filename in RUBRIC_FILES.items():
        rubric = validate_rubric(load_json(evaluation_root / "rubric" / filename))
        if rubric["stage_id"] != stage_id:
            raise ContractError(f"rubric 文件与 stage_id 不一致: {filename}")
        unknown_stage_gates = set(rubric.get("gate_refs", [])) - known_gates
        if unknown_stage_gates:
            raise ContractError(
                f"{stage_id} 引用未知 gates: {sorted(unknown_stage_gates)}"
            )
        leaf_count = 0
        for parent in rubric["parents"]:
            for leaf in parent["items"]:
                item_id = leaf["item_id"]
                if item_id in all_item_ids:
                    raise ContractError(f"跨 stage 重复 item_id: {item_id}")
                all_item_ids.add(item_id)
                leaf_count += 1
                unknown_leaf_gates = set(leaf.get("gate_refs", [])) - known_gates
                if unknown_leaf_gates:
                    raise ContractError(
                        f"{item_id} 引用未知 gates: {sorted(unknown_leaf_gates)}"
                    )
                for reference in leaf["groundtruth_refs"]:
                    path = _reference_path(reference)
                    reference_path = (
                        (evaluation_root / path.removeprefix("evaluation/"))
                        if path and path.startswith("evaluation/")
                        else (task_package / path if path else None)
                    )
                    if reference_path and not reference_path.exists():
                        raise ContractError(
                            f"{item_id} groundtruth path 不存在: {path}"
                        )
        groups = parent_groups(rubric)
        observed_calls.extend(groups)
        stage_summaries.append(
            {
                "stage_id": stage_id,
                "parents": len(rubric["parents"]),
                "leaves": leaf_count,
                "judge_calls": list(groups),
            }
        )

    expected_calls = profile["judge"]["calls"]
    if observed_calls != expected_calls:
        raise ContractError(
            f"profile judge calls 与 rubric groups 不一致: {expected_calls} != {observed_calls}"
        )
    enabled_checkers = set(profile["checkers"].get("enabled_leaf_ids", []))
    if enabled_checkers - all_item_ids:
        raise ContractError("profile enabled_leaf_ids 含未知 leaf")

    if profile.get("diagnostics", {}).get("schema_version") == 6:
        from .claim_scoring import canonical_claim_ids, rubric_claim_ids

        spec = load_json(evaluation_root / profile["diagnostics"]["specification"])
        claim_ids = canonical_claim_ids(spec)
        s5 = load_json(evaluation_root / "rubric" / RUBRIC_FILES["S5"])
        if rubric_claim_ids(s5) != claim_ids:
            raise ContractError("S5 rubric 与 diagnostics claim 清单不一致")
    blockers = formal_scoring_blockers(profile)
    return {
        "valid": True,
        "task_id": profile["task_id"],
        "profile_id": profile["profile_id"],
        "profile_status": profile["status"],
        "formal_scoring_ready": not blockers,
        "formal_scoring_blockers": blockers,
        "total_leaves": len(all_item_ids),
        "stages": stage_summaries,
        "task_specific_checkers": len(profile["checkers"].get("registry", {})),
    }
