from __future__ import annotations
from typing import FrozenSet, Sequence

def best_measured_alternative(portfolio, forbidden: FrozenSet[int]):
    choices = [
        (candidate.utility, -rank, candidate)
        for rank, candidate in enumerate(portfolio)
        if not (candidate.items & forbidden)
    ]
    if not choices:
        return None
    return max(choices, key=lambda item: (item[0], item[1]))[2]


def masked_top1_completion(mod, problem, top1, forbidden: FrozenSet[int]):
    retained = top1.items - forbidden
    return mod.Candidate(
        items=frozenset(retained),
        utility=problem.utility(retained),
        count=0,
        assignment=tuple(
            (uid, ru) for uid, ru in top1.assignment if uid in retained
        ),
    )


def gap_coordination(
    mod,
    network,
    portfolios,
    *,
    feasibility_completion: bool,
    boundary_order: Sequence[int] | None = None,
):
    current = {xid: candidates[0] for xid, candidates in portfolios.items()}
    forbidden = {xid: set() for xid in network.priority}
    rounds = 0
    switches = 0
    measured_switches = 0
    completion_switches = 0
    completion_domains = set()
    cumulative_masked_assignments = 0
    gap_decisions = 0
    non_yielding_retention_decisions = 0
    priority_completion_decisions = 0
    repaired_state_priority_decisions = 0
    current_is_measured = {xid: True for xid in network.priority}
    priority_position = {
        xid: position for position, xid in enumerate(network.priority)
    }
    if boundary_order is None:
        boundary_order = tuple(sorted(network.boundary_ids))
    if (len(boundary_order) != len(network.boundary_ids)
            or set(boundary_order) != set(network.boundary_ids)):
        raise ValueError("boundary_order must contain every boundary UE exactly once")
    boundary_position = {
        uid: position for position, uid in enumerate(boundary_order)
    }

    for _ in range(len(network.boundary_ids) + 1):
        plan = {
            xid: mod.project_candidate(current[xid], current[xid].items)
            for xid in network.priority
        }
        conflict_map = mod.conflicts(network, plan)
        if not conflict_map:
            mod.validate_plan(network, plan)
            return plan, {
                "resolved": True,
                "rounds": rounds,
                "switches": switches,
                "measured_switches": measured_switches,
                "completion_switches": completion_switches,
                "completion_domains": len(completion_domains),
                "cumulative_masked_assignments": cumulative_masked_assignments,
                "gap_decisions": gap_decisions,
                "non_yielding_retention_decisions": non_yielding_retention_decisions,
                "priority_completion_decisions": priority_completion_decisions,
                "repaired_state_priority_decisions": repaired_state_priority_decisions,
                "unresolved_conflicts": 0,
            }

        uid = min(conflict_map, key=lambda value: boundary_position[value])
        owners = sorted(conflict_map[uid])
        if len(owners) != 2:
            raise AssertionError("Every boundary UE must be shared by exactly two domains.")

        alternatives = {}
        for xid in owners:
            excluded = frozenset(forbidden[xid] | {uid})
            alternatives[xid] = best_measured_alternative(
                portfolios[xid], excluded
            )

        if alternatives[owners[0]] is None and alternatives[owners[1]] is None:
            if not feasibility_completion:
                return plan, {
                    "resolved": False,
                    "rounds": rounds,
                    "switches": switches,
                    "measured_switches": measured_switches,
                    "completion_switches": completion_switches,
                    "completion_domains": len(completion_domains),
                    "cumulative_masked_assignments": cumulative_masked_assignments,
                    "gap_decisions": gap_decisions,
                    "non_yielding_retention_decisions": non_yielding_retention_decisions,
                    "priority_completion_decisions": priority_completion_decisions,
                    "repaired_state_priority_decisions": repaired_state_priority_decisions,
                    "unresolved_conflicts": len(conflict_map),
                    "reason": "neither_owner_has_an_admissible_measured_alternative",
                }
            winner = min(owners, key=lambda xid: priority_position[xid])
            priority_completion_decisions += 1
        elif alternatives[owners[0]] is None or alternatives[owners[1]] is None:
            winner = next(xid for xid in owners if alternatives[xid] is None)
            non_yielding_retention_decisions += 1
        elif all(current_is_measured[xid] for xid in owners):
            gaps = {
                xid: current[xid].utility - alternatives[xid].utility
                for xid in owners
            }
            winner = max(
                owners, key=lambda xid: (gaps[xid], -priority_position[xid])
            )
            gap_decisions += 1
        else:
            winner = min(owners, key=lambda xid: priority_position[xid])
            repaired_state_priority_decisions += 1

        loser = owners[1] if winner == owners[0] else owners[0]
        if alternatives[loser] is None and not feasibility_completion:
            return plan, {
                "resolved": False,
                "rounds": rounds,
                "switches": switches,
                "measured_switches": measured_switches,
                "completion_switches": completion_switches,
                "completion_domains": len(completion_domains),
                "cumulative_masked_assignments": cumulative_masked_assignments,
                "gap_decisions": gap_decisions,
                "non_yielding_retention_decisions": non_yielding_retention_decisions,
                "priority_completion_decisions": priority_completion_decisions,
                "repaired_state_priority_decisions": repaired_state_priority_decisions,
                "unresolved_conflicts": len(conflict_map),
                "reason": "selected_loser_has_no_admissible_measured_alternative",
            }

        forbidden[loser].add(uid)
        if alternatives[loser] is not None:
            current[loser] = alternatives[loser]
            current_is_measured[loser] = True
            measured_switches += 1
        else:
            current[loser] = masked_top1_completion(
                mod,
                network.xapps[loser],
                portfolios[loser][0],
                frozenset(forbidden[loser]),
            )
            current_is_measured[loser] = False
            completion_switches += 1
            completion_domains.add(loser)
            cumulative_masked_assignments += len(
                portfolios[loser][0].items & forbidden[loser]
            )
        switches += 1
        rounds += 1

    raise AssertionError("Boundary-UE coordination exceeded its termination bound.")


def validate_action(problem, action):
    if not action.items.issubset(problem.item_ids):
        raise AssertionError("Local action includes an invisible UE.")
    assignment = dict(action.assignment)
    if set(assignment) != set(action.items):
        raise AssertionError("Local action has incomplete assignments.")
    used = [0] * len(problem.ru_capacities)
    for uid, ru in assignment.items():
        used[ru] += problem.weights[uid]
    if any(used[ru] > problem.ru_capacities[ru] for ru in range(len(used))):
        raise AssertionError("Local action violates an O-RU PRB budget.")
