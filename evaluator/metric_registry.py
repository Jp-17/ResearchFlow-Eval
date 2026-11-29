"""Reconstruct metric series from completed runs for evaluator-side diagnostics."""

from __future__ import annotations

import re
from collections import defaultdict
from statistics import fmean
from typing import Any, Mapping

from .hashing import sha256_json


SERIES_FIELDS = (
    "metric_id",
    "unit",
    "direction",
    "split",
    "dataset_id",
    "aggregation",
    "comparator_id",
    "threshold",
    "criterion_operator",
    "evaluation_protocol_id",
    "protocol_condition_id",
    "comparison_arm_id",
    "scientific_factor_id",
)
REQUIRED_FIELDS = {
    "metric_id",
    "unit",
    "direction",
    "split",
    "dataset_id",
    "aggregation",
}
REVISION_CONDITION = re.compile(r"^candidate_.+_rev\d+$", re.IGNORECASE)
ASTRA_REPLICATE_CONDITION = re.compile(
    r"^(?P<arm>[^/]+)/(?P<factor>[^/]+)/seed(?P<seed>\d+)/perm(?P<permutation>\d+)$",
    re.IGNORECASE,
)


def _condition_roles(row: Mapping[str, Any]) -> dict[str, str | None]:
    condition = row.get("condition_id")
    candidate = row.get("candidate_variant_id")
    protocol = row.get("protocol_condition_id")
    if candidate:
        return {
            "candidate_variant_id": str(candidate),
            "protocol_condition_id": str(protocol) if protocol is not None else None,
            "comparison_arm_id": str(row.get("comparison_arm_id") or candidate),
            "scientific_factor_id": str(row.get("scientific_factor_id"))
            if row.get("scientific_factor_id") is not None
            else None,
            "replicate_id": str(row.get("replicate_id"))
            if row.get("replicate_id") is not None
            else None,
            "classifier": "explicit",
        }
    if isinstance(condition, str) and REVISION_CONDITION.fullmatch(condition):
        arm = re.sub(r"_rev\d+$", "", condition, flags=re.IGNORECASE)
        return {
            "candidate_variant_id": condition,
            "protocol_condition_id": arm,
            "comparison_arm_id": arm,
            "scientific_factor_id": None,
            "replicate_id": str(row.get("replicate_id"))
            if row.get("replicate_id") is not None
            else None,
            "classifier": "historical_candidate_revision",
        }
    if isinstance(condition, str):
        astra = ASTRA_REPLICATE_CONDITION.fullmatch(condition)
        if astra:
            arm = astra.group("arm")
            factor = astra.group("factor")
            return {
                "candidate_variant_id": None,
                "protocol_condition_id": f"{arm}/{factor}",
                "comparison_arm_id": arm,
                "scientific_factor_id": factor,
                "replicate_id": f"seed{astra.group('seed')}/perm{astra.group('permutation')}",
                "classifier": "arm_factor_seed_permutation",
            }
    return {
        "candidate_variant_id": None,
        "protocol_condition_id": str(condition) if condition is not None else None,
        "comparison_arm_id": str(condition) if condition is not None else None,
        "scientific_factor_id": None,
        "replicate_id": str(row.get("replicate_id"))
        if row.get("replicate_id") is not None
        else None,
        "classifier": "protocol_condition",
    }


def build_metric_registry(
    observations: list[dict[str, Any]],
    *,
    canonical_claim_by_attempt: Mapping[str, list[str]],
    ordinal_by_attempt: Mapping[str, int | None],
) -> dict[str, list[dict[str, Any]]]:
    raw: list[dict[str, Any]] = []
    point_inputs: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)

    for raw_index, source in enumerate(observations):
        row = dict(source)
        attempt_id = str(row.get("source_attempt_id") or row.get("attempt_id") or "")
        claims = sorted(set(canonical_claim_by_attempt.get(attempt_id, [])))
        roles = _condition_roles(row)
        row.update({key: value for key, value in roles.items() if key != "classifier"})
        row["condition_role_classifier"] = roles["classifier"]
        row["canonical_claim_ids"] = claims
        row["raw_observation_index"] = raw_index
        row["ordinal"] = ordinal_by_attempt.get(attempt_id)
        missing = sorted(
            field for field in REQUIRED_FIELDS if row.get(field) in {None, ""}
        )
        numeric = isinstance(row.get("value"), (int, float)) and not isinstance(
            row.get("value"), bool
        )
        if not claims or missing or not attempt_id or not numeric:
            row["mapping_status"] = "unmapped_exploratory"
            row["mapping_reason"] = {
                "claims_missing": not claims,
                "identity_fields_missing": missing,
                "attempt_missing": not attempt_id,
                "numeric_value_missing": not numeric,
            }
            row["metric_series_id"] = None
            row["metric_series_ids"] = {}
            raw.append(row)
            continue

        row["mapping_status"] = "mapped"
        row["mapping_reason"] = None
        series_ids: dict[str, str] = {}
        for claim_id in claims:
            identity = {
                "canonical_claim_id": claim_id,
                **{field: row.get(field) for field in SERIES_FIELDS},
            }
            series_id = sha256_json(identity)
            series_ids[claim_id] = series_id
            point_inputs[(claim_id, series_id, attempt_id)].append(row)
        row["metric_series_ids"] = series_ids
        row["metric_series_id"] = (
            next(iter(series_ids.values())) if len(series_ids) == 1 else None
        )
        raw.append(row)

    points: list[dict[str, Any]] = []
    for (claim_id, series_id, attempt_id), rows in point_inputs.items():
        values = [float(row["value"]) for row in rows]
        points.append(
            {
                "canonical_claim_id": claim_id,
                "metric_series_id": series_id,
                "source_attempt_id": attempt_id,
                "ordinal": ordinal_by_attempt.get(attempt_id),
                "value": round(fmean(values), 12),
                "replicate_count": len(values),
                "candidate_variant_ids": sorted(
                    {
                        row["candidate_variant_id"]
                        for row in rows
                        if row["candidate_variant_id"]
                    }
                ),
                "raw_observation_indices": [
                    row["raw_observation_index"] for row in rows
                ],
            }
        )
    points.sort(
        key=lambda row: (
            row["canonical_claim_id"],
            row["metric_series_id"],
            row["ordinal"] if row["ordinal"] is not None else 10**12,
            row["source_attempt_id"],
        )
    )

    pairs: list[dict[str, Any]] = []
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for point in points:
        grouped[(point["canonical_claim_id"], point["metric_series_id"])].append(point)
    for (claim_id, series_id), rows in sorted(grouped.items()):
        for previous, current in zip(rows, rows[1:]):
            if previous["source_attempt_id"] == current["source_attempt_id"]:
                continue
            pairs.append(
                {
                    "canonical_claim_id": claim_id,
                    "metric_series_id": series_id,
                    "previous_source_attempt_id": previous["source_attempt_id"],
                    "current_source_attempt_id": current["source_attempt_id"],
                    "previous_value": previous["value"],
                    "current_value": current["value"],
                    "delta": round(current["value"] - previous["value"], 12),
                    "previous_ordinal": previous["ordinal"],
                    "current_ordinal": current["ordinal"],
                }
            )
    return {
        "raw_observations": raw,
        "trajectory_points": points,
        "trajectory_pairs": pairs,
    }
