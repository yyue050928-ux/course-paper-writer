"""Prompt loading and dynamic system context assembly."""

from __future__ import annotations

from pathlib import Path

from course_paper_writer.config import Settings
from course_paper_writer.state import (
    DISCIPLINE_BRIEFS,
    DISCIPLINE_LABELS,
    PRIMARY_SCENARIOS,
    SessionState,
    SkillName,
    StageType,
)

VALID_SKILLS: tuple[SkillName, ...] = (
    "term_paper",
    "lab_report",
    "course_design",
    "polish_and_defense",
    "data_viz_advisor",
    "citation_verifier",
    "anti_defensive_polish",
    "rubric_peer_review",
    "literature_card",
    "diagram_architect",
    "math_modeling",
)

# Full mapping from each assembled agent skill to its upstream Antigravity source skills
# stored verbatim under prompts/skill_refs/ (zero truncation / zero simplification).
SKILL_SOURCE_MAP: dict[SkillName, tuple[str, ...]] = {
    "term_paper": (
        "nature-writing",
        "nature-shared",
        "anti-defensive-writing",
        "anti-defensive-writing-en",
        "nature-academic-search",
    ),
    "lab_report": (
        "nature-experiment-log",
        "nature-statistics",
        "scipilot-figure-skill",
        "nature-shared",
    ),
    "course_design": (
        "fig-analyze",
        "fig-draw",
        "nature-writing",
        "nature-shared",
    ),
    "polish_and_defense": (
        "nature-paper2ppt",
        "nature-polishing",
        "nature-response",
        "anti-defensive-writing",
        "anti-defensive-writing-en",
        "nature-shared",
    ),
    "data_viz_advisor": (
        "scipilot-figure-skill",
        "nature-figure",
        "nature-statistics",
        "nature-shared",
    ),
    "citation_verifier": (
        "nature-ref-verifier",
        "nature-academic-search",
        "nature-citation",
        "nature-data",
        "nature-shared",
    ),
    "anti_defensive_polish": (
        "anti-defensive-writing",
        "anti-defensive-writing-en",
        "nature-writing",
        "nature-polishing",
        "nature-shared",
    ),
    "rubric_peer_review": (
        "nature-reviewer",
        "nature-statistics",
        "nature-shared",
    ),
    "literature_card": (
        "nature-paper-card",
        "nature-reader",
        "nature-shared",
    ),
    "diagram_architect": (
        "fig-analyze",
        "fig-draw",
        "fig-pptx",
    ),
    "math_modeling": (
        "math-modeling-solver",
        "math-modeling-paper",
        "mathmodel-latex-skill",
    ),
}

_EXCLUDED_REF_NAMES = {"README_EN.md", "CHANGELOG.md"}
_EXCLUDED_REF_PARTS = {"tests", "__pycache__"}


_SCENARIO_TEMPLATE_LABELS: dict[str, str] = {
    "term_paper": "结课论文要求与格式模板（任务书 / 评分细则 / Word 或 LaTeX 模板）",
    "course_design": "课程设计要求与格式模板（课设任务书 / 评分标准 / 学院模板）",
    "lab_report": "实验报告要求与格式模板（实验指导书 / 报告模板 / 评分细则）",
    "polish_and_defense": "结课论文 / 课设 / 实验报告的要求模板与评分细则",
}

# Stage-aware active specialist skill matrix:
# Primary scenario skills (PRIMARY_SCENARIOS) always stay expanded as the structural backbone;
# specialist skills expand automatically only in stages where their detailed playbooks are needed
# (or when temporarily pinned in the current stage via an explicit `load_skill` call).
STAGE_ACTIVE_SPECIALIST_SKILLS: dict[StageType, frozenset[SkillName]] = {
    "intake": frozenset({"literature_card", "diagram_architect", "math_modeling"}),
    "grounding": frozenset({"literature_card", "data_viz_advisor", "math_modeling", "citation_verifier"}),
    "outline_review": frozenset({"literature_card", "diagram_architect", "math_modeling", "data_viz_advisor"}),
    "drafting": frozenset(
        {"data_viz_advisor", "diagram_architect", "math_modeling", "anti_defensive_polish", "citation_verifier"}
    ),
    "auditing": frozenset({"rubric_peer_review", "anti_defensive_polish", "citation_verifier"}),
    "delivered": frozenset({"rubric_peer_review", "anti_defensive_polish"}),
}

SKILL_FOLDED_DIGESTS: dict[SkillName, str] = {
    "literature_card": "文献精读卡：忠于原文提取方法、证据链与局限性，严禁脱离已上传全文或检索摘要编造实验细节。",
    "data_viz_advisor": "科研数据可视化顾问：绘前须先调 `profile_dataset` 剖析分布（禁 n<10 均值柱/双 Y 轴/饼图），出图前先给 `visual-picker`/`confirm_step` 选定图型与色盲安全配色。",
    "diagram_architect": "学术架构与机理示意图：先抽取模块拓扑与数据流再绘图，出图前须展示图型+风格+配色选项卡经学生确认。",
    "math_modeling": "数学建模拆题与论文规范：遵循问题重述→假设与符号表→模型建立求解→灵敏度检验闭环，新符号同步写入 `symbol_table`。",
    "citation_verifier": "多源引文字段核验：所有引用须经 `academic_search` 或 `verify_references` 交叉核对作者、年份、标题与 DOI，零幻觉引文。",
    "anti_defensive_polish": "反防御学术精炼与去 AI 味：聚焦核心贡献正面立论，剔除空洞套话、机械排比与主动示弱式免责声明。",
    "rubric_peer_review": "三视角盲审与 12 轴法医一致性终审：对照评分点证据定位、符号术语表、图表编号及四道 `audit_gates` 逐项复核。",
}


class PromptManager:
    """Loads router_system.md and on-demand scenario skills from prompts/."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._cache: dict[Path, str] = {}

    def _read_cached(self, path: Path) -> str:
        if path not in self._cache:
            if not path.is_file():
                raise FileNotFoundError(f"Prompt file not found: {path}")
            self._cache[path] = path.read_text(encoding="utf-8").strip()
        return self._cache[path]

    def load_router_prompt(self) -> str:
        return self._read_cached(self.settings.prompts_dir / "router_system.md")

    def load_skill_prompt(self, skill_name: SkillName) -> str:
        if skill_name not in VALID_SKILLS:
            raise ValueError(f"Unsupported skill: {skill_name}. Must be one of {VALID_SKILLS}")
        return self._read_cached(self.settings.skills_dir / f"{skill_name}.md")

    def get_source_skills(self, skill_name: SkillName) -> tuple[str, ...]:
        if skill_name not in VALID_SKILLS:
            raise ValueError(f"Unsupported skill: {skill_name}. Must be one of {VALID_SKILLS}")
        return SKILL_SOURCE_MAP.get(skill_name, ())

    def list_skill_references(self, skill_name: SkillName) -> list[str]:
        """List all verbatim upstream reference files available for a skill."""
        if skill_name not in VALID_SKILLS:
            raise ValueError(f"Unsupported skill: {skill_name}. Must be one of {VALID_SKILLS}")
        refs_root = self.settings.skill_refs_dir
        if not refs_root.is_dir():
            return []
        collected: list[str] = []
        for source in SKILL_SOURCE_MAP.get(skill_name, ()):
            source_dir = refs_root / source
            if not source_dir.is_dir():
                continue
            for path in sorted(source_dir.rglob("*")):
                if not path.is_file():
                    continue
                rel_parts = path.relative_to(source_dir).parts
                if path.name in _EXCLUDED_REF_NAMES:
                    continue
                if any(part in _EXCLUDED_REF_PARTS for part in rel_parts):
                    continue
                collected.append(path.relative_to(refs_root).as_posix())
        return collected

    def load_skill_reference(self, skill_name: SkillName, reference: str) -> tuple[str, str]:
        """Load a verbatim upstream reference document under prompts/skill_refs/."""
        if skill_name not in VALID_SKILLS:
            raise ValueError(f"Unsupported skill: {skill_name}. Must be one of {VALID_SKILLS}")
        cleaned = reference.strip().replace("\\", "/").lstrip("./")
        if not cleaned or cleaned.startswith("/") or ".." in Path(cleaned).parts:
            raise ValueError(f"Invalid skill reference path: {reference!r}")

        refs_root = self.settings.skill_refs_dir.resolve()
        if not refs_root.is_dir():
            raise FileNotFoundError(f"Skill reference directory not found: {refs_root}")

        candidates: list[Path] = []
        direct = (refs_root / cleaned).resolve()
        try:
            direct.relative_to(refs_root)
        except ValueError as exc:
            raise ValueError(f"Reference escapes skill_refs directory: {reference!r}") from exc
        if direct.is_file():
            candidates.append(direct)
        else:
            for source in SKILL_SOURCE_MAP.get(skill_name, ()):
                sub = (refs_root / source / cleaned).resolve()
                try:
                    sub.relative_to(refs_root)
                except ValueError:
                    continue
                if sub.is_file():
                    candidates.append(sub)

        if not candidates:
            # Fallback: allow unique suffix/basename match within this skill's mapped source dirs
            suffix_matches: list[Path] = []
            for source in SKILL_SOURCE_MAP.get(skill_name, ()):
                source_dir = refs_root / source
                if not source_dir.is_dir():
                    continue
                for candidate_path in sorted(source_dir.rglob("*")):
                    if not candidate_path.is_file():
                        continue
                    rel_posix = candidate_path.relative_to(source_dir).as_posix()
                    if rel_posix == cleaned or rel_posix.endswith(f"/{cleaned}") or candidate_path.name == cleaned:
                        suffix_matches.append(candidate_path)
            if len(suffix_matches) == 1:
                candidates.append(suffix_matches[0])
            elif len(suffix_matches) > 1:
                # Prefer the first source skill's match only if exact relative subpath matches;
                # otherwise return a helpful disambiguation error.
                exact_sub = [
                    p for p in suffix_matches if p.relative_to(refs_root).as_posix().endswith(f"/{cleaned}")
                ]
                if len(exact_sub) == 1:
                    candidates.append(exact_sub[0])
                else:
                    opts = ", ".join(p.relative_to(refs_root).as_posix() for p in suffix_matches[:6])
                    raise ValueError(
                        f"Ambiguous reference {reference!r} for skill '{skill_name}'. "
                        f"Specify one of: {opts}"
                    )

        if not candidates:
            raise FileNotFoundError(
                f"Reference not found for skill '{skill_name}': {reference!r}. "
                f"Call load_skill(skill_name='{skill_name}', reference='list') to inspect valid paths."
            )
        target = candidates[0]
        canonical = target.relative_to(refs_root).as_posix()
        return canonical, self._read_cached(target)

    @staticmethod
    def _render_brief_contract_block(state: SessionState) -> str:
        brief = state.assignment_brief
        rubrics = state.rubric_items
        if brief is None and not rubrics:
            return ""

        lines: list[str] = [
            "# Assignment Brief & Rubric Contract（课程作业要求与采分靶心契约）",
            "以下硬约束与采分点提取自任课教师任务书/评分标准，必须在规划大纲、分章撰写与终审导出全流程逐条闭环（**严禁在论文正文中掺杂内部 rubric JSON 标签，保持学术正文纯净**）：",
        ]
        if brief is not None:
            if brief.task_summary:
                lines.append(f"- **任务核心摘要**：{brief.task_summary}")
            if brief.deadline:
                lines.append(f"- **提交截止时间**：{brief.deadline}")
            fc = brief.format_constraints
            hard_rules: list[str] = []
            if fc.min_words and fc.max_words:
                hard_rules.append(f"字数 {fc.min_words}–{fc.max_words} 字")
            elif fc.min_words:
                hard_rules.append(f"字数不少于 {fc.min_words} 字")
            elif fc.max_words:
                hard_rules.append(f"字数不超过 {fc.max_words} 字")
            if fc.min_references:
                hard_rules.append(f"参考文献不少于 {fc.min_references} 篇")
            if fc.required_sections:
                hard_rules.append(f"必含模块：{' / '.join(fc.required_sections[:8])}")
            if hard_rules:
                lines.append(f"- **篇幅与结构硬约束**：{'；'.join(hard_rules)}")
            if fc.font_and_layout_notes:
                lines.append(f"- **版式与引用要求**：{fc.font_and_layout_notes}")
            if brief.deliverables:
                deliv_str = "、".join(
                    f"{d.name}({'已完成' if d.completed else ('必交' if d.required else '选交')})"
                    for d in brief.deliverables
                )
                lines.append(f"- **交付物清单**：{deliv_str}")
            if brief.prohibitions:
                lines.append(f"- **教师明确红线**：{'；'.join(brief.prohibitions[:5])}")

        if rubrics:
            lines.append("\n### 采分靶心对齐矩阵（Rubric Alignment Matrix）")
            lines.append("| ID | 采分维度 | 权重 | 得分证据要求 | 承接章节 | 当前状态 / 证据定位 |")
            lines.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
            status_map = {
                "uncovered": "未覆盖",
                "planned": "已规划入纲",
                "partial": "部分落实",
                "covered": "已覆盖",
            }
            for r in rubrics:
                rid = r.rubric_id or "-"
                w = r.weight or "-"
                ev_req = (r.evidence_requirement or "按学科实证/推导规范落实").replace("|", "/")
                secs = ", ".join(r.mapped_sections) if r.mapped_sections else "待分配"
                st_label = status_map.get(r.coverage_status, r.coverage_status)
                if r.evidence_pointer:
                    st_label += f"（{r.evidence_pointer.replace('|', '/')}）"
                lines.append(f"| {rid} | {r.criterion.replace('|', '/')} | {w} | {ev_req} | {secs} | {st_label} |")
            lines.append(
                "\n**采分闭环执行纪律**：\n"
                "1. `outline_review` 阶段：大纲各章须通过 `update_session_state(outline_sections=[{..., \"rubric_ids\": [\"R1\"]}])` 认领全部采分点，杜绝高分值项悬空；\n"
                "2. `drafting` / `auditing` 阶段：每当某章真正写出对应图表/推导/文献证据后，调用 `update_session_state(rubric_items=[{\"rubric_id\": \"R1\", \"coverage_status\": \"covered\", \"evidence_pointer\": \"第X节 图/表Y\"}])` 登记真实定位，严禁无定位空标 `covered`。"
            )
        return "\n".join(lines)

    @staticmethod
    def _render_draft_and_review_index_block(state: SessionState) -> str:
        open_issues = [i for i in state.review_issues if i.status == "open"]
        if not state.draft_sections and not open_issues and state.stage not in ("drafting", "auditing"):
            return ""

        lines: list[str] = [
            "# Section Drafts & Structured Review Ledger（章节草稿库与结构化审校纪律）",
        ]
        if state.draft_sections:
            total_wc = sum(d.word_count for d in state.draft_sections)
            lines.append(
                f"当前已持久化保存 **{len(state.draft_sections)}** 个章节草稿（累计约 **{total_wc}** 字；正文存放在草稿库，此处仅展示轻量索引）："
            )
            lines.append("| 章节 ID | 章节标题 | 当前版本 | 字数 | 状态 | 内容摘要 |")
            lines.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
            for d in state.draft_sections:
                s_title = d.title.replace("|", "/")
                s_sum = (d.summary or "-").replace("|", "/")
                lines.append(
                    f"| {d.section_id} | {s_title} | v{d.version} | {d.word_count} | {d.status} | {s_sum} |"
                )
        else:
            lines.append("当前草稿库尚无已保存章节。")

        if open_issues:
            c_cnt = sum(1 for i in open_issues if i.severity == "critical")
            m_cnt = sum(1 for i in open_issues if i.severity == "major")
            n_cnt = sum(1 for i in open_issues if i.severity == "minor")
            lines.append(
                f"\n- **待处理审校建议**：共 **{len(open_issues)}** 条（关键 `{c_cnt}` / 重要 `{m_cnt}` / 细节 `{n_cnt}`），明细见下方 `<session_state>` 中的 `review_issues`。"
            )

        lines.append(
            "\n**草稿持久化与审校闭环纪律**：\n"
            "1. 每写完或改完一章正文，**必须立即调用 `save_section_draft` 落盘保存**，切勿只在聊天回复里输出正文而不入库；\n"
            "2. 局部修改、润色或续写某章前，**先调用 `read_section_draft(section_id=...)` 读取最新底稿**，避免丢段或覆盖学生手动微调的内容；\n"
            "3. 全文初稿完成后进入 `auditing` 阶段，调用 `run_independent_review` 生成结构化审校建议；按某条建议改完章节后，在 `save_section_draft(resolved_issue_ids=[...])` 或 `resolve_review_issue` 中同步关闭对应 `issue_id`；\n"
            "4. 导出 `.docx` / `.tex` / `.pdf` 时，优先传 `document_exporter(use_saved_drafts=true, ...)` 自动按大纲顺序完整拼装导出。"
        )
        return "\n".join(lines)

    @staticmethod
    def resolve_stage_skills(state: SessionState) -> tuple[list[SkillName], list[SkillName]]:
        """Partition state.loaded_skills into (active_expanded_skills, folded_digest_skills) for state.stage."""
        stage_set = STAGE_ACTIVE_SPECIALIST_SKILLS.get(state.stage, frozenset())
        active: list[SkillName] = []
        folded: list[SkillName] = []
        for name in state.loaded_skills:
            if name in PRIMARY_SCENARIOS or name in stage_set or state.pinned_skill == name:
                active.append(name)
            else:
                folded.append(name)
        return active, folded

    def inspect_prompt_budget(
        self,
        state: SessionState,
        uploaded_files: list[str] | None = None,
    ) -> dict[str, object]:
        """Compute active vs. folded skill breakdown and character savings for observability & tests."""
        active_skills, folded_skills = self.resolve_stage_skills(state)
        actual_prompt = self.build_system_prompt(state, uploaded_files=uploaded_files)
        raw_folded_chars = sum(len(self.load_skill_prompt(sk)) for sk in folded_skills)
        digest_chars = sum(len(SKILL_FOLDED_DIGESTS.get(sk, "")) + 40 for sk in folded_skills)
        saved_chars = max(0, raw_folded_chars - digest_chars) if folded_skills else 0
        baseline_chars = len(actual_prompt) + saved_chars
        return {
            "stage": state.stage,
            "active_skills": active_skills,
            "folded_skills": folded_skills,
            "pinned_skill": state.pinned_skill,
            "prompt_chars": len(actual_prompt),
            "unfolded_baseline_chars": baseline_chars,
            "saved_chars": saved_chars,
            "saved_ratio": round(saved_chars / baseline_chars, 4) if baseline_chars > 0 else 0.0,
        }

    @staticmethod
    def _render_student_profile_and_memories_block(
        state: SessionState,
        user_profile: dict[str, object] | None = None,
        active_memories: list[dict[str, object]] | None = None,
    ) -> list[str]:
        blocks: list[str] = []
        if isinstance(user_profile, dict):
            p_lines: list[str] = []
            major = str(user_profile.get("major") or "").strip()
            grade = str(user_profile.get("grade_level") or "").strip()
            if major or grade:
                p_lines.append(f"- **专业与年级**：{' · '.join(x for x in (major, grade) if x)}")
            w_notes = str(user_profile.get("writing_style_notes") or "").strip()
            if w_notes:
                p_lines.append(f"- **个人写作偏好**：{w_notes[:200]}")
            s_notes = str(user_profile.get("school_template_notes") or "").strip()
            if s_notes:
                p_lines.append(f"- **学校常用排版/格式习惯**：{s_notes[:200]}")
            if p_lines:
                blocks.append(
                    "# Student Academic Profile（学生个人学术档案 · 仅在本会话任务书未另行规定时作为默认参考）\n"
                    + "\n".join(p_lines)
                )

        if state.stage in ("drafting", "auditing") and active_memories:
            m_lines: list[str] = [
                "# Historical Writing Reminders（该学生历史作业高频易错点提醒）",
                "以下为该学生在同门类历史课程写作中曾确认修正的真实短板，请在本次正文撰写与终审复核中主动规避（切勿在回复中生硬背诵这些条目）：",
            ]
            for idx, m in enumerate(active_memories[:5], start=1):
                if not isinstance(m, dict):
                    continue
                summary = str(m.get("pattern_summary") or "").strip()
                if not summary:
                    continue
                dim_label = str(m.get("dimension_label") or m.get("dimension") or "写作规范")
                cnt = int(m.get("evidence_count") or 1)
                freq_tag = f"（历史出现 {cnt} 次）" if cnt > 1 else ""
                m_lines.append(f"{idx}. 【{dim_label}】{summary}{freq_tag}")
            if len(m_lines) > 2:
                blocks.append("\n".join(m_lines))

        return blocks

    def build_system_prompt(
        self,
        state: SessionState,
        uploaded_files: list[str] | None = None,
        *,
        user_profile: dict[str, object] | None = None,
        active_memories: list[dict[str, object]] | None = None,
    ) -> str:
        sections: list[str] = [self.load_router_prompt()]

        # Stage-aware skill injection: expand primary scenario + stage-relevant (or explicitly pinned)
        # specialist skills; fold non-stage historical specialist skills into 1-line digests.
        if state.loaded_skills:
            active_skills, folded_skills = self.resolve_stage_skills(state)
            if active_skills:
                skill_blocks = [
                    f"## Active Skill: {name}\n\n{self.load_skill_prompt(name)}"
                    for name in active_skills
                ]
                sections.append("# Active Loaded Skills\n\n" + "\n\n---\n\n".join(skill_blocks))
            if folded_skills:
                digest_lines = [
                    f"- **`{name}`**：{SKILL_FOLDED_DIGESTS.get(name, '历史阶段已加载专项规范。')}"
                    for name in folded_skills
                ]
                sections.append(
                    f"# Folded Non-Stage Skills（跨阶段已折叠技能摘要 · 当前阶段：`{state.stage}`）\n"
                    "以下专项技能在早期或其他阶段已加载，当前阶段自动折叠其长文细则以聚焦核心任务（核心红线仍须遵守；"
                    "如当前步骤确需重温某项完整细则或参考文档，可再次调用 `load_skill(skill_name=\"...\")` 在本阶段临时展开）：\n"
                    + "\n".join(digest_lines)
                )

        # Inject active discipline profile OR pre-creation discipline gate
        discipline = state.project_meta.discipline
        if discipline and discipline in DISCIPLINE_BRIEFS:
            label = DISCIPLINE_LABELS.get(discipline, discipline)
            confirmed_tag = "已由用户确认" if state.project_meta.discipline_confirmed else "暂定推断，建议确认"
            sections.append(
                f"# Active Discipline Profile（当前学科大类：{label} · {confirmed_tag}）\n\n"
                + DISCIPLINE_BRIEFS[discipline]
            )
        elif state.stage == "intake" and not state.project_meta.discipline_confirmed:
            sections.append(
                "# Pre-Creation Discipline Gate（创作前必做学科大类确认）\n"
                "当前会话尚未确定课程所属的**学科大类**（`engineering` 工科 / `science` 理科 / `econ_mgmt` 经管社科 / "
                "`humanities` 文史哲法 / `medical_interdisciplinary` 医农交叉）。\n"
                "**硬性门禁**：在输出大纲或开始撰写正文之前，你必须先向学生确认【课程名称与所属学科大类】（优先调用 `confirm_step` "
                "弹出清晰选项卡片；若用户已提到课程名，将你推断的学科放在第 1 项作为推荐项）。确认后立即调用 "
                "`update_session_state(project_meta={\"discipline\": ..., \"discipline_confirmed\": true, \"course_name\": ...})` 再推进后续阶段。"
            )

        # Inject post-selection course materials prompt during intake before outlining/drafting
        if state.stage == "intake":
            template_label = _SCENARIO_TEMPLATE_LABELS.get(
                state.scenario or "",
                "结课论文 / 课设 / 实验报告的要求模板（任务书 / 评分细则 / 格式模板）",
            )
            if not uploaded_files:
                sections.append(
                    "# Pre-Creation Materials Prompt（选定任务后主动引导上传核心资料）\n"
                    "当前会话尚未上传课程参考资料。**在用户选定要做什么任务后、正式输出大纲或撰写正文之前**，"
                    "请在首轮回复中清晰、友好地提示学生上传或补充以下 3 类资料（可与学科确认或澄清问题合并输出，无需拆成多轮）：\n"
                    "1. **课程课件**（任课教师 PPT / PDF 讲义）；\n"
                    "2. **电子版教材，或直接提供教材「书名 + 出版社」**（系统支持据此联网查找相关电子书籍并导入）；\n"
                    f"3. **{template_label}**。\n"
                    "同时说明：手头暂缺部分或全部资料时，也可直接告知“暂无/先继续”，你将按通用学术规范推进。"
                )
            else:
                sections.append(
                    "# Pre-Creation Materials Check（已上传资料补全提醒）\n"
                    "学生已上传部分资料。在 `intake` 阶段梳理需求时，顺带核对是否已覆盖【课程课件、电子版教材/书名+出版社、"
                    f"{template_label}】；如尚缺其中关键项且有助于对齐老师要求，可在回复末尾用 1 句话温和提醒补充（不强求）。"
                )

        # Inject structured Assignment Brief & Rubric Contract whenever present
        brief_contract_block = self._render_brief_contract_block(state)
        if brief_contract_block:
            sections.append(brief_contract_block)

        # Inject lightweight section drafts index & structured review workflow rules (never full prose)
        draft_index_block = self._render_draft_and_review_index_block(state)
        if draft_index_block:
            sections.append(draft_index_block)

        # Inject explicit student academic profile & stage-scoped (drafting/auditing) Top-5 writing reminders
        for mem_block in self._render_student_profile_and_memories_block(
            state,
            user_profile=user_profile,
            active_memories=active_memories,
        ):
            sections.append(mem_block)

        # Inject global consistency ledger + guidance to keep it synced via update_session_state
        sections.append(
            "# Current Session State（全局一致性账本）\n"
            "每当推进阶段、确认学科大类/题目、评分点、大纲、核心术语、新符号、图/表/公式编号、更新四轮终审门禁或新增/解决占位符时，"
            "请顺手调用 `update_session_state` 同步账本，确保长文前后完全一致。\n\n"
            + state.render_for_prompt()
        )

        if uploaded_files:
            file_lines = "\n".join(f"- `{p}`" for p in uploaded_files)
            sections.append(
                "# Available Session Files（当前会话已上传文件）\n"
                "如需阅读课程讲义/数据/代码请调用 `file_parser`（大文件优先 `mode=\"outline\"`）；若其中含课程任务书、评分标准或老师要求截图且尚未提取 `assignment_brief`，请优先调用 `parse_assignment_brief`：\n"
                + file_lines
            )

        return "\n\n---\n\n".join(sections)
