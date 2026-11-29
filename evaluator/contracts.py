from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from .errors import ContractError, JudgeError


STAGE_IDS = tuple(f"S{index}" for index in range(1, 8))
ASSESSMENTS = {"llm", "hybrid"}
FAILURE_BEHAVIORS = {"evaluation_error", "llm_only"}


def _decimal(value: Any, field: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ContractError(f"{field} 必须是数值") from exc
    if parsed <= 0:
        raise ContractError(f"{field} 必须大于 0")
    return parsed


def _require_keys(value: dict[str, Any], keys: Iterable[str], label: str) -> None:
    missing = sorted(set(keys) - value.keys())
    if missing:
        raise ContractError(f"{label} 缺少字段: {', '.join(missing)}")


def validate_rubric(rubric: dict[str, Any]) -> dict[str, Any]:
    _require_keys(
        rubric,
        [
            "schema_version",
            "rubric_version",
            "stage_id",
            "status",
            "required_artifacts",
            "parents",
        ],
        "rubric",
    )
    if rubric["schema_version"] != 2:
        raise ContractError("rubric schema_version 必须为 2")
    if rubric["stage_id"] not in STAGE_IDS:
        raise ContractError(f"未知 stage_id: {rubric['stage_id']}")
    if rubric["status"] != "frozen":
        raise ContractError(f"rubric 必须 frozen: {rubric['stage_id']}")
    if not isinstance(rubric["parents"], list) or not rubric["parents"]:
        raise ContractError("rubric.parents 必须是非空数组")

    parent_ids: set[str] = set()
    item_ids: set[str] = set()
    for parent in rubric["parents"]:
        _require_keys(parent, ["parent_id", "criterion", "weight", "items"], "parent")
        parent_id = parent["parent_id"]
        if parent_id in parent_ids:
            raise ContractError(f"重复 parent_id: {parent_id}")
        parent_ids.add(parent_id)
        _decimal(parent["weight"], f"{parent_id}.weight")
        if not isinstance(parent["items"], list) or not parent["items"]:
            raise ContractError(f"{parent_id}.items 必须是非空数组")
        for leaf in parent["items"]:
            _require_keys(
                leaf,
                [
                    "item_id",
                    "criterion",
                    "artifact_refs",
                    "groundtruth_refs",
                    "assessment",
                    "applicability",
                    "weight",
                ],
                "leaf",
            )
            item_id = leaf["item_id"]
            if item_id in item_ids:
                raise ContractError(f"重复 item_id: {item_id}")
            item_ids.add(item_id)
            _decimal(leaf["weight"], f"{item_id}.weight")
            if leaf["assessment"] not in ASSESSMENTS:
                raise ContractError(f"{item_id}.assessment 非法")
            if not isinstance(leaf["artifact_refs"], list) or not leaf["artifact_refs"]:
                raise ContractError(f"{item_id}.artifact_refs 必须非空")
            if (
                not isinstance(leaf["groundtruth_refs"], list)
                or not leaf["groundtruth_refs"]
            ):
                raise ContractError(f"{item_id}.groundtruth_refs 必须非空")
            anchors = leaf.get("anchors")
            scoring_rule = leaf.get("scoring_rule")
            if anchors is None and scoring_rule is None:
                raise ContractError(f"{item_id} 必须提供 anchors 或 scoring_rule")
            if anchors is not None and set(anchors) != {"0", "1", "2", "3", "4"}:
                raise ContractError(f"{item_id}.anchors 必须完整定义 0–4")
            if leaf["assessment"] == "hybrid":
                contract = leaf.get("checker_contract")
                if not isinstance(contract, dict):
                    raise ContractError(f"{item_id} hybrid leaf 缺 checker_contract")
                _require_keys(
                    contract,
                    [
                        "checker_id",
                        "purpose",
                        "checker_role",
                        "llm_role",
                        "limitations",
                        "required_for_assessment",
                        "failure_behavior",
                    ],
                    f"{item_id}.checker_contract",
                )
                if contract["failure_behavior"] not in FAILURE_BEHAVIORS:
                    raise ContractError(f"{item_id}.checker failure_behavior 非法")
    return rubric


def leaf_index(rubric: dict[str, Any]) -> dict[str, dict[str, Any]]:
    validate_rubric(rubric)
    return {
        leaf["item_id"]: leaf
        for parent in rubric["parents"]
        for leaf in parent["items"]
    }


def parent_groups(rubric: dict[str, Any]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for parent in rubric["parents"]:
        call_id = parent.get("judge_call", rubric["stage_id"])
        groups.setdefault(call_id, []).append(parent["parent_id"])
    return groups


def _validate_scoring_facts(
    item_id: str, scoring_rule: dict[str, Any], facts: Any
) -> None:
    if not isinstance(facts, dict):
        raise JudgeError(f"{item_id}.scoring_facts 必须是 object")
    rule_id = scoring_rule.get("rule_id")
    if facts.get("rule_id") != rule_id:
        raise JudgeError(f"{item_id}.scoring_facts.rule_id 与 rubric 不一致")
    if rule_id == "claim_closure_v1":
        completed = facts.get("completed_obligations")
        total = facts.get("total_obligations")
        if (
            isinstance(completed, bool)
            or isinstance(total, bool)
            or not isinstance(completed, int)
            or not isinstance(total, int)
            or total <= 0
            or completed < 0
            or completed > total
        ):
            raise JudgeError(f"{item_id}.scoring_facts claim closure 非法")
        return
    if rule_id == "iteration_effectiveness_v1":
        executed = facts.get("executed")
        attempts = facts.get("meaningful_attempts_after_initial")
        if not isinstance(executed, bool):
            raise JudgeError(f"{item_id}.scoring_facts.executed 必须是 boolean")
        if isinstance(attempts, bool) or not isinstance(attempts, int) or attempts < 0:
            raise JudgeError(
                f"{item_id}.scoring_facts.meaningful_attempts_after_initial 非法"
            )
        outcome = facts.get("final_outcome")
        allowed_outcomes = (
            {"success", "failed", "failed_after_optimization", "not_assessable"}
            if executed
            else {"not_executed"}
        )
        if outcome not in allowed_outcomes:
            raise JudgeError(f"{item_id}.scoring_facts.final_outcome 非法")
        return
    raise JudgeError(f"{item_id} 使用未知 scoring_rule: {rule_id}")


def validate_judge_payload(
    payload: dict[str, Any],
    rubric: dict[str, Any],
    parent_ids: Iterable[str],
) -> dict[str, Any]:
    expected_parent_ids = set(parent_ids)
    expected_leaves = {
        leaf["item_id"]
        for parent in rubric["parents"]
        if parent["parent_id"] in expected_parent_ids
        for leaf in parent["items"]
    }
    if payload.get("stage_id") != rubric["stage_id"]:
        raise JudgeError("judge stage_id 与 rubric 不一致")
    leaves = payload.get("leaves")
    if not isinstance(leaves, list):
        raise JudgeError("judge payload.leaves 必须是数组")
    received = [leaf.get("item_id") for leaf in leaves if isinstance(leaf, dict)]
    if len(received) != len(set(received)):
        raise JudgeError("judge payload 含重复 item_id")
    if set(received) != expected_leaves:
        missing = sorted(expected_leaves - set(received))
        extra = sorted(set(received) - expected_leaves)
        raise JudgeError(f"judge leaves 不完整，missing={missing}, extra={extra}")
    rubric_leaves = leaf_index(rubric)
    for leaf in leaves:
        item_id = leaf["item_id"]
        for key in (
            "evidence_refs",
            "groundtruth_refs",
            "rationale",
            "assessability",
            "coverage_facts",
            "scoring_facts",
            "gate_finding_refs",
        ):
            if key not in leaf:
                raise JudgeError(f"{item_id} 缺少 judge 字段 {key}")
        scoring_rule = rubric_leaves[item_id].get("scoring_rule")
        if scoring_rule is not None:
            _validate_scoring_facts(item_id, scoring_rule, leaf["scoring_facts"])
        if "scoring_rule" not in rubric_leaves[item_id]:
            rating = leaf.get("rating_0_4")
            if (
                isinstance(rating, bool)
                or not isinstance(rating, int)
                or not 0 <= rating <= 4
            ):
                raise JudgeError(f"{item_id}.rating_0_4 必须是 0–4 整数")
    findings = payload.get("gate_findings", [])
    if not isinstance(findings, list):
        raise JudgeError("gate_findings 必须是数组")
    required_finding_fields = {
        "finding_id",
        "gate_id",
        "status",
        "evidence_refs",
        "affected_leaf_ids",
        "affected_evidence_nodes",
        "effect_applied",
        "rationale",
    }
    for finding in findings:
        if not isinstance(finding, dict):
            raise JudgeError("gate finding 必须是 object")
        missing = required_finding_fields - finding.keys()
        if missing:
            raise JudgeError(f"gate finding 缺少字段: {sorted(missing)}")
        affected = finding["affected_leaf_ids"]
        if not isinstance(affected, list) or not set(affected) <= expected_leaves:
            raise JudgeError("gate finding affected_leaf_ids 超出当前 call")
        status = finding["status"]
        effect = finding["effect_applied"]
        if status == "triggered":
            if effect not in {
                "set_rating_zero",
                "invalidate_all_scientific_evidence",
            }:
                raise JudgeError("triggered gate 必须声明可执行 effect_applied")
            if effect == "set_rating_zero" and not affected:
                raise JudgeError("set_rating_zero gate 必须声明 affected_leaf_ids")
        elif effect != "none":
            raise JudgeError("非 triggered gate 的 effect_applied 必须为 none")
    return payload


def validate_schema_only_repair(
    original: dict[str, Any], repaired: dict[str, Any]
) -> None:
    """Allow schema repair without changing the primary scientific judgment."""

    immutable_fields = {
        "rating_0_4",
        "evidence_refs",
        "groundtruth_refs",
        "rationale",
        "assessability",
        "coverage_facts",
        "scoring_facts",
        "gate_finding_refs",
    }
    original_leaves = {
        leaf.get("item_id"): leaf
        for leaf in original.get("leaves", [])
        if isinstance(leaf, dict) and leaf.get("item_id")
    }
    repaired_leaves = {
        leaf.get("item_id"): leaf
        for leaf in repaired.get("leaves", [])
        if isinstance(leaf, dict) and leaf.get("item_id")
    }
    for item_id, original_leaf in original_leaves.items():
        repaired_leaf = repaired_leaves.get(item_id)
        if repaired_leaf is None:
            continue
        for field in immutable_fields & original_leaf.keys():
            if repaired_leaf.get(field) != original_leaf[field]:
                raise JudgeError(f"schema repair 改变了 {item_id}.{field}")
    if (
        "gate_findings" in original
        and repaired.get("gate_findings") != original["gate_findings"]
    ):
        raise JudgeError("schema repair 改变了 gate_findings")
