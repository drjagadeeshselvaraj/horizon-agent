"""Per-query ranks, paired bootstrap intervals, and exact tests for the LongMemEval-S
retrieval comparison (standard library only).

Usage:  python paired_bootstrap.py longmemeval_s_cleaned.json

Writes per_query_ranks.json and paired_bootstrap_results.json beside this script.
Place this file in the same folder as run_bm25_baseline.py, run_improved_retrieval.py
and compare_retrievers.py. It reuses their retrieval functions and the same sampling
procedure, so the 86-case sample is the one reported in the manuscript.

Method notes
- Rank = position of the first labeled evidence session (any labeled session is a hit).
- Differences are paired by question; intervals are percentile bootstrap (B resamples,
  fixed seed) over questions. By-type intervals resample within type.
- Recall@1 gains and losses are also tested with an exact two-sided McNemar test.
- Single-system Recall intervals are Wilson; MRR intervals are bootstrap.
"""
from __future__ import annotations

import json
import math
import os
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_bm25_baseline import bm25_rank, read_items, session_text, tokenize  # noqa: E402
from run_improved_retrieval import user_text  # noqa: E402
from compare_retrievers import N_PER_TYPE, SEED, TYPES, horizon_rank, recency_rank  # noqa: E402

SYSTEMS = ["BM25 full-session", "BM25 user-turns", "Recency-only", "Horizon-inspired prototype"]
BASELINE = SYSTEMS[0]
BOOT_SEED = 20261120
B = int(os.environ.get("HORIZON_BOOT", 10000))


def first_rank(ranking, ids, answers):
    positions = [r + 1 for r, i in enumerate(ranking) if ids[i] in answers]
    return min(positions) if positions else None


def collect(path):
    """One pass: per-question ranks for evaluable items, plus the manuscript's sample ids."""
    rng = random.Random(SEED)
    reservoirs = {t: [] for t in TYPES}
    seen = Counter()
    rows = {}
    for item in read_items(path):
        qtype, qid = item["question_type"], item["question_id"]
        if qtype in reservoirs:  # identical RNG consumption to compare_retrievers.main
            seen[qtype] += 1
            if len(reservoirs[qtype]) < N_PER_TYPE:
                reservoirs[qtype].append(qid)
            else:
                j = rng.randrange(seen[qtype])
                if j < N_PER_TYPE:
                    reservoirs[qtype][j] = qid
        ids = item["haystack_session_ids"]
        answers = set(item.get("answer_session_ids") or [])
        if qid.endswith("_abs") or not answers:
            continue
        sessions = item["haystack_sessions"]
        q_tokens = tokenize(item["question"])
        lexical = bm25_rank(q_tokens, [tokenize(session_text(s)) for s in sessions])
        user_only = bm25_rank(q_tokens, [tokenize(user_text(s)) for s in sessions])
        rankings = (lexical, user_only, recency_rank(item), horizon_rank(item, lexical))
        rows[qid] = {"question_id": qid, "type": qtype,
                     "rank": {n: first_rank(r, ids, answers) for n, r in zip(SYSTEMS, rankings)}}
    sample_ids = {q for t in TYPES for q in reservoirs[t]}
    return rows, sample_ids


def vec(rows, name):
    r = [x["rank"][name] for x in rows]
    return ([int(v is not None and v <= 1) for v in r],
            [int(v is not None and v <= 5) for v in r],
            [1.0 / v if v else 0.0 for v in r])


def wilson(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(100 * (c - h), 1), round(100 * (c + h), 1)]


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def boot_ci(values, idx_lists):
    n = len(values)
    means = sorted(sum(values[i] for i in idx) / n for idx in idx_lists)
    return [round(means[int(0.025 * len(means))], 4), round(means[int(0.975 * len(means)) - 1], 4)]


def make_idx(n, rng):
    return [[rng.randrange(n) for _ in range(n)] for _ in range(B)]


def analyze(rows):
    n = len(rows)
    rng = random.Random(BOOT_SEED)
    idx_all = make_idx(n, rng)
    out = {"n": n, "systems": {}, "paired_vs_baseline": {}, "paired_by_type": {}}
    v = {s: vec(rows, s) for s in SYSTEMS}
    for s in SYSTEMS:
        r1, r5, rr = v[s]
        out["systems"][s] = {
            "recall_at_1": round(sum(r1) / n, 4), "recall_at_1_wilson95_pct": wilson(sum(r1), n),
            "recall_at_5": round(sum(r5) / n, 4), "recall_at_5_wilson95_pct": wilson(sum(r5), n),
            "mrr": round(sum(rr) / n, 4), "mrr_bootstrap95": boot_ci(rr, idx_all)}
    for s in SYSTEMS[1:]:
        out["paired_vs_baseline"][s] = paired(v[s], v[BASELINE], idx_all, n)
    types = sorted({x["type"] for x in rows})
    hz = SYSTEMS[-1]
    for t in types:
        sub = [x for x in rows if x["type"] == t]
        m = len(sub)
        sv = {s: vec(sub, s) for s in (BASELINE, hz)}
        out["paired_by_type"][t] = {"n": m, **paired(sv[hz], sv[BASELINE], make_idx(m, random.Random(BOOT_SEED)), m)}
    return out


def paired(a, base, idx_lists, n):
    res = {}
    for k, name in enumerate(("recall_at_1", "recall_at_5", "mrr")):
        d = [x - y for x, y in zip(a[k], base[k])]
        res[name] = {"difference": round(sum(d) / n, 4), "bootstrap95": boot_ci(d, idx_lists)}
    gains = sum(1 for x, y in zip(a[0], base[0]) if x and not y)
    losses = sum(1 for x, y in zip(a[0], base[0]) if y and not x)
    res["recall_at_1_gains_losses"] = {"gains": gains, "losses": losses,
                                       "mcnemar_exact_p": round(mcnemar_exact(gains, losses), 4)}
    return res


def main():
    data = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "longmemeval_s_cleaned.json"
    rows, sample_ids = collect(data)
    all_rows = list(rows.values())
    sample_rows = [r for q, r in rows.items() if q in sample_ids]
    (HERE / "per_query_ranks.json").write_text(json.dumps(all_rows, indent=1), encoding="utf-8")
    result = {"dataset": data.name, "bootstrap_resamples": B, "bootstrap_seed": BOOT_SEED,
              "full_evaluable": analyze(all_rows), "manuscript_sample": analyze(sample_rows)}
    (HERE / "paired_bootstrap_results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    for label in ("manuscript_sample", "full_evaluable"):
        r = result[label]
        print(f"\n== {label} (n={r['n']})")
        for s, m in r["systems"].items():
            print(f"{s:28s} R@1 {100*m['recall_at_1']:.2f} {m['recall_at_1_wilson95_pct']}  "
                  f"R@5 {100*m['recall_at_5']:.2f} {m['recall_at_5_wilson95_pct']}  MRR {m['mrr']:.4f} {m['mrr_bootstrap95']}")
        for s, p in r["paired_vs_baseline"].items():
            print(f"vs {BASELINE}: {s:28s} dR@1 {p['recall_at_1']['difference']:+.4f} {p['recall_at_1']['bootstrap95']} "
                  f"dMRR {p['mrr']['difference']:+.4f} {p['mrr']['bootstrap95']}  "
                  f"gains/losses {p['recall_at_1_gains_losses']}")
    print("\nSaved per_query_ranks.json and paired_bootstrap_results.json")


if __name__ == "__main__":
    main()
