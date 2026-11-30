from __future__ import annotations

import heapq
from itertools import combinations

EPS = 1e-12
NEG_INF = float("-inf")


def best_fit(u, util, weights, remaining):
    best, best_value = -1, None
    for c, cap in enumerate(remaining):
        v = util[u][c]
        if v is None or cap < weights[u]:
            continue
        if best_value is None or v > best_value:
            best, best_value = c, v
    return best


def sequential_greedy(order, weights, util, capacities):
    remaining = list(capacities)
    placed = {}
    for u in order:
        c = best_fit(u, util, weights, remaining)
        if c >= 0:
            remaining[c] -= weights[u]
            placed[u] = c
    return placed


def link_swap(order, weights, util, capacities):
    ids = tuple(order)
    rank = {u: i for i, u in enumerate(ids)}
    m = len(capacities)
    assigned = {u: -1 for u in ids}
    loads = [0] * m
    links = sorted((-util[u][c], rank[u], c) for u in ids for c in range(m) if util[u][c] is not None)
    for _, r, c in links:
        u = ids[r]
        if assigned[u] < 0 and loads[c] + weights[u] <= capacities[c]:
            assigned[u] = c
            loads[c] += weights[u]
    initial = dict(assigned)

    def val(u, c):
        if c < 0:
            return 0.0
        v = util[u][c]
        return NEG_INF if v is None else v

    accepted = 0
    for _ in range(3):
        changed = False
        for i, a in enumerate(ids):
            for c in range(m):
                current = assigned[a]
                if c == current or loads[c] + weights[a] > capacities[c]:
                    continue
                if val(a, c) > val(a, current) + EPS:
                    if current >= 0:
                        loads[current] -= weights[a]
                    loads[c] += weights[a]
                    assigned[a] = c
                    accepted += 1
                    changed = True
            for b in ids[i + 1:]:
                ca, cb = assigned[a], assigned[b]
                if ca == cb:
                    continue
                if ca >= 0 and loads[ca] - weights[a] + weights[b] > capacities[ca]:
                    continue
                if cb >= 0 and loads[cb] - weights[b] + weights[a] > capacities[cb]:
                    continue
                if val(a, cb) + val(b, ca) > val(a, ca) + val(b, cb) + EPS:
                    if ca >= 0:
                        loads[ca] += weights[b] - weights[a]
                    if cb >= 0:
                        loads[cb] += weights[a] - weights[b]
                    assigned[a], assigned[b] = cb, ca
                    accepted += 1
                    changed = True
        if not changed:
            break
    for c in range(m):
        assert loads[c] == sum(weights[u] for u in ids if assigned[u] == c) <= capacities[c]
    before = sum(val(u, initial[u]) for u in ids)
    after = sum(val(u, assigned[u]) for u in ids)
    assert after + EPS >= before
    return {u: c for u, c in assigned.items() if c >= 0}, {"accepted": accepted, "improvement": after - before}


def neighbour_pool(order, weights, util, capacities, base, p):
    ids = tuple(order)
    base = {u: base[u] for u in ids if u in base}
    base_left = list(capacities)
    for u, c in base.items():
        base_left[c] -= weights[u]
    base_util = sum(util[u][c] for u, c in base.items())
    heap = []
    generated = 0

    def consider(flips):
        nonlocal generated
        generated += 1
        left = list(base_left)
        value = base_util
        added = []
        for u in flips:
            if u in base:
                left[base[u]] += weights[u]
                value -= util[u][base[u]]
        for u in flips:
            if u not in base:
                c = best_fit(u, util, weights, left)
                if c < 0:
                    return
                left[c] -= weights[u]
                value += util[u][c]
                added.append((u, c))
        if len(base) + sum(-1 if u in base else 1 for u in flips) == 0:
            return
        entry = (value, -generated, flips, tuple(added))
        if len(heap) < p:
            heapq.heappush(heap, entry)
        elif entry[:2] > heap[0][:2]:
            heapq.heapreplace(heap, entry)

    consider(())
    for u in ids:
        consider((u,))
    for pair in combinations(ids, 2):
        consider(pair)
    pool = []
    for value, _, flips, added in sorted(heap, key=lambda e: (e[0], e[1]), reverse=True):
        assign = {u: c for u, c in base.items() if u not in flips}
        assign.update(added)
        pool.append((value, tuple(sorted(assign.items()))))
    return pool
