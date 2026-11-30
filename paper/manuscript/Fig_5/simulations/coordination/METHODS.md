# Fig. 5 methods and their implementation

## Sequential greedy + neighborhood

Uses `ue_order_greedy` in `experiment/source_code/ue_id_order.py`. UEs are
processed once in the given UE ID order, and each is assigned to the feasible
O-RU with the highest utility; ties go to the lower O-RU ID. In this Fig. 5
workload the UE utility does not depend on the O-RU, so the first feasible
O-RU is chosen. A UE with no feasible O-RU is skipped. The processing order is
not sorted by utility or utility/PRB.

## Pair-swap refinement + neighborhood

`experiment/source_code/pairswap_local_search.py` ports `link_swap` from
`references/circuit/ts_low_complexity.cpp` to weighted optional assignment.

1. Sort all UE–O-RU links by utility in descending order, breaking ties by UE
   ID and then O-RU ID. Build the initial solution by assigning unassigned UEs
   to links whose capacity allows it.
2. Make at most three passes. In UE ID order, test moving each UE to another
   O-RU, then test swaps with later UEs. Unassigned UEs are included with
   utility 0 and O-RU label −1.
3. Apply a change as soon as it satisfies the weighted PRB capacity and
   increases utility by more than 1e-12. Stop when a pass makes no change.

There are no neutral moves, best-swap search, restarts, or extra refills.
`verify_port.py` checks that the port gives the same assignments as the
original C++ on 300 unit-demand TS inputs, 150 of them with ties.

On this Fig. 5 data, none of the 21,000 local-search initial solutions was
improved further. The search was run; it simply kept the initial solution. The
move and swap counts and the improvement column of the raw data show this.

## Shared neighborhood

Both methods use `neighbourhood_from_base` in
`experiment/source_code/hungarian_neighborhood.py`; the same function is
applied to both initial solutions regardless of the file name.

- Generate the initial solution and the candidates obtained by flipping the
  inclusion of one or two UEs.
- Release the PRBs of removed UEs first, then place added UEs in ID order on
  the first feasible O-RU. Remaining UEs are not moved.
- Drop infeasible and empty candidates. Keep the 16 highest-utility
  candidates, earlier generated ones first on ties. The initial solution is
  not forced into the pool.
- Exact packers, enumeration, exact local solvers, and the central optimal
  solver are blocked while building the pool. Feasibility and duplicate UE
  sets are checked separately.

The plotted starting point is the safe-core value of the best candidate in the
pool, not of the initial solution. Distinguish `base_initial_percent` from
`initial_percent` in `raw.csv`.

## Q-xApp, P = 8, 16, 32

Uses `utility_ranked_portfolio` in `baselines/runner.py` and
`amplified_probabilities` and `stable_rng` of the frozen workload. For a
feasible subset with utility U, 1,024 multinomial samples are drawn from the
ideal distribution p ∝ exp[2R(U/U* − 1)] with R = 22. Only observed nonempty
candidates are kept; they are sorted by utility (descending), count
(descending), and canonical index (ascending), and the top P are stored. The
same samples are used for every P. If fewer than P candidates are observed,
only those are stored.

Enumeration is used to evaluate this probability model numerically.

## Classical exact top-16

Enumerate all feasible nonempty subsets and keep the 16 with the highest
utility, breaking ties by canonical index. `baselines/recompute.py` uses the
same selection rule as `pool_kbest_exact` in
`../../../../analysis/pool_sweep/scripts/pool_sweep.py` and reuses the frozen
enumeration.

## Shared pool coordination

Q-xApp, exact, Sequential greedy, and pair-swap refinement all use
`gap_coordination(..., feasibility_completion=True)`. Starting from each
domain's best candidate, every boundary-UE conflict compares the pool
alternatives that give the UE up and their utility losses. If only one side
can give it up, the other side keeps it; if both can, the side with the larger
loss keeps it. If neither side has a stored alternative, the fixed domain
priority decides the keeper, and completion removes the boundary UE from the
loser's original best candidate. The resulting state is not scored as a new
pool candidate.

The raw data also keep the stored-only result and whether completion was
used. The figure shows the common final result including completion. The
verification compares the function ASTs of the two coordinator copies to
confirm they are identical.

## Fixed-priority and negotiation-based ConMit

Both curves keep `bounded_hungarian_action` of the Fig. 5 workload and its
control flow: a slot-expanded Hungarian relaxation per PRB with a bounded
whole-UE feasibility repair.

In fixed priority, the higher-priority domain keeps the boundary UE and the
lower-priority duplicate is removed. Negotiation forbids already kept
boundary UEs one after another and reruns the same bounded Hungarian in the
conflicting domain, keeping the feasible incumbent with the higher utility.
`negotiation_trace` and `plan_at_stage` define the points L = 1…9, where
L − 1 is the number of allowed local re-executions.

## Central optimum and statistics

Every y value is a percentage of the feasible central optimal utility of the
network. The full rerun checks that the central frontier DP and the
configuration MILP agree for every seed. Re-labeling UE IDs does not change
the physical problem, so the same optimum is used. The optimum is never an
input to heuristic candidate selection.

For Sequential greedy and pair-swap refinement, the 20 re-labeled runs are first averaged
within a network. The confidence interval is therefore computed over the 100
network means, not over 2,000 samples. The other six curves use the 100
results with the original IDs. Aggregation and fixed settings are described
in the [README](README.md).
