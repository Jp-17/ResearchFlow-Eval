"""Record claim iteration events and bind external observations to provider usage bounds."""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

CONTRACT_VERSION = 1
PROTOCOL_ID = "claim-telemetry-contract/v1"
EVENT_TYPES = {
    "stage_started",
    "claim_started",
    "attempt_started",
    "attempt_completed",
    "diagnosis_recorded",
    "revision_applied",
    "claim_attained",
    "claim_reopened",
    "budget_stop",
    "dependency_blocked",
    "stage_finished",
}
CLAIM_EVENT_TYPES = EVENT_TYPES - {"stage_started", "stage_finished", "budget_stop"}
ATTEMPT_EVENT_TYPES = {
    "attempt_started",
    "attempt_completed",
    "diagnosis_recorded",
    "revision_applied",
    "claim_attained",
    "claim_reopened",
}
METRIC_FIELDS = {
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
FAILURE_CLASSES = {
    "scientific_not_met",
    "implementation_error",
    "infrastructure_error",
    "invalid_evidence",
    "budget_stop",
    "unresolved",
}


class ClaimTelemetryError(ValueError):
    """Invalid event or telemetry contract."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical_json(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def sha256_json(payload: Mapping[str, Any]) -> str:
    canonical = canonical_json(payload)
    return hashlib.sha256(canonical).hexdigest()


def _non_empty(value: Any, label: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ClaimTelemetryError(f"{label} must be a non-empty string")


def _number(value: Any, label: str, *, nullable: bool = True) -> None:
    if value is None and nullable:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ClaimTelemetryError(f"{label} must be numeric")
    if not math.isfinite(float(value)):
        raise ClaimTelemetryError(f"{label} must be finite")


def validate_metric(metric: Any) -> dict[str, Any]:
    if not isinstance(metric, Mapping) or set(metric) != METRIC_FIELDS:
        raise ClaimTelemetryError(
            f"metric fields must be exactly {sorted(METRIC_FIELDS)}"
        )
    result = dict(metric)
    for field in (
        "metric_id",
        "unit",
        "split",
        "dataset_id",
        "condition_id",
        "aggregation",
        "source_ref",
    ):
        _non_empty(result[field], f"metric.{field}")
    if result["direction"] not in {"higher_is_better", "lower_is_better"}:
        raise ClaimTelemetryError("metric.direction is invalid")
    if result["criterion_operator"] not in {">", ">=", "<", "<=", "=="}:
        raise ClaimTelemetryError("metric.criterion_operator is invalid")
    _number(result["value"], "metric.value", nullable=False)
    _number(result["comparator_value"], "metric.comparator_value")
    _number(result["threshold"], "metric.threshold")
    if result["comparator_id"] is not None:
        _non_empty(result["comparator_id"], "metric.comparator_id")
    uncertainty = result["uncertainty"]
    if uncertainty is not None:
        if not isinstance(uncertainty, Mapping) or set(uncertainty) != {
            "kind",
            "value",
        }:
            raise ClaimTelemetryError("metric.uncertainty must contain kind and value")
        _non_empty(uncertainty["kind"], "metric.uncertainty.kind")
        _number(uncertainty["value"], "metric.uncertainty.value", nullable=False)
    return result


def validate_event(
    event: Any, *, metric_claim_ids: set[str] | None = None
) -> dict[str, Any]:
    if not isinstance(event, Mapping):
        raise ClaimTelemetryError("event must be an object")
    result = dict(event)
    fields = {
        "contract_version",
        "protocol_id",
        "event_id",
        "sequence",
        "previous_event_hash",
        "event_hash",
        "event_type",
        "agent_reported_at",
        "stage_id",
        "claim_id",
        "attempt_id",
        "parent_attempt_id",
        "experiment_id",
        "status",
        "failure_class",
        "change_class",
        "details",
        "metrics",
        "artifact_refs",
    }
    if set(result) != fields:
        raise ClaimTelemetryError(f"event fields must be exactly {sorted(fields)}")
    if result["contract_version"] != CONTRACT_VERSION:
        raise ClaimTelemetryError("contract_version must be 1")
    if result["protocol_id"] != PROTOCOL_ID:
        raise ClaimTelemetryError("protocol_id is invalid")
    sequence = result["sequence"]
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence <= 0:
        raise ClaimTelemetryError("sequence must be a positive integer")
    if result["event_id"] != f"evt-{sequence:06d}":
        raise ClaimTelemetryError("event_id must match sequence")
    if sequence == 1:
        if result["previous_event_hash"] is not None:
            raise ClaimTelemetryError("first previous_event_hash must be null")
    else:
        _non_empty(result["previous_event_hash"], "previous_event_hash")
    if result["event_type"] not in EVENT_TYPES:
        raise ClaimTelemetryError("event_type is invalid")
    _non_empty(result["agent_reported_at"], "agent_reported_at")
    _non_empty(result["stage_id"], "stage_id")
    if result["event_type"] in CLAIM_EVENT_TYPES:
        _non_empty(result["claim_id"], "claim_id")
    if result["event_type"] in ATTEMPT_EVENT_TYPES:
        _non_empty(result["attempt_id"], "attempt_id")
    if (
        result["failure_class"] is not None
        and result["failure_class"] not in FAILURE_CLASSES
    ):
        raise ClaimTelemetryError("failure_class is invalid")
    if not isinstance(result["details"], Mapping):
        raise ClaimTelemetryError("details must be an object")
    if result["event_type"] == "diagnosis_recorded":
        _non_empty(result["details"].get("diagnosis"), "details.diagnosis")
    if result["event_type"] == "revision_applied":
        _non_empty(result["details"].get("revision"), "details.revision")
        _non_empty(result["change_class"], "change_class")
    if not isinstance(result["artifact_refs"], list) or not all(
        isinstance(value, str) and value for value in result["artifact_refs"]
    ):
        raise ClaimTelemetryError("artifact_refs must be a string array")
    if not isinstance(result["metrics"], list):
        raise ClaimTelemetryError("metrics must be an array")
    result["metrics"] = [validate_metric(value) for value in result["metrics"]]
    if (
        result["event_type"] == "attempt_completed"
        and metric_claim_ids
        and result["claim_id"] in metric_claim_ids
        and not result["metrics"]
    ):
        raise ClaimTelemetryError(
            f"attempt_completed for metric claim {result['claim_id']} requires metrics[]"
        )
    unhashed = {key: value for key, value in result.items() if key != "event_hash"}
    if result["event_hash"] != sha256_json(unhashed):
        raise ClaimTelemetryError("event_hash mismatch")
    return result


def append_claim_event(
    path: Path,
    payload: Mapping[str, Any],
    *,
    metric_claim_ids: set[str] | None = None,
    now: Callable[[], str] = utc_now,
) -> dict[str, Any]:
    """Assign sequence and hash-chain fields under a file lock, then atomically append one record."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.seek(0)
        lines = [line for line in handle.read().splitlines() if line.strip()]
        previous = None
        if lines:
            try:
                previous = validate_event(
                    json.loads(lines[-1]), metric_claim_ids=metric_claim_ids
                )
            except (json.JSONDecodeError, ClaimTelemetryError) as exc:
                raise ClaimTelemetryError(
                    "existing event stream has invalid tail"
                ) from exc
        sequence = previous["sequence"] + 1 if previous else 1
        event = {
            "contract_version": CONTRACT_VERSION,
            "protocol_id": PROTOCOL_ID,
            "event_id": f"evt-{sequence:06d}",
            "sequence": sequence,
            "previous_event_hash": previous["event_hash"] if previous else None,
            "event_hash": None,
            "event_type": payload.get("event_type"),
            "agent_reported_at": payload.get("agent_reported_at") or now(),
            "stage_id": payload.get("stage_id") or "S5",
            "claim_id": payload.get("claim_id"),
            "attempt_id": payload.get("attempt_id"),
            "parent_attempt_id": payload.get("parent_attempt_id"),
            "experiment_id": payload.get("experiment_id"),
            "status": payload.get("status"),
            "failure_class": payload.get("failure_class"),
            "change_class": payload.get("change_class"),
            "details": dict(payload.get("details") or {}),
            "metrics": list(payload.get("metrics") or []),
            "artifact_refs": list(payload.get("artifact_refs") or []),
        }
        event["event_hash"] = sha256_json(
            {key: value for key, value in event.items() if key != "event_hash"}
        )
        validated = validate_event(event, metric_claim_ids=metric_claim_ids)
        handle.seek(0, 2)
        handle.write(json.dumps(validated, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return validated


class StreamUsageDecoder(Protocol):
    semantics: str

    def observe_line(self, line: str) -> bool: ...

    def snapshot(self) -> dict[str, int] | None: ...


def _usage_values(payload: Any) -> dict[str, int] | None:
    if not isinstance(payload, Mapping):
        return None
    result: dict[str, int] = {}
    aliases = {
        "input_tokens": ("input_tokens", "input"),
        "output_tokens": ("output_tokens", "output"),
        "cached_input_tokens": ("cached_input_tokens", "cached_input"),
    }
    for field, names in aliases.items():
        value = next(
            (
                payload[name]
                for name in names
                if isinstance(payload.get(name), int)
                and not isinstance(payload.get(name), bool)
                and payload[name] >= 0
            ),
            None,
        )
        if value is not None:
            result[field] = value
    if not result:
        return None
    result["total_tokens"] = result.get("input_tokens", 0) + result.get(
        "output_tokens", 0
    )
    return result


class _UsageDecoder:
    semantics = "unavailable"

    def __init__(self) -> None:
        self._value: dict[str, int] | None = None
        self._lock = threading.Lock()

    def snapshot(self) -> dict[str, int] | None:
        with self._lock:
            return dict(self._value) if self._value is not None else None


class CodexStreamUsageDecoder(_UsageDecoder):
    semantics = "delta"

    def observe_line(self, line: str) -> bool:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return False
        if not isinstance(event, Mapping) or event.get("type") != "turn.completed":
            return False
        usage = event.get("usage")
        if not isinstance(usage, Mapping) and isinstance(event.get("turn"), Mapping):
            usage = event["turn"].get("usage")
        delta = _usage_values(usage)
        if delta is None:
            return False
        with self._lock:
            current = self._value or {}
            self._value = {
                key: current.get(key, 0) + delta.get(key, 0)
                for key in set(current) | set(delta)
            }
        return True


class ClaudeStreamUsageDecoder(_UsageDecoder):
    semantics = "terminal_only"

    def observe_line(self, line: str) -> bool:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return False
        if not isinstance(event, Mapping) or event.get("type") != "result":
            return False
        value = _usage_values(event.get("usage"))
        if value is None:
            return False
        with self._lock:
            self._value = value
        return True


class KimiStreamUsageDecoder(_UsageDecoder):
    semantics = "cumulative"

    def observe_line(self, line: str) -> bool:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return False
        value = (
            _usage_values(event.get("usage")) if isinstance(event, Mapping) else None
        )
        if value is None:
            return False
        with self._lock:
            self._value = value
        return True


class UnavailableUsageDecoder(_UsageDecoder):
    semantics = "unavailable"

    def observe_line(self, line: str) -> bool:
        return False


class ClaimTelemetryObserver:
    """Observe the event stream from the controller and record anomalies in the diagnostics receipt."""

    name = "claim_telemetry"

    def __init__(
        self,
        *,
        source_path: Path,
        output_path: Path,
        usage_decoder: StreamUsageDecoder,
        metric_claim_ids: set[str] | None = None,
        mode: str | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], str] = utc_now,
    ) -> None:
        self.source_path = source_path
        self.output_path = output_path
        self.usage_decoder = usage_decoder
        self.metric_claim_ids = metric_claim_ids or set()
        self.mode = mode
        self.monotonic = monotonic
        self.wall_clock = wall_clock
        self.started = monotonic()
        self.offset = 0
        self.prefix_hash = hashlib.sha256(b"").hexdigest()
        self.seen_ids: set[str] = set()
        self.last_sequence = 0
        self.last_event_hash: str | None = None
        self.event_count = 0
        self.stage_started_elapsed_seconds: float | None = None
        self.anomalies: list[dict[str, Any]] = []
        self.pending: list[tuple[str, dict[str, int] | None]] = []
        self.prior_poll_usage: dict[str, int] | None = (
            {
                "input_tokens": 0,
                "output_tokens": 0,
                "cached_input_tokens": 0,
                "total_tokens": 0,
            }
            if usage_decoder.semantics in {"delta", "cumulative"}
            else None
        )
        self._lock = threading.RLock()
        self.receipt: dict[str, Any] = {}
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("", encoding="utf-8")

    def _emit(self, payload: Mapping[str, Any]) -> None:
        with self.output_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()

    def _anomaly(self, kind: str, **details: Any) -> None:
        row = {"kind": kind, **details}
        self.anomalies.append(row)
        self._emit(
            {
                "record_type": "integrity_anomaly",
                "observed_at": self.wall_clock(),
                "elapsed_seconds": self.monotonic() - self.started,
                **row,
            }
        )

    def _close(self, upper: dict[str, int]) -> None:
        if self.usage_decoder.semantics == "terminal_only":
            return
        pending, self.pending = self.pending, []
        for event_id, lower in pending:
            self._emit(
                {
                    "record_type": "usage_bound_closed",
                    "operator_event_id": event_id,
                    "usage_upper_bound": upper,
                    "usage_precision": "exact" if lower == upper else "bounded",
                    "usage_semantics": self.usage_decoder.semantics,
                }
            )

    def observe_stdout(self, line: str) -> None:
        with self._lock:
            if self.usage_decoder.observe_line(line):
                upper = self.usage_decoder.snapshot()
                if upper is not None:
                    self._close(upper)

    def poll(self, now: float | None = None) -> None:
        del now
        with self._lock:
            current_usage = self.usage_decoder.snapshot()
            if not self.source_path.is_file():
                if current_usage is not None:
                    self.prior_poll_usage = current_usage
                return
            data = self.source_path.read_bytes()
            if len(data) < self.offset:
                self._anomaly("truncate", previous_offset=self.offset, size=len(data))
                return
            if hashlib.sha256(data[: self.offset]).hexdigest() != self.prefix_hash:
                self._anomaly("rewrite", verified_offset=self.offset)
                return
            appended = data[self.offset :]
            complete_length = appended.rfind(b"\n") + 1
            if complete_length <= 0:
                if not appended and current_usage is not None:
                    self.prior_poll_usage = current_usage
                return
            base = self.offset
            for raw in appended[:complete_length].splitlines(keepends=True):
                line_offset = base
                base += len(raw)
                try:
                    event = validate_event(
                        json.loads(raw), metric_claim_ids=self.metric_claim_ids
                    )
                except (json.JSONDecodeError, ClaimTelemetryError) as exc:
                    self._anomaly(
                        "invalid_event", source_offset=line_offset, error=str(exc)
                    )
                    continue
                if event["event_id"] in self.seen_ids:
                    self._anomaly("duplicate_event_id", event_id=event["event_id"])
                    continue
                if event["sequence"] != self.last_sequence + 1:
                    self._anomaly(
                        "sequence_gap",
                        expected=self.last_sequence + 1,
                        observed=event["sequence"],
                    )
                if event["previous_event_hash"] != self.last_event_hash:
                    self._anomaly(
                        "hash_chain_break",
                        event_id=event["event_id"],
                        expected=self.last_event_hash,
                        observed=event["previous_event_hash"],
                    )
                self.seen_ids.add(event["event_id"])
                self.last_sequence = event["sequence"]
                self.last_event_hash = event["event_hash"]
                self.event_count += 1
                elapsed = self.monotonic() - self.started
                if (
                    event["event_type"] == "stage_started"
                    and self.stage_started_elapsed_seconds is None
                ):
                    self.stage_started_elapsed_seconds = elapsed
                lower = self.prior_poll_usage
                operator_id = f"observed-{self.event_count:06d}"
                semantics = self.usage_decoder.semantics
                precision = (
                    "terminal_only"
                    if semantics == "terminal_only"
                    else "unavailable"
                    if semantics == "unavailable"
                    else "lower_bound"
                )
                observed_at = self.wall_clock()
                try:
                    agent_time = datetime.fromisoformat(
                        event["agent_reported_at"].replace("Z", "+00:00")
                    )
                    controller_time = datetime.fromisoformat(
                        observed_at.replace("Z", "+00:00")
                    )
                    latency = max(0.0, (controller_time - agent_time).total_seconds())
                except (TypeError, ValueError):
                    latency = None
                self._emit(
                    {
                        "record_type": "claim_event_observed",
                        "operator_event_id": operator_id,
                        "observed_at": observed_at,
                        "elapsed_seconds": elapsed,
                        "source_offset": line_offset,
                        "source_line_sha256": hashlib.sha256(raw).hexdigest(),
                        "source_event_hash": event["event_hash"],
                        "observation_latency_seconds": latency,
                        "usage_semantics": semantics,
                        "usage_lower_bound": lower,
                        "usage_upper_bound": None,
                        "usage_precision": precision,
                        "provenance": "explicit_runtime_observed",
                        "event": event,
                    }
                )
                if semantics != "unavailable":
                    self.pending.append((operator_id, lower))
            self.offset += complete_length
            self.prefix_hash = hashlib.sha256(data[: self.offset]).hexdigest()
            if complete_length == len(appended) and current_usage is not None:
                self.prior_poll_usage = current_usage

    def finish(self, termination: str, return_code: int | None) -> dict[str, Any]:
        with self._lock:
            self.poll()
            terminal = self.usage_decoder.snapshot()
            if self.usage_decoder.semantics == "terminal_only" and terminal is not None:
                pending, self.pending = self.pending, []
                for event_id, _ in pending:
                    self._emit(
                        {
                            "record_type": "usage_bound_closed",
                            "operator_event_id": event_id,
                            "usage_upper_bound": terminal,
                            "usage_precision": "terminal_only",
                            "usage_semantics": "terminal_only",
                        }
                    )
            if termination != "exited" or return_code not in {0, None}:
                self._anomaly(
                    "abnormal_termination",
                    termination=termination,
                    return_code=return_code,
                )
            self.receipt = {
                "schema_version": 1,
                "protocol_id": PROTOCOL_ID,
                "event_count": self.event_count,
                "source_bytes_observed": self.offset,
                "usage_semantics": self.usage_decoder.semantics,
                "terminal_usage": terminal,
                "integrity_status": (
                    "complete" if not self.anomalies else "attention_required"
                ),
                "anomalies": self.anomalies,
                "diagnostics_ready": bool(self.event_count) and not self.anomalies,
                "acceptance_blocking": False,
                "stage_time_origin": {
                    "source": (
                        "explicit_stage_started"
                        if self.stage_started_elapsed_seconds is not None
                        else "run_start"
                        if self.mode == "M3"
                        else "recoverable_interval_only"
                    ),
                    "elapsed_seconds": self.stage_started_elapsed_seconds,
                },
            }
            return dict(self.receipt)


class FanoutObserver:
    """Broadcast a process stream to multiple existing observers."""

    def __init__(self, observers: list[Any]) -> None:
        self.observers = observers

    def observe_stdout(self, line: str) -> None:
        for observer in self.observers:
            observer.observe_stdout(line)

    def poll(self, now: float | None = None) -> None:
        for observer in self.observers:
            observer.poll(now)

    def finish(self, termination: str, return_code: int | None) -> dict[str, Any]:
        return {
            getattr(observer, "name", observer.__class__.__name__): observer.finish(
                termination, return_code
            )
            for observer in self.observers
        }
