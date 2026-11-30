from __future__ import annotations

import heapq
import time
from itertools import combinations
from typing import Dict, Sequence


def first_fit(remaining, demand):
    for ru, cap in enumerate(remaining):
        if cap >= demand:
            return ru
    return -1


def ue_order_greedy(item_ids: Sequence[int], weights: Dict[int, int], values: Dict[int, float], capacities: Sequence[int]):
    remaining = list(capacities)
    placed = {}
    for uid in item_ids:
        ru = first_fit(remaining, weights[uid])
        if ru >= 0:
            remaining[ru] -= weights[uid]
            placed[uid] = ru
    return placed, remaining


def neighbourhood_pool(item_ids, weights, values, capacities, p):
    if p < 1:
        raise ValueError("pool size P must be >= 1")
    ids = sorted(item_ids)
    base, base_left = ue_order_greedy(ids, weights, values, capacities)
    base_util = sum(values[u] for u in base)
    heap = []
    generated = feasible = 0

    def consider(flips):
        nonlocal generated, feasible
        generated += 1
        left = list(base_left)
        util = base_util
        added = []
        for uid in flips:
            if uid in base:
                left[base[uid]] += weights[uid]
                util -= values[uid]
        for uid in flips:
            if uid not in base:
                ru = first_fit(left, weights[uid])
                if ru < 0:
                    return
                left[ru] -= weights[uid]
                util += values[uid]
                added.append((uid, ru))
        size = len(base) + sum(-1 if u in base else 1 for u in flips)
        if size == 0:
            return
        feasible += 1
        entry = (util, -generated, flips, tuple(added))
        if len(heap) < p:
            heapq.heappush(heap, entry)
        elif entry[:2] > heap[0][:2]:
            heapq.heapreplace(heap, entry)

    consider(())
    for u in ids:
        consider((u,))
    for u, v in combinations(ids, 2):
        consider((u, v))
    pool = []
    for util, _, flips, added in sorted(heap, key=lambda e: (e[0], e[1]), reverse=True):
        removed = set(u for u in flips if u in base)
        assign = {u: ru for u, ru in base.items() if u not in removed}
        assign.update(added)
        pool.append((util, tuple(sorted(assign.items()))))
    return pool, {"ues": len(ids), "start_selected": len(base), "candidates_generated": generated,
                  "candidates_feasible": feasible}


def pool_ue_order_neighbourhood(mod, fin, problem, seed, enumerated, p):
    start = time.perf_counter()
    pool, counters = neighbourhood_pool(problem.item_ids, problem.weights, problem.values,
                                        problem.ru_capacities, p)
    elapsed = time.perf_counter() - start
    retained = [mod.Candidate(items=frozenset(u for u, _ in a), utility=util, count=0, assignment=a)
                for util, a in pool]
    return retained, {**counters, "generation_seconds": elapsed}
