"""Two-stage parallel compute / ordered serial commit tool executor (fixes D2)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from course_paper_writer.state import SessionState
from course_paper_writer.task_scope import TaskScope, enforce_task_scope
from course_paper_writer.tool_specs import get_tool_spec


@dataclass(slots=True)
class ParallelToolInvocation:
    call_id: str
    tool_name: str
    args: dict[str, Any]
    original_index: int


def partition_parallel_compute_batch(
    invocations: list[ParallelToolInvocation],
) -> tuple[list[ParallelToolInvocation], list[ParallelToolInvocation]]:
    """Split a turn's tool calls into parallel-compute-eligible vs strictly serial calls."""
    par: list[ParallelToolInvocation] = []
    ser: list[ParallelToolInvocation] = []
    for inv in invocations:
        spec = get_tool_spec(inv.tool_name)
        if spec.parallel_compute:
            par.append(inv)
        else:
            ser.append(inv)
    return par, ser


async def execute_two_stage_parallel_batch(
    invocations: list[ParallelToolInvocation],
    *,
    compute_fn: Callable[[ParallelToolInvocation], Awaitable[dict[str, Any]]],
    commit_fn: Callable[[ParallelToolInvocation, dict[str, Any], SessionState], dict[str, Any]],
    state: SessionState,
    task_scope: TaskScope | None = None,
    max_concurrency: int = 4,
) -> list[tuple[ParallelToolInvocation, dict[str, Any]]]:
    """Stage 1: side-effect-free parallel compute(); Stage 2: deterministic ordered serial commit().

    Guarantees deterministic reference numbering and zero state races regardless of network arrival order.
    """
    sem = asyncio.Semaphore(max(1, max_concurrency))

    async def _run_compute(inv: ParallelToolInvocation) -> tuple[int, dict[str, Any]]:
        async with sem:
            try:
                raw = await compute_fn(inv)
            except Exception as exc:
                raw = {"ok": False, "error": f"并行检索/计算异常：{exc}"}
            return inv.original_index, raw

    computed_pairs = await asyncio.gather(*(_run_compute(inv) for inv in invocations))
    computed_by_idx = dict(computed_pairs)

    # Stage 2: strictly ordered serial commit following original tool_calls order
    ordered_invs = sorted(invocations, key=lambda x: x.original_index)
    final_results: list[tuple[ParallelToolInvocation, dict[str, Any]]] = []
    for inv in ordered_invs:
        raw_res = computed_by_idx[inv.original_index]
        if not raw_res.get("ok"):
            final_results.append((inv, raw_res))
            continue
        commit_block = enforce_task_scope(
            task_scope,
            tool_name=inv.tool_name,
            args=inv.args,
            phase="commit",
        )
        if commit_block is not None:
            patched = dict(raw_res)
            patched["commit_skipped_by_scope"] = True
            patched["scope_notice"] = commit_block["error"]
            final_results.append((inv, patched))
            continue
        committed = commit_fn(inv, raw_res, state)
        final_results.append((inv, committed))
    return final_results


def build_batch_approval_card(
    pending_calls: list[ParallelToolInvocation],
) -> dict[str, Any]:
    """Merge multiple approval-requiring parallel search/network calls into a single batch approval payload."""
    return {
        "kind": "batch_tool_approve",
        "count": len(pending_calls),
        "tools": [
            {"call_id": c.call_id, "tool": c.tool_name, "args": c.args}
            for c in pending_calls
        ],
        "summary": f"本轮将并行执行 {len(pending_calls)} 项检索/核验操作（计算并行、账本按序写入）。",
    }
