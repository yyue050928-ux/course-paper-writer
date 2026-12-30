"""Offline automated test suite covering state, skills, tools, guardrails, and mock-LLM loop."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from course_paper_writer.agent import CourseworkAgent, extract_inline_file_mentions
from course_paper_writer.approval import ApprovalDecision, ApprovalPolicy
from course_paper_writer.cli import build_parser
from course_paper_writer.config import Settings
from course_paper_writer.prompts import PromptManager
from course_paper_writer.state import SessionState, SQLiteSessionStore
from course_paper_writer.tools.academic_search import format_citation
from course_paper_writer.tools.exporter import export_document
from course_paper_writer.tools.file_parser import parse_file
from course_paper_writer.tools.python_sandbox import run_python_sandbox
from course_paper_writer.tui import CodexTerminalUI


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    project_root = Path(__file__).resolve().parents[1]
    settings = Settings(
        project_root=project_root,
        llm_api_key="test-key",
        data_dir=tmp_path / "data",
    )
    settings.ensure_dirs()
    return settings


def test_schemas_are_valid_and_aligned(test_settings: Settings) -> None:
    tools_data = json.loads((test_settings.schemas_dir / "tools.json").read_text(encoding="utf-8"))
    tool_names = [t["name"] for t in tools_data["tools"]]
    assert tool_names == [
        "load_skill",
        "update_session_state",
        "parse_assignment_brief",
        "file_parser",
        "academic_search",
        "textbook_search",
        "verify_references",
        "profile_dataset",
        "web_search",
        "python_sandbox",
        "confirm_step",
        "save_section_draft",
        "read_section_draft",
        "run_independent_review",
        "resolve_review_issue",
        "document_exporter",
        "session_rag_search",
        "export_defense_pptx",
    ]

    state_schema = json.loads(
        (test_settings.schemas_dir / "session_state.schema.json").read_text(encoding="utf-8")
    )
    for key in (
        "session_id",
        "scenario",
        "stage",
        "project_meta",
        "verified_references",
        "placeholders",
        "terminology_ledger",
        "audit_gates",
    ):
        assert key in state_schema["properties"]
    assert "onboarding_completed" in state_schema["properties"]["project_meta"]["properties"]


def test_state_ledger_and_sqlite_persistence(test_settings: Settings) -> None:
    store = SQLiteSessionStore(test_settings.db_path)
    state = store.get_or_create_state("sess01")
    state.mark_skill_loaded("lab_report")
    state.apply_patch(
        {
            "stage": "drafting",
            "project_meta": {"course_name": "大学物理实验", "title": "单摆测重力加速度"},
            "symbol_table": [{"symbol": "L", "meaning": "有效摆长", "unit": "m"}],
            "placeholders": [
                {"placeholder_id": "P1", "section_id": "5.1", "description": "第 5 组实测时间 t5", "resolved": False}
            ],
        }
    )
    r1 = state.add_reference(formatted_citation="张三. 示例文献[J]. 2024.", title="示例文献", doi="10.1000/abc")
    r2 = state.add_reference(formatted_citation="张三. 示例文献[J]. 2024.", title="示例文献", doi="10.1000/ABC")
    assert r1.ref_index == 1
    assert r2.ref_index == 1  # deduplicated by DOI

    store.save_state(state)
    reloaded = store.load_state("sess01")
    assert reloaded is not None
    assert reloaded.scenario == "lab_report"
    assert reloaded.project_meta.course_name == "大学物理实验"
    assert len(reloaded.verified_references) == 1
    assert len(reloaded.placeholders) == 1


def test_prompt_manager_loads_router_and_skills(test_settings: Settings) -> None:
    pm = PromptManager(test_settings)
    state = SessionState(session_id="s-prompt")
    base = pm.build_system_prompt(state)
    assert "load_skill" in base
    assert "<session_state>" in base

    state.mark_skill_loaded("course_design")
    enriched = pm.build_system_prompt(state, uploaded_files=["schema.sql"])
    assert "Active Skill: course_design" in enriched
    assert "schema.sql" in enriched


def test_file_parser_csv_docx_pptx_and_path_guard(test_settings: Settings, tmp_path: Path) -> None:
    upload_dir = test_settings.uploads_dir / "sess_files"
    upload_dir.mkdir(parents=True, exist_ok=True)

    # CSV
    csv_file = upload_dir / "data.csv"
    csv_file.write_text("trial,time_s\n1,89.72\n2,89.84\n", encoding="utf-8")
    csv_res = parse_file(file_path="data.csv", allowed_roots=[upload_dir], mode="full")
    assert csv_res["ok"] is True
    assert "89.72" in csv_res["content"]

    # DOCX
    from docx import Document

    docx_file = upload_dir / "guide.docx"
    doc = Document()
    doc.add_heading("实验一 单摆实验", level=1)
    doc.add_paragraph("测量 50 次全振动时间。")
    doc.save(str(docx_file))
    docx_res = parse_file(file_path="guide.docx", allowed_roots=[upload_dir], mode="outline")
    assert docx_res["ok"] is True
    assert "实验一 单摆实验" in docx_res["content"]

    # PPTX
    from pptx import Presentation

    pptx_file = upload_dir / "lecture.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "进程调度与 EEVDF"
    prs.save(str(pptx_file))
    pptx_res = parse_file(file_path="lecture.pptx", allowed_roots=[upload_dir], mode="outline")
    assert pptx_res["ok"] is True
    assert "EEVDF" in pptx_res["content"]

    # Path traversal outside allowed_roots must fail
    secret = tmp_path / "outside.txt"
    secret.write_text("top-secret", encoding="utf-8")
    blocked = parse_file(file_path=str(secret), allowed_roots=[upload_dir], mode="full")
    assert blocked["ok"] is False


def test_python_sandbox_uncertainty_and_plot(test_settings: Settings) -> None:
    code = """
import math, numpy as np
import matplotlib.pyplot as plt

t = np.array([89.72, 89.84, 89.68, 89.80])
T = t / 50.0
T_mean = T.mean()
u_A = np.sqrt(np.sum((T - T_mean) ** 2) / (len(T) * (len(T) - 1)))
g = 4 * math.pi**2 * 0.800 / (T_mean ** 2)
print(f"T_mean={T_mean:.4f}, u_A={u_A:.5f}, g={g:.3f}")

plt.figure(figsize=(4, 3))
plt.plot([1, 2, 3, 4], T, "o-")
plt.xlabel("Trial")
plt.ylabel("T / s")
plt.tight_layout()
plt.savefig("pendulum.png", dpi=120)
"""
    res = run_python_sandbox(
        code=code,
        purpose="uncertainty",
        sandbox_root=test_settings.sandbox_dir,
        session_id="sess_lab",
        timeout_sec=20,
    )
    assert res["ok"] is True, res.get("stderr")
    assert "T_mean=1.7952" in res["stdout"]
    assert "u_A=0.00073" in res["stdout"]
    assert "g=9.800" in res["stdout"]
    assert any(p.endswith("pendulum.png") for p in res["generated_files"])


def test_exporter_docx_tex_and_overwrite_guard(test_settings: Settings) -> None:
    md = "# 测试报告\n\n## 1. 数据表\n\n| 组别 | 周期/s |\n| --- | --- |\n| 1 | 1.7944 |\n\n正文结论：**实验误差为 0.06%**。\n"
    exp_dir = test_settings.exports_dir / "sess_exp"

    # First docx export succeeds
    r1 = export_document(
        source_markdown=md,
        target_format="docx",
        output_path="report.docx",
        exports_dir=exp_dir,
        allowed_roots=[exp_dir],
    )
    assert r1["ok"] is True
    assert Path(r1["output_path"]).is_file()

    # Overwriting without confirmation is blocked
    r2 = export_document(
        source_markdown=md,
        target_format="docx",
        output_path="report.docx",
        exports_dir=exp_dir,
        allowed_roots=[exp_dir],
        overwrite_confirmed=False,
    )
    assert r2["ok"] is False
    assert r2["needs_confirmation"] is True

    # Overwriting with explicit confirmation succeeds
    r3 = export_document(
        source_markdown=md,
        target_format="docx",
        output_path="report.docx",
        exports_dir=exp_dir,
        allowed_roots=[exp_dir],
        overwrite_confirmed=True,
    )
    assert r3["ok"] is True

    # LaTeX export succeeds
    r4 = export_document(
        source_markdown=md,
        target_format="tex",
        output_path="report.tex",
        exports_dir=exp_dir,
        allowed_roots=[exp_dir],
    )
    assert r4["ok"] is True
    assert "\\documentclass" in Path(r4["output_path"]).read_text(encoding="utf-8")


def test_citation_formatter_styles() -> None:
    item = {
        "authors": ["Alice Zhang", "Bob Li"],
        "title": "Fair Scheduling in Modern OS Kernels",
        "year": 2024,
        "venue": "ACM SIGOPS",
        "volume": "58",
        "issue": "2",
        "pages": "12-25",
        "doi": "10.1145/123456",
        "doc_type": "J",
    }
    gbt = format_citation(item, "gbt7714")
    assert "[J]" in gbt and "DOI: 10.1145/123456" in gbt
    assert "(2024)" in format_citation(item, "apa")
    assert "vol. 58" in format_citation(item, "ieee")


def test_agent_end_to_end_mock_loop(test_settings: Settings) -> None:
    """Verify load_skill -> python_sandbox -> update_session_state -> final reply end-to-end."""

    class _FakeCompletions:
        def __init__(self) -> None:
            self.step = 0

        async def create(self, **kwargs: Any) -> Any:
            self.step += 1
            if self.step == 1:
                tc = SimpleNamespace(
                    id="call_1",
                    function=SimpleNamespace(name="load_skill", arguments='{"skill_name": "lab_report"}'),
                )
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc]))])
            if self.step == 2:
                tc1 = SimpleNamespace(
                    id="call_2",
                    function=SimpleNamespace(
                        name="python_sandbox",
                        arguments=json.dumps({"code": "print(round(89.72/50, 4))", "purpose": "statistics"}),
                    ),
                )
                tc2 = SimpleNamespace(
                    id="call_3",
                    function=SimpleNamespace(
                        name="update_session_state",
                        arguments=json.dumps(
                            {
                                "stage": "drafting",
                                "project_meta": {"course_name": "大学物理", "title": "单摆实验"},
                                "placeholders": [
                                    {"placeholder_id": "P1", "description": "第 5 组实测时间", "resolved": False}
                                ],
                            }
                        ),
                    ),
                )
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc1, tc2]))]
                )
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content="已通过 Python 精确算得 T1 = 1.7944 s；第 5 组缺失数据已保留占位符，绝不编造。",
                            tool_calls=[],
                        )
                    )
                ]
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
    from course_paper_writer.approval import ApprovalPolicy

    agent = CourseworkAgent(settings=test_settings, client=fake_client, approval_policy=ApprovalPolicy(mode="auto"))

    turn = asyncio.run(agent.chat("帮我算一下单摆实验数据", session_id="e2e_01"))
    assert "1.7944" in turn.reply
    assert turn.state.scenario == "lab_report"
    assert "lab_report" in turn.state.loaded_skills
    assert turn.state.stage == "drafting"
    assert turn.state.project_meta.course_name == "大学物理"
    assert len(turn.tool_events) == 3

    # Verify history & state were persisted to SQLite
    msgs = agent.store.load_messages("e2e_01")
    assert len(msgs) >= 5


def test_approval_policy_modes_and_overwrite_guard() -> None:
    policy = ApprovalPolicy(mode="confirm")
    assert policy.needs_approval("load_skill", {}) is False
    assert policy.needs_approval("file_parser", {"file_path": "a.pdf"}) is False
    assert policy.needs_approval("python_sandbox", {"code": "print(1)"}) is True
    assert policy.needs_approval("confirm_step", {}) is False

    # Session-level allow bypasses repeated prompts for that tool
    policy.allow_for_session("python_sandbox")
    assert policy.needs_approval("python_sandbox", {"code": "print(2)"}) is False

    # Strict mode requires approval for read tools too (except load_skill)
    policy.set_mode("strict")
    policy.reset_session_allows()
    assert policy.needs_approval("file_parser", {"file_path": "a.pdf"}) is True
    assert policy.needs_approval("load_skill", {}) is False

    # Auto mode skips prompts EXCEPT overwriting an existing exported document
    policy.set_mode("auto")
    assert policy.needs_approval("python_sandbox", {"code": "print(3)"}) is False
    assert policy.needs_approval("document_exporter", {"output_path": "x.docx"}, export_target_exists=False) is False
    assert policy.needs_approval("document_exporter", {"output_path": "x.docx"}, export_target_exists=True) is True
    assert (
        policy.needs_approval(
            "document_exporter",
            {"output_path": "x.docx", "overwrite_confirmed": True},
            export_target_exists=True,
        )
        is False
    )


def test_inline_file_mentions_extraction(tmp_path: Path) -> None:
    f1 = tmp_path / "lab_data.csv"
    f2 = tmp_path / "my guide.docx"
    f1.write_text("a,b\n1,2\n", encoding="utf-8")
    f2.write_text("placeholder", encoding="utf-8")

    found = extract_inline_file_mentions('帮我分析 @lab_data.csv 并对照 @"my guide.docx" 写报告', base_dir=tmp_path)
    assert found == [f1.resolve(), f2.resolve()]


def _make_mock_streaming_client() -> Any:
    """Deterministic streaming mock LLM client used solely inside automated unit tests."""

    class _MockCompletions:
        def __init__(self) -> None:
            self.round = 0

        async def create(self, **kwargs: Any) -> Any:
            self.round += 1

            async def _gen(chunks: list[Any]) -> Any:
                for ch in chunks:
                    yield ch

            def _txt(tok: str) -> Any:
                return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=tok, tool_calls=None))])

            def _tc(idx: int, cid: str, name: str, args_str: str) -> Any:
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            delta=SimpleNamespace(
                                content=None,
                                tool_calls=[
                                    SimpleNamespace(
                                        index=idx,
                                        id=cid,
                                        function=SimpleNamespace(name=name, arguments=args_str),
                                    )
                                ],
                            )
                        )
                    ]
                )

            if self.round == 1:
                return _gen(
                    [
                        _tc(0, "t1", "load_skill", '{"skill_name": "lab_report"}'),
                        _tc(1, "t2", "python_sandbox", '{"purpose": "uncertainty", "code": "print(9.800)"}'),
                    ]
                )
            if self.round == 2:
                return _gen(
                    [
                        _tc(
                            0,
                            "t3",
                            "confirm_step",
                            json.dumps(
                                {
                                    "step_title": "确认《大学物理》实验报告大纲与下一步",
                                    "summary": "测试大纲确认",
                                    "options": ["确认继续", "调整大纲"],
                                },
                                ensure_ascii=False,
                            ),
                        )
                    ]
                )
            reply = "已完成实验数据处理与大纲确认。"
            self.round = 0
            return _gen([_txt(reply[i : i + 4]) for i in range(0, len(reply), 4)])

    return SimpleNamespace(chat=SimpleNamespace(completions=_MockCompletions()))


def test_streaming_approval_rejection_and_confirm_step(test_settings: Settings) -> None:
    """Verify live token streaming, rejected tool feedback loop, and interactive confirm_step."""
    streamed_tokens: list[str] = []
    confirmed_steps: list[str] = []

    async def on_token(tok: str) -> None:
        streamed_tokens.append(tok)

    async def on_approve(name: str, args: dict[str, Any], export_exists: bool) -> ApprovalDecision:
        # Reject python_sandbox with feedback to verify tool does NOT run and feedback is sent back
        if name == "python_sandbox":
            return ApprovalDecision(decision="reject", feedback="先别运行，直接向我确认大纲。")
        return ApprovalDecision(decision="approve")

    async def on_confirm(title: str, summary: str, options: list[str], allow_custom: bool) -> dict[str, Any]:
        confirmed_steps.append(title)
        return {"ok": True, "confirmed": True, "selected_option": options[0], "user_comment": ""}

    mock_client = _make_mock_streaming_client()
    agent = CourseworkAgent(
        settings=test_settings,
        client=mock_client,
        approval_policy=ApprovalPolicy(mode="confirm"),
    )

    turn = asyncio.run(
        agent.chat(
            "请帮我处理单摆实验报告",
            session_id="stream_01",
            stream=True,
            on_token=on_token,
            on_tool_approve=on_approve,
            on_confirm_step=on_confirm,
        )
    )

    assert len(streamed_tokens) >= 3
    assert "已完成实验数据处理" in "".join(streamed_tokens)
    assert confirmed_steps == ["确认《大学物理》实验报告大纲与下一步"]

    sandbox_events = [e for e in turn.tool_events if e["tool"] == "python_sandbox"]
    assert len(sandbox_events) == 1
    assert sandbox_events[0]["result"]["rejected_by_user"] is True
    assert "直接向我确认大纲" in sandbox_events[0]["result"]["user_feedback"]


def test_tui_banner_and_cards_render_cleanly(test_settings: Settings) -> None:
    parser = build_parser()
    parsed = parser.parse_args(["--mode", "strict"])
    assert parsed.mode == "strict"

    agent = CourseworkAgent(settings=test_settings, client=_make_mock_streaming_client())
    ui = CodexTerminalUI(agent, session_id="ui_render")
    with ui.console.capture() as cap:
        ui.render_banner()
        ui.console.print(ui._render_tool_card("python_sandbox", {"purpose": "uncertainty", "code": "x = 1 + 1"}, False))
        ui.console.print(
            ui._render_tool_card(
                "document_exporter",
                {"target_format": "docx", "output_path": "report.docx", "citation_style": "gbt7714"},
                True,
            )
        )
    out = cap.get()
    assert "Course Paper Writer" in out
    assert "步骤审批" in out
    assert "覆盖确认" in out


def test_textbook_search_formatting_and_import_offline(test_settings: Settings) -> None:
    from course_paper_writer.tools.textbook_search import (
        _is_safe_public_url,
        _merge_duplicates,
        _parse_douban_subject_html,
        format_book_citation,
        import_textbook_to_session,
    )

    sample_douban_html = """
    <h1><span property="v:itemreviewed">计算机网络（第8版）</span></h1>
    <div id="info">
      <span class="pl">作者</span>: 谢希仁<br/>
      <span class="pl">出版社:</span> 电子工业出版社<br/>
      <span class="pl">出版年:</span> 2021-6<br/>
      <span class="pl">ISBN:</span> 9787121411748<br/>
    </div>
    <div class="intro"><p>普通高等教育国家级规划教材。</p></div>
    <div id="dir_35481920_full">第1章 概述 1<br/>1.1 计算机网络在信息时代中的作用 1<br/>收起</div>
    """
    parsed_cn = _parse_douban_subject_html(
        "35481920", sample_douban_html, {"title": "计算机网络（第8版）", "author_name": "谢希仁", "year": "2021"}
    )
    assert parsed_cn["publisher"] == "电子工业出版社"
    assert parsed_cn["isbn"] == "9787121411748"
    assert "第1章 概述 1" in parsed_cn["toc"]

    merged = _merge_duplicates(
        [
            parsed_cn,
            {
                "title": "计算机网络",
                "authors": ["谢希仁"],
                "publisher": "电子工业出版社",
                "year": None,
                "isbn": "",
                "doi": "",
                "pdf_url": "",
                "reader_url": "https://weread.qq.com/web/reader/demo123",
                "ebook_status": "online_reader",
                "description": "",
                "toc": "",
                "subjects": [],
                "source": "微信读书电子书",
            },
        ]
    )
    assert len(merged) == 1
    assert merged[0]["isbn"] == "9787121411748"
    assert merged[0]["ebook_status"] == "online_reader"
    assert "weread.qq.com" in merged[0]["reader_url"]
    assert "豆瓣读书 + 微信读书电子书" in merged[0]["source"]

    cit = format_book_citation(
        title="《计算机网络（第8版）》",
        authors=["谢希仁"],
        publisher="电子工业出版社",
        year=2021,
        isbn="9787121411748",
        style="gbt7714",
    )
    assert "谢希仁. 计算机网络（第8版）[M]. 电子工业出版社, 2021." in cit
    assert _is_safe_public_url("http://127.0.0.1:18765/secret.pdf") is False
    assert _is_safe_public_url("file:///C:/Windows/win.ini") is False

    upload_dir = test_settings.uploads_dir / "tb_sess"
    imported = asyncio.run(
        import_textbook_to_session(
            book={
                "title": "计算机网络（第8版）",
                "authors": ["谢希仁"],
                "publisher": "电子工业出版社",
                "year": 2021,
                "isbn": "9787121411748",
                "reader_url": "https://books.google.com/books?id=demo",
                "description": "本书系统介绍计算机网络体系结构、物理层、数据链路层、网络层、运输层与应用层核心协议。",
                "toc": "第1章 概述 1\n1.1 计算机网络在信息时代中的作用 1",
                "subjects": ["计算机网络", "TCP/IP"],
                "source": "豆瓣读书 + 微信读书电子书",
            },
            session_upload_dir=upload_dir,
        )
    )
    assert imported["ok"] is True
    assert imported["has_toc"] is True
    saved_names = [f["name"] for f in imported["saved_files"]]
    assert any(name.startswith("教材档案_") and name.endswith(".md") for name in saved_names)
    dossier_file = upload_dir / saved_names[0]
    dossier_text = dossier_file.read_text(encoding="utf-8")
    assert "电子工业出版社" in dossier_text
    assert "9787121411748" in dossier_text
    assert "教材完整章节目录" in dossier_text
    assert "第1章 概述 1" in dossier_text


def test_session_onboarding_completed_persistence(test_settings: Settings) -> None:
    from fastapi.testclient import TestClient

    from course_paper_writer.server.api import create_app

    app = create_app(test_settings)
    with TestClient(app) as client:
        guest = client.post("/api/auth/guest").json()
        headers = {"Authorization": f"Bearer {guest['token']}"}

        created = client.post("/api/sessions", json={}, headers=headers).json()
        sid = created["session_id"]
        assert created["state"]["project_meta"]["onboarding_completed"] is False

        client.patch(
            f"/api/sessions/{sid}/discipline",
            json={"discipline": "engineering", "confirmed": True},
            headers=headers,
        )
        client.patch(
            f"/api/sessions/{sid}/scenario",
            json={"scenario": "course_design"},
            headers=headers,
        )
        done_resp = client.patch(
            f"/api/sessions/{sid}/onboarding",
            json={"completed": True},
            headers=headers,
        )
        assert done_resp.status_code == 200
        assert done_resp.json()["state"]["project_meta"]["onboarding_completed"] is True

        reloaded = client.get(f"/api/sessions/{sid}", headers=headers).json()
        assert reloaded["state"]["project_meta"]["discipline"] == "engineering"
        assert reloaded["state"]["scenario"] == "course_design"
        assert reloaded["state"]["project_meta"]["onboarding_completed"] is True



