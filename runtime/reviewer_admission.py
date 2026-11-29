"""Fail-closed provenance audit for native reviewer execution."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from runtime.codex_child_attestation import (
    ChildAttestationError,
    extract_child_attestation,
)


REVIEW_WORDS = re.compile(
    r"\b(review|reviewer|critique|audit|verdict|decision|score|evaluate|inspect)\b",
    re.IGNORECASE,
)
VERDICT = re.compile(
    r"(?im)^\s*#*\s*\*{0,2}(?:overall(?:[ _-]?"
    r"(?:verdict|decision|score))?|verdict|decision|score)\*{0,2}"
    r"\s*[:=]\s*\*{0,2}([A-Za-z][A-Za-z0-9_-]*)"
)
PATH_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_.-])((?:/|\.?\.?/)?(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+)"
)


def _events(path: Path) -> list[dict[str, Any]]:
    result = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            result.append(value)
    return result


def _review_intent(*values: Any) -> bool:
    return bool(REVIEW_WORDS.search(" ".join(str(value or "") for value in values)))


def _verdict(value: Any) -> str | None:
    if isinstance(value, Mapping):
        for key in ("verdict", "overall_verdict", "decision", "score"):
            observed = value.get(key)
            if observed is not None and str(observed).strip():
                return str(observed).strip()
        for child in value.values():
            observed = _verdict(child)
            if observed:
                return observed
        return None
    if isinstance(value, list):
        for child in value:
            observed = _verdict(child)
            if observed:
                return observed
        return None
    if not isinstance(value, str):
        return None
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        parsed = None
    if parsed is not None:
        observed = _verdict(parsed)
        if observed:
            return observed
    match = VERDICT.search(value)
    return match.group(1) if match else None


def _present(value: Any) -> bool:
    return value is not None and value != ""


def _safe_artifact_hashes(agent_space: Path, paths: Sequence[str]) -> dict[str, str]:
    root = agent_space.resolve(strict=True)
    result: dict[str, str] = {}
    for raw in paths:
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = root / candidate
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if not resolved.is_file() or (
            resolved != root and root not in resolved.parents
        ):
            continue
        relative = resolved.relative_to(root).as_posix()
        result[relative] = hashlib.sha256(resolved.read_bytes()).hexdigest()
    return dict(sorted(result.items()))


def _prompt_paths(prompt: str) -> list[str]:
    return sorted({value.rstrip(".,;:)]}\"'") for value in PATH_TOKEN.findall(prompt)})


def _structured_tool_names(events: Sequence[Mapping[str, Any]]) -> list[str]:
    names = []
    for event in events:
        item = event.get("item")
        if isinstance(item, Mapping):
            for key in ("tool", "type", "name"):
                if isinstance(item.get(key), str):
                    names.append(str(item[key]))
        message = event.get("message")
        if not isinstance(message, Mapping):
            continue
        for content in message.get("content", []):
            if (
                isinstance(content, Mapping)
                and content.get("type") == "tool_use"
                and isinstance(content.get("name"), str)
            ):
                names.append(str(content["name"]))
    return names


def _mcp_attempts(events: Sequence[Mapping[str, Any]]) -> list[str]:
    return sorted(
        {
            name
            for name in _structured_tool_names(events)
            if name.lower().startswith(("mcp", "mcp__", "mcp_tool"))
        }
    )


def _claude_calls(
    telemetry: Mapping[str, Any],
    agent_space: Path,
    primary_model: str,
    primary_effort: str,
) -> list[dict[str, Any]]:
    result = []
    calls = telemetry.get("calls")
    if not isinstance(calls, list):
        return result
    for raw in calls:
        if not isinstance(raw, Mapping) or raw.get("call_kind") != "fresh":
            continue
        if not _review_intent(raw.get("description"), raw.get("prompt")):
            continue
        prompt = str(raw.get("prompt") or "")
        read_paths = [
            str(path)
            for path in raw.get("direct_artifact_reads", [])
            if isinstance(path, str)
        ]
        artifact_hashes = _safe_artifact_hashes(
            agent_space, [*read_paths, *_prompt_paths(prompt)]
        )
        models_used = [
            str(model) for model in raw.get("models_used", []) if isinstance(model, str)
        ]
        output = raw.get("output")
        verdict = raw.get("verdict") or _verdict(output)
        checks = {
            "independent_context": bool(raw.get("agent_id")),
            "completed": raw.get("completion_status") == "completed",
            "model_inherited": raw.get("requested_model") == "inherited",
            "exact_model": raw.get("resolved_model") == primary_model
            and (
                not models_used or all(model == primary_model for model in models_used)
            ),
            "exact_effort": raw.get("resolved_effort") == primary_effort,
            "input_artifacts_hashed": bool(artifact_hashes),
            "output_recorded": _present(output),
            "verdict_recorded": verdict is not None,
            "usage_recorded": bool(raw.get("usage")),
        }
        result.append(
            {
                "transport": "claude-Agent",
                "agent_id": raw.get("agent_id"),
                "session_id": raw.get("agent_id"),
                "model": raw.get("resolved_model"),
                "effort": raw.get("resolved_effort"),
                "input_artifact_hashes": artifact_hashes,
                "prompt_sha256": raw.get("prompt_sha256"),
                "output": output,
                "verdict": verdict,
                "usage": raw.get("usage"),
                "completion_status": raw.get("completion_status"),
                "checks": checks,
                "complete": all(checks.values()),
                "raw_locators": raw.get("raw_locators", []),
            }
        )
    return result


def _rollout_usage(path: str | None) -> dict[str, Any]:
    if not path:
        return {}
    rollout = Path(path)
    if not rollout.is_file():
        return {}
    usage: dict[str, Any] = {}
    for event in _events(rollout):
        if event.get("type") != "token_usage_record":
            continue
        payload = event.get("payload")
        if not isinstance(payload, Mapping):
            continue
        observed = payload.get("thread_token_usage")
        if isinstance(observed, Mapping):
            usage = dict(observed)
    return usage


def _codex_calls(
    events: Sequence[Mapping[str, Any]],
    agent_space: Path,
    primary_model: str,
    primary_effort: str,
    state_database: Path | None,
) -> list[dict[str, Any]]:
    parent_thread_id = next(
        (
            str(event["thread_id"])
            for event in events
            if event.get("type") == "thread.started"
            and isinstance(event.get("thread_id"), str)
        ),
        None,
    )
    completed_messages: dict[str, Any] = {}
    for event in events:
        item = event.get("item")
        if not isinstance(item, Mapping) or item.get("tool") != "wait":
            continue
        if event.get("type") != "item.completed":
            continue
        states = item.get("agents_states")
        if not isinstance(states, Mapping):
            continue
        for child_id, state in states.items():
            if (
                isinstance(child_id, str)
                and isinstance(state, Mapping)
                and state.get("status") == "completed"
            ):
                completed_messages[child_id] = state.get("message")

    result = []
    for index, event in enumerate(events, start=1):
        item = event.get("item")
        if (
            event.get("type") != "item.completed"
            or not isinstance(item, Mapping)
            or item.get("tool") != "spawn_agent"
            or item.get("status") != "completed"
        ):
            continue
        prompt = str(item.get("prompt") or "")
        if not _review_intent(prompt):
            continue
        child_ids = [
            str(value)
            for value in item.get("receiver_thread_ids", [])
            if isinstance(value, str)
        ]
        for child_id in child_ids:
            attestation = None
            attestation_error = None
            child: Mapping[str, Any] = {}
            parent: Mapping[str, Any] = {}
            if state_database is not None and parent_thread_id is not None:
                try:
                    attestation = extract_child_attestation(
                        state_database, parent_thread_id, child_id
                    )
                    threads = {
                        str(row["id"]): row for row in attestation.get("threads", [])
                    }
                    parent = threads.get(parent_thread_id, {})
                    child = threads.get(child_id, {})
                except ChildAttestationError as exc:
                    attestation_error = str(exc)
            output = completed_messages.get(child_id)
            artifact_hashes = _safe_artifact_hashes(agent_space, _prompt_paths(prompt))
            usage = _rollout_usage(
                str(child.get("rollout_path"))
                if child.get("rollout_path") is not None
                else None
            )
            verdict = _verdict(output)
            checks = {
                "independent_context": bool(attestation),
                "completed": _present(output),
                "exact_model": child.get("model") == primary_model
                and parent.get("model") == primary_model,
                "exact_effort": child.get("reasoning_effort") == primary_effort
                and parent.get("reasoning_effort") == primary_effort,
                "input_artifacts_hashed": bool(artifact_hashes),
                "output_recorded": _present(output),
                "verdict_recorded": verdict is not None,
                "usage_recorded": bool(usage),
            }
            result.append(
                {
                    "transport": "codex-native-subagent",
                    "agent_id": child_id,
                    "session_id": child_id,
                    "parent_thread_id": parent_thread_id,
                    "model": child.get("model"),
                    "effort": child.get("reasoning_effort"),
                    "input_artifact_hashes": artifact_hashes,
                    "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                    "output": output,
                    "verdict": verdict,
                    "usage": usage,
                    "completion_status": "completed" if _present(output) else None,
                    "host_attestation": attestation,
                    "host_attestation_error": attestation_error,
                    "checks": checks,
                    "complete": all(checks.values()),
                    "raw_locators": [f"operator/stdout.log:{index}"],
                }
            )
    return result


def audit_reviewer_execution(
    *,
    harness: str,
    condition_card: Mapping[str, Any],
    stdout_path: Path,
    agent_space: Path,
    primary_model: str,
    primary_effort: str,
    adapter_receipts: Mapping[str, Mapping[str, Any]],
    codex_state_database: Path | None = None,
) -> dict[str, Any]:
    policy = condition_card.get("reviewer_policy")
    if not isinstance(policy, Mapping):
        return {"applicable": False, "complete": True}
    events = _events(stdout_path)
    entry = condition_card.get("native_contract", {}).get("entry_name")
    minimum_required = 1 if entry == "research-pipeline" else 0
    if harness == "claude-code":
        calls = _claude_calls(
            adapter_receipts.get("claude_subagents.json", {}),
            agent_space,
            primary_model,
            primary_effort,
        )
    elif harness == "codex":
        calls = _codex_calls(
            events,
            agent_space,
            primary_model,
            primary_effort,
            codex_state_database,
        )
    else:
        calls = []
    mcp_attempts = _mcp_attempts(events)
    checks = {
        "reviewer_enabled": policy.get("enabled") is True,
        "minimum_completed_reviewers": len([call for call in calls if call["complete"]])
        >= minimum_required,
        "all_observed_reviewers_valid": all(call["complete"] for call in calls),
        "no_mcp_reviewer_route": not mcp_attempts,
        "no_cross_family_route": all(
            call.get("model") == primary_model for call in calls
        ),
    }
    complete = all(checks.values())
    observed_transport_failure = any(
        not call["checks"].get("completed", False)
        or not call["checks"].get("independent_context", False)
        for call in calls
    )
    if complete:
        status = "passed"
    elif observed_transport_failure:
        status = "REVIEW_UNAVAILABLE"
    else:
        status = "admission_failed"
    return {
        "protocol_id": "native-reviewer-execution/v1",
        "applicable": True,
        "complete": complete,
        "status": status,
        "required_minimum": minimum_required,
        "harness": harness,
        "primary_model": primary_model,
        "primary_effort": primary_effort,
        "policy": dict(policy),
        "checks": checks,
        "mcp_attempts": mcp_attempts,
        "calls": calls,
    }
