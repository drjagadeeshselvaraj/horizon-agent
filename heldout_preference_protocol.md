# Held-out protocol for a preference-retrieval method (LongMemEval-S)

Written before the preference scores below were computed. It uses the split in `results/heldout/split.json` (hash in `split.sha256`), which was fixed earlier and is not changed here.

1. **Method.** For single-session-preference questions, rank sessions by a weighted reciprocal-rank fusion of full-session BM25 and user-turns-only BM25: score = (1 - w)/(1 + rank_full) + w/(1 + rank_user), where w is one of {0.0, 0.2, 0.4, 0.6, 0.8, 1.0}. No preference-cue lists are used. This is the only tunable parameter.
2. **Selection.** On the development preference questions only, choose w with the highest mean reciprocal rank. Ties go to w = 0 (full-session BM25).
3. **Test.** Evaluate the selected w once on the test preference questions against full-session BM25. Primary outcome: the Recall@1 difference, with an exact two-sided McNemar test (alpha = 0.05). Secondary: the MRR difference with a 10,000-resample paired bootstrap.
4. **Power.** There are about fifteen test preference questions. A two-sided exact test reaches p < 0.05 only with at least six net gains and no losses (see the earlier detectable-effect table). A non-significant result is therefore the expected outcome unless the effect is large.
5. **Reference.** The type-aware reranker from earlier is shown on the same test questions, labeled as not held out, because it was designed on the full set.
