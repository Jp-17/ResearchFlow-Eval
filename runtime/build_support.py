"""Shared, versioned build receipts for agent and native condition trees."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import shutil
import uuid
from pathlib import Path
from typing import Any, Callable, Mapping


class BuildSupportError(RuntimeError):
    """Raised when a shared build invariant is violated."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def atomic_publish_directory(
    destination: Path,
    materialize: Callable[[Path], None],
) -> Path:
    """Materialize a directory privately, then publish it with one rename."""

    destination = destination.resolve(strict=False)
    if destination.exists():
        raise BuildSupportError(f"destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = destination.parent / f".{destination.name}.building-{uuid.uuid4().hex}"
    staging.mkdir()
    try:
        materialize(staging)
        if destination.exists():
            raise BuildSupportError(f"destination already exists: {destination}")
        staging.rename(destination)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return destination


def create_attempt_launch_lock(lock_path: Path, attempt_id: str) -> dict[str, Any]:
    """Atomically reserve one provider launch for an attempt."""

    if not attempt_id:
        raise BuildSupportError("attempt_id is required for launch lock")
    lock_path = lock_path.resolve(strict=False)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    receipt = {
        "protocol_id": "attempt-launch-lock/v1",
        "attempt_id": attempt_id,
    }
    payload = _canonical_json(receipt) + b"\n"
    try:
        descriptor = os.open(
            lock_path,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )
    except FileExistsError as exc:
        raise BuildSupportError(f"launch lock already exists: {lock_path}") from exc
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        # Preserve the lock on write failure: fail closed against duplicate launch.
        raise
    return receipt


def create_clean_codex_home(destination: Path, source_home: Path) -> dict[str, Any]:
    """Publish an operator-only Codex home without ambient integrations."""

    source_home = source_home.resolve(strict=True)
    auth_source = source_home / "auth.json"
    try:
        auth_metadata = auth_source.lstat()
    except OSError as exc:
        raise BuildSupportError(f"cannot read Codex auth source: {exc}") from exc
    if auth_source.is_symlink() or not stat.S_ISREG(auth_metadata.st_mode):
        raise BuildSupportError("Codex auth source must be a regular non-symlink file")

    destination = destination.resolve(strict=False)
    config_text = 'cli_auth_credentials_store = "file"\n\n[features]\nskills = true\n'

    def materialize(staging: Path) -> None:
        staging.chmod(0o700)
        for relative in (
            "codex",
            "home",
            "xdg-cache",
            "xdg-config",
            "xdg-data",
            "tmp",
        ):
            directory = staging / relative
            directory.mkdir()
            directory.chmod(0o700)
        auth_destination = staging / "codex" / "auth.json"
        shutil.copyfile(auth_source, auth_destination)
        auth_destination.chmod(0o600)
        config_destination = staging / "codex" / "config.toml"
        config_destination.write_text(config_text, encoding="utf-8")
        config_destination.chmod(0o600)

    atomic_publish_directory(destination, materialize)
    config_path = destination / "codex" / "config.toml"
    manifest = {
        "protocol_id": "clean-codex-home/v1",
        "credential_store": "file",
        "copied_entries": ["auth.json"],
        "generated_entries": ["config.toml"],
        "excluded_ambient_classes": [
            "config",
            "skills",
            "plugins",
            "rules",
            "mcp",
            "sessions",
            "state",
        ],
        "config_sha256": _sha256_file(config_path),
    }
    return {
        "protocol_id": "clean-codex-home/v1",
        "manifest": manifest,
        "manifest_sha256": hashlib.sha256(_canonical_json(manifest)).hexdigest(),
        "credential": {
            "source_kind": "operator-file",
            "destination_name": "auth.json",
            "mode": "0600",
            "content_hash_recorded": False,
        },
        "environment_overrides": {
            "HOME": str(destination / "home"),
            "CODEX_HOME": str(destination / "codex"),
            "XDG_CACHE_HOME": str(destination / "xdg-cache"),
            "XDG_CONFIG_HOME": str(destination / "xdg-config"),
            "XDG_DATA_HOME": str(destination / "xdg-data"),
            "TMPDIR": str(destination / "tmp"),
        },
    }


def create_clean_claude_home(destination: Path, source_home: Path) -> dict[str, Any]:
    """Publish an operator-only Claude home containing credentials only."""

    source_home = source_home.resolve(strict=True)
    credential_source = source_home / ".credentials.json"
    try:
        credential_metadata = credential_source.lstat()
    except OSError as exc:
        raise BuildSupportError(f"cannot read Claude credential source: {exc}") from exc
    if credential_source.is_symlink() or not stat.S_ISREG(credential_metadata.st_mode):
        raise BuildSupportError(
            "Claude credential source must be a regular non-symlink file"
        )

    destination = destination.resolve(strict=False)

    def materialize(staging: Path) -> None:
        staging.chmod(0o700)
        for relative in ("home", "xdg-cache", "xdg-config", "xdg-data", "tmp"):
            directory = staging / relative
            directory.mkdir()
            directory.chmod(0o700)
        claude_home = staging / "home" / ".claude"
        claude_home.mkdir()
        claude_home.chmod(0o700)
        credential_destination = claude_home / ".credentials.json"
        shutil.copyfile(credential_source, credential_destination)
        credential_destination.chmod(0o600)

    atomic_publish_directory(destination, materialize)
    manifest = {
        "protocol_id": "clean-claude-home/v1",
        "copied_entries": [".credentials.json"],
        "generated_entries": [],
        "excluded_ambient_classes": [
            "instructions",
            "settings",
            "skills",
            "plugins",
            "hooks",
            "mcp",
            "agents",
            "commands",
            "sessions",
        ],
    }
    return {
        "protocol_id": "clean-claude-home/v1",
        "manifest": manifest,
        "manifest_sha256": hashlib.sha256(_canonical_json(manifest)).hexdigest(),
        "credential": {
            "source_kind": "operator-file",
            "destination_name": ".credentials.json",
            "mode": "0600",
            "content_hash_recorded": False,
        },
        "environment_overrides": {
            "HOME": str(destination / "home"),
            "XDG_CACHE_HOME": str(destination / "xdg-cache"),
            "XDG_CONFIG_HOME": str(destination / "xdg-config"),
            "XDG_DATA_HOME": str(destination / "xdg-data"),
            "TMPDIR": str(destination / "tmp"),
        },
    }


def build_condition_fingerprint(
    root: Path,
    condition: Mapping[str, Any],
) -> dict[str, Any]:
    """Return a condition receipt for a frozen visible tree."""

    resolved_root = root.resolve(strict=True)
    if not resolved_root.is_dir():
        raise NotADirectoryError(resolved_root)

    inventory: list[dict[str, Any]] = []
    paths = sorted(
        resolved_root.rglob("*"),
        key=lambda path: path.relative_to(resolved_root).as_posix(),
    )
    for path in paths:
        relative = path.relative_to(resolved_root)
        if ".git" in relative.parts:
            continue
        metadata = path.lstat()
        if stat.S_ISLNK(metadata.st_mode):
            raise BuildSupportError(
                f"condition inventory rejects symlink: {relative.as_posix()}"
            )
        entry: dict[str, Any] = {
            "path": relative.as_posix(),
            "type": "directory" if stat.S_ISDIR(metadata.st_mode) else "file",
            "mode": f"{stat.S_IMODE(metadata.st_mode):04o}",
        }
        if stat.S_ISREG(metadata.st_mode):
            entry["size"] = metadata.st_size
            entry["sha256"] = _sha256_file(path)
        inventory.append(entry)

    normalized_condition = json.loads(_canonical_json(dict(condition)).decode("utf-8"))
    receipt: dict[str, Any] = {
        "protocol_id": "condition-fingerprint/v1",
        "inventory_protocol_id": "canonical-tree-inventory/v1",
        "condition": normalized_condition,
        "inventory": inventory,
    }
    receipt["sha256"] = hashlib.sha256(_canonical_json(receipt)).hexdigest()
    return receipt
