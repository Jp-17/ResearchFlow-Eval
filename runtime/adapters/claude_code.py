"""Claude Code native-system adapter."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import uuid
from pathlib import Path
from typing import Any, Mapping, Sequence

from runtime.claim_telemetry import ClaudeStreamUsageDecoder

from runtime.runner import (
    CapabilityResult,
    HarnessObservation,
    Invocation,
    RunRequest,
    RunnerError,
    now_utc,
    redact,
)


def _version(binary: str, environment: Mapping[str, str]) -> str:
    try:
        completed = subprocess.run(
            [binary, "--version"],
            env=dict(environment),
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RunnerError(f"cannot query Claude Code version: {exc}") from exc
    return completed.stdout.strip()


def _resolved_models(
    wrapper: Mapping[str, Any], requested_model: str | None = None
) -> tuple[set[str], list[dict[str, Any]]]:
    identifiers: set[str] = set()
    usage_records: list[dict[str, Any]] = []
    model_usage = wrapper.get("modelUsage")
    if not isinstance(model_usage, dict):
        return identifiers, usage_records
    for key, value in model_usage.items():
        identifiers.add(str(key))
        record = {
            "model_id": str(key),
            "role": "primary" if str(key) == requested_model else "auxiliary",
        }
        if isinstance(value, dict):
            canonical = value.get("canonicalModel")
            if canonical:
                identifiers.add(str(canonical))
                record["canonical_model"] = str(canonical)
                if str(canonical) == requested_model:
                    record["role"] = "primary"
            record["usage"] = value
        usage_records.append(record)
    return identifiers, usage_records


def _context_window(wrapper: Mapping[str, Any], requested_model: str) -> int | None:
    model_usage = wrapper.get("modelUsage")
    if not isinstance(model_usage, dict):
        return None
    for model_id, value in model_usage.items():
        if not isinstance(value, dict):
            continue
        if (
            model_id != requested_model
            and value.get("canonicalModel") != requested_model
        ):
            continue
        for key in ("contextWindow", "context_window", "contextWindowTokens"):
            observed = value.get(key)
            if isinstance(observed, int):
                return observed
    return None


def _condition_card(build: Mapping[str, Any]) -> Mapping[str, Any]:
    materialization = build.get("skill_condition_materialization")
    if not isinstance(materialization, Mapping):
        return {}
    card = materialization.get("condition_card")
    return card if isinstance(card, Mapping) else {}


def _native_contract(build: Mapping[str, Any]) -> Mapping[str, Any] | None:
    contract = _condition_card(build).get("native_contract")
    return contract if isinstance(contract, Mapping) else None


def _empty_mcp_config(request: RunRequest) -> Path:
    path = request.run_dir / "operator/empty_claude_mcp.json"
    expected = '{"mcpServers": {}}\n'
    if path.exists() and path.read_text(encoding="utf-8") != expected:
        raise RunnerError(
            f"Claude empty MCP config already exists with different content: {path}"
        )
    path.write_text(expected, encoding="utf-8")
    return path


def _session_id(request: RunRequest) -> str:
    identity = "|".join(
        str(value or "")
        for value in (
            request.run_dir.resolve(),
            request.batch_id,
            request.protocol_id,
            request.slot_id,
            request.attempt_id,
        )
    )
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"nrb-claude-native:{identity}"))


def _probe_command(
    binary: str,
    model: str,
    effort: str,
    *,
    native: bool = False,
    mcp_config: Path | None = None,
) -> list[str]:
    command = [binary, "-p", "--output-format", "json"]
    if native:
        if mcp_config is None:
            raise RunnerError("native Claude probe requires an empty MCP config")
        command.extend(
            [
                "--no-session-persistence",
                "--setting-sources",
                "project",
                "--strict-mcp-config",
                "--mcp-config",
                str(mcp_config),
                "--permission-prompts",
                "none",
            ]
        )
    else:
        command.extend(["--safe-mode", "--no-session-persistence"])
    command.extend(
        [
            "--permission-mode",
            "dontAsk",
            "--tools",
            "",
            "--model",
            model,
            "--effort",
            effort,
        ]
    )
    return command


def _usage_from_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")
    cached = usage.get("cache_read_input_tokens")
    return {
        "input_tokens": input_tokens if isinstance(input_tokens, int) else None,
        "cached_input_tokens": cached if isinstance(cached, int) else None,
        "cache_write_input_tokens": (
            usage.get("cache_creation_input_tokens")
            if isinstance(usage.get("cache_creation_input_tokens"), int)
            else None
        ),
        "output_tokens": output_tokens if isinstance(output_tokens, int) else None,
        "reasoning_output_tokens": None,
        "provider_total_tokens": None,
        "non_cached_input_tokens": (
            max(0, input_tokens - cached)
            if isinstance(input_tokens, int) and isinstance(cached, int)
            else None
        ),
        "computed_total_tokens": (
            input_tokens + output_tokens
            if isinstance(input_tokens, int) and isinstance(output_tokens, int)
            else None
        ),
        "usage_event_count": 1 if usage else 0,
        "usage_complete": isinstance(input_tokens, int)
        and isinstance(output_tokens, int),
        "usage_source": "claude_result_usage" if usage else None,
    }


def _review_verdict(value: Any) -> str | None:
    if isinstance(value, dict):
        for key in ("verdict", "overall_verdict", "decision"):
            observed = value.get(key)
            if isinstance(observed, str) and observed.strip():
                return observed.strip()
        for child in value.values():
            verdict = _review_verdict(child)
            if verdict:
                return verdict
    elif isinstance(value, list):
        for child in value:
            verdict = _review_verdict(child)
            if verdict:
                return verdict
    elif isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = None
        if parsed is not None:
            verdict = _review_verdict(parsed)
            if verdict:
                return verdict
        match = re.search(
            r"(?im)^(?:overall[ _-]?)?(?:verdict|decision)\s*[:=]\s*([^\s,;]+)", value
        )
        if match:
            return match.group(1)
    return None


def _explicit_skill_visibility(
    agent_space: Path, build: Mapping[str, Any]
) -> dict[str, Any] | None:
    """Inventory condition entries used through the explicit AGENTS/CONDITION route."""

    if not build.get("skill_condition_id"):
        return None
    condition_card = _condition_card(build)
    entry_skills = (
        condition_card.get("entry_skills")
        if isinstance(condition_card, Mapping)
        else None
    )
    if not isinstance(entry_skills, Mapping) or not all(
        isinstance(name, str) and isinstance(relative, str)
        for name, relative in entry_skills.items()
    ):
        return {
            "status": "failed",
            "failure_reason": "missing_condition_entry_path_contract",
            "mechanism": "explicit_path_contract",
            "automatic_discovery_claimed": False,
            "actual_read_claimed": False,
            "projected_entry_paths": [],
            "projected_entry_inventory": [],
            "missing_entry_paths": [],
            "checked_at": now_utc(),
        }

    inventory: list[dict[str, Any]] = []
    missing: list[str] = []
    for name, relative in sorted(entry_skills.items()):
        path = agent_space / relative
        regular = path.is_file() and not path.is_symlink()
        if not regular:
            missing.append(relative)
        digest = None
        if regular:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        inventory.append(
            {
                "name": name,
                "path": relative,
                "regular_file": regular,
                "sha256": digest,
            }
        )
    native = _native_contract(build)
    mechanism = (
        "native_project_skill_discovery"
        if native is not None
        else "explicit_path_contract"
    )
    activation_route = (
        [str(native["invocation"]), "harness skill registry"]
        if native is not None
        else ["AGENTS.md", "CONDITION.json", "entry_skills"]
    )
    return {
        "status": "passed" if not missing else "failed",
        "failure_reason": None if not missing else "projected_entry_path_missing",
        "mechanism": mechanism,
        "activation_route": activation_route,
        "automatic_discovery_claimed": native is not None,
        "actual_read_claimed": False,
        "actual_invocation_claimed": False,
        "projected_entry_paths": sorted(entry_skills.values()),
        "projected_entry_inventory": inventory,
        "missing_entry_paths": missing,
        "ambient_customization": {
            "mechanism": (
                "--setting-sources project" if native is not None else "--safe-mode"
            ),
            "native_project_skill_discovery": (
                "enabled" if native is not None else "disabled"
            ),
            "equivalent_to_codex_clean_home": False,
        },
        "checked_at": now_utc(),
    }


class ClaudeCodeAdapter:
    def stream_usage_decoder(self) -> ClaudeStreamUsageDecoder:
        return ClaudeStreamUsageDecoder()

    harness_id = "claude-code"

    def skill_visibility(
        self, agent_space: Path, build: Mapping[str, Any]
    ) -> dict[str, Any] | None:
        return _explicit_skill_visibility(agent_space, build)

    def probe(
        self,
        request: RunRequest,
        build: Mapping[str, Any],
        environment: Mapping[str, str],
        secrets: Sequence[str],
    ) -> CapabilityResult:
        binary = request.binary or "claude"
        self._requested_model = request.model
        version = _version(binary, environment)
        visibility = self.skill_visibility(request.run_dir / "agent_space", build)
        native = _native_contract(build)
        mcp_config = _empty_mcp_config(request) if native is not None else None
        command = _probe_command(
            binary,
            request.model,
            request.reasoning_effort,
            native=native is not None,
            mcp_config=mcp_config,
        )
        try:
            completed = subprocess.run(
                command,
                cwd=request.run_dir / "agent_space",
                env=dict(environment),
                input="Return exactly NRB_CAPABILITY_OK.",
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return CapabilityResult(
                receipt={
                    "probe_status": "failed",
                    "failure_reason": str(exc),
                    "harness_version": version,
                    "resolved_primary_model": None,
                }
            )
        try:
            wrapper = json.loads(completed.stdout)
        except json.JSONDecodeError:
            wrapper = {}
        resolved, usage_records = _resolved_models(
            wrapper if isinstance(wrapper, dict) else {}, request.model
        )
        context_window = _context_window(
            wrapper if isinstance(wrapper, dict) else {}, request.model
        )
        exact = request.model in resolved
        context_ok = context_window is not None and context_window >= 1_000_000
        visibility_ok = visibility is None or visibility["status"] == "passed"
        passed = completed.returncode == 0 and exact and context_ok and visibility_ok
        failure = None
        if not passed:
            if not visibility_ok:
                failure = "explicit skill path visibility failed"
            else:
                failure = (
                    f"exit={completed.returncode}; resolved={sorted(resolved)}; "
                    f"context_window={context_window}; stderr={redact(completed.stderr[-1000:], secrets)}"
                )
        receipt = {
            "probe_status": "passed" if passed else "failed",
            "failure_reason": failure,
            "harness_version": version,
            "resolved_primary_model": request.model if exact else None,
            "model_usage": usage_records,
            "auxiliary_model_observability": "aggregate_only",
            "reasoning": {
                "requested": request.reasoning_effort,
                "resolved": (
                    request.reasoning_effort if completed.returncode == 0 else None
                ),
                "evidence": "--effort accepted by live no-tool probe",
            },
            "context": {
                "requested_class": request.context_class,
                "resolved_class": "1m" if context_ok else None,
                "window_tokens": context_window,
                "evidence": "live probe modelUsage",
            },
            "auth": {
                "source_class": "claude_cli_stored_subscription_auth",
                "present": completed.returncode == 0,
                "secret_recorded": False,
            },
            "headless_surface": "print_stream_json",
            "config_sources": (
                ["--setting-sources project", "--strict-mcp-config", "empty MCP"]
                if native is not None
                else ["--safe-mode", "--no-session-persistence"]
            ),
            "tool_surface": {
                "kind": "run_date_native_local",
                "probe_tools": [],
                "scientific_run_tools": "native default with task-relevant preapproval",
            },
            "permission_mode": "dontAsk",
            "native_boundary": {
                "mechanism": (
                    "project_only_native_skills"
                    if native is not None
                    else "current_compatible_safe_mode"
                ),
                "status": "not_provided",
                "restricted_mode": False,
                "hard_isolation_claimed": False,
            },
            "probe_trace": {
                "exit_code": completed.returncode,
                "stderr_tail": redact(completed.stderr[-2000:], secrets),
                "response_marker_observed": "NRB_CAPABILITY_OK" in completed.stdout,
            },
        }
        if visibility is not None:
            receipt["skill_visibility"] = visibility
        return CapabilityResult(receipt=receipt, state={"version": version})

    def prepare(
        self,
        request: RunRequest,
        build: Mapping[str, Any],
        environment: Mapping[str, str],
        secrets: Sequence[str],
        capability: CapabilityResult,
        prompt: str,
    ) -> Invocation:
        self._requested_effort = request.reasoning_effort
        native = _native_contract(build)
        if native is None:
            command = [
                request.binary or "claude",
                "-p",
                "--output-format",
                "stream-json",
                "--verbose",
                "--safe-mode",
                "--no-session-persistence",
                "--permission-mode",
                "dontAsk",
                "--allowedTools",
                "Read,Write,Edit,Bash,Glob,Grep,WebSearch,WebFetch,Agent,Monitor",
                "--forward-subagent-text",
                "--model",
                request.model,
                "--effort",
                request.reasoning_effort,
            ]
            metadata = {
                "profile": "current-compatible-clean",
                "restricted_mode": False,
                "fallback_model": None,
            }
            invocation_environment = dict(environment)
        else:
            mcp_config = _empty_mcp_config(request)
            session_id = _session_id(request)
            command = [
                request.binary or "claude",
                "-p",
                "--output-format",
                "stream-json",
                "--verbose",
                "--setting-sources",
                "project",
                "--strict-mcp-config",
                "--mcp-config",
                str(mcp_config),
                "--session-id",
                session_id,
                "--permission-mode",
                "dontAsk",
                "--permission-prompts",
                "none",
                "--allowedTools",
                "Read,Write,Edit,Bash,Glob,Grep,WebSearch,WebFetch,Skill,Agent,"
                "SendMessage,CronCreate,CronDelete,CronList,ScheduleWakeup",
                "--forward-subagent-text",
                "--model",
                request.model,
                "--effort",
                request.reasoning_effort,
            ]
            metadata = {
                "profile": "native-project-skills",
                "restricted_mode": False,
                "fallback_model": None,
                "session_id": session_id,
                "mcp_config": "operator/empty_claude_mcp.json",
                "resume_allowed": False,
                "permission_prompts": "none",
            }
            invocation_environment = dict(environment)
            if native.get("entry_name") == "research-pipeline":
                invocation_environment["ARIS_REPO"] = str(
                    request.run_dir / "agent_space"
                )
            self._native_contract = dict(native)
        return Invocation(
            argv=command,
            environment=invocation_environment,
            secrets=[],
            stdin_text=prompt,
            metadata=metadata,
        )

    def interpret(
        self,
        stdout_path: Path,
        stderr_path: Path,
        return_code: int | None,
        termination: str,
    ) -> HarnessObservation:
        last_result: dict[str, Any] = {}
        final_message = ""
        normalized = []
        model_records: list[dict[str, Any]] = []
        subagent_calls: list[dict[str, Any]] = []
        calls_by_tool_id: dict[str, dict[str, Any]] = {}
        unattributed: list[dict[str, Any]] = []
        contradictions: list[dict[str, Any]] = []
        for line_number, line in enumerate(
            stdout_path.read_text(encoding="utf-8", errors="replace").splitlines(),
            start=1,
        ):
            raw_locator = f"operator/stdout.log:{line_number}"
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                normalized.append(
                    {
                        "event_kind": "unknown_non_json",
                        "raw_locator": raw_locator,
                    }
                )
                unattributed.append(
                    {"reason": "malformed_json", "raw_locator": raw_locator}
                )
                continue
            if not isinstance(event, dict):
                continue
            event_type = str(event.get("type", "unknown"))
            if event_type == "result":
                last_result = event
                if isinstance(event.get("result"), str):
                    final_message = event["result"]
                _, model_records = _resolved_models(
                    event, getattr(self, "_requested_model", None)
                )
            message = event.get("message")
            tool_name = None
            if isinstance(message, dict):
                for content in message.get("content", []):
                    if isinstance(content, dict) and content.get("type") == "tool_use":
                        tool_name = content.get("name")
                        tool_id = content.get("id")
                        tool_input = content.get("input")
                        if tool_name in {"Agent", "SendMessage"} and isinstance(
                            tool_id, str
                        ):
                            tool_input = (
                                tool_input if isinstance(tool_input, dict) else {}
                            )
                            call = {
                                "call_kind": (
                                    "fresh" if tool_name == "Agent" else "follow_up"
                                ),
                                "tool_name": tool_name,
                                "tool_use_id": tool_id,
                                "parent_tool_use_id": event.get("parent_tool_use_id"),
                                "raw_locators": [raw_locator],
                                "agent_id": (
                                    tool_input.get("recipient")
                                    if tool_name == "SendMessage"
                                    else None
                                ),
                                "subagent_type": tool_input.get("subagent_type"),
                                "description": tool_input.get("description"),
                                "prompt_sha256": (
                                    hashlib.sha256(
                                        str(tool_input.get("prompt", "")).encode(
                                            "utf-8"
                                        )
                                    ).hexdigest()
                                ),
                                "prompt": tool_input.get("prompt"),
                                "requested_model": (
                                    tool_input.get("model", "inherited")
                                    if tool_name == "Agent"
                                    else "same_agent"
                                ),
                                "resolved_model": None,
                                "models_used": [],
                                "requested_effort": (
                                    "inherited"
                                    if tool_name == "Agent"
                                    else "same_agent"
                                ),
                                "resolved_effort": getattr(
                                    self, "_requested_effort", None
                                ),
                                "effort_evidence": "parent_invocation_--effort",
                                "foreground": (
                                    not bool(tool_input.get("run_in_background", False))
                                    if tool_name == "Agent"
                                    else True
                                ),
                                "completion_status": None,
                                "usage": {},
                                "direct_artifact_reads": [],
                                "output": None,
                                "verdict": None,
                            }
                            subagent_calls.append(call)
                            calls_by_tool_id[tool_id] = call
                        elif tool_name == "Read":
                            parent_id = event.get("parent_tool_use_id")
                            tool_input = (
                                tool_input if isinstance(tool_input, dict) else {}
                            )
                            path = tool_input.get("file_path")
                            if (
                                isinstance(parent_id, str)
                                and parent_id in calls_by_tool_id
                            ):
                                if isinstance(path, str):
                                    calls_by_tool_id[parent_id][
                                        "direct_artifact_reads"
                                    ].append(path)
                                    calls_by_tool_id[parent_id]["raw_locators"].append(
                                        raw_locator
                                    )
                            elif isinstance(parent_id, str):
                                unattributed.append(
                                    {
                                        "reason": "unknown_parent_tool_use_id",
                                        "tool_use_id": tool_id,
                                        "parent_tool_use_id": parent_id,
                                        "raw_locator": raw_locator,
                                    }
                                )
                    if isinstance(content, dict) and content.get("type") == "text":
                        final_message = str(content.get("text", final_message))
                    if (
                        isinstance(content, dict)
                        and content.get("type") == "tool_result"
                        and isinstance(content.get("tool_use_id"), str)
                    ):
                        call = calls_by_tool_id.get(content["tool_use_id"])
                        if call is None:
                            continue
                        call["raw_locators"].append(raw_locator)
                        output = content.get("content")
                        call["output"] = output
                        call["verdict"] = _review_verdict(output)
                        result = event.get("tool_use_result")
                        result = result if isinstance(result, dict) else {}
                        observed_agent_id = result.get("agentId") or result.get(
                            "agent_id"
                        )
                        if isinstance(observed_agent_id, str):
                            if call["agent_id"] not in {None, observed_agent_id}:
                                contradictions.append(
                                    {
                                        "reason": "agent_id_mismatch",
                                        "tool_use_id": call["tool_use_id"],
                                        "declared": call["agent_id"],
                                        "observed": observed_agent_id,
                                        "raw_locator": raw_locator,
                                    }
                                )
                            call["agent_id"] = observed_agent_id
                        call["resolved_model"] = result.get(
                            "resolvedModel"
                        ) or result.get("resolved_model")
                        models_used = result.get("modelsUsed") or result.get(
                            "models_used"
                        )
                        call["models_used"] = (
                            [str(model) for model in models_used]
                            if isinstance(models_used, list)
                            else []
                        )
                        call["usage"] = (
                            result.get("usage")
                            if isinstance(result.get("usage"), dict)
                            else {}
                        )
                        call["completion_status"] = result.get("status")
            normalized.append(
                {
                    "event_kind": event_type,
                    "tool_name": tool_name,
                    "usage": event.get("usage")
                    or (message.get("usage") if isinstance(message, dict) else None),
                    "denial": "denied" in json.dumps(event, ensure_ascii=False).lower(),
                    "raw_locator": raw_locator,
                }
            )
        return HarnessObservation(
            final_message=final_message,
            token_usage=_usage_from_payload(last_result),
            model_usage=model_records,
            normalized_events=normalized,
            metadata={
                "trace_format": "claude_stream_json",
                "session_id": last_result.get("session_id"),
                "total_cost_usd": last_result.get("total_cost_usd"),
            },
            operator_receipts={
                "claude_subagents.json": {
                    "protocol_id": "claude-subagent-telemetry/v1",
                    "status": (
                        "passed"
                        if not unattributed and not contradictions
                        else "attention_required"
                    ),
                    "parent_model": getattr(self, "_requested_model", None),
                    "parent_effort": getattr(self, "_requested_effort", None),
                    "calls": subagent_calls,
                    "unattributed_events": unattributed,
                    "contradictions": contradictions,
                }
            },
        )

    def legacy_run_fields(self, capability: CapabilityResult) -> dict[str, Any]:
        return {"claude_code_version": capability.state.get("version")}

    def handoff_filesystem_enforcement(self, capability: CapabilityResult) -> str:
        return "not_provided"
