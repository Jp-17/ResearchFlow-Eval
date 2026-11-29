"""Complete, capped capture of specialized-system writable roots."""

from __future__ import annotations

import json
import os
import shutil
import stat
from pathlib import Path
from typing import Any, Mapping

from evaluator.hashing import sha256_file
from runtime.build_support import (
    BuildSupportError,
    atomic_publish_directory,
    build_condition_fingerprint,
)


NATIVE_ARTIFACT_MANIFEST_PROTOCOL = "native-artifact-manifest/v1"


class NativeArtifactError(RuntimeError):
    """Raised when a native artifact bundle cannot be captured completely."""


def _validate_limits(limits: Mapping[str, Any]) -> dict[str, int]:
    if set(limits) not in (
        {"max_files", "max_bytes"},
        {"max_files", "max_bytes", "max_single_file_bytes"},
    ):
        raise NativeArtifactError("capture limits require max_files and max_bytes")
    normalized: dict[str, int] = {}
    for field in limits:
        value = limits[field]
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise NativeArtifactError(f"{field} must be a positive integer")
        normalized[field] = value
    return normalized


def _validate_roots(
    roots: Mapping[str, Path], *, allow_empty: bool = False
) -> list[tuple[str, Path]]:
    if not roots and not allow_empty:
        raise NativeArtifactError("at least one writable root is required")
    validated: list[tuple[str, Path]] = []
    for root_id, raw_path in sorted(roots.items()):
        if (
            not isinstance(root_id, str)
            or not root_id
            or any(
                character not in "abcdefghijklmnopqrstuvwxyz0123456789-_"
                for character in root_id
            )
        ):
            raise NativeArtifactError(f"invalid writable root id: {root_id}")
        path = Path(raw_path)
        try:
            metadata = path.lstat()
            resolved = path.resolve(strict=True)
        except OSError as exc:
            raise NativeArtifactError(
                f"writable root is unresolved: {root_id}"
            ) from exc
        if stat.S_ISLNK(metadata.st_mode) or not resolved.is_dir():
            raise NativeArtifactError(
                f"writable root must be a non-symlink directory: {root_id}"
            )
        validated.append((root_id, resolved))
    resolved_paths = [path for _, path in validated]
    for index, path in enumerate(resolved_paths):
        for other in resolved_paths[index + 1 :]:
            if path == other or path in other.parents or other in path.parents:
                raise NativeArtifactError("writable roots may not overlap")
    return validated


def capture_native_artifacts(
    writable_roots: Mapping[str, Path],
    limits: Mapping[str, Any],
    destination: Path,
    *,
    approved_symlink_roots: Mapping[str, Path] | None = None,
) -> dict[str, Any]:
    """Freeze every regular file under pre-registered roots or fail closed."""

    normalized_limits = _validate_limits(limits)
    roots = _validate_roots(writable_roots)
    approved_roots = _validate_roots(approved_symlink_roots or {}, allow_empty=True)
    inventory: list[dict[str, Any]] = []
    source_files: list[tuple[Path, Path, int]] = []
    observed_files = 0
    observed_bytes = 0
    internal_symlinks = 0

    for root_id, root in roots:
        for source in sorted(
            root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()
        ):
            relative = source.relative_to(root)
            metadata = source.lstat()
            bundle_relative = Path("artifacts") / root_id / relative
            if stat.S_ISLNK(metadata.st_mode):
                try:
                    resolved_target = source.resolve(strict=True)
                    target_metadata = resolved_target.lstat()
                except OSError as exc:
                    raise NativeArtifactError(
                        f"capture rejects unresolved symlink: "
                        f"{root_id}/{relative.as_posix()}"
                    ) from exc
                internal_target = (
                    resolved_target == root or root in resolved_target.parents
                )
                lineage = next(
                    (
                        f"approved-system-path:{path_id}"
                        for path_id, approved_root in approved_roots
                        if approved_root in resolved_target.parents
                    ),
                    None,
                )
                if internal_target and (
                    stat.S_ISREG(target_metadata.st_mode)
                    or stat.S_ISDIR(target_metadata.st_mode)
                ):
                    internal_symlinks += 1
                    link_type = "internal_symlink"
                    target = (
                        Path("artifacts") / root_id / resolved_target.relative_to(root)
                    ).as_posix()
                    target_sha256 = (
                        sha256_file(resolved_target)
                        if stat.S_ISREG(target_metadata.st_mode)
                        else None
                    )
                    lineage = f"writable-root:{root_id}"
                elif (
                    lineage is not None
                    and not stat.S_ISLNK(target_metadata.st_mode)
                    and stat.S_ISREG(target_metadata.st_mode)
                ):
                    link_type = "approved_external_symlink"
                    target = str(resolved_target)
                    target_sha256 = sha256_file(resolved_target)
                else:
                    raise NativeArtifactError(
                        f"capture rejects symlink: {root_id}/{relative.as_posix()}"
                    )
                observed_files += 1
                observed_bytes += metadata.st_size
                if observed_files > normalized_limits["max_files"]:
                    raise NativeArtifactError("native capture exceeds max_files")
                if observed_bytes > normalized_limits["max_bytes"]:
                    raise NativeArtifactError("native capture exceeds max_bytes")
                inventory.append(
                    {
                        "path": bundle_relative.as_posix(),
                        "type": link_type,
                        "mode": f"{stat.S_IMODE(metadata.st_mode):04o}",
                        "size": metadata.st_size,
                        "link_target": os.readlink(source),
                        "target": target,
                        "target_sha256": target_sha256,
                        "mtime_ns": metadata.st_mtime_ns,
                        "lineage": lineage,
                    }
                )
                continue
            if stat.S_ISDIR(metadata.st_mode):
                inventory.append(
                    {
                        "path": bundle_relative.as_posix(),
                        "type": "directory",
                        "mode": f"{stat.S_IMODE(metadata.st_mode):04o}",
                        "mtime_ns": metadata.st_mtime_ns,
                        "lineage": None,
                    }
                )
                continue
            if not stat.S_ISREG(metadata.st_mode):
                raise NativeArtifactError(
                    f"capture rejects special file: {root_id}/{relative.as_posix()}"
                )
            observed_files += 1
            observed_bytes += metadata.st_size
            if observed_files > normalized_limits["max_files"]:
                raise NativeArtifactError("native capture exceeds max_files")
            if observed_bytes > normalized_limits["max_bytes"]:
                raise NativeArtifactError("native capture exceeds max_bytes")
            if metadata.st_size > normalized_limits.get(
                "max_single_file_bytes", normalized_limits["max_bytes"]
            ):
                raise NativeArtifactError(
                    "native capture exceeds max_single_file_bytes"
                )
            digest = sha256_file(source)
            inventory.append(
                {
                    "path": bundle_relative.as_posix(),
                    "type": "file",
                    "mode": f"{stat.S_IMODE(metadata.st_mode):04o}",
                    "size": metadata.st_size,
                    "sha256": digest,
                    "mtime_ns": metadata.st_mtime_ns,
                    "lineage": None,
                }
            )
            source_files.append(
                (source, bundle_relative, stat.S_IMODE(metadata.st_mode))
            )

    capture_protocol_id = (
        "native-capture/v4"
        if internal_symlinks
        else "native-capture/v3"
        if approved_roots
        else "native-capture/v2"
        if "max_single_file_bytes" in normalized_limits
        else "native-capture/v1"
    )
    manifest = {
        "protocol_id": NATIVE_ARTIFACT_MANIFEST_PROTOCOL,
        "capture_limits": normalized_limits,
        "capture_protocol_id": capture_protocol_id,
        "observed_files": observed_files,
        "observed_bytes": observed_bytes,
        "root_ids": [root_id for root_id, _ in roots],
        "inventory": inventory,
        "collection_complete": True,
        "truncated": False,
    }

    if approved_roots:
        manifest["approved_symlink_root_ids"] = [
            path_id for path_id, _ in approved_roots
        ]

    def materialize(staging: Path) -> None:
        for root_id, _ in roots:
            root_target = staging / "artifacts" / root_id
            root_target.mkdir(parents=True)
            root_target.chmod(0o755)
        for source, relative, mode in source_files:
            target = staging / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            target.chmod(mode)
        (staging / "manifest.json").write_text(
            json.dumps(
                manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            + "\n",
            encoding="utf-8",
        )

    try:
        atomic_publish_directory(destination, materialize)
    except BuildSupportError as exc:
        raise NativeArtifactError(str(exc)) from exc
    fingerprint_metadata = {
        "protocol_id": NATIVE_ARTIFACT_MANIFEST_PROTOCOL,
        "capture_limits": normalized_limits,
        "capture_protocol_id": capture_protocol_id,
    }
    if approved_roots:
        fingerprint_metadata["approved_symlink_root_ids"] = [
            path_id for path_id, _ in approved_roots
        ]
    fingerprint = build_condition_fingerprint(destination, fingerprint_metadata)
    return {**manifest, "bundle_tree_sha256": fingerprint["sha256"]}
