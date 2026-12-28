"""4-Way State Separation: Context Projection, Durable Task State, Scoped TTL Memory (SQLite FTS5), and SHA-256 Event History."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

import yaml


class TaskStateStore:
    """Coordinator-owned durable TASK_STATE.yaml tracking confirmed facts, rejected hypotheses, next steps, and unverified items."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {
                "version": 0,
                "phase": "investigate",
                "confirmed": [],
                "rejected": [],
                "next": [],
                "unverified": [],
            }
        return yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}

    def save(self, data: dict[str, Any], expected_version: int | None = None) -> dict[str, Any]:
        current = self.load()
        if expected_version is not None and current.get("version", 0) != expected_version:
            raise ValueError(f"Optimistic lock conflict: expected v{expected_version}, found v{current.get('version', 0)}.")
        data["version"] = int(current.get("version", 0)) + 1
        data["updated_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        return data

    def record_rejected_hypothesis(self, hypothesis: str, evidence: str) -> dict[str, Any]:
        st = self.load()
        st.setdefault("rejected", []).append({"hypothesis": hypothesis, "evidence": evidence})
        return self.save(st, expected_version=st.get("version", 0))


class MemoryStore:
    """Scoped SQLite FTS5 long-term memory with provenance, rule justification, and automatic TTL expiration."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scope TEXT NOT NULL,
                    content TEXT NOT NULL,
                    provenance TEXT NOT NULL,
                    justified_by TEXT DEFAULT '',
                    created_utc TEXT NOT NULL,
                    expires_utc TEXT
                )
                """
            )
            conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(content, content='memories', content_rowid='id')"
            )

    def add(
        self,
        content: str,
        scope: str,
        provenance: str,
        ttl_hours: float | None = None,
        justified_by: str = "",
    ) -> int:
        now = dt.datetime.now(dt.timezone.utc)
        expires = (now + dt.timedelta(hours=ttl_hours)).isoformat() if ttl_hours is not None else None
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO memories (scope, content, provenance, justified_by, created_utc, expires_utc) VALUES (?, ?, ?, ?, ?, ?)",
                (scope, content, provenance, justified_by, now.isoformat(), expires),
            )
            rowid = int(cur.lastrowid)
            conn.execute("INSERT INTO memories_fts (rowid, content) VALUES (?, ?)", (rowid, content))
            return rowid

    def query(self, search_text: str, scope: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            sql = """
                SELECT m.id, m.scope, m.content, m.provenance, m.justified_by, m.expires_utc
                FROM memories m
                JOIN memories_fts f ON m.id = f.rowid
                WHERE memories_fts MATCH ?
                  AND (m.expires_utc IS NULL OR m.expires_utc > ?)
            """
            params: list[Any] = [search_text, now_iso]
            if scope:
                sql += " AND m.scope = ?"
                params.append(scope)
            sql += " LIMIT ?"
            params.append(limit)
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]


class EventHistory:
    """Append-only SHA-256 hash-chained event history storing structured Tool Failure Envelopes and log_ref pointers."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _last_hash(self) -> str:
        if not self.path.is_file():
            return "GENESIS"
        lines = [ln for ln in self.path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        return str(json.loads(lines[-1])["entry_hash"]) if lines else "GENESIS"

    def record_envelope(
        self,
        status: str,
        step: str,
        reason: str,
        checks_executed: int = 0,
        log_ref: str = "",
    ) -> dict[str, Any]:
        valid = {"pass", "application_failure", "environment_failure", "policy_block"}
        if status not in valid:
            raise ValueError(f"status must be one of {sorted(valid)}")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = {
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "prev_hash": self._last_hash(),
            "envelope": {
                "status": status,
                "step": step,
                "reason": reason,
                "checks_executed": checks_executed,
                "log_ref": log_ref,
            },
        }
        h = hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()
        rec = {**body, "entry_hash": h}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
        return rec

    def tail(self, n: int = 5) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        lines = [ln for ln in self.path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        return [json.loads(ln) for ln in lines[-n:]]


def build_working_context(
    contract: dict[str, Any],
    task_state: dict[str, Any],
    memories: list[dict[str, Any]],
    recent_events: list[dict[str, Any]],
    max_chars: int = 6000,
) -> str:
    """Project a bounded, current working view for the model without dumping raw chat transcripts."""
    payload = {
        "contract_requirements": {
            "objective": contract.get("objective", ""),
            "constraints": contract.get("constraints", []),
            "acceptance": contract.get("acceptance", []),
        },
        "task_state": task_state,
        "relevant_memory": memories,
        "recent_event_envelopes": [e.get("envelope", {}) for e in recent_events],
    }
    text = yaml.safe_dump(payload, sort_keys=False)
    return text[:max_chars]
