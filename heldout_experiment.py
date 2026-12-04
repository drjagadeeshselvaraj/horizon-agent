"""Held-out test of retrieval tuning on LongMemEval-S (protocol: heldout_protocol.md).

Step 1 writes a stratified 50/50 development/test split (seed 20261201) and its SHA-256
BEFORE any retrieval score is computed. Step 2 computes ranks. Development data select a
BM25 setting from a small grid by development MRR (ties go to the default k1=1.5, b=0.75).
The selected setting is then evaluated once on the test half against the default.

The type-aware reranker is also reported on the test half for reference, but it was
designed on the full set, so its test-half result is NOT a held-out result.

Usage:  python heldout_experiment.py /path/to/longmemeval_s_cleaned.json
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_bm25_baseline import read_items, session_text, tokenize  # noqa: E402
from run_improved_retrieval import user_text  # noqa: E402
from compare_retrievers import horizon_rank  # noqa: E402
from paired_bootstrap import first_rank, mcnemar_exact  # noqa: E402

OUT = HERE / "results" / "heldout"
SPLIT_SEED = 20261201
GRID_K1 = [0.9, 1.2, 1.5, 2.0, 2.5]
GRID_B = [0.4, 0.6, 0.75, 0.9, 1.0]
DEFAULT = (1.5, 0.75)
BOOT_SEED, B = 20261202, 10000


def bm25_order(query_tokens, tfs, dls, avgdl, df, n, k1, b):
    scores = [0.0] * n
    for term in set(query_tokens):
        d = df.get(term, 0)
        if not d:
            continue
        idf = math.log(1 + (n - d + 0.5) / (d + 0.5))
        for i, tf in enumerate(tfs):
            f = tf.get(term, 0)
            if f:
                scores[i] += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * dls[i] / avgdl))
    return sorted(range(n), key=lambda i: (-scores[i], i))


def make_split(qtypes):
    rng = random.Random(SPLIT_SEED)
    dev, test = [], []
    for t in sorted(set(qtypes.values())):
        ids = sorted(q for q, qt in qtypes.items() if qt == t)
        rng.shuffle(ids)
        half = len(ids) // 2
        dev += ids[:half]
        test += ids[half:]
    return sorted(dev), sorted(test)


def metrics(ranks):
    n = len(ranks)
    r1 = [int(r is not None and r <= 1) for r in ranks]
    r5 = [int(r is not None and r <= 5) for r in ranks]
    rr = [1 / r if r else 0.0 for r in ranks]
    return {"n": n, "recall_at_1": round(sum(r1) / n, 4), "recall_at_5": round(sum(r5) / n, 4), "mrr": round(sum(rr) / n, 4)}


def paired(a, b_ranks):
    """a, b_ranks: aligned lists of first-evidence ranks. Returns differences and tests."""
    n = len(a)
    a1 = [int(r is not None and r <= 1) for r in a]
    b1 = [int(r is not None and r <= 1) for r in b_ranks]
    rr = lambda rs: [1 / r if r else 0.0 for r in rs]  # noqa: E731
    da1 = [x - y for x, y in zip(a1, b1)]
    dmrr = [x - y for x, y in zip(rr(a), rr(b_ranks))]
    rng = random.Random(BOOT_SEED)
    boots1, bootsm = [], []
    for _ in range(B):
        idx = [rng.randrange(n) for _ in range(n)]
        boots1.append(sum(da1[i] for i in idx) / n)
        bootsm.append(sum(dmrr[i] for i in idx) / n)
    boots1.sort(); bootsm.sort()
    gains = sum(1 for x, y in zip(a1, b1) if x and not y)
    losses = sum(1 for x, y in zip(a1, b1) if y and not x)
    return {"recall_at_1_difference": round(sum(da1) / n, 4),
            "recall_at_1_bootstrap95": [round(boots1[int(0.025 * B)], 4), round(boots1[int(0.975 * B) - 1], 4)],
            "mrr_difference": round(sum(dmrr) / n, 5),
            "mrr_bootstrap95": [round(bootsm[int(0.025 * B)], 5), round(bootsm[int(0.975 * B) - 1], 5)],
            "gains": gains, "losses": losses, "mcnemar_exact_p": round(mcnemar_exact(gains, losses), 4)}


def main(path: Path):
    qtypes, ids_of = {}, {}
    for item in read_items(path):
        if item["question_id"].endswith("_abs") or not item.get("answer_session_ids"):
            continue
        qtypes[item["question_id"]] = item["question_type"]
    dev, test = make_split(qtypes)
    split_doc = {"seed": SPLIT_SEED, "method": "stratified 50/50 split by question type", "dev": dev, "test": test,
                 "n_dev": len(dev), "n_test": len(test)}
    OUT.mkdir(parents=True, exist_ok=True)
    split_text = json.dumps(split_doc, indent=1, sort_keys=True)
    split_hash = hashlib.sha256(split_text.encode()).hexdigest()
    (OUT / "split.json").write_text(split_text, encoding="utf-8")
    (OUT / "split.sha256").write_text(split_hash + "  split.json\n", encoding="utf-8")
    print(f"split written before scoring: dev {len(dev)}, test {len(test)}, sha256 {split_hash}", flush=True)

    grid = [(k1, b) for k1 in GRID_K1 for b in GRID_B]
    ranks = {cfg: {} for cfg in grid}
    rerank = {}
    for item in read_items(path):
        qid = item["question_id"]
        if qid not in qtypes:
            continue
        sessions = item["haystack_sessions"]
        ids = item["haystack_session_ids"]
        answers = set(item["answer_session_ids"])
        q = tokenize(item["question"])
        docs = [tokenize(session_text(s)) for s in sessions]
        tfs = [Counter(d) for d in docs]
        dls = [len(d) for d in docs]
        avgdl = sum(dls) / len(dls) or 1.0
        df = Counter()
        for tf in tfs:
            df.update(tf.keys())
        n = len(docs)
        for cfg in grid:
            order = bm25_order(q, tfs, dls, avgdl, df, n, cfg[0], cfg[1])
            ranks[cfg][qid] = first_rank(order, ids, answers)
        # the type-aware reranker, computed exactly as in paired_bootstrap.collect
        lexical = bm25_order(q, tfs, dls, avgdl, df, n, *DEFAULT)
        rerank[qid] = first_rank(horizon_rank(item, lexical), ids, answers)
    default_ranks = ranks[DEFAULT]

    def subset(ids_, rk):
        return [rk[q] for q in ids_]

    dev_mrr = {cfg: metrics(subset(dev, ranks[cfg]))["mrr"] for cfg in grid}
    best = max(grid, key=lambda cfg: (dev_mrr[cfg], cfg == DEFAULT))
    result = {
        "split_sha256": split_hash, "n_dev": len(dev), "n_test": len(test),
        "grid_dev_mrr": {f"k1={k1},b={b}": dev_mrr[(k1, b)] for k1, b in grid},
        "selected_on_dev": {"k1": best[0], "b": best[1], "dev_mrr": dev_mrr[best]},
        "test": {
            "default_bm25": metrics(subset(test, default_ranks)),
            "selected_bm25": metrics(subset(test, ranks[best])),
            "type_aware_reranker_NOT_HELDOUT": metrics(subset(test, rerank)),
        },
        "test_paired": {
            "selected_vs_default": paired(subset(test, ranks[best]), subset(test, default_ranks)),
            "reranker_vs_default_NOT_HELDOUT": paired(subset(test, rerank), subset(test, default_ranks)),
        },
        "dev_reference": {"default_bm25": metrics(subset(dev, default_ranks)), "reranker_NOT_HELDOUT": metrics(subset(dev, rerank))},
    }
    (OUT / "heldout_results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("selected_on_dev", "test")}, indent=1))
    print(json.dumps(result["test_paired"], indent=1))
    return result


if __name__ == "__main__":
    main(Path(sys.argv[1]))
