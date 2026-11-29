"""Audit evidence that a native root skill actually drove a run."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any, Mapping

from runtime.native_skill_discovery import expected_native_skills


def _events(path: Path) -> list[dict[str, Any]]:
    values = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            values.append(value)
    return values


def _claude_evidence(
    events: list[dict[str, Any]], entry_name: str
) -> tuple[bool, bool, list[str]]:
    discovered = False
    loaded = False
    locators = []
    for index, event in enumerate(events, start=1):
        if event.get("type") == "system" and event.get("subtype") == "init":
            names = {
                str(name)
                for key in ("skills", "slash_commands")
                for name in event.get(key, [])
                if isinstance(name, str)
            }
            if entry_name in names:
                discovered = True
                locators.append(f"operator/stdout.log:{index}")
        message = event.get("message")
        if not isinstance(message, dict):
            continue
        for content in message.get("content", []):
            if not isinstance(content, dict) or content.get("type") != "tool_use":
                continue
            tool_input = content.get("input")
            tool_input = tool_input if isinstance(tool_input, dict) else {}
            requested = tool_input.get("skill") or tool_input.get("name")
            if content.get("name") == "Skill" and requested == entry_name:
                loaded = True
                locators.append(f"operator/stdout.log:{index}")
    return discovered, loaded, locators


def _thread_id(events: list[dict[str, Any]]) -> tuple[str | None, int | None]:
    for index, event in enumerate(events, start=1):
        if event.get("type") == "thread.started" and event.get("thread_id"):
            return str(event["thread_id"]), index
    return None, None


def _codex_native_load_evidence(
    *,
    thread_id: str | None,
    entry_name: str,
    entry_path: str,
    agent_space: Path,
    codex_state_database: Path | None,
) -> dict[str, Any]:
    evidence: dict[str, Any] = {
        "complete": False,
        "thread_id": thread_id,
        "state_database": (
            str(codex_state_database) if codex_state_database is not None else None
        ),
        "rollout_path": None,
        "rollout_sha256": None,
        "matches": [],
        "failure_reason": None,
    }
    if not thread_id:
        evidence["failure_reason"] = "thread-start-event-missing"
        return evidence
    if codex_state_database is None or not codex_state_database.is_file():
        evidence["failure_reason"] = "codex-state-database-missing"
        return evidence

    try:
        with sqlite3.connect(
            f"file:{codex_state_database.resolve()}?mode=ro", uri=True
        ) as connection:
            row = connection.execute(
                "SELECT rollout_path FROM threads WHERE id = ?", (thread_id,)
            ).fetchone()
    except (OSError, sqlite3.Error) as error:
        evidence["failure_reason"] = f"codex-state-query-failed:{type(error).__name__}"
        return evidence
    if row is None or not row[0]:
        evidence["failure_reason"] = "thread-rollout-not-registered"
        return evidence

    rollout = Path(str(row[0])).resolve()
    codex_home = codex_state_database.resolve().parent
    if not rollout.is_relative_to(codex_home):
        evidence["failure_reason"] = "thread-rollout-outside-codex-home"
        return evidence
    if not rollout.is_file():
        evidence["failure_reason"] = "thread-rollout-missing"
        return evidence

    expected_path = (agent_space / entry_path).resolve()
    name_marker = f"<name>{entry_name}</name>"
    path_marker = f"<path>{expected_path}</path>"
    matches = []
    for index, event in enumerate(_events(rollout), start=1):
        if event.get("type") != "response_item":
            continue
        payload = event.get("payload")
        if not isinstance(payload, dict) or payload.get("role") != "user":
            continue
        content_items = payload.get("content")
        if not isinstance(content_items, list):
            continue
        for content in content_items:
            if not isinstance(content, dict) or content.get("type") != "input_text":
                continue
            text = content.get("text")
            if (
                isinstance(text, str)
                and "<skill>" in text
                and name_marker in text
                and path_marker in text
                and "</skill>" in text
            ):
                matches.append(
                    {
                        "line": index,
                        "timestamp": event.get("timestamp"),
                        "entry_name": entry_name,
                        "entry_path": str(expected_path),
                    }
                )

    evidence.update(
        {
            "complete": bool(matches),
            "rollout_path": str(rollout),
            "rollout_sha256": hashlib.sha256(rollout.read_bytes()).hexdigest(),
            "matches": matches,
            "failure_reason": None if matches else "native-skill-injection-not-found",
        }
    )
    return evidence


def _codex_evidence(
    events: list[dict[str, Any]],
    entry_name: str,
    entry_path: str,
    invocation: str,
    prompt: str,
    agent_space: Path,
    capability_receipt: Mapping[str, Any],
    codex_state_database: Path | None,
) -> tuple[bool, bool, list[str], dict[str, Any]]:
    locators = []
    thread_id, thread_line = _thread_id(events)
    thread_started = thread_id is not None
    if thread_line is not None:
        locators.append(f"operator/stdout.log:{thread_line}")

    visibility = capability_receipt.get("skill_visibility")
    visibility = visibility if isinstance(visibility, Mapping) else {}
    declared = visibility.get("declared_project_skills")
    missing = visibility.get("missing_project_skills")
    discovered = (
        visibility.get("status") == "passed"
        and isinstance(declared, list)
        and entry_name in declared
        and isinstance(missing, list)
        and entry_name not in missing
    )
    if discovered:
        locators.append("operator/capability.json#skill_visibility")
    dispatched = prompt.lstrip().startswith(invocation)
    if dispatched:
        locators.append("operator/initial_prompt.md")

    load_evidence = _codex_native_load_evidence(
        thread_id=thread_id,
        entry_name=entry_name,
        entry_path=entry_path,
        agent_space=agent_space,
        codex_state_database=codex_state_database,
    )
    if load_evidence["complete"]:
        locators.extend(
            f"{load_evidence['rollout_path']}:{match['line']}"
            for match in load_evidence["matches"]
        )
    loaded = discovered and dispatched and thread_started and load_evidence["complete"]
    return discovered, loaded, locators, load_evidence


def _lifecycle_artifact(agent_space: Path, roots: Any) -> tuple[bool, list[str]]:
    if not isinstance(roots, list):
        return False, []
    paths = []
    for relative in roots:
        if not isinstance(relative, str):
            continue
        root = agent_space / relative
        if root.is_file() and root.name != ".gitkeep":
            paths.append(relative)
        elif root.is_dir():
            paths.extend(
                path.relative_to(agent_space).as_posix()
                for path in root.rglob("*")
                if path.is_file() and path.name != ".gitkeep"
            )
    return bool(paths), sorted(paths)


def audit_native_invocation(
    *,
    harness: str,
    condition_card: Mapping[str, Any],
    prompt: str,
    stdout_path: Path,
    agent_space: Path,
    capability_receipt: Mapping[str, Any] | None = None,
    codex_state_database: Path | None = None,
) -> dict[str, Any]:
    """Return a fail-closed root invocation receipt for one native condition."""

    contract = condition_card.get("native_contract")
    if not isinstance(contract, Mapping):
        return {"applicable": False, "complete": True, "checks": {}}
    entry_name = str(contract["entry_name"])
    invocation = str(contract["invocation"])
    entry_path = str(expected_native_skills(condition_card)[entry_name])
    events = _events(stdout_path)
    native_load_evidence = None
    if harness == "claude-code":
        discovered, loaded, locators = _claude_evidence(events, entry_name)
    elif harness == "codex":
        discovered, loaded, locators, native_load_evidence = _codex_evidence(
            events,
            entry_name,
            entry_path,
            invocation,
            prompt,
            agent_space,
            capability_receipt or {},
            codex_state_database,
        )
    else:
        discovered, loaded, locators = False, False, []
    lifecycle, artifacts = _lifecycle_artifact(
        agent_space, condition_card.get("allowed_work_roots")
    )
    checks = {
        "prompt_invocation": prompt.lstrip().startswith(invocation),
        "entry_discovered": discovered,
        "entry_loaded": loaded,
        "lifecycle_artifact": lifecycle,
    }
    return {
        "protocol_id": "native-skill-invocation/v2",
        "applicable": True,
        "complete": all(checks.values()),
        "harness": harness,
        "entry_name": entry_name,
        "invocation": invocation,
        "entry_path": entry_path,
        "load_evidence_basis": (
            "native-dollar-dispatch+registry-preflight+rollout-skill-injection"
            if harness == "codex"
            else "native-Skill-tool-event"
        ),
        "native_load_evidence": native_load_evidence,
        "checks": checks,
        "trace_locators": sorted(set(locators)),
        "lifecycle_artifacts": artifacts,
    }
