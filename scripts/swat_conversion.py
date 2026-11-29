import csv
import itertools
import json
import hashlib
from pathlib import Path

import numpy as np


def require(condition, message):
    if not condition:
        raise ValueError(message)


def convert(
    source, array_path, expected_rows, split, label_path=None, expected_header=None
):
    """Validate every row and convert storage format while preserving float64 values, row order, and channels."""
    features = np.lib.format.open_memmap(
        array_path, mode="w+", dtype="float64", shape=(expected_rows, 51)
    )
    labels = (
        np.lib.format.open_memmap(
            label_path, mode="w+", dtype="int8", shape=(expected_rows, 1)
        )
        if label_path is not None
        else None
    )
    counts = np.zeros(2, dtype=np.int64)
    offset = 0
    with source.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f, strict=True)
        header = next(reader)
        require(
            len(header) == 52 and header[-1] == "Normal/Attack",
            "应为 51 特征及末列 Normal/Attack",
        )
        require(len({x.strip() for x in header[:-1]}) == 51, "特征名为空或重复")
        require(all(x.strip() for x in header[:-1]), "特征名为空")
        if expected_header is not None:
            require(header == expected_header, "训练和测试特征名称或顺序不同")
        while rows := list(itertools.islice(reader, 8192)):
            for i, row in enumerate(rows):
                require(len(row) == 52, f"第 {offset + i + 2} 行列宽不是 52")
            require(offset + len(rows) <= expected_rows, "实际行数超过预期")
            values = np.asarray(rows, dtype=np.float64)
            require(np.isfinite(values).all(), f"第 {offset + 2} 行起的块含非有限数值")
            y = values[:, -1]
            require(np.isin(y, [0, 1]).all(), f"第 {offset + 2} 行起的块含非二元标签")
            counts += np.bincount(y.astype(np.int8), minlength=2)
            features[offset : offset + len(rows)] = values[:, :-1]
            if labels is not None:
                labels[offset : offset + len(rows), 0] = y
            offset += len(rows)
    require(offset == expected_rows, f"行数不符：{offset} != {expected_rows}")
    require(
        counts[1] == 0 if split == "train" else bool((counts > 0).all()),
        f"{split} 标签分布不符：{counts.tolist()}",
    )
    features.flush()
    if labels is not None:
        labels.flush()
    del features, labels

    # Re-read the full CSV with an independent parser and compare it with the saved NPY to detect write, column, or label errors.
    original = np.loadtxt(
        source,
        delimiter=",",
        skiprows=1,
        dtype=np.float64,
        ndmin=2,
        encoding="utf-8-sig",
    )
    restored = np.load(array_path, mmap_mode="r", allow_pickle=False)
    require(np.array_equal(original[:, :-1], restored), "NPY 特征与 CSV 不完全相等")
    if label_path is not None:
        restored_labels = np.load(label_path, mmap_mode="r", allow_pickle=False)
        require(
            np.array_equal(original[:, -1:], restored_labels), "NPY 标签未逐行对应 CSV"
        )
    return {
        "row_count": offset,
        "column_count": 52,
        "feature_count": 51,
        "header": header,
        "feature_dtype": "float64",
        "label_counts": {"0": int(counts[0]), "1": int(counts[1])},
        "finite_values": True,
        "binary_labels": True,
        "csv_npy_full_equality": True,
    }


def prepare_swat(root, manifest):
    asset = next(
        a for a in json.loads(manifest.read_text())["assets"] if a["dataset"] == "SWaT"
    )
    target = root / "derived/anomaly/SWAT"
    target.mkdir(parents=True, exist_ok=True)
    header = None
    for row in asset["files"]:
        source = root / Path(row["canonical_payload"]).relative_to("data/nrb-task-t1")
        require(
            source.stat().st_size == row["bytes"]
            and hashlib.sha256(source.read_bytes()).hexdigest() == row["sha256"],
            "SWaT raw checksum mismatch",
        )
        split = "train" if "train" in source.name.lower() else "test"
        result = target / ("SWAT_" + split + ".npy")
        label = target / "SWAT_test_label.npy" if split == "test" else None
        if result.exists() and (label is None or label.exists()):
            continue
        if result.exists() or label is not None and label.exists():
            raise FileExistsError("Incomplete SWaT conversion; inspect existing arrays")
        checks = convert(
            source, result, 495000 if split == "train" else 449919, split, label, header
        )
        header = checks["header"]
    for row in asset["derived_files"]:
        p = root / Path(row["canonical_payload"]).relative_to("data/nrb-task-t1")
        require(
            p.stat().st_size == row["bytes"]
            and hashlib.sha256(p.read_bytes()).hexdigest() == row["sha256"],
            "SWaT derived checksum mismatch",
        )
