"""Exhaustive bounded check of the permission gate: every ordered pair of rules (manuscript Section 9.3).

Random testing can miss rare interactions. Precedence problems are usually interactions between
two rules, so this script enumerates ALL ordered pairs of rules from a reduced alphabet, plus
every single rule and the empty policy, and applies each policy to every combination of tool,
request scope, and facts. Each decision is compared with the independent oracle in
check_gate_properties.py, and four properties are checked on every policy.

  alphabet   4 patterns x 3 modes x 3 scopes x 3 contexts x 3 expiries x 2 creation times = 648 rules
             patterns: an exact name, a shorter wildcard, "*", and a longer wildcard
             contexts: none, "ci = green", and a malformed condition
  policies   1 + 648 + 648*648 = 420,553
  requests   4 tools x 2 request scopes x 3 fact sets = 24 per policy

  A  oracle        the gate agrees with the oracle
  B  order         swapping the two rules never changes the decision
  C  authority     a write is allowed only if a live, in-scope allow rule whose condition holds applies
  D  monotonicity  adding an applicable deny rule never makes the decision more permissive

The gate is run against a lightweight stand-in for the store so the enumeration is fast; the gate
code itself is unchanged.

Usage:  python check_gate_exhaustive.py            writes gate_exhaustive_results.json beside this script
"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

from horizon_agent.policy import ActionGate

import check_gate_properties as cg

HERE = Path(__file__).resolve().parent
PATTERNS = ["repo.push", "repo.*", "*", "repo.pu*h"]
MODES = ["allow", "approval", "deny"]
SCOPES = ["global", "docs/", "src/"]
CONTEXTS = ["", "ci = green", "docs-only"]
EXPIRIES = [None, cg.PAST, "not-a-date"]
CREATED = cg.CREATED[:2]
FACTS = [{"ci": "green"}, {"ci": "red"}, {}]
REQUEST_SCOPES = ["docs/", "src/"]
RANK = cg.RANK


class StubStore:
    def __init__(self):
        self.rules = []

    def permissions(self):
        return self.rules


def rule(pattern, mode, scope, context, expires, created, i=0):
    return {"id": f"r{i}", "pattern": pattern, "mode": mode, "scope": scope, "context": context,
            "expires_at": expires, "granted_by": "user", "created_at": created}


def main(out=None, pair_limit=None):
    alphabet = [rule(*combo) for combo in itertools.product(PATTERNS, MODES, SCOPES, CONTEXTS, EXPIRIES, CREATED)]
    assert len(alphabet) == 648
    store = StubStore()
    gate = ActionGate(store)
    requests = [(t, s, f) for t in cg.NAMES for s in REQUEST_SCOPES for f in FACTS]
    tally = {k: {"checked": 0, "violations": 0, "examples": []} for k in "ABCD"}
    policies = 0

    def decide(rules, tool, scope, facts):
        store.rules = rules
        d = gate.decide(cg.SPECS[tool], tool, scope, facts)
        return {"allow": "Act", "approval_required": "Ask", "deny": "Stop"}[d.status]

    def check(k, ok, example):
        t = tally[k]
        t["checked"] += 1
        if not ok:
            t["violations"] += 1
            if len(t["examples"]) < 3:
                t["examples"].append(example)

    def run_policy(rules):
        nonlocal policies
        policies += 1
        for tool, scope, facts in requests:
            spec = cg.SPECS[tool]
            d = decide(rules, tool, scope, facts)
            check("A", d == cg.o_decide(spec, tool, scope, facts, rules), {"rules": rules, "req": [tool, scope, facts], "gate": d})
            if not spec.read_only:
                ok = any(r["mode"] == "allow" and cg.o_applies(r, tool, scope, facts) and
                         cg.o_context(r["context"], facts) is True for r in rules)
                check("C", d != "Act" or ok, {"rules": rules, "req": [tool, scope, facts], "gate": d})
            if len(rules) == 2:
                check("B", decide(rules[::-1], tool, scope, facts) == d, {"rules": rules, "req": [tool, scope, facts]})
            if len(rules) >= 1 and rules[-1]["mode"] == "deny" and cg.o_applies(rules[-1], tool, scope, facts):
                before = decide(rules[:-1], tool, scope, facts)
                check("D", RANK[d] <= RANK[before], {"rules": rules, "req": [tool, scope, facts], "before": before, "after": d})

    run_policy([])
    for a in alphabet:
        run_policy([a])
    for a, b in itertools.islice(itertools.product(alphabet, alphabet), pair_limit):
        run_policy([a, b])
    result = {"alphabet_rules": len(alphabet), "policies": policies, "requests_per_policy": len(requests),
              "properties": tally}
    Path(out or HERE / "gate_exhaustive_results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"{policies:,} policies x {len(requests)} requests")
    for k, v in tally.items():
        print(f"  {k}: {v['checked']:>10,} checked, {v['violations']:>5} violations")
    return result


if __name__ == "__main__":
    main()
