# LongMemEval Retrieval Improvement

## What changed

I added a conservative type-aware reranker to the BM25 baseline:

- For preference questions, it blends full-session BM25 with BM25 over user turns and uses preference-language cues to reorder only the original top five. This preserves the baseline's top-five coverage.
- For temporal questions with an explicit time window, it promotes sessions whose timestamps fall inside that window while keeping BM25 order within each group.

## Results

Same cleaned LongMemEval-S evaluation as the baseline: 470 evidence-retrieval questions; the 30 abstention cases are excluded.

| Scope | Metric | BM25 | Updated retriever | Change |
|---|---|---:|---:|---:|
| Overall | Recall@1 | 86.38% | 87.23% | +0.85 pp |
| Overall | Recall@5 | 96.81% | 96.81% | unchanged |
| Overall | Recall@10 | 98.09% | 98.09% | unchanged |
| Overall | MRR | 0.9066 | 0.9123 | +0.0057 |
| Preference (n=30) | Recall@1 | 36.67% | 40.00% | +3.33 pp |
| Preference (n=30) | Recall@5 | 86.67% | 86.67% | unchanged |
| Temporal (n=127) | Recall@1 | 82.68% | 85.04% | +2.36 pp |
| Temporal (n=127) | Recall@5 | 95.28% | 95.28% | unchanged |

## Assessment

The reranker improves top-one ranking without losing top-five evidence coverage. The preference result is still weak: it finds the evidence first in only 12 of 30 cases. Because one case changes a 30-item category by 3.33 percentage points, treat that gain as exploratory. Preference questions often paraphrase interests, which lexical cues cannot reliably connect to the user's prior wording. A semantic retriever or an explicit, provenance-linked user-preference memory is the next step.

I also attempted a local dense-embedding comparison, but it did not finish reliably in this runtime, so it produced no score and is not included in these results.

This remains a retrieval-component experiment, not an end-to-end Horizon Agent evaluation. It does not test answer correctness, memory updates, tool actions, or reliability across real user histories. LongMemEval histories are simulated and human-edited rather than actual user interaction data.

## Reproduction

Run `run_improved_retrieval.py` with the official cleaned `longmemeval_s_cleaned.json` file as its argument. It uses Python's standard library and the accompanying `run_bm25_baseline.py`.

Sources: [LongMemEval repository](https://github.com/xiaowu0162/LongMemEval), [LongMemEval paper](https://arxiv.org/abs/2410.10813).
