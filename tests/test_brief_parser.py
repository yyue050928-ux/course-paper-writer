"""Comprehensive unit & integration tests for Phase 1 Brief-to-Rubric closed-loop workflow."""

from __future__ import annotations

import asyncio
import json
import struct
import zlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from course_paper_writer.config import Settings
from course_paper_writer.mcp_bridge import CourseworkMCPServer
from course_paper_writer.prompts import PromptManager
from course_paper_writer.server.api import create_app
from course_paper_writer.state import RubricItem, SessionState, SQLiteSessionStore
from course_paper_writer.tools import ToolRegistry
from course_paper_writer.tools.brief_parser import (
    heuristic_parse_brief,
    parse_assignment_brief,
)
from course_paper_writer.tools.exporter import export_document, run_export_preflight
from course_paper_writer.tools.file_parser import parse_file


def _make_minimal_png(width: int = 320, height: int = 180) -> bytes:
    """Build a valid tiny RGB PNG in memory without requiring Pillow."""

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw_rows = b"".join(b"\x00" + (b"\xf8\xf6\xf2" * width) for _ in range(height))
    idat = zlib.compress(raw_rows, level=1)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


@pytest.fixture()
def phase1_settings(tmp_path: Path) -> Settings:
    project_root = Path(__file__).resolve().parents[1]
    s = Settings(
        project_root=project_root,
        llm_api_key="",
        data_dir=tmp_path / "data",
        jwt_secret="phase1-brief-test-secret-2026",
        sandbox_backend="local",
    )
    s.ensure_dirs()
    return s


def test_heuristic_parse_brief_across_four_disciplines() -> None:
    # 1. Engineering Course Design
    eng_text = """
    《操作系统》课程设计任务书
    一、交付要求：截止时间：第16周周日23:59前提交。需提交课程设计报告（Word版与PDF版）、完整源代码压缩包及课堂答辩PPT。
    正文字数 4000-6000 字，参考文献不少于 12 篇，采用 IEEE 或 GB/T 7714 格式，正文小四号宋体、1.5倍行距。
    严禁抄袭开源仓库代码，查重率不得超过 15%。
    二、评分标准：
    1. 需求与多方案选型对比（20分）：对比至少两种调度策略并给出量化依据；
    2. 系统总体架构与模块设计（30%）：必须包含系统架构图与核心数据结构说明；
    3. 核心算法实现与压测验证（35分）：提供真实基准压测曲线与排错复盘；
    4. 文档规范与答辩表现（15分）：排版规范、图表编号一致。
    """
    eng = heuristic_parse_brief(eng_text, source_files=["操作系统课设任务书.docx"])
    assert eng["course_name"] == "操作系统"
    assert eng["inferred_discipline"] == "engineering"
    assert eng["inferred_scenario"] == "course_design"
    eb = eng["assignment_brief"]
    assert eb.format_constraints.min_words == 4000
    assert eb.format_constraints.max_words == 6000
    assert eb.format_constraints.min_references == 12
    assert "第16周" in eb.deadline
    kinds = {d.kind for d in eb.deliverables}
    assert {"paper", "code", "slides"} <= kinds
    assert len(eb.prohibitions) >= 1
    assert len(eng["rubric_items"]) == 4
    assert eng["rubric_items"][0].rubric_id == "R1"
    assert eng["rubric_items"][0].weight == "20分"
    assert "调度策略" in eng["rubric_items"][0].evidence_requirement

    # 2. Science Lab Report
    sci_text = """
    课程名称：大学物理实验
    实验报告要求：全文不少于 2500 字，包含实验原理、实验数据、不确定度评定、误差分析与结论。
    评分细则：
    | 评分维度 | 分值 | 细则说明 |
    | --- | --- | --- |
    | 公式推导与量纲 | 25分 | 锁定全部物理量符号与单位 |
    | A/B类合成不确定度计算 | 45分 | 有效数字末位严格对齐 |
    | 方向性误差物理归因 | 30分 | 禁止笼统归结为人为读数失误 |
    """
    sci = heuristic_parse_brief(sci_text)
    assert sci["course_name"] == "大学物理实验"
    assert sci["inferred_discipline"] == "science"
    assert sci["inferred_scenario"] == "lab_report"
    assert sci["assignment_brief"].format_constraints.min_words == 2500
    assert len(sci["rubric_items"]) == 3
    assert sci["rubric_items"][1].weight == "45分"

    # 3. Econ/Mgmt Empirical Term Paper
    econ_text = """
    《计量经济学》课程结课论文要求
    篇幅不少于 5000 字，不超过 8000 字；引用至少 15 篇中外文核心文献（APA 格式）；提交实证原始数据集 Excel。
    考核要求：
    - 研究假设与理论机制：25%，紧密结合课堂计量模型
    - 基准回归与三线表呈现：35%，汇报标准误与显著性
    - 内生性与稳健性检验：40%，至少采用两种稳健性方法并说明因果边界
    """
    econ = heuristic_parse_brief(econ_text)
    assert econ["course_name"] == "计量经济学"
    assert econ["inferred_discipline"] == "econ_mgmt"
    assert econ["inferred_scenario"] == "term_paper"
    assert econ["inferred_citation_style"] == "apa"
    assert econ["assignment_brief"].format_constraints.min_words == 5000
    assert econ["assignment_brief"].format_constraints.max_words == 8000
    assert econ["assignment_brief"].format_constraints.min_references == 15
    assert any(d.kind == "dataset" for d in econ["assignment_brief"].deliverables)
    assert len(econ["rubric_items"]) == 3

    # 4. Humanities Term Paper (numbered criteria without explicit weights)
    hum_text = """
    《中国近代史》期末论文写作要求
    字数要求：3500字以上，参考文献不少于八篇，采用国家标准 GB/T 7714。杜绝空心抒情与AI代写套话。
    具体要求：
    1. 学术史梳理：厘清既有研究的代表流派与分歧焦点
    2. 一手史料细读：至少引用两处原始档案或报刊史料并注明卷页
    3. 立论边界检视：主动讨论反例与史料局限
    """
    hum = heuristic_parse_brief(hum_text)
    assert hum["course_name"] == "中国近代史"
    assert hum["inferred_discipline"] == "humanities"
    assert hum["inferred_scenario"] == "term_paper"
    assert hum["inferred_citation_style"] == "gbt7714"
    assert hum["assignment_brief"].format_constraints.min_words == 3500
    assert hum["assignment_brief"].format_constraints.min_references == 8
    assert len(hum["rubric_items"]) == 3


def test_llm_refinement_malformed_json_and_vision_400_fallback(
    phase1_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    upload_dir = phase1_settings.uploads_dir / "sess_vis"
    upload_dir.mkdir(parents=True, exist_ok=True)
    img_path = upload_dir / "wechat_notice.png"
    img_path.write_bytes(_make_minimal_png(400, 220))

    # Force WinRT OCR helper to return empty string in sub-case 1 so pure-text model 400 fallback is tested cleanly
    monkeypatch.setattr("course_paper_writer.tools.brief_parser._try_windows_native_ocr", lambda _p: "")

    class _PureTextRejectVisionClient:
        def __init__(self) -> None:
            self.chat = SimpleNamespace(completions=self)

        async def create(self, **kwargs: Any) -> Any:
            msgs = kwargs.get("messages") or []
            user_content = msgs[-1]["content"]
            if isinstance(user_content, list):
                raise RuntimeError("400 Bad Request: image_url is not supported by deepseek-chat")
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="NOT VALID JSON {{{")
                    )
                ]
            )

    # Case A: Image-only with pure-text model + no local OCR -> graceful ok=False with actionable guidance
    res_img_only = asyncio.run(
        parse_assignment_brief(
            file_paths=["wechat_notice.png"],
            raw_text="",
            allowed_roots=[upload_dir],
            llm_client=_PureTextRejectVisionClient(),
        )
    )
    assert res_img_only["ok"] is False
    assert "不支持直接识图" in res_img_only["error"]

    # Case B: Image + supplementary text + malformed LLM JSON -> degrades smoothly to heuristic rules!
    res_with_text = asyncio.run(
        parse_assignment_brief(
            file_paths=["wechat_notice.png"],
            raw_text="《软件工程》课程设计：不少于 3000 字，1. 架构设计（40%）；2. 测试闭环（60%）。",
            allowed_roots=[upload_dir],
            llm_client=_PureTextRejectVisionClient(),
        )
    )
    assert res_with_text["ok"] is True
    assert res_with_text["course_name"] == "软件工程"
    assert res_with_text["assignment_brief"]["format_constraints"]["min_words"] == 3000
    assert len(res_with_text["rubric_items"]) == 2

    # Case C: Valid Mock LLM JSON enriches heuristic output
    class _ValidLLMClient:
        def __init__(self) -> None:
            self.chat = SimpleNamespace(completions=self)

        async def create(self, **_kwargs: Any) -> Any:
            payload = {
                "course_name": "编译原理",
                "inferred_discipline": "engineering",
                "inferred_scenario": "course_design",
                "inferred_citation_style": "gbt7714",
                "task_summary": "实现 SysY 子集编译器并完成前端词法语法分析与中间代码优化报告",
                "deadline": "2026年6月20日",
                "min_words": 4500,
                "max_words": 7000,
                "min_references": 10,
                "required_sections": ["引言", "词法与语法分析设计", "SSA优化实现", "基准测试"],
                "font_and_layout_notes": "A4 纵向，宋体小四",
                "prohibitions": ["禁止直接调用现成 ANTLR 生成器代替手写递归下降"],
                "deliverables": [
                    {"name": "编译器设计报告", "kind": "paper", "required": True},
                    {"name": "C++/Rust 编译器源码", "kind": "code", "required": True},
                ],
                "rubric_items": [
                    {"criterion": "前端语法树构建", "weight": "40%", "evidence_requirement": "展示 AST 结构图与错误恢复用例"},
                    {"criterion": "优化遍性能加速比", "weight": "60%", "evidence_requirement": "至少5组测试集开启优化前后耗时对比表"},
                ],
            }
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=f"```json\n{json.dumps(payload, ensure_ascii=False)}\n```"))]
            )

    res_llm = asyncio.run(
        parse_assignment_brief(
            raw_text="编译原理大作业：手写SysY编译器，4500-7000字",
            allowed_roots=[upload_dir],
            llm_client=_ValidLLMClient(),
        )
    )
    assert res_llm["ok"] is True
    assert res_llm["engine"] == "llm+rules"
    assert res_llm["course_name"] == "编译原理"
    assert res_llm["rubric_items"][1]["evidence_requirement"].startswith("至少5组")


def test_file_parser_image_metadata_and_scanned_pdf_warning(tmp_path: Path) -> None:
    png_file = tmp_path / "shot.png"
    png_file.write_bytes(_make_minimal_png(640, 360))
    img_res = parse_file(file_path="shot.png", allowed_roots=[tmp_path], mode="outline")
    assert img_res["ok"] is True
    assert img_res["format"] == "image"
    assert img_res["width"] == 640
    assert img_res["height"] == 360
    assert "parse_assignment_brief" in img_res["content"]

    import fitz

    blank_pdf = tmp_path / "scanned_brief.pdf"
    doc = fitz.open()
    doc.new_page(width=595, height=842)
    doc.save(str(blank_pdf))
    doc.close()

    pdf_res = parse_file(file_path="scanned_brief.pdf", allowed_roots=[tmp_path], mode="full")
    assert pdf_res["ok"] is True
    assert pdf_res["low_text_density"] is True
    assert "parse_assignment_brief" in pdf_res["warning"]


def test_legacy_sqlite_compat_rubric_sync_reminders_and_export_preflight(phase1_settings: Settings) -> None:
    store = SQLiteSessionStore(phase1_settings.db_path)

    # Simulate v0.4.9 legacy state_json without assignment_brief or new RubricItem fields
    legacy_json = json.dumps(
        {
            "session_id": "legacy_049",
            "scenario": "term_paper",
            "loaded_skills": ["term_paper"],
            "stage": "outline_review",
            "project_meta": {"course_name": "宏观经济学", "discipline": "econ_mgmt", "discipline_confirmed": True},
            "rubric_items": [
                {"criterion": "IS-LM 模型推导", "weight": "30%", "covered": True},
                {"criterion": "中国宏观数据实证", "weight": "70%", "covered": False},
            ],
            "outline_sections": [
                {"section_id": "sec1", "title": "1 理论模型", "status": "completed", "summary": ""}
            ],
        },
        ensure_ascii=False,
    )
    with store._connect() as conn:
        conn.execute(
            "INSERT INTO sessions (session_id, user_id, state_json, updated_at) VALUES (?, 'local', ?, '2026-01-01T00:00:00Z')",
            ("legacy_049", legacy_json),
        )

    loaded = store.load_state("legacy_049")
    assert loaded is not None
    assert loaded.assignment_brief is None
    assert loaded.rubric_items[0].rubric_id == "R1"
    assert loaded.rubric_items[0].coverage_status == "covered"
    assert loaded.rubric_items[1].rubric_id == "R2"
    assert loaded.rubric_items[1].coverage_status == "uncovered"

    # Link outline section to R2 -> automatically populates mapped_sections and upgrades status to 'planned'
    prompts = PromptManager(phase1_settings)
    registry = ToolRegistry(phase1_settings, prompts, store)

    # First check unmapped rubric reminder in outline_review
    upd1 = asyncio.run(
        registry.execute(
            "update_session_state",
            {"stage": "outline_review"},
            loaded,
        )
    )
    assert upd1["ok"] is True
    assert "R2" in upd1.get("reminder", "")

    # Map sec2 -> R2, verify bidirectional link & status='planned'
    upd2 = asyncio.run(
        registry.execute(
            "update_session_state",
            {
                "outline_sections": [
                    {"section_id": "sec2", "title": "2 实证检验", "status": "in_progress", "rubric_ids": ["R2"]}
                ]
            },
            loaded,
        )
    )
    assert upd2["ok"] is True
    assert "sec2" in loaded.rubric_items[1].mapped_sections
    assert loaded.rubric_items[1].coverage_status == "planned"

    # Mark R2 covered WITHOUT evidence_pointer -> triggers evidence_pointer reminder
    upd3 = asyncio.run(
        registry.execute(
            "update_session_state",
            {"rubric_items": [{"rubric_id": "R2", "coverage_status": "covered"}]},
            loaded,
        )
    )
    assert upd3["ok"] is True
    assert loaded.rubric_items[1].covered is True
    assert "evidence_pointer" in upd3.get("reminder", "")

    # Parse brief via tool and verify prompt injection + export preflight hard checks
    parse_res = asyncio.run(
        registry.execute(
            "parse_assignment_brief",
            {
                "raw_text": (
                    "《宏观经济学》结课论文要求：不少于 3500 字，参考文献不少于 8 篇，"
                    "必须包含文献综述与稳健性检验，同时提交原始数据 Excel。"
                    "\n评分标准：1. 理论模型（30%）；2. 实证回归与稳健性（70%）。"
                ),
                "apply_to_state": True,
            },
            loaded,
        )
    )
    assert parse_res["ok"] is True
    assert loaded.assignment_brief is not None
    sys_prompt = prompts.build_system_prompt(loaded)
    assert "Assignment Brief & Rubric Contract" in sys_prompt
    assert "Rubric Alignment Matrix" in sys_prompt
    assert "不少于 3500 字" in sys_prompt

    short_draft = "# 1 引言\n\n简短草稿只有几十个字。\n\n# 参考文献\n[1] 张三. 宏观研究[J]. 2024.\n"
    warnings = run_export_preflight(short_draft, "docx", state=loaded)
    joined = "\n".join(warnings)
    assert "字数未达标预警" in joined
    assert "参考文献篇数不足预警" in joined
    assert "采分点覆盖未闭环预警" in joined
    assert "配套交付物提醒" in joined

    exp_res = export_document(
        source_markdown=short_draft,
        target_format="docx",
        output_path="macro_draft.docx",
        exports_dir=phase1_settings.exports_dir / "legacy_049",
        allowed_roots=[phase1_settings.exports_dir / "legacy_049"],
        state=loaded,
    )
    assert exp_res["ok"] is True
    assert any("字数未达标预警" in w for w in exp_res["preflight_warnings"])


def test_server_brief_endpoints_tenant_isolation_and_mcp_exposure(phase1_settings: Settings) -> None:
    app = create_app(phase1_settings)

    async def _run_api() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            ra = await client.post(
                "/api/auth/register",
                json={"username": "stu_brief_a", "password": "password123"},
            )
            rb = await client.post(
                "/api/auth/register",
                json={"username": "stu_brief_b", "password": "password456"},
            )
            hdr_a = {"Authorization": f"Bearer {ra.json()['token']}"}
            hdr_b = {"Authorization": f"Bearer {rb.json()['token']}"}

            cs = await client.post("/api/sessions", json={}, headers=hdr_a)
            sid = cs.json()["session_id"]

            # Parse pasted brief via HTTP API
            pr = await client.post(
                f"/api/sessions/{sid}/brief/parse",
                headers=hdr_a,
                json={
                    "raw_text": "《数据结构》课程设计任务书：字数 3000-5000 字，参考文献不少于 6 篇。1. 红黑树实现（50分）；2. 基准对比（50分）。",
                    "apply_to_state": True,
                    "overwrite_meta": True,
                },
            )
            assert pr.status_code == 200
            pdata = pr.json()
            assert pdata["ok"] is True
            assert pdata["state"]["project_meta"]["course_name"] == "数据结构"
            assert pdata["state"]["project_meta"]["discipline"] == "engineering"
            assert pdata["state"]["scenario"] == "course_design"
            assert len(pdata["state"]["rubric_items"]) == 2

            # Cross-tenant access by Student B MUST be 404
            forbidden_parse = await client.post(
                f"/api/sessions/{sid}/brief/parse",
                headers=hdr_b,
                json={"raw_text": "恶意覆盖"},
            )
            assert forbidden_parse.status_code == 404

            forbidden_put = await client.put(
                f"/api/sessions/{sid}/brief",
                headers=hdr_b,
                json={"confirmed_by_user": True},
            )
            assert forbidden_put.status_code == 404

            # Student A edits brief & deletes one rubric item via PUT /brief
            ur = await client.put(
                f"/api/sessions/{sid}/brief",
                headers=hdr_a,
                json={
                    "assignment_brief": {
                        "deadline": "6月30日",
                        "format_constraints": {"min_words": 3200, "max_words": 5000, "min_references": 8},
                    },
                    "rubric_items": [
                        {"rubric_id": "R1", "criterion": "红黑树插入删除与旋转正确性", "weight": "100%", "covered": False}
                    ],
                    "confirmed_by_user": True,
                },
            )
            assert ur.status_code == 200
            udata = ur.json()["state"]
            assert udata["assignment_brief"]["confirmed_by_user"] is True
            assert udata["assignment_brief"]["deadline"] == "6月30日"
            assert udata["assignment_brief"]["format_constraints"]["min_words"] == 3200
            assert len(udata["rubric_items"]) == 1
            assert udata["rubric_items"][0]["criterion"] == "红黑树插入删除与旋转正确性"

    asyncio.run(_run_api())

    # Verify MCP server exposes parse_assignment_brief with sanitized schema and executes cleanly
    mcp = CourseworkMCPServer(settings=phase1_settings, session_id="mcp_brief_sess")
    assert "parse_assignment_brief" in mcp.tool_names
    res_mcp = asyncio.run(
        mcp.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {
                    "name": "parse_assignment_brief",
                    "arguments": {
                        "raw_text": "《民法总论》课程论文：不少于 4000 字，1. 判例要件分析（60%）；2. 学说评析（40%）。",
                        "apply_to_state": True,
                    },
                },
            }
        )
    )
    assert res_mcp is not None
    assert res_mcp["result"]["isError"] is False
    mcp_out = json.loads(res_mcp["result"]["content"][0]["text"])
    assert mcp_out["ok"] is True
    assert mcp_out["inferred_discipline"] == "humanities"
