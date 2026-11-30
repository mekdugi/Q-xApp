# Q-xApp figures

Figures 1–5 of the manuscript and additional results that support it. The
PDFs of Figs. 1–5 are converted from the submitted EPS files.

Each figure folder holds the figure files. `code/` holds the editable source or
the plotting code and its inputs. Figures whose data can be recomputed also
have `simulations/`.

## Manuscript

| Figure | Content | Final files | Source and code |
|---|---|---|---|
| [Fig. 1](manuscript/Fig_1/) | Near-RT control over shared RAN infrastructure | [PDF](manuscript/Fig_1/Fig_1.pdf) · [EPS](manuscript/Fig_1/Fig_1.eps) | [Slide 1](manuscript/Fig_1/code/Figures.pptx) · [EPS export](manuscript/Fig_1/code/export_eps.py) |
| [Fig. 2](manuscript/Fig_2/) | Q-xApp processing flow | [PDF](manuscript/Fig_2/Fig_2.pdf) · [EPS](manuscript/Fig_2/Fig_2.eps) | [Slide 2](manuscript/Fig_2/code/Figures.pptx) · [EPS export](manuscript/Fig_2/code/export_eps.py) |
| [Fig. 3](manuscript/Fig_3/) | Quantum–classical coordination | [PDF](manuscript/Fig_3/Fig_3.pdf) · [EPS](manuscript/Fig_3/Fig_3.eps) | [Slide 3](manuscript/Fig_3/code/Figures.pptx) · [EPS export](manuscript/Fig_3/code/export_eps.py) |
| [Fig. 4](manuscript/Fig_4/) | Control path and assignment performance | [PDF](manuscript/Fig_4/Fig_4.pdf) · [EPS](manuscript/Fig_4/Fig_4.eps) | [Slide 4](manuscript/Fig_4/code/Figures.pptx) · [EPS export](manuscript/Fig_4/code/export_eps.py) |
| [Fig. 5](manuscript/Fig_5/) | Utility recovery across coordination rounds | [PDF](manuscript/Fig_5/Fig_5.pdf) · [EPS](manuscript/Fig_5/Fig_5.eps) | [Slide 5](manuscript/Fig_5/code/Figures.pptx) · [EPS export](manuscript/Fig_5/code/export_eps.py) |

Figs. 1–5 come from one PowerPoint file; each figure uses the slide with its
number. The plots and map of Fig. 4 and the coordination plot of Fig. 5 are
also stored in each figure's `code/`. The EPS files of Figs. 1–5 have outlined
text. The frozen workload and runner of Fig. 5 are in
[`manuscript/Fig_5/simulations/workload/`](manuscript/Fig_5/simulations/workload/).

## Additional results

Detailed results that are not shown in the manuscript.

| Folder | Content | Final files | Plotting code |
|---|---|---|---|
| [`objective_amplification/`](supplementary/objective_amplification/) | Measurement distributions with constraint marking alone and with objective amplification (132 samples) | [PDF](supplementary/objective_amplification/objective_amplification.pdf) · [EPS](supplementary/objective_amplification/objective_amplification.eps) | [plot_aq_label.py](supplementary/objective_amplification/code/plot_aq_label.py) |
| [`runtime_classical/`](supplementary/runtime_classical/) | Runtime of Q-xApp (with encoding and decoding; circuit only dotted) and classical assignment methods | [PDF](supplementary/runtime_classical/runtime_classical.pdf) · [EPS](supplementary/runtime_classical/runtime_classical.eps) | [export_vector.py](supplementary/runtime_classical/code/export_vector.py) |
| [`runtime_use_cases/`](supplementary/runtime_use_cases/) | Runtime across three use cases and the crossovers with the Hungarian algorithm | [PDF](supplementary/runtime_use_cases/runtime_use_cases.pdf) · [EPS](supplementary/runtime_use_cases/runtime_use_cases.eps) | [export_vector.py](supplementary/runtime_use_cases/code/export_vector.py) |
| [`coordination_qos_nes/`](supplementary/coordination_qos_nes/) | Coordination for QoS-based resource optimization and network energy saving | [PDF](supplementary/coordination_qos_nes/coordination_qos_nes.pdf) · [EPS](supplementary/coordination_qos_nes/coordination_qos_nes.eps) | [plot_pools.py](supplementary/coordination_qos_nes/code/pool_heuristics/plot_pools.py) |

| Folder | Content |
|---|---|
| [`analysis/`](analysis/) | Circuit construction, noise, complexity, and candidate-pool analyses |
| [`summary/`](summary/results.md) | Key numbers computed from the stored data |

[Build commands and environments](BUILD.txt) · [Figure and file index](FIGURES.tsv) · [EPS bundle of Figs. 1–5](manuscript/QxApp_Fig_1-5_EPS.zip)
