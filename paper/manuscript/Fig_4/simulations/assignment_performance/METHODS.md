# Fig.4 method definitions and experimental inputs

## Assignment problem

An input contains a nonnegative utility matrix `U[u,c]` and integer target
capacities. Every UE must select exactly one target. Each UE consumes one unit
of capacity. The objective is the sum of the utilities of the selected links.

| Panel | Inputs | Assignment and constraints |
|---|---:|---|
| Traffic steering (TS) | 1,060 | 4 UEs × 3 O-RUs; at most 2 UEs per O-RU; seed-20260702 holdout, including adversarial and boundary inputs |
| QoS-based resource optimization | 6,561 | 2 UEs × 4 DRBs; different DRBs for the two UEs; exhaustive matrices in `{0,1,10}^8` |
| Network energy saving (NES) | 306 | 4 UEs × 2 already-selected active O-RUs; at most 2 UEs per active O-RU; seed-20260721 generated suite plus six fixed inputs |

The three panels use different input suites, but all four methods within each
panel receive exactly the same matrices and constraints. NES measures
assignment utility for a fixed active set. The input suites are separate from
the closed-loop runs of the upper panels of Fig. 4.

## Sequential greedy

Process UE IDs in ascending order. For each UE, choose the target with the
largest utility among targets with available capacity. Ties select the lowest
target ID. Reduce that target's remaining capacity by one.

UEs are not sorted by their maximum utility or by utility/PRB density. There
are no subsequent relocations, swaps, restarts, or repairs. This baseline gives
95.69% for TS.

## Pair-swap refinement

Use `source/pairswap_local_search.py::link_swap` unchanged from the
2026-11-18 comparison package. All UE weights passed to this implementation
are one for Fig.4.

1. Sort all links by descending utility, then ascending UE ID, then ascending
   target ID. Assign a link if its UE is unassigned and its target has capacity.
2. Perform at most three improvement passes. In each pass, visit UE IDs in
   ascending order. For each UE, scan target IDs for feasible improving moves,
   then scan later UE IDs for feasible improving pairwise swaps.
3. Accept each improvement immediately and continue the scan. An improvement
   must exceed `1e-12`. Stop early after a full pass with no improvement.

The initial solution is link-order. The implementation does not
choose a globally best move per pass, accept equal-utility moves, restart, or
apply extra repair. Its optional/unassigned and weighted-capacity branches
support the broader Fig.5 use, but the Fig.4 runs require complete unit-weight
assignments and validate that condition for every input.

## Hungarian

Replicate each target into as many capacity slots as its integer capacity.
Repeat that target's utility column for every slot and solve maximum-weight
rectangular assignment with `scipy.optimize.linear_sum_assignment(maximize=True)`.
Map selected slots back to targets.

This is exact for Fig.4's unit-demand problem. No Fig.5 weighted-PRB repair or
local-search postprocessing is used. Every returned utility is checked against
an independent exhaustive enumeration of feasible assignments.

## Q-xApp

The figure shows the recorded Q-xApp results.

### TS: recorded adaptive reference-statevector run

- Frozen solver: `source/snapshot_dqna_ts.py`.
- Runner: `source/ts_holdout_run.py`.
- Protocol: `source/adaptive_protocol.json`; raw records:
  `source/adaptive_refdefault.csv`.
- Qiskit 1.2.4 `Statevector.from_instruction`, adaptive amplitude amplification,
  quality lambda 3, maximum amplification count 8, 20 distinct candidates,
  at most 500 circuit runs and 4,000 oracle calls, capacity 2.
- Independent samples are drawn from cached Qiskit statevectors. Candidate
  filtering and best feasible candidate selection follow the frozen solver.
- Sampling master seed 20260720; each case seed is the first eight bytes of
  SHA-256 of `master|suite_id|case_key`, interpreted as big-endian and shifted
  right once. The protocol records the complete derivation and suite hash.

The bars aggregate the recorded 1,060 cases. `rerun_ts.py` reconstructs the
runner directory layout without changing the three source files and allows
new circuit execution with that protocol. `checks/` holds a one-case rerun.

### QoS and NES: released reference-statevector implementations

Call the unmodified `quantum_solve(matrix, 0, 1)` in `source/dqna_qos.py` or
`source/dqna_42.py`, respectively. These paths rank candidates from ideal
statevector probabilities, with top-K equal to 8 for QoS and 4 for NES.

The QoS implementation contains an existing classical reduction for a flat UE
utility row: it handles 477 of 6,561 inputs. The other 6,084 QoS inputs and all
306 NES inputs execute Qiskit circuits. `reproduce.py --mode quantum` reruns
those released implementations and validates the results.

## Aggregation and validation

Enumerate all feasible assignments independently to obtain each input's exact
optimum. Compute `100 × returned utility / optimum` per input, then take the
arithmetic mean. When both utilities are zero, define the ratio as 100%.
There is one such input in each suite. The plotted axis spans 90–100%.

All 23,781 classical assignments are checked for feasibility. Sequential greedy and
Hungarian are compared with the recorded Fig. 4 results. All three classical
scores are compared with the classical reference in `source/`; pair-swap
refinement assignments are also compared exactly. The 7,927 Q-xApp records are tied to the
same input hashes and exact optima. For archived TS rows without an assignment
field, exhaustive enumeration confirms a feasible witness for the stored score.

The read-only numerical references are preserved in `results/` and `source/`.
Reproduction creates working copies under `_reproduced/` and checks numerical
results to `1e-9`; the saved PNG images are also compared pixel-for-pixel.
