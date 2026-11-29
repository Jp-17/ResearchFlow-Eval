"""Closed, auditable normalization of legacy claim state."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping


CLAIM_ALIASES = {
    "terminal_status": "claim_execution_status",
    "status": "claim_execution_status",
    "scientific_outcome": "claim_outcome",
    "outcome": "claim_outcome",
    "best_attempt": "best_attempt_id",
}
ATTEMPT_ALIASES = {"id": "attempt_id"}


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _canonical_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")


def _alias(
    record: dict[str, Any],
    source: str,
    target: str,
    label: str,
    actions: list[str],
    errors: list[str],
) -> None:
    if source not in record:
        return
    source_value = record[source]
    if target in record and record[target] != source_value:
        errors.append(f"{label}.{source} conflicts with {target}")
        return
    if target not in record:
        record[target] = source_value
        actions.append(f"{label}: {source} -> {target}")
    record.pop(source, None)


def normalize_claim_state_v2(
    ledger_path: Path,
    build: Mapping[str, Any],
) -> dict[str, Any]:
    """Return a derived canonical view; never write to ``ledger_path``."""

    actions: list[str] = []
    errors: list[str] = []
    try:
        raw_bytes = ledger_path.read_bytes()
    except OSError as exc:
        return {
            "state": None,
            "raw_sha256": None,
            "normalized_sha256": None,
            "actions": [],
            "errors": [f"cannot read ledger: {exc}"],
        }
    raw_sha256 = _sha256_bytes(raw_bytes)
    try:
        raw = json.loads(raw_bytes)
    except json.JSONDecodeError as exc:
        return {
            "state": None,
            "raw_sha256": raw_sha256,
            "normalized_sha256": None,
            "actions": [],
            "errors": [f"ledger is invalid JSON: {exc}"],
        }
    if not isinstance(raw, dict):
        return {
            "state": None,
            "raw_sha256": raw_sha256,
            "normalized_sha256": None,
            "actions": [],
            "errors": ["ledger root must be an object"],
        }

    state = copy.deepcopy(raw)
    schema_version = state.get("schema_version")
    if schema_version is None:
        state["schema_version"] = 2
        actions.append("root: inject schema_version=2")
    elif schema_version != 2:
        errors.append(f"explicit schema_version must be 2, observed {schema_version}")

    build_mode = build.get("evaluation_mode")
    if "evaluation_mode" not in state:
        state["evaluation_mode"] = build_mode
        actions.append("root: inject evaluation_mode from build")
    elif state["evaluation_mode"] != build_mode:
        errors.append("explicit evaluation_mode conflicts with build")

    build_treatment = build.get("claim_optimization_loop_treatment")
    if "claim_optimization_treatment" not in state:
        state["claim_optimization_treatment"] = build_treatment
        actions.append("root: inject claim_optimization_treatment from build")
    elif state["claim_optimization_treatment"] != build_treatment:
        errors.append("explicit claim_optimization_treatment conflicts with build")

    claims = state.get("claims")
    if isinstance(claims, dict):
        normalized_claims: list[Any] = []
        for key, value in claims.items():
            if not isinstance(value, dict):
                errors.append(f"claims object entry {key} must be an object")
                normalized_claims.append(value)
                continue
            claim = copy.deepcopy(value)
            if "claim_id" in claim and str(claim["claim_id"]) != str(key):
                errors.append(
                    f"claims object key {key} conflicts with claim_id {claim['claim_id']}"
                )
            elif "claim_id" not in claim:
                claim["claim_id"] = str(key)
                actions.append(f"claims.{key}: inject claim_id from object key")
            normalized_claims.append(claim)
        state["claims"] = normalized_claims
        actions.append("root: claims object -> claims list")
        claims = normalized_claims

    if isinstance(claims, list):
        for index, value in enumerate(claims):
            if not isinstance(value, dict):
                continue
            label = f"claims[{index}]"
            for source, target in CLAIM_ALIASES.items():
                _alias(value, source, target, label, actions, errors)
            attempts = value.get("attempts")
            if not isinstance(attempts, list):
                continue
            for attempt_index, attempt in enumerate(attempts):
                if not isinstance(attempt, dict):
                    continue
                attempt_label = f"{label}.attempts[{attempt_index}]"
                for source, target in ATTEMPT_ALIASES.items():
                    _alias(attempt, source, target, attempt_label, actions, errors)
                if "result_ref" in attempt:
                    result_ref = attempt["result_ref"]
                    if "artifact_refs" in attempt and attempt["artifact_refs"] != [
                        result_ref
                    ]:
                        errors.append(
                            f"{attempt_label}.result_ref conflicts with artifact_refs"
                        )
                    elif "artifact_refs" not in attempt:
                        attempt["artifact_refs"] = [result_ref]
                        actions.append(
                            f"{attempt_label}: result_ref -> artifact_refs[]"
                        )
                    attempt.pop("result_ref", None)

    normalized_sha256 = (
        raw_sha256 if not actions else _sha256_bytes(_canonical_bytes(state))
    )
    return {
        "state": state,
        "raw_sha256": raw_sha256,
        "normalized_sha256": normalized_sha256,
        "actions": actions,
        "errors": errors,
    }
