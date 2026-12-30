"""Phase 2 tests: 3D evidence/claims, LocalCLIReviewer, 4-step delivery with double-check, waivers, and artifact validation."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from course_paper_writer.config import Settings
from course_paper_writer.evidence_store import EvidenceStore
from course_paper_writer.guardrails import WaiverStore, evaluate_guardrails, run_four_step_delivery
from course_paper_writer.prompts import PromptManager
from course_paper_writer.state import OutlineSection, RubricItem, SessionState, SQLiteSessionStore
from course_paper_writer.tools.exporter import export_document
from course_paper_writer.tools.isolated_reviewer import run_isolated_review


def _make_settings(tmp_path: Path) -> Settings:
    s = Settings(
        project_root=Path(__file__).resolve().parents[1],
        llm_provider="codex_cli",
        desktop_mode=True,
        data_dir=tmp_path / "data",
    )
    s.ensure_dirs()
    return s


def test_local_cli_reviewer_zero_issue_is_succeeded_and_satisfies_g3(tmp_path: Path) -> None:
    s = _make_settings(tmp_path)
    store = SQLiteSessionStore(s.db_path)
    ev = EvidenceStore(s.db_path)
    wv = WaiverStore(s.db_path)
    pm = PromptManager(s)

    state = SessionState(session_id="cli_rev_1", stage="auditing")
    state.project_meta.title = "算法复杂度实证分析"
    state.project_meta.discipline = "engineering"
    state.project_meta.discipline_confirmed = True
    state.project_meta.discipline_confirmed_by = "user"
    state.outline_sections = [OutlineSection(section_id="sec1", title="1 引言与分析")]
    state.rubric_items = [
        RubricItem(
            rubric_id="R1",
            criterion="复杂度证明",
            coverage_status="covered",
            evidence_pointer="第1节公式(1)",
            requirement_level="mandatory",
        )
    ]
    store.save_state(state)
    store.save_section_draft(
        "cli_rev_1",
        "sec1",
        "1 引言与分析",
        "## 1 引言与分析\n\n" + ("本文严格推导并实测验证了算法时间复杂度上界 O(n log n)。" * 20),
    )
    state = store.load_state("cli_rev_1")
    assert state is not None

    async def _fake_cli_invoke(prompt_text: str) -> str:
        assert "算法复杂度实证分析" in prompt_text
        return '{"summary": "全文推导严谨，未发现问题。", "issues": []}'

    rev = asyncio.run(
        run_isolated_review(
            state=state,
            store=store,
            prompts=pm,
            settings=s,
            cli_reviewer_invoke=_fake_cli_invoke,
        )
    )
    assert rev["ok"] is True
    assert rev["reviewer_backend"] == "local_cli"
    assert rev["execution_status"] == "succeeded"
    assert rev["engine"] == "local_cli+rules"

    snap = ev.get_snapshot(rev["snapshot_id"])
    g_res = evaluate_guardrails(
        state=state,
        evidence_store=ev,
        waiver_store=wv,
        uploads_dir=s.uploads_dir,
        exports_dir=s.exports_dir,
        delivery_level="final_delivery",
        snapshot=snap,
    )
    assert g_res["gates"]["G1"]["status"] == "passed"
    assert g_res["gates"]["G2"]["status"] == "not_applicable"
    assert g_res["gates"]["G3"]["status"] == "passed"
    assert g_res["gates"]["G4"]["status"] == "passed"
    assert g_res["gates"]["G7"]["status"] == "passed"


def test_four_step_delivery_publish_and_double_check_supersede(tmp_path: Path) -> None:
    s = _make_settings(tmp_path)
    store = SQLiteSessionStore(s.db_path)
    ev = EvidenceStore(s.db_path)
    wv = WaiverStore(s.db_path)
    pm = PromptManager(s)

    state = SessionState(session_id="dlv_4step", stage="auditing")
    state.project_meta.title = "四步交付闭环验证论文"
    state.project_meta.discipline = "science"
    state.project_meta.discipline_confirmed = True
    state.project_meta.discipline_confirmed_by = "user"
    state.outline_sections = [OutlineSection(section_id="sec1", title="1 研究设计")]
    store.save_state(state)
    store.save_section_draft(
        "dlv_4step",
        "sec1",
        "1 研究设计",
        "## 1 研究设计\n\n" + ("本实验采用双盲随机对照设计并完成方差分析验证。" * 15),
    )
    state = store.load_state("dlv_4step")
    assert state is not None

    async def _clean_cli(_p: str) -> str:
        return '{"summary": "通过", "issues": []}'

    asyncio.run(run_isolated_review(state=state, store=store, prompts=pm, settings=s, cli_reviewer_invoke=_clean_cli))

    # Case A: Draft mutated mid-delivery -> Step 4 double-check MUST block publish & NOT mark delivered
    def _mutating_export(*, frozen_markdown: str, target_format: str, output_path: str, staging_dir: Path) -> dict[str, Any]:
        res = export_document(
            frozen_snapshot_markdown=frozen_markdown,
            target_format=target_format,
            output_path=output_path,
            exports_dir=staging_dir,
            allowed_roots=[staging_dir],
            overwrite_confirmed=True,
            delivery_level="final_delivery",
        )
        # Simulate user editing draft while export was running (snapshot S1 -> S2)
        store.save_section_draft("dlv_4step", "sec1", "1 研究设计", "## 1 研究设计\n\n中途修改后的新版正文内容。" * 12)
        return res

    superseded = run_four_step_delivery(
        state=state,
        store=store,
        evidence_store=ev,
        waiver_store=wv,
        uploads_dir=s.uploads_dir,
        exports_dir=s.exports_dir,
        search_roots=[],
        export_callable=_mutating_export,
        delivery_level="final_delivery",
        target_format="docx",
        output_path="final_paper.docx",
    )
    assert superseded["ok"] is False
    assert superseded.get("snapshot_superseded") is True
    assert store.load_state("dlv_4step").stage != "delivered"  # type: ignore[union-attr]

    # Case B: Re-review S2 and run clean 4-step delivery -> publishes & records delivery_runs
    state = store.load_state("dlv_4step")
    assert state is not None
    asyncio.run(run_isolated_review(state=state, store=store, prompts=pm, settings=s, cli_reviewer_invoke=_clean_cli))

    def _clean_export(*, frozen_markdown: str, target_format: str, output_path: str, staging_dir: Path) -> dict[str, Any]:
        return export_document(
            frozen_snapshot_markdown=frozen_markdown,
            target_format=target_format,
            output_path=output_path,
            exports_dir=staging_dir,
            allowed_roots=[staging_dir],
            overwrite_confirmed=True,
            delivery_level="final_delivery",
        )

    published = run_four_step_delivery(
        state=state,
        store=store,
        evidence_store=ev,
        waiver_store=wv,
        uploads_dir=s.uploads_dir,
        exports_dir=s.exports_dir,
        search_roots=[],
        export_callable=_clean_export,
        delivery_level="final_delivery",
        target_format="docx",
        output_path="final_paper.docx",
    )
    assert published["ok"] is True
    assert published["validation"]["status"] == "structure_passed"
    assert Path(published["output_path"]).is_file()
    assert store.load_state("dlv_4step").stage == "delivered"  # type: ignore[union-attr]
    assert len(ev.list_delivery_runs("dlv_4step")) >= 2


def test_claim_contradiction_blocks_g6_and_waiver_resolves_g4_without_deadlock(tmp_path: Path) -> None:
    s = _make_settings(tmp_path)
    store = SQLiteSessionStore(s.db_path)
    ev = EvidenceStore(s.db_path)
    wv = WaiverStore(s.db_path)
    state = SessionState(session_id="claim_wv", stage="auditing")
    state.project_meta.discipline = "econ_mgmt"
    state.project_meta.discipline_confirmed = True
    state.project_meta.discipline_confirmed_by = "user"
    state.upsert_review_issues(
        [{"dimension": "logic", "severity": "critical", "section_id": "sec1", "problem": "论证结构可进一步强化"}]
    )
    store.save_state(state)

    # Add contradicted claim -> G6 fails and is non-waivable
    e1 = ev.add_evidence(session_id="claim_wv", source_type="reference", source_file="smith2024.pdf", verification_status="verified")
    c1 = ev.add_claim(session_id="claim_wv", section_id="sec1", claim_text="Smith(2024) 证明了该政策无效")
    ev.link_claim_evidence(
        session_id="claim_wv",
        claim_id=c1["claim_id"],
        evidence_id=e1["evidence_id"],
        support_status="contradicted",
        supporting_excerpt="原文结论为该政策在 1% 水平上显著有效。",
    )

    # Issue server waiver for G4 -> G4 becomes waived
    wv.issue_waiver(session_id="claim_wv", user_id="u1", gate_id="G4", reason="学生确认保留当前论述结构")
    res = evaluate_guardrails(
        state=state,
        evidence_store=ev,
        waiver_store=wv,
        uploads_dir=s.uploads_dir,
        exports_dir=s.exports_dir,
        delivery_level="final_delivery",
    )
    assert res["gates"]["G4"]["status"] == "waived"
    assert res["gates"]["G6"]["status"] == "failed"
    assert res["gates"]["G6"]["waivable"] is False
