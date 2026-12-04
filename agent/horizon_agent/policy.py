"""Authorization gate independent of model confidence or self-reported risk."""
from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .context import evaluate as evaluate_context
from .store import Store
from .tools import ToolSpec


@dataclass(frozen=True)
class Decision:
    status: str  # allow, approval_required, deny
    reason: str
    permission_id: str | None = None


def _expiry_state(expires_at: str | None) -> str:
    """'live', 'expired', or 'invalid'. An invalid timestamp is never silently live or expired."""
    if not expires_at:
        return "live"
    try:
        dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    except ValueError:
        return "invalid"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return "live" if dt > datetime.now(timezone.utc) else "expired"


def _applies_in_time(mode: str, expires_at: str | None) -> bool:
    """Expired rules never apply. A malformed expiry applies only to restrictions (deny, approval),
    so a typo can never switch off a prohibition; it never grants authority (allow)."""
    state = _expiry_state(expires_at)
    if state == "live":
        return True
    if state == "invalid":
        return mode in {"deny", "approval"}
    return False


def _specificity(pattern: str) -> tuple[bool, int]:
    """Exact tool names outrank wildcard patterns; among wildcards, more literal characters win."""
    wild = sum(pattern.count(c) for c in "*?[")
    return (wild == 0, len(pattern) - wild)


class ActionGate:
    """Default-deny for unknown tools, default-approval for writes. A permission applies only
    when its tool pattern, scope, expiry, and context condition all match."""

    def __init__(self, store: Store):
        self.store = store

    def decide(self, spec: ToolSpec | None, tool: str, scope: str = "global",
               args: dict[str, Any] | None = None) -> Decision:
        if spec is None:
            return Decision("deny", "Tool is not registered in the allowlist")
        matches: list[dict[str, Any]] = []
        for p in self.store.permissions():
            if not _applies_in_time(p["mode"], p["expires_at"]):
                continue
            if p["scope"] not in {"global", scope}:
                continue
            if not fnmatch.fnmatchcase(tool, p["pattern"]):
                continue
            # Context conditions are evaluated against the action's own arguments.
            # Allow rules need the condition to hold (fail closed). A deny or approval
            # rule whose condition cannot be parsed still applies, so a malformed
            # restriction is never silently dropped.
            holds = evaluate_context(p.get("context"), args)
            if holds is True or (holds is None and p["mode"] in {"deny", "approval"}):
                matches.append(p)
        # Most specific scope, then most specific pattern (exact name over wildcard, then more
        # literal characters), then newest rule. Exact ties fall to the most restrictive mode,
        # so equally specific rules never resolve by row order.
        mode_rank = {"deny": 2, "approval": 1, "allow": 0}
        matches.sort(key=lambda p: (p["scope"] == scope, _specificity(p["pattern"]), p["created_at"],
                                    mode_rank.get(p["mode"], 2)), reverse=True)
        permission = matches[0] if matches else None
        if permission and permission["mode"] == "deny":
            return Decision("deny", "A matching user policy denies this action", permission["id"])
        if spec.external:
            return Decision("approval_required", "External actions always require explicit per-action approval",
                            permission["id"] if permission else None)
        if spec.risk == "high":
            return Decision("approval_required", "High-impact actions always require per-action approval",
                            permission["id"] if permission else None)
        if spec.read_only:
            return Decision("allow", "Registered read-only tool", permission["id"] if permission else None)
        if permission and permission["mode"] == "allow":
            return Decision("allow", "User granted a matching bounded permission", permission["id"])
        if permission and permission["mode"] == "approval":
            return Decision("approval_required", "User policy requires approval", permission["id"])
        return Decision("approval_required", "Writes require approval unless the user grants a matching permission")

