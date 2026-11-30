import heapq
from itertools import combinations

def first_fit(remaining, demand):
    for ru, capacity in enumerate(remaining):
        if capacity >= demand:
            return ru
    return -1


def neighbourhood_from_base(item_ids, weights, values, capacities, base_assignment, p):
    if p < 1:
        raise ValueError("pool size P must be >= 1")
    ids = sorted(item_ids)
    base = dict(base_assignment)
    base_left = list(capacities)
    for uid, ru in base.items():
        base_left[ru] -= weights[uid]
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
