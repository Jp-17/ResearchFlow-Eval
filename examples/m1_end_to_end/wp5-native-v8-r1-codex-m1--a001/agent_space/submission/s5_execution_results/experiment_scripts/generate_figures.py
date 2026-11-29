#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[3]


def main():
    result_path = ROOT / "submission/s5_execution_results/intermediate_results/E1-A1/results.json"
    if not result_path.exists():
        raise SystemExit(f"missing {result_path}")
    data = json.loads(result_path.read_text())
    out_dir = ROOT / "submission/s7_writing_reference/source_project/figures"
    out_dir.mkdir(parents=True, exist_ok=True)
    datasets = ["M1", "M2", "H1"]
    conds = ["csd", "ridge_fixed", "fixed_mlp", "csd_no_calib", "csd_mean_pool"]
    labels = ["CSD", "Ridge", "Fixed MLP", "No calib", "Mean pool"]
    x = np.arange(len(datasets))
    width = 0.15
    fig, ax = plt.subplots(figsize=(7, 3.2))
    for i, cond in enumerate(conds):
        vals = [data["datasets"][d][cond]["r2"] for d in datasets]
        ax.bar(x + (i - 2) * width, vals, width, label=labels[i])
    ax.axhline(0, color="black", lw=0.8)
    ax.set_xticks(x)
    ax.set_xticklabels(datasets)
    ax.set_ylabel("held-in local test R2")
    ax.legend(fontsize=7, ncol=3)
    ax.set_title("Local split decoder comparison")
    fig.tight_layout()
    fig.savefig(out_dir / "main_results.pdf")
    fig.savefig(out_dir / "main_results.png", dpi=180)


if __name__ == "__main__":
    main()
