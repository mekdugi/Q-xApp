# Reproduction checks

- `plot_reproduction.json`: saved results redrawn; all four PNGs pixel-identical.
- `classical_reproduction.json`: 23,781 classical assignments recomputed; all 31,708 method records and 12 means match; all four PNGs pixel-identical.
- `quantum_reproduction.json`: released QoS/NES solvers rerun, followed by the same four-method checks and pixel comparison. QoS used 6,084 Qiskit circuit cases and 477 existing flat-row classical cases; NES used 306 Qiskit circuit cases. TS records were retained in this command.
- `ts_one_case_verification.json` and `ts_one_case_report.json`: first TS holdout input executed with the recorded runner/solver/generator and seed schedule. Score matched.

All three reproduction modes passed under Python 3.12.14, NumPy 1.26.4, SciPy 1.17.1, Qiskit 1.2.4, and Matplotlib 3.10.8. Stored figures and result files were left unchanged.
