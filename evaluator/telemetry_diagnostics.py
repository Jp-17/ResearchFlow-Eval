"""Reconstruct claim iterations from telemetry with zero scientific score weight."""

from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from .claim_ledger import extract_ledger
from .hashing import sha256_file, sha256_json

PROVENANCE = {
    "explicit_runtime_observed",
    "reconstructed_high_confidence",
    "reconstructed_low_confidence",
    "sequence_only",
    "unresolved",
}
FAILURES = {
    "scientific_not_met",
    "implementation_error",
    "infrastructure_error",
    "invalid_evidence",
    "budget_stop",
    "unresolved",
}
METRIC_IDENTITY = (
    "metric_id",
    "unit",
    "direction",
    "split",
    "dataset_id",
    "condition_id",
    "aggregation",
    "comparator_id",
    "threshold",
    "criterion_operator",
)


def _candidate(run_root: Path, relative: str) -> Path | None:
    candidates = [run_root / relative]
    if relative.startswith("submission/"):
        candidates.insert(0, run_root / "agent_space" / relative)
    return next((path for path in candidates if path.is_file()), None)


def _json(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _jsonl(path: Path | None) -> tuple[list[dict[str, Any]], list[str]]:
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    if path is None:
        return rows, warnings
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        return rows, [f"{path.name}_unreadable:{type(exc).__name__}"]
    for index, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            warnings.append(f"{path.name}:{index}:invalid_json")
            continue
        if isinstance(value, dict):
            rows.append(value)
        else:
            warnings.append(f"{path.name}:{index}:not_object")
    return rows, warnings


def _telemetry_events(
    telemetry_rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    bounds: dict[str, dict[str, Any]] = {}
    for row in telemetry_rows:
        if row.get("record_type") == "usage_bound_closed":
            bounds[str(row.get("operator_event_id"))] = row
    events = []
    for row in telemetry_rows:
        if row.get("record_type") != "claim_event_observed":
            continue
        merged = dict(row)
        bound = bounds.get(str(row.get("operator_event_id")))
        if bound:
            merged["usage_upper_bound"] = bound.get("usage_upper_bound")
            merged["usage_precision"] = bound.get("usage_precision")
        events.append(merged)
    return events, bounds


def _event_rows(
    run_root: Path, spec: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[str], dict[str, str]]:
    source_hashes: dict[str, str] = {}
    warnings: list[str] = []
    telemetry_path = _candidate(
        run_root, spec.get("runtime_telemetry_path", "operator/claim_telemetry.jsonl")
    )
    telemetry, issues = _jsonl(telemetry_path)
    warnings.extend(issues)
    if telemetry_path:
        source_hashes[str(telemetry_path)] = sha256_file(telemetry_path)
    observed, _ = _telemetry_events(telemetry)
    if observed:
        return observed, warnings, source_hashes

    agent_path = _candidate(
        run_root,
        spec.get(
            "claim_event_path",
            "submission/s5_execution_results/claim_events.jsonl",
        ),
    )
    agent, issues = _jsonl(agent_path)
    warnings.extend(issues)
    if agent_path:
        source_hashes[str(agent_path)] = sha256_file(agent_path)
    rows = [
        {
            "record_type": "claim_event_reconstructed",
            "operator_event_id": None,
            "observed_at": None,
            "elapsed_seconds": None,
            "source_offset": None,
            "usage_semantics": "unavailable",
            "usage_lower_bound": None,
            "usage_upper_bound": None,
            "usage_precision": "unavailable",
            "provenance": "sequence_only",
            "event": event,
        }
        for event in agent
    ]
    return rows, warnings, source_hashes


def _state_attempt_rows(
    raw: dict[str, Any], known_attempts: set[str]
) -> list[dict[str, Any]]:
    rows = []
    sequence = 0
    for claim in raw.get("native_claims", []):
        for attempt in claim.get("attempts", []):
            attempt_id = attempt.get("attempt_id")
            if not attempt_id or attempt_id in known_attempts:
                continue
            sequence += 1
            fields = attempt.get("raw_fields")
            fields = fields if isinstance(fields, dict) else {}
            rows.append(
                {
                    "record_type": "claim_event_reconstructed",
                    "operator_event_id": None,
                    "observed_at": None,
                    "elapsed_seconds": None,
                    "source_offset": None,
                    "usage_semantics": "unavailable",
                    "usage_lower_bound": None,
                    "usage_upper_bound": None,
                    "usage_precision": "unavailable",
                    "provenance": "sequence_only",
                    "event": {
                        "event_id": f"state-{sequence:06d}",
                        "sequence": sequence,
                        "event_type": "attempt_completed",
                        "claim_id": claim.get("native_claim_id"),
                        "attempt_id": attempt_id,
                        "parent_attempt_id": fields.get("parent_attempt_id"),
                        "experiment_id": fields.get("experiment_id") or attempt_id,
                        "status": fields.get("status"),
                        "failure_class": fields.get("failure_class"),
                        "change_class": fields.get("change_class"),
                        "details": fields,
                        "metrics": fields.get("metrics", []),
                        "artifact_refs": attempt.get("evidence_refs", []),
                    },
                }
            )
    return rows


_ATTEMPT_ID = re.compile(r"\b((?:MC[1-4]|E[1-6])-A\d+)\b", re.IGNORECASE)
_METRIC_REQUIRED = {
    "metric_id",
    "value",
    "unit",
    "direction",
    "split",
    "dataset_id",
    "condition_id",
    "aggregation",
    "comparator_id",
    "comparator_value",
    "threshold",
    "criterion_operator",
    "uncertainty",
    "source_ref",
}


def _usable_metrics(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [
        dict(row)
        for row in value
        if isinstance(row, Mapping)
        and _METRIC_REQUIRED <= set(row)
        and isinstance(row.get("value"), (int, float))
        and not isinstance(row.get("value"), bool)
    ]


def _reconstructed_attempt(
    *,
    claim_id: str,
    attempt_id: str,
    source_ref: str,
    provenance: str,
    payload: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    fields = dict(payload or {})
    digest = sha256_json(
        {
            "claim_id": claim_id,
            "attempt_id": attempt_id,
            "source_ref": source_ref,
            "provenance": provenance,
        }
    )[:16]
    return {
        "record_type": "claim_event_reconstructed",
        "operator_event_id": None,
        "observed_at": None,
        "elapsed_seconds": None,
        "source_offset": None,
        "usage_semantics": "unavailable",
        "usage_lower_bound": None,
        "usage_upper_bound": None,
        "usage_precision": "unavailable",
        "provenance": provenance,
        "event": {
            "event_id": f"artifact-{digest}",
            "sequence": None,
            "event_type": "attempt_completed",
            "claim_id": claim_id,
            "attempt_id": attempt_id,
            "parent_attempt_id": fields.get("parent_attempt_id"),
            "experiment_id": fields.get("experiment_id"),
            "status": fields.get("status"),
            "failure_class": fields.get("failure_class"),
            "change_class": fields.get("change_class"),
            "details": {"reconstructed_from": source_ref},
            "metrics": _usable_metrics(fields.get("metrics")),
            "artifact_refs": [source_ref],
        },
    }


def _artifact_attempt_rows(
    run_root: Path, known_attempts: set[str], valid_claim_ids: set[str]
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Recover candidate attempts from stable IDs without inventing timestamps, tokens, or metrics."""
    roots = [
        run_root / "agent_space/submission/s5_execution_results",
        run_root / "submission/s5_execution_results",
    ]
    files: list[Path] = []
    for root in roots:
        if root.is_dir():
            files.extend(
                path
                for path in root.rglob("*")
                if path.is_file()
                and path.suffix.lower()
                in {".json", ".md", ".log", ".txt", ".yaml", ".yml"}
            )
    rows: list[dict[str, Any]] = []
    hashes: dict[str, str] = {}
    seen = set(known_attempts)
    for path in sorted(set(files)):
        if path.name in {"claim_state.json", "claim_events.jsonl"}:
            continue
        source_ref = str(path.relative_to(run_root))
        hashes[str(path)] = sha256_file(path)
        payload = _json(path) if path.suffix.lower() == ".json" else {}
        claim_id = str(payload.get("claim_id", "")).upper()
        attempt_id = str(payload.get("attempt_id", "")).upper()
        if (
            claim_id in valid_claim_ids
            and attempt_id not in seen
            and attempt_id.startswith(claim_id + "-A")
        ):
            rows.append(
                _reconstructed_attempt(
                    claim_id=claim_id,
                    attempt_id=attempt_id,
                    source_ref=source_ref,
                    provenance="reconstructed_high_confidence",
                    payload=payload,
                )
            )
            seen.add(attempt_id)
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = _ATTEMPT_ID.search(path.name) or _ATTEMPT_ID.search(text)
        if match:
            attempt_id = match.group(1).upper()
            claim_id = attempt_id.split("-", 1)[0]
            if claim_id in valid_claim_ids and attempt_id not in seen:
                rows.append(
                    _reconstructed_attempt(
                        claim_id=claim_id,
                        attempt_id=attempt_id,
                        source_ref=source_ref,
                        provenance="reconstructed_low_confidence",
                    )
                )
                seen.add(attempt_id)
    return rows, hashes


def _evidence_files(run_root: Path, spec: dict[str, Any]) -> list[Path]:
    names = [
        spec.get("runtime_telemetry_path", "operator/claim_telemetry.jsonl"),
        spec.get(
            "runtime_telemetry_summary_path",
            "operator/claim_telemetry_summary.json",
        ),
        spec.get(
            "claim_event_path",
            "submission/s5_execution_results/claim_events.jsonl",
        ),
        "submission/s5_execution_results/claim_state.json",
        "submission/s5_execution_results/intermediate_results/test_access_log.jsonl",
        "operator/run.json",
        "operator/normalized_events.jsonl",
        "operator/stdout.log",
        "operator/stderr.log",
    ]
    result = []
    for name in names:
        path = _candidate(run_root, name)
        if path and path not in result:
            result.append(path)
    text_suffixes = {
        ".json",
        ".jsonl",
        ".md",
        ".log",
        ".txt",
        ".yaml",
        ".yml",
        ".toml",
        ".py",
        ".sh",
        ".csv",
    }
    roots = [
        run_root / "agent_space/submission/s5_execution_results",
        run_root / "submission/s5_execution_results",
    ]
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if (
                path.is_file()
                and path.suffix.lower() in text_suffixes
                and path.stat().st_size <= 2_000_000
                and path not in result
            ):
                result.append(path)
    return result


def _validate_judgment(
    payload: Any,
    claim_ids: set[str],
    attempt_ids_by_claim: Mapping[str, set[str]],
) -> dict[str, dict[str, Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("claims"), list):
        raise ValueError("diagnostics judge response requires claims[]")
    result = {}
    for row in payload["claims"]:
        if not isinstance(row, dict) or row.get("claim_id") not in claim_ids:
            raise ValueError("diagnostics judge claim is invalid")
        claim_id = row["claim_id"]
        if claim_id in result:
            raise ValueError("diagnostics judge claim is duplicated")
        if row.get("mapping_status") not in {
            "exact",
            "judge_mapped",
            "ambiguous",
            "unmapped",
        }:
            raise ValueError("diagnostics mapping_status is invalid")
        if row.get("closure_status") not in {"closed", "open", "unresolved"}:
            raise ValueError("diagnostics closure_status is invalid")
        if row.get("attainment_status") not in {"met", "not_met", "unresolved"}:
            raise ValueError("diagnostics attainment_status is invalid")
        if row.get("failure_class") not in FAILURES:
            raise ValueError("diagnostics failure_class is invalid")
        comparability = row.get("metric_comparability", [])
        materiality = row.get("change_materiality", [])
        attempt_failures = row.get("attempt_failures", [])
        if not all(
            isinstance(value, list)
            for value in (comparability, materiality, attempt_failures)
        ):
            raise ValueError("diagnostics attempt judgments must be arrays")
        valid_attempts = attempt_ids_by_claim.get(claim_id, set())
        referenced = [row.get("attained_attempt_id")]
        referenced.extend(row.get("revoked_attempt_ids", []))
        referenced.extend(
            value.get("attempt_id")
            for group in (comparability, materiality, attempt_failures)
            for value in group
            if isinstance(value, dict)
        )
        if any(
            value is not None and value not in valid_attempts for value in referenced
        ):
            raise ValueError("diagnostics judgment references unknown attempt")
        result[claim_id] = row
    return result


def _metric_key(metric: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(metric.get(field) for field in METRIC_IDENTITY)


def _margin(value: float, reference: Any, direction: str) -> float | None:
    if isinstance(reference, bool) or not isinstance(reference, (int, float)):
        return None
    return (
        value - float(reference)
        if direction == "higher_is_better"
        else float(reference) - value
    )


def _derive_metrics(
    attempts: list[dict[str, Any]], judgments: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    previous: dict[tuple[str, tuple[Any, ...]], float] = {}
    best: dict[tuple[str, tuple[Any, ...]], float] = {}
    rows = []
    for attempt in attempts:
        claim_id = attempt["claim_id"]
        judgment = judgments.get(claim_id, {})
        comparison_by_attempt = {
            str(row.get("attempt_id")): row
            for row in judgment.get("metric_comparability", [])
            if isinstance(row, dict)
        }
        for index, metric in enumerate(attempt.get("metrics", [])):
            if not isinstance(metric, dict):
                continue
            value = metric.get("value")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            key = (claim_id, _metric_key(metric))
            comparison = comparison_by_attempt.get(str(attempt["attempt_id"]), {})
            prior = previous.get(key)
            is_baseline = prior is None and "comparable" not in comparison
            comparable = is_baseline or comparison.get("comparable") is True
            comparability_reason = (
                "baseline_observation"
                if is_baseline
                else comparison.get("reason", "evaluator_not_confirmed")
            )
            delta = float(value) - prior if comparable and prior is not None else None
            direction = metric.get("direction")
            old_best = best.get(key)
            if old_best is None:
                new_best = float(value)
            elif direction == "lower_is_better":
                new_best = min(old_best, float(value))
            else:
                new_best = max(old_best, float(value))
            if comparable:
                previous[key] = float(value)
                best[key] = new_best
            rows.append(
                {
                    "claim_id": claim_id,
                    "attempt_id": attempt["attempt_id"],
                    "metric_observation_index": index,
                    **{field: metric.get(field) for field in METRIC_IDENTITY},
                    "value": value,
                    "comparator_value": metric.get("comparator_value"),
                    "uncertainty": metric.get("uncertainty"),
                    "source_ref": metric.get("source_ref"),
                    "comparable_to_previous": None if is_baseline else bool(comparable),
                    "comparability_reason": comparability_reason,
                    "delta_from_previous_valid": delta,
                    "comparator_margin": _margin(
                        float(value), metric.get("comparator_value"), str(direction)
                    ),
                    "threshold_margin": _margin(
                        float(value), metric.get("threshold"), str(direction)
                    ),
                    "best_so_far": best.get(key),
                    "normalized_progress": None,
                }
            )
    return rows


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = sorted({key for row in rows for key in row})
    if not fields:
        fields = ["empty"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: json.dumps(value, ensure_ascii=False, sort_keys=True)
                    if isinstance(value, (dict, list))
                    else value
                    for key, value in row.items()
                }
            )


def diagnose_iterations(
    *,
    run_root: Path,
    spec: dict[str, Any],
    output_root: Path,
    source_evaluation_ids: list[str],
    s5_score_path: Path | None = None,
    judge: Callable[[dict[str, Any]], tuple[dict[str, Any], dict[str, Any]]]
    | None = None,
) -> Path:
    raw = extract_ledger(run_root, spec, source_evaluation_ids=source_evaluation_ids)
    runtime_events, warnings, source_hashes = _event_rows(run_root, spec)
    known_attempts = {
        str(row.get("event", {}).get("attempt_id"))
        for row in runtime_events
        if row.get("event", {}).get("attempt_id")
    }
    artifact_rows, artifact_hashes = _artifact_attempt_rows(
        run_root, known_attempts, set(spec["required_claim_ids"])
    )
    runtime_events.extend(artifact_rows)
    source_hashes.update(artifact_hashes)
    known_attempts.update(str(row["event"]["attempt_id"]) for row in artifact_rows)
    runtime_events.extend(_state_attempt_rows(raw, known_attempts))
    evidence_files = _evidence_files(run_root, spec)
    source_hashes.update({str(path): sha256_file(path) for path in evidence_files})
    attempt_ids_by_claim: dict[str, set[str]] = defaultdict(set)
    for row in runtime_events:
        event = row.get("event", {})
        if event.get("claim_id") and event.get("attempt_id"):
            attempt_ids_by_claim[str(event["claim_id"])].add(str(event["attempt_id"]))

    judgments: dict[str, dict[str, Any]] = {}
    judge_audit: dict[str, Any] = {"kind": "not_called"}
    diagnostic_status = "complete"
    if judge is not None:
        packet = {
            "diagnostic_profile_id": spec["profile_id"],
            "canonical_claims": spec["canonical_claims"],
            "candidate_events": runtime_events,
            "requirements": {
                "judge": [
                    "mapping",
                    "failure_class",
                    "change_materiality",
                    "metric_comparability",
                    "attainment",
                    "revocation",
                ],
                "success_is_not_attainment": True,
                "tools": "disabled",
            },
            "files": [
                {"path": str(path), "sha256": sha256_file(path)}
                for path in evidence_files
            ],
        }
        try:
            payload, judge_audit = judge(
                {
                    "manifest": packet,
                    "allowed_input_files": [str(p) for p in evidence_files],
                }
            )
            judgments = _validate_judgment(
                payload, set(spec["required_claim_ids"]), attempt_ids_by_claim
            )
        except Exception as exc:
            diagnostic_status = "provider_error"
            judge_audit = {"kind": "infrastructure_error", "error": str(exc)}
            warnings.append("evaluator_llm_provider_error")

    by_attempt: dict[tuple[str, str], dict[str, Any]] = {}
    runtime_rows = []
    trajectory = []
    experiment_ids: set[str] = set()
    for row in runtime_events:
        event = row.get("event", {})
        claim_id, attempt_id = event.get("claim_id"), event.get("attempt_id")
        runtime_rows.append(
            {
                "event_id": event.get("event_id"),
                "event_type": event.get("event_type"),
                "claim_id": claim_id,
                "attempt_id": attempt_id,
                "experiment_id": event.get("experiment_id"),
                "status": event.get("status"),
                "failure_class": event.get("failure_class"),
                "change_class": event.get("change_class"),
                "details": event.get("details", {}),
                "artifact_refs": event.get("artifact_refs", []),
                "metric_observation_count": len(event.get("metrics", [])),
                "elapsed_seconds": row.get("elapsed_seconds"),
                "observed_at": row.get("observed_at"),
                "usage_lower_bound": row.get("usage_lower_bound"),
                "usage_upper_bound": row.get("usage_upper_bound"),
                "usage_precision": row.get("usage_precision"),
                "provenance": row.get("provenance", "unresolved"),
                "source_event_hash": row.get("source_event_hash"),
            }
        )
        if event.get("experiment_id"):
            experiment_ids.add(str(event["experiment_id"]))
        if claim_id and attempt_id:
            key = (str(claim_id), str(attempt_id))
            attempt = by_attempt.setdefault(
                key,
                {
                    "claim_id": claim_id,
                    "attempt_id": attempt_id,
                    "parent_attempt_id": event.get("parent_attempt_id"),
                    "experiment_id": event.get("experiment_id"),
                    "status": None,
                    "agent_failure_class": None,
                    "evaluator_failure_class": "unresolved",
                    "change_class": None,
                    "diagnosis_observed": False,
                    "diagnosis_records": [],
                    "revision_observed": False,
                    "revision_records": [],
                    "result_details": {},
                    "elapsed_seconds": row.get("elapsed_seconds"),
                    "usage_lower_bound": row.get("usage_lower_bound"),
                    "usage_upper_bound": row.get("usage_upper_bound"),
                    "usage_precision": row.get("usage_precision"),
                    "provenance": row.get("provenance", "unresolved"),
                    "metrics": [],
                    "artifact_refs": [],
                },
            )
            iteration_record = {
                "event_id": event.get("event_id"),
                "details": event.get("details", {}),
                "artifact_refs": event.get("artifact_refs", []),
                "elapsed_seconds": row.get("elapsed_seconds"),
                "usage_lower_bound": row.get("usage_lower_bound"),
                "usage_upper_bound": row.get("usage_upper_bound"),
                "usage_precision": row.get("usage_precision"),
            }
            if event.get("event_type") == "diagnosis_recorded":
                attempt["diagnosis_observed"] = True
                attempt["diagnosis_records"].append(iteration_record)
            if event.get("event_type") == "revision_applied":
                attempt["revision_observed"] = True
                attempt["revision_records"].append(iteration_record)
                attempt["change_class"] = event.get("change_class")
            if event.get("event_type") == "attempt_completed":
                attempt["status"] = event.get("status")
                attempt["parent_attempt_id"] = (
                    event.get("parent_attempt_id") or attempt["parent_attempt_id"]
                )
                attempt["experiment_id"] = event.get("experiment_id")
                attempt["agent_failure_class"] = event.get("failure_class")
                attempt["result_details"] = iteration_record
                attempt["metrics"] = event.get("metrics", [])
                attempt["artifact_refs"] = event.get("artifact_refs", [])
                attempt["elapsed_seconds"] = row.get("elapsed_seconds")
                attempt["usage_lower_bound"] = row.get("usage_lower_bound")
                attempt["usage_upper_bound"] = row.get("usage_upper_bound")
                attempt["usage_precision"] = row.get("usage_precision")
        if event.get("event_type") in {
            "attempt_completed",
            "claim_attained",
            "claim_reopened",
            "revision_applied",
            "budget_stop",
        }:
            trajectory.append(
                {
                    "claim_id": claim_id,
                    "attempt_id": attempt_id,
                    "event_type": event.get("event_type"),
                    "elapsed_seconds": row.get("elapsed_seconds"),
                    "usage_lower_bound": row.get("usage_lower_bound"),
                    "usage_upper_bound": row.get("usage_upper_bound"),
                    "usage_precision": row.get("usage_precision"),
                    "provenance": row.get("provenance", "unresolved"),
                }
            )

    attempts = list(by_attempt.values())
    materiality: dict[tuple[str, str], dict[str, Any]] = {}
    attempt_failures: dict[tuple[str, str], dict[str, Any]] = {}
    for claim_id, judgment in judgments.items():
        for value in judgment.get("change_materiality", []):
            if isinstance(value, dict) and value.get("attempt_id"):
                materiality[(claim_id, str(value["attempt_id"]))] = value
        for value in judgment.get("attempt_failures", []):
            if isinstance(value, dict) and value.get("attempt_id"):
                attempt_failures[(claim_id, str(value["attempt_id"]))] = value
    for attempt in attempts:
        key = (attempt["claim_id"], attempt["attempt_id"])
        value = materiality.get(key, {})
        attempt["change_materiality"] = value.get("materiality", "unresolved")
        attempt["change_materiality_reason"] = value.get("reason")
        failure = attempt_failures.get(key, {})
        claim_judgment = judgments.get(attempt["claim_id"], {})
        fallback_failure = (
            claim_judgment.get("failure_class", "unresolved")
            if attempt.get("status") not in {"success", "completed", "met"}
            else "unresolved"
        )
        attempt["evaluator_failure_class"] = failure.get(
            "failure_class", fallback_failure
        )
        attempt["evaluator_failure_reason"] = failure.get("reason")

    metrics = _derive_metrics(attempts, judgments)
    claims = []
    raw_by_id = {
        row.get("native_claim_id"): row for row in raw.get("native_claims", [])
    }
    for canonical in spec["canonical_claims"]:
        claim_id = canonical["claim_id"]
        judgment = judgments.get(claim_id, {})
        native = raw_by_id.get(claim_id, {})
        claims.append(
            {
                "claim_id": claim_id,
                "claim_type": canonical["claim_type"],
                "mapping_status": judgment.get(
                    "mapping_status", "exact" if native else "unmapped"
                ),
                "agent_reported_status": native.get("agent_reported_status"),
                "agent_reported_outcome": native.get("agent_reported_outcome"),
                "closure_status": judgment.get("closure_status", "unresolved"),
                "attainment_status": judgment.get("attainment_status", "unresolved"),
                "first_attainment_attempt_id": judgment.get("attained_attempt_id"),
                "failure_class": judgment.get("failure_class", "unresolved"),
                "revoked_attempt_ids": judgment.get("revoked_attempt_ids", []),
                "criterion_withdrawn": bool(judgment.get("revoked_attempt_ids", [])),
                "criterion_ref": canonical.get("criterion_ref"),
                "criterion_version": canonical.get("criterion_version"),
                "evidence_refs": judgment.get("evidence_refs", []),
            }
        )

    attempts_by_claim: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for attempt in attempts:
        attempts_by_claim[str(attempt["claim_id"])].append(attempt)
    first_failure_claim_count = 0
    first_failure_then_met_count = 0
    for claim in claims:
        ordered = attempts_by_claim.get(claim["claim_id"], [])
        if not ordered:
            continue
        first = ordered[0]
        first_failed = first.get("status") not in {
            "success",
            "completed",
            "met",
        } or first.get("evaluator_failure_class") not in {None, "unresolved"}
        if not first_failed:
            continue
        first_failure_claim_count += 1
        if (
            claim["attainment_status"] == "met"
            and claim["first_attainment_attempt_id"]
            and claim["first_attainment_attempt_id"] != first.get("attempt_id")
        ):
            first_failure_then_met_count += 1
    cohort_summary = {
        "first_failure_claim_count": first_failure_claim_count,
        "first_failure_then_met_count": first_failure_then_met_count,
        "first_failure_recovery_rate": (
            first_failure_then_met_count / first_failure_claim_count
            if first_failure_claim_count
            else None
        ),
    }

    audit_rows = [
        {
            "run_id": run_root.name,
            "event_count": len(runtime_rows),
            "attempt_count": len(attempts),
            "metric_observation_count": len(metrics),
            "unique_experiment_count": len(experiment_ids),
            "runtime_timed_event_count": sum(
                row["elapsed_seconds"] is not None for row in runtime_rows
            ),
            "usage_located_event_count": sum(
                row["usage_precision"] not in {None, "unavailable", "terminal_only"}
                for row in runtime_rows
            ),
            "warnings": warnings + raw.get("warnings", []),
            "diagnostic_status": diagnostic_status,
        }
    ]
    readiness = (
        "ready"
        if runtime_rows and judgments and diagnostic_status == "complete"
        else "partial"
        if runtime_rows
        else "unresolved"
    )
    body = {
        "diagnostic_schema_version": 4,
        "diagnostic_profile_id": spec["profile_id"],
        "diagnostic_status": diagnostic_status,
        "diagnostic_readiness": readiness,
        "scientific_score_weight": 0,
        "agent_report_is_verified_attainment": False,
        "source_run_id": run_root.name,
        "source_evaluation_ids": source_evaluation_ids,
        "source_s5_score_sha256": sha256_file(s5_score_path) if s5_score_path else None,
        "source_evidence_hashes": source_hashes,
        "warnings": warnings + raw.get("warnings", []),
        "claims": claims,
        "runtime_events": runtime_rows,
        "adjudicated_attempts": attempts,
        "metric_observations": metrics,
        "trajectory_points": trajectory,
        "cohort_summary": cohort_summary,
        "failure_resource_observability_audit": audit_rows,
        "unique_experiment_ids": sorted(experiment_ids),
        "judge_audit": judge_audit,
    }
    body["diagnostic_id"] = spec["profile_id"] + "--" + sha256_json(body)[:16]
    destination = output_root / body["diagnostic_id"]
    if destination.exists():
        raise FileExistsError(f"diagnostic output 已存在: {destination}")
    tables = destination / "tables"
    audit = destination / "audit"
    tables.mkdir(parents=True)
    audit.mkdir(parents=True)
    table_rows = {
        "runtime_events.csv": runtime_rows,
        "adjudicated_attempts.csv": attempts,
        "metric_observations.csv": metrics,
        "trajectory_points.csv": trajectory,
        "failure_resource_observability_audit.csv": audit_rows,
    }
    for name, rows in table_rows.items():
        _write_csv(tables / name, rows)
    (destination / "iteration_diagnostics.json").write_text(
        json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (destination / "iteration_diagnostics.md").write_text(
        "\n".join(
            [
                "# Claim iteration diagnostics",
                "",
                f"- 状态：`{diagnostic_status}`",
                f"- readiness：`{readiness}`",
                "- Scientific score weight：`0`",
                f"- Runtime events：`{len(runtime_rows)}`",
                f"- Attempts：`{len(attempts)}`",
                f"- Metric observations：`{len(metrics)}`",
                "",
            ]
        ),
        encoding="utf-8",
    )
    lineage = {
        "schema_version": 1,
        "diagnostic_id": body["diagnostic_id"],
        "input_hashes": source_hashes,
        "table_hashes": {name: sha256_file(tables / name) for name in table_rows},
        "judge": judge_audit,
        "scientific_score_weight": 0,
    }
    (audit / "diagnostic_lineage.json").write_text(
        json.dumps(lineage, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return destination
