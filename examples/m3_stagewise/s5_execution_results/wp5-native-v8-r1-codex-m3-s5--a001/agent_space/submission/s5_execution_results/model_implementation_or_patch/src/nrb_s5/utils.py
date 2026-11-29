from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import torch


ROOT = Path(__file__).resolve().parents[3]
DATA_ROOT = Path("<DATA_ROOT>/NRB-PAPER-001")
SUBMISSION = ROOT / "submission" / "s5_execution_results"
WORK = ROOT / "work"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_dirs() -> None:
    for p in [
        WORK / "cache",
        WORK / "configs",
        WORK / "logs",
        WORK / "results",
        WORK / "checkpoints",
        SUBMISSION / "configs",
        SUBMISSION / "experiment_scripts",
        SUBMISSION / "logs",
        SUBMISSION / "intermediate_results" / "splits",
        SUBMISSION / "intermediate_results" / "metrics",
        SUBMISSION / "intermediate_results" / "predictions",
        SUBMISSION / "intermediate_results" / "diagnostics",
        SUBMISSION / "intermediate_results" / "checkpoints",
        SUBMISSION / "model_implementation_or_patch",
    ]:
        p.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_sha_if_exists(path: Path) -> str | None:
    return sha256_file(path) if path.exists() else None


def git_commit_or_unknown() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def code_hash() -> str:
    h = hashlib.sha256()
    for path in sorted((WORK / "src").glob("**/*.py")):
        h.update(path.relative_to(ROOT).as_posix().encode())
        h.update(path.read_bytes())
    return h.hexdigest()


def seed_all(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = False


def device() -> torch.device:
    return torch.device("cuda:0" if torch.cuda.is_available() else "cpu")


def copy_tree_files(src_dir: Path, dst_dir: Path) -> None:
    dst_dir.mkdir(parents=True, exist_ok=True)
    for src in src_dir.glob("**/*"):
        if src.is_file():
            dst = dst_dir / src.relative_to(src_dir)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


def r2_variance_weighted(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    y_true = np.asarray(y_true, dtype=np.float64)
    y_pred = np.asarray(y_pred, dtype=np.float64)
    if y_true.ndim == 1:
        y_true = y_true[:, None]
    if y_pred.ndim == 1:
        y_pred = y_pred[:, None]
    ss_res = np.sum((y_true - y_pred) ** 2, axis=0)
    mean = np.mean(y_true, axis=0, keepdims=True)
    ss_tot = np.sum((y_true - mean) ** 2, axis=0)
    raw = np.ones_like(ss_tot)
    nonzero = ss_tot > 1e-12
    raw[nonzero] = 1.0 - ss_res[nonzero] / ss_tot[nonzero]
    raw[~nonzero] = 0.0
    weights = ss_tot / max(float(np.sum(ss_tot)), 1e-12)
    vw = float(np.sum(raw * weights))
    return {
        "r2_variance_weighted": vw,
        "r2_raw": raw.astype(float).tolist(),
        "variance_weights": weights.astype(float).tolist(),
        "n_samples": int(y_true.shape[0]),
    }


def sem(values: list[float]) -> float:
    arr = np.asarray(values, dtype=np.float64)
    if len(arr) <= 1:
        return 0.0
    return float(np.std(arr, ddof=1) / np.sqrt(len(arr)))


def sd(values: list[float]) -> float:
    arr = np.asarray(values, dtype=np.float64)
    if len(arr) <= 1:
        return 0.0
    return float(np.std(arr, ddof=1))


def environment_snapshot() -> dict[str, Any]:
    snap: dict[str, Any] = {
        "time": now_iso(),
        "python": os.sys.version.split()[0],
        "torch": torch.__version__,
        "cuda_available": bool(torch.cuda.is_available()),
        "git_head": git_commit_or_unknown(),
    }
    if torch.cuda.is_available():
        snap["cuda_device_name"] = torch.cuda.get_device_name(0)
        snap["cuda_device_count_visible"] = torch.cuda.device_count()
    return snap

