# Held-out protocol for preference retrieval (not yet run)

This note fixes the evaluation design before any new retrieval method is tried. No new method was developed or evaluated here, because the dataset is needed to test one.

## Why a protocol is needed

- LongMemEval-S has 30 single-session-preference questions, all answerable. Full-session BM25 ranks the evidence session first in 11 of 30 (36.67%) and within the top five in 26 of 30 (86.67%). The type-aware reranker reaches 12 of 30 at rank one.
- The reranker's preference cues were chosen after BM25 results on this same benchmark were known, so these 30 questions are not a clean test set for that reranker or for any method tuned on them.
- Only 30 questions exist, so a split leaves little to test on.

## Protocol

1. **Freeze before testing.** Write the method, cue lists, and hyperparameter ranges down before looking at test-fold results.
2. **Split by seed.** Use a fixed seed to assign the 30 question identifiers to folds. For a single held-out split, use 15 development and 15 test questions. For nested cross-validation, tune inside each training fold only and test each question exactly once.
3. **Compare paired.** Score the new method and full-session BM25 on the same test questions. Report Recall@1, Recall@5, and MRR, per-question ranks, and an exact McNemar test on Recall@1 gains and losses (`replication/paired_bootstrap.py` computes these).
4. **Report negative results.** State the number of methods and settings tried.
5. **Do not pool tuning and test data.** Any run that tunes on all 30 questions is exploratory and must be labeled so.

## What is detectable

Two-sided exact McNemar test at the 0.05 level, counting only questions whose rank-one result changed:

| Losses | Gains needed |
|---|---|
| 0 | 6 |
| 1 | 8 |
| 2 | 10 |
| 3 | 12 |
| 4 | 13 |

With 15 test questions, 6 gains is a 40-point improvement. With all 30 questions tested once in cross-validation, 6 gains is a 20-point improvement. The 3.3-point gain of the current reranker (1 question) is far below what this benchmark can detect. Detecting smaller effects needs more preference questions from another benchmark.
