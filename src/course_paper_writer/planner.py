"""Complexity-adaptive Planner, Definition of Done evaluator, and Autonomy Policy checks (v2.2 §6.1-6.2)."""

from __future__ import annotations

from typing import Any, Literal

from course_paper_writer.state import SessionState
from course_paper_writer.task_graph import TaskGraph, TaskNode
from course_paper_writer.task_scope import AUTONOMY_DECISION_MATRIX, DefinitionOfDone, TaskScope

ComplexityMode = Literal["direct", "planned_dag"]


def assess_task_complexity(user_message: str, state: SessionState, scope: TaskScope | None = None) -> ComplexityMode:
    """Route simple Q&A / formula lookups / single-paragraph polish to direct loop; complex workflows to DAG."""
    if scope is not None and scope.mode in ("preview_only", "format_only"):
        return "direct"
    text = (user_message or "").strip()
    if len(text) <= 45 and any(k in text for k in ("公式", "什么是", "解释一下", "查一下", "润色这段", "翻译")):
        return "direct"
    if state.assignment_brief is not None or len(state.outline_sections) >= 2 or len(state.rubric_items) >= 2:
        return "planned_dag"
    if any(k in text for k in ("整篇", "完整", "课设", "实证", "论文", "答辩", "全流程", "大纲", "分章", "审校")):
        return "planned_dag"
    return "direct"


def build_initial_task_graph(
    *,
    run_id: str,
    goal: str,
    state: SessionState,
    scope: TaskScope,
) -> TaskGraph:
    """Generate a verifiable DAG TaskGraph tailored to TaskScope, stage, and current ledger state."""
    nodes: list[TaskNode] = []

    if scope.mode == "review_only":
        nodes = [
            TaskNode(
                task_id="t_review_read",
                title="核对当前草稿、数据口径与评分标准",
                goal="只读检查目标章节正文、引用与统计口径",
                completion_checks=["已核对正文与证据来源"],
            ),
            TaskNode(
                task_id="t_review_report",
                title="输出带原文定位的独立审查报告",
                goal="运行独立审校并输出可执行修改意见，严禁改动正式正文",
                depends_on=["t_review_read"],
                completion_checks=["审查报告已生成", "正式正文与参考文献账本未发生变化"],
            ),
        ]
    elif scope.mode == "polish_sections":
        targets = scope.allowed_sections or ["target"]
        nodes = [
            TaskNode(
                task_id="t_polish_read",
                title=f"读取目标章节（{', '.join(targets)}）并识别锁定段落",
                goal="加载目标章节草稿与锁定段落保护列表",
                completion_checks=["目标章节原文与锁定段落已加载"],
            ),
            TaskNode(
                task_id="t_polish_candidate",
                title="生成候选修订稿与逐段 Diff",
                goal="在不直接覆盖正式草稿前提下产出候选修订稿并高亮关键变更",
                depends_on=["t_polish_read"],
                completion_checks=["候选修订稿已生成", "非目标章节未改动"],
            ),
        ]
    elif scope.mode == "preview_only":
        nodes = [
            TaskNode(
                task_id="t_preview_export",
                title="生成草稿排版预览文件",
                goal="调用草稿预览级别导出供学生检查版式",
                completion_checks=["草稿预览文件已生成", "正式交付状态未变更"],
            )
        ]
    else:
        # Full academic workflow DAG
        nodes.append(
            TaskNode(
                task_id="t_intake",
                title="解析任务书与确认学科大类",
                goal="解析课程任务书/评分标准并由学生确认学科大类与必选要求",
                status="completed" if state.project_meta.discipline_confirmed else "pending",
                completion_checks=["discipline_confirmed_by == 'user'", "必选评分点已入库"],
            )
        )
        nodes.append(
            TaskNode(
                task_id="t_grounding",
                title="资料检索、数据剖析与证据建库",
                goal="完成权威文献检索/核验及全部上传数据集的统计剖析",
                depends_on=["t_intake"],
                status="completed" if state.stage in ("outline_review", "drafting", "auditing", "delivered") else "pending",
                completion_checks=["上传数据已剖析且哈希一致", "核心文献已核验"],
            )
        )
        nodes.append(
            TaskNode(
                task_id="t_outline",
                title="确定章节大纲与评分点映射",
                goal="建立章节大纲并与全部 mandatory 评分点双向绑定",
                depends_on=["t_grounding"],
                status="completed" if bool(state.outline_sections) else "pending",
                completion_checks=["outline_sections 非空", "必选评分点已映射章节"],
            )
        )
        draft_deps = ["t_outline"]
        if state.outline_sections:
            saved_ids = {d.section_id for d in state.draft_sections}
            sec_task_ids: list[str] = []
            for sec in state.outline_sections:
                tid = f"t_draft_{sec.section_id}"
                sec_task_ids.append(tid)
                nodes.append(
                    TaskNode(
                        task_id=tid,
                        title=f"撰写并保存章节：{sec.title}",
                        goal=f"完成章节 {sec.section_id} 正文并落实关联评分点 {sec.rubric_ids}",
                        depends_on=draft_deps,
                        section_id=sec.section_id,
                        status="completed" if sec.section_id in saved_ids else "pending",
                        completion_checks=[f"章节 {sec.section_id} 草稿已保存且无未说明占位符"],
                    )
                )
            audit_deps = sec_task_ids
        else:
            nodes.append(
                TaskNode(
                    task_id="t_drafting",
                    title="分章撰写并保存正文草稿",
                    goal="按大纲分章持久化正文并绑定论断与证据",
                    depends_on=draft_deps,
                    status="completed" if bool(state.draft_sections) else "pending",
                    completion_checks=["全部大纲章节已落盘"],
                )
            )
            audit_deps = ["t_drafting"]

        nodes.append(
            TaskNode(
                task_id="t_audit",
                title="冻结快照与独立盲审复核",
                goal="生成 ManuscriptSnapshot 并运行 API/LocalCLI 独立审校消除关键阻塞",
                depends_on=audit_deps,
                status="completed" if state.stage == "delivered" else "pending",
                completion_checks=["G3 有效独立审校通过", "G4 无未决关键阻塞"],
            )
        )
        nodes.append(
            TaskNode(
                task_id="t_deliver",
                title="四步正式交付与交付物验收",
                goal="导出前检查 -> 暂存候选 -> 实际文件验收(G5/G9) -> 二次核验发布",
                depends_on=["t_audit"],
                status="completed" if state.stage == "delivered" else "pending",
                completion_checks=["G1-G9 适用项全部通过或合法豁免", "delivery_runs 已记录 published"],
            )
        )

    graph = TaskGraph(run_id=run_id, goal=goal, nodes=nodes)
    graph.validate_acyclic()
    return graph


def evaluate_definition_of_done(
    dod: DefinitionOfDone | None,
    *,
    state: SessionState,
    tool_events: list[dict[str, Any]],
    generated_files: list[str],
    initial_draft_versions: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Check whether the task's Definition of Done is satisfied so the agent stops cleanly without spinning."""
    if dod is None:
        return {"satisfied": False, "reasons": ["未声明显式完成契约"], "checks": []}

    checks: list[dict[str, Any]] = []
    tool_names = [str(e.get("tool") or "") for e in tool_events if (e.get("result") or {}).get("ok")]

    if dod.scope == "review_only":
        ran_review = "run_independent_review" in tool_names
        current_vers = {d.section_id: d.version for d in state.draft_sections}
        unchanged = initial_draft_versions is None or current_vers == initial_draft_versions
        checks.append({"check": "审查报告已生成", "passed": ran_review})
        checks.append({"check": "正式正文未发生变化", "passed": unchanged})
        satisfied = ran_review and unchanged
        return {"satisfied": satisfied, "scope": dod.scope, "checks": checks}

    if dod.scope == "preview_only":
        exported_preview = any(
            e.get("tool") == "document_exporter"
            and (e.get("result") or {}).get("ok")
            and (e.get("result") or {}).get("delivery_level") == "draft_preview"
            for e in tool_events
        )
        not_delivered = state.stage != "delivered"
        checks.append({"check": "草稿预览文件已生成", "passed": exported_preview})
        checks.append({"check": "未修改正式交付状态", "passed": not_delivered})
        return {"satisfied": exported_preview and not_delivered, "scope": dod.scope, "checks": checks}

    if dod.scope == "polish_sections":
        produced_candidate = any(
            e.get("tool") in ("manage_candidate_revision", "save_section_draft")
            and (e.get("result") or {}).get("ok")
            for e in tool_events
        )
        checks.append({"check": "目标章节修订稿已生成", "passed": produced_candidate})
        return {"satisfied": produced_candidate, "scope": dod.scope, "checks": checks}

    # full_workflow
    delivered = state.stage == "delivered" and bool(state.latest_delivery_id)
    checks.append({"check": "四步正式交付已完成", "passed": delivered})
    return {"satisfied": delivered, "scope": dod.scope, "checks": checks}


def check_autonomy_decision(decision_key: str) -> dict[str, Any]:
    """Query the shared Autonomy Policy matrix to decide auto-execution vs user confirmation."""
    entry = AUTONOMY_DECISION_MATRIX.get(
        decision_key,
        {"level": "require_confirm", "label": decision_key},
    )
    level = entry["level"]
    return {
        "decision_key": decision_key,
        "level": level,
        "label": entry["label"],
        "auto_allowed": level in ("auto", "auto_logged", "configurable_auto"),
        "requires_confirmation": level in ("require_confirm", "forbid_autonomous"),
        "forbid_autonomous": level == "forbid_autonomous",
    }
