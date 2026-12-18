"""Phase 4 tests: explicit student academic profile, traceable cross-session writing memories,
strict user/discipline/stage isolation, dual-backend (API + CLI) Top-5 prompt injection, and REST APIs."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from course_paper_writer.cli_backend import build_cli_turn_prompt
from course_paper_writer.config import Settings
from course_paper_writer.profile_store import ProfileStore
from course_paper_writer.prompts import PromptManager
from course_paper_writer.server.api import create_app
from course_paper_writer.state import ReviewIssue, SessionState


@pytest.fixture()
def p4_settings(tmp_path: Path) -> Settings:
    project_root = Path(__file__).resolve().parents[1]
    s = Settings(
        project_root=project_root,
        llm_api_key="",
        data_dir=tmp_path / "data",
        jwt_secret="phase4-unit-test-secret-2026",
        sandbox_backend="local",
    )
    s.ensure_dirs()
    return s


def test_review_decision_collection_idempotency_and_promotion(p4_settings: Settings) -> None:
    pstore = ProfileStore(p4_settings.db_path)

    # Empty profile -> zero prompt noise
    prof_ctx, mem_ctx = pstore.get_prompt_context("stu_1", discipline="econ_mgmt", stage="drafting")
    assert prof_ctx is None
    assert mem_ctx == []

    s1 = SessionState(session_id="sess_macro", stage="auditing")
    s1.project_meta.course_name = "宏观经济学"
    s1.project_meta.title = "货币政策传导论文"
    s1.project_meta.discipline = "econ_mgmt"

    # 1. Dismissed issue must NEVER be recorded
    dismissed_issue = ReviewIssue(
        issue_id="ISS-1",
        dimension="narrative_deai",
        severity="critical",
        problem="正文中包含明显的 AI 过渡套话「随着科技的飞速发展」。",
        suggestion="直接切入具体研究问题。",
        status="dismissed",
    )
    assert pstore.record_memory_from_review_decision("stu_1", s1, dismissed_issue) is None
    assert pstore.list_memories("stu_1") == []

    # 2. Critical accepted issue activates immediately + idempotency on duplicate (session_id, issue_id)
    crit_issue = ReviewIssue(
        issue_id="ISS-2",
        dimension="format_consistency",
        severity="critical",
        problem="正文中仍存在未填完的占位标记 [待补充:2025年CPI数据]。",
        suggestion="替换为真实统计数据。",
        status="user_edited",
    )
    m_crit = pstore.record_memory_from_review_decision("stu_1", s1, crit_issue)
    assert m_crit is not None
    assert m_crit["status"] == "active"
    assert m_crit["evidence_count"] == 1
    assert m_crit["discipline"] == "econ_mgmt"
    assert m_crit["source_sessions"][0]["course_name"] == "宏观经济学"

    # Calling again for exact same (session_id, issue_id) must NOT increment evidence_count
    m_crit_dup = pstore.record_memory_from_review_decision("stu_1", s1, crit_issue)
    assert m_crit_dup is not None
    assert m_crit_dup["evidence_count"] == 1

    # 3. Minor/Major issue starts as 'observing', then auto-promotes to 'active' on 2nd course occurrence
    minor_s1 = ReviewIssue(
        issue_id="ISS-3",
        dimension="narrative_deai",
        severity="minor",
        problem="第1章存在 AI 套话「随着科技的飞速发展」。",
        suggestion="改为具体制度背景引入。",
        status="accepted",
    )
    m_obs = pstore.record_memory_from_review_decision("stu_1", s1, minor_s1)
    assert m_obs is not None
    assert m_obs["status"] == "observing"
    assert m_obs["evidence_count"] == 1

    s2 = SessionState(session_id="sess_fin", stage="auditing")
    s2.project_meta.course_name = "公司金融"
    s2.project_meta.discipline = "econ_mgmt"
    minor_s2 = ReviewIssue(
        issue_id="ISS-9",
        dimension="narrative_deai",
        severity="minor",
        problem="开篇再次使用了高频套话「综上所述，不难发现」。",
        suggestion="直接给出核心回归发现。",
        status="accepted",
    )
    m_promoted = pstore.record_memory_from_review_decision("stu_1", s2, minor_s2)
    assert m_promoted is not None
    assert m_promoted["memory_id"] == m_obs["memory_id"]
    assert m_promoted["evidence_count"] == 2
    assert m_promoted["status"] == "active"
    assert len(m_promoted["source_sessions"]) == 2

    # 4. Opt-out toggle stops future automatic collection
    pstore.save_profile("stu_1", memory_auto_collect=False)
    blocked_issue = ReviewIssue(
        issue_id="ISS-10",
        dimension="logic",
        severity="critical",
        problem="内生性讨论缺失工具变量合理性检验。",
        status="accepted",
    )
    assert pstore.record_memory_from_review_decision("stu_1", s2, blocked_issue) is None


def test_discipline_user_stage_isolation_and_dual_backend_top5_injection(p4_settings: Settings) -> None:
    pstore = ProfileStore(p4_settings.db_path)
    prompts = PromptManager(p4_settings)

    pstore.save_profile(
        "alice",
        major="计算机科学与技术",
        grade_level="本科大三",
        preferred_discipline="engineering",
        writing_style_notes="偏好清晰架构表与量化压测指标",
    )
    # Add 6 engineering/general active memories for alice + 1 humanities memory + 1 muted memory + 1 bob memory
    for idx in range(6):
        pstore.create_manual_memory(
            "alice",
            pattern_summary=f"工科提醒条目_{idx}_架构模块命名须与真实源码一致",
            discipline="engineering" if idx < 5 else "general",
            dimension="logic",
        )
    hum_mem = pstore.create_manual_memory(
        "alice",
        pattern_summary="文史哲专属史料页码核对提醒_UNIQUE_HUM",
        discipline="humanities",
        dimension="evidence_refs",
    )
    muted_mem = pstore.create_manual_memory(
        "alice",
        pattern_summary="已被学生暂停的提醒_UNIQUE_MUTED",
        discipline="engineering",
        dimension="format_consistency",
    )
    pstore.update_memory("alice", muted_mem["memory_id"], status="muted")

    pstore.create_manual_memory(
        "bob",
        pattern_summary="另一位学生Bob的私有提醒_UNIQUE_BOB",
        discipline="engineering",
        dimension="logic",
    )

    eng_state = SessionState(session_id="eng_1", stage="intake")
    eng_state.project_meta.discipline = "engineering"
    eng_state.project_meta.discipline_confirmed = True

    # Stage = intake: profile IS available, but historical weakness reminders MUST NOT be injected
    u_prof, intake_mems = pstore.get_prompt_context("alice", discipline="engineering", stage="intake")
    assert u_prof is not None
    assert intake_mems == []
    intake_prompt = prompts.build_system_prompt(eng_state, user_profile=u_prof, active_memories=intake_mems)
    assert "计算机科学与技术" in intake_prompt
    assert "Historical Writing Reminders" not in intake_prompt

    # Stage = drafting: strictly capped at Top-5, isolated from humanities, muted, and bob
    eng_state.stage = "drafting"
    u_prof, draft_mems = pstore.get_prompt_context("alice", discipline="engineering", stage="drafting")
    assert len(draft_mems) == 5
    draft_prompt = prompts.build_system_prompt(eng_state, user_profile=u_prof, active_memories=draft_mems)
    assert "Historical Writing Reminders" in draft_prompt
    assert hum_mem["pattern_summary"] not in draft_prompt
    assert muted_mem["pattern_summary"] not in draft_prompt
    assert "UNIQUE_BOB" not in draft_prompt

    # CLI mode parity: both initial turn and resumed <session_state_sync> carry reminders
    cli_initial = build_cli_turn_prompt(
        prompts=prompts,
        settings=p4_settings,
        state=eng_state,
        user_message="请写第2章系统总体架构",
        uploaded_files=[],
        is_resume=False,
        user_profile=u_prof,
        active_memories=draft_mems,
    )
    assert "Historical Writing Reminders" in cli_initial
    assert "计算机科学与技术" in cli_initial

    cli_resumed = build_cli_turn_prompt(
        prompts=prompts,
        settings=p4_settings,
        state=eng_state,
        user_message="继续完善模块时序说明",
        uploaded_files=[],
        is_resume=True,
        user_profile=u_prof,
        active_memories=draft_mems,
    )
    assert "历史写作高频易错点提醒" in cli_resumed
    assert "工科提醒条目_" in cli_resumed


def test_phase4_profile_rest_api_and_new_session_prefill(p4_settings: Settings) -> None:
    app = create_app(p4_settings)

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            reg = await client.post(
                "/api/auth/register",
                json={"username": "student_p4", "password": "password123"},
            )
            assert reg.status_code == 200
            headers = {"Authorization": f"Bearer {reg.json()['token']}"}

            # 1. Default profile is clean
            init_prof = await client.get("/api/profile", headers=headers)
            assert init_prof.status_code == 200
            assert init_prof.json()["profile"]["has_custom_profile"] is False

            # 2. Save explicit profile
            saved_prof = await client.put(
                "/api/profile",
                json={
                    "major": "金融学",
                    "grade_level": "本科大三",
                    "preferred_discipline": "econ_mgmt",
                    "default_citation_style": "apa",
                    "school_template_notes": "图表标题不用冒号",
                },
                headers=headers,
            )
            assert saved_prof.status_code == 200
            assert saved_prof.json()["profile"]["has_custom_profile"] is True

            # 3. Creating a blank new session automatically prefills major, citation_style & tentative discipline
            created_sess = await client.post("/api/sessions", json={}, headers=headers)
            assert created_sess.status_code == 200
            sess_data = created_sess.json()
            sid = sess_data["session_id"]
            meta = sess_data["state"]["project_meta"]
            assert meta["major"] == "金融学"
            assert meta["citation_style"] == "apa"
            assert meta["discipline"] == "econ_mgmt"
            assert meta["discipline_confirmed"] is False

            # 4. Accepting a critical review issue via REST automatically records a traceable memory
            await client.put(
                f"/api/sessions/{sid}/drafts/sec1",
                json={"title": "1 引言", "content_md": "## 1 引言\n\n此处[待补充:央行统计年鉴数据]。"},
                headers=headers,
            )
            rev = await client.post(f"/api/sessions/{sid}/review/run", json={}, headers=headers)
            crit_issue = next(i for i in rev.json()["issues"] if i["severity"] == "critical")

            patched = await client.patch(
                f"/api/sessions/{sid}/review-issues/{crit_issue['issue_id']}",
                json={"status": "user_edited", "decision_note": "已补齐真实统计数据"},
                headers=headers,
            )
            assert patched.status_code == 200
            rec_mem = patched.json()["recorded_memory"]
            assert rec_mem is not None
            assert rec_mem["status"] == "active"

            # 5. Manual memory create, mute/edit, and delete
            manual = await client.post(
                "/api/profile/memories",
                json={
                    "pattern_summary": "实证回归表后必须解释系数经济显著性",
                    "discipline": "econ_mgmt",
                    "dimension": "logic",
                },
                headers=headers,
            )
            assert manual.status_code == 200
            mid = manual.json()["memory"]["memory_id"]

            muted = await client.patch(
                f"/api/profile/memories/{mid}",
                json={"status": "muted", "pattern_summary": "实证回归表后必须同时解释统计与经济显著性"},
                headers=headers,
            )
            assert muted.status_code == 200
            assert muted.json()["memory"]["status"] == "muted"
            assert "经济显著性" in muted.json()["memory"]["pattern_summary"]

            deleted = await client.delete(f"/api/profile/memories/{mid}", headers=headers)
            assert deleted.status_code == 200
            remaining_ids = [m["memory_id"] for m in deleted.json()["memories"]]
            assert mid not in remaining_ids

    asyncio.run(_run())
