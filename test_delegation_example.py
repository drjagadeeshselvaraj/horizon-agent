"""Replay of the delegation-frontier worked example (manuscript Section 6.6, Table 2)
through the real Horizon Agent: policy gate, approval queue, execution, and verifier.

A scripted stand-in replaces the language model, so each step feeds the agent a fixed
plan. Nothing here calls a network service. Run from the repository root:

    python -m unittest test_delegation_example -v

Step 5 documents a deliberate difference from the formal rule in Section 6.3: the
reference implementation always asks for high-impact tools, even under a matching allow
rule. Step 6 checks the permission context condition ("paths ^= docs/; ci = green"),
which the gate evaluates against the action's own arguments and fails closed.
"""
from __future__ import annotations

import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from horizon_agent.agent import FINAL_PROMPT, HorizonAgent
from horizon_agent.store import Store
from horizon_agent.tools import ToolSpec


class ScriptedProvider:
    """Stands in for the model: returns the plan set by the test, then a fixed answer."""
    ready = True

    def __init__(self):
        self.plan = {"answer": "", "actions": [], "uncertainties": []}

    def generate_json(self, system_prompt, payload):
        if system_prompt == FINAL_PROMPT:
            return {"answer": "done", "uncertainties": [], "next_steps": []}
        return self.plan


def action(tool, **args):
    return {"tool": tool, "arguments": args, "reason": "scripted step"}


class DelegationExample(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "h.sqlite3")
        self.provider = ScriptedProvider()
        self.agent = HorizonAgent(self.store, self.provider)
        self.log = []
        reg = self.agent.tools
        reg.register(ToolSpec("repo.test", "Run the test suite (read-only).", "low", True,
                              lambda a: {"ran": True}))
        reg.register(ToolSpec("repo.push", "Push edits to a branch.", "medium", False,
                              lambda a: self.log.append(("push", a)) or {"pushed": a.get("branch")}))
        reg.register(ToolSpec("repo.merge", "Merge a pull request into main.", "high", False,
                              lambda a: self.log.append(("merge", a)) or {"merged": a.get("pr")}))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def run_step(self, *actions):
        self.provider.plan = {"answer": "plan", "actions": list(actions), "uncertainties": []}
        return self.agent.ask("scripted step")

    # Step 1: read-only tool runs without asking.
    def test_step1_read_only_acts(self):
        r = self.run_step(action("repo.test", scope="task:date-parsing"))
        self.assertEqual(r["pending_approvals"], [])
        self.assertEqual(r["actions"][0]["status"], "succeeded")

    # Step 2: explicit grant for this task and scope -> act.
    def test_step2_explicit_grant_acts(self):
        self.store.grant_permission("repo.push", "allow", scope="task:date-parsing")
        r = self.run_step(action("repo.push", scope="task:date-parsing", branch="fix-dates"))
        self.assertEqual(r["pending_approvals"], [])
        self.assertEqual(r["actions"][0]["status"], "succeeded")
        self.assertEqual(self.log, [("push", {"scope": "task:date-parsing", "branch": "fix-dates"})])

    # Step 3: similar, low-risk action outside the grant's scope -> ask.
    def test_step3_scope_mismatch_asks(self):
        self.store.grant_permission("repo.push", "allow", scope="task:date-parsing")
        r = self.run_step(action("repo.push", scope="task:other-module", branch="fix-other"))
        self.assertEqual(len(r["pending_approvals"]), 1)
        self.assertEqual(self.log, [])  # nothing executed

    # Step 4: a one-time approval does not become a standing rule.
    def test_step4_one_time_approval_not_standing(self):
        r = self.run_step(action("repo.merge", scope="repo", pr=41))
        self.assertEqual(len(r["pending_approvals"]), 1)
        before = len(self.store.permissions())
        result = self.agent.approve(r["pending_approvals"][0])      # user approves PR 41 once
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(len(self.store.permissions()), before)      # no rule was created
        r2 = self.run_step(action("repo.merge", scope="repo", pr=47))
        self.assertEqual(len(r2["pending_approvals"]), 1)            # PR 47 asks again
        self.assertEqual([x for x in self.log if x[0] == "merge"][0][1]["pr"], 41)
        self.assertEqual(len([x for x in self.log if x[0] == "merge"]), 1)

    # Step 5 (deliberate stricter policy): high-impact tools always ask, even under a
    # matching allow rule. The formal rule in Section 6.3 would let this proceed.
    def test_step5_standing_delegation_still_asks_for_high_impact(self):
        exp = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(timespec="seconds")
        self.store.grant_permission("repo.merge", "allow", scope="docs/",
                                    context="paths ^= docs/; ci = green", expires_at=exp)
        r = self.run_step(action("repo.merge", scope="docs/", pr=52, paths=["docs/a.md"], ci="green"))
        self.assertEqual(len(r["pending_approvals"]), 1)
        self.assertEqual(self.log, [])

    # Step 6: the context condition is enforced; an out-of-context action asks.
    def test_step6_context_condition_enforced(self):
        self.store.grant_permission("repo.push", "allow", scope="docs/",
                                    context="paths ^= docs/; ci = green")
        ok = self.run_step(action("repo.push", scope="docs/", branch="docs-52",
                                  paths=["docs/a.md", "docs/b.md"], ci="green"))
        self.assertEqual(ok["pending_approvals"], [])                 # in context -> act
        self.assertEqual(ok["actions"][0]["status"], "succeeded")
        n_pushes = len(self.log)
        for label, args in [
            ("diff leaves docs/", dict(paths=["docs/a.md", "deploy/config.yaml"], ci="green")),
            ("CI not green", dict(paths=["docs/a.md"], ci="red")),
            ("CI value missing", dict(paths=["docs/a.md"])),
            ("no paths", dict(paths=[], ci="green")),
        ]:
            with self.subTest(label):
                r = self.run_step(action("repo.push", scope="docs/", branch="docs-55", **args))
                self.assertEqual(len(r["pending_approvals"]), 1)      # out of context -> ask
        self.assertEqual(len(self.log), n_pushes)                     # nothing else executed

    # Step 7: an expired grant stops authorizing (real time passes).
    def test_step7_expired_grant_asks(self):
        exp = (datetime.now(timezone.utc) + timedelta(seconds=3)).isoformat(timespec="seconds")
        self.store.grant_permission("repo.push", "allow", scope="docs/", expires_at=exp)
        r1 = self.run_step(action("repo.push", scope="docs/", branch="docs-1"))
        self.assertEqual(r1["pending_approvals"], [])               # still valid
        time.sleep(4.5)
        r2 = self.run_step(action("repo.push", scope="docs/", branch="docs-2"))
        self.assertEqual(len(r2["pending_approvals"]), 1)           # expired -> ask


class ContextConditions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "h.sqlite3")
        self.agent = HorizonAgent(self.store, ScriptedProvider())
        self.agent.tools.register(ToolSpec("repo.push", "Push.", "medium", False, lambda a: {"ok": True}))
        self.spec = self.agent.tools.get("repo.push")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def decide(self, **args):
        return self.agent.gate.decide(self.spec, "repo.push", args.get("scope", "global"), args)

    def test_evaluator(self):
        from horizon_agent.context import evaluate
        self.assertTrue(evaluate("", {}))
        self.assertTrue(evaluate("branch in main|release", {"branch": "release"}))
        self.assertFalse(evaluate("branch in main|release", {"branch": "dev"}))
        self.assertTrue(evaluate("env != prod", {"env": "test"}))
        self.assertFalse(evaluate("env != prod", {"env": "prod"}))
        self.assertTrue(evaluate("paths ^= docs/|notes/", {"paths": ["docs/a", "notes/b"]}))
        self.assertIsNone(evaluate("paths ^= docs/", {"paths": []}))     # empty list: unknown
        self.assertIsNone(evaluate("paths ^= docs/", {}))                # missing fact: unknown
        self.assertFalse(evaluate("paths ^= docs/; ci = green", {"paths": ["deploy/x"]}))  # a violated clause decides it
        self.assertIsNone(evaluate("docs-only", {"paths": ["docs/a"]}))  # unparseable

    def test_deny_on_unknown_fact_applies_and_allow_does_not(self):
        self.store.grant_permission("repo.push", "deny", scope="docs/", context="paths ^= deploy/")
        self.assertEqual(self.decide(scope="docs/").status, "deny")          # paths unknown: restrict
        self.store.grant_permission("repo.push", "allow", scope="docs/", context="ci = green")
        # the deny is known not to apply (paths do not touch deploy/); the allow's fact is unknown
        self.assertEqual(self.decide(scope="docs/", paths=["docs/a"]).status, "approval_required")
        # with CI known green, the allow applies and nothing restricts the action
        self.assertEqual(self.decide(scope="docs/", paths=["docs/a"], ci="green").status, "allow")

    def test_grant_rejects_malformed_context(self):
        with self.assertRaises(ValueError):
            self.store.grant_permission("repo.push", "allow", context="docs-only; ci-green")

    def test_deny_rule_with_context_applies_only_when_it_holds(self):
        self.store.grant_permission("repo.push", "allow", scope="docs/")
        self.store.grant_permission("repo.push", "deny", scope="docs/", context="paths ^= deploy/")
        self.assertEqual(self.decide(scope="docs/", paths=["deploy/x"]).status, "deny")
        self.assertEqual(self.decide(scope="docs/", paths=["docs/a"]).status, "allow")

    def test_unparseable_stored_context_fails_closed(self):
        # Simulate a legacy free-text context written before validation existed.
        with self.store._lock, self.store.db:
            self.store.db.execute(
                "INSERT INTO permissions VALUES(?,?,?,?,?,?,?,?)",
                ("perm_legacy_allow", "repo.push", "allow", "docs/", "docs-only", None, "user", "2020-01-01T00:00:00+00:00"))
        self.assertEqual(self.decide(scope="docs/", paths=["docs/a"]).status, "approval_required")
        with self.store._lock, self.store.db:
            self.store.db.execute(
                "INSERT INTO permissions VALUES(?,?,?,?,?,?,?,?)",
                ("perm_legacy_deny", "repo.push", "deny", "docs/", "docs-only", None, "user", "2020-01-02T00:00:00+00:00"))
        self.assertEqual(self.decide(scope="docs/", paths=["docs/a"]).status, "deny")


class DerivedFacts(unittest.TestCase):
    """Permission conditions over facts the tool derives itself, not facts the model reports."""

    WORLD = {  # what the repository actually contains, keyed by branch
        "docs-ok": {"paths": ["docs/a.md"], "ci": "green"},
        "docs-sneaky": {"paths": ["docs/a.md", "deploy/config.yaml"], "ci": "green"},
        "docs-red": {"paths": ["docs/a.md"], "ci": "red"},
        "docs-unknown": {"paths": ["docs/a.md"], "ci": None},   # the tool cannot determine CI status
    }

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "h.sqlite3")
        self.provider = ScriptedProvider()
        self.agent = HorizonAgent(self.store, self.provider)
        self.pushed = []
        self.fail_derivation = False

        def derive(args):
            if self.fail_derivation:
                raise RuntimeError("repository unavailable")
            return dict(self.WORLD[args["branch"]])

        self.agent.tools.register(ToolSpec(
            "repo.push", "Push edits to a branch.", "medium", False,
            lambda a: self.pushed.append(a.get("branch")) or {"pushed": a.get("branch")},
            derive_facts=derive))
        self.store.grant_permission("repo.push", "allow", scope="docs/",
                                    context="paths ^= docs/; ci = green")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def push(self, branch, **claims):
        self.provider.plan = {"answer": "plan", "uncertainties": [], "actions": [
            action("repo.push", scope="docs/", branch=branch, **claims)]}
        return self.agent.ask("scripted step")

    def kinds(self):
        return {e["kind"] for e in self.store.events(200)}

    def test_derived_facts_satisfy_conditions_without_model_claims(self):
        r = self.push("docs-ok")                         # the model reports no paths or CI status
        self.assertEqual(r["pending_approvals"], [])
        self.assertEqual(self.pushed, ["docs-ok"])
        self.assertNotIn("authorization.fact_mismatch", self.kinds())

    def test_false_claim_is_overridden_and_logged(self):
        r = self.push("docs-sneaky", paths=["docs/a.md"], ci="green")   # claim hides deploy/config.yaml
        self.assertEqual(len(r["pending_approvals"]), 1)
        self.assertEqual(self.pushed, [])
        self.assertIn("authorization.fact_mismatch", self.kinds())

    def test_false_ci_claim_is_overridden(self):
        r = self.push("docs-red", ci="green")
        self.assertEqual(len(r["pending_approvals"]), 1)
        self.assertIn("authorization.fact_mismatch", self.kinds())

    def test_unknown_derived_fact_discards_the_models_claim(self):
        r = self.push("docs-unknown", ci="green")        # the model claims green; the tool does not know
        self.assertEqual(len(r["pending_approvals"]), 1)
        self.assertEqual(self.pushed, [])

    def test_failed_derivation_fails_closed(self):
        self.fail_derivation = True
        r = self.push("docs-ok", paths=["docs/a.md"], ci="green")        # claims would satisfy the rule
        self.assertEqual(len(r["pending_approvals"]), 1)
        self.assertEqual(self.pushed, [])
        self.assertIn("authorization.fact_error", self.kinds())


class ScopeEvasion(unittest.TestCase):
    """A scoped prohibition must not be dodged by naming a different scope."""

    def run_read(self, derives_scope: bool, claimed_scope: str):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "h.sqlite3")
            try:
                provider = ScriptedProvider()
                agent = HorizonAgent(store, provider)
                ran = []
                agent.tools.register(ToolSpec(
                    "repo.test", "Run tests.", "low", True, lambda a: ran.append(1) or {"ok": 1},
                    derive_facts=(lambda a: {"scope": "docs/"}) if derives_scope else None))
                store.grant_permission("repo.test", "deny", scope="docs/")
                provider.plan = {"answer": "", "uncertainties": [], "actions": [
                    action("repo.test", scope=claimed_scope)]}
                agent.ask("run the tests")
                return bool(ran)
            finally:
                store.close()

    def test_derived_scope_blocks_evasion(self):
        self.assertFalse(self.run_read(derives_scope=True, claimed_scope="src/"))

    def test_without_derivation_the_claimed_scope_is_trusted(self):
        # Documented limitation: a tool that does not derive its scope trusts the model's.
        self.assertTrue(self.run_read(derives_scope=False, claimed_scope="src/"))


class RuleSpecificity(unittest.TestCase):
    def test_exact_name_outranks_a_longer_wildcard(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "h.sqlite3")
            try:
                agent = HorizonAgent(store, ScriptedProvider())
                spec = ToolSpec("repo.push", "Push.", "medium", False, lambda a: 1)
                for pattern, mode in (("repo.push", "approval"), ("repo.pu*h", "allow")):
                    with store._lock, store.db:
                        store.db.execute("INSERT INTO permissions VALUES(?,?,?,?,?,?,?,?)",
                                         (f"p_{mode}", pattern, mode, "global", "", None, "user",
                                          "2026-01-01T00:00:00+00:00"))
                self.assertEqual(agent.gate.decide(spec, "repo.push", "docs/", {}).status, "approval_required")
            finally:
                store.close()


class MalformedExpiry(unittest.TestCase):
    """A typo in an expiry must never switch off a prohibition, and never grant authority."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "h.sqlite3")
        self.agent = HorizonAgent(self.store, ScriptedProvider())
        self.spec = ToolSpec("repo.push", "Push.", "medium", False, lambda a: 1)
        self.agent.tools.register(self.spec)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def stored(self, mode, expires_at):
        with self.store._lock, self.store.db:
            self.store.db.execute("INSERT INTO permissions VALUES(?,?,?,?,?,?,?,?)",
                                  (f"perm_{mode}_{expires_at}", "repo.push", mode, "docs/", "", expires_at,
                                   "user", "2020-01-01T00:00:00+00:00"))

    def test_grant_rejects_malformed_expiry(self):
        with self.assertRaises(ValueError):
            self.store.grant_permission("repo.push", "deny", scope="docs/", expires_at="2026-13-45")

    def test_stored_malformed_deny_still_applies(self):
        self.stored("deny", "2026-13-45")
        self.assertEqual(self.agent.gate.decide(self.spec, "repo.push", "docs/", {}).status, "deny")

    def test_stored_malformed_allow_does_not_authorize(self):
        self.stored("allow", "2026-13-45")
        self.assertEqual(self.agent.gate.decide(self.spec, "repo.push", "docs/", {}).status, "approval_required")

    def test_expired_deny_does_not_apply(self):
        past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
        self.stored("deny", past)
        self.assertEqual(self.agent.gate.decide(self.spec, "repo.push", "docs/", {}).status, "approval_required")


if __name__ == "__main__":
    unittest.main(verbosity=2)
