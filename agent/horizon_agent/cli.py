"""Command-line interface for the local Horizon Agent."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from .agent import HorizonAgent
from .memory import MemoryService
from .store import Store


def default_db() -> Path:
    configured = os.getenv("HORIZON_DB")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".horizon_agent" / "horizon.sqlite3"


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="horizon-agent", description="Local persistent Horizon Agent")
    p.add_argument("--db", type=Path, default=default_db(), help="SQLite database path")
    sub = p.add_subparsers(dest="command", required=True)

    ask = sub.add_parser("ask", help="Run a task through the Horizon Agent")
    ask.add_argument("task", nargs="+", help="Request to the agent")

    mem = sub.add_parser("memory", help="Manage provenance-linked memory")
    ms = mem.add_subparsers(dest="memory_command", required=True)
    madd = ms.add_parser("add", help="Add a memory explicitly")
    madd.add_argument("content")
    madd.add_argument("--scope", default="global")
    madd.add_argument("--source", default="user-provided")
    madd.add_argument("--confidence", type=float, default=0.95)
    madd.add_argument("--valid-until")
    madd.add_argument("--tags", nargs="*", default=[])
    msearch = ms.add_parser("search", help="Search active memories")
    msearch.add_argument("query")
    msearch.add_argument("--limit", type=int, default=10)
    mlist = ms.add_parser("list", help="List stored memories")
    mlist.add_argument("--all", action="store_true", help="Include inactive and expired memories")
    minvalid = ms.add_parser("invalidate", help="Expire or dispute a memory")
    minvalid.add_argument("memory_id")
    minvalid.add_argument("reason")
    minvalid.add_argument("--disputed", action="store_true")

    goals = sub.add_parser("goals", help="Manage persistent goals")
    gs = goals.add_subparsers(dest="goal_command", required=True)
    gc = gs.add_parser("create", help="Create a goal")
    gc.add_argument("title")
    gc.add_argument("--description", default="")
    gc.add_argument("--criteria", default="")
    gc.add_argument("--priority", type=int, default=3, choices=range(1, 6))
    gl = gs.add_parser("list", help="List goals")
    gl.add_argument("--status", choices=["open", "in_progress", "blocked", "completed", "cancelled"])
    gu = gs.add_parser("update", help="Update a goal")
    gu.add_argument("goal_id")
    gu.add_argument("--status", choices=["open", "in_progress", "blocked", "completed", "cancelled"])
    gu.add_argument("--description")
    gu.add_argument("--criteria")
    gu.add_argument("--priority", type=int, choices=range(1, 6))

    approvals = sub.add_parser("approvals", help="Review pending write actions")
    aps = approvals.add_subparsers(dest="approval_command", required=True)
    aps.add_parser("list", help="List pending actions")
    approve = aps.add_parser("approve", help="Approve and execute a pending action")
    approve.add_argument("proposal_id")
    deny = aps.add_parser("deny", help="Reject a pending action")
    deny.add_argument("proposal_id")
    deny.add_argument("--reason", default="Declined by user")

    perm = sub.add_parser("permission", help="Set bounded tool permissions")
    ps = perm.add_subparsers(dest="permission_command", required=True)
    grant = ps.add_parser("grant", help="Grant an allow, approval, or deny rule")
    grant.add_argument("pattern", help="Tool name or glob, for example goal.*")
    grant.add_argument("mode", choices=["allow", "approval", "deny"])
    grant.add_argument("--scope", default="global")
    grant.add_argument("--context", default="",
                       help='Condition on the action\'s arguments, e.g. "paths ^= docs/; ci = green"')
    grant.add_argument("--expires-at", help="ISO 8601 timestamp, optional")
    ps.add_parser("list", help="List permission rules")

    for name, help_text in [("events", "Show audit events"), ("runs", "Show agent runs")]:
        item = sub.add_parser(name, help=help_text)
        item.add_argument("--limit", type=int, default=30)
    cps = sub.add_parser("checkpoints", help="Show checkpoints for a run")
    cps.add_argument("run_id")
    return p


def run(args: argparse.Namespace) -> int:
    store = Store(args.db)
    try:
        command = args.command
        if command == "ask":
            result = HorizonAgent(store).ask(" ".join(args.task))
            print(result["answer"])
            if result["actions"]:
                print("\nAction records:")
                _print(result["actions"])
            return 0
        if command == "memory":
            service = MemoryService(store)
            if args.memory_command == "add":
                _print(service.remember(args.content, source=args.source, scope=args.scope,
                                        confidence=args.confidence, valid_until=args.valid_until,
                                        tags=args.tags))
            elif args.memory_command == "search":
                _print(service.search(args.query, args.limit))
            elif args.memory_command == "list":
                _print(store.memories(include_inactive=args.all))
            else:
                service.invalidate(args.memory_id, args.reason, args.disputed)
                print(f"Updated {args.memory_id}")
            return 0
        if command == "goals":
            if args.goal_command == "create":
                _print(store.create_goal(args.title, args.description, args.criteria, args.priority))
            elif args.goal_command == "list":
                _print(store.goals(status=args.status))
            else:
                values = {"status": args.status, "description": args.description,
                          "success_criteria": args.criteria, "priority": args.priority}
                _print(store.update_goal(args.goal_id, **values))
            return 0
        if command == "approvals":
            agent = HorizonAgent(store)
            if args.approval_command == "list":
                _print(store.proposals("pending"))
            elif args.approval_command == "approve":
                _print(agent.approve(args.proposal_id))
            else:
                agent.deny(args.proposal_id, args.reason)
                print(f"Rejected {args.proposal_id}")
            return 0
        if command == "permission":
            if args.permission_command == "grant":
                _print(store.grant_permission(args.pattern, args.mode, args.scope,
                                              args.context, args.expires_at))
            else:
                _print(store.permissions())
            return 0
        if command == "events":
            _print(store.events(args.limit))
            return 0
        if command == "runs":
            _print(store.runs(args.limit))
            return 0
        if command == "checkpoints":
            _print(store.checkpoints(args.run_id))
            return 0
        raise ValueError(f"Unsupported command: {command}")
    finally:
        store.close()


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return run(args)
    except (ValueError, PermissionError, OSError) as exc:
        print(f"horizon-agent: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
