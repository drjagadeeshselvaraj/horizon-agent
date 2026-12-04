# Changelog

## 0.2.0

- Permission `--context` conditions are now enforced. The gate checks them against the action's own arguments (`=`, `!=`, `^=`, `in`; all clauses must hold) and fails closed. Malformed conditions are rejected when granted. An unparseable stored condition stops `allow` rules from applying and leaves `deny` and `approval` rules in force.
- Tools can declare `derive_facts` so permission conditions are checked against facts the tool derives itself. Derived values override the model's claims, disagreements are logged (`authorization.fact_mismatch`), and a failed derivation fails closed (`authorization.fact_error`).
- A tool-derived `scope` now replaces the model-proposed scope when the gate decides. Before this, naming a different scope let a read-only action run past a scoped deny rule. A tool that does not derive its scope still relies on the model's.
- Rule precedence is now deterministic: narrower scope, then a more specific pattern (an exact tool name now outranks a longer wildcard), then the newer rule, then the most restrictive mode. Before this, exact ties resolved by row order and a longer wildcard could outrank an exact name.
- A tool-derived value of `None` marks a fact as unknown and discards the model's claim for it. Before this, the claim filled the gap.
- Added `agent/check_gate_properties.py` (20,000 random policies, an independent oracle, ten invariants) and `test_gate_properties.py`; recorded results are in `replication/results/gate_property_results.json`. `evaluate_endtoend.py` gained `--repeats`.
- Added `agent/check_gate_exhaustive.py` (all ordered rule pairs from a 648-rule alphabet, including malformed expiries) with a regression test, and `replication/mcnemar_bounds.py` (paired-test bounds from the recorded aggregates).
- The pending-approval hint now names the correct commands (`approvals approve` and `approvals deny`).
- Added `agent/test_delegation_example.py`, a replay of the manuscript's worked example plus unit tests for context conditions.
- Added `replication/paired_bootstrap.py` (per-question ranks, bootstrap intervals, exact McNemar tests).
- Added `agent/evaluate_delegation_scenarios.py` (33 labeled scenarios, two baselines) and its recorded results, and `replication/preference_heldout_protocol.md`.
- Added `agent/evaluate_endtoend.py` (planner-in-the-loop harness), `agent/make_annotation_packet.py` and `agent/score_annotations.py` with `replication/annotation/` (guide, protocol, blinded packet), and `replication/run_all.sh` / `run_all.ps1`.
- Figures: removed the earlier generated figure set (figure-1 to figure-4 and `generate_horizon_figures.py`), which did not match the manuscript. Added `figures/make_figures.py`, which regenerates Figures 5, S1 and S2 from the recorded results. Figures 1 to 4 are unchanged.
- Malformed expiries are rejected when a permission is granted. A stored malformed expiry is now treated as applicable for `deny` and `approval` rules (so a typo cannot switch off a prohibition) and as inert for `allow` rules. Before this, a deny with a malformed expiry was silently ignored.
- Conditions are three-valued: true, false, or unknown. A missing or empty fact is unknown, not false. Allow rules apply only when a condition is true; deny and approval rules apply when it is true or unknown. Before this, a deny conditioned on a fact the tool did not supply was silently ignored.
- Added Section 6.7 of the manuscript, which states eight properties of the authorization rule and proves them from the rule definitions. The exhaustive check now includes malformed expiries (648-rule alphabet, 420,553 policies).
- Added regression tests for both fixes (`test_delegation_example.py`, class `MalformedExpiry` and the unknown-fact tests).
- Section 6.7 (properties of the authorization rule) added. Figure S1 and the exhaustive-check figures now use the 648-rule alphabet.
- Added `agent/tools_mock_openai_server.py`, a local fixed-rule stand-in for the model endpoint, and its recorded run (`replication/results/harness_plumbing_fixed_rule_server_NOT_A_MODEL.json`). It shows the model path works over HTTP; it is not a model result.
- Ran the paired analysis on the official cleaned LongMemEval-S file (SHA-256 `d6f21ea9...a442`). Its aggregates reproduce the archived results exactly. Results are in `replication/results/rerun/`.
- Added a held-out test of BM25 tuning (`replication/heldout_experiment.py`, protocol in `replication/heldout_protocol.md`). The split was written before any score was computed. The setting chosen on the development half (k1 = 2.5, b = 0.6) gave no gain on the test half (p = 1.00).
- Held-out test of a preference method (`replication/heldout_preference.py`, protocol in `replication/heldout_preference_protocol.md`). The fusion weight was chosen on the 15 development preference questions (w = 0.4) and tested once on the 15 test questions: no change in Recall@1, no discordant questions. The test has too little power to detect a gain.
- Added `replication/task_level_longmemeval.py`, a task-level test: answer accuracy with a language model under two retrieval policies, paired by question, judged against gold answers. Checked against a local stand-in (`tools_mock_task_server.py`) only; no model results yet.
- `task_level_longmemeval.py`: HTTP errors now show the server's message (key redacted), 4xx errors are not retried, and requests include `max_tokens`.
- Manuscript conformed to Springer Nature conventions: the declarations follow the references under "Statements and Declarations", data and code availability are separate statements, and keywords are reduced to six.
- Manuscript shortened: the property-check details and the further application domains moved to `manuscript/Supplementary Material - Horizon Agents.docx` (Supplements S1 to S3).
- Manuscript and figures updated; `figures/manuscript/` holds the figures it uses.

## 0.1.0

Initial reference implementation, retrieval replication scripts, manuscript, and figures.
