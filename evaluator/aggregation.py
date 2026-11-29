from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from .errors import ContractError


SIX_PLACES = Decimal("0.000001")
FOUR = Decimal(4)
HUNDRED = Decimal(100)


def _decimal(value: Any) -> Decimal:
    return Decimal(str(value))


def rounded_number(value: Decimal) -> float:
    return float(value.quantize(SIX_PLACES, rounding=ROUND_HALF_UP))


def rating_from_scoring_rule(rule: dict[str, Any], facts: dict[str, Any]) -> Decimal:
    rule_id = rule.get("rule_id")
    if rule_id == "claim_closure_v1":
        completed = _decimal(facts.get("completed_obligations", 0))
        total = _decimal(facts.get("total_obligations", 0))
        if total <= 0 or completed < 0 or completed > total:
            raise ContractError("claim_closure_v1 facts 非法")
        return FOUR * completed / total
    if rule_id == "iteration_effectiveness_v1":
        if not facts.get("executed", False):
            return Decimal(0)
        cap = int(rule.get("meaningful_attempt_cap", 3))
        attempts = min(
            max(int(facts.get("meaningful_attempts_after_initial", 0)), 0), cap
        )
        outcome = facts.get("final_outcome")
        if outcome == "success":
            return FOUR - Decimal(attempts) / Decimal(cap)
        if outcome in {"failed", "failed_after_optimization", "not_assessable"}:
            return Decimal(1 + attempts)
        raise ContractError("iteration_effectiveness_v1 final_outcome 非法")
    raise ContractError(f"未知 scoring_rule: {rule_id}")


def aggregate_stage(
    rubric: dict[str, Any],
    judged_leaves: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    parent_records: list[dict[str, Any]] = []
    stage_weighted = Decimal(0)
    stage_weight = Decimal(0)

    for parent in rubric["parents"]:
        leaf_records: list[dict[str, Any]] = []
        weighted = Decimal(0)
        total_weight = Decimal(0)
        for leaf in parent["items"]:
            item_id = leaf["item_id"]
            judgment = dict(judged_leaves[item_id])
            if judgment.get("gate_effect") == "set_rating_zero":
                rating = Decimal(0)
            elif "scoring_rule" in leaf:
                rating = rating_from_scoring_rule(
                    leaf["scoring_rule"], judgment.get("scoring_facts", {})
                )
            else:
                rating = _decimal(judgment["rating_0_4"])
            if rating < 0 or rating > 4:
                raise ContractError(f"{item_id} rating 超出 0–4")
            weight = _decimal(leaf["weight"])
            weighted += weight * rating / FOUR
            total_weight += weight
            judgment["weight"] = leaf["weight"]
            judgment["rating_0_4"] = rounded_number(rating)
            leaf_records.append(judgment)
        parent_score = HUNDRED * weighted / total_weight
        parent_weight = _decimal(parent["weight"])
        stage_weighted += parent_weight * parent_score
        stage_weight += parent_weight
        parent_records.append(
            {
                "parent_id": parent["parent_id"],
                "weight": parent["weight"],
                "scientific_score": rounded_number(parent_score),
                "leaves": leaf_records,
            }
        )

    stage_score = stage_weighted / stage_weight
    return {
        "stage_id": rubric["stage_id"],
        "scientific_score": rounded_number(stage_score),
        "parents": parent_records,
    }


def aggregate_workflow(
    stages: list[dict[str, Any]], profile: dict[str, Any]
) -> tuple[list[dict[str, Any]], float]:
    by_stage = {
        stage["stage_id"]: _decimal(stage["scientific_score"]) for stage in stages
    }
    expected = {f"S{index}" for index in range(1, 8)}
    if set(by_stage) != expected:
        raise ContractError("workflow 聚合要求 S1–S7 全部成功出分")

    part_records: list[dict[str, Any]] = []
    overall = Decimal(0)
    overall_weight = Decimal(0)
    for part in profile["aggregation"]["parts"]:
        weighted = Decimal(0)
        weight_total = Decimal(0)
        for stage_id, weight_value in part["stage_weights"].items():
            weight = _decimal(weight_value)
            weighted += by_stage[stage_id] * weight
            weight_total += weight
        part_score = weighted / weight_total
        overall_part_weight = _decimal(part["overall_weight"])
        overall += part_score * overall_part_weight
        overall_weight += overall_part_weight
        part_records.append(
            {
                "part_id": part["part_id"],
                "weight": part["overall_weight"],
                "scientific_score": rounded_number(part_score),
            }
        )
    return part_records, rounded_number(overall / overall_weight)
