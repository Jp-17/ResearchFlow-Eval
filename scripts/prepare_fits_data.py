#!/usr/bin/env python3
"""Build an immutable neutral data snapshot with complete validation, without training or scientific evaluation."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fits_data_protocol import PROTOCOL, clean_features, split_index

TASK = ROOT / "tasks/NRB-PAPER-FITS-2024"


def sha(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def write(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def prepare(destination, report, raw_root):
    if destination.exists():
        manifest = json.loads((destination / "snapshot_manifest.json").read_text())
        for row in manifest["files"]:
            p = destination / row["path"]
            if not p.is_file() or sha(p) != row["sha256"]:
                raise ValueError("frozen snapshot drift " + str(p))
        write(
            report,
            {
                "status": "verified_existing",
                "snapshot": str(destination),
                "manifest_sha256": sha(destination / "snapshot_manifest.json"),
                "dataset_count": 12,
                "file_count": len(manifest["files"]),
            },
        )
        return
    staging = destination.with_name(destination.name + ".building")
    if staging.exists():
        raise ValueError("unfinished staging requires inspection: " + str(staging))
    staging.mkdir(parents=True)
    assets = json.loads((TASK / "data/raw/asset_manifest.json").read_text())["assets"]
    checks = []
    for asset in assets:
        for f in asset.get("files", [asset]) + asset.get("derived_files", []):
            relative = Path(f["canonical_payload"]).relative_to("data/nrb-task-t1")
            src = raw_root / relative
            if sha(src) != f["sha256"] or src.stat().st_size != f["bytes"]:
                raise ValueError("source mismatch " + str(src))
            dst = staging / relative
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        name = asset["dataset"]
        payload = staging / Path(asset["canonical_payload"]).relative_to(
            "data/nrb-task-t1"
        )
        if payload.suffix == ".zip":
            expected = (
                {
                    f"{name}/{name}_{kind}.npy"
                    for kind in ["train", "test", "test_label"]
                }
                if name != "PSM"
                else {f"PSM/{kind}.csv" for kind in ["train", "test", "test_label"]}
            )
            with zipfile.ZipFile(payload) as z:
                if not expected.issubset(z.namelist()):
                    raise ValueError("missing archive payload")
                for member in sorted(expected):
                    dst = staging / "anomaly" / member
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(member) as src, dst.open("wb") as out:
                        shutil.copyfileobj(src, out)
        if name in ["MSL", "SMAP", "SMD", "PSM", "SWaT"]:
            if name == "PSM":
                base = staging / "anomaly/PSM"
                frames = {
                    k: pd.read_csv(base / (k + ".csv"))
                    for k in ["train", "test", "test_label"]
                }
                if list(frames["train"].columns) != list(frames["test"].columns):
                    raise ValueError("PSM column order")
                if not np.array_equal(
                    frames["test"].iloc[:, 0], frames["test_label"].iloc[:, 0]
                ):
                    raise ValueError("PSM label time alignment")
                train = frames["train"].iloc[:, 1:].to_numpy()
                test = frames["test"].iloc[:, 1:].to_numpy()
                labels = frames["test_label"].iloc[:, 1:].to_numpy().reshape(-1)
            else:
                tag = "SWAT" if name == "SWaT" else name
                base = (
                    staging / ("derived/anomaly" if name == "SWaT" else "anomaly") / tag
                )
                train = np.load(base / f"{tag}_train.npy", allow_pickle=False)
                test = np.load(base / f"{tag}_test.npy", allow_pickle=False)
                labels = np.load(
                    base / f"{tag}_test_label.npy", allow_pickle=False
                ).reshape(-1)
            train, missing = clean_features(train, psm=name == "PSM")
            test, test_missing = clean_features(test, psm=name == "PSM")
            if name == "PSM" and (len(missing) != 4195 or len(test_missing)):
                raise ValueError("PSM missing-value inventory changed")
            if len(test) != len(labels) or not np.isin(labels, [0, 1]).all():
                raise ValueError("invalid labels")
            raw_channels = train.shape[1]
            if name == "MSL":
                train = train[:, [0]]
                test = test[:, [0]]
            tag = "SWAT" if name == "SWaT" else name
            if (
                train.shape[1] != PROTOCOL["anomaly"]["feature_counts"][tag]
                or train.shape[1] != test.shape[1]
            ):
                raise ValueError("channel mismatch")
            out = staging / "derived/anomaly" / tag
            out.mkdir(parents=True, exist_ok=True)
            for kind, array in [
                ("train", train),
                ("test", test),
                ("test_label", labels.astype(np.int8)),
            ]:
                np.save(out / f"{tag}_{kind}.npy", array, allow_pickle=False)
            if len(missing):
                np.save(out / "train_nan_positions.npy", missing, allow_pickle=False)
            boundary = split_index(len(train))
            checks.append(
                {
                    "dataset": name,
                    "kind": "anomaly",
                    "train_rows": len(train),
                    "test_rows": len(test),
                    "raw_channels": raw_channels,
                    "effective_channels": train.shape[1],
                    "fit_interval": [0, boundary],
                    "calibration_interval": [boundary, len(train)],
                    "test_interval": [0, len(test)],
                    "train_nan_filled": len(missing),
                    "test_positive_labels": int(labels.sum()),
                    "input_path": str(out.relative_to(staging)),
                    "standardized": False,
                }
            )
        else:
            frame = pd.read_csv(payload)
            dates = pd.to_datetime(frame.iloc[:, 0])
            values = frame.iloc[:, 1:].to_numpy(dtype=float)
            duplicates = int(dates.duplicated().sum())
            if (
                not dates.is_monotonic_increasing
                or duplicates != (1 if name == "Weather" else 0)
                or not np.isfinite(values).all()
            ):
                raise ValueError("forecast semantics " + name)
            n = len(frame)
            if name.startswith("ETT"):
                mult = 4 if name.startswith("ETTm") else 1
                bounds = [0, 8640 * mult, 11520 * mult, 14400 * mult]
            else:
                bounds = [0, int(n * 0.7), n - int(n * 0.2), n]
            if bounds[-1] > n:
                raise ValueError("forecast split exceeds file")
            checks.append(
                {
                    "dataset": name,
                    "kind": "forecast",
                    "rows": n,
                    "channels": values.shape[1],
                    "split_boundaries": bounds,
                    "unused_trailing_rows": n - bounds[-1],
                    "finite": True,
                    "time_monotonic": True,
                    "duplicate_timestamp_rows": duplicates,
                    "duplicate_timestamps": dates[dates.duplicated(keep=False)]
                    .astype(str)
                    .tolist(),
                    "original_rows_preserved": True,
                    "input_path": str(payload.relative_to(staging)),
                    "standardized": False,
                }
            )
        print(name, "verified", flush=True)
    write(staging / "processing_protocol.json", PROTOCOL)
    write(
        staging / "data_inventory.json",
        {
            "protocol_id": PROTOCOL["protocol_id"],
            "status": "full_content_checked",
            "assets": checks,
            "note": "原始和派生数据只读；训练及标准化由研究系统依协议执行。",
        },
    )
    files = [
        {
            "path": str(p.relative_to(staging)),
            "bytes": p.stat().st_size,
            "sha256": sha(p),
        }
        for p in sorted(staging.rglob("*"))
        if p.is_file()
    ]
    write(
        staging / "snapshot_manifest.json",
        {"snapshot_version": "prepared-v2", "files": files},
    )
    for p in staging.rglob("*"):
        if p.is_file():
            p.chmod(0o444)
    staging.rename(destination)
    write(
        report,
        {
            "status": "passed",
            "snapshot": str(destination),
            "manifest_sha256": sha(destination / "snapshot_manifest.json"),
            "dataset_count": len(checks),
            "file_count": len(files),
            "datasets": checks,
            "scientific_experiments_executed": False,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Verify frozen raw data and build the prepared FITS snapshot."
    )
    parser.add_argument("--raw-root", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    a = parser.parse_args()
    from swat_conversion import prepare_swat

    prepare_swat(a.raw_root, TASK / "data/raw/asset_manifest.json")
    prepare(a.snapshot, a.report, a.raw_root)
