"""Pydantic v2 SessionState ledger and SQLite persistence store."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

ScenarioType = Literal["term_paper", "lab_report", "course_design", "polish_and_defense"]
StageType = Literal["intake", "grounding", "outline_review", "drafting", "auditing", "delivered"]
CitationStyle = Literal["gbt7714", "apa", "ieee"]


class ProjectMeta(BaseModel):
    course_name: str = ""
    major: str = ""
    title: str = ""
    target_word_count: int | None = Field(default=None, ge=100)
    citation_style: CitationStyle = "gbt7714"
    output_format: Literal["markdown", "latex", "docx"] = "markdown"
    language: Literal["zh-CN", "en-US"] = "zh-CN"


class RubricItem(BaseModel):
    criterion: str
    weight: str = ""
    covered: bool = False


class OutlineSection(BaseModel):
    section_id: str
    title: str
    target_words: int | None = None
    status: Literal["pending", "in_progress", "completed", "revised"] = "pending"
    summary: str = ""


class SymbolEntry(BaseModel):
    symbol: str
    meaning: str
    unit: str = ""


class FigureTableEntry(BaseModel):
    kind: Literal["figure", "table", "equation"]
    number: str
    caption: str
    section_id: str = ""


class VerifiedReference(BaseModel):
    ref_index: int = Field(ge=1)
    title: str = ""
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    doi: str = ""
    formatted_citation: str
    source: Literal["academic_search", "user_upload", "web_standard"] = "academic_search"


class PlaceholderItem(BaseModel):
    placeholder_id: str
    section_id: str = ""
    description: str
    resolved: bool = False


class SessionState(BaseModel):
    """Global Consistency Ledger matching schemas/session_state.schema.json."""

    session_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    scenario: ScenarioType | None = None
    loaded_skills: list[ScenarioType] = Field(default_factory=list)
    stage: StageType = "intake"
    project_meta: ProjectMeta = Field(default_factory=ProjectMeta)
    rubric_items: list[RubricItem] = Field(default_factory=list)
    outline_sections: list[OutlineSection] = Field(default_factory=list)
    symbol_table: list[SymbolEntry] = Field(default_factory=list)
    figure_table_registry: list[FigureTableEntry] = Field(default_factory=list)
    verified_references: list[VerifiedReference] = Field(default_factory=list)
    placeholders: list[PlaceholderItem] = Field(default_factory=list)

    def mark_skill_loaded(self, skill_name: ScenarioType) -> None:
        if self.scenario is None or skill_name != "polish_and_defense":
            self.scenario = skill_name
        if skill_name not in self.loaded_skills:
            self.loaded_skills.append(skill_name)

    def add_reference(
        self,
        *,
        formatted_citation: str,
        title: str = "",
        authors: list[str] | None = None,
        year: int | None = None,
        doi: str = "",
        source: Literal["academic_search", "user_upload", "web_standard"] = "academic_search",
    ) -> VerifiedReference:
        norm_doi = doi.strip().lower()
        norm_title = title.strip().lower()
        for existing in self.verified_references:
            if norm_doi and existing.doi.strip().lower() == norm_doi:
                return existing
            if norm_title and existing.title.strip().lower() == norm_title:
                return existing

        ref = VerifiedReference(
            ref_index=len(self.verified_references) + 1,
            title=title,
            authors=authors or [],
            year=year,
            doi=doi,
            formatted_citation=formatted_citation,
            source=source,
        )
        self.verified_references.append(ref)
        return ref

    def apply_patch(self, patch: dict[str, Any]) -> None:
        """Apply partial structured updates from update_session_state tool."""
        if "stage" in patch and patch["stage"]:
            self.stage = patch["stage"]
        if "scenario" in patch and patch["scenario"]:
            self.scenario = patch["scenario"]

        if isinstance(patch.get("project_meta"), dict):
            merged = self.project_meta.model_dump()
            merged.update({k: v for k, v in patch["project_meta"].items() if v is not None})
            self.project_meta = ProjectMeta.model_validate(merged)

        if isinstance(patch.get("rubric_items"), list):
            self.rubric_items = [RubricItem.model_validate(x) for x in patch["rubric_items"]]

        if isinstance(patch.get("outline_sections"), list):
            by_id = {s.section_id: s for s in self.outline_sections}
            for item in patch["outline_sections"]:
                sec = OutlineSection.model_validate(item)
                by_id[sec.section_id] = sec
            self.outline_sections = list(by_id.values())

        if isinstance(patch.get("symbol_table"), list):
            by_sym = {s.symbol: s for s in self.symbol_table}
            for item in patch["symbol_table"]:
                entry = SymbolEntry.model_validate(item)
                by_sym[entry.symbol] = entry
            self.symbol_table = list(by_sym.values())

        if isinstance(patch.get("figure_table_registry"), list):
            by_key = {(e.kind, e.number): e for e in self.figure_table_registry}
            for item in patch["figure_table_registry"]:
                entry = FigureTableEntry.model_validate(item)
                by_key[(entry.kind, entry.number)] = entry
            self.figure_table_registry = list(by_key.values())

        if isinstance(patch.get("placeholders"), list):
            by_pid = {p.placeholder_id: p for p in self.placeholders}
            for item in patch["placeholders"]:
                entry = PlaceholderItem.model_validate(item)
                by_pid[entry.placeholder_id] = entry
            self.placeholders = list(by_pid.values())

    def render_for_prompt(self) -> str:
        """Compact XML-wrapped ledger for system prompt injection."""
        payload = self.model_dump(exclude_none=True)
        # Keep empty collections out to save tokens when session starts
        compact = {
            k: v
            for k, v in payload.items()
            if v not in (None, "", [], {})
        }
        return "<session_state>\n" + json.dumps(compact, ensure_ascii=False, indent=2) + "\n</session_state>"


class SQLiteSessionStore:
    """Lightweight SQLite persistence for SessionState and chat message history."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL DEFAULT 'local',
                    state_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
                """
            )
            # Seamless migration for existing SQLite files created before multi-user scoping
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()}
            if "user_id" not in cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT NOT NULL DEFAULT 'local'")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id, updated_at)")

    def save_state(self, state: SessionState, *, user_id: str | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            if user_id is not None:
                conn.execute(
                    """
                    INSERT INTO sessions (session_id, user_id, state_json, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        state_json = excluded.state_json,
                        updated_at = excluded.updated_at
                    """,
                    (state.session_id, user_id, state.model_dump_json(), now),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO sessions (session_id, user_id, state_json, updated_at)
                    VALUES (?, 'local', ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        state_json = excluded.state_json,
                        updated_at = excluded.updated_at
                    """,
                    (state.session_id, state.model_dump_json(), now),
                )

    def load_state(self, session_id: str, *, user_id: str | None = None) -> SessionState | None:
        with self._connect() as conn:
            if user_id is not None:
                row = conn.execute(
                    "SELECT state_json FROM sessions WHERE session_id = ? AND user_id = ?",
                    (session_id, user_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT state_json FROM sessions WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
        if row is None:
            return None
        return SessionState.model_validate_json(row["state_json"])

    def get_or_create_state(self, session_id: str | None = None, *, user_id: str | None = None) -> SessionState:
        if session_id:
            existing = self.load_state(session_id, user_id=user_id)
            if existing is not None:
                return existing
            state = SessionState(session_id=session_id)
        else:
            state = SessionState()
        self.save_state(state, user_id=user_id)
        return state

    def delete_session(self, session_id: str, *, user_id: str | None = None) -> bool:
        with self._connect() as conn:
            if user_id is not None:
                cur = conn.execute(
                    "DELETE FROM sessions WHERE session_id = ? AND user_id = ?",
                    (session_id, user_id),
                )
            else:
                cur = conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
            if cur.rowcount > 0:
                conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
                return True
        return False

    def append_message(self, session_id: str, message: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO messages (session_id, role, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, str(message.get("role", "user")), json.dumps(message, ensure_ascii=False), now),
            )

    def load_messages(self, session_id: str, limit: int = 80) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT payload_json FROM (
                    SELECT id, payload_json FROM messages
                    WHERE session_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                ) ORDER BY id ASC
                """,
                (session_id, limit),
            ).fetchall()
        return [json.loads(r["payload_json"]) for r in rows]

    def list_sessions(self, limit: int = 20, *, user_id: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if user_id is not None:
                rows = conn.execute(
                    """
                    SELECT session_id, state_json, updated_at
                    FROM sessions
                    WHERE user_id = ?
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (user_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT session_id, state_json, updated_at
                    FROM sessions
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            data = json.loads(r["state_json"])
            meta = data.get("project_meta") or {}
            result.append(
                {
                    "session_id": r["session_id"],
                    "scenario": data.get("scenario"),
                    "stage": data.get("stage"),
                    "course_name": meta.get("course_name", ""),
                    "title": meta.get("title", ""),
                    "updated_at": r["updated_at"],
                }
            )
        return result
