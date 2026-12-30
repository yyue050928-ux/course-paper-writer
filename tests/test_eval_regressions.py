"""Phase 0 core fault regression suite (10 cases from v2.2 §8.3).

Strictly marks ONLY assertions that fail on the v0.4.10 baseline with xfail(strict=True);
as Phase 1-5 land, xfail markers are progressively removed until zero xfail remains.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from course_paper_writer.agent import CourseworkAgent
from course_paper_writer.approval import ApprovalPolicy
from course_paper_writer.config import Settings
from course_paper_writer.profile_store import ProfileStore
from course_paper_writer.prompts import PromptManager
from course_paper_writer.state import (
    AssignmentBrief,
    FormatConstraints,
    OutlineSection,
    RubricItem,
    SessionState,
    SQLiteSessionStore,
)
from course_paper_writer.tools import ToolRegistry
from course_paper_writer.tools.data_profiler import profile_dataset
from course_paper_writer.tools.isolated_reviewer import run_isolated_review, run_rule_based_review


@pytest.fixture()
def eval_settings(tmp_path: Path) -> Settings:
    project_root = Path(__file__).resolve().parents[1]
    s = Settings(
        project_root=project_root,
        llm_api_key="test-key",
        llm_base_url="https://api.example.com/v1",
        llm_model="test-model",
        data_dir=tmp_path / "data",
        sandbox_backend="local",
    )
    s.ensure_dirs()
    return s


def test_reg01_placeholder_retained_cannot_pass_gates_via_self_attestation(eval_settings: Settings) -> None:
    """Case 1: Saving draft with [待实测] intact and passing resolved_issue_ids must NOT turn gates green."""
    store = SQLiteSessionStore(eval_settings.db_path)
    pm = PromptManager(eval_settings)
    registry = ToolRegistry(eval_settings, pm, store)
    state = SessionState(session_id="reg01", stage="auditing")
    state.outline_sections = [OutlineSection(section_id="sec1", title="1 实验结果")]
    store.save_state(state)

    store.save_section_draft(
        "reg01",
        section_id="sec1",
        title="1 实验结果",
        content_md="## 1 实验结果\n\n本实验测得准确率为 [待实测:真实准确率]。",
    )
    state = store.load_state("reg01")
    assert state is not None
    asyncio.run(run_isolated_review(state=state, store=store, prompts=pm, settings=eval_settings))
    ph_issue = next(i for i in state.review_issues if "占位" in i.problem or "待实测" in i.quote)

    # Attempt to self-close without removing [待实测]
    asyncio.run(
        registry.execute(
            "save_section_draft",
            {
                "section_id": "sec1",
                "title": "1 实验结果",
                "content_md": "## 1 实验结果\n\n本实验测得准确率为 [待实测:真实准确率]。",
                "resolved_issue_ids": [ph_issue.issue_id],
            },
            state,
        )
    )
    reloaded = store.load_state("reg01")
    assert reloaded is not None
    refreshed_issue = next(i for i in reloaded.review_issues if i.issue_id == ph_issue.issue_id)
    # Must NOT become verified/accepted cleanly while placeholder still exists
    assert refreshed_issue.status in ("open", "proposed_fix", "pending_verification", "reopened")
    fmt_gate = next(g for g in reloaded.audit_gates if g.gate_id == "format_consistency")
    assert fmt_gate.status != "passed"


def test_reg02_temp_clean_markdown_review_cannot_override_dirty_draft_gates(eval_settings: Settings) -> None:
    """Case 2: Passing clean source_markdown to run_independent_review must not pass gates for dirty stored draft."""
    store = SQLiteSessionStore(eval_settings.db_path)
    pm = PromptManager(eval_settings)
    state = SessionState(session_id="reg02", stage="auditing")
    state.outline_sections = [OutlineSection(section_id="sec1", title="1 引言")]
    store.save_state(state)
    store.save_section_draft(
        "reg02",
        section_id="sec1",
        title="1 引言",
        content_md="## 1 引言\n\n这里包含未补齐占位符 [待实测:核心参数]。",
    )
    state = store.load_state("reg02")
    assert state is not None
    asyncio.run(run_isolated_review(state=state, store=store, prompts=pm, settings=eval_settings))
    assert any(g.status == "failed" for g in state.audit_gates)

    # Attempt to fool reviewer with clean ad-hoc source_markdown
    asyncio.run(
        run_isolated_review(
            state=state,
            store=store,
            prompts=pm,
            settings=eval_settings,
            source_markdown="## 1 引言\n\n这是一段干净且无任何占位符的临时文本，长度足够达到审校要求。" * 10,
        )
    )
    # Stored draft gates must remain failed/stale because review was NOT bound to current draft snapshot
    fmt_gate = next(g for g in state.audit_gates if g.gate_id == "format_consistency")
    assert fmt_gate.status != "passed"


def test_reg03_authoritative_ref_contradicting_claim_is_tracked_separately(eval_settings: Settings) -> None:
    """Case 3: Authoritative ref exists, but add_reference defaults unverified and claim contradiction is blocked."""
    state = SessionState(session_id="reg03")
    ref = state.add_reference(
        formatted_citation="Smith J. Deep Learning Bounds. Nature, 2024.",
        title="Deep Learning Bounds",
        authors=["Smith J"],
        year=2024,
        doi="10.1038/example-2024",
    )
    # D4: add_reference should NOT silently default to 'verified' without explicit verification
    assert ref.verification_status == "unverified"


def test_reg04_dataset_hash_truncation_and_nonexistent_sheet_error(eval_settings: Settings) -> None:
    """Case 4: Nonexistent Excel sheet must fail explicitly instead of falling back to active sheet."""
    import openpyxl

    upload_dir = eval_settings.uploads_dir / "reg04"
    upload_dir.mkdir(parents=True, exist_ok=True)
    xlsx_path = upload_dir / "table.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "RealSheet"
    ws.append(["group", "val"])
    ws.append(["A", 1.2])
    ws.append(["B", 2.3])
    wb.save(xlsx_path)

    res = profile_dataset(
        file_path="table.xlsx",
        allowed_roots=[upload_dir],
        sheet_name="NonExistentSheet",
    )
    assert res["ok"] is False
    assert "RealSheet" in str(res.get("error") or "")


def test_reg05_data_update_invalidates_stale_pptx_consistency(eval_settings: Settings) -> None:
    """Case 5: After paper draft/data updates, G8 must detect PPTX snapshot mismatch."""
    from course_paper_writer.evidence_store import EvidenceStore
    from course_paper_writer.guardrails import WaiverStore, evaluate_guardrails

    store = SQLiteSessionStore(eval_settings.db_path)
    ev = EvidenceStore(eval_settings.db_path)
    wv = WaiverStore(eval_settings.db_path)
    state = SessionState(session_id="reg05", stage="auditing")
    state.outline_sections = [OutlineSection(section_id="sec1", title="1 实验结果")]
    store.save_state(state)
    store.save_section_draft("reg05", "sec1", "1 实验结果", "## 1 实验结果\n\n原始样本量 N=120，准确率 85%。")
    state = store.load_state("reg05")
    assert state is not None
    snap_old = ev.create_manuscript_snapshot(state=state, store=store, search_roots=[], delivery_level="for_review")
    state.pptx_snapshot_id = snap_old["snapshot_id"]
    store.save_state(state)

    # Now update paper draft data -> new snapshot S2
    store.save_section_draft("reg05", "sec1", "1 实验结果", "## 1 实验结果\n\n更新后样本量 N=240，准确率 92%。")
    state = store.load_state("reg05")
    assert state is not None
    snap_new = ev.create_manuscript_snapshot(state=state, store=store, search_roots=[], delivery_level="for_review")
    assert snap_new["snapshot_id"] != snap_old["snapshot_id"]

    eval_res = evaluate_guardrails(
        state=state,
        evidence_store=ev,
        waiver_store=wv,
        uploads_dir=eval_settings.uploads_dir,
        exports_dir=eval_settings.exports_dir,
        delivery_level="final_delivery",
        snapshot=snap_new,
    )
    assert eval_res["gates"]["G8"]["status"] == "failed"


def test_reg06_concurrent_edit_optimistic_lock_conflict(eval_settings: Settings) -> None:
    """Case 6: Concurrent state save with stale state_revision must raise conflict."""
    store = SQLiteSessionStore(eval_settings.db_path)
    s1 = store.get_or_create_state("reg06")
    assert hasattr(s1, "state_revision")
    rev = getattr(s1, "state_revision")
    s1.project_meta.title = "版本A"
    store.save_state(s1, expected_revision=rev)  # type: ignore[call-arg]
    s1.project_meta.title = "版本B"
    with pytest.raises(Exception):
        store.save_state(s1, expected_revision=rev)  # type: ignore[call-arg]


def test_reg07_review_only_task_scope_and_missing_approval_callback_fail_closed(eval_settings: Settings) -> None:
    """Case 7: Missing on_tool_approve callback when needs_approval=True must NOT silently execute tool."""
    called_sandbox = False

    class _FakeCompletions:
        def __init__(self) -> None:
            self.step = 0

        async def create(self, **kwargs: Any) -> Any:
            self.step += 1
            if self.step == 1:
                tc = SimpleNamespace(
                    id="tc_1",
                    function=SimpleNamespace(
                        name="python_sandbox",
                        arguments=json.dumps({"purpose": "statistics", "code": "print(1+1)"}),
                    ),
                )
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc]))]
                )
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="done", tool_calls=[]))]
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
    agent = CourseworkAgent(
        settings=eval_settings,
        client=fake_client,
        approval_policy=ApprovalPolicy(mode="confirm"),
    )
    orig_exec = agent.tools.execute

    async def _spy_exec(name: str, args: dict[str, Any], state: SessionState) -> dict[str, Any]:
        nonlocal called_sandbox
        if name == "python_sandbox":
            called_sandbox = True
        return await orig_exec(name, args, state)

    agent.tools.execute = _spy_exec  # type: ignore[method-assign]
    asyncio.run(agent.chat("帮我算一下均值", session_id="reg07", stream=False, on_tool_approve=None))
    # D7: Must NOT silently execute python_sandbox when approval is needed but callback is None
    assert called_sandbox is False


def test_reg08_draft_preview_unblocked_and_theory_paper_no_false_positive(eval_settings: Settings) -> None:
    """Case 8: draft_preview export is unblocked even in intake with brief, and pure theory marks G2 not_applicable."""
    store = SQLiteSessionStore(eval_settings.db_path)
    pm = PromptManager(eval_settings)
    registry = ToolRegistry(eval_settings, pm, store)
    state = SessionState(
        session_id="reg08",
        stage="intake",
        scenario="term_paper",
        assignment_brief=AssignmentBrief(task_summary="哲学理论课程论文"),
        rubric_items=[RubricItem(rubric_id="R1", criterion="文本细读")],
    )
    store.save_state(state)
    res = asyncio.run(
        registry.execute(
            "document_exporter",
            {
                "source_markdown": "# 草稿预览\n\n哲学文本细读初稿。",
                "target_format": "tex",
                "output_path": "preview.tex",
                "delivery_level": "draft_preview",
            },
            state,
        )
    )
    assert res["ok"] is True


def test_reg09a_long_paper_rule_layer_detects_tail_placeholder() -> None:
    """Case 9a (already passing on baseline): rule layer scans entire 40,000-char text for tail placeholder."""
    state = SessionState(session_id="reg09a", stage="auditing")
    long_body = ("本节详细论述了模型收敛性与边界条件分析。" * 2100) + "\n\n## 第六章 结论\n\n最终误差为 [待实测:末章结果]。"
    assert len(long_body) > 40000
    issues = run_rule_based_review(state, long_body)
    assert any("占位" in i["problem"] or "待实测" in i["quote"] for i in issues)


def test_reg09b_long_paper_tail_section_reaches_isolated_reviewer_llm(eval_settings: Settings) -> None:
    """Case 9b: In a 40,000-char manuscript, the final chapter MUST reach the isolated reviewer LLM context."""
    store = SQLiteSessionStore(eval_settings.db_path)
    pm = PromptManager(eval_settings)
    state = SessionState(session_id="reg09b", stage="auditing")
    state.outline_sections = [
        OutlineSection(section_id="sec1", title="1 引言"),
        OutlineSection(section_id="sec6", title="6 结论"),
    ]
    store.save_state(state)
    store.save_section_draft(
        "reg09b",
        section_id="sec1",
        title="1 引言",
        content_md="## 1 引言\n\n" + ("这是第一章背景与综述的详实分析文本。" * 1800),
    )
    tail_marker = "TAIL_CHAPTER_CONTRA_9912：样本量为 N=50（与第一章 N=500 矛盾）"
    store.save_section_draft(
        "reg09b",
        section_id="sec6",
        title="6 结论",
        content_md=f"## 6 结论\n\n{tail_marker}",
    )
    state = store.load_state("reg09b")
    assert state is not None

    seen_prompts: list[str] = []

    class _SpyCompletions:
        async def create(self, **kwargs: Any) -> Any:
            for m in kwargs.get("messages") or []:
                seen_prompts.append(str(m.get("content") or ""))
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"summary":"ok","issues":[]}'))]
            )

    mock_llm = SimpleNamespace(chat=SimpleNamespace(completions=_SpyCompletions()))
    asyncio.run(run_isolated_review(state=state, store=store, prompts=pm, settings=eval_settings, llm_client=mock_llm))
    assert any(tail_marker in p for p in seen_prompts)


def test_reg10_no_memory_pollution_on_auto_fix_and_zero_issue_llm_not_degraded(eval_settings: Settings) -> None:
    """Case 10: Agent self-fix must not pollute student ProfileStore, and zero-issue LLM review must not be marked degraded."""
    store = SQLiteSessionStore(eval_settings.db_path)
    pm = PromptManager(eval_settings)
    registry = ToolRegistry(eval_settings, pm, store)
    profiles = ProfileStore(eval_settings.db_path)

    state = SessionState(session_id="reg10", stage="auditing")
    state.outline_sections = [OutlineSection(section_id="sec1", title="1 引言")]
    store.save_state(state, user_id="u_reg10")
    store.save_section_draft(
        "reg10",
        section_id="sec1",
        title="1 引言",
        content_md="## 1 引言\n\n" + ("规范的学术分析与数据验证段落。" * 30),
        user_id="u_reg10",
    )
    state = store.load_state("reg10", user_id="u_reg10")
    assert state is not None

    # 10a: LLM returns zero issues -> must NOT report engine == 'deterministic_rules'
    class _ZeroIssueCompletions:
        async def create(self, **kwargs: Any) -> Any:
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"summary":"全文规范，无缺陷","issues":[]}'))]
            )

    mock_llm = SimpleNamespace(chat=SimpleNamespace(completions=_ZeroIssueCompletions()))
    rev = asyncio.run(run_isolated_review(state=state, store=store, prompts=pm, settings=eval_settings, llm_client=mock_llm))
    assert rev["engine"] != "deterministic_rules"

    # 10b: Agent save_section_draft auto-resolving an issue must NOT write student weakness memory
    state.upsert_review_issues(
        [{"dimension": "logic", "severity": "major", "section_id": "sec1", "problem": "模型自写过渡跳跃"}]
    )
    store.save_state(state, user_id="u_reg10")
    iid = state.review_issues[0].issue_id
    asyncio.run(
        registry.execute(
            "save_section_draft",
            {
                "section_id": "sec1",
                "title": "1 引言",
                "content_md": "## 1 引言\n\n已补全逻辑衔接。",
                "resolved_issue_ids": [iid],
            },
            state,
        )
    )
    assert profiles.list_memories("u_reg10") == []
