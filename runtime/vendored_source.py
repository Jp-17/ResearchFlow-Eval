"""Verify exported upstream files against their original Git object inventory."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath


def load_snapshot(root: Path, expected_commit: str) -> dict:
    root = root.resolve(strict=True)
    manifest = root / ".rfe-source.json"
    if manifest.is_symlink():
        raise ValueError("Source manifest must be a regular file")
    value = json.loads(manifest.read_text())
    if (
        value.get("protocol_id") != "researchflow-vendored-source/v1"
        or value["commit"] != expected_commit
    ):
        raise ValueError("Vendored source identity mismatch")
    inventory = value["inventory"]
    paths = [r["path"] for r in inventory]
    if len(paths) != len(set(paths)) or paths != sorted(paths):
        raise ValueError("Invalid upstream inventory order or duplicate path")
    for row in inventory:
        relative = PurePosixPath(row["path"])
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise ValueError("Unsafe upstream inventory path")
    if inventory_tree(inventory) != value["tree"]:
        raise ValueError("Upstream inventory does not match the recorded Git tree")
    return value


def verify_paths(root: Path, snapshot: dict, selected: list[str]) -> None:
    root = root.resolve(strict=True)
    wanted = set(selected)
    rows = {r["path"]: r for r in snapshot["inventory"]}
    if wanted - rows.keys():
        raise ValueError("Requested source path is absent from upstream inventory")
    for relative in sorted(wanted):
        row = rows[relative]
        path = root / relative
        if (
            path.is_symlink()
            or not path.is_file()
            or root not in path.resolve().parents
        ):
            raise ValueError(f"Missing or unsafe source file: {relative}")
        data = path.read_bytes()
        actual = hashlib.sha1(
            b"blob " + str(len(data)).encode("ascii") + b"\0" + data
        ).hexdigest()
        mode = "100755" if path.stat().st_mode & 0o111 else "100644"
        if (
            row["object_type"] != "blob"
            or actual != row["object_id"]
            or mode != row["mode"]
        ):
            raise ValueError(
                f"Upstream source bytes or executable mode changed: {relative}"
            )


def verify_snapshot(
    root: Path, expected_commit: str, expected_tree: str | None = None
) -> dict:
    snapshot = load_snapshot(root, expected_commit)
    if expected_tree and snapshot["tree"] != expected_tree:
        raise ValueError("Upstream tree identity mismatch")
    verify_paths(root, snapshot, snapshot["published_paths"])
    actual = {
        str(p.relative_to(root))
        for p in root.rglob("*")
        if p.is_file() and p.name != ".rfe-source.json"
    }
    # Installed dependencies belong outside the immutable source snapshot.
    if actual != set(snapshot["published_paths"]):
        raise ValueError("Unexpected or missing files in the vendored source snapshot")
    return snapshot


def inventory_tree(inventory: list[dict]) -> str:
    """Reconstruct Git trees from the complete original inventory, including exclusions."""
    root = {}
    for row in inventory:
        current = root
        parts = PurePosixPath(row["path"]).parts
        for name in parts[:-1]:
            current = current.setdefault(name, {})
            if not isinstance(current, dict):
                raise ValueError("Conflicting upstream inventory paths")
        if parts[-1] in current:
            raise ValueError("Conflicting upstream inventory paths")
        current[parts[-1]] = (row["mode"], row["object_id"])

    def digest(entries):
        records = []
        for name, entry in entries.items():
            directory = isinstance(entry, dict)
            mode, oid = ("40000", digest(entry)) if directory else entry
            if (
                mode not in {"40000", "100644", "100755", "120000", "160000"}
                or len(oid) != 40
            ):
                raise ValueError("Invalid Git inventory object")
            raw_name = name.encode("utf-8")
            records.append(
                (
                    raw_name + (b"/" if directory else b""),
                    mode.encode() + b" " + raw_name + b"\0" + bytes.fromhex(oid),
                )
            )
        data = b"".join(row for _, row in sorted(records))
        return hashlib.sha1(
            b"tree " + str(len(data)).encode() + b"\0" + data
        ).hexdigest()

    return digest(root)
