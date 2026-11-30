#!/usr/bin/env python3
import math
import os
import sys

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import dqna_constraints as dcon

N_UE = dcon.N_UE
N_CELL = dcon.N_CELL
N_BITS_PER_UE = dcon.N_BITS_PER_UE
N_ASSIGN = dcon.N_ASSIGN

MAX_FRACTIONAL_BITS = 52


def _strict_nonneg_int(name, v):
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise ValueError("%s must be a non-negative int (bool/float/str "
                         "rejected), got %r" % (name, v))
    return v


QUANT_ERROR_LSB = N_UE


def quantize_utility(rate_or_utility, fractional_bits, rounding="nearest"):
    if (not isinstance(fractional_bits, int) or isinstance(fractional_bits, bool)
            or fractional_bits < 0):
        raise ValueError("fractional_bits must be a non-negative int "
                         "(bool/float/str rejected)")
    if fractional_bits > MAX_FRACTIONAL_BITS:
        raise ValueError("fractional_bits must be <= %d" % MAX_FRACTIONAL_BITS)
    if rounding not in ("nearest", "floor", "ceil"):
        raise ValueError("rounding must be nearest|floor|ceil")
    obj = np.asarray(rate_or_utility, dtype=object)
    for v in obj.flat:
        if isinstance(v, bool) or not isinstance(
                v, (int, float, np.integer, np.floating)):
            raise ValueError("utility elements must be real numbers "
                             "(bool/str/complex rejected), got %r" % (v,))
    scale = 1 << fractional_bits
    arr = np.asarray(rate_or_utility, dtype=float)
    if not np.all(np.isfinite(arr)):
        raise ValueError("utility contains NaN/inf")
    if np.any(arr < 0.0):
        raise ValueError("utility must be non-negative for the threshold oracle")
    scaled = arr * scale
    if rounding == "nearest":
        q = np.rint(scaled)
    elif rounding == "floor":
        q = np.floor(scaled)
    else:
        q = np.ceil(scaled)
    _TWO63 = 2.0 ** 63
    if not np.all(np.isfinite(q)) or np.any(np.abs(q) >= _TWO63):
        raise OverflowError(
            "quantized utility exceeds int64 range "
            "(value * 2**fractional_bits too large); reduce fractional_bits or "
            "the utility magnitude before quantization")
    q = q.astype(np.int64)
    if arr.ndim == 0:
        return int(q)
    return q.astype(int).tolist()


def quantize_threshold(threshold, fractional_bits, mode="ceil"):
    _strict_nonneg_int("fractional_bits", fractional_bits)
    if fractional_bits > MAX_FRACTIONAL_BITS:
        raise ValueError("fractional_bits must be <= %d" % MAX_FRACTIONAL_BITS)
    if mode not in ("ceil", "floor", "nearest"):
        raise ValueError("mode must be ceil|floor|nearest")
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
        raise ValueError("threshold must be a real number (bool/str rejected)")
    t = float(threshold)
    if not math.isfinite(t):
        raise ValueError("threshold must be finite")
    if t < 0.0:
        raise ValueError("threshold must be non-negative")
    scaled = t * (1 << fractional_bits)
    if mode == "ceil":
        return int(math.ceil(scaled))
    if mode == "floor":
        return int(math.floor(scaled))
    return int(round(scaled))


def utility_table_max_sum(table):
    rows = list(table)
    if len(rows) != N_UE or any(len(list(r)) != N_CELL for r in rows):
        raise ValueError("utility table must be %dx%d" % (N_UE, N_CELL))
    total = 0
    for r in rows:
        row_ints = []
        for v in r:
            if isinstance(v, bool) or not isinstance(v, (int, np.integer)):
                raise ValueError("quantized utility must be integers "
                                 "(bool/float rejected), got %r" % (v,))
            iv = int(v)
            if iv < 0:
                raise ValueError("quantized utility must be non-negative")
            row_ints.append(iv)
        total += max(row_ints)
    return total


def utility_register_width(num_items, max_quantized_value):
    _strict_nonneg_int("num_items", num_items)
    _strict_nonneg_int("max_quantized_value", max_quantized_value)
    max_sum = num_items * max_quantized_value
    return max(1, max_sum.bit_length()) if max_sum > 0 else 1


def accumulator_total_width(table, threshold_value):
    max_sum = utility_table_max_sum(table)
    tau = _strict_nonneg_int("threshold_value", threshold_value)
    span = max(max_sum, tau)
    value_bits = max(1, span.bit_length()) if span > 0 else 1
    return value_bits + 1, value_bits, max_sum


def assert_accumulator_capacity(table, threshold_value, provided_width):
    _strict_nonneg_int("provided_width", provided_width)
    need_w, value_bits, max_sum = accumulator_total_width(table, threshold_value)
    if provided_width < need_w:
        raise OverflowError(
            "accumulator width %d insufficient: need %d qubits (value_bits=%d, "
            "max_sum=%d, tau=%d)" % (int(provided_width), need_w, value_bits,
                                     max_sum, int(threshold_value)))
    return need_w


def append_utility_accumulator(qc, assign, utility_acc, work, table,
                               inverse=False):
    q = np.asarray(table, dtype=np.int64)
    dcon.qft_raw(qc, utility_acc)
    for u in range(N_UE):
        for c in range(N_CELL):
            d = int(q[u][c])
            if d == 0:
                continue
            dcon.cell_pattern_wrap(qc, assign, u, c)
            ctrls = [assign[2 * u], assign[2 * u + 1]]
            if inverse:
                dcon.qft_sub_const(qc, utility_acc, d, ctrls)
            else:
                dcon.qft_add_const(qc, utility_acc, d, ctrls)
            dcon.cell_pattern_unwrap(qc, assign, u, c)
    dcon.iqft_raw(qc, utility_acc)


def append_geq_threshold(qc, utility_acc, threshold_value, threshold_flag,
                         work, inverse=False):
    sign = utility_acc[-1]
    if not inverse:
        dcon.qft_raw(qc, utility_acc)
        dcon.qft_sub_const(qc, utility_acc, int(threshold_value))
        dcon.iqft_raw(qc, utility_acc)
        qc.x(sign)
        qc.cx(sign, threshold_flag)
        qc.x(sign)
        dcon.qft_raw(qc, utility_acc)
        dcon.qft_add_const(qc, utility_acc, int(threshold_value))
        dcon.iqft_raw(qc, utility_acc)
    else:
        dcon.qft_raw(qc, utility_acc)
        dcon.qft_sub_const(qc, utility_acc, int(threshold_value))
        dcon.iqft_raw(qc, utility_acc)
        qc.x(sign)
        qc.cx(sign, threshold_flag)
        qc.x(sign)
        dcon.qft_raw(qc, utility_acc)
        dcon.qft_add_const(qc, utility_acc, int(threshold_value))
        dcon.iqft_raw(qc, utility_acc)


def append_joint_threshold_mark(qc, bad, threshold_flag, phase_target, work):
    controls = list(bad) + [threshold_flag]
    for q in bad:
        qc.x(q)
    if len(controls) > 4 and work:
        qc.mcx(controls, phase_target, ancilla_qubits=[work[0]],
               mode="recursion")
    else:
        qc.mcx(controls, phase_target)
    for q in bad:
        qc.x(q)


def build_threshold_compute_block(table, threshold_value, acc_width, work_bits,
                                  name="Uthr"):
    from qiskit import QuantumCircuit, QuantumRegister
    assert_accumulator_capacity(table, threshold_value, acc_width)
    assign = QuantumRegister(N_ASSIGN, "assign")
    acc = QuantumRegister(acc_width, "acc")
    flag = QuantumRegister(1, "tflag")
    regs = [assign, acc, flag]
    work = None
    if work_bits > 0:
        work = QuantumRegister(work_bits, "twork")
        regs.append(work)
    qc = QuantumCircuit(*regs, name=name)
    work_list = list(work) if work is not None else []
    append_utility_accumulator(qc, list(assign), list(acc), work_list, table)
    append_geq_threshold(qc, list(acc), threshold_value, flag[0], work_list)
    return qc


def build_threshold_oracle_circuit(table, threshold_value, aggregator,
                                   fractional_bits=None):
    from qiskit import QuantumCircuit, QuantumRegister
    W, value_bits, max_sum = accumulator_total_width(table, threshold_value)
    bad_bits = aggregator.bad_bits
    cwork_bits = aggregator.work_bits
    assign = QuantumRegister(N_ASSIGN, "assign")
    acc = QuantumRegister(W, "acc")
    flag = QuantumRegister(1, "tflag")
    bad = QuantumRegister(bad_bits, "bad")
    regs = [assign, acc, flag, bad]
    cwork = None
    if cwork_bits > 0:
        cwork = QuantumRegister(cwork_bits, "cwork")
        regs.append(cwork)
    tgt = QuantumRegister(1, "phase")
    synth = QuantumRegister(1, "synth")
    regs += [tgt, synth]
    qc = QuantumCircuit(*regs, name="O_tau")

    cwork_list = list(cwork) if cwork is not None else []
    block = build_threshold_compute_block(table, threshold_value, W,
                                          work_bits=1)
    block_qubits = list(assign) + list(acc) + [flag[0]] + [synth[0]]
    qc.x(tgt[0])
    qc.h(tgt[0])
    aggregator.compute(qc, list(assign), cwork_list[:aggregator.work_bits],
                       list(bad))
    qc.append(block.to_instruction(), block_qubits)
    append_joint_threshold_mark(qc, list(bad), flag[0], tgt[0], [synth[0]])
    qc.append(block.inverse().to_instruction(), block_qubits)
    aggregator.uncompute(qc, list(assign), cwork_list[:aggregator.work_bits],
                         list(bad))
    qc.h(tgt[0])
    qc.x(tgt[0])

    spec = {"acc_width": W, "value_bits": value_bits, "max_sum": max_sum,
            "bad_bits": bad_bits, "constraint_work_bits": cwork_bits,
            "quantized_threshold": int(threshold_value),
            "fractional_bits": fractional_bits, "n_qubits": qc.num_qubits,
            "predicate": "f_hard(x) AND (sum_u q[u][x_u] >= %d)"
                         % int(threshold_value),
            "predicate_domain": "quantized-integer-utility-sum"}
    return qc, spec


def classical_utility(assignment, table):
    q = np.asarray(table, dtype=np.int64)
    total = 0
    for u, c in enumerate(assignment):
        if 0 <= c < N_CELL:
            total += int(q[u][c])
    return total


def classical_threshold_predicate(assignment, table, threshold_value,
                                  constraint_mode, params):
    if not dcon.is_feasible_assignment(assignment, constraint_mode, params):
        return False
    return classical_utility(assignment, table) >= int(threshold_value)


def acceptable_set(table, threshold_value, constraint_mode, params):
    out = []
    for a0 in range(N_CELL):
        for a1 in range(N_CELL):
            for a2 in range(N_CELL):
                for a3 in range(N_CELL):
                    a = [a0, a1, a2, a3]
                    if classical_threshold_predicate(a, table, threshold_value,
                                                     constraint_mode, params):
                        out.append(a)
    return out
