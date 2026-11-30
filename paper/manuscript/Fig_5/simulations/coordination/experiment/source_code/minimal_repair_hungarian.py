from __future__ import annotations
from collections import defaultdict
from typing import Iterable, FrozenSet
import numpy as np
from scipy.optimize import linear_sum_assignment

def greedy_pack(problem, items: Iterable[int]):
    order = sorted(
        items,
        key=lambda uid: (
            -problem.weights[uid],
            -problem.values[uid] / problem.weights[uid],
            -problem.values[uid],
            uid,
        ),
    )
    remaining = list(problem.ru_capacities)
    assignment = []
    for uid in order:
        demand = problem.weights[uid]
        feasible = [
            ru for ru, capacity in enumerate(remaining) if capacity >= demand
        ]
        if not feasible:
            return None
        ru = min(feasible, key=lambda index: (remaining[index] - demand, index))
        remaining[ru] -= demand
        assignment.append((uid, ru))
    return assignment, remaining


def minimal_repair_hungarian_action(mod, problem, forbidden: FrozenSet[int] = frozenset()):
    allowed = tuple(uid for uid in problem.item_ids if uid not in forbidden)
    if not allowed:
        return mod.LocalAction(items=frozenset(), assignment=tuple()), {
            "allowed_ues": 0,
            "demand_copies": 0,
            "fully_selected_before_repair": 0,
            "repair_drops": 0,
            "refills": 0,
            "swap_used": False,
            "fully_selected_items": (),
            "partially_selected_before_repair": 0,
            "physical_slots": sum(problem.ru_capacities),
            "matching_calls": 0,
            "packing_calls": 0,
        }

    copies = []
    for uid in allowed:
        copies.extend(
            (uid, copy_index) for copy_index in range(problem.weights[uid])
        )
    real_slots = []
    for ru, capacity in enumerate(problem.ru_capacities):
        real_slots.extend((ru, slot) for slot in range(capacity))

    n_rows = len(copies)
    n_real = len(real_slots)
    score = np.zeros((n_rows, n_real + n_rows), dtype=float)
    for row, (uid, copy_index) in enumerate(copies):
        density = problem.values[uid] / problem.weights[uid]
        for column, (ru, slot) in enumerate(real_slots):
            score[row, column] = (
                density
                + 1.0e-11 * (2 - ru)
                + 1.0e-13 * (problem.ru_capacities[ru] - slot)
                - 1.0e-15 * copy_index
            )

    rows, columns = linear_sum_assignment(score, maximize=True)
    physical_count = defaultdict(int)
    for row, column in zip(rows, columns):
        if column < n_real:
            uid, _ = copies[int(row)]
            physical_count[uid] += 1

    selected = {
        uid for uid in allowed if physical_count[uid] == problem.weights[uid]
    }

    packed = greedy_pack(problem, selected)
    drops = 0
    while packed is None and selected:
        loser = min(
            selected,
            key=lambda uid: (
                problem.values[uid] / problem.weights[uid],
                problem.values[uid],
                -problem.weights[uid],
                uid,
            ),
        )
        selected.remove(loser)
        drops += 1
        packed = greedy_pack(problem, selected)

    if packed is None:
        assignment, remaining = [], list(problem.ru_capacities)
    else:
        assignment, remaining = packed

    action = mod.LocalAction(items=frozenset(selected), assignment=tuple(sorted(assignment)))
    return action, {
        "allowed_ues": len(allowed),
        "demand_copies": n_rows,
        "physical_slots": n_real,
        "fully_selected_before_repair": sum(physical_count[u] == problem.weights[u] for u in allowed),
        "partially_selected_before_repair": sum(0 < physical_count[u] < problem.weights[u] for u in allowed),
        "fully_selected_items": tuple(u for u in allowed if physical_count[u] == problem.weights[u]),
        "repair_drops": drops,
        "refills": 0,
        "swap_used": False,
        "matching_calls": 1,
        "packing_calls": drops + 1,
    }
