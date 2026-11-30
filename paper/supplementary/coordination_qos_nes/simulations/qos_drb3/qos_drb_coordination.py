import argparse
import csv
import importlib.util
import json
import pathlib
import sys
import time
from collections import defaultdict

import numpy as np
from scipy.optimize import linear_sum_assignment

HERE = pathlib.Path(__file__).resolve().parent


def find_repository_root():
    for candidate in HERE.parents:
        if (candidate / 'workload').is_dir():
            return candidate
    raise FileNotFoundError('Run inside the repository containing the frozen Fig. 5 release.')


ROOT = find_repository_root()
FINAL = ROOT / ('workload/'
                'runner/run_fig5.py')
spec = importlib.util.spec_from_file_location('fig5_qos_final', FINAL)
f = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = f
spec.loader.exec_module(f)
m = f.load_module('fig5_qos_source', f.DEFAULT_SOURCE)

SEEDS = tuple(range(100, 200))
STAGES = tuple(range(1, 10))
DRB_BUDGETS = (7, 7, 6)
CLASS_PROBABILITIES = (0.5, 0.3, 0.2)
CLASS_LABELS = (1, 2, 4)
CLASS_NAME = {1: 'best_effort', 2: 'gbr', 4: 'delay_critical'}
FITNESS = {
    4: (1.5, 1.3, 1.1),
    2: (1.1, 1.25, 1.0),
    1: (0.8, 0.9, 1.0),
}
N_DRB = len(DRB_BUDGETS)


def build(seed):
    n = m.generate_network(seed)
    uids = sorted(n.memberships)
    labels = dict(zip(uids, m.stable_rng(seed, 900).choice(
        list(CLASS_LABELS), size=len(uids), p=list(CLASS_PROBABILITIES))))
    for p in n.xapps.values():
        p.ru_capacities = DRB_BUDGETS
        p.drb_value = {}
        for uid in p.item_ids:
            rate = p.values[uid]
            p.drb_value[uid] = tuple(
                None if a is None else rate * a for a in FITNESS[int(labels[uid])])
            p.values[uid] = max(v for v in p.drb_value[uid] if v is not None)
    return n, {uid: int(label) for uid, label in labels.items()}


def assignment_utility(problem, assignment):
    return float(sum(problem.drb_value[uid][d] for uid, d in assignment))


def local_table(problem):
    cached = getattr(problem, '_qos_table', None)
    if cached is not None:
        return cached
    items = problem.item_ids
    index = {uid: i for i, uid in enumerate(items)}
    per_drb = []
    for d, budget in enumerate(DRB_BUDGETS):
        valid = [uid for uid in items if problem.drb_value[uid][d] is not None
                 and problem.weights[uid] <= budget]
        entries = {0: (0.0, ())}
        stack = [(0, 0, 0.0, ())]
        while stack:
            start, used, value, chosen = stack.pop()
            for j in range(start, len(valid)):
                uid = valid[j]
                w = problem.weights[uid]
                if used + w > budget:
                    continue
                nxt = chosen + (uid,)
                mask = 0
                for v in nxt:
                    mask |= 1 << index[v]
                val = value + problem.drb_value[uid][d]
                entries[mask] = (val, nxt)
                stack.append((j + 1, used + w, val, nxt))
        per_drb.append(entries)

    def combine(left, right):
        lm = np.fromiter(left.keys(), dtype=np.int64)
        lv = np.array([left[k][0] for k in left])
        rm = np.fromiter(right.keys(), dtype=np.int64)
        rv = np.array([right[k][0] for k in right])
        best = {}
        for i in range(len(lm)):
            ok = (rm & lm[i]) == 0
            masks = rm[ok] | lm[i]
            vals = rv[ok] + lv[i]
            for mk, vl, j in zip(masks.tolist(), vals.tolist(), np.nonzero(ok)[0].tolist()):
                cur = best.get(mk)
                if cur is None or vl > cur[0] + 1e-12:
                    best[mk] = (vl, (int(lm[i]), int(rm[j])))
        return best

    def expand(table_a, table_b, combined, tag_a, tag_b):
        out = {}
        for mk, (val, (ma, mb)) in combined.items():
            out[mk] = (val, (tag_a(table_a, ma), tag_b(table_b, mb)))
        return out

    leaf = lambda d: (lambda table, mk: tuple((uid, d) for uid in table[mk][1]))
    acc = {mk: (v, leaf(0)(per_drb[0], mk)) for mk, (v, _) in per_drb[0].items()}
    for d in range(1, N_DRB):
        merged = combine(acc, per_drb[d])
        acc = {mk: (v, acc[a][1] + leaf(d)(per_drb[d], b)) for mk, (v, (a, b)) in merged.items()}
    table = {mk: (v, tuple(sorted(a))) for mk, (v, a) in acc.items()}
    problem._qos_table = (items, index, table)
    return problem._qos_table


def enumerate_feasible(problem, forbidden=frozenset()):
    items, index, table = local_table(problem)
    fmask = 0
    for uid in forbidden:
        if uid in index:
            fmask |= 1 << index[uid]
    subsets, utilities, assignments = [], [], []
    for mk in sorted(table):
        if mk & fmask:
            continue
        val, assignment = table[mk]
        subsets.append(frozenset(uid for uid, _ in assignment))
        utilities.append(val)
        assignments.append(assignment)
    return subsets, np.asarray(utilities, dtype=float), assignments


def optimal_local_action(problem, forbidden=frozenset()):
    subsets, utilities, assignments = enumerate_feasible(problem, forbidden)
    best = int(np.argmax(utilities))
    return m.LocalAction(items=subsets[best], assignment=assignments[best])


def validate_action(problem, action):
    if not action.items.issubset(problem.item_ids):
        raise AssertionError('Local action includes an invisible UE.')
    assignment = dict(action.assignment)
    if set(assignment) != set(action.items):
        raise AssertionError('Local action has incomplete DRB mappings.')
    used = [0] * N_DRB
    for uid, d in assignment.items():
        if d not in range(N_DRB) or problem.drb_value[uid][d] is None:
            raise AssertionError('Flow mapped to an invalid DRB.')
        used[d] += problem.weights[uid]
    if any(used[d] > DRB_BUDGETS[d] for d in range(N_DRB)):
        raise AssertionError('DRB PRB budget violated.')


def validate_plan(network, plan, *, require_conflict_free=True):
    if set(plan) != set(network.priority):
        raise AssertionError('A complete ten-domain plan is required.')
    for xid, action in plan.items():
        validate_action(network.xapps[xid], action)
    if require_conflict_free and m.conflicts(network, plan):
        raise AssertionError('Boundary conflict remains in a coordinated plan.')


def plan_utility(network, plan):
    return float(sum(assignment_utility(network.xapps[xid], a.assignment)
                     for xid, a in plan.items()))


def candidate_from_action(problem, action):
    return m.Candidate(items=action.items,
                       utility=assignment_utility(problem, action.assignment),
                       count=1, assignment=action.assignment)


def greedy_pack(problem, items):
    order = sorted(items, key=lambda uid: (-problem.weights[uid], -problem.values[uid], uid))
    remaining = list(DRB_BUDGETS)
    assignment = []
    for uid in order:
        w = problem.weights[uid]
        feasible = [d for d in range(N_DRB)
                    if problem.drb_value[uid][d] is not None and remaining[d] >= w]
        if not feasible:
            return None
        d = max(feasible, key=lambda k: (problem.drb_value[uid][k], -(remaining[k] - w), -k))
        remaining[d] -= w
        assignment.append((uid, d))
    return assignment, remaining


def bounded_hungarian_action(mod, problem, forbidden=frozenset()):
    allowed = tuple(uid for uid in problem.item_ids if uid not in forbidden)
    if not allowed:
        return m.LocalAction(items=frozenset(), assignment=tuple()), {}
    copies = [(uid, c) for uid in allowed for c in range(problem.weights[uid])]
    slots = [(d, s) for d, b in enumerate(DRB_BUDGETS) for s in range(b)]
    n_rows, n_real = len(copies), len(slots)
    score = np.zeros((n_rows, n_real + n_rows))
    for r, (uid, c) in enumerate(copies):
        for col, (d, s) in enumerate(slots):
            v = problem.drb_value[uid][d]
            score[r, col] = -1.0e9 if v is None else (
                v / problem.weights[uid] - 1.0e-13 * s - 1.0e-15 * c)
    rows, cols = linear_sum_assignment(score, maximize=True)
    count = defaultdict(int)
    for r, col in zip(rows, cols):
        if col < n_real and score[r, col] > -1.0e8:
            count[copies[int(r)][0]] += 1
    selected = {uid for uid in allowed if count[uid] == problem.weights[uid]}

    density = lambda uid: problem.values[uid] / problem.weights[uid]
    packed = greedy_pack(problem, selected)
    while packed is None and selected:
        selected.remove(min(selected, key=lambda uid: (density(uid), problem.values[uid], uid)))
        packed = greedy_pack(problem, selected)
    assignment, remaining = packed if packed is not None else ([], list(DRB_BUDGETS))

    def place(uid, rem):
        w = problem.weights[uid]
        feasible = [d for d in range(N_DRB)
                    if problem.drb_value[uid][d] is not None and rem[d] >= w]
        if not feasible:
            return None
        return max(feasible, key=lambda k: (problem.drb_value[uid][k], -(rem[k] - w), -k))

    def refill(assignment, remaining, selected):
        for uid in sorted((u for u in allowed if u not in selected),
                          key=lambda u: (-density(u), -problem.values[u], u)):
            d = place(uid, remaining)
            if d is None:
                continue
            remaining[d] -= problem.weights[uid]
            assignment.append((uid, d))
            selected.add(uid)

    refill(assignment, remaining, selected)
    where = dict(assignment)
    best = None
    for inc in (u for u in allowed if u not in selected):
        for ev in selected:
            trial = list(remaining)
            trial[where[ev]] += problem.weights[ev]
            d = place(inc, trial)
            if d is None:
                continue
            gain = problem.drb_value[inc][d] - problem.drb_value[ev][where[ev]]
            if gain <= 1.0e-15:
                continue
            key = (gain, -inc, -ev)
            if best is None or key > best[0]:
                best = (key, inc, ev, d)
    if best is not None:
        _, inc, ev, d = best
        remaining[where[ev]] += problem.weights[ev]
        remaining[d] -= problem.weights[inc]
        assignment = [(u, k) for u, k in assignment if u != ev] + [(inc, d)]
        selected.remove(ev)
        selected.add(inc)
        refill(assignment, remaining, selected)
    action = m.LocalAction(items=frozenset(selected), assignment=tuple(sorted(assignment)))
    return action, {}


m.enumerate_feasible = enumerate_feasible
m.optimal_local_action = optimal_local_action
m.validate_plan = validate_plan
m.plan_utility = plan_utility
m.candidate_from_action = candidate_from_action
f.bounded_hungarian_action = bounded_hungarian_action
f.validate_action = validate_action


def evaluate(seed, crosscheck=False):
    n, labels = build(seed)
    enumerated = {x: enumerate_feasible(n.xapps[x]) for x in n.priority}
    options, bits = m.central_local_options(n, enumerated)
    opt, optplan, _ = m.centralized_optimum(n, options, bits)
    validate_plan(n, optplan)
    milp_difference = None
    if crosscheck:
        other, otherplan = m.centralized_optimum_configuration_milp(n, options, bits)
        validate_plan(n, otherplan)
        milp_difference = abs(opt - other)
        assert milp_difference <= m.EXACT_TOLERANCE

    ports = {x: f.utility_ranked_portfolio(m, n.xapps[x], seed, enumerated[x], 16)[0]
             for x in n.priority}
    hybrid_safe, _, _ = m.safe_core_and_priority(n, ports)
    hybrid, meta = f.gap_coordination(m, n, ports, feasibility_completion=True)

    hp = {}
    for x in n.priority:
        action, _ = bounded_hungarian_action(m, n.xapps[x])
        validate_action(n.xapps[x], action)
        hp[x] = [candidate_from_action(n.xapps[x], action)]
    safe, priority, _ = m.safe_core_and_priority(n, hp)
    trace, reruns = f.negotiation_trace(m, n, hp, safe)

    rows = []

    def add(method, stage, plan, used=0, total=0):
        validate_plan(n, plan)
        assert not m.conflicts(n, plan)
        utility = plan_utility(n, plan)
        assert utility <= opt + m.EXACT_TOLERANCE
        rows.append({'seed': seed, 'method': method, 'L_position': stage,
                     'centralized_utility': opt, 'utility': utility,
                     'normalized_utility': 100.0 * utility / opt,
                     'selected_ues': sum(len(a.items) for a in plan.values()),
                     'used_local_reexecutions': used,
                     'total_triggered_local_reexecutions': total,
                     'milp_dp_abs_difference': milp_difference})

    add(f.HYBRID, 1.0, hybrid_safe)
    add(f.HYBRID, 1.5, hybrid)
    add(f.PRIORITY, 1.0, safe, total=reruns)
    add(f.PRIORITY, 1.5, priority, total=reruns)
    for stage in STAGES:
        plan, used = f.plan_at_stage(trace, stage)
        add(f.NEGOTIATION, float(stage), plan, used, reruns)
    return rows, {'seed': seed, 'gap_coordination_resolved': meta['resolved'],
                  'class_counts': {CLASS_NAME[c]: sum(1 for v in labels.values() if v == c)
                                   for c in CLASS_LABELS}}


def aggregate(raw):
    grouped = defaultdict(list)
    for r in raw:
        grouped[(r['method'], r['L_position'])].append(r)
    rng = np.random.default_rng(m.BOOTSTRAP_SEED)
    out = []
    for (method, stage), rows in sorted(grouped.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        vals = np.array([r['normalized_utility'] for r in rows])
        boots = rng.choice(vals, size=(m.BOOTSTRAP_SAMPLES, len(vals))).mean(axis=1)
        out.append({'panel': 'qos', 'method': method, 'L_position': stage, 'seeds': len(rows),
                    'mean_normalized_utility': float(vals.mean()),
                    'ci95_lower': float(np.percentile(boots, 2.5)),
                    'ci95_upper': float(np.percentile(boots, 97.5)),
                    'mean_selected_ues': float(np.mean([r['selected_ues'] for r in rows])),
                    'mean_used_local_reexecutions': float(np.mean([r['used_local_reexecutions'] for r in rows])),
                    'maximum_total_triggered_local_reexecutions': int(max(r['total_triggered_local_reexecutions'] for r in rows))})
    return out


def write_csv(path, rows):
    with path.open('w', newline='', encoding='utf-8') as h:
        w = csv.DictWriter(h, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', type=int, nargs='*', default=list(SEEDS))
    ap.add_argument('--output', type=pathlib.Path, default=HERE / 'results')
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    raw, meta = [], []
    for i, seed in enumerate(args.seeds):
        rows, info = evaluate(seed, crosscheck=(i == 0))
        raw += rows
        meta.append(info)
        if (i + 1) % 10 == 0:
            print(json.dumps({'completed': i + 1, 'elapsed_s': round(time.perf_counter() - start, 1)}), flush=True)
    write_csv(args.output / 'qos_drb_raw.csv', raw)
    agg = aggregate(raw)
    write_csv(args.output / 'qos_drb_aggregated.csv', agg)
    (args.output / 'run_info.json').write_text(json.dumps({
        'seeds': args.seeds, 'drb_budgets': DRB_BUDGETS,
        'class_probabilities': dict(zip([CLASS_NAME[c] for c in CLASS_LABELS], CLASS_PROBABILITIES)),
        'fitness': {CLASS_NAME[c]: v for c, v in FITNESS.items()},
        'K': 16, 'shots': m.SHOTS, 'amplification_rounds': m.AMPLIFICATION_ROUNDS,
        'milp_crosscheck_seed': args.seeds[0],
        'all_gap_coordination_resolved': all(x['gap_coordination_resolved'] for x in meta),
        'per_seed': meta,
        'environment': {'python': sys.version, 'numpy': np.__version__},
        'elapsed_seconds': time.perf_counter() - start,
    }, indent=2), encoding='utf-8')
    for r in agg:
        print(f"{r['method']:32s} L={r['L_position']:<4} {r['mean_normalized_utility']:.2f}")


if __name__ == '__main__':
    main()
