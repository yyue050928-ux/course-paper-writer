"""CLI entrypoint for Course Paper Writer (Codex-style interactive terminal agent)."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from course_paper_writer.agent import CourseworkAgent
from course_paper_writer.approval import ApprovalMode, ApprovalPolicy
from course_paper_writer.config import Settings
from course_paper_writer.tui import CodexTerminalUI


def _build_offline_demo_client() -> Any:
    """Scripted offline streaming client so users can preview the Codex UX without an API key."""

    class _DemoCompletions:
        def __init__(self) -> None:
            self.round = 0

        async def create(self, **kwargs: Any) -> Any:
            self.round += 1

            async def _stream_chunks(chunks: list[Any]) -> Any:
                for ch in chunks:
                    await asyncio.sleep(0.015)
                    yield ch

            def _text_chunk(tok: str) -> Any:
                return SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content=tok, tool_calls=None))]
                )

            def _tool_chunk(idx: int, cid: str, name: str, args_str: str) -> Any:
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
                return _stream_chunks(
                    [
                        _tool_chunk(0, "demo_1", "load_skill", '{"skill_name": "lab_report"}'),
                        _tool_chunk(
                            1,
                            "demo_2",
                            "python_sandbox",
                            json.dumps(
                                {
                                    "purpose": "uncertainty",
                                    "code": (
                                        "import math, numpy as np\n"
                                        "t = np.array([89.72, 89.84, 89.68, 89.80])\n"
                                        "T = t / 50.0\n"
                                        "T_mean = T.mean()\n"
                                        "u_A = np.sqrt(np.sum((T - T_mean)**2) / (len(T)*(len(T)-1)))\n"
                                        "g = 4 * math.pi**2 * 0.800 / (T_mean**2)\n"
                                        "print(f'T_mean={T_mean:.4f} s, u_A={u_A:.5f} s, g={g:.3f} m/s^2')\n"
                                    ),
                                },
                                ensure_ascii=False,
                            ),
                        ),
                    ]
                )

            if self.round == 2:
                return _stream_chunks(
                    [
                        _tool_chunk(
                            0,
                            "demo_3",
                            "confirm_step",
                            json.dumps(
                                {
                                    "step_title": "确认《大学物理》实验报告大纲与下一步",
                                    "summary": (
                                        "已完成 4 组真实数据的精确计算（`g = 9.800 m/s²`），并预留第 5 组占位符。\n\n"
                                        "- 第 1–3 节：实验目的、单摆原理公式推导、仪器清单\n"
                                        "- 第 4–5 节：原始数据与不确定度计算、系统/随机误差机理剖析\n"
                                        "- 第 6 节：思考题与实验总结"
                                    ),
                                    "options": [
                                        "确认大纲，先输出数据处理与误差分析正文",
                                        "补充生成 Matplotlib 周期波动图",
                                        "调整章节结构（输入具体意见）",
                                    ],
                                },
                                ensure_ascii=False,
                            ),
                        )
                    ]
                )

            # Stream final Markdown reply token by token
            reply = (
                "### 离线演示模式 · 交互流程已完成\n\n"
                "刚刚你已经体验了完整的 **Codex 风格交互闭环**：\n"
                "1. **自动场景路由**：按需加载 `lab_report` 专项技能；\n"
                "2. **工具执行审批**：运行 `python_sandbox` 前弹出语法高亮代码预览与 `[y/a/n]` 审批门禁；\n"
                "3. **里程碑步骤确认**：通过 `confirm_step` 卡片由你拍板后再推进下一章；\n"
                "4. **实时流式渲染**：Markdown 标题、列表与代码块实时流式呈现。\n\n"
                "> 在 `.env` 中填入你的 `LLM_API_KEY` 后，直接运行 `course-paper-writer` 即可连接真实模型开始写作。"
            )
            chunks = [_text_chunk(reply[i : i + 6]) for i in range(0, len(reply), 6)]
            self.round = 0
            return _stream_chunks(chunks)

    return SimpleNamespace(chat=SimpleNamespace(completions=_DemoCompletions()))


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
    parser.add_argument(
        "--demo",
        action="store_true",
        help="启动离线交互演示模式（无需 API Key，体验实时流式对话、Python 审批与里程碑步骤确认）",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    settings = Settings.from_env()
    if args.model:
        settings.llm_model = args.model

    policy = ApprovalPolicy(mode=args.mode)  # type: ignore[arg-type]
    client = _build_offline_demo_client() if args.demo else None
    agent = CourseworkAgent(settings=settings, client=client, approval_policy=policy)

    state = agent.store.get_or_create_state(args.resume)
    for fp in args.file:
        agent.attach_file(state.session_id, Path(fp))

    ui = CodexTerminalUI(agent, session_id=state.session_id, demo_mode=args.demo)
    asyncio.run(ui.run())


if __name__ == "__main__":
    main()
