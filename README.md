<div align="center">

# Q-xApp

**Realizing Quantum-Enabled Near-Real-Time RAN Control**

Wookjin Lee, Yong Hun Jang, Youngjin Song, Seunggwan Oh, Hee Soo Kim, and Sang Hyun Lee

</div>

![Q-xApp simulator GUI](gui/docs/qxapp-simulator-dark.png)

*Q-xApp simulator GUI: ns-O-RAN network view, per-UE throughput, and O-RU
power consumption during a run.*

Q-xApp is a near-real-time O-RAN controller that runs one shared quantum
assignment framework for several RAN control tasks: traffic steering (TS),
QoS-based resource optimization (QoS-RO), and network energy saving (NES).
Each Q-xApp encodes its task as a constrained assignment, prepares all
candidate assignments in superposition, marks feasible ones, amplifies the
high-utility ones, and hands a ranked candidate pool to the conflict
mitigation function (ConMit). ConMit uses these pools to resolve conflicts
between Q-xApps in one coordination pass.

This repository contains the controller, the quantum solver, the ns-O-RAN
overlay, the simulator GUI, and the code, data, and figures of the paper.

| Component | Location |
| --- | --- |
| Simulator GUI | [`gui/`](gui/) |
| Controller (TS, NES, QoS-RO) | [`flexric/xApp/qxapp_unified.c`](flexric/xApp/qxapp_unified.c) |
| Quantum solver (TS, NES, QoS-RO) | [`flexric/xApp/qxapp_assignment_core.py`](flexric/xApp/qxapp_assignment_core.py) |
| ns-O-RAN overlay | [`ns3/`](ns3/), installed with [`install/`](install/) |
| Figures, code, and data | [`paper/`](paper/README.md) |
| Numbers computed from the stored data | [`paper/summary/results.md`](paper/summary/results.md) |

**Contents:**
[Overview](#overview) ·
[Architecture](#architecture-fig-13) ·
[Implementation](#implementation-and-control-path-fig-4) ·
[Coordination](#multi-xapp-coordination-fig-5) ·
[Additional results](#additional-results) ·
[Figures and data](#figures-code-and-data) ·
[Simulator GUI](#simulator-gui) ·
[Solver](#quantum-assignment-solver) ·
[Install and run](#install-the-simulatorcontroller-overlay) ·
[Verification](#verification) ·
[Layout](#repository-layout)

## Overview

1. **One quantum framework, many xApps.** A use-case encoder maps TS, QoS-RO,
   or NES to a common form: assign `N` demands (UEs or QoS flows) to `M`
   serving options (O-RUs or DRBs) under a capacity constraint, with a
   per-pair utility.
2. **Three-stage quantum assignment.** Superposition over all `M^N`
   configurations, constraint-based feasibility marking, and utility-based
   probability amplification.
3. **Candidate pools for coordination.** Measured outcomes are verified,
   deduplicated, and ranked. The ranked pool lets ConMit replace a conflicting
   decision with the best compatible alternative without re-running the xApp.
4. **End-to-end control path.** The controller is connected to ns-O-RAN and
   FlexRIC over E2 (E2SM-KPM reports, E2SM-RC control) and runs on a digital
   twin of the Korea University campus.

## Architecture (Fig. 1–3)

### Fig. 1 — Near-RT control tasks on shared RAN infrastructure

![Fig. 1](paper/manuscript/Fig_1/Fig_1.png)

Three control tasks act on the same O-RUs. **(1) Traffic steering** hands a UE
over to a less-loaded O-RU. **(2) QoS-based resource optimization** maps QoS
flows to DRBs in the resource map. **(3) Network energy saving** hands UEs
over to an active O-RU before an O-RU goes to sleep. The SMO / non-RT RIC
(>1 s loop) sends objectives and constraints as A1 policies. The near-RT RIC
(10 ms–1 s loop) hosts per-case xApps on a shared xApp framework, receives
measurements over E2, and sends control decisions back over E2 after ConMit.

Source: [`paper/manuscript/Fig_1/`](paper/manuscript/Fig_1/)

### Fig. 2 — Q-xApp processing flow

![Fig. 2](paper/manuscript/Fig_2/Fig_2.png)

A TS policy (at most 2 UEs per O-RU) arrives over A1 and E2 reports provide
the measurements. The **use-case encoder** turns each configuration into a
basis state `|ψ_i⟩`, writes the feasibility constraint `U_q ≤ 2`, and encodes
per-pair utilities as rotation angles `θ`. The **quantum assignment algorithm**
runs three stages:

| Stage | Operation | Effect |
| --- | --- | --- |
| 1 | Superposition over `N⌈log₂ M⌉` state qubits | all `\|C\| = M^N` configurations |
| 2 | Constraint marking on ancilla qubits | infeasible configurations are flagged |
| 3 | Objective amplification (phase encoding + aggregation) | high-utility feasible states gain probability |

The required number of amplification rounds scales as `O(√(|C|/|F|))`. The
4 UE × 3 O-RU circuit uses one round.

The **output interpreter** measures, verifies, removes duplicates, and ranks
the outcomes into a candidate pool (e.g. `|ψ₃⟩` with utility 92 above `|ψ₁⟩`
with 85). The best entry becomes the E2 command; the pool goes to ConMit.

Source: [`paper/manuscript/Fig_2/`](paper/manuscript/Fig_2/)

### Fig. 3 — Quantum–classical coordination across Q-xApps

![Fig. 3](paper/manuscript/Fig_3/Fig_3.png)

Q-xApp 1 and Q-xApp 2 both want UE4, which lies in their overlapping domain.
ConMit removes conflicting pairs, looks up each xApp's best compatible
alternative in its candidate pool, and uses the **utility gap** as priority:
Q-xApp 1 loses 14 (92 → 78), Q-xApp 2 loses 16 (88 → 72). The xApp with the
largest gap keeps its first choice (Q-xApp 2), and the others fall back to
their alternatives. With `k` Q-xApps involved in conflicts this takes at most
`k − 1` selection steps, without additional assignment computation.

Source: [`paper/manuscript/Fig_3/`](paper/manuscript/Fig_3/)

## Implementation and control path (Fig. 4)

![Fig. 4](paper/manuscript/Fig_4/Fig_4.png)

Q-xApp is implemented on ns-O-RAN and FlexRIC with Qiskit. Measurements come
from E2SM-KPM SINR reports; decisions go out as E2SM-RC handover,
energy-state, and scheduler-weight controls. The scenario is a 500 m × 500 m
digital twin of the Korea University campus with 3 O-RUs and 4 UEs. The
curves are averages over **100 runs**.

| Phase | Policy | What happens |
| --- | --- | --- |
| TS | ≤ 2 UEs / O-RU | UE1 and UE4 attach to O-RU1 |
| QoS-RO | ≤ 1 DRB / UE | UE1 (video) gets the high DRB, UE4 (voice) the low one: **UE1 259 → 441 Mbps, UE4 262 → 71 Mbps** |
| NES | ≤ 2 UEs / active O-RU | O-RU2 sleeps, UE2 hands over to O-RU3 at **144 Mbps**, O-RU2 power **69 W → 14 W** |
| TS | ≤ 2 UEs / O-RU | the initial associations are restored |

**Assignment performance** (utility relative to optimum, %):

| Use case | Sequential greedy | Pair-swap refinement | Q-xApp | Hungarian |
| --- | ---: | ---: | ---: | ---: |
| TS | 95.69 | 99.74 | **99.96** | 100 |
| QoS-RO | 96.36 | 98.77 | **100** | 100 |
| NES | 93.49 | 100 | **100** | 100 |

Averaged over the inputs of each use case, the optimality gap is at most
**0.04 %** for Q-xApp, up to 1.23 % for pair-swap refinement, and 3.64–6.51 %
for sequential greedy.

On the IBM Fez model, the 132 measurement outcomes per decision (six parallel
circuit copies × 22 shots) take **15.6 ms** of quantum computation: 10.07 ms
of circuit execution and 5.53 ms of initialization and repetition delay. With
utility encoding (0.06 ms), dedicated QPU access (36 ms), and classical
postprocessing (0.40 ms), the end-to-end estimate is **52.1 ms**. The circuit
depth grows as `O(N log N)` against `O(N³)` for the Hungarian method. With
classical encoding and decoding included, the projected runtime crossovers
are at **N = 19–27** against Hungarian across the use cases and at **N = 24**
against pair-swap refinement for traffic steering (see
[Runtime scaling](#runtime-scaling)).
The latency breakdown, the QPU time for 1–7 circuit copies, and the qubit
count with the largest supported number of UEs are tabulated in
[Latency, qubit, and pool-size tables](#latency-qubit-and-pool-size-tables).

- Control path, 100 runs:
  [`simulations/control_path_100_runs/plot/`](paper/manuscript/Fig_4/simulations/control_path_100_runs/plot/)
  (`qxapp_fig4_plot_100run.py` → `runs_summary_100run.csv`, provenance in
  `PROVENANCE_100RUN.md`)
- Assignment performance:
  [`simulations/assignment_performance/`](paper/manuscript/Fig_4/simulations/assignment_performance/)
  (`run_benchmarks.py` → `results/assignment_performance_per_input.csv`,
  `plot_fig4.py`)
- Fez timing: [`paper/analysis/circuit/`](paper/analysis/circuit/reuse_path_v2_rsweep_table.md)

## Multi-xApp coordination (Fig. 5)

![Fig. 5](paper/manuscript/Fig_5/Fig_5.png)

Ten TS Q-xApps each control 3 O-RUs; 86 UEs are served, 26 of them on domain
boundaries. Results are averaged over 100 networks and normalized to the
global optimum. The x-axis counts local executions `L`, including the initial
one at `L = 1`. The point `1 + δ_c` marks the end of one coordination pass
without additional local computation. Negotiation-based ConMit re-executes the
xApps, so `L` grows by one in each round.

At `L = 1` the uncoordinated utility is 64.4–71.1 % of the global optimum.

| Method | Utility at 1 + δ_c |
| --- | ---: |
| Q-xApp (pool 16) | **96.4 %** |
| Exact top-utility pool (16) | 96.4 % |
| Pair-swap refinement + neighbor pool | 89.0 % |
| Sequential greedy + neighbor pool | 81.9 % |
| Fixed-priority ConMit | 85.9 % |
| Negotiation-based ConMit | reaches the Q-xApp level at **L = 8** |

Q-xApp and the exact top-utility pool recover the same utility in one
coordination pass. Fixed-priority ConMit also completes in one pass at a lower
utility, and negotiation-based ConMit reaches the Q-xApp level through repeated
local execution.

Methods and settings are described in the
[coordination README](paper/manuscript/Fig_5/simulations/coordination/README.md).

- Coordination experiment:
  [`simulations/coordination/`](paper/manuscript/Fig_5/simulations/coordination/)
  (`python reproduce.py --mode plot` redraws from the stored data,
  `--mode all` recomputes all curves)
- Network workload (100 networks):
  [`simulations/workload/`](paper/manuscript/Fig_5/simulations/workload/)

## Additional results

Detailed results behind the manuscript, with their code and data in
[`paper/supplementary/`](paper/supplementary/).

### Objective amplification

![Objective amplification](paper/supplementary/objective_amplification/objective_amplification.png)

Traffic steering with four UEs and three O-RUs, at most two UEs per O-RU.
Both circuits produce 132 measurement outcomes (noise-free statevector
sampler). **(a)** With constraint marking alone, all feasible
assignments are equally likely regardless of their utility; the optimal
assignment `10010000` accounts for **3.03 %** of the outcomes that pass the
feasibility check. **(b)** With objective amplification the same assignment
rises to **14.56 %**, the highest of all, while other feasible candidates are
still produced for the candidate pool.

The extra gates cost little time: with six parallel circuit copies on the IBM
Fez model, the circuit time per shot is **0.385 ms** with constraint marking
alone and **0.458 ms** with one round of objective amplification.

`code/plot_aq_label.py`, data in
`simulations/objective/finite_shot_132_aq_label/`; constraint-only timing in
[`paper/analysis/circuit/`](paper/analysis/circuit/) ·
[`objective_amplification/`](paper/supplementary/objective_amplification/)

### Runtime scaling

![Runtime of Q-xApp and classical methods](paper/supplementary/runtime_classical/runtime_classical.png)

![Runtime across three use cases](paper/supplementary/runtime_use_cases/runtime_use_cases.png)

The runtime model adds classical network-state encoding and measurement
decoding to the `O(N log N)` quantum circuit depth. Encoding computes a
rotation angle for each of the `NM` utilities (about `17NM` operations), and
decoding reads `⌈log₂ M⌉` bits per UE (`O(N log M)`). Classical operations
take 0.182 ns each and one logical circuit layer takes 12.5 ns. Hungarian
needs about `2N³` operations, pair-swap refinement (three passes) about
`32N²`, and sequential greedy about `8NM`, with `M = max(2, N/10)`.

- **Q-xApp vs. classical methods (top, traffic steering).** Q-xApp becomes
  faster than the Hungarian algorithm at **N = 19** and than pair-swap
  refinement at **N = 24** (23 for the circuit alone, dotted). Sequential
  greedy is the fastest over the whole range but is 3.64–6.51 % below the
  optimum (Fig. 4).
- **Three use cases (bottom, against Hungarian).** The crossovers are at
  **N = 19 for TS, 22 for QoS-RO, and 27 for NES**, with or without encoding
  and decoding; at these points encoding and decoding add less than 8 % to the quantum
  execution time. This is the N = 19–27 range of the manuscript.

`simulations/complexity_encdec.py` → `complexity_encdec.json` in
[`runtime_classical/`](paper/supplementary/runtime_classical/);
`simulations/complexity_usecases.py` → `complexity_usecases.json` in
[`runtime_use_cases/`](paper/supplementary/runtime_use_cases/) · formulas in
[`FORMULAS.md`](paper/supplementary/runtime_classical/simulations/FORMULAS.md)

### Coordination for QoS-based resource optimization and energy saving

![Coordination for QoS-RO and NES](paper/supplementary/coordination_qos_nes/coordination_qos_nes.png)

The Fig. 5 coordination experiment for the other two use cases, each over 100
random networks with the same coordination rules. In **(a)** each Q-xApp maps
the QoS flow of each UE to one of three DRBs with their own PRB budgets; the
utility is the rate weighted by how well the DRB matches the service class.
In **(b)** each Q-xApp assigns its UEs to two of three O-RUs so that the third
can sleep. Utility relative to optimum, %:

| Method | QoS-RO at 1 + δ_c | NES at 1 + δ_c |
| --- | ---: | ---: |
| Q-xApp | **96.1** | **99.0** |
| Exact top-utility pool | 96.1 | 99.1 |
| Pair-swap refinement + neighbor pool | 91.8 | 91.6 |
| Sequential greedy + neighbor pool | 79.6 | 85.0 |
| Fixed-priority ConMit | 85.8 | 88.4 |

As in traffic steering, Q-xApp reaches the level of the exact top-utility pool
after one coordination pass, the neighbor pools stay lower under the same
rules, and negotiation-based ConMit approaches that level only through
repeated xApp runs.

`simulations/pool_heuristics/run_pools.py` → `plot_pools.py` ·
[`coordination_qos_nes/`](paper/supplementary/coordination_qos_nes/)

### Latency, qubit, and pool-size tables

Details, sources, and the code behind each table are in
[`paper/analysis/README.md`](paper/analysis/README.md).

**Decision latency.** One traffic-steering decision on the IBM Fez model
produces 132 measurement outcomes (six parallel circuit copies × 22 shots).

| Utility encoding | Dedicated QPU access | Initialization and repetition delay | Circuit execution | Classical postprocessing | Total |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.06 ms | 36 ms | 5.53 ms | 10.07 ms | 0.40 ms | **52.1 ms** |

**Number of circuit copies.** Running more copies in parallel needs fewer
shots for the same 132 outcomes, but each shot takes longer. Six copies give
the shortest quantum computation time.

| Copies | 1 | 2 | 3 | 4 | 5 | **6** | 7 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Shots | 132 | 66 | 44 | 33 | 27 | **22** | 19 |
| Time per shot (ms) | 0.329 | 0.345 | 0.356 | 0.364 | 0.482 | **0.458** | 0.597 |
| Quantum computation (ms) | 76.65 | 39.36 | 26.72 | 20.31 | 19.80 | **15.60** | 16.13 |

**Qubits.** For N UEs, M O-RUs, and at most C UEs per O-RU, the circuit needs
`Q = N⌈log₂ M⌉ + N + ⌈log₂(N + ⌊N/(C+1)⌋ + 1)⌉ + 2` logical qubits (17 for
4 UEs, 3 O-RUs, C = 2). The largest N that fits, with C = ⌈N/M⌉:

| Qubits available | M = 4 | M = 8 |
| ---: | ---: | ---: |
| 120 | 37 | 28 |
| 156 (IBM Fez) | 49 | 37 |
| 1,000 | 329 | 247 |

**Candidate pool size.** A larger pool raises the utility after coordination
and lets more conflicts be resolved with stored alternatives, at the cost of
more shots.

| Pool size P | 4 | 8 | **16** | 32 |
| --- | ---: | ---: | ---: | ---: |
| Utility relative to optimum (%) | 91.09 | 94.03 | **96.37** | 98.20 |
| Shots | 7 | 12 | **22** | 50 |
| Pool construction probability (%) | 98.7 | 98.8 | **98.5** | 98.8 |
| Conflicts resolved with stored alternatives (%) | 46 | 71 | **87** | 95 |

Utility and conflicts are from the Fig. 5 traffic-steering workload (100
networks); shots and probability are from the 4 UE × 3 O-RU circuit under the
IBM Fez noise model.

### Analysis data

| Folder | Content |
| --- | --- |
| [`paper/analysis/`](paper/analysis/README.md) | latency breakdown, QPU time vs. circuit copies, qubits and maximum UEs, pool-size table |
| [`paper/analysis/common_assignment_core/`](paper/analysis/common_assignment_core/README.md) | the shared TS / NES / QoS-RO solver replayed on the Fig. 4 inputs |
| [`paper/analysis/circuit/`](paper/analysis/circuit/) | circuit timing, copies × shots (6 copies × 22 shots = 132 outcomes), constraint-only timing, Fez-noise feasibility yield |
| [`paper/analysis/pool_shots/`](paper/analysis/pool_shots/README.md) | outcomes needed for P distinct candidates under the Fez noise model |
| [`paper/analysis/pool_sweep/`](paper/analysis/pool_sweep/README.md) | utility for pool sizes 4 / 8 / 16 / 32 on the Fig. 5 workload and other pool generators |
| [`paper/analysis/reproducibility/`](paper/analysis/reproducibility/) | IBM Fez snapshot and solver snapshot |

## Figures, code, and data

Each figure folder in [`paper/`](paper/README.md) holds the PNG/EPS/PDF, the
drawing code, and the simulations behind it; the index is
[`paper/FIGURES.tsv`](paper/FIGURES.tsv). The paper numbers are
recomputed from the stored data by
[`paper/summary/results.py`](paper/summary/results.md).

## Simulator GUI

GUI source files:

- FastAPI entry point: [`gui/main.py`](gui/main.py)
- Dashboard: [`gui/src/templates/chart.html`](gui/src/templates/chart.html)
- API and data control: [`gui/src/http/data_controller.py`](gui/src/http/data_controller.py)
- ns-3/InfluxDB pusher: [`gui/src/copy_sim_data_pusher.py`](gui/src/copy_sim_data_pusher.py)
- Native Windows shell: [`gui/desktop/qxapp_simulator.py`](gui/desktop/qxapp_simulator.py)
- Interactive scenario: [`ns3/scenario/scenario-zero-with_parallel_loging.cc`](ns3/scenario/scenario-zero-with_parallel_loging.cc)

The dashboard is bound to loopback by default because its research-control
endpoints are unauthenticated. Do not expose port 8000 directly to an
untrusted network.

### Launch on Windows

Requirements: WSL2 with an Ubuntu distribution, Docker inside WSL, Microsoft
Edge WebView2, and Python 3 on Windows.

```powershell
$Venv = Join-Path $env:LOCALAPPDATA "QxAppDesktop\venv"
py -3 -m venv $Venv
& "$Venv\Scripts\python.exe" -m pip install -r gui\desktop\requirements.txt

# HostData is the WSL path containing the ns-3 output and xApp config files.
powershell -ExecutionPolicy Bypass -File gui\desktop\launch_qxapp_simulator.ps1 `
  -WslDistro Ubuntu `
  -HostData /path/to/ns-O-RAN-flexric/mmwave-LENA-oran
```

The launcher starts the WSL Docker GUI stack, waits for the dashboard, and
opens the dark native window. Its backend log is stored at
`%LOCALAPPDATA%\QxAppDesktop\backend.log`.

For browser-only use, run
`QXAPP_HOST_DATA=/path/to/mmwave-LENA-oran docker compose up -d` inside
`gui/` and open <http://127.0.0.1:8000>.

## Quantum assignment solver

All three use cases run the same circuit builder and finite-shot solver,
[`qxapp_assignment_core.py`](flexric/xApp/qxapp_assignment_core.py):

- One amplitude-amplification round. The input-independent circuit of
  each problem shape is transpiled once to `cz, rz, sx, x` and cached as QPY;
  for each input only the utility angles are bound.
- 132 outcomes per decision (6 parallel copies × 22 shots). Outcomes are
  decoded, infeasible assignments are rejected, up to 16 distinct feasible
  assignments with the highest utility form the candidate pool, and the best
  one is returned.

| Use case | Assignment | Capacity | Circuit qubits |
| --- | --- | ---: | ---: |
| TS | 4 UEs → 3 O-RUs | C UEs per O-RU (2) | 20 |
| NES | 4 UEs → 2 active O-RUs | C UEs per O-RU (2) | 16 |
| QoS-RO | 2 UEs → 4 DRBs | 1 UE per DRB | 15 |

The 20 TS qubits are 17 logical qubits (8 assignment qubits and 9 ancilla
qubits for constraint and utility evaluation and amplification) and 3
additional ancillas that reduce the CZ count in hardware mapping. The profile follows from the input: `utility`
→ QoS-RO, a 4 × 2 `sinr` matrix → NES, a 4 × 3 `sinr` matrix → TS.

```bash
echo '{"sinr": [[10,5,1],[9,6,2],[8,7,3],[4,3,2]]}' | python flexric/xApp/qxapp_ts_template.py --max-per-cell 2
echo '{"sinr": [[10,5],[9,6],[8,7],[4,3]]}'          | python flexric/xApp/qxapp_assignment_core.py --max-per-cell 2
echo '{"utility": [[1,2,3,4],[4,3,2,1]]}'            | python flexric/xApp/qxapp_assignment_core.py
```

The controller reads the solver paths from `QXAPP_TS_SCRIPT`,
`QXAPP_42_SCRIPT` (NES), and `QXAPP_QOS_SCRIPT`. For TS it calls
`qxapp_ts_template.py`, the TS entry point of the same builder, with six
copies, 22 shots, a pool size of 16, and the A1 capacity `--max-per-cell <C>`.

The Fig. 4 runs were recorded with the per-use-case solver scripts
[`dqna_42.py`](flexric/xApp/dqna_42.py) (NES) and
[`dqna_qos.py`](flexric/xApp/dqna_qos.py) (QoS-RO), which are kept for exact
reproduction. The common builder reaches the same assignment utilities on the
Fig. 4 inputs; the replay is in
[`paper/analysis/common_assignment_core/`](paper/analysis/common_assignment_core/README.md).

## Install the simulator/controller overlay

Validated upstream commits and exact source/destination mappings are recorded
in [`install/`](install/). The installer checks source, upstream preimage, and
post-install SHA-256 values before changing a destination.

```bash
# ns-O-RAN / mmwave-LENA overlay
python3 install/install_overlay.py \
  --manifest install/overlay_manifest.json --dest <ns-O-RAN> --check
python3 install/install_overlay.py \
  --manifest install/overlay_manifest.json --dest <ns-O-RAN>

# Unified FlexRIC xApp and all runtime solver dependencies
python3 install/install_overlay.py \
  --manifest install/xapp_manifest.json --dest <FlexRIC> --check
python3 install/install_overlay.py \
  --manifest install/xapp_manifest.json --dest <FlexRIC>

# Locked solver environment
bash install/setup_solver_venv.sh <venv-dir> <FlexRIC>/examples/xApp/c/ctrl

# GUI
cp -r gui/* <ns-O-RAN>/GUI/

# Build
cd <ns-O-RAN>/mmwave-LENA-oran && ./ns3 build
cd <FlexRIC>/build
cmake -DKPM_VERSION=KPM_V3_00 -DE2AP_VERSION=E2AP_V1 ..
cmake --build . --target xapp_qxapp_unified -j"$(nproc)"
```

The pinned upstream versions are FlexRIC
`oie-ric-taap-xapps@307e1d0a5c26751c9e5595805b668a4f91d09550` and
ns-O-RAN `main@4930827e126ddf5487d7e85326f5000d33db0eb1`, including the nested
submodule commits in [`install/upstream_manifest.json`](install/upstream_manifest.json).

### Run the control loop

```bash
# Terminal 1
<FlexRIC>/build/examples/ric/nearRT-RIC

# Terminal 2: interactive GUI scenario
cd <ns-O-RAN>/mmwave-LENA-oran
./ns3 run "scratch/scenario-zero-with_parallel_loging --N_MmWaveEnbNodes=3 --N_Ues=4"

# Terminal 3
QXAPP_DATA_DIR=<ns-O-RAN>/mmwave-LENA-oran \
QXAPP_PY=<venv-dir>/bin/python \
QXAPP_TS_SCRIPT=<FlexRIC>/examples/xApp/c/ctrl/qxapp_ts_template.py \
QXAPP_42_SCRIPT=<FlexRIC>/examples/xApp/c/ctrl/qxapp_assignment_core.py \
QXAPP_QOS_SCRIPT=<FlexRIC>/examples/xApp/c/ctrl/qxapp_assignment_core.py \
<FlexRIC>/build/examples/xApp/c/ctrl/xapp_qxapp_unified
```

The automated control-path configuration (Fig. 4) uses `auto`, cap 2, sleep
target 3, 5QI `2,4,7,9`, and quantum enabled:

```bash
printf 'auto\n'    > xapp_mode.txt
printf '2\n'       > xapp_a1_policy.txt
printf '3\n'       > xapp_sleep_config.txt
printf '2,4,7,9\n' > xapp_qos_config.txt
printf '1\n'       > xapp_quantum.txt
```

The 100-run batch of Fig. 4 is
`bash scripts/run_weighted_fig4_batch.sh 1 100 <batch-dir>`. To rerun it as
recorded, set `QXAPP_42_SCRIPT=<FlexRIC>/examples/xApp/c/ctrl/dqna_42.py`
and `QXAPP_QOS_SCRIPT=<FlexRIC>/examples/xApp/c/ctrl/dqna_qos.py`.

## Verification

Install the locked solver requirements, then run the compact verification
entry point:

```bash
python -m pip install -r install/solver_requirements.txt
PY=python bash verify.sh quick
PY=python bash verify.sh solver

# GUI checks use their own lightweight environment.
python3 -m venv /tmp/qxapp-gui-verify
/tmp/qxapp-gui-verify/bin/python -m pip install \
  -r gui/requirements.txt pytest==9.1.1
GUI_PY=/tmp/qxapp-gui-verify/bin/python bash verify.sh gui
```

GitHub Actions runs source compilation, manifest/install checks, active solver
checks, GUI asset validation, and GUI tests. Long paper experiments are not
rerun in CI.

## Repository layout

```text
Q-xApp/
├── flexric/xApp/          unified controller and solvers
├── ns3/                   ns-O-RAN / mmwave-LENA overlay
├── install/               pinned manifests and installer
├── gui/                   simulator GUI and tests
├── scripts/               run and validation scripts
├── paper/
│   ├── manuscript/        Fig. 1-5: PNG, EPS, PDF, drawing code, simulations
│   ├── supplementary/     additional results: figures, code, simulations
│   ├── analysis/          circuit, noise, candidate-pool, and solver studies
│   └── summary/           numbers computed from the stored data
└── verify.sh              local verification
```

## Glossary

| Term | Meaning |
| --- | --- |
| TS / QoS-RO / NES | traffic steering / QoS-based resource optimization / network energy saving |
| ConMit | conflict mitigation function of the near-RT RIC |
| Candidate pool | verified, deduplicated, utility-ranked measured assignments |
| `L`, `δ_c` | number of local executions; one coordination pass |
| Pair-swap refinement | greedy assignment followed by pairwise-swap local search |
| Sequential greedy | UE-by-UE assignment to the best available option |

## Upstream projects and licensing

- [ns-O-RAN](https://github.com/Orange-OpenSource/ns-O-RAN-flexric)
- [FlexRIC](https://gitlab.eurecom.fr/mosaic5g/flexric)

Q-xApp builds on upstream components with their respective licenses. Review
the upstream repositories before redistribution or deployment.

## Citation

```bibtex
@article{lee_qxapp,
  title  = {Q-xApp: Realizing Quantum-Enabled Near-Real-Time RAN Control},
  author = {Lee, Wookjin and Jang, Yong Hun and Song, Youngjin and Oh, Seunggwan and Kim, Hee Soo and Lee, Sang Hyun}
}
```

The quantum assignment algorithm used here was introduced in W. Lee et al.,
*IEEE ICC Workshops*, 2025, pp. 849–854.
