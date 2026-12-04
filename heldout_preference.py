"""Held-out test of a preference-retrieval method (protocol: heldout_preference_protocol.md).

Uses the split written by heldout_experiment.py (results/heldout/split.json; hash checked here).
Only single-session-preference questions are scored. Selection uses development questions only.
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_bm25_baseline import read_items, session_text, tokenize  # noqa: E402
from run_improved_retrieval import user_text  # noqa: E402
from compare_retrievers import horizon_rank  # noqa: E402
from paired_bootstrap import first_rank  # noqa: E402
from heldout_experiment import bm25_order, metrics, paired  # noqa: E402

OUT = HERE / "results" / "heldout"
W_GRID = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
DEFAULT_K1, DEFAULT_B = 1.5, 0.75


def fuse(rank_full, rank_user, w):
    n = len(rank_full)
    pos_f = {i: r for r, i in enumerate(rank_full)}
    pos_u = {i: r for r, i in enumerate(rank_user)}
    score = {i: (1 - w) / (1 + pos_f[i]) + w / (1 + pos_u[i]) for i in range(n)}
    return sorted(range(n), key=lambda i: (-score[i], pos_f[i]))


def main(path: Path):
    split = json.loads((OUT / "split.json").read_text(encoding="utf-8"))
    expected = (OUT / "split.sha256").read_text(encoding="utf-8").split()[0]
    got = hashlib.sha256(json.dumps(split, indent=1, sort_keys=True).encode()).hexdigest()
    assert got == expected, "split file changed since it was fixed"
    dev, test = set(split["dev"]), set(split["test"])
    per = {}  # qid -> {"dev"|"test": ..., ranks per w, default, reranker}
    for item in read_items(path):
        if item["question_type"] != "single-session-preference" or item["question_id"].endswith("_abs"):
            continue
        qid = item["question_id"]
        if qid not in dev and qid not in test:
            continue
        sessions = item["haystack_sessions"]
        ids = item["haystack_session_ids"]
        answers = set(item["answer_session_ids"])
        q = tokenize(item["question"])
        docs = [tokenize(session_text(s)) for s in sessions]
        udocs = [tokenize(user_text(s)) for s in sessions]
        tfs = [Counter(d) for d in docs]
        dls = [len(d) for d in docs]
        avg = sum(dls) / len(dls) or 1.0
        df = Counter()
        for tf in tfs:
            df.update(tf.keys())
        n = len(docs)
        full = bm25_order(q, tfs, dls, avg, df, n, DEFAULT_K1, DEFAULT_B)
        utfs = [Counter(d) for d in udocs]
        udls = [len(d) for d in udocs]
        uavg = sum(udls) / len(udls) or 1.0
        udf = Counter()
        for tf in utfs:
            udf.update(tf.keys())
        user = bm25_order(q, utfs, udls, uavg, udf, n, DEFAULT_K1, DEFAULT_B)
        rec = {"split": "dev" if qid in dev else "test",
               "w": {str(w): first_rank(fuse(full, user, w), ids, answers) for w in W_GRID},
               "default": first_rank(full, ids, answers),
               "reranker": first_rank(horizon_rank(item, full), ids, answers)}
        per[qid] = rec
    dev_ids = sorted(q for q, r in per.items() if r["split"] == "dev")
    test_ids = sorted(q for q, r in per.items() if r["split"] == "test")
    dev_mrr = {w: metrics([per[q]["w"][str(w)] for q in dev_ids])["mrr"] for w in W_GRID}
    best = max(W_GRID, key=lambda w: (dev_mrr[w], w == 0.0))
    res = {
        "n_dev_preference": len(dev_ids), "n_test_preference": len(test_ids),
        "dev_mrr_by_w": {str(w): dev_mrr[w] for w in W_GRID},
        "selected_w": best,
        "test": {
            "full_session_bm25": metrics([per[q]["default"] for q in test_ids]),
            "selected_fusion": metrics([per[q]["w"][str(best)] for q in test_ids]),
            "reranker_NOT_HELDOUT": metrics([per[q]["reranker"] for q in test_ids]),
        },
        "test_paired": {
            "selected_vs_full_session": paired([per[q]["w"][str(best)] for q in test_ids], [per[q]["default"] for q in test_ids]),
            "reranker_vs_full_session_NOT_HELDOUT": paired([per[q]["reranker"] for q in test_ids], [per[q]["default"] for q in test_ids]),
        },
        "split_sha256": got,
    }
    (OUT / "heldout_preference_results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("n_dev_preference", "n_test_preference", "dev_mrr_by_w", "selected_w", "test")}, indent=1))
    print(json.dumps(res["test_paired"], indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
