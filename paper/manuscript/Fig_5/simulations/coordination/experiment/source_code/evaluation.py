import csv
import statistics
from pathlib import Path
from types import SimpleNamespace
import workload as mod
import coordinator as fin

def coordinate(mod, fin, network, portfolios, optimum):
    safe_plan, _, initial_conflicts = mod.safe_core_and_priority(network, portfolios)
    plan, meta = fin.gap_coordination(mod, network, portfolios, feasibility_completion=True)
    _, strict = fin.gap_coordination(mod, network, portfolios, feasibility_completion=False)
    mod.validate_plan(network, plan)
    utility = mod.plan_utility(network, plan)
    if utility > optimum + mod.EXACT_TOLERANCE:
        raise AssertionError("coordinated plan exceeds the centralized optimum")
    return {
        "util_L1_percent": 100.0 * mod.plan_utility(network, safe_plan) / optimum,
        "util_coord_percent": 100.0 * utility / optimum,
        "initial_conflicts": len(initial_conflicts),
        "selected_ues": sum(len(a.items) for a in plan.values()),
        "completion_resolved": bool(meta["resolved"]),
        "completion_switches": meta["completion_switches"],
        "measured_switches": meta["measured_switches"],
        "cumulative_masked_assignments": meta["cumulative_masked_assignments"],
        "gap_decisions": meta["gap_decisions"],
        "strict_resolved": bool(strict["resolved"]),
        "strict_unresolved_boundary_ues": strict["unresolved_conflicts"],
    }

t34=SimpleNamespace(coordinate=coordinate)

def read_csv(path):
    with Path(path).open(newline='') as f:return list(csv.DictReader(f))

def restore(candidates,physical_ids):
    return [mod.Candidate(items=frozenset(physical_ids[u] for u in c.items),utility=c.utility,count=c.count,
                          assignment=tuple(sorted((physical_ids[u],ru) for u,ru in c.assignment))) for c in candidates]

def evaluate(network,portfolios,optimum,local_exact):
    for xid,ps in portfolios.items():
        p=network.xapps[xid]
        assert ps and len({c.items for c in ps})==len(ps)
        assert all(ps[i].utility+1e-9>=ps[i+1].utility for i in range(len(ps)-1))
        for c in ps:
            assert c.items and c.items.issubset(p.item_ids)
            assert abs(p.utility(c.items)-c.utility)<1e-9
            assert c.utility<=local_exact[xid]+1e-9
            assert len(c.assignment)==len(c.items) and set(dict(c.assignment))==set(c.items)
            loads=[0,0,0]
            for uid,ru in c.assignment:
                assert ru in (0,1,2)
                loads[ru]+=p.weights[uid]
            assert all(a<=b for a,b in zip(loads,p.ru_capacities))
    c=t34.coordinate(mod,fin,network,portfolios,optimum)
    assert c['completion_resolved']
    return {
        'initial_percent':c['util_L1_percent'],'coordinated_percent':c['util_coord_percent'],
        'initial_conflicting_ues':c['initial_conflicts'],
        'local_top1_percent_of_exact':statistics.fmean(100*ps[0].utility/local_exact[x] for x,ps in portfolios.items()),
        'mean_pool_size':statistics.fmean(len(ps) for ps in portfolios.values()),
        'min_pool_size':min(len(ps) for ps in portfolios.values()),
        'initial_boundary_claims':sum(len(ps[0].items & network.boundary_ids) for ps in portfolios.values()),
        'completion_switches':c['completion_switches'],
        'stored_only_resolved_percent':100*int(c['strict_resolved']),
        'completion_used_percent':100*int(c['completion_switches']>0),
        'strict_unresolved_boundary_ues':c['strict_unresolved_boundary_ues'],
        'selected_ues':c['selected_ues'],
    }

def write_csv(path,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
