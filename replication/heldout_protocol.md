# Held-out protocol for retrieval tuning (LongMemEval-S)

Written before the held-out scores were computed.

1. **Split.** The 470 answerable questions are split 50/50, stratified by question type, with seed 20261201. The split file and its SHA-256 are written before any retrieval score is computed (`results/heldout/split.json`, `split.sha256`).
2. **Candidate settings.** BM25 over full sessions with k1 in {0.9, 1.2, 1.5, 2.0, 2.5} and b in {0.4, 0.6, 0.75, 0.9, 1.0}: 25 settings. These are generic parameters, not benchmark-specific cues.
3. **Selection.** On the development half only, choose the setting with the highest mean reciprocal rank. Ties go to the default (k1 = 1.5, b = 0.75).
4. **Test.** Evaluate the selected setting once on the test half, against the default. Primary outcome: the difference in Recall@1, with an exact two-sided McNemar test on gains and losses (alpha = 0.05). Secondary: the MRR difference, with a 10,000-resample paired bootstrap.
5. **Reference only.** The type-aware reranker is reported on the test half for comparison. It was designed on the full set, so its test-half result is not a held-out result and is labeled as such.

Not covered: a preference-specific method designed on the development half and tested on the test half. That needs a new design step and is future work.
