# Fig. 5 — Candidate-pool coordination

Data and code to reproduce Fig. 5 and its numbers. In the file names and code
of this folder, `UE_order` is the sequential greedy algorithm of the
manuscript and `local_search` is pair-swap refinement. Both neighbor pools use
the same neighborhood and P = 16.

![Fig. 5](../../Fig_5.png)

Manuscript figure: [PNG](../../Fig_5.png) · [PDF](../../Fig_5.pdf) · [plot with P = 16 only](pool16/pool16.png) · [All coordinates (CSV)](output/Fig5_coordination_data.csv) · [Methods](METHODS.md) · [Full-rerun check](validation/full_reproduction.json)

## Reproduce

This folder runs on its own. `reproduce.py` unpacks the data and sets the
paths. All results go to a separate `--out` folder; stored results are never
overwritten.

Tested with Python 3.12.14, NumPy 2.3.5, SciPy 1.17.0, and Matplotlib 3.10.8.
The full rerun also needs `g++` with C++17, because it checks the assignments
against the C++ implementation. Redrawing the figure does not.

```bash
cd "paper/manuscript/Fig_5/simulations/coordination"
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

# Average the stored raw data and redraw the figure.
python reproduce.py --mode plot --out reproduced/plot

# Recompute all curves on the 100 networks.
python reproduce.py --mode all --workers 4 --out reproduced/all
```

On Windows, activate the environment with `.venv\Scripts\activate`. The full
rerun was tested on Linux/WSL with `g++`.

The figure is written to `<out>/output/Fig5_coordination.{png,pdf,svg}`
and the checks to `<out>/verification.json`. The input files are first checked
by SHA-256, and the run succeeds only if the results match the stored
coordinates and raw data within 1e-9. The PNG was compared pixel by pixel with
the original in the same environment. PDF/SVG timestamps and identifiers can
differ.

## Plotted values

Percent of the central optimal utility. The starting point is the safe core of
the pools' best candidates without the conflicting UEs; it is a different
measure from the local assignment performance in Fig. 4.

| Curve | Start (%) | After coordination or final (%) | Color |
|---|---:|---:|---|
| Q-xApp, P = 16 | 71.0850224666 | 96.3651305986 | red |
| Classical exact top-16 | 71.0850224666 | 96.3604307407 | yellow |
| Sequential greedy + neighbor pool | 64.3792362766 | 81.8539986658 | light blue |
| Pair-swap refinement + neighbor pool | 65.0245395085 | 89.0487557211 | blue |
| Fixed-priority ConMit | 69.9329761528 | 85.8821731067 | gray |
| Negotiation-based ConMit | 69.9329761528 | 96.7867707738 | green |

The final value of negotiation is at L = 9. The other methods keep their
coordination result from L = 1.5 on.

## Settings and aggregation

- One frozen workload: 100 networks (seeds 0–99), 10 xApps/domains, 30 O-RUs,
  and 86 UEs (60 interior, 26 boundary). PRB capacities per domain are 7/7/6.
- Sequential greedy and pair-swap refinement: the workload generator numbers
  the 60 interior UEs before the 26 boundary UEs, so an ID-ordered pass would
  always handle the boundary UEs last. To remove this property of the
  generator, each network is evaluated under 20 shared global UE ID
  re-labelings (2,000 network/order pairs in total), and sequential greedy
  processes the UEs in the re-labeled order. The results with the original
  IDs are kept in `experiment/saved_results.zip` (`output/summary.csv`,
  condition `original_ids`) and are not averaged into the figure.
- Q-xApp, exact, and both ConMit curves: the 100 networks with the original
  IDs, without re-labeling.
- Each curve is the arithmetic mean of the per-network percentages. For
  sequential greedy and pair-swap refinement, the 20 orders are averaged within a network
  first. The stored CI is a t interval over the 100 network means
  (t = 1.984217).
- Q-xApp pools are sampled from the ideal (noise-free) amplified measurement
  distribution of each domain, modeled as p(S) ∝ exp[2R (U(S)/U_max − 1)]
  over the feasible local configurations S (`amplified_probabilities` in
  `experiment/source_code/workload.py`; parameters in [METHODS.md](METHODS.md)).
  The pool keeps the 16 distinct samples of highest utility.

## Contents

| Path | Role |
|---|---|
| `plot_fig5.py`, `figure_style.py` | Coordinate aggregation and plotting |
| `output/` | Plot in three formats (also drawing the pool sizes 8 and 32 of `paper/analysis/pool_sweep/`), coordinates of all curves, plot checks |
| `experiment/source_code/` | Sequential greedy, pair-swap refinement, neighborhood, coordinator, workload, and evaluation code |
| `experiment/run_comparison.py` | Regenerates the raw data: 100 networks × (original IDs + 20 re-labelings) × 3 implementations |
| `experiment/saved_results.zip` | Raw data, local results, pool records, aggregates, and reference data; unpacked by the driver |
| `experiment/references/`, `verify_port.py` | Comparison of the C++ pair-swap refinement and its Python port on 300 inputs |
| `baselines/runner.py` | Pool sampling, gap coordination, and ConMit of the Fig. 5 workload |
| `baselines/recompute.py` | Recomputes the Q-xApp, exact, and ConMit curves and cross-checks the central optimum (DP/MILP) |
| `data/figure_data.csv` | Coordinates of the Q-xApp, exact, and ConMit curves |
| `validation/` | Full-rerun, plotting, and image checks |
| `PROVENANCE.json`, `source_provenance.json`, `SHA256SUMS.txt` | Provenance and file integrity |

The third implementation in `run_comparison.py` (Hungarian minimal repair) is
a regression check and is not plotted. It differs from the bounded Hungarian
of ConMit. Fig. 4 data and code are outside this package.
