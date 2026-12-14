"""Automated tests for v0.2.0 two-layer academic workflow, data profiler, citation verifier, and plot QA."""

from __future__ import annotations

from pathlib import Path

import pytest

from course_paper_writer.approval import ApprovalPolicy
from course_paper_writer.config import Settings
from course_paper_writer.prompts import VALID_SKILLS, PromptManager
from course_paper_writer.server.api import create_app
from course_paper_writer.state import SessionState, SQLiteSessionStore
from course_paper_writer.tools.data_profiler import profile_dataset
from course_paper_writer.tools.exporter import export_document
from course_paper_writer.tools.pptx_exporter import audit_pptx_deck, export_defense_pptx
from course_paper_writer.tools.python_sandbox import run_python_sandbox
from course_paper_writer.tools.ref_verifier import compare_reference_fields, parse_raw_citation


@pytest.fixture()
def v2_settings(tmp_path: Path) -> Settings:
    project_root = Path(__file__).resolve().parents[1]
    settings = Settings(
        project_root=project_root,
        llm_api_key="test-key",
        data_dir=tmp_path / "data",
    )
    settings.ensure_dirs()
    return settings


def test_two_layer_eleven_skills_load_without_overwriting_scenario(v2_settings: Settings) -> None:
    pm = PromptManager(v2_settings)
    assert len(VALID_SKILLS) == 11

    state = SessionState(session_id="s-v2-skills")
    state.mark_skill_loaded("term_paper")
    assert state.scenario == "term_paper"

    for specialist in (
        "data_viz_advisor",
        "citation_verifier",
        "anti_defensive_polish",
        "rubric_peer_review",
        "literature_card",
        "diagram_architect",
        "math_modeling",
    ):
        content = pm.load_skill_prompt(specialist)  # type: ignore[arg-type]
        assert len(content) > 200
        state.mark_skill_loaded(specialist)  # type: ignore[arg-type]

    # Specialist skills stack on loaded_skills without overwriting the primary scenario
    assert state.scenario == "term_paper"
    assert len(state.loaded_skills) == 8

    # Before discipline is confirmed, system prompt injects Pre-Creation Discipline Gate
    prompt_before = pm.build_system_prompt(state)
    assert "Pre-Creation Discipline Gate" in prompt_before
    assert "Active Skill: literature_card" in prompt_before
    assert "Active Skill: diagram_architect" in prompt_before
    assert "Active Skill: math_modeling" in prompt_before

    # Once discipline is confirmed, Active Discipline Profile replaces the gate
    state.apply_patch(
        {
            "project_meta": {"course_name": "中国近代史纲要", "discipline": "humanities", "discipline_confirmed": True},
            "terminology_ledger": [
                {"canonical": "洋务运动", "first_use_definition": "19世纪60-90年代清政府自强求富运动", "variants_avoided": "自强运动"}
            ],
        }
    )
    prompt_after = pm.build_system_prompt(state)
    assert "Active Discipline Profile（当前学科大类：文史哲法" in prompt_after
    assert "Pre-Creation Discipline Gate" not in prompt_after
    assert "洋务运动" in prompt_after
    # During intake with no uploaded files, post-selection materials prompt is injected
    assert "Pre-Creation Materials Prompt" in prompt_after
    assert "课程课件" in prompt_after
    assert "书名 + 出版社" in prompt_after
    assert "结课论文要求与格式模板" in prompt_after

    # When files are already uploaded during intake, prompt switches to gentle completeness check
    prompt_with_files = pm.build_system_prompt(state, uploaded_files=["第1章课件.pdf"])
    assert "Pre-Creation Materials Prompt" not in prompt_with_files
    assert "Pre-Creation Materials Check" in prompt_with_files

    # Once moved past intake (e.g. drafting), materials prompt is no longer injected
    state.stage = "drafting"
    prompt_drafting = pm.build_system_prompt(state)
    assert "Pre-Creation Materials Prompt" not in prompt_drafting
    assert "Pre-Creation Materials Check" not in prompt_drafting


def test_profile_dataset_small_n_guard_outliers_and_path_isolation(v2_settings: Settings, tmp_path: Path) -> None:
    upload_dir = v2_settings.uploads_dir / "sess_prof"
    upload_dir.mkdir(parents=True, exist_ok=True)

    # Small grouped experiment (n=4 per group) should trigger P1 bar-chart block
    csv_small = upload_dir / "lab_groups.csv"
    csv_small.write_text(
        "group,value\nA,1.79\nA,1.80\nA,1.78\nA,1.81\nB,1.92\nB,1.95\nB,1.91\nB,2.80\n",
        encoding="utf-8",
    )
    res = profile_dataset(file_path="lab_groups.csv", allowed_roots=[upload_dir], group_by="group")
    assert res["ok"] is True
    assert res["row_count"] == 8
    assert res["group_sample_sizes"] == {"A": 4, "B": 4}
    assert any("n<10" in w for w in res["warnings"])
    assert any("Stripplot" in r["recommended"] for r in res["chart_recommendations"])

    # Read-only approval check in balanced confirm mode
    assert ApprovalPolicy(mode="confirm").needs_approval("profile_dataset", {"file_path": "lab_groups.csv"}) is False

    # Path traversal outside allowed_roots must be rejected
    outside = tmp_path / "secret.csv"
    outside.write_text("a,b\n1,2\n", encoding="utf-8")
    blocked = profile_dataset(file_path=str(outside), allowed_roots=[upload_dir])
    assert blocked["ok"] is False


def test_reference_verifier_field_comparison_levels() -> None:
    auth = {
        "title": "Fair Scheduling in Modern Operating System Kernels",
        "authors": ["Alice Zhang", "Bob Li", "Carol Wang", "David Chen"],
        "year": 2024,
        "venue": "ACM SIGOPS",
        "volume": "58",
        "issue": "2",
        "pages": "12-25",
        "doi": "10.1145/123456",
    }

    # 1. Exact match -> verified
    ok = compare_reference_fields(
        {
            "title": "Fair Scheduling in Modern Operating System Kernels",
            "authors": ["Alice Zhang", "Bob Li", "Carol Wang"],
            "year": 2024,
            "volume": "58",
            "issue": "2",
            "pages": "12-25",
            "doi": "10.1145/123456",
        },
        auth,
        match_source="crossref_doi",
    )
    assert ok["status"] == "verified"

    # 2. DOI resolves to a completely different paper -> critical needs_fix
    wrong_doi = compare_reference_fields(
        {
            "title": "Quantum Error Correction with Surface Codes",
            "authors": ["Alice Zhang"],
            "year": 2024,
            "doi": "10.1145/123456",
        },
        auth,
        match_source="crossref_doi",
    )
    assert wrong_doi["status"] == "needs_fix"
    assert any("张冠李戴" in i["message"] for i in wrong_doi["critical_issues"])

    # 3. Author order reversed & large page error -> critical needs_fix
    bad_author_pages = compare_reference_fields(
        {
            "title": "Fair Scheduling in Modern Operating System Kernels",
            "authors": ["Bob Li", "Alice Zhang"],
            "year": 2024,
            "pages": "100-120",
        },
        auth,
        match_source="crossref_search",
    )
    assert bad_author_pages["status"] == "needs_fix"
    fields = {i["field"] for i in bad_author_pages["critical_issues"]}
    assert "authors" in fields and "pages" in fields

    # 4. Volume-year 1-year drift + missing issue -> warning check_suggested
    drift = compare_reference_fields(
        {
            "title": "Fair Scheduling in Modern Operating System Kernels",
            "authors": ["Alice Zhang", "Bob Li", "Carol Wang"],
            "year": 2023,
            "volume": "58",
            "pages": "12-25",
            "doi": "10.1145/123456",
        },
        auth,
        match_source="crossref_doi",
    )
    assert drift["status"] == "check_suggested"
    assert {i["field"] for i in drift["warning_issues"]} >= {"year", "issue"}

    # 5. DOI 404 with no title match -> needs_fix
    doi_404 = compare_reference_fields({"doi": "10.9999/nonexistent"}, None, doi_not_found=True)
    assert doi_404["status"] == "needs_fix"

    # 6. No DOI and no match -> unverifiable
    unv = compare_reference_fields({"title": "某高校内部实验讲义"}, None)
    assert unv["status"] == "unverifiable"

    # 7. Raw citation parser extracts DOI, year, volume/issue, pages
    parsed = parse_raw_citation(
        "[1] Zhang A, Li B. Fair Scheduling in Modern OS[J]. ACM SIGOPS, 2024, 58(2): 12-25. DOI: 10.1145/123456."
    )
    assert parsed["doi"] == "10.1145/123456"
    assert parsed["year"] == 2024
    assert parsed["volume"] == "58" and parsed["issue"] == "2"
    assert parsed["pages"] == "12-25"


def test_sandbox_builtin_plot_style_multipanel_and_layout_qa(v2_settings: Settings) -> None:
    code = """
import matplotlib.pyplot as plt
import cpw_plot_style as cps

info = cps.setup_academic_style(lang="zh", journal="course")
fig, axes = plt.subplots(1, 2, figsize=(6.8, 3.2))
axes[0].plot([1, 2, 3, 4], [1.7944, 1.7968, 1.7936, 1.7960], "o-", label="实测周期 T")
axes[0].set_xlabel("测量序号")
axes[0].set_ylabel("周期 T / s")
axes[0].legend()
axes[1].bar(["A组", "B组"], [9.80, 9.82], yerr=[0.02, 0.03], capsize=3)
axes[1].set_xlabel("实验分组")
axes[1].set_ylabel("重力加速度 g / (m·s⁻²)")
cps.add_panel_labels(fig, style="paren")
qa = cps.audit_figure(fig)
saved = cps.save_figure_bundle(fig, "qa_multipanel", formats=("png", "svg"), grayscale_preview=True)
print("FONT:", info["font"], "PANELS:", qa["panel_count"], "QA_OK:", qa["ok"], "SAVED:", len(saved))
"""
    res = run_python_sandbox(
        code=code,
        purpose="plotting",
        sandbox_root=v2_settings.sandbox_dir,
        session_id="sess_plot_qa",
        timeout_sec=25,
    )
    assert res["ok"] is True, res.get("stderr")
    assert "[FIGURE_QA]" in res["stdout"]
    assert "PANELS: 2" in res["stdout"]
    assert "QA_OK: True" in res["stdout"]
    assert any(p.endswith("qa_multipanel.png") for p in res["generated_files"])
    assert any(p.endswith("qa_multipanel.svg") for p in res["generated_files"])
    assert any(p.endswith("qa_multipanel_grayscale.png") for p in res["generated_files"])
    assert not any(p.endswith("cpw_plot_style.py") for p in res["generated_files"])


def test_defense_pptx_exporter_and_xml_qa(v2_settings: Settings) -> None:
    # First create a real PNG in sandbox to test aspect-ratio-preserving image embedding
    sb_dir = v2_settings.sandbox_dir / "sess_pptx"
    sb_dir.mkdir(parents=True, exist_ok=True)
    chart_res = run_python_sandbox(
        code="import matplotlib.pyplot as plt\nfig, ax = plt.subplots(figsize=(4,3))\nax.plot([1,2,3],[1,4,9])\nfig.savefig('demo_fig.png')\n",
        purpose="plotting",
        sandbox_root=v2_settings.sandbox_dir,
        session_id="sess_pptx",
    )
    assert chart_res["ok"] is True

    exports_dir = v2_settings.exports_dir / "sess_pptx"
    slides = [
        {
            "title": "并发预约超卖问题源于缺少版本校验",
            "layout": "claim_led",
            "kicker": "01 研究背景与问题",
            "lead_claim": "高并发预约下传统行锁易死锁，无锁写入导致重复分配。",
            "bullets": ["实验台高峰时段 50 并发请求", "原方案未加版本号出现超约"],
            "takeaway": "引入数据库联合唯一索引与乐观锁消除并发超约",
            "speaker_notes": "各位老师，先汇报我们解决的核心工程痛点，预计用时 45 秒。",
        },
        {
            "title": "三套并发控制方案对比验证乐观锁综合最优",
            "layout": "comparison",
            "kicker": "02 技术选型对比",
            "table_headers": ["方案", "冲突率", "P95 延迟", "实现复杂度"],
            "table_rows": [
                ["无锁写入", "14.2%", "18 ms", "低"],
                ["悲观行锁", "0%", "142 ms", "中"],
                ["乐观锁+唯一索引", "0%", "31 ms", "中"],
            ],
            "takeaway": "在 0% 冲突前提下将 P95 延迟降低 78%",
            "speaker_notes": "表内数据均来自压测脚本实测。",
        },
        {
            "title": "核心预约状态机分为四步执行闭环",
            "layout": "process",
            "kicker": "03 系统流程",
            "steps": [
                {"step": "鉴权校验", "detail": "校验学号与预约配额"},
                {"step": "读取版本", "detail": "查询当前设备 version"},
                {"step": "CAS 更新", "detail": "带版本号原子写库"},
                {"step": "审计落盘", "detail": "记录可追溯操作日志"},
            ],
            "speaker_notes": "流程四步对应后端四个服务方法。",
        },
        {
            "title": "压测曲线证实吞吐量随并发平稳收敛",
            "layout": "figure_dominant",
            "kicker": "04 实测结果",
            "lead_claim": "50 并发下零错误返回且内存占用稳定。",
            "bullets": ["测试样本 n = 5 次独立压测", "图表来源于沙箱实算"],
            "figure_path": "demo_fig.png",
            "figure_caption": "图 1 并发吞吐趋势（独立测试 n=5）",
            "speaker_notes": "左侧是实际跑出来的趋势图。",
        },
        {
            "title": "结论与单机部署边界展望",
            "layout": "summary",
            "kicker": "05 总结",
            "lead_claim": "系统已完成全部 6 项验收指标闭环。",
            "bullets": ["适用场景：校内单机 MySQL 教务规模", "后续演进：跨校区可引入 Redis 分布式锁"],
            "speaker_notes": "谢谢各位老师，请批评指正。",
        },
    ]

    res = export_defense_pptx(
        deck_title="高校实验室设备预约管理系统课程设计",
        subtitle="《数据库系统原理》 · 工科课程设计答辩",
        slides=slides,
        output_path="defense_deck.pptx",
        exports_dir=exports_dir,
        allowed_roots=[sb_dir, exports_dir],
    )
    assert res["ok"] is True
    assert res["slide_count"] == 6
    assert "demo_fig.png" in res["embedded_figures"]
    assert res["qa"]["ok"] is True
    assert res["qa"]["notes_count"] == 6
    assert res["qa"]["media_count"] == 1

    # Overwrite guard must block second export unless overwrite_confirmed=True
    blocked = export_defense_pptx(
        deck_title="覆盖测试",
        slides=slides[:2],
        output_path="defense_deck.pptx",
        exports_dir=exports_dir,
        allowed_roots=[sb_dir],
        overwrite_confirmed=False,
    )
    assert blocked["ok"] is False and blocked["needs_confirmation"] is True

    # QA auditor detects AI cliché phrases on slides
    cliche_res = export_defense_pptx(
        deck_title="套话检测测试",
        slides=[
            {
                "title": "一句话总结：本研究具有重要意义",
                "layout": "claim_led",
                "bullets": ["值得注意的是，未来可以进一步探索"],
            },
            {"title": "第二页", "layout": "summary", "bullets": ["正常要点"]},
        ],
        output_path="cliche_deck.pptx",
        exports_dir=exports_dir,
        allowed_roots=[sb_dir],
    )
    qa_codes = {f["code"] for f in cliche_res["qa"]["findings"]}
    assert "ai_cliche_phrase" in qa_codes
    assert audit_pptx_deck(Path(cliche_res["output_path"]))["slide_count"] == 3


def test_export_preflight_warnings_and_discipline_api(v2_settings: Settings) -> None:
    md = (
        "# 实验报告\n\n"
        "随着科技的飞速发展，本实验具有重要意义。\n\n"
        "图 1: 单摆周期曲线，见 \\ref{fig:missing}。\n\n"
        "第 5 组数据：[待补充：实测值]。\n"
    )
    res = export_document(
        source_markdown=md,
        target_format="tex",
        output_path="preflight_test.tex",
        exports_dir=v2_settings.exports_dir / "sess_pre",
        allowed_roots=[v2_settings.project_root],
    )
    assert res["ok"] is True
    joined = "\n".join(res["preflight_warnings"])
    assert "未关闭占位符" in joined
    assert "冒号" in joined
    assert "高频 AI 套话" in joined
    assert "fig:missing" in joined

    # Test PATCH /api/sessions/{id}/discipline endpoint
    from fastapi.testclient import TestClient

    app = create_app(v2_settings)
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={"username": "econ_student", "password": "password123"},
        ).json()
        headers = {"Authorization": f"Bearer {reg['token']}"}
        created = client.post("/api/sessions", json={"course_name": "微观经济学"}, headers=headers).json()
        sid = created["session_id"]
        assert created["state"]["project_meta"]["discipline"] == ""

        patched = client.patch(
            f"/api/sessions/{sid}/discipline",
            json={"discipline": "econ_mgmt", "confirmed": True},
            headers=headers,
        )
        assert patched.status_code == 200
        body = patched.json()
        assert body["state"]["project_meta"]["discipline"] == "econ_mgmt"
        assert body["state"]["project_meta"]["discipline_confirmed"] is True


def test_session_state_audit_gates_and_ref_verification_persistence(v2_settings: Settings) -> None:
    store = SQLiteSessionStore(v2_settings.db_path)
    state = store.get_or_create_state("sess_v2_audit")
    state.apply_patch(
        {
            "stage": "auditing",
            "rubric_items": [
                {"criterion": "A/B类合成不确定度计算", "weight": "30%", "covered": True},
                {"criterion": "系统误差方向性机理分析", "weight": "25%", "covered": False},
            ],
            "audit_gates": [
                {"gate_id": "format_consistency", "status": "passed", "notes": "图表公式编号连续"},
                {"gate_id": "logic", "status": "passed", "notes": "采分点已闭环"},
                {"gate_id": "evidence_refs", "status": "warning", "notes": "1 条中文文献待人工复核"},
            ],
        }
    )
    state.add_reference(
        formatted_citation="张三. 示例[J]. 2024.",
        title="示例",
        doi="10.1000/test",
        verification_status="check_suggested",
        verification_note="卷年与 DOI 年相差 1 年",
    )
    store.save_state(state)

    reloaded = store.load_state("sess_v2_audit")
    assert reloaded is not None
    assert reloaded.stage == "auditing"
    assert [g.gate_id for g in reloaded.audit_gates] == ["logic", "evidence_refs", "format_consistency"]
    assert reloaded.audit_gates[0].label == "论证逻辑与采分闭环"
    assert reloaded.verified_references[0].verification_status == "check_suggested"
    assert len(reloaded.rubric_items) == 2


def test_plot_type_and_color_palette_selection_workflow(v2_settings: Settings) -> None:
    import asyncio
    import json
    from types import SimpleNamespace

    from course_paper_writer.agent import CourseworkAgent
    from course_paper_writer.approval import ApprovalPolicy

    # 1. System prompt with data_viz_advisor + diagram_architect explicitly mandates pre-plot chart & palette confirm_step
    pm = PromptManager(v2_settings)
    st = SessionState(session_id="sess_plot_choice")
    st.apply_patch(
        {
            "project_meta": {"course_name": "大学物理实验", "discipline": "science", "discipline_confirmed": True},
            "stage": "drafting",
        }
    )
    st.mark_skill_loaded("lab_report")
    st.mark_skill_loaded("data_viz_advisor")
    st.mark_skill_loaded("diagram_architect")
    sys_prompt = pm.build_system_prompt(st)
    assert "绘前「图型 + 视觉风格 + 颜色搭配」交互选项卡门禁" in sys_prompt
    assert "visual-picker" in sys_prompt
    assert "ai_recommendation" in sys_prompt
    assert "academic_blue_violet" in sys_prompt
    assert "nature_npg" in sys_prompt
    assert "confirm_step" in sys_prompt

    # 2. profile_dataset exposes both chart_recommendations and palette_recommendations + confirm_step reminder
    upload_dir = v2_settings.uploads_dir / "sess_plot_choice"
    upload_dir.mkdir(parents=True, exist_ok=True)
    (upload_dir / "exp_data.csv").write_text(
        "group,value\n对照组,1.79\n对照组,1.81\n对照组,1.78\n对照组,1.80\n实验组,1.92\n实验组,1.95\n实验组,1.91\n实验组,1.94\n",
        encoding="utf-8",
    )
    prof = profile_dataset(file_path="exp_data.csv", allowed_roots=[upload_dir], group_by="group")
    assert prof["ok"] is True
    assert len(prof["chart_recommendations"]) >= 1
    palette_keys = {p["key"] for p in prof["palette_recommendations"]}
    assert {"okabe_ito", "nature_npg", "academic_blue_violet", "muted_morandi", "grayscale_print"} <= palette_keys
    assert "visual-picker" in prof["plotting_reminder"]
    assert "confirm_step" in prof["plotting_reminder"]

    # 3. End-to-end CourseworkAgent flow: profile -> confirm_step (user picks chart type + palette) -> python_sandbox
    captured_confirm: dict[str, object] = {}

    class _FakeCompletions:
        def __init__(self) -> None:
            self.step = 0

        async def create(self, **kwargs):
            self.step += 1
            if self.step == 1:
                tc = SimpleNamespace(
                    id="call_prof",
                    function=SimpleNamespace(
                        name="profile_dataset",
                        arguments=json.dumps({"file_path": "exp_data.csv", "group_by": "group"}),
                    ),
                )
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc]))])
            if self.step == 2:
                tc = SimpleNamespace(
                    id="call_confirm_plot",
                    function=SimpleNamespace(
                        name="confirm_step",
                        arguments=json.dumps(
                            {
                                "step_title": "选择绘图类型与配色方案",
                                "summary": "每组样本量 n=4（已拦截裸均值柱），请确认绘图类型与配色方案：",
                                "options": [
                                    "Stripplot 原始点图+均值线 · Okabe-Ito 经典色盲友好配色（推荐）",
                                    "Stripplot 原始点图+均值线 · Nature NPG 冷暖对比配色",
                                    "配对连线点图 · 冰川蓝紫清雅配色（academic_blue_violet）",
                                    "Stripplot 原始点图+均值线 · 黑白打印高对比配色（grayscale_print）",
                                ],
                                "allow_custom_input": True,
                            },
                            ensure_ascii=False,
                        ),
                    ),
                )
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc]))])
            if self.step == 3:
                # Inspect the tool result from confirm_step and honor the chosen palette
                tool_msgs = [m for m in kwargs["messages"] if m.get("role") == "tool"]
                last_confirm = json.loads(tool_msgs[-1]["content"])
                chosen_palette = "academic_blue_violet" if "academic_blue_violet" in last_confirm["selected_option"] else "okabe_ito"
                plot_code = (
                    "import matplotlib.pyplot as plt\n"
                    "import cpw_plot_style as cps\n"
                    f"info = cps.setup_academic_style(lang='zh', journal='course', palette='{chosen_palette}')\n"
                    "fig, ax = plt.subplots(figsize=(4.5, 3.2))\n"
                    "ax.plot([1, 2, 3, 4], [1.79, 1.81, 1.78, 1.80], 'o-', label='对照组')\n"
                    "ax.plot([1, 2, 3, 4], [1.92, 1.95, 1.91, 1.94], 's--', label='实验组')\n"
                    "ax.set_xlabel('样本编号')\n"
                    "ax.set_ylabel('实测周期 T / s')\n"
                    "ax.legend()\n"
                    "qa = cps.audit_figure(fig)\n"
                    "cps.save_figure_bundle(fig, 'chosen_palette_fig', formats=('png', 'svg'), grayscale_preview=True)\n"
                    "print('PALETTE:', info['palette'], 'FIRST_HEX:', info['palette_colors'][0], 'QA_OK:', qa['ok'])\n"
                )
                tc = SimpleNamespace(
                    id="call_plot",
                    function=SimpleNamespace(
                        name="python_sandbox",
                        arguments=json.dumps({"code": plot_code, "purpose": "plotting"}, ensure_ascii=False),
                    ),
                )
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc]))])
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content="已按你选择的「配对连线点图 + 冰川蓝紫清雅配色（academic_blue_violet）」完成出图与自检。",
                            tool_calls=[],
                        )
                    )
                ]
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
    agent = CourseworkAgent(
        settings=v2_settings,
        client=fake_client,
        approval_policy=ApprovalPolicy(mode="auto"),
    )
    agent.store.save_state(st)

    async def on_confirm(title: str, summary: str, options: list[str], allow_custom: bool) -> dict[str, object]:
        captured_confirm["title"] = title
        captured_confirm["summary"] = summary
        captured_confirm["options"] = options
        captured_confirm["allow_custom"] = allow_custom
        # Simulate user choosing Option 3 (paired line plot + academic_blue_violet)
        return {"ok": True, "confirmed": True, "selected_option": options[2], "user_comment": ""}

    res = asyncio.run(
        agent.chat(
            "请根据 exp_data.csv 帮我画一张实验对比图",
            session_id="sess_plot_choice",
            stream=False,
            on_confirm_step=on_confirm,
        )
    )

    assert captured_confirm["title"] == "选择绘图类型与配色方案"
    assert len(captured_confirm["options"]) == 4  # type: ignore[arg-type]
    assert captured_confirm["allow_custom"] is True
    tool_order = [ev["tool"] for ev in res.tool_events]
    assert tool_order == ["profile_dataset", "confirm_step", "python_sandbox"]
    sandbox_ev = res.tool_events[-1]["result"]
    assert sandbox_ev["ok"] is True
    assert "PALETTE: academic_blue_violet FIRST_HEX: #3B82F6 QA_OK: True" in sandbox_ev["stdout"]
    assert any(p.endswith("chosen_palette_fig.png") for p in res.generated_files)

    # 4. Also verify palette switching & unknown-palette fallback directly in cpw_plot_style
    fallback_res = run_python_sandbox(
        code=(
            "import cpw_plot_style as cps\n"
            "a = cps.setup_academic_style(palette='nature_npg')\n"
            "b = cps.setup_academic_style(palette='nonexistent_theme')\n"
            "print(a['palette'], a['palette_colors'][0], b['palette'], len(cps.get_palette('grayscale_print')))\n"
        ),
        purpose="plotting",
        sandbox_root=v2_settings.sandbox_dir,
        session_id="sess_palette_unit",
    )
    assert fallback_res["ok"] is True
    assert "nature_npg #E64B35 okabe_ito 6" in fallback_res["stdout"]


def test_v046_state_coercion_audit_reminder_and_docx_math_image_export(v2_settings: Settings) -> None:
    """Verify v0.4.6 fixes: state field coercion, rubric_peer_review reminder, and native docx math+image export."""
    import asyncio
    from docx import Document
    from course_paper_writer.prompts import PromptManager
    from course_paper_writer.tools import ToolRegistry

    store = SQLiteSessionStore(v2_settings.db_path)
    prompts = PromptManager(v2_settings)
    tools = ToolRegistry(v2_settings, prompts, store)
    st = store.get_or_create_state("sess_v046")

    # 1. Coerce string rubric_items + alias definition fields without validation failure
    r1 = asyncio.run(
        tools.execute(
            "update_session_state",
            {
                "stage": "auditing",
                "rubric_items": ["约3000字中文论文", {"name": "GB/T 7714顺序编码", "weight": "20%"}],
                "terminology_ledger": [{"canonical": "完全公平调度器（CFS）", "definition": "Linux 内核加权公平调度器"}],
                "symbol_table": [{"symbol": "v_i", "description": "任务虚拟运行时间", "unit": "ns"}],
                "audit_gates": [{"gate_id": "logic", "status": "passed", "notes": "主线闭合"}],
            },
            st,
        )
    )
    assert r1["ok"] is True
    assert "rubric_peer_review" in (r1.get("reminder") or "")
    assert len(st.rubric_items) == 2
    assert st.rubric_items[0].criterion == "约3000字中文论文"
    assert st.terminology_ledger[0].first_use_definition == "Linux 内核加权公平调度器"
    assert st.symbol_table[0].meaning == "任务虚拟运行时间"

    # Once rubric_peer_review is loaded, reminder disappears
    asyncio.run(tools.execute("load_skill", {"skill_name": "rubric_peer_review"}, st))
    r2 = asyncio.run(tools.execute("update_session_state", {"stage": "auditing"}, st))
    assert r2["ok"] is True
    assert "reminder" not in r2

    # 2. Native python-docx exporter renders block LaTeX equations, inline math, three-line table & local images
    sb_dir = v2_settings.sandbox_dir / "sess_v046"
    sb_dir.mkdir(parents=True, exist_ok=True)
    # Create a real 20x20 PNG via matplotlib
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(2, 1), dpi=100)
    ax.plot([0, 1], [0, 1])
    img_path = sb_dir / "fig1_demo.png"
    fig.savefig(img_path)
    plt.close(fig)

    md = (
        "# 调度算法测试论文\n\n"
        "设任务 \\(i\\) 的权重为 \\(w_i\\)，虚拟运行时间增量为 \\(\\Delta v_i\\)：\n\n"
        "\\[\n"
        "s_i = \\frac{w_i}{\\sum_{j=1}^{n} w_j}\n"
        "\\]\n\n"
        "![图 1 示例演进图](fig1_demo.png)\n\n"
        "**图 1　示例演进图**\n\n"
        "| 算法 | 依据 | 特性 |\n"
        "|---|---|---|\n"
        "| CFS | \\(v_i\\) | 加权公平 |\n"
    )
    out_docx = v2_settings.exports_dir / "sess_v046" / "v046_math_export.docx"
    # Call native exporter directly so test is deterministic regardless of whether pandoc is installed
    from course_paper_writer.tools.exporter import _export_docx_native

    out_docx.parent.mkdir(parents=True, exist_ok=True)
    _export_docx_native(md, out_docx, None, search_roots=[sb_dir])
    assert out_docx.is_file()

    doc = Document(str(out_docx))
    # 1 figure PNG + 1 block LaTeX equation PNG = 2 inline shapes
    assert len(doc.inline_shapes) >= 2
    assert len(doc.tables) == 1
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "Δ" in full_text
    assert r"\frac" not in full_text
    assert "[图片未找到" not in full_text


def test_full_upstream_antigravity_skills_bundled_and_loadable(v2_settings: Settings) -> None:
    """Verify all 24 upstream Antigravity skills are bundled verbatim and on-demand loadable via load_skill."""
    import asyncio
    import re

    from course_paper_writer.prompts import SKILL_SOURCE_MAP
    from course_paper_writer.tools import ToolRegistry

    pm = PromptManager(v2_settings)
    store = SQLiteSessionStore(v2_settings.db_path)
    tools = ToolRegistry(v2_settings, pm, store)
    st = store.get_or_create_state("sess_skill_refs")

    # 1. All 24 upstream skill directories exist under prompts/skill_refs/
    all_sources = sorted({src for srcs in SKILL_SOURCE_MAP.values() for src in srcs})
    assert len(all_sources) == 24
    for src in all_sources:
        assert (v2_settings.skill_refs_dir / src).is_dir(), f"Missing bundled upstream skill: {src}"

    # 2. Every explicit reference path cited in prompts/skills/*.md resolves cleanly without ambiguity
    backtick_ref = re.compile(r"`([^`\s<>]+\.(?:md|json|tex|py|m))`")
    ignore_names = {"main.tex", "ref.bib", "layout.json", "source.png", "clean.png"}
    checked_count = 0
    for sk in VALID_SKILLS:
        prompt_text = pm.load_skill_prompt(sk)
        assert len(prompt_text) > 1500, f"Skill {sk} unexpectedly short ({len(prompt_text)} chars)"
        for match in backtick_ref.finditer(prompt_text):
            ref = match.group(1)
            if "..." in ref or ref in ignore_names:
                continue
            canonical, content = pm.load_skill_reference(sk, ref)
            assert canonical
            assert len(content) > 20
            checked_count += 1
    assert checked_count >= 150

    # 3. ToolRegistry load_skill supports default load, reference="list", direct reference read, and traversal block
    res_main = asyncio.run(tools.execute("load_skill", {"skill_name": "diagram_architect"}, st))
    assert res_main["ok"] is True
    assert "fig-draw" in res_main["source_skills"]
    assert "fig-draw/references/styles/现代柔彩空气风.md" in res_main["available_references"]
    assert "RenderAudit@2" in res_main["instructions"]

    res_list = asyncio.run(tools.execute("load_skill", {"skill_name": "math_modeling", "reference": "list"}, st))
    assert res_list["ok"] is True
    assert res_list["reference_count"] >= 50
    assert "math-modeling-solver/references/model-selection-matrix.md" in res_list["available_references"]

    res_ref = asyncio.run(
        tools.execute(
            "load_skill",
            {"skill_name": "math_modeling", "reference": "math-modeling-solver/references/model-selection-matrix.md"},
            st,
        )
    )
    assert res_ref["ok"] is True
    assert res_ref["reference"] == "math-modeling-solver/references/model-selection-matrix.md"
    assert len(res_ref["instructions"]) > 2000

    # Path traversal must be rejected
    res_bad = asyncio.run(
        tools.execute("load_skill", {"skill_name": "math_modeling", "reference": "../../router_system.md"}, st)
    )
    assert res_bad["ok"] is False

