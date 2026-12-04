# Horizon Agent Research Repository

This archive brings together the local Horizon Agent reference implementation, retrieval replication materials, manuscript, and figures.

## Contents

- `agent/`: Python 3.10+ local agent using SQLite, evidence-linked memory, goals, checkpoints, a policy gate with permission context conditions, an approval queue, and an optional OpenAI-compatible model backend. Includes `test_delegation_example.py`, which replays the manuscript's worked example. Start with `agent/README.md`.
- `replication/`: scripts, `run_all` runners, an annotation packet, and saved results for the LongMemEval-S retrieval comparison, plus `paired_bootstrap.py` for per-question ranks, intervals, and paired tests. These evaluate retrieval policies only; they do not establish end-to-end agent performance.
- `figures/`: the generated figures, notes, source data, and generator script, plus `figures/manuscript/` with the exact figures used in the manuscript.
- `manuscript/`: the updated Elsevier-style manuscript. Its title is “Horizon Agents: A Research Framework for Persistent AI Agents with Bounded Autonomy.”

## Reproduce retrieval comparison

From `replication/`, follow `README.md`; the public dataset is downloaded separately. The archived result files are included for reference.

## Run the agent tests

From `agent/`, run `python -m unittest test_delegation_example -v`.

## Regenerate figures

From `figures/`, install matplotlib and run `python make_figures.py`. This writes Figures 5, S1 and S2 from the recorded result files in `replication/results/`. Figures 1 to 4 are the supplied images in `figures/manuscript/`, which the script does not change. `FIGURE_NOTES.md` gives the caption and source of each figure.

## Scope

The manuscript states that a preprint version will be made available on SSRN and that the code and replication materials are available at <https://github.com/drjagadeeshselvaraj/horizon-agent>. The retrieval sample is exploratory and uses LongMemEval histories; it is not a full-agent benchmark.
