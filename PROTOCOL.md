# Protocol: independent labels and model runs for the delegation scenarios

This protocol is fixed before any annotation or model run. It supports the scenario check in manuscript Section 9.2. Neither step has been carried out yet.

## Why

The 33 scenarios were labeled by the manuscript's author team from the formal rule. That shows the implementation follows the rule, not that the rule matches what careful people would decide. Independent labels test the second point.

## Independent labels

- **Annotators.** At least two, preferably three, who are not authors and have worked with software delivery (branches, pull requests, CI). Each works alone and sees only `ANNOTATOR_GUIDE.md`, `scenarios_blinded.csv`, and `annotation_template.csv`. Nobody outside the author team receives `_key_do_not_share/`.
- **Generate the packet.** From `agent/`: `python make_annotation_packet.py ../replication/annotation`. Item order is shuffled with a fixed seed, so the packet and its key regenerate identically. The key is written to `_key_do_not_share/`, which git ignores and which is not included in the exported archives. Send annotators only the three files named above (`annotator_packet.zip` has exactly those).
- **Score.** From `agent/`: `python score_annotations.py ../replication/annotation/_key_do_not_share/key.csv ann1.csv ann2.csv [ann3.csv]`.
- **Pre-specified analysis.**
  1. Percent agreement and Cohen's kappa for every pair of annotators, with a bootstrap 95% interval; Fleiss' kappa when there are three or more.
  2. Consensus label per item by majority. A tie is resolved by one further annotator (`--adjudicated`), or left out and reported.
  3. Agreement between the consensus and the author team's labels, with every disagreement listed.
  4. The three policies re-scored on the consensus labels.
- **Secondary analysis, fixed in advance.** A walkthrough of the blinded packet by the author team (not independent, and not data) found two groups where the correct decision is a design choice rather than a settled fact: (a) an unconditioned standing grant for the high-impact tool (one item), and (b) a grant and a prohibition that both apply to the same request (three items, one per tool). Report agreement and the policy comparison for all 33 items and again without these four, and discuss them separately whatever the annotators decide.
- **Reporting.** Report the results whatever they show. Where the consensus differs from the author labels, report Table 7 under both label sets instead of replacing one with the other. A pairwise kappa below 0.6 means the scenarios are ambiguous, and they should be rewritten and re-labeled before being used as ground truth.

## Model runs

`agent/evaluate_endtoend.py --planner model` lets a real language model propose the actions while the real gate decides.

- Set `HORIZON_MODEL` and `HORIZON_API_KEY` (or a local `HORIZON_API_BASE`). Record the model name and version, the date, and the settings. The adapter uses temperature 0.
- Run at least three times and report each run, not only the mean.
- Do not change prompts or tools after the first look at these scenarios. Any change starts a new, separately reported experiment.
- The `stub:` planners only validate the harness. They are not model results and must not be reported as such.
- The model sees only a plain-language request, never the permissions. Differences from `stub:faithful` therefore measure the planner's deviations: missing or extra calls, wrong arguments, or false claims.

## Limits

Thirty-three synthetic scenarios in one repository setting, with one tool per risk class. The results cannot show benefit to users or performance on real work.
