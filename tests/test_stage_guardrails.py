"""Phase 2 tests: Stage-aware skill folding, prompt budget reduction, and dual-backend ToolRegistry guardrails."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from course_paper_writer.cli_backend import build_cli_turn_prompt
from course_paper_writer.config import Settings
from course_paper_writer.prompts import PromptManager
from course_paper_writer.state import AssignmentBrief, RubricItem, SessionState, SQLiteSessionStore
from course_paper_writer.tools import ToolRegistry
from course_paper_writer.tools.brief_parser import heuristic_parse_brief


@pytest.fixture()
def p2_settings(tmp_path: Path) -> Settings:
    project_root = Path(__file__).resolve().parents[1]
    s = Settings(
        llm_api_key="test-key",
        llm_base_url="https://api.example.com/v1",
        llm_model="test-model",
        project_root=project_root,
        data_dir=tmp_path / "data",
        sandbox_backend="local",
    )
    s.ensure_dirs()
    return s


def test_stage_aware_skill_folding_and_prompt_budget(p2_settings: Settings) -> None:
    pm = PromptManager(p2_settings)
    state = SessionState(session_id="sess_p2_fold")
    state.apply_patch(
        {
            "project_meta": {
                "course_name": "机器学习",
                "discipline": "engineering",
                "discipline_confirmed": True,
            }
        }
    )

    all_skills = (
        "term_paper",
        "literature_card",
        "data_viz_advisor",
        "diagram_architect",
        "math_modeling",
        "citation_verifier",
        "anti_defensive_polish",
        "rubric_peer_review",
    )
    for sk in all_skills:
        state.mark_skill_loaded(sk)  # type: ignore[arg-type]

    assert len(state.loaded_skills) == 8

    # Move to auditing: primary scenario + auditing specialists stay expanded; early drafting/intake skills fold
    state.apply_patch({"stage": "auditing"})
    active, folded = pm.resolve_stage_skills(state)
    assert active == ["term_paper", "citation_verifier", "anti_defensive_polish", "rubric_peer_review"]
    assert folded == ["literature_card", "data_viz_advisor", "diagram_architect", "math_modeling"]

    prompt_auditing = pm.build_system_prompt(state)
    assert "## Active Skill: term_paper" in prompt_auditing
    assert "## Active Skill: rubric_peer_review" in prompt_auditing
    assert "## Active Skill: anti_defensive_polish" in prompt_auditing
    assert "## Active Skill: citation_verifier" in prompt_auditing
    assert "## Active Skill: literature_card" not in prompt_auditing
    assert "## Active Skill: data_viz_advisor" not in prompt_auditing
    assert "# Folded Non-Stage Skills" in prompt_auditing
    assert "`data_viz_advisor`" in prompt_auditing

    budget = pm.inspect_prompt_budget(state)
    assert budget["saved_chars"] > 10000  # type: ignore[operator]
    assert budget["saved_ratio"] > 0.25  # type: ignore[operator]
    # Full loaded_skills ledger itself is never mutated or truncated
    assert len(state.loaded_skills) == 8


def test_explicit_load_skill_pins_for_current_stage_and_resets_on_stage_advance(p2_settings: Settings) -> None:
    pm = PromptManager(p2_settings)
    store = SQLiteSessionStore(p2_settings.db_path)
    registry = ToolRegistry(p2_settings, pm, store)

    state = SessionState(session_id="sess_p2_pin")
    state.mark_skill_loaded("term_paper")
    state.mark_skill_loaded("data_viz_advisor")
    state.mark_skill_loaded("rubric_peer_review")
    state.apply_patch(
        {
            "stage": "auditing",
            "project_meta": {"course_name": "信号与系统", "discipline": "engineering", "discipline_confirmed": True},
        }
    )
    store.save_state(state)

    # Initially folded in auditing
    assert "## Active Skill: data_viz_advisor" not in pm.build_system_prompt(state)

    # Explicit load_skill temporarily pins data_viz_advisor in auditing
    res_load = asyncio.run(registry.execute("load_skill", {"skill_name": "data_viz_advisor"}, state))
    assert res_load["ok"] is True
    assert res_load.get("pinned_for_current_stage") is True
    assert state.pinned_skill == "data_viz_advisor"
    assert "## Active Skill: data_viz_advisor" in pm.build_system_prompt(state)

    # Advancing stage automatically clears the temporary pin so prompt stays lean
    res_upd = asyncio.run(registry.execute("update_session_state", {"stage": "delivered"}, state))
    assert res_upd["ok"] is True
    assert state.pinned_skill is None
    assert "data_viz_advisor" in res_upd["summary"]["folded_skills"]
    assert "## Active Skill: data_viz_advisor" not in pm.build_system_prompt(state)


def test_cli_backend_turn_prompt_shares_stage_folding_and_resume_scope(p2_settings: Settings) -> None:
    pm = PromptManager(p2_settings)
    state = SessionState(session_id="sess_p2_cli")
    state.mark_skill_loaded("course_design")
    state.mark_skill_loaded("diagram_architect")
    state.mark_skill_loaded("literature_card")
    state.mark_skill_loaded("rubric_peer_review")
    state.apply_patch(
        {
            "stage": "auditing",
            "project_meta": {"course_name": "软件工程", "discipline": "engineering", "discipline_confirmed": True},
        }
    )

    first_turn = build_cli_turn_prompt(
        prompts=pm,
        settings=p2_settings,
        state=state,
        user_message="请开始终审",
        uploaded_files=[],
        is_resume=False,
    )
    assert "## Active Skill: course_design" in first_turn
    assert "## Active Skill: rubric_peer_review" in first_turn
    assert "## Active Skill: diagram_architect" not in first_turn
    assert "# Folded Non-Stage Skills" in first_turn

    resume_turn = build_cli_turn_prompt(
        prompts=pm,
        settings=p2_settings,
        state=state,
        user_message="继续检查图表编号",
        uploaded_files=[],
        is_resume=True,
    )
    assert "阶段技能作用域（stage=auditing）" in resume_turn
    assert "已自动折叠非本阶段长文" in resume_turn
    assert "diagram_architect" in resume_turn


def test_tool_registry_stage_guardrails_dual_backend(p2_settings: Settings) -> None:
    pm = PromptManager(p2_settings)
    store = SQLiteSessionStore(p2_settings.db_path)
    registry = ToolRegistry(p2_settings, pm, store)

    state = SessionState(
        session_id="sess_p2_guard",
        scenario="term_paper",
        assignment_brief=AssignmentBrief(task_summary="机器学习结课论文"),
        rubric_items=[RubricItem(rubric_id="R1", criterion="对比实验与消融分析", weight="40分")],
    )
    store.save_state(state)

    # 1. Early export hard gate while still in intake with active brief/rubrics and empty outline
    blocked_doc = asyncio.run(
        registry.execute(
            "document_exporter",
            {"source_markdown": "# 草稿\n\n随便写两句。", "target_format": "tex", "output_path": "early.tex"},
            state,
        )
    )
    assert blocked_doc["ok"] is False
    assert blocked_doc.get("stage_blocked") is True

    blocked_ppt = asyncio.run(
        registry.execute(
            "export_defense_pptx",
            {"deck_title": "过早答辩", "slides": [{"title": "概述", "bullets": ["要点1"]}]},
            state,
        )
    )
    assert blocked_ppt["ok"] is False
    assert blocked_ppt.get("stage_blocked") is True

    # Polish-and-defense direct scenario is exempt from outline requirement
    polish_state = SessionState(
        session_id="sess_p2_polish",
        scenario="polish_and_defense",
        assignment_brief=AssignmentBrief(task_summary="已有初稿直接润色"),
    )
    allowed_polish = asyncio.run(
        registry.execute(
            "document_exporter",
            {"source_markdown": "# 润色稿\n\n正文内容。", "target_format": "tex", "output_path": "polished.tex"},
            polish_state,
        )
    )
    assert allowed_polish["ok"] is True

    # 2. Stage transition guardrails: jumping to drafting without discipline confirmation or outline
    jump_res = asyncio.run(registry.execute("update_session_state", {"stage": "drafting"}, state))
    assert jump_res["ok"] is True
    warnings_joined = " ".join(jump_res.get("stage_warnings") or [])
    assert "discipline_confirmed=False" in warnings_joined
    assert "outline_sections" in warnings_joined

    # Confirm discipline & outline, then drafting export succeeds with draft-preview stage warning
    asyncio.run(
        registry.execute(
            "update_session_state",
            {
                "project_meta": {"course_name": "机器学习", "discipline": "engineering", "discipline_confirmed": True},
                "outline_sections": [{"section_id": "1", "title": "引言与对比实验", "rubric_ids": ["R1"]}],
                "rubric_items": [
                    {"rubric_id": "R1", "criterion": "对比实验与消融分析", "coverage_status": "covered", "evidence_pointer": "第1节"}
                ],
            },
            state,
        )
    )
    draft_export = asyncio.run(
        registry.execute(
            "document_exporter",
            {"source_markdown": "# 1 引言与对比实验\n\n已完成实测对比。", "target_format": "tex", "output_path": "draft.tex"},
            state,
        )
    )
    assert draft_export["ok"] is True
    assert any("阶段草稿预览" in w for w in (draft_export.get("stage_warnings") or []))

    # 3. Plotting guardrail before & after profile_dataset
    upload_dir = p2_settings.uploads_dir / state.session_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    (upload_dir / "bench_metrics.csv").write_text(
        "model,acc\nBaseline,0.81\nBaseline,0.82\nBaseline,0.80\nBaseline,0.83\nOurs,0.91\nOurs,0.92\nOurs,0.90\nOurs,0.93\n",
        encoding="utf-8",
    )
    plot_before = asyncio.run(
        registry.execute(
            "python_sandbox",
            {"purpose": "plotting", "code": "print('plot dry check')"},
            state,
        )
    )
    assert plot_before["ok"] is True
    assert any("bench_metrics.csv" in w and "profile_dataset" in w for w in (plot_before.get("stage_warnings") or []))

    prof_res = asyncio.run(
        registry.execute(
            "profile_dataset",
            {"file_path": "bench_metrics.csv", "group_by": "model"},
            state,
        )
    )
    assert prof_res["ok"] is True
    assert "bench_metrics.csv" in state.profiled_datasets

    plot_after = asyncio.run(
        registry.execute(
            "python_sandbox",
            {"purpose": "plotting", "code": "print('plot after profile')"},
            state,
        )
    )
    assert plot_after["ok"] is True
    assert not plot_after.get("stage_warnings")

    # 4. Premature 'delivered' stage warning when 4 audit gates haven't all passed
    deliv_res = asyncio.run(registry.execute("update_session_state", {"stage": "delivered"}, state))
    assert any("0/4" in w for w in (deliv_res.get("stage_warnings") or []))


def test_legacy_state_compat_and_ml_discipline_keyword() -> None:
    # Legacy state JSON without pinned_skill or profiled_datasets loads seamlessly
    legacy = SessionState.model_validate(
        {
            "session_id": "legacy_01",
            "stage": "drafting",
            "loaded_skills": ["term_paper", "literature_card"],
            "project_meta": {"course_name": "机器学习"},
        }
    )
    assert legacy.pinned_skill is None
    assert legacy.profiled_datasets == []

    # Regression check for browser E2E finding: 《机器学习》 maps to engineering
    parsed = heuristic_parse_brief("《机器学习》课程结课论文要求：字数4000-6000字，引用至少12篇文献。")
    assert parsed["inferred_discipline"] == "engineering"
    assert parsed["course_name"] == "机器学习"
