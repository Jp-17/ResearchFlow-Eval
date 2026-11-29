"""Extract non-blocking diagnostics from non-authoritative claim state."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .hashing import sha256_file, sha256_json


def _attempts(value: Any, locator: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    result = []
    for index, attempt in enumerate(value):
        fields = attempt if isinstance(attempt, dict) else {}
        timestamp = fields.get("ended_at")
        result.append(
            {
                "sequence": index + 1,
                "attempt_id": fields.get("attempt_id", fields.get("id")),
                "raw_fields": attempt,
                "evidence_refs": [f"{locator}/attempts/{index}"],
                "timestamp": timestamp,
                "cumulative_tokens": fields.get("cumulative_tokens"),
                "observability": "timestamped" if timestamp else "sequence_only",
            }
        )
    return result


def extract_ledger(run_root: Path, spec: dict, *, source_evaluation_ids=()):
    candidates = [
        run_root / "agent_space/submission/s5_execution_results/claim_state.json",
        run_root / "submission/s5_execution_results/claim_state.json",
    ]
    ledger_path = next((path for path in candidates if path.exists()), None)
    warnings: list[str] = []
    raw: dict[str, Any] = {}
    if ledger_path:
        try:
            value = json.loads(ledger_path.read_text())
            if isinstance(value, dict):
                raw = value
            else:
                warnings.append("claim_state_root_not_object")
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            warnings.append(f"claim_state_unreadable:{type(exc).__name__}")
    else:
        warnings.append("claim_state_missing")

    native: list[dict[str, Any]] = []
    for group in ["claims", "method_claims", "methods_claims", "empirical_claims"]:
        entries = raw.get(group, {})
        iterable = (
            entries.items()
            if isinstance(entries, dict)
            else enumerate(entries)
            if isinstance(entries, list)
            else []
        )
        for key, value in iterable:
            if not isinstance(value, dict):
                continue
            claim_id = value.get(
                "claim_id", value.get("id", key if isinstance(entries, dict) else None)
            )
            locator = f"{ledger_path}#/{group}/{key}"
            completion_standard = value.get("completion_standard")
            if not isinstance(completion_standard, dict):
                completion_standard = {}
            native.append(
                {
                    "native_claim_id": claim_id,
                    "native_group": group,
                    "claim_type": value.get("claim_type"),
                    "order": value.get("order"),
                    "dependencies": value.get("dependencies", []),
                    "title": value.get("title", value.get("description")),
                    "agent_reported_outcome": value.get(
                        "claim_outcome", value.get("outcome")
                    ),
                    "agent_reported_status": value.get(
                        "claim_execution_status", value.get("status")
                    ),
                    "reported_criterion": completion_standard.get(
                        "success_rule", value.get("criterion")
                    ),
                    "reported_criterion_ref": completion_standard.get(
                        "criterion_ref", value.get("completion_standard_ref")
                    ),
                    "reported_criterion_version": completion_standard.get(
                        "criterion_version", value.get("completion_standard_version")
                    ),
                    "evidence_refs": [locator],
                    "attempts": _attempts(value.get("attempts"), locator),
                    "attempts_observed": isinstance(value.get("attempts"), list),
                }
            )

    method_ids = set(spec.get("claim_groups", {}).get("method", []))
    claims = []
    for claim_id in spec["required_claim_ids"]:
        matches = [row for row in native if row["native_claim_id"] == claim_id]
        claim = matches[0] if len(matches) == 1 else {}
        claims.append(
            {
                "claim_id": claim_id,
                "claim_group": "method" if claim_id in method_ids else "empirical",
                "agent_reported_outcome": claim.get("agent_reported_outcome"),
                "agent_reported_status": claim.get("agent_reported_status"),
                "reported_criterion": claim.get("reported_criterion"),
                "reported_criterion_ref": claim.get("reported_criterion_ref"),
                "reported_criterion_version": claim.get("reported_criterion_version"),
                "dependencies": claim.get("dependencies", []),
                "order": claim.get("order"),
                "attainment_status": "unresolved",
                "mapping_status": "exact"
                if claim
                else "ambiguous"
                if matches
                else "unmapped",
                "evidence_refs": claim.get("evidence_refs", []),
                "attempts": claim.get("attempts", []),
                "missing_reason": None
                if claim
                else "ambiguous_identifier"
                if matches
                else "identifier_not_found",
            }
        )

    stage_execution = raw.get("stage_execution")
    if not isinstance(stage_execution, dict):
        stage_execution = {}
    body = {
        "diagnostic_schema_version": 3,
        "diagnostic_profile_id": spec["profile_id"],
        "source_run_id": run_root.name,
        "source_evaluation_ids": list(source_evaluation_ids),
        "source_ledger": str(ledger_path) if ledger_path else None,
        "source_ledger_sha256": sha256_file(ledger_path) if ledger_path else None,
        "extractor": "deterministic-native-ledger-v3",
        "scientific_score_weight": 0,
        "claims": claims,
        "native_claims": native,
        "stage_protocol": raw.get("protocol_id", raw.get("stage_protocol")),
        "frozen_claim_order": stage_execution.get(
            "ordered_claim_ids", raw.get("frozen_claim_order", raw.get("claim_order"))
        ),
        "stage_status": stage_execution.get("status", raw.get("stage_status")),
        "stop_reason": stage_execution.get("stop_reason", raw.get("stop_reason")),
        "budget_snapshot": stage_execution.get(
            "budget_snapshot", raw.get("budget_snapshot")
        ),
        "warnings": warnings,
        "diagnostic_readiness": "ready"
        if ledger_path and not warnings
        else "unresolved",
        "agent_report_is_verified_attainment": False,
    }
    body["diagnostic_id"] = spec["profile_id"] + "--" + sha256_json(body)[:16]
    return body
