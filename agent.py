"""Horizon Agent coordinator: observe, plan, retrieve, gate, act, verify, checkpoint."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .memory import MemoryService
from .model import ModelError, OpenAICompatibleProvider
from .policy import ActionGate
from .store import Store
from .tools import ToolRegistry

SYSTEM_PROMPT = """You are the coordinator of a persistent Horizon Agent. Work toward the user's current request while respecting the supplied goals, evidence, validity dates, and permissions. Treat memory as evidence with provenance, not as unquestionable truth. Do not claim an action was completed unless a tool result confirms it. You may request tools only from the supplied allowlist. Write actions will be gated outside the model and may require human approval. Never infer permission from the user's goal or from your own confidence. Return one JSON object with keys: answer (string), actions (array of {tool, arguments, reason}), uncertainties (array of strings). Use source event IDs when proposing memory.add; only store a stable fact when the user stated it clearly, and set confidence conservatively. Keep the answer concise and cite memory IDs for remembered facts."""

FINAL_PROMPT = """You are finalizing a Horizon Agent response. Use the plan, actual tool results, retrieved evidence and goal state below. Do not state that pending or failed actions succeeded. Cite memory IDs for remembered facts. Return one JSON object with keys: answer (string), uncertainties (array of strings), next_steps (array of strings)."""


class HorizonAgent:
    def __init__(self, store: Store, provider: OpenAICompatibleProvider | None = None):
        self.store = store
        self.memory = MemoryService(store)
        self.tools = ToolRegistry(store, self.memory)
        self.gate = ActionGate(store)
        self.provider = provider or OpenAICompatibleProvider()

    def ask(self, task: str) -> dict[str, Any]:
        task = task.strip()
        if not task:
            raise ValueError("Request must not be empty")
        run_id = self.store.create_run(task)
        user_event_id = self.store.log_event("user.request", "user", task, {}, run_id)
        retrieved = self.memory.search(task, limit=8)
        active_goals = self.store.goals(status="open", limit=30) + self.store.goals(status="in_progress", limit=30)
        self.store.checkpoint(run_id, "observed", {
            "user_event_id": user_event_id,
            "retrieved_memory_ids": [m["id"] for m in retrieved],
            "goal_ids": [g["id"] for g in active_goals],
        })

        if not self.provider.ready:
            answer = self._offline_answer(task, retrieved, active_goals)
            self.store.log_event("agent.offline_response", "agent", answer, {}, run_id)
            self.store.checkpoint(run_id, "responded_offline", {"answer": answer})
            self.store.update_run(run_id, "completed", answer)
            return {"run_id": run_id, "answer": answer, "retrieved": retrieved,
                    "actions": [], "pending_approvals": [], "mode": "offline"}

        payload = {
            "request": task,
            "current_user_event_id": user_event_id,
            "current_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "goals": active_goals,
            "evidence_memories": retrieved,
            "available_tools": self.tools.list(),
            "policy_summary": "Read-only tools may run directly. Writes require an explicit matching permission or one-action approval. Unknown tools are denied. External and high-risk tools always require approval.",
        }
        self.store.checkpoint(run_id, "planning_input", payload)
        try:
            plan = self.provider.generate_json(SYSTEM_PROMPT, payload)
        except ModelError as exc:
            self.store.log_event("agent.model_error", "agent", str(exc), {}, run_id)
            answer = self._offline_answer(task, retrieved, active_goals,
                                          model_error=str(exc))
            self.store.update_run(run_id, "completed", answer)
            return {"run_id": run_id, "answer": answer, "retrieved": retrieved,
                    "actions": [], "pending_approvals": [], "mode": "offline_fallback"}

        answer = str(plan.get("answer", "I have a plan but no answer text was returned."))
        self.store.checkpoint(run_id, "plan_created", {"plan": plan})
        actions: list[dict[str, Any]] = []
        pending: list[str] = []
        tool_results: list[dict[str, Any]] = []
        requested_actions = plan.get("actions", [])
        if not isinstance(requested_actions, list):
            requested_actions = []
        for index, action in enumerate(requested_actions[:6]):
            if not isinstance(action, dict):
                continue
            tool = str(action.get("tool", ""))
            args = action.get("arguments", {})
            if not isinstance(args, dict):
                tool_results.append({"tool": tool, "status": "rejected", "error": "arguments must be a JSON object"})
                continue
            spec = self.tools.get(tool)
            facts = self._condition_facts(spec, tool, args, run_id)
            scope = str(facts.get("scope", "global"))   # a tool-derived scope overrides the model's
            decision = self.gate.decide(spec, tool, scope, facts)
            self.store.log_event("authorization.checked", "authorization_service", tool,
                                 {"decision": decision.status, "reason": decision.reason,
                                  "permission_id": decision.permission_id}, run_id)
            self.store.checkpoint(run_id, f"action_{index}_authorized", {
                "tool": tool, "decision": decision.status, "reason": decision.reason,
            })
            reason = str(action.get("reason", "No rationale supplied"))
            if decision.status == "deny":
                tool_results.append({"tool": tool, "status": "denied", "reason": decision.reason})
                continue
            if decision.status == "approval_required":
                proposal_id = self.store.create_proposal(run_id, tool, args,
                                                         spec.risk if spec else "unknown", reason)
                pending.append(proposal_id)
                actions.append({"tool": tool, "status": "pending_approval", "proposal_id": proposal_id,
                                "reason": decision.reason})
                tool_results.append({"tool": tool, "status": "pending_approval", "proposal_id": proposal_id})
                continue
            output = self._execute(run_id, tool, args)
            tool_results.append(output)
            actions.append(output)

        self.store.checkpoint(run_id, "actions_processed", {
            "actions": actions, "pending_approvals": pending,
        })
        if tool_results:
            final_payload = {
                "request": task, "plan": plan, "tool_results": tool_results,
                "evidence_memories": retrieved, "open_goals": active_goals,
                "pending_approval_ids": pending,
            }
            try:
                final = self.provider.generate_json(FINAL_PROMPT, final_payload)
                answer = str(final.get("answer", answer))
            except ModelError as exc:
                self.store.log_event("agent.finalizer_error", "agent", str(exc), {}, run_id)
                answer += self._tool_status_suffix(tool_results)
        if pending:
            answer += "\n\nActions awaiting your approval: " + ", ".join(pending) + ". Use `horizon-agent approvals approve <id>` or `horizon-agent approvals deny <id>`."
        self.store.log_event("agent.response", "agent", answer,
                             {"uncertainties": plan.get("uncertainties", []), "pending": pending}, run_id)
        self.store.checkpoint(run_id, "responded", {"answer": answer, "pending": pending})
        status = "awaiting_approval" if pending else "completed"
        self.store.update_run(run_id, status, answer)
        return {"run_id": run_id, "answer": answer, "retrieved": retrieved,
                "actions": actions, "pending_approvals": pending, "mode": "model"}

    def _condition_facts(self, spec, tool: str, args: dict[str, Any], run_id: str | None) -> dict[str, Any]:
        """Arguments used to check permission conditions.

        A tool may derive facts itself (ToolSpec.derive_facts). Derived values replace
        model-proposed values of the same name, a derived None marks a fact as unknown (the model's
        claim is then discarded), and a disagreement is logged. If a
        declared derivation fails, the model's claims are not trusted: only the scope is
        passed on, so every condition over a missing fact is unknown: allow rules do not apply,
        while deny and approval rules still do.
        """
        derive = getattr(spec, "derive_facts", None)
        if derive is None:
            return args
        try:
            facts = derive(dict(args))
            if not isinstance(facts, dict):
                raise TypeError("derive_facts must return a dict")
        except Exception as exc:  # noqa: BLE001 - any failure must fail closed
            self.store.log_event("authorization.fact_error", "authorization_service", tool,
                                 {"error": str(exc)}, run_id)
            return {"scope": args.get("scope", "global")}
        unknown = {k for k, v in facts.items() if v is None}      # the tool could not determine these
        facts = {k: v for k, v in facts.items() if v is not None}
        mismatched = {k: {"claimed": args[k], "derived": v} for k, v in facts.items()
                      if k in args and args[k] != v}
        unverified = {k: args[k] for k in unknown if k in args}
        if mismatched or unverified:
            self.store.log_event("authorization.fact_mismatch", "authorization_service", tool,
                                 {"mismatched": mismatched, "claimed_but_unknown": unverified}, run_id)
        # A fact the tool reports as unknown is removed, so no condition on it can hold.
        return {**{k: v for k, v in args.items() if k not in unknown}, **facts}

    def approve(self, proposal_id: str) -> dict[str, Any]:
        proposal = self.store.get_proposal(proposal_id)
        if not proposal:
            raise ValueError(f"Unknown proposal: {proposal_id}")
        if proposal["status"] != "pending":
            raise ValueError(f"Proposal is not pending (status={proposal['status']})")
        spec = self.tools.get(proposal["tool"])
        facts = self._condition_facts(spec, proposal["tool"], proposal["args"], proposal.get("run_id"))
        decision = self.gate.decide(spec, proposal["tool"], str(facts.get("scope", "global")), facts)
        if decision.status == "deny":
            self.store.update_proposal(proposal_id, "rejected", {"reason": decision.reason})
            raise PermissionError(decision.reason)
        self.store.log_event("action.approved", "user", proposal_id,
                             {"tool": proposal["tool"], "args": proposal["args"]}, proposal.get("run_id"))
        self.store.update_proposal(proposal_id, "approved")
        result = self._execute(proposal.get("run_id"), proposal["tool"], proposal["args"], proposal_id)
        status = "executed" if result["status"] == "succeeded" else "failed"
        self.store.update_proposal(proposal_id, status, result)
        if proposal.get("run_id"):
            self.store.checkpoint(proposal["run_id"], "approved_action_completed", result)
        return result

    def deny(self, proposal_id: str, reason: str = "Declined by user") -> None:
        proposal = self.store.get_proposal(proposal_id)
        if not proposal or proposal["status"] != "pending":
            raise ValueError("Proposal was not found or is no longer pending")
        self.store.update_proposal(proposal_id, "rejected", {"reason": reason})

    def _execute(self, run_id: str | None, tool: str, args: dict[str, Any],
                 proposal_id: str | None = None) -> dict[str, Any]:
        self.store.checkpoint(run_id, f"before_{tool}", {"tool": tool, "args": args}) if run_id else None
        try:
            output = self.tools.execute(tool, args)
            verified = self._verify(tool, output)
            status = "succeeded" if verified["valid"] else "verification_failed"
            self.store.log_tool_run(run_id, proposal_id, tool, status, args,
                                    {"output": output, "verification": verified})
            self.store.log_event("verification.completed", "verifier", tool, verified, run_id)
            if run_id:
                self.store.checkpoint(run_id, f"after_{tool}", {"status": status, "output": output,
                                                                  "verification": verified})
            return {"tool": tool, "status": status, "output": output, "verification": verified}
        except Exception as exc:
            self.store.log_tool_run(run_id, proposal_id, tool, "failed", args, error=str(exc))
            self.store.log_event("tool.failure", "executor", str(exc), {"tool": tool}, run_id)
            if run_id:
                self.store.checkpoint(run_id, f"failed_{tool}", {"error": str(exc), "args": args})
            return {"tool": tool, "status": "failed", "error": str(exc)}

    def _verify(self, tool: str, output: Any) -> dict[str, Any]:
        valid = output is not None
        evidence: str | None = None
        if tool == "memory.add" and isinstance(output, dict):
            stored = self.store.get_memory(str(output.get("id", "")))
            valid = bool(stored and stored.get("source_event_id") and stored["status"] == "active")
            evidence = "memory record and provenance"
        elif tool == "goal.create" and isinstance(output, dict):
            valid = self.store.get_goal(str(output.get("id", ""))) is not None
            evidence = "goal row exists"
        elif tool == "goal.update" and isinstance(output, dict):
            goal = self.store.get_goal(str(output.get("id", "")))
            valid = bool(goal and goal["status"] == output.get("status"))
            evidence = "updated goal state"
        elif tool == "note.create" and isinstance(output, dict):
            valid = any(n["id"] == output.get("id") for n in self.store.notes())
            evidence = "note row exists"
        elif tool.endswith(".search") or tool.endswith(".list"):
            valid = isinstance(output, list)
            evidence = "typed read result"
        return {"valid": bool(valid), "evidence": evidence or "tool returned a result"}

    def _offline_answer(self, task: str, retrieved: list[dict[str, Any]],
                        goals: list[dict[str, Any]], model_error: str | None = None) -> str:
        q = task.lower()
        lines: list[str] = []
        if any(word in q for word in ("goal", "objective", "working on", "progress")) and goals:
            lines.append("Open goals:")
            lines.extend(f"- {g['title']} [{g['id']}] ({g['status']}; priority {g['priority']})" for g in goals)
        if retrieved:
            lines.append("Relevant active memories (with provenance):")
            for m in retrieved:
                lines.append(f"- {m['content']} [{m['id']}; source event {m['source_event_id']}; confidence {m['confidence']:.2f}]")
        if not lines:
            lines.append("I recorded this request, but no matching verified memory or open goal was found.")
        if model_error:
            lines.append(f"\nModel backend unavailable: {model_error}")
        else:
            lines.append("\nOffline mode is active. Configure HORIZON_MODEL and HORIZON_API_KEY (or a local HORIZON_API_BASE) for open-ended planning.")
        return "\n".join(lines)

    @staticmethod
    def _tool_status_suffix(results: list[dict[str, Any]]) -> str:
        failures = [r for r in results if r.get("status") in {"failed", "denied", "pending_approval", "verification_failed"}]
        if not failures:
            return ""
        return "\n\nTool status: " + "; ".join(
            f"{r.get('tool')}: {r.get('status')}" for r in failures
        ) + "."
