# Template copy-count sweep (AQ, IBM Fez model)

| Copies | Shots | Time per shot (ms) | Quantum computation time (ms) |
|---:|---:|---:|---:|
| 1 | 132 | 0.329 | 76.65 |
| 2 | 66 | 0.345 | 39.36 |
| 3 | 44 | 0.356 | 26.72 |
| 4 | 33 | 0.364 | 20.31 |
| 5 | 27 | 0.482 | 19.80 |
| 6 | 22 | 0.458 | 15.60 |
| 7 | 19 | 0.597 | 16.13 |

Shots = ceil(132 / copies). For each number of copies, the mapping with the
shortest circuit time among 16 transpiler seeds (0–15) is used. Quantum
computation time = shots × (time per shot + 0.2516 ms), where 0.2516 ms is the
initialization and repetition delay per shot.
Template: `reuse_path_v2_rsweep.py` (parameters left unbound, compiled once per
number of copies and seed). All mappings are in `reuse_path_v2_rsweep.csv`.
