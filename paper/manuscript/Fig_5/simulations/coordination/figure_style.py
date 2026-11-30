#!/usr/bin/env python3
from __future__ import annotations

import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
NAME = "Fig5_coordination"

Q8, Q16, Q32 = "qxapp_p8", "qxapp_p16", "qxapp_p32"
EX, HEUR = "exact_topp_p16", "ue_order_nbhd_p16"
LS = "local_search_nbhd_p16"
PRI, NEG = "fixed_priority_conmit", "negotiation_conmit"
POOL_METHODS = [Q8, Q16, Q32, EX, HEUR, LS]
ORDER = POOL_METHODS + [PRI, NEG]
LABELS = {
    Q8: "Q-xApp top-8", Q16: "Q-xApp top-16", Q32: "Q-xApp top-32",
    EX: "Classical exact top-16", HEUR: "Sequential greedy + neighborhood, top-16",
    LS: "Pair-swap refinement + neighborhood, top-16",
    PRI: "Fixed-priority ConMit", NEG: "Negotiation-based ConMit",
}
RED, BLUE, YELLOW, GREY, GREEN = "#DE2D26", "#1F5FBF", "#D6C000", "#757575", "#2CA02C"
LIGHT_RED, DARK_RED = "#F08080", "#A50F15"
SKY_BLUE = "#56B4E9"
COLORS = {Q8: LIGHT_RED, Q16: RED, Q32: DARK_RED, EX: YELLOW, HEUR: SKY_BLUE, LS: BLUE, PRI: GREY, NEG: GREEN}
STYLES = {Q8: "-", Q16: "-", Q32: "-", EX: "none",
          HEUR: "-", LS: "-", PRI: (0, (6.0, 2.0, 1.3, 2.0)), NEG: (0, (6.0, 3.0))}
MARKERS = {Q8: "v", Q16: "o", Q32: "^", EX: "D", HEUR: "P", LS: "X", PRI: "s", NEG: "^"}
WIDTHS = {Q8: 2.2, Q16: 2.8, Q32: 2.2, EX: 0, HEUR: 2.8, LS: 2.8, PRI: 2.2, NEG: 2.4}


def read_csv(path):
    with Path(path).open(newline="") as f:
        return list(csv.DictReader(f))


def display_stage(stage):
    x = np.asarray(stage, dtype=float)
    return np.where(x <= 2, .30 * (x - 1), .30 + .70 * (x - 2) / 7)


def value(rows, method, stage=1.5):
    return next(r["mean_percent"] for r in rows if r["method_key"] == method and r["L_position"] == stage)


def marker_options(method):
    return dict(marker=MARKERS[method], markersize=8.8 if method == EX else 7.5,
                markerfacecolor="none" if method == EX else COLORS[method],
                markeredgecolor=COLORS[method] if method == EX else "white",
                markeredgewidth=1.6 if method == EX else .8)


def legend_handle(method):
    return Line2D([], [], color=COLORS[method], linestyle=STYLES[method], linewidth=WIDTHS[method],
                  **marker_options(method))


def plot(rows, ymin=65.):
    matplotlib.rcParams.update({
        "font.family": "DejaVu Sans", "font.sans-serif": ["DejaVu Sans"],
        "mathtext.fontset": "dejavusans", "font.size": 12,
        "axes.labelsize": 16, "xtick.labelsize": 13, "ytick.labelsize": 13,
        "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none",
        "savefig.facecolor": "white", "axes.unicode_minus": False,
    })
    fig = plt.figure(figsize=(12.8, 7.2))
    ax = fig.add_axes([.087, .285, .892, .685])
    x1, xc = display_stage([1, 1.5])
    ax.axvspan(-.03, xc, facecolor="#FCF4DF", linewidth=0, zorder=0)
    ax.axvspan(xc, 1.012, facecolor="#FAFAFA", linewidth=0, zorder=0)

    for method in [PRI, NEG, HEUR, LS, Q8, Q32, Q16, EX]:
        points = [r for r in rows if r["method_key"] == method]
        stage = [r["L_position"] for r in points]
        means = [r["mean_percent"] for r in points]
        if method != EX:
            line_stage, line_means = list(stage), list(means)
            if method != NEG:
                line_stage.append(9.)
                line_means.append(means[-1])
            ax.plot(display_stage(line_stage), line_means, drawstyle="steps-post",
                    color=COLORS[method], linestyle=STYLES[method], linewidth=WIDTHS[method],
                    zorder=3 if method in (PRI, NEG) else 4)
        indices = [1] if method in (Q8, Q32) else range(len(stage))
        for i in indices:
            opts = marker_options(method)
            if method == EX:
                opts["markersize"] = 10.2
            if method == PRI and i == 0:
                opts.update(markerfacecolor="none", markeredgecolor=GREY, markersize=9)
            ax.plot([display_stage([stage[i]])[0]], [means[i]], linestyle="none",
                    color=COLORS[method], zorder=8 if method == EX else 7, **opts)

    for method in [Q32, Q16, Q8, LS, HEUR, PRI]:
        y = value(rows, method)
        color = "#333333" if method == Q16 else COLORS[method]
        ax.text(xc-.012, y+.23, f"{y:.1f}%", ha="right", va="bottom",
                fontsize=12.0, color=color, zorder=9)

    assert round(value(rows, Q16), 1) == round(value(rows, EX), 1) == 96.4
    assert value(rows, NEG, 7) < value(rows, Q16) < value(rows, NEG, 8)

    coord_y, reexec_y = 60.0, 54.5
    coord_color, reexec_color = "#C58A00", "#A97700"
    ax.annotate("", xy=(xc, coord_y), xytext=(x1, coord_y),
                arrowprops=dict(arrowstyle="<->", color=coord_color, linewidth=1.45))
    ax.text((x1+xc)/2, coord_y+.7, r"Coordination ($\delta_c$)", ha="center", va="bottom",
            fontsize=12.0, color=coord_color, fontweight="bold")
    x2 = float(display_stage([2.])[0])
    ax.annotate("", xy=(x2, reexec_y), xytext=(x1, reexec_y),
                arrowprops=dict(arrowstyle="<->", color=reexec_color, linewidth=1.45))
    ax.text((x1+x2)/2, reexec_y+.8, "xApp re-execution", ha="center", va="bottom",
            fontsize=12.4, color=reexec_color, fontweight="bold")
    for stage in range(2, 9):
        xa, xb = display_stage([float(stage), float(stage+1)])
        ax.annotate("", xy=(xb, reexec_y), xytext=(xa, reexec_y),
                    arrowprops=dict(arrowstyle="<->", color=reexec_color, linewidth=1.45))

    ticks = [1., 1.5] + list(range(2, 10))
    ax.set_xlim(-.03, 1.012)
    ax.set_ylim(ymin, 101.5)
    ax.set_xticks(display_stage(ticks), ["1", r"$1+\delta_c$"]+[str(i) for i in range(2, 10)])
    ax.set_yticks(np.arange(ymin, 101, 5))
    ax.set_xlabel(r"Near-RT negotiation rounds, $L$", labelpad=9)
    ax.set_ylabel("Utility relative to optimum (%)", labelpad=10)
    ax.grid(axis="y", color="#D5D7D9", linewidth=.65)
    ax.grid(axis="x", color="#E3E4E6", linewidth=.55)
    ax.set_axisbelow(True)
    ax.tick_params(direction="out", length=4, width=.9)
    for spine in ax.spines.values():
        spine.set_linewidth(1.0)

    legend_panel = fig.add_axes([0, .020, 1, .160])
    legend_panel.set_axis_off()
    groups = [
        ("Q-xApp pools", [Q8, Q16, Q32], ["Top-8", "Top-16", "Top-32"]),
        ("Classical pools, top-16", [EX, HEUR, LS], ["Exact top-16", "Sequential greedy + neighborhood", "Pair-swap refinement + neighborhood"]),
        ("ConMit baselines", [PRI, NEG], ["Fixed-priority", "Negotiation-based"]),
    ]
    legends = []
    for index, (title, methods, labels) in enumerate(groups):
        legend = legend_panel.legend([legend_handle(m) for m in methods], labels, title=title,
                            bbox_to_anchor=(0, .92), bbox_transform=legend_panel.transAxes,
                            loc="upper left", frameon=False,
                            borderaxespad=0, handlelength=3.0, handletextpad=.8,
                            labelspacing=.45, fontsize=11.0, title_fontsize=11.6,
                            alignment="left")
        if index < len(groups)-1:
            legend_panel.add_artist(legend)
        legends.append(legend)
        legend.get_title().set_color("#222222")
        legend.get_title().set_fontweight("bold")

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    widths = [legend.get_window_extent(renderer).width / fig.bbox.width for legend in legends]
    gap, padding = .035, .020
    panel_width = sum(widths) + 2 * gap + 2 * padding
    plot_center = ax.get_position().x0 + ax.get_position().width / 2
    legend_panel.set_position([plot_center-panel_width/2, .020, panel_width, .160])
    legend_panel.add_patch(FancyBboxPatch((0, 0), 1, 1,
                          boxstyle="round,pad=0.001,rounding_size=0.025",
                          transform=legend_panel.transAxes, linewidth=1.0,
                          edgecolor="#AEB7C1", facecolor="#FCFCFD", clip_on=False))
    cursor = padding
    for index, (legend, width) in enumerate(zip(legends, widths)):
        legend.set_bbox_to_anchor((cursor/panel_width, .92), transform=legend_panel.transAxes)
        if index < len(legends)-1:
            x = (cursor+width+gap/2) / panel_width
            legend_panel.plot([x,x], [.13,.87], transform=legend_panel.transAxes,
                              color="#D3D9E0", linewidth=.85, clip_on=False)
        cursor += width + gap

    OUT.mkdir(exist_ok=True)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    panel_box = legend_panel.get_window_extent(renderer)
    xlabel_box = ax.xaxis.label.get_window_extent(renderer)
    assert xlabel_box.y0 > panel_box.y1 + 4, "Legend overlaps the x-axis label"
    for legend in legends:
        bounds = legend.get_window_extent(renderer)
        assert bounds.x0 > panel_box.x0 and bounds.x1 < panel_box.x1
        assert bounds.y0 > panel_box.y0 and bounds.y1 < panel_box.y1
    for left, right in zip(legends, legends[1:]):
        assert left.get_window_extent(renderer).x1 < right.get_window_extent(renderer).x0
    for ext, kwargs in [("png", {"dpi": 600}), ("pdf", {}), ("svg", {})]:
        fig.savefig(OUT / f"{NAME}.{ext}", **kwargs)
    fig.savefig(OUT / "preview.png", dpi=170)
    plt.close(fig)
