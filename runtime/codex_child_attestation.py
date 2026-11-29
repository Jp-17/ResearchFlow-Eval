"""Extract child model attestation from an isolated Codex state database.

The database is opened read-only. This module deliberately reports only fields
observed in Codex-owned state; requested model arguments or agent prose are not
accepted as host attestation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any


PROTOCOL_ID = "codex-child-thread-state-evidence/v1"
THREAD_COLUMNS = (
    "id",
    "rollout_path",
    "created_at",
    "updated_at",
    "model_provider",
    "model",
    "reasoning_effort",
    "thread_source",
    "agent_nickname",
    "agent_role",
)


class ChildAttestationError(RuntimeError):
    """Raised when state cannot prove the requested parent-child relation."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_child_attestation(
    state_database: Path,
    parent_thread_id: str,
    child_thread_id: str,
) -> dict[str, Any]:
    """Return a versioned receipt for one exact Codex spawn edge."""

    database = state_database.resolve()
    if not database.is_file():
        raise ChildAttestationError(f"state database does not exist: {database}")

    uri = f"file:{database.as_posix()}?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True)
        connection.row_factory = sqlite3.Row
        placeholders = ", ".join(THREAD_COLUMNS)
        rows = connection.execute(
            f"SELECT {placeholders} FROM threads WHERE id IN (?, ?) ORDER BY id",  # noqa: S608
            (parent_thread_id, child_thread_id),
        ).fetchall()
        edges = connection.execute(
            """SELECT parent_thread_id, child_thread_id, status
               FROM thread_spawn_edges
               WHERE parent_thread_id = ? AND child_thread_id = ?""",
            (parent_thread_id, child_thread_id),
        ).fetchall()
    except sqlite3.Error as exc:
        raise ChildAttestationError(
            f"cannot query Codex state database: {exc}"
        ) from exc
    finally:
        if "connection" in locals():
            connection.close()

    by_id = {row["id"]: dict(row) for row in rows}
    missing = [
        identifier
        for identifier in (parent_thread_id, child_thread_id)
        if identifier not in by_id
    ]
    if missing:
        raise ChildAttestationError(f"missing thread rows: {', '.join(missing)}")
    if len(edges) != 1:
        raise ChildAttestationError(
            "exactly one matching parent-child spawn edge is required"
        )

    parent = by_id[parent_thread_id]
    child = by_id[child_thread_id]
    if child.get("thread_source") != "subagent":
        raise ChildAttestationError("child thread is not recorded as a subagent")
    for role, row in (("parent", parent), ("child", child)):
        for field in ("model_provider", "model", "reasoning_effort"):
            if not row.get(field):
                raise ChildAttestationError(f"{role} thread omits {field}")

    return {
        "protocol_id": PROTOCOL_ID,
        "query_table": "threads + thread_spawn_edges",
        "source_database_sha256": _sha256(database),
        "threads": [parent, child],
        "spawn_edges": [dict(edges[0])],
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-database", type=Path, required=True)
    parser.add_argument("--parent-thread-id", required=True)
    parser.add_argument("--child-thread-id", required=True)
    parser.add_argument("--output", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        receipt = extract_child_attestation(
            args.state_database,
            args.parent_thread_id,
            args.child_thread_id,
        )
    except ChildAttestationError as exc:
        print(f"attestation failed: {exc}")
        return 1
    rendered = json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
