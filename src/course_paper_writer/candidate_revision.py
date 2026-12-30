"""Candidate Revision Diff, partial acceptance, rollback, and persistent Locked Blocks (v2.2 §6.5)."""

from __future__ import annotations

import difflib
import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from course_paper_writer.state import LockedBlock, SessionState, SQLiteSessionStore

_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?%?\b")
_FORMULA_RE = re.compile(r"(\$\$[\s\S]+?\$\$|\$[^$\n]+\$|\\[a-zA-Z]+)")
_CITATION_RE = re.compile(r"\[\d{1,2}(?:[-,，]\d{1,2})*\]")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _detect_risk_highlights(old_text: str, new_text: str) -> list[str]:
    """Highlight high-sensitivity academic edits: numbers, formulas, and citations."""
    tags: list[str] = []
    if _NUMBER_RE.findall(old_text) != _NUMBER_RE.findall(new_text):
        tags.append("number")
    if _FORMULA_RE.findall(old_text) != _FORMULA_RE.findall(new_text):
        tags.append("formula")
    if _CITATION_RE.findall(old_text) != _CITATION_RE.findall(new_text):
        tags.append("citation")
    return tags


def compute_paragraph_diff(base_md: str, proposed_md: str) -> list[dict[str, Any]]:
    """Compute paragraph-level structured diff with number/formula/citation risk highlights."""
    base_paras = [p for p in re.split(r"\n\s*\n", (base_md or "").strip()) if p.strip()]
    prop_paras = [p for p in re.split(r"\n\s*\n", (proposed_md or "").strip()) if p.strip()]
    sm = difflib.SequenceMatcher(a=base_paras, b=prop_paras)
    blocks: list[dict[str, Any]] = []
    block_idx = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        old_seg = "\n\n".join(base_paras[i1:i2])
        new_seg = "\n\n".join(prop_paras[j1:j2])
        highlights = [] if tag == "equal" else _detect_risk_highlights(old_seg, new_seg)
        is_low_risk = (
            tag == "replace"
            and not highlights
            and difflib.SequenceMatcher(None, old_seg, new_seg).ratio() >= 0.85
        )
        blocks.append(
            {
                "index": block_idx,
                "op": tag,  # equal | replace | insert | delete
                "old_text": old_seg,
                "new_text": new_seg,
                "highlights": highlights,
                "low_risk_typo_only": is_low_risk,
            }
        )
        block_idx += 1
    return blocks


def reconstruct_from_partial_accept(diff_blocks: list[dict[str, Any]], accepted_indices: set[int]) -> str:
    """Reassemble markdown by keeping new_text for accepted diff blocks and old_text for rejected ones."""
    parts: list[str] = []
    for blk in diff_blocks:
        op = blk["op"]
        idx = int(blk["index"])
        if op == "equal":
            if blk["old_text"].strip():
                parts.append(blk["old_text"].strip())
        elif idx in accepted_indices:
            if blk["new_text"].strip():
                parts.append(blk["new_text"].strip())
        else:
            if blk["old_text"].strip():
                parts.append(blk["old_text"].strip())
    return "\n\n".join(parts).strip()


class CandidateRevisionStore:
    """Manages non-destructive candidate revisions so official drafts stay stable until student approval."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.store = SQLiteSessionStore(db_path)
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
                CREATE TABLE IF NOT EXISTS candidate_revisions (
                    revision_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    section_id TEXT NOT NULL,
                    base_version INTEGER NOT NULL DEFAULT 0,
                    base_content_md TEXT NOT NULL DEFAULT '',
                    proposed_content_md TEXT NOT NULL,
                    diff_blocks_json TEXT NOT NULL DEFAULT '[]',
                    linked_issue_ids_json TEXT NOT NULL DEFAULT '[]',
                    change_note TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    resolved_at TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_cand_rev_session
                    ON candidate_revisions(session_id, section_id, created_at DESC);
                """
            )

    def create_candidate(
        self,
        *,
        session_id: str,
        section_id: str,
        proposed_content_md: str,
        linked_issue_ids: list[str] | None = None,
        change_note: str = "",
        user_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a candidate revision without mutating official section_drafts; enforces locked_blocks."""
        state = self.store.get_or_create_state(session_id, user_id=user_id)
        for blk in state.locked_blocks:
            if blk.section_id == section_id and blk.text.strip() and blk.text.strip() not in proposed_content_md:
                raise ValueError(
                    f"段落锁定拦截：候选修订稿尝试改动章节 `{section_id}` 的已锁定段落 `{blk.block_id}`，已被硬拒。"
                )

        current_draft = self.store.get_section_draft(session_id, section_id)
        base_ver = int(current_draft["version"]) if current_draft else 0
        base_md = str(current_draft["content_md"]) if current_draft else ""

        diff_blocks = compute_paragraph_diff(base_md, proposed_content_md)
        changed_blocks = [b for b in diff_blocks if b["op"] != "equal"]
        all_low_risk = bool(changed_blocks) and all(b["low_risk_typo_only"] for b in changed_blocks)

        rev_id = f"cand_{uuid.uuid4().hex[:12]}"
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO candidate_revisions (
                    revision_id, session_id, section_id, base_version, base_content_md,
                    proposed_content_md, diff_blocks_json, linked_issue_ids_json,
                    change_note, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (
                    rev_id,
                    session_id,
                    section_id,
                    base_ver,
                    base_md,
                    proposed_content_md.strip(),
                    json.dumps(diff_blocks, ensure_ascii=False),
                    json.dumps(linked_issue_ids or [], ensure_ascii=False),
                    change_note,
                    now,
                ),
            )

        rec = self.get_candidate(rev_id) or {"revision_id": rev_id}
        rec["all_low_risk_typo_only"] = all_low_risk

        # Optional student-enabled low-risk typo auto-acceptance (v2.2 §6.5)
        if all_low_risk and state.task_scope and state.task_scope.auto_accept_low_risk_edits:
            return self.accept_candidate(rev_id, user_id=user_id, auto_accepted=True)
        return rec

    def get_candidate(self, revision_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM candidate_revisions WHERE revision_id = ?",
                (revision_id,),
            ).fetchone()
        return self._row_to_cand(row) if row is not None else None

    def list_candidates(self, session_id: str, *, section_id: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if section_id:
                rows = conn.execute(
                    "SELECT * FROM candidate_revisions WHERE session_id = ? AND section_id = ? ORDER BY created_at DESC",
                    (session_id, section_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM candidate_revisions WHERE session_id = ? ORDER BY created_at DESC",
                    (session_id,),
                ).fetchall()
        return [self._row_to_cand(r) for r in rows]

    def accept_candidate(
        self,
        revision_id: str,
        *,
        user_id: str | None = None,
        auto_accepted: bool = False,
    ) -> dict[str, Any]:
        cand = self.get_candidate(revision_id)
        if cand is None:
            raise KeyError(f"未找到候选修订稿 `{revision_id}`。")
        saved = self.store.save_section_draft(
            cand["session_id"],
            section_id=cand["section_id"],
            title="",
            content_md=cand["proposed_content_md"],
            status="revised",
            change_note=cand["change_note"] or ("低风险拼写标点自动采纳" if auto_accepted else f"接受候选修订稿 {revision_id}"),
            resolved_issue_ids=cand["linked_issue_ids"],
            user_id=user_id,
        )
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE candidate_revisions SET status = 'accepted', resolved_at = ? WHERE revision_id = ?",
                (now, revision_id),
            )
        return {"ok": True, "revision_id": revision_id, "auto_accepted": auto_accepted, "saved_draft": saved}

    def accept_partial(
        self,
        revision_id: str,
        *,
        accepted_block_indices: list[int],
        user_id: str | None = None,
    ) -> dict[str, Any]:
        """Recompose a new candidate revision from selected diff blocks and mark for re-review."""
        cand = self.get_candidate(revision_id)
        if cand is None:
            raise KeyError(f"未找到候选修订稿 `{revision_id}`。")
        merged_md = reconstruct_from_partial_accept(cand["diff_blocks"], set(int(i) for i in accepted_block_indices))
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE candidate_revisions SET status = 'partially_recomposed', resolved_at = ? WHERE revision_id = ?",
                (now, revision_id),
            )
        new_cand = self.create_candidate(
            session_id=cand["session_id"],
            section_id=cand["section_id"],
            proposed_content_md=merged_md,
            linked_issue_ids=cand["linked_issue_ids"],
            change_note=f"部分接受 {revision_id} 重组候选稿（待复核）",
            user_id=user_id,
        )
        return {"ok": True, "needs_re_review": True, "candidate": new_cand}

    def reject_candidate(self, revision_id: str) -> dict[str, Any]:
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE candidate_revisions SET status = 'rejected', resolved_at = ? WHERE revision_id = ?",
                (now, revision_id),
            )
            if cur.rowcount == 0:
                raise KeyError(f"未找到候选修订稿 `{revision_id}`。")
        return {"ok": True, "revision_id": revision_id, "status": "rejected"}

    def lock_paragraph(
        self,
        *,
        session_id: str,
        section_id: str,
        text: str,
        reason: str = "",
        user_id: str | None = None,
    ) -> dict[str, Any]:
        state = self.store.get_or_create_state(session_id, user_id=user_id)
        blk = LockedBlock(
            block_id=f"blk_{uuid.uuid4().hex[:8]}",
            section_id=section_id.strip(),
            text=text.strip(),
            reason=reason.strip(),
            locked_at=_utc_now_iso(),
        )
        state.locked_blocks.append(blk)
        self.store.save_state(state, user_id=user_id)
        return {"ok": True, "locked_block": blk.model_dump(), "locked_blocks": [b.model_dump() for b in state.locked_blocks]}

    def unlock_paragraph(
        self,
        *,
        session_id: str,
        block_id: str,
        user_id: str | None = None,
    ) -> dict[str, Any]:
        state = self.store.get_or_create_state(session_id, user_id=user_id)
        before = len(state.locked_blocks)
        state.locked_blocks = [b for b in state.locked_blocks if b.block_id != block_id]
        self.store.save_state(state, user_id=user_id)
        return {"ok": len(state.locked_blocks) < before, "locked_blocks": [b.model_dump() for b in state.locked_blocks]}

    @staticmethod
    def _row_to_cand(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "revision_id": row["revision_id"],
            "session_id": row["session_id"],
            "section_id": row["section_id"],
            "base_version": int(row["base_version"] or 0),
            "base_content_md": row["base_content_md"],
            "proposed_content_md": row["proposed_content_md"],
            "diff_blocks": json.loads(row["diff_blocks_json"] or "[]"),
            "linked_issue_ids": json.loads(row["linked_issue_ids_json"] or "[]"),
            "change_note": row["change_note"],
            "status": row["status"],
            "created_at": row["created_at"],
            "resolved_at": row["resolved_at"],
        }

    def delete_session_candidates(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM candidate_revisions WHERE session_id = ?", (session_id,))
