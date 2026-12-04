"""Persistent SQLite event, memory, goal, permission, and action store."""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .context import parse_context


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def uid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def loads(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


class Store:
    """A small append-only event ledger plus queryable current state."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        if self.path != ":memory:":
            self.db.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

    def close(self) -> None:
        with self._lock:
            self.db.close()

    def _init_schema(self) -> None:
        with self._lock:
            self.db.executescript(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY, ts TEXT NOT NULL, kind TEXT NOT NULL,
                    actor TEXT NOT NULL, content TEXT NOT NULL, metadata_json TEXT NOT NULL,
                    run_id TEXT
                );
                CREATE INDEX IF NOT EXISTS events_ts_idx ON events(ts);
                CREATE INDEX IF NOT EXISTS events_run_idx ON events(run_id);
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY, content TEXT NOT NULL, scope TEXT NOT NULL,
                    source TEXT NOT NULL, source_event_id TEXT REFERENCES events(id),
                    confidence REAL NOT NULL, status TEXT NOT NULL,
                    created_at TEXT NOT NULL, valid_until TEXT,
                    supersedes_id TEXT REFERENCES memories(id), tags_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS memories_status_idx ON memories(status, valid_until);
                CREATE TABLE IF NOT EXISTS goals (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL,
                    success_criteria TEXT NOT NULL, status TEXT NOT NULL,
                    priority INTEGER NOT NULL, due_at TEXT, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS goals_status_idx ON goals(status, priority);
                CREATE TABLE IF NOT EXISTS permissions (
                    id TEXT PRIMARY KEY, pattern TEXT NOT NULL, mode TEXT NOT NULL,
                    scope TEXT NOT NULL, context TEXT NOT NULL, expires_at TEXT,
                    granted_by TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, task TEXT NOT NULL, status TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, summary TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS checkpoints (
                    id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
                    step TEXT NOT NULL, state_json TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS checkpoints_run_idx ON checkpoints(run_id, created_at);
                CREATE TABLE IF NOT EXISTS proposals (
                    id TEXT PRIMARY KEY, run_id TEXT REFERENCES runs(id), tool TEXT NOT NULL,
                    args_json TEXT NOT NULL, risk TEXT NOT NULL, reason TEXT NOT NULL,
                    status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    result_json TEXT
                );
                CREATE INDEX IF NOT EXISTS proposals_status_idx ON proposals(status, created_at);
                CREATE TABLE IF NOT EXISTS tool_runs (
                    id TEXT PRIMARY KEY, run_id TEXT REFERENCES runs(id), proposal_id TEXT,
                    tool TEXT NOT NULL, status TEXT NOT NULL, args_json TEXT NOT NULL,
                    output_json TEXT, error TEXT, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notes (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, content TEXT NOT NULL,
                    source_event_id TEXT REFERENCES events(id), created_at TEXT NOT NULL
                );
                PRAGMA user_version=1;
                """
            )

    def log_event(self, kind: str, actor: str, content: str,
                  metadata: dict[str, Any] | None = None, run_id: str | None = None) -> str:
        event_id, ts = uid("evt"), now_utc()
        with self._lock, self.db:
            self.db.execute(
                "INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                (event_id, ts, kind, actor, content, dumps(metadata or {}), run_id),
            )
        return event_id

    def events(self, limit: int = 50, run_id: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM events"
        params: list[Any] = []
        if run_id:
            query += " WHERE run_id=?"
            params.append(run_id)
        query += " ORDER BY ts DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self.db.execute(query, params).fetchall()
        return [{**dict(r), "metadata": loads(r["metadata_json"], {})} for r in rows]

    def add_memory(self, content: str, scope: str, source: str, confidence: float,
                   source_event_id: str | None = None, valid_until: str | None = None,
                   tags: list[str] | None = None, supersedes_id: str | None = None) -> dict[str, Any]:
        if not content.strip():
            raise ValueError("Memory content must not be empty")
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("Confidence must be between 0 and 1")
        memory_id, ts = uid("mem"), now_utc()
        event_id = self.log_event("memory.added", "user_or_agent", content,
                                  {"memory_id": memory_id, "scope": scope,
                                   "source": source, "confidence": confidence})
        with self._lock, self.db:
            if source_event_id:
                exists = self.db.execute("SELECT 1 FROM events WHERE id=?", (source_event_id,)).fetchone()
                if not exists:
                    raise ValueError(f"Unknown source event: {source_event_id}")
            if supersedes_id:
                old = self.db.execute("SELECT id FROM memories WHERE id=?", (supersedes_id,)).fetchone()
                if not old:
                    raise ValueError(f"Unknown memory to supersede: {supersedes_id}")
                self.db.execute("UPDATE memories SET status='superseded' WHERE id=?", (supersedes_id,))
                self.log_event("memory.superseded", "agent", supersedes_id,
                               {"by": memory_id})
            self.db.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (memory_id, content.strip(), scope, source, source_event_id or event_id,
                 confidence, "active", ts, valid_until, supersedes_id, dumps(tags or [])),
            )
            self.log_event("memory.provenance", "agent", memory_id,
                           {"source_event_id": source_event_id or event_id, "source": source})
        return self.get_memory(memory_id) or {}

    def get_memory(self, memory_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.db.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
        if not row:
            return None
        data = dict(row)
        data["tags"] = loads(data.pop("tags_json"), [])
        return data

    def memories(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        now = now_utc()
        sql = "SELECT * FROM memories"
        if not include_inactive:
            sql += " WHERE status='active' AND (valid_until IS NULL OR valid_until>?)"
            params: tuple[Any, ...] = (now,)
        else:
            params = ()
        sql += " ORDER BY created_at DESC"
        with self._lock:
            rows = self.db.execute(sql, params).fetchall()
        result = []
        for row in rows:
            data = dict(row)
            data["tags"] = loads(data.pop("tags_json"), [])
            result.append(data)
        return result

    def set_memory_status(self, memory_id: str, status: str, reason: str = "") -> None:
        if status not in {"active", "disputed", "expired", "superseded"}:
            raise ValueError("Invalid memory status")
        with self._lock, self.db:
            cur = self.db.execute("UPDATE memories SET status=? WHERE id=?", (status, memory_id))
            if not cur.rowcount:
                raise ValueError(f"Unknown memory: {memory_id}")
            self.log_event(f"memory.{status}", "user", memory_id, {"reason": reason})

    def create_goal(self, title: str, description: str = "", success_criteria: str = "",
                    priority: int = 3, due_at: str | None = None) -> dict[str, Any]:
        goal_id, ts = uid("goal"), now_utc()
        if not title.strip():
            raise ValueError("Goal title must not be empty")
        priority = max(1, min(int(priority), 5))
        with self._lock, self.db:
            self.db.execute(
                "INSERT INTO goals VALUES(?,?,?,?,?,?,?,?,?)",
                (goal_id, title.strip(), description.strip(), success_criteria.strip(),
                 "open", priority, due_at, ts, ts),
            )
            self.log_event("goal.created", "user", title,
                           {"goal_id": goal_id, "priority": priority, "due_at": due_at})
        return self.get_goal(goal_id) or {}

    def get_goal(self, goal_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.db.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
        return dict(row) if row else None

    def goals(self, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        sql = "SELECT * FROM goals"
        params: list[Any] = []
        if status:
            sql += " WHERE status=?"
            params.append(status)
        sql += " ORDER BY priority ASC, updated_at DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            return [dict(r) for r in self.db.execute(sql, params).fetchall()]

    def update_goal(self, goal_id: str, *, status: str | None = None,
                    description: str | None = None, success_criteria: str | None = None,
                    priority: int | None = None, due_at: str | None = None) -> dict[str, Any]:
        allowed = {"open", "in_progress", "blocked", "completed", "cancelled"}
        goal = self.get_goal(goal_id)
        if not goal:
            raise ValueError(f"Unknown goal: {goal_id}")
        if status and status not in allowed:
            raise ValueError(f"Status must be one of {sorted(allowed)}")
        values = {
            "status": status or goal["status"],
            "description": goal["description"] if description is None else description,
            "success_criteria": goal["success_criteria"] if success_criteria is None else success_criteria,
            "priority": goal["priority"] if priority is None else max(1, min(int(priority), 5)),
            "due_at": goal["due_at"] if due_at is None else due_at,
            "updated_at": now_utc(),
        }
        with self._lock, self.db:
            self.db.execute(
                "UPDATE goals SET status=?,description=?,success_criteria=?,priority=?,due_at=?,updated_at=? WHERE id=?",
                (*values.values(), goal_id),
            )
            self.log_event("goal.updated", "user", goal_id, values)
        return self.get_goal(goal_id) or {}

    def grant_permission(self, pattern: str, mode: str, scope: str = "global",
                         context: str = "", expires_at: str | None = None,
                         granted_by: str = "user") -> dict[str, Any]:
        if mode not in {"allow", "approval", "deny"}:
            raise ValueError("Mode must be allow, approval, or deny")
        parse_context(context)  # reject a malformed condition at grant time
        if expires_at:
            try:
                datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError(f"expires_at must be an ISO 8601 timestamp: {expires_at!r}") from exc
        permission_id, ts = uid("perm"), now_utc()
        with self._lock, self.db:
            self.db.execute("INSERT INTO permissions VALUES(?,?,?,?,?,?,?,?)",
                            (permission_id, pattern, mode, scope, context, expires_at, granted_by, ts))
            self.log_event("permission.granted", granted_by, pattern,
                           {"permission_id": permission_id, "mode": mode,
                            "scope": scope, "expires_at": expires_at})
        return {"id": permission_id, "pattern": pattern, "mode": mode,
                "scope": scope, "context": context, "expires_at": expires_at,
                "granted_by": granted_by, "created_at": ts}

    def permissions(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self.db.execute(
                "SELECT * FROM permissions ORDER BY created_at DESC").fetchall()]

    def create_run(self, task: str) -> str:
        run_id, ts = uid("run"), now_utc()
        with self._lock, self.db:
            self.db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?)",
                            (run_id, task, "running", ts, ts, ""))
            self.log_event("run.started", "agent", task, {}, run_id)
        return run_id

    def update_run(self, run_id: str, status: str, summary: str = "") -> None:
        with self._lock, self.db:
            self.db.execute("UPDATE runs SET status=?,updated_at=?,summary=? WHERE id=?",
                            (status, now_utc(), summary, run_id))
            self.log_event(f"run.{status}", "agent", summary, {}, run_id)

    def runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self.db.execute(
                "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]

    def checkpoint(self, run_id: str, step: str, state: dict[str, Any]) -> str:
        checkpoint_id = uid("cp")
        with self._lock, self.db:
            self.db.execute("INSERT INTO checkpoints VALUES(?,?,?,?,?)",
                            (checkpoint_id, run_id, step, dumps(state), now_utc()))
            self.log_event("run.checkpoint", "agent", step,
                           {"checkpoint_id": checkpoint_id, "state": state}, run_id)
        return checkpoint_id

    def checkpoints(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM checkpoints WHERE run_id=? ORDER BY created_at",
                                   (run_id,)).fetchall()
        return [{**dict(r), "state": loads(r["state_json"], {})} for r in rows]

    def create_proposal(self, run_id: str | None, tool: str, args: dict[str, Any],
                        risk: str, reason: str) -> str:
        proposal_id, ts = uid("act"), now_utc()
        with self._lock, self.db:
            self.db.execute("INSERT INTO proposals VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (proposal_id, run_id, tool, dumps(args), risk, reason,
                             "pending", ts, ts, None))
            self.log_event("action.proposed", "agent", tool,
                           {"proposal_id": proposal_id, "args": args,
                            "risk": risk, "reason": reason}, run_id)
        return proposal_id

    def get_proposal(self, proposal_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.db.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
        if not row:
            return None
        data = dict(row)
        data["args"] = loads(data.pop("args_json"), {})
        data["result"] = loads(data.pop("result_json"), None)
        return data

    def proposals(self, status: str | None = "pending") -> list[dict[str, Any]]:
        sql, params = "SELECT * FROM proposals", []
        if status:
            sql += " WHERE status=?"
            params.append(status)
        sql += " ORDER BY created_at"
        with self._lock:
            rows = self.db.execute(sql, params).fetchall()
        return [{**dict(r), "args": loads(r["args_json"], {}),
                 "result": loads(r["result_json"], None)} for r in rows]

    def update_proposal(self, proposal_id: str, status: str,
                        result: dict[str, Any] | None = None) -> None:
        with self._lock, self.db:
            self.db.execute("UPDATE proposals SET status=?,updated_at=?,result_json=? WHERE id=?",
                            (status, now_utc(), dumps(result) if result is not None else None, proposal_id))
            self.log_event(f"action.{status}", "user" if status in {"approved", "rejected"} else "agent",
                           proposal_id, {"result": result})

    def log_tool_run(self, run_id: str | None, proposal_id: str | None, tool: str,
                     status: str, args: dict[str, Any], output: Any = None,
                     error: str | None = None) -> str:
        tool_run_id = uid("tool")
        with self._lock, self.db:
            self.db.execute("INSERT INTO tool_runs VALUES(?,?,?,?,?,?,?,?,?)",
                            (tool_run_id, run_id, proposal_id, tool, status, dumps(args),
                             dumps(output) if output is not None else None, error, now_utc()))
            self.log_event(f"tool.{status}", "executor", tool,
                           {"tool_run_id": tool_run_id, "proposal_id": proposal_id,
                            "args": args, "output": output, "error": error}, run_id)
        return tool_run_id

    def create_note(self, title: str, content: str, source_event_id: str | None = None) -> dict[str, Any]:
        note_id, ts = uid("note"), now_utc()
        with self._lock, self.db:
            self.db.execute("INSERT INTO notes VALUES(?,?,?,?,?)",
                            (note_id, title, content, source_event_id, ts))
            self.log_event("note.created", "agent", title,
                           {"note_id": note_id, "source_event_id": source_event_id})
        return {"id": note_id, "title": title, "content": content, "created_at": ts}

    def notes(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self.db.execute(
                "SELECT * FROM notes ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
