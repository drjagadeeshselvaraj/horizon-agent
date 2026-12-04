"""Type-aware LongMemEval retrieval experiment (standard library only).

Adds user-turn-focused retrieval for preferences and a query-date prior when a
temporal question states a bounded time window. It does not generate answers.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from run_bm25_baseline import bm25_rank, read_items, session_text, tokenize

PREFERENCE_CUES = set("prefer prefers preferred like likes liked love loves loved enjoy enjoys enjoyed interested interest favorite favourite fascinated passionate hobby collect collects collecting into avoid avoids dislike dislikes hate hates rather".split())


def user_text(session: list[dict]) -> str:
    return " ".join(str(t.get("content", "")) for t in session if isinstance(t, dict) and t.get("role") == "user")


def ranks_from_docs(query: str, docs: list[str]) -> list[int]:
    return bm25_rank(tokenize(query), [tokenize(d) for d in docs])


def prev_weekday(d: datetime, weekday: int) -> datetime:
    days_back = (d.weekday() - weekday) % 7 or 7
    return d - timedelta(days=days_back)


def date_window(question: str, question_date: str) -> tuple[datetime, datetime] | None:
    """Return a conservative date window only when the question states one."""
    q = question.lower()
    qdate = datetime.strptime(question_date[:10], "%Y/%m/%d")
    m = re.search(r"\b(?:past|last)\s+(\d+)\s+(day|week|month|year)s?\b", q)
    if m:
        amount = int(m.group(1))
        unit = m.group(2)
        days = amount * {"day": 1, "week": 7, "month": 30, "year": 365}[unit]
        return qdate - timedelta(days=days + 3), qdate + timedelta(days=1)
    if re.search(r"\b(?:past|last)\s+(?:the\s+)?month\b", q):
        return qdate - timedelta(days=35), qdate + timedelta(days=1)
    if re.search(r"\b(?:past|last)\s+(?:the\s+)?week\b", q):
        return qdate - timedelta(days=10), qdate + timedelta(days=1)
    m = re.search(r"\b(\d+)\s+(day|week|month)s?\s+ago\b", q)
    if m:
        amount = int(m.group(1))
        expected = amount * {"day": 1, "week": 7, "month": 30}[m.group(2)]
        slack = max(3, round(expected * 0.2))
        center = qdate - timedelta(days=expected)
        return center - timedelta(days=slack), center + timedelta(days=slack + 1)
    m = re.search(r"\b(last|this)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", q)
    if m and m.group(1) == "last":
        weekday = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"].index(m.group(2))
        day = prev_weekday(qdate, weekday)
        return day - timedelta(days=1), day + timedelta(days=2)
    m = re.search(r"\b(?:past|last)\s+(?:the\s+)?(\d+)\s+months?\b", q)
    if m:
        return qdate - timedelta(days=int(m.group(1)) * 30 + 5), qdate + timedelta(days=1)
    return None


def evaluate(path: Path) -> dict:
    base = defaultdict(lambda: {"n": 0, "r1": 0, "r5": 0, "r10": 0, "rr": 0.0})
    improved = defaultdict(lambda: {"n": 0, "r1": 0, "r5": 0, "r10": 0, "rr": 0.0})
    base_total = {"n": 0, "r1": 0, "r5": 0, "r10": 0, "rr": 0.0}
    imp_total = {"n": 0, "r1": 0, "r5": 0, "r10": 0, "rr": 0.0}
    excluded = 0
    changed = Counter()
    for item in read_items(path):
        qtype = item["question_type"]
        q = item["question"]
        ids = item["haystack_session_ids"]
        answers = set(item.get("answer_session_ids") or [])
        if item["question_id"].endswith("_abs") or not answers:
            excluded += 1
            continue
        sessions = item["haystack_sessions"]
        all_docs = [session_text(s) for s in sessions]
        b_rank = bm25_rank(tokenize(q), [tokenize(d) for d in all_docs])
        i_rank = b_rank[:]
        if qtype == "single-session-preference":
            u_rank = ranks_from_docs(q, [user_text(s) for s in sessions])
            cue_counts = [sum(tok in PREFERENCE_CUES for tok in tokenize(user_text(s))) for s in sessions]
            # Reciprocal rank fusion emphasizes what the user said; preference
            # cues provide a small tie-break, not a stand-alone decision.
            # Reorder only the initial top five so the preference feature can
            # improve rank without sacrificing the baseline's top-five recall.
            candidate_ids = b_rank[:5]
            pref_scores = {i: 0.4 / (1 + b_rank.index(i)) + 0.6 / (1 + u_rank.index(i)) + 0.015 * min(cue_counts[i], 4) for i in candidate_ids}
            i_rank = sorted(candidate_ids, key=lambda i: (-pref_scores[i], i)) + b_rank[5:]
        elif qtype == "temporal-reasoning":
            window = date_window(q, item["question_date"])
            if window:
                parsed = []
                for dt in item["haystack_dates"]:
                    try:
                        parsed.append(datetime.strptime(dt[:10], "%Y/%m/%d"))
                    except ValueError:
                        parsed.append(None)
                eligible = {i for i, dt in enumerate(parsed) if dt is not None and window[0] <= dt <= window[1]}
                if eligible:
                    # Keep the lexical ordering inside the time window, then
                    # fall back to the remaining sessions in their old order.
                    i_rank = [i for i in b_rank if i in eligible] + [i for i in b_rank if i not in eligible]
        def update(stats, ranking):
            positions = [rank + 1 for rank, idx in enumerate(ranking) if ids[idx] in answers]
            first = min(positions) if positions else None
            stats["n"] += 1
            for k, key in ((1, "r1"), (5, "r5"), (10, "r10")):
                stats[key] += int(first is not None and first <= k)
            stats["rr"] += 1 / first if first else 0.0
            return first
        br = update(base[qtype], b_rank)
        ir = update(improved[qtype], i_rank)
        update(base_total, b_rank)
        update(imp_total, i_rank)
        if br != ir:
            changed[qtype] += 1
    def means(stats):
        n = stats["n"] or 1
        return {"n": stats["n"], "recall_at_1": round(stats["r1"] / n, 4), "recall_at_5": round(stats["r5"] / n, 4), "recall_at_10": round(stats["r10"] / n, 4), "mrr": round(stats["rr"] / n, 4)}
    return {
        "dataset": path.name,
        "method": "BM25 baseline; preference questions use user-turn retrieval RRF + preference-cue tie-break; temporal questions with an explicit bounded window rank in-window sessions first",
        "scope": "evidence-session retrieval only; no answer generation or LLM judge",
        "questions_total": sum(s["n"] for s in base.values()) + excluded,
        "retrieval_evaluable": base_total["n"],
        "abstention_or_no_evidence_excluded": excluded,
        "baseline": {"overall": means(base_total), "by_question_type": {k: means(v) for k, v in sorted(base.items())}},
        "improved": {"overall": means(imp_total), "by_question_type": {k: means(v) for k, v in sorted(improved.items())}},
        "queries_with_changed_gold_rank_by_type": dict(changed),
    }


if __name__ == "__main__":
    data = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("longmemeval_s_cleaned.json")
    result = evaluate(data)
    print(json.dumps(result, indent=2))
    dest = data.with_name("improved_retrieval_comparison.json")
    dest.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Saved {dest}")
