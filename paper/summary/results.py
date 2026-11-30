import csv
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent
BASE = HERE.parent
TQ = BASE / 'analysis' / 'circuit'
FIG = BASE
sys.path.insert(0, str(TQ))
INIT_REP_MS = 0.251584
(SAMPLES, COPIES) = (132, 6)
rows_out = []

def record(item, value, digits, source, note=''):
    if isinstance(value, float):
        value = round(value, max(digits, 3))
    rows_out.append({'item': item, 'value': value, 'source': source, 'note': note})


sweep = [r for r in csv.DictReader(open(TQ / 'reuse_path_v2_rsweep.csv')) if not r['failed']]
best = {}
for c in range(1, 8):
    rr = [r for r in sweep if int(r['copies']) == c]
    best[c] = min(rr, key=lambda r: (float(r['shot_ms']), int(r['seed'])))
b6 = best[6]
(t_circ, shots) = (float(b6['shot_ms']), int(b6['shots']))
SRC_SWEEP = 'analysis/circuit/reuse_path_v2_rsweep.csv (best of 16 seeds)'
record('shots S', shots, 0, SRC_SWEEP)
record('t_circuit per shot (ms)', t_circ, 3, SRC_SWEEP, f"seed {b6['seed']}, {b6['duration_dt']} dt")
record('t_init/rep per shot (ms)', INIT_REP_MS, 3, 'Fez snapshot: reset 1,584 ns + rep_delay 250 us')
record('S x t_circuit (ms)', shots * t_circ, 2, SRC_SWEEP)
record('S x t_init/rep (ms)', shots * INIT_REP_MS, 2, '22 x 0.251584')
record('quantum computation (ms)', shots * (t_circ + INIT_REP_MS), 1, SRC_SWEEP)
total = 0.06 + 36.0 + shots * INIT_REP_MS + shots * t_circ + 0.4
record('T_Q total (ms)', total, 1, '0.06 + 36 + 5.535 + 10.067 + 0.40')
record('CZ per copy (6 copies)', round(float(b6['cz_per_copy'])), 0, SRC_SWEEP)
record('physical qubits per copy / 6 copies', 20 * 6, 0, '17 logical + 3 CZ-reducing ancillas')
rz = int(b6['input_dependent_rz'])
payload = rz * 8
dma_ms = (1.3e-06 + payload / 19200000000.0) * 1000.0
record('DMA parameter transfer (ms)', dma_ms, 4, 'Irtija Sec. V.4 (1.3 us + payload / 19.2 GB/s)', f'{rz} input-dependent RZ x 8 B = {payload} B')
copy_rows = []
for c in range(1, 8):
    r = best[c]
    exact = int(r['shots']) * (float(r['shot_ms']) + INIT_REP_MS)
    record(f'copies {c}: shots', int(r['shots']), 0, SRC_SWEEP)
    record(f'copies {c}: time per shot (ms)', float(r['shot_ms']), 3, SRC_SWEEP)
    record(f'copies {c}: total with initialization and repetition delay (ms)', exact, 2, SRC_SWEEP)
    copy_rows.append({'copies': c, 'seed': int(r['seed']), 'shots': int(r['shots']), 'shot_ms': float(r['shot_ms']), 'total_ms': exact})
co = json.loads((TQ / 'constraint_only_r6.json').read_text())['summary']
record('constraint-only time per shot, 6 copies (ms)', co['constraint']['shot_ms_min'], 3, 'analysis/circuit/constraint_only_r6.json', f"seed {co['constraint']['best_seed']}")
fb = FIG / 'supplementary/objective_amplification/simulations/objective/finite_shot_132_aq_label/seed_20261111/results'
summary_b = json.loads((fb / 'summary.json').read_text())
counts = list(csv.DictReader(open(fb / 'assignment_counts.csv')))
opt = [r for r in counts if r[next(iter(r))] and r.get('bitstring', r.get('label', '')) == '10010000']
ps = json.loads((BASE / 'analysis/pool_shots/pool_size_shots.json').read_text())['conditions']
record('feasibility yield under Fez noise (%)', 100 * ps['fez_noise']['label_yield'], 1, 'fez_noise_rows_v2/AQ_rows.jsonl (960 Aer shots)')
nq = json.loads((TQ / 'fez_noise_v2_shots.json').read_text())['shot_classes']['ideal']['classes_pct']
record('feasibility yield noise-free (%)', nq['feasible_aux_nonzero'] + nq['feasible_aux_zero'], 1, 'analysis/circuit/fez_noise_v2_shots.json')
_rep = (TQ / 'fez_noise_v2_report.txt').read_text(encoding='utf-8')
_rep = json.loads(_rep[_rep.index(chr(10) + '{') + 1:])
record('outcomes for 16 distinct at 95 % (Fez noise)', _rep['AQ']['noisy']['label']['shots_for_16_at_95pct'], 0, 'analysis/circuit/fez_noise_v2_report.txt')
p132 = ps['fez_noise']['pools']['16']['filled_within_132_outcomes']
record('P(16 distinct within 132 outcomes) (%)', 100 * p132, 1, 'pool_size_shots.json (100,000 replays)')
record('noise-free outcomes at 95 %', ps['noise_free']['pools']['16']['outcomes_at_95'], 0, 'pool_size_shots.json')
nf_shots = ps['noise_free']['pools']['16']['shots_at_95']
record('noise-free shots', nf_shots, 0, 'ceil(38 / 6)')
record('noise-free quantum time (ms)', nf_shots * (t_circ + INIT_REP_MS), 1, '7 x (0.4576 + 0.2516)')
t3 = list(csv.DictReader(open(BASE / 'analysis/pool_sweep/results/topk_raw.csv')))
by_k = defaultdict(list)
for r in t3:
    by_k[int(r['top_k'])].append(r)
for k in (4, 8, 16, 32):
    rr = by_k[k]
    util = sum((float(r['util_coord_percent']) for r in rr)) / len(rr)
    meas = sum((int(r['measured_switches']) for r in rr))
    comp = sum((int(r['completion_switches']) for r in rr))
    entry = ps['fez_noise']['pools'][str(k)]
    record(f'P={k}: utility (% of optimum)', util, 2, 'analysis/pool_sweep/results/topk_raw.csv')
    record(f'P={k}: shots', entry['shots_at_98.5'], 0, 'analysis/pool_shots/pool_size_shots.json')
    record(f'P={k}: pool construction probability (%)', 100 * entry['probability_at_shots_98.5'], 1, 'pool_size_shots.json')
    record(f'P={k}: conflicts resolved with stored alternatives (%)', 100 * meas / (meas + comp), 0, 'topk_raw.csv: measured_switches / (measured + completion switches)')
import complexity_classical as cc
enc = json.loads((FIG / 'supplementary/runtime_classical/simulations/complexity_encdec.json').read_text())
cr = enc['crossings_first_integer_N']['12.5']
cro = enc['crossings_circuit_only_first_integer_N']['12.5']
record('crossing with Hungarian (with enc/dec)', cr['exact'], 0, 'runtime_classical/simulations/complexity_encdec.json')
record('crossing with pair-swap (with enc/dec)', cr['local_P3'], 0, 'runtime_classical/simulations/complexity_encdec.json')
record('crossing with pair-swap (circuit only)', cro['local_P3'], 0, 'runtime_classical/simulations/complexity_encdec.json')
record('crossing with sequential greedy (with enc/dec)', cr['ue_order'], 0, 'runtime_classical/simulations/complexity_encdec.json', 'none: sequential greedy is fastest over the whole range')
n_x = cr['local_P3']
record('pair-swap ops / N^2 at the crossover N = 24', sum(cc.local_blocks(n_x).values()) / n_x ** 2, 0, 'complexity_classical.local_blocks (P = 3)', '29.9 at N=19, 33.4 at N=27; swap term alone 20.6 N^2 at N=24')
record('Hungarian ops / N^3', cc.t_exact(10) / cc.C0 / 1000, 0, 'complexity_classical.t_exact')
record('sequential greedy ops / NM (scan)', cc.greedy_blocks(20)['B_scan'] / (20 * cc.m_of(20)), 0, 'complexity_classical.greedy_blocks')
uc = json.loads((FIG / 'supplementary/runtime_use_cases/simulations/complexity_usecases.json').read_text())
for (key, name, n) in (('TS', 'TS', 19), ('QoS-RA', 'QoS-RO', 22), ('NES', 'NES', 27)):
    record(f'crossing {name} (with enc/dec)', uc[key]['with_encoding_decoding']['12.5'][1], 0, 'runtime_use_cases/simulations/complexity_usecases.json')
    record(f'crossing {name} (circuit only)', uc[key]['circuit_only']['12.5'][1], 0, 'runtime_use_cases/simulations/complexity_usecases.json')
m19 = cc.m_of(19)
enc19 = cc.C0 * (17 * 19 * m19 + 6 * 19)
dec19 = cc.C0 * ((math.ceil(math.log2(m19)) + 7) * 19 + 2 * m19)
share19 = 100 * (enc19 + dec19) / cc.t_quantum(19, 12.5)
record('enc+dec share of quantum time at N = 19 (%)', share19, 1, 'complexity_classical')

def qubits(n, m, c):
    return n * math.ceil(math.log2(m)) + n + math.ceil(math.log2(n + n // (c + 1) + 1)) + 2
record('qubits 4 UE x 3 O-RU, C=2', qubits(4, 3, 2), 0, 'formula')
for q in (120, 156, 1000):
    for m in (4, 8):
        nmax = max((n for n in range(1, 2000) if qubits(n, m, math.ceil(n / m)) <= q))
        record(f'max UEs, {q} qubits, M={m}', nmax, 0, 'formula with C = ceil(N/M)')
summ = list(csv.DictReader(open(FIG / 'manuscript/Fig_4/simulations/assignment_performance/results/assignment_performance_summary.csv')))
gap = {(r['use_case'], r['method']): 100 - float(r['mean_percent']) for r in summ}
record('Q-xApp max gap (%)', max((v for ((u, m), v) in gap.items() if m == 'Q-xApp')), 2, 'Fig_4 assignment_performance_summary.csv (TS 1,060 / QoS 6,561 / NES 306 inputs)')
record('pair-swap max gap (%)', max((v for ((u, m), v) in gap.items() if m == 'Local search')), 2, 'same')
g = [v for ((u, m), v) in gap.items() if m == 'UE-order']
record('sequential greedy min gap (%)', min(g), 2, 'same')
record('sequential greedy max gap (%)', max(g), 2, 'same')
f5 = list(csv.DictReader(open(FIG / 'manuscript/Fig_5/simulations/coordination/output/Fig5_coordination_data.csv')))
val = {(r['method_key'], float(r['L_position'])): float(r['mean_percent']) for r in f5}
keys = Counter((r['method_key'] for r in f5))
pick = {k: {L: v for ((kk, L), v) in val.items() if kk == k} for k in keys}
for kk in ('qxapp_p16', 'exact_topp_p16', 'local_search_nbhd_p16', 'ue_order_nbhd_p16', 'fixed_priority_conmit'):
    record(f'Fig.5 {kk} at 1+delta_c (%)', pick[kk][1.5], 1, 'Fig_5 coordination/output/Fig5_coordination_data.csv')
record('negotiation ConMit at L=7 (%)', pick['negotiation_conmit'][7.0], 2, 'same')
record('negotiation ConMit at L=8 (%)', pick['negotiation_conmit'][8.0], 2, 'same')
l1 = [pick[k][1.0] for k in pick if 1.0 in pick[k]]
record('uncoordinated utility at L=1, min (%)', min(l1), 1, 'same')
record('uncoordinated utility at L=1, max (%)', max(l1), 1, 'same')
(HERE / 'results.json').write_text(json.dumps({'rows': rows_out, 'copy_table': copy_rows}, indent=1, default=str))
lines = ['| Item | Value | Source | Note |', '|---|---|---|---|']
for r in rows_out:
    v = r['value']
    v = f'{v:.4f}'.rstrip('0').rstrip('.') if isinstance(v, float) else v
    lines.append(f"| {r['item']} | {v} | {r['source']} | {r['note']} |")
(HERE / 'results.md').write_text(chr(10).join(lines) + chr(10), encoding='utf-8')
print(len(rows_out), 'values')
