"""Runtime Tracing, Telemetry (SQLite + optional JSONL), and single-layer LLM retry with usage probing."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterator


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    total_tokens: int = 0

    def add(self, other: "TokenUsage") -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.cached_tokens += other.cached_tokens
        self.total_tokens += other.total_tokens

    def to_dict(self) -> dict[str, int]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cached_tokens": self.cached_tokens,
            "total_tokens": self.total_tokens,
        }


class TelemetryStore:
    """Persists per-run and per-span execution traces in SQLite with user-scoped access checks."""

    def __init__(self, db_path: Path, *, jsonl_dir: Path | None = None) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.jsonl_dir = jsonl_dir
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
                CREATE TABLE IF NOT EXISTS agent_spans (
                    span_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    user_id TEXT NOT NULL DEFAULT 'local',
                    span_kind TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'main',
                    name TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    completion_tokens INTEGER NOT NULL DEFAULT 0,
                    cached_tokens INTEGER NOT NULL DEFAULT 0,
                    latency_ms REAL NOT NULL DEFAULT 0.0,
                    status TEXT NOT NULL DEFAULT 'ok',
                    error_code TEXT NOT NULL DEFAULT '',
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_agent_spans_session
                    ON agent_spans(session_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_agent_spans_run
                    ON agent_spans(run_id, created_at ASC);
                """
            )

    def record_span(
        self,
        *,
        run_id: str,
        session_id: str,
        user_id: str = "local",
        span_kind: str,
        role: str = "main",
        name: str = "",
        model: str = "",
        usage: TokenUsage | None = None,
        latency_ms: float = 0.0,
        status: str = "ok",
        error_code: str = "",
        meta: dict[str, Any] | None = None,
    ) -> str:
        span_id = f"sp_{uuid.uuid4().hex[:12]}"
        u = usage or TokenUsage()
        now = _utc_now_iso()
        meta_payload = meta or {}
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_spans (
                    span_id, run_id, session_id, user_id, span_kind, role, name, model,
                    prompt_tokens, completion_tokens, cached_tokens, latency_ms,
                    status, error_code, meta_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    span_id,
                    run_id,
                    session_id,
                    user_id,
                    span_kind,
                    role,
                    name,
                    model,
                    u.prompt_tokens,
                    u.completion_tokens,
                    u.cached_tokens,
                    round(float(latency_ms), 2),
                    status,
                    error_code,
                    json.dumps(meta_payload, ensure_ascii=False),
                    now,
                ),
            )
        if self.jsonl_dir is not None:
            try:
                self.jsonl_dir.mkdir(parents=True, exist_ok=True)
                out_file = self.jsonl_dir / f"{session_id}.jsonl"
                record = {
                    "span_id": span_id,
                    "run_id": run_id,
                    "session_id": session_id,
                    "span_kind": span_kind,
                    "role": role,
                    "name": name,
                    "model": model,
                    "usage": u.to_dict(),
                    "latency_ms": round(float(latency_ms), 2),
                    "status": status,
                    "error_code": error_code,
                    "meta": meta_payload,
                    "created_at": now,
                }
                with out_file.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            except OSError:
                pass
        return span_id

    def list_session_traces(
        self,
        session_id: str,
        *,
        user_id: str | None = None,
        limit: int = 120,
    ) -> dict[str, Any]:
        """Return persisted spans and aggregated role-level token/latency summaries."""
        with self._connect() as conn:
            if user_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM agent_spans
                    WHERE session_id = ? AND user_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (session_id, user_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM agent_spans
                    WHERE session_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (session_id, limit),
                ).fetchall()

        spans: list[dict[str, Any]] = []
        by_role: dict[str, dict[str, Any]] = {}
        totals = {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0, "latency_ms": 0.0, "span_count": 0}
        for r in reversed(rows):
            try:
                meta = json.loads(r["meta_json"] or "{}")
            except Exception:
                meta = {}
            item = {
                "span_id": r["span_id"],
                "run_id": r["run_id"],
                "span_kind": r["span_kind"],
                "role": r["role"],
                "name": r["name"],
                "model": r["model"],
                "prompt_tokens": int(r["prompt_tokens"] or 0),
                "completion_tokens": int(r["completion_tokens"] or 0),
                "cached_tokens": int(r["cached_tokens"] or 0),
                "latency_ms": float(r["latency_ms"] or 0.0),
                "status": r["status"],
                "error_code": r["error_code"],
                "meta": meta,
                "created_at": r["created_at"],
            }
            spans.append(item)
            totals["prompt_tokens"] += item["prompt_tokens"]
            totals["completion_tokens"] += item["completion_tokens"]
            totals["cached_tokens"] += item["cached_tokens"]
            totals["latency_ms"] = round(totals["latency_ms"] + item["latency_ms"], 2)
            totals["span_count"] += 1
            slot = by_role.setdefault(
                item["role"],
                {"prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0, "latency_ms": 0.0, "calls": 0},
            )
            slot["prompt_tokens"] += item["prompt_tokens"]
            slot["completion_tokens"] += item["completion_tokens"]
            slot["cached_tokens"] += item["cached_tokens"]
            slot["latency_ms"] = round(slot["latency_ms"] + item["latency_ms"], 2)
            slot["calls"] += 1

        return {
            "session_id": session_id,
            "totals": totals,
            "by_role": by_role,
            "spans": spans,
        }

    def delete_session_traces(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM agent_spans WHERE session_id = ?", (session_id,))


def extract_usage_from_response(obj: Any) -> TokenUsage:
    """Safely extract prompt/completion/cached token usage from OpenAI completion or stream chunk."""
    usage = getattr(obj, "usage", None)
    if usage is None and isinstance(obj, dict):
        usage = obj.get("usage")
    if usage is None:
        return TokenUsage()
    if isinstance(usage, dict):
        pt = int(usage.get("prompt_tokens") or 0)
        ct = int(usage.get("completion_tokens") or 0)
        tt = int(usage.get("total_tokens") or (pt + ct))
        details = usage.get("prompt_tokens_details") or {}
        cached = int(details.get("cached_tokens") or 0) if isinstance(details, dict) else 0
        return TokenUsage(prompt_tokens=pt, completion_tokens=ct, cached_tokens=cached, total_tokens=tt)
    pt = int(getattr(usage, "prompt_tokens", 0) or 0)
    ct = int(getattr(usage, "completion_tokens", 0) or 0)
    tt = int(getattr(usage, "total_tokens", 0) or (pt + ct))
    details = getattr(usage, "prompt_tokens_details", None)
    cached = int(getattr(details, "cached_tokens", 0) or 0) if details is not None else 0
    return TokenUsage(prompt_tokens=pt, completion_tokens=ct, cached_tokens=cached, total_tokens=tt)


def is_retryable_llm_error(exc: Exception) -> bool:
    """Determine whether an LLM API exception is transient and safe to retry (before stream starts)."""
    status_code = getattr(exc, "status_code", None)
    if status_code in (408, 409, 429, 500, 502, 503, 504):
        return True
    msg = str(exc).lower()
    transient_markers = (
        "rate limit",
        "429",
        "timeout",
        "timed out",
        "temporarily unavailable",
        "connection reset",
        "connection error",
        "502",
        "503",
        "504",
        "overloaded",
    )
    return any(m in msg for m in transient_markers)


async def call_llm_single_retry(
    call_fn: Callable[[], Awaitable[Any]],
    *,
    max_retries: int = 3,
    base_delay_sec: float = 0.4,
    stream_started_ref: Callable[[], bool] | None = None,
    on_retry: Callable[[int, Exception], None] | None = None,
) -> tuple[Any, int, float]:
    """Single-layer exponential backoff retry (pairs with AsyncOpenAI max_retries=0 to fix D10).

    Never retries after stream_started becomes True to prevent duplicate partial text output.
    """
    t0 = time.perf_counter()
    attempt = 0
    while True:
        try:
            result = await call_fn()
            return result, attempt, (time.perf_counter() - t0) * 1000.0
        except Exception as exc:
            already_streamed = bool(stream_started_ref and stream_started_ref())
            if already_streamed or attempt >= max_retries or not is_retryable_llm_error(exc):
                raise
            attempt += 1
            if on_retry:
                on_retry(attempt, exc)
            delay = min(base_delay_sec * (2 ** (attempt - 1)), 4.0)
            await asyncio.sleep(delay)
