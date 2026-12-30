"""Phase 1 runtime tests: CAS optimistic lock, schema migration idempotency, SessionFileService,
TaskScope enforcement, strict read-only tools, persistent approvals, and telemetry."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest

from course_paper_writer.config import Settings
from course_paper_writer.prompts import PromptManager
from course_paper_writer.server.broker import ApprovalRegistry
from course_paper_writer.session_runtime import (
    SessionFileService,
    SessionLockManager,
    SessionRuntimeStore,
    StateConflictError,
)
from course_paper_writer.state import SessionState, SQLiteSessionStore, migrate_legacy_state_dict
from course_paper_writer.task_scope import TaskScope, strip_server_only_args
from course_paper_writer.telemetry import TelemetryStore, TokenUsage, call_llm_single_retry
from course_paper_writer.tool_specs import get_strict_read_only_tools
from course_paper_writer.tools import ToolRegistry


def test_legacy_sqlite_migration_creates_backup_and_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_sessions.db"
    # Create a v0.4.10 v1 database (no schema_version table, no state_revision column)
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL DEFAULT 'local',
            state_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    v1_state = {
        "session_id": "old_1",
        "stage": "auditing",
        "project_meta": {"course_name": "经济学", "discipline": "econ_mgmt", "discipline_confirmed": True},
        "verified_references": [
            {"ref_index": 1, "title": "旧文献", "formatted_citation": "旧文献[J].", "source": "academic_search", "verification_status": "verified"}
        ],
        "review_issues": [
            {"issue_id": "ISS-1", "dimension": "logic", "problem": "旧问题", "status": "accepted", "decision_note": "原备注"}
        ],
    }
    conn.execute(
        "INSERT INTO sessions (session_id, user_id, state_json, updated_at) VALUES (?, ?, ?, ?)",
        ("old_1", "u1", json.dumps(v1_state, ensure_ascii=False), "2026-01-01T00:00:00Z"),
    )
    conn.commit()
    conn.close()

    # First init triggers automatic backup + migration
    store = SQLiteSessionStore(db_path)
    backups_after_first = list(tmp_path.glob("legacy_sessions.db.bak.*"))
    assert len(backups_after_first) == 1

    loaded = store.load_state("old_1", user_id="u1")
    assert loaded is not None
    assert loaded.schema_version == 2
    assert loaded.project_meta.discipline_confirmed_by == "legacy"
    assert loaded.review_issues[0].status == "legacy_accepted_unverified"
    assert loaded.review_issues[0].decision_note == "原备注"
    assert loaded.verified_references[0].verification_status == "legacy_unverified_needs_check"

    # Re-initializing must be idempotent and NOT create a second backup
    store2 = SQLiteSessionStore(db_path)
    backups_after_second = list(tmp_path.glob("legacy_sessions.db.bak.*"))
    assert len(backups_after_second) == 1
    assert store2.load_state("old_1", user_id="u1") is not None


def test_optimistic_cas_and_section_draft_3way_conflict_payload(tmp_path: Path) -> None:
    store = SQLiteSessionStore(tmp_path / "cas.db")
    st = store.get_or_create_state("s_cas", user_id="u1")
    r1 = store.save_section_draft("s_cas", "sec1", "1 引言", "版本一内容", user_id="u1")
    assert r1["version"] == 1

    r2 = store.save_section_draft(
        "s_cas",
        "sec1",
        "1 引言",
        "版本二内容（Agent 刚保存）",
        user_id="u1",
        base_section_version=1,
        expected_state_revision=r1["state_revision"],
    )
    assert r2["version"] == 2

    # Stale client still editing v1 attempts to save -> must raise StateConflictError with 3-way merge payload
    with pytest.raises(StateConflictError) as exc_info:
        store.save_section_draft(
            "s_cas",
            "sec1",
            "1 引言",
            "用户基于版本一的手写修改",
            user_id="u1",
            base_section_version=1,
            expected_state_revision=r1["state_revision"],
        )
    payload = exc_info.value.to_payload()
    assert payload["conflict"] is True
    assert payload["base_content"] == "版本一内容"
    assert payload["current_content"] == "版本二内容（Agent 刚保存）"
    assert payload["incoming_content"] == "用户基于版本一的手写修改"


def test_strict_read_only_tools_exclude_all_write_tools() -> None:
    ro = get_strict_read_only_tools()
    assert "file_parser" in ro
    assert "read_section_draft" in ro
    assert "session_rag_search" in ro
    # Write tools from cli_backend._READ_ONLY_MCP_TOOLS MUST NOT leak into strict read-only allowlist
    for forbidden in ("save_section_draft", "update_session_state", "academic_search", "textbook_search", "resolve_review_issue"):
        assert forbidden not in ro


def test_task_scope_review_only_blocks_mutations_and_strip_server_args(tmp_path: Path) -> None:
    project_root = Path(__file__).resolve().parents[1]
    settings = Settings(project_root=project_root, data_dir=tmp_path / "data")
    settings.ensure_dirs()
    store = SQLiteSessionStore(settings.db_path)
    pm = PromptManager(settings)
    registry = ToolRegistry(settings, pm, store)

    state = SessionState(session_id="scope_test", stage="auditing", task_scope=TaskScope.for_mode("review_only"))
    store.save_state(state)

    blocked = asyncio.run(
        registry.execute(
            "save_section_draft",
            {"section_id": "sec1", "title": "1 引言", "content_md": "企图偷偷改稿"},
            state,
        )
    )
    assert blocked["ok"] is False
    assert blocked.get("scope_blocked") is True

    cleaned, stripped = strip_server_only_args(
        "update_session_state",
        {"stage": "drafting", "audit_gates": [{"gate_id": "logic", "status": "passed"}], "project_meta": {"discipline_confirmed": True}},
    )
    assert "audit_gates" in stripped
    assert "project_meta.discipline_confirmed" in stripped
    assert "audit_gates" not in cleaned


def test_session_file_service_persistent_approvals_and_single_retry(tmp_path: Path) -> None:
    db_path = tmp_path / "rt.db"
    svc = SessionFileService(db_path=db_path, uploads_dir=tmp_path / "uploads")
    rec1 = svc.register_bytes(session_id="s1", filename="data.csv", data=b"a,b\n1,2\n", user_id="u1")
    assert rec1["version"] == 1 and rec1["changed"] is True
    assert Path(rec1["blob_path"]).is_file()

    # Same content -> deduplicated
    rec_same = svc.register_bytes(session_id="s1", filename="data.csv", data=b"a,b\n1,2\n", user_id="u1")
    assert rec_same["version"] == 1 and rec_same["changed"] is False

    # Modified content -> version bumps and SHA changes
    rec2 = svc.register_bytes(session_id="s1", filename="data.csv", data=b"a,b\n1,99\n", user_id="u1")
    assert rec2["version"] == 2 and rec2["changed"] is True
    assert rec2["sha256"] != rec1["sha256"]

    # Persistent approval survives registry restart
    async def _test_approval() -> None:
        reg1 = ApprovalRegistry(db_path=db_path)
        req = reg1.create(user_id="u1", session_id="s1", kind="tool_approve", tool_name="python_sandbox")
        # Simulate restart with fresh ApprovalRegistry instance
        reg2 = ApprovalRegistry(db_path=db_path)
        pending = reg2.list_pending("s1", user_id="u1")
        assert len(pending) == 1 and pending[0]["request_id"] == req.request_id
        assert reg2.resolve(req.request_id, user_id="u1", payload={"decision": "approve"}) is True
        assert reg2.list_pending("s1", user_id="u1") == []

    asyncio.run(_test_approval())

    # Single-layer retry stops after stream starts and succeeds on transient errors before stream starts
    attempts = 0

    async def _flaky() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise RuntimeError("429 rate limit exceeded")
        return "ok"

    res, retries, _ms = asyncio.run(call_llm_single_retry(_flaky, max_retries=3, base_delay_sec=0.01))
    assert res == "ok" and retries == 2

    # Telemetry records spans and filters by user_id
    tel = TelemetryStore(db_path, jsonl_dir=tmp_path / "traces")
    tel.record_span(
        run_id="run_1",
        session_id="s1",
        user_id="u1",
        span_kind="llm_turn",
        role="main",
        usage=TokenUsage(prompt_tokens=100, completion_tokens=50, cached_tokens=20, total_tokens=150),
        latency_ms=42.5,
    )
    tr = tel.list_session_traces("s1", user_id="u1")
    assert tr["totals"]["prompt_tokens"] == 100
    assert tel.list_session_traces("s1", user_id="other_user")["spans"] == []
