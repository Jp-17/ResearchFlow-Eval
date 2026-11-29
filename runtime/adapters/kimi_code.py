"""Kimi Code CLI native-system adapter."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Mapping, Sequence

from runtime.claim_telemetry import KimiStreamUsageDecoder

from runtime.runner import (
    CapabilityResult,
    HarnessObservation,
    Invocation,
    RunRequest,
    RunnerError,
    redact,
)

SAFE_MODEL_FIELDS = ("provider", "model", "maxContextSize", "defaultEffort")


def _safe_model_entry(
    binary: str, environment: Mapping[str, str], requested_alias: str
) -> dict[str, Any]:
    """Return only public model metadata; never return provider credentials."""
    try:
        completed = subprocess.run(
            [binary, "provider", "list", "--json"],
            env=dict(environment),
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
        payload = json.loads(completed.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise RunnerError(f"Kimi provider catalog probe failed: {exc}") from exc
    models = payload.get("models") if isinstance(payload, dict) else None
    entry = models.get(requested_alias) if isinstance(models, dict) else None
    if not isinstance(entry, dict):
        return {}
    return {field: entry.get(field) for field in SAFE_MODEL_FIELDS}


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
        raise RunnerError(f"cannot query Kimi Code version: {exc}") from exc
    return completed.stdout.strip()


def _json_lines(text: str) -> list[dict[str, Any]]:
    result = []
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            result.append(event)
    return result


def _usage(events: list[dict[str, Any]]) -> dict[str, Any]:
    input_tokens = output_tokens = cached = reasoning = None
    for event in events:
        observed = event.get("usage")
        if not isinstance(observed, dict):
            continue
        input_tokens = observed.get("input_tokens", input_tokens)
        output_tokens = observed.get("output_tokens", output_tokens)
        cached = observed.get(
            "cached_input_tokens", observed.get("cache_read_input_tokens", cached)
        )
        reasoning = observed.get("reasoning_tokens", reasoning)
    return {
        "input_tokens": input_tokens if isinstance(input_tokens, int) else None,
        "cached_input_tokens": cached if isinstance(cached, int) else None,
        "cache_write_input_tokens": None,
        "output_tokens": output_tokens if isinstance(output_tokens, int) else None,
        "reasoning_output_tokens": reasoning if isinstance(reasoning, int) else None,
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
        "usage_event_count": sum(
            1 for event in events if isinstance(event.get("usage"), dict)
        ),
        "usage_complete": isinstance(input_tokens, int)
        and isinstance(output_tokens, int),
        "usage_source": (
            "kimi_stream_json"
            if any(isinstance(event.get("usage"), dict) for event in events)
            else None
        ),
    }


class KimiCodeAdapter:
    def stream_usage_decoder(self) -> KimiStreamUsageDecoder:
        return KimiStreamUsageDecoder()

    harness_id = "kimi-code"

    def probe(
        self,
        request: RunRequest,
        build: Mapping[str, Any],
        environment: Mapping[str, str],
        secrets: Sequence[str],
    ) -> CapabilityResult:
        binary = request.binary or "kimi"
        version = _version(binary, environment)
        catalog = _safe_model_entry(binary, environment, request.model)
        command = [
            binary,
            "--model",
            request.model,
            "--prompt",
            "Return exactly NRB_CAPABILITY_OK.",
            "--output-format",
            "stream-json",
        ]
        try:
            completed = subprocess.run(
                command,
                cwd=request.run_dir / "agent_space",
                env=dict(environment),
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
        resolved_model = catalog.get("model")
        context_window = catalog.get("maxContextSize")
        resolved_effort = catalog.get("defaultEffort")
        exact = request.model == "kimi-code/k3" and resolved_model == "k3"
        variant_ok = (
            exact and isinstance(context_window, int) and context_window >= 1_000_000
        )
        effort_ok = resolved_effort == request.reasoning_effort
        marker_ok = "NRB_CAPABILITY_OK" in completed.stdout
        passed = completed.returncode == 0 and variant_ok and effort_ok and marker_ok
        failure = None
        if not passed:
            failure = (
                f"exit={completed.returncode}; catalog={catalog}; marker={marker_ok}; "
                f"stderr={redact(completed.stderr[-1000:], secrets)}"
            )
        return CapabilityResult(
            receipt={
                "probe_status": "passed" if passed else "failed",
                "failure_reason": failure,
                "harness_version": version,
                "resolved_primary_model": request.model if variant_ok else None,
                "model_usage": [
                    {
                        "requested_model": request.model,
                        "model_id": resolved_model,
                        "provider": catalog.get("provider"),
                        "role": "primary",
                        "evidence": "credential-safe provider catalog plus live marker",
                    }
                ],
                "auxiliary_model_observability": "primary_only",
                "reasoning": {
                    "requested": request.reasoning_effort,
                    "resolved": resolved_effort if effort_ok else None,
                    "evidence": "provider catalog defaultEffort plus successful live marker",
                },
                "context": {
                    "requested_class": request.context_class,
                    "resolved_class": "1m" if variant_ok else None,
                    "window_tokens": context_window,
                    "unavailable_reason": None,
                    "evidence": "provider catalog exact alias, resolved model, and maxContextSize",
                },
                "auth": {
                    "source_class": "kimi_cli_membership_or_configured_auth",
                    "present": completed.returncode == 0,
                    "secret_recorded": False,
                },
                "headless_surface": "prompt_stream_json",
                "config_sources": [
                    (
                        "KIMI_CODE_HOME"
                        if environment.get("KIMI_CODE_HOME")
                        else "binary-managed config home"
                    ),
                    "explicit empty --skills-dir on scientific run",
                ],
                "tool_surface": {
                    "kind": "kimi_native",
                    "permission_mode": "prompt_noninteractive",
                },
                "permission_mode": "prompt_noninteractive",
                "native_boundary": {
                    "mechanism": "kimi_static_deny_and_auto_permission",
                    "status": "not_provided",
                    "hard_isolation_claimed": False,
                },
                "catalog_evidence": catalog,
                "probe_trace": {
                    "exit_code": completed.returncode,
                    "stderr_tail": redact(completed.stderr[-2000:], secrets),
                    "response_marker_observed": "NRB_CAPABILITY_OK" in completed.stdout,
                },
            },
            state={"version": version},
        )

    def prepare(
        self,
        request: RunRequest,
        build: Mapping[str, Any],
        environment: Mapping[str, str],
        secrets: Sequence[str],
        capability: CapabilityResult,
        prompt: str,
    ) -> Invocation:
        empty_skills = request.run_dir / "operator" / "empty_kimi_skills"
        empty_skills.mkdir(exist_ok=True)
        command = [
            request.binary or "kimi",
            "--model",
            request.model,
            "--prompt",
            prompt,
            "--output-format",
            "stream-json",
            "--skills-dir",
            str(empty_skills),
        ]
        return Invocation(
            argv=command,
            environment=dict(environment),
            secrets=[],
            stdin_text=None,
            metadata={
                "thinking": "on_native",
                "fallback_model": None,
                "skills_dir": "operator/empty_kimi_skills",
            },
        )

    def interpret(
        self,
        stdout_path: Path,
        stderr_path: Path,
        return_code: int | None,
        termination: str,
    ) -> HarnessObservation:
        lines = stdout_path.read_text(encoding="utf-8", errors="replace").splitlines()
        events = _json_lines("\n".join(lines))
        final_message = ""
        normalized = []
        session_id = None
        for line_number, line in enumerate(lines, start=1):
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                normalized.append(
                    {
                        "event_kind": "unknown_non_json",
                        "raw_locator": f"operator/stdout.log:{line_number}",
                    }
                )
                continue
            if not isinstance(event, dict):
                continue
            event_type = str(
                event.get("type")
                or event.get("event")
                or event.get("role")
                or "unknown"
            )
            content = event.get("content") or event.get("text") or event.get("result")
            if isinstance(content, str) and event.get("role") == "assistant":
                final_message = content
            if event_type == "session.resume_hint":
                session_id = event.get("session_id")
            tool_names = [
                call.get("function", {}).get("name")
                for call in event.get("tool_calls", [])
                if isinstance(call, dict) and isinstance(call.get("function"), dict)
            ] or [event.get("tool_name") or event.get("toolName")]
            for tool_name in tool_names:
                normalized.append(
                    {
                        "event_kind": event_type,
                        "tool_name": tool_name,
                        "usage": event.get("usage"),
                        "denial": "denied"
                        in json.dumps(event, ensure_ascii=False).lower(),
                        "raw_locator": f"operator/stdout.log:{line_number}",
                    }
                )
        return HarnessObservation(
            final_message=final_message,
            token_usage=_usage(events),
            model_usage=[],
            normalized_events=normalized,
            metadata={
                "trace_format": "kimi_stream_json",
                "session_id": session_id,
                "usage_unavailable_reason": (
                    None
                    if any(isinstance(event.get("usage"), dict) for event in events)
                    else "Kimi stream-json 0.39.1 exposes no token usage"
                ),
            },
        )

    def legacy_run_fields(self, capability: CapabilityResult) -> dict[str, Any]:
        return {"kimi_code_version": capability.state.get("version")}

    def handoff_filesystem_enforcement(self, capability: CapabilityResult) -> str:
        return "not_provided"
