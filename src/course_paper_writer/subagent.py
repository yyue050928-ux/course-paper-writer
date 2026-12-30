"""Strict Read-Only Subagent Framework (literature_reader & manuscript_reviewer) (v2.2 §7.2)."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, Literal

from course_paper_writer.budget_manager import BudgetManager
from course_paper_writer.config import Settings
from course_paper_writer.prompts import PromptManager
from course_paper_writer.state import SessionState, SQLiteSessionStore
from course_paper_writer.tool_specs import get_strict_read_only_tools, wrap_untrusted_external_data
from course_paper_writer.tools import ToolRegistry
from course_paper_writer.tools.isolated_reviewer import run_isolated_review

SubagentRole = Literal["literature_reader", "manuscript_reviewer"]


@dataclass(slots=True)
class SubagentResult:
    role: SubagentRole
    ok: bool
    summary: str
    findings: list[dict[str, Any]] = field(default_factory=list)
    allowed_tools: list[str] = field(default_factory=list)
    blocked_attempts: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


class ReadOnlySubagentRunner:
    """Executes isolated read-only subagents with strict ToolSpec filtering, concurrency <= 3, and max_depth = 1 (fixes D6)."""

    def __init__(
        self,
        *,
        settings: Settings,
        prompts: PromptManager,
        store: SQLiteSessionStore,
        registry: ToolRegistry,
        budget: BudgetManager | None = None,
    ) -> None:
        self.settings = settings
        self.prompts = prompts
        self.store = store
        self.registry = registry
        self.budget = budget or BudgetManager()
        self._semaphore = asyncio.Semaphore(self.budget.max_subagent_concurrency)
        self._active_count = 0

    @property
    def allowed_read_only_tools(self) -> frozenset[str]:
        """Dynamically derived strictly from ToolSpec(writes_state=False, writes_files=False)."""
        return get_strict_read_only_tools()

    async def execute_subagent_tool(
        self,
        tool_name: str,
        args: dict[str, Any],
        state: SessionState,
    ) -> dict[str, Any]:
        """Guard every tool invocation inside a subagent so it can NEVER mutate SessionState or write files."""
        if tool_name not in self.allowed_read_only_tools:
            return {
                "ok": False,
                "subagent_blocked": True,
                "error": (
                    f"只读子代理权限红线拦截：工具 `{tool_name}` 具备状态或文件写权限，"
                    "Subagent 严禁直接修改会话账本或写文件，请将结论返回主 Agent 审定。"
                ),
            }
        # Pass a deep copy of state so even accidental in-memory mutation cannot leak back
        cloned_state = SessionState.model_validate(state.model_dump())
        res = await self.registry.execute(tool_name, args, cloned_state)
        return wrap_untrusted_external_data(f"subagent:{tool_name}", res)

    async def run_literature_reader(
        self,
        *,
        state: SessionState,
        query: str,
        depth: int = 1,
        top_k: int = 6,
    ) -> SubagentResult:
        """Isolated literature/document reader extracting verifiable quotes & page locations via strict read-only tools."""
        self.budget.check_subagent_spawn(active_count=self._active_count, depth=depth)
        async with self._semaphore:
            self._active_count += 1
            try:
                rag_res = await self.execute_subagent_tool(
                    "session_rag_search",
                    {"query": query, "top_k": top_k},
                    state,
                )
                hits = rag_res.get("hits") or []
                findings = [
                    {
                        "file_name": h.get("file_name", ""),
                        "location": h.get("location", ""),
                        "sha256": h.get("sha256", ""),
                        "excerpt": str(h.get("content") or "")[:300],
                        "score": h.get("balanced_score", h.get("score", 0)),
                    }
                    for h in hits
                ]
                summary = (
                    f"文献精读子代理在当前会话资料中定位到 {len(findings)} 条与「{query[:30]}」相关的原文证据。"
                    if findings
                    else f"文献精读子代理未在当前会话资料中检索到与「{query[:30]}」直接匹配的段落。"
                )
                return SubagentResult(
                    role="literature_reader",
                    ok=bool(rag_res.get("ok", True)),
                    summary=summary,
                    findings=findings,
                    allowed_tools=sorted(self.allowed_read_only_tools),
                    raw=rag_res,
                )
            finally:
                self._active_count = max(0, self._active_count - 1)

    async def run_manuscript_reviewer(
        self,
        *,
        state: SessionState,
        depth: int = 1,
        section_id: str = "",
        llm_client: Any | None = None,
        cli_reviewer_invoke: Any | None = None,
    ) -> SubagentResult:
        """Unified manuscript_reviewer subagent delegating to snapshot-bound isolated_reviewer."""
        self.budget.check_subagent_spawn(active_count=self._active_count, depth=depth)
        async with self._semaphore:
            self._active_count += 1
            try:
                res = await run_isolated_review(
                    state=state,
                    store=self.store,
                    prompts=self.prompts,
                    settings=self.settings,
                    section_id=section_id,
                    llm_client=llm_client,
                    cli_reviewer_invoke=cli_reviewer_invoke,
                )
                return SubagentResult(
                    role="manuscript_reviewer",
                    ok=bool(res.get("ok")),
                    summary=str(res.get("summary") or ""),
                    findings=list(res.get("issues") or []),
                    allowed_tools=sorted(self.allowed_read_only_tools),
                    raw=res,
                )
            finally:
                self._active_count = max(0, self._active_count - 1)

    async def run_parallel_literature_reads(
        self,
        *,
        state: SessionState,
        queries: list[str],
        depth: int = 1,
    ) -> list[SubagentResult]:
        """Run up to 3 concurrent read-only literature_reader subagents safely bounded by semaphore."""
        tasks = [self.run_literature_reader(state=state, query=q, depth=depth) for q in queries]
        return list(await asyncio.gather(*tasks))
