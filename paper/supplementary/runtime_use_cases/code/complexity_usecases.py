#!/usr/bin/env python3
import json
import math
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

C0, TAU = 0.182, 12.5


def ts(n):
    m = max(2.0, n / 10)
    w, k = math.log2(n), math.log2(m)
    d = 2 * n * w + 2 * w + 2 * k + 2 * m + math.log2(n * k) + 3
    return d, 17 * n * m + 6 * n, (math.ceil(k) + 7) * n + 2 * m


def nes(n):
    w = math.log2(n)
    return 4 * n * w + 4 * w + 7, 40 * n, 8 * n + 4


def qos(r):
    ll = math.log2(math.log2(r))
    return 4 * r * (1 + ll) + 3 * ll + 4, 34 * r + 12, 2 * (math.ceil(math.log2(r)) + 7) + 2


CASES = {"TS": ts, "QoS-RA": qos, "NES": nes}


def t_circuit(f, x, tau=TAU):
    return tau * f(x)[0]


def t_total(f, x, tau=TAU):
    d, e, p = f(x)
    return C0 * e + tau * d + C0 * p


def t_hungarian(x):
    return 0.364 * x ** 3


def crossing(q, f, tau=TAU):
    g = lambda x: q(f, x, tau) - t_hungarian(x)
    first = next(n for n in range(4, 100001) if g(n) <= 0)
    a, b = first - 1.0, float(first)
    for _ in range(60):
        mid = (a + b) / 2
        a, b = (a, mid) if g(mid) <= 0 else (mid, b)
    return round(b, 2), first


SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
COLORS = {"TS": "#2a78d6", "QoS-RA": "#1baf7a", "NES": "#eda100"}


PLOT_LABELS = {"TS": "TS", "QoS-RA": "QoS-RO", "NES": "NES"}


def plot(out):
    x = np.arange(4, 1001)
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                         "ytick.color": INK2, "text.color": INK})
    fig, ax = plt.subplots(figsize=(7.2, 4.6), dpi=200)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    for name, f in CASES.items():
        ax.plot(x, [t_total(f, v) / 1e3 for v in x], color=COLORS[name], linewidth=2, zorder=3,
                label=f"Q-xApp, {PLOT_LABELS[name]} (encoding + circuit + decoding)")
    for name, f in CASES.items():
        ax.plot(x, [t_circuit(f, v) / 1e3 for v in x], color=COLORS[name], linewidth=1.3, linestyle=":", zorder=3,
                label=f"Q-xApp, {PLOT_LABELS[name]}, circuit only")
    ax.plot(x, [t_hungarian(v) / 1e3 for v in x], color="#eb6834", linewidth=2, zorder=2, label="Hungarian")
    box = {"boxstyle": "round,pad=0.2", "facecolor": SURFACE, "edgecolor": "none"}
    offsets = {"TS": (-58, 6), "QoS-RA": (-70, 22), "NES": (12, -22)}
    for name, f in CASES.items():
        xc, first = crossing(t_total, f)
        yc = t_total(f, xc) / 1e3
        ax.plot([xc], [yc], marker="o", markersize=7, color=INK, markeredgecolor=SURFACE, markeredgewidth=1.5,
                zorder=5)
        ax.annotate(f"{PLOT_LABELS[name]}: {first}", (xc, yc), xytext=offsets[name], textcoords="offset points", fontsize=9,
                    bbox=box, zorder=6, arrowprops={"arrowstyle": "-", "color": INK2, "linewidth": 0.7})
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(4, 1000)
    ax.set_ylim(1e-2, 1e4)
    ax.set_xlabel("Problem size (N UEs; R DRBs for QoS-RO)")
    ax.set_ylabel("Analytical computation-kernel runtime (µs)")
    ax.grid(True, which="major", color=GRID, linewidth=0.8, zorder=0)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(loc="upper left", frameon=False, fontsize=7.5)
    ax.set_title("Analytical trends: operation counts × 0.182 ns, circuit depth × 12.5 ns", fontsize=9.5, color=INK2,
                 loc="left")
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)


def main(outdir):
    plot(os.path.join(outdir, "complexity_usecases.png"))
    report = {}
    for name, f in CASES.items():
        report[name] = {
            "circuit_only": {str(tau): crossing(t_circuit, f, tau) for tau in (12.5, 50.0)},
            "with_encoding_decoding": {str(tau): crossing(t_total, f, tau) for tau in (12.5, 50.0)},
            "terms_us": [{"x": v, "encoding": C0 * f(v)[1] / 1e3, "circuit": TAU * f(v)[0] / 1e3,
                          "decoding": C0 * f(v)[2] / 1e3, "hungarian": t_hungarian(v) / 1e3}
                         for v in (20, 30, 100, 1000)],
        }
    with open(os.path.join(outdir, "complexity_usecases.json"), "w", encoding="utf-8") as s:
        json.dump(report, s, indent=1)
        s.write("\n")
    for name, r in report.items():
        print(name, "circuit", r["circuit_only"], "| with enc/dec", r["with_encoding_decoding"])
        for row in r["terms_us"]:
            print("   ", {k: round(v, 3) for k, v in row.items()})


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
