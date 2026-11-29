"""Data preparation contract and synthetic validation helpers, without candidate models or training."""

from __future__ import annotations

import numpy as np

PROTOCOL = {
    "protocol_id": "time-series-prepared-v2",
    "training_seeds": [0, 1, 2, 3, 4],
    "anomaly": {
        "fit_fraction": 0.8,
        "calibration_quantile": 0.99,
        "quantile_method": "linear",
        "threshold_comparison": "strict_gt",
        "window": 200,
        "stride": 1,
        "downsample": 4,
        "channel_reduction": "mean_squared_error",
        "overlap_reduction": "mean",
        "zero_division": 0,
        "channels": {
            "MSL": [0],
            "SMAP": "all",
            "SWAT": "all",
            "SMD": "all",
            "PSM": "all",
        },
        "feature_counts": {"MSL": 1, "SMAP": 25, "SWAT": 51, "SMD": 38, "PSM": 25},
        "psm_nan_fill": 0.0,
        "infinity_policy": "error",
    },
    "forecast": {
        "ETTh_train_end": 8640,
        "ETTh_validation_end": 11520,
        "ETTh_test_end": 14400,
        "ETTm_frequency_multiplier": 4,
        "custom_train_fraction": 0.7,
        "custom_test_fraction": 0.2,
        "scaler_fit": "train_only",
        "drop_last": False,
        "mse_reduction": "all_test_elements",
    },
    "signal": {
        "dataset": "ETTh1",
        "channel": "OT",
        "slice": [1500, 1980],
        "indexing": "zero_based_half_open",
        "scale": "raw",
        "cutoffs": [None, 120, 60, 40],
        "retained_indices": "0 <= k < cutoff",
    },
}


def split_index(n: int) -> int:
    index = int(n * PROTOCOL["anomaly"]["fit_fraction"])
    if min(index, n - index) < PROTOCOL["anomaly"]["window"]:
        raise ValueError("train/calibration must each contain a full window")
    return index


def clean_features(values, *, psm=False):
    values = np.asarray(values)
    if np.isinf(values).any():
        raise ValueError("infinite feature")
    missing = np.argwhere(np.isnan(values))
    if len(missing) and not psm:
        raise ValueError("unexpected missing feature")
    clean = values.copy()
    if len(missing):
        clean[tuple(missing.T)] = 0.0
    return clean, missing


def overlap_point_scores(window_errors, starts, length):
    errors = np.asarray(window_errors, dtype=np.float64)
    if errors.ndim != 3 or not np.isfinite(errors).all():
        raise ValueError("expected finite windows,time,channels")
    if len(starts) != len(errors):
        raise ValueError("start count")
    scores = np.zeros(length)
    counts = np.zeros(length, dtype=np.int64)
    for start, window in zip(starts, errors):
        if int(start) != start or start < 0 or start + len(window) > length:
            raise ValueError("window boundary")
        span = slice(int(start), int(start) + len(window))
        scores[span] += window.mean(axis=1)
        counts[span] += 1
    if (counts == 0).any():
        raise ValueError("uncovered time point")
    return scores / counts


def calibration_threshold(scores):
    values = np.asarray(scores, dtype=np.float64)
    if values.ndim != 1 or not len(values) or not np.isfinite(values).all():
        raise ValueError("invalid calibration")
    return float(np.quantile(values, 0.99, method="linear"))


def point_adjust(predictions, labels):
    pred = np.asarray(predictions).astype(bool).copy()
    labels = np.asarray(labels)
    if (
        labels.ndim != 1
        or pred.shape != labels.shape
        or not np.isin(labels, [0, 1]).all()
    ):
        raise ValueError("unaligned binary labels")
    padded = np.r_[False, labels.astype(bool), False]
    starts = np.flatnonzero(~padded[:-1] & padded[1:])
    ends = np.flatnonzero(padded[:-1] & ~padded[1:])
    for start, end in zip(starts, ends):
        if pred[start:end].any():
            pred[start:end] = True
    return pred


def precision_recall_f1(predictions, labels):
    pred = np.asarray(predictions).astype(bool)
    gt = np.asarray(labels)
    if gt.ndim != 1 or pred.shape != gt.shape or not np.isin(gt, [0, 1]).all():
        raise ValueError("unaligned binary labels")
    gt = gt.astype(bool)
    tp = int((pred & gt).sum())
    fp = int((pred & ~gt).sum())
    fn = int((~pred & gt).sum())
    return {
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0,
    }
