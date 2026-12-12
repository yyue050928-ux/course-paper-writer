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
