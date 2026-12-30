"""Lightweight Session RAG powered by SQLite FTS5 + CJK bigram tokenization + graceful fallback (v2.2 §7.1)."""

from __future__ import annotations

import hashlib
import math
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

_CJK_SEQ_RE = re.compile(r"[\u4e00-\u9fff]+")
_ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_SUPPORTED_RAG_EXTS = {".txt", ".md", ".csv", ".tsv", ".pdf", ".docx", ".pptx", ".xlsx", ".py", ".tex", ".json"}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def cjk_bigram_tokenize(text: str) -> str:
    """Produce space-delimited CJK bigrams + ASCII/numeric tokens for accurate Chinese FTS5 matching."""
    tokens: list[str] = []
    for m in _ASCII_TOKEN_RE.finditer(text or ""):
        tok = m.group(0).lower()
        if len(tok) >= 2 or tok.isdigit():
            tokens.append(tok)
    for m in _CJK_SEQ_RE.finditer(text or ""):
        seq = m.group(0)
        if len(seq) == 1:
            tokens.append(seq)
        else:
            for i in range(len(seq) - 1):
                tokens.append(seq[i : i + 2])
    return " ".join(tokens)


def _chunk_text(text: str, *, chunk_size: int = 480, overlap: int = 80) -> list[str]:
    clean = re.sub(r"\r\n?", "\n", text or "").strip()
    if not clean:
        return []
    if len(clean) <= chunk_size:
        return [clean]
    chunks: list[str] = []
    step = max(120, chunk_size - overlap)
    for start in range(0, len(clean), step):
        seg = clean[start : start + chunk_size].strip()
        if seg:
            chunks.append(seg)
        if start + chunk_size >= len(clean):
            break
    return chunks


def _extract_document_segments(path: Path) -> tuple[list[tuple[str, str]], list[str]]:
    """Extract (location_label, segment_text) tuples by file type, with scanned-PDF OCR hint."""
    ext = path.suffix.lower()
    warnings: list[str] = []
    segments: list[tuple[str, str]] = []

    if ext in {".txt", ".md", ".py", ".tex", ".json", ".csv", ".tsv"}:
        raw = path.read_text(encoding="utf-8", errors="replace")
        lines = raw.splitlines()
        block_lines: list[str] = []
        start_line = 1
        cur_chars = 0
        for idx, ln in enumerate(lines, start=1):
            block_lines.append(ln)
            cur_chars += len(ln) + 1
            if cur_chars >= 480:
                segments.append((f"L{start_line}-L{idx}", "\n".join(block_lines)))
                block_lines = lines[max(0, idx - 2) : idx]
                start_line = max(1, idx - 1)
                cur_chars = sum(len(x) + 1 for x in block_lines)
        if block_lines:
            segments.append((f"L{start_line}-L{len(lines)}", "\n".join(block_lines)))
        return segments, warnings

    if ext == ".pdf":
        try:
            import fitz  # type: ignore[import-not-found]

            doc = fitz.open(str(path))
            empty_pages = 0
            try:
                for pno in range(len(doc)):
                    txt = (doc[pno].get_text("text") or "").strip()
                    if not txt:
                        empty_pages += 1
                        continue
                    for c_idx, ch in enumerate(_chunk_text(txt), start=1):
                        loc = f"page={pno + 1}" if c_idx == 1 else f"page={pno + 1}#part{c_idx}"
                        segments.append((loc, ch))
                if len(doc) > 0 and empty_pages / len(doc) >= 0.6:
                    warnings.append(
                        f"PDF `{path.name}` 包含大量无文本层页面（{empty_pages}/{len(doc)} 页），疑似扫描件，建议启用 OCR 后再检索。"
                    )
            finally:
                doc.close()
        except ImportError:
            warnings.append("未安装 PyMuPDF，跳过 PDF 文本提取。")
        return segments, warnings

    if ext == ".docx":
        try:
            from docx import Document  # type: ignore[import-not-found]

            doc = Document(str(path))
            cur_heading = "正文"
            buf: list[str] = []
            buf_chars = 0
            for p in doc.paragraphs:
                txt = (p.text or "").strip()
                if not txt:
                    continue
                if p.style and p.style.name and p.style.name.lower().startswith("heading"):
                    if buf:
                        segments.append((f"section={cur_heading}", "\n".join(buf)))
                        buf, buf_chars = [], 0
                    cur_heading = txt[:40]
                buf.append(txt)
                buf_chars += len(txt)
                if buf_chars >= 480:
                    segments.append((f"section={cur_heading}", "\n".join(buf)))
                    buf, buf_chars = [], 0
            if buf:
                segments.append((f"section={cur_heading}", "\n".join(buf)))
        except ImportError:
            warnings.append("未安装 python-docx，跳过 DOCX 索引。")
        return segments, warnings

    if ext == ".pptx":
        try:
            from pptx import Presentation  # type: ignore[import-not-found]

            prs = Presentation(str(path))
            for idx, slide in enumerate(prs.slides, start=1):
                parts = [
                    sh.text_frame.text.strip()
                    for sh in slide.shapes
                    if getattr(sh, "has_text_frame", False) and (sh.text_frame.text or "").strip()
                ]
                if parts:
                    segments.append((f"slide={idx}", "\n".join(parts)))
        except ImportError:
            warnings.append("未安装 python-pptx，跳过 PPTX 索引。")
        return segments, warnings

    if ext == ".xlsx":
        try:
            import openpyxl

            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            try:
                for sheet in wb.sheetnames:
                    ws = wb[sheet]
                    rows_txt: list[str] = []
                    for r_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                        if r_idx > 120:
                            break
                        vals = [str(c).strip() for c in row if c is not None and str(c).strip()]
                        if vals:
                            rows_txt.append(" | ".join(vals))
                    if rows_txt:
                        for c_idx, ch in enumerate(_chunk_text("\n".join(rows_txt)), start=1):
                            segments.append((f"sheet={sheet}#part{c_idx}", ch))
            finally:
                wb.close()
        except ImportError:
            warnings.append("未安装 openpyxl，跳过 XLSX 索引。")
        return segments, warnings

    return segments, warnings


class SessionRAGIndex:
    """SQLite FTS5 cross-document index scoped to session_id, with automatic fallback when FTS5 is absent."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.fts5_available = False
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
                CREATE TABLE IF NOT EXISTS rag_chunks (
                    chunk_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    file_sha256 TEXT NOT NULL,
                    location TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tokens_text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_rag_chunks_session_file
                    ON rag_chunks(session_id, file_name);
                CREATE TABLE IF NOT EXISTS rag_file_state (
                    session_id TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    file_sha256 TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    ocr_warning TEXT NOT NULL DEFAULT '',
                    indexed_at TEXT NOT NULL,
                    PRIMARY KEY (session_id, file_name)
                );
                """
            )
            try:
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS rag_chunks_fts USING fts5(
                        tokens_text,
                        session_id UNINDEXED,
                        file_name UNINDEXED,
                        chunk_id UNINDEXED
                    )
                    """
                )
                self.fts5_available = True
            except sqlite3.OperationalError:
                self.fts5_available = False

    def index_file(self, session_id: str, file_path: Path, *, force: bool = False) -> dict[str, Any]:
        """Index or incrementally re-index a file when its SHA-256 hash changes (clears stale chunks)."""
        resolved = Path(file_path).resolve()
        if not resolved.is_file():
            return {"ok": False, "error": f"文件不存在：{resolved}"}
        if resolved.suffix.lower() not in _SUPPORTED_RAG_EXTS:
            return {"ok": True, "skipped": True, "file_name": resolved.name, "chunks": 0}

        digest = _sha256_file(resolved)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT file_sha256, chunk_count FROM rag_file_state WHERE session_id = ? AND file_name = ?",
                (session_id, resolved.name),
            ).fetchone()
            if row is not None and row["file_sha256"] == digest and not force:
                return {"ok": True, "reused": True, "file_name": resolved.name, "chunks": int(row["chunk_count"])}

        segments, warnings = _extract_document_segments(resolved)
        now = _utc_now_iso()

        with self._connect() as conn:
            # Remove stale chunks for replaced same-name file
            old_ids = [
                r["chunk_id"]
                for r in conn.execute(
                    "SELECT chunk_id FROM rag_chunks WHERE session_id = ? AND file_name = ?",
                    (session_id, resolved.name),
                ).fetchall()
            ]
            if old_ids and self.fts5_available:
                conn.execute(
                    "DELETE FROM rag_chunks_fts WHERE session_id = ? AND file_name = ?",
                    (session_id, resolved.name),
                )
            conn.execute(
                "DELETE FROM rag_chunks WHERE session_id = ? AND file_name = ?",
                (session_id, resolved.name),
            )

            for loc, seg_text in segments:
                tok_text = cjk_bigram_tokenize(seg_text)
                cur = conn.execute(
                    """
                    INSERT INTO rag_chunks (session_id, file_name, file_sha256, location, content, tokens_text, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (session_id, resolved.name, digest, loc, seg_text, tok_text, now),
                )
                cid = int(cur.lastrowid or 0)
                if self.fts5_available and tok_text:
                    conn.execute(
                        "INSERT INTO rag_chunks_fts (tokens_text, session_id, file_name, chunk_id) VALUES (?, ?, ?, ?)",
                        (tok_text, session_id, resolved.name, cid),
                    )

            conn.execute(
                """
                INSERT INTO rag_file_state (session_id, file_name, file_sha256, chunk_count, ocr_warning, indexed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id, file_name) DO UPDATE SET
                    file_sha256 = excluded.file_sha256,
                    chunk_count = excluded.chunk_count,
                    ocr_warning = excluded.ocr_warning,
                    indexed_at = excluded.indexed_at
                """,
                (session_id, resolved.name, digest, len(segments), "；".join(warnings), now),
            )

        return {
            "ok": True,
            "file_name": resolved.name,
            "sha256": digest,
            "chunks": len(segments),
            "warnings": warnings,
            "engine": "fts5" if self.fts5_available else "fallback_token",
        }

    def ensure_session_indexed(self, session_id: str, session_upload_dir: Path) -> list[dict[str, Any]]:
        """Lazy index backfill for legacy sessions or newly added files in uploads/<session_id>."""
        if not session_upload_dir.is_dir():
            return []
        results: list[dict[str, Any]] = []
        for p in sorted(session_upload_dir.iterdir()):
            if p.is_file() and p.suffix.lower() in _SUPPORTED_RAG_EXTS:
                results.append(self.index_file(session_id, p))
        return results

    def search(
        self,
        session_id: str,
        query: str,
        *,
        top_k: int = 8,
        session_upload_dir: Path | None = None,
        use_fts5: bool | None = None,
    ) -> dict[str, Any]:
        """Search across all indexed session documents with multi-file balanced reranking."""
        if session_upload_dir is not None:
            self.ensure_session_indexed(session_id, session_upload_dir)

        q_tokens = [t for t in cjk_bigram_tokenize(query).split() if t]
        if not q_tokens:
            return {"ok": True, "query": query, "engine": "empty", "hits": []}

        engine_fts = self.fts5_available if use_fts5 is None else (use_fts5 and self.fts5_available)
        candidates: list[dict[str, Any]] = []

        with self._connect() as conn:
            if engine_fts:
                # OR query over unique CJK bigrams & ASCII tokens, ranked by BM25
                uniq_toks = list(dict.fromkeys(q_tokens))[:24]
                fts_expr = " OR ".join(f'"{t}"' for t in uniq_toks)
                try:
                    rows = conn.execute(
                        """
                        SELECT c.chunk_id, c.file_name, c.file_sha256, c.location, c.content,
                               bm25(rag_chunks_fts) AS rank_score
                        FROM rag_chunks_fts
                        JOIN rag_chunks c ON c.chunk_id = rag_chunks_fts.chunk_id
                        WHERE rag_chunks_fts MATCH ? AND rag_chunks_fts.session_id = ?
                        ORDER BY rank_score ASC
                        LIMIT ?
                        """,
                        (fts_expr, session_id, max(top_k * 4, 24)),
                    ).fetchall()
                    for r in rows:
                        # bm25 returns negative values (more negative = better)
                        candidates.append(
                            {
                                "chunk_id": r["chunk_id"],
                                "file_name": r["file_name"],
                                "sha256": r["file_sha256"],
                                "location": r["location"],
                                "content": r["content"],
                                "score": round(-float(r["rank_score"] or 0.0), 4),
                            }
                        )
                except sqlite3.OperationalError:
                    engine_fts = False

            if not engine_fts:
                # Graceful token overlap TF scoring fallback (zero FTS5 dependency)
                rows = conn.execute(
                    "SELECT chunk_id, file_name, file_sha256, location, content, tokens_text FROM rag_chunks WHERE session_id = ?",
                    (session_id,),
                ).fetchall()
                q_set = set(q_tokens)
                for r in rows:
                    doc_toks = Counter((r["tokens_text"] or "").split())
                    overlap = sum(math.log1p(doc_toks[t]) for t in q_set if t in doc_toks)
                    if overlap > 0:
                        candidates.append(
                            {
                                "chunk_id": r["chunk_id"],
                                "file_name": r["file_name"],
                                "sha256": r["file_sha256"],
                                "location": r["location"],
                                "content": r["content"],
                                "score": round(overlap, 4),
                            }
                        )
                candidates.sort(key=lambda x: x["score"], reverse=True)

            ocr_rows = conn.execute(
                "SELECT file_name, ocr_warning FROM rag_file_state WHERE session_id = ? AND ocr_warning != ''",
                (session_id,),
            ).fetchall()
            ocr_warnings = [r["ocr_warning"] for r in ocr_rows]

        # Multi-file balanced reranking: apply gentle per-file diversity decay so one long file doesn't crowd out others
        per_file_seen: Counter[str] = Counter()
        reranked: list[dict[str, Any]] = []
        for item in candidates:
            fname = item["file_name"]
            rank_in_file = per_file_seen[fname]
            per_file_seen[fname] += 1
            balanced_score = item["score"] / (1.0 + 0.35 * rank_in_file)
            reranked.append({**item, "balanced_score": round(balanced_score, 4)})

        reranked.sort(key=lambda x: x["balanced_score"], reverse=True)
        return {
            "ok": True,
            "query": query,
            "engine": "fts5" if engine_fts else "fallback_token",
            "hit_count": min(len(reranked), top_k),
            "hits": reranked[:top_k],
            "warnings": ocr_warnings,
        }

    def delete_session_index(self, session_id: str) -> None:
        """Cascade cleanup when a session is deleted."""
        with self._connect() as conn:
            if self.fts5_available:
                conn.execute("DELETE FROM rag_chunks_fts WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM rag_chunks WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM rag_file_state WHERE session_id = ?", (session_id,))
