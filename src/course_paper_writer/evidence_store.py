"""Unified Academic Evidence Store, Claim-Evidence Links, Content-Frozen ManuscriptSnapshot,
ReviewRun ledger, and DeliveryRun history (v2.2 §4)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Literal

from course_paper_writer.session_runtime import sha256_file
from course_paper_writer.state import DeliveryLevel, SessionState, SQLiteSessionStore

SupportStatus = Literal["supported", "partial", "contradicted", "insufficient"]
CalculationScope = Literal["full", "sampled", "filtered"]
ReviewerBackendKind = Literal["api", "local_cli", "rule_only"]
ReviewExecStatus = Literal["succeeded", "degraded", "failed"]

_IMAGE_LINK_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_str(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class EvidenceStore:
    """SQLite persistence for evidences, claims, claim-evidence links, snapshots, review runs, and delivery runs."""

    def __init__(self, db_path: Path, *, archive_dir: Path | None = None) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.archive_dir = archive_dir or (self.db_path.parent / "snapshot_blobs")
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
                CREATE TABLE IF NOT EXISTS session_evidences (
                    evidence_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    source_file TEXT NOT NULL DEFAULT '',
                    source_version INTEGER NOT NULL DEFAULT 1,
                    sha256 TEXT NOT NULL DEFAULT '',
                    location TEXT NOT NULL DEFAULT '',
                    calculation_id TEXT NOT NULL DEFAULT '',
                    total_rows INTEGER NOT NULL DEFAULT 0,
                    processed_rows INTEGER NOT NULL DEFAULT 0,
                    is_truncated INTEGER NOT NULL DEFAULT 0,
                    actual_sheet_name TEXT NOT NULL DEFAULT '',
                    calculation_scope TEXT NOT NULL DEFAULT 'full',
                    verification_status TEXT NOT NULL DEFAULT 'unverified',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    is_stale INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_evidences_session
                    ON session_evidences(session_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS claims (
                    claim_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    section_id TEXT NOT NULL DEFAULT '',
                    claim_text TEXT NOT NULL,
                    claim_version INTEGER NOT NULL DEFAULT 1,
                    linked_rubrics_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_claims_session ON claims(session_id, section_id);

                CREATE TABLE IF NOT EXISTS claim_evidence_links (
                    link_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    claim_id TEXT NOT NULL,
                    evidence_id TEXT NOT NULL,
                    support_status TEXT NOT NULL DEFAULT 'insufficient',
                    supporting_excerpt TEXT NOT NULL DEFAULT '',
                    source_location TEXT NOT NULL DEFAULT '',
                    verified_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_claim_links_session
                    ON claim_evidence_links(session_id, claim_id);

                CREATE TABLE IF NOT EXISTS manuscript_snapshots (
                    snapshot_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    delivery_level TEXT NOT NULL DEFAULT 'for_review',
                    ordered_section_versions_json TEXT NOT NULL,
                    frozen_assembled_markdown TEXT NOT NULL,
                    assembled_markdown_hash TEXT NOT NULL,
                    references_hash TEXT NOT NULL,
                    figures_manifest_json TEXT NOT NULL DEFAULT '[]',
                    evidence_version TEXT NOT NULL DEFAULT '',
                    assignment_version TEXT NOT NULL DEFAULT '',
                    citation_style TEXT NOT NULL DEFAULT 'gbt7714',
                    template_version TEXT NOT NULL DEFAULT '',
                    blocked_references_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_snapshots_session
                    ON manuscript_snapshots(session_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS review_runs (
                    review_run_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL DEFAULT '',
                    review_scope TEXT NOT NULL DEFAULT 'full',
                    reviewer_backend TEXT NOT NULL DEFAULT 'rule_only',
                    execution_status TEXT NOT NULL DEFAULT 'succeeded',
                    checked_sections_json TEXT NOT NULL DEFAULT '[]',
                    issue_count INTEGER NOT NULL DEFAULT 0,
                    critical_count INTEGER NOT NULL DEFAULT 0,
                    summary TEXT NOT NULL DEFAULT '',
                    degraded_reason TEXT NOT NULL DEFAULT '',
                    stale INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_review_runs_session
                    ON review_runs(session_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS delivery_runs (
                    delivery_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL,
                    state_revision INTEGER NOT NULL DEFAULT 1,
                    delivery_level TEXT NOT NULL,
                    files_manifest_json TEXT NOT NULL DEFAULT '[]',
                    validation_result_json TEXT NOT NULL DEFAULT '{}',
                    waivers_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'staging',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_delivery_runs_session
                    ON delivery_runs(session_id, created_at DESC);
                """
            )

    # === Evidences ===
    def add_evidence(
        self,
        *,
        session_id: str,
        source_type: str,
        source_file: str = "",
        source_version: int = 1,
        sha256: str = "",
        location: str = "",
        calculation_id: str = "",
        total_rows: int = 0,
        processed_rows: int = 0,
        is_truncated: bool = False,
        actual_sheet_name: str = "",
        calculation_scope: CalculationScope = "full",
        verification_status: str = "unverified",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        eid = f"ev_{uuid.uuid4().hex[:12]}"
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO session_evidences (
                    evidence_id, session_id, source_type, source_file, source_version, sha256,
                    location, calculation_id, total_rows, processed_rows, is_truncated,
                    actual_sheet_name, calculation_scope, verification_status, metadata_json,
                    is_stale, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    eid,
                    session_id,
                    source_type,
                    source_file,
                    int(source_version),
                    sha256,
                    location,
                    calculation_id,
                    int(total_rows),
                    int(processed_rows),
                    1 if is_truncated else 0,
                    actual_sheet_name,
                    calculation_scope,
                    verification_status,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    now,
                ),
            )
        return self.get_evidence(eid) or {"evidence_id": eid}

    def get_evidence(self, evidence_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM session_evidences WHERE evidence_id = ?", (evidence_id,)).fetchone()
        return self._row_to_evidence(row) if row is not None else None

    def list_evidences(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM session_evidences WHERE session_id = ? ORDER BY created_at DESC",
                (session_id,),
            ).fetchall()
        return [self._row_to_evidence(r) for r in rows]

    def mark_source_stale(self, session_id: str, source_file: str) -> int:
        base = Path(source_file).name
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE session_evidences SET is_stale = 1 WHERE session_id = ? AND (source_file = ? OR source_file LIKE ?)",
                (session_id, base, f"%/{base}"),
            )
            return int(cur.rowcount or 0)

    def get_evidence_version_hash(self, session_id: str) -> str:
        items = self.list_evidences(session_id)
        sig = [
            (e["evidence_id"], e["sha256"], e["calculation_scope"], e["verification_status"], e["is_stale"])
            for e in items
        ]
        return _sha256_str(json.dumps(sig, ensure_ascii=False))[:16]

    @staticmethod
    def _row_to_evidence(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "evidence_id": row["evidence_id"],
            "session_id": row["session_id"],
            "source_type": row["source_type"],
            "source_file": row["source_file"],
            "source_version": int(row["source_version"] or 1),
            "sha256": row["sha256"],
            "location": row["location"],
            "calculation_id": row["calculation_id"],
            "total_rows": int(row["total_rows"] or 0),
            "processed_rows": int(row["processed_rows"] or 0),
            "is_truncated": bool(row["is_truncated"]),
            "actual_sheet_name": row["actual_sheet_name"],
            "calculation_scope": row["calculation_scope"],
            "verification_status": row["verification_status"],
            "metadata": json.loads(row["metadata_json"] or "{}"),
            "is_stale": bool(row["is_stale"]),
            "created_at": row["created_at"],
        }

    # === Claims & Claim-Evidence Links ===
    def add_claim(
        self,
        *,
        session_id: str,
        section_id: str,
        claim_text: str,
        linked_rubrics: list[str] | None = None,
    ) -> dict[str, Any]:
        cid = f"clm_{uuid.uuid4().hex[:12]}"
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO claims (claim_id, session_id, section_id, claim_text, claim_version, linked_rubrics_json, created_at)
                VALUES (?, ?, ?, ?, 1, ?, ?)
                """,
                (cid, session_id, section_id, claim_text.strip(), json.dumps(linked_rubrics or [], ensure_ascii=False), now),
            )
        return {
            "claim_id": cid,
            "session_id": session_id,
            "section_id": section_id,
            "claim_text": claim_text.strip(),
            "claim_version": 1,
            "linked_rubrics": linked_rubrics or [],
            "created_at": now,
        }

    def link_claim_evidence(
        self,
        *,
        session_id: str,
        claim_id: str,
        evidence_id: str,
        support_status: SupportStatus,
        supporting_excerpt: str = "",
        source_location: str = "",
    ) -> dict[str, Any]:
        lid = f"lnk_{uuid.uuid4().hex[:12]}"
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO claim_evidence_links (
                    link_id, session_id, claim_id, evidence_id, support_status,
                    supporting_excerpt, source_location, verified_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (lid, session_id, claim_id, evidence_id, support_status, supporting_excerpt, source_location, now),
            )
        return {
            "link_id": lid,
            "session_id": session_id,
            "claim_id": claim_id,
            "evidence_id": evidence_id,
            "support_status": support_status,
            "supporting_excerpt": supporting_excerpt,
            "source_location": source_location,
            "verified_at": now,
        }

    def list_claims_with_links(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            claim_rows = conn.execute(
                "SELECT * FROM claims WHERE session_id = ? ORDER BY created_at ASC",
                (session_id,),
            ).fetchall()
            link_rows = conn.execute(
                "SELECT * FROM claim_evidence_links WHERE session_id = ? ORDER BY verified_at DESC",
                (session_id,),
            ).fetchall()
        links_by_claim: dict[str, list[dict[str, Any]]] = {}
        for lr in link_rows:
            links_by_claim.setdefault(lr["claim_id"], []).append(dict(lr))
        out: list[dict[str, Any]] = []
        for cr in claim_rows:
            out.append(
                {
                    "claim_id": cr["claim_id"],
                    "session_id": cr["session_id"],
                    "section_id": cr["section_id"],
                    "claim_text": cr["claim_text"],
                    "claim_version": int(cr["claim_version"] or 1),
                    "linked_rubrics": json.loads(cr["linked_rubrics_json"] or "[]"),
                    "links": links_by_claim.get(cr["claim_id"], []),
                    "created_at": cr["created_at"],
                }
            )
        return out

    # === Content-Frozen ManuscriptSnapshot ===
    def _archive_figure_asset(self, raw_ref: str, search_roots: list[Path]) -> dict[str, Any]:
        clean = raw_ref.strip().strip("<>").split("?")[0]
        if clean.startswith(("http://", "https://", "data:")):
            return {"ref": clean, "resolved": False, "sha256": "", "archived_path": ""}
        p = Path(clean)
        cand_list = [p.resolve()] if p.is_absolute() else [(r / p).resolve() for r in search_roots]
        for cand in cand_list:
            if cand.is_file():
                digest = sha256_file(cand)
                bucket = self.archive_dir / digest[:2]
                bucket.mkdir(parents=True, exist_ok=True)
                archived = bucket / f"{digest}{cand.suffix.lower()}"
                if not archived.is_file():
                    shutil.copy2(cand, archived)
                return {
                    "ref": clean,
                    "file_name": cand.name,
                    "resolved": True,
                    "sha256": digest,
                    "archived_path": str(archived),
                }
        return {"ref": clean, "file_name": p.name, "resolved": False, "sha256": "", "archived_path": ""}

    def create_manuscript_snapshot(
        self,
        *,
        state: SessionState,
        store: SQLiteSessionStore,
        search_roots: list[Path],
        delivery_level: DeliveryLevel = "for_review",
        template_path: Path | None = None,
    ) -> dict[str, Any]:
        """Freeze ordered drafts, bibliography, figures manifest, evidences, assignment, and template into an immutable snapshot."""
        assembled = store.assemble_full_draft_markdown(
            state.session_id,
            delivery_level=delivery_level,
        )
        frozen_md = str(assembled.get("markdown") or "")
        ordered_versions = [
            {"section_id": s["section_id"], "version": int(s["version"]), "word_count": int(s["word_count"])}
            for s in (assembled.get("sections") or [])
        ]
        md_hash = _sha256_str(frozen_md)
        refs_payload = [
            {
                "ref_index": r.ref_index,
                "doi": r.doi,
                "title": r.title,
                "citation": r.formatted_citation,
                "verification_status": r.verification_status,
                "existence_status": r.existence_status,
                "metadata_status": r.metadata_status,
            }
            for r in sorted(state.verified_references, key=lambda x: x.ref_index)
        ]
        refs_hash = _sha256_str(json.dumps(refs_payload, ensure_ascii=False))

        figures_manifest: list[dict[str, Any]] = []
        seen_fig: set[str] = set()
        for m in _IMAGE_LINK_RE.finditer(frozen_md):
            raw_ref = m.group(1).strip()
            if raw_ref and raw_ref not in seen_fig:
                seen_fig.add(raw_ref)
                figures_manifest.append(self._archive_figure_asset(raw_ref, search_roots))

        ev_ver = self.get_evidence_version_hash(state.session_id)
        assign_payload = {
            "brief": state.assignment_brief.model_dump() if state.assignment_brief else None,
            "rubrics": [r.model_dump() for r in state.rubric_items],
        }
        assign_ver = _sha256_str(json.dumps(assign_payload, ensure_ascii=False))[:16]
        tpl_ver = sha256_file(template_path)[:16] if (template_path and template_path.is_file()) else "default"

        # Deterministic content-derived snapshot_id so identical content hashes to the same snapshot
        fingerprint = _sha256_str(
            json.dumps(
                {
                    "session_id": state.session_id,
                    "sections": ordered_versions,
                    "md_hash": md_hash,
                    "refs_hash": refs_hash,
                    "figures": [(f["ref"], f["sha256"]) for f in figures_manifest],
                    "ev_ver": ev_ver,
                    "assign_ver": assign_ver,
                    "citation_style": state.project_meta.citation_style,
                    "tpl_ver": tpl_ver,
                },
                sort_keys=True,
                ensure_ascii=False,
            )
        )[:16]
        snapshot_id = f"snap_{fingerprint}"
        now = _utc_now_iso()

        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO manuscript_snapshots (
                    snapshot_id, session_id, delivery_level, ordered_section_versions_json,
                    frozen_assembled_markdown, assembled_markdown_hash, references_hash,
                    figures_manifest_json, evidence_version, assignment_version,
                    citation_style, template_version, blocked_references_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot_id,
                    state.session_id,
                    delivery_level,
                    json.dumps(ordered_versions, ensure_ascii=False),
                    frozen_md,
                    md_hash,
                    refs_hash,
                    json.dumps(figures_manifest, ensure_ascii=False),
                    ev_ver,
                    assign_ver,
                    state.project_meta.citation_style,
                    tpl_ver,
                    json.dumps(assembled.get("blocked_references") or [], ensure_ascii=False),
                    now,
                ),
            )
            # Mark any prior ReviewRun pointing to a different snapshot_id as stale
            conn.execute(
                "UPDATE review_runs SET stale = 1 WHERE session_id = ? AND snapshot_id != ?",
                (state.session_id, snapshot_id),
            )

        state.active_snapshot_id = snapshot_id
        return self.get_snapshot(snapshot_id) or {"snapshot_id": snapshot_id, "frozen_assembled_markdown": frozen_md}

    def get_snapshot(self, snapshot_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM manuscript_snapshots WHERE snapshot_id = ?",
                (snapshot_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "snapshot_id": row["snapshot_id"],
            "session_id": row["session_id"],
            "delivery_level": row["delivery_level"],
            "ordered_section_versions": json.loads(row["ordered_section_versions_json"] or "[]"),
            "frozen_assembled_markdown": row["frozen_assembled_markdown"],
            "assembled_markdown_hash": row["assembled_markdown_hash"],
            "references_hash": row["references_hash"],
            "figures_manifest": json.loads(row["figures_manifest_json"] or "[]"),
            "evidence_version": row["evidence_version"],
            "assignment_version": row["assignment_version"],
            "citation_style": row["citation_style"],
            "template_version": row["template_version"],
            "blocked_references": json.loads(row["blocked_references_json"] or "[]"),
            "created_at": row["created_at"],
        }

    # === Review Runs ===
    def record_review_run(
        self,
        *,
        session_id: str,
        snapshot_id: str,
        review_scope: Literal["full", "section", "cross_section", "adhoc_preview"],
        reviewer_backend: ReviewerBackendKind,
        execution_status: ReviewExecStatus,
        checked_sections: list[str],
        issue_count: int,
        critical_count: int,
        summary: str = "",
        degraded_reason: str = "",
    ) -> dict[str, Any]:
        run_id = f"rev_{uuid.uuid4().hex[:12]}"
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO review_runs (
                    review_run_id, session_id, snapshot_id, review_scope, reviewer_backend,
                    execution_status, checked_sections_json, issue_count, critical_count,
                    summary, degraded_reason, stale, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    run_id,
                    session_id,
                    snapshot_id,
                    review_scope,
                    reviewer_backend,
                    execution_status,
                    json.dumps(checked_sections, ensure_ascii=False),
                    int(issue_count),
                    int(critical_count),
                    summary,
                    degraded_reason,
                    now,
                ),
            )
        return self.get_review_run(run_id) or {"review_run_id": run_id}

    def get_review_run(self, review_run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM review_runs WHERE review_run_id = ?", (review_run_id,)).fetchone()
        return self._row_to_review_run(row) if row is not None else None

    def get_latest_valid_review_run(self, session_id: str, snapshot_id: str) -> dict[str, Any] | None:
        if not snapshot_id:
            return None
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM review_runs
                WHERE session_id = ? AND snapshot_id = ? AND review_scope = 'full' AND stale = 0
                ORDER BY created_at DESC LIMIT 1
                """,
                (session_id, snapshot_id),
            ).fetchone()
        return self._row_to_review_run(row) if row is not None else None

    def list_review_runs(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM review_runs WHERE session_id = ? ORDER BY created_at DESC LIMIT 20",
                (session_id,),
            ).fetchall()
        return [self._row_to_review_run(r) for r in rows]

    @staticmethod
    def _row_to_review_run(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "review_run_id": row["review_run_id"],
            "session_id": row["session_id"],
            "snapshot_id": row["snapshot_id"],
            "review_scope": row["review_scope"],
            "reviewer_backend": row["reviewer_backend"],
            "execution_status": row["execution_status"],
            "checked_sections": json.loads(row["checked_sections_json"] or "[]"),
            "issue_count": int(row["issue_count"] or 0),
            "critical_count": int(row["critical_count"] or 0),
            "summary": row["summary"],
            "degraded_reason": row["degraded_reason"],
            "stale": bool(row["stale"]),
            "created_at": row["created_at"],
        }

    # === Delivery Runs ===
    def record_delivery_run(
        self,
        *,
        session_id: str,
        snapshot_id: str,
        state_revision: int,
        delivery_level: DeliveryLevel,
        files_manifest: list[dict[str, Any]],
        validation_result: dict[str, Any],
        waivers: list[dict[str, Any]],
        status: Literal["staging", "published", "superseded", "failed"],
        delivery_id: str | None = None,
    ) -> dict[str, Any]:
        did = delivery_id or f"dlv_{uuid.uuid4().hex[:12]}"
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO delivery_runs (
                    delivery_id, session_id, snapshot_id, state_revision, delivery_level,
                    files_manifest_json, validation_result_json, waivers_json, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(delivery_id) DO UPDATE SET
                    files_manifest_json = excluded.files_manifest_json,
                    validation_result_json = excluded.validation_result_json,
                    waivers_json = excluded.waivers_json,
                    status = excluded.status
                """,
                (
                    did,
                    session_id,
                    snapshot_id,
                    int(state_revision),
                    delivery_level,
                    json.dumps(files_manifest, ensure_ascii=False),
                    json.dumps(validation_result, ensure_ascii=False),
                    json.dumps(waivers, ensure_ascii=False),
                    status,
                    now,
                ),
            )
        return self.get_delivery_run(did) or {"delivery_id": did, "status": status}

    def get_delivery_run(self, delivery_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM delivery_runs WHERE delivery_id = ?", (delivery_id,)).fetchone()
        if row is None:
            return None
        return {
            "delivery_id": row["delivery_id"],
            "session_id": row["session_id"],
            "snapshot_id": row["snapshot_id"],
            "state_revision": int(row["state_revision"] or 1),
            "delivery_level": row["delivery_level"],
            "files_manifest": json.loads(row["files_manifest_json"] or "[]"),
            "validation_result": json.loads(row["validation_result_json"] or "{}"),
            "waivers": json.loads(row["waivers_json"] or "[]"),
            "status": row["status"],
            "created_at": row["created_at"],
        }

    def list_delivery_runs(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM delivery_runs WHERE session_id = ? ORDER BY created_at DESC LIMIT 20",
                (session_id,),
            ).fetchall()
        return [
            {
                "delivery_id": r["delivery_id"],
                "session_id": r["session_id"],
                "snapshot_id": r["snapshot_id"],
                "state_revision": int(r["state_revision"] or 1),
                "delivery_level": r["delivery_level"],
                "files_manifest": json.loads(r["files_manifest_json"] or "[]"),
                "validation_result": json.loads(r["validation_result_json"] or "{}"),
                "waivers": json.loads(r["waivers_json"] or "[]"),
                "status": r["status"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def delete_session_evidence(self, session_id: str) -> None:
        with self._connect() as conn:
            for tbl in (
                "session_evidences",
                "claims",
                "claim_evidence_links",
                "manuscript_snapshots",
                "review_runs",
                "delivery_runs",
            ):
                conn.execute(f"DELETE FROM {tbl} WHERE session_id = ?", (session_id,))
