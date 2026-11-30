#!/usr/bin/env python3
import csv
import json
import math
import sys

C0 = 0.182


def m_of(n):
    return max(2.0, n / 10)


def depth_ts(n):
    m = m_of(n)
    w, k = math.log2(n), math.log2(m)
    return 2 * n * w + 2 * w + 2 * k + 2 * m + math.log2(n * k) + 3


def local_blocks(n, passes=3):
    m = m_of(n)
    links = n * m
    return {"A_links": 8 * links, "B_sort": 9 * links * math.log2(links), "C_scan": 8 * links + 6 * n,
            "D_relocation": passes * 14 * n * m,
            "E_swap": passes * n * (n - 1) / 2 * (5 + 16 * (1 - 1 / m))}


def greedy_blocks(n):
    m = m_of(n)
    return {"A_reset": m, "B_scan": 8 * n * m, "C_ue": 10 * n}


def t_exact(n):
    return C0 * 2 * n ** 3


def t_local(n, passes=3):
    return C0 * sum(local_blocks(n, passes).values())


def t_greedy(n):
    return C0 * sum(greedy_blocks(n).values())


def t_quantum(n, tau):
    return tau * depth_ts(n)


def crossing(f, tau, lo=4.0, hi=1e6):
    g = lambda x: t_quantum(x, tau) - f(x)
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


def main(report, curves):
    out = {"c0_ns": C0, "crossings": {}, "sensitivity": {}, "blocks_N100": {}, "smooth": {}}
    for tau in (12.5, 50.0):
        out["crossings"]["tau%g" % tau] = {name: crossing(f, tau) for name, f in
                                           (("exact", t_exact), ("local_P3", t_local), ("ue_order", t_greedy))}
        out["sensitivity"]["tau%g" % tau] = {
            **{"local_P%d" % p: crossing(lambda x, p=p: t_local(x, p), tau)[1] for p in (1, 2, 3)}}
    out["blocks_N100"] = {"local": local_blocks(100), "greedy": greedy_blocks(100)}
    out["table_us"] = [{"N": n, "quantum": t_quantum(n, 12.5) / 1e3, "exact": t_exact(n) / 1e3,
                        "local": t_local(n) / 1e3, "ue_order": t_greedy(n) / 1e3}
                       for n in (4, 10, 20, 50, 100, 200, 400, 1000)]
    with open(curves, "w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["N", "quantum_ns_tau12.5", "exact_ns", "local_P3_ns", "ue_order_ns"])
        for n in range(4, 1001):
            writer.writerow([n, t_quantum(n, 12.5), t_exact(n), t_local(n), t_greedy(n)])
    with open(report, "w", encoding="utf-8") as stream:
        json.dump(out, stream, indent=1)
        stream.write("\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:3])
