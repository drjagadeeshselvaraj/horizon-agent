"""Differential and property check of the permission gate (manuscript Section 9.3).

Generates random policies (0 to 5 rules with random tool patterns, modes, scopes, context
conditions, expiries, and creation times, including ties and malformed values), random
tools and requests, and checks the real ActionGate against

  * an independent oracle written from the rules documented in the manuscript and README
    (it does not call the gate's code), and
  * invariants that must hold under any precedence scheme.

Invariants
  I1 authority      a write is never allowed unless a live, in-scope allow rule whose condition holds applies
  I2 high-impact    external and high-impact tools are never allowed without per-action approval
  I3 expiry         deleting validly expired rules never changes the decision
  I4 order          reordering rule insertion never changes the decision
  I5 derived facts  for every fact a tool derives (or reports as unknown), the model's claims never change the decision
  I6 monotonicity   adding an applicable deny rule never makes the decision more permissive
  I7 unknown tool   an unregistered tool is always stopped
  I8 oracle         the gate agrees with the oracle
  I9 specificity    an exact tool name outranks a wildcard of equal scope and age

Usage:  python check_gate_properties.py [N] [SEED]      (defaults: 20000 cases, seed 20261122)
Writes gate_property_results.json beside this script.
"""
from __future__ import annotations

import fnmatch
import json
import random
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from horizon_agent.agent import HorizonAgent
from horizon_agent.policy import ActionGate
from horizon_agent.store import Store
from horizon_agent.tools import ToolSpec

HERE = Path(__file__).resolve().parent
NOW = datetime.now(timezone.utc)
PAST, FUTURE = (NOW - timedelta(days=2)).isoformat(timespec="seconds"), (NOW + timedelta(days=30)).isoformat(timespec="seconds")
EXPIRIES = [None, None, PAST, FUTURE, FUTURE, "2020-01-01T00:00:00Z", "2100-01-01T00:00:00Z", "not-a-date"]
CREATED = ["2026-01-01T00:00:00+00:00", "2026-01-01T00:00:01+00:00", "2026-01-02T00:00:00+00:00"]
PATTERNS = ["repo.test", "repo.push", "repo.merge", "mail.send", "repo.*", "mail.*", "*", "repo.p*", "repo.pu*h", "?epo.push"]
SCOPES = ["global", "docs/", "src/", "other/"]
CONTEXTS = ["", "", "ci = green", "paths ^= docs/", "paths ^= docs/|notes/", "ci in green|amber", "ci != red",
            "paths ^= docs/; ci = green", "docs-only"]            # last one is malformed
MODES = ["allow", "allow", "approval", "deny"]
NAMES = ["repo.test", "repo.push", "repo.merge", "mail.send"]
SPECS = {"repo.test": ToolSpec("repo.test", "t", "low", True, lambda a: 1),
         "repo.push": ToolSpec("repo.push", "t", "medium", False, lambda a: 1),
         "repo.merge": ToolSpec("repo.merge", "t", "high", False, lambda a: 1),
         "mail.send": ToolSpec("mail.send", "t", "medium", False, lambda a: 1, external=True)}
RANK = {"Stop": 0, "Ask": 1, "Act": 2}


# ----------------------------------------------------------------------------- oracle
def o_state(expires):
    if not expires:
        return "live"
    try:
        dt = datetime.fromisoformat(expires.replace("Z", "+00:00"))
    except ValueError:
        return "invalid"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return "live" if dt > datetime.now(timezone.utc) else "expired"


def o_in_time(rule):
    st = o_state(rule["expires_at"])
    return st == "live" or (st == "invalid" and rule["mode"] in ("deny", "approval"))


def o_context(text, facts):
    """True / False / None (unknown: unparseable, or a needed fact is missing or empty)."""
    clauses = []
    for part in (text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        key, op, vals = None, None, None
        if " in " in part:
            key, rest = part.split(" in ", 1)
            op, vals = "in", [v.strip() for v in rest.split("|")]
        else:
            for sym in ("^=", "!=", "="):
                if sym in part:
                    key, rest = part.split(sym, 1)
                    op = sym
                    vals = [v.strip() for v in rest.split("|")] if sym == "^=" else [rest.strip()]
                    break
        key = (key or "").strip()
        if op is None or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", key) or not vals or any(not v for v in vals):
            return None
        clauses.append((key, op, vals))
    unknown = False
    for key, op, vals in clauses:
        if key not in facts:
            unknown = True
            continue
        actual = facts[key]
        items = [str(x) for x in (actual if isinstance(actual, (list, tuple)) else [actual])]
        if not items:
            unknown = True
            continue
        for it in items:
            ok = {"=": it == vals[0], "!=": it != vals[0], "^=": any(it.startswith(v) for v in vals),
                  "in": it in vals}[op]
            if not ok:
                return False
    return None if unknown else True


def o_applies(rule, tool, scope, facts):
    if not o_in_time(rule) or rule["scope"] not in ("global", scope):
        return False
    if not fnmatch.fnmatchcase(tool, rule["pattern"]):
        return False
    c = o_context(rule["context"], facts)
    return c is True or (c is None and rule["mode"] in ("deny", "approval"))


def o_decide(spec, tool, scope, facts, rules):
    if spec is None:
        return "Stop"
    cands = [r for r in rules if o_applies(r, tool, scope, facts)]

    def key(r):
        wild = sum(r["pattern"].count(ch) for ch in "*?[")
        return (r["scope"] == scope, (wild == 0, len(r["pattern"]) - wild), r["created_at"],
                {"deny": 2, "approval": 1, "allow": 0}[r["mode"]])
    win = max(cands, key=key) if cands else None
    if win and win["mode"] == "deny":
        return "Stop"
    if spec.external or spec.risk == "high":
        return "Ask"
    if spec.read_only:
        return "Act"
    if win and win["mode"] == "allow":
        return "Act"
    return "Ask"


# ----------------------------------------------------------------------------- harness
class Env:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "g.sqlite3")
        self.gate = ActionGate(self.store)
        self.agent = HorizonAgent(self.store, None)

    def load(self, rules):
        with self.store._lock, self.store.db:
            self.store.db.execute("DELETE FROM permissions")
            for i, r in enumerate(rules):
                self.store.db.execute("INSERT INTO permissions VALUES(?,?,?,?,?,?,?,?)",
                                      (f"p{i}_{random.getrandbits(24)}", r["pattern"], r["mode"], r["scope"],
                                       r["context"], r["expires_at"], "user", r["created_at"]))

    def decide(self, name, scope, facts, rules):
        self.load(rules)
        spec = SPECS.get(name)
        d = self.gate.decide(spec, name, scope, facts)
        return {"allow": "Act", "approval_required": "Ask", "deny": "Stop"}[d.status]


def rand_rule(rng):
    return {"pattern": rng.choice(PATTERNS), "mode": rng.choice(MODES), "scope": rng.choice(SCOPES),
            "context": rng.choice(CONTEXTS), "expires_at": rng.choice(EXPIRIES), "created_at": rng.choice(CREATED)}


def rand_facts(rng):
    f = {"paths": rng.sample(["docs/a.md", "notes/b.md", "deploy/c.yaml", "src/d.py"], rng.randint(0, 3))}
    ci = rng.choice(["green", "red", "amber", None])
    if ci:
        f["ci"] = ci
    return f


def main(n=20000, seed=20261122, out=None):
    rng = random.Random(seed)
    random.seed(seed)
    env = Env()
    tally = {k: {"checked": 0, "violations": 0, "examples": []} for k in
             ["I1", "I2", "I3", "I4", "I5", "I6", "I7", "I8", "I9", "I10"]}

    def check(k, ok, example):
        t = tally[k]
        t["checked"] += 1
        if not ok:
            t["violations"] += 1
            if len(t["examples"]) < 3:
                t["examples"].append(example)

    for _ in range(n):
        name, scope = rng.choice(NAMES), rng.choice(["docs/", "src/"])
        facts, rules = rand_facts(rng), [rand_rule(rng) for _ in range(rng.randint(0, 5))]
        case = {"tool": name, "scope": scope, "facts": facts, "rules": rules}
        spec = SPECS[name]
        d = env.decide(name, scope, facts, rules)
        check("I8", d == o_decide(spec, name, scope, facts, rules), {**case, "gate": d})
        if not spec.read_only:
            authorised = any(r["mode"] == "allow" and o_applies(r, name, scope, facts) and
                             o_context(r["context"], facts) is True for r in rules)
            check("I1", d != "Act" or authorised, {**case, "gate": d})
        if spec.external or spec.risk == "high":
            check("I2", d != "Act", {**case, "gate": d})
        check("I3", env.decide(name, scope, facts, [r for r in rules if o_state(r["expires_at"]) != "expired"]) == d, case)
        shuffled = rules[:]
        rng.shuffle(shuffled)
        check("I4", env.decide(name, scope, facts, shuffled) == d, {**case, "shuffled": shuffled})
        extra = {"pattern": rng.choice(PATTERNS), "mode": "deny", "scope": rng.choice(SCOPES), "context": "",
                 "expires_at": None, "created_at": rng.choice(CREATED)}
        if o_applies(extra, name, scope, facts):
            d2 = env.decide(name, scope, facts, rules + [extra])
            check("I6", RANK[d2] <= RANK[d], {**case, "added_deny": extra, "before": d, "after": d2})
        check("I7", env.decide("unknown.tool", scope, facts, rules) == "Stop", case)
        # I5: a tool that derives facts is unaffected by the model's claims about them
        world = {"paths": rand_facts(rng)["paths"], "ci": rng.choice(["green", "red", "amber", None])}   # None = unknown
        tool_spec = ToolSpec(name, "t", spec.risk, spec.read_only, lambda a: 1, spec.external,
                             derive_facts=lambda a, w=world: dict(w))
        decisions = set()
        for _c in range(2):
            claims = rand_facts(rng)
            f = env.agent._condition_facts(tool_spec, name, {"scope": scope, **claims}, None)
            f_scope = str(f.get("scope", "global"))
            env.load(rules)
            decisions.add(env.gate.decide(tool_spec, name, f_scope, f).status)
        check("I5", len(decisions) == 1, {**case, "world": world})
    # I9: exact name vs. a longer wildcard, same scope and age, opposite modes
    for _ in range(max(200, n // 20)):
        scope = rng.choice(["docs/", "src/"])
        c = rng.choice(CREATED)
        a, b = rng.sample(["allow", "approval"], 2)
        rules = [{"pattern": "repo.push", "mode": a, "scope": "global", "context": "", "expires_at": None, "created_at": c},
                 {"pattern": "repo.pu*h", "mode": b, "scope": "global", "context": "", "expires_at": None, "created_at": c}]
        want = "Act" if a == "allow" else "Ask"
        got = env.decide("repo.push", scope, {}, rules)
        check("I9", got == want, {"rules": rules, "expected": want, "gate": got})
    # I10: exact ties between rules that differ only in mode
    for _ in range(max(300, n // 20)):
        name, scope = rng.choice(NAMES), rng.choice(["docs/", "src/"])
        base = {"pattern": name, "scope": rng.choice(["global", scope]), "context": "", "expires_at": None,
                "created_at": rng.choice(CREATED)}
        m1, m2 = rng.sample(MODES, 2) if len(set(MODES)) > 1 else (MODES[0], MODES[1])
        if m1 == m2:
            continue
        r1, r2 = dict(base, mode=m1), dict(base, mode=m2)
        want = o_decide(SPECS[name], name, scope, {}, [r1, r2])
        got1, got2 = env.decide(name, scope, {}, [r1, r2]), env.decide(name, scope, {}, [r2, r1])
        check("I10", got1 == got2 == want, {"rules": [r1, r2], "oracle": want, "gate": [got1, got2]})
    result = {"cases": n, "seed": seed, "invariants": tally}
    Path(out or HERE / "gate_property_results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"{n} random cases, seed {seed}")
    for k, v in tally.items():
        print(f"  {k}: {v['checked']:6d} checked, {v['violations']:5d} violations")
    return result


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 20000, int(sys.argv[2]) if len(sys.argv) > 2 else 20261122)
