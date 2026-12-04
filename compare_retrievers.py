"""Stratified small-scale memory-retrieval comparison on LongMemEval-S."""
from __future__ import annotations

import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = SCRIPT_DIR if (SCRIPT_DIR / "run_bm25_baseline.py").exists() else Path(__file__).resolve().parents[2] / "outputs"
sys.path.insert(0, str(OUTPUT_DIR))
from run_bm25_baseline import bm25_rank, read_items, session_text, tokenize
from run_improved_retrieval import date_window, user_text

N_PER_TYPE = 15
SEED = 20261119
TYPES = ["single-session-assistant", "single-session-preference", "single-session-user", "temporal-reasoning", "knowledge-update", "multi-session"]


def recency_rank(item):
    dates = item["haystack_dates"]
    parsed = []
    for i, value in enumerate(dates):
        try:
            parsed.append((datetime.strptime(value[:10], "%Y/%m/%d"), i))
        except ValueError:
            parsed.append((datetime.min, i))
    return [i for _, i in sorted(parsed, key=lambda pair: (pair[0], pair[1]), reverse=True)]


def horizon_rank(item, lexical_rank):
    qtype = item["question_type"]
    sessions = item["haystack_sessions"]
    if qtype == "single-session-preference":
        user_docs = [user_text(s) for s in sessions]
        user_rank = bm25_rank(tokenize(item["question"]), [tokenize(d) for d in user_docs])
        cue_words = set("prefer prefers preferred like likes liked love loves loved enjoy enjoys enjoyed interested interest favorite favourite fascinated passionate hobby collect collects collecting into avoid avoids dislike dislikes hate hates rather".split())
        cue_counts = [sum(t in cue_words for t in tokenize(d)) for d in user_docs]
        candidates = lexical_rank[:5]
        scores = {i: 0.4 / (1 + lexical_rank.index(i)) + 0.6 / (1 + user_rank.index(i)) + 0.015 * min(cue_counts[i], 4) for i in candidates}
        return sorted(candidates, key=lambda i: (-scores[i], i)) + lexical_rank[5:]
    if qtype == "temporal-reasoning":
        window = date_window(item["question"], item["question_date"])
        if window:
            eligible = set()
            for i, value in enumerate(item["haystack_dates"]):
                try:
                    dt = datetime.strptime(value[:10], "%Y/%m/%d")
                    if window[0] <= dt <= window[1]:
                        eligible.add(i)
                except ValueError:
                    pass
            if eligible:
                return [i for i in lexical_rank if i in eligible] + [i for i in lexical_rank if i not in eligible]
    return lexical_rank


def metrics(items):
    names = ["BM25 full-session", "BM25 user-turns", "Recency-only", "Horizon-inspired prototype"]
    all_stats = {name: {"n": 0, "r1": 0, "r5": 0, "rr": 0.0} for name in names}
    type_stats = {name: defaultdict(lambda: {"n": 0, "r1": 0, "r5": 0, "rr": 0.0}) for name in names}
    excluded_by_type = Counter()
    for item in items:
        ids = item["haystack_session_ids"]
        answers = set(item.get("answer_session_ids") or [])
        if item["question_id"].endswith("_abs") or not answers:
            excluded_by_type[item["question_type"]] += 1
            continue
        all_docs = [session_text(s) for s in item["haystack_sessions"]]
        user_docs = [user_text(s) for s in item["haystack_sessions"]]
        q_tokens = tokenize(item["question"])
        lexical = bm25_rank(q_tokens, [tokenize(d) for d in all_docs])
        user_only = bm25_rank(q_tokens, [tokenize(d) for d in user_docs])
        recency = recency_rank(item)
        horizon = horizon_rank(item, lexical)
        for name, ranking in zip(names, (lexical, user_only, recency, horizon)):
            positions = [r + 1 for r, i in enumerate(ranking) if ids[i] in answers]
            first = min(positions) if positions else None
            for stats in (all_stats[name], type_stats[name][item["question_type"]]):
                stats["n"] += 1
                stats["r1"] += int(first is not None and first <= 1)
                stats["r5"] += int(first is not None and first <= 5)
                stats["rr"] += 1 / first if first else 0.0
    def finalize(s):
        n = s["n"] or 1
        return {"n": s["n"], "recall_at_1": round(s["r1"] / n, 4), "recall_at_5": round(s["r5"] / n, 4), "mrr": round(s["rr"] / n, 4)}
    return {
        "sample_size": len(items),
        "retrieval_evaluable": all_stats[names[0]]["n"],
        "abstentions_excluded": sum(excluded_by_type.values()),
        "excluded_by_type": dict(excluded_by_type),
        "overall": {name: finalize(s) for name, s in all_stats.items()},
        "by_type": {name: {q: finalize(s) for q, s in sorted(type_stats[name].items())} for name in names},
    }


def main():
    data = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("longmemeval_s_cleaned.json")
    rng = random.Random(SEED)
    reservoirs = {t: [] for t in TYPES}
    seen = Counter()
    for item in read_items(data):
        t = item["question_type"]
        if t not in reservoirs:
            continue
        seen[t] += 1
        if len(reservoirs[t]) < N_PER_TYPE:
            reservoirs[t].append(item)
        else:
            j = rng.randrange(seen[t])
            if j < N_PER_TYPE:
                reservoirs[t][j] = item
    sample = [item for t in TYPES for item in reservoirs[t]]
    result = {
        "dataset": data.name,
        "design": f"Stratified random sample, {N_PER_TYPE} cases per question type, seed={SEED}",
        "systems": "Retrieval policies only; BM25 full transcript; BM25 user turns; recency-only; Horizon-inspired user-preference/time-aware reranker",
        "metric_definition": "Evidence-session Recall@1, Recall@5, and MRR; any labeled evidence session counts as a hit; abstention questions excluded",
        "limitations": "This is not a full agent/action or answer-accuracy test; LongMemEval histories are simulated and human-edited; small sample is exploratory.",
        **metrics(sample),
        "sample_question_ids": [item["question_id"] for item in sample],
    }
    out = Path(__file__).with_name("small_scale_comparison.json")
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
