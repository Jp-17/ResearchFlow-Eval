"""Observe or provide the frozen native Orchestra wall-clock cadence."""

from __future__ import annotations

import hashlib
import sqlite3
import json
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence


Execute = Callable[
    [Sequence[str], Path, Mapping[str, str]], subprocess.CompletedProcess[str]
]


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _execute(
    command: Sequence[str], cwd: Path, environment: Mapping[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        env=dict(environment),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _tool_uses(event: Mapping[str, Any]) -> list[dict[str, Any]]:
    message = event.get("message")
    if not isinstance(message, Mapping):
        return []
    content = message.get("content")
    if not isinstance(content, list):
        return []
    return [
        dict(item)
        for item in content
        if isinstance(item, Mapping) and item.get("type") == "tool_use"
    ]


def _rollout_turn_id(payload: Mapping[str, Any]) -> str | None:
    turn_id = payload.get("turn_id")
    if isinstance(turn_id, str):
        return turn_id
    metadata = payload.get("internal_chat_message_metadata_passthrough")
    if isinstance(metadata, Mapping) and isinstance(metadata.get("turn_id"), str):
        return str(metadata["turn_id"])
    return None


def _rollout_message_texts(payload: Mapping[str, Any]) -> list[str]:
    if payload.get("type") != "message":
        return []
    content = payload.get("content")
    if not isinstance(content, list):
        return []
    return [
        str(item["text"])
        for item in content
        if isinstance(item, Mapping)
        and item.get("type") in {"input_text", "output_text", "text"}
        and isinstance(item.get("text"), str)
    ]


def codex_heartbeat_rollout_evidence(
    codex_home: Path | None,
    thread_id: str | None,
    heartbeat: str,
) -> dict[str, Any]:
    """Prove an acknowledged queue message ran as a completed Codex turn."""

    result: dict[str, Any] = {
        "status": "failed",
        "failure_reason": None,
        "state_database": None,
        "rollout_path": None,
        "rollout_sha256": None,
        "delivered_count": 0,
        "response_count": 0,
        "completed_count": 0,
        "aborted_count": 0,
        "deliveries": [],
    }
    if codex_home is None or thread_id is None:
        result["failure_reason"] = "codex_home_or_thread_unavailable"
        return result
    home = codex_home.resolve(strict=False)
    database = home / "state_5.sqlite"
    result["state_database"] = str(database)
    if not database.is_file():
        result["failure_reason"] = "state_database_unavailable"
        return result
    try:
        connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
        row = connection.execute(
            "SELECT rollout_path FROM threads WHERE id = ?", (thread_id,)
        ).fetchone()
        connection.close()
    except sqlite3.Error as exc:
        result["failure_reason"] = f"state_database_error:{type(exc).__name__}"
        return result
    if row is None or not isinstance(row[0], str):
        result["failure_reason"] = "thread_rollout_unavailable"
        return result
    rollout = Path(row[0]).resolve(strict=False)
    result["rollout_path"] = str(rollout)
    if not rollout.is_relative_to(home) or not rollout.is_file():
        result["failure_reason"] = "thread_rollout_outside_clean_home_or_missing"
        return result

    events = []
    for line in rollout.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    result["rollout_sha256"] = hashlib.sha256(rollout.read_bytes()).hexdigest()

    deliveries = []
    for index, event in enumerate(events):
        if event.get("type") != "response_item":
            continue
        payload = event.get("payload")
        if not isinstance(payload, Mapping) or payload.get("role") != "user":
            continue
        if heartbeat not in _rollout_message_texts(payload):
            continue
        turn_id = _rollout_turn_id(payload)
        later = events[index + 1 :]
        response_observed = False
        turn_completed = False
        turn_aborted = False
        for candidate in later:
            candidate_payload = candidate.get("payload")
            if not isinstance(candidate_payload, Mapping):
                continue
            candidate_turn = _rollout_turn_id(candidate_payload)
            if turn_id is not None and candidate_turn not in {None, turn_id}:
                continue
            if (
                candidate.get("type") == "response_item"
                and candidate_payload.get("role") == "assistant"
                and _rollout_message_texts(candidate_payload)
            ):
                response_observed = True
            if (
                candidate.get("type") == "event_msg"
                and candidate_payload.get("type") == "task_complete"
            ):
                turn_completed = True
                break
            if (
                candidate.get("type") == "event_msg"
                and candidate_payload.get("type") == "turn_aborted"
            ):
                turn_aborted = True
                break
        deliveries.append(
            {
                "line": index + 1,
                "timestamp": event.get("timestamp"),
                "turn_id": turn_id,
                "response_observed": response_observed,
                "turn_completed": turn_completed,
                "turn_aborted": turn_aborted,
            }
        )

    result["deliveries"] = deliveries
    result["delivered_count"] = len(deliveries)
    result["response_count"] = len(
        [item for item in deliveries if item["response_observed"]]
    )
    result["completed_count"] = len(
        [item for item in deliveries if item["turn_completed"]]
    )
    result["aborted_count"] = len([item for item in deliveries if item["turn_aborted"]])
    result["status"] = "passed" if deliveries else "failed"
    result["failure_reason"] = None if deliveries else "heartbeat_not_in_rollout"
    return result


class CadenceController:
    """Own cadence timing, trace observation, and one fail-closed receipt."""

    def __init__(
        self,
        *,
        harness: str,
        cadence: Mapping[str, Any] | None,
        binary: str,
        telemetry_only: bool = False,
        agent_space: Path,
        operator: Path,
        environment: Mapping[str, str],
        execute: Execute = _execute,
        clock: Callable[[], float] = time.monotonic,
        launch_lock: Path | None = None,
    ) -> None:
        self.harness = harness
        self.cadence = dict(cadence) if cadence is not None else None
        self.telemetry_only = telemetry_only
        self.binary = binary
        self.agent_space = agent_space
        self.operator = operator
        self.environment = dict(environment)
        self.execute = execute
        self.clock = clock
        self.lock = threading.Lock()
        self.thread_id: str | None = None
        self.conflicting_thread_ids: list[str] = []
        self.launch_lock = launch_lock
        self.launch_lock_lost = False
        self.cron_calls: dict[str, dict[str, Any]] = {}
        self.cron_delete_calls: dict[str, dict[str, Any]] = {}
        self.claude_ticks: list[dict[str, Any]] = []
        self.tick_attempts: list[dict[str, Any]] = []
        self.finished = False
        self._receipt: dict[str, Any] | None = None
        self.started_monotonic = clock()
        self.next_planned = (
            self.started_monotonic + int(self.cadence["interval_seconds"])
            if self.cadence is not None
            else None
        )
        self.events_path = operator / "cadence-events.jsonl"

    @property
    def applicable(self) -> bool:
        return self.cadence is not None

    @property
    def observation_active(self) -> bool:
        return self.applicable or self.telemetry_only

    def _append(self, event: Mapping[str, Any]) -> None:
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        with self.events_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()

    def observe_stdout(self, line: str) -> None:
        if not self.observation_active:
            return
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return
        if not isinstance(event, dict):
            return
        with self.lock:
            if self.harness == "codex":
                if event.get("type") == "thread.started" and isinstance(
                    event.get("thread_id"), str
                ):
                    observed = event["thread_id"]
                    if self.thread_id is None:
                        self.thread_id = observed
                        self._append(
                            {
                                "event": "thread_observed",
                                "thread_id": observed,
                                "observed_at": _now_utc(),
                            }
                        )
                    elif self.thread_id != observed:
                        self.conflicting_thread_ids.append(observed)
                        self._append(
                            {
                                "event": "conflicting_thread_id",
                                "thread_id": observed,
                                "observed_at": _now_utc(),
                            }
                        )
                return

            if self.harness != "claude-code":
                return
            for tool_use in _tool_uses(event):
                name = tool_use.get("name")
                if name not in {"CronCreate", "CronDelete"}:
                    continue
                tool_id = tool_use.get("id")
                tool_input = tool_use.get("input")
                if not isinstance(tool_id, str) or not isinstance(tool_input, dict):
                    continue
                record = {
                    "tool_use_id": tool_id,
                    "input": tool_input,
                    "result": None,
                    "raw_event_type": event.get("type"),
                }
                calls = (
                    self.cron_calls if name == "CronCreate" else self.cron_delete_calls
                )
                calls[tool_id] = record
                event_name = (
                    "claude_cron_create"
                    if name == "CronCreate"
                    else "claude_cron_delete"
                )
                self._append({"event": event_name, **record})

            message = event.get("message")
            content_items = (
                message.get("content", []) if isinstance(message, dict) else []
            )
            if not isinstance(content_items, list):
                content_items = []
            for content in content_items:
                if (
                    not isinstance(content, dict)
                    or content.get("type") != "tool_result"
                ):
                    continue
                tool_id = content.get("tool_use_id")
                result = event.get("tool_use_result")
                if not isinstance(result, dict):
                    result = {}
                if tool_id in self.cron_calls:
                    self.cron_calls[tool_id]["result"] = result
                    self._append(
                        {
                            "event": "claude_cron_created",
                            "tool_use_id": tool_id,
                            "result": result,
                        }
                    )
                elif tool_id in self.cron_delete_calls:
                    self.cron_delete_calls[tool_id]["result"] = result
                    self._append(
                        {
                            "event": "claude_cron_deleted",
                            "tool_use_id": tool_id,
                            "result": result,
                        }
                    )

            heartbeat = (
                str(self.cadence["heartbeat"]) if self.cadence is not None else None
            )
            serialized = json.dumps(event, ensure_ascii=False)
            scheduled = event.get("subtype") == "scheduled"
            if (
                event.get("type") == "user"
                and (scheduled or (heartbeat is not None and heartbeat in serialized))
                and not any(
                    isinstance(item, dict) and item.get("type") == "tool_result"
                    for item in content_items
                )
            ):
                tick = {"observed_at": _now_utc(), "event_type": event.get("type")}
                self.claude_ticks.append(tick)
                self._append({"event": "claude_native_tick", **tick})

    def poll(self, now: float | None = None) -> None:
        if (
            self.applicable
            and self.harness == "codex"
            and self.launch_lock is not None
            and not self.launch_lock.is_file()
        ):
            if not self.launch_lock_lost:
                self.launch_lock_lost = True
                self._append({"event": "launch_lock_lost", "observed_at": _now_utc()})
            return
        if (
            not self.applicable
            or self.harness != "codex"
            or self.finished
            or self.next_planned is None
        ):
            return
        observed = self.clock() if now is None else now
        if observed < self.next_planned:
            return
        planned = self.next_planned
        interval = int(self.cadence["interval_seconds"])
        while self.next_planned <= observed:
            self.next_planned += interval
        heartbeat = str(self.cadence["heartbeat"])
        with self.lock:
            thread_id = self.thread_id
        record: dict[str, Any] = {
            "planned_monotonic": planned,
            "actual_monotonic": observed,
            "attempted_at": _now_utc(),
            "thread_id": thread_id,
            "prompt_sha256": hashlib.sha256(heartbeat.encode("utf-8")).hexdigest(),
            "acknowledged": False,
        }
        if thread_id is None:
            record.update(
                {"exit_status": None, "failure_reason": "thread_id_unavailable"}
            )
        else:
            command = [
                self.binary,
                "queue",
                "--thread",
                thread_id,
                "--message",
                heartbeat,
            ]
            try:
                completed = self.execute(command, self.agent_space, self.environment)
                record.update(
                    {
                        "exit_status": completed.returncode,
                        "acknowledged": completed.returncode == 0,
                        "stdout": (completed.stdout or "")[-2000:],
                        "stderr": (completed.stderr or "")[-2000:],
                    }
                )
            except (OSError, subprocess.SubprocessError) as exc:
                record.update(
                    {
                        "exit_status": None,
                        "failure_reason": f"{type(exc).__name__}: {exc}",
                    }
                )
        self.tick_attempts.append(record)
        self._append({"event": "codex_queue_tick", **record})

    def finish(self, termination: str, return_code: int | None) -> dict[str, Any]:
        self.finished = True
        if self.telemetry_only:
            ended = termination in {
                "exited",
                "timeout",
                "interrupted",
                "provider_failure",
            }
            created: dict[str, bool] = {}
            for call in self.cron_calls.values():
                tool_input = call["input"]
                result = call["result"]
                if not isinstance(result, dict) or not isinstance(
                    result.get("id"), str
                ):
                    continue
                created[result["id"]] = bool(
                    tool_input.get("durable", False) or result.get("durable", False)
                )
            deleted: set[str] = set()
            for call in self.cron_delete_calls.values():
                tool_input = call["input"]
                result = call["result"]
                for candidate in (
                    tool_input.get("id"),
                    tool_input.get("job_id"),
                    result.get("id") if isinstance(result, dict) else None,
                ):
                    if isinstance(candidate, str):
                        deleted.add(candidate)
            residual = sorted(
                job_id
                for job_id, durable in created.items()
                if durable and job_id not in deleted
            )
            checks = {
                "session_ended": ended,
                "no_durable_residual_jobs": not residual,
            }
            self._receipt = {
                "protocol_id": "native-loop-telemetry/v1",
                "applicable": False,
                "complete": all(checks.values()),
                "observed": bool(
                    self.cron_calls or self.claude_ticks or self.cron_delete_calls
                ),
                "mode": "telemetry-only",
                "checks": checks,
                "termination": termination,
                "return_code": return_code,
                "details": {
                    "cron_calls": list(self.cron_calls.values()),
                    "ticks": self.claude_ticks,
                    "deletes": list(self.cron_delete_calls.values()),
                    "residual_job_ids": residual,
                },
                "event_log": (
                    "operator/cadence-events.jsonl"
                    if self.events_path.is_file()
                    else None
                ),
                "finished_at": _now_utc(),
            }
            return self._receipt
        if not self.applicable:
            self._receipt = {"applicable": False, "complete": True}
            return self._receipt
        mode = str(self.cadence["mode"])
        heartbeat = str(self.cadence["heartbeat"])
        checks: dict[str, bool]
        details: dict[str, Any]
        if self.harness == "codex":
            raw_home = self.environment.get("CODEX_HOME")
            rollout_evidence = codex_heartbeat_rollout_evidence(
                Path(raw_home) if raw_home else None,
                self.thread_id,
                heartbeat,
            )
            required_turns = len(self.tick_attempts)
            delivered = (
                required_turns > 0
                and rollout_evidence["delivered_count"] >= required_turns
            )
            responded = (
                required_turns > 0
                and rollout_evidence["response_count"] >= required_turns
            )
            completed = (
                required_turns > 0
                and rollout_evidence["completed_count"] >= required_turns
            )
            checks = {
                "thread_observed": self.thread_id is not None,
                "heartbeat_enqueue_attempted": bool(self.tick_attempts),
                "all_ticks_acknowledged": bool(self.tick_attempts)
                and all(item["acknowledged"] for item in self.tick_attempts),
                "heartbeat_delivered_to_thread": delivered,
                "heartbeat_response_observed": responded,
                "heartbeat_turn_completed": completed,
                "heartbeat_observed": delivered and responded and completed,
                "no_conflicting_thread_ids": not self.conflicting_thread_ids,
                "launch_lock_retained": not self.launch_lock_lost,
                "sidecar_stopped": True,
            }
            details = {
                "thread_id": self.thread_id,
                "conflicting_thread_ids": self.conflicting_thread_ids,
                "ticks": self.tick_attempts,
                "rollout_evidence": rollout_evidence,
                "sidecar_process_model": "synchronous-one-shot-no-resident-child",
            }
        else:
            exact_calls = []
            for call in self.cron_calls.values():
                tool_input = call["input"]
                result = call["result"]
                exact = (
                    tool_input.get("cron") == "*/20 * * * *"
                    and tool_input.get("prompt") == heartbeat
                    and tool_input.get("recurring", True) is True
                    and tool_input.get("durable", False) is False
                    and isinstance(result, dict)
                    and isinstance(result.get("id"), str)
                    and result.get("recurring", True) is True
                    and result.get("durable", False) is False
                )
                if exact:
                    exact_calls.append(call)
            checks = {
                "native_cron_created": bool(exact_calls),
                "heartbeat_observed": bool(self.claude_ticks),
                "non_durable": bool(exact_calls),
                "session_ended": termination
                in {"exited", "timeout", "interrupted", "provider_failure"},
            }
            details = {
                "cron_calls": list(self.cron_calls.values()),
                "ticks": self.claude_ticks,
                "cleanup_basis": (
                    "CronCreate durable=false jobs are in-memory and die when the "
                    "Claude session ends (Claude Code 2.1.260 sdk-tools.d.ts)"
                ),
            }
        self._receipt = {
            "protocol_id": "native-cadence/v1",
            "applicable": True,
            "complete": all(checks.values()),
            "mode": mode,
            "interval_seconds": int(self.cadence["interval_seconds"]),
            "heartbeat_sha256": hashlib.sha256(heartbeat.encode("utf-8")).hexdigest(),
            "checks": checks,
            "termination": termination,
            "return_code": return_code,
            "details": details,
            "event_log": "operator/cadence-events.jsonl",
            "finished_at": _now_utc(),
        }
        return self._receipt

    @property
    def receipt(self) -> dict[str, Any]:
        if self._receipt is None:
            raise RuntimeError("cadence controller has not finished")
        return self._receipt


def create_cadence_controller(
    *,
    harness: str,
    condition_card: Mapping[str, Any],
    binary: str,
    agent_space: Path,
    operator: Path,
    environment: Mapping[str, str],
    execute: Execute = _execute,
    clock: Callable[[], float] = time.monotonic,
    launch_lock: Path | None = None,
) -> CadenceController:
    compatibility = condition_card.get("compatibility_policy")
    cadence = (
        compatibility.get("cadence") if isinstance(compatibility, Mapping) else None
    )
    if cadence is not None and not isinstance(cadence, Mapping):
        raise ValueError("compatibility_policy.cadence must be a mapping")
    telemetry_only = bool(
        isinstance(compatibility, Mapping)
        and compatibility.get("upstream_loop_observation") == "telemetry-only"
    )
    return CadenceController(
        harness=harness,
        cadence=cadence,
        telemetry_only=telemetry_only,
        binary=binary,
        agent_space=agent_space,
        operator=operator,
        environment=environment,
        execute=execute,
        clock=clock,
        launch_lock=launch_lock,
    )
