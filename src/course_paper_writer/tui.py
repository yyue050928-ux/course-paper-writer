"""Codex-style minimalist, high-craft interactive terminal UI (Blue · Violet · Pink · White)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.formatted_text import StyleAndTextTuples
from prompt_toolkit.history import FileHistory
from rich import box
from rich.console import Group, RenderableType
from rich.live import Live
from rich.markdown import Markdown
from rich.padding import Padding
from rich.panel import Panel
from rich.rule import Rule
from rich.status import Status
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from course_paper_writer.agent import CourseworkAgent, extract_inline_file_mentions
from course_paper_writer.approval import ApprovalDecision, ApprovalMode
from course_paper_writer.theme import (
    PALETTE,
    PT_STYLE,
    SYNTAX_THEME,
    SelectChoice,
    create_console,
    gradient_brand_mark,
    inline_select,
)

SLASH_COMMANDS: dict[str, str] = {
    "/upload": "挂载课程课件 / 数据表 / 源码",
    "/mode": "切换审批策略（strict · confirm · auto）",
    "/plan": "查看大纲结构与章节进度",
    "/refs": "查看已核验真引文列表",
    "/placeholders": "查看待补齐实测数据/截图占位符",
    "/state": "查看完整状态账本（JSON）",
    "/files": "查看当前会话已挂载文件",
    "/sessions": "查看历史会话",
    "/resume": "恢复指定会话（/resume <id>）",
    "/new": "新建会话",
    "/clear": "清屏",
    "/help": "命令与快捷键参考",
    "/exit": "退出",
}

APPROVAL_MODES: tuple[ApprovalMode, ...] = ("strict", "confirm", "auto")

_SCENARIO_LABELS: dict[str, str] = {
    "term_paper": "结课论文",
    "lab_report": "实验报告",
    "course_design": "课程设计",
    "polish_and_defense": "润色与答辩",
}

_STAGE_LABELS: dict[str, str] = {
    "intake": "需求澄清",
    "grounding": "资料核验",
    "outline_review": "大纲确认",
    "drafting": "分章撰写",
    "auditing": "质量自检",
    "delivered": "已交付",
}

_TOOL_LABELS: dict[str, str] = {
    "load_skill": "加载技能规范",
    "update_session_state": "同步状态账本",
    "parse_assignment_brief": "解析作业要求与采分点",
    "file_parser": "解析课程文档",
    "profile_dataset": "剖析数据与选图顾问",
    "academic_search": "检索学术文献",
    "textbook_search": "在线查找电子教材",
    "verify_references": "多源交叉核验引文",
    "web_search": "检索技术标准",
    "python_sandbox": "执行 Python 计算与绘图",
    "save_section_draft": "保存章节草稿",
    "read_section_draft": "读取章节草稿",
    "run_independent_review": "执行全文审校",
    "resolve_review_issue": "标记审校建议已完成",
    "document_exporter": "导出格式化文档",
    "export_defense_pptx": "生成可编辑答辩 PPT",
}


class _CodexCompleter(Completer):
    """Tab completion for slash commands, approval modes, and @file / /upload paths."""

    def get_completions(self, document: Any, complete_event: Any) -> Any:
        text = document.text_before_cursor

        if text.startswith("/") and " " not in text:
            for cmd, desc in SLASH_COMMANDS.items():
                if cmd.startswith(text):
                    yield Completion(cmd, start_position=-len(text), display_meta=desc)
            return

        if text.startswith("/mode "):
            prefix = text[len("/mode ") :]
            for mode in APPROVAL_MODES:
                if mode.startswith(prefix):
                    yield Completion(mode, start_position=-len(prefix))
            return

        path_prefix: str | None = None
        if text.startswith("/upload "):
            path_prefix = text[len("/upload ") :].strip('"').strip("'")
        else:
            word = document.get_word_before_cursor(WORD=True)
            if word.startswith("@"):
                path_prefix = word[1:]

        if path_prefix is not None:
            yield from self._complete_path(path_prefix)

    @staticmethod
    def _complete_path(prefix: str) -> Any:
        p = Path(prefix) if prefix else Path(".")
        if prefix.endswith(("/", "\\")):
            base_dir, stem = p, ""
        else:
            base_dir = p.parent if str(p.parent) not in ("", ".") else Path(".")
            stem = p.name
        if not base_dir.is_dir():
            return
        try:
            entries = sorted(base_dir.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
        except OSError:
            return
        for entry in entries[:30]:
            if stem and not entry.name.lower().startswith(stem.lower()):
                continue
            rel = str(entry) if str(base_dir) != "." else entry.name
            if entry.is_dir():
                rel += os.sep
            yield Completion(
                rel,
                start_position=-len(prefix),
                display_meta="dir" if entry.is_dir() else "file",
            )


class CodexTerminalUI:
    """Minimalist, refined Codex-style terminal interface in Blue · Violet · Pink · White."""

    def __init__(
        self,
        agent: CourseworkAgent,
        *,
        session_id: str | None = None,
    ) -> None:
        self.agent = agent
        self.console = create_console()
        state = self.agent.store.get_or_create_state(session_id)
        self.session_id = state.session_id

        history_path = self.agent.settings.data_dir / ".cli_history"
        history_path.parent.mkdir(parents=True, exist_ok=True)
        self._history_path = history_path
        self._prompt_session: PromptSession[str] | None = None

    @property
    def prompt_session(self) -> PromptSession[str]:
        if self._prompt_session is None:
            self._prompt_session = PromptSession(
                history=FileHistory(str(self._history_path)),
                completer=_CodexCompleter(),
                complete_while_typing=False,
                style=PT_STYLE,
            )
        return self._prompt_session

    def _toolbar(self) -> StyleAndTextTuples:
        state = self.agent.store.get_or_create_state(self.session_id)
        scenario = _SCENARIO_LABELS.get(state.scenario or "", "自动识别")
        stage = _STAGE_LABELS.get(state.stage, state.stage)
        open_ph = sum(1 for p in state.placeholders if not p.resolved)
        refs = len(state.verified_references)
        mode = self.agent.approval_policy.mode

        items: StyleAndTextTuples = [
            ("class:tb.blue", "  ◆ "),
            ("class:tb.val", state.session_id),
            ("class:tb.sep", "  ·  "),
            ("class:tb.key", "场景 "),
            ("class:tb.violet", scenario),
            ("class:tb.sep", "  ·  "),
            ("class:tb.key", "阶段 "),
            ("class:tb.val", stage),
            ("class:tb.sep", "  ·  "),
            ("class:tb.key", "审批 "),
            ("class:tb.pink" if mode == "strict" else "class:tb.val", mode),
            ("class:tb.sep", "  ·  "),
            ("class:tb.key", "文献 "),
            ("class:tb.val", str(refs)),
            ("class:tb.sep", "  ·  "),
            ("class:tb.key", "待补 "),
            ("class:tb.pink" if open_ph else "class:tb.val", str(open_ph)),
        ]
        items.append(("class:tb.sep", "     @文件挂载  ·  Tab 补全  ·  /help"))
        return items

    def render_banner(self) -> None:
        state = self.agent.store.get_or_create_state(self.session_id)
        model_label = self.agent.settings.llm_model
        scenario = _SCENARIO_LABELS.get(state.scenario or "", "自动识别")
        stage = _STAGE_LABELS.get(state.stage, state.stage)

        header = Table.grid(expand=True)
        header.add_column(ratio=1)
        header.add_column(justify="right")
        header.add_row(
            gradient_brand_mark(),
            Text.assemble(("session ", "subtle"), (state.session_id, PALETTE["white_soft"])),
        )

        meta = Table.grid(padding=(0, 3))
        meta.add_column(style="subtle", min_width=6)
        meta.add_column(style=PALETTE["white"])
        meta.add_column(style="subtle", min_width=6)
        meta.add_column(style=PALETTE["white"])
        meta.add_row(
            "模型",
            Text(model_label, style=PALETTE["blue"]),
            "场景",
            Text.assemble((scenario, PALETTE["violet"]), (" · ", "subtle"), (stage, PALETTE["white_soft"])),
        )
        meta.add_row(
            "审批",
            Text.assemble((self.agent.approval_policy.mode, PALETTE["pink"]), ("  (/mode 切换)", "subtle")),
            "工作区",
            Text(self.agent.settings.project_root.name, style=PALETTE["white_soft"]),
        )

        body = Group(
            header,
            Rule(style=PALETTE["border"]),
            Text(""),
            meta,
        )
        self.console.print()
        self.console.print(
            Panel(
                body,
                box=box.ROUNDED,
                border_style=PALETTE["border"],
                padding=(1, 2),
            )
        )
        self.console.print(
            Padding(
                Text.assemble(
                    ("结课论文", PALETTE["blue"]),
                    (" · ", "subtle"),
                    ("实验报告", PALETTE["violet"]),
                    (" · ", "subtle"),
                    ("课程设计", PALETTE["pink"]),
                    ("     |     ", "border"),
                    ("输入 @文件路径 直接挂载课件/数据/源码  ·  /help 查看命令", "subtle"),
                ),
                (0, 2, 1, 2),
            )
        )

    def _render_tool_card(self, tool_name: str, args: dict[str, Any], export_exists: bool) -> Panel:
        label = _TOOL_LABELS.get(tool_name, tool_name)
        border = PALETTE["rose_danger"] if export_exists else PALETTE["pink"]

        if tool_name == "python_sandbox":
            code = str(args.get("code", "")).strip()
            purpose = str(args.get("purpose", "statistics"))
            timeout = args.get("timeout_sec", 20)
            subtitle = Text.assemble(
                ("目的 ", "subtle"),
                (purpose, PALETTE["violet"]),
                ("   ·   超时 ", "subtle"),
                (f"{timeout}s", PALETTE["white"]),
            )
            syntax = Syntax(
                code,
                "python",
                theme=SYNTAX_THEME,
                line_numbers=True,
                background_color="default",
                padding=(0, 1),
            )
            content: RenderableType = Group(subtitle, Rule(style=PALETTE["border"]), syntax)
            title = f"[{PALETTE['pink']}]◇  步骤审批 · {label}[/]"
        elif tool_name == "document_exporter":
            tbl = Table.grid(padding=(0, 2))
            tbl.add_column(style="subtle", min_width=8)
            tbl.add_column(style=PALETTE["white"])
            tbl.add_row("目标格式", str(args.get("target_format", "docx")).upper())
            tbl.add_row("保存路径", str(args.get("output_path", "")))
            tbl.add_row("引用规范", str(args.get("citation_style", "gbt7714")).upper())
            if args.get("template_path"):
                tbl.add_row("参考模板", str(args["template_path"]))
            parts: list[RenderableType] = [tbl]
            if export_exists:
                parts.extend([Text(""), Text("目标文件已存在，确认后将覆盖原文件。", style="danger")])
            content = Group(*parts)
            title = (
                f"[{PALETTE['rose_danger']}]◇  覆盖确认 · {label}[/]"
                if export_exists
                else f"[{PALETTE['pink']}]◇  步骤审批 · {label}[/]"
            )
        elif tool_name == "export_defense_pptx":
            tbl = Table.grid(padding=(0, 2))
            tbl.add_column(style="subtle", min_width=8)
            tbl.add_column(style=PALETTE["white"])
            tbl.add_row("答辩标题", str(args.get("deck_title", "")))
            tbl.add_row("保存路径", str(args.get("output_path", "defense_slides.pptx")))
            tbl.add_row("幻灯片数", f"{1 + len(args.get('slides') or [])} 页（含封面）")
            parts = [tbl]
            if export_exists:
                parts.extend([Text(""), Text("目标 PPTX 文件已存在，确认后将覆盖原文件。", style="danger")])
            content = Group(*parts)
            title = (
                f"[{PALETTE['rose_danger']}]◇  覆盖确认 · {label}[/]"
                if export_exists
                else f"[{PALETTE['pink']}]◇  步骤审批 · {label}[/]"
            )
        else:
            tbl = Table.grid(padding=(0, 2))
            tbl.add_column(style="subtle", min_width=10)
            tbl.add_column(style=PALETTE["white"])
            for k, v in args.items():
                val_str = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
                if len(val_str) > 120:
                    val_str = val_str[:117] + "…"
                tbl.add_row(str(k), val_str)
            content = tbl if args else Text("（无额外参数）", style="subtle")
            title = f"[{PALETTE['pink']}]◇  步骤审批 · {label} ({tool_name})[/]"

        return Panel(
            content,
            title=title,
            title_align="left",
            box=box.ROUNDED,
            border_style=border,
            padding=(1, 2),
        )

    async def handle_tool_approve(
        self,
        tool_name: str,
        args: dict[str, Any],
        export_exists: bool,
    ) -> ApprovalDecision:
        self.console.print()
        self.console.print(self._render_tool_card(tool_name, args, export_exists))
        self.console.print()

        if export_exists:
            picked = await inline_select(
                [
                    SelectChoice("cancel", "取消覆盖", hint="保留原文件，并反馈调整意见", hotkey="n"),
                    SelectChoice("overwrite", "确认覆盖已有文件", hint="写入新版定稿", hotkey="y", danger=True),
                ],
                default_index=0,
            )
            if picked is not None and picked.key == "overwrite":
                self.console.print(f"  [{PALETTE['aqua_ok']}]✓[/] [muted]已确认覆盖导出 · {tool_name}[/muted]")
                return ApprovalDecision(decision="approve", modified_args={"overwrite_confirmed": True})

            fb = (
                await self.prompt_session.prompt_async(
                    [("class:tb.pink", "  ↳ "), ("class:tb.key", "新文件名或调整说明（回车跳过）：")]
                )
            ).strip()
            self.console.print(f"  [{PALETTE['pink']}]○[/] [muted]已取消覆盖 · {tool_name}[/muted]")
            return ApprovalDecision(decision="reject", feedback=fb or "用户取消覆盖已有文件，请更换文件名或询问用户。")

        picked = await inline_select(
            [
                SelectChoice("approve", "批准执行", hint="仅本次", hotkey="y"),
                SelectChoice("approve_session", f"本会话始终允许 {tool_name}", hint="后续同类步骤免确认", hotkey="a"),
                SelectChoice("reject", "拒绝此步骤", hint="并输入修改建议给 Agent", hotkey="n"),
            ],
            default_index=0,
        )

        if picked is None or picked.key == "reject":
            fb = (
                await self.prompt_session.prompt_async(
                    [("class:tb.pink", "  ↳ "), ("class:tb.key", "调整意见（回车跳过）：")]
                )
            ).strip()
            self.console.print(f"  [{PALETTE['pink']}]○[/] [muted]已跳过 · {tool_name}[/muted]")
            return ApprovalDecision(decision="reject", feedback=fb or "用户拒绝执行此步骤，请根据需求调整方案。")

        if picked.key == "approve_session":
            self.console.print(f"  [{PALETTE['aqua_ok']}]✓[/] [muted]本会话自动允许 · {tool_name}[/muted]")
            return ApprovalDecision(decision="approve_session")

        self.console.print(f"  [{PALETTE['aqua_ok']}]✓[/] [muted]已批准 · {tool_name}[/muted]")
        return ApprovalDecision(decision="approve")

    async def handle_confirm_step(
        self,
        step_title: str,
        summary: str,
        options: list[str],
        allow_custom: bool,
    ) -> dict[str, Any]:
        self.console.print()
        self.console.print(
            Panel(
                Markdown(summary, code_theme=SYNTAX_THEME),
                title=f"[{PALETTE['violet']}]◆  步骤确认 · {step_title}[/]",
                title_align="left",
                box=box.ROUNDED,
                border_style=PALETTE["violet"],
                padding=(1, 2),
            )
        )
        self.console.print()

        choices = [
            SelectChoice(
                key=f"opt_{idx}",
                label=f"{idx}. {opt}",
                hint="推荐" if idx == 1 else "",
                hotkey=str(idx) if idx <= 9 else "",
            )
            for idx, opt in enumerate(options, start=1)
        ]
        if allow_custom:
            choices.append(
                SelectChoice(
                    key="custom",
                    label="输入自定义修改意见…",
                    hint="自由描述调整需求",
                    hotkey="0",
                )
            )

        picked = await inline_select(choices, default_index=0)

        if picked is None:
            self.console.print(f"  [{PALETTE['pink']}]○[/] [muted]暂缓确认 · 等待进一步指示[/muted]")
            return {
                "ok": True,
                "confirmed": False,
                "selected_option": "暂缓推进",
                "user_comment": "用户暂时取消了当前步骤确认，请先暂停并询问下一步需求。",
            }

        if picked.key == "custom":
            custom = (
                await self.prompt_session.prompt_async(
                    [("class:tb.violet", "  ↳ "), ("class:tb.key", "请输入你的修改意见：")]
                )
            ).strip()
            comment = custom or "请先暂缓，等我进一步补充说明。"
            self.console.print(f"  [{PALETTE['violet']}]◆[/] [muted]已反馈意见 · {comment[:60]}[/muted]")
            return {
                "ok": True,
                "confirmed": False,
                "selected_option": "自定义修改意见",
                "user_comment": comment,
            }

        idx = int(picked.key.split("_")[1])
        selected = options[idx - 1]
        self.console.print(f"  [{PALETTE['violet']}]◆[/] [muted]已选择 · {selected}[/muted]")
        return {
            "ok": True,
            "confirmed": idx == 1,
            "selected_option": selected,
            "user_comment": "",
        }

    def _print_help(self) -> None:
        tbl = Table(box=box.SIMPLE, show_header=True, header_style="muted", border_style=PALETTE["border"], padding=(0, 2))
        tbl.add_column("命令", style="accent", min_width=15)
        tbl.add_column("说明", style=PALETTE["white_soft"])
        for cmd, desc in SLASH_COMMANDS.items():
            tbl.add_row(cmd, desc)
        tbl.add_row("@文件路径", "在消息中直接引用本地文件，自动上传挂载（支持 Tab 补全）")
        self.console.print(Padding(tbl, (1, 1)))

    def _print_plan(self) -> None:
        state = self.agent.store.get_or_create_state(self.session_id)
        if not state.outline_sections:
            self.console.print("  [subtle]当前会话尚未记录大纲章节。[/subtle]")
            return
        tbl = Table(
            title=f"大纲进度 · {state.project_meta.title or '未定题'}",
            title_style="brand",
            box=box.SIMPLE_HEAD,
            border_style=PALETTE["border"],
            header_style="muted",
        )
        tbl.add_column("章节", style="violet")
        tbl.add_column("标题", style=PALETTE["white"])
        tbl.add_column("预计字数", justify="right", style="muted")
        tbl.add_column("状态")
        for s in state.outline_sections:
            badge = {
                "completed": f"[{PALETTE['aqua_ok']}]✓ 已完成[/]",
                "in_progress": f"[{PALETTE['pink']}]● 撰写中[/]",
                "revised": f"[{PALETTE['blue']}]◆ 已修订[/]",
            }.get(s.status, f"[{PALETTE['subtle']}]○ 待撰写[/]")
            tbl.add_row(s.section_id, s.title, str(s.target_words or "-"), badge)
        self.console.print(Padding(tbl, (1, 1)))

    def _print_refs(self) -> None:
        state = self.agent.store.get_or_create_state(self.session_id)
        if not state.verified_references:
            self.console.print("  [subtle]当前会话尚未收录已核验参考文献。[/subtle]")
            return
        self.console.print()
        for r in state.verified_references:
            self.console.print(f"  [{PALETTE['blue']}][{r.ref_index}][/] {r.formatted_citation} [subtle]({r.source})[/subtle]")

    def _print_placeholders(self) -> None:
        state = self.agent.store.get_or_create_state(self.session_id)
        if not state.placeholders:
            self.console.print(f"  [{PALETTE['aqua_ok']}]✓[/] [muted]当前没有未补齐的占位符。[/muted]")
            return
        tbl = Table(
            title="待补齐实测数据 / 截图清单",
            title_style="brand",
            box=box.SIMPLE_HEAD,
            border_style=PALETTE["border"],
            header_style="muted",
        )
        tbl.add_column("ID", style="pink")
        tbl.add_column("章节", style="muted")
        tbl.add_column("内容说明", style=PALETTE["white"])
        tbl.add_column("状态")
        for p in state.placeholders:
            badge = f"[{PALETTE['aqua_ok']}]✓ 已补齐[/]" if p.resolved else f"[{PALETTE['pink']}]○ 待补充[/]"
            tbl.add_row(p.placeholder_id, p.section_id or "-", p.description, badge)
        self.console.print(Padding(tbl, (1, 1)))

    def _handle_slash_command(self, line: str) -> bool:
        if line in {"/exit", "/quit"}:
            return False
        if line == "/help":
            self._print_help()
            return True
        if line == "/clear":
            self.console.clear()
            self.render_banner()
            return True
        if line == "/new":
            state = self.agent.store.get_or_create_state()
            self.session_id = state.session_id
            self.agent.approval_policy.reset_session_allows()
            self.console.print(f"  [{PALETTE['aqua_ok']}]✓[/] [muted]已开启新会话 · {self.session_id}[/muted]")
            return True
        if line == "/plan":
            self._print_plan()
            return True
        if line == "/refs":
            self._print_refs()
            return True
        if line == "/placeholders":
            self._print_placeholders()
            return True
        if line == "/state":
            state = self.agent.store.get_or_create_state(self.session_id)
            self.console.print(
                Panel(
                    Syntax(state.model_dump_json(indent=2), "json", theme=SYNTAX_THEME, background_color="default"),
                    title=f"[{PALETTE['violet']}]Session State · {self.session_id}[/]",
                    title_align="left",
                    box=box.ROUNDED,
                    border_style=PALETTE["border"],
                )
            )
            return True
        if line == "/files":
            files = self.agent.list_session_files(self.session_id)
            label = ", ".join(files) if files else "暂无已挂载文件"
            self.console.print(f"  [muted]{label}[/muted]")
            return True
        if line == "/sessions":
            rows = self.agent.store.list_sessions()
            tbl = Table(box=box.SIMPLE_HEAD, border_style=PALETTE["border"], header_style="muted")
            tbl.add_column("Session ID", style="accent")
            tbl.add_column("场景", style="violet")
            tbl.add_column("阶段", style="muted")
            tbl.add_column("课程", style=PALETTE["white"])
            tbl.add_column("题目", style="muted")
            for s in rows:
                tbl.add_row(
                    s["session_id"],
                    _SCENARIO_LABELS.get(str(s["scenario"] or ""), "-"),
                    _STAGE_LABELS.get(str(s["stage"] or ""), "-"),
                    s["course_name"] or "-",
                    s["title"] or "-",
                )
            self.console.print(Padding(tbl, (1, 1)))
            return True
        if line.startswith("/resume "):
            target = line.split(maxsplit=1)[1].strip()
            loaded = self.agent.store.load_state(target)
            if loaded is None:
                self.console.print(f"  [{PALETTE['rose_danger']}]✕[/] [muted]未找到会话：{target}[/muted]")
            else:
                self.session_id = loaded.session_id
                self.console.print(
                    f"  [{PALETTE['aqua_ok']}]✓[/] [muted]已恢复会话 · {self.session_id}（{_STAGE_LABELS.get(loaded.stage, loaded.stage)}）[/muted]"
                )
            return True
        if line.startswith("/mode"):
            parts = line.split(maxsplit=1)
            if len(parts) == 1:
                self.console.print(
                    f"  [muted]当前审批策略：[/muted][pink]{self.agent.approval_policy.mode}[/pink]  [subtle](可选 strict · confirm · auto)[/subtle]"
                )
                return True
            target_mode = parts[1].strip().lower()
            if target_mode not in APPROVAL_MODES:
                self.console.print(f"  [{PALETTE['rose_danger']}]✕[/] [muted]无效策略，请使用 /mode strict | confirm | auto[/muted]")
            else:
                self.agent.approval_policy.set_mode(target_mode)  # type: ignore[arg-type]
                self.console.print(f"  [{PALETTE['aqua_ok']}]✓[/] [muted]审批策略已切换为 {target_mode}[/muted]")
            return True
        if line.startswith("/upload "):
            raw_path = line.split(maxsplit=1)[1].strip().strip('"').strip("'")
            try:
                dest = self.agent.attach_file(self.session_id, Path(raw_path))
                self.console.print(f"  [{PALETTE['aqua_ok']}]✓[/] [muted]已挂载文件 · {dest.name}[/muted]")
            except Exception as exc:
                self.console.print(f"  [{PALETTE['rose_danger']}]✕[/] [muted]挂载失败：{exc}[/muted]")
            return True

        self.console.print(f"  [{PALETTE['pink']}]○[/] [muted]未知命令：{line}（输入 /help 查看命令）[/muted]")
        return True

    async def _run_turn(self, user_text: str) -> None:
        attached_names: list[str] = []
        for fpath in extract_inline_file_mentions(user_text):
            dest = self.agent.attach_file(self.session_id, fpath)
            attached_names.append(dest.name)
        if attached_names:
            self.console.print(f"  [{PALETTE['violet']}]↗[/] [subtle]已自动挂载：{' · '.join(attached_names)}[/subtle]")

        status_spinner: Status | None = None
        live_view: Live | None = None
        stream_buf: list[str] = []

        def _stop_spinner() -> None:
            nonlocal status_spinner
            if status_spinner is not None:
                status_spinner.stop()
                status_spinner = None

        def _stop_live() -> None:
            nonlocal live_view
            if live_view is not None:
                live_view.stop()
                live_view = None

        def _render_stream_markdown() -> RenderableType:
            return Padding(Markdown("".join(stream_buf), code_theme=SYNTAX_THEME), (0, 2))

        async def on_stream_start() -> None:
            nonlocal live_view
            _stop_spinner()
            stream_buf.clear()
            self.console.print()
            self.console.print(Rule(title=f"[{PALETTE['violet']}]◆[/]", align="left", style=PALETTE["border"]))
            live_view = Live(
                _render_stream_markdown(),
                console=self.console,
                refresh_per_second=14,
                vertical_overflow="visible",
            )
            live_view.start()

        async def on_token(piece: str) -> None:
            stream_buf.append(piece)
            if live_view is not None:
                live_view.update(_render_stream_markdown())

        async def on_stream_end(_full_text: str) -> None:
            if live_view is not None:
                live_view.update(_render_stream_markdown())
            _stop_live()

        async def on_tool_approve(name: str, args: dict[str, Any], export_exists: bool) -> ApprovalDecision:
            _stop_spinner()
            _stop_live()
            return await self.handle_tool_approve(name, args, export_exists)

        async def on_confirm_step(
            title: str, summary: str, options: list[str], allow_custom: bool
        ) -> dict[str, Any]:
            _stop_spinner()
            _stop_live()
            return await self.handle_confirm_step(title, summary, options, allow_custom)

        async def on_tool_start(name: str, args: dict[str, Any]) -> None:
            nonlocal status_spinner
            _stop_live()
            _stop_spinner()
            label = _TOOL_LABELS.get(name, name)
            detail = ""
            if name == "load_skill":
                base = _SCENARIO_LABELS.get(str(args.get("skill_name", "")), str(args.get("skill_name", "")))
                ref = str(args.get("reference", "")).strip()
                detail = f"{base} · {ref}" if ref else base
            elif name == "file_parser":
                detail = str(args.get("file_path", ""))
            elif name in {"academic_search", "web_search"}:
                detail = str(args.get("query", ""))[:48]
            elif name == "textbook_search":
                pub = str(args.get("publisher", "")).strip()
                t_name = str(args.get("title", "")).strip()
                detail = f"《{t_name}》({pub})"[:48] if pub else f"《{t_name}》"[:48]
            elif name == "python_sandbox":
                detail = str(args.get("purpose", "statistics"))
            elif name in ("document_exporter", "export_defense_pptx"):
                detail = str(args.get("output_path", ""))
            suffix = f" [subtle]· {detail}[/subtle]" if detail else ""
            status_spinner = self.console.status(
                f"  [{PALETTE['blue']}]{label}[/]{suffix}",
                spinner="dots",
                spinner_style=PALETTE["violet"],
            )
            status_spinner.start()

        async def on_tool_end(name: str, res: dict[str, Any]) -> None:
            _stop_spinner()
            label = _TOOL_LABELS.get(name, name)
            if res.get("ok"):
                extra = ""
                if name == "load_skill":
                    base = _SCENARIO_LABELS.get(str(res.get("skill_name", "")), res.get("skill_name", ""))
                    ref = str(res.get("reference", "")).strip()
                    extra = f" · {base} · {ref}" if ref else f" · {base}"
                elif name == "academic_search":
                    extra = f" · 命中 {res.get('count', len(res.get('results') or []))} 篇"
                elif name == "textbook_search":
                    extra = f" · 查找到 {res.get('count', len(res.get('results') or []))} 本电子书"
                elif name == "python_sandbox":
                    files = res.get("generated_files") or []
                    extra = f" · 生成 {len(files)} 个文件" if files else " · 计算完成"
                elif name in ("document_exporter", "export_defense_pptx"):
                    extra = f" · {Path(str(res.get('output_path', ''))).name}"
                self.console.print(f"  [{PALETTE['aqua_ok']}]✓[/] [muted]{label}[/muted][subtle]{extra}[/subtle]")
            elif res.get("rejected_by_user"):
                self.console.print(f"  [{PALETTE['pink']}]○[/] [muted]{label}[/muted] [subtle]· 已跳过[/subtle]")
            else:
                self.console.print(f"  [{PALETTE['rose_danger']}]✕[/] [muted]{label}[/muted] [subtle]· {str(res.get('error', ''))[:90]}[/subtle]")

        status_spinner = self.console.status(
            f"  [{PALETTE['violet']}]思考中…[/]",
            spinner="dots",
            spinner_style=PALETTE["blue"],
        )
        status_spinner.start()
        try:
            turn = await self.agent.chat(
                user_text,
                session_id=self.session_id,
                stream=True,
                on_stream_start=on_stream_start,
                on_token=on_token,
                on_stream_end=on_stream_end,
                on_tool_approve=on_tool_approve,
                on_confirm_step=on_confirm_step,
                on_tool_start=on_tool_start,
                on_tool_end=on_tool_end,
            )
        finally:
            _stop_spinner()
            _stop_live()

        if turn.generated_files:
            self.console.print()
            lines = "\n".join(f"  [{PALETTE['blue']}]↗[/]  {p}" for p in turn.generated_files)
            self.console.print(
                Panel(
                    Text.from_markup(lines),
                    title=f"[{PALETTE['violet']}]产物已保存[/]",
                    title_align="left",
                    box=box.ROUNDED,
                    border_style=PALETTE["border"],
                    padding=(0, 1),
                )
            )

    async def run(self) -> None:
        self.render_banner()
        while True:
            try:
                user_input = (
                    await self.prompt_session.prompt_async(
                        [("", "\n"), ("class:prompt.chevron", "❯ ")],
                        bottom_toolbar=self._toolbar,
                    )
                ).strip()
            except KeyboardInterrupt:
                self.console.print("\n  [subtle]已取消输入（输入 /exit 退出）[/subtle]")
                continue
            except EOFError:
                self.console.print("\n  [muted]再见。[/muted]")
                return

            if not user_input:
                continue

            if user_input.startswith("/"):
                if not self._handle_slash_command(user_input):
                    self.console.print("  [muted]再见。[/muted]")
                    return
                continue

            try:
                await self._run_turn(user_input)
            except KeyboardInterrupt:
                self.console.print(f"\n  [{PALETTE['pink']}]○[/] [muted]已中断当前回合。[/muted]")
            except Exception as exc:
                self.console.print(f"\n  [{PALETTE['rose_danger']}]✕[/] [muted]运行出错：{exc}[/muted]")
