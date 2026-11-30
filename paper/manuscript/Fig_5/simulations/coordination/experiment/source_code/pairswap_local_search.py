EPS = 1e-12


def link_swap(ids, weights, utility, capacities):
    ids = tuple(sorted(ids))
    m = len(capacities)
    assigned = {u: -1 for u in ids}
    loads = [0] * m
    links = sorted(((-utility[u][c], u, c) for u in ids for c in range(m)))
    for _, u, c in links:
        if assigned[u] < 0 and loads[c] + weights[u] <= capacities[c]:
            assigned[u] = c
            loads[c] += weights[u]
    initial = dict(assigned)
    meta = dict(passes=0, additions=0, relocations=0, admission_swaps=0,
                assigned_swaps=0, relocation_checks=0, swap_checks=0)

    def val(u, c):
        return 0.0 if c < 0 else utility[u][c]

    def check():
        actual = [sum(weights[u] for u in ids if assigned[u] == c) for c in range(m)]
        assert loads == actual
        assert all(0 <= x <= cap for x, cap in zip(loads, capacities))

    for _ in range(3):
        meta['passes'] += 1
        changed = False
        for i, a in enumerate(ids):
            for c in range(m):
                meta['relocation_checks'] += 1
                current = assigned[a]
                if c == current or loads[c] + weights[a] > capacities[c]:
                    continue
                if val(a, c) > val(a, current) + EPS:
                    if current >= 0:
                        loads[current] -= weights[a]
                    loads[c] += weights[a]
                    assigned[a] = c
                    meta['additions' if current < 0 else 'relocations'] += 1
                    changed = True
                    check()
            for b in ids[i+1:]:
                meta['swap_checks'] += 1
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
                    meta['admission_swaps' if ca < 0 or cb < 0 else 'assigned_swaps'] += 1
                    changed = True
                    check()
        if not changed:
            break
    check()
    before = sum(val(u, initial[u]) for u in ids)
    after = sum(val(u, assigned[u]) for u in ids)
    assert after + EPS >= before
    meta.update(link_start_utility=before, improved_utility=after,
                improvement=after-before,
                link_start_assignment=tuple((u, initial[u]) for u in ids if initial[u] >= 0))
    return {u: c for u, c in assigned.items() if c >= 0}, meta


def action(mod, problem):
    utility = {u: [problem.values[u]] * len(problem.ru_capacities) for u in problem.item_ids}
    assigned, meta = link_swap(problem.item_ids, problem.weights, utility, problem.ru_capacities)
    return mod.LocalAction(frozenset(assigned), tuple(sorted(assigned.items()))), meta
