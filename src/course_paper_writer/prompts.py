"""Prompt loading and dynamic system context assembly."""

from __future__ import annotations

from pathlib import Path

from course_paper_writer.config import Settings
from course_paper_writer.state import (
    DISCIPLINE_BRIEFS,
    DISCIPLINE_LABELS,
    SessionState,
    SkillName,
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

    def build_system_prompt(
        self,
        state: SessionState,
        uploaded_files: list[str] | None = None,
    ) -> str:
        sections: list[str] = [self.load_router_prompt()]

        # Re-inject loaded skills so they persist reliably across turns & history trimming
        if state.loaded_skills:
            skill_blocks = [
                f"## Active Skill: {name}\n\n{self.load_skill_prompt(name)}"
                for name in state.loaded_skills
            ]
            sections.append("# Active Loaded Skills\n\n" + "\n\n---\n\n".join(skill_blocks))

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
                "如需阅读以下文件内容，请调用 `file_parser`（大文件优先 `mode=\"outline\"`）：\n"
                + file_lines
            )

        return "\n\n---\n\n".join(sections)
