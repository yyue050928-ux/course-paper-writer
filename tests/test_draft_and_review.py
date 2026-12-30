"""Phase 3 tests: section draft persistence, outline-ordered assembly, lightweight prompt index,
exporter draft auto-assembly, isolated reviewer (LLM + rule fallback), review issue ledger, and REST endpoints."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from course_paper_writer.config import Settings
from course_paper_writer.prompts import PromptManager
from course_paper_writer.server.api import create_app
from course_paper_writer.state import (
    AssignmentBrief,
    FormatConstraints,
    OutlineSection,
    RubricItem,
    SessionState,
    SQLiteSessionStore,
)
from course_paper_writer.tools import ToolRegistry
from course_paper_writer.tools.exporter import export_document
from course_paper_writer.tools.isolated_reviewer import run_isolated_review


@pytest.fixture()
def p3_settings(tmp_path: Path) -> Settings:
    project_root = Path(__file__).resolve().parents[1]
    s = Settings(
        project_root=project_root,
        llm_api_key="",
        data_dir=tmp_path / "data",
        jwt_secret="phase3-unit-test-secret-2026",
        sandbox_backend="local",
    )
    s.ensure_dirs()
    return s


def test_legacy_state_json_backward_compatibility(p3_settings: Settings) -> None:
    """Old v0.4.10 state_json without draft_sections or review_issues must deserialize cleanly."""
    store = SQLiteSessionStore(p3_settings.db_path)
    legacy_payload = {
        "session_id": "legacy_sess",
        "stage": "drafting",
        "project_meta": {"title": "旧版会话兼容性测试", "discipline": "econ_mgmt"},
        "rubric_items": [{"rubric_id": "R1", "criterion": "理论机制分析"}],
        "outline_sections": [{"section_id": "sec1", "title": "引言"}],
    }
    restored = SessionState.model_validate(legacy_payload)
    assert restored.draft_sections == []
    assert restored.review_issues == []
    store.save_state(restored, user_id="u_legacy")
    reloaded = store.load_state("legacy_sess", user_id="u_legacy")
    assert reloaded is not None
    assert reloaded.draft_sections == []
    assert reloaded.review_issues == []


def test_section_drafts_versioning_ordering_linkage_and_cascade(p3_settings: Settings) -> None:
    store = SQLiteSessionStore(p3_settings.db_path)
    state = SessionState(session_id="draft_sess", stage="drafting")
    state.project_meta.title = "数字经济对企业创新的影响研究"
    state.rubric_items = [
        RubricItem(
            rubric_id="R1",
            criterion="机制假说推导清晰",
            mapped_sections=["sec1"],
            coverage_status="uncovered",
        ),
        RubricItem(
            rubric_id="R2",
            criterion="稳健性检验充分",
            mapped_sections=["sec2"],
            coverage_status="planned",
        ),
    ]
    state.outline_sections = [
        OutlineSection(section_id="sec1", title="1 引言与文献综述", target_words=800, rubric_ids=["R1"]),
        OutlineSection(section_id="sec2", title="2 实证设计与结果分析", target_words=1200, rubric_ids=["R2"]),
    ]
    state.add_reference(
        formatted_citation="江小涓. 数字时代的技术与文化[J]. 中国社会科学, 2021(8): 4-34.",
        title="数字时代的技术与文化",
        authors=["江小涓"],
        year=2021,
        source="academic_search",
    )
    store.save_state(state, user_id="u1")

    # Save sec2 BEFORE sec1 to verify assembly follows outline_sections order
    r_sec2 = store.save_section_draft(
        "draft_sess",
        section_id="sec2",
        title="2 实证设计与结果分析",
        content_md="## 2 实证设计与结果分析\n\n采用双向固定效应模型进行基准回归，结果显著 [1]。",
        change_note="初稿撰写",
        user_id="u1",
    )
    assert r_sec2["version"] == 1

    r_sec1_v1 = store.save_section_draft(
        "draft_sess",
        section_id="sec1",
        title="1 引言与文献综述",
        content_md="## 1 引言与文献综述\n\n本文第一版引言正文。",
        change_note="引言初稿",
        user_id="u1",
    )
    assert r_sec1_v1["version"] == 1

    # Check automatic outline status -> completed & rubric coverage -> partial
    after_v1 = store.load_state("draft_sess", user_id="u1")
    assert after_v1 is not None
    sec1_outline = next(s for s in after_v1.outline_sections if s.section_id == "sec1")
    assert sec1_outline.status == "completed"
    r1_item = next(r for r in after_v1.rubric_items if r.rubric_id == "R1")
    assert r1_item.coverage_status == "partial"

    # Second save increments version to v2 and flips outline status to revised
    r_sec1_v2 = store.save_section_draft(
        "draft_sess",
        section_id="sec1",
        title="1 引言与文献综述",
        content_md="## 1 引言与文献综述\n\n本文第二版修订后的引言正文，补充了传导机制讨论。",
        status="revised",
        change_note="补充机制讨论",
        user_id="u1",
    )
    assert r_sec1_v2["version"] == 2

    v1_doc = store.get_section_draft("draft_sess", "sec1", version=1)
    v2_doc = store.get_section_draft("draft_sess", "sec1")
    assert v1_doc is not None and "第一版引言正文" in v1_doc["content_md"]
    assert v2_doc is not None and v2_doc["version"] == 2 and "第二版修订后" in v2_doc["content_md"]

    versions = store.list_section_draft_versions("draft_sess", "sec1")
    assert [v["version"] for v in versions] == [2, 1]

    after_v2 = store.load_state("draft_sess", user_id="u1")
    assert after_v2 is not None
    sec1_outline_v2 = next(s for s in after_v2.outline_sections if s.section_id == "sec1")
    assert sec1_outline_v2.status == "revised"

    # Assemble full draft: sec1 must appear BEFORE sec2, plus verified bibliography
    assembled = store.assemble_full_draft_markdown("draft_sess")
    full_md = assembled["markdown"]
    assert full_md.startswith("# 数字经济对企业创新的影响研究")
    assert full_md.index("## 1 引言与文献综述") < full_md.index("## 2 实证设计与结果分析")
    assert "第二版修订后" in full_md
    assert "第一版引言正文" not in full_md
    assert "## 参考文献" in full_md
    assert "江小涓" in full_md

    # PromptManager must inject ONLY lightweight index (<=90-char summary), NEVER full multi-paragraph draft body
    long_lead = "引言开篇简要交代数字经济与企业研发投入的现实背景。" * 6
    unique_sentence = "这是一段位于正文深处绝对不能直接注入系统提示词的万字草稿正文专属特征句_UNIQUE_BODY_9981"
    store.save_section_draft(
        "draft_sess",
        section_id="sec1",
        title="1 引言与文献综述",
        content_md=f"## 1 引言与文献综述\n\n{long_lead}\n\n{unique_sentence}",
        user_id="u1",
    )
    latest_state = store.load_state("draft_sess", user_id="u1")
    assert latest_state is not None
    sys_prompt = PromptManager(p3_settings).build_system_prompt(latest_state)
    assert "sec1" in sys_prompt
    assert "read_section_draft" in sys_prompt
    assert unique_sentence not in sys_prompt

    # Cascade cleanup on delete_session
    assert store.delete_session("draft_sess", user_id="u1") is True
    assert store.list_latest_section_drafts("draft_sess") == []


def test_exporter_auto_assembles_saved_drafts_and_warns_missing_sections(p3_settings: Settings) -> None:
    store = SQLiteSessionStore(p3_settings.db_path)
    state = SessionState(session_id="exp_sess", stage="auditing")
    state.project_meta.title = "实验报告自动拼装导出测试"
    state.outline_sections = [
        OutlineSection(section_id="s1", title="1 实验目的", target_words=200),
        OutlineSection(section_id="s2", title="2 实验数据与误差分析", target_words=500),
    ]
    store.save_state(state, user_id="u1")

    # Only save s1, leave s2 unsaved to verify preflight warning
    store.save_section_draft(
        "exp_sess",
        section_id="s1",
        title="1 实验目的",
        content_md="## 1 实验目的\n\n测量单摆周期并计算当地重力加速度，完成不确定度评定。",
        user_id="u1",
    )
    fresh_state = store.load_state("exp_sess", user_id="u1")
    assert fresh_state is not None

    out_dir = p3_settings.exports_dir / "exp_sess"
    out_dir.mkdir(parents=True, exist_ok=True)
    docx_res = export_document(
        target_format="docx",
        source_markdown="",
        output_path="auto_assembled.docx",
        exports_dir=out_dir,
        allowed_roots=[out_dir],
        state=fresh_state,
        store=store,
        use_saved_drafts=True,
    )
    assert docx_res["ok"] is True
    assert docx_res["assembled_from_drafts"] is True
    assert Path(docx_res["output_path"]).is_file()
    warnings_text = " ".join(docx_res["preflight_warnings"])
    assert "2 实验数据与误差分析" in warnings_text

    tex_res = export_document(
        target_format="tex",
        source_markdown="",
        output_path="auto_assembled.tex",
        exports_dir=out_dir,
        allowed_roots=[out_dir],
        state=fresh_state,
        store=store,
        use_saved_drafts=True,
    )
    assert tex_res["ok"] is True
    assert Path(tex_res["output_path"]).is_file()


def test_isolated_reviewer_ledger_retention_and_stage_warnings(p3_settings: Settings) -> None:
    store = SQLiteSessionStore(p3_settings.db_path)
    prompts = PromptManager(p3_settings)
    state = SessionState(session_id="rev_sess", stage="auditing")
    state.project_meta.title = "货币政策传导课程论文"
    state.assignment_brief = AssignmentBrief(
        format_constraints=FormatConstraints(min_words=1500)
    )
    state.rubric_items = [
        RubricItem(rubric_id="R1", criterion="异质性分析", coverage_status="uncovered", mapped_sections=["sec2"])
    ]
    state.outline_sections = [
        OutlineSection(section_id="sec1", title="1 引言", target_words=500),
        OutlineSection(section_id="sec2", title="2 实证分析", target_words=1000),
    ]
    store.save_state(state, user_id="u1")

    store.save_section_draft(
        "rev_sess",
        section_id="sec1",
        title="1 引言",
        content_md="## 1 引言\n\n随着科技的飞速发展，货币政策传导备受关注 [待补充:央行2025数据]。",
        user_id="u1",
    )
    state = store.load_state("rev_sess", user_id="u1")
    assert state is not None

    # 1. Offline / no API key deterministic rule fallback
    res_rules = asyncio.run(
        run_isolated_review(state=state, store=store, prompts=prompts, settings=p3_settings)
    )
    assert res_rules["ok"] is True
    assert res_rules["engine"] == "deterministic_rules"
    assert res_rules["open_counts"]["critical"] >= 1
    problems_joined = " | ".join(i["problem"] for i in res_rules["issues"])
    assert "2 实证分析" in problems_joined  # missing outline draft
    assert "待补充" in problems_joined or "占位" in problems_joined
    assert "套话" in problems_joined or "随着科技的飞速发展" in problems_joined

    # Mark one issue user_edited and one dismissed
    issues = state.review_issues
    first_id = issues[0].issue_id
    cliche_issue = next(i for i in issues if "套话" in i.problem or "飞速发展" in i.quote)
    state.resolve_review_issue(first_id, status="user_edited", decision_note="已手动补齐章节")
    state.resolve_review_issue(cliche_issue.issue_id, status="dismissed", decision_note="引言保留该背景表述")
    store.save_state(state, user_id="u1")

    # 2. Isolated LLM mock review (verify zero drafting chat history + retention of resolved/dismissed)
    captured_messages: list[dict[str, Any]] = []

    class _MockReviewerCompletions:
        async def create(self, **kwargs: Any) -> Any:
            captured_messages.extend(kwargs.get("messages") or [])
            payload = {
                "summary": "整体框架清晰，但缺少异质性回归表解读。",
                "issues": [
                    {
                        "dimension": "logic",
                        "severity": "critical",
                        "section_id": "sec1",
                        "quote": "货币政策传导备受关注",
                        "problem": "核心假说缺少微观银行资产负债表传导链条推导。",
                        "suggestion": "补充银行风险承担渠道的理论推导段落。",
                    }
                ],
            }
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload, ensure_ascii=False)))]
            )

    mock_llm = SimpleNamespace(chat=SimpleNamespace(completions=_MockReviewerCompletions()))
    res_llm = asyncio.run(
        run_isolated_review(
            state=state,
            store=store,
            prompts=prompts,
            settings=p3_settings,
            replace_open=True,
            llm_client=mock_llm,
        )
    )
    assert res_llm["ok"] is True
    assert res_llm["engine"] == "isolated_llm+rules"
    # Context isolation: exactly 1 system + 1 user message, zero chat history
    assert len(captured_messages) == 2
    assert captured_messages[0]["role"] == "system"
    assert captured_messages[1]["role"] == "user"

    # Historical user_edited & dismissed decisions must survive replace_open=True
    statuses = {i.issue_id: i.status for i in state.review_issues}
    assert statuses[first_id] == "user_edited"
    assert statuses[cliche_issue.issue_id] == "dismissed"
    # Dismissed cliché issue must NOT be re-opened as a duplicate open issue
    reopened_cliche = [
        i
        for i in state.review_issues
        if i.status == "open" and i.problem == cliche_issue.problem
    ]
    assert reopened_cliche == []

    # 3. ToolRegistry guard: transitioning to delivered with open critical issue emits stage_warnings (NOT reminder)
    registry = ToolRegistry(
        settings=p3_settings,
        prompts=prompts,
        store=store,
    )
    upd_res = asyncio.run(
        registry.execute("update_session_state", {"stage": "delivered"}, state)
    )
    assert upd_res["ok"] is True
    assert "reminder" not in upd_res
    assert any("关键审校建议" in w for w in upd_res.get("stage_warnings", []))

    # 4. save_section_draft tool with resolved_issue_ids transitions issue to pending_verification (no self-attestation)
    open_crit = next(i for i in state.review_issues if i.status == "open" and i.severity == "critical")
    save_tool_res = asyncio.run(
        registry.execute(
            "save_section_draft",
            {
                "section_id": "sec1",
                "title": "1 引言",
                "content_md": "## 1 引言\n\n已补充银行风险承担微观机制推导。",
                "resolved_issue_ids": [open_crit.issue_id],
            },
            state,
        )
    )
    assert save_tool_res["ok"] is True
    reloaded = store.load_state("rev_sess", user_id="u1")
    assert reloaded is not None
    closed = next(i for i in reloaded.review_issues if i.issue_id == open_crit.issue_id)
    assert closed.status == "pending_verification"


def test_phase3_draft_and_review_rest_endpoints(p3_settings: Settings) -> None:
    app = create_app(p3_settings)

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            reg = await client.post(
                "/api/auth/register",
                json={"username": "student_p3", "password": "password123"},
            )
            assert reg.status_code == 200
            headers = {"Authorization": f"Bearer {reg.json()['token']}"}

            sid = (
                await client.post(
                    "/api/sessions",
                    json={"course_name": "宏观经济学课程论文", "discipline": "econ_mgmt"},
                    headers=headers,
                )
            ).json()["session_id"]

            # Save v1 & v2 via PUT
            r1 = await client.put(
                f"/api/sessions/{sid}/drafts/sec1",
                json={"title": "1 引言", "content_md": "## 1 引言\n\n第一版草稿内容。"},
                headers=headers,
            )
            assert r1.status_code == 200
            assert r1.json()["saved"]["version"] == 1

            r2 = await client.put(
                f"/api/sessions/{sid}/drafts/sec1",
                json={"title": "1 引言", "content_md": "## 1 引言\n\n第二版草稿内容，带[待补充:数据]。"},
                headers=headers,
            )
            assert r2.status_code == 200
            assert r2.json()["saved"]["version"] == 2

            # List & assemble
            lst = await client.get(f"/api/sessions/{sid}/drafts", headers=headers)
            assert lst.status_code == 200
            assert len(lst.json()["drafts"]) == 1

            asm = await client.post(f"/api/sessions/{sid}/drafts/assemble", headers=headers)
            assert asm.status_code == 200
            assert "第二版草稿内容" in asm.json()["markdown"]

            # Trigger review (detects placeholder)
            rev = await client.post(f"/api/sessions/{sid}/review/run", json={}, headers=headers)
            assert rev.status_code == 200
            rev_data = rev.json()
            assert rev_data["open_counts"]["total_open"] >= 1
            issue_id = rev_data["issues"][0]["issue_id"]

            # Patch review issue status
            patched = await client.patch(
                f"/api/sessions/{sid}/review-issues/{issue_id}",
                json={"status": "user_edited", "decision_note": "我已手动替换真实数据"},
                headers=headers,
            )
            assert patched.status_code == 200
            assert patched.json()["issue"]["status"] == "user_edited"

            # Restore version 1 -> creates v3
            restored = await client.put(
                f"/api/sessions/{sid}/drafts/sec1",
                json={"restore_version": 1},
                headers=headers,
            )
            assert restored.status_code == 200
            assert restored.json()["saved"]["version"] == 3
            assert "第一版草稿内容" in restored.json()["draft"]["content_md"]

    asyncio.run(_run())
