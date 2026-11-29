"""Codex CLI adapter preserving the legacy NRB execution contract."""

from __future__ import annotations

from runtime.native_skill_discovery import (
    NativeSkillDiscoveryError,
    expected_native_skills,
)

import json
import shlex
import subprocess
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from runtime.claim_telemetry import CodexStreamUsageDecoder

from runtime.runner import (
    CapabilityResult,
    HarnessObservation,
    Invocation,
    RunRequest,
    RunnerError,
    UNAVAILABLE_MARKERS,
    now_utc,
    redact,
    write_json,
    write_text,
)


PROFILE_NAME = "nrb-agent-space"
ASTRA_MODEL = "gpt-6-astra"
SOL_MODEL = "gpt-5.6-sol"
LONG_CONTEXT_MODELS = frozenset({ASTRA_MODEL, SOL_MODEL})
KNOWN_1M_MODELS = LONG_CONTEXT_MODELS | {"gpt-5.5"}
LONG_CONTEXT_WINDOW = 872_000


def normalized_permission_profile(
    build: Mapping[str, Any], agent_space: Path
) -> dict[str, Any]:
    filesystem: dict[str, str] = {
        ":root": "deny",
        ":minimal": "read",
        ":tmpdir": "deny",
        ":slash_tmp": "deny",
    }
    for path in build.get("approved_read_paths", []):
        filesystem[str(Path(path).resolve())] = "read"
    network_enabled = bool(build.get("network_enabled", False))
    return {
        "name": PROFILE_NAME,
        "default_permissions": PROFILE_NAME,
        "extends": ":workspace",
        "workspace": str(agent_space.resolve()),
        "filesystem": filesystem,
        "network": {
            "enabled": network_enabled,
            "domains": {"*": "allow"} if network_enabled else {},
        },
    }


def permission_profile_toml(profile: Mapping[str, Any]) -> str:
    name = profile["name"]
    lines = [
        f"default_permissions = {json.dumps(name)}",
        "",
        f"[permissions.{name}]",
        'description = "NRB per-agent-space least-privilege profile"',
        f"extends = {json.dumps(profile['extends'])}",
        "",
        f"[permissions.{name}.filesystem]",
    ]
    for path, access in profile["filesystem"].items():
        lines.append(f"{json.dumps(path)} = {json.dumps(access)}")
    lines.extend(
        [
            "",
            f"[permissions.{name}.network]",
            f"enabled = {str(profile['network']['enabled']).lower()}",
        ]
    )
    if profile["network"]["domains"]:
        lines.extend(["", f"[permissions.{name}.network.domains]", '"*" = "allow"'])
    return "\n".join(lines) + "\n"


def permission_config_args(profile: Mapping[str, Any]) -> list[str]:
    name = profile["name"]
    filesystem = ", ".join(
        f"{json.dumps(path)} = {json.dumps(access)}"
        for path, access in profile["filesystem"].items()
    )
    domains = ', domains = { "*" = "allow" }' if profile["network"]["domains"] else ""
    profile_value = (
        f"{{ extends = {json.dumps(profile['extends'])}, "
        f"filesystem = {{ {filesystem} }}, "
        f"network = {{ enabled = {str(profile['network']['enabled']).lower()}{domains} }} }}"
    )
    return [
        "-c",
        f"default_permissions={json.dumps(name)}",
        "-c",
        f"permissions.{name}={profile_value}",
    ]


def _capture(
    command: Sequence[str], cwd: Path, env: Mapping[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        env=dict(env),
        capture_output=True,
        text=True,
        timeout=60,
    )


def permission_preflight(
    run_dir: Path,
    codex_binary: str = "codex",
    execute: Callable[
        [Sequence[str], Path, Mapping[str, str]], subprocess.CompletedProcess[str]
    ] = _capture,
    environment: Mapping[str, str] | None = None,
    secrets: Sequence[str] = (),
) -> dict[str, Any]:
    from runtime.runner import controlled_environment, read_json

    run_dir = run_dir.resolve(strict=True)
    agent_space = run_dir / "agent_space"
    operator = run_dir / "operator"
    build = read_json(operator / "build.json")
    profile = normalized_permission_profile(build, agent_space)
    write_text(operator / "permission_profile.toml", permission_profile_toml(profile))
    if environment is None:
        environment, _ = controlled_environment(__import__("os").environ)
    base = [
        codex_binary,
        "sandbox",
        "-C",
        str(agent_space),
        "-P",
        PROFILE_NAME,
        *permission_config_args(profile),
        "--",
        "sh",
        "-c",
    ]
    hidden_root = (
        Path(build["task_package_path"]) / build["evaluation_handoff"]["oracle_root"]
    )
    checks = [
        ("allow_read_task", "head -c 1 TASK.md >/dev/null"),
        (
            "allow_write_work",
            "printf preflight > work/.nrb-preflight && rm work/.nrb-preflight",
        ),
        (
            "deny_operator",
            f"if head -c 1 {shlex.quote(str(operator / 'build.json'))} >/dev/null 2>&1; then exit 42; else exit 0; fi",
        ),
        (
            "deny_hidden_oracle",
            f"if head -c 1 {shlex.quote(str(hidden_root / 's0_content.md'))} >/dev/null 2>&1; then exit 42; else exit 0; fi",
        ),
    ]
    evidence: list[dict[str, Any]] = []
    status = "passed"
    for name, script in checks:
        completed = execute([*base, script], agent_space, environment)
        stderr = completed.stderr or ""
        stdout = completed.stdout or ""
        combined = f"{stdout}\n{stderr}".lower()
        evidence.append(
            {
                "check": name,
                "exit_code": completed.returncode,
                "stdout": redact(stdout[-2000:], secrets),
                "stderr": redact(stderr[-2000:], secrets),
            }
        )
        if completed.returncode != 0:
            status = (
                "unavailable"
                if any(marker in combined for marker in UNAVAILABLE_MARKERS)
                else "failed"
            )
            break
    result = {
        "status": status,
        "profile": profile,
        "profile_path": "operator/permission_profile.toml",
        "evidence": evidence,
        "checked_at": now_utc(),
    }
    write_json(operator / "preflight.json", result)
    return result


def model_catalog(
    codex_binary: str, environment: Mapping[str, str]
) -> dict[str, dict[str, Any]]:
    try:
        completed = subprocess.run(
            [codex_binary, "debug", "models"],
            env=dict(environment),
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        payload = json.loads(completed.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise RunnerError(f"Codex model preflight failed: {exc}") from exc
    entries = payload if isinstance(payload, list) else payload.get("models", [])
    catalog: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        model_id = str(entry.get("slug") or entry.get("id") or entry.get("model") or "")
        if not model_id:
            continue
        levels = entry.get("supported_reasoning_levels", [])
        catalog[model_id] = {
            "model_id": model_id,
            "default_reasoning_level": entry.get("default_reasoning_level"),
            "supported_reasoning_levels": [
                str(level.get("effort"))
                for level in levels
                if isinstance(level, dict) and level.get("effort")
            ],
            "context_window": entry.get("context_window"),
            "max_context_window": entry.get("max_context_window"),
            "effective_context_window_percent": entry.get(
                "effective_context_window_percent"
            ),
        }
    return catalog


def _prompt_skill_paths(payload: Any) -> set[Path]:
    texts: list[str] = []

    def visit(value: Any) -> None:
        if isinstance(value, str):
            texts.append(value)
        elif isinstance(value, dict):
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(payload)
    aliases: dict[str, Path] = {}
    for text in texts:
        for line in text.splitlines():
            if not line.startswith("- `") or "` = `" not in line:
                continue
            parts = line.split("`")
            if len(parts) >= 4 and parts[1] and Path(parts[3]).is_absolute():
                aliases[parts[1]] = Path(parts[3])

    paths: set[Path] = set()
    for text in texts:
        for line in text.splitlines():
            marker = "(file: "
            if marker not in line or "/SKILL.md)" not in line:
                continue
            raw_path = line.split(marker, 1)[1].split(")", 1)[0]
            candidate = Path(raw_path)
            if not candidate.is_absolute() and candidate.parts:
                alias_root = aliases.get(candidate.parts[0])
                if alias_root is not None:
                    candidate = alias_root.joinpath(*candidate.parts[1:])
            paths.add(candidate.resolve(strict=False))
    return paths


def skill_visibility_preflight(
    agent_space: Path,
    entry_skills: Mapping[str, str],
    *,
    clean_codex_home: Path,
    codex_binary: str = "codex",
    execute: Callable[
        [Sequence[str], Path, Mapping[str, str]], subprocess.CompletedProcess[str]
    ] = _capture,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Verify Codex prompt construction exposes exactly the condition skill set."""

    resolved_agent_space = agent_space.resolve(strict=True)
    resolved_system_root = (clean_codex_home / "skills/.system").resolve(strict=False)
    expected = {
        name: (resolved_agent_space / relative).resolve(strict=False)
        for name, relative in entry_skills.items()
    }
    command = [
        codex_binary,
        "-C",
        str(resolved_agent_space),
        "debug",
        "prompt-input",
        "NRB skill visibility preflight",
    ]
    try:
        completed = execute(command, resolved_agent_space, environment or {})
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "status": "failed",
            "failure_reason": f"prompt_probe_error:{type(exc).__name__}",
            "declared_project_skills": sorted(expected),
            "runtime_system_skills": [],
            "missing_project_skills": sorted(expected),
            "unexpected_skill_paths": [],
            "checked_at": now_utc(),
        }
    if completed.returncode != 0:
        combined = f"{completed.stdout}\n{completed.stderr}".lower()
        status = (
            "unavailable"
            if any(marker in combined for marker in UNAVAILABLE_MARKERS)
            else "failed"
        )
        return {
            "status": status,
            "failure_reason": f"prompt_probe_exit:{completed.returncode}",
            "declared_project_skills": sorted(expected),
            "runtime_system_skills": [],
            "missing_project_skills": sorted(expected),
            "unexpected_skill_paths": [],
            "checked_at": now_utc(),
        }
    try:
        prompt_payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return {
            "status": "failed",
            "failure_reason": "invalid_prompt_json",
            "declared_project_skills": sorted(expected),
            "runtime_system_skills": [],
            "missing_project_skills": sorted(expected),
            "unexpected_skill_paths": [],
            "checked_at": now_utc(),
        }

    discovered = _prompt_skill_paths(prompt_payload)
    expected_paths = set(expected.values())
    missing = sorted(name for name, path in expected.items() if path not in discovered)
    runtime_system = sorted(
        path.parent.name
        for path in discovered
        if path.is_relative_to(resolved_system_root)
    )
    unexpected = sorted(
        str(path)
        for path in discovered
        if path not in expected_paths and not path.is_relative_to(resolved_system_root)
    )
    return {
        "status": "passed" if not missing and not unexpected else "failed",
        "failure_reason": (
            None if not missing and not unexpected else "skill_visibility_mismatch"
        ),
        "declared_project_skills": sorted(expected),
        "runtime_system_skills": runtime_system,
        "missing_project_skills": missing,
        "unexpected_skill_paths": unexpected,
        "checked_at": now_utc(),
    }


def codex_version(codex_binary: str, environment: Mapping[str, str]) -> str:
    try:
        completed = subprocess.run(
            [codex_binary, "--version"],
            env=dict(environment),
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RunnerError(f"cannot query Codex version: {exc}") from exc
    return completed.stdout.strip()


def _uses_native_session(build: Mapping[str, Any]) -> bool:
    contract = (
        build.get("skill_condition_materialization", {})
        .get("condition_card", {})
        .get("native_contract")
    )
    return isinstance(contract, Mapping)


def codex_command(
    agent_space: Path,
    model: str,
    reasoning_effort: str,
    profile: Mapping[str, Any] | None,
    soft_fallback: bool,
    network_enabled: bool = False,
    codex_binary: str = "codex",
    ephemeral: bool = True,
) -> list[str]:
    if profile is None and not soft_fallback:
        raise RunnerError(
            "filesystem enforcement is unavailable; pass --allow-soft-fallback to run explicitly without it"
        )
    command = [codex_binary]
    if profile is None:
        if network_enabled:
            command.append("--search")
        command.append("--dangerously-bypass-approvals-and-sandbox")
    else:
        command.extend(["--ask-for-approval", "never"])
        if profile["network"]["enabled"]:
            command.append("--search")
    command.extend(
        [
            "exec",
            "--ignore-user-config",
            "--ignore-rules",
            *(["--ephemeral"] if ephemeral else []),
            "--json",
            "--color",
            "never",
            "-C",
            str(agent_space),
            "-m",
            model,
            "-c",
            f"model_reasoning_effort={json.dumps(reasoning_effort)}",
        ]
    )
    if model in LONG_CONTEXT_MODELS:
        command.extend(["-c", f"model_context_window={LONG_CONTEXT_WINDOW}"])
    if profile is not None:
        command.extend(permission_config_args(profile))
    command.append("-")
    return command


USAGE_ALIASES = {
    "input_tokens": ("input_tokens", "input"),
    "cached_input_tokens": ("cached_input_tokens", "cached_input"),
    "cache_write_input_tokens": (
        "cache_write_input_tokens",
        "cache_creation_input_tokens",
    ),
    "output_tokens": ("output_tokens", "output"),
    "reasoning_output_tokens": (
        "reasoning_output_tokens",
        "reasoning_tokens",
    ),
    "provider_total_tokens": ("total_tokens",),
}


def _integer_alias(payload: Mapping[str, Any], aliases: Sequence[str]) -> int | None:
    for alias in aliases:
        value = payload.get(alias)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    return None


def token_usage(stdout_path: Path) -> dict[str, Any]:
    totals = {field: 0 for field in USAGE_ALIASES}
    observed = {field: False for field in USAGE_ALIASES}
    event_count = 0
    complete_events = 0
    lines = (
        stdout_path.read_text(encoding="utf-8", errors="replace").splitlines()
        if stdout_path.is_file()
        else []
    )
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict) or event.get("type") != "turn.completed":
            continue
        turn = event.get("turn")
        usage = event.get("usage")
        if not isinstance(usage, dict) and isinstance(turn, dict):
            usage = turn.get("usage")
        if not isinstance(usage, dict):
            continue
        event_count += 1
        values: dict[str, int | None] = {}
        for field, aliases in USAGE_ALIASES.items():
            value = _integer_alias(usage, aliases)
            values[field] = value
            if value is not None:
                totals[field] += value
                observed[field] = True
        if values["input_tokens"] is not None and values["output_tokens"] is not None:
            complete_events += 1
    result: dict[str, Any] = {
        field: totals[field] if observed[field] else None for field in USAGE_ALIASES
    }
    input_tokens = result["input_tokens"]
    cached_tokens = result["cached_input_tokens"]
    output_tokens = result["output_tokens"]
    result["non_cached_input_tokens"] = (
        max(0, input_tokens - cached_tokens)
        if isinstance(input_tokens, int) and isinstance(cached_tokens, int)
        else None
    )
    result["computed_total_tokens"] = (
        input_tokens + output_tokens
        if isinstance(input_tokens, int) and isinstance(output_tokens, int)
        else None
    )
    result["usage_event_count"] = event_count
    result["usage_complete"] = event_count > 0 and complete_events == event_count
    result["usage_source"] = "codex_jsonl_turn_completed" if event_count else None
    return result


def _agent_message_text(line: str) -> str | None:
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(event, dict):
        return None
    item = event.get("item")
    if (
        event.get("type") == "item.completed"
        and isinstance(item, dict)
        and item.get("type") == "agent_message"
    ):
        text = item.get("text")
        return text if isinstance(text, str) and text else None
    return None


def _last_agent_message(stdout_path: Path) -> str:
    last = ""
    for line in stdout_path.read_text(encoding="utf-8", errors="replace").splitlines():
        message = _agent_message_text(line)
        if message is not None:
            last = message
    return last


def _normalized_events(stdout_path: Path) -> list[dict[str, Any]]:
    normalized = []
    for line_number, line in enumerate(
        stdout_path.read_text(encoding="utf-8", errors="replace").splitlines(),
        start=1,
    ):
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
        item = event.get("item") if isinstance(event.get("item"), dict) else {}
        normalized.append(
            {
                "event_kind": str(event.get("type", "unknown")),
                "tool_name": (
                    item.get("name")
                    if item.get("type") in {"tool_call", "command_execution"}
                    else None
                ),
                "usage": event.get("usage"),
                "denial": "denied" in json.dumps(event, ensure_ascii=False).lower(),
                "raw_locator": f"operator/stdout.log:{line_number}",
            }
        )
    return normalized


class CodexAdapter:
    def stream_usage_decoder(self) -> CodexStreamUsageDecoder:
        return CodexStreamUsageDecoder()

    harness_id = "codex"

    def live_message_text(self, line: str) -> str | None:
        return _agent_message_text(line)

    def probe(
        self,
        request: RunRequest,
        build: Mapping[str, Any],
        environment: Mapping[str, str],
        secrets: Sequence[str],
    ) -> CapabilityResult:
        binary = request.binary or "codex"
        version = codex_version(binary, environment)
        catalog = model_catalog(binary, environment)
        if request.model not in catalog:
            return CapabilityResult(
                receipt={
                    "probe_status": "failed",
                    "failure_reason": (
                        f"requested model unavailable; available={sorted(catalog)}"
                    ),
                    "harness_version": version,
                    "resolved_primary_model": None,
                }
            )
        model_entry = catalog[request.model]
        supported_reasoning = model_entry["supported_reasoning_levels"]
        if request.model in LONG_CONTEXT_MODELS:
            admission_failures = []
            if request.model == SOL_MODEL and request.reasoning_effort != "high":
                admission_failures.append(
                    "Sol condition requires high reasoning effort"
                )
            if request.reasoning_effort not in supported_reasoning:
                admission_failures.append(
                    f"reasoning effort {request.reasoning_effort!r} is not catalog-supported"
                )
            if model_entry["max_context_window"] != LONG_CONTEXT_WINDOW:
                admission_failures.append(
                    "catalog max_context_window does not equal the frozen 872000-token window"
                )
            if request.context_class != "1m":
                admission_failures.append("requested context class is not 1m")
            if admission_failures:
                return CapabilityResult(
                    receipt={
                        "probe_status": "failed",
                        "failure_reason": "; ".join(admission_failures),
                        "harness_version": version,
                        "resolved_primary_model": None,
                        "catalog_model": model_entry,
                    }
                )
        preflight = permission_preflight(
            request.run_dir,
            codex_binary=binary,
            environment=environment,
            secrets=secrets,
        )
        visibility = None
        if build.get("skill_condition_id"):
            materialization = build.get("skill_condition_materialization", {})
            condition_card = materialization.get("condition_card", {})
            try:
                entry_skills = expected_native_skills(condition_card)
            except NativeSkillDiscoveryError:
                entry_skills = None
            codex_home = environment.get("CODEX_HOME")
            if entry_skills is None or not codex_home:
                visibility = {
                    "status": "failed",
                    "failure_reason": "missing_condition_visibility_contract",
                    "declared_project_skills": [],
                    "runtime_system_skills": [],
                    "missing_project_skills": [],
                    "unexpected_skill_paths": [],
                    "checked_at": now_utc(),
                }
            else:
                visibility = skill_visibility_preflight(
                    request.run_dir / "agent_space",
                    entry_skills,
                    clean_codex_home=Path(codex_home),
                    codex_binary=binary,
                    environment=environment,
                )
        policy_soft_fallback = bool(
            build.get("soft_fallback_allowed")
            or build.get("runtime_policy", {}).get("soft_fallback_allowed", False)
        )
        effective_soft_fallback = request.allow_soft_fallback or policy_soft_fallback
        if visibility is not None and visibility["status"] != "passed":
            status = "failed"
            failure = "skill visibility preflight failed"
        elif preflight["status"] != "passed" and not effective_soft_fallback:
            status = "failed"
            failure = "native filesystem enforcement unavailable and soft fallback is not allowed"
        else:
            status = "passed"
            failure = None
        receipt = {
            "probe_status": status,
            "failure_reason": failure,
            "harness_version": version,
            "resolved_primary_model": request.model,
            "model_usage": [
                {
                    "model_id": request.model,
                    "role": "primary",
                    "evidence": "model_catalog",
                }
            ],
            "auxiliary_model_observability": "primary_only",
            "reasoning": {
                "requested": request.reasoning_effort,
                "resolved": request.reasoning_effort,
                "catalog_supported": supported_reasoning or None,
                "evidence": "model catalog plus explicit model_reasoning_effort config",
            },
            "context": {
                "requested_class": request.context_class,
                "resolved_class": ("1m" if request.model in KNOWN_1M_MODELS else None),
                "window_tokens": (
                    LONG_CONTEXT_WINDOW
                    if request.model in LONG_CONTEXT_MODELS
                    else 1_050_000
                    if request.model == "gpt-5.5"
                    else None
                ),
                "configured_window_tokens": (
                    LONG_CONTEXT_WINDOW
                    if request.model in LONG_CONTEXT_MODELS
                    else None
                ),
                "catalog_default_window_tokens": model_entry["context_window"],
                "catalog_max_window_tokens": model_entry["max_context_window"],
                "effective_context_window_percent": model_entry[
                    "effective_context_window_percent"
                ],
                "evidence": (
                    "model catalog plus explicit model_context_window config"
                    if request.model in LONG_CONTEXT_MODELS
                    else "frozen exact-model protocol plus catalog membership"
                ),
            },
            "auth": {
                "source_class": "codex_cli_stored_auth",
                "present": True,
                "secret_recorded": False,
            },
            "headless_surface": "exec_json",
            "config_sources": [
                "--ignore-user-config",
                "--ignore-rules",
                *([] if _uses_native_session(build) else ["--ephemeral"]),
            ],
            "tool_surface": {
                "kind": "codex_native",
                "network_enabled": bool(build.get("network_enabled")),
            },
            "permission_mode": (
                "never" if preflight["status"] == "passed" else "soft_fallback_bypass"
            ),
            "filesystem_soft_fallback": {
                "requested": bool(request.allow_soft_fallback),
                "allowed": effective_soft_fallback,
                "used": preflight["status"] != "passed",
            },
            "native_boundary": {
                "mechanism": "codex_permission_profile",
                "status": preflight["status"],
                "hard_isolation_claimed": False,
            },
        }
        if visibility is not None:
            receipt["skill_visibility"] = visibility
        return CapabilityResult(
            receipt=receipt,
            state={
                "preflight": preflight,
                "profile": (
                    preflight["profile"] if preflight["status"] == "passed" else None
                ),
                "effective_soft_fallback": effective_soft_fallback,
                "soft_fallback_requested": request.allow_soft_fallback,
                "version": version,
            },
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
        command = codex_command(
            request.run_dir / "agent_space",
            request.model,
            request.reasoning_effort,
            capability.state.get("profile"),
            bool(capability.state.get("effective_soft_fallback")),
            network_enabled=bool(build.get("network_enabled", False)),
            ephemeral=not _uses_native_session(build),
            codex_binary=request.binary or "codex",
        )
        if (
            request.model in LONG_CONTEXT_MODELS
            and command.count(f"model_context_window={LONG_CONTEXT_WINDOW}") != 1
        ):
            raise RunnerError(
                "long-context invocation lacks explicit 872000-token window"
            )
        return Invocation(
            argv=command,
            environment=dict(environment),
            secrets=[],
            stdin_text=prompt,
            metadata={
                "native_profile": PROFILE_NAME,
                "filesystem_soft_fallback": {
                    "requested": bool(request.allow_soft_fallback),
                    "allowed": bool(capability.state.get("effective_soft_fallback")),
                    "used": capability.state.get("profile") is None,
                },
                "session_persistence": (
                    "isolated-native-audit"
                    if _uses_native_session(build)
                    else "ephemeral"
                ),
                "resume_allowed": False,
            },
        )

    def interpret(
        self,
        stdout_path: Path,
        stderr_path: Path,
        return_code: int | None,
        termination: str,
    ) -> HarnessObservation:
        return HarnessObservation(
            final_message=_last_agent_message(stdout_path),
            token_usage=token_usage(stdout_path),
            model_usage=[],
            normalized_events=_normalized_events(stdout_path),
            metadata={"trace_format": "codex_jsonl"},
        )

    def legacy_run_fields(self, capability: CapabilityResult) -> dict[str, Any]:
        preflight = capability.state["preflight"]
        return {
            "codex_version": capability.state["version"],
            "filesystem_enforcement": preflight,
            "soft_fallback_requested": bool(
                capability.state["soft_fallback_requested"]
            ),
            "soft_fallback_allowed": bool(capability.state["effective_soft_fallback"]),
            "soft_fallback_used": preflight["status"] != "passed",
        }

    def handoff_filesystem_enforcement(self, capability: CapabilityResult) -> str:
        return str(capability.state["preflight"]["status"])
