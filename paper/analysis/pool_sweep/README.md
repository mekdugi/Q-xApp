# Candidate pool size and pool generators

`scripts/pool_sweep.py` runs the Fig. 5 traffic-steering workload (100
networks, seeds 0–99, O-RU capacities 7/7/6) with the coordination rule
`gap_coordination` of
`paper/manuscript/Fig_5/simulations/workload/runner/run_fig5.py`.

## Pool size

Q-xApp pools hold the P distinct samples of highest utility drawn from the
ideal amplified distribution (sampling model of Fig. 5, described in
[METHODS.md](../../manuscript/Fig_5/simulations/coordination/METHODS.md)). Utility after
coordination, % of the centralized optimum (`results/topk_raw.csv`):

| P | 4 | 8 | 16 | 32 |
|---|---:|---:|---:|---:|
| Utility | 91.09 | 94.03 | 96.37 | 98.20 |

The shot counts for these pool sizes are estimated separately, for the
4 UE × 3 O-RU circuit under the IBM Fez noise model, in
[`../pool_shots/`](../pool_shots/README.md).

## Pool generators at P = 16

Same networks and coordination rule for every generator
(`results/pool_summary.json`, `results/pool_raw.csv`). Differences are paired
on the network; the intervals are 95 % percentile bootstrap intervals (2,000
resamples).

| Generator | Pool | Utility (%) | Difference to Q-xApp (pp) | Networks resolved from stored alternatives only |
|---|---|---:|---:|---:|
| `quantum_model` (Q-xApp) | samples of the ideal amplified distribution, 16 distinct of highest utility | 96.37 | – | 30 |
| `kbest_exact` | exact top 16 by utility (full enumeration) | 96.36 | −0.005 [−0.017, +0.004] | 30 |
| `gbls_neighborhood` | deterministic construction and two best-improvement sweeps over one- and two-UE changes | 94.94 | −1.42 [−2.08, −0.79] | 39 |

Fig. 5 of the manuscript compares the Q-xApp pool with the sequential greedy
and pair-swap refinement neighbor pools and the exact top-16 pool.
