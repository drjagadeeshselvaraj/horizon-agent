"""Permission context conditions: a small, deterministic, fail-closed condition language.

A permission's ``context`` is a semicolon-separated list of clauses that must ALL hold
for the permission to apply to a proposed action. Clauses are checked against the
action's own arguments (the same dictionary the tool will execute with):

    key = value          the argument equals value
    key != value         the argument differs from value
    key ^= p1|p2         the argument starts with one of the prefixes
    key in a|b|c        the argument equals one of the listed values

If the argument is a list, EVERY element must satisfy the clause, and an empty list
never does. An empty context means "no condition".

Three-valued semantics (see ``evaluate``): a violated clause makes the condition false; a
missing or empty fact, or a context that cannot be parsed, makes it unknown. Only a condition
that is true can authorize; an unknown condition restricts (deny, approval) but never grants.

Trust note: the arguments are proposed by the planning model, so a clause such as
``ci = green`` is only as trustworthy as whoever supplies that argument. Clauses over
facts that matter should be backed by values the tool derives itself, or re-checked by
the verifier after execution.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_KEY = r"[A-Za-z_][A-Za-z0-9_.]*"
_IN = re.compile(rf"^({_KEY})\s+in\s+(.+)$")
_OP = re.compile(rf"^({_KEY})\s*(\^=|!=|=)\s*(.+)$")


@dataclass(frozen=True)
class Clause:
    key: str
    op: str            # "=", "!=", "^=", or "in"
    values: tuple[str, ...]


def parse_context(text: str | None) -> list[Clause]:
    """Parse a context string. Raises ValueError on any malformed clause."""
    clauses: list[Clause] = []
    for part in (text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        m = _IN.match(part)
        if m:
            values = tuple(v.strip() for v in m.group(2).split("|"))
            op, key = "in", m.group(1)
        else:
            m = _OP.match(part)
            if not m:
                raise ValueError(f"Unrecognized context clause: {part!r}")
            key, op = m.group(1), m.group(2)
            raw = m.group(3).strip()
            values = tuple(v.strip() for v in raw.split("|")) if op == "^=" else (raw,)
        if not values or any(not v for v in values):
            raise ValueError(f"Empty value in context clause: {part!r}")
        clauses.append(Clause(key, op, values))
    return clauses


def _holds(clause: Clause, item: str) -> bool:
    if clause.op == "=":
        return item == clause.values[0]
    if clause.op == "!=":
        return item != clause.values[0]
    if clause.op == "^=":
        return any(item.startswith(v) for v in clause.values)
    return item in clause.values  # "in"


def evaluate(text: str | None, args: dict | None) -> bool | None:
    """Three-valued check of a context condition against an action's facts.

    True    every clause holds.
    False   some clause is definitely violated.
    None    unknown: the condition cannot be parsed, or a fact it needs is missing or empty.

    An allow rule authorizes only when the result is True. A deny or approval rule applies
    when the result is True or None, so a condition that cannot be checked restricts rather
    than being silently skipped (fail closed).
    """
    try:
        clauses = parse_context(text)
    except ValueError:
        return None
    args = args or {}
    unknown = False
    for clause in clauses:
        if clause.key not in args:
            unknown = True
            continue
        actual = args[clause.key]
        items = list(actual) if isinstance(actual, (list, tuple)) else [actual]
        if not items:
            unknown = True
            continue
        if not all(_holds(clause, str(i)) for i in items):
            return False
    return None if unknown else True
