"""Generic lifecycle interpreter for WP6 specialized systems."""

from __future__ import annotations

import hashlib
import json
import math
import os
import signal
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from evaluator.hashing import sha256_json
from runtime.runner import redact, stream_process


LIFECYCLE_PROTOCOL = "specialized-lifecycle-plan/v1"
ACTIONS = {"exec", "http_wait", "http_json", "http_poll"}
STANDING_COMPLETION_APPROVAL_PROTOCOL = "wp6-standing-completion-approval/v1"
STANDING_COMPLETION_APPROVAL_SOURCE = "nrb-wp6-standing-completion-approval"


class LifecycleError(RuntimeError):
    """Raised when a lifecycle is invalid or cannot reach its completion state."""


@dataclass
class _BackgroundProcess:
    step_id: str
    process: subprocess.Popen[bytes]
    stdout_handle: Any
    stderr_handle: Any
    stdout_path: Path
    stderr_path: Path


def _secret_placeholders(value: Any, secrets: Mapping[str, str]) -> Any:
    if isinstance(value, dict):
        return {key: _secret_placeholders(item, secrets) for key, item in value.items()}
    if isinstance(value, list):
        return [_secret_placeholders(item, secrets) for item in value]
    if not isinstance(value, str):
        return value
    rendered = value
    for reference, secret in sorted(secrets.items()):
        rendered = rendered.replace(f"secret://{reference}", secret)
    if "secret://" in rendered:
        raise LifecycleError("lifecycle contains an unresolved secret placeholder")
    return rendered


def _validate_plan(plan: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    if plan.get("protocol_id") != LIFECYCLE_PROTOCOL:
        raise LifecycleError("lifecycle protocol is invalid")
    steps = plan.get("steps")
    if not isinstance(steps, list) or not steps:
        raise LifecycleError("lifecycle steps must be non-empty")
    seen: set[str] = set()
    normalized: list[Mapping[str, Any]] = []
    for step in steps:
        if not isinstance(step, Mapping):
            raise LifecycleError("lifecycle step must be an object")
        step_id = step.get("step_id")
        action = step.get("action")
        dependencies = step.get("depends_on", [])
        if not isinstance(step_id, str) or not step_id or step_id in seen:
            raise LifecycleError("lifecycle step ids must be non-empty and unique")
        if action not in ACTIONS:
            raise LifecycleError("lifecycle action is unsupported")
        if (
            not isinstance(dependencies, list)
            or any(item not in seen for item in dependencies)
            or len(dependencies) != len(set(dependencies))
        ):
            raise LifecycleError(
                "lifecycle dependencies must reference prior unique steps"
            )
        if action == "exec":
            argv = step.get("argv")
            arguments = step.get("arguments_from_files", [])
            if (
                not isinstance(argv, list)
                or not argv
                or any(not isinstance(item, str) or not item for item in argv)
                or not isinstance(step.get("background"), bool)
                or not isinstance(arguments, list)
                or any(not isinstance(item, Mapping) for item in arguments)
                or any(
                    "render_runtime_paths" in item
                    and not isinstance(item["render_runtime_paths"], bool)
                    for item in arguments
                )
            ):
                raise LifecycleError("exec lifecycle step is invalid")
        else:
            url = step.get("url")
            parsed = urllib.parse.urlparse(url) if isinstance(url, str) else None
            if (
                parsed is None
                or parsed.scheme != "http"
                or parsed.hostname not in {"127.0.0.1", "localhost"}
            ):
                raise LifecycleError("HTTP lifecycle URLs must be loopback HTTP")
            if "render_runtime_paths" in step and not isinstance(
                step["render_runtime_paths"], bool
            ):
                raise LifecycleError("HTTP runtime path rendering flag is invalid")
            if action == "http_poll" and "standing_completion_approval" in step:
                _validate_standing_completion_approval(
                    step["standing_completion_approval"]
                )
        seen.add(step_id)
        normalized.append(step)
    return normalized


def _validate_standing_completion_approval(value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise LifecycleError("standing completion approval is invalid")
    if value.get("protocol_id") != STANDING_COMPLETION_APPROVAL_PROTOCOL:
        raise LifecycleError("standing completion approval protocol is invalid")
    reference = value.get("approval_reference")
    if (
        not isinstance(reference, str)
        or not reference.startswith("sha256:")
        or len(reference) != 71
        or any(character not in "0123456789abcdef" for character in reference[7:])
    ):
        raise LifecycleError("standing completion approval reference is invalid")
    if value.get("source") != STANDING_COMPLETION_APPROVAL_SOURCE:
        raise LifecycleError("standing completion approval source is invalid")
    url = value.get("url")
    parsed = urllib.parse.urlparse(url) if isinstance(url, str) else None
    if (
        parsed is None
        or parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost"}
    ):
        raise LifecycleError("standing completion approval URL must be loopback HTTP")
    headers = value.get("headers", {})
    if not isinstance(headers, Mapping) or any(
        not isinstance(key, str) or not isinstance(item, str)
        for key, item in headers.items()
    ):
        raise LifecycleError("standing completion approval headers are invalid")
    return value


def _apply_standing_completion_approval(
    *,
    response_value: Any,
    configuration: Mapping[str, Any],
    secrets: Mapping[str, str],
    deadline: float,
) -> dict[str, Any]:
    """Reply once to the exact native final-completion decision, or fail closed."""

    if not isinstance(response_value, Mapping):
        raise LifecycleError("standing completion approval trigger mismatch")
    interactions = response_value.get("active_interactions")
    waiting = (
        [item for item in interactions if item.get("status") == "waiting"]
        if isinstance(interactions, list)
        and all(isinstance(item, Mapping) for item in interactions)
        else []
    )
    if len(waiting) != 1:
        raise LifecycleError("standing completion approval trigger mismatch")
    interaction = waiting[0]
    interaction_id = str(
        interaction.get("interaction_id") or interaction.get("artifact_id") or ""
    ).strip()
    schema = interaction.get("reply_schema")
    options = interaction.get("options")
    approve_options = (
        [item for item in options if item.get("id") == "approve_completion"]
        if isinstance(options, list)
        and all(isinstance(item, Mapping) for item in options)
        else []
    )
    pending_decisions = response_value.get("pending_decisions")
    identifiers_match = all(
        response_value.get(field) == interaction_id
        for field in (
            "active_interaction_id",
            "waiting_interaction_id",
            "default_reply_interaction_id",
        )
    ) and (
        isinstance(pending_decisions, list)
        and pending_decisions.count(interaction_id) == 1
        and all(isinstance(item, str) and item for item in pending_decisions)
    )
    if (
        not interaction_id
        or response_value.get("status") != "waiting_for_user"
        or interaction.get("kind") != "decision_request"
        or interaction.get("reply_mode") not in (None, "blocking")
        or not isinstance(schema, Mapping)
        or schema.get("decision_type") != "quest_completion_approval"
        or len(approve_options) != 1
        or approve_options[0].get("disabled") is True
        or not identifiers_match
    ):
        raise LifecycleError("standing completion approval trigger mismatch")
    reference = str(configuration["approval_reference"])
    client_message_id = (
        "nrb-wp6-completion-"
        + hashlib.sha256(f"{reference}\0{interaction_id}".encode()).hexdigest()[:20]
    )
    request_body = json.dumps(
        {
            "client_message_id": client_message_id,
            "reply_to_interaction_id": interaction_id,
            "source": STANDING_COMPLETION_APPROVAL_SOURCE,
            "text": "approve completion",
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    request_step = {
        **configuration,
        "headers": {
            **configuration.get("headers", {}),
            "Content-Type": "application/json",
        },
    }
    status, response = _request(
        step=request_step,
        secrets=secrets,
        deadline=deadline,
        method="POST",
        body=request_body,
    )
    if not 200 <= status < 300:
        raise LifecycleError(f"standing completion approval returned status {status}")
    try:
        response_body = json.loads(response)
    except json.JSONDecodeError as exc:
        raise LifecycleError(
            "standing completion approval returned invalid JSON"
        ) from exc
    if not isinstance(response_body, Mapping) or response_body.get("ok") is not True:
        raise LifecycleError("standing completion approval was not accepted")
    return {
        "approval_reference": reference,
        "choice_id": "approve_completion",
        "interaction_id": interaction_id,
        "protocol_id": "wp6-standing-completion-approval-use/v1",
        "request_count": 1,
        "source": STANDING_COMPLETION_APPROVAL_SOURCE,
    }


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise LifecycleError("outer wall-clock cap reached")
    return remaining


def _headers(step: Mapping[str, Any], secrets: Mapping[str, str]) -> dict[str, str]:
    raw = step.get("headers", {})
    if not isinstance(raw, Mapping) or any(
        not isinstance(key, str) or not isinstance(value, str)
        for key, value in raw.items()
    ):
        raise LifecycleError("HTTP headers are invalid")
    return dict(_secret_placeholders(raw, secrets))


def _request(
    *,
    step: Mapping[str, Any],
    secrets: Mapping[str, str],
    deadline: float,
    method: str = "GET",
    body: bytes | None = None,
) -> tuple[int, bytes]:
    timeout = max(0.1, min(5.0, _remaining(deadline)))
    request = urllib.request.Request(
        str(step["url"]),
        data=body,
        method=method,
        headers=_headers(step, secrets),
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read(4 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read(4 * 1024 * 1024 + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LifecycleError(
            f"loopback HTTP request failed: {type(exc).__name__}"
        ) from exc


def _background_crash(processes: Sequence[_BackgroundProcess]) -> str | None:
    for item in processes:
        return_code = item.process.poll()
        if return_code is not None:
            return f"background_process_exited:{item.step_id}:{return_code}"
    return None


def _cleanup_background(
    processes: Sequence[_BackgroundProcess],
) -> list[dict[str, Any]]:
    receipts: list[dict[str, Any]] = []
    for item in reversed(processes):
        signals_sent: list[str] = []
        if item.process.poll() is None:
            try:
                os.killpg(item.process.pid, signal.SIGTERM)
                signals_sent.append("SIGTERM")
            except ProcessLookupError:
                pass
            try:
                item.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(item.process.pid, signal.SIGKILL)
                    signals_sent.append("SIGKILL")
                except ProcessLookupError:
                    pass
                item.process.wait(timeout=5)
        item.stdout_handle.close()
        item.stderr_handle.close()
        receipts.append(
            {
                "step_id": item.step_id,
                "process_group": item.process.pid,
                "signals_sent": signals_sent,
                "exit_code": item.process.returncode,
                "group_alive_after_cleanup": _group_exists(item.process.pid),
            }
        )
    return sorted(receipts, key=lambda value: value["step_id"])


def _group_exists(process_group: int) -> bool:
    proc_root = Path("/proc")
    if proc_root.is_dir():
        observed = False
        for candidate in proc_root.iterdir():
            if not candidate.name.isdigit():
                continue
            try:
                raw = (candidate / "stat").read_text(encoding="utf-8")
                fields = raw[raw.rfind(")") + 2 :].split()
                state = fields[0]
                group = int(fields[2])
            except (OSError, ValueError, IndexError):
                continue
            if group == process_group:
                observed = True
                if state != "Z":
                    return True
        if observed:
            return False
    try:
        os.killpg(process_group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _render_background_logs(
    processes: Sequence[_BackgroundProcess],
    operator: Path,
    redaction_values: Sequence[str],
) -> None:
    for item in processes:
        for stream, source in (
            ("stdout", item.stdout_path),
            ("stderr", item.stderr_path),
        ):
            destination = operator / "steps" / f"{item.step_id}.{stream}.log"
            text = source.read_text(encoding="utf-8", errors="replace")
            destination.write_text(redact(text, redaction_values), encoding="utf-8")


def _status_at(value: Any, path: str) -> Any:
    current = value
    for component in path.split("."):
        if not isinstance(current, Mapping) or component not in current:
            raise LifecycleError("HTTP poll status_path is absent")
        current = current[component]
    return current


def execute_lifecycle(
    *,
    plan: Mapping[str, Any],
    execution_root: Path,
    operator: Path,
    environment: Mapping[str, str],
    secret_values: Mapping[str, str],
    redaction_values: Sequence[str],
    deadline: float,
    command_builder: Callable[[tuple[str, ...], Path], list[str]],
    path_renderer: Callable[[Any], Any],
    resource_monitor: Callable[[], str | None] | None = None,
    terminal_settlement_monitor: Callable[[], bool] | None = None,
    terminal_settlement_timeout_seconds: float = 0,
) -> dict[str, Any]:
    """Execute a validated lifecycle and always clean all background groups."""

    steps = _validate_plan(plan)
    (operator / "steps").mkdir(exist_ok=True)
    backgrounds: list[_BackgroundProcess] = []
    receipts: list[dict[str, Any]] = []
    completed: set[str] = set()
    termination = "not_started"
    return_code: int | None = None
    terminal_state: str | None = None
    try:
        for step in steps:
            if resource_monitor is not None:
                cap_reason = resource_monitor()
                if cap_reason is not None:
                    raise LifecycleError(cap_reason)
            crash = _background_crash(backgrounds)
            if crash:
                raise LifecycleError(crash)
            if any(item not in completed for item in step.get("depends_on", [])):
                raise LifecycleError("lifecycle dependency did not complete")
            action = str(step["action"])
            step_id = str(step["step_id"])
            step_started = time.monotonic()
            receipt: dict[str, Any] = {"step_id": step_id, "action": action}
            if action == "exec":
                raw_argv = list(step["argv"])
                argument_receipts: list[dict[str, Any]] = []
                for argument in step.get("arguments_from_files", []):
                    if not isinstance(argument, Mapping):
                        raise LifecycleError("arguments_from_files entry is invalid")
                    path = Path(path_renderer(argument.get("path"))).resolve(
                        strict=True
                    )
                    maximum = argument.get("max_bytes")
                    if (
                        not isinstance(maximum, int)
                        or isinstance(maximum, bool)
                        or maximum < 1
                        or path.stat().st_size > maximum
                    ):
                        raise LifecycleError("argument file exceeds declared bound")
                    encoding = argument.get("encoding", "utf-8")
                    source_text = path.read_text(encoding=str(encoding)).rstrip("\n")
                    render_paths = bool(argument.get("render_runtime_paths", False))
                    rendered_text = (
                        path_renderer(source_text) if render_paths else source_text
                    )
                    if not isinstance(rendered_text, str):
                        raise LifecycleError("rendered argument file must remain text")
                    rendered_bytes = rendered_text.encode(str(encoding))
                    if len(rendered_bytes) > maximum:
                        raise LifecycleError(
                            "rendered argument file exceeds declared bound"
                        )
                    raw_argv.extend([str(argument.get("flag")), rendered_text])
                    argument_receipts.append(
                        {
                            "flag": str(argument.get("flag")),
                            "source_bytes": path.stat().st_size,
                            "source_sha256": hashlib.sha256(
                                path.read_bytes()
                            ).hexdigest(),
                            "rendered_bytes": len(rendered_bytes),
                            "rendered_sha256": hashlib.sha256(
                                rendered_bytes
                            ).hexdigest(),
                            "runtime_paths_rendered": render_paths,
                        }
                    )
                resolved_argv = _secret_placeholders(raw_argv, secret_values)
                raw_cwd = step.get("cwd", str(execution_root))
                cwd = Path(path_renderer(raw_cwd)).resolve(strict=True)
                if not cwd.is_dir():
                    raise LifecycleError("exec cwd must be a directory")
                command = command_builder(tuple(resolved_argv), execution_root)
                receipt.update(
                    {
                        "argv_sha256": sha256_json(raw_argv),
                        "cwd_class": (
                            "execution-root" if cwd == execution_root else "mapped-path"
                        ),
                        "background": bool(step["background"]),
                        "argument_files": argument_receipts,
                    }
                )
                if step["background"]:
                    stdout_path = execution_root / f".{step_id}.stdout.raw"
                    stderr_path = execution_root / f".{step_id}.stderr.raw"
                    stdout_handle = stdout_path.open("wb")
                    stderr_handle = stderr_path.open("wb")
                    process = subprocess.Popen(
                        command,
                        cwd=cwd,
                        env=dict(environment),
                        stdin=subprocess.DEVNULL,
                        stdout=stdout_handle,
                        stderr=stderr_handle,
                        start_new_session=True,
                    )
                    backgrounds.append(
                        _BackgroundProcess(
                            step_id,
                            process,
                            stdout_handle,
                            stderr_handle,
                            stdout_path,
                            stderr_path,
                        )
                    )
                    receipt.update(
                        {
                            "termination": "started",
                            "exit_code": None,
                            "process_group": process.pid,
                        }
                    )
                    termination = "background_started"
                    return_code = None
                else:
                    stdout_path = operator / "steps" / f"{step_id}.stdout.log"
                    stderr_path = operator / "steps" / f"{step_id}.stderr.log"
                    code, reason, cleanup = stream_process(
                        command=command,
                        cwd=cwd,
                        environment=environment,
                        prompt=None,
                        stdout_path=stdout_path,
                        stderr_path=stderr_path,
                        secrets=redaction_values,
                        timeout_seconds=max(1, math.ceil(_remaining(deadline))),
                        resource_monitor=resource_monitor,
                    )
                    receipt.update(
                        {
                            "termination": reason,
                            "exit_code": code,
                            "cleanup": cleanup,
                        }
                    )
                    termination = reason
                    return_code = code
                    if reason != "exited" or code != 0:
                        receipts.append(receipt)
                        break
            elif action == "http_wait":
                local_deadline = min(
                    deadline,
                    time.monotonic() + int(step.get("timeout_seconds", 60)),
                )
                attempts = 0
                while True:
                    if resource_monitor is not None:
                        cap_reason = resource_monitor()
                        if cap_reason is not None:
                            raise LifecycleError(cap_reason)
                    crash = _background_crash(backgrounds)
                    if crash:
                        raise LifecycleError(crash)
                    attempts += 1
                    try:
                        status, body = _request(
                            step=step,
                            secrets=secret_values,
                            deadline=local_deadline,
                        )
                        if 200 <= status < 300:
                            break
                    except LifecycleError:
                        if time.monotonic() >= local_deadline:
                            raise
                    if time.monotonic() >= local_deadline:
                        raise LifecycleError("HTTP health check timed out")
                    time.sleep(min(0.1, _remaining(local_deadline)))
                receipt.update(
                    {
                        "http_status": status,
                        "response_sha256": hashlib.sha256(body).hexdigest(),
                        "attempts": attempts,
                    }
                )
                termination = "http_ready"
                return_code = 0
            elif action == "http_json":
                method = str(step.get("method", "POST")).upper()
                body_file = Path(path_renderer(step.get("body_file"))).resolve(
                    strict=True
                )
                body_file_bytes = body_file.read_bytes()
                body_value = json.loads(body_file_bytes.decode("utf-8"))
                overrides = step.get("body_overrides", {})
                if not isinstance(body_value, dict) or not isinstance(
                    overrides, Mapping
                ):
                    raise LifecycleError("HTTP JSON body must be an object")
                body_value.update(overrides)
                render_paths = bool(step.get("render_runtime_paths", False))
                if render_paths:
                    body_value = path_renderer(body_value)
                if not isinstance(body_value, dict):
                    raise LifecycleError(
                        "rendered HTTP JSON body must remain an object"
                    )
                body = json.dumps(
                    body_value,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
                headers = dict(step.get("headers", {}))
                headers.setdefault("Content-Type", "application/json")
                request_step = {**step, "headers": headers}
                status, response = _request(
                    step=request_step,
                    secrets=secret_values,
                    deadline=deadline,
                    method=method,
                    body=body,
                )
                if not 200 <= status < 300:
                    raise LifecycleError(f"HTTP JSON returned status {status}")
                receipt.update(
                    {
                        "http_status": status,
                        "body_file_sha256": hashlib.sha256(body_file_bytes).hexdigest(),
                        "request_body_bytes": len(body),
                        "request_body_sha256": hashlib.sha256(body).hexdigest(),
                        "runtime_paths_rendered": render_paths,
                        "response_sha256": hashlib.sha256(response).hexdigest(),
                    }
                )
                termination = "http_completed"
                return_code = 0
            else:
                interval = step.get("interval_seconds", 1)
                status_path = step.get("status_path")
                values = step.get("terminal_values")
                success_values = step.get("success_values", ["completed"])
                if (
                    not isinstance(interval, (int, float))
                    or isinstance(interval, bool)
                    or interval <= 0
                    or not isinstance(status_path, str)
                    or not status_path
                    or not isinstance(values, list)
                    or not values
                    or not isinstance(success_values, list)
                    or not success_values
                    or any(item not in values for item in success_values)
                ):
                    raise LifecycleError("HTTP poll configuration is invalid")
                attempts = 0
                standing_configuration = step.get("standing_completion_approval")
                standing_use: dict[str, Any] | None = None
                while True:
                    if resource_monitor is not None:
                        cap_reason = resource_monitor()
                        if cap_reason is not None:
                            raise LifecycleError(cap_reason)
                    crash = _background_crash(backgrounds)
                    if crash:
                        raise LifecycleError(crash)
                    attempts += 1
                    status, body = _request(
                        step=step,
                        secrets=secret_values,
                        deadline=deadline,
                    )
                    if not 200 <= status < 300:
                        raise LifecycleError(f"HTTP poll returned status {status}")
                    try:
                        response_value = json.loads(body)
                    except json.JSONDecodeError as exc:
                        raise LifecycleError("HTTP poll returned invalid JSON") from exc
                    state = _status_at(response_value, status_path)
                    if state in values:
                        if terminal_settlement_monitor is not None:
                            if terminal_settlement_timeout_seconds <= 0:
                                raise LifecycleError(
                                    "terminal settlement timeout is invalid"
                                )
                            settlement_started = time.monotonic()
                            settlement_deadline = min(
                                deadline,
                                settlement_started
                                + terminal_settlement_timeout_seconds,
                            )
                            settlement_attempts = 0
                            while True:
                                settlement_attempts += 1
                                if terminal_settlement_monitor():
                                    break
                                if resource_monitor is not None:
                                    cap_reason = resource_monitor()
                                    if cap_reason is not None:
                                        raise LifecycleError(cap_reason)
                                crash = _background_crash(backgrounds)
                                if crash:
                                    raise LifecycleError(crash)
                                if time.monotonic() >= settlement_deadline:
                                    raise LifecycleError(
                                        "terminal provider usage did not settle"
                                    )
                                time.sleep(
                                    min(
                                        float(interval),
                                        _remaining(settlement_deadline),
                                    )
                                )
                            receipt["terminal_settlement"] = {
                                "attempts": settlement_attempts,
                                "wall_clock_seconds": round(
                                    time.monotonic() - settlement_started, 6
                                ),
                            }
                        terminal_state = str(state)
                        break
                    if (
                        state == "waiting_for_user"
                        and standing_configuration is not None
                    ):
                        if standing_use is not None:
                            if (
                                response_value.get("active_interaction_id")
                                != standing_use["interaction_id"]
                            ):
                                raise LifecycleError(
                                    "standing completion approval already used"
                                )
                            time.sleep(min(float(interval), _remaining(deadline)))
                            continue
                        standing_use = _apply_standing_completion_approval(
                            response_value=response_value,
                            configuration=standing_configuration,
                            secrets=secret_values,
                            deadline=deadline,
                        )
                        continue
                    time.sleep(min(float(interval), _remaining(deadline)))
                receipt.update(
                    {
                        "http_status": status,
                        "response_sha256": hashlib.sha256(body).hexdigest(),
                        "attempts": attempts,
                        "terminal_state": terminal_state,
                        "success_values": success_values,
                    }
                )
                if standing_use is not None:
                    receipt["standing_completion_approval"] = standing_use
                termination = f"terminal_state:{terminal_state}"
                return_code = 0 if terminal_state in success_values else 1
            receipt["wall_clock_seconds"] = round(time.monotonic() - step_started, 6)
            receipts.append(receipt)
            if return_code not in (0, None) and action != "exec":
                break
            completed.add(step_id)
    except LifecycleError as exc:
        termination = str(exc)
        return_code = None
    finally:
        cleanup = _cleanup_background(backgrounds)
        _render_background_logs(backgrounds, operator, redaction_values)

    stdout_parts: list[str] = []
    stderr_parts: list[str] = []
    for step in steps:
        for stream, parts in (("stdout", stdout_parts), ("stderr", stderr_parts)):
            path = operator / "steps" / f"{step['step_id']}.{stream}.log"
            if path.exists():
                parts.append(f"===== {step['step_id']} =====\n")
                parts.append(path.read_text(encoding="utf-8", errors="replace"))
    (operator / "stdout.log").write_text("".join(stdout_parts), encoding="utf-8")
    (operator / "stderr.log").write_text("".join(stderr_parts), encoding="utf-8")
    return {
        "termination": termination,
        "exit_code": return_code,
        "terminal_state": terminal_state,
        "steps": receipts,
        "background_cleanup": cleanup,
    }
