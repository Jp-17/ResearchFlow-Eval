"""Per-evaluation transport identity, separate from immutable scientific assets."""

from decimal import Decimal, InvalidOperation
from typing import Any

from .errors import ContractError
from .hashing import sha256_json


def validate_limits(timeout_seconds: int | None, max_budget_usd: str | None) -> None:
    if timeout_seconds is not None and (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, int)
        or timeout_seconds <= 0
    ):
        raise ContractError("timeout_seconds must be a positive integer or null")
    if max_budget_usd is not None:
        try:
            value = Decimal(str(max_budget_usd))
        except (InvalidOperation, ValueError) as exc:
            raise ContractError("max_budget_usd must be positive or null") from exc
        if not value.is_finite() or value <= 0:
            raise ContractError("max_budget_usd must be positive or null")


def validate_judge_config(config: dict[str, Any]) -> None:
    expected = {
        "claude_cli": ("opus", "claude-opus-5", None),
        "codex_cli": ("gpt-6-astra", "gpt-6-astra", "xhigh"),
    }
    identity = (
        config.get("requested_model"),
        config.get("exact_model_id"),
        config.get("effort"),
    )
    if (
        config.get("transport") not in expected
        or identity != expected[config["transport"]]
    ):
        raise ContractError("unsupported judge identity/effort")
    validate_limits(config["timeout_seconds"], config["max_budget_usd"])
    if config["transport"] == "codex_cli" and config["max_budget_usd"] is not None:
        raise ContractError("Codex CLI does not implement a USD budget cap")


def judge_attempt(attempt: str, config: dict[str, Any] | None) -> str:
    if config is None:
        return attempt
    validate_judge_config(config)
    return f"{attempt}-judge-{sha256_json(config)[:16]}"


def judge_profile(config: dict[str, Any] | None) -> dict[str, Any]:
    if config is None:
        return {}
    validate_judge_config(config)
    return {
        "judge_requested_model": config["requested_model"],
        "judge_exact_model_id": config["exact_model_id"],
        "judge_config": config,
        "judge_config_sha256": sha256_json(config),
    }
