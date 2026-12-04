# Figure notes and captions

The article has seven figures. Four are supplied images, and three are generated from the recorded results by `make_figures.py`.

## Article figures

- **Figure 1. Horizon Agent reference architecture** (`manuscript/Figure_1.png`, supplied). The coordinator combines user input, retrieved memories, and goals; an independent policy gate mediates tool access; write actions can enter a human approval queue; the verifier checks outcomes; and SQLite stores state and checkpoints. The image has two typos corrected: "interieve" is now "retrieve" and "quals" is now "goals".
- **Figure 2. Horizon Agent execution and authorization workflow** (`manuscript/Figure_2.png`, supplied). The operational cycle records each stage, branches on authorization decisions, and returns only after tool outcome verification.
- **Figure 3. Overall evidence-retrieval performance** (`manuscript/Figure_3.png`, supplied). Recall@1, Recall@5, and MRR for four retrieval policies on 86 answerable LongMemEval-S cases. MRR is plotted on a 0 to 100 scale. This measures retrieval only.
- **Figure 4. Recall@1 by question type** (`manuscript/Figure_4.png`, supplied). Category denominators are 13 or 15, so individual cases are influential.
- **Figure 5. Observed exact McNemar p-values for the reranker against full-session BM25** (`figure-5-paired-test-bounds.png`, generated). Diamonds are the exact p-values from the paired analysis on the official dataset (`../replication/results/rerun/`). Bars are the bounds implied by the aggregate counts recorded before the per-question data existed; each observed value lies inside its bar.

## Supplement figures

- **Figure S1. Cases checked and violations for each property** (`figure-S1-gate-property-checks.png`, generated). Exhaustive checks (A to D) and random checks (I1 to I10) of the permission gate, with the number of cases each property was checked on and the number of violations. All violations are zero.
- **Figure S2. Decisions of three policies on 33 labeled scenarios** (`figure-S2-scenario-decisions.png`, generated). Correct, unnecessary-confirmation, ask-instead-of-stop and overreach counts for the fixed-threshold policy, the earlier-approval policy and the reference gate. The labels are the author team's, so the figure does not establish agreement with independent annotators.

## Sources

- Figures 1–4: `manuscript/`. These are the supplied images, not regenerated here.
- Figures 5, S1 and S2: `make_figures.py`, which reads `../replication/results/rerun/paired_bootstrap_results.json`, `../replication/results/mcnemar_bounds_results.json`, `delegation_scenarios_results.json`, `gate_property_results.json` and `gate_exhaustive_results.json`.

The generator needs matplotlib. It does not use the network, and it does not write to the results folder.
