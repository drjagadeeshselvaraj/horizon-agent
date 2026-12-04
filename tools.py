"""Small allowlisted tool registry; external integrations must be registered explicitly."""
from __future__ import annotations

import ast
import operator
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from .memory import MemoryService
from .store import Store


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    risk: str
    read_only: bool
    handler: Callable[[dict[str, Any]], Any]
    external: bool = False
    # Optional: derive facts about the proposed action from the tool's own view of the
    # world (for example the real changed paths of a branch). Derived values override
    # same-named arguments proposed by the model when permission conditions are checked.
    derive_facts: Callable[[dict[str, Any]], dict[str, Any]] | None = None


class ToolRegistry:
    def __init__(self, store: Store, memory: MemoryService):
        self.store = store
        self.memory = memory
        self._tools: dict[str, ToolSpec] = {}
        self._register_builtins()

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"Tool already registered: {spec.name}")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def list(self) -> list[dict[str, Any]]:
        return [{"name": t.name, "description": t.description, "risk": t.risk,
                 "read_only": t.read_only, "external": t.external}
                for t in self._tools.values()]

    def execute(self, name: str, args: dict[str, Any]) -> Any:
        spec = self.get(name)
        if not spec:
            raise ValueError(f"Tool is not allowlisted: {name}")
        if not isinstance(args, dict):
            raise ValueError("Tool arguments must be a JSON object")
        return spec.handler(args)

    def _register_builtins(self) -> None:
        self.register(ToolSpec("memory.search", "Search active, time-valid memories.", "low", True,
                               lambda a: self.memory.search(str(a.get("query", "")),
                                                            int(a.get("limit", 6)), a.get("scope"))))
        self.register(ToolSpec("goal.list", "List persistent goals.", "low", True,
                               lambda a: self.store.goals(a.get("status"), int(a.get("limit", 100)))))
        self.register(ToolSpec("time.now", "Return the current UTC timestamp.", "low", True,
                               lambda _a: {"utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}))
        self.register(ToolSpec("math.calculate", "Evaluate a basic arithmetic expression without code execution.", "low", True,
                               lambda a: {"expression": str(a.get("expression", "")),
                                          "result": safe_calculate(str(a.get("expression", "")))}))
        self.register(ToolSpec("memory.add", "Propose a sourced memory item.", "medium", False,
                               self._memory_add))
        self.register(ToolSpec("memory.invalidate", "Mark a memory as disputed or expired.", "medium", False,
                               self._memory_invalidate))
        self.register(ToolSpec("goal.create", "Create a persistent goal.", "medium", False,
                               self._goal_create))
        self.register(ToolSpec("goal.update", "Update a persistent goal.", "medium", False,
                               self._goal_update))
        self.register(ToolSpec("note.create", "Create a local note with provenance.", "medium", False,
                               self._note_create))

    def _memory_add(self, args: dict[str, Any]) -> dict[str, Any]:
        source_event_id = args.get("source_event_id")
        if not source_event_id:
            raise ValueError("memory.add requires source_event_id for provenance")
        return self.memory.remember(
            str(args.get("content", "")), source=str(args.get("source", "conversation")),
            scope=str(args.get("scope", "global")),
            confidence=float(args.get("confidence", 0.75)),
            valid_until=args.get("valid_until"), tags=list(args.get("tags", [])),
            source_event_id=str(source_event_id), supersedes_id=args.get("supersedes_id"),
        )

    def _memory_invalidate(self, args: dict[str, Any]) -> dict[str, Any]:
        mid = str(args.get("memory_id", ""))
        disputed = bool(args.get("disputed", False))
        self.memory.invalidate(mid, str(args.get("reason", "")), disputed)
        return {"memory_id": mid, "status": "disputed" if disputed else "expired"}

    def _goal_create(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.store.create_goal(
            str(args.get("title", "")), str(args.get("description", "")),
            str(args.get("success_criteria", "")), int(args.get("priority", 3)),
            args.get("due_at"),
        )

    def _goal_update(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.store.update_goal(
            str(args.get("goal_id", "")), status=args.get("status"),
            description=args.get("description"), success_criteria=args.get("success_criteria"),
            priority=args.get("priority"), due_at=args.get("due_at"),
        )

    def _note_create(self, args: dict[str, Any]) -> dict[str, Any]:
        title = str(args.get("title", "")).strip()
        content = str(args.get("content", "")).strip()
        if not title or not content:
            raise ValueError("note.create requires title and content")
        return self.store.create_note(title, content, args.get("source_event_id"))


OPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
UNARY: dict[type[ast.unaryop], Callable[[Any], Any]] = {
    ast.UAdd: operator.pos, ast.USub: operator.neg,
}


def safe_calculate(expression: str) -> int | float:
    """Arithmetic AST evaluator; no names, calls, attributes, or code execution."""
    if len(expression) > 200:
        raise ValueError("Expression is too long")
    tree = ast.parse(expression, mode="eval")

    def visit(node: ast.AST) -> int | float:
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 10:
                raise ValueError("Exponent is too large")
            result = OPS[type(node.op)](left, right)
            if abs(result) > 1e100:
                raise ValueError("Result is too large")
            return result
        if isinstance(node, ast.UnaryOp) and type(node.op) in UNARY:
            return UNARY[type(node.op)](visit(node.operand))
        raise ValueError("Only numeric constants and basic arithmetic are allowed")

    return visit(tree)
