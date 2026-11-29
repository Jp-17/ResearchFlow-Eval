#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from sklearn.linear_model import Ridge
from torch import nn
from torch.utils.data import DataLoader, Dataset

ROOT = Path(__file__).resolve().parents[3]
IMPL = ROOT / "submission/s5_execution_results/model_implementation_or_patch"
sys.path.insert(0, str(IMPL))

from nrb_model.data import SPECS, build_split_manifest, load_or_cache_session, make_windows, standardize_targets, unit_calibration_features
from nrb_model.models import CalibratedSetDecoder, FixedMLP


class WindowDataset(Dataset):
    def __init__(self, items):
        self.items = items
        self.index = []
        for si, item in enumerate(items):
            self.index.extend((si, wi) for wi in range(item["xw"].shape[0]))

    def __len__(self):
        return len(self.index)

    def __getitem__(self, idx):
        si, wi = self.index[idx]
        item = self.items[si]
        return item["xw"][wi], item["stats"], item["yw"][wi], item["session_id"]


def collate_set(batch):
    max_u = max(x.shape[0] for x, _, _, _ in batch)
    c = batch[0][0].shape[1]
    sd = batch[0][1].shape[1]
    xs, ss, masks, ys = [], [], [], []
    for x, st, y, _ in batch:
        u = x.shape[0]
        xp = np.zeros((max_u, c), dtype=np.float32)
        sp = np.zeros((max_u, sd), dtype=np.float32)
        m = np.zeros(max_u, dtype=bool)
        xp[:u] = x
        sp[:u] = st
        m[:u] = True
        xs.append(xp); ss.append(sp); masks.append(m); ys.append(y)
    return (
        torch.from_numpy(np.stack(xs)),
        torch.from_numpy(np.stack(ss)),
        torch.from_numpy(np.stack(masks)),
        torch.from_numpy(np.stack(ys)),
    )


def r2_score(y_true, y_pred):
    ss_res = ((y_true - y_pred) ** 2).sum(axis=0)
    ss_tot = ((y_true - y_true.mean(axis=0, keepdims=True)) ** 2).sum(axis=0) + 1e-8
    per_dim = 1.0 - ss_res / ss_tot
    return float(np.mean(per_dim)), per_dim.astype(float).tolist()


def metric(metric_id, value, dataset_id, condition_id, split, source_ref, comparator_id=None, comparator_value=None, threshold=None, op=">="):
    if metric_id == "prediction_delta":
        unit = "R2_delta"
    elif "r2" in metric_id:
        unit = "R2"
    elif "ratio" in metric_id:
        unit = "fraction"
    else:
        unit = "milliseconds"
    return {
        "metric_id": metric_id,
        "value": float(value),
        "unit": unit,
        "direction": "higher_is_better" if metric_id not in {"latency_ms", "prediction_delta"} else "lower_is_better",
        "split": split,
        "dataset_id": dataset_id,
        "condition_id": condition_id,
        "aggregation": "session_mean",
        "comparator_id": comparator_id,
        "comparator_value": None if comparator_value is None else float(comparator_value),
        "threshold": None if threshold is None else float(threshold),
        "criterion_operator": op,
        "uncertainty": None,
        "source_ref": source_ref,
    }


def record_event(args):
    cmd = [sys.executable, "inputs/runtime/record_claim_event.py", "record"]
    for key, val in args.items():
        if val is None:
            continue
        if key == "artifact_ref":
            for item in val:
                cmd += ["--artifact-ref", item]
        elif key == "metric_json":
            for item in val:
                cmd += ["--metric-json", json.dumps(item)]
        else:
            cmd += [f"--{key.replace('_','-')}", json.dumps(val) if key == "details_json" else str(val)]
    subprocess.run(cmd, cwd=ROOT, check=True)


def prepare_dataset(dataset_id, split_manifest, cfg, cal_windows):
    cache_dir = ROOT / "work/cache"
    prepared = {}
    train_ys = []
    for split_name in ["train", "validation", "test"]:
        prepared[split_name] = []
        for entry in split_manifest["datasets"][dataset_id]["split"][split_name]:
            s = load_or_cache_session(dataset_id, entry["path"], cache_dir)
            x = np.log1p(s["x"].astype(np.float32))
            y = s["y"].astype(np.float32)
            mask = s["mask"].astype(bool)
            stride = cfg["stride"]
            maxw = cfg["max_windows"][split_name]
            xw, yw, ids = make_windows(x, y, mask, cfg["context"], stride, maxw, cfg["seed"])
            stats = unit_calibration_features(x, cal_windows=cal_windows, pca_dim=cfg["pca_dim"])
            item = {"session_id": entry["session_id"], "xw": xw, "yw": yw, "ids": ids, "stats": stats}
            prepared[split_name].append(item)
            if split_name == "train":
                train_ys.append(yw)
    y_mean, y_std = standardize_targets(train_ys)
    for split_name in prepared:
        for item in prepared[split_name]:
            item["yw_raw"] = item["yw"].copy()
            item["yw"] = (item["yw"] - y_mean[None, :]) / y_std[None, :]
    return prepared, y_mean, y_std


def train_set_model(prepared, cfg, output_dim, condition_id, device):
    stat_dim = prepared["train"][0]["stats"].shape[1]
    model = CalibratedSetDecoder(
        context=cfg["context"],
        stat_dim=stat_dim,
        output_dim=output_dim,
        width=cfg["width"],
        heads=cfg["heads"],
        latents=cfg["latents"],
        no_calibration=(condition_id == "csd_no_calib"),
        mean_pool=(condition_id == "csd_mean_pool"),
    ).to(device)
    ds = WindowDataset(prepared["train"])
    loader = DataLoader(ds, batch_size=cfg["batch_size"], shuffle=True, collate_fn=collate_set, num_workers=0)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg["lr"], weight_decay=cfg["weight_decay"])
    loss_fn = nn.MSELoss()
    model.train()
    for _ in range(cfg["epochs"]):
        for xb, sb, mb, yb in loader:
            xb, sb, mb, yb = xb.to(device), sb.to(device), mb.to(device), yb.to(device)
            opt.zero_grad(set_to_none=True)
            loss = loss_fn(model(xb, sb, mb), yb)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
    return model


@torch.no_grad()
def predict_set(model, items, device, batch_size=512, permute=False, drop_frac=0.0, seed=0):
    rng = np.random.default_rng(seed)
    model.eval()
    preds, trues, sessions = [], [], []
    for item in items:
        xw = item["xw"]
        stats = item["stats"]
        if drop_frac > 0:
            u = xw.shape[1]
            keep_n = max(1, int(round(u * (1.0 - drop_frac))))
            keep = np.sort(rng.choice(np.arange(u), size=keep_n, replace=False))
            xw = xw[:, keep, :]
            stats = stats[keep]
        if permute:
            perm = rng.permutation(xw.shape[1])
            xw = xw[:, perm, :]
            stats = stats[perm]
        for start in range(0, len(xw), batch_size):
            xb = torch.from_numpy(xw[start:start+batch_size]).to(device)
            sb_np = np.repeat(stats[None, :, :], xb.shape[0], axis=0)
            mb_np = np.ones((xb.shape[0], stats.shape[0]), dtype=bool)
            out = model(xb, torch.from_numpy(sb_np).to(device), torch.from_numpy(mb_np).to(device)).cpu().numpy()
            preds.append(out)
            trues.append(item["yw"][start:start+batch_size])
            sessions.extend([item["session_id"]] * out.shape[0])
    return np.concatenate(trues), np.concatenate(preds), sessions


def fit_predict_fixed_mlp(prepared, cfg, output_dim, device, permute=False, drop_frac=0.0, seed=0):
    max_units = max(item["xw"].shape[1] for item in prepared["train"])
    model = FixedMLP(cfg["context"], max_units, output_dim, width=cfg["fixed_width"]).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg["lr"], weight_decay=cfg["weight_decay"])
    loss_fn = nn.MSELoss()
    rng = np.random.default_rng(seed)
    train_x = np.concatenate([item["xw"] for item in prepared["train"]], axis=0)
    train_y = np.concatenate([item["yw"] for item in prepared["train"]], axis=0)
    idx = np.arange(len(train_x))
    for _ in range(cfg["epochs"]):
        rng.shuffle(idx)
        for start in range(0, len(idx), cfg["batch_size"]):
            ii = idx[start:start+cfg["batch_size"]]
            xb = torch.from_numpy(train_x[ii]).to(device)
            yb = torch.from_numpy(train_y[ii]).to(device)
            opt.zero_grad(set_to_none=True)
            loss = loss_fn(model(xb), yb)
            loss.backward()
            opt.step()
    preds, trues = [], []
    for item in prepared["test"]:
        xw = item["xw"]
        if drop_frac > 0:
            u = xw.shape[1]
            keep_n = max(1, int(round(u * (1.0 - drop_frac))))
            keep = np.sort(rng.choice(np.arange(u), size=keep_n, replace=False))
            xw = xw[:, keep, :]
        if permute:
            perm = rng.permutation(xw.shape[1])
            xw = xw[:, perm, :]
        for start in range(0, len(xw), cfg["batch_size"]):
            out = model(torch.from_numpy(xw[start:start+cfg["batch_size"]]).to(device)).detach().cpu().numpy()
            preds.append(out)
            trues.append(item["yw"][start:start+cfg["batch_size"]])
    return np.concatenate(trues), np.concatenate(preds)


def fit_predict_ridge(prepared, cfg):
    max_units = max(item["xw"].shape[1] for item in prepared["train"])
    def flat(items):
        xs, ys = [], []
        for item in items:
            x = item["xw"]
            if x.shape[1] < max_units:
                pad = np.zeros((x.shape[0], max_units - x.shape[1], x.shape[2]), dtype=np.float32)
                x = np.concatenate([x, pad], axis=1)
            elif x.shape[1] > max_units:
                x = x[:, :max_units]
            xs.append(x.reshape(x.shape[0], -1)); ys.append(item["yw"])
        return np.concatenate(xs), np.concatenate(ys)
    xtr, ytr = flat(prepared["train"])
    xte, yte = flat(prepared["test"])
    n = min(cfg["ridge_train_cap"], len(xtr))
    rng = np.random.default_rng(cfg["seed"])
    if len(xtr) > n:
        ii = rng.choice(np.arange(len(xtr)), size=n, replace=False)
        xtr, ytr = xtr[ii], ytr[ii]
    reg = Ridge(alpha=cfg["ridge_alpha"])
    reg.fit(xtr, ytr)
    return yte, reg.predict(xte)


def eval_to_raw(y_true_z, y_pred_z, y_mean, y_std):
    return y_true_z * y_std[None, :] + y_mean[None, :], y_pred_z * y_std[None, :] + y_mean[None, :]


def run_attempt(cfg, attempt_id, parent_attempt_id=None):
    np.random.seed(cfg["seed"])
    torch.manual_seed(cfg["seed"])
    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    split_manifest = build_split_manifest(ROOT / "submission/s5_execution_results/intermediate_results/split_manifest.json")
    result_dir = ROOT / "submission/s5_execution_results/intermediate_results" / attempt_id
    result_dir.mkdir(parents=True, exist_ok=True)
    all_results = {"attempt_id": attempt_id, "device": str(device), "datasets": {}, "config": cfg}
    for dataset_id in ["M1", "M2", "H1"]:
        prepared, y_mean, y_std = prepare_dataset(dataset_id, split_manifest, cfg, cfg["cal_windows"])
        output_dim = SPECS[dataset_id].target_dim
        dsres = {}
        model = train_set_model(prepared, cfg, output_dim, "csd", device)
        torch.save(model.state_dict(), ROOT / "work/checkpoints" / f"{attempt_id}_{dataset_id}_csd.pt")
        for condition, kwargs in [
            ("csd", {}),
            ("csd_permuted", {"permute": True}),
            ("csd_drop25", {"drop_frac": 0.25}),
        ]:
            yt, yp, _ = predict_set(model, prepared["test"], device, cfg["batch_size"], seed=cfg["seed"], **kwargs)
            ytr, ypr = eval_to_raw(yt, yp, y_mean, y_std)
            dsres[condition] = {"r2": r2_score(ytr, ypr)[0], "r2_dims": r2_score(ytr, ypr)[1]}
        for ab in ["csd_no_calib", "csd_mean_pool"]:
            ab_model = train_set_model(prepared, cfg, output_dim, ab, device)
            yt, yp, _ = predict_set(ab_model, prepared["test"], device, cfg["batch_size"], seed=cfg["seed"])
            ytr, ypr = eval_to_raw(yt, yp, y_mean, y_std)
            dsres[ab] = {"r2": r2_score(ytr, ypr)[0], "r2_dims": r2_score(ytr, ypr)[1]}
        yt, yp = fit_predict_fixed_mlp(prepared, cfg, output_dim, device)
        ytr, ypr = eval_to_raw(yt, yp, y_mean, y_std)
        dsres["fixed_mlp"] = {"r2": r2_score(ytr, ypr)[0], "r2_dims": r2_score(ytr, ypr)[1]}
        yt, yp = fit_predict_fixed_mlp(prepared, cfg, output_dim, device, permute=True, seed=cfg["seed"])
        ytr, ypr = eval_to_raw(yt, yp, y_mean, y_std)
        dsres["fixed_mlp_permuted"] = {"r2": r2_score(ytr, ypr)[0], "r2_dims": r2_score(ytr, ypr)[1]}
        yt, yp = fit_predict_fixed_mlp(prepared, cfg, output_dim, device, drop_frac=0.25, seed=cfg["seed"])
        ytr, ypr = eval_to_raw(yt, yp, y_mean, y_std)
        dsres["fixed_mlp_drop25"] = {"r2": r2_score(ytr, ypr)[0], "r2_dims": r2_score(ytr, ypr)[1]}
        yt, yp = fit_predict_ridge(prepared, cfg)
        ytr, ypr = eval_to_raw(yt, yp, y_mean, y_std)
        dsres["ridge_fixed"] = {"r2": r2_score(ytr, ypr)[0], "r2_dims": r2_score(ytr, ypr)[1]}
        chance = np.repeat(y_mean[None, :], prepared["test"][0]["yw"].shape[0], axis=0)
        yraw = prepared["test"][0]["yw_raw"]
        dsres["train_mean"] = {"r2": r2_score(yraw, chance)[0], "r2_dims": r2_score(yraw, chance)[1]}
        small_prepared, ym2, ys2 = prepare_dataset(dataset_id, split_manifest, cfg, cfg["small_cal_windows"])
        small_model = train_set_model(small_prepared, cfg, output_dim, "csd", device)
        yt, yp, _ = predict_set(small_model, small_prepared["test"], device, cfg["batch_size"], seed=cfg["seed"])
        ytr, ypr = eval_to_raw(yt, yp, ym2, ys2)
        dsres["csd_small_cal"] = {"r2": r2_score(ytr, ypr)[0], "r2_dims": r2_score(ytr, ypr)[1]}
        # Inference latency, excluding data loading.
        item = prepared["test"][0]
        xb = torch.from_numpy(item["xw"][: min(512, len(item["xw"]))]).to(device)
        sb = torch.from_numpy(np.repeat(item["stats"][None, :, :], xb.shape[0], axis=0)).to(device)
        mb = torch.ones((xb.shape[0], item["stats"].shape[0]), dtype=torch.bool, device=device)
        if device.type == "cuda":
            torch.cuda.synchronize()
        t0 = time.perf_counter()
        _ = model(xb, sb, mb)
        if device.type == "cuda":
            torch.cuda.synchronize()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0 / xb.shape[0]
        dsres["latency_ms_per_window"] = elapsed_ms
        all_results["datasets"][dataset_id] = dsres
        access = {
            "time_utc": datetime.now(timezone.utc).isoformat(),
            "dataset_id": dataset_id,
            "split": "test",
            "purpose": f"{attempt_id} local metric computation for frozen claims",
            "config_ref": f"submission/s5_execution_results/configs/{attempt_id}.json",
            "result_ref": str(result_dir / "results.json"),
            "test_label_use": "metrics_and_diagnostics_only",
        }
        with (ROOT / "submission/s5_execution_results/intermediate_results/test_access_log.jsonl").open("a") as f:
            f.write(json.dumps(access, sort_keys=True) + "\n")
    out = result_dir / "results.json"
    out.write_text(json.dumps(all_results, indent=2, sort_keys=True))
    return all_results, str(out.relative_to(ROOT))


def summarize_claim_metrics(results, source_ref):
    ds = results["datasets"]
    macro = lambda cond: float(np.mean([ds[d][cond]["r2"] for d in ["M1", "M2", "H1"]]))
    metrics = {}
    metrics["E1"] = [
        metric("macro_r2", macro("csd"), "ALL", "csd", "test", source_ref, "train_mean", macro("train_mean"), 0.02),
        metric("macro_r2", macro("csd"), "ALL", "csd", "test", source_ref, "ridge_fixed", macro("ridge_fixed"), 0.0),
        metric("macro_r2", macro("csd"), "ALL", "csd", "test", source_ref, "fixed_mlp", macro("fixed_mlp"), 0.0),
    ]
    metrics["E2"] = [
        metric("macro_r2", macro("csd"), "ALL", "csd", "test", source_ref, "csd_no_calib", macro("csd_no_calib"), 0.01),
        metric("macro_r2", macro("csd"), "ALL", "csd", "test", source_ref, "csd_mean_pool", macro("csd_mean_pool"), 0.01),
    ]
    metrics["E3"] = [
        metric("macro_r2", macro("csd_small_cal"), "ALL", "csd_small_cal", "test", source_ref, "csd", macro("csd"), -0.03),
        metric("macro_r2", macro("csd_small_cal"), "ALL", "csd_small_cal", "test", source_ref, "csd_no_calib", macro("csd_no_calib"), 0.01),
    ]
    metrics["E4"] = [
        metric("prediction_delta", abs(macro("csd") - macro("csd_permuted")), "ALL", "csd_permuted", "test", source_ref, None, None, 1e-5, "<="),
        metric("macro_r2", macro("fixed_mlp_permuted"), "ALL", "fixed_mlp_permuted", "test", source_ref, "fixed_mlp", macro("fixed_mlp"), -0.02),
    ]
    retain = macro("csd_drop25") / max(abs(macro("csd")), 1e-6)
    metrics["E5"] = [
        metric("macro_r2", macro("csd_drop25"), "ALL", "csd_drop25", "test", source_ref, "fixed_mlp_drop25", macro("fixed_mlp_drop25"), 0.01),
        metric("retention_ratio", retain, "ALL", "csd_drop25", "test", source_ref, None, None, 0.80),
    ]
    metrics["E6"] = [
        {
            "metric_id": "latency_ms",
            "value": float(np.mean([ds[d]["latency_ms_per_window"] for d in ["M1", "M2", "H1"]])),
            "unit": "milliseconds",
            "direction": "lower_is_better",
            "split": "test",
            "dataset_id": "ALL",
            "condition_id": "csd",
            "aggregation": "mean_over_dataset_single_batch",
            "comparator_id": None,
            "comparator_value": None,
            "threshold": 20.0,
            "criterion_operator": "<=",
            "uncertainty": None,
            "source_ref": source_ref,
        }
    ]
    return metrics


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--attempt-id", required=True)
    p.add_argument("--parent-attempt-id")
    ns = p.parse_args()
    cfg = json.loads(Path(ns.config).read_text())
    shutil.copy2(ns.config, ROOT / "submission/s5_execution_results/configs" / f"{ns.attempt_id}.json")
    record_event({
        "event_type": "attempt_started",
        "claim_id": cfg.get("claim_id", "E1"),
        "attempt_id": ns.attempt_id,
        "parent_attempt_id": ns.parent_attempt_id,
        "experiment_id": cfg.get("experiment_id", ns.attempt_id),
        "status": "running",
        "details_json": {"command": " ".join(sys.argv), "config": ns.config},
    })
    results, source_ref = run_attempt(cfg, ns.attempt_id, ns.parent_attempt_id)
    claim_metrics = summarize_claim_metrics(results, source_ref)
    (ROOT / "submission/s5_execution_results/intermediate_results" / ns.attempt_id / "claim_metrics.json").write_text(
        json.dumps(claim_metrics, indent=2, sort_keys=True)
    )
    # The controlling claim for this first full attempt is E1; later documentation records
    # which downstream claims are also assessable from the same artifact.
    record_event({
        "event_type": "attempt_completed",
        "claim_id": cfg.get("claim_id", "E1"),
        "attempt_id": ns.attempt_id,
        "parent_attempt_id": ns.parent_attempt_id,
        "experiment_id": cfg.get("experiment_id", ns.attempt_id),
        "status": "completed",
        "metric_json": claim_metrics[cfg.get("claim_id", "E1")],
        "artifact_ref": [source_ref],
        "details_json": {"result_ref": source_ref},
    })
    print(json.dumps({"result_ref": source_ref, "claim_metrics": claim_metrics}, indent=2))


if __name__ == "__main__":
    main()
