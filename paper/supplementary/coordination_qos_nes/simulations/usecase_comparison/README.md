# Energy-saving workload: ConMit results

`plot_data/fig5_three_panel_aggregated.csv` holds the stored results of the
energy-saving workload of panel (b) of the QoS/NES coordination figure: the
Fig. 5 network model with O-RU capacities 7/7/0 in every domain (the third
O-RU sleeps), seeds 100–199. It lists the mean utility of Q-xApp and of
fixed-priority and negotiation-based ConMit at each coordination stage.

The candidate-pool curves of the same workload are computed in
[`../pool_heuristics/`](../pool_heuristics/README.md), which also checks its
Q-xApp values against this file when plotting.
