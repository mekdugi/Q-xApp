# Runtime formulas (with encoding and decoding)

How the five curves of the runtime figure are computed. The calculation is in
[complexity_encdec.py](complexity_encdec.py); no measured values are used.

## 1. Symbols and unit costs

| Symbol | Meaning | Value |
|---|---|---|
| N | Number of UEs | 4–1,000 |
| M | Number of O-RUs | max(2, N/10) |
| k | Address bits for one UE's assignment | ⌈log₂M⌉ |
| L | Number of UE–O-RU links | NM |
| c₀ | Time of one elementary classical operation | 0.182 ns |
| τ | Time of one logical layer | 12.5 ns |

**Elementary operations.** On the classical side, the work of a C++ loop is
counted in machine-instruction units.

| Work | Operations |
|---|---:|
| Memory read | 1 |
| Memory write | 1 |
| Addition, subtraction, multiplication | 1 |
| Comparison | 1 |
| Loop control (counter increment + end check) | 2 |
| Address of a 2-D table entry U[u][c] | 2 |

Reading one table entry counts as 3 (address 2 + read 1).

**Origin of c₀.** The Hungarian curve of the manuscript, 0.364N³ ns, is
0.182 ns × 2N³. The same unit cost is used for every classical operation.

## 2. Q-xApp curve

  t_Q(N) = c₀ · E(N) + τ · D_TS(N) + c₀ · P(N)

| Term | Meaning | Executed on |
|---|---|---|
| E(N) | Input encoding: operations to turn the rate table into rotation angles | Classical |
| D_TS(N) | Depth of one circuit execution | Quantum |
| P(N) | Output decoding: operations to read and check one measured sample | Classical |

The dotted curve ("Q-xApp, circuit only") plots only the middle term
τ · D_TS(N) and equals the manuscript curve.

### 2.1 Circuit depth D_TS(N)

  D_TS(N) = 2N log₂N + 2 log₂N + 2 log₂M + 2M + log₂(N log₂M) + 3

| Term | Meaning |
|---|---|
| 2N log₂N | Per-UE occupancy counting (compute and uncompute) |
| 2 log₂N + 2 log₂M | Capacity comparison and per-O-RU aggregation |
| 2M | Utility rotations |
| log₂(N log₂M) + 3 | Joint marking and assignment reflection |

This is the depth model of the manuscript
(`flexric/xApp/tests/Q_xApp_Complexity_tree_gyh_rev2.md`, Sec. 10.3). State
preparation, utility-encoding gates, constraint checking, and amplification
are all included.

### 2.2 Encoding E(N)

The angles of the utility rotations are computed from the rate table
(`v5_row_shift_weights` in `dqna_ts.py`, `phi` in `reuse_path_v2.py`).

  w[u][c] = exp(λ (r[u][c] − m_u) / R)
  θ[u][c] = 2 arccos √w[u][c]

- r[u][c] is the rate between UE u and O-RU c.
- m_u is the highest rate of UE u, and R is the highest rate in the table.
- λ is a constant that sets the slope of the weights.

Since √w = exp(x/2), the angle is a function of one scalar.

  θ = g(x) = 2 arccos(exp(x/2)),  x = λ (r − m_u) / R,  −λ ≤ x ≤ 0

The rotation angle has finite precision, so x is quantized to that precision
and θ is read from a precomputed table of g. The table does not depend on the
input and is built once outside the control loop.

**Block A. Highest rates**

| Unit | Operations | Count |
|---|---|---:|
| Table entry | Loop 2, rate read 3, compare with row maximum 1, update 1 | 7 |
| UE | Initialize row maximum 2, store 1, compare and update global maximum 3 | 6 |

  T_A = 7NM + 6N

**Block B. Angle lookup and store**

| Unit | Operations | Count |
|---|---|---:|
| Table entry | Loop 2, rate read 3, subtract m_u 1, scale by λ/R 1, convert to table index 1, table read 1, angle write 1 | 10 |

  T_B = 10NM

**Total**

  E(N) = 17NM + 6N

With M = N/10:

  E(N) = 1.7N² + 6N
  c₀ · E(N) = 0.309N² + 1.09N ns

### 2.3 Decoding P(N)

One sample measured from one circuit execution is processed.

| Block | Operations | Count |
|---|---|---:|
| Read assignment | k address bits per UE | kN |
| Utility sum | Per UE: table read 3, add 1 | 4N |
| Occupancy count | Per UE: read, add, and write the O-RU counter | 3N |
| Capacity check | Per O-RU: read occupancy 1, compare with cap 1 | 2M |

  P(N) = (k + 7)N + 2M

With M = N/10, c₀ · P(N) = 0.182 (⌈log₂(N/10)⌉ + 7.2) N ns.

### 2.4 Order of the Q-xApp total

| Term | In N, M | With M = N/10 | Leading term (ns) |
|---|---|---|---|
| Encoding | O(NM) | O(N²) | 0.309N² |
| Circuit depth | O(N log N) | O(N log N) | 25N log₂N |
| Decoding | O(N log M) | O(N log N) | 0.182N log₂N |

The circuit term dominates for small N and the encoding term from N ≈ 780.
The decoding term is about 1 % of the circuit term over the whole range.

## 3. Classical curves

The classical curves of `complexity_encdec.py` are as follows.

### 3.1 Hungarian

  T_H(N) = 2N³,  t_H(N) = 0.364N³ ns

The r²c steps of the rectangular Hungarian algorithm (r = N, c = 2N). Same as
the manuscript curve.

### 3.2 Pair-swap refinement (local search)

An initial assignment is built in decreasing order of utility, followed by at
most three passes of relocations and swaps.

  T_LS(N) = 16L + 9L log₂L + 6N + 3 · [14NM + N(N − 1)/2 · (5 + 16(1 − 1/M))]

| Term | Meaning |
|---|---|
| 16L + 6N | Building the link list and scanning the initial assignment |
| 9L log₂L | Sorting the links |
| 14NM | Relocation checks in one pass |
| N(N − 1)/2 · (5 + 16(1 − 1/M)) | Swap checks in one pass |

With M = N/10, T_LS(N) = 37.3N² + 0.9N² log₂(N²/10) − 265.5N + 240. The swap
term looks at UE pairs and is N² regardless of M.

### 3.3 Sequential greedy

UEs are visited in turn and each is assigned to the highest-utility O-RU with
remaining capacity (`ue_order()` in the repository code).

  T_UE(N) = M + 8NM + 10N

| Unit | Operations | Count |
|---|---|---:|
| Candidate | Loop 2, occupancy read 1, cap compare 1, utility read 1, compare with best 1, update best and choice 2 | 8 |
| UE | Row pointer 2, initialization 2, store assignment 1, increment occupancy 3, loop 2 | 10 |
| Occupancy reset | 1 per O-RU | M |

This is an upper bound that assumes every candidate passes the capacity check
and updates the best value. With M = N/10, T_UE(N) = 0.8N² + 10.1N.

## 4. The five curves

| Curve | Formula (ns) | Order (N, M) | Order (M = N/10) |
|---|---|---|---|
| Q-xApp | 0.182 E(N) + 12.5 D_TS(N) + 0.182 P(N) | O(NM + N log N) | O(N²) |
| Q-xApp, circuit only | 12.5 D_TS(N) | O(N log N) | O(N log N) |
| Hungarian | 0.364N³ | O(N³) | O(N³) |
| Pair-swap refinement | 0.182 T_LS(N) | O(N² + NM log NM) | O(N² log N), leading coefficient on N² |
| Sequential greedy | 0.182 T_UE(N) | O(NM) | O(N²) |

The Q-xApp encoding and sequential greedy both scan the table once, O(NM).
Per entry, encoding costs 17 operations and sequential greedy 8, so the
Q-xApp curve always lies above it.

## 5. Crossovers

**Method.** Starting from N = 4, N is increased by one until
t_Q(N) ≤ t_classical(N) first holds (integer crossover). Bisection on the
preceding interval then finds the real N at which the curves are equal
(continuous crossover).

| Compared with | Circuit only | With encoding and decoding |
|---|---:|---:|
| Hungarian | 19 (continuous 18.11) | 19 (continuous 18.83) |
| Pair-swap refinement | 23 (continuous 22.22) | 24 (continuous 23.71) |
| Sequential greedy | 1,874 | none |

**Values at N = 24** (M = 2.4, k = 2)

| Term | Operations or depth | Time |
|---|---:|---:|
| Encoding E | 1,123 | 0.20 µs |
| Circuit D_TS | 244.5 layers | 3.06 µs |
| Decoding P | 221 | 0.04 µs |
| Q-xApp total | | 3.30 µs |
| Pair-swap refinement | | 3.35 µs |
| Hungarian | | 5.03 µs |
| Sequential greedy | | 0.13 µs |

## 6. Assumptions

- **One circuit execution.** Encoding is done once per decision and decoding
  once per sample. Each curve adds the full encoding and one sample to one
  circuit execution. Repeated executions are a constant factor and are not
  multiplied in.
- **Lookup table.** Block B does not call exp or arccos. The current Python
  implementation calls `np.exp` and `np.arccos`, so these formulas assume a
  lookup-table implementation.
- **Manuscript depth model.** Each UE–O-RU pair has one rotation, so the
  angles are used directly. The reduced circuit for Fez goes through a
  Gray-code transform, which adds an O(NM log M) term to encoding.
- **Out of scope.** Parameter transfer, QPU access, initialization, and
  repetition delay are not included.
