"""Bound the paired significance of the type-aware reranker from the recorded AGGREGATE results.

Per-question ranks were not saved, so the exact paired test cannot be run. The aggregates still
constrain it. Let g be the questions the reranker moved INTO rank one and l those moved OUT.
Then g - l is the net change in Recall@1 and g + l is at most the number of questions whose
first-evidence rank changed (queries_with_changed_gold_rank_by_type). For every split of gains
and losses consistent with those two facts, this script reports the exact two-sided McNemar
p-value, so the p-value is bracketed without the raw data.

Usage:  python mcnemar_bounds.py [path/to/improved_retrieval_comparison.json]
"""
from __future__ import annotations

import json
import sys
from math import comb
from pathlib import Path

DEFAULT = Path(__file__).parent / "results" / "LongMemEval Improved Retrieval Comparison.json"


def mcnemar_p(g: int, l: int) -> float:
    n = g + l
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(g, l) + 1)) / 2 ** n)


def bounds(net: int, max_changed: int):
    """Return (p_min, p_max, splits) over all (g, l) with g - l = net, g + l <= max_changed."""
    if net < 0:
        raise ValueError("net change must be non-negative")
    splits = [(l + net, l) for l in range(0, (max_changed - net) // 2 + 1)]
    ps = [mcnemar_p(g, l) for g, l in splits]
    return min(ps), max(ps), splits


def gains_needed(losses: int) -> int:
    g = 0
    while mcnemar_p(g, losses) >= 0.05:
        g += 1
    return g


def main(path: Path):
    r = json.loads(path.read_text(encoding="utf-8"))
    base, imp = r["baseline"], r["improved"]
    changed = r["queries_with_changed_gold_rank_by_type"]
    rows = []
    for name, b, i, ch in [("overall", base["overall"], imp["overall"], sum(changed.values()))] + [
            (t, base["by_question_type"][t], imp["by_question_type"][t], c) for t, c in changed.items()]:
        n = b["n"]
        net = round((i["recall_at_1"] - b["recall_at_1"]) * n)
        lo, hi, splits = bounds(net, ch)
        rows.append({"scope": name, "n": n, "net_gain_recall_at_1": net, "max_questions_changed": ch,
                     "p_min": round(lo, 4), "p_max": round(hi, 4), "splits_considered": len(splits)})
    out = {"method": "exact two-sided McNemar over all (gains, losses) consistent with the aggregates",
           "rows": rows, "gains_needed_for_p_below_0.05_by_losses": {str(k): gains_needed(k) for k in range(0, 6)}}
    print(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT)
