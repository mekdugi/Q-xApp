#!/usr/bin/env python3
import csv
import json
import math
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

C0, TAU = 0.182, 12.5
ENC_PER_ENTRY, ENC_PER_UE = 17, 6


def m_of(n):
    return max(2.0, n / 10)


def depth_ts(n):
    m = m_of(n)
    w, k = math.log2(n), math.log2(m)
    return 2 * n * w + 2 * w + 2 * k + 2 * m + math.log2(n * k) + 3


def enc_ops(n):
    return ENC_PER_ENTRY * n * m_of(n) + ENC_PER_UE * n


def dec_ops(n):
    m = m_of(n)
    return (math.ceil(math.log2(m)) + 7) * n + 2 * m


def t_depth(n, tau=TAU):
    return tau * depth_ts(n)


def t_quantum(n, tau=TAU):
    return C0 * enc_ops(n) + tau * depth_ts(n) + C0 * dec_ops(n)


def t_exact(n):
    return C0 * 2 * n ** 3


def t_local(n, passes=3):
    m = m_of(n)
    links = n * m
    ops = 16 * links + 9 * links * math.log2(links) + 6 * n + passes * (
        14 * n * m + n * (n - 1) / 2 * (5 + 16 * (1 - 1 / m)))
    return C0 * ops


def t_ue_order(n):
    m = m_of(n)
    return C0 * (m + 8 * n * m + 10 * n)


def crossing(f, q=t_quantum, tau=TAU, lo=4.0):
    g = lambda x: q(x, tau) - f(x)
    first_int = next((n for n in range(int(lo), 100001) if g(n) <= 0), None)
    if first_int is None:
        return None, None
    a, b = max(lo, first_int - 1.0), float(first_int)
    if g(a) <= 0:
        return a, first_int
    for _ in range(60):
        mid = (a + b) / 2
        a, b = (a, mid) if g(mid) <= 0 else (mid, b)
    return round(b, 2), first_int


SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
BLUE, ORANGE, AQUA, YELLOW = "#2a78d6", "#eb6834", "#1baf7a", "#eda100"


def plot(out, show_depth):
    n = np.arange(4, 1001)
    series = [
        ("Q-xApp (encoding + circuit + decoding)", BLUE, "-", 2,
         [t_quantum(x) for x in n]),
        ("Hungarian", ORANGE, "-", 2, [t_exact(x) for x in n]),
        ("Pair-swap refinement", AQUA, "--", 2, [t_local(x) for x in n]),
        ("Sequential greedy", YELLOW, "-.", 2, [t_ue_order(x) for x in n]),
    ]
    if show_depth:
        series.insert(1, ("Q-xApp, circuit only", BLUE, ":", 1.3, [t_depth(x) for x in n]))
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                         "ytick.color": INK2, "text.color": INK})
    fig, ax = plt.subplots(figsize=(7.2, 4.6), dpi=200)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    for label, color, style, width, y in series:
        ax.plot(n, np.array(y) / 1e3, color=color, linestyle=style, linewidth=width, label=label, zorder=3)
    box = {"boxstyle": "round,pad=0.2", "facecolor": SURFACE, "edgecolor": "none"}
    for f, off in ((t_exact, (-62, 14)), (t_local, (14, -20))):
        x, first = crossing(f)
        y = t_quantum(x) / 1e3
        ax.plot([x], [y], marker="o", markersize=8, color=INK, markeredgecolor=SURFACE, markeredgewidth=2, zorder=5)
        ax.annotate(f"N = {first}", (x, y), xytext=off, textcoords="offset points", fontsize=9, bbox=box, zorder=6,
                    arrowprops={"arrowstyle": "-", "color": INK2, "linewidth": 0.7})
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(4, 1000)
    ax.set_ylim(1e-3, 1e4)
    ax.set_xlabel("Number of UEs N  (M = N/10 O-RUs)")
    ax.set_ylabel("Analytical computation-kernel runtime (µs)")
    ax.grid(True, which="major", color=GRID, linewidth=0.8, zorder=0)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(loc="upper left", frameon=False, fontsize=8)
    ax.set_title("Analytical trends: operation counts × 0.182 ns, circuit depth × 12.5 ns",
                 fontsize=9.5, color=INK2, loc="left")
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)


def main(outdir):
    plot(os.path.join(outdir, "complexity_encdec.png"), show_depth=False)
    plot(os.path.join(outdir, "complexity_encdec_with_depth.png"), show_depth=True)
    with open(os.path.join(outdir, "complexity_encdec_curves.csv"), "w", newline="", encoding="utf-8") as s:
        w = csv.writer(s)
        w.writerow(["N", "qxapp_total_ns", "encoding_ns", "circuit_ns_tau12.5", "decoding_ns", "exact_ns",
                    "local_P3_ns", "ue_order_ns"])
        for n in range(4, 1001):
            w.writerow([n, t_quantum(n), C0 * enc_ops(n), t_depth(n), C0 * dec_ops(n), t_exact(n), t_local(n),
                        t_ue_order(n)])
    methods = {"exact": t_exact, "local_P3": t_local, "ue_order": t_ue_order}
    report = {
        "c0_ns": C0, "tau_ns": TAU,
        "encoding_ops": "17 NM + 6 N", "decoding_ops": "(ceil(log2 M) + 7) N + 2 M",
        "crossings_first_integer_N": {tau: {k: crossing(f, t_quantum, tau)[1] for k, f in methods.items()}
                                      for tau in (12.5, 50.0)},
        "crossings_continuous_N": {tau: {k: crossing(f, t_quantum, tau)[0] for k, f in methods.items()}
                                   for tau in (12.5, 50.0)},
        "crossings_circuit_only_first_integer_N": {tau: {k: crossing(f, t_depth, tau)[1] for k, f in methods.items()}
                                                   for tau in (12.5, 50.0)},
        "table_us": [{"N": n, "qxapp_total": t_quantum(n) / 1e3, "encoding": C0 * enc_ops(n) / 1e3,
                      "circuit": t_depth(n) / 1e3, "decoding": C0 * dec_ops(n) / 1e3, "exact": t_exact(n) / 1e3,
                      "local": t_local(n) / 1e3, "ue_order": t_ue_order(n) / 1e3}
                     for n in (4, 10, 20, 50, 100, 200, 400, 1000)],
    }
    with open(os.path.join(outdir, "complexity_encdec.json"), "w", encoding="utf-8") as s:
        json.dump(report, s, indent=1)
        s.write("\n")
    print(json.dumps({k: report[k] for k in ("crossings_first_integer_N", "crossings_continuous_N",
                                             "crossings_circuit_only_first_integer_N")}, indent=1))
    for row in report["table_us"]:
        print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in row.items()})


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
