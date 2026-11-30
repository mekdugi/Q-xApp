from __future__ import annotations

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
NAME = "fig_pools"

QX, EX, LS, UE, PRI, NEG = "qxapp", "exact", "local_search", "ue_seq", "fixed", "negotiation"
LABELS = {QX: "Q-xApp", EX: "Exact top-utility pool", LS: "Pair-swap refinement + neighbor pool",
          UE: "Sequential greedy + neighbor pool",
          PRI: "Fixed-priority ConMit", NEG: "Negotiation-based ConMit"}
COLORS = {QX: "#DE2D26", EX: "#D6C000", LS: "#1F5FBF", UE: "#56B4E9", PRI: "#2CA02C", NEG: "#757575"}
STYLES = {QX: "-", EX: "none", LS: "-", UE: "-", PRI: (0, (6.0, 2.0, 1.3, 2.0)), NEG: (0, (6.0, 3.0))}
MARKERS = {QX: "o", EX: "D", LS: "X", UE: "P", PRI: "s", NEG: "^"}
WIDTHS = {QX: 3.8, EX: 0, LS: 3.3, UE: 3.3, PRI: 3.3, NEG: 3.3}
CONMIT = {"O-RAN fixed-priority ConMit": PRI, "O-RAN negotiation-based ConMit": NEG}
PANELS = (
    ("qos", "(a) QoS-based resource optimization",
     BASE / "qos_drb3/results/qos_drb_aggregated.csv"),
    ("nes", "(b) Network energy saving",
     BASE / "usecase_comparison/plot_data/fig5_three_panel_aggregated.csv"),
)


def read_csv(path):
    with Path(path).open(newline="", encoding="utf-8") as h:
        return list(csv.DictReader(h))


def display_stage(stage):
    x = np.asarray(stage, dtype=float)
    return np.where(x <= 2, .30 * (x - 1), .30 + .70 * (x - 2) / 7)


def load_panel(panel, conmit_path):
    data = {}
    for r in read_csv(HERE / f"results/{panel}_summary.csv"):
        data.setdefault(r["method"], []).append((float(r["L_position"]), float(r["mean_percent"])))
    for r in read_csv(conmit_path):
        if r["panel"] != panel:
            continue
        point = (float(r["L_position"]), float(r["mean_normalized_utility"]))
        if r["method"] in CONMIT:
            data.setdefault(CONMIT[r["method"]], []).append(point)
        elif r["method"] == "Quantum-classical hybrid":
            mine = dict(data[QX])[point[0]]
            assert abs(mine - point[1]) < 1e-9, (panel, point, mine)
    return {k: sorted(v) for k, v in data.items()}


def marker_options(method):
    return dict(marker=MARKERS[method], markersize=11.5 if method == EX else 9.8,
                markerfacecolor="none" if method == EX else COLORS[method],
                markeredgecolor=COLORS[method] if method == EX else "white",
                markeredgewidth=2.0 if method == EX else .9)


def legend_handle(method):
    return Line2D([], [], color=COLORS[method], linestyle=STYLES[method], linewidth=WIDTHS[method],
                  **marker_options(method))


def draw(ax, data, title):
    x1, xc = display_stage([1, 1.5])
    ax.axvspan(-.03, xc, facecolor="#FCF4DF", linewidth=0, zorder=0)
    ax.axvspan(xc, 1.012, facecolor="#FAFAFA", linewidth=0, zorder=0)
    for method in (PRI, NEG, UE, LS, QX, EX):
        stage = [p[0] for p in data[method]]
        means = [p[1] for p in data[method]]
        if method != EX:
            ls, lm = list(stage), list(means)
            if method != NEG:
                ls.append(9.)
                lm.append(means[-1])
            ax.plot(display_stage(ls), lm, drawstyle="steps-post", color=COLORS[method],
                    linestyle=STYLES[method], linewidth=WIDTHS[method],
                    zorder=3 if method in (PRI, NEG) else 4)
        for i in range(len(stage)):
            opts = marker_options(method)
            if method == EX:
                opts["markersize"] = 13.0
            if method == PRI and i == 0:
                opts.update(markerfacecolor="none", markeredgecolor=COLORS[PRI], markersize=11.5)
            ax.plot([display_stage([stage[i]])[0]], [means[i]], linestyle="none",
                    color=COLORS[method], zorder=8 if method == EX else 7, **opts)

    at = lambda m: dict(data[m])[1.5]
    labelled = sorted((QX, LS, UE, PRI), key=at)
    for i, method in enumerate(labelled):
        below = i + 1 < len(labelled) and at(labelled[i + 1]) - at(method) < 3.0
        ax.text(xc - .012, at(method) + (-.45 if below else .3), f"{at(method):.1f}%", ha="right",
                va="top" if below else "bottom", fontsize=15, fontweight="bold",
                color="#333333" if method == QX else COLORS[method], zorder=9)
    ax.text(xc - .012, at(QX) + 2.75, f"{at(EX):.1f}%", ha="right", va="bottom",
            fontsize=15, fontweight="bold", color="#9A8A00", zorder=9)

    coord_y, reexec_y = 59.5, 53.0
    coord_color, reexec_color = "#F0A500", "#C98A00"
    ax.annotate("", xy=(xc, coord_y), xytext=(x1, coord_y),
                arrowprops=dict(arrowstyle="<->", color=coord_color, linewidth=1.9))
    ax.text(x1, coord_y + .9, r"Coordination ($\delta_c$)", ha="left", va="bottom",
            fontsize=18, color=coord_color, fontweight="bold")
    x2 = float(display_stage([2.])[0])
    ax.annotate("", xy=(x2, reexec_y), xytext=(x1, reexec_y),
                arrowprops=dict(arrowstyle="<->", color=reexec_color, linewidth=1.9))
    ax.text((x1 + x2) / 2, reexec_y + .9, "xApp re-execution", ha="center", va="bottom",
            fontsize=18, color=reexec_color, fontweight="bold")
    for stage in range(2, 9):
        xa, xb = display_stage([float(stage), float(stage + 1)])
        ax.annotate("", xy=(xb, reexec_y), xytext=(xa, reexec_y),
                    arrowprops=dict(arrowstyle="<->", color=reexec_color, linewidth=1.9))

    ticks = [1., 1.5] + list(range(2, 10))
    ax.set_xlim(-.03, 1.012)
    ax.set_ylim(50., 104.5)
    ax.set_xticks(display_stage(ticks), ["1", r"$1+\delta_c$"] + [str(i) for i in range(2, 10)])
    ax.set_yticks(np.arange(50., 101, 5))
    ax.set_xlabel(r"Near-RT negotiation rounds, $L$", )
    ax.set_ylabel("Utility relative to optimum (%)")
    ax.set_title(title, fontsize=22, pad=12)
    ax.grid(True, axis="both", color="#D7DBE0", alpha=1.0, linewidth=1.0)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_linewidth(1.3)
    order = (QX, EX, LS, UE, PRI, NEG)
    legend = ax.legend([legend_handle(m) for m in order], [LABELS[m] for m in order],
                       loc="lower right", bbox_to_anchor=(.994, .095), ncol=1, frameon=True,
                       framealpha=1.0, fancybox=False, fontsize=15, handlelength=2.6,
                       handletextpad=.7, labelspacing=.3, borderpad=.5)
    legend.get_frame().set_edgecolor("#A3A3A3")
    legend.get_frame().set_linewidth(1.1)
    legend.set_zorder(10)


def main():
    ap = argparse.ArgumentParser(formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=HERE / "figures")
    ap.add_argument("--dpi", type=int, default=500)
    args = ap.parse_args()
    matplotlib.rcParams.update({
        "font.family": "DejaVu Sans", "font.sans-serif": ["DejaVu Sans"],
        "mathtext.fontset": "dejavusans",
        "axes.labelsize": 22, "xtick.labelsize": 18, "ytick.labelsize": 18,
        "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none",
        "savefig.facecolor": "white", "axes.unicode_minus": False,
    })
    fig, axes = plt.subplots(2, 1, figsize=(12.8, 13.8))
    fig.subplots_adjust(left=.092, right=.985, bottom=.07, top=.958, hspace=.32)
    plotted = []
    for ax, (panel, title, conmit) in zip(axes, PANELS):
        data = load_panel(panel, conmit)
        draw(ax, data, title)
        plotted += [{"panel": panel, "method": LABELS[m], "L_position": s, "mean_percent": v}
                    for m in (QX, EX, LS, UE, PRI, NEG) for s, v in data[m]]
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / f"{NAME}_data.csv").open("w", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, fieldnames=list(plotted[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(plotted)
    for ext, kw in (("png", {"dpi": args.dpi}), ("pdf", {}), ("svg", {})):
        fig.savefig(args.out / f"{NAME}.{ext}", **kw)
    fig.savefig(args.out / "preview.png", dpi=110)


if __name__ == "__main__":
    main()
