# Candidate pools for QoS and energy-saving coordination

Compares Q-xApp with classical candidate pools on the QoS flow–DRB and
energy-saving workloads, in the same format as Fig. 5 of the manuscript.

![figure](figures/fig_pools.png)

## Settings

- Workloads: (a) QoS flow–DRB assignment with three DRBs (`qos_drb3`);
  (b) fixed-sleep assignment with capacities 7/7/0 (`usecase_comparison`).
  Seeds 100–199.
- Coordination: frozen `gap_coordination(feasibility_completion=True)`,
  P = 16, identical for every pool.
- Q-xApp: frozen `utility_ranked_portfolio` (sampling model of Fig. 5). Matches the
  hybrid values of `qos_drb3` and `usecase_comparison` within 1e-9 (checked
  when plotting).
- Exact top-utility pool: full enumeration, top 16 by utility.
- Sequential greedy and pair-swap refinement: the Fig. 5 rules
  (`heuristic_pools.py`) with the same one- and two-UE neighbor pool. Each
  network averages 20 UE ID re-labelings (same random numbers as Fig. 5).
- In QoS the utility depends on the DRB, so the rule "highest-utility
  feasible resource, lower index on ties" applies as is. In TS and fixed
  sleep, this rule equals the first-fit rule of Fig. 5.
- Both ConMit curves read the aggregates of `qos_drb3` and
  `usecase_comparison`.

## Results (% of optimum, 100 networks)

| Method | QoS L=1 | QoS 1+δc | Energy saving L=1 | Energy saving 1+δc |
|---|---:|---:|---:|---:|
| Q-xApp | 70.24 | 96.10 | 74.82 | 99.04 |
| Exact top-utility pool | 70.24 | 96.10 | 74.82 | 99.09 |
| Pair-swap refinement + neighbor pool | 67.66 | 91.77 | 69.20 | 91.57 |
| Sequential greedy + neighbor pool | 63.65 | 79.57 | 69.44 | 84.97 |
| Fixed-priority ConMit | 70.13 | 85.82 | 75.38 | 88.40 |
| Negotiation-based ConMit (L=9) | 70.13 | 96.22 | 75.38 | 98.09 |

## Check

`python run_pools.py --panel ts` runs the same code on the traffic-steering
workload (seeds 0–99). The result (`validation/ts_summary.csv`) equals the
Fig. 5 values to ten decimal places: Q-xApp 96.3651305986, exact
96.3604307407, UE-sequential 64.3792362766 / 81.8539986658, local search
65.0245395085 / 89.0487557211.

## Rerun

```sh
python -B run_pools.py --panel qos   # about 1 min
python -B run_pools.py --panel nes
python -B plot_pools.py
```
