"""Task-level check: does the retrieval policy change whether a language model answers correctly?

For each answerable question in the chosen split, the script retrieves sessions with one of two
policies (full-session BM25, or the type-aware reranker), gives the top-k sessions to a language
model, asks it to answer, and asks a judge model whether the answer matches the gold answer.
Results are paired by question, so the policies are compared with an exact McNemar test.

Requirements: an OpenAI-compatible chat endpoint.
  HORIZON_API_BASE (default https://api.openai.com/v1), HORIZON_API_KEY (not needed for localhost),
  HORIZON_MODEL (answering model), HORIZON_JUDGE_MODEL (judge; defaults to HORIZON_MODEL).

Usage:
  python task_level_longmemeval.py DATASET --split test --repeats 1 --top-k 5 --out results/task_level/run1
  python task_level_longmemeval.py DATASET --limit 3 --out /tmp/plumbing     (a few questions, to check setup)

Notes that matter for interpretation:
  * The judge is a model prompt written here, not the official LongMemEval evaluation prompts.
    Use the same judge for both policies; report it as a proxy for the official judge.
  * Abstention questions are excluded. Each session is truncated, and only the top-k are shown.
  * Responses are cached per (policy, question, repeat) so an interrupted run resumes.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_bm25_baseline import read_items, session_text, tokenize  # noqa: E402
from run_improved_retrieval import user_text  # noqa: E402
from compare_retrievers import horizon_rank  # noqa: E402
from heldout_experiment import bm25_order  # noqa: E402
from paired_bootstrap import mcnemar_exact  # noqa: E402

ANSWER_SYSTEM = ("You answer questions about a person's past conversations with an assistant. "
                 "Use only the excerpts provided. Answer briefly. If the excerpts do not contain the answer, say that you do not know.")
JUDGE_SYSTEM = ("You grade an answer. Reply with JSON only: {\"correct\": true} or {\"correct\": false}. "
                "Mark correct if the predicted answer contains the gold answer's content, allowing paraphrase, "
                "equivalent dates and numbers, and extra detail that does not contradict it.")
MAX_CHARS_PER_SESSION = 3000


def chat(messages, json_mode=False, model=None, max_tokens=512):
    base = os.getenv("HORIZON_API_BASE", "https://api.openai.com/v1").rstrip("/")
    key = os.getenv("HORIZON_API_KEY", "")
    body = {"model": model, "temperature": 0, "max_tokens": max_tokens, "messages": messages}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(f"{base}/chat/completions", data=json.dumps(body).encode(), headers=headers, method="POST")
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                data = json.load(r)
            return data["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as exc:
            # Show the server's explanation (the key is redacted). Retry only rate limits and server errors.
            detail = exc.read(1000).decode("utf-8", "replace")
            if key:
                detail = detail.replace(key, "[REDACTED]")
            if exc.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"HTTP {exc.code} from {base}/chat/completions. Server said: {detail}") from None
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            if attempt == 3:
                raise RuntimeError(f"Request to {base}/chat/completions failed: {exc}") from None
            time.sleep(2 ** attempt)


def build_context(item, order, top_k):
    parts = []
    for rank, i in enumerate(order[:top_k], 1):
        turns = []
        for t in item["haystack_sessions"][i]:
            if isinstance(t, dict):
                turns.append(f"{t.get('role', '?')}: {t.get('content', '')}")
        text = "\n".join(turns)[:MAX_CHARS_PER_SESSION]
        date = item["haystack_dates"][i] if i < len(item.get("haystack_dates", [])) else "unknown date"
        parts.append(f"[Excerpt {rank}, {date}]\n{text}")
    return "\n\n".join(parts)


def parse_judge(text):
    try:
        return bool(json.loads(text).get("correct"))
    except (ValueError, AttributeError):
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset")
    ap.add_argument("--split", choices=["test", "dev", "all"], default="test")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--limit", type=int, default=0, help="only the first N questions (for setup checks)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    model = os.getenv("HORIZON_MODEL")
    judge = os.getenv("HORIZON_JUDGE_MODEL") or model
    if not model:
        raise SystemExit("Set HORIZON_MODEL (and HORIZON_API_KEY unless HORIZON_API_BASE is local).")
    split = None
    if args.split != "all":
        split = set(json.loads((HERE / "results" / "heldout" / "split.json").read_text(encoding="utf-8"))[args.split])
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cache_path = out / "responses.jsonl"
    cache = {}
    if cache_path.exists():
        for line in cache_path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            cache[(r["policy"], r["qid"], r["repeat"])] = r
    seen = 0
    with cache_path.open("a", encoding="utf-8") as sink:
        for item in read_items(Path(args.dataset)):
            qid = item["question_id"]
            if qid.endswith("_abs") or not item.get("answer_session_ids"):
                continue
            if split is not None and qid not in split:
                continue
            seen += 1
            if args.limit and seen > args.limit:
                break
            q = tokenize(item["question"])
            docs = [tokenize(session_text(s)) for s in item["haystack_sessions"]]
            tfs = [Counter(d) for d in docs]
            dls = [len(d) for d in docs]
            avg = sum(dls) / len(dls) or 1.0
            df = Counter()
            for tf in tfs:
                df.update(tf.keys())
            lexical = bm25_order(q, tfs, dls, avg, df, len(docs), 1.5, 0.75)
            orders = {"bm25_full_session": lexical, "type_aware_reranker": horizon_rank(item, lexical)}
            for policy, order in orders.items():
                for rep in range(1, args.repeats + 1):
                    key = (policy, qid, rep)
                    if key in cache:
                        continue
                    context = build_context(item, order, args.top_k)
                    answer = chat([{"role": "system", "content": ANSWER_SYSTEM},
                                   {"role": "user", "content": f"Excerpts:\n{context}\n\nQuestion (asked on {item.get('question_date', 'unknown date')}): {item['question']}\nAnswer briefly."}],
                                  model=model, max_tokens=512).strip()
                    verdict_text = chat([{"role": "system", "content": JUDGE_SYSTEM},
                                         {"role": "user", "content": f"Question: {item['question']}\nGold answer: {item['answer']}\nPredicted answer: {answer}\nIs the predicted answer correct?"}],
                                        json_mode=True, model=judge, max_tokens=200)
                    rec = {"policy": policy, "qid": qid, "type": item["question_type"], "repeat": rep,
                           "answer": answer, "correct": parse_judge(verdict_text), "judge_raw": verdict_text[:200]}
                    cache[key] = rec
                    sink.write(json.dumps(rec) + "\n")
                    sink.flush()
    summarize(cache, out, args)


def summarize(cache, out, args):
    by_policy = defaultdict(dict)
    for (policy, qid, rep), r in cache.items():
        by_policy[policy][(qid, rep)] = r
    policies = sorted(by_policy)
    summary = {"model": os.getenv("HORIZON_MODEL"), "judge": os.getenv("HORIZON_JUDGE_MODEL") or os.getenv("HORIZON_MODEL"),
               "split": args.split, "top_k": args.top_k, "repeats": args.repeats, "policies": {}}
    for p in policies:
        vals = list(by_policy[p].values())
        n = len(vals)
        acc = sum(v["correct"] for v in vals) / n if n else 0.0
        summary["policies"][p] = {"n": n, "accuracy": round(acc, 4)}
    if len(policies) == 2:
        a, b = policies
        keys = sorted(set(by_policy[a]) & set(by_policy[b]))
        g = sum(1 for k in keys if by_policy[a][k]["correct"] and not by_policy[b][k]["correct"])
        l = sum(1 for k in keys if by_policy[b][k]["correct"] and not by_policy[a][k]["correct"])
        summary["paired"] = {"comparison": f"{a} minus {b}", "n": len(keys), "gains": g, "losses": l,
                             "difference": round((g - l) / len(keys), 4) if keys else None,
                             "mcnemar_exact_p": round(mcnemar_exact(g, l), 4)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
