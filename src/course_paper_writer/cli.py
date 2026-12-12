"""CLI entrypoint for Course Paper Writer (Codex-style interactive terminal agent)."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from course_paper_writer.agent import CourseworkAgent
from course_paper_writer.approval import ApprovalPolicy
from course_paper_writer.config import Settings
from course_paper_writer.tui import CodexTerminalUI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="course-paper-writer",
        description="Codex-style interactive CLI agent for undergraduate term papers, lab reports, and course design.",
    )
    parser.add_argument(
        "-m",
        "--mode",
        choices=["strict", "confirm", "auto"],
        default="confirm",
        help="工具执行审批模式：strict（逐步确认）/ confirm（默认，计算/检索/导出确认）/ auto（自动，覆盖文件仍确认）",
    )
    parser.add_argument("-r", "--resume", default=None, help="恢复指定 session_id 的历史会话")
    parser.add_argument("--model", default=None, help="覆盖 .env 中的 LLM_MODEL")
    parser.add_argument(
        "-f",
        "--file",
        action="append",
        default=[],
        help="启动时预挂载本地课程文件（可重复传入多次）",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    settings = Settings.from_env()
    if args.model:
        settings.llm_model = args.model

    policy = ApprovalPolicy(mode=args.mode)  # type: ignore[arg-type]
    agent = CourseworkAgent(settings=settings, client=None, approval_policy=policy)

    state = agent.store.get_or_create_state(args.resume)
    for fp in args.file:
        agent.attach_file(state.session_id, Path(fp))

    ui = CodexTerminalUI(agent, session_id=state.session_id)
    asyncio.run(ui.run())


if __name__ == "__main__":
    main()
