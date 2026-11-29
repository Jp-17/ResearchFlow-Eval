from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import h5py
import numpy as np

from .utils import DATA_ROOT, SUBMISSION, WORK, ensure_dirs, now_iso, sha256_file, write_json


TASKS = {
    "M1": {"dandi": "000941", "behavior": "emg", "train": 2, "val": 1, "test": 1},
    "M2": {"dandi": "000953", "behavior": "finger_vel", "train": 2, "val": 1, "test": 1},
    "H1": {"dandi": "000954", "behavior": "open_loop_velocity", "train": 4, "val": 1, "test": 1},
}


@dataclass
class SessionRecord:
    task: str
    session_id: str
    calib_files: list[Path]
    minival_files: list[Path]


def _decode(x: Any) -> str:
    return x.decode() if isinstance(x, (bytes, np.bytes_)) else str(x)


def _logical_session_id(task: str, file_path: Path, identifier: str) -> str:
    if task == "M1":
        m = re.search(r"ses-(\d{8})", file_path.name)
        return f"M1-{m.group(1)}"
    if task == "M2":
        m = re.search(r"ses-(\d{4}-\d{2}-\d{2})", file_path.name)
        return f"M2-{m.group(1)}"
    if task == "H1":
        m = re.search(r"ses-(\d{8})T", file_path.name)
        return f"H1-{m.group(1)}"
    raise KeyError(task)


def discover_sessions() -> dict[str, list[SessionRecord]]:
    sessions: dict[str, dict[str, dict[str, list[Path]]]] = {k: {} for k in TASKS}
    for task, spec in TASKS.items():
        root = DATA_ROOT / spec["dandi"]
        for split_name in ["held-in-calib", "held-in-minival"]:
            for p in sorted(root.glob(f"*{split_name}/*.nwb")):
                with h5py.File(p, "r") as f:
                    identifier = _decode(f["identifier"][()])
                sid = _logical_session_id(task, p, identifier)
                sessions[task].setdefault(sid, {"calib": [], "minival": []})
                if split_name.endswith("calib"):
                    sessions[task][sid]["calib"].append(p)
                else:
                    sessions[task][sid]["minival"].append(p)
    out: dict[str, list[SessionRecord]] = {}
    for task, by_sid in sessions.items():
        out[task] = [
            SessionRecord(task, sid, sorted(v["calib"]), sorted(v["minival"]))
            for sid, v in sorted(by_sid.items())
            if v["calib"] and v["minival"]
        ]
    return out


def make_split_manifest(seed: int = 20260824, force: bool = False) -> dict[str, Any]:
    ensure_dirs()
    path = SUBMISSION / "intermediate_results" / "splits" / "split_manifest.json"
    if path.exists() and not force:
        import json

        return json.loads(path.read_text())
    discovered = discover_sessions()
    manifest: dict[str, Any] = {
        "created_at": now_iso(),
        "seed": seed,
        "evaluation_mode": "local_split",
        "label_access_policy": {
            "train": "behavior labels used for supervised model fitting",
            "validation": "calibration identity uses neural activity only; behavior labels only for metrics/diagnostics",
            "test": "calibration identity uses neural activity only; behavior labels only for metrics/diagnostics; every access logged",
        },
        "tasks": {},
    }
    rng = np.random.default_rng(seed)
    for task, recs in discovered.items():
        sorted_ids = [r.session_id for r in recs]
        order = list(rng.permutation(sorted_ids))
        spec = TASKS[task]
        expected = spec["train"] + spec["val"] + spec["test"]
        if len(order) < expected:
            raise RuntimeError(f"{task} has {len(order)} sessions, expected {expected}")
        selected = order[:expected]
        train = selected[: spec["train"]]
        val = selected[spec["train"] : spec["train"] + spec["val"]]
        test = selected[spec["train"] + spec["val"] : expected]
        rec_by_id = {r.session_id: r for r in recs}
        assets = []
        for sid in selected:
            rec = rec_by_id[sid]
            for role, files in [("calib", rec.calib_files), ("minival", rec.minival_files)]:
                for p in files:
                    assets.append(
                        {
                            "session_id": sid,
                            "role": role,
                            "path": str(p),
                            "size_bytes": p.stat().st_size,
                            "sha256": sha256_file(p),
                        }
                    )
        manifest["tasks"][task] = {
            "all_stable_session_ids": sorted_ids,
            "rng_selected_session_ids": selected,
            "split": {"train": train, "validation": val, "test": test},
            "assets": assets,
            "calibration_trial_ids": {},
        }
    write_json(path, manifest)
    write_json(WORK / "cache" / "split_manifest.json", manifest)
    return manifest


def _behavior_and_times(f: h5py.File, task: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if task == "M1":
        names = sorted(f["acquisition/preprocessed_emg"].keys())
        y = np.stack([f[f"acquisition/preprocessed_emg/{name}/data"][:] for name in names], axis=1).astype(np.float32)
        t = f[f"acquisition/preprocessed_emg/{names[0]}/timestamps"][:].astype(np.float64)
    elif task == "M2":
        y = np.stack(
            [f["acquisition/finger_vel/index/data"][:], f["acquisition/finger_vel/mrs/data"][:]], axis=1
        ).astype(np.float32)
        t = f["acquisition/finger_vel/index/timestamps"][:].astype(np.float64)
    elif task == "H1":
        y = f["acquisition/OpenLoopKinematicsVelocity/data"][:].astype(np.float32)
        start = float(f["acquisition/OpenLoopKinematicsVelocity/starting_time"][()])
        period = float(f["acquisition/OpenLoopKinematicsVelocity/starting_time"].attrs["rate"])
        t = start + np.arange(y.shape[0], dtype=np.float64) * period
    else:
        raise KeyError(task)
    mask = f["acquisition/eval_mask/data"][:].astype(bool)
    # FALCON payloads use eval_mask true values as usable timesteps across the
    # three task families. H1 carries a conflicting description string, but its
    # true region is the high-variance behavioral interval and matches M1/M2 use.
    return y, t, mask


def _bin_spikes(f: h5py.File, times: np.ndarray) -> np.ndarray:
    n_units = len(f["units/id"])
    dt = float(np.median(np.diff(times))) if len(times) > 1 else 0.02
    edges = np.concatenate([[times[0] - dt / 2.0], (times[:-1] + times[1:]) / 2.0, [times[-1] + dt / 2.0]])
    spike_times = f["units/spike_times"]
    idx = f["units/spike_times_index"][:]
    prev = 0
    x = np.zeros((len(times), n_units), dtype=np.float32)
    for unit in range(n_units):
        stop = int(idx[unit])
        counts, _ = np.histogram(spike_times[prev:stop], bins=edges)
        x[:, unit] = counts.astype(np.float32)
        prev = stop
    return x


def _load_file(task: str, path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    with h5py.File(path, "r") as f:
        y, t, mask = _behavior_and_times(f, task)
        x = _bin_spikes(f, t)
    valid = np.isfinite(y).all(axis=1)
    y = np.nan_to_num(y, copy=False)
    mask = mask & valid
    return x, y, mask


def cache_session(task: str, session_id: str, role: str, files: list[Path], force: bool = False) -> Path:
    out = WORK / "cache" / f"{task}_{session_id}_{role}.npz"
    if out.exists() and not force:
        return out
    xs, ys, masks, file_refs = [], [], [], []
    for p in files:
        x, y, m = _load_file(task, p)
        xs.append(x)
        ys.append(y)
        masks.append(m)
        file_refs.extend([p.name] * len(m))
    x_all = np.concatenate(xs, axis=0)
    y_all = np.concatenate(ys, axis=0)
    m_all = np.concatenate(masks, axis=0)
    np.savez_compressed(out, spikes=x_all, behavior=y_all, eval_mask=m_all, file_refs=np.array(file_refs, dtype=object))
    return out


def prepare_cache(force: bool = False) -> dict[str, Any]:
    manifest = make_split_manifest(force=force)
    discovered = discover_sessions()
    recs = {task: {r.session_id: r for r in rows} for task, rows in discovered.items()}
    cache_index: dict[str, Any] = {"created_at": now_iso(), "sessions": {}}
    for task, info in manifest["tasks"].items():
        cache_index["sessions"][task] = {}
        selected = info["rng_selected_session_ids"]
        for sid in selected:
            rec = recs[task][sid]
            calib_path = cache_session(task, sid, "calib", rec.calib_files, force=force)
            eval_path = cache_session(task, sid, "minival", rec.minival_files, force=force)
            calib = np.load(calib_path, allow_pickle=True)
            eval_np = np.load(eval_path, allow_pickle=True)
            cache_index["sessions"][task][sid] = {
                "calib_cache": str(calib_path),
                "eval_cache": str(eval_path),
                "n_units": int(calib["spikes"].shape[1]),
                "behavior_dim": int(calib["behavior"].shape[1]),
                "calib_timesteps": int(calib["spikes"].shape[0]),
                "eval_timesteps": int(eval_np["spikes"].shape[0]),
                "calib_valid_timesteps": int(calib["eval_mask"].sum()),
                "eval_valid_timesteps": int(eval_np["eval_mask"].sum()),
            }
            valid_idx = np.flatnonzero(calib["eval_mask"])
            shots = valid_idx[: min(64, len(valid_idx))].astype(int).tolist()
            manifest["tasks"][task]["calibration_trial_ids"][sid] = shots
    write_json(SUBMISSION / "intermediate_results" / "splits" / "cache_index.json", cache_index)
    write_json(SUBMISSION / "intermediate_results" / "splits" / "split_manifest.json", manifest)
    write_json(WORK / "cache" / "cache_index.json", cache_index)
    write_json(WORK / "cache" / "split_manifest.json", manifest)
    return cache_index


def load_cached(task: str, session_id: str, role: str) -> dict[str, np.ndarray]:
    path = WORK / "cache" / f"{task}_{session_id}_{role}.npz"
    if not path.exists():
        prepare_cache()
    z = np.load(path, allow_pickle=True)
    return {"spikes": z["spikes"], "behavior": z["behavior"], "eval_mask": z["eval_mask"]}


def valid_window_indices(mask: np.ndarray, window: int, max_count: int | None = None, seed: int = 0) -> np.ndarray:
    idx = np.flatnonzero(mask)
    idx = idx[idx >= window - 1]
    if max_count is not None and len(idx) > max_count:
        rng = np.random.default_rng(seed)
        idx = np.sort(rng.choice(idx, size=max_count, replace=False))
    return idx.astype(np.int64)


def make_windows(spikes: np.ndarray, behavior: np.ndarray, mask: np.ndarray, window: int, indices: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    x = np.empty((len(indices), spikes.shape[1], window), dtype=np.float32)
    for j, t in enumerate(indices):
        x[j] = spikes[t - window + 1 : t + 1].T
    y = behavior[indices].astype(np.float32)
    return x, y


def calibration_tensor(spikes: np.ndarray, mask: np.ndarray, window: int, shots: int, seed: int) -> tuple[np.ndarray, list[int]]:
    valid = valid_window_indices(mask, window, None, seed)
    if len(valid) == 0:
        raise RuntimeError("no valid calibration windows")
    rng = np.random.default_rng(seed)
    if shots <= len(valid):
        chosen = np.sort(rng.choice(valid, size=shots, replace=False))
    else:
        chosen = np.sort(rng.choice(valid, size=shots, replace=True))
    x = np.empty((spikes.shape[1], shots, window), dtype=np.float32)
    for j, t in enumerate(chosen):
        x[:, j, :] = spikes[t - window + 1 : t + 1].T
    return x, chosen.astype(int).tolist()
