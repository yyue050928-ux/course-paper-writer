"""Student academic profile & traceable cross-session writing weakness memory store.

Follows a strict evidence-grounded, zero-black-box design:
1. Explicit Academic Profile (`user_academic_profiles`): student-controlled major, grade, preferred
   discipline, default citation style, writing habits, school layout notes, and auto-collect toggle.
2. Traceable Writing Memories (`user_writing_memories`): ONLY derived from review issues that the
   student explicitly accepted (`accepted` or `user_edited` — `dismissed` issues are NEVER recorded),
   or manually added by the student. Scoped by `user_id × discipline × dimension`, with full session
   provenance (`source_sessions`) and Top-5 injection strictly during `drafting` / `auditing`.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from course_paper_writer.state import ReviewIssue, SessionState

VALID_PROFILE_DISCIPLINES: frozenset[str] = frozenset(
    {"", "engineering", "science", "econ_mgmt", "humanities", "medical_interdisciplinary"}
)
VALID_MEMORY_DISCIPLINES: frozenset[str] = frozenset(
    {"general", "engineering", "science", "econ_mgmt", "humanities", "medical_interdisciplinary"}
)
VALID_CITATION_STYLES: frozenset[str] = frozenset({"gbt7714", "apa", "ieee"})
VALID_DIMENSIONS: frozenset[str] = frozenset(
    {"logic", "evidence_refs", "narrative_deai", "format_consistency", "rubric_gap"}
)
VALID_MEMORY_STATUSES: frozenset[str] = frozenset({"active", "observing", "muted"})

DIMENSION_LABELS: dict[str, str] = {
    "logic": "论证与逻辑",
    "evidence_refs": "数据与引文",
    "narrative_deai": "文风与去套话",
    "format_consistency": "排版与格式",
    "rubric_gap": "评分点覆盖",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _summarize_issue_to_pattern(issue: ReviewIssue) -> str:
    """Distill a session-specific review issue into a reusable, plain-Chinese writing reminder (<=96 chars)."""
    prob = (issue.problem or "").strip()
    sug = (issue.suggestion or "").strip()

    # Canonical clustering for common deterministic academic pitfalls
    if "待补充" in prob or "占位" in prob:
        return "定稿前逐一替换或核实正文中所有[待补充]占位标记，避免把未完成草稿标记直接带入终稿。"
    if "套话" in prob or "飞速发展" in prob or "不难发现" in prob:
        return "减少“随着科技的飞速发展”“综上所述不难发现”等高频AI过渡套话，开篇直接切入具体研究问题与论据。"
    if "低于作业最低字数" in prob:
        return "动笔前对照任务书最低字数要求合理分配各章目标篇幅，避免终稿总字数不达标。"
    if "超过作业最高字数" in prob:
        return "注意控制各章节论述篇幅与冗余背景铺垫，确保全文总字数不超过教师规定的上限。"
    if "参考文献数量不足" in prob or "文献篇数" in prob:
        return "检索并核验足量真实学术文献，确保正文引文与文末参考文献篇数满足课程最低要求。"
    if "角标" in prob and ("越界" in prob or "未在" in prob):
        return "正文中的文献引用角标如[1][2]须与文末已核验参考文献列表逐一对齐，杜绝悬空或越界编号。"
    if "冒号" in prob and ("图" in prob or "表" in prob):
        return "图表标题编号与题名之间使用空格分隔（如“图 1 系统架构”），避免使用中英文冒号。"
    if "尚未保存正文草稿" in prob:
        return "按已确认的章节大纲逐章完成并保存全部正文草稿，避免终稿遗漏大纲章节。"
    if "评分点" in prob and ("未覆盖" in prob or "尚未" in prob):
        return "对照教师评分细则逐项核查正文章节，确保每一项高分值采分点都有明确段落、公式或图表支撑。"

    # General LLM / custom review issue: strip section prefixes & specific quotes
    cleaned = re.sub(r"^(?:在)?(?:第\s*[0-9一二三四五六七八九十.]+\s*[章节部分]|章节「[^」]{1,24}」|sec\d+)\s*[中里：:，,]?\s*", "", prob, flags=re.IGNORECASE)
    cleaned = re.sub(r"「[^」]{12,}」", "", cleaned).strip(" ，,。；;：:")
    if not cleaned:
        cleaned = prob.strip(" 。")

    if sug and len(cleaned) < 42:
        short_sug = re.sub(r"^建议\s*", "", sug).split("。")[0].strip(" ，,；;")
        if short_sug and short_sug not in cleaned:
            combined = f"{cleaned}；注意{short_sug}"
            return (combined[:94] + "…") if len(combined) > 95 else combined + "。"

    return ((cleaned[:94] + "…") if len(cleaned) > 95 else cleaned) + ("" if cleaned.endswith("。") else "。")


def _normalize_pattern_key(text: str) -> str:
    """Create a stable clustering key so recurring weaknesses across courses merge cleanly."""
    s = re.sub(r"[\s\W_]+", "", (text or "").lower())
    return s[:28]


class ProfileStore:
    """SQLite persistence for student academic profiles and traceable cross-session writing memories."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_academic_profiles (
                    user_id TEXT PRIMARY KEY,
                    major TEXT NOT NULL DEFAULT '',
                    grade_level TEXT NOT NULL DEFAULT '',
                    preferred_discipline TEXT NOT NULL DEFAULT '',
                    default_citation_style TEXT NOT NULL DEFAULT 'gbt7714',
                    writing_style_notes TEXT NOT NULL DEFAULT '',
                    school_template_notes TEXT NOT NULL DEFAULT '',
                    memory_auto_collect INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_writing_memories (
                    memory_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    discipline TEXT NOT NULL DEFAULT 'general',
                    dimension TEXT NOT NULL,
                    pattern_summary TEXT NOT NULL,
                    pattern_key TEXT NOT NULL DEFAULT '',
                    evidence_count INTEGER NOT NULL DEFAULT 1,
                    source_sessions_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'active',
                    origin TEXT NOT NULL DEFAULT 'review_derived',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_writing_memories_user_disc
                ON user_writing_memories(user_id, discipline, status)
                """
            )
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_writing_memories)").fetchall()}
            if "source_kind" not in cols:
                conn.execute(
                    "ALTER TABLE user_writing_memories ADD COLUMN source_kind TEXT NOT NULL DEFAULT 'legacy_inferred'"
                )
            if "scope" not in cols:
                conn.execute("ALTER TABLE user_writing_memories ADD COLUMN scope TEXT NOT NULL DEFAULT 'global'")

    def get_profile(self, user_id: str) -> dict[str, Any]:
        clean_uid = (user_id or "local").strip() or "local"
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM user_academic_profiles WHERE user_id = ?",
                (clean_uid,),
            ).fetchone()
        if row is None:
            return {
                "user_id": clean_uid,
                "major": "",
                "grade_level": "",
                "preferred_discipline": "",
                "default_citation_style": "gbt7714",
                "writing_style_notes": "",
                "school_template_notes": "",
                "memory_auto_collect": True,
                "has_custom_profile": False,
                "updated_at": "",
            }
        major = str(row["major"] or "")
        grade = str(row["grade_level"] or "")
        pref_disc = str(row["preferred_discipline"] or "")
        cit = str(row["default_citation_style"] or "gbt7714")
        w_notes = str(row["writing_style_notes"] or "")
        s_notes = str(row["school_template_notes"] or "")
        has_custom = any([major.strip(), grade.strip(), pref_disc.strip(), w_notes.strip(), s_notes.strip()]) or (
            cit != "gbt7714"
        )
        return {
            "user_id": clean_uid,
            "major": major,
            "grade_level": grade,
            "preferred_discipline": pref_disc,
            "default_citation_style": cit if cit in VALID_CITATION_STYLES else "gbt7714",
            "writing_style_notes": w_notes,
            "school_template_notes": s_notes,
            "memory_auto_collect": bool(row["memory_auto_collect"]),
            "has_custom_profile": has_custom,
            "updated_at": str(row["updated_at"] or ""),
        }

    def save_profile(
        self,
        user_id: str,
        *,
        major: str | None = None,
        grade_level: str | None = None,
        preferred_discipline: str | None = None,
        default_citation_style: str | None = None,
        writing_style_notes: str | None = None,
        school_template_notes: str | None = None,
        memory_auto_collect: bool | None = None,
    ) -> dict[str, Any]:
        clean_uid = (user_id or "local").strip() or "local"
        current = self.get_profile(clean_uid)

        new_major = current["major"] if major is None else major.strip()[:120]
        new_grade = current["grade_level"] if grade_level is None else grade_level.strip()[:60]
        new_disc = (
            current["preferred_discipline"]
            if preferred_discipline is None
            else (preferred_discipline.strip() if preferred_discipline.strip() in VALID_PROFILE_DISCIPLINES else "")
        )
        new_cit = (
            current["default_citation_style"]
            if default_citation_style is None
            else (
                default_citation_style.strip()
                if default_citation_style.strip() in VALID_CITATION_STYLES
                else "gbt7714"
            )
        )
        new_w_notes = (
            current["writing_style_notes"]
            if writing_style_notes is None
            else writing_style_notes.strip()[:600]
        )
        new_s_notes = (
            current["school_template_notes"]
            if school_template_notes is None
            else school_template_notes.strip()[:600]
        )
        new_auto = current["memory_auto_collect"] if memory_auto_collect is None else bool(memory_auto_collect)
        now = _utc_now_iso()

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_academic_profiles (
                    user_id, major, grade_level, preferred_discipline,
                    default_citation_style, writing_style_notes, school_template_notes,
                    memory_auto_collect, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    major = excluded.major,
                    grade_level = excluded.grade_level,
                    preferred_discipline = excluded.preferred_discipline,
                    default_citation_style = excluded.default_citation_style,
                    writing_style_notes = excluded.writing_style_notes,
                    school_template_notes = excluded.school_template_notes,
                    memory_auto_collect = excluded.memory_auto_collect,
                    updated_at = excluded.updated_at
                """,
                (
                    clean_uid,
                    new_major,
                    new_grade,
                    new_disc,
                    new_cit,
                    new_w_notes,
                    new_s_notes,
                    1 if new_auto else 0,
                    now,
                ),
            )
        return self.get_profile(clean_uid)

    @staticmethod
    def _row_to_memory(row: sqlite3.Row) -> dict[str, Any]:
        try:
            sources = json.loads(row["source_sessions_json"] or "[]")
            if not isinstance(sources, list):
                sources = []
        except Exception:
            sources = []
        dim = str(row["dimension"] or "logic")
        return {
            "memory_id": str(row["memory_id"]),
            "user_id": str(row["user_id"]),
            "discipline": str(row["discipline"] or "general"),
            "dimension": dim,
            "dimension_label": DIMENSION_LABELS.get(dim, dim),
            "pattern_summary": str(row["pattern_summary"] or ""),
            "evidence_count": int(row["evidence_count"] or 1),
            "source_sessions": sources,
            "status": str(row["status"] or "active"),
            "origin": str(row["origin"] or "review_derived"),
            "created_at": str(row["created_at"] or ""),
            "updated_at": str(row["updated_at"] or ""),
        }

    def list_memories(
        self,
        user_id: str,
        *,
        discipline: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        clean_uid = (user_id or "local").strip() or "local"
        clauses = ["user_id = ?"]
        params: list[Any] = [clean_uid]
        if discipline:
            clauses.append("discipline = ?")
            params.append(discipline.strip())
        if status:
            clauses.append("status = ?")
            params.append(status.strip())
        where_sql = " AND ".join(clauses)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM user_writing_memories
                WHERE {where_sql}
                ORDER BY
                    CASE status WHEN 'active' THEN 0 WHEN 'observing' THEN 1 ELSE 2 END ASC,
                    evidence_count DESC,
                    updated_at DESC
                """,
                tuple(params),
            ).fetchall()
        return [self._row_to_memory(r) for r in rows]

    def create_manual_memory(
        self,
        user_id: str,
        *,
        pattern_summary: str,
        discipline: str = "general",
        dimension: str = "logic",
    ) -> dict[str, Any]:
        clean_uid = (user_id or "local").strip() or "local"
        summary = (pattern_summary or "").strip()[:160]
        if not summary:
            raise ValueError("易错点提醒内容不能为空。")
        disc = discipline.strip() if discipline.strip() in VALID_MEMORY_DISCIPLINES else "general"
        dim = dimension.strip() if dimension.strip() in VALID_DIMENSIONS else "logic"
        mem_id = f"mem_{uuid.uuid4().hex[:10]}"
        now = _utc_now_iso()
        pkey = _normalize_pattern_key(summary)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_writing_memories (
                    memory_id, user_id, discipline, dimension,
                    pattern_summary, pattern_key, evidence_count,
                    source_sessions_json, status, origin, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 1, '[]', 'active', 'manual', ?, ?)
                """,
                (mem_id, clean_uid, disc, dim, summary, pkey, now, now),
            )
            row = conn.execute(
                "SELECT * FROM user_writing_memories WHERE memory_id = ?",
                (mem_id,),
            ).fetchone()
        assert row is not None
        return self._row_to_memory(row)

    def update_memory(
        self,
        user_id: str,
        memory_id: str,
        *,
        pattern_summary: str | None = None,
        discipline: str | None = None,
        dimension: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any] | None:
        clean_uid = (user_id or "local").strip() or "local"
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM user_writing_memories WHERE memory_id = ? AND user_id = ?",
                (memory_id, clean_uid),
            ).fetchone()
            if row is None:
                return None

            new_summary = (
                str(row["pattern_summary"])
                if pattern_summary is None
                else (pattern_summary.strip()[:160] or str(row["pattern_summary"]))
            )
            new_disc = (
                str(row["discipline"])
                if discipline is None or discipline.strip() not in VALID_MEMORY_DISCIPLINES
                else discipline.strip()
            )
            new_dim = (
                str(row["dimension"])
                if dimension is None or dimension.strip() not in VALID_DIMENSIONS
                else dimension.strip()
            )
            new_status = (
                str(row["status"])
                if status is None or status.strip() not in VALID_MEMORY_STATUSES
                else status.strip()
            )
            new_key = _normalize_pattern_key(new_summary)
            now = _utc_now_iso()

            conn.execute(
                """
                UPDATE user_writing_memories
                SET pattern_summary = ?, pattern_key = ?, discipline = ?, dimension = ?, status = ?, updated_at = ?
                WHERE memory_id = ? AND user_id = ?
                """,
                (new_summary, new_key, new_disc, new_dim, new_status, now, memory_id, clean_uid),
            )
            updated = conn.execute(
                "SELECT * FROM user_writing_memories WHERE memory_id = ?",
                (memory_id,),
            ).fetchone()
        return self._row_to_memory(updated) if updated is not None else None

    def delete_memory(self, user_id: str, memory_id: str) -> bool:
        clean_uid = (user_id or "local").strip() or "local"
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM user_writing_memories WHERE memory_id = ? AND user_id = ?",
                (memory_id, clean_uid),
            )
            return cur.rowcount > 0

    def record_memory_from_review_decision(
        self,
        user_id: str,
        state: SessionState,
        issue: ReviewIssue,
        *,
        actor: str = "user",
    ) -> dict[str, Any] | None:
        """Record or reinforce a writing weakness memory ONLY for genuine user-authored issues (fixes D9).

        Never attributes Agent-generated drafting errors to the student's personal weakness profile.
        """
        clean_uid = (user_id or "local").strip() or "local"
        if actor == "agent" or getattr(issue, "origin_kind", "unknown") == "agent_draft":
            return None
        if issue.status not in ("accepted", "user_edited", "verified"):
            return None

        profile = self.get_profile(clean_uid)
        if not profile["memory_auto_collect"]:
            return None

        raw_disc = (state.project_meta.discipline or profile["preferred_discipline"] or "general").strip()
        disc = raw_disc if raw_disc in VALID_MEMORY_DISCIPLINES else "general"
        dim = issue.dimension if issue.dimension in VALID_DIMENSIONS else "logic"
        summary = _summarize_issue_to_pattern(issue)
        pkey = _normalize_pattern_key(summary)
        if not pkey:
            return None

        now = _utc_now_iso()
        provenance_entry = {
            "session_id": state.session_id,
            "course_name": state.project_meta.course_name or "",
            "title": state.project_meta.title or state.project_meta.course_name or "未命名作业",
            "issue_id": issue.issue_id,
            "severity": issue.severity,
            "recorded_at": now,
        }

        with self._connect() as conn:
            # First check idempotency across ALL user memories for the exact (session_id, issue_id)
            user_rows = conn.execute(
                "SELECT * FROM user_writing_memories WHERE user_id = ? AND dimension = ?",
                (clean_uid, dim),
            ).fetchall()
            for r in user_rows:
                existing_mem = self._row_to_memory(r)
                for src in existing_mem["source_sessions"]:
                    if (
                        isinstance(src, dict)
                        and src.get("session_id") == state.session_id
                        and src.get("issue_id") == issue.issue_id
                    ):
                        return existing_mem

            # Look for an existing pattern cluster in (user_id, discipline, dimension, pattern_key)
            matched_row: sqlite3.Row | None = None
            for r in user_rows:
                if str(r["discipline"]) == disc and str(r["pattern_key"]) == pkey:
                    matched_row = r
                    break

            if matched_row is not None:
                mem = self._row_to_memory(matched_row)
                new_count = mem["evidence_count"] + 1
                sources = [*mem["source_sessions"], provenance_entry][-10:]
                cur_status = mem["status"]
                # Auto-promote observing -> active once count >= 2 or severity is critical;
                # never override an explicit student 'muted' choice.
                if cur_status == "observing" and (new_count >= 2 or issue.severity == "critical"):
                    cur_status = "active"
                conn.execute(
                    """
                    UPDATE user_writing_memories
                    SET evidence_count = ?, source_sessions_json = ?, status = ?, updated_at = ?
                    WHERE memory_id = ?
                    """,
                    (
                        new_count,
                        json.dumps(sources, ensure_ascii=False),
                        cur_status,
                        now,
                        mem["memory_id"],
                    ),
                )
                refreshed = conn.execute(
                    "SELECT * FROM user_writing_memories WHERE memory_id = ?",
                    (mem["memory_id"],),
                ).fetchone()
                return self._row_to_memory(refreshed) if refreshed is not None else None

            # Brand-new pattern: critical activates immediately; major/minor starts in 'observing'
            # (activates automatically on 2nd occurrence, or student can toggle active anytime).
            init_status = "active" if issue.severity == "critical" else "observing"
            mem_id = f"mem_{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO user_writing_memories (
                    memory_id, user_id, discipline, dimension,
                    pattern_summary, pattern_key, evidence_count,
                    source_sessions_json, status, origin, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, 'review_derived', ?, ?)
                """,
                (
                    mem_id,
                    clean_uid,
                    disc,
                    dim,
                    summary,
                    pkey,
                    json.dumps([provenance_entry], ensure_ascii=False),
                    init_status,
                    now,
                    now,
                ),
            )
            created = conn.execute(
                "SELECT * FROM user_writing_memories WHERE memory_id = ?",
                (mem_id,),
            ).fetchone()
        return self._row_to_memory(created) if created is not None else None

    def get_prompt_context(
        self,
        user_id: str,
        *,
        discipline: str = "",
        stage: str = "intake",
        top_k: int = 5,
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        """Return (compact_profile_or_None, top_k_active_memories_for_drafting_or_auditing)."""
        clean_uid = (user_id or "local").strip() or "local"
        prof = self.get_profile(clean_uid)
        has_prompt_fields = any(
            [
                prof["major"].strip(),
                prof["grade_level"].strip(),
                prof["writing_style_notes"].strip(),
                prof["school_template_notes"].strip(),
            ]
        )
        prompt_profile = prof if has_prompt_fields else None

        if stage not in ("drafting", "auditing"):
            return prompt_profile, []

        effective_disc = (discipline or prof["preferred_discipline"] or "").strip()
        allowed_discs = ("general", effective_disc) if effective_disc else ("general",)
        placeholders = ",".join("?" for _ in allowed_discs)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM user_writing_memories
                WHERE user_id = ?
                  AND status = 'active'
                  AND discipline IN ({placeholders})
                ORDER BY evidence_count DESC, updated_at DESC
                LIMIT ?
                """,
                (clean_uid, *allowed_discs, max(1, min(top_k, 10))),
            ).fetchall()
        return prompt_profile, [self._row_to_memory(r) for r in rows]
