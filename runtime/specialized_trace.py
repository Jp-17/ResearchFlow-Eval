"""Post-lifecycle trace capture for WP6 specialized systems."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping

from evaluator.hashing import sha256_file, sha256_json


ACPX_TRACE_PROTOCOL = "wp6-acpx-redacted-trace/v1"
DS_TRACE_PROTOCOL = "wp6-deepscientist-native-trace-index/v1"
ACPX_TRACE_LIMITS = {
    "max_files": 10_000,
    "max_bytes": 1024**3,
    "max_single_file_bytes": 64 * 1024**2,
}
_SENSITIVE_KEYS = {
    "access_token",
    "refresh_token",
    "api_key",
    "api-key",
    "auth_token",
    "authorization",
    "password",
    "secret",
}
_BEARER = re.compile(r"(?i)\bBearer[ \t]+[A-Za-z0-9._~+/=-]{8,}")
_URL_CREDENTIALS = re.compile(r"(?i)(https?://)[^/@\s:]+:[^/@\s]+@")


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _redact_text(value: str, redaction_values: tuple[str, ...]) -> str:
    rendered = value
    for secret in redaction_values:
        rendered = rendered.replace(secret, "[REDACTED]")
    rendered = _BEARER.sub("Bearer [REDACTED]", rendered)
    return _URL_CREDENTIALS.sub(r"\1[REDACTED]@", rendered)


def _redact(value: Any, redaction_values: tuple[str, ...], key: str = "") -> Any:
    if key.lower() in _SENSITIVE_KEYS and value not in (None, ""):
        return "[REDACTED]"
    if isinstance(value, Mapping):
        return {
            _redact_text(str(item_key), redaction_values): _redact(
                item, redaction_values, str(item_key)
            )
            for item_key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item, redaction_values) for item in value]
    if isinstance(value, str):
        return _redact_text(value, redaction_values)
    return value


def _message_counts(messages: list[Any]) -> dict[str, int]:
    counts = {
        "user_messages": 0,
        "agent_messages": 0,
        "tool_uses": 0,
        "tool_results": 0,
    }

    def visit(value: Any) -> None:
        if isinstance(value, Mapping):
            if "User" in value:
                counts["user_messages"] += 1
            if "Agent" in value:
                counts["agent_messages"] += 1
            if "ToolUse" in value:
                counts["tool_uses"] += 1
            tool_results = value.get("tool_results")
            if isinstance(tool_results, Mapping):
                counts["tool_results"] += len(tool_results)
            for item in value.values():
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    visit(messages)
    return counts


def capture_acpx_trace(
    *,
    home: Path,
    operator: Path,
    redaction_values: Iterable[str],
) -> dict[str, Any]:
    """Capture redacted ACP messages before the ephemeral HOME is removed."""

    session_root = home / ".acpx" / "sessions"
    transcript_root = operator / "acpx_transcripts"
    transcript_root.mkdir(parents=True, exist_ok=True)
    secrets = tuple(
        sorted(
            {item for item in redaction_values if isinstance(item, str) and item},
            key=len,
            reverse=True,
        )
    )
    sessions: list[dict[str, Any]] = []
    incomplete: list[str] = []
    total_bytes = 0
    candidates = (
        [
            path
            for path in sorted(session_root.glob("*.json"))
            if path.name != "index.json"
        ]
        if session_root.is_dir()
        else []
    )
    if not session_root.is_dir():
        incomplete.append("session_root_missing")
    if len(candidates) > ACPX_TRACE_LIMITS["max_files"]:
        incomplete.append("max_files_exceeded")
        candidates = candidates[: ACPX_TRACE_LIMITS["max_files"]]

    for index, source in enumerate(candidates, start=1):
        size = source.stat().st_size
        total_bytes += size
        entry: dict[str, Any] = {
            "source_path": f"home/.acpx/sessions/{source.name}",
            "source_size": size,
            "source_sha256": sha256_file(source),
            "capture_complete": False,
        }
        if size > ACPX_TRACE_LIMITS["max_single_file_bytes"]:
            incomplete.append(f"max_single_file_bytes_exceeded:{source.name}")
            sessions.append(entry)
            continue
        if total_bytes > ACPX_TRACE_LIMITS["max_bytes"]:
            incomplete.append("max_bytes_exceeded")
            sessions.append(entry)
            continue
        try:
            value = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            incomplete.append(f"unreadable_session:{source.name}")
            sessions.append(entry)
            continue
        if not isinstance(value, Mapping) or not isinstance(
            value.get("messages"), list
        ):
            incomplete.append(f"invalid_session:{source.name}")
            sessions.append(entry)
            continue
        messages = list(value["messages"])
        safe_stem = (
            re.sub(r"[^A-Za-z0-9._-]+", "-", source.stem).strip("-") or "session"
        )
        transcript = transcript_root / f"{index:04d}-{safe_stem}.ndjson"
        records = [
            {
                "record_type": "session",
                "source_path": entry["source_path"],
                "schema": value.get("schema"),
                "acpx_record_id": value.get("acpx_record_id"),
                "acp_session_id": value.get("acp_session_id"),
                "created_at": value.get("created_at"),
                "last_used_at": value.get("last_used_at"),
                "last_prompt_at": value.get("last_prompt_at"),
                "closed": value.get("closed"),
                "closed_at": value.get("closed_at"),
                "last_seq": value.get("last_seq"),
                "last_agent_exit_code": value.get("last_agent_exit_code"),
                "last_agent_exit_signal": value.get("last_agent_exit_signal"),
                "last_agent_disconnect_reason": value.get(
                    "last_agent_disconnect_reason"
                ),
                "model_id": (
                    value.get("acpx", {}).get("current_model_id")
                    if isinstance(value.get("acpx"), Mapping)
                    else None
                ),
                "cumulative_token_usage": value.get("cumulative_token_usage"),
                "request_count": len(value.get("request_token_usage", {}))
                if isinstance(value.get("request_token_usage"), Mapping)
                else None,
            }
        ]
        records.extend(
            {
                "record_type": "message",
                "sequence": sequence,
                "message": _redact(message, secrets),
            }
            for sequence, message in enumerate(messages, start=1)
        )
        transcript.write_text(
            "".join(
                json.dumps(
                    record, ensure_ascii=False, separators=(",", ":"), sort_keys=True
                )
                + "\n"
                for record in records
            ),
            encoding="utf-8",
        )
        counts = _message_counts(messages)
        entry.update(
            {
                "transcript_path": transcript.relative_to(operator).as_posix(),
                "transcript_size": transcript.stat().st_size,
                "transcript_sha256": sha256_file(transcript),
                "created_at": value.get("created_at"),
                "last_activity_at": value.get("last_used_at")
                or value.get("updated_at"),
                "last_prompt_at": value.get("last_prompt_at"),
                "model_id": records[0]["model_id"],
                "request_count": records[0]["request_count"],
                "last_seq": value.get("last_seq"),
                **counts,
                "capture_complete": True,
            }
        )
        sessions.append(entry)

    capture_complete = (
        bool(sessions)
        and not incomplete
        and all(item["capture_complete"] for item in sessions)
    )
    manifest: dict[str, Any] = {
        "protocol_id": ACPX_TRACE_PROTOCOL,
        "capture_complete": capture_complete,
        "raw_sessions_retained": False,
        "redaction_policy": "exact-runtime-secrets-and-structured-auth/v1",
        "capture_limits": dict(ACPX_TRACE_LIMITS),
        "source_file_count": len(candidates),
        "source_bytes": total_bytes,
        "sessions": sessions,
        "incomplete_reasons": sorted(set(incomplete)),
    }
    manifest["sha256"] = sha256_json(manifest)
    _write_json(operator / "acpx_transcript_manifest.json", manifest)
    summary = {
        "protocol_id": "wp6-acpx-trace-summary/v1",
        "capture_complete": capture_complete,
        "session_count": len(sessions),
        "request_count": sum(item.get("request_count") or 0 for item in sessions),
        "message_count": sum(
            item.get("user_messages", 0) + item.get("agent_messages", 0)
            for item in sessions
        ),
        "tool_use_count": sum(item.get("tool_uses", 0) for item in sessions),
        "first_activity_at": min(
            (item["created_at"] for item in sessions if item.get("created_at")),
            default=None,
        ),
        "last_activity_at": max(
            (
                item["last_activity_at"]
                for item in sessions
                if item.get("last_activity_at")
            ),
            default=None,
        ),
        "manifest_sha256": manifest["sha256"],
        "incomplete_reasons": manifest["incomplete_reasons"],
    }
    summary["sha256"] = sha256_json(summary)
    _write_json(operator / "acpx_trace_summary.json", summary)
    return manifest


def _json_or_empty(path: Path) -> Mapping[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, Mapping) else {}


def _stdout_counts(path: Path) -> dict[str, int]:
    counts = {
        "stdout_event_count": 0,
        "response_event_count": 0,
        "tool_call_event_count": 0,
        "tool_result_event_count": 0,
    }
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return counts
    for line in lines:
        if not line:
            continue
        counts["stdout_event_count"] += 1
        try:
            value = json.loads(line)
            if isinstance(value, Mapping) and isinstance(value.get("line"), str):
                value = json.loads(value["line"])
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(value, Mapping):
            continue
        event_type = str(value.get("type", ""))
        item = value.get("item")
        item_type = str(item.get("type", "")) if isinstance(item, Mapping) else ""
        if "agent_message" in (event_type, item_type):
            counts["response_event_count"] += 1
        if "tool_call" in event_type or item_type in {"function_call", "tool_call"}:
            counts["tool_call_event_count"] += 1
        if "tool_result" in event_type or item_type in {
            "function_call_output",
            "tool_result",
        }:
            counts["tool_result_event_count"] += 1
    return counts


def write_deepscientist_trace_manifest(
    *, native_bundle: Path, operator: Path
) -> dict[str, Any]:
    """Index captured DeepScientist turns without modifying native artifacts."""

    turns: list[dict[str, Any]] = []
    required = (
        "prompt.md",
        "command.json",
        "stdout.jsonl",
        "telemetry.json",
        "result.json",
        "artifact.json",
        "stderr.txt",
    )
    for run_root in sorted(native_bundle.glob("artifacts/home/**/.ds/runs/*")):
        if not run_root.is_dir():
            continue
        parts = run_root.relative_to(native_bundle).parts
        marker = next(
            (
                index
                for index in range(len(parts) - 1)
                if parts[index : index + 2] == (".ds", "runs")
            ),
            None,
        )
        if marker is None or "worktrees" in parts[:marker]:
            continue
        telemetry = _json_or_empty(run_root / "telemetry.json")
        result = _json_or_empty(run_root / "result.json")
        missing = [name for name in required if not (run_root / name).is_file()]
        file_names = list(required) + ["stderr.txt"]
        files = []
        for name in file_names:
            path = run_root / name
            if path.is_file():
                files.append(
                    {
                        "path": path.relative_to(native_bundle).as_posix(),
                        "size": path.stat().st_size,
                        "sha256": sha256_file(path),
                    }
                )
        ds_root = run_root.parent.parent
        history = ds_root / "codex_history" / run_root.name
        for name in ("events.jsonl", "assistant.md"):
            if not (history / name).is_file():
                missing.append(f"codex_history/{name}")
        for name in ("events.jsonl", "assistant.md", "meta.json"):
            path = history / name
            if path.is_file():
                files.append(
                    {
                        "path": path.relative_to(native_bundle).as_posix(),
                        "size": path.stat().st_size,
                        "sha256": sha256_file(path),
                    }
                )
        quest_events = ds_root / "events.jsonl"
        if not quest_events.is_file():
            missing.append("quest/events.jsonl")
        if quest_events.is_file():
            files.append(
                {
                    "path": quest_events.relative_to(native_bundle).as_posix(),
                    "size": quest_events.stat().st_size,
                    "sha256": sha256_file(quest_events),
                }
            )
        turns.append(
            {
                "quest_id": parts[marker - 1] if marker > 0 else None,
                "run_id": run_root.name,
                "turn_id": run_root.name,
                "run_root": run_root.relative_to(native_bundle).as_posix(),
                "model": telemetry.get("model") or result.get("model"),
                "created_at": telemetry.get("created_at"),
                "completed_at": telemetry.get("completed_at")
                or result.get("completed_at"),
                **_stdout_counts(run_root / "stdout.jsonl"),
                "tool_call_count": telemetry.get("tool_call_count"),
                "output_text_bytes": telemetry.get("output_text_bytes"),
                "complete": not missing,
                "missing_files": missing,
                "files": sorted(files, key=lambda item: item["path"]),
            }
        )
    incomplete = [
        f"incomplete_turn:{item['run_id']}" for item in turns if not item["complete"]
    ]
    if not turns:
        incomplete.append("no_deepscientist_turns")
    manifest: dict[str, Any] = {
        "protocol_id": DS_TRACE_PROTOCOL,
        "capture_complete": bool(turns) and not incomplete,
        "native_artifacts_modified": False,
        "turn_count": len(turns),
        "complete_turn_count": sum(1 for item in turns if item["complete"]),
        "incomplete_reasons": incomplete,
        "turns": turns,
    }
    manifest["sha256"] = sha256_json(manifest)
    _write_json(operator / "ds_trace_manifest.json", manifest)
    return manifest
