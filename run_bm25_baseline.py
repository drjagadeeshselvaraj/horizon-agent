"""Small dependency-free retrieval baseline for LongMemEval-S.

This evaluates evidence-session retrieval only; it does not generate answers or
represent the Horizon Agent implementation.
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z0-9]+)?")
STOP = set("""a an and are as at be been but by for from had has have he her hers him his i if in into is it its me my of on or our ours she that the their them they this to was we were what when where which who will with you your""".split())


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOP and len(t) > 1]


def session_text(session: list[dict]) -> str:
    return " ".join(str(turn.get("content", "")) for turn in session if isinstance(turn, dict))


def read_items(path: Path):
    """Decode top-level JSON array one item at a time to limit peak memory."""
    decoder = json.JSONDecoder()
    with path.open("r", encoding="utf-8") as f:
        ch = f.read(1)
        while ch and ch.isspace():
            ch = f.read(1)
        if ch != "[":
            raise ValueError("Expected a top-level JSON array")
        buffer = ""
        eof = False
        while True:
            while not buffer.strip() and not eof:
                buffer = f.read(65536)
                eof = not buffer
            buffer = buffer.lstrip()
            if buffer.startswith("]"):
                return
            if buffer.startswith(","):
                buffer = buffer[1:].lstrip()
            while True:
                try:
                    item, end = decoder.raw_decode(buffer)
                    buffer = buffer[end:]
                    yield item
                    break
                except json.JSONDecodeError:
                    if eof:
                        raise
                    more = f.read(65536)
                    eof = not more
                    buffer += more


def bm25_rank(query_tokens: list[str], documents: list[list[str]]) -> list[int]:
    n = len(documents)
    if not n:
        return []
    avgdl = sum(map(len, documents)) / n or 1.0
    dfs: Counter[str] = Counter()
    tfs: list[Counter[str]] = []
    for doc in documents:
        tf = Counter(doc)
        tfs.append(tf)
        dfs.update(tf.keys())
    k1, b = 1.5, 0.75
    scores = [0.0] * n
    for term in set(query_tokens):
        df = dfs.get(term, 0)
        if not df:
            continue
        idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
        for i, tf in enumerate(tfs):
            f = tf.get(term, 0)
            if f:
                dl = len(documents[i])
                scores[i] += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * dl / avgdl))
    return sorted(range(n), key=lambda i: (-scores[i], i))


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("longmemeval_s_cleaned.json")
    per_type = defaultdict(lambda: {"n": 0, "r1": 0, "r5": 0, "r10": 0, "rr": 0.0})
    total = {"n": 0, "r1": 0, "r5": 0, "r10": 0, "rr": 0.0}
    types_all = Counter()
    for item in read_items(path):
        qtype = item["question_type"]
        types_all[qtype] += 1
        ids = item["haystack_session_ids"]
        answers = set(item.get("answer_session_ids") or [])
        if item["question_id"].endswith("_abs") or not answers:
            continue  # no gold evidence session for abstention items
        docs = [tokenize(session_text(s)) for s in item["haystack_sessions"]]
        ranked = bm25_rank(tokenize(item["question"]), docs)
        positions = [rank + 1 for rank, idx in enumerate(ranked) if ids[idx] in answers]
        first = min(positions) if positions else None
        stats = per_type[qtype]
        stats["n"] += 1
        total["n"] += 1
        for k, key in ((1, "r1"), (5, "r5"), (10, "r10")):
            hit = first is not None and first <= k
            stats[key] += int(hit)
            total[key] += int(hit)
        reciprocal = 1 / first if first else 0.0
        stats["rr"] += reciprocal
        total["rr"] += reciprocal
    def means(stats):
        n = stats["n"] or 1
        return {"n": stats["n"], "recall_at_1": round(stats["r1"] / n, 4), "recall_at_5": round(stats["r5"] / n, 4), "recall_at_10": round(stats["r10"] / n, 4), "mrr": round(stats["rr"] / n, 4)}
    report = {
        "dataset": path.name,
        "method": "BM25 lexical ranking over whole sessions; k1=1.5, b=0.75",
        "scope": "evidence-session retrieval only; no answer generation, memory updates, tool use, or LLM judging",
        "questions_total": sum(types_all.values()),
        "question_types_including_abstention": dict(types_all),
        "retrieval_evaluable": total["n"],
        "abstention_or_no_evidence_excluded": sum(types_all.values()) - total["n"],
        "overall": means(total),
        "by_question_type": {k: means(v) for k, v in sorted(per_type.items())},
    }
    print(json.dumps(report, indent=2))
    out = path.with_name("bm25_retrieval_results.json")
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
