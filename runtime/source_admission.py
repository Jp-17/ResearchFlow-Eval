"""Fail-closed admission of frozen third-party source snapshots."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path, PurePosixPath
from typing import Any, Iterable


class SourceAdmissionError(RuntimeError):
    """Raised when a source snapshot does not satisfy its frozen manifest."""


def _git(source_root: Path, *args: str) -> bytes:
    try:
        completed = subprocess.run(
            ["git", "-C", str(source_root), *args],
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", b"")
        if isinstance(detail, bytes):
            detail = detail.decode("utf-8", errors="replace")
        raise SourceAdmissionError(
            f"git {' '.join(args)} failed: {str(detail).strip() or exc}"
        ) from exc
    return completed.stdout


def _canonical_sha256(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _normalize_relative_paths(values: Iterable[str], *, label: str) -> list[str]:
    normalized: list[str] = []
    for raw in values:
        path = PurePosixPath(raw)
        if not raw or path.is_absolute() or ".." in path.parts or "." in path.parts:
            raise SourceAdmissionError(f"unsafe {label} path: {raw!r}")
        value = path.as_posix().rstrip("/")
        if value in normalized:
            raise SourceAdmissionError(f"duplicate {label} path: {value}")
        normalized.append(value)
    normalized.sort()
    return normalized


def _tree_inventory(source_root: Path) -> list[dict[str, str]]:
    raw = _git(source_root, "ls-tree", "-r", "-z", "HEAD")
    inventory: list[dict[str, str]] = []
    for record in raw.split(b"\0"):
        if not record:
            continue
        metadata, raw_path = record.split(b"\t", 1)
        mode, object_type, object_id = metadata.decode("ascii").split(" ")
        inventory.append(
            {
                "path": raw_path.decode("utf-8", errors="surrogateescape"),
                "mode": mode,
                "object_type": object_type,
                "object_id": object_id,
            }
        )
    return sorted(inventory, key=lambda item: item["path"])


def _is_selected(path: str, selection: str) -> bool:
    return path == selection or path.startswith(f"{selection}/")


def admit_source_snapshot(
    source_root: Path,
    *,
    expected_commit: str,
    selected_paths: Iterable[str],
    allowed_executables: Iterable[str] = (),
) -> dict[str, Any]:
    """Verify and fingerprint one exact, clean Git checkout.

    Hashes are derived from canonical Git object inventories, so they do not
    depend on checkout timestamps or local cache paths.
    """

    source_root = source_root.resolve(strict=True)
    if not source_root.is_dir():
        raise SourceAdmissionError(f"source root is not a directory: {source_root}")

    snapshot = None
    if (source_root / ".rfe-source.json").is_file():
        from runtime.vendored_source import load_snapshot

        try:
            snapshot = load_snapshot(source_root, expected_commit)
        except (OSError, ValueError, KeyError) as exc:
            raise SourceAdmissionError(str(exc)) from exc
    head = (
        snapshot["commit"]
        if snapshot
        else _git(source_root, "rev-parse", "HEAD").decode("ascii").strip()
    )
    if head != expected_commit:
        raise SourceAdmissionError(
            f"HEAD mismatch: expected {expected_commit}, observed {head}"
        )
    dirty = (
        ""
        if snapshot
        else _git(
            source_root,
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
        ).decode("utf-8", errors="replace")
    )
    if dirty:
        raise SourceAdmissionError("source checkout is dirty")

    selections = _normalize_relative_paths(selected_paths, label="selected")
    executables = set(
        _normalize_relative_paths(allowed_executables, label="allowed executable")
    )
    for index, parent in enumerate(selections):
        for child in selections[index + 1 :]:
            if _is_selected(child, parent):
                raise SourceAdmissionError(
                    f"selected path overlap: {parent!r} contains {child!r}"
                )

    full_inventory = snapshot["inventory"] if snapshot else _tree_inventory(source_root)
    selected_inventory = [
        item
        for item in full_inventory
        if any(_is_selected(item["path"], selection) for selection in selections)
    ]
    for selection in selections:
        if not any(_is_selected(item["path"], selection) for item in full_inventory):
            raise SourceAdmissionError(f"selected path is not tracked: {selection}")

    if snapshot:
        from runtime.vendored_source import verify_paths

        try:
            verify_paths(
                source_root, snapshot, [row["path"] for row in selected_inventory]
            )
        except (OSError, ValueError, KeyError) as exc:
            raise SourceAdmissionError(str(exc)) from exc
    selected_executables: set[str] = set()
    for item in selected_inventory:
        if item["mode"] == "120000":
            raise SourceAdmissionError(
                f"selected closure contains symlink: {item['path']}"
            )
        if item["mode"] == "160000" or item["object_type"] == "commit":
            raise SourceAdmissionError(
                f"selected closure contains submodule: {item['path']}"
            )
        if item["object_type"] != "blob" or item["mode"] not in {"100644", "100755"}:
            raise SourceAdmissionError(
                f"selected closure contains unsupported object: {item['path']}"
            )
        if item["mode"] == "100755":
            selected_executables.add(item["path"])
            if item["path"] not in executables:
                raise SourceAdmissionError(
                    f"selected closure contains undeclared executable: {item['path']}"
                )

    unused_executables = executables - selected_executables
    if unused_executables:
        raise SourceAdmissionError(
            "allowed executable is absent or not executable: "
            + ", ".join(sorted(unused_executables))
        )

    return {
        "protocol_id": "source-admission/v1",
        "commit": head,
        "source_tree_sha256": _canonical_sha256(full_inventory),
        "dependency_closure_sha256": _canonical_sha256(selected_inventory),
        "selected_paths": selections,
        "allowed_executables": sorted(executables),
        "selected_inventory": selected_inventory,
    }
