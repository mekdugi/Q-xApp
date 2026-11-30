#!/usr/bin/env python3
import math

import numpy as np

N_UE = 4
N_CELL = 3
N_BITS_PER_UE = 2
N_ASSIGN = N_UE * N_BITS_PER_UE


def decode_assignment(bits):
    out = []
    for u in range(N_UE):
        c = bits[2 * u] + 2 * bits[2 * u + 1]
        out.append(c if c < N_CELL else -1)
    return out


def encode_assignment(assignment):
    idx = 0
    for u, c in enumerate(assignment):
        lab = 3 if c == -1 else c
        idx |= (lab & 1) << (2 * u)
        idx |= ((lab >> 1) & 1) << (2 * u + 1)
    return idx


def is_valid_assignment(assignment):
    return all(0 <= c < N_CELL for c in assignment)


def cell_unit_loads(assignment):
    loads = [0] * N_CELL
    for c in assignment:
        if 0 <= c < N_CELL:
            loads[c] += 1
    return loads


def cell_prb_loads(assignment, demand):
    loads = [0] * N_CELL
    for u, c in enumerate(assignment):
        if 0 <= c < N_CELL:
            loads[c] += int(demand[u][c])
    return loads


def validate_prb_params(demand, budget):
    d = np.asarray(demand)
    b = np.asarray(budget)
    if d.shape != (N_UE, N_CELL):
        raise ValueError("prb_demand must be %dx%d" % (N_UE, N_CELL))
    if b.shape != (N_CELL,):
        raise ValueError("cell_prb_budget must have length %d" % N_CELL)
    if not np.issubdtype(d.dtype, np.integer) and not np.all(d == d.astype(int)):
        raise ValueError("prb_demand must be integer")
    if not np.issubdtype(b.dtype, np.integer) and not np.all(b == b.astype(int)):
        raise ValueError("cell_prb_budget must be integer")
    if (d < 0).any():
        raise ValueError("prb_demand must be non-negative")
    if (b < 0).any():
        raise ValueError("cell_prb_budget must be non-negative")
    return d.astype(int).tolist(), b.astype(int).tolist()


def is_feasible_assignment(assignment, constraint_mode, params):
    if not is_valid_assignment(assignment):
        return False
    if constraint_mode == "unit-count":
        cap = params["cap"]
        return all(n <= cap for n in cell_unit_loads(assignment))
    if constraint_mode == "weighted-prb":
        loads = cell_prb_loads(assignment, params["demand"])
        return all(loads[c] <= int(params["budget"][c]) for c in range(N_CELL))
    raise ValueError("unknown constraint_mode %r" % constraint_mode)


def enumerate_feasible_assignments(constraint_mode, params):
    out = []
    for a0 in range(N_CELL):
        for a1 in range(N_CELL):
            for a2 in range(N_CELL):
                for a3 in range(N_CELL):
                    a = [a0, a1, a2, a3]
                    if is_feasible_assignment(a, constraint_mode, params):
                        out.append(a)
    return out


def cell_pattern_wrap(qc, assign, u, c):
    lo = assign[2 * u]
    hi = assign[2 * u + 1]
    if c == 0:
        qc.x(lo); qc.x(hi)
    elif c == 1:
        qc.x(hi)
    elif c == 2:
        qc.x(lo)
    else:
        raise ValueError("invalid cell %d" % c)


def cell_pattern_unwrap(qc, assign, u, c):
    cell_pattern_wrap(qc, assign, u, c)


def ctrl_increment(qc, ctrls, reg):
    for i in reversed(range(len(reg))):
        qc.mcx(list(ctrls) + list(reg[:i]), reg[i])


def ctrl_decrement(qc, ctrls, reg):
    for i in range(len(reg)):
        qc.mcx(list(ctrls) + list(reg[:i]), reg[i])


def qft_raw(qc, reg):
    n = len(reg)
    for k in reversed(range(n)):
        qc.h(reg[k])
        for j in range(k):
            qc.cp(math.pi / (2 ** (k - j)), reg[j], reg[k])


def iqft_raw(qc, reg):
    n = len(reg)
    for k in range(n):
        for j in reversed(range(k)):
            qc.cp(-math.pi / (2 ** (k - j)), reg[j], reg[k])
        qc.h(reg[k])


def qft_add_const(qc, reg, const, ctrls=None):
    for k in range(len(reg)):
        lam = 2.0 * math.pi * (const % (2 ** (k + 1))) / (2 ** (k + 1))
        if lam == 0.0:
            continue
        if ctrls:
            qc.mcp(lam, list(ctrls), reg[k])
        else:
            qc.p(lam, reg[k])


def qft_sub_const(qc, reg, const, ctrls=None):
    qft_add_const(qc, reg, -const % (2 ** len(reg)), ctrls)


class AssignmentValidityConstraint(object):
    name = "validity"

    def workspace_qubits(self):
        return 0

    def max_violation_events(self):
        return N_UE

    def compute(self, qc, assign, work, bad):
        for u in range(N_UE):
            ctrl_increment(qc, [assign[2 * u], assign[2 * u + 1]], bad)

    def uncompute(self, qc, assign, work, bad):
        for u in reversed(range(N_UE)):
            ctrl_decrement(qc, [assign[2 * u], assign[2 * u + 1]], bad)


class UnitCountCapacityConstraint(object):
    name = "unit-count"

    def __init__(self, cap):
        if isinstance(cap, float) and not cap.is_integer():
            raise ValueError("cap must be an integer, got %r" % cap)
        cap = int(cap)
        if cap < 1:
            raise ValueError("cap must be >= 1")
        self.cap = cap

    def workspace_qubits(self):
        return 3

    def max_violation_events(self):
        return N_CELL if self.cap < N_UE else 0

    def _count_cell(self, qc, assign, cnt, c, inverse=False):
        order = reversed(range(N_UE)) if inverse else range(N_UE)
        for u in order:
            cell_pattern_wrap(qc, assign, u, c)
            ctrls = [assign[2 * u], assign[2 * u + 1]]
            if inverse:
                ctrl_decrement(qc, ctrls, cnt)
            else:
                ctrl_increment(qc, ctrls, cnt)
            cell_pattern_unwrap(qc, assign, u, c)

    def _for_each_overcap_value(self, qc, cnt, fn):
        for v in range(self.cap + 1, N_UE + 1):
            pat = [(v >> i) & 1 for i in range(3)]
            for i, p in enumerate(pat):
                if not p:
                    qc.x(cnt[i])
            fn()
            for i, p in enumerate(pat):
                if not p:
                    qc.x(cnt[i])

    def compute(self, qc, assign, work, bad):
        cnt = work[0:3]
        for c in range(N_CELL):
            self._count_cell(qc, assign, cnt, c)
            self._for_each_overcap_value(
                qc, cnt, lambda: ctrl_increment(qc, cnt, bad))
            self._count_cell(qc, assign, cnt, c, inverse=True)

    def uncompute(self, qc, assign, work, bad):
        cnt = work[0:3]
        for c in reversed(range(N_CELL)):
            self._count_cell(qc, assign, cnt, c)
            self._for_each_overcap_value(
                qc, cnt, lambda: ctrl_decrement(qc, cnt, bad))
            self._count_cell(qc, assign, cnt, c, inverse=True)


class WeightedPRBBudgetConstraint(object):
    name = "weighted-prb"

    def __init__(self, demand, budget):
        self.demand, self.budget = validate_prb_params(demand, budget)
        self.sum_max = [sum(self.demand[u][c] for u in range(N_UE))
                        for c in range(N_CELL)]
        self.active_cells = [c for c in range(N_CELL)
                             if self.budget[c] < self.sum_max[c]]
        self.counter_bits = max(
            [1] + [int(math.ceil(math.log2(self.sum_max[c] + 1)))
                   for c in range(N_CELL) if self.sum_max[c] > 0])

    def workspace_qubits(self):
        return self.counter_bits + 1

    def max_violation_events(self):
        return len(self.active_cells)

    def _weighted_sum(self, qc, assign, ctr, c, inverse=False):
        qft_raw(qc, ctr)
        for u in range(N_UE):
            d = self.demand[u][c]
            if d == 0:
                continue
            cell_pattern_wrap(qc, assign, u, c)
            ctrls = [assign[2 * u], assign[2 * u + 1]]
            if inverse:
                qft_sub_const(qc, ctr, d, ctrls)
            else:
                qft_add_const(qc, ctr, d, ctrls)
            cell_pattern_unwrap(qc, assign, u, c)
        iqft_raw(qc, ctr)

    def _shift_thresh(self, qc, ctr, c, back=False):
        qft_raw(qc, ctr)
        if back:
            qft_add_const(qc, ctr, self.budget[c] + 1)
        else:
            qft_sub_const(qc, ctr, self.budget[c] + 1)
        iqft_raw(qc, ctr)

    def _cell(self, qc, assign, ctr, bad, c, inverse=False):
        sign = ctr[-1]
        if not inverse:
            self._weighted_sum(qc, assign, ctr, c)
            self._shift_thresh(qc, ctr, c)
            qc.x(sign)
            ctrl_increment(qc, [sign], bad)
            qc.x(sign)
            self._shift_thresh(qc, ctr, c, back=True)
            self._weighted_sum(qc, assign, ctr, c, inverse=True)
        else:
            self._weighted_sum(qc, assign, ctr, c)
            self._shift_thresh(qc, ctr, c)
            qc.x(sign)
            ctrl_decrement(qc, [sign], bad)
            qc.x(sign)
            self._shift_thresh(qc, ctr, c, back=True)
            self._weighted_sum(qc, assign, ctr, c, inverse=True)

    def compute(self, qc, assign, work, bad):
        ctr = work[0:self.counter_bits + 1]
        for c in self.active_cells:
            self._cell(qc, assign, ctr, bad, c)

    def uncompute(self, qc, assign, work, bad):
        ctr = work[0:self.counter_bits + 1]
        for c in reversed(self.active_cells):
            self._cell(qc, assign, ctr, bad, c, inverse=True)


class ConstraintAggregator(object):
    def __init__(self, modules):
        self.modules = list(modules)
        v_max = sum(m.max_violation_events() for m in self.modules)
        self.v_max = v_max
        self.bad_bits = max(1, int(math.ceil(math.log2(v_max + 1)))) if v_max else 1
        self.work_bits = max([0] + [m.workspace_qubits() for m in self.modules])

    def compute(self, qc, assign, work, bad):
        for m in self.modules:
            m.compute(qc, assign, work, bad)

    def uncompute(self, qc, assign, work, bad):
        for m in reversed(self.modules):
            m.uncompute(qc, assign, work, bad)

    def classical_violation_count(self, assignment_bits):
        a = decode_assignment(assignment_bits)
        n = 0
        for m in self.modules:
            if isinstance(m, AssignmentValidityConstraint):
                n += sum(1 for c in a if c == -1)
            elif isinstance(m, UnitCountCapacityConstraint):
                n += sum(1 for load in cell_unit_loads(a) if load > m.cap)
            elif isinstance(m, WeightedPRBBudgetConstraint):
                loads = cell_prb_loads(a, m.demand)
                n += sum(1 for c in m.active_cells if loads[c] > m.budget[c])
            else:
                raise TypeError("unknown module %r" % m)
        return n


def make_unit_count_aggregator(cap=2):
    return ConstraintAggregator([
        AssignmentValidityConstraint(),
        UnitCountCapacityConstraint(cap),
    ])


def make_weighted_prb_aggregator(demand, budget):
    return ConstraintAggregator([
        AssignmentValidityConstraint(),
        WeightedPRBBudgetConstraint(demand, budget),
    ])


def mark_bad_zero(qc, bad, target):
    for q in bad:
        qc.x(q)
    qc.mcx(list(bad), target)
    for q in bad:
        qc.x(q)
