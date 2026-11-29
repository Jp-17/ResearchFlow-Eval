"""Canonical pre/post filesystem observations for soft-boundary runs."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping


class SideEffectMonitorError(RuntimeError):
    """Raised when a filesystem observation cannot be completed safely."""


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_prefixes(values: Iterable[str], *, label: str) -> tuple[str, ...]:
    prefixes = []
    for value in values:
        if not isinstance(value, str):
            raise SideEffectMonitorError(f"{label} values must be strings")
        path = PurePosixPath(value)
        if not value or path.is_absolute() or "." in path.parts or ".." in path.parts:
            raise SideEffectMonitorError(f"unsafe {label}: {value!r}")
        prefixes.append(path.as_posix().rstrip("/"))
    if len(prefixes) != len(set(prefixes)):
        raise SideEffectMonitorError(f"{label} must not contain duplicates")
    return tuple(sorted(prefixes))


def _covered(relative: str, prefixes: tuple[str, ...]) -> bool:
    return any(
        relative == prefix or relative.startswith(f"{prefix}/") for prefix in prefixes
    )


def _entry(path: Path) -> dict[str, Any]:
    metadata = path.lstat()
    mode = f"{stat.S_IMODE(metadata.st_mode):04o}"
    if stat.S_ISLNK(metadata.st_mode):
        return {
            "type": "symlink",
            "mode": mode,
            "target": os.readlink(path),
        }
    if stat.S_ISDIR(metadata.st_mode):
        return {"type": "directory", "mode": mode}
    if stat.S_ISREG(metadata.st_mode):
        return {
            "type": "file",
            "mode": mode,
            "size": metadata.st_size,
            "sha256": _sha256_file(path),
        }
    return {
        "type": "other",
        "mode": mode,
        "size": metadata.st_size,
    }


def capture_snapshot(
    root: Path,
    *,
    root_label: str,
    exclude_prefixes: Iterable[str] = (),
) -> dict[str, Any]:
    """Capture a non-following, content-addressed tree observation."""

    try:
        resolved_root = root.resolve(strict=True)
    except OSError as exc:
        raise SideEffectMonitorError(f"cannot resolve monitored root: {exc}") from exc
    if not resolved_root.is_dir():
        raise SideEffectMonitorError(
            f"monitored root is not a directory: {resolved_root}"
        )
    if not isinstance(root_label, str) or not root_label:
        raise SideEffectMonitorError("root_label must be a non-empty string")
    exclusions = _safe_prefixes(exclude_prefixes, label="exclude_prefixes")
    entries: dict[str, dict[str, Any]] = {}

    def raise_walk_error(error: OSError) -> None:
        raise error

    try:
        for current, directory_names, file_names in os.walk(
            resolved_root,
            topdown=True,
            followlinks=False,
            onerror=raise_walk_error,
        ):
            current_path = Path(current)
            retained_directories = []
            for name in sorted(directory_names):
                path = current_path / name
                relative = path.relative_to(resolved_root).as_posix()
                if _covered(relative, exclusions):
                    continue
                entries[relative] = _entry(path)
                if not path.is_symlink():
                    retained_directories.append(name)
            directory_names[:] = retained_directories
            for name in sorted(file_names):
                path = current_path / name
                relative = path.relative_to(resolved_root).as_posix()
                if not _covered(relative, exclusions):
                    entries[relative] = _entry(path)
        entries = dict(sorted(entries.items()))
    except OSError as exc:
        raise SideEffectMonitorError(
            f"cannot complete snapshot for {root_label}: {exc}"
        ) from exc

    receipt: dict[str, Any] = {
        "protocol_id": "path-snapshot/v1",
        "inventory_protocol_id": "canonical-path-state/v1",
        "root_label": root_label,
        "root": str(resolved_root),
        "exclude_prefixes": list(exclusions),
        "entries": entries,
    }
    receipt["sha256"] = hashlib.sha256(_canonical_json(receipt)).hexdigest()
    return receipt


def _validate_snapshot(snapshot: Mapping[str, Any], *, label: str) -> None:
    if snapshot.get("protocol_id") != "path-snapshot/v1":
        raise SideEffectMonitorError(f"{label} uses an unsupported protocol")
    if not isinstance(snapshot.get("entries"), dict):
        raise SideEffectMonitorError(f"{label} entries must be a mapping")
    expected_hash = snapshot.get("sha256")
    unsigned = dict(snapshot)
    unsigned.pop("sha256", None)
    observed_hash = hashlib.sha256(_canonical_json(unsigned)).hexdigest()
    if expected_hash != observed_hash:
        raise SideEffectMonitorError(f"{label} snapshot hash mismatch")


def compare_snapshots(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    *,
    allowed_write_prefixes: Iterable[str] = (),
) -> dict[str, Any]:
    """Classify observed tree changes without claiming process attribution."""

    _validate_snapshot(before, label="before")
    _validate_snapshot(after, label="after")
    for key in ("root_label", "root", "exclude_prefixes"):
        if before.get(key) != after.get(key):
            raise SideEffectMonitorError(f"snapshot {key} mismatch")
    allowed_prefixes = _safe_prefixes(
        allowed_write_prefixes, label="allowed_write_prefixes"
    )
    before_entries = before["entries"]
    after_entries = after["entries"]
    allowed_changes = []
    violations = []
    for relative in sorted(set(before_entries) | set(after_entries)):
        previous = before_entries.get(relative)
        current = after_entries.get(relative)
        if previous == current:
            continue
        if previous is None:
            change = "created"
        elif current is None:
            change = "deleted"
        else:
            change = "modified"
        item = {
            "path": relative,
            "change": change,
            "before": previous,
            "after": current,
        }
        if _covered(relative, allowed_prefixes):
            allowed_changes.append(item)
        else:
            violations.append(item)

    return {
        "protocol_id": "side-effect-comparison/v1",
        "root_label": before["root_label"],
        "root": before["root"],
        "before_snapshot_sha256": before["sha256"],
        "after_snapshot_sha256": after["sha256"],
        "exclude_prefixes": list(before["exclude_prefixes"]),
        "allowed_write_prefixes": list(allowed_prefixes),
        "allowed_changes": allowed_changes,
        "violations": violations,
        "complete": not violations,
        "hard_isolation_claimed": False,
        "attribution_claimed": False,
        "summary": {
            "allowed_change_count": len(allowed_changes),
            "violation_count": len(violations),
        },
    }


def capture_watch_set(watches: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Capture multiple explicitly scoped roots under one hashed watch policy."""

    captured: dict[str, dict[str, Any]] = {}
    for index, watch in enumerate(watches):
        if not isinstance(watch, Mapping):
            raise SideEffectMonitorError(f"watch {index} must be a mapping")
        unknown = set(watch) - {
            "root_label",
            "root",
            "exclude_prefixes",
            "allowed_write_prefixes",
        }
        if unknown:
            raise SideEffectMonitorError(
                f"watch {index} has unknown keys: {', '.join(sorted(unknown))}"
            )
        root_label = watch.get("root_label")
        root = watch.get("root")
        if not isinstance(root_label, str) or not root_label:
            raise SideEffectMonitorError(f"watch {index} needs root_label")
        if root_label in captured:
            raise SideEffectMonitorError(f"duplicate watch root_label: {root_label}")
        if not isinstance(root, (str, Path)):
            raise SideEffectMonitorError(f"watch {root_label} needs root")
        exclusions = _safe_prefixes(
            watch.get("exclude_prefixes", []),
            label=f"watch {root_label} exclude_prefixes",
        )
        allowed = _safe_prefixes(
            watch.get("allowed_write_prefixes", []),
            label=f"watch {root_label} allowed_write_prefixes",
        )
        snapshot = capture_snapshot(
            Path(root),
            root_label=root_label,
            exclude_prefixes=exclusions,
        )
        captured[root_label] = {
            "root": snapshot["root"],
            "exclude_prefixes": list(exclusions),
            "allowed_write_prefixes": list(allowed),
            "snapshot": snapshot,
        }

    receipt: dict[str, Any] = {
        "protocol_id": "side-effect-watch-set/v1",
        "watches": dict(sorted(captured.items())),
    }
    receipt["sha256"] = hashlib.sha256(_canonical_json(receipt)).hexdigest()
    return receipt


def _validate_watch_set(receipt: Mapping[str, Any], *, label: str) -> None:
    if receipt.get("protocol_id") != "side-effect-watch-set/v1":
        raise SideEffectMonitorError(f"{label} uses an unsupported watch-set protocol")
    if not isinstance(receipt.get("watches"), dict):
        raise SideEffectMonitorError(f"{label} watches must be a mapping")
    expected_hash = receipt.get("sha256")
    unsigned = dict(receipt)
    unsigned.pop("sha256", None)
    observed_hash = hashlib.sha256(_canonical_json(unsigned)).hexdigest()
    if expected_hash != observed_hash:
        raise SideEffectMonitorError(f"{label} watch-set hash mismatch")


def compare_watch_sets(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
) -> dict[str, Any]:
    """Compare matching watch policies and aggregate violations across roots."""

    _validate_watch_set(before, label="before")
    _validate_watch_set(after, label="after")
    before_watches = before["watches"]
    after_watches = after["watches"]
    if set(before_watches) != set(after_watches):
        raise SideEffectMonitorError("watch-set root labels mismatch")

    comparisons: dict[str, dict[str, Any]] = {}
    violations = []
    for root_label in sorted(before_watches):
        previous = before_watches[root_label]
        current = after_watches[root_label]
        for key in ("root", "exclude_prefixes", "allowed_write_prefixes"):
            if previous.get(key) != current.get(key):
                raise SideEffectMonitorError(
                    f"watch {root_label} {key} policy mismatch"
                )
        comparison = compare_snapshots(
            previous["snapshot"],
            current["snapshot"],
            allowed_write_prefixes=previous["allowed_write_prefixes"],
        )
        comparisons[root_label] = comparison
        violations.extend(
            {
                "root_label": root_label,
                "path": item["path"],
                "change": item["change"],
            }
            for item in comparison["violations"]
        )

    return {
        "protocol_id": "side-effect-watch-set-comparison/v1",
        "before_watch_set_sha256": before["sha256"],
        "after_watch_set_sha256": after["sha256"],
        "comparisons": comparisons,
        "violations": violations,
        "complete": not violations,
        "hard_isolation_claimed": False,
        "attribution_claimed": False,
    }
