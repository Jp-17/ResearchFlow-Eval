"""Fail-closed profiles and adapters for WP6 native autoresearch systems."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import stat
import subprocess
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

import yaml

from evaluator.hashing import sha256_json
from runtime.build_support import (
    BuildSupportError,
    atomic_publish_directory,
    build_condition_fingerprint,
)
from runtime.specialized_backend import BackendLaunchRequest, DisposableExecutionBackend


PROFILE_PROTOCOL = "specialized-execution-profile/v1"
LIFECYCLE_PROTOCOL = "specialized-lifecycle-plan/v1"
PREFLIGHT_PROTOCOL = "specialized-adapter-preflight/v1"
SUPPORTED_NATIVE_PROJECTION_PROTOCOLS = {
    "native-projection/v1",
    "native-projection/v2",
    "native-projection/v3",
}
PROFILE_KEYS = {
    "schema_version",
    "protocol_id",
    "profile_id",
    "profile_version",
    "system_id",
    "projection_profile_id",
    "source",
    "model",
    "required_backend_capabilities",
    "writable_roots",
    "config_documents",
    "lifecycle",
    "known_readiness_blockers",
}
SOURCE_KEYS = {"upstream_url", "commit", "tree", "version", "source_sha256"}
MODEL_KEYS = {"runner", "model_id", "reasoning_effort", "fallback_allowed"}
CONFIG_KEYS = {"target", "format", "content"}
LIFECYCLE_KEYS = {"protocol_id", "kind", "steps", "completion"}
ACTIONS = {"exec", "http_wait", "http_json", "http_poll"}
SOFT_BOUNDARY_DEGRADABLE_CAPABILITIES = {
    "egress_policy",
    "readonly_mounts",
    "writable_root_isolation",
}


class SpecializedAdapterError(RuntimeError):
    """Raised when a specialized profile or preparation is unsafe."""


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_relative(value: Any, label: str) -> PurePosixPath:
    if not isinstance(value, str) or not value:
        raise SpecializedAdapterError(f"{label} must be a non-empty relative path")
    path = PurePosixPath(value)
    if path.is_absolute() or "." in path.parts or ".." in path.parts:
        raise SpecializedAdapterError(f"unsafe {label}: {value!r}")
    return path


def _unique_strings(value: Any, label: str) -> list[str]:
    if (
        not isinstance(value, list)
        or not value
        or any(not isinstance(item, str) or not item for item in value)
        or len(value) != len(set(value))
    ):
        raise SpecializedAdapterError(f"{label} must be a non-empty unique string list")
    return list(value)


def _no_plaintext_secrets(value: Any, path: str = "profile") -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            item_path = f"{path}.{key}"
            if any(
                token in str(key).lower()
                for token in ("api_key", "auth_token", "password", "secret")
            ) and item not in (None, ""):
                if not isinstance(item, str) or not item.startswith("secret://"):
                    raise SpecializedAdapterError(
                        f"plaintext secret-like value is forbidden: {item_path}"
                    )
            _no_plaintext_secrets(item, item_path)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _no_plaintext_secrets(item, f"{path}.{index}")


def _validate_lifecycle(value: Any) -> None:
    if not isinstance(value, dict) or set(value) != LIFECYCLE_KEYS:
        raise SpecializedAdapterError("lifecycle fields are invalid")
    if value["protocol_id"] != LIFECYCLE_PROTOCOL:
        raise SpecializedAdapterError("lifecycle protocol is invalid")
    if not isinstance(value["kind"], str) or not value["kind"]:
        raise SpecializedAdapterError("lifecycle kind is invalid")
    if not isinstance(value["steps"], list) or not value["steps"]:
        raise SpecializedAdapterError("lifecycle steps must be non-empty")
    seen: set[str] = set()
    for index, step in enumerate(value["steps"]):
        if not isinstance(step, dict):
            raise SpecializedAdapterError(f"lifecycle step {index} must be an object")
        step_id = step.get("step_id")
        if not isinstance(step_id, str) or not step_id or step_id in seen:
            raise SpecializedAdapterError(
                "lifecycle step_id must be non-empty and unique"
            )
        if step.get("action") not in ACTIONS:
            raise SpecializedAdapterError(
                f"unsupported lifecycle action: {step.get('action')}"
            )
        if step["action"] == "exec":
            argv = step.get("argv")
            if (
                not isinstance(argv, list)
                or not argv
                or any(not isinstance(item, str) or not item for item in argv)
            ):
                raise SpecializedAdapterError(
                    f"lifecycle step {step_id}.argv must be a non-empty string list"
                )
            if not isinstance(step.get("background"), bool):
                raise SpecializedAdapterError(
                    f"lifecycle step {step_id}.background is invalid"
                )
        seen.add(step_id)
    if not isinstance(value["completion"], dict) or not isinstance(
        value["completion"].get("kind"), str
    ):
        raise SpecializedAdapterError("lifecycle completion is invalid")


def load_specialized_execution_profile(path: Path) -> dict[str, Any]:
    """Load one strict, secret-free execution profile."""

    path = path.resolve(strict=True)
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise SpecializedAdapterError(f"cannot load execution profile: {exc}") from exc
    if not isinstance(value, dict) or set(value) != PROFILE_KEYS:
        raise SpecializedAdapterError("execution profile fields are invalid")
    profile = dict(value)
    if profile["schema_version"] != 1 or profile["protocol_id"] != PROFILE_PROTOCOL:
        raise SpecializedAdapterError("execution profile protocol is invalid")
    for field in ("profile_id", "system_id", "projection_profile_id"):
        if not isinstance(profile[field], str) or not profile[field]:
            raise SpecializedAdapterError(f"profile {field} is invalid")
    if (
        not isinstance(profile["profile_version"], int)
        or profile["profile_version"] < 1
    ):
        raise SpecializedAdapterError("profile_version must be a positive integer")

    source = profile["source"]
    if not isinstance(source, dict) or set(source) != SOURCE_KEYS:
        raise SpecializedAdapterError("profile source fields are invalid")
    for field in ("upstream_url", "commit", "tree", "version"):
        if not isinstance(source[field], str) or not source[field]:
            raise SpecializedAdapterError(f"source {field} is invalid")
    if len(source["commit"]) != 40 or len(source["tree"]) != 40:
        raise SpecializedAdapterError("source commit/tree must be full Git object ids")
    hashes = source["source_sha256"]
    if not isinstance(hashes, dict) or not hashes:
        raise SpecializedAdapterError("source_sha256 must be a non-empty mapping")
    for relative, digest in hashes.items():
        _safe_relative(relative, "source_sha256 path")
        if not isinstance(digest, str) or len(digest) != 64:
            raise SpecializedAdapterError("source_sha256 digest is invalid")

    model = profile["model"]
    if not isinstance(model, dict) or set(model) != MODEL_KEYS:
        raise SpecializedAdapterError("profile model fields are invalid")
    for field in ("runner", "model_id", "reasoning_effort"):
        if not isinstance(model[field], str) or not model[field]:
            raise SpecializedAdapterError(f"model {field} is invalid")
    if model["fallback_allowed"] is not False:
        raise SpecializedAdapterError(
            "WP6 readiness profiles must disable model fallback"
        )

    capabilities = _unique_strings(
        profile["required_backend_capabilities"], "required_backend_capabilities"
    )
    profile["required_backend_capabilities"] = sorted(capabilities)
    known_blockers = profile["known_readiness_blockers"]
    if (
        not isinstance(known_blockers, list)
        or any(not isinstance(item, str) or not item for item in known_blockers)
        or len(known_blockers) != len(set(known_blockers))
    ):
        raise SpecializedAdapterError(
            "known_readiness_blockers must be a unique string list"
        )
    profile["known_readiness_blockers"] = sorted(known_blockers)
    roots = profile["writable_roots"]
    if (
        not isinstance(roots, dict)
        or not roots
        or any(not isinstance(key, str) or not key for key in roots)
        or any(
            not isinstance(item, str) or not item.startswith("/nrb/output/")
            for item in roots.values()
        )
        or len(set(roots.values())) != len(roots)
    ):
        raise SpecializedAdapterError("writable_roots are invalid")

    documents = profile["config_documents"]
    if not isinstance(documents, list) or not documents:
        raise SpecializedAdapterError("config_documents must be non-empty")
    targets: set[str] = set()
    for index, document in enumerate(documents):
        if not isinstance(document, dict) or set(document) != CONFIG_KEYS:
            raise SpecializedAdapterError(f"config document {index} fields are invalid")
        target = _safe_relative(
            document["target"], f"config document {index}.target"
        ).as_posix()
        document_format = document["format"]
        if target in targets or document_format not in {"json", "yaml", "text"}:
            raise SpecializedAdapterError(f"config document {index} is invalid")
        content = document["content"]
        if document_format == "text" and not isinstance(content, str):
            raise SpecializedAdapterError(f"config document {index}.content is invalid")
        if document_format != "text" and not isinstance(content, (dict, list)):
            raise SpecializedAdapterError(f"config document {index}.content is invalid")
        targets.add(target)

    _validate_lifecycle(profile["lifecycle"])
    _no_plaintext_secrets(profile)
    return profile


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    ).stdout.strip()


def _verify_declared_source_hashes(
    root: Path, source: Mapping[str, Any]
) -> tuple[bool, list[str]]:
    mismatches: list[str] = []
    for raw_relative, expected in source["source_sha256"].items():
        relative = _safe_relative(raw_relative, "source hash path")
        candidate = root.joinpath(*relative.parts)
        try:
            metadata = candidate.lstat()
        except OSError:
            mismatches.append(raw_relative)
            continue
        if (
            stat.S_ISLNK(metadata.st_mode)
            or not candidate.is_file()
            or _file_sha256(candidate) != expected
        ):
            mismatches.append(raw_relative)
    return not mismatches, mismatches


def _frozen_source_preflight(
    root: Path,
    source: Mapping[str, Any],
    attestation: Mapping[str, Any],
) -> dict[str, Any]:
    required = {
        "protocol_id",
        "reference_root",
        "baseline_receipt",
        "baseline_receipt_sha256",
        "baseline_key",
        "official_entry",
        "official_entry_sha256",
    }
    if (
        set(attestation) != required
        or attestation.get("protocol_id") != "wp6-frozen-source-attestation/v1"
    ):
        raise SpecializedAdapterError("frozen source attestation fields are invalid")
    reference = Path(attestation["reference_root"]).resolve(strict=True)
    receipt_path = Path(attestation["baseline_receipt"]).resolve(strict=True)
    if receipt_path.is_symlink() or not receipt_path.is_file():
        raise SpecializedAdapterError("baseline receipt must be a regular file")
    if _file_sha256(receipt_path) != attestation["baseline_receipt_sha256"]:
        raise SpecializedAdapterError("baseline receipt drift")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("protocol_id") != "wp6-native-baseline-restoration/v1":
        raise SpecializedAdapterError("baseline receipt protocol is invalid")
    baseline = receipt.get(attestation["baseline_key"])
    if not isinstance(baseline, Mapping):
        raise SpecializedAdapterError("baseline receipt key is invalid")

    commit = _git(reference, "rev-parse", "HEAD")
    tree = _git(reference, "rev-parse", "HEAD^{tree}")
    dirty = _git(reference, "status", "--porcelain=v1", "--untracked-files=all")
    files = [item for item in _git(reference, "ls-files", "-z").split("\0") if item]
    rows: list[str] = []
    mismatches: list[str] = []
    for raw_relative in files:
        relative = _safe_relative(raw_relative, "tracked source path")
        reference_file = reference.joinpath(*relative.parts)
        frozen_file = root.joinpath(*relative.parts)
        reference_metadata = reference_file.lstat()
        if stat.S_ISLNK(reference_metadata.st_mode):
            expected_target = os.readlink(reference_file)
            same = (
                frozen_file.is_symlink() and os.readlink(frozen_file) == expected_target
            )
            observed = (
                os.readlink(frozen_file) if frozen_file.is_symlink() else "<missing>"
            )
            rows.append(f"L\0{raw_relative}\0{observed}")
        else:
            same = frozen_file.is_file() and not frozen_file.is_symlink()
            observed = _file_sha256(frozen_file) if same else "<missing>"
            same = same and observed == _file_sha256(reference_file)
            rows.append(f"F\0{raw_relative}\0{observed}")
        if not same:
            mismatches.append(raw_relative)
    manifest_sha256 = hashlib.sha256("\n".join(rows).encode()).hexdigest()

    official_relative = _safe_relative(
        attestation["official_entry"], "official entry path"
    )
    official_entry = root.joinpath(*official_relative.parts)
    official_entry_verified = (
        official_entry.is_file()
        and not official_entry.is_symlink()
        and _file_sha256(official_entry) == attestation["official_entry_sha256"]
    )
    identity_attested = (
        commit == source["commit"]
        and tree == source["tree"]
        and baseline.get("upstream_commit") == commit
        and baseline.get("upstream_tree") == tree
        and baseline.get("source_exact") is True
        and baseline.get("source_patches") == []
        and baseline.get("tracked_files") == len(files)
        and baseline.get("tracked_manifest_sha256") == manifest_sha256
    )
    return {
        "clean": not dirty and not mismatches,
        "commit": commit,
        "tree": tree,
        "reference_clean": not dirty,
        "tracked_files": len(files),
        "tracked_files_verified": not mismatches,
        "tracked_manifest_sha256": manifest_sha256,
        "tracked_mismatches": mismatches,
        "identity_attested": identity_attested,
        "official_entry_verified": official_entry_verified,
        "baseline_receipt": str(receipt_path),
        "baseline_receipt_sha256": attestation["baseline_receipt_sha256"],
    }


def _source_preflight(
    root: Path,
    source: Mapping[str, Any],
    source_attestation: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    blockers: list[str] = []
    observed: dict[str, Any] = {"clean": False, "source_hashes_verified": False}
    try:
        root = root.resolve(strict=True)
        hashes_verified, hash_mismatches = _verify_declared_source_hashes(root, source)
        observed["source_hashes_verified"] = hashes_verified
        observed["source_hash_mismatches"] = hash_mismatches
        if not hashes_verified:
            blockers.append("source_file_hash_mismatch")
        if (root / ".git").exists():
            observed["commit"] = _git(root, "rev-parse", "HEAD")
            observed["tree"] = _git(root, "rev-parse", "HEAD^{tree}")
            dirty = _git(root, "status", "--porcelain=v1", "--untracked-files=all")
            observed["clean"] = not dirty
            if dirty:
                blockers.append("source_checkout_dirty")
            if observed["commit"] != source["commit"]:
                blockers.append("source_commit_mismatch")
            if observed["tree"] != source["tree"]:
                blockers.append("source_tree_mismatch")
        elif (root / ".rfe-source.json").is_file():
            from runtime.vendored_source import verify_snapshot

            snapshot = verify_snapshot(root, source["commit"], source["tree"])
            observed.update(
                clean=True,
                commit=snapshot["commit"],
                tree=snapshot["tree"],
                source_format="vendored-verified",
                published_files=len(snapshot["published_paths"]),
            )
        elif source_attestation is not None:
            frozen = _frozen_source_preflight(root, source, source_attestation)
            observed.update(frozen)
            if not frozen["reference_clean"]:
                blockers.append("source_checkout_dirty")
            if not frozen["tracked_files_verified"]:
                blockers.append("source_frozen_manifest_mismatch")
            if not frozen["identity_attested"]:
                blockers.append("source_identity_attestation_mismatch")
            if not frozen["official_entry_verified"]:
                blockers.append("source_official_entry_unverified")
        else:
            blockers.append("source_checkout_unverifiable")
    except (
        KeyError,
        OSError,
        TypeError,
        ValueError,
        json.JSONDecodeError,
        subprocess.CalledProcessError,
        SpecializedAdapterError,
    ):
        blockers.append("source_checkout_unverifiable")
    observed["blockers"] = sorted(set(blockers))
    return observed


def _substitute(value: Any, replacements: Mapping[str, Any]) -> Any:
    if isinstance(value, dict):
        return {key: _substitute(item, replacements) for key, item in value.items()}
    if isinstance(value, list):
        return [_substitute(item, replacements) for item in value]
    if isinstance(value, str):
        for key, replacement in replacements.items():
            if value == "{{" + key + "}}":
                return copy.deepcopy(replacement)
        rendered = value
        for key, replacement in replacements.items():
            if not isinstance(replacement, str):
                continue
            rendered = rendered.replace("{{" + key + "}}", replacement)
        if "{{" in rendered or "}}" in rendered:
            raise SpecializedAdapterError(f"unresolved execution placeholder: {value}")
        return rendered
    return value


def _resource_gpu_ids(resource_manifest: Mapping[str, Any] | None) -> list[str]:
    if not isinstance(resource_manifest, Mapping):
        raise SpecializedAdapterError("GPU binding requires a resource manifest")
    compute = resource_manifest.get("compute")
    if not isinstance(compute, Mapping):
        raise SpecializedAdapterError("GPU binding compute manifest is invalid")
    gpu_ids = compute.get("gpu_ids")
    gpu_count = compute.get("gpu_count")
    if (
        not isinstance(gpu_ids, list)
        or not gpu_ids
        or any(
            not isinstance(item, int) or isinstance(item, bool) or item < 0
            for item in gpu_ids
        )
        or len(gpu_ids) != len(set(gpu_ids))
        or not isinstance(gpu_count, int)
        or isinstance(gpu_count, bool)
        or gpu_count != len(gpu_ids)
    ):
        raise SpecializedAdapterError("GPU binding IDs and count are invalid")
    return [str(item) for item in gpu_ids]


class SpecializedAgentAdapter:
    """Bind one frozen native projection/profile to an execution backend."""

    def __init__(self, profile_path: Path) -> None:
        self.profile_path = profile_path.resolve(strict=True)
        self.profile = load_specialized_execution_profile(self.profile_path)
        self.profile_sha256 = _file_sha256(self.profile_path)

    def preflight(
        self,
        *,
        source_root: Path,
        projection_root: Path,
        projection_receipt: Mapping[str, Any],
        backend_capability: Mapping[str, Any],
        source_attestation: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        blockers: list[str] = []
        source = _source_preflight(
            source_root, self.profile["source"], source_attestation
        )
        blockers.extend(source["blockers"])
        blockers.extend(
            f"profile:{item}" for item in self.profile["known_readiness_blockers"]
        )

        projection_status = {"verified": False}
        try:
            if (
                projection_receipt.get("protocol_id")
                not in SUPPORTED_NATIVE_PROJECTION_PROTOCOLS
                or projection_receipt.get("profile_id")
                != self.profile["projection_profile_id"]
                or projection_receipt.get("system_id") != self.profile["system_id"]
            ):
                raise SpecializedAdapterError("projection identity mismatch")
            fingerprint = projection_receipt["projection_fingerprint"]
            observed = build_condition_fingerprint(
                projection_root.resolve(strict=True) / "native",
                fingerprint["condition"],
            )
            verified = (
                observed["sha256"]
                == projection_receipt.get("projection_sha256")
                == fingerprint.get("sha256")
            )
            projection_status = {"verified": verified, "sha256": observed["sha256"]}
            if not verified:
                blockers.append("projection_fingerprint_mismatch")
        except (
            OSError,
            KeyError,
            TypeError,
            BuildSupportError,
            SpecializedAdapterError,
        ):
            blockers.append("projection_unverifiable")

        degradations: list[str] = []
        if backend_capability.get("protocol_id") != "disposable-backend-capability/v1":
            blockers.append("backend_capability_protocol_invalid")
        boundary_class = backend_capability.get("boundary_class", "hard-isolation")
        if boundary_class not in {"hard-isolation", "soft-boundary"}:
            blockers.append("backend_boundary_class_invalid")
        if backend_capability.get("available") is not True:
            blockers.append("backend_unavailable")
        if backend_capability.get("production_ready") is not True:
            blockers.append("backend_not_production_ready")
        if backend_capability.get("effective_uid") == 0:
            blockers.append("backend_effective_uid_is_root")
        observed_capabilities = set(backend_capability.get("capabilities") or [])
        for capability in self.profile["required_backend_capabilities"]:
            if capability not in observed_capabilities:
                missing = f"missing_backend_capability:{capability}"
                if (
                    boundary_class == "soft-boundary"
                    and capability in SOFT_BOUNDARY_DEGRADABLE_CAPABILITIES
                ):
                    degradations.append(missing)
                else:
                    blockers.append(missing)
        blockers.extend(
            f"backend:{item}" for item in backend_capability.get("blockers", []) if item
        )
        degradations.extend(
            f"backend:{item}"
            for item in backend_capability.get("degradations", [])
            if item
        )
        return {
            "protocol_id": PREFLIGHT_PROTOCOL,
            "profile_id": self.profile["profile_id"],
            "profile_sha256": self.profile_sha256,
            "system_id": self.profile["system_id"],
            "source": source,
            "projection": projection_status,
            "backend_capability_sha256": sha256_json(backend_capability),
            "boundary_class": boundary_class,
            "hard_isolation_claimed": boundary_class == "hard-isolation",
            "degradations": sorted(set(degradations)),
            "blockers": sorted(set(blockers)),
            "passed": not blockers,
        }

    def _execution_condition(
        self,
        attempt_id: str,
        resource_manifest: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if (
            not isinstance(attempt_id, str)
            or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", attempt_id) is None
        ):
            raise SpecializedAdapterError("attempt_id is unsafe")
        replacements = {
            "attempt_id": attempt_id,
            "model_id": self.profile["model"]["model_id"],
            "reasoning_effort": self.profile["model"]["reasoning_effort"],
        }
        if "{{resource_gpu_ids}}" in json.dumps(self.profile, sort_keys=True):
            replacements["resource_gpu_ids"] = _resource_gpu_ids(resource_manifest)
        documents = _substitute(self.profile["config_documents"], replacements)
        lifecycle = _substitute(self.profile["lifecycle"], replacements)
        _no_plaintext_secrets(documents, "materialized config")
        _no_plaintext_secrets(lifecycle, "materialized lifecycle")
        condition = {
            "protocol_id": "specialized-execution-condition/v1",
            "profile_id": self.profile["profile_id"],
            "profile_version": self.profile["profile_version"],
            "profile_sha256": self.profile_sha256,
            "system_id": self.profile["system_id"],
            "source": dict(self.profile["source"]),
            "model": dict(self.profile["model"]),
            "known_readiness_blockers": list(self.profile["known_readiness_blockers"]),
            "config_documents": documents,
            "lifecycle": lifecycle,
        }
        condition["sha256"] = sha256_json(condition)
        return condition

    def materialize_control_bundle(
        self,
        *,
        attempt_id: str,
        destination: Path,
        resource_manifest: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Materialize deterministic, secret-reference-only backend controls."""

        condition = self._execution_condition(attempt_id, resource_manifest)

        def materialize(staging: Path) -> None:
            for document in condition["config_documents"]:
                relative = _safe_relative(document["target"], "control target")
                target = staging.joinpath(*relative.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                if document["format"] == "json":
                    payload = (
                        json.dumps(
                            document["content"],
                            ensure_ascii=False,
                            separators=(",", ":"),
                            sort_keys=True,
                        )
                        + "\n"
                    )
                else:
                    payload = yaml.safe_dump(
                        document["content"],
                        allow_unicode=True,
                        sort_keys=True,
                    )
                target.write_text(payload, encoding="utf-8")
                target.chmod(0o644)
            (staging / "lifecycle.json").write_text(
                json.dumps(
                    condition["lifecycle"],
                    ensure_ascii=False,
                    separators=(",", ":"),
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            (staging / "execution_condition.json").write_text(
                json.dumps(
                    condition,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )

        try:
            atomic_publish_directory(destination, materialize)
            fingerprint = build_condition_fingerprint(
                destination,
                {
                    "protocol_id": "specialized-control-bundle/v1",
                    "execution_condition_sha256": condition["sha256"],
                },
            )
        except BuildSupportError as exc:
            raise SpecializedAdapterError(str(exc)) from exc
        return {
            "protocol_id": "specialized-control-bundle/v1",
            "profile_id": self.profile["profile_id"],
            "execution_condition_sha256": condition["sha256"],
            "control_sha256": fingerprint["sha256"],
            "control_fingerprint": fingerprint,
        }

    def prepare_request(
        self,
        *,
        preflight: Mapping[str, Any],
        projection_root: Path,
        projection_receipt: Mapping[str, Any],
        attempt_id: str,
        capture_limits: Mapping[str, int],
        wall_clock_seconds: int,
        model_call_cap: int,
        token_cap: int,
        cost_cap_usd: str | None,
        resource_manifest: Mapping[str, Any],
        secret_manifest: Mapping[str, Any],
    ) -> BackendLaunchRequest:
        if (
            preflight.get("protocol_id") != PREFLIGHT_PROTOCOL
            or preflight.get("profile_sha256") != self.profile_sha256
            or preflight.get("profile_id") != self.profile["profile_id"]
            or preflight.get("system_id") != self.profile["system_id"]
            or preflight.get("passed") is not True
        ):
            raise SpecializedAdapterError("adapter preflight has not passed")
        if (
            not isinstance(attempt_id, str)
            or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", attempt_id) is None
        ):
            raise SpecializedAdapterError("attempt_id is unsafe")
        try:
            fingerprint = projection_receipt["projection_fingerprint"]
            observed = build_condition_fingerprint(
                projection_root.resolve(strict=True) / "native",
                fingerprint["condition"],
            )
        except (OSError, KeyError, TypeError, BuildSupportError) as exc:
            raise SpecializedAdapterError(
                "projection is unverifiable at prepare"
            ) from exc
        expected_projection = preflight.get("projection", {}).get("sha256")
        if (
            projection_receipt.get("protocol_id")
            not in SUPPORTED_NATIVE_PROJECTION_PROTOCOLS
            or projection_receipt.get("profile_id")
            != self.profile["projection_profile_id"]
            or projection_receipt.get("system_id") != self.profile["system_id"]
            or observed["sha256"] != projection_receipt.get("projection_sha256")
            or observed["sha256"] != fingerprint.get("sha256")
            or observed["sha256"] != expected_projection
        ):
            raise SpecializedAdapterError("projection identity or fingerprint drift")
        condition = self._execution_condition(attempt_id, resource_manifest)
        lifecycle = condition["lifecycle"]
        first_exec = next(
            (step for step in lifecycle["steps"] if step.get("action") == "exec"),
            None,
        )
        if first_exec is None:
            raise SpecializedAdapterError("lifecycle has no executable entry step")
        return BackendLaunchRequest(
            attempt_id=attempt_id,
            projection_root=projection_root.resolve(strict=True) / "native",
            projection_sha256=projection_receipt["projection_sha256"],
            argv=tuple(first_exec["argv"]),
            writable_root_ids=tuple(self.profile["writable_roots"]),
            capture_limits=capture_limits,
            wall_clock_seconds=wall_clock_seconds,
            model_call_cap=model_call_cap,
            token_cap=token_cap,
            cost_cap_usd=cost_cap_usd,
            condition_manifest=condition,
            resource_manifest=resource_manifest,
            secret_manifest=secret_manifest,
            lifecycle_plan=lifecycle,
        )

    def launch(
        self,
        *,
        backend: DisposableExecutionBackend,
        preflight: Mapping[str, Any],
        projection_root: Path,
        projection_receipt: Mapping[str, Any],
        destination: Path,
        attempt_id: str,
        capture_limits: Mapping[str, int],
        wall_clock_seconds: int,
        model_call_cap: int,
        token_cap: int,
        cost_cap_usd: str | None,
        resource_manifest: Mapping[str, Any],
        secret_manifest: Mapping[str, Any],
    ) -> dict[str, Any]:
        request = self.prepare_request(
            preflight=preflight,
            projection_root=projection_root,
            projection_receipt=projection_receipt,
            attempt_id=attempt_id,
            capture_limits=capture_limits,
            wall_clock_seconds=wall_clock_seconds,
            model_call_cap=model_call_cap,
            token_cap=token_cap,
            cost_cap_usd=cost_cap_usd,
            resource_manifest=resource_manifest,
            secret_manifest=secret_manifest,
        )
        return backend.launch(
            request,
            projection_receipt["projection_fingerprint"],
            destination,
        )
