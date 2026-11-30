# Fig. 4 final 100-run provenance

The final-paper Fig. 4 is the average of 100 independent weighted-amplitude-
amplification runs (`RngRun` 1–100) of the seven-second
`scenario-fig4-qxapp.cc` auto cycle. The batch ran from 2026-07-30 20:51 KST
through 2026-07-31 11:07 KST. All 100 run summaries report `SMOKE=PASS` and
`fb_any=0`.

## Execution identity

- Repository commit recorded at batch start:
  `54ced91d2bf4e24504241e3489a473d3fedcd428`
- Working-tree disclosure at batch start: `20 changed_paths`; the exact source
  and binary hashes below are authoritative for the executed workload.
- Scenario SHA-256:
  `eb3b20a1df9b7c787894eb9e9fa8ae8bdac1255b97ac5287792fd5d6e51eab53`
- Q-xApp binary SHA-256:
  `37d47c26143a824c5a73585e656dd3cd42df70e900753945c72194a6b7f80c1f`
- TS solver (`dqna_ts.py`) SHA-256:
  `f494a86ea5965841bfd59c221d62e44feb1dc8571c36413164006f5980a98cbf`
- NES solver (`dqna_42.py`) SHA-256:
  `c1988c4da38b121df20736c04f1d2a2857405b99d1c0401e995f71eb13e88093`
- QoS-RO solver (`dqna_qos.py`) SHA-256:
  `e39afc27deafd15653ec5c7257d13d4a7826a1478f6cba0a22b02c0bcb6529fc`
- Batch runner SHA-256:
  `fe18ad3edfc61ea72b0442735b86234614f8ffafaf9e7bb850912a40f9bc1733`
- Smoke harness SHA-256:
  `bb678bd6b9c13fa97168ee706d2926959c702230a4275857203b319908ebdfbb`
- Environment: Qiskit 1.2.4 and NumPy 1.26.4, using
  `qiskit.quantum_info.Statevector`.

The three executed quantum assignment families were the 17-qubit 4 UE × 3
O-RU TS weighted-AA circuit, the five-qubit 4 UE × 2 active-O-RU NES
weighted-AA circuit, and the eight-qubit 2 UE × 4 DRB QoS-RO circuit. The
post-wake recovery policy remained deterministic classical controller logic.

## Raw batch identity and retention

The raw batch contains 2,004 files (1.77 GB). It is stored one folder up as a
split xz archive (`fig4_weighted_100_20260730.tar.xz.part001` to `part004`)
with a per-file manifest (`fig4_weighted_100_20260730_manifest.json`).
`python raw_archive.py` in that folder checks every archived file against the
manifest without writing it to disk; `--extract-to DIR` also unpacks it. The
deterministic tree digest of the run directories is:

```text
83b6f6a86a91722a2bcb95578cb22c33832b329128fb515098efe326a53a1fb8
```

It was computed from the batch root with:

```bash
find run_* -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum
```

The tracked per-run phase summary, aggregate statistics, final PNG/PDF,
plotter, frozen power model, and checksums provide the compact public artifact.
The checksum file records the repository's LF-normalized blobs; run the check
from the repository root after checkout.

The three executed solver files identified above are kept in
`paper/analysis/reproducibility/solver_snapshot/flexric/xApp/` and match the
recorded hashes exactly. Use these files to rerun the batch as recorded.

The public batch and smoke scripts were subsequently made path-configurable so
they can be used outside the original workstation layout. Their current hashes
are recorded in `SHA256SUMS_100run.txt`; the execution-identity hashes above
remain the authoritative record of what ran in the frozen batch.

To run the same protocol on a retained or newly configured workspace and then
regenerate its aggregate artifacts:

```bash
export QXAPP_NS_ROOT=/path/to/ns-O-RAN-flexric/mmwave-LENA-oran
export QXAPP_FLEXRIC_ROOT=/path/to/flexric
export QXAPP_SOLVER_DIR="$QXAPP_FLEXRIC_ROOT/examples/xApp/c/ctrl"
export QXAPP_XAPP_BIN="$QXAPP_FLEXRIC_ROOT/build/examples/xApp/c/ctrl/xapp_qxapp_unified"
export QXAPP_PY=/path/to/qxapp-venv/bin/python
export QXAPP_NS3_RUN_USER="$(id -un)"

bash scripts/run_weighted_fig4_batch.sh 1 100 <batch-dir>
PLOT=paper/manuscript/Fig_4/simulations/control_path_100_runs/plot
python "$PLOT/qxapp_fig4_plot_100run.py" <batch-dir> "$PLOT"
sha256sum -c "$PLOT/SHA256SUMS_100run.txt"
```

## Plotted time axis, phase averages, and power

Event times differ from run to run; the mean QoS start is 2.387 s, the first
handover 3.188 s, and the wake 4.377 s (`runs_summary_100run.csv`). Before the
runs are averaged for the plot, each run's time axis is mapped piecewise
linearly so that these three events fall on common display times (1.953 s,
3.220 s, and 5.110 s; `DISPLAY_PHASE` in the plotter). The phase throughputs
in `runs_summary_100run.csv` and `phase_stats_raw_100run.txt` are averaged
over each run's own event windows, not over the display axis.

O-RU power is drawn from the frozen model in `oru_power_model_100run.json`:
the ns-3 energy trace gives the temporal shape, the active range is calibrated
to a measured O-RU input-power curve, and the sleep state is fixed at 14.3 W.

Seven runs (seeds 3, 60, 67, 68, 69, 76, and 80) failed on the first attempt
and were rerun with the same seed (`../checks/retry_summary.json`);
`../batch.log` records their status. All 100 seeds completed and enter the averages.
