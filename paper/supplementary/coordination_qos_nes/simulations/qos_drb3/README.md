# QoS flow–DRB coordination, three DRBs

Settings of the QoS flow–DRB experiment in panel (a) of the QoS/NES
coordination figure.

| Item | Value |
|---|---|
| DRBs | Three per domain, PRB budgets 7/7/6 (same as the O-RU budgets of Fig. 5) |
| Service classes | Best effort 50 %, GBR 30 %, delay critical 20 % |
| Class–DRB fit | Delay critical (1.5, 1.3, 1.1), GBR (1.1, 1.25, 1.0), best effort (0.8, 0.9, 1.0). Every DRB is usable; each class prefers one DRB |
| Utility | Fig. 5 rate term × fit |
| Unchanged | Topology, UE demand 2–6, K = 16, Q-xApp sampling model of Fig. 5 |
| Seeds | 100–199 |

## Results (100 seeds, % of optimum)

| Method | L=1 | 1+δc | L=2 | L=9 |
|---|---:|---:|---:|---:|
| Quantum-classical hybrid | 70.24 | 96.10 | – | 96.10 |
| Fixed-priority ConMit | 70.13 | 85.82 | – | 85.82 |
| Negotiation-based ConMit | 70.13 | – | 87.21 | 96.22 |

Hybrid minus fixed priority is 10.28 pp on average. Negotiation is 0.12 pp
higher on average at L = 9 (lower up to L = 8).

## Reproduce

```bash
python -B qos_drb3/qos_drb_coordination.py --output /path/to/results
```
