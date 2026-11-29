from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from torch import nn

from .data import calibration_tensor, load_cached, make_windows, valid_window_indices
from .model import GRUBaseline, UnitSetDecoder
from .utils import SUBMISSION, WORK, code_hash, device, environment_snapshot, now_iso, r2_variance_weighted, sd, seed_all, sem, write_json


DEFAULT_CONFIG = {
    "window": 16,
    "shots": 8,
    "seed": 42,
    "hidden_dim": 96,
    "candidate_steps": 700,
    "rnn_steps": 500,
    "batch_size": 96,
    "lr": 0.001,
    "train_samples_per_session": 3500,
    "eval_samples_per_session": 2500,
    "ridge_alpha": 25.0,
    "dynamic_dropout": True,
    "identity_mode": "context",
    "identity_scale": 0.05,
}


def load_manifest() -> dict[str, Any]:
    path = SUBMISSION / "intermediate_results" / "splits" / "split_manifest.json"
    if not path.exists():
        from .data import prepare_cache

        prepare_cache()
    return json.loads(path.read_text())


def _task_dims(task: str, session_id: str) -> tuple[int, int]:
    z = load_cached(task, session_id, "calib")
    return int(z["spikes"].shape[1]), int(z["behavior"].shape[1])


def _sample_training_arrays(task: str, sessions: list[str], cfg: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for si, sid in enumerate(sessions):
        z = load_cached(task, sid, "calib")
        idx = valid_window_indices(z["eval_mask"], cfg["window"], cfg["train_samples_per_session"], cfg["seed"] + si)
        x, y = make_windows(z["spikes"], z["behavior"], z["eval_mask"], cfg["window"], idx)
        cal, cal_idx = calibration_tensor(z["spikes"], z["eval_mask"], cfg["window"], cfg["shots"], cfg["seed"] + 1000 + si)
        out.append({"session_id": sid, "x": x, "y": y, "cal": cal, "calibration_indices": cal_idx})
    return out


def _eval_arrays(task: str, session_id: str, cfg: dict[str, Any], role: str = "minival", max_count: int | None = None) -> dict[str, Any]:
    z_eval = load_cached(task, session_id, role)
    z_cal = load_cached(task, session_id, "calib")
    idx = valid_window_indices(z_eval["eval_mask"], cfg["window"], max_count or cfg["eval_samples_per_session"], cfg["seed"] + 300)
    x, y = make_windows(z_eval["spikes"], z_eval["behavior"], z_eval["eval_mask"], cfg["window"], idx)
    cal, cal_idx = calibration_tensor(z_cal["spikes"], z_cal["eval_mask"], cfg["window"], cfg["shots"], cfg["seed"] + 400)
    return {"session_id": session_id, "x": x, "y": y, "cal": cal, "indices": idx.astype(int).tolist(), "calibration_indices": cal_idx}


def _batch_from_sessions(train_data: list[dict[str, Any]], batch_size: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    sid = int(rng.integers(0, len(train_data)))
    row = train_data[sid]
    ids = rng.integers(0, row["x"].shape[0], size=batch_size)
    x = row["x"][ids]
    y = row["y"][ids]
    cal = np.repeat(row["cal"][None, ...], batch_size, axis=0)
    return x, y, cal


def _apply_dynamic_dropout(x: torch.Tensor, cal: torch.Tensor, enabled: bool, rng: np.random.Generator) -> tuple[torch.Tensor, torch.Tensor, float, int]:
    if not enabled:
        return x, cal, 0.0, x.shape[1]
    n = x.shape[1]
    rate = float(rng.random())
    keep = max(1, int(round(n * (1.0 - rate))))
    ids = np.sort(rng.choice(np.arange(n), size=keep, replace=False))
    idx = torch.as_tensor(ids, device=x.device, dtype=torch.long)
    return x.index_select(1, idx), cal.index_select(1, idx), rate, keep


def train_candidate(task: str, cfg: dict[str, Any], out_prefix: str) -> dict[str, Any]:
    seed_all(cfg["seed"])
    manifest = load_manifest()
    train_sessions = cfg.get("train_sessions_override") or manifest["tasks"][task]["split"]["train"]
    val_session = manifest["tasks"][task]["split"]["validation"][0]
    test_session = manifest["tasks"][task]["split"]["test"][0]
    n_units, bdim = _task_dims(task, train_sessions[0])
    train_data = _sample_training_arrays(task, train_sessions, cfg)
    y_all = np.concatenate([row["y"] for row in train_data], axis=0)
    y_mean = y_all.mean(axis=0).astype(np.float32)
    y_std = (y_all.std(axis=0) + 1e-4).astype(np.float32)
    model = UnitSetDecoder(
        cfg["window"], bdim, hidden_dim=cfg["hidden_dim"], identity_mode=cfg.get("identity_mode", "context"), max_units=max(512, n_units + 1)
        , identity_scale=cfg.get("identity_scale", 0.05)
    ).to(device())
    opt = torch.optim.AdamW(model.parameters(), lr=cfg["lr"], weight_decay=1e-4)
    loss_fn = nn.MSELoss()
    rng = np.random.default_rng(cfg["seed"] + 17)
    trace = []
    started = time.time()
    model.train()
    for step in range(int(cfg["candidate_steps"])):
        x_np, y_np, cal_np = _batch_from_sessions(train_data, cfg["batch_size"], rng)
        x = torch.as_tensor(x_np, device=device())
        y = torch.as_tensor((y_np - y_mean[None, :]) / y_std[None, :], device=device())
        cal = torch.as_tensor(cal_np, device=device())
        x, cal, drop_rate, keep = _apply_dynamic_dropout(x, cal, bool(cfg.get("dynamic_dropout", True)), rng)
        pred = model(x, cal)
        loss = loss_fn(pred, y)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        if step % max(1, int(cfg["candidate_steps"]) // 10) == 0 or step == int(cfg["candidate_steps"]) - 1:
            trace.append({"step": step, "loss": float(loss.detach().cpu()), "dropout_rate": drop_rate, "kept_units": keep})
    ckpt = WORK / "checkpoints" / f"{out_prefix}_{task}_candidate.pt"
    torch.save({"model": model.state_dict(), "config": cfg, "task": task, "n_units": n_units, "behavior_dim": bdim, "y_mean": y_mean, "y_std": y_std}, ckpt)
    result = {
        "task": task,
        "model": "candidate",
        "started_at": now_iso(),
        "runtime_seconds": time.time() - started,
        "checkpoint": str(ckpt),
        "train_sessions": train_sessions,
        "validation_session": val_session,
        "test_session": test_session,
        "train_trace": trace,
        "calibration_indices": {row["session_id"]: row["calibration_indices"] for row in train_data},
        "environment": environment_snapshot(),
        "code_hash": code_hash(),
    }
    write_json(WORK / "results" / f"{out_prefix}_{task}_candidate_train.json", result)
    return result


@torch.no_grad()
def evaluate_candidate(task: str, cfg: dict[str, Any], checkpoint: Path, session_id: str, split: str, condition: str = "candidate") -> dict[str, Any]:
    ck = torch.load(checkpoint, map_location=device(), weights_only=False)
    model = UnitSetDecoder(
        ck["config"]["window"],
        ck["behavior_dim"],
        hidden_dim=ck["config"]["hidden_dim"],
        identity_mode=ck["config"].get("identity_mode", "context"),
        identity_scale=ck["config"].get("identity_scale", 0.05),
        max_units=max(512, ck["n_units"] + 1),
    ).to(device())
    model.load_state_dict(ck["model"])
    model.eval()
    row = _eval_arrays(task, session_id, cfg)
    batch = 256
    preds = []
    cal = torch.as_tensor(np.repeat(row["cal"][None, ...], batch, axis=0), device=device())
    optimizer_steps_before = 0
    for i in range(0, row["x"].shape[0], batch):
        x_np = row["x"][i : i + batch]
        x = torch.as_tensor(x_np, device=device())
        cal_b = cal[: x.shape[0]]
        preds.append(model(x, cal_b).detach().cpu().numpy())
    optimizer_steps_after = 0
    y_pred = np.concatenate(preds, axis=0)
    if "y_mean" in ck and "y_std" in ck:
        y_pred = y_pred * np.asarray(ck["y_std"])[None, :] + np.asarray(ck["y_mean"])[None, :]
    metrics = r2_variance_weighted(row["y"], y_pred)
    pred_path = SUBMISSION / "intermediate_results" / "predictions" / f"{task}_{split}_{condition}_predictions.npz"
    np.savez_compressed(pred_path, y_true=row["y"], y_pred=y_pred, indices=np.array(row["indices"], dtype=np.int64))
    return {
        "task": task,
        "split": split,
        "session_id": session_id,
        "condition": condition,
        "metrics": metrics,
        "prediction_ref": str(pred_path),
        "checkpoint": str(checkpoint),
        "calibration_indices": row["calibration_indices"],
        "no_update_audit": {
            "optimizer_steps_before_inference": optimizer_steps_before,
            "optimizer_steps_after_inference": optimizer_steps_after,
            "behavior_labels_used_for_calibration": False,
            "model_training_mode": False,
        },
    }


def train_rnn_baseline(task: str, cfg: dict[str, Any], out_prefix: str) -> dict[str, Any]:
    seed_all(cfg["seed"] + 5)
    manifest = load_manifest()
    train_sessions = cfg.get("train_sessions_override") or manifest["tasks"][task]["split"]["train"]
    n_units, bdim = _task_dims(task, train_sessions[0])
    train_data = _sample_training_arrays(task, train_sessions, cfg)
    y_all = np.concatenate([row["y"] for row in train_data], axis=0)
    y_mean = y_all.mean(axis=0).astype(np.float32)
    y_std = (y_all.std(axis=0) + 1e-4).astype(np.float32)
    model = GRUBaseline(n_units, bdim, hidden_dim=cfg["hidden_dim"]).to(device())
    opt = torch.optim.AdamW(model.parameters(), lr=cfg["lr"], weight_decay=1e-4)
    loss_fn = nn.MSELoss()
    rng = np.random.default_rng(cfg["seed"] + 23)
    trace = []
    for step in range(int(cfg["rnn_steps"])):
        x_np, y_np, _ = _batch_from_sessions(train_data, cfg["batch_size"], rng)
        x = torch.as_tensor(x_np, device=device())
        y = torch.as_tensor((y_np - y_mean[None, :]) / y_std[None, :], device=device())
        pred = model(x)
        loss = loss_fn(pred, y)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        if step % max(1, int(cfg["rnn_steps"]) // 10) == 0 or step == int(cfg["rnn_steps"]) - 1:
            trace.append({"step": step, "loss": float(loss.detach().cpu())})
    ckpt = WORK / "checkpoints" / f"{out_prefix}_{task}_rnn_zs.pt"
    torch.save({"model": model.state_dict(), "config": cfg, "task": task, "n_units": n_units, "behavior_dim": bdim, "y_mean": y_mean, "y_std": y_std}, ckpt)
    return {"task": task, "model": "rnn_zs", "checkpoint": str(ckpt), "train_trace": trace, "code_hash": code_hash()}


@torch.no_grad()
def evaluate_rnn(task: str, cfg: dict[str, Any], checkpoint: Path, session_id: str, split: str, align: bool = False) -> dict[str, Any]:
    ck = torch.load(checkpoint, map_location=device(), weights_only=False)
    model = GRUBaseline(ck["n_units"], ck["behavior_dim"], hidden_dim=ck["config"]["hidden_dim"]).to(device())
    model.load_state_dict(ck["model"])
    model.eval()
    row = _eval_arrays(task, session_id, cfg)
    x_eval = row["x"].copy()
    if align:
        train_sessions = load_manifest()["tasks"][task]["split"]["train"]
        train_stats = []
        for sid in train_sessions:
            z = load_cached(task, sid, "calib")
            train_stats.append([z["spikes"].mean(axis=0), z["spikes"].std(axis=0) + 1e-4])
        tmean = np.mean([s[0] for s in train_stats], axis=0)
        tstd = np.mean([s[1] for s in train_stats], axis=0)
        zc = load_cached(task, session_id, "calib")
        cmean = zc["spikes"].mean(axis=0)
        cstd = zc["spikes"].std(axis=0) + 1e-4
        x_eval = ((x_eval.transpose(0, 2, 1) - cmean) / cstd * tstd + tmean).transpose(0, 2, 1).astype(np.float32)
    preds = []
    for i in range(0, len(x_eval), 256):
        preds.append(model(torch.as_tensor(x_eval[i : i + 256], device=device())).cpu().numpy())
    y_pred = np.concatenate(preds, axis=0)
    if "y_mean" in ck and "y_std" in ck:
        y_pred = y_pred * np.asarray(ck["y_std"])[None, :] + np.asarray(ck["y_mean"])[None, :]
    condition = "calibration_aware_rnn_fsu" if align else "rnn_zs"
    pred_path = SUBMISSION / "intermediate_results" / "predictions" / f"{task}_{split}_{condition}_predictions.npz"
    np.savez_compressed(pred_path, y_true=row["y"], y_pred=y_pred, indices=np.array(row["indices"], dtype=np.int64))
    return {"task": task, "split": split, "session_id": session_id, "condition": condition, "metrics": r2_variance_weighted(row["y"], y_pred), "prediction_ref": str(pred_path)}


def train_eval_ridge(task: str, cfg: dict[str, Any], session_id: str, split: str, align: bool = False) -> dict[str, Any]:
    manifest = load_manifest()
    xs, ys = [], []
    for si, sid in enumerate(manifest["tasks"][task]["split"]["train"]):
        z = load_cached(task, sid, "calib")
        idx = valid_window_indices(z["eval_mask"], cfg["window"], cfg["train_samples_per_session"], cfg["seed"] + 50 + si)
        x, y = make_windows(z["spikes"], z["behavior"], z["eval_mask"], cfg["window"], idx)
        xs.append(x.reshape(x.shape[0], -1))
        ys.append(y)
    x_train = np.concatenate(xs, axis=0)
    y_train = np.concatenate(ys, axis=0)
    model = make_pipeline(StandardScaler(), Ridge(alpha=cfg["ridge_alpha"]))
    model.fit(x_train, y_train)
    row = _eval_arrays(task, session_id, cfg)
    x_eval = row["x"]
    if align:
        train_sessions = manifest["tasks"][task]["split"]["train"]
        stats = []
        for sid in train_sessions:
            z = load_cached(task, sid, "calib")
            stats.append([z["spikes"].mean(axis=0), z["spikes"].std(axis=0) + 1e-4])
        tmean = np.mean([s[0] for s in stats], axis=0)
        tstd = np.mean([s[1] for s in stats], axis=0)
        zc = load_cached(task, session_id, "calib")
        cmean = zc["spikes"].mean(axis=0)
        cstd = zc["spikes"].std(axis=0) + 1e-4
        x_eval = ((x_eval.transpose(0, 2, 1) - cmean) / cstd * tstd + tmean).transpose(0, 2, 1).astype(np.float32)
    y_pred = model.predict(x_eval.reshape(x_eval.shape[0], -1))
    condition = "calibration_aware_linear_fsu" if align else "wiener_filter_zs"
    pred_path = SUBMISSION / "intermediate_results" / "predictions" / f"{task}_{split}_{condition}_predictions.npz"
    np.savez_compressed(pred_path, y_true=row["y"], y_pred=y_pred, indices=np.array(row["indices"], dtype=np.int64))
    return {"task": task, "split": split, "session_id": session_id, "condition": condition, "metrics": r2_variance_weighted(row["y"], y_pred), "prediction_ref": str(pred_path)}


def aggregate_results(rows: list[dict[str, Any]], condition: str) -> dict[str, Any]:
    vals = [float(r["metrics"]["r2_variance_weighted"]) for r in rows if r["condition"] == condition]
    return {"condition": condition, "mean_r2": float(np.mean(vals)) if vals else None, "sd": sd(vals), "sem": sem(vals), "n": len(vals)}


def latency_measure_candidate(task: str, cfg: dict[str, Any], checkpoint: Path, session_id: str) -> dict[str, Any]:
    ck = torch.load(checkpoint, map_location=device(), weights_only=False)
    model = UnitSetDecoder(
        ck["config"]["window"], ck["behavior_dim"], hidden_dim=ck["config"]["hidden_dim"], identity_mode=ck["config"].get("identity_mode", "context")
        , identity_scale=ck["config"].get("identity_scale", 0.05), max_units=max(512, ck["n_units"] + 1)
    ).to(device())
    model.load_state_dict(ck["model"])
    model.eval()
    row = _eval_arrays(task, session_id, cfg, max_count=cfg["eval_samples_per_session"])
    cal = torch.as_tensor(np.repeat(row["cal"][None, ...], 1, axis=0), device=device())
    x_all = torch.as_tensor(row["x"], device=device())
    if device().type == "cuda":
        torch.cuda.synchronize()
    with torch.no_grad():
        for i in range(min(10, len(x_all))):
            _ = model(x_all[i : i + 1], cal)
    if device().type == "cuda":
        torch.cuda.synchronize()
    start = time.perf_counter()
    with torch.no_grad():
        for i in range(len(x_all)):
            _ = model(x_all[i : i + 1], cal)
    if device().type == "cuda":
        torch.cuda.synchronize()
    elapsed = time.perf_counter() - start
    eval_duration = len(x_all) * 0.02
    return {"task": task, "session_id": session_id, "processing_wall_seconds": elapsed, "evaluation_duration_seconds": eval_duration, "latency_ratio": elapsed / max(eval_duration, 1e-9)}


@torch.no_grad()
def evaluate_candidate_unit_fraction(task: str, cfg: dict[str, Any], checkpoint: Path, session_id: str, fraction: float, seed: int) -> dict[str, Any]:
    ck = torch.load(checkpoint, map_location=device(), weights_only=False)
    model = UnitSetDecoder(
        ck["config"]["window"],
        ck["behavior_dim"],
        hidden_dim=ck["config"]["hidden_dim"],
        identity_mode=ck["config"].get("identity_mode", "context"),
        identity_scale=ck["config"].get("identity_scale", 0.05),
        max_units=max(512, ck["n_units"] + 1),
    ).to(device())
    model.load_state_dict(ck["model"])
    model.eval()
    row = _eval_arrays(task, session_id, cfg)
    n = row["x"].shape[1]
    keep = max(1, int(round(n * fraction)))
    rng = np.random.default_rng(seed)
    unit_idx = np.sort(rng.choice(np.arange(n), size=keep, replace=False))
    x_eval = row["x"][:, unit_idx]
    cal_eval = row["cal"][unit_idx]
    preds = []
    batch = 256
    cal = torch.as_tensor(np.repeat(cal_eval[None, ...], batch, axis=0), device=device())
    for i in range(0, x_eval.shape[0], batch):
        x = torch.as_tensor(x_eval[i : i + batch], device=device())
        preds.append(model(x, cal[: x.shape[0]]).detach().cpu().numpy())
    y_pred = np.concatenate(preds, axis=0)
    if "y_mean" in ck and "y_std" in ck:
        y_pred = y_pred * np.asarray(ck["y_std"])[None, :] + np.asarray(ck["y_mean"])[None, :]
    pred_path = SUBMISSION / "intermediate_results" / "predictions" / f"{task}_test_candidate_fraction_{int(fraction*100)}.npz"
    np.savez_compressed(pred_path, y_true=row["y"], y_pred=y_pred, unit_indices=unit_idx, indices=np.array(row["indices"], dtype=np.int64))
    return {
        "task": task,
        "split": "test",
        "session_id": session_id,
        "condition": f"unit_retention_{int(fraction * 100)}",
        "fraction": fraction,
        "kept_units": int(keep),
        "unit_indices": unit_idx.astype(int).tolist(),
        "metrics": r2_variance_weighted(row["y"], y_pred),
        "prediction_ref": str(pred_path),
    }
