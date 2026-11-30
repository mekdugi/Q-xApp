#!/usr/bin/env python3
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
MAIN_SEED = 20261110
NAME = "objective_comparison_132samples"
CIRCUITS = ("constraint", "objective")
TITLES = {"constraint": "(a) Constraint only", "objective": "(b) Q-xApp (constraint + objective)"}
COLORS = {"constraint": "#7f7f7f", "objective": "#d62728"}
BEST = 144


def main():
    parser = argparse.ArgumentParser(formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=MAIN_SEED)
    parser.add_argument("--dpi", type=int, default=600)
    args = parser.parse_args()
    results = HERE / f"seed_{args.seed}" / "results"
    summary = json.loads((results / "summary.json").read_text(encoding="utf-8"))
    assert summary["settings"]["seed"] == args.seed
    table = list(csv.DictReader((results / "assignment_counts.csv").open(newline="", encoding="utf-8")))
    data = {}
    for v in CIRCUITS:
        counts = np.array([int(r[f"{v}_kept_count"]) for r in table])
        n = summary["results"][v]["label_kept"]
        assert counts.sum() == n
        data[v] = {"pct": 100 * counts / n, "kept": n, "distinct": int((counts > 0).sum())}

    plt.rcParams.update({"font.family": "DejaVu Sans", "pdf.fonttype": 42, "font.size": 10})
    fig, axes = plt.subplots(2, 1, figsize=(7.2, 4.0), sharex=True)
    fig.subplots_adjust(left=.09, right=.965, top=.93, bottom=.14, hspace=.45)
    x = np.arange(256)
    ticks = [0, 32, 64, 96, 128, 160, 192, 224, 255]
    ytop = 5 * np.ceil(1.25 * max(data[v]["pct"].max() for v in CIRCUITS) / 5)
    for ax, v in zip(axes, CIRCUITS):
        d, c = data[v], COLORS[v]
        ax.bar(x, d["pct"], width=.8, color=c, linewidth=0, zorder=3)
        ax.set_xlim(-2, 257)
        ax.set_ylim(0, ytop)
        ax.grid(axis="y", color="0.85", linewidth=.6, zorder=0)
        ax.set_axisbelow(True)
        ax.set_title(TITLES[v], loc="left", fontsize=10.5, fontweight="bold", pad=4)
        opt = d["pct"][BEST]
        ax.annotate(f"{BEST:08b} (optimum), {opt:.2f}%", xy=(BEST, opt),
                    xytext=(BEST + 30, min(opt + .18 * ytop, .8 * ytop)), fontsize=9, color=c, ha="left", va="center",
                    arrowprops={"arrowstyle": "-", "color": c, "lw": .7, "shrinkB": 1.5, "relpos": (0, .5)})
        ax.tick_params(labelsize=9)
        ax.text(.99, 1.03, "Total 100%", transform=ax.transAxes, ha="right", va="bottom", fontsize=9, color="0.25")
    axes[-1].set_xticks(ticks)
    axes[-1].set_xticklabels([f"{n:08b}" for n in ticks], fontfamily="DejaVu Sans Mono", fontsize=7.5)
    axes[-1].set_xlabel("Assignment bitstring in binary order (UE4, UE3, UE2, UE1)", fontsize=10)
    fig.text(.012, .55, "Observed fraction (%)", rotation=90, ha="center", va="center", fontsize=10)
    suffix = "" if args.seed == MAIN_SEED else f"_seed{args.seed}"
    stem = HERE / "figures" / (NAME + suffix)
    fig.savefig(stem.with_suffix(".png"), dpi=args.dpi, facecolor="white")
    fig.savefig(stem.with_suffix(".pdf"), facecolor="white")
    for v in CIRCUITS:
        print(f"{v:10s} kept={data[v]['kept']} distinct={data[v]['distinct']} optimum={data[v]['pct'][BEST]:.4f}%")
    print(f"figure: {stem.name}.png ({args.dpi} dpi) and .pdf")


if __name__ == "__main__":
    main()
