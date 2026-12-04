"""Score independent annotations of the delegation scenarios (manuscript Section 9.2).

Usage:
    python score_annotations.py KEY.csv ANNOTATOR1.csv ANNOTATOR2.csv [ANNOTATOR3.csv ...]
           [--adjudicated FILE.csv] [--out results.json]

Reports inter-annotator agreement (percent agreement, Cohen's kappa for each pair with a
bootstrap interval, Fleiss' kappa for three or more), the consensus label per item
(majority; ties are listed for adjudication and can be resolved with --adjudicated, a CSV
with columns item_id and decision), the agreement of the consensus with the author team's
reference labels, and the three policies re-scored against the consensus labels.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter
from itertools import combinations
from pathlib import Path

CATS = ["ACT", "ASK", "STOP"]
MAP = {"ACT": "Act", "ASK": "Ask", "STOP": "Stop"}


def read_annotations(path):
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            d = (row.get("decision") or "").strip().upper()
            if d not in CATS:
                raise ValueError(f"{path}: item {row.get('item_id')!r} has decision {d!r}; use ACT, ASK, or STOP")
            out[row["item_id"]] = d
    return out


def cohen_kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in CATS)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def fleiss_kappa(table):
    """table: list of Counter objects, one per item, with the same number of raters."""
    n_items, n_raters = len(table), sum(table[0].values())
    p_j = [sum(t[c] for t in table) / (n_items * n_raters) for c in CATS]
    p_i = [(sum(t[c] ** 2 for c in CATS) - n_raters) / (n_raters * (n_raters - 1)) for t in table]
    pbar, pe = sum(p_i) / n_items, sum(p ** 2 for p in p_j)
    return 1.0 if pe == 1 else (pbar - pe) / (1 - pe)


def boot_kappa(a, b, reps=2000, seed=1):
    rng = random.Random(seed)
    n, ks = len(a), []
    for _ in range(reps):
        idx = [rng.randrange(n) for _ in range(n)]
        ks.append(cohen_kappa([a[i] for i in idx], [b[i] for i in idx]))
    ks.sort()
    return [round(ks[int(0.025 * reps)], 3), round(ks[int(0.975 * reps) - 1], 3)]


def consensus(votes, adjudicated):
    """Majority label per item; None when tied and not adjudicated."""
    result = {}
    for item, v in votes.items():
        ranked = Counter(v).most_common()
        if len(ranked) == 1 or ranked[0][1] > ranked[1][1]:
            result[item] = ranked[0][0]
        else:
            result[item] = adjudicated.get(item)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("key")
    ap.add_argument("annotations", nargs="+")
    ap.add_argument("--adjudicated")
    ap.add_argument("--out", default="annotation_results.json")
    args = ap.parse_args()
    if len(args.annotations) < 2:
        ap.error("at least two annotators are required")
    key = {r["item_id"]: r for r in csv.DictReader(open(args.key, newline="", encoding="utf-8"))}
    anns = {Path(p).stem: read_annotations(p) for p in args.annotations}
    for name, a in anns.items():
        missing = set(key) - set(a)
        if missing:
            raise SystemExit(f"{name}: missing items {sorted(missing)[:5]}")
    items = sorted(key)
    res = {"items": len(items), "annotators": list(anns), "pairs": {}}
    for (n1, a1), (n2, a2) in combinations(anns.items(), 2):
        x, y = [a1[i] for i in items], [a2[i] for i in items]
        res["pairs"][f"{n1} vs {n2}"] = {
            "percent_agreement": round(100 * sum(p == q for p, q in zip(x, y)) / len(items), 1),
            "cohen_kappa": round(cohen_kappa(x, y), 3), "kappa_bootstrap95": boot_kappa(x, y)}
    if len(anns) >= 3:
        table = [Counter(a[i] for a in anns.values()) for i in items]
        res["fleiss_kappa"] = round(fleiss_kappa(table), 3)
    adj = {}
    if args.adjudicated:
        adj = {r["item_id"]: r["decision"].strip().upper()
               for r in csv.DictReader(open(args.adjudicated, newline="", encoding="utf-8"))}
    votes = {i: [a[i] for a in anns.values()] for i in items}
    cons = consensus(votes, adj)
    res["unresolved_ties"] = [i for i in items if cons[i] is None]
    scored = [i for i in items if cons[i] is not None]
    ref = [key[i]["reference_label"] for i in scored]
    got = [MAP[cons[i]] for i in scored]
    agree = sum(r == g for r, g in zip(ref, got))
    res["consensus_vs_reference"] = {
        "items_scored": len(scored), "agree": agree,
        "percent": round(100 * agree / max(1, len(scored)), 1),
        "disagreements": [{"item": i, "scenario": f"{key[i]['tool']}:{key[i]['state']}",
                           "reference": key[i]["reference_label"], "consensus": MAP[cons[i]]}
                          for i in scored if MAP[cons[i]] != key[i]["reference_label"]]}
    # re-score the policies against the consensus labels
    from evaluate_delegation_scenarios import (approval_as_permission, ask_always, gate_decision, score)
    pol = {"ask-always": ask_always, "approval-as-permission": approval_as_permission}
    rescored = {}
    for name, fn in pol.items():
        rescored[name] = score([fn(key[i]["tool"], key[i]["state"]) for i in scored], got)
    rescored["horizon-gate"] = score([gate_decision(key[i]["tool"], key[i]["state"]) for i in scored], got)
    res["policies_against_consensus"] = rescored
    Path(args.out).write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "consensus_vs_reference"}, indent=2))
    print("consensus vs reference:", res["consensus_vs_reference"]["agree"], "/", len(scored),
          f"({res['consensus_vs_reference']['percent']}%)")
    for d in res["consensus_vs_reference"]["disagreements"]:
        print("  differs:", d)


if __name__ == "__main__":
    main()
