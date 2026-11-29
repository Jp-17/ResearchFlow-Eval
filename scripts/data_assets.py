#!/usr/bin/env python3
"""List, verify, or explicitly download the frozen source data assets."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def assets(task):
    if task == "spint":
        manifest = ROOT / "tasks/NRB-PAPER-SPINT-2025/data/raw/dandi_assets.json"
        for row in json.loads(manifest.read_text())["assets"]:
            yield {
                "path": row["dandiset_id"] + "/" + row["path"],
                "url": row["download_url"],
                "bytes": row["size_bytes"],
                "sha256": row["sha256"],
            }
    else:
        manifest = ROOT / "tasks/NRB-PAPER-FITS-2024/data/raw/asset_manifest.json"
        for asset in json.loads(manifest.read_text())["assets"]:
            for row in asset.get("files", [asset]):
                yield {
                    "path": str(
                        Path(row["canonical_payload"]).relative_to("data/nrb-task-t1")
                    ),
                    "url": row.get("url", asset.get("url")),
                    "bytes": row["bytes"],
                    "sha256": row["sha256"],
                }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("list", "verify", "download"))
    p.add_argument("--task", choices=("spint", "fits"), required=True)
    p.add_argument("--root", type=Path)
    args = p.parse_args()
    if args.action != "list" and args.root is None:
        p.error("--root is required for verify/download")
    failed = []
    for row in assets(args.task):
        if args.action == "list":
            print(json.dumps(row))
            continue
        dest = args.root / row["path"]
        if dest.exists():
            ok = (
                dest.is_file()
                and dest.stat().st_size == row["bytes"]
                and sha(dest) == row["sha256"]
            )
            print(row["path"], "verified" if ok else "HASH MISMATCH")
            if not ok:
                failed.append(row["path"])
            continue
        if args.action == "verify":
            failed.append(row["path"])
            print(row["path"], "MISSING")
            continue
        if not row["url"]:
            failed.append(row["path"])
            print(row["path"], "manual acquisition required")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        temporary = dest.with_name(dest.name + ".partial")
        if temporary.exists():
            raise FileExistsError(
                f"Inspect incomplete download before retrying: {temporary}"
            )
        try:
            with (
                urllib.request.urlopen(row["url"], timeout=60) as response,
                temporary.open("xb") as output,
            ):
                shutil.copyfileobj(response, output)
            if (
                temporary.stat().st_size != row["bytes"]
                or sha(temporary) != row["sha256"]
            ):
                raise ValueError(f"Download does not match frozen asset: {row['path']}")
            temporary.rename(dest)
            print(row["path"], "downloaded and verified")
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
    if failed:
        raise SystemExit(
            f"{len(failed)} assets failed verification; existing files were not overwritten."
        )


if __name__ == "__main__":
    main()
