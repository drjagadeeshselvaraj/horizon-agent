"""Provenance-aware, time-scoped persistent memory with lexical retrieval."""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from .store import Store

TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z0-9]+)?", re.I)
STOP = set("a an and are as at be been but by for from had has have he her hers him his i if in into is it its me my of on or our ours she that the their them they this to was we were what when where which who will with you your".split())


def tokens(text: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(text) if t.lower() not in STOP and len(t) > 1]


class MemoryService:
    def __init__(self, store: Store):
        self.store = store

    def remember(self, content: str, *, source: str = "user-provided",
                 scope: str = "global", confidence: float = 0.95,
                 valid_until: str | None = None, tags: list[str] | None = None,
                 source_event_id: str | None = None,
                 supersedes_id: str | None = None) -> dict[str, Any]:
        if source_event_id is None:
            source_event_id = self.store.log_event("memory.source", "user", content,
                                                   {"source": source, "scope": scope})
        return self.store.add_memory(
            content, scope, source, confidence, source_event_id,
            valid_until, tags, supersedes_id,
        )

    def search(self, query: str, limit: int = 6, scope: str | None = None) -> list[dict[str, Any]]:
        now_items = self.store.memories()
        if scope:
            now_items = [m for m in now_items if m["scope"] in {scope, "global"}]
        if not now_items:
            return []
        q = tokens(query)
        if not q:
            return now_items[:limit]
        docs = [tokens(m["content"] + " " + " ".join(m["tags"])) for m in now_items]
        n = len(docs)
        df = Counter(term for doc in docs for term in set(doc))
        lengths = [len(d) for d in docs]
        avgdl = (sum(lengths) / n) if n else 1
        scores: list[tuple[float, dict[str, Any]]] = []
        for item, doc, length in zip(now_items, docs, lengths):
            tf = Counter(doc)
            score = 0.0
            for term in set(q):
                f = tf.get(term, 0)
                if not f:
                    continue
                d = df[term]
                idf = math.log(1 + (n - d + 0.5) / (d + 0.5))
                score += idf * (f * 2.5) / (f + 1.5 * (1 - 0.75 + 0.75 * length / (avgdl or 1)))
            if score > 0:
                score *= max(0.25, float(item["confidence"]))
                scores.append((score, item))
        scores.sort(key=lambda pair: (pair[0], pair[1]["created_at"]), reverse=True)
        return [{**item, "score": round(score, 4)} for score, item in scores[:limit]]

    def invalidate(self, memory_id: str, reason: str, disputed: bool = False) -> None:
        self.store.set_memory_status(memory_id, "disputed" if disputed else "expired", reason)

