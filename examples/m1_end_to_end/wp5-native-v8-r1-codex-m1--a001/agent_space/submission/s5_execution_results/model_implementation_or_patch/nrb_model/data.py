from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import h5py
import numpy as np


DATA_ROOT = Path("<DATA_ROOT>/NRB-PAPER-001")
SEED = 20260824


@dataclass(frozen=True)
class DatasetSpec:
    dataset_id: str
    root_id: str
    glob_part: str
    train_n: int
    val_n: int
    test_n: int
    target_dim: int


SPECS = {
    "M1": DatasetSpec("M1", "000941", "sub-MonkeyL-held-in-calib", 2, 1, 1, 16),
    "M2": DatasetSpec("M2", "000953", "sub-MonkeyN-held-in-calib", 2, 1, 1, 2),
    "H1": DatasetSpec("H1", "000954", "sub-HumanPitt-held-in-calib", 4, 1, 1, 7),
}


def session_id_from_path(path: Path) -> str:
    stem = path.stem
    if "_ses-" in stem:
        return stem.split("_ses-", 1)[1].replace("_behavior+ecephys", "")
    return stem


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def list_dataset_files(dataset_id: str) -> list[Path]:
    spec = SPECS[dataset_id]
    return sorted((DATA_ROOT / spec.root_id / spec.glob_part).glob("*.nwb"))


def build_split_manifest(path: Path, force: bool = False) -> dict[str, Any]:
    if path.exists() and not force:
        return json.loads(path.read_text())
    rng = np.random.default_rng(SEED)
    manifest: dict[str, Any] = {
        "seed": SEED,
        "evaluation_mode": "local_split",
        "data_root_alias": str(DATA_ROOT),
        "label_access_policy": {
            "calibration": "neural_activity_only",
            "train_behavior": "allowed_for_training",
            "validation_test_behavior": "metrics_and_diagnostics_only",
            "private_evaluation": "not_used",
        },
        "datasets": {},
    }
    for dataset_id, spec in SPECS.items():
        files = list_dataset_files(dataset_id)
        sessions = [{"session_id": session_id_from_path(p), "path": str(p)} for p in files]
        order = list(rng.permutation(len(sessions)))
        train_idx = order[: spec.train_n]
        val_idx = order[spec.train_n : spec.train_n + spec.val_n]
        test_idx = order[spec.train_n + spec.val_n : spec.train_n + spec.val_n + spec.test_n]
        split = {}
        for name, indices in [("train", train_idx), ("validation", val_idx), ("test", test_idx)]:
            split[name] = []
            for i in indices:
                p = Path(sessions[i]["path"])
                split[name].append(
                    {
                        "session_id": sessions[i]["session_id"],
                        "path": str(p),
                        "size_bytes": p.stat().st_size,
                        "sha256": sha256_file(p),
                        "calibration_window_ids": [],
                        "calibration_trial_ids": [],
                    }
                )
        manifest["datasets"][dataset_id] = {
            "source_files_sorted": sessions,
            "split": split,
            "split_counts": {"train": len(train_idx), "validation": len(val_idx), "test": len(test_idx)},
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    return manifest


def _read_time_vector(group: h5py.Group, n: int) -> np.ndarray:
    if "timestamps" in group:
        return group["timestamps"][:].astype(np.float64)
    start = float(group["starting_time"][()])
    step = float(group["starting_time"].attrs.get("rate", 0.02))
    return start + np.arange(n, dtype=np.float64) * step


def _target_and_time(f: h5py.File, dataset_id: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if dataset_id == "M1":
        root = f["acquisition/preprocessed_emg"]
        names = sorted(root.keys())
        y = np.stack([root[name]["data"][:] for name in names], axis=1).astype(np.float32)
        t = root[names[0]]["timestamps"][:].astype(np.float64)
    elif dataset_id == "M2":
        root = f["acquisition/finger_vel"]
        names = sorted(root.keys())
        y = np.stack([root[name]["data"][:] for name in names], axis=1).astype(np.float32)
        t = root[names[0]]["timestamps"][:].astype(np.float64)
    elif dataset_id == "H1":
        g = f["acquisition/OpenLoopKinematicsVelocity"]
        y = g["data"][:].astype(np.float32)
        t = _read_time_vector(g, y.shape[0])
    else:
        raise KeyError(dataset_id)
    mask = f["acquisition/eval_mask/data"][:].astype(bool)
    return y, t, mask


def _bin_spikes(f: h5py.File, timestamps: np.ndarray) -> np.ndarray:
    spike_times = f["units/spike_times"][:].astype(np.float64)
    spike_index = f["units/spike_times_index"][:].astype(np.int64)
    u = len(spike_index)
    dt = float(np.median(np.diff(timestamps)))
    edges = np.empty(len(timestamps) + 1, dtype=np.float64)
    edges[1:-1] = (timestamps[:-1] + timestamps[1:]) / 2.0
    edges[0] = timestamps[0] - dt / 2.0
    edges[-1] = timestamps[-1] + dt / 2.0
    counts = np.zeros((len(timestamps), u), dtype=np.float32)
    start = 0
    for unit_idx, end in enumerate(spike_index):
        unit_spikes = spike_times[start:end]
        counts[:, unit_idx] = np.histogram(unit_spikes, bins=edges)[0].astype(np.float32)
        start = int(end)
    return counts


def load_or_cache_session(dataset_id: str, nwb_path: str | Path, cache_dir: Path) -> dict[str, Any]:
    nwb_path = Path(nwb_path)
    sid = session_id_from_path(nwb_path)
    out = cache_dir / f"{dataset_id}_{sid}.npz"
    if out.exists():
        data = np.load(out, allow_pickle=False)
        return {k: data[k] for k in data.files}
    cache_dir.mkdir(parents=True, exist_ok=True)
    with h5py.File(nwb_path, "r") as f:
        y, t, mask = _target_and_time(f, dataset_id)
        x = _bin_spikes(f, t)
    np.savez_compressed(out, x=x, y=y, t=t, mask=mask.astype(np.uint8))
    return {"x": x, "y": y, "t": t, "mask": mask.astype(np.uint8)}


def unit_calibration_features(x: np.ndarray, cal_windows: int, pca_dim: int = 8) -> np.ndarray:
    cal = x[: max(4, min(cal_windows, len(x)))].astype(np.float32)
    mean = cal.mean(axis=0)
    std = cal.std(axis=0) + 1e-4
    fano = cal.var(axis=0) / (mean + 1e-4)
    zero = (cal <= 0).mean(axis=0)
    z = (cal - mean[None, :]) / std[None, :]
    z = np.nan_to_num(z, copy=False)
    if z.shape[1] == 1:
        corr = np.zeros((1, pca_dim), dtype=np.float32)
    else:
        _, _, vt = np.linalg.svd(z, full_matrices=False)
        comps = vt[:pca_dim]
        for i in range(comps.shape[0]):
            if comps[i].sum() < 0:
                comps[i] *= -1
        corr = np.zeros((z.shape[1], pca_dim), dtype=np.float32)
        for i, comp in enumerate(comps):
            corr[:, i] = comp.astype(np.float32)
    base = np.stack([mean, std, fano, zero], axis=1).astype(np.float32)
    return np.concatenate([base, corr], axis=1)


def make_windows(
    x: np.ndarray,
    y: np.ndarray,
    keep_mask: np.ndarray,
    context: int,
    stride: int,
    max_windows: int | None,
    seed: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    valid = np.flatnonzero(keep_mask.astype(bool))
    valid = valid[valid >= context - 1]
    if stride > 1:
        valid = valid[::stride]
    if max_windows is not None and len(valid) > max_windows:
        rng = np.random.default_rng(seed)
        valid = np.sort(rng.choice(valid, size=max_windows, replace=False))
    xs = np.stack([x[i - context + 1 : i + 1].T for i in valid], axis=0).astype(np.float32)
    ys = y[valid].astype(np.float32)
    return xs, ys, valid.astype(np.int64)


def standardize_targets(train_y: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    y = np.concatenate(train_y, axis=0)
    return y.mean(axis=0).astype(np.float32), (y.std(axis=0) + 1e-6).astype(np.float32)

