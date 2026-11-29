"""Execution-backend contract for isolated specialized autoresearch systems."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

import yaml

from evaluator.hashing import sha256_json
from runtime.build_support import (
    BuildSupportError,
    atomic_publish_directory,
    build_condition_fingerprint,
)
from runtime.native_artifacts import NativeArtifactError, capture_native_artifacts
from runtime.specialized_lifecycle import LifecycleError, execute_lifecycle
from runtime.specialized_trace import (
    ACPX_TRACE_PROTOCOL,
    DS_TRACE_PROTOCOL,
    capture_acpx_trace,
    write_deepscientist_trace_manifest,
)
from runtime.specialized_usage import (
    ProviderUsageCollector,
    ProviderUsageError,
    UsageCollectionContext,
    normalize_provider_usage,
)


BACKEND_PROTOCOL = "disposable-execution-backend/v1"
FORMAL_RESOURCE_PROTOCOL = "wp6-formal-resource-manifest/v1"
CUDA_PROBE_PROTOCOL = "wp6-uid-cuda-probe/v1"
MINIMUM_GPU_MEMORY_BYTES = 32_000 * 1024**2
FORMAL_CAPTURE_LIMITS = {
    "max_files": 200_000,
    "max_bytes": 128 * 1024**3,
    "max_single_file_bytes": 64 * 1024**3,
}


class SpecializedBackendError(RuntimeError):
    """Raised when an execution request cannot satisfy the backend contract."""


@dataclass(frozen=True)
class RuntimeEntrypointProbe:
    argv: tuple[str, ...]
    cwd: str | None = None


@dataclass(frozen=True)
class BackendLaunchRequest:
    attempt_id: str
    projection_root: Path
    projection_sha256: str
    argv: tuple[str, ...]
    writable_root_ids: tuple[str, ...]
    capture_limits: Mapping[str, int]
    wall_clock_seconds: int
    model_call_cap: int | None
    token_cap: int | None
    cost_cap_usd: str | None
    condition_manifest: Mapping[str, Any]
    resource_manifest: Mapping[str, Any]
    secret_manifest: Mapping[str, Any]
    lifecycle_plan: Mapping[str, Any] = field(default_factory=dict)


class DisposableExecutionBackend(Protocol):
    def launch(
        self,
        request: BackendLaunchRequest,
        projection_fingerprint: Mapping[str, Any],
        destination: Path,
    ) -> dict[str, Any]: ...


def _validate_request(request: BackendLaunchRequest) -> None:
    if not request.attempt_id:
        raise SpecializedBackendError("attempt_id is required")
    if not request.argv or any(
        not isinstance(item, str) or not item for item in request.argv
    ):
        raise SpecializedBackendError("argv must contain non-empty strings")
    if not request.writable_root_ids or len(set(request.writable_root_ids)) != len(
        request.writable_root_ids
    ):
        raise SpecializedBackendError("writable_root_ids must be non-empty and unique")
    for field_name, value in (("wall_clock_seconds", request.wall_clock_seconds),):
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise SpecializedBackendError(f"{field_name} must be a positive integer")
    if request.model_call_cap is not None and (
        not isinstance(request.model_call_cap, int)
        or isinstance(request.model_call_cap, bool)
        or request.model_call_cap < 1
    ):
        raise SpecializedBackendError("model_call_cap must be positive or null")
    if not isinstance(request.resource_manifest, Mapping):
        raise SpecializedBackendError("resource_manifest must be an object")
    execution_scope = request.resource_manifest.get("execution_scope")
    if request.token_cap is None:
        if not (
            execution_scope in {"wp6_non_scored_recovery", "wp6_formal_native"}
            and request.resource_manifest.get("system_id")
            in {"autoresearchclaw", "deepscientist", "ai-scientist-v2"}
            and request.resource_manifest.get("token_cap_enforcement")
            == "observation_only"
        ):
            raise SpecializedBackendError(
                "null token cap requires explicit WP6 recovery or formal observation-only scope"
            )
    elif (
        not isinstance(request.token_cap, int)
        or isinstance(request.token_cap, bool)
        or request.token_cap < 1
    ):
        raise SpecializedBackendError(
            "token_cap must be positive or recovery observation-only"
        )
    usage_manifest = request.resource_manifest.get("provider_usage", {})
    if request.cost_cap_usd is None:
        if (
            not isinstance(usage_manifest, Mapping)
            or usage_manifest.get("billing_class") != "subscription_oauth"
            or not isinstance(usage_manifest.get("cost_unavailable_reason"), str)
            or not usage_manifest["cost_unavailable_reason"]
        ):
            raise SpecializedBackendError(
                "null cost cap requires subscription billing and unavailable reason"
            )
    else:
        try:
            cost = Decimal(request.cost_cap_usd)
        except (InvalidOperation, ValueError) as exc:
            raise SpecializedBackendError(
                "cost_cap_usd must be a decimal string or null"
            ) from exc
        if cost <= 0:
            raise SpecializedBackendError("cost_cap_usd must be positive")
    for label, manifest in (
        ("condition_manifest", request.condition_manifest),
        ("resource_manifest", request.resource_manifest),
        ("secret_manifest", request.secret_manifest),
    ):
        if not isinstance(manifest, Mapping):
            raise SpecializedBackendError(f"{label} must be an object")
    if request.lifecycle_plan and request.lifecycle_plan.get("protocol_id") != (
        "specialized-lifecycle-plan/v1"
    ):
        raise SpecializedBackendError("lifecycle_plan protocol is invalid")
    if execution_scope == "wp6_formal_native":
        _validate_formal_request(request)


def _validate_formal_request(request: BackendLaunchRequest) -> None:
    manifest = request.resource_manifest
    system_id = manifest.get("system_id")
    if manifest.get("protocol_id") != FORMAL_RESOURCE_PROTOCOL:
        raise SpecializedBackendError("formal resource manifest protocol is invalid")
    if request.wall_clock_seconds != 259_200:
        raise SpecializedBackendError("formal wall-clock cap must be 259200 seconds")
    if request.model_call_cap != 1_000:
        raise SpecializedBackendError("formal model-call/turn cap must be 1000")
    expected_unit = {
        "autoresearchclaw": "acp_request",
        "deepscientist": "completed_codex_turn",
    }.get(system_id)
    if manifest.get("model_call_unit") != expected_unit:
        raise SpecializedBackendError("formal model-call unit is invalid")
    if dict(request.capture_limits) != FORMAL_CAPTURE_LIMITS:
        raise SpecializedBackendError("formal capture limits are not frozen values")
    compute = manifest.get("compute")
    if not isinstance(compute, Mapping) or (
        compute.get("gpu_ids") != [0]
        or compute.get("gpu_count") != 1
        or compute.get("gpu_memory_bytes") != 32 * 1024**3
        or compute.get("minimum_observed_gpu_memory_bytes") != MINIMUM_GPU_MEMORY_BYTES
        or compute.get("concurrency") != 1
    ):
        raise SpecializedBackendError("formal compute allocation is invalid")
    cuda_probe = compute.get("cuda_probe")
    if (
        not isinstance(cuda_probe, Mapping)
        or cuda_probe.get("protocol_id") != CUDA_PROBE_PROTOCOL
        or cuda_probe.get("run_uid") != manifest.get("run_uid")
        or cuda_probe.get("gpu_ids") != compute.get("gpu_ids")
        or cuda_probe.get("expected_gpu_memory_bytes")
        != compute.get("minimum_observed_gpu_memory_bytes")
        or cuda_probe.get("passed") is not True
        or compute.get("cuda_probe_protocol_id") != CUDA_PROBE_PROTOCOL
        or compute.get("cuda_probe_sha256") != cuda_probe.get("sha256")
        or sha256_json(
            {key: value for key, value in cuda_probe.items() if key != "sha256"}
        )
        != cuda_probe.get("sha256")
    ):
        raise SpecializedBackendError("formal UID CUDA probe is invalid")
    approved_reads = manifest.get("approved_reads")
    if not isinstance(approved_reads, list) or not approved_reads:
        raise SpecializedBackendError("formal approved_reads must be non-empty")
    seen: set[str] = set()
    for entry in approved_reads:
        if not isinstance(entry, Mapping):
            raise SpecializedBackendError("formal approved-read entry is invalid")
        mount_id = entry.get("mount_id")
        target = entry.get("target")
        source_path = entry.get("source_path")
        if (
            not isinstance(mount_id, str)
            or re.fullmatch(r"approved-read-[0-9]{2}", mount_id) is None
            or mount_id in seen
            or target != f"mounts/{mount_id}"
            or not isinstance(source_path, str)
            or not Path(source_path).is_absolute()
        ):
            raise SpecializedBackendError("formal approved-read locator is invalid")
        seen.add(mount_id)


def _formal_cuda_environment(manifest: Mapping[str, Any]) -> dict[str, str]:
    if manifest.get("execution_scope") != "wp6_formal_native":
        return {}
    compute = manifest.get("compute")
    gpu_ids = compute.get("gpu_ids") if isinstance(compute, Mapping) else None
    if (
        not isinstance(gpu_ids, list)
        or not gpu_ids
        or any(
            not isinstance(item, int) or isinstance(item, bool) or item < 0
            for item in gpu_ids
        )
    ):
        raise SpecializedBackendError("formal CUDA environment binding is invalid")
    return {"CUDA_VISIBLE_DEVICES": ",".join(str(item) for item in gpu_ids)}


def _verify_projection(
    request: BackendLaunchRequest, projection_fingerprint: Mapping[str, Any]
) -> None:
    try:
        condition = projection_fingerprint["condition"]
        expected = projection_fingerprint["sha256"]
    except (KeyError, TypeError) as exc:
        raise SpecializedBackendError(
            "projection fingerprint receipt is invalid"
        ) from exc
    observed = build_condition_fingerprint(request.projection_root, condition)
    if request.projection_sha256 != expected or observed["sha256"] != expected:
        raise SpecializedBackendError("projection fingerprint mismatch")


class LocalFakeExecutionBackend:
    """Contract test double that writes fixtures and never executes vendor argv."""

    def __init__(self, artifacts: Mapping[str, Mapping[str, bytes]]) -> None:
        self._artifacts = {root_id: dict(files) for root_id, files in artifacts.items()}

    def launch(
        self,
        request: BackendLaunchRequest,
        projection_fingerprint: Mapping[str, Any],
        destination: Path,
    ) -> dict[str, Any]:
        _validate_request(request)
        _verify_projection(request, projection_fingerprint)
        if set(self._artifacts) != set(request.writable_root_ids):
            raise SpecializedBackendError(
                "fake artifacts do not match writable_root_ids"
            )
        result: dict[str, Any] = {}

        def materialize(staging: Path) -> None:
            with tempfile.TemporaryDirectory(prefix="nrb-wp6-fake-") as temporary:
                temporary_root = Path(temporary)
                writable_roots: dict[str, Path] = {}
                for root_id in request.writable_root_ids:
                    root = temporary_root / root_id
                    root.mkdir()
                    writable_roots[root_id] = root
                    for relative_value, payload in sorted(
                        self._artifacts[root_id].items()
                    ):
                        relative = Path(relative_value)
                        if (
                            relative.is_absolute()
                            or ".." in relative.parts
                            or not isinstance(payload, bytes)
                        ):
                            raise SpecializedBackendError(
                                "fake artifact fixture is invalid"
                            )
                        target = root / relative
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(payload)
                capture = capture_native_artifacts(
                    writable_roots,
                    request.capture_limits,
                    staging / "native_bundle",
                )
            receipt = {
                "protocol_id": BACKEND_PROTOCOL,
                "backend_id": "local-fake",
                "production_ready": False,
                "attempt_id": request.attempt_id,
                "projection_sha256": request.projection_sha256,
                "request": {
                    "argv_sha256": sha256_json(list(request.argv)),
                    "writable_root_ids": list(request.writable_root_ids),
                    "capture_limits": dict(request.capture_limits),
                    "wall_clock_seconds": request.wall_clock_seconds,
                    "model_call_cap": request.model_call_cap,
                    "token_cap": request.token_cap,
                    "cost_cap_usd": request.cost_cap_usd,
                    "condition_manifest_sha256": sha256_json(
                        request.condition_manifest
                    ),
                    "resource_manifest_sha256": sha256_json(request.resource_manifest),
                    "secret_manifest_sha256": sha256_json(request.secret_manifest),
                    "lifecycle_plan_sha256": sha256_json(request.lifecycle_plan),
                },
                "termination": {"reason": "fake_completed", "exit_code": 0},
                "resource": {
                    "wall_clock_seconds": 0,
                    "model_calls": 0,
                    "tokens": 0,
                    "cost_usd": "0",
                },
                "filesystem": {
                    "declared_writable_roots": list(request.writable_root_ids),
                    "outside_write_attempts": [],
                },
                "process": {
                    "vendor_command_executed": False,
                    "child_processes": [],
                },
                "network": {"attempts": [], "egress_policy": "fake-deny-all"},
                "artifact_capture": capture,
            }
            operator = staging / "operator"
            operator.mkdir()
            (operator / "backend.json").write_text(
                json.dumps(
                    receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                )
                + "\n",
                encoding="utf-8",
            )
            result.update(receipt)

        try:
            atomic_publish_directory(destination, materialize)
        except BuildSupportError as exc:
            raise SpecializedBackendError(str(exc)) from exc
        return result


def _replace_runtime_paths(
    value: Any,
    execution_root: Path,
    system_paths: Mapping[str, Path] | None = None,
) -> Any:
    if isinstance(value, dict):
        return {
            key: _replace_runtime_paths(item, execution_root, system_paths)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [
            _replace_runtime_paths(item, execution_root, system_paths) for item in value
        ]
    if not isinstance(value, str):
        return value
    replacements = {
        **{
            f"/nrb/system/{path_id}": str(path)
            for path_id, path in (system_paths or {}).items()
        },
        "/nrb/input": str(execution_root / "input"),
        "/nrb/output": str(execution_root / "output"),
        "/nrb/control": str(execution_root / "control"),
        "/nrb/secrets": str(execution_root / "secrets"),
    }
    rendered = value
    for source, target in sorted(
        replacements.items(), key=lambda item: len(item[0]), reverse=True
    ):
        rendered = rendered.replace(source, target)
    if "/nrb/system/" in rendered:
        raise SpecializedBackendError(f"unresolved system path: {value}")
    return rendered


def _make_readonly_tree(root: Path) -> None:
    for candidate in sorted(root.rglob("*"), reverse=True):
        metadata = candidate.lstat()
        if stat.S_ISLNK(metadata.st_mode):
            raise SpecializedBackendError("projection may not contain symlinks")
        candidate.chmod(0o555 if candidate.is_dir() else 0o444)
    root.chmod(0o555)


def _owned_directory(path: Path, run_uid: int, run_gid: int) -> None:
    path.mkdir(parents=True)
    os.chown(path, run_uid, run_gid)
    path.chmod(0o700)


def _secret_relative(value: Any, label: str) -> Path:
    if not isinstance(value, str) or not value:
        raise SpecializedBackendError(f"{label} must be a non-empty relative path")
    path = Path(value)
    if path.is_absolute() or "." in path.parts or ".." in path.parts:
        raise SpecializedBackendError(f"{label} is unsafe")
    return path


def _secret_redaction_values(values: Mapping[str, str]) -> list[str]:
    redactions: set[str] = set(values.values())
    sensitive_key = re.compile(
        r"(?:token|secret|password|credential|api[_-]?key|account[_-]?id|last[_-]?refresh)",
        re.IGNORECASE,
    )

    def collect(value: Any, key: str = "") -> None:
        if isinstance(value, Mapping):
            for nested_key, item in value.items():
                collect(item, str(nested_key))
        elif isinstance(value, list):
            for item in value:
                collect(item, key)
        elif (
            isinstance(value, str)
            and len(value) >= 6
            and sensitive_key.search(key) is not None
        ):
            redactions.add(value)

    for value in values.values():
        try:
            collect(json.loads(value))
        except (json.JSONDecodeError, TypeError):
            pass
    return sorted(redactions, key=len, reverse=True)


def _scrub_exact_secret_copies(
    writable_roots: Mapping[str, Path],
    secret_payloads: list[str],
) -> list[str]:
    payloads = {value.encode() for value in secret_payloads if value}
    removed: list[str] = []
    for root_id, root in sorted(writable_roots.items()):
        for path in sorted(root.rglob("*")):
            try:
                if not path.is_file() or path.is_symlink():
                    continue
                if path.read_bytes() not in payloads:
                    continue
                relative = path.relative_to(root).as_posix()
                path.unlink()
                removed.append(f"{root_id}/{relative}")
            except OSError as exc:
                raise SpecializedBackendError(
                    "failed to scrub an exact secret copy before capture"
                ) from exc
    return removed


def _find_persisted_secret_paths(
    writable_roots: Mapping[str, Path],
    redaction_values: list[str],
) -> list[str]:
    needles = [value.encode() for value in redaction_values if value]
    persisted: list[str] = []
    for root_id, root in sorted(writable_roots.items()):
        for path in sorted(root.rglob("*")):
            try:
                if not path.is_file() or path.is_symlink():
                    continue
                payload = path.read_bytes()
            except OSError as exc:
                raise SpecializedBackendError(
                    "failed to scan writable roots for secret material"
                ) from exc
            if any(needle in payload for needle in needles):
                persisted.append(f"{root_id}/{path.relative_to(root).as_posix()}")
    return persisted


def _prepare_secret_material(
    manifest: Mapping[str, Any],
    secret_values: Mapping[str, str],
) -> tuple[dict[str, str], list[dict[str, Any]], dict[str, Path], list[str], list[str]]:
    allowed_fields = {
        "credential_refs",
        "environment",
        "files",
        "path_environment",
    }
    if set(manifest) - allowed_fields:
        raise SpecializedBackendError("secret manifest fields are invalid")
    refs = manifest.get("credential_refs", [])
    environment = manifest.get("environment", {})
    files = manifest.get("files", [])
    path_environment = manifest.get("path_environment", {})
    if (
        not isinstance(refs, list)
        or any(not isinstance(item, str) or not item for item in refs)
        or len(refs) != len(set(refs))
        or not isinstance(environment, Mapping)
        or not isinstance(files, list)
        or not isinstance(path_environment, Mapping)
    ):
        raise SpecializedBackendError("secret manifest is invalid")
    declared = set(refs)
    resolved_environment: dict[str, str] = {}
    resolved_files: list[dict[str, Any]] = []
    resolved_path_environment: dict[str, Path] = {}
    used: set[str] = set()
    resolved_values: dict[str, str] = {}

    def resolve(reference: Any) -> str:
        if (
            not isinstance(reference, str)
            or reference not in declared
            or reference not in secret_values
        ):
            raise SpecializedBackendError("secret reference is invalid")
        value = secret_values[reference]
        if not isinstance(value, str) or not value:
            raise SpecializedBackendError("resolved secret must be a non-empty string")
        used.add(reference)
        resolved_values[reference] = value
        return value

    variable_pattern = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
    for variable, reference in environment.items():
        if (
            not isinstance(variable, str)
            or variable_pattern.fullmatch(variable) is None
        ):
            raise SpecializedBackendError("secret environment variable is invalid")
        resolved_environment[variable] = resolve(reference)

    targets: set[Path] = set()
    for item in files:
        if not isinstance(item, Mapping) or set(item) != {"reference", "target"}:
            raise SpecializedBackendError("secret file entry is invalid")
        target = _secret_relative(item["target"], "secret file target")
        if target in targets:
            raise SpecializedBackendError("secret file target is duplicated")
        targets.add(target)
        resolved_files.append(
            {
                "reference": item["reference"],
                "target": target,
                "value": resolve(item["reference"]),
            }
        )

    for variable, raw_target in path_environment.items():
        if (
            not isinstance(variable, str)
            or variable_pattern.fullmatch(variable) is None
        ):
            raise SpecializedBackendError("secret path environment variable is invalid")
        resolved_path_environment[variable] = _secret_relative(
            raw_target, "secret path environment target"
        )

    return (
        resolved_environment,
        resolved_files,
        resolved_path_environment,
        sorted(used),
        _secret_redaction_values(resolved_values),
    )


def _identity_mode_allows(path: Path, uid: int, gid: int, mask: int) -> bool:
    metadata = path.stat()
    if metadata.st_uid == uid:
        shift = 6
    elif metadata.st_gid == gid:
        shift = 3
    else:
        shift = 0
    return ((metadata.st_mode >> shift) & mask) == mask


def _formal_approved_read_sources(manifest: Mapping[str, Any]) -> list[Path]:
    if manifest.get("execution_scope") != "wp6_formal_native":
        return []
    return [
        Path(entry["source_path"]).resolve(strict=True)
        for entry in manifest["approved_reads"]
    ]


def _acl_paths(sources: list[Path]) -> tuple[list[Path], list[Path]]:
    recursive = sorted(set(sources), key=str)
    ancestors: set[Path] = set()
    for source in recursive:
        ancestors.update(source.parents)
    ancestors.difference_update(recursive)
    return recursive, sorted(ancestors, key=lambda item: (len(item.parts), str(item)))


def _revoke_formal_read_acl(
    recursive: list[Path], ancestors: list[Path], run_uid: int
) -> None:
    setfacl = shutil.which("setfacl")
    if not setfacl:
        return
    for path in reversed(recursive):
        subprocess.run(
            [setfacl, "-Rx", f"u:{run_uid}", str(path)],
            check=False,
            capture_output=True,
        )
    for path in reversed(ancestors):
        subprocess.run(
            [setfacl, "-x", f"u:{run_uid}", str(path)],
            check=False,
            capture_output=True,
        )


def _grant_formal_read_acl(sources: list[Path], run_uid: int) -> dict[str, Any]:
    if not sources:
        return {"granted": False, "sources": [], "run_uid": run_uid}
    setfacl = shutil.which("setfacl")
    getfacl = shutil.which("getfacl")
    if os.geteuid() != 0 or not setfacl or not getfacl:
        raise SpecializedBackendError("formal approved-read ACL tooling is unavailable")
    recursive, ancestors = _acl_paths(sources)
    selector = f"user:{run_uid}:"
    preexisting: set[Path] = set()
    for path in [*recursive, *ancestors]:
        observed = subprocess.run(
            [getfacl, "-cp", str(path)], check=True, capture_output=True, text=True
        ).stdout
        if any(line.startswith(selector) for line in observed.splitlines()):
            preexisting.add(path)
    granted_ancestors: list[Path] = []
    granted_recursive: list[Path] = []
    try:
        for path in ancestors:
            if path in preexisting:
                continue
            subprocess.run(
                [setfacl, "-m", f"u:{run_uid}:--x", str(path)],
                check=True,
                capture_output=True,
            )
            granted_ancestors.append(path)
        for path in recursive:
            if path in preexisting:
                continue
            subprocess.run(
                [setfacl, "-Rm", f"u:{run_uid}:rX", str(path)],
                check=True,
                capture_output=True,
            )
            granted_recursive.append(path)
    except (OSError, subprocess.CalledProcessError) as exc:
        _revoke_formal_read_acl(granted_recursive, granted_ancestors, run_uid)
        raise SpecializedBackendError(
            "failed to grant formal approved-read ACL"
        ) from exc
    return {
        "granted": True,
        "run_uid": run_uid,
        "sources": [str(path) for path in recursive],
        "ancestor_count": len(ancestors),
        "preexisting_entries": len(preexisting),
    }


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _identity_reads_file(path: Path, uid: int, gid: int) -> bool:
    command = ["head", "-c", "1", str(path)]
    if os.geteuid() != uid:
        command = [
            shutil.which("setpriv") or "setpriv",
            "--reuid",
            str(uid),
            "--regid",
            str(gid),
            "--clear-groups",
            "--",
            *command,
        ]
    return subprocess.run(command, check=False, capture_output=True).returncode == 0


def _input_delivery_receipt(
    input_root: Path,
    run_uid: int,
    run_gid: int,
) -> dict[str, Any]:
    manifest_path = input_root / "task_manifest.json"
    if not manifest_path.is_file():
        return {
            "protocol_id": "native-input-delivery/v1",
            "configured": False,
            "runtime_input_root": str(input_root),
            "passed": True,
            "documents_verified": 0,
            "delivered_to_native_entry": False,
        }
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SpecializedBackendError("native task manifest is unreadable") from exc
    documents = manifest.get("documents")
    if (
        manifest.get("protocol_id") != "native-task-manifest/v1"
        or not isinstance(documents, list)
        or not documents
    ):
        raise SpecializedBackendError("native task manifest is invalid")
    verified: list[dict[str, Any]] = []
    blockers: list[str] = []
    manifest_readable = _identity_access_probe(manifest_path, run_uid, run_gid, "-r")
    if not manifest_readable:
        blockers.append("task_manifest_unreadable_by_run_identity")
    resolved_root = input_root.resolve(strict=True)
    for item in documents:
        if not isinstance(item, Mapping):
            blockers.append("invalid_document_entry")
            continue
        relative = Path(str(item.get("path", "")))
        if relative.is_absolute() or not relative.parts or ".." in relative.parts:
            blockers.append("unsafe_document_path")
            continue
        path = input_root / relative
        try:
            resolved = path.resolve(strict=True)
        except OSError:
            blockers.append(f"missing_document:{relative.as_posix()}")
            continue
        if resolved_root not in resolved.parents or not resolved.is_file():
            blockers.append(f"escaped_document:{relative.as_posix()}")
            continue
        digest = _file_sha256(resolved)
        size = resolved.stat().st_size
        readable = _identity_access_probe(resolved, run_uid, run_gid, "-r")
        matches = digest == item.get("sha256") and size == item.get("bytes")
        if not readable or not matches:
            blockers.append(f"document_drift:{relative.as_posix()}")
        verified.append(
            {
                "path": relative.as_posix(),
                "bytes": size,
                "sha256": digest,
                "readable_by_run_identity": readable,
                "manifest_match": matches,
            }
        )
    return {
        "protocol_id": "native-input-delivery/v1",
        "configured": True,
        "runtime_input_root": str(input_root),
        "task_manifest_sha256": _file_sha256(manifest_path),
        "task_manifest_readable_by_run_identity": manifest_readable,
        "entry_delivery_required": manifest.get("system_id")
        in {"autoresearchclaw", "deepscientist"},
        "documents_verified": len(verified),
        "documents": verified,
        "passed": not blockers,
        "blockers": sorted(set(blockers)),
        "delivered_to_native_entry": False,
    }


def _complete_input_delivery(
    receipt: dict[str, Any], lifecycle_result: Mapping[str, Any]
) -> dict[str, Any]:
    entry_receipts: list[dict[str, Any]] = []
    for step in lifecycle_result.get("steps", []):
        if not isinstance(step, Mapping):
            continue
        for argument in step.get("argument_files", []):
            if isinstance(argument, Mapping):
                entry_receipts.append(
                    {
                        "step_id": step.get("step_id"),
                        "action": "argument_file",
                        **dict(argument),
                    }
                )
        if step.get("action") == "http_json" and step.get("request_body_sha256"):
            entry_receipts.append(
                {
                    "step_id": step.get("step_id"),
                    "action": "http_json",
                    "request_body_bytes": step.get("request_body_bytes"),
                    "request_body_sha256": step.get("request_body_sha256"),
                    "runtime_paths_rendered": step.get("runtime_paths_rendered", False),
                }
            )
    receipt = dict(receipt)
    receipt["entry_deliveries"] = entry_receipts
    receipt["delivered_to_native_entry"] = bool(entry_receipts)
    if receipt.get("entry_delivery_required") and not entry_receipts:
        receipt.setdefault("blockers", []).append("native_entry_delivery_unobserved")
        receipt["passed"] = False
    return receipt


def _execution_retention_manifest(
    execution_root: Path,
    writable_roots: Mapping[str, Path],
    capture: Mapping[str, Any],
) -> dict[str, Any]:
    classifications = {
        "input": ("already_frozen_in_build", "delete_execution_copy"),
        "control": ("already_frozen_in_build", "delete_execution_copy"),
        "output": ("captured_in_native_bundle", "delete_after_verified_capture"),
        "home": ("ephemeral_runtime_state", "delete_after_verified_capture"),
        "cache": ("ephemeral_cache", "delete_after_verified_capture"),
        "tmp": ("ephemeral_process_files", "delete_after_verified_capture"),
        "secrets": ("injected_credentials", "must_destroy"),
    }
    raw_lifecycle = re.compile(r"^\..+\.(?:stdout|stderr)\.raw$")
    inventory: list[dict[str, Any]] = []
    unexpected: list[str] = []
    for child in sorted(execution_root.iterdir(), key=lambda item: item.name):
        if child.name in classifications:
            classification, disposition = classifications[child.name]
        elif raw_lifecycle.fullmatch(child.name) is not None and child.is_file():
            classification = "lifecycle_raw_stream"
            disposition = "captured_in_operator_logs_then_delete"
        else:
            classification = "unclassified"
            disposition = "retain_for_recovery"
            unexpected.append(child.name)
        inventory.append(
            {
                "path": child.name,
                "type": (
                    "symlink"
                    if child.is_symlink()
                    else "directory"
                    if child.is_dir()
                    else "regular_file"
                    if child.is_file()
                    else "special"
                ),
                "classification": classification,
                "disposition": disposition,
            }
        )
    capture_complete = (
        capture.get("collection_complete") is True
        and capture.get("truncated") is False
        and isinstance(capture.get("bundle_tree_sha256"), str)
        and bool(capture.get("bundle_tree_sha256"))
    )
    return {
        "protocol_id": "execution-retention-manifest/v1",
        "frozen_writable_roots": sorted(writable_roots),
        "build_frozen_duplicates": ["control", "input"],
        "must_destroy": ["secrets"],
        "classified_ephemeral": ["cache", "home", "tmp", "lifecycle_raw_streams"],
        "operator_evidence_frozen": [
            "backend_receipt",
            "input_delivery_receipt",
            "lifecycle_receipt",
            "native_trace",
            "provider_usage",
            "stdout_stderr_logs",
        ],
        "execution_root_inventory": inventory,
        "unclassified_top_level_paths": unexpected,
        "capture_complete": capture_complete,
        "bundle_tree_sha256": capture.get("bundle_tree_sha256"),
        "cleanup_authorized": capture_complete and not unexpected,
    }


def _materialize_approved_read_locators(
    input_root: Path, manifest: Mapping[str, Any], run_uid: int, run_gid: int
) -> list[dict[str, Any]]:
    if manifest.get("execution_scope") != "wp6_formal_native":
        return []
    mount_root = input_root / "mounts"
    mount_root.mkdir()
    locators: list[dict[str, Any]] = []
    for entry in manifest["approved_reads"]:
        source = Path(entry["source_path"]).resolve(strict=True)
        target = mount_root / entry["mount_id"]
        target.symlink_to(source, target_is_directory=source.is_dir())
        readable = _identity_access_probe(target, run_uid, run_gid, "-r")
        traversable = (
            _identity_access_probe(target, run_uid, run_gid, "-x")
            if source.is_dir()
            else True
        )
        writable = _identity_access_probe(target, run_uid, run_gid, "-w")
        probe_relative = entry.get("probe_relative_path")
        representative = None
        representative_read = True
        representative_executable = None
        if probe_relative is not None:
            relative = Path(str(probe_relative))
            if relative.is_absolute() or not relative.parts or ".." in relative.parts:
                raise SpecializedBackendError(
                    "approved-read representative path is unsafe"
                )
            representative = target / relative
            representative_read = _identity_reads_file(representative, run_uid, run_gid)
            if entry.get("probe_kind") == "executable_file":
                representative_executable = _identity_access_probe(
                    representative, run_uid, run_gid, "-x"
                )
        if (
            not readable
            or not traversable
            or writable
            or not representative_read
            or representative_executable is False
        ):
            raise SpecializedBackendError(
                f"approved-read locator permission contract failed: {entry['mount_id']}"
            )
        locators.append(
            {
                "mount_id": entry["mount_id"],
                "locator_kind": "soft-boundary-symlink",
                "target": str(target),
                "source_path": str(source),
                "readable": readable,
                "traversable": traversable,
                "writable": writable,
                "representative_path": (
                    str(representative) if representative is not None else None
                ),
                "representative_read_passed": representative_read,
                "representative_executable": representative_executable,
                "read_probe_passed": True,
                "hard_isolation": False,
            }
        )
    mount_root.chmod(0o555)
    return locators


def _identity_access_probe(path: Path, uid: int, gid: int, flag: str) -> bool:
    command = ["test", flag, str(path)]
    if os.geteuid() != uid:
        setpriv = shutil.which("setpriv")
        if os.geteuid() != 0 or not setpriv:
            return False
        command = [
            setpriv,
            "--reuid",
            str(uid),
            "--regid",
            str(gid),
            "--clear-groups",
            "--",
            *command,
        ]
    return subprocess.run(command, check=False, capture_output=True).returncode == 0


def _system_path_permission_blockers(
    path_id: str, path: Path, uid: int, gid: int
) -> list[str]:
    blockers: list[str] = []
    try:
        if not _identity_access_probe(
            path, uid, gid, "-r"
        ) or not _identity_access_probe(path, uid, gid, "-x"):
            blockers.append(f"system_path_not_readable:{path_id}")
        if _identity_access_probe(path, uid, gid, "-w"):
            blockers.append(f"system_path_writable_by_run_identity:{path_id}")
    except OSError:
        blockers.append(f"system_path_permission_unverifiable:{path_id}")
    return blockers


class LocalOSUserExecutionBackend:
    """Run sequential foreground steps as a non-root identity with soft boundaries."""

    def __init__(
        self,
        *,
        run_uid: int,
        run_gid: int,
        exclusive_recovery_identity: bool = False,
        secret_values: Mapping[str, str] | None = None,
        base_environment: Mapping[str, str] | None = None,
        system_paths: Mapping[str, Path] | None = None,
        capture_symlink_roots: Mapping[str, Path] | None = None,
        execution_parent: Path | None = None,
        setpriv_path: str | None = None,
        usage_collector: ProviderUsageCollector | None = None,
        runtime_probe: RuntimeEntrypointProbe | None = None,
    ) -> None:
        if (
            not isinstance(run_uid, int)
            or isinstance(run_uid, bool)
            or run_uid < 1
            or not isinstance(run_gid, int)
            or isinstance(run_gid, bool)
            or run_gid < 1
        ):
            raise SpecializedBackendError(
                "run uid/gid must be positive non-root integers"
            )
        if exclusive_recovery_identity and not 61000 <= run_uid < 65000:
            raise SpecializedBackendError(
                "exclusive identity must come from recovery leases"
            )
        self.exclusive_recovery_identity = exclusive_recovery_identity
        self.run_uid = run_uid
        self.run_gid = run_gid
        self.secret_values = dict(secret_values or {})
        self.base_environment = dict(
            base_environment
            or {
                "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
                "LANG": "C.UTF-8",
            }
        )
        resolved_system_paths: dict[str, Path] = {}
        for path_id, path in (system_paths or {}).items():
            if (
                not isinstance(path_id, str)
                or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", path_id) is None
            ):
                raise SpecializedBackendError("system path id is unsafe")
            try:
                resolved = Path(path).resolve(strict=True)
            except OSError as exc:
                raise SpecializedBackendError(
                    f"system path is unresolved: {path_id}"
                ) from exc
            if not resolved.is_dir():
                raise SpecializedBackendError(
                    f"system path must be a directory: {path_id}"
                )
            resolved_system_paths[path_id] = resolved
        self.system_paths = resolved_system_paths
        resolved_capture_roots: dict[str, Path] = {}
        for path_id, path in (capture_symlink_roots or {}).items():
            if (
                not isinstance(path_id, str)
                or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", path_id) is None
                or path_id in self.system_paths
            ):
                raise SpecializedBackendError("capture symlink root id is unsafe")
            try:
                resolved = Path(path).resolve(strict=True)
            except OSError as exc:
                raise SpecializedBackendError(
                    f"capture symlink root is unresolved: {path_id}"
                ) from exc
            if not resolved.is_dir():
                raise SpecializedBackendError(
                    f"capture symlink root must be a directory: {path_id}"
                )
            resolved_capture_roots[path_id] = resolved
        self.capture_symlink_roots = resolved_capture_roots
        if execution_parent is None:
            self.execution_parent = None
        else:
            try:
                resolved_parent = Path(execution_parent).resolve(strict=True)
            except OSError as exc:
                raise SpecializedBackendError("execution parent is unresolved") from exc
            if not resolved_parent.is_dir():
                raise SpecializedBackendError("execution parent must be a directory")
            self.execution_parent = resolved_parent
        self.setpriv_path = setpriv_path or shutil.which("setpriv")
        self.usage_collector = usage_collector
        if runtime_probe is not None and (
            not runtime_probe.argv
            or any(not isinstance(item, str) or not item for item in runtime_probe.argv)
            or (
                runtime_probe.cwd is not None
                and (not isinstance(runtime_probe.cwd, str) or not runtime_probe.cwd)
            )
        ):
            raise SpecializedBackendError("runtime entrypoint probe is invalid")
        self.runtime_probe = runtime_probe

    def _runtime_environment(self) -> dict[str, str]:
        rendered = _replace_runtime_paths(
            self.base_environment, Path("/"), self.system_paths
        )
        if not isinstance(rendered, dict) or any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in rendered.items()
        ):
            raise SpecializedBackendError("runtime environment is invalid")
        return rendered

    def _entrypoint_probe_receipt(self) -> dict[str, Any]:
        if self.runtime_probe is None:
            return {"configured": False, "passed": False}
        environment = {
            **self._runtime_environment(),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        command = self._command(self.runtime_probe.argv, Path("/"))
        cwd = (
            None
            if self.runtime_probe.cwd is None
            else _replace_runtime_paths(
                self.runtime_probe.cwd, Path("/"), self.system_paths
            )
        )
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                env=environment,
                check=False,
                capture_output=True,
                timeout=30,
            )
            return {
                "configured": True,
                "passed": completed.returncode == 0,
                "argv_sha256": sha256_json(list(self.runtime_probe.argv)),
                "cwd": cwd,
                "returncode": completed.returncode,
                "stdout_sha256": hashlib.sha256(completed.stdout).hexdigest(),
                "stderr_sha256": hashlib.sha256(completed.stderr).hexdigest(),
            }
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {
                "configured": True,
                "passed": False,
                "argv_sha256": sha256_json(list(self.runtime_probe.argv)),
                "cwd": cwd,
                "returncode": None,
                "error_class": type(exc).__name__,
            }

    def capability_receipt(self) -> dict[str, Any]:
        controller_uid = os.geteuid()
        blockers: list[str] = []
        if controller_uid not in (0, self.run_uid):
            blockers.append("controller_cannot_assume_run_uid")
        if controller_uid == 0 and not self.setpriv_path:
            blockers.append("setpriv_unavailable")
        for path_id, path in self.system_paths.items():
            blockers.extend(
                _system_path_permission_blockers(
                    path_id, path, self.run_uid, self.run_gid
                )
            )
        if self.execution_parent is not None:
            if not os.access(self.execution_parent, os.W_OK | os.X_OK):
                blockers.append("controller_cannot_create_execution_root")
            if not _identity_access_probe(
                self.execution_parent, self.run_uid, self.run_gid, "-x"
            ):
                blockers.append("execution_parent_not_traversable_by_run_identity")
            if _identity_access_probe(
                self.execution_parent, self.run_uid, self.run_gid, "-w"
            ):
                blockers.append("execution_parent_writable_by_run_identity")
        entrypoint_probe = self._entrypoint_probe_receipt()
        if entrypoint_probe["configured"] and not entrypoint_probe["passed"]:
            blockers.append("native_entrypoint_probe_failed")
        levels = {
            "complete_capture": "enforced",
            "egress_policy": "unavailable",
            "native_entrypoint_probe": (
                "enforced" if entrypoint_probe["passed"] else "unavailable"
            ),
            "process_group_kill": "enforced",
            "readonly_mounts": "unavailable",
            "secret_injection": "enforced",
            "usage_metering": (
                "observed_fail_closed"
                if self.usage_collector is not None
                else "unavailable"
            ),
            "writable_root_isolation": "best_effort",
        }
        available = not blockers
        readiness_blockers = [
            f"capability_not_enforced:{name}"
            for name in (
                "complete_capture",
                "process_group_kill",
                "secret_injection",
                "usage_metering",
            )
            if levels[name]
            not in (
                {"enforced", "observed_fail_closed"}
                if name == "usage_metering"
                else {"enforced"}
            )
        ]
        return {
            "protocol_id": "disposable-backend-capability/v1",
            "available": available,
            "production_ready": available and not readiness_blockers,
            "readiness_blockers": readiness_blockers,
            "boundary_class": "soft-boundary",
            "hard_isolation_claimed": False,
            "controller_uid": controller_uid,
            "effective_uid": self.run_uid,
            "effective_gid": self.run_gid,
            "system_path_ids": sorted(self.system_paths),
            "resolved_system_paths": {
                key: str(value) for key, value in sorted(self.system_paths.items())
            },
            "capture_symlink_root_ids": sorted(self.capture_symlink_roots),
            "resolved_capture_symlink_roots": {
                key: str(value)
                for key, value in sorted(self.capture_symlink_roots.items())
            },
            "capture_symlink_roots_exposed_as_system_paths": False,
            "runtime_environment": {
                "keys": sorted(self._runtime_environment()),
                "sha256": sha256_json(self._runtime_environment()),
            },
            "native_entrypoint_probe": entrypoint_probe,
            "system_paths_are_bind_mounted": False,
            "execution_parent_class": (
                "controller-configured"
                if self.execution_parent is not None
                else "system-temporary"
            ),
            "system_path_permission_probe_scope": "root-mode-and-parent-traversal",
            "capabilities": sorted(
                name for name, level in levels.items() if level != "unavailable"
            ),
            "capability_levels": levels,
            "blockers": blockers,
            "degradations": sorted(
                name for name, level in levels.items() if level != "enforced"
            ),
            "probe_side_effects": "none",
        }

    def _command(self, argv: tuple[str, ...], execution_root: Path) -> list[str]:
        rendered = [
            _replace_runtime_paths(argument, execution_root, self.system_paths)
            for argument in argv
        ]
        if os.geteuid() == self.run_uid:
            return rendered
        if os.geteuid() != 0 or not self.setpriv_path:
            raise SpecializedBackendError(
                "controller cannot assume requested run identity"
            )
        return [
            self.setpriv_path,
            "--reuid",
            str(self.run_uid),
            "--regid",
            str(self.run_gid),
            "--clear-groups",
            "--",
            *rendered,
        ]

    def launch(
        self,
        request: BackendLaunchRequest,
        projection_fingerprint: Mapping[str, Any],
        destination: Path,
    ) -> dict[str, Any]:
        _validate_request(request)
        _verify_projection(request, projection_fingerprint)
        capability = self.capability_receipt()
        if not capability["available"]:
            raise SpecializedBackendError("local OS-user backend is unavailable")
        lifecycle = request.lifecycle_plan
        if not lifecycle:
            raise SpecializedBackendError("lifecycle plan is required")
        (
            secret_environment,
            secret_files,
            secret_path_environment,
            used_secret_refs,
            redaction_values,
        ) = _prepare_secret_material(request.secret_manifest, self.secret_values)
        lifecycle_secret_values: dict[str, str] = {}
        lifecycle_json = json.dumps(lifecycle, ensure_ascii=False, sort_keys=True)
        for reference in request.secret_manifest.get("credential_refs", []):
            if f"secret://{reference}" in lifecycle_json:
                value = self.secret_values.get(reference)
                if not isinstance(value, str) or not value:
                    raise SpecializedBackendError(
                        "lifecycle secret reference is unresolved"
                    )
                lifecycle_secret_values[reference] = value
        used_secret_refs = sorted(set(used_secret_refs) | set(lifecycle_secret_values))
        redaction_values = sorted(
            set(redaction_values)
            | set(_secret_redaction_values(lifecycle_secret_values)),
            key=len,
            reverse=True,
        )
        result: dict[str, Any] = {}

        def materialize(staging: Path) -> None:
            staging.chmod(0o700)
            with tempfile.TemporaryDirectory(
                prefix="nrb-wp6-os-user-", dir=self.execution_parent
            ) as temporary:
                execution_root = Path(temporary)
                execution_root.chmod(0o711)
                input_root = execution_root / "input"
                shutil.copytree(request.projection_root, input_root)
                _make_readonly_tree(input_root)
                approved_read_locators = _materialize_approved_read_locators(
                    input_root, request.resource_manifest, self.run_uid, self.run_gid
                )
                control_root = execution_root / "control"
                control_root.mkdir()
                control_root.chmod(0o555)
                for document in request.condition_manifest.get("config_documents", []):
                    relative = Path(document["target"])
                    if relative.is_absolute() or ".." in relative.parts:
                        raise SpecializedBackendError(
                            "control document target is unsafe"
                        )
                    target = control_root / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    content = _replace_runtime_paths(
                        document["content"], execution_root, self.system_paths
                    )
                    if document["format"] == "json":
                        payload = (
                            json.dumps(
                                content,
                                ensure_ascii=False,
                                separators=(",", ":"),
                                sort_keys=True,
                            )
                            + "\n"
                        )
                    elif document["format"] == "yaml":
                        payload = yaml.safe_dump(
                            content, allow_unicode=True, sort_keys=True
                        )
                    elif document["format"] == "text":
                        if not isinstance(content, str):
                            raise SpecializedBackendError(
                                "text control document content must be a string"
                            )
                        payload = content if content.endswith("\n") else content + "\n"
                    else:
                        raise SpecializedBackendError(
                            "control document format is unsupported"
                        )
                    target.write_text(payload, encoding="utf-8")
                _make_readonly_tree(control_root)

                output_root = execution_root / "output"
                output_root.mkdir()
                output_root.chmod(0o711)
                writable_roots: dict[str, Path] = {}
                for root_id in request.writable_root_ids:
                    root_path = output_root / root_id
                    _owned_directory(root_path, self.run_uid, self.run_gid)
                    writable_roots[root_id] = root_path

                runtime_state_root_id = request.resource_manifest.get(
                    "runtime_state_root_id"
                )
                if runtime_state_root_id is None:
                    home_root = execution_root / "home"
                    cache_root = execution_root / "cache"
                    temp_root = execution_root / "tmp"
                    for path in (home_root, cache_root, temp_root):
                        _owned_directory(path, self.run_uid, self.run_gid)
                else:
                    if (
                        not isinstance(runtime_state_root_id, str)
                        or runtime_state_root_id not in writable_roots
                    ):
                        raise SpecializedBackendError(
                            "runtime_state_root_id must name a declared writable root"
                        )
                    runtime_state_root = writable_roots[runtime_state_root_id]
                    home_root = runtime_state_root / "home"
                    cache_root = runtime_state_root / "cache"
                    temp_root = runtime_state_root / "tmp"
                    for path in (home_root, cache_root, temp_root):
                        _owned_directory(path, self.run_uid, self.run_gid)
                secrets_root = execution_root / "secrets"
                _owned_directory(secrets_root, self.run_uid, self.run_gid)
                for item in secret_files:
                    target = secrets_root / item["target"]
                    current = secrets_root
                    for part in item["target"].parent.parts:
                        current = current / part
                        if not current.exists():
                            current.mkdir()
                            os.chown(current, self.run_uid, self.run_gid)
                            current.chmod(0o700)
                    target.write_text(item["value"], encoding="utf-8")
                    os.chown(target, self.run_uid, self.run_gid)
                    target.chmod(0o600)
                resolved_secret_path_environment: dict[str, str] = {}
                for variable, relative in secret_path_environment.items():
                    target = secrets_root / relative
                    if not target.is_dir():
                        raise SpecializedBackendError(
                            "secret path environment target is not a materialized directory"
                        )
                    resolved_secret_path_environment[variable] = str(target)

                environment = {
                    **self._runtime_environment(),
                    **_formal_cuda_environment(request.resource_manifest),
                    "HOME": str(home_root),
                    "XDG_CACHE_HOME": str(cache_root),
                    "TMPDIR": str(temp_root),
                    "NRB_ATTEMPT_ID": request.attempt_id,
                    "NRB_INPUT_ROOT": str(input_root),
                    "NRB_CONTROL_ROOT": str(control_root),
                    **{
                        f"NRB_WRITABLE_ROOT_{root_id.upper()}": str(path)
                        for root_id, path in writable_roots.items()
                    },
                    **secret_environment,
                    **resolved_secret_path_environment,
                }
                operator = staging / "operator"
                operator.mkdir()
                input_delivery = _input_delivery_receipt(
                    input_root, self.run_uid, self.run_gid
                )
                if input_delivery["passed"] is not True:
                    raise SpecializedBackendError(
                        f"native input delivery failed: {input_delivery['blockers']}"
                    )
                expected_model = request.condition_manifest.get("model", {}).get(
                    "model_id"
                )
                started = time.monotonic()
                deadline = started + request.wall_clock_seconds

                def monitor_provider_caps() -> str | None:
                    if self.usage_collector is None:
                        return None
                    observed = self.usage_collector.collect(
                        UsageCollectionContext(
                            execution_root=execution_root,
                            environment=environment,
                            writable_roots=writable_roots,
                            condition_manifest=request.condition_manifest,
                            elapsed_seconds=time.monotonic() - started,
                        )
                    )
                    models = observed.get("resolved_models", [])
                    if (
                        isinstance(expected_model, str)
                        and expected_model
                        and isinstance(models, list)
                        and models
                        and sorted(set(models)) != [expected_model]
                    ):
                        return "provider_model_mismatch"
                    calls = observed.get("model_calls")
                    if (
                        isinstance(calls, int)
                        and not isinstance(calls, bool)
                        and request.model_call_cap is not None
                        and calls >= request.model_call_cap
                    ):
                        return "provider_model_call_cap_reached"
                    tokens = observed.get("tokens", {})
                    total = tokens.get("total") if isinstance(tokens, Mapping) else None
                    if (
                        isinstance(total, int)
                        and not isinstance(total, bool)
                        and request.token_cap is not None
                        and total >= request.token_cap
                    ):
                        return "provider_token_cap_reached"
                    return None

                settlement_seconds = int(
                    getattr(
                        self.usage_collector,
                        "terminal_settlement_timeout_seconds",
                        0,
                    )
                )

                settlement_observations = 0
                required_settlement_observations = int(
                    getattr(
                        self.usage_collector,
                        "terminal_settlement_stable_observations",
                        1,
                    )
                )

                def terminal_usage_settled() -> bool:
                    nonlocal settlement_observations
                    if self.usage_collector is None:
                        return True
                    observed = self.usage_collector.collect(
                        UsageCollectionContext(
                            execution_root=execution_root,
                            environment=environment,
                            writable_roots=writable_roots,
                            condition_manifest=request.condition_manifest,
                            elapsed_seconds=time.monotonic() - started,
                        )
                    )
                    if observed.get("complete") is True:
                        settlement_observations += 1
                    else:
                        settlement_observations = 0
                    return settlement_observations >= required_settlement_observations

                try:
                    lifecycle_result = execute_lifecycle(
                        plan=lifecycle,
                        execution_root=execution_root,
                        operator=operator,
                        environment=environment,
                        secret_values=lifecycle_secret_values,
                        redaction_values=redaction_values,
                        deadline=deadline,
                        command_builder=self._command,
                        path_renderer=lambda value: _replace_runtime_paths(
                            value, execution_root, self.system_paths
                        ),
                        resource_monitor=monitor_provider_caps,
                        terminal_settlement_monitor=(
                            terminal_usage_settled if settlement_seconds else None
                        ),
                        terminal_settlement_timeout_seconds=settlement_seconds,
                    )
                except LifecycleError as exc:
                    raise SpecializedBackendError(str(exc)) from exc
                input_delivery = _complete_input_delivery(
                    input_delivery, lifecycle_result
                )
                (operator / "input_delivery.json").write_text(
                    json.dumps(
                        input_delivery, ensure_ascii=False, indent=2, sort_keys=True
                    )
                    + "\n",
                    encoding="utf-8",
                )
                if input_delivery["passed"] is not True:
                    raise SpecializedBackendError(
                        f"native entry delivery failed: {input_delivery['blockers']}"
                    )
                identity_cleanup = None
                if self.exclusive_recovery_identity:
                    from runtime.wp6_recovery import cleanup_identity

                    identity_cleanup = cleanup_identity(self.run_uid)
                elapsed = time.monotonic() - started
                termination = lifecycle_result["termination"]
                return_code = lifecycle_result["exit_code"]
                provider_usage: dict[str, Any] | None = None
                usage_error: str | None = None
                if self.usage_collector is not None:
                    if not isinstance(expected_model, str) or not expected_model:
                        termination = "provider_usage_incomplete"
                        return_code = None
                        usage_error = "frozen expected model is unavailable"
                    else:
                        try:
                            observed_usage = self.usage_collector.collect(
                                UsageCollectionContext(
                                    execution_root=execution_root,
                                    environment=environment,
                                    writable_roots=writable_roots,
                                    condition_manifest=request.condition_manifest,
                                    elapsed_seconds=elapsed,
                                )
                            )
                            provider_usage = normalize_provider_usage(
                                observed_usage,
                                expected_model=expected_model,
                                model_call_cap=request.model_call_cap,
                                token_cap=request.token_cap,
                                cost_cap_usd=request.cost_cap_usd,
                                wall_clock_cap_seconds=request.wall_clock_seconds,
                                elapsed_seconds=elapsed,
                            )
                            if provider_usage["cap_status"]["passed"] is not True:
                                model_status = provider_usage["model_attestation"][
                                    "status"
                                ]
                                termination = (
                                    "provider_model_mismatch"
                                    if model_status == "mismatch"
                                    else "provider_model_unverifiable"
                                    if model_status == "unverifiable"
                                    else "provider_usage_cap_exceeded"
                                )
                                return_code = 1
                        except ProviderUsageError as exc:
                            termination = "provider_usage_incomplete"
                            return_code = None
                            usage_error = str(exc)
                trace_observability: dict[str, Any] | None = None
                system_id = request.condition_manifest.get("system_id")
                if system_id == "autoresearchclaw":
                    proxy_redactions = [
                        value
                        for key, value in environment.items()
                        if key.upper().endswith("PROXY")
                        and isinstance(value, str)
                        and value
                    ]
                    try:
                        trace_manifest = capture_acpx_trace(
                            home=home_root,
                            operator=operator,
                            redaction_values=[*redaction_values, *proxy_redactions],
                        )
                    except (
                        Exception
                    ) as exc:  # trace capture cannot alter native terminal state
                        trace_manifest = {
                            "protocol_id": ACPX_TRACE_PROTOCOL,
                            "capture_complete": False,
                            "raw_sessions_retained": False,
                            "sessions": [],
                            "incomplete_reasons": [
                                f"capture_exception:{type(exc).__name__}"
                            ],
                        }
                        trace_manifest["sha256"] = sha256_json(trace_manifest)
                        (operator / "acpx_transcript_manifest.json").write_text(
                            json.dumps(trace_manifest, indent=2, sort_keys=True) + "\n",
                            encoding="utf-8",
                        )
                        trace_summary = {
                            "protocol_id": "wp6-acpx-trace-summary/v1",
                            "capture_complete": False,
                            "manifest_sha256": trace_manifest["sha256"],
                            "incomplete_reasons": trace_manifest["incomplete_reasons"],
                        }
                        trace_summary["sha256"] = sha256_json(trace_summary)
                        (operator / "acpx_trace_summary.json").write_text(
                            json.dumps(trace_summary, indent=2, sort_keys=True) + "\n",
                            encoding="utf-8",
                        )
                    trace_observability = {
                        "protocol_id": trace_manifest["protocol_id"],
                        "manifest": "operator/acpx_transcript_manifest.json",
                        "manifest_sha256": trace_manifest["sha256"],
                        "capture_complete": trace_manifest["capture_complete"],
                        "raw_sessions_retained": False,
                    }
                secret_payloads = [
                    self.secret_values[reference]
                    for reference in used_secret_refs
                    if reference in self.secret_values
                ]
                scrubbed_secret_copies = _scrub_exact_secret_copies(
                    writable_roots, secret_payloads
                )
                persisted_secret_paths = _find_persisted_secret_paths(
                    writable_roots, redaction_values
                )
                execution_retention: dict[str, Any] | None = None
                if persisted_secret_paths:
                    termination = "secret_material_persisted"
                    return_code = 1
                    capture = {
                        "protocol_id": "native-artifact-manifest/v1",
                        "collection_complete": False,
                        "truncated": False,
                        "blocker": "secret_material_persisted",
                        "blocked_paths": persisted_secret_paths,
                    }
                else:
                    try:
                        capture = capture_native_artifacts(
                            writable_roots,
                            request.capture_limits,
                            staging / "native_bundle",
                            approved_symlink_roots={
                                **self.system_paths,
                                **self.capture_symlink_roots,
                            },
                        )
                        if system_id == "deepscientist":
                            try:
                                trace_manifest = write_deepscientist_trace_manifest(
                                    native_bundle=staging / "native_bundle",
                                    operator=operator,
                                )
                            except Exception as exc:  # index failure is non-invasive
                                trace_manifest = {
                                    "protocol_id": DS_TRACE_PROTOCOL,
                                    "capture_complete": False,
                                    "native_artifacts_modified": False,
                                    "turn_count": 0,
                                    "incomplete_reasons": [
                                        f"capture_exception:{type(exc).__name__}"
                                    ],
                                    "turns": [],
                                }
                                trace_manifest["sha256"] = sha256_json(trace_manifest)
                                (operator / "ds_trace_manifest.json").write_text(
                                    json.dumps(trace_manifest, indent=2, sort_keys=True)
                                    + "\n",
                                    encoding="utf-8",
                                )
                            trace_observability = {
                                "protocol_id": trace_manifest["protocol_id"],
                                "manifest": "operator/ds_trace_manifest.json",
                                "manifest_sha256": trace_manifest["sha256"],
                                "capture_complete": trace_manifest["capture_complete"],
                                "native_artifacts_modified": False,
                            }
                        execution_retention = _execution_retention_manifest(
                            execution_root, writable_roots, capture
                        )
                        (operator / "execution_retention_manifest.json").write_text(
                            json.dumps(
                                execution_retention,
                                ensure_ascii=False,
                                indent=2,
                                sort_keys=True,
                            )
                            + "\n",
                            encoding="utf-8",
                        )
                        if execution_retention["cleanup_authorized"] is not True:
                            raise NativeArtifactError(
                                "execution root contains unclassified paths or incomplete capture"
                            )
                    except NativeArtifactError as capture_error:
                        if self.exclusive_recovery_identity:
                            # Relocate on the same filesystem before TemporaryDirectory
                            # unwinds. Only declared outputs survive; injected secrets
                            # remain in the temporary root and are removed normally.
                            retained = Path(
                                tempfile.mkdtemp(
                                    prefix="nrb-wp6-capture-failure-",
                                    dir=execution_root.parent,
                                )
                            )
                            retained.chmod(0o700)
                            os.replace(output_root, retained / "output")
                            failure = {
                                "protocol_id": "wp6-native-capture-failure/v1",
                                "attempt_id": request.attempt_id,
                                "retained_root": str(retained),
                                "run_uid": self.run_uid,
                                "capture_complete": False,
                                "capture_error": str(capture_error),
                                "capture_limits": dict(request.capture_limits),
                                "original_output_contents_modified": False,
                                "outputs_relocated": True,
                                "native_lifecycle": lifecycle_result,
                                "identity_cleanup": identity_cleanup,
                                "provider_usage": provider_usage,
                                "usage_error": usage_error,
                                "secret_scan_passed": True,
                                "injected_secret_files_retained": False,
                            }
                            payload = (
                                json.dumps(failure, sort_keys=True, indent=2) + "\n"
                            )
                            (retained / "receipt.json").write_text(payload)
                            with destination.with_name(
                                destination.name + ".capture-failure.json"
                            ).open("x") as pointer:
                                pointer.write(payload)
                            shutil.copytree(operator, retained / "operator")
                        raise
                receipt = {
                    "protocol_id": BACKEND_PROTOCOL,
                    "backend_id": "local-os-user",
                    "production_ready": (
                        capability["production_ready"]
                        and provider_usage is not None
                        and provider_usage["cap_status"]["passed"] is True
                        and return_code == 0
                    ),
                    "boundary_class": "soft-boundary",
                    "hard_isolation_claimed": False,
                    "attempt_id": request.attempt_id,
                    "projection_sha256": request.projection_sha256,
                    "capability": capability,
                    "request": {
                        "argv_sha256": sha256_json(list(request.argv)),
                        "writable_root_ids": list(request.writable_root_ids),
                        "capture_limits": dict(request.capture_limits),
                        "wall_clock_seconds": request.wall_clock_seconds,
                        "model_call_cap": request.model_call_cap,
                        "token_cap": request.token_cap,
                        "cost_cap_usd": request.cost_cap_usd,
                        "condition_manifest_sha256": sha256_json(
                            request.condition_manifest
                        ),
                        "resource_manifest_sha256": sha256_json(
                            request.resource_manifest
                        ),
                        "secret_manifest_sha256": sha256_json(request.secret_manifest),
                        "lifecycle_plan_sha256": sha256_json(request.lifecycle_plan),
                    },
                    "termination": {
                        "reason": termination,
                        "exit_code": return_code,
                    },
                    "resource": {
                        "wall_clock_seconds": round(elapsed, 6),
                        "model_calls": (
                            provider_usage["model_calls"] if provider_usage else None
                        ),
                        "tokens": (
                            provider_usage["tokens"]["total"]
                            if provider_usage
                            else None
                        ),
                        "cost_usd": (
                            provider_usage["cost_usd"] if provider_usage else None
                        ),
                        "accounting": (
                            "provider-usage/v1"
                            if provider_usage
                            else "provider usage unavailable; fail closed"
                        ),
                        "provider_usage": provider_usage,
                        "provider_usage_error": usage_error,
                    },
                    "filesystem": {
                        "declared_writable_roots": list(request.writable_root_ids),
                        "projection_readonly_by_posix_mode": True,
                        "outside_write_attempts": None,
                        "audit_scope": "registered writable roots only",
                        "runtime_state_root_id": runtime_state_root_id,
                        "approved_read_locators": approved_read_locators,
                        "approved_read_acl": formal_acl,
                        "input_delivery": input_delivery,
                        "execution_retention": execution_retention,
                    },
                    "process": {
                        "vendor_command_executed": True,
                        "controller_uid": os.geteuid(),
                        "run_uid": self.run_uid,
                        "run_gid": self.run_gid,
                        "cleanup": lifecycle_result["background_cleanup"],
                        "exclusive_identity_cleanup": identity_cleanup,
                        "steps": lifecycle_result["steps"],
                        "terminal_state": lifecycle_result["terminal_state"],
                    },
                    "network": {
                        "attempts": None,
                        "egress_policy": "unrestricted-not-observed",
                    },
                    "secret_injection": {
                        "declared_refs": sorted(
                            request.secret_manifest.get("credential_refs", [])
                        ),
                        "used_refs": used_secret_refs,
                        "file_targets": sorted(
                            item["target"].as_posix() for item in secret_files
                        ),
                        "path_environment_variables": sorted(secret_path_environment),
                        "ephemeral_copies_removed": scrubbed_secret_copies,
                        "values_persisted": bool(persisted_secret_paths),
                        "secret_scan_passed": not persisted_secret_paths,
                    },
                    "artifact_capture": capture,
                    "observability": trace_observability,
                }
                (operator / "backend.json").write_text(
                    json.dumps(
                        receipt,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                    + "\n",
                    encoding="utf-8",
                )
                result.update(receipt)

        formal_sources = _formal_approved_read_sources(request.resource_manifest)
        formal_recursive, formal_ancestors = _acl_paths(formal_sources)
        formal_acl = _grant_formal_read_acl(formal_sources, self.run_uid)
        try:
            atomic_publish_directory(destination, materialize)
        except BuildSupportError as exc:
            raise SpecializedBackendError(str(exc)) from exc
        finally:
            _revoke_formal_read_acl(formal_recursive, formal_ancestors, self.run_uid)
            if self.exclusive_recovery_identity:
                from runtime.wp6_recovery import cleanup_identity

                cleanup_identity(self.run_uid)
        return result


def probe_local_disposable_backend(
    *,
    effective_uid: int | None = None,
    executable_lookup: Callable[[str], str | None] = shutil.which,
    docker_socket: Path = Path("/var/run/docker.sock"),
) -> dict[str, Any]:
    """Report local substrate facts without installing or launching a runtime."""

    uid = os.geteuid() if effective_uid is None else effective_uid
    runtimes = {
        name: executable_lookup(name)
        for name in ("docker", "podman", "apptainer", "singularity")
    }
    discovered = {name: path for name, path in runtimes.items() if path}
    blockers: list[str] = []
    if not discovered and not docker_socket.exists():
        blockers.append("no_supported_runtime")
    if uid == 0:
        blockers.append("root_controller_forbidden")
    return {
        "protocol_id": "disposable-backend-capability/v1",
        "available": not blockers,
        "production_ready": False,
        "effective_uid": uid,
        "runtime_executables": discovered,
        "docker_socket": docker_socket.exists(),
        "blockers": sorted(blockers),
        "capabilities": [],
        "probe_side_effects": "none",
    }
