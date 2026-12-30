"""Change Impact Dependency Graph for targeted incremental updates (v2.2 §6.5)."""

from __future__ import annotations

import json
import sqlite3
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Literal

NodeKind = Literal["source_data", "assignment_brief", "calculation", "figure_table", "section_draft", "summary_conclusion", "defense_pptx"]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class DependencyGraphStore:
    """Directed dependency graph: Data/Brief -> Calculation -> Figure/Table -> Section -> Conclusion -> PPT."""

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
                CREATE TABLE IF NOT EXISTS dep_nodes (
                    session_id TEXT NOT NULL,
                    node_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    label TEXT NOT NULL DEFAULT '',
                    content_hash TEXT NOT NULL DEFAULT '',
                    is_stale INTEGER NOT NULL DEFAULT 0,
                    stale_reason TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (session_id, node_id)
                );
                CREATE TABLE IF NOT EXISTS dep_edges (
                    session_id TEXT NOT NULL,
                    upstream_id TEXT NOT NULL,
                    downstream_id TEXT NOT NULL,
                    relation TEXT NOT NULL DEFAULT 'derives',
                    PRIMARY KEY (session_id, upstream_id, downstream_id)
                );
                """
            )

    def upsert_node(
        self,
        *,
        session_id: str,
        node_id: str,
        kind: NodeKind,
        label: str = "",
        content_hash: str = "",
        is_stale: bool = False,
        stale_reason: str = "",
    ) -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO dep_nodes (session_id, node_id, kind, label, content_hash, is_stale, stale_reason, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id, node_id) DO UPDATE SET
                    kind = excluded.kind,
                    label = excluded.label,
                    content_hash = excluded.content_hash,
                    is_stale = excluded.is_stale,
                    stale_reason = excluded.stale_reason,
                    updated_at = excluded.updated_at
                """,
                (session_id, node_id, kind, label or node_id, content_hash, 1 if is_stale else 0, stale_reason, now),
            )

    def add_dependency(
        self,
        *,
        session_id: str,
        upstream_id: str,
        downstream_id: str,
        relation: str = "derives",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO dep_edges (session_id, upstream_id, downstream_id, relation)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, upstream_id, downstream_id, relation),
            )

    def propagate_change(
        self,
        *,
        session_id: str,
        upstream_id: str,
        new_hash: str,
        reason: str = "",
    ) -> dict[str, Any]:
        """Mark all transitive downstream dependents stale when an upstream source changes."""
        now = _utc_now_iso()
        reason_text = reason or f"上游 `{upstream_id}` 已更新"
        with self._connect() as conn:
            edges = conn.execute(
                "SELECT upstream_id, downstream_id FROM dep_edges WHERE session_id = ?",
                (session_id,),
            ).fetchall()
            adj: dict[str, list[str]] = {}
            for e in edges:
                adj.setdefault(e["upstream_id"], []).append(e["downstream_id"])

            conn.execute(
                "UPDATE dep_nodes SET content_hash = ?, is_stale = 0, stale_reason = '', updated_at = ? WHERE session_id = ? AND node_id = ?",
                (new_hash, now, session_id, upstream_id),
            )

            visited: set[str] = set()
            queue: deque[str] = deque(adj.get(upstream_id, []))
            affected_ids: list[str] = []
            while queue:
                cur = queue.popleft()
                if cur in visited:
                    continue
                visited.add(cur)
                affected_ids.append(cur)
                conn.execute(
                    "UPDATE dep_nodes SET is_stale = 1, stale_reason = ?, updated_at = ? WHERE session_id = ? AND node_id = ?",
                    (reason_text, now, session_id, cur),
                )
                for nxt in adj.get(cur, []):
                    if nxt not in visited:
                        queue.append(nxt)

            nodes = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM dep_nodes WHERE session_id = ? AND is_stale = 1 ORDER BY updated_at DESC",
                    (session_id,),
                ).fetchall()
            ]

        return {
            "session_id": session_id,
            "upstream_id": upstream_id,
            "new_hash": new_hash,
            "affected_node_ids": affected_ids,
            "stale_nodes": nodes,
            "refresh_plan": [
                {"node_id": n["node_id"], "kind": n["kind"], "label": n["label"], "reason": n["stale_reason"]}
                for n in nodes
            ],
        }

    def list_stale_nodes(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM dep_nodes WHERE session_id = ? AND is_stale = 1 ORDER BY updated_at DESC",
                (session_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_refreshed(self, session_id: str, node_id: str, new_hash: str = "") -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE dep_nodes SET is_stale = 0, stale_reason = '', content_hash = COALESCE(NULLIF(?, ''), content_hash), updated_at = ? WHERE session_id = ? AND node_id = ?",
                (new_hash, now, session_id, node_id),
            )

    def delete_session_graph(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM dep_nodes WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM dep_edges WHERE session_id = ?", (session_id,))
