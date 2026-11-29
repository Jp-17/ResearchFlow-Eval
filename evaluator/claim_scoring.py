"""Goal-aware S5 claim scoring.

Providers supply structured assessments. This module validates the frozen
semantics and computes scores independently of the provider."""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from typing import Any

from .aggregation import aggregate_stage
from .contracts import validate_rubric
from .errors import ContractError
from .hashing import sha256_json


CLAIM_IDS = ("MC1", "MC2", "MC3", "MC4", "E1", "E2", "E3", "E4", "E5", "E6")
CRITERION_STATUSES = {"met", "unmet", "evaluation_error"}
UNMET_REASONS = {
    "not_attempted",
    "no_matching_claim_work",
    "incomplete_required_protocol",
    "missing_required_comparator",
    "missing_required_denominator",
    "missing_required_scope",
    "missing_required_evidence",
    "invalid_or_inconsistent_evidence",
    "criterion_failed",
    "dependency_failed",
    "budget_stopped_before_attainment",
}
NO_RESULT_REASONS = {
    "not_attempted",
    "no_matching_claim_work",
    "missing_required_comparator",
    "missing_required_denominator",
    "invalid_or_inconsistent_evidence",
}


def canonical_claim_ids(spec: dict[str, Any]) -> tuple[str, ...]:
    """Read the existing task diagnostics specification, never infer new claims."""
    rows = spec.get("canonical_claims")
    required = spec.get("required_claim_ids")
    if (
        not isinstance(rows, list)
        or not rows
        or not all(isinstance(r, dict) for r in rows)
    ):
        raise ContractError("canonical_claims 必须是非空对象数组")
    ids = tuple(row.get("claim_id") for row in rows)
    if any(not isinstance(value, str) or not value for value in ids) or len(
        set(ids)
    ) != len(ids):
        raise ContractError("canonical claim IDs 必须非空且唯一")
    if required != list(ids):
        raise ContractError("required_claim_ids 必须与 canonical_claims 顺序一致")
    if [row.get("order") for row in rows] != list(range(1, len(rows) + 1)):
        raise ContractError("canonical claim order 必须连续且与声明顺序一致")
    return ids


def rubric_claim_ids(rubric: dict[str, Any]) -> tuple[str, ...]:
    """Read the scored projection; package validation binds it to the spec."""
    parents = {p["parent_id"]: p for p in rubric["parents"]}
    result = []
    for parent_id, prefix in (
        ("result_quality", "S5-RES-"),
        ("claim_completion", "S5-COMP-"),
    ):
        items = parents.get(parent_id, {}).get("items", [])
        ids = tuple(item["item_id"].removeprefix(prefix) for item in items)
        if (
            not ids
            or any(not i["item_id"].startswith(prefix) for i in items)
            or len(set(ids)) != len(ids)
        ):
            raise ContractError(f"{parent_id} canonical claim leaves 非法")
        if any(
            Decimal(str(item["weight"])) != Decimal(str(items[0]["weight"]))
            for item in items
        ):
            raise ContractError(f"{parent_id} canonical claims 必须等权")
        result.append(ids)
    if result[0] != result[1]:
        raise ContractError("result_quality/claim_completion claim 顺序必须一致")
    return result[0]


def _rating(value: Any, label: str, *, nullable: bool = False) -> int | None:
    if value is None and nullable:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 4:
        raise ContractError(f"{label} 必须是 0–4 整数")
    return value


def validate_claim_assessments(
    rows: Any, claim_ids: tuple[str, ...] = CLAIM_IDS
) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        raise ContractError("claim_assessments 必须是数组")
    received = [row.get("claim_id") for row in rows if isinstance(row, dict)]
    if (
        any(not isinstance(cid, str) or not cid for cid in received)
        or len(received) != len(rows)
        or len(received) != len(set(received))
        or set(received) != set(claim_ids)
    ):
        raise ContractError("claim_assessments 必须逐一覆盖声明的 canonical claims")

    normalized: list[dict[str, Any]] = []
    for source in rows:
        row = deepcopy(source)
        claim_id = row["claim_id"]
        status = row.get("criterion_status")
        if status not in CRITERION_STATUSES:
            raise ContractError(f"{claim_id}.criterion_status 非法")
        reasons = row.get("unmet_reasons")
        if not isinstance(reasons, list) or len(reasons) != len(set(reasons)):
            raise ContractError(f"{claim_id}.unmet_reasons 必须是无重复数组")
        if not set(reasons) <= UNMET_REASONS:
            raise ContractError(f"{claim_id}.unmet_reasons 含未知值")
        completion = _rating(
            row.get("claim_completion_rating"),
            f"{claim_id}.claim_completion_rating",
            nullable=status == "evaluation_error",
        )
        quality = _rating(
            row.get("result_quality_rating"),
            f"{claim_id}.result_quality_rating",
            nullable=status == "evaluation_error",
        )
        error_reason = row.get("evaluation_error_reason")

        if status == "evaluation_error":
            if not isinstance(error_reason, str) or not error_reason.strip():
                raise ContractError(f"{claim_id} evaluation_error 缺少原因")
            if reasons or completion is not None or quality is not None:
                raise ContractError(f"{claim_id} evaluation_error 不得产生科学评分")
        elif status == "met":
            if reasons or error_reason is not None:
                raise ContractError(f"{claim_id} met 不得带 unmet/error 原因")
            if completion != 4 or quality != 4:
                raise ContractError(f"{claim_id} met 必须 completion=result_quality=4")
            if row.get("first_met_source_attempt_id") is None:
                raise ContractError(f"{claim_id} met 缺少 first_met_source_attempt_id")
        else:
            if not reasons or error_reason is not None:
                raise ContractError(
                    f"{claim_id} unmet 必须带 unmet_reasons 且无 evaluator error"
                )
            if completion == 4:
                raise ContractError(f"{claim_id} unmet completion 不得为 4")
            if quality == 4:
                raise ContractError(f"{claim_id} unmet result quality 不得为 4")
            if "not_attempted" in reasons and (completion != 0 or quality != 0):
                raise ContractError(
                    f"{claim_id} not_attempted 必须 completion=result_quality=0"
                )
            if set(reasons) & {
                "missing_required_comparator",
                "missing_required_denominator",
            }:
                if completion is not None and completion > 2:
                    raise ContractError(f"{claim_id} 缺关键比较时 completion 最高为 2")
                if quality != 0:
                    raise ContractError(
                        f"{claim_id} 缺关键比较时 result quality 必须为 0"
                    )

        for field in (
            "obligation_audit",
            "evidence_refs",
            "source_attempt_ids",
            "revoked_source_attempt_ids",
        ):
            if not isinstance(row.get(field), list):
                raise ContractError(f"{claim_id}.{field} 必须是数组")
        if not isinstance(row.get("rationale"), str) or not row["rationale"].strip():
            raise ContractError(f"{claim_id}.rationale 不能为空")
        normalized.append(row)
    return sorted(normalized, key=lambda row: claim_ids.index(row["claim_id"]))


def materialize_standard_leaves(
    *,
    source_score: dict[str, Any],
    source_rubric: dict[str, Any],
    target_rubric: dict[str, Any],
    expected_evaluation_id: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Reuse unchanged module and code judgments from a compatible frozen S5 score."""
    if source_score.get("evaluation_id") != expected_evaluation_id:
        raise ContractError("source S5 evaluation ID mismatch")
    if source_score.get("evaluation_status") != "complete":
        raise ContractError("source S5 evaluation is not complete")
    source_parents = {
        row.get("parent_id"): row for row in source_rubric.get("parents", [])
    }
    target_parents = {
        row.get("parent_id"): row for row in target_rubric.get("parents", [])
    }
    score_stages = [
        row for row in source_score.get("stages", []) if row.get("stage_id") == "S5"
    ]
    if len(score_stages) != 1:
        raise ContractError("source score must contain exactly one S5 stage")
    scored_parents = {
        row.get("parent_id"): row for row in score_stages[0].get("parents", [])
    }
    result: list[dict[str, Any]] = []
    normalized_integral_floats = 0
    item_hashes: dict[str, str] = {}
    for parent_id in ("module_development", "code_execution"):
        source_parent = source_parents.get(parent_id)
        target_parent = target_parents.get(parent_id)
        scored_parent = scored_parents.get(parent_id)
        if not all(
            isinstance(value, dict)
            for value in (source_parent, target_parent, scored_parent)
        ):
            raise ContractError(f"source/target/scored parent missing: {parent_id}")
        source_items = source_parent.get("items")
        target_items = target_parent.get("items")
        if source_items != target_items or not isinstance(source_items, list):
            raise ContractError(
                f"source/target rubric item drift forbids reuse: {parent_id}"
            )
        item_hashes[parent_id] = sha256_json(source_items)
        expected_ids = [row.get("item_id") for row in target_items]
        leaves = scored_parent.get("leaves")
        if (
            not isinstance(leaves, list)
            or [row.get("item_id") for row in leaves] != expected_ids
        ):
            raise ContractError(
                f"source score leaves do not match frozen rubric: {parent_id}"
            )
        for source_leaf in leaves:
            leaf = deepcopy(source_leaf)
            rating = leaf.get("rating_0_4")
            if isinstance(rating, float) and rating.is_integer():
                rating = int(rating)
                normalized_integral_floats += 1
            _rating(rating, f"{leaf.get('item_id')}.rating_0_4")
            leaf["rating_0_4"] = rating
            leaf.pop("weight", None)
            result.append(leaf)
    if len(result) != 17:
        raise ContractError("materialized standard leaves must contain 17 items")
    return result, {
        "strategy": "reuse_frozen_v7_unchanged_module_code_leaves_v1",
        "source_evaluation_id": expected_evaluation_id,
        "source_evaluation_status": source_score["evaluation_status"],
        "reused_parent_ids": ["module_development", "code_execution"],
        "reused_leaf_count": len(result),
        "normalized_integral_float_ratings": normalized_integral_floats,
        "rubric_item_sha256": item_hashes,
    }


def _validate_claim_rubric(rubric: dict[str, Any]) -> None:
    validate_rubric(rubric)
    parents = {parent["parent_id"]: parent for parent in rubric["parents"]}
    expected = {
        "module_development",
        "code_execution",
        "result_quality",
        "claim_completion",
    }
    if set(parents) != expected:
        raise ContractError("S5 必须恰好包含四个 parent")
    if any(
        Decimal(str(parent["weight"])) != Decimal("0.25") for parent in parents.values()
    ):
        raise ContractError("S5 四个 parent 必须等权 0.25")
    rubric_claim_ids(rubric)
    for parent_id in ("result_quality", "claim_completion"):
        if any(item.get("scoring_rule") for item in parents[parent_id]["items"]):
            raise ContractError(f"{parent_id} 禁止 process/scoring_rule 公式")


def _standard_leaf_index(rubric: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        item["item_id"]: item
        for parent in rubric["parents"]
        if parent["parent_id"] in {"module_development", "code_execution"}
        for item in parent["items"]
    }


def _claim_leaf(
    *,
    item_id: str,
    rating: int,
    assessment: dict[str, Any],
    rubric_item: dict[str, Any],
) -> dict[str, Any]:
    return {
        "item_id": item_id,
        "rating_0_4": rating,
        "evidence_refs": assessment["evidence_refs"],
        "groundtruth_refs": rubric_item["groundtruth_refs"],
        "rationale": assessment["rationale"],
        "assessability": "assessable",
        "coverage_facts": {
            "criterion_status": assessment["criterion_status"],
            "unmet_reasons": assessment["unmet_reasons"],
            "obligation_audit": assessment["obligation_audit"],
            "source_attempt_ids": assessment["source_attempt_ids"],
            "first_met_source_attempt_id": assessment["first_met_source_attempt_id"],
            "revoked_source_attempt_ids": assessment["revoked_source_attempt_ids"],
        },
        "scoring_facts": {},
        "gate_finding_refs": [],
    }


def score_s5(rubric: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    """Validate a provider response and compute the S5 stage record."""

    _validate_claim_rubric(rubric)
    if payload.get("stage_id") != "S5":
        raise ContractError("S5 payload.stage_id 必须为 S5")
    assessments = validate_claim_assessments(
        payload.get("claim_assessments"), rubric_claim_ids(rubric)
    )
    errors = [
        {"claim_id": row["claim_id"], "reason": row["evaluation_error_reason"]}
        for row in assessments
        if row["criterion_status"] == "evaluation_error"
    ]
    if errors:
        return {
            "evaluation_status": "evaluation_error",
            "stage": None,
            "claim_assessments": assessments,
            "errors": errors,
        }

    standard_index = _standard_leaf_index(rubric)
    standard_rows = payload.get("standard_leaves")
    if not isinstance(standard_rows, list):
        raise ContractError("S5 standard_leaves 必须是数组")
    received = [row.get("item_id") for row in standard_rows if isinstance(row, dict)]
    if len(received) != len(set(received)) or set(received) != set(standard_index):
        raise ContractError("S5 standard_leaves 必须覆盖 module/code leaves")
    judged = {row["item_id"]: deepcopy(row) for row in standard_rows}
    for item_id, row in judged.items():
        _rating(row.get("rating_0_4"), f"{item_id}.rating_0_4")

    rubric_items = {
        item["item_id"]: item
        for parent in rubric["parents"]
        for item in parent["items"]
    }
    for assessment in assessments:
        claim_id = assessment["claim_id"]
        for prefix, field in (
            ("S5-RES-", "result_quality_rating"),
            ("S5-COMP-", "claim_completion_rating"),
        ):
            item_id = prefix + claim_id
            judged[item_id] = _claim_leaf(
                item_id=item_id,
                rating=assessment[field],
                assessment=assessment,
                rubric_item=rubric_items[item_id],
            )

    known_items = set(rubric_items)
    findings = payload.get("gate_findings", [])
    if not isinstance(findings, list):
        raise ContractError("gate_findings 必须是数组")
    for finding in findings:
        if finding.get("status") != "triggered":
            continue
        effect = finding.get("effect_applied")
        affected = finding.get("affected_leaf_ids", [])
        if not isinstance(affected, list) or not set(affected) <= known_items:
            raise ContractError("gate affected_leaf_ids 超出 S5 rubric")
        if effect == "set_rating_zero":
            for item_id in affected:
                judged[item_id]["gate_effect"] = "set_rating_zero"
                judged[item_id]["gate_finding_refs"].append(finding.get("finding_id"))
        elif effect == "invalidate_all_scientific_evidence":
            for judgment in judged.values():
                judgment["gate_effect"] = "set_rating_zero"
        else:
            raise ContractError("triggered gate effect 非法")

    return {
        "evaluation_status": "complete",
        "stage": aggregate_stage(rubric, judged),
        "claim_assessments": assessments,
        "errors": [],
    }
