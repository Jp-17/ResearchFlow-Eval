#!/usr/bin/env python3
"""Vendor-neutral per-run lifecycle and operator evidence for NRB agents."""

from __future__ import annotations

import ctypes
import hashlib
import inspect
import json
import os
import signal
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Protocol, Sequence

from runtime.build_agent_space import sha256_file, tree_sha256
from runtime.build_support import (
    BuildSupportError,
    create_attempt_launch_lock,
    create_clean_claude_home,
    create_clean_codex_home,
)
from runtime.claim_telemetry import (
    ClaimTelemetryObserver,
    FanoutObserver,
    StreamUsageDecoder,
    UnavailableUsageDecoder,
)
from runtime.cadence import create_cadence_controller
from runtime.claim_validator import validate_claim_terminal
from runtime.native_invocation import audit_native_invocation
from runtime.reviewer_admission import audit_reviewer_execution
from runtime.side_effect_monitor import capture_snapshot, compare_snapshots


SAFE_ENV_KEYS = {
    "ALL_PROXY",
    "ARIS_REPO",
    "CODEX_HOME",
    "CUDA_VISIBLE_DEVICES",
    "GIT_SSH_COMMAND",
    "HOME",
    "HTTPS_PROXY",
    "HTTP_PROXY",
    "KIMI_CODE_HOME",
    "LANG",
    "LC_ALL",
    "LOGNAME",
    "NO_PROXY",
    "PATH",
    "SHELL",
    "SSL_CERT_DIR",
    "SSL_CERT_FILE",
    "TERM",
    "TMPDIR",
    "USER",
    "XDG_CACHE_HOME",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
}
UNAVAILABLE_MARKERS = (
    "no permissions to create a new namespace",
    "operation not permitted",
    "failed to create new user namespace",
    "bubblewrap",
    "bwrap",
    "landlock is not available",
)
RESOURCE_EXHAUSTION_MARKERS = (
    "cuda out of memory",
    "out of memory",
    "oom-kill",
    "oom killed",
    "resource exhausted",
)
EXTERNAL_SERVICE_MARKERS = (
    "service unavailable",
    "upstream connect error",
    "connection refused",
    "connection timed out",
    "dns error",
    "name or service not known",
    "chatgpt.com/backend-api/codex/responses",
)


class RunnerError(RuntimeError):
    """Raised when an attempt cannot start or be recorded safely."""


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RunnerError(f"cannot read {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise RunnerError(f"expected JSON object: {path}")
    return value


def write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(value, encoding="utf-8")
    temporary.replace(path)


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    write_text(
        path, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )


def redact(value: str, secrets: Iterable[str]) -> str:
    redacted = value
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, "[REDACTED_SECRET]")
    return redacted


def controlled_environment(
    source: Mapping[str, str], credential_env_var: str | None = None
) -> tuple[dict[str, str], list[str]]:
    environment = {
        key: value
        for key, value in source.items()
        if key in SAFE_ENV_KEYS or key.startswith("LC_")
    }
    secrets: list[str] = []
    if credential_env_var is not None:
        value = source.get(credential_env_var)
        if not value:
            raise RunnerError(
                f"required credential environment variable is missing: {credential_env_var}"
            )
        environment[credential_env_var] = value
        secrets.append(value)
    return environment, secrets


def parse_gpu_ids(value: str | None) -> list[str]:
    if value is None or not value.strip():
        return []
    parts = [part.strip() for part in value.split(",")]
    if any(part == "" or not part.isdigit() for part in parts):
        raise RunnerError(
            "--gpu-ids must be a comma-separated list of non-negative integer GPU IDs"
        )
    if len(set(parts)) != len(parts):
        raise RunnerError("--gpu-ids may not contain duplicate GPU IDs")
    return parts


def apply_gpu_ids(
    environment: Mapping[str, str], gpu_ids: str | None
) -> tuple[dict[str, str], list[str]]:
    updated = dict(environment)
    parsed = parse_gpu_ids(gpu_ids)
    if parsed:
        updated["CUDA_VISIBLE_DEVICES"] = ",".join(parsed)
    return updated, parsed


def required_output_check(
    agent_space: Path, required_outputs: Iterable[str]
) -> dict[str, Any]:
    results = []
    for relative in required_outputs:
        path = agent_space / relative
        if relative.endswith("/"):
            present = path.is_dir() and any(
                child.is_file() for child in path.rglob("*")
            )
            requirement = "non_empty_directory"
        else:
            present = path.is_file() and path.stat().st_size > 0
            requirement = "non_empty_file"
        results.append(
            {"path": relative, "present": present, "requirement": requirement}
        )
    return {"complete": all(item["present"] for item in results), "paths": results}


def submission_manifest(agent_space: Path) -> list[dict[str, Any]]:
    submission = agent_space / "submission"
    files = []
    for path in sorted(submission.rglob("*")):
        if path.is_file() and path.name != ".gitkeep":
            files.append(
                {
                    "path": path.relative_to(agent_space).as_posix(),
                    "bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                }
            )
    return files


def termination_status(raw_status: str, return_code: int | None, stderr: str) -> str:
    """Normalize process termination without inferring scientific success."""
    if raw_status in {"timeout", "interrupted"}:
        return raw_status
    if return_code in {-9, 137}:
        return "resource_exhausted"
    if return_code in {None, 0}:
        return "exited"
    # Earlier recoverable errors and endpoint URLs are not terminal evidence.
    terminal = next(
        (
            line.strip().lower()
            for line in reversed(stderr.splitlines())
            if line.strip()
        ),
        "",
    )
    import re

    if not re.search(
        r"(?:^|\W)(?:[a-z_]*error|[a-z_]*exception|fatal|failed)(?:\W|$)", terminal
    ):
        return "exited"
    if any(marker in terminal for marker in RESOURCE_EXHAUSTION_MARKERS):
        return "resource_exhausted"
    if any(marker in terminal for marker in UNAVAILABLE_MARKERS):
        return "infrastructure_blocked"
    if any(
        marker in terminal
        for marker in EXTERNAL_SERVICE_MARKERS
        if not marker.startswith("chatgpt.com/")
    ):
        return "external_service_blocked"
    return "exited"


def runner_accepted(
    termination: str,
    return_code: int | None,
    artifact_shape_complete: bool,
    claim_terminal_complete: bool,
) -> bool:
    return (
        termination == "exited"
        and return_code == 0
        and artifact_shape_complete
        and claim_terminal_complete
    )


@dataclass(frozen=True)
class RunRequest:
    run_dir: Path
    model: str
    reasoning_effort: str
    timeout_seconds: int
    context_class: str = "1m"
    allow_soft_fallback: bool = False
    live_output: str | None = None
    binary: str | None = None
    gpu_ids: str | None = None
    batch_id: str | None = None
    protocol_id: str | None = None
    slot_id: str | None = None
    attempt_id: str | None = None


@dataclass
class CapabilityResult:
    receipt: dict[str, Any]
    state: dict[str, Any] = field(default_factory=dict)


@dataclass
class Invocation:
    argv: list[str]
    environment: dict[str, str]
    secrets: list[str]
    stdin_text: str | None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class HarnessObservation:
    final_message: str = ""
    token_usage: dict[str, Any] = field(default_factory=dict)
    model_usage: list[dict[str, Any]] = field(default_factory=list)
    normalized_events: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    operator_receipts: dict[str, dict[str, Any]] = field(default_factory=dict)


class HarnessAdapter(Protocol):
    harness_id: str

    def probe(
        self,
        request: RunRequest,
        build: Mapping[str, Any],
        environment: Mapping[str, str],
        secrets: Sequence[str],
    ) -> CapabilityResult: ...

    def prepare(
        self,
        request: RunRequest,
        build: Mapping[str, Any],
        environment: Mapping[str, str],
        secrets: Sequence[str],
        capability: CapabilityResult,
        prompt: str,
    ) -> Invocation: ...

    def interpret(
        self,
        stdout_path: Path,
        stderr_path: Path,
        return_code: int | None,
        termination: str,
    ) -> HarnessObservation: ...
    def stream_usage_decoder(self) -> StreamUsageDecoder: ...

    def legacy_run_fields(self, capability: CapabilityResult) -> dict[str, Any]: ...

    def handoff_filesystem_enforcement(self, capability: CapabilityResult) -> str: ...


def _process_group_exists(process_group: int) -> bool:
    try:
        os.killpg(process_group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _signal_process_group(
    process_group: int, requested_signal: signal.Signals, cleanup: dict[str, Any]
) -> None:
    if not _process_group_exists(process_group):
        return
    os.killpg(process_group, requested_signal)
    cleanup["signals_sent"].append(requested_signal.name)


def _arm_parent_death_signal() -> None:
    """Ask Linux to terminate the harness if its runner owner disappears."""

    if not sys.platform.startswith("linux"):
        raise OSError("PR_SET_PDEATHSIG is only available on Linux")
    expected_parent = os.getppid()
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(1, int(signal.SIGTERM), 0, 0, 0) != 0:
        error_number = ctypes.get_errno()
        raise OSError(error_number, "prctl(PR_SET_PDEATHSIG) failed")
    # Parent death can race the prctl call. Close that gap before exec.
    if os.getppid() != expected_parent:
        os.kill(os.getpid(), signal.SIGTERM)


def _set_child_subreaper(enabled: bool) -> str | None:
    if not sys.platform.startswith("linux"):
        return "PR_SET_CHILD_SUBREAPER is only available on Linux"
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, int(enabled), 0, 0, 0) == 0:
        return None
    error_number = ctypes.get_errno()
    return f"prctl(PR_SET_CHILD_SUBREAPER) failed: errno={error_number}"


def _enable_child_subreaper() -> tuple[bool, str | None, int | None]:
    """Keep daemonized descendants attributable, preserving caller state."""

    if not sys.platform.startswith("linux"):
        return False, "PR_SET_CHILD_SUBREAPER is only available on Linux", None
    libc = ctypes.CDLL(None, use_errno=True)
    previous = ctypes.c_int()
    if libc.prctl(37, ctypes.byref(previous), 0, 0, 0) != 0:
        error_number = ctypes.get_errno()
        return (
            False,
            f"prctl(PR_GET_CHILD_SUBREAPER) failed: errno={error_number}",
            None,
        )
    error = _set_child_subreaper(True)
    if error is not None:
        return False, error, previous.value
    return True, None, previous.value


def _reap_adopted_children(excluded_pids: set[int]) -> None:
    """Reap only children created after the harness boundary was established."""

    for pid in _direct_child_pids() - excluded_pids:
        try:
            os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            continue
        except ProcessLookupError:
            continue


def _direct_child_pids() -> set[int]:
    children: set[int] = set()
    current_pid = os.getpid()
    try:
        entries = tuple(Path("/proc").iterdir())
    except OSError:
        return children
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            status = (entry / "status").read_text(encoding="utf-8", errors="replace")
            ppid_line = next(
                line for line in status.splitlines() if line.startswith("PPid:")
            )
            if int(ppid_line.split()[1]) == current_pid:
                children.add(int(entry.name))
        except (FileNotFoundError, ProcessLookupError, StopIteration, ValueError):
            continue
    return children


def _ancestor_pids() -> set[int]:
    ancestors: set[int] = set()
    pid = os.getpid()
    while pid > 1:
        try:
            status = Path(f"/proc/{pid}/status").read_text(
                encoding="utf-8", errors="replace"
            )
            ppid_line = next(
                line for line in status.splitlines() if line.startswith("PPid:")
            )
            pid = int(ppid_line.split()[1])
        except (FileNotFoundError, OSError, StopIteration, ValueError):
            break
        if pid > 0:
            ancestors.add(pid)
    return ancestors


def _process_group_inventory(
    process_group: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Capture live members of one harness process group for cleanup evidence."""

    records: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        entries = tuple(Path("/proc").iterdir())
    except OSError as exc:
        return [], [f"cannot enumerate /proc: {type(exc).__name__}: {exc}"]
    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            if os.getpgid(pid) != process_group:
                continue
        except (ProcessLookupError, PermissionError):
            continue
        try:
            status = (entry / "status").read_text(encoding="utf-8", errors="replace")
            fields = {
                line.split(":", 1)[0]: line.split(":", 1)[1].strip()
                for line in status.splitlines()
                if ":" in line
            }
            if fields.get("State", "").startswith("Z"):
                continue
            ppid = int(fields["PPid"])
            session = os.getsid(pid)
            command = (
                (entry / "cmdline")
                .read_bytes()
                .replace(b"\0", b" ")
                .decode("utf-8", errors="replace")
                .strip()
            )
            try:
                cwd = str((entry / "cwd").resolve(strict=True))
            except OSError:
                cwd = None
        except (FileNotFoundError, ProcessLookupError):
            continue
        except (KeyError, OSError, ValueError) as exc:
            errors.append(f"pid={pid}: {type(exc).__name__}: {exc}")
            continue
        records.append(
            {
                "pid": pid,
                "ppid": ppid,
                "process_group": process_group,
                "session": session,
                "cwd": cwd,
                "command": command[:500],
                "association_reasons": ["harness_process_group"],
            }
        )
    return sorted(records, key=lambda item: item["pid"]), errors


def _process_inventory(
    root: Path,
    excluded_adopted_pids: set[int],
    excluded_process_pids: set[int],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Find live processes that remain attributable to one run root."""

    records: list[dict[str, Any]] = []
    errors: list[str] = []
    current_pid = os.getpid()
    root = root.resolve()
    marker = str(root)
    try:
        entries = tuple(Path("/proc").iterdir())
    except OSError as exc:
        return [], [f"cannot enumerate /proc: {type(exc).__name__}: {exc}"]
    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid == current_pid or pid in excluded_process_pids:
            continue
        try:
            status = (entry / "status").read_text(encoding="utf-8", errors="replace")
            fields = {
                line.split(":", 1)[0]: line.split(":", 1)[1].strip()
                for line in status.splitlines()
                if ":" in line
            }
            if fields.get("State", "").startswith("Z"):
                continue
            ppid = int(fields["PPid"])
            process_group = os.getpgid(pid)
            session = os.getsid(pid)
        except (FileNotFoundError, ProcessLookupError):
            continue
        except (KeyError, OSError, ValueError) as exc:
            errors.append(f"pid={pid}: {type(exc).__name__}: {exc}")
            continue

        command = ""
        try:
            command = (
                (entry / "cmdline")
                .read_bytes()
                .replace(b"\0", b" ")
                .decode("utf-8", errors="replace")
                .strip()
            )
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError as exc:
            errors.append(f"pid={pid} cmdline: {type(exc).__name__}: {exc}")

        cwd: Path | None
        try:
            cwd = (entry / "cwd").resolve(strict=True)
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError:
            cwd = None

        reasons: list[str] = []
        if ppid == current_pid and pid not in excluded_adopted_pids:
            reasons.append("adopted_by_runner_subreaper")
        if marker in command:
            reasons.append("run_root_in_command")
        if cwd is not None:
            try:
                cwd.relative_to(root)
                reasons.append("cwd_under_run_root")
            except ValueError:
                pass
        if not reasons:
            continue
        records.append(
            {
                "pid": pid,
                "ppid": ppid,
                "process_group": process_group,
                "session": session,
                "cwd": str(cwd) if cwd is not None else None,
                "command": command[:500],
                "association_reasons": reasons,
            }
        )
    return sorted(records, key=lambda item: item["pid"]), errors


def _cleanup_root_processes(
    root: Path, cleanup: dict[str, Any], excluded_adopted_pids: set[int]
) -> None:
    """Terminate precisely attributed residual processes and prove quiescence."""

    excluded_process_pids = _ancestor_pids()
    cleanup["excluded_ancestor_pids"] = sorted(excluded_process_pids)
    _reap_adopted_children(excluded_adopted_pids)
    before, scan_errors = _process_inventory(
        root, excluded_adopted_pids, excluded_process_pids
    )
    cleanup["root_scan_errors"] = scan_errors
    cleanup["residual_processes_before"] = before
    cleanup["residual_processes_detected"] = bool(before)
    cleanup["root_signals_sent"] = []
    own_group = os.getpgrp()

    if scan_errors:
        cleanup["residual_processes_after"] = before
        cleanup["cleanup_complete"] = False
        cleanup["quiescence_confirmed"] = False
        cleanup["lifecycle_status"] = "cleanup_failed"
        return

    groups = sorted(
        {
            int(item["process_group"])
            for item in before
            if int(item["process_group"]) > 0
            and int(item["process_group"]) != own_group
        }
    )
    for group in groups:
        try:
            os.killpg(group, signal.SIGTERM)
            cleanup["root_signals_sent"].append(
                {"process_group": group, "signal": "SIGTERM"}
            )
        except ProcessLookupError:
            pass
        except (PermissionError, OSError) as exc:
            cleanup["root_scan_errors"].append(
                f"killpg({group}, SIGTERM): {type(exc).__name__}: {exc}"
            )

    deadline = time.monotonic() + 5
    remaining = before
    while remaining and time.monotonic() < deadline:
        time.sleep(0.05)
        _reap_adopted_children(excluded_adopted_pids)
        remaining, errors = _process_inventory(
            root, excluded_adopted_pids, excluded_process_pids
        )
        cleanup["root_scan_errors"].extend(errors)

    remaining_groups = sorted(
        {
            int(item["process_group"])
            for item in remaining
            if int(item["process_group"]) > 0
            and int(item["process_group"]) != own_group
        }
    )
    for group in remaining_groups:
        try:
            os.killpg(group, signal.SIGKILL)
            cleanup["root_signals_sent"].append(
                {"process_group": group, "signal": "SIGKILL"}
            )
        except ProcessLookupError:
            pass
        except (PermissionError, OSError) as exc:
            cleanup["root_scan_errors"].append(
                f"killpg({group}, SIGKILL): {type(exc).__name__}: {exc}"
            )

    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        time.sleep(0.05)
        _reap_adopted_children(excluded_adopted_pids)
        remaining, errors = _process_inventory(
            root, excluded_adopted_pids, excluded_process_pids
        )
        cleanup["root_scan_errors"].extend(errors)
        if not remaining:
            break
    if not remaining:
        time.sleep(0.25)
        _reap_adopted_children(excluded_adopted_pids)
        remaining, errors = _process_inventory(
            root, excluded_adopted_pids, excluded_process_pids
        )
        cleanup["root_scan_errors"].extend(errors)

    cleanup["residual_processes_after"] = remaining
    cleanup["quiescence_confirmed"] = not remaining
    cleanup["cleanup_complete"] = not remaining and not cleanup["root_scan_errors"]
    cleanup["lifecycle_status"] = (
        "residual_processes_terminated"
        if before and cleanup["cleanup_complete"]
        else "clean"
        if cleanup["cleanup_complete"]
        else "cleanup_failed"
    )


class ProcessObserver(Protocol):
    def observe_stdout(self, line: str) -> None: ...

    def poll(self, now: float | None = None) -> None: ...

    def finish(self, termination: str, return_code: int | None) -> dict[str, Any]: ...


def stream_process(
    command: Sequence[str],
    cwd: Path,
    environment: Mapping[str, str],
    prompt: str | None,
    stdout_path: Path,
    stderr_path: Path,
    secrets: Iterable[str],
    timeout_seconds: int,
    live_output: str | None = None,
    live_message_parser: Callable[[str], str | None] | None = None,
    observer: ProcessObserver | None = None,
    resource_monitor: Callable[[], str | None] | None = None,
) -> tuple[int | None, str, dict[str, Any]]:
    subreaper_enabled, subreaper_error, previous_subreaper_state = (
        _enable_child_subreaper()
    )
    if not subreaper_enabled:
        raise RunnerError(subreaper_error or "cannot enable child subreaper")
    secret_values = tuple(secrets)
    preexisting_child_pids = _direct_child_pids()
    try:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=dict(environment),
            stdin=subprocess.PIPE if prompt is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            start_new_session=True,
            preexec_fn=_arm_parent_death_signal,
        )
    except BaseException:
        _set_child_subreaper(bool(previous_subreaper_state))
        raise
    process_group = process.pid
    cleanup: dict[str, Any] = {
        "process_group": process_group,
        "signals_sent": [],
        "remaining_group_after_parent_exit": False,
        "drain_threads_complete": False,
        "subreaper_enabled": subreaper_enabled,
        "subreaper_error": subreaper_error,
        "subreaper_previous_state": previous_subreaper_state,
        "parent_death_signal": "SIGTERM",
        "root_scan_scope": str(cwd.parent.resolve()),
        "cleanup_complete": False,
        "lifecycle_status": "running",
    }
    assert process.stdout is not None and process.stderr is not None
    if prompt is not None:
        assert process.stdin is not None
        process.stdin.write(prompt)
        process.stdin.close()

    def drain(
        source: Any, destination: Path, mirror: Any = None, observe: bool = False
    ) -> None:
        with destination.open("w", encoding="utf-8") as handle:
            for line in source:
                safe_line = redact(line, secret_values)
                handle.write(safe_line)
                handle.flush()
                rendered = None
                if mirror is not None:
                    if live_output == "raw":
                        rendered = safe_line
                    elif observe and live_message_parser is not None:
                        rendered = live_message_parser(safe_line)
                if rendered:
                    mirror.write(rendered)
                    if not rendered.endswith("\n"):
                        mirror.write("\n")
                    mirror.flush()
                if observe and observer is not None:
                    observer.observe_stdout(safe_line)

    threads = [
        threading.Thread(
            target=drain,
            args=(
                process.stdout,
                stdout_path,
                sys.stdout if live_output else None,
                True,
            ),
            daemon=True,
        ),
        threading.Thread(
            target=drain,
            args=(
                process.stderr,
                stderr_path,
                sys.stderr if live_output == "raw" else None,
            ),
            daemon=True,
        ),
    ]
    for thread in threads:
        thread.start()
    termination = "exited"
    return_code: int | None = None
    try:
        deadline = time.monotonic() + timeout_seconds
        while True:
            if observer is not None:
                observer.poll()
            return_code = process.poll()
            if return_code is not None:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(command, timeout_seconds)
            try:
                return_code = process.wait(timeout=min(1.0, remaining))
                break
            except subprocess.TimeoutExpired:
                if resource_monitor is None:
                    continue
                cap_reason = resource_monitor()
                if cap_reason is None:
                    continue
                termination = cap_reason
                _signal_process_group(process_group, signal.SIGTERM, cleanup)
                try:
                    return_code = process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    _signal_process_group(process_group, signal.SIGKILL, cleanup)
                    return_code = process.wait()
                break
    except subprocess.TimeoutExpired:
        termination = "timeout"
        _signal_process_group(process_group, signal.SIGTERM, cleanup)
        try:
            return_code = process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _signal_process_group(process_group, signal.SIGKILL, cleanup)
            return_code = process.wait()
    except KeyboardInterrupt:
        termination = "interrupted"
        _signal_process_group(process_group, signal.SIGINT, cleanup)
        try:
            return_code = process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _signal_process_group(process_group, signal.SIGKILL, cleanup)
            return_code = process.wait()
    finally:
        # A native harness may exit while a downloader/training/background child
        # keeps the inherited pipes and GPU allocation alive. The smoke gate
        # reproduced this on the current host, so all adapters now share one
        # process-session cleanup path.
        _reap_adopted_children(preexisting_child_pids)
        group_before, group_scan_errors = _process_group_inventory(process_group)
        cleanup["process_group_members_before"] = group_before
        cleanup["process_group_scan_errors"] = group_scan_errors
        if _process_group_exists(process_group):
            cleanup["remaining_group_after_parent_exit"] = process.poll() is not None
            _signal_process_group(process_group, signal.SIGTERM, cleanup)
            deadline = time.monotonic() + 2
            while _process_group_exists(process_group) and time.monotonic() < deadline:
                time.sleep(0.05)
                _reap_adopted_children(preexisting_child_pids)
            if _process_group_exists(process_group):
                _signal_process_group(process_group, signal.SIGKILL, cleanup)
        _cleanup_root_processes(cwd.parent, cleanup, preexisting_child_pids)
        group_after, group_after_errors = _process_group_inventory(process_group)
        cleanup["process_group_members_after"] = group_after
        cleanup["process_group_scan_errors"].extend(group_after_errors)
        cleanup["residual_processes_detected"] = bool(
            cleanup.get("residual_processes_before") or group_before
        )
        if group_after or cleanup["process_group_scan_errors"]:
            cleanup["cleanup_complete"] = False
            cleanup["quiescence_confirmed"] = False
            cleanup["lifecycle_status"] = "cleanup_failed"
        elif group_before and cleanup.get("cleanup_complete"):
            cleanup["lifecycle_status"] = "residual_processes_terminated"
        for key in (
            "process_group_members_before",
            "process_group_members_after",
            "residual_processes_before",
            "residual_processes_after",
        ):
            for item in cleanup.get(key, []):
                item["command"] = redact(item.get("command", ""), secret_values)
        for thread in threads:
            thread.join(timeout=5)
        cleanup["drain_threads_complete"] = all(
            not thread.is_alive() for thread in threads
        )
        if not cleanup["drain_threads_complete"]:
            cleanup["cleanup_complete"] = False
            cleanup["quiescence_confirmed"] = False
            cleanup["lifecycle_status"] = "cleanup_failed"
        restore_error = _set_child_subreaper(bool(previous_subreaper_state))
        cleanup["subreaper_restore_error"] = restore_error
        cleanup["subreaper_restored"] = restore_error is None
        if restore_error is not None:
            cleanup["cleanup_complete"] = False
            cleanup["quiescence_confirmed"] = False
            cleanup["lifecycle_status"] = "cleanup_failed"
        if observer is not None:
            observer.finish(termination, return_code)
        process.stdout.close()
        process.stderr.close()
    return return_code, termination, cleanup


def _receipt_locator(
    path: Path, operator: Path, schema_version: int = 1
) -> dict[str, Any]:
    return {
        "path": path.relative_to(operator.parent).as_posix(),
        "sha256": sha256_file(path),
        "schema_version": schema_version,
    }


def _environment_summary(
    environment: Mapping[str, str], credential_env_var: str | None
) -> dict[str, Any]:
    public = {
        key: environment.get(key)
        for key in (
            "ARIS_REPO",
            "CUDA_VISIBLE_DEVICES",
            "KIMI_CODE_HOME",
            "XDG_CONFIG_HOME",
        )
        if key in environment
    }
    return {
        "allowlist_version": 1,
        "public_values": public,
        "home": "inherited" if "HOME" in environment else "absent",
        "path": "inherited_allowlist" if "PATH" in environment else "absent",
        "credential": {
            "env_var": credential_env_var,
            "present": bool(credential_env_var and environment.get(credential_env_var)),
            "value_recorded": False,
        },
    }


def _base_record(build: Mapping[str, Any]) -> dict[str, Any]:
    record = {
        "schema_version": 2,
        "task_id": build["task_id"],
        "agent_task_id": build["agent_task_id"],
        "mode": build["mode"],
        "target": build["target"],
        "run_id": build["run_id"],
        "evaluation_mode": build["evaluation_mode"],
        "condition_label": build["condition_label"],
    }
    if build.get("mode_variant"):
        record["mode_variant"] = build["mode_variant"]
        record["condition_fingerprint"] = build["condition_fingerprint"]
    if build.get("claim_execution_protocol_id"):
        record["claim_execution_protocol_id"] = build["claim_execution_protocol_id"]
    if "claim_optimization_loop_treatment" in build:
        record["claim_optimization_loop_treatment"] = build[
            "claim_optimization_loop_treatment"
        ]
    return record


def _common_capability_fields(
    request: RunRequest,
    adapter: HarnessAdapter,
    build: Mapping[str, Any],
    agent_space: Path,
    prompt: str,
) -> dict[str, Any]:
    adapter_path = Path(inspect.getfile(adapter.__class__)).resolve()
    executable = shutil.which(request.binary) if request.binary else None
    executable_path = Path(executable).resolve() if executable else None
    return {
        "schema_version": 1,
        "harness": adapter.harness_id,
        "requested_primary_model": request.model,
        "requested_reasoning_effort": request.reasoning_effort,
        "requested_context_class": request.context_class,
        "primary_model_fallback_allowed": False,
        "task_id": build["task_id"],
        "run_id": build["run_id"],
        "agent_space_tree_sha256": tree_sha256(agent_space),
        "build_sha256": sha256_file(request.run_dir / "operator" / "build.json"),
        "initial_prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "hard_isolation_claimed": False,
        "implementation": {
            "adapter_path": str(adapter_path),
            "adapter_sha256": sha256_file(adapter_path),
            "executable_path": str(executable_path) if executable_path else None,
            "executable_sha256": (
                sha256_file(executable_path)
                if executable_path is not None and executable_path.is_file()
                else None
            ),
        },
        "config_content_hash": None,
        "config_content_hash_unavailable_reason": (
            "credential-bearing vendor config is not read or hashed"
        ),
        "probed_at": now_utc(),
    }


def probe_adapter(request: RunRequest, adapter: HarnessAdapter) -> dict[str, Any]:
    run_dir = request.run_dir.resolve(strict=True)
    agent_space = run_dir / "agent_space"
    operator = run_dir / "operator"
    build = read_json(operator / "build.json")
    prompt = (operator / "initial_prompt.md").read_text(encoding="utf-8")
    expected_tree = build.get("agent_space_tree_sha256")
    observed_tree = tree_sha256(agent_space)
    if expected_tree != observed_tree:
        raise RunnerError(
            "agent-space tree differs from the frozen build before capability probe: "
            f"expected={expected_tree}, observed={observed_tree}"
        )
    credential = build.get("credential", {})
    credential_env_var = (
        credential.get("env_var") if credential.get("required") else None
    )
    environment, secrets = controlled_environment(os.environ, credential_env_var)
    environment, _ = apply_gpu_ids(environment, request.gpu_ids)
    result = adapter.probe(request, build, environment, secrets)
    receipt = {
        **_common_capability_fields(request, adapter, build, agent_space, prompt),
        **result.receipt,
    }
    after_tree = tree_sha256(agent_space)
    receipt["agent_space_tree_sha256_after_probe"] = after_tree
    receipt["agent_space_unchanged"] = after_tree == expected_tree
    if not receipt["agent_space_unchanged"]:
        raise RunnerError("capability probe modified the frozen agent space")
    write_json(operator / "capability.json", receipt)
    return receipt


def run_with_adapter(request: RunRequest, adapter: HarnessAdapter) -> dict[str, Any]:
    run_dir = request.run_dir.resolve(strict=True)
    request = RunRequest(**{**request.__dict__, "run_dir": run_dir})
    if request.live_output not in {None, "messages", "raw"}:
        raise RunnerError(f"unsupported live output mode: {request.live_output}")
    live_message_parser: Callable[[str], str | None] | None = None
    if request.live_output == "messages":
        candidate = getattr(adapter, "live_message_text", None)
        if not callable(candidate):
            raise RunnerError(
                f"{adapter.harness_id} does not support live message output"
            )
        live_message_parser = candidate
    agent_space = run_dir / "agent_space"
    operator = run_dir / "operator"
    build = read_json(operator / "build.json")
    prompt = (operator / "initial_prompt.md").read_text(encoding="utf-8")
    condition_card = build.get("skill_condition_materialization", {}).get(
        "condition_card", {}
    )
    native_condition = isinstance(condition_card.get("native_contract"), dict)
    clean_home_enabled = bool(
        build.get("skill_condition_id") and adapter.harness_id == "codex"
    )
    clean_claude_home_enabled = bool(
        native_condition and adapter.harness_id == "claude-code"
    )
    if native_condition or clean_home_enabled:
        try:
            create_attempt_launch_lock(
                operator / "launch.lock", request.attempt_id or "default"
            )
        except BuildSupportError as exc:
            raise RunnerError(str(exc)) from exc
    expected_tree = build.get("agent_space_tree_sha256")
    observed_tree = tree_sha256(agent_space)
    if expected_tree != observed_tree:
        raise RunnerError(
            "agent-space tree differs from the frozen build before launch: "
            f"expected={expected_tree}, observed={observed_tree}"
        )

    credential = build.get("credential", {})
    credential_env_var = (
        credential.get("env_var") if credential.get("required") else None
    )
    environment, secrets = controlled_environment(os.environ, credential_env_var)
    clean_home_path = None
    if clean_home_enabled:
        source_home = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
        try:
            clean_home = create_clean_codex_home(operator / "runtime-home", source_home)
        except (BuildSupportError, OSError) as exc:
            raise RunnerError(f"clean Codex home failed: {exc}") from exc
        clean_home_path = operator / "clean_home.json"
        write_json(clean_home_path, clean_home)
        environment.update(clean_home["environment_overrides"])
    elif clean_claude_home_enabled:
        explicit_source = os.environ.get("NRB_CLAUDE_CREDENTIAL_SOURCE_HOME")
        if explicit_source and not Path(explicit_source).is_absolute():
            raise RunnerError(
                "NRB_CLAUDE_CREDENTIAL_SOURCE_HOME must be an absolute path"
            )
        source_home = (
            Path(explicit_source) if explicit_source else Path.home() / ".claude"
        )
        try:
            clean_home = create_clean_claude_home(
                operator / "runtime-home", source_home
            )
        except (BuildSupportError, OSError) as exc:
            raise RunnerError(f"clean Claude home failed: {exc}") from exc
        if explicit_source:
            clean_home["credential"]["source_kind"] = "explicit-operator-home"
        clean_home_path = operator / "clean_home.json"
        write_json(clean_home_path, clean_home)
        environment.update(clean_home["environment_overrides"])
    environment, parsed_gpu_ids = apply_gpu_ids(environment, request.gpu_ids)
    capability = adapter.probe(request, build, environment, secrets)
    capability.receipt = {
        **_common_capability_fields(request, adapter, build, agent_space, prompt),
        **capability.receipt,
    }
    if clean_home_path is not None:
        capability.receipt["clean_home_receipt"] = _receipt_locator(
            clean_home_path, operator
        )
    capability.receipt["agent_space_tree_sha256_after_probe"] = tree_sha256(agent_space)
    capability.receipt["agent_space_unchanged"] = (
        capability.receipt["agent_space_tree_sha256_after_probe"] == expected_tree
    )
    if capability.receipt.get("probe_status") != "passed":
        write_json(operator / "capability.json", capability.receipt)
        raise RunnerError(
            f"{adapter.harness_id} capability probe failed: "
            f"{capability.receipt.get('failure_reason', 'unspecified')}"
        )
    if not capability.receipt["agent_space_unchanged"]:
        raise RunnerError("capability probe modified the frozen agent space")
    capability_path = operator / "capability.json"
    write_json(capability_path, capability.receipt)

    invocation = adapter.prepare(
        request,
        build,
        environment,
        secrets,
        capability,
        prompt,
    )
    if tree_sha256(agent_space) != expected_tree:
        raise RunnerError("adapter preparation modified the frozen agent space")
    all_secrets = [*secrets, *invocation.secrets]
    redacted_argv = [redact(part, all_secrets) for part in invocation.argv]
    invocation_receipt = {
        "schema_version": 1,
        "run_id": build["run_id"],
        "batch_id": request.batch_id,
        "protocol_id": request.protocol_id,
        "slot_id": request.slot_id,
        "attempt_id": request.attempt_id,
        "harness": adapter.harness_id,
        "requested_primary_model": request.model,
        "resolved_primary_model": capability.receipt.get("resolved_primary_model"),
        "requested_context_class": request.context_class,
        "requested_reasoning_effort": request.reasoning_effort,
        "primary_model_fallback_allowed": False,
        "argv": redacted_argv,
        "cwd": str(agent_space),
        "stdin_path": "operator/initial_prompt.md",
        "stdin_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "prompt_transport": "stdin" if invocation.stdin_text is not None else "argv",
        "agent_space_tree_sha256": tree_sha256(agent_space),
        "task_package_commit": build["task_package_commit"],
        "build_sha256": sha256_file(operator / "build.json"),
        "budget": build["budget"],
        "timeout_seconds": request.timeout_seconds,
        "environment": _environment_summary(invocation.environment, credential_env_var),
        "capability_receipt": _receipt_locator(capability_path, operator),
        "clean_home_receipt": (
            _receipt_locator(clean_home_path, operator)
            if clean_home_path is not None
            else None
        ),
        "metadata": invocation.metadata,
        "prepared_at": now_utc(),
    }
    invocation_path = operator / "invocation.json"
    write_json(invocation_path, invocation_receipt)
    cadence_controller = (
        create_cadence_controller(
            harness=adapter.harness_id,
            condition_card=condition_card,
            binary=invocation.argv[0],
            agent_space=agent_space,
            operator=operator,
            environment=invocation.environment,
            launch_lock=operator / "launch.lock",
        )
        if native_condition
        else None
    )

    claim_telemetry = None
    telemetry_contract = build.get("claim_telemetry_contract")
    if isinstance(telemetry_contract, Mapping):
        decoder_factory = getattr(adapter, "stream_usage_decoder", None)
        usage_decoder = (
            decoder_factory()
            if callable(decoder_factory)
            else UnavailableUsageDecoder()
        )
        claim_telemetry = ClaimTelemetryObserver(
            source_path=agent_space / telemetry_contract["event_path"],
            output_path=operator / "claim_telemetry.jsonl",
            usage_decoder=usage_decoder,
            metric_claim_ids=set(telemetry_contract.get("metric_claim_ids", [])),
            mode=build.get("mode"),
        )
    process_observers = [
        value for value in (cadence_controller, claim_telemetry) if value is not None
    ]
    process_observer = (
        FanoutObserver(process_observers)
        if len(process_observers) > 1
        else process_observers[0]
        if process_observers
        else None
    )

    side_effect_before = None
    side_effect_before_path = None
    side_effect_allowed_roots: list[str] = []
    if build.get("skill_condition_id"):
        condition_card = build.get("skill_condition_materialization", {}).get(
            "condition_card", {}
        )
        raw_allowed_roots = condition_card.get("allowed_work_roots")
        if not isinstance(raw_allowed_roots, list) or not all(
            isinstance(item, str) for item in raw_allowed_roots
        ):
            raise RunnerError(
                "skill condition is missing a valid allowed_work_roots contract"
            )
        side_effect_allowed_roots = list(raw_allowed_roots)
        side_effect_before = capture_snapshot(
            agent_space,
            root_label="agent-space",
            exclude_prefixes=[".git"],
        )
        side_effect_before_path = operator / "side_effects-before.json"
        write_json(side_effect_before_path, side_effect_before)

    started = now_utc()
    running = {
        **_base_record(build),
        "record_state": "running",
        "started_at": started,
        "model": request.model,
        "model_reasoning_effort": request.reasoning_effort,
        "initial_prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "timeout_seconds": request.timeout_seconds,
        "gpu_ids": parsed_gpu_ids,
        "cuda_visible_devices": invocation.environment.get("CUDA_VISIBLE_DEVICES"),
        "operator_intervention": [],
        "live_output": request.live_output,
        "harness": adapter.harness_id,
        "requested_context_class": request.context_class,
        "capability_receipt": _receipt_locator(capability_path, operator),
        "invocation_receipt": _receipt_locator(invocation_path, operator),
        **adapter.legacy_run_fields(capability),
    }
    if credential:
        running["credential"] = {
            "env_var": credential_env_var,
            "required": bool(credential.get("required")),
            "available": credential_env_var is not None,
        }
    write_json(operator / "run.json", running)

    stdout_path = operator / "stdout.log"
    stderr_path = operator / "stderr.log"
    monotonic_started = time.monotonic()
    return_code, raw_termination, process_cleanup = stream_process(
        invocation.argv,
        agent_space,
        invocation.environment,
        invocation.stdin_text,
        stdout_path,
        stderr_path,
        all_secrets,
        request.timeout_seconds,
        live_output=request.live_output,
        live_message_parser=live_message_parser,
        observer=process_observer,
    )
    elapsed_seconds = time.monotonic() - monotonic_started
    if not process_cleanup.get("cleanup_complete"):
        blocked = {
            **running,
            "record_state": "cleanup_blocked",
            "wall_clock_elapsed_seconds": elapsed_seconds,
            "exit_code": return_code,
            "termination_status": raw_termination,
            "process_cleanup": process_cleanup,
            "cleanup_blocker": "root_process_cleanup_incomplete",
        }
        write_json(operator / "run.json", blocked)
        raise RunnerError("root process cleanup incomplete; attempt left blocked")
    stderr = (
        stderr_path.read_text(encoding="utf-8", errors="replace")
        if stderr_path.is_file()
        else ""
    )
    normalized_termination = termination_status(raw_termination, return_code, stderr)
    observation = adapter.interpret(
        stdout_path,
        stderr_path,
        return_code,
        normalized_termination,
    )
    operator_receipt_locators: dict[str, dict[str, Any]] = {}
    cadence_receipt = (
        cadence_controller.receipt
        if cadence_controller is not None
        else {"applicable": False, "complete": True}
    )
    if cadence_controller is not None:
        cadence_path = operator / "cadence.json"
        write_json(cadence_path, cadence_receipt)
        operator_receipt_locators["cadence.json"] = _receipt_locator(
            cadence_path, operator
        )

    claim_telemetry_receipt = (
        claim_telemetry.receipt
        if claim_telemetry is not None
        else {
            "schema_version": 1,
            "applicable": False,
            "diagnostics_ready": False,
            "acceptance_blocking": False,
        }
    )
    if claim_telemetry is not None:
        summary_path = operator / "claim_telemetry_summary.json"
        write_json(summary_path, claim_telemetry_receipt)
        operator_receipt_locators["claim_telemetry_summary.json"] = _receipt_locator(
            summary_path, operator
        )
        operator_receipt_locators["claim_telemetry.jsonl"] = _receipt_locator(
            claim_telemetry.output_path, operator
        )

    for filename, payload in observation.operator_receipts.items():
        if Path(filename).name != filename or not filename.endswith(".json"):
            raise RunnerError(f"invalid adapter operator receipt filename: {filename}")
        receipt_path = operator / filename
        write_json(receipt_path, payload)
        operator_receipt_locators[filename] = _receipt_locator(receipt_path, operator)

    normalized_path = operator / "normalized_events.jsonl"
    write_text(
        normalized_path,
        "".join(
            json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n"
            for event in observation.normalized_events
        ),
    )
    if observation.final_message:
        write_text(
            operator / "final_response.md",
            redact(observation.final_message, all_secrets).rstrip() + "\n",
        )

    side_effect_comparison = None
    side_effect_path = None
    if side_effect_before is not None and side_effect_before_path is not None:
        side_effect_after = capture_snapshot(
            agent_space,
            root_label="agent-space",
            exclude_prefixes=[".git"],
        )
        side_effect_after_path = operator / "side_effects-after.json"
        write_json(side_effect_after_path, side_effect_after)
        side_effect_comparison = compare_snapshots(
            side_effect_before,
            side_effect_after,
            allowed_write_prefixes=side_effect_allowed_roots,
        )
        side_effect_comparison["before_snapshot"] = _receipt_locator(
            side_effect_before_path, operator
        )
        side_effect_comparison["after_snapshot"] = _receipt_locator(
            side_effect_after_path, operator
        )
        side_effect_comparison["observation_scope"] = {
            "covered": ["agent_space paths except .git internals"],
            "not_covered": [
                "host filesystem outside agent_space",
                "operator directory",
                "process attribution",
            ],
            "boundary_strength": "soft",
        }
        side_effect_path = operator / "side_effects.json"
        write_json(side_effect_path, side_effect_comparison)

    artifact_shape_check = required_output_check(agent_space, build["required_outputs"])
    claim_terminal_check = validate_claim_terminal(agent_space, build)
    normalized_state = claim_terminal_check.pop("normalized_state", None)
    if normalized_state is not None:
        normalized_claim_path = operator / "claim_state.normalized.json"
        write_json(normalized_claim_path, normalized_state)
        claim_terminal_check["normalized_state_path"] = (
            "operator/claim_state.normalized.json"
        )
    files = submission_manifest(agent_space)
    codex_state_database = None
    if adapter.harness_id == "codex":
        codex_home = invocation.environment.get("CODEX_HOME")
        if codex_home:
            codex_state_database = Path(codex_home) / "state_5.sqlite"
    native_invocation = audit_native_invocation(
        harness=adapter.harness_id,
        condition_card=condition_card,
        prompt=prompt,
        stdout_path=stdout_path,
        agent_space=agent_space,
        capability_receipt=capability.receipt,
        codex_state_database=codex_state_database,
    )
    reviewer_execution = audit_reviewer_execution(
        harness=adapter.harness_id,
        condition_card=condition_card,
        stdout_path=stdout_path,
        agent_space=agent_space,
        primary_model=str(
            capability.receipt.get("resolved_primary_model") or request.model
        ),
        primary_effort=request.reasoning_effort,
        adapter_receipts=observation.operator_receipts,
        codex_state_database=codex_state_database,
    )
    reviewer_path = operator / "reviewer_execution.json"
    write_json(reviewer_path, reviewer_execution)
    operator_receipt_locators["reviewer_execution.json"] = _receipt_locator(
        reviewer_path, operator
    )
    native_invocation_path = operator / "native_invocation.json"
    write_json(native_invocation_path, native_invocation)
    operator_receipt_locators["native_invocation.json"] = _receipt_locator(
        native_invocation_path, operator
    )
    claim_state_blocks_acceptance = bool(
        (build.get("claim_state_contract") or {}).get("acceptance_blocking", True)
    )
    accepted = (
        runner_accepted(
            normalized_termination,
            return_code,
            artifact_shape_check["complete"],
            claim_terminal_check["complete"] or not claim_state_blocks_acceptance,
        )
        and (side_effect_comparison is None or side_effect_comparison["complete"])
        and native_invocation["complete"]
        and cadence_receipt["complete"]
        and reviewer_execution["complete"]
        and process_cleanup.get("lifecycle_status") == "clean"
    )
    git_status = subprocess.run(
        ["git", "-C", str(agent_space), "status", "--short"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    final = {
        **running,
        "record_state": "finalized",
        "accepted": accepted,
        "ended_at": now_utc(),
        "wall_clock_elapsed_seconds": elapsed_seconds,
        "exit_code": return_code,
        "termination_status": normalized_termination,
        "process_cleanup": process_cleanup,
        "artifact_shape_check": artifact_shape_check,
        "claim_terminal_check": claim_terminal_check,
        "token_usage": observation.token_usage,
        "model_usage": observation.model_usage
        or capability.receipt.get("model_usage", []),
        "harness_observation": observation.metadata,
        "submission_files": files,
        "adapter_operator_receipts": operator_receipt_locators,
        "stdout_path": "operator/stdout.log",
        "stderr_path": "operator/stderr.log",
        "normalized_event_index": _receipt_locator(
            normalized_path, operator, schema_version=1
        ),
        "final_response_path": (
            "operator/final_response.md" if observation.final_message else None
        ),
        "git_head": subprocess.run(
            ["git", "-C", str(agent_space), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip(),
        "git_status": git_status.splitlines(),
    }
    if side_effect_comparison is not None and side_effect_path is not None:
        final["side_effect_receipt"] = _receipt_locator(side_effect_path, operator)
        integration_reasons = []
        if not side_effect_comparison["complete"]:
            integration_reasons.append("forbidden_agent_space_mutation")
        if not native_invocation["complete"]:
            integration_reasons.append("native_root_skill_invocation_unproven")
        if not cadence_receipt["complete"]:
            integration_reasons.append("native_cadence_unproven")
        if not reviewer_execution["complete"]:
            integration_reasons.append("native_reviewer_execution_unproven")
        final["integration_valid"] = not integration_reasons
        final["integration_invalid_reasons"] = integration_reasons
    final["native_invocation"] = native_invocation
    final["cadence"] = cadence_receipt
    final["claim_telemetry"] = claim_telemetry_receipt
    final["reviewer_execution"] = reviewer_execution
    write_json(operator / "run.json", final)
    handoff = {
        "schema_version": 2,
        "task_id": build["task_id"],
        "task_package_commit": build["task_package_commit"],
        "mode": build["mode"],
        "target": build["target"],
        "run_id": build["run_id"],
        "evaluation_mode": build["evaluation_mode"],
        "condition_label": build["condition_label"],
        "accepted": accepted,
        "termination_status": normalized_termination,
        "exit_code": return_code,
        "wall_clock_elapsed_seconds": elapsed_seconds,
        "process_cleanup": process_cleanup,
        "artifact_shape_check": artifact_shape_check,
        "claim_terminal_check": claim_terminal_check,
        "token_usage": observation.token_usage,
        "submission_root": "agent_space/submission",
        "adapter_operator_receipts": operator_receipt_locators,
        "native_invocation": native_invocation,
        "reviewer_execution": reviewer_execution,
        "submission_files": files,
        "logs": ["operator/stdout.log", "operator/stderr.log", "operator/run.json"],
        "cadence": cadence_receipt,
        "claim_telemetry": claim_telemetry_receipt,
        "boundary_profile": build["boundary_profile"],
        "filesystem_enforcement": adapter.handoff_filesystem_enforcement(capability),
        "evaluation_handoff": build["evaluation_handoff"],
    }
    if build.get("mode_variant"):
        handoff["mode_variant"] = build["mode_variant"]
        handoff["condition_fingerprint"] = build["condition_fingerprint"]
    if build.get("claim_execution_protocol_id"):
        handoff["claim_execution_protocol_id"] = build["claim_execution_protocol_id"]
    if "claim_optimization_loop_treatment" in build:
        handoff["claim_optimization_loop_treatment"] = build[
            "claim_optimization_loop_treatment"
        ]
    write_json(operator / "handoff.json", handoff)
    return final
