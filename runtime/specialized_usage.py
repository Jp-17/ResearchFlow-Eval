"""Normalized provider usage accounting for WP6 specialized systems."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Mapping, Protocol


PROVIDER_USAGE_PROTOCOL = "provider-usage/v1"
TOKEN_FIELDS = (
    "input",
    "cached_input",
    "cache_write",
    "output",
    "reasoning",
    "total",
)


class ProviderUsageError(RuntimeError):
    """Raised when provider usage is missing, inconsistent, or over cap."""


@dataclass(frozen=True)
class UsageCollectionContext:
    execution_root: Path
    environment: Mapping[str, str]
    writable_roots: Mapping[str, Path]
    condition_manifest: Mapping[str, Any]
    elapsed_seconds: float


class ProviderUsageCollector(Protocol):
    collector_id: str

    def collect(self, context: UsageCollectionContext) -> Mapping[str, Any]: ...


def _nonnegative_integer(value: Any, label: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ProviderUsageError(f"{label} must be a non-negative integer")
    return value


def _tokens(value: Any, *, allow_unavailable_total: bool) -> dict[str, int | None]:
    if not isinstance(value, Mapping):
        raise ProviderUsageError("tokens must be an object")
    unknown = set(value) - set(TOKEN_FIELDS)
    if unknown:
        raise ProviderUsageError("tokens contains unknown fields")
    normalized: dict[str, int | None] = {}
    for name in TOKEN_FIELDS:
        item = value.get(name)
        normalized[name] = (
            None if item is None else _nonnegative_integer(item, f"tokens.{name}")
        )
    if normalized["total"] is None:
        known = [normalized[name] for name in ("input", "cache_write", "output")]
        if any(item is None for item in known):
            if not allow_unavailable_total:
                raise ProviderUsageError("total tokens are unavailable")
        else:
            normalized["total"] = sum(int(item) for item in known)
    return normalized


def normalize_provider_usage(
    value: Mapping[str, Any],
    *,
    expected_model: str,
    model_call_cap: int | None,
    token_cap: int | None,
    cost_cap_usd: str | None,
    wall_clock_cap_seconds: int,
    elapsed_seconds: float,
) -> dict[str, Any]:
    """Validate one provider receipt and attach deterministic cap decisions."""

    if value.get("protocol_id") != PROVIDER_USAGE_PROTOCOL:
        raise ProviderUsageError("provider usage protocol is invalid")
    source = value.get("source")
    billing_class = value.get("billing_class")
    models = value.get("resolved_models")
    if not isinstance(source, str) or not source:
        raise ProviderUsageError("provider usage source is required")
    if not isinstance(billing_class, str) or not billing_class:
        raise ProviderUsageError("provider usage billing_class is required")
    if not isinstance(models, list) or any(
        not isinstance(item, str) or not item for item in models
    ):
        raise ProviderUsageError("resolved_models must be a string list")
    resolved_models = sorted(set(models))
    model_calls = _nonnegative_integer(value.get("model_calls"), "model_calls")
    if model_calls == 0 and not resolved_models:
        model_status = "not_reached"
    elif model_calls > 0 and resolved_models == [expected_model]:
        model_status = "matched"
    elif resolved_models and resolved_models != [expected_model]:
        model_status = "mismatch"
    else:
        model_status = "unverifiable"
    complete = value.get("complete") is True
    incomplete_reason = value.get("incomplete_reason")
    if not complete:
        if not isinstance(incomplete_reason, str) or not incomplete_reason:
            raise ProviderUsageError("incomplete provider usage lacks reason")
        if token_cap is not None:
            raise ProviderUsageError(
                f"provider usage is incomplete: {incomplete_reason}"
            )
    else:
        incomplete_reason = None
    tokens = _tokens(value.get("tokens"), allow_unavailable_total=token_cap is None)

    raw_cost = value.get("cost_usd")
    unavailable_reason = value.get("cost_unavailable_reason")
    cost: Decimal | None
    if raw_cost is None:
        cost = None
        if not isinstance(unavailable_reason, str) or not unavailable_reason:
            raise ProviderUsageError("unavailable cost lacks reason")
    else:
        try:
            cost = Decimal(raw_cost)
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ProviderUsageError(
                "cost_usd must be a decimal string or null"
            ) from exc
        if cost < 0:
            raise ProviderUsageError("cost_usd must be non-negative")
        raw_cost = format(cost, "f")
        unavailable_reason = None

    if cost_cap_usd is None:
        cost_status = "unavailable"
        cost_passed: bool | None = None
    elif cost is None:
        raise ProviderUsageError("metered cost cap cannot be checked")
    else:
        cap = Decimal(cost_cap_usd)
        cost_passed = cost <= cap
        cost_status = "within_cap" if cost_passed else "exceeded"
    call_unit = value.get("call_unit", "provider_request")
    if model_call_cap is None and call_unit != "completed_codex_turn":
        raise ProviderUsageError(
            "null call cap requires completed Codex turn accounting"
        )
    calls_passed = model_call_cap is None or model_calls <= model_call_cap
    tokens_passed = token_cap is None or int(tokens["total"]) <= token_cap
    time_passed = elapsed_seconds <= wall_clock_cap_seconds
    model_passed = model_status in {"matched", "not_reached"}
    passed = (
        model_passed
        and calls_passed
        and tokens_passed
        and time_passed
        and cost_passed is not False
    )
    return {
        "protocol_id": PROVIDER_USAGE_PROTOCOL,
        "source": source,
        "source_files": sorted(set(value.get("source_files", []))),
        **(
            {
                "source_records": value["source_records"],
                "accounting_semantics": value["accounting_semantics"],
            }
            if "source_records" in value
            else {}
        ),
        "billing_class": billing_class,
        "resolved_models": resolved_models,
        "model_attestation": {
            "status": model_status,
            "expected_model": expected_model,
            "observed_models": resolved_models,
            "model_calls": model_calls,
            "fallback_observed": model_status == "mismatch",
            "passed": model_passed,
        },
        "model_calls": model_calls,
        "call_unit": call_unit,
        "token_cap_enforcement": "observation_only"
        if token_cap is None
        else "post_run_admission",
        "tokens": tokens,
        "cost_usd": raw_cost,
        "cost_unavailable_reason": unavailable_reason,
        "complete": complete,
        "incomplete_reason": incomplete_reason,
        "cap_status": {
            "passed": passed,
            "model_calls": {
                "observed": model_calls,
                "cap": model_call_cap,
                "passed": calls_passed,
            },
            "tokens": {
                "observed": tokens["total"],
                "cap": token_cap,
                "passed": tokens_passed,
            },
            "cost_usd": {
                "observed": raw_cost,
                "cap": cost_cap_usd,
                "status": cost_status,
                "passed": cost_passed,
            },
            "wall_clock_seconds": {
                "observed": round(elapsed_seconds, 6),
                "cap": wall_clock_cap_seconds,
                "passed": time_passed,
            },
        },
    }


def _usage_from_mapping(value: Mapping[str, Any]) -> tuple[int, dict[str, int]]:
    usage = value.get("usage", value)
    if not isinstance(usage, Mapping):
        return 0, {}
    aliases = {
        "input": ("input_tokens", "prompt_tokens", "input"),
        "cached_input": ("cached_input_tokens", "cached_tokens", "cached_input"),
        "cache_write": (
            "cache_write_tokens",
            "cache_write_input_tokens",
            "cache_creation_input_tokens",
            "cache_write",
        ),
        "output": ("output_tokens", "completion_tokens", "output"),
        "reasoning": ("reasoning_output_tokens", "reasoning_tokens", "reasoning"),
        "total": ("total_tokens", "total"),
    }
    result: dict[str, int] = {}
    for target, names in aliases.items():
        for name in names:
            candidate = usage.get(name)
            if (
                isinstance(candidate, int)
                and not isinstance(candidate, bool)
                and candidate >= 0
            ):
                result[target] = candidate
                break
    return (1 if result else 0), result


@dataclass(frozen=True)
class CodexJsonlUsageCollector:
    """Collect per-turn Codex JSONL usage emitted below declared writable roots."""

    expected_model: str
    billing_class: str
    cost_unavailable_reason: str
    glob: str = "**/*.jsonl"
    collector_id: str = "codex-jsonl"

    def collect(self, context: UsageCollectionContext) -> Mapping[str, Any]:
        calls = 0
        totals = {name: 0 for name in TOKEN_FIELDS}
        found_fields: set[str] = set()
        source_files: list[str] = []
        models: set[str] = set()
        for root_id, root in sorted(context.writable_roots.items()):
            for path in sorted(root.glob(self.glob)):
                if not path.is_file():
                    continue
                relative = f"{root_id}/{path.relative_to(root).as_posix()}"
                used = False
                for line in path.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines():
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(event, Mapping):
                        continue
                    model = event.get("model") or event.get("model_id")
                    if isinstance(model, str) and model:
                        models.add(model)
                    increment, parsed = _usage_from_mapping(event)
                    if increment:
                        calls += increment
                        used = True
                        for name, count in parsed.items():
                            totals[name] += count
                            found_fields.add(name)
                if used:
                    source_files.append(relative)
        if "total" not in found_fields and {"input", "output"} <= found_fields:
            totals["total"] = totals["input"] + totals["cache_write"] + totals["output"]
            found_fields.add("total")
        complete = bool(calls and source_files and models and "total" in found_fields)
        return {
            "protocol_id": PROVIDER_USAGE_PROTOCOL,
            "source": self.collector_id,
            "source_files": source_files,
            "billing_class": self.billing_class,
            "resolved_models": sorted(models),
            "model_calls": calls,
            "call_unit": "completed_codex_turn",
            "tokens": {
                name: totals[name] if name in found_fields else None
                for name in TOKEN_FIELDS
            },
            "cost_usd": None,
            "cost_unavailable_reason": self.cost_unavailable_reason,
            "complete": complete,
            "incomplete_reason": (
                None if complete else "no complete Codex usage events found"
            ),
        }


def _canonical_tokens(value: Mapping[str, Any]) -> dict[str, int | None]:
    aliases = {
        "input": ("input_tokens", "prompt_tokens"),
        "cached_input": ("cache_read_input_tokens", "cached_input_tokens"),
        "cache_write": (
            "cache_creation_input_tokens",
            "cache_write_input_tokens",
            "cache_write_tokens",
        ),
        "output": ("output_tokens", "completion_tokens"),
        "reasoning": (
            "thought_tokens",
            "reasoning_output_tokens",
            "reasoning_tokens",
        ),
        "total": ("total_tokens",),
    }
    result: dict[str, int | None] = {}
    for target, names in aliases.items():
        result[target] = None
        for name in names:
            candidate = value.get(name)
            if (
                isinstance(candidate, int)
                and not isinstance(candidate, bool)
                and candidate >= 0
            ):
                result[target] = candidate
                break
    return result


@dataclass(frozen=True)
class AcpxSessionUsageCollector:
    """Use acpx cumulative totals once and request records only as call count."""

    expected_model: str
    billing_class: str = "subscription_oauth"
    cost_unavailable_reason: str = (
        "subscription OAuth does not expose attributable USD cost"
    )
    collector_id: str = "acpx-session-record"

    def collect(self, context: UsageCollectionContext) -> Mapping[str, Any]:
        raw_home = context.environment.get("HOME")
        session_root = (
            Path(raw_home) / ".acpx" / "sessions"
            if isinstance(raw_home, str) and raw_home
            else context.execution_root / "home" / ".acpx" / "sessions"
        )
        records: list[tuple[Path, Mapping[str, Any]]] = []
        incomplete = False
        if session_root.is_dir():
            for path in sorted(session_root.glob("*.json")):
                try:
                    value = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    incomplete = True
                    continue
                if (
                    path.name == "index.json"
                    and isinstance(value, Mapping)
                    and set(value) == {"schema", "files", "entries"}
                ):
                    continue
                if isinstance(value, Mapping):
                    records.append((path, value))
        models: set[str] = set()
        totals = {name: 0 for name in TOKEN_FIELDS}
        known_fields: set[str] = set()
        calls = 0
        source_files: list[str] = []
        for path, record in records:
            acpx = record.get("acpx", {})
            model = acpx.get("current_model_id") if isinstance(acpx, Mapping) else None
            usage = record.get("cumulative_token_usage")
            per_request = record.get("request_token_usage")
            if (
                not isinstance(model, str)
                or not model
                or not isinstance(usage, Mapping)
            ):
                incomplete = True
                continue
            if not isinstance(per_request, Mapping) or not per_request:
                incomplete = True
                continue
            parsed = _canonical_tokens(usage)
            if parsed["total"] is None:
                if parsed["input"] is None or parsed["output"] is None:
                    incomplete = True
                else:
                    parsed["total"] = (
                        parsed["input"]
                        + (parsed["cache_write"] or 0)
                        + parsed["output"]
                    )
            for name, count in parsed.items():
                if count is not None:
                    totals[name] += count
                    known_fields.add(name)
            calls += len(per_request)
            models.add(model)
            source_files.append(
                f"home/.acpx/sessions/{path.relative_to(session_root).as_posix()}"
            )
        if "total" not in known_fields and {"input", "output"} <= known_fields:
            totals["total"] = totals["input"] + totals["cache_write"] + totals["output"]
            known_fields.add("total")
        complete = bool(
            calls
            and source_files
            and models
            and "total" in known_fields
            and not incomplete
        )
        return {
            "protocol_id": PROVIDER_USAGE_PROTOCOL,
            "source": self.collector_id,
            "source_files": source_files,
            "billing_class": self.billing_class,
            "resolved_models": sorted(models),
            "model_calls": calls,
            "call_unit": "acp_request",
            "tokens": {
                name: totals[name] if name in known_fields else None
                for name in TOKEN_FIELDS
            },
            "cost_usd": None,
            "cost_unavailable_reason": self.cost_unavailable_reason,
            "complete": complete,
            "incomplete_reason": (
                None if complete else "no complete acpx session usage record found"
            ),
        }


def _deepscientist_run_markers(path: Path) -> list[int]:
    parts = path.parts
    return [
        index
        for index in range(len(parts) - 1)
        if parts[index : index + 2] == (".ds", "runs")
    ]


def _is_deepscientist_run_artifact(path: Path) -> bool:
    return bool(_deepscientist_run_markers(path))


def _is_deepscientist_worktree_run_snapshot(path: Path) -> bool:
    """Exclude copied `.ds/runs` trees nested inside a DS worktree snapshot."""

    markers = _deepscientist_run_markers(path)
    return bool(markers and "worktrees" in path.parts[: markers[-1]])


def _deepscientist_rollout_usage(
    stdout_path: Path,
) -> tuple[dict[str, int | None], set[str], Path] | None:
    """Recover final native Codex counters by the unique stdout thread ID."""

    thread_ids: set[str] = set()
    try:
        for line in stdout_path.read_text(
            encoding="utf-8", errors="replace"
        ).splitlines():
            try:
                outer = json.loads(line)
                event = json.loads(outer.get("line", "{}"))
            except (json.JSONDecodeError, AttributeError, TypeError):
                continue
            if event.get("type") == "thread.started" and isinstance(
                event.get("thread_id"), str
            ):
                thread_ids.add(event["thread_id"])
    except OSError:
        return None
    if len(thread_ids) != 1:
        return None
    thread_id = next(iter(thread_ids))
    ds_root = next(
        (parent for parent in stdout_path.parents if parent.name == ".ds"), None
    )
    if ds_root is None:
        return None
    candidates = sorted(
        path
        for path in ds_root.glob("worktrees/*/.ds/codex-home/sessions/**/*.jsonl")
        if thread_id in path.name
    )
    if len(candidates) != 1:
        return None
    path = candidates[0]
    session_id: str | None = None
    models: set[str] = set()
    latest: Mapping[str, Any] | None = None
    try:
        for line in path.read_bytes().splitlines():
            event = json.loads(line)
            payload = event.get("payload", {})
            if event.get("type") == "session_meta":
                session_id = payload.get("id")
            elif event.get("type") == "turn_context":
                model = payload.get("model")
                if isinstance(model, str) and model:
                    models.add(model)
            elif (
                event.get("type") == "event_msg"
                and payload.get("type") == "token_count"
                and isinstance(payload.get("info"), Mapping)
                and isinstance(payload["info"].get("total_token_usage"), Mapping)
            ):
                candidate = payload["info"]["total_token_usage"]
                if latest is not None and candidate.get(
                    "total_tokens", -1
                ) < latest.get("total_tokens", 0):
                    return None
                latest = candidate
    except (OSError, json.JSONDecodeError, AttributeError, TypeError):
        return None
    if session_id != thread_id or latest is None or not models:
        return None
    parsed = _canonical_tokens(latest)
    if (
        parsed["input"] is None
        or parsed["output"] is None
        or parsed["total"] is None
        or parsed["input"] + parsed["output"] != parsed["total"]
    ):
        return None
    return parsed, models, path


@dataclass(frozen=True)
class DeepScientistUsageCollector:
    """Collect one final telemetry.json per DeepScientist Codex turn."""

    expected_model: str
    terminal_settlement_timeout_seconds: int = 300
    terminal_settlement_stable_observations: int = 2
    billing_class: str = "subscription_oauth"
    cost_unavailable_reason: str = (
        "subscription OAuth does not expose attributable USD cost"
    )
    collector_id: str = "deepscientist-quest-telemetry"

    def collect(self, context: UsageCollectionContext) -> Mapping[str, Any]:
        calls = 0
        totals = {name: 0 for name in TOKEN_FIELDS}
        known_fields: set[str] = set()
        source_files: list[str] = []
        models: set[str] = set()
        incomplete: list[str] = []
        used_rollouts: set[Path] = set()
        for root_id, root in sorted(context.writable_roots.items()):
            for command in root.glob("**/command.json"):
                if not _is_deepscientist_run_artifact(
                    command
                ) or _is_deepscientist_worktree_run_snapshot(command):
                    continue
                if not (command.parent / "telemetry.json").is_file():
                    incomplete.append("initialized turn lacks final telemetry")
                elif not (command.parent / "result.json").is_file():
                    incomplete.append("turn result not finalized")
                elif not (command.parent / "artifact.json").is_file():
                    incomplete.append("turn artifact not finalized")
            for stdout in root.glob("**/stdout.jsonl"):
                if _is_deepscientist_worktree_run_snapshot(stdout):
                    continue
                if not (stdout.parent / "telemetry.json").is_file():
                    incomplete.append("in-flight turn lacks final telemetry")
            for path in sorted(root.glob("**/telemetry.json")):
                if _is_deepscientist_worktree_run_snapshot(path):
                    continue
                try:
                    telemetry = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    incomplete.append("unreadable telemetry")
                    continue
                if not isinstance(telemetry, Mapping):
                    incomplete.append("invalid telemetry")
                    continue
                usage = telemetry.get("token_usage")
                stdout_path = path.parent / "stdout.jsonl"
                stdout_usage: Mapping[str, Any] | None = None
                if stdout_path.is_file():
                    for line in stdout_path.read_text(
                        encoding="utf-8", errors="replace"
                    ).splitlines():
                        try:
                            outer = json.loads(line)
                            event = json.loads(outer.get("line", "{}"))
                        except (json.JSONDecodeError, AttributeError, TypeError):
                            continue
                        if (
                            isinstance(event, Mapping)
                            and event.get("type") == "turn.completed"
                            and isinstance(event.get("usage"), Mapping)
                        ):
                            stdout_usage = event["usage"]
                fallback = None
                if isinstance(usage, Mapping) and usage:
                    parsed = _canonical_tokens(usage)
                elif stdout_usage is not None:
                    parsed = _canonical_tokens(stdout_usage)
                else:
                    fallback = _deepscientist_rollout_usage(stdout_path)
                    if fallback is None or fallback[2] in used_rollouts:
                        incomplete.append("missing turn usage")
                        continue
                    parsed = fallback[0]
                    used_rollouts.add(fallback[2])
                if stdout_usage is not None and isinstance(usage, Mapping) and usage:
                    stdout_tokens = _canonical_tokens(stdout_usage)
                    for name, count in stdout_tokens.items():
                        if parsed[name] is None and count is not None:
                            parsed[name] = count
                if parsed["total"] is None and (
                    parsed["input"] is None or parsed["output"] is None
                ):
                    incomplete.append("missing turn token total")
                    continue
                if parsed["total"] is None:
                    parsed["total"] = (
                        parsed["input"]
                        + (parsed["cache_write"] or 0)
                        + parsed["output"]
                    )
                for name, count in parsed.items():
                    if count is not None:
                        totals[name] += count
                        known_fields.add(name)
                calls += 1
                turn_models: set[str] = set()
                source_files.append(f"{root_id}/{path.relative_to(root).as_posix()}")
                if stdout_usage is not None:
                    source_files.append(
                        f"{root_id}/{stdout_path.relative_to(root).as_posix()}"
                    )
                if fallback is not None:
                    source_files.append(
                        f"{root_id}/{fallback[2].relative_to(root).as_posix()}"
                    )
                model = telemetry.get("model")
                if isinstance(model, str) and model:
                    turn_models.add(model)
                if fallback is not None:
                    turn_models.update(fallback[1])
                result_path = path.parent / "result.json"
                if result_path.is_file():
                    try:
                        result = json.loads(result_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        result = {}
                    model = result.get("model") if isinstance(result, Mapping) else None
                    if isinstance(model, str) and model:
                        turn_models.add(model)
                elif _is_deepscientist_run_artifact(path):
                    incomplete.append("turn result not finalized")
                if (
                    _is_deepscientist_run_artifact(path)
                    and not (path.parent / "artifact.json").is_file()
                ):
                    incomplete.append("turn artifact not finalized")
                if not turn_models:
                    incomplete.append("missing resolved model")
                models.update(turn_models)
        if "total" not in known_fields and {"input", "output"} <= known_fields:
            totals["total"] = totals["input"] + totals["cache_write"] + totals["output"]
            known_fields.add("total")
        complete = bool(
            calls
            and source_files
            and models
            and "total" in known_fields
            and not incomplete
        )
        return {
            "protocol_id": PROVIDER_USAGE_PROTOCOL,
            "source": self.collector_id,
            "source_files": source_files,
            "billing_class": self.billing_class,
            "resolved_models": sorted(models),
            "model_calls": calls,
            "call_unit": "completed_codex_turn",
            "completed_codex_turns": calls,
            "tokens": {
                name: totals[name] if name in known_fields else None
                for name in TOKEN_FIELDS
            },
            "cost_usd": None,
            "cost_unavailable_reason": self.cost_unavailable_reason,
            "complete": complete,
            "incomplete_reason": (
                None
                if complete
                else "; ".join(
                    incomplete or ["no complete DeepScientist turn telemetry found"]
                )
            ),
        }


@dataclass(frozen=True)
class CodexRolloutUsageCollector:
    """Read original Codex total-token events; never patch the ACP dependency."""

    expected_model: str
    collector_id: str = "codex-rollout-with-acpx-request-count"

    def collect(self, context: UsageCollectionContext) -> Mapping[str, Any]:
        import hashlib

        acpx = AcpxSessionUsageCollector(self.expected_model).collect(context)
        codex_home = context.environment.get("CODEX_HOME")
        root = Path(codex_home) / "sessions" if codex_home else None
        sessions = {}
        models = set(acpx["resolved_models"])
        incomplete = False
        evidence = []
        if root is not None and root.is_dir():
            for path in sorted(root.rglob("*.jsonl")):
                session_id, latest = None, None
                observed_turn = False
                try:
                    raw = path.read_bytes()
                    for line in raw.splitlines():
                        event = json.loads(line)
                        payload = event.get("payload", {})
                        if event.get("type") == "session_meta":
                            session_id = payload.get("id")
                        elif event.get("type") == "turn_context":
                            observed_turn = True
                            if isinstance(payload.get("model"), str):
                                models.add(payload["model"])
                        elif (
                            event.get("type") == "event_msg"
                            and payload.get("type") == "token_count"
                        ):
                            info = payload.get("info")
                            if isinstance(info, Mapping) and isinstance(
                                info.get("total_token_usage"), Mapping
                            ):
                                candidate = info["total_token_usage"]
                                if latest and candidate.get(
                                    "total_tokens", -1
                                ) < latest.get("total_tokens", 0):
                                    incomplete = True
                                latest = candidate
                    if not observed_turn and latest is None:
                        continue
                    if not isinstance(session_id, str) or not latest:
                        incomplete = True
                        continue
                    fields = {
                        "input": "input_tokens",
                        "cached_input": "cached_input_tokens",
                        "output": "output_tokens",
                        "reasoning": "reasoning_output_tokens",
                        "total": "total_tokens",
                    }
                    parsed = {k: latest.get(v) for k, v in fields.items()}
                    if any(
                        not isinstance(v, int) or isinstance(v, bool) or v < 0
                        for v in parsed.values()
                    ):
                        incomplete = True
                        continue
                    if parsed["input"] + parsed["output"] != parsed["total"]:
                        incomplete = True
                        continue
                    if session_id in sessions and sessions[session_id] != parsed:
                        incomplete = True
                    sessions[session_id] = parsed
                    evidence.append(
                        {
                            "session_id": session_id,
                            "path": str(path.relative_to(root)),
                            "source_sha256": hashlib.sha256(raw).hexdigest(),
                            "total_token_usage": latest,
                        }
                    )
                except (OSError, ValueError, TypeError, KeyError):
                    incomplete = True
        totals = {
            key: sum(row[key] for row in sessions.values())
            for key in ["input", "cached_input", "output", "reasoning", "total"]
        }
        complete = bool(
            sessions
            and acpx["model_calls"]
            and acpx["complete"]
            and not incomplete
            and models == {self.expected_model}
        )
        return {
            **acpx,
            "source": self.collector_id,
            "tokens": {**totals, "cache_write": None},
            "resolved_models": sorted(models),
            "complete": complete,
            "source_records": evidence,
            "incomplete_reason": None
            if complete
            else "native rollout or ACP coverage incomplete",
            "accounting_semantics": "last cumulative total per native Codex session; cached input included in input",
        }
