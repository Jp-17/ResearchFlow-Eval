"""Explicitly inherit existing Claude authentication without exposing secrets."""

import json
import os
from pathlib import Path

from .errors import ContractError

AUTH_FIELDS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL")


def claude_auth_contract():
    source = Path.home() / ".claude/settings.json"
    values = json.loads(source.read_text()).get("env", {}) if source.exists() else {}
    return {
        "settings_source": str(source),
        "provider_base_url": values.get("ANTHROPIC_BASE_URL")
        or os.environ.get("ANTHROPIC_BASE_URL"),
        "auth_fields": [k for k in AUTH_FIELDS if values.get(k) or os.environ.get(k)],
        "opus_alias_model": "claude-opus-5",
        "effort_policy": "unspecified",
    }


def claude_environment(contract):
    source = Path(contract["settings_source"])
    values = json.loads(source.read_text()).get("env", {}) if source.exists() else {}
    environment = dict(os.environ)
    for key in AUTH_FIELDS:
        if values.get(key):
            environment[key] = str(values[key])
    if environment.get("ANTHROPIC_BASE_URL") != contract["provider_base_url"]:
        raise ContractError("Claude provider endpoint differs from packet")
    effort_keys = [
        "CLAUDE_CODE_EFFORT_LEVEL",
        "MAX_THINKING_TOKENS",
        "CLAUDE_CODE_DISABLE_ADAPTIVE_THINKING",
    ]
    if any(environment.get(k) or values.get(k) for k in effort_keys):
        raise ContractError("unexpected Claude effort override; refreeze configuration")
    environment["ANTHROPIC_DEFAULT_OPUS_MODEL"] = contract["opus_alias_model"]
    return environment


def claude_effort_status(executable, environment, directory):
    """Query the CLI's local command; never ask the model to self-report effort."""
    import subprocess

    result = subprocess.run(
        [
            executable,
            "--print",
            "--output-format",
            "json",
            "--model",
            "opus",
            "--restricted",
            "--safe-mode",
            "--strict-mcp-config",
            "--tools",
            "",
            "--no-session-persistence",
            "/effort status",
        ],
        cwd=directory,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
        timeout=None,
    )
    try:
        status = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ContractError("Claude effort status is not JSON") from exc
    if (
        result.returncode
        or status.get("is_error")
        or status.get("local_command") != "effort"
        or status.get("num_turns") != 0
        or status.get("modelUsage")
        or status.get("result") != "Effort level: auto (currently high)"
    ):
        raise ContractError(
            "Claude default effort contract changed or cannot be verified"
        )
    return {
        "explicit_effort": None,
        "cli_reported_default": "high",
        "local_status": status["result"],
        "provider_effort_independently_reported": None,
        "provider_calls": 0,
        "raw_local_status": status,
    }
