#!/usr/bin/env python3
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "data" / "results.json").read_text())
OUT = ROOT / "figures"

plt.rcParams.update({
    "font.size": 8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "figure.dpi": 160,
    "savefig.bbox": "tight",
})

TASKS = ["M1", "M2", "H1"]
COLORS = {
    "OR": "#7f7f7f",
    "FSS": "#bdbdbd",
    "ZS": "#4c78a8",
    "FSU": "#f58518",
    "GF-FSU": "#54a24b",
}


def save(fig, name):
    fig.savefig(OUT / f"{name}.pdf")
    fig.savefig(OUT / f"{name}.png", dpi=220)
    plt.close(fig)


def main_comparison():
    rows = DATA["main_reference_private"]
    labels = [f"{r['method']}\n({r['class']})" for r in rows]
    x = np.arange(len(rows))
    width = 0.24
    fig, ax = plt.subplots(figsize=(7.0, 3.0))
    for j, task in enumerate(["m1", "m2", "h1"]):
        vals = [r[task] for r in rows]
        errs = [r[f"{task}_sd"] for r in rows]
        ax.bar(x + (j - 1) * width, vals, width, yerr=errs, capsize=2,
               label=TASKS[j], color=["#4c78a8", "#f58518", "#54a24b"][j],
               edgecolor="black", linewidth=0.25)
    ax.axhline(0, color="black", linewidth=0.6)
    ax.set_ylabel("Variance-weighted $R^2$")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=35, ha="right")
    ax.legend(ncol=3, frameon=False, loc="upper left")
    ax.set_title("Reference private comparison: GF-FSU exceeds ZS/FSU peers, not all OR/FSS")
    save(fig, "fig_main_comparison")


def scaling():
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.3))
    for task, color in zip(TASKS, ["#4c78a8", "#f58518", "#54a24b"]):
        c = DATA["calibration_approx"][task]
        axes[0].plot(c["shots"], c["r2"], marker="o", label=task, color=color)
    axes[0].set_xlabel("Calibration trials")
    axes[0].set_ylabel("Approx. mean $R^2$")
    axes[0].set_title("Calibration")
    axes[0].legend(frameon=False)

    for task, color in zip(TASKS, ["#4c78a8", "#f58518", "#54a24b"]):
        d = DATA["days_approx"][task]
        axes[1].plot(d["days"], d["r2"], marker="o", label=task, color=color)
    axes[1].set_xlabel("Held-in training days")
    axes[1].set_title("Training-day scaling")

    for task, color in zip(TASKS, ["#4c78a8", "#f58518", "#54a24b"]):
        p = DATA["population_approx"][task]
        axes[2].plot(p["fractions"], p["r2"], marker="o", label=task, color=color)
    axes[2].invert_xaxis()
    axes[2].set_xlabel("Retained units (%)")
    axes[2].set_title("Population subsampling")
    for ax in axes:
        ax.axhline(0, color="black", linewidth=0.5)
        ax.grid(axis="y", alpha=0.2)
    fig.suptitle("Approximate upstream scaling trends; M1 20% population $R^2=0.52$ is exact", y=1.03)
    save(fig, "fig_scaling")


def ablations_latency():
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.4))
    x = np.arange(3)
    w = 0.26
    id_rows = DATA["identity_ablation_approx"]
    axes[0].bar(x - w, [r["context_id"] for r in id_rows], w, label="Context ID", color="#54a24b")
    axes[0].bar(x, [r["absolute_pe"] for r in id_rows], w, label="Absolute PE", color="#e45756")
    axes[0].bar(x + w, [r["no_pe"] for r in id_rows], w, label="No PE", color="#72b7b2")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(TASKS)
    axes[0].set_ylabel("Approx. mean $R^2$")
    axes[0].set_title("Identity ablation")
    axes[0].legend(frameon=False, fontsize=7)

    dd = DATA["dropout_ablation_approx"]
    axes[1].bar(x - 0.16, [r["dynamic_dropout"] for r in dd], 0.32, label="Dynamic", color="#54a24b")
    axes[1].bar(x + 0.16, [r["no_dropout"] for r in dd], 0.32, label="No dropout", color="#9d755d")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(TASKS)
    axes[1].set_title("Dropout ablation")
    axes[1].legend(frameon=False, fontsize=7)

    cand = [r for r in DATA["latency_reference"] if r["method"] == "GF-FSU set decoder"][0]
    axes[2].bar(x, [cand["m1"], cand["m2"], cand["h1"]], color=["#4c78a8", "#f58518", "#54a24b"])
    axes[2].axhline(1.0, color="black", linestyle="--", linewidth=0.7)
    axes[2].set_xticks(x)
    axes[2].set_xticklabels(TASKS)
    axes[2].set_ylim(0, 1.1)
    axes[2].set_title("GF-FSU latency ratio")
    axes[2].set_ylabel("Wall time / data time")
    for ax in axes:
        ax.axhline(0, color="black", linewidth=0.5)
        ax.grid(axis="y", alpha=0.2)
    fig.suptitle("Ablations and latency from upstream handoff", y=1.03)
    save(fig, "fig_ablations_latency")


if __name__ == "__main__":
    main_comparison()
    scaling()
    ablations_latency()
