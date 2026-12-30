"""Agent Execution Orchestrator combining Planner, TaskGraph, ProgressTracker, BudgetManager, and Resumable Runs (v2.2 §6)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from course_paper_writer.budget_manager import BudgetManager
from course_paper_writer.planner import (
    assess_task_complexity,
    build_initial_task_graph,
    evaluate_definition_of_done,
)
from course_paper_writer.progress_tracker import ProgressTracker, StallSignal
from course_paper_writer.session_runtime import SessionRuntimeStore
from course_paper_writer.state import SessionState, SQLiteSessionStore
from course_paper_writer.task_graph import ReplanTrigger, TaskGraph, TaskNode
from course_paper_writer.task_scope import TaskScope, infer_task_scope_from_message


class AgentOrchestrator:
    """Persists DAG task plans, tracks Definition of Done, handles dynamic replans, and resumes runs across restarts."""

    def __init__(self, db_path: Path) -> None:
        self.store = SQLiteSessionStore(db_path)
        self.runtime = SessionRuntimeStore(db_path)

    def start_run(
        self,
        *,
        state: SessionState,
        user_id: str,
        user_message: str,
        task_scope: TaskScope | None = None,
        budget: BudgetManager | None = None,
    ) -> dict[str, Any]:
        scope = task_scope or infer_task_scope_from_message(user_message, state.task_scope)
        complexity = assess_task_complexity(user_message, state, scope)
        bm = budget or BudgetManager()
        run_rec = self.runtime.create_run(
            session_id=state.session_id,
            user_id=user_id,
            goal=user_message[:200],
            task_scope=scope.model_dump(),
            base_state_revision=state.state_revision,
            remaining_budget=bm.to_dict(),
            status="running",
        )
        run_id = run_rec["run_id"]

        graph: TaskGraph | None = None
        if complexity == "planned_dag":
            graph = build_initial_task_graph(
                run_id=run_id,
                goal=user_message[:200],
                state=state,
                scope=scope,
            )
            self.runtime.save_run_tasks(
                run_id=run_id,
                session_id=state.session_id,
                tasks=[n.model_dump() for n in graph.nodes],
                trigger_reason="initial_plan",
            )
            ready = graph.ready_nodes()
            if ready:
                self.runtime.update_run(run_id, current_task_id=ready[0].task_id)

        return {
            "run_id": run_id,
            "complexity": complexity,
            "task_scope": scope,
            "graph": graph,
            "budget": bm,
            "tracker": ProgressTracker(),
        }

    def replan_run(
        self,
        *,
        run_id: str,
        session_id: str,
        trigger: ReplanTrigger,
        reason: str,
        affected_sections: list[str] | None = None,
        extra_detail: str = "",
    ) -> dict[str, Any]:
        raw_tasks = self.runtime.list_run_tasks(run_id)
        graph = TaskGraph(
            run_id=run_id,
            nodes=[TaskNode.model_validate(t) for t in raw_tasks],
        )
        rec = graph.apply_replan(
            trigger,
            reason=reason,
            affected_sections=affected_sections,
            extra_detail=extra_detail,
        )
        rev_num = self.runtime.save_run_tasks(
            run_id=run_id,
            session_id=session_id,
            tasks=[n.model_dump() for n in graph.nodes],
            trigger_reason=f"{trigger}: {reason}",
        )
        if rec["requires_user_confirm"]:
            self.runtime.update_run(
                run_id,
                status="awaiting_approval",
                pause_reason=f"动态重规划需学生确认：{reason}",
            )
        return {
            "ok": True,
            "revision_num": rev_num,
            "replan": rec,
            "tasks": [n.model_dump() for n in graph.nodes],
        }

    def pause_run(self, run_id: str, *, reason: str, budget: BudgetManager | None = None) -> dict[str, Any] | None:
        return self.runtime.update_run(
            run_id,
            status="paused",
            pause_reason=reason,
            remaining_budget=budget.to_dict() if budget else None,
        )

    def resume_run(
        self,
        run_id: str,
        *,
        addendum: str = "",
    ) -> dict[str, Any]:
        """Restore a paused / awaiting_approval / outcome_uncertain run with its task graph and remaining budget."""
        rec = self.runtime.get_run(run_id)
        if rec is None:
            raise KeyError(f"未找到运行记录 `{run_id}`。")
        updated = self.runtime.update_run(
            run_id,
            status="running",
            pause_reason="",
            addendum=addendum or None,
        )
        raw_tasks = self.runtime.list_run_tasks(run_id)
        graph = TaskGraph(run_id=run_id, goal=rec["goal"], nodes=[TaskNode.model_validate(t) for t in raw_tasks])
        budget = BudgetManager.from_dict(rec.get("remaining_budget") or {})
        scope = TaskScope.model_validate(rec["task_scope"]) if rec.get("task_scope") else TaskScope()
        return {
            "run": updated,
            "graph": graph,
            "ready_tasks": [n.model_dump() for n in graph.ready_nodes()],
            "budget": budget,
            "task_scope": scope,
        }

    def check_completion(
        self,
        *,
        scope: TaskScope,
        state: SessionState,
        tool_events: list[dict[str, Any]],
        generated_files: list[str],
        initial_draft_versions: dict[str, int] | None = None,
        stall: StallSignal | None = None,
    ) -> dict[str, Any]:
        if stall is not None and stall.should_pause:
            return {"should_stop": True, "reason": "stall_circuit_breaker", "stall": stall.to_dict()}
        dod_eval = evaluate_definition_of_done(
            scope.definition_of_done,
            state=state,
            tool_events=tool_events,
            generated_files=generated_files,
            initial_draft_versions=initial_draft_versions,
        )
        if dod_eval["satisfied"]:
            return {"should_stop": True, "reason": "definition_of_done_satisfied", "dod": dod_eval}
        return {"should_stop": False, "dod": dod_eval}
