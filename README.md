# Horizon Agent Retrieval Experiments

This bundle contains the code and recorded artifacts for the small-scale comparison of a Horizon-inspired retrieval prototype with BM25 and recency-only baselines.

## Scope

These scripts evaluate **evidence-session retrieval**, not a complete agent. They do not generate answers or test tool use, task completion, safety, or learning from real interactions. The public LongMemEval histories are LLM-simulated and human-edited, so the benchmark is a reproducible proxy rather than real-user data.

## Requirements

- Python 3.10 or newer
- No third-party Python packages
- Internet access to download the public dataset

## Reproduce the 90-case comparison

From this folder, run:

```powershell
python download_dataset.py
python compare_retrievers.py
```

The downloader retrieves the official cleaned LongMemEval-S file as `longmemeval_s_cleaned.json` (about 277 MB). The comparison samples 15 cases from each of six task types with fixed seed `20261119`; abstention cases are excluded from evidence retrieval metrics. The script writes `small_scale_comparison.json` in this folder.

## Reproduce the larger retrieval runs

```powershell
python run_bm25_baseline.py longmemeval_s_cleaned.json
python run_improved_retrieval.py longmemeval_s_cleaned.json
```

Each run writes its JSON metrics beside the dataset file. The BM25 script uses full-session lexical retrieval. The improved script adds user-turn/preference reranking for preference queries and a timestamp-window prior for temporal queries.

## Paired tests and intervals

`paired_bootstrap.py` reuses the retrieval functions above and writes per-question ranks (`per_query_ranks.json`) and `paired_bootstrap_results.json`. It reports Wilson intervals for Recall, bootstrap intervals for MRR, paired bootstrap differences against full-session BM25 (overall and by question type), and exact McNemar tests on Recall@1 gains and losses, for both the 86-case manuscript sample and all 470 answerable questions.

```powershell
python paired_bootstrap.py longmemeval_s_cleaned.json
```

Set `HORIZON_BOOT` to change the number of bootstrap resamples (default 10000). The script has been checked against the other scripts' metrics on synthetic data only; the recorded `results/` files do not yet include its output.

## Bundle contents

- `compare_retrievers.py`: stratified comparison of full-session BM25, user-turn BM25, recency-only retrieval, and the Horizon-inspired prototype.
- `run_bm25_baseline.py`: full-session BM25 retrieval baseline.
- `run_improved_retrieval.py`: type-aware preference and time-window reranker.
- `preference_heldout_protocol.md`: fixed design and detectable-effect table for any future preference-retrieval method (not yet run).
- `mcnemar_bounds.py`, `results/mcnemar_bounds_results.json`: exact paired-test bounds for the reranker computed from the recorded aggregate counts (per-question ranks were not saved).
- `results/harness_plumbing_fixed_rule_server_NOT_A_MODEL.json`: the harness's model path run over HTTP against `agent/tools_mock_openai_server.py`, a local server that follows a fixed rule. It checks the adapter and the harness plumbing only. It is not a language-model result.
- `heldout_protocol.md`, `heldout_experiment.py`, `results/heldout/`: a held-out test of BM25 tuning. The stratified 50/50 split and its hash are written before any score is computed. The setting selected on the development half gives no gain on the test half.
- `heldout_preference_protocol.md`, `heldout_preference.py`, `results/heldout/heldout_preference_results.json`: held-out test of a preference fusion weight. The 15 test questions give no discordant pairs, so the test cannot detect an effect of this size.
- `task_level_longmemeval.py`: task-level check. For each question it retrieves with two policies (full-session BM25 and the type-aware reranker), gives the top-k sessions to a language model, and judges the answer against the gold answer. Results are paired by question. Needs `HORIZON_API_BASE`, `HORIZON_API_KEY`, `HORIZON_MODEL`, and optionally `HORIZON_JUDGE_MODEL`. The judge is a prompt written for this study, not the official LongMemEval judge. `tools_mock_task_server.py` is a stand-in for setup checks only.
- `results/rerun/`: the paired analysis on the official cleaned LongMemEval-S file (SHA-256 in `dataset_sha256.txt`): `paired_bootstrap_results.json`, `per_query_ranks.json`, and the run log. Its aggregates reproduce the archived results in `results/` exactly. Manuscript Section 9.1 and Table 5 report these values.
- `results/gate_exhaustive_results.json`: output of `agent/check_gate_exhaustive.py` (every ordered pair of rules from a 648-rule alphabet; manuscript Section 9.3).
- `results/gate_property_results.json`: output of `agent/check_gate_properties.py` (20,000 random policies; manuscript Section 9.3).
- `results/delegation_scenarios_results.json`: output of `agent/evaluate_delegation_scenarios.py` (33 labeled scenarios; manuscript Section 9.2).
- `run_all.sh`, `run_all.ps1`: re-run every script above and the paired tests in one command; they also record the dataset's SHA-256. Outputs go to `results/rerun/`.
- `annotation/`: blinded scenarios, annotator guide, and protocol for independent labels (not yet used). `annotation/PROTOCOL.md` also fixes the rules for model runs.
- `paired_bootstrap.py`: per-question ranks, paired bootstrap intervals, and exact tests.
- `download_dataset.py`: downloads the public benchmark data.
- `results/`: saved JSON metrics from the baseline, reranker, and small-scale comparison.
- `reports/`: human-readable methods and results reports.

## Data and paper citation

Dataset: [LongMemEval cleaned release](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned). Benchmark code and setup: [official LongMemEval repository](https://github.com/xiaowu0162/LongMemEval).

Wu, D., Wang, H., Yu, W., Zhang, Y., Chang, K.-W., and Yu, D. (2025). “LongMemEval: Benchmarking Chat Assistants on Long-Term Interactive Memory.” ICLR 2025. https://arxiv.org/abs/2410.10813.


## Complete local reference agent

The reference implementation is in the repository's `agent/` directory (the `horizon_agent/` directory in the standalone replication bundle). It includes SQLite state, provenance-aware memory, goals, checkpoints, a deterministic policy gate with permission context conditions, an approval queue, built-in local tools, and an optional OpenAI-compatible model backend. See its `README.md` for setup and scope. The retrieval experiments above are a separate evaluation of retrieval behavior; they do not validate the complete agent. The agent's own test, `test_delegation_example.py`, replays the manuscript's delegation-frontier example.
