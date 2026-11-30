# Common assignment circuit

The TS, NES and QoS-RO solvers can use one circuit builder. It prepares one resource label per UE, counts assignments against each resource's capacity, and rotates a cost qubit for each UE. One amplitude-amplification round marks the joint branch where the capacity counter and all cost qubits are zero. The solver samples 132 assignment labels, discards infeasible and duplicate assignments, and ranks up to 16 observed candidates by the sum of their original utilities.

| Profile | Assignment | Capacity per resource | Circuit qubits | Feasible assignments |
| --- | --- | ---: | ---: | ---: |
| TS | 4 UEs to 3 O-RUs | 2 | 20 | 54 |
| NES | 4 UEs to 2 active O-RUs | 2 | 16 | 6 |
| QoS-RO | 2 UEs to 4 DRBs | 1 | 15 | 12 |

Each shape has a cached parameterized template. TS prepares three labels on two address qubits. NES and QoS-RO use every binary label. Utility updates bind rotation angles to the cached circuit.

## QoS-RO rotation angles

The row weights are exp(λ × (utility − row maximum) / matrix maximum), using a denominator of one for an all-zero matrix. TS uses λ = 3. NES and QoS-RO use λ = 4. For QoS-RO the encoder multiplies each row's weights by 1/√3 before converting them to angles. Every feasible assignment takes one entry from each of two rows, so this multiplies every product by 1/3 and preserves its ordering.

With two flat utility rows, 12 of 16 labels are feasible and all original weights equal one. The initial marked probability would be 3/4. One Grover round multiplies every marked amplitude by 3 − 4 × (3/4) = 0. The fixed scale gives a marked probability of 1/4 for these inputs and at most 1/4 for all other QoS-RO inputs. The same one-round circuit handles both cases.

## Replay on the Fig. 4 inputs

The following results use the ideal assignment distribution and 132 independent draws per input, with seed 20261201. Utility is expressed as a percentage of the exhaustive optimum, averaged across inputs. Every tied optimum counts as a hit. The replay assigns a zero score to an empty feasible pool and reports its count separately.

| Profile | Inputs | Archived mean utility | Common-core mean utility | Optimum hits | Empty pools |
| --- | ---: | ---: | ---: | ---: | ---: |
| TS | 1,060 | 99.9557% | 99.9767% | 950 | 0 |
| NES | 306 | 100% | 100% | 306 | 0 |
| QoS-RO | 6,561 | 100% | 100% | 6,561 | 0 |

The archived TS figure used its archived sampling procedure. The previous deployment TS template ([`reference/qxapp_ts_template_original.py`](reference/qxapp_ts_template_original.py)) transpiles to the same circuit as the common TS profile, and all 1,060 bound angle vectors match. The archived NES and QoS-RO results used the per-use-case solver scripts. The new numbers use finite sampling. Across sampling seeds the calculated mean optimum-hit probabilities on these inputs are 90.33963% (TS), 99.99803% (NES) and 99.99995% (QoS-RO).

The replay computes each ideal marginal from the initial joint marked probability. It checks that calculation against Qiskit Aer statevectors on the first input, last input and an all-ones input for each profile. It also executes the common solver on all nine QoS-RO inputs with two flat rows. All 132 draws on each of these nine were feasible. See [results.json](results.json) for full-precision figures.

## Run

From the repository root, use a Python environment with the dependencies in install/solver_requirements.txt.

```bash
python paper/analysis/common_assignment_core/benchmark.py --check-circuits
```

To include the previous TS template in the comparison, provide its path.

```bash
python paper/analysis/common_assignment_core/benchmark.py --original-ts paper/analysis/common_assignment_core/reference/qxapp_ts_template_original.py
```

The controller supplies TS and NES inputs under `sinr` and QoS-RO under `utility`. All three paths use the common builder by default: the TS entry point imports it, and the NES and QoS-RO solver variables point to it.

```bash
export QXAPP_TS_SCRIPT="$SOLVER_DIR/qxapp_ts_template.py"
export QXAPP_42_SCRIPT="$SOLVER_DIR/qxapp_assignment_core.py"
export QXAPP_QOS_SCRIPT="$SOLVER_DIR/qxapp_assignment_core.py"
```
