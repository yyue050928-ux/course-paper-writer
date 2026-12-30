"""Session runtime consistency: optimistic CAS conflict model, SQLite session leases,
unified SessionFileService (SHA-256 content-addressed archive), and persistent run/approval stores (v2.2 §3)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
import sqlite3
import uuid
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Iterator, Literal

RunStatus = Literal[
    "pending",
    "running",
    "awaiting_approval",
    "paused",
    "cancelled",
    "failed",
    "outcome_uncertain",
    "completed",
]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class StateConflictError(RuntimeError):
    """Raised on optimistic CAS mismatch (maps directly to HTTP 409 Conflict with 3-way merge payload)."""

    def __init__(
        self,
        message: str = "会话状态已被其他操作更新，请先合并冲突后再保存。",
        *,
        session_id: str = "",
        expected_revision: int | None = None,
        current_revision: int | None = None,
        section_id: str = "",
        base_section_version: int | None = None,
        current_section_version: int | None = None,
        base_content: str = "",
        current_content: str = "",
        incoming_content: str = "",
    ) -> None:
        super().__init__(message)
        self.session_id = session_id
        self.expected_revision = expected_revision
        self.current_revision = current_revision
        self.section_id = section_id
        self.base_section_version = base_section_version
        self.current_section_version = current_section_version
        self.base_content = base_content
        self.current_content = current_content
        self.incoming_content = incoming_content

    def to_payload(self) -> dict[str, Any]:
        return {
            "conflict": True,
            "error": str(self),
            "session_id": self.session_id,
            "expected_state_revision": self.expected_revision,
            "current_state_revision": self.current_revision,
            "section_id": self.section_id,
            "base_section_version": self.base_section_version,
            "current_section_version": self.current_section_version,
            "base_content": self.base_content,
            "current_content": self.current_content,
            "incoming_content": self.incoming_content,
        }


class SessionRuntimeStore:
    """SQLite persistence for session locks, runs, idempotent steps, tasks, plan revisions, approvals, and files."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("PRAGMA journal_mode = WAL")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS session_locks (
                    session_id TEXT PRIMARY KEY,
                    holder_id TEXT NOT NULL,
                    heartbeat_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS session_files (
                    file_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    user_id TEXT NOT NULL DEFAULT 'local',
                    file_name TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    blob_path TEXT NOT NULL DEFAULT '',
                    sha256 TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    version INTEGER NOT NULL DEFAULT 1,
                    source TEXT NOT NULL DEFAULT 'upload',
                    indexed_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(session_id, file_name)
                );
                CREATE INDEX IF NOT EXISTS idx_session_files_session
                    ON session_files(session_id, updated_at DESC);
                CREATE TABLE IF NOT EXISTS agent_runs (
                    run_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    user_id TEXT NOT NULL DEFAULT 'local',
                    goal TEXT NOT NULL DEFAULT '',
                    task_scope_json TEXT NOT NULL DEFAULT '{}',
                    base_state_revision INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'pending',
                    current_task_id TEXT NOT NULL DEFAULT '',
                    remaining_budget_json TEXT NOT NULL DEFAULT '{}',
                    runtime_fingerprint_json TEXT NOT NULL DEFAULT '{}',
                    user_addenda_json TEXT NOT NULL DEFAULT '[]',
                    pause_reason TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_agent_runs_session
                    ON agent_runs(session_id, updated_at DESC);
                CREATE TABLE IF NOT EXISTS agent_run_steps (
                    step_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    step_idx INTEGER NOT NULL,
                    tool_call_id TEXT NOT NULL DEFAULT '',
                    tool_name TEXT NOT NULL,
                    input_hash TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'running',
                    side_effects_json TEXT NOT NULL DEFAULT '[]',
                    result_ref TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(run_id, idempotency_key)
                );
                CREATE INDEX IF NOT EXISTS idx_agent_run_steps_run
                    ON agent_run_steps(run_id, step_idx ASC);
                CREATE TABLE IF NOT EXISTS agent_run_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT '',
                    goal TEXT NOT NULL DEFAULT '',
                    depends_on_json TEXT NOT NULL DEFAULT '[]',
                    required_evidence_json TEXT NOT NULL DEFAULT '[]',
                    completion_checks_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'pending',
                    notes TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    UNIQUE(run_id, task_id)
                );
                CREATE TABLE IF NOT EXISTS plan_revisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    revision_num INTEGER NOT NULL,
                    trigger_reason TEXT NOT NULL DEFAULT '',
                    plan_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS approval_requests (
                    request_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL DEFAULT '',
                    session_id TEXT NOT NULL,
                    user_id TEXT NOT NULL DEFAULT 'local',
                    kind TEXT NOT NULL,
                    tool_name TEXT NOT NULL DEFAULT '',
                    args_json TEXT NOT NULL DEFAULT '{}',
                    approved_scope_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL DEFAULT 'pending',
                    decision_payload_json TEXT NOT NULL DEFAULT '{}',
                    expires_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    resolved_at TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_approval_requests_session
                    ON approval_requests(session_id, status, created_at DESC);
                """
            )

    # === Session Leases ===
    def acquire_lease(self, session_id: str, holder_id: str, *, ttl_sec: int = 120) -> bool:
        now = _utc_now()
        exp = now + timedelta(seconds=ttl_sec)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT holder_id, expires_at FROM session_locks WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if row is not None and row["holder_id"] != holder_id:
                try:
                    existing_exp = datetime.fromisoformat(row["expires_at"])
                except Exception:
                    existing_exp = now - timedelta(seconds=1)
                if existing_exp > now:
                    return False
            conn.execute(
                """
                INSERT INTO session_locks (session_id, holder_id, heartbeat_at, expires_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    holder_id = excluded.holder_id,
                    heartbeat_at = excluded.heartbeat_at,
                    expires_at = excluded.expires_at
                """,
                (session_id, holder_id, now.isoformat(), exp.isoformat()),
            )
            return True

    def heartbeat_lease(self, session_id: str, holder_id: str, *, ttl_sec: int = 120) -> None:
        now = _utc_now()
        exp = now + timedelta(seconds=ttl_sec)
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE session_locks
                SET heartbeat_at = ?, expires_at = ?
                WHERE session_id = ? AND holder_id = ?
                """,
                (now.isoformat(), exp.isoformat(), session_id, holder_id),
            )

    def release_lease(self, session_id: str, holder_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM session_locks WHERE session_id = ? AND holder_id = ?",
                (session_id, holder_id),
            )

    # === Agent Runs & Idempotent Steps ===
    def create_run(
        self,
        *,
        session_id: str,
        user_id: str = "local",
        goal: str = "",
        task_scope: dict[str, Any] | None = None,
        base_state_revision: int = 1,
        remaining_budget: dict[str, Any] | None = None,
        runtime_fingerprint: dict[str, Any] | None = None,
        status: RunStatus = "running",
    ) -> dict[str, Any]:
        run_id = f"run_{uuid.uuid4().hex[:12]}"
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_runs (
                    run_id, session_id, user_id, goal, task_scope_json,
                    base_state_revision, status, remaining_budget_json,
                    runtime_fingerprint_json, user_addenda_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, ?)
                """,
                (
                    run_id,
                    session_id,
                    user_id,
                    goal,
                    json.dumps(task_scope or {}, ensure_ascii=False),
                    int(base_state_revision),
                    status,
                    json.dumps(remaining_budget or {}, ensure_ascii=False),
                    json.dumps(runtime_fingerprint or {}, ensure_ascii=False),
                    now,
                    now,
                ),
            )
        return self.get_run(run_id) or {"run_id": run_id, "status": status}

    def update_run(
        self,
        run_id: str,
        *,
        status: RunStatus | None = None,
        current_task_id: str | None = None,
        remaining_budget: dict[str, Any] | None = None,
        pause_reason: str | None = None,
        addendum: str | None = None,
    ) -> dict[str, Any] | None:
        existing = self.get_run(run_id)
        if existing is None:
            return None
        new_status = status if status is not None else existing["status"]
        new_task = current_task_id if current_task_id is not None else existing["current_task_id"]
        new_budget = remaining_budget if remaining_budget is not None else existing["remaining_budget"]
        new_pause = pause_reason if pause_reason is not None else existing["pause_reason"]
        addenda = list(existing.get("user_addenda") or [])
        if addendum and addendum.strip():
            addenda.append({"text": addendum.strip(), "at": _utc_now_iso()})
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE agent_runs
                SET status = ?, current_task_id = ?, remaining_budget_json = ?,
                    user_addenda_json = ?, pause_reason = ?, updated_at = ?
                WHERE run_id = ?
                """,
                (
                    new_status,
                    new_task,
                    json.dumps(new_budget, ensure_ascii=False),
                    json.dumps(addenda, ensure_ascii=False),
                    new_pause,
                    now,
                    run_id,
                ),
            )
        return self.get_run(run_id)

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone()
        return self._row_to_run(row) if row is not None else None

    def get_latest_run(self, session_id: str, *, user_id: str | None = None) -> dict[str, Any] | None:
        with self._connect() as conn:
            if user_id is not None:
                row = conn.execute(
                    "SELECT * FROM agent_runs WHERE session_id = ? AND user_id = ? ORDER BY updated_at DESC LIMIT 1",
                    (session_id, user_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM agent_runs WHERE session_id = ? ORDER BY updated_at DESC LIMIT 1",
                    (session_id,),
                ).fetchone()
        return self._row_to_run(row) if row is not None else None

    @staticmethod
    def _row_to_run(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "run_id": row["run_id"],
            "session_id": row["session_id"],
            "user_id": row["user_id"],
            "goal": row["goal"],
            "task_scope": json.loads(row["task_scope_json"] or "{}"),
            "base_state_revision": int(row["base_state_revision"] or 1),
            "status": row["status"],
            "current_task_id": row["current_task_id"],
            "remaining_budget": json.loads(row["remaining_budget_json"] or "{}"),
            "runtime_fingerprint": json.loads(row["runtime_fingerprint_json"] or "{}"),
            "user_addenda": json.loads(row["user_addenda_json"] or "[]"),
            "pause_reason": row["pause_reason"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def record_step_start(
        self,
        *,
        run_id: str,
        step_idx: int,
        tool_call_id: str,
        tool_name: str,
        args: dict[str, Any],
        side_effects: list[str] | None = None,
    ) -> tuple[str, str, dict[str, Any] | None]:
        """Record step start with deterministic idempotency_key; returns (step_id, idem_key, existing_if_done)."""
        raw_input = json.dumps({"tool": tool_name, "args": args}, sort_keys=True, ensure_ascii=False)
        input_hash = hashlib.sha256(raw_input.encode("utf-8")).hexdigest()[:24]
        idem_key = f"{run_id}:{step_idx}:{tool_name}:{input_hash}"
        now = _utc_now_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM agent_run_steps WHERE run_id = ? AND idempotency_key = ?",
                (run_id, idem_key),
            ).fetchone()
            if existing is not None:
                return existing["step_id"], idem_key, dict(existing)
            step_id = f"stp_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO agent_run_steps (
                    step_id, run_id, step_idx, tool_call_id, tool_name, input_hash,
                    idempotency_key, status, side_effects_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, ?)
                """,
                (
                    step_id,
                    run_id,
                    int(step_idx),
                    tool_call_id,
                    tool_name,
                    input_hash,
                    idem_key,
                    json.dumps(side_effects or [], ensure_ascii=False),
                    now,
                    now,
                ),
            )
            return step_id, idem_key, None

    def record_step_end(
        self,
        step_id: str,
        *,
        status: Literal["completed", "failed", "outcome_uncertain"],
        result_ref: str = "",
        side_effects: list[str] | None = None,
    ) -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            if side_effects is not None:
                conn.execute(
                    """
                    UPDATE agent_run_steps
                    SET status = ?, result_ref = ?, side_effects_json = ?, updated_at = ?
                    WHERE step_id = ?
                    """,
                    (status, result_ref, json.dumps(side_effects, ensure_ascii=False), now, step_id),
                )
            else:
                conn.execute(
                    "UPDATE agent_run_steps SET status = ?, result_ref = ?, updated_at = ? WHERE step_id = ?",
                    (status, result_ref, now, step_id),
                )

    def recover_crashed_runs(self, session_id: str | None = None) -> list[dict[str, Any]]:
        """On startup/reconnect, mark interrupted 'running' runs with non-idempotent in-flight steps as outcome_uncertain."""
        recovered: list[dict[str, Any]] = []
        now = _utc_now_iso()
        with self._connect() as conn:
            if session_id:
                rows = conn.execute(
                    "SELECT run_id FROM agent_runs WHERE session_id = ? AND status = 'running'",
                    (session_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT run_id FROM agent_runs WHERE status = 'running'").fetchall()
            for r in rows:
                rid = r["run_id"]
                inflight = conn.execute(
                    "SELECT step_id, tool_name, side_effects_json FROM agent_run_steps WHERE run_id = ? AND status = 'running'",
                    (rid,),
                ).fetchall()
                has_non_idempotent = any(
                    bool(json.loads(s["side_effects_json"] or "[]"))
                    or s["tool_name"] in ("document_exporter", "export_defense_pptx", "python_sandbox")
                    for s in inflight
                )
                target_status = "outcome_uncertain" if has_non_idempotent else "paused"
                reason = (
                    "服务重启或异常中断时存在未确认结果的写/导出步骤，请核对磁盘产物后决定继续或重试。"
                    if has_non_idempotent
                    else "上次执行在连接中断或重启时已优雅暂停，可一键继续执行。"
                )
                for s in inflight:
                    conn.execute(
                        "UPDATE agent_run_steps SET status = ?, updated_at = ? WHERE step_id = ?",
                        ("outcome_uncertain" if has_non_idempotent else "failed", now, s["step_id"]),
                    )
                conn.execute(
                    "UPDATE agent_runs SET status = ?, pause_reason = ?, updated_at = ? WHERE run_id = ?",
                    (target_status, reason, now, rid),
                )
                recovered.append({"run_id": rid, "status": target_status, "reason": reason})
        return recovered

    # === Task Graph & Plan Revisions ===
    def save_run_tasks(
        self,
        *,
        run_id: str,
        session_id: str,
        tasks: list[dict[str, Any]],
        trigger_reason: str = "",
    ) -> int:
        now = _utc_now_iso()
        with self._connect() as conn:
            for t in tasks:
                conn.execute(
                    """
                    INSERT INTO agent_run_tasks (
                        run_id, session_id, task_id, title, goal,
                        depends_on_json, required_evidence_json, completion_checks_json,
                        status, notes, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(run_id, task_id) DO UPDATE SET
                        title = excluded.title,
                        goal = excluded.goal,
                        depends_on_json = excluded.depends_on_json,
                        required_evidence_json = excluded.required_evidence_json,
                        completion_checks_json = excluded.completion_checks_json,
                        status = excluded.status,
                        notes = excluded.notes,
                        updated_at = excluded.updated_at
                    """,
                    (
                        run_id,
                        session_id,
                        str(t["task_id"]),
                        str(t.get("title") or ""),
                        str(t.get("goal") or ""),
                        json.dumps(t.get("depends_on") or [], ensure_ascii=False),
                        json.dumps(t.get("required_evidence") or [], ensure_ascii=False),
                        json.dumps(t.get("completion_checks") or [], ensure_ascii=False),
                        str(t.get("status") or "pending"),
                        str(t.get("notes") or ""),
                        now,
                    ),
                )
            rev_row = conn.execute(
                "SELECT COALESCE(MAX(revision_num), 0) AS max_rev FROM plan_revisions WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            next_rev = int(rev_row["max_rev"] if rev_row else 0) + 1
            conn.execute(
                """
                INSERT INTO plan_revisions (run_id, session_id, revision_num, trigger_reason, plan_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (run_id, session_id, next_rev, trigger_reason, json.dumps(tasks, ensure_ascii=False), now),
            )
            return next_rev

    def list_run_tasks(self, run_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_run_tasks WHERE run_id = ? ORDER BY id ASC",
                (run_id,),
            ).fetchall()
        return [
            {
                "task_id": r["task_id"],
                "title": r["title"],
                "goal": r["goal"],
                "depends_on": json.loads(r["depends_on_json"] or "[]"),
                "required_evidence": json.loads(r["required_evidence_json"] or "[]"),
                "completion_checks": json.loads(r["completion_checks_json"] or "[]"),
                "status": r["status"],
                "notes": r["notes"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def list_plan_revisions(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM plan_revisions WHERE session_id = ? ORDER BY id DESC LIMIT 20",
                (session_id,),
            ).fetchall()
        return [
            {
                "run_id": r["run_id"],
                "revision_num": r["revision_num"],
                "trigger_reason": r["trigger_reason"],
                "plan": json.loads(r["plan_json"] or "[]"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    # === Persistent Approval Requests (fixes D7) ===
    def create_approval_request(
        self,
        *,
        request_id: str,
        session_id: str,
        user_id: str,
        kind: str,
        run_id: str = "",
        tool_name: str = "",
        args: dict[str, Any] | None = None,
        approved_scope: dict[str, Any] | None = None,
        ttl_sec: float = 3600.0,
    ) -> dict[str, Any]:
        now = _utc_now()
        exp = now + timedelta(seconds=ttl_sec)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO approval_requests (
                    request_id, run_id, session_id, user_id, kind, tool_name,
                    args_json, approved_scope_json, status, expires_at, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    request_id,
                    run_id,
                    session_id,
                    user_id,
                    kind,
                    tool_name,
                    json.dumps(args or {}, ensure_ascii=False),
                    json.dumps(approved_scope or {}, ensure_ascii=False),
                    exp.isoformat(),
                    now.isoformat(),
                ),
            )
        return self.get_approval_request(request_id) or {"request_id": request_id, "status": "pending"}

    def get_approval_request(self, request_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM approval_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
        return self._row_to_approval(row) if row is not None else None

    def resolve_approval_request(
        self,
        request_id: str,
        *,
        user_id: str,
        status: Literal["approved", "rejected", "cancelled", "expired"] = "approved",
        decision_payload: dict[str, Any] | None = None,
    ) -> bool:
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE approval_requests
                SET status = ?, decision_payload_json = ?, resolved_at = ?
                WHERE request_id = ? AND user_id = ? AND status = 'pending'
                """,
                (
                    status,
                    json.dumps(decision_payload or {}, ensure_ascii=False),
                    now,
                    request_id,
                    user_id,
                ),
            )
            return cur.rowcount > 0

    def list_pending_approvals(
        self,
        session_id: str,
        *,
        user_id: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if user_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM approval_requests
                    WHERE session_id = ? AND user_id = ? AND status = 'pending'
                    ORDER BY created_at DESC
                    """,
                    (session_id, user_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM approval_requests
                    WHERE session_id = ? AND status = 'pending'
                    ORDER BY created_at DESC
                    """,
                    (session_id,),
                ).fetchall()
        return [self._row_to_approval(r) for r in rows]

    def cancel_session_approvals(self, session_id: str) -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE approval_requests SET status = 'cancelled', resolved_at = ? WHERE session_id = ? AND status = 'pending'",
                (now, session_id),
            )

    @staticmethod
    def _row_to_approval(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "request_id": row["request_id"],
            "run_id": row["run_id"],
            "session_id": row["session_id"],
            "user_id": row["user_id"],
            "kind": row["kind"],
            "tool_name": row["tool_name"],
            "args": json.loads(row["args_json"] or "{}"),
            "approved_scope": json.loads(row["approved_scope_json"] or "{}"),
            "status": row["status"],
            "decision_payload": json.loads(row["decision_payload_json"] or "{}"),
            "expires_at": row["expires_at"],
            "created_at": row["created_at"],
            "resolved_at": row["resolved_at"],
        }

    def delete_session_runtime(self, session_id: str) -> None:
        with self._connect() as conn:
            run_ids = [
                r["run_id"]
                for r in conn.execute("SELECT run_id FROM agent_runs WHERE session_id = ?", (session_id,)).fetchall()
            ]
            for rid in run_ids:
                conn.execute("DELETE FROM agent_run_steps WHERE run_id = ?", (rid,))
            conn.execute("DELETE FROM agent_run_tasks WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM plan_revisions WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM agent_runs WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM approval_requests WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM session_files WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM session_locks WHERE session_id = ?", (session_id,))


class SessionLockManager:
    """Combines per-session asyncio.Lock with SQLite lease table for single-active-agent isolation."""

    def __init__(self, runtime_store: SessionRuntimeStore) -> None:
        self.runtime_store = runtime_store
        self._mem_locks: dict[str, asyncio.Lock] = {}

    def _get_lock(self, session_id: str) -> asyncio.Lock:
        lock = self._mem_locks.get(session_id)
        if lock is None:
            lock = asyncio.Lock()
            self._mem_locks[session_id] = lock
        return lock

    @asynccontextmanager
    async def session_guard(self, session_id: str, *, ttl_sec: int = 120) -> AsyncIterator[str]:
        holder_id = f"holder_{uuid.uuid4().hex[:10]}"
        lock = self._get_lock(session_id)
        await lock.acquire()
        acquired_db = self.runtime_store.acquire_lease(session_id, holder_id, ttl_sec=ttl_sec)
        if not acquired_db:
            lock.release()
            raise RuntimeError(f"会话 `{session_id}` 当前已有运行中的智能体任务，请等待其完成或先暂停。")
        try:
            yield holder_id
        finally:
            try:
                self.runtime_store.release_lease(session_id, holder_id)
            finally:
                lock.release()


class SessionFileService:
    """Unified file registration entry point across Web upload, attach_file, and textbook import (fixes D5).

    Computes SHA-256 content hashes, archives immutable content-addressed blobs for snapshot
    reproducibility, bumps version on same-name replacement, and optionally triggers Session RAG indexing.
    """

    def __init__(
        self,
        *,
        db_path: Path,
        uploads_dir: Path,
        on_file_registered: Any | None = None,
    ) -> None:
        self.runtime = SessionRuntimeStore(db_path)
        self.uploads_dir = Path(uploads_dir)
        self.blobs_dir = self.uploads_dir / "_blobs"
        self.on_file_registered = on_file_registered

    def _archive_blob(self, content_bytes: bytes, digest: str, suffix: str) -> Path:
        bucket = self.blobs_dir / digest[:2]
        bucket.mkdir(parents=True, exist_ok=True)
        blob = bucket / f"{digest}{suffix.lower()}"
        if not blob.is_file():
            blob.write_bytes(content_bytes)
        return blob

    def register_bytes(
        self,
        *,
        session_id: str,
        filename: str,
        data: bytes,
        user_id: str = "local",
        source: str = "upload",
    ) -> dict[str, Any]:
        safe_name = Path(filename).name.strip() or "document.txt"
        dest_dir = self.uploads_dir / session_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / safe_name
        dest.write_bytes(data)
        return self._record_registered_file(
            session_id=session_id,
            user_id=user_id,
            dest=dest,
            content_bytes=data,
            source=source,
        )

    def register_file(
        self,
        *,
        session_id: str,
        source_path: str | Path,
        user_id: str = "local",
        source: str = "attach",
        target_name: str | None = None,
    ) -> dict[str, Any]:
        src = Path(source_path).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"文件不存在：{src}")
        safe_name = Path(target_name or src.name).name
        dest_dir = self.uploads_dir / session_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / safe_name
        if src != dest.resolve():
            shutil.copy2(src, dest)
        data = dest.read_bytes()
        return self._record_registered_file(
            session_id=session_id,
            user_id=user_id,
            dest=dest,
            content_bytes=data,
            source=source,
        )

    def _record_registered_file(
        self,
        *,
        session_id: str,
        user_id: str,
        dest: Path,
        content_bytes: bytes,
        source: str,
    ) -> dict[str, Any]:
        digest = sha256_bytes(content_bytes)
        blob = self._archive_blob(content_bytes, digest, dest.suffix)
        now = _utc_now_iso()
        changed = True
        version = 1
        previous_sha = ""
        file_id = f"sf_{uuid.uuid4().hex[:12]}"

        with self.runtime._connect() as conn:
            row = conn.execute(
                "SELECT file_id, sha256, version FROM session_files WHERE session_id = ? AND file_name = ?",
                (session_id, dest.name),
            ).fetchone()
            if row is not None:
                file_id = row["file_id"]
                previous_sha = row["sha256"]
                if previous_sha == digest:
                    changed = False
                    version = int(row["version"])
                    conn.execute(
                        "UPDATE session_files SET updated_at = ?, file_path = ?, blob_path = ? WHERE file_id = ?",
                        (now, str(dest), str(blob), file_id),
                    )
                else:
                    version = int(row["version"]) + 1
                    conn.execute(
                        """
                        UPDATE session_files
                        SET file_path = ?, blob_path = ?, sha256 = ?, size_bytes = ?,
                            version = ?, source = ?, indexed_at = '', updated_at = ?
                        WHERE file_id = ?
                        """,
                        (str(dest), str(blob), digest, len(content_bytes), version, source, now, file_id),
                    )
            else:
                conn.execute(
                    """
                    INSERT INTO session_files (
                        file_id, session_id, user_id, file_name, file_path, blob_path,
                        sha256, size_bytes, version, source, indexed_at, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, '', ?, ?)
                    """,
                    (
                        file_id,
                        session_id,
                        user_id,
                        dest.name,
                        str(dest),
                        str(blob),
                        digest,
                        len(content_bytes),
                        source,
                        now,
                        now,
                    ),
                )

        record = {
            "file_id": file_id,
            "session_id": session_id,
            "file_name": dest.name,
            "file_path": str(dest),
            "blob_path": str(blob),
            "sha256": digest,
            "previous_sha256": previous_sha,
            "size_bytes": len(content_bytes),
            "version": version,
            "changed": changed,
            "source": source,
            "updated_at": now,
        }
        if self.on_file_registered is not None:
            try:
                self.on_file_registered(record)
            except Exception:
                pass
        return record

    def list_files(self, session_id: str) -> list[dict[str, Any]]:
        with self.runtime._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM session_files WHERE session_id = ? ORDER BY file_name ASC",
                (session_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_file_record(self, session_id: str, file_name: str) -> dict[str, Any] | None:
        with self.runtime._connect() as conn:
            row = conn.execute(
                "SELECT * FROM session_files WHERE session_id = ? AND file_name = ?",
                (session_id, Path(file_name).name),
            ).fetchone()
        return dict(row) if row is not None else None
