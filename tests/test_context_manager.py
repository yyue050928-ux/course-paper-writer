"""Phase 1 unit tests for ContextManager (v2.2 §2.3 acceptance criteria)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from course_paper_writer.config import Settings
from course_paper_writer.context_manager import (
    ContextBudgetExceeded,
    ContextManager,
    sanitize_and_group_messages,
)
from course_paper_writer.task_scope import PinnedConstraint
from course_paper_writer.tool_specs import filter_openai_tools_for_stage


def _make_sample_tools() -> list[dict]:
    root = Path(__file__).resolve().parents[1]
    raw = json.loads((root / "schemas" / "tools.json").read_text(encoding="utf-8"))
    return [
        {"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["parameters"]}}
        for t in raw["tools"]
    ]


def test_context_manager_120_messages_protocol_safety_and_16k_window(tmp_path: Path) -> None:
    cm = ContextManager(db_path=tmp_path / "cm.db", reserved_output_tokens=2048)
    tools = _make_sample_tools()

    # Build 120 messages including orphan tool, dangling tool_calls, duplicate tool_call_id, and 50KB tool output
    history: list[dict] = [
        {"role": "tool", "tool_call_id": "orphan_0", "content": "orphan should be dropped"},
        {
            "role": "assistant",
            "content": "中断前说的话",
            "tool_calls": [{"id": "dangling_1", "type": "function", "function": {"name": "web_search", "arguments": "{}"}}],
        },
    ]
    for i in range(40):
        tc_id = f"tc_{i}"
        history.append({"role": "user", "content": f"第 {i} 轮讨论：请核实课程论文第 {i % 5 + 1} 章数据与方法。"})
        history.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"id": tc_id, "type": "function", "function": {"name": "file_parser", "arguments": "{}"}}],
            }
        )
        big_content = ("A" * 52000) if i == 5 else json.dumps({"ok": True, "summary": f"解析结果 {i}", "body": "内容" * 80}, ensure_ascii=False)
        history.append({"role": "tool", "tool_call_id": tc_id, "content": big_content})
        if i == 3:
            # Duplicate tool_call_id must be deduplicated
            history.append({"role": "tool", "tool_call_id": tc_id, "content": "duplicate reply"})

    assert len(history) >= 120
    pinned = [
        PinnedConstraint(
            constraint_id="p_no_edit",
            text="用户绝对禁令：只审查第三章不要改动任何正式正文！",
            kind="forbid",
        )
    ]

    prepared = asyncio.run(
        cm.prepare_context(
            session_id="cm_16k",
            system_prompt="你是课程论文写作助手。",
            history=history,
            all_openai_tools=tools,
            stage="intake",
            model_name="small-16k-model",
            context_window_override=16_000,
            pinned_constraints=pinned,
        )
    )

    assert prepared.estimated_total_tokens <= 16_000
    assert prepared.masked_tool_outputs >= 1
    assert prepared.compacted_groups >= 1
    assert "用户绝对禁令：只审查第三章不要改动任何正式正文！" in prepared.messages[0]["content"]

    # Dynamic stage mounting: intake excludes document_exporter & export_defense_pptx
    mounted_names = {t["function"]["name"] for t in prepared.tools}
    assert "document_exporter" not in mounted_names
    assert "export_defense_pptx" not in mounted_names

    # Verify zero OpenAI protocol errors (no orphan tool, every assistant tool_call has matching tool reply)
    msgs = prepared.messages[1:]
    idx = 0
    while idx < len(msgs):
        m = msgs[idx]
        assert m["role"] != "tool", f"Orphan tool message found at {idx}"
        if m["role"] == "assistant" and m.get("tool_calls"):
            expected_ids = [tc["id"] for tc in m["tool_calls"]]
            got_ids = []
            idx += 1
            while idx < len(msgs) and msgs[idx]["role"] == "tool":
                got_ids.append(msgs[idx]["tool_call_id"])
                idx += 1
            assert got_ids == expected_ids
            continue
        idx += 1

    # Verify traceable compaction record persisted in SQLite
    records = cm.compaction_store.list_compactions("cm_16k")  # type: ignore[union-attr]
    assert len(records) >= 1
    assert len(records[0]["source_msg_ids"]) >= 1


def test_context_budget_exceeded_never_silently_drops_pinned_constraints(tmp_path: Path) -> None:
    cm = ContextManager(db_path=tmp_path / "cm_tiny.db", reserved_output_tokens=1024)
    tools = _make_sample_tools()
    with pytest.raises(ContextBudgetExceeded):
        asyncio.run(
            cm.prepare_context(
                session_id="tiny",
                system_prompt="超长系统规范" * 2000,
                history=[{"role": "user", "content": "请帮我写论文"}],
                all_openai_tools=tools,
                stage="intake",
                context_window_override=2000,
                pinned_constraints=[PinnedConstraint(constraint_id="c1", text="严禁改稿", kind="forbid")],
            )
        )


def test_dynamic_stage_tool_filtering_reduces_schema_footprint() -> None:
    tools = _make_sample_tools()
    full_chars = len(json.dumps(tools, ensure_ascii=False))
    intake_tools = filter_openai_tools_for_stage(tools, stage="intake")
    intake_chars = len(json.dumps(intake_tools, ensure_ascii=False))
    assert len(intake_tools) < len(tools)
    assert intake_chars < full_chars
