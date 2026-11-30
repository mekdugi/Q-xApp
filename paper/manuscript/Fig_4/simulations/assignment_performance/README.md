# Fig.4: Assignment performance

Reproduction package for the three assignment-performance panels of Fig. 4, in the order
**Sequential greedy, Pair-swap refinement, Q-xApp, Hungarian**. Sequential greedy processes UE IDs without
sorting them by utility. The saved values, colors, hatches, font sizes, and
90–100% axis limits match Fig. 4.

## Figures

| Version | Integrated Fig.4 | Bottom panels only |
|---|---|---|
| Without use-case labels | [PNG](figures/fig4_with_local_utility.png) · [PDF](figures/fig4_with_local_utility.pdf) | [PNG](figures/fig4_local_utility.png) · [PDF](figures/fig4_local_utility.pdf) · [SVG](figures/fig4_local_utility.svg) |
| With use-case labels | [PNG](figures/fig4_with_local_utility_labeled.png) · [PDF](figures/fig4_with_local_utility_labeled.pdf) | [PNG](figures/fig4_local_utility_labeled.png) · [PDF](figures/fig4_local_utility_labeled.pdf) · [SVG](figures/fig4_local_utility_labeled.svg) |

![Assignment performance with use-case labels](figures/fig4_local_utility_labeled.png)

| Use case | Sequential greedy | Pair-swap refinement | Q-xApp | Hungarian |
|---|---:|---:|---:|---:|
| Traffic steering | 95.692895% | 99.743958% | 99.955742% | 100.000000% |
| QoS-based resource optimization | 96.360380% | 98.770697% | 100.000000% | 100.000000% |
| Network energy saving | 93.493859% | 100.000000% | 100.000000% | 100.000000% |

The values are means over the inputs of each use case (TS 1,060, QoS 6,561,
NES 306). Every input is listed in
`results/assignment_performance_per_input.csv`.

See [METHODS.md](METHODS.md) for exact algorithms, constraints, normalization,
and quantum execution provenance.

## Reproduce

From the repository root, use Python 3.12:

```bash
cd "paper/manuscript/Fig_4/simulations/assignment_performance"
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt

# Redraw both label variants from saved numerical results.
python reproduce.py --mode plot

# Recompute all three classical methods on the stored inputs, then redraw.
python reproduce.py --mode classical

# Rerun QoS/NES Qiskit solvers, recompute classical methods, then redraw.
python reproduce.py --mode quantum --workers 4
```

Each command writes into a separate `_reproduced/<mode>/` directory. It checks
31,708 per-input method records, 12 means, and the PNG pixels against the saved
figures. It writes `verification.json` and `reproduce.log`. Use a new
`--output /path/to/new-directory` for another run. The committed results are
never overwritten by this entry point. `--variant labeled` or
`--variant unlabeled` selects just one figure variant.

The `quantum` command reuses the recorded TS records. The separate TS command below invokes the
recorded runner, solver, generator, reference-statevector backend, and seed
schedule, with all three source hashes checked against the recorded protocol:

```bash
# One-input circuit run.
python rerun_ts.py --quick 1

# Continue that checkpoint through all 1,060 TS inputs.
python rerun_ts.py --resume

# Alternatively start a full TS rerun in a fresh output directory.
python rerun_ts.py --output _reproduced/ts_full
```

TS sampling is seeded. The full TS circuit rerun is substantially slower than
redrawing the bars or rerunning the smaller QoS/NES circuits. The TS wrapper
checks returned scores against the stored run and keeps its new records in a
separate directory. [checks/](checks/) contains the reproduction checks; one TS case
was executed end to end.

## Contents and scope

- `results/benchmark_inputs.json`: all 7,927 exact input matrices and constraints.
- `results/assignment_performance_per_input.csv`: four methods, 31,708 records.
- `results/assignment_performance_summary.csv`: the 12 displayed means.
- `results/local_search_trace.json`: local-search initial scores, improvements and counts.
- `source/`: frozen solver/generator code, TS runner, recorded TS results,
  and an independently computed classical reference used for validation.
- `plot_fig4.py`: plotting with optional use-case labels.
- `update_four_methods.py`: four-method calculation and exhaustive optimum checks.
- `run_benchmarks.py`: QoS/NES circuit benchmark and TS record validation.
- `reproduce.py`, `rerun_ts.py`: isolated reproduction and verification entry points.
- `source_provenance.json`, `results/*metadata.json`, `SHA256SUMS.txt`: provenance.

The bottom panels are offline assignment benchmarks, separate from the 100
closed-loop runs in the upper part of Fig. 4, whose data are in the
[control-path raw-data archive](../control_path_100_runs/RAW_INDEX.json).
The bottom plots are vector graphics in PDF/SVG/EPS.

`run_benchmarks.py` writes the three-method `local_utility_*` files, and
`update_four_methods.py` combines them into `assignment_performance_summary.csv`,
which the figures use.

To check the committed files before running:

```bash
sha256sum -c SHA256SUMS.txt
```
