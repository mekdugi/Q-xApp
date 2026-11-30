| Item | Value | Source | Note |
|---|---|---|---|
| shots S | 22 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| t_circuit per shot (ms) | 0.458 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) | seed 9, 114392 dt |
| t_init/rep per shot (ms) | 0.252 | Fez snapshot: reset 1,584 ns + rep_delay 250 us |  |
| S x t_circuit (ms) | 10.066 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| S x t_init/rep (ms) | 5.535 | 22 x 0.251584 |  |
| quantum computation (ms) | 15.601 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| T_Q total (ms) | 52.061 | 0.06 + 36 + 5.535 + 10.067 + 0.40 |  |
| CZ per copy (6 copies) | 4840 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| physical qubits per copy / 6 copies | 120 | 17 logical + 3 CZ-reducing ancillas |  |
| DMA parameter transfer (ms) | 0.0014 | Irtija Sec. V.4 (1.3 us + payload / 19.2 GB/s) | 288 input-dependent RZ x 8 B = 2304 B |
| copies 1: shots | 132 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 1: time per shot (ms) | 0.329 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 1: total with initialization and repetition delay (ms) | 76.648 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 2: shots | 66 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 2: time per shot (ms) | 0.345 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 2: total with initialization and repetition delay (ms) | 39.364 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 3: shots | 44 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 3: time per shot (ms) | 0.356 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 3: total with initialization and repetition delay (ms) | 26.723 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 4: shots | 33 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 4: time per shot (ms) | 0.364 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 4: total with initialization and repetition delay (ms) | 20.314 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 5: shots | 27 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 5: time per shot (ms) | 0.482 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 5: total with initialization and repetition delay (ms) | 19.796 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 6: shots | 22 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 6: time per shot (ms) | 0.458 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 6: total with initialization and repetition delay (ms) | 15.601 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 7: shots | 19 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 7: time per shot (ms) | 0.597 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| copies 7: total with initialization and repetition delay (ms) | 16.132 | analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds) |  |
| constraint-only time per shot, 6 copies (ms) | 0.385 | analysis/circuit/constraint_only_r6.json | seed 7 |
| feasibility yield under Fez noise (%) | 21.667 | fez_noise_rows_v2/AQ_rows.jsonl (960 Aer shots) |  |
| feasibility yield noise-free (%) | 78.925 | analysis/circuit/fez_noise_v2_shots.json |  |
| outcomes for 16 distinct at 95 % (Fez noise) | 118 | analysis/circuit/fez_noise_v2_report.txt |  |
| P(16 distinct within 132 outcomes) (%) | 98.616 | pool_size_shots.json (100,000 replays) |  |
| noise-free outcomes at 95 % | 38 | pool_size_shots.json |  |
| noise-free shots | 7 | ceil(38 / 6) |  |
| noise-free quantum time (ms) | 4.964 | 7 x (0.4576 + 0.2516) |  |
| P=4: utility (% of optimum) | 91.089 | analysis/pool_sweep/results/topk_raw.csv |  |
| P=4: shots | 7 | analysis/pool_shots/pool_size_shots.json |  |
| P=4: pool construction probability (%) | 98.66 | pool_size_shots.json |  |
| P=4: conflicts resolved with stored alternatives (%) | 46.364 | topk_raw.csv: measured_switches / (measured + completion switches) |  |
| P=8: utility (% of optimum) | 94.033 | analysis/pool_sweep/results/topk_raw.csv |  |
| P=8: shots | 12 | analysis/pool_shots/pool_size_shots.json |  |
| P=8: pool construction probability (%) | 98.83 | pool_size_shots.json |  |
| P=8: conflicts resolved with stored alternatives (%) | 71.17 | topk_raw.csv: measured_switches / (measured + completion switches) |  |
| P=16: utility (% of optimum) | 96.365 | analysis/pool_sweep/results/topk_raw.csv |  |
| P=16: shots | 22 | analysis/pool_shots/pool_size_shots.json |  |
| P=16: pool construction probability (%) | 98.62 | pool_size_shots.json |  |
| P=16: conflicts resolved with stored alternatives (%) | 86.653 | topk_raw.csv: measured_switches / (measured + completion switches) |  |
| P=32: utility (% of optimum) | 98.202 | analysis/pool_sweep/results/topk_raw.csv |  |
| P=32: shots | 50 | analysis/pool_shots/pool_size_shots.json |  |
| P=32: pool construction probability (%) | 98.76 | pool_size_shots.json |  |
| P=32: conflicts resolved with stored alternatives (%) | 95.181 | topk_raw.csv: measured_switches / (measured + completion switches) |  |
| crossing with Hungarian (with enc/dec) | 19 | runtime_classical/simulations/complexity_encdec.json |  |
| crossing with pair-swap (with enc/dec) | 24 | runtime_classical/simulations/complexity_encdec.json |  |
| crossing with pair-swap (circuit only) | 23 | runtime_classical/simulations/complexity_encdec.json |  |
| crossing with sequential greedy (with enc/dec) | None | runtime_classical/simulations/complexity_encdec.json | none: sequential greedy is fastest over the whole range |
| pair-swap ops / N^2 at the crossover N = 24 | 31.917 | complexity_classical.local_blocks (P = 3) | 29.9 at N=19, 33.4 at N=27; swap term alone 20.6 N^2 at N=24 |
| Hungarian ops / N^3 | 2 | complexity_classical.t_exact |  |
| sequential greedy ops / NM (scan) | 8 | complexity_classical.greedy_blocks |  |
| crossing TS (with enc/dec) | 19 | runtime_use_cases/simulations/complexity_usecases.json |  |
| crossing TS (circuit only) | 19 | runtime_use_cases/simulations/complexity_usecases.json |  |
| crossing QoS-RO (with enc/dec) | 22 | runtime_use_cases/simulations/complexity_usecases.json |  |
| crossing QoS-RO (circuit only) | 22 | runtime_use_cases/simulations/complexity_usecases.json |  |
| crossing NES (with enc/dec) | 27 | runtime_use_cases/simulations/complexity_usecases.json |  |
| crossing NES (circuit only) | 27 | runtime_use_cases/simulations/complexity_usecases.json |  |
| enc+dec share of quantum time at N = 19 (%) | 7.281 | complexity_classical |  |
| qubits 4 UE x 3 O-RU, C=2 | 17 | formula |  |
| max UEs, 120 qubits, M=4 | 37 | formula with C = ceil(N/M) |  |
| max UEs, 120 qubits, M=8 | 28 | formula with C = ceil(N/M) |  |
| max UEs, 156 qubits, M=4 | 49 | formula with C = ceil(N/M) |  |
| max UEs, 156 qubits, M=8 | 37 | formula with C = ceil(N/M) |  |
| max UEs, 1000 qubits, M=4 | 329 | formula with C = ceil(N/M) |  |
| max UEs, 1000 qubits, M=8 | 247 | formula with C = ceil(N/M) |  |
| Q-xApp max gap (%) | 0.044 | Fig_4 assignment_performance_summary.csv (TS 1,060 / QoS 6,561 / NES 306 inputs) |  |
| pair-swap max gap (%) | 1.229 | same |  |
| sequential greedy min gap (%) | 3.64 | same |  |
| sequential greedy max gap (%) | 6.506 | same |  |
| Fig.5 qxapp_p16 at 1+delta_c (%) | 96.365 | Fig_5 coordination/output/Fig5_coordination_data.csv |  |
| Fig.5 exact_topp_p16 at 1+delta_c (%) | 96.36 | Fig_5 coordination/output/Fig5_coordination_data.csv |  |
| Fig.5 local_search_nbhd_p16 at 1+delta_c (%) | 89.049 | Fig_5 coordination/output/Fig5_coordination_data.csv |  |
| Fig.5 ue_order_nbhd_p16 at 1+delta_c (%) | 81.854 | Fig_5 coordination/output/Fig5_coordination_data.csv |  |
| Fig.5 fixed_priority_conmit at 1+delta_c (%) | 85.882 | Fig_5 coordination/output/Fig5_coordination_data.csv |  |
| negotiation ConMit at L=7 (%) | 95.777 | same |  |
| negotiation ConMit at L=8 (%) | 96.645 | same |  |
| uncoordinated utility at L=1, min (%) | 64.379 | same |  |
| uncoordinated utility at L=1, max (%) | 71.085 | same |  |
