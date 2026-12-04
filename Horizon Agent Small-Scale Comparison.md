# Horizon-Inspired Agent: Small-Scale Comparison

## Test setup

Because there is no complete Horizon Agent implementation in the workspace, I built a small **Horizon-inspired memory/retrieval prototype** from the design developed here. I compared its evidence retrieval with three baselines on a stratified sample of LongMemEval-S.

- 90 sampled cases: 15 from each of six question types, fixed random seed `20261119`.
- 86 answerable cases scored; 4 abstention cases excluded.
- Metrics: evidence-session Recall@1, Recall@5, and mean reciprocal rank (MRR).
- The prototype uses BM25 over full sessions, preference-specific user-turn reranking, and timestamp filtering when the question states a time window.

## Overall results

| System | Recall@1 | Recall@5 | MRR |
|---|---:|---:|---:|
| BM25 over full sessions | 86.05% | **98.84%** | 0.9048 |
| BM25 over user turns | **87.21%** | 95.35% | 0.9060 |
| Recency-only retrieval | 4.65% | 16.28% | 0.1411 |
| **Horizon-inspired prototype** | **87.21%** | **98.84%** | **0.9190** |

## Results on the weaker categories

| Category | System | Recall@1 | Recall@5 | MRR |
|---|---|---:|---:|---:|
| Preference (n=15) | BM25 over full sessions | 46.67% | 93.33% | 0.6300 |
|  | BM25 over user turns | **53.33%** | 86.67% | 0.6481 |
|  | Recency-only | 20.00% | 20.00% | 0.2556 |
|  | Horizon-inspired prototype | 46.67% | **93.33%** | **0.6667** |
| Temporal reasoning (n=15) | BM25 over full sessions | 86.67% | 100.00% | 0.9111 |
|  | BM25 over user turns | 86.67% | 93.33% | 0.9111 |
|  | Recency-only | 6.67% | 13.33% | 0.1418 |
|  | Horizon-inspired prototype | **93.33%** | **100.00%** | **0.9556** |

## Interpretation

On this small sample, the Horizon-inspired prototype ties full-session BM25 at Recall@5, ties user-turn BM25 at Recall@1, and has the highest overall MRR. The temporal filter improves temporal Recall@1 by one case (from 13/15 to 14/15). Preference retrieval remains unresolved: user-turn BM25 has the highest preference Recall@1 (8/15), while the prototype has the best MRR and preserves the full-session baseline's Recall@5.

Recency-only retrieval performs poorly, showing that timestamp order by itself does not locate the right evidence. The sample is small, so one case moves a category score by 6.67 percentage points. Treat these as exploratory results, not statistical evidence of superiority.

## Limits

This is a retrieval comparison, not an end-to-end agent benchmark. It does not compare answer quality, tool use, task completion, safety, or learned behavior across repeated real interactions. LongMemEval histories are LLM-simulated and human-edited, not real user logs. The current result therefore tests a prototype on a reproducible public proxy; it does not establish that a deployed Horizon Agent outperforms other agents on real data.

## Reproduction

Use `compare_retrievers.py` with the official `longmemeval_s_cleaned.json` file. It samples 15 questions per category with the recorded seed and writes a JSON result. The implementation imports the accompanying `run_bm25_baseline.py` and `run_improved_retrieval.py` scripts.

Sources: [LongMemEval repository and evaluation setup](https://github.com/xiaowu0162/LongMemEval), [LongMemEval paper and dataset construction](https://arxiv.org/abs/2410.10813).
