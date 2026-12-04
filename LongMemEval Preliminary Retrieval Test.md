# LongMemEval: Preliminary Retrieval Test

**Run date:** 19 November 2026  
**Purpose:** Try a reproducible long-term-memory evaluation path for the proposed Horizon Agent.

## Result

I ran a dependency-free BM25 lexical retriever over the official cleaned LongMemEval-S set: 500 questions with long, timestamped conversation histories. The benchmark's 30 abstention questions have no retrievable evidence location and are excluded from retrieval scoring, leaving 470 questions.

| Metric | Result |
|---|---:|
| Evidence-session Recall@1 | 86.38% |
| Evidence-session Recall@5 | 96.81% |
| Evidence-session Recall@10 | 98.09% |
| Mean reciprocal rank | 0.9066 |

Recall@k means at least one labeled evidence session appeared among the top k retrieved sessions. The retriever ranks entire sessions using BM25 (`k1=1.5`, `b=0.75`) and simple lowercase tokenization.

### Recall@1 by question type

| Question type | n | Recall@1 |
|---|---:|---:|
| Knowledge update | 72 | 94.44% |
| Multi-session | 121 | 87.60% |
| Single-session assistant | 56 | 100.00% |
| Single-session preference | 30 | 36.67% |
| Single-session user | 64 | 93.75% |
| Temporal reasoning | 127 | 82.68% |

## Interpretation and limits

This is a **retrieval-component baseline**, not an end-to-end Horizon Agent evaluation. It measures whether a lexical retriever surfaces labeled evidence sessions. It does not generate answers, check whether facts are correctly updated in memory, execute tools, or assess safety and long-horizon task completion. The weaker preference and temporal Recall@1 suggest useful targets for the next iteration: semantic retrieval and explicit time-aware ranking.

LongMemEval histories are LLM-simulated and human-edited, rather than actual user interaction logs. This run therefore provides a reproducible benchmark result, but it does **not** satisfy a strict real-user-data evaluation. The benchmark authors describe 500 questions across information extraction, multi-session reasoning, knowledge updates, temporal reasoning, and abstention; the official repository specifies excluding the 30 abstention questions from retrieval recall.

No agent implementation or model endpoint was available in the workspace, so answer accuracy and the official model-judged score were not run. These retrieval numbers should not be compared directly with published end-to-end QA scores.

## Reproduction

Run the included `run_bm25_baseline.py` with the official `longmemeval_s_cleaned.json` file as its argument. The script uses only Python's standard library and writes `bm25_retrieval_results.json` beside the dataset.

Sources: [LongMemEval repository and evaluation instructions](https://github.com/xiaowu0162/LongMemEval), [LongMemEval paper and dataset construction](https://arxiv.org/abs/2410.10813).
