from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
REPO = BASE
FINAL = (REPO / "workload"
         / "runner/run_fig5.py")
sys.path.insert(0, str(HERE))
import heuristic_pools as hp

P = 16
ORDERS = 20
T95 = 1.984217


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class Encoder:
    def __init__(self, panel):
        self.panel = panel
        if panel == "qos":
            q = load("r34_qos", BASE / "qos_drb3/qos_drb_coordination.py")
            self.f, self.m, self.q = q.f, q.m, q
            self.seeds = range(100, 200)
        else:
            self.f = load(f"r34_final_{panel}", FINAL)
            self.m = self.f.load_module(f"r34_source_{panel}", self.f.DEFAULT_SOURCE)
            self.seeds = range(100, 200) if panel == "nes" else range(0, 100)

    def build(self, seed):
        if self.panel == "qos":
            return self.q.build(seed)[0]
        n = self.m.generate_network(seed)
        if self.panel == "nes":
            for p in n.xapps.values():
                p.ru_capacities = (7, 7, 0)
        return n

    def util(self, problem):
        if self.panel == "qos":
            return problem.drb_value
        return {u: (problem.values[u],) * len(problem.ru_capacities) for u in problem.item_ids}

    def enumerate(self, problem):
        return self.m.enumerate_feasible(problem)

    def plan_utility(self, network, plan):
        return self.m.plan_utility(network, plan)


def check_pool(enc, problem, pool, util):
    assert 1 <= len(pool) <= P and len({c.items for c in pool}) == len(pool)
    assert all(a.utility + 1e-9 >= b.utility for a, b in zip(pool, pool[1:]))
    for c in pool:
        placed = dict(c.assignment)
        assert c.items and set(placed) == set(c.items) <= set(problem.item_ids)
        used = [0] * len(problem.ru_capacities)
        for u, r in placed.items():
            assert util[u][r] is not None
            used[r] += problem.weights[u]
        assert all(a <= b for a, b in zip(used, problem.ru_capacities))
        assert abs(sum(util[u][r] for u, r in placed.items()) - c.utility) < 1e-9


def coordinate(enc, network, pools, optimum):
    m, f = enc.m, enc.f
    safe, _, conflicts = m.safe_core_and_priority(network, pools)
    plan, meta = f.gap_coordination(m, network, pools, feasibility_completion=True)
    _, strict = f.gap_coordination(m, network, pools, feasibility_completion=False)
    m.validate_plan(network, plan)
    assert meta["resolved"] and not m.conflicts(network, plan)
    utility = enc.plan_utility(network, plan)
    assert utility <= optimum + m.EXACT_TOLERANCE
    return {"L1_percent": 100.0 * enc.plan_utility(network, safe) / optimum,
            "coordinated_percent": 100.0 * utility / optimum,
            "initial_conflicts": len(conflicts),
            "completion_used": int(meta["completion_switches"] > 0),
            "stored_only_resolved": int(bool(strict["resolved"]))}


def run_seed(enc, seed):
    m, f = enc.m, enc.f
    n = enc.build(seed)
    enumerated = {x: enc.enumerate(n.xapps[x]) for x in n.priority}
    options, bits = m.central_local_options(n, enumerated)
    optimum, _, _ = m.centralized_optimum(n, options, bits)
    local_opt = {x: float(max(enumerated[x][1])) for x in n.priority}
    util = {x: enc.util(n.xapps[x]) for x in n.priority}
    rows = []

    def add(method, order_index, pools):
        for x in n.priority:
            check_pool(enc, n.xapps[x], pools[x], util[x])
            assert pools[x][0].utility <= local_opt[x] + 1e-9
        rows.append({"panel": enc.panel, "seed": seed, "method": method, "order_index": order_index,
                     "centralized_utility": optimum,
                     "top1_local_percent": statistics.fmean(
                         100.0 * pools[x][0].utility / local_opt[x] for x in n.priority),
                     "mean_pool_size": statistics.fmean(len(pools[x]) for x in n.priority),
                     **coordinate(enc, n, pools, optimum)})

    add("qxapp", -1, {x: f.utility_ranked_portfolio(m, n.xapps[x], seed, enumerated[x], P)[0]
                      for x in n.priority})
    exact = {}
    for x in n.priority:
        subsets, utilities, assignments = enumerated[x]
        best = sorted((i for i in range(len(subsets)) if subsets[i]),
                      key=lambda i: (-float(utilities[i]), i))[:P]
        exact[x] = [m.Candidate(items=subsets[i], utility=float(utilities[i]), count=0,
                                assignment=assignments[i]) for i in best]
    add("exact", -1, exact)

    ids = tuple(sorted(n.memberships))
    for rep in range(ORDERS):
        perm = tuple(int(u) for u in m.stable_rng(seed, 1701, rep).permutation(ids))
        rank = {u: i for i, u in enumerate(perm)}
        for method in ("ue_seq", "local_search"):
            pools = {}
            for x in n.priority:
                p = n.xapps[x]
                order = tuple(sorted(p.item_ids, key=rank.__getitem__))
                if method == "ue_seq":
                    base = hp.sequential_greedy(order, p.weights, util[x], p.ru_capacities)
                else:
                    base, _ = hp.link_swap(order, p.weights, util[x], p.ru_capacities)
                raw = hp.neighbour_pool(order, p.weights, util[x], p.ru_capacities, base, P)
                pools[x] = [m.Candidate(items=frozenset(u for u, _ in a), utility=v, count=0, assignment=a)
                            for v, a in raw]
            add(method, rep, pools)
    return rows


def summarize(rows):
    out = []
    for method in ("qxapp", "exact", "ue_seq", "local_search"):
        for stage, field in ((1.0, "L1_percent"), (1.5, "coordinated_percent")):
            per_seed = {}
            for r in rows:
                if r["method"] == method:
                    per_seed.setdefault(r["seed"], []).append(r[field])
            means = [statistics.fmean(v) for _, v in sorted(per_seed.items())]
            mean = statistics.fmean(means)
            half = T95 * statistics.stdev(means) / math.sqrt(len(means))
            out.append({"panel": rows[0]["panel"], "method": method, "L_position": stage,
                        "networks": len(means),
                        "orders_per_network": len(next(iter(per_seed.values()))),
                        "mean_percent": mean, "ci95_lower": mean - half, "ci95_upper": mean + half})
    return out


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser(formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--panel", choices=("qos", "nes", "ts"), required=True)
    ap.add_argument("--seeds", type=int, default=100)
    ap.add_argument("--out", type=Path, default=HERE / "results")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    enc = Encoder(args.panel)
    start = time.perf_counter()
    rows = []
    for i, seed in enumerate(list(enc.seeds)[:args.seeds], 1):
        rows += run_seed(enc, seed)
        if i % 10 == 0:
            print(f"{args.panel}: {i} networks, {time.perf_counter() - start:.0f}s", flush=True)
    summary = summarize(rows)
    write_csv(args.out / f"{args.panel}_raw.csv", rows)
    write_csv(args.out / f"{args.panel}_summary.csv", summary)
    print(json.dumps([{k: r[k] for k in ("method", "L_position", "mean_percent")} for r in summary], indent=1))


if __name__ == "__main__":
    main()
