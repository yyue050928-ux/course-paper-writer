"""Verifiable DAG TaskGraph and 7 dynamic replanning handlers (v2.2 §6.1)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

TaskNodeStatus = Literal["pending", "in_progress", "blocked", "awaiting_confirm", "completed", "skipped", "stale"]

ReplanTrigger = Literal[
    "missing_empirical_data",
    "stat_method_inapplicable",
    "dataset_replaced",
    "research_question_changed",
    "rubric_added",
    "reference_verification_failed",
    "temporary_preview",
]


class TaskNode(BaseModel):
    task_id: str
    title: str
    goal: str
    depends_on: list[str] = Field(default_factory=list)
    required_evidence: list[str] = Field(default_factory=list)
    completion_checks: list[str] = Field(default_factory=list)
    status: TaskNodeStatus = "pending"
    section_id: str = ""
    requires_user_confirm: bool = False
    notes: str = ""


class TaskGraph(BaseModel):
    """Directed Acyclic Graph of coursework tasks with cycle checking and dynamic replanning."""

    run_id: str = ""
    goal: str = ""
    nodes: list[TaskNode] = Field(default_factory=list)
    replan_history: list[dict[str, Any]] = Field(default_factory=list)

    def validate_acyclic(self) -> None:
        by_id = {n.task_id: n for n in self.nodes}
        visiting: set[str] = set()
        visited: set[str] = set()

        def _dfs(tid: str) -> None:
            if tid in visiting:
                raise ValueError(f"任务图存在循环依赖：{tid}")
            if tid in visited:
                return
            visiting.add(tid)
            node = by_id.get(tid)
            if node is not None:
                for dep in node.depends_on:
                    if dep in by_id:
                        _dfs(dep)
            visiting.remove(tid)
            visited.add(tid)

        for n in self.nodes:
            _dfs(n.task_id)

    def get_node(self, task_id: str) -> TaskNode | None:
        return next((n for n in self.nodes if n.task_id == task_id), None)

    def ready_nodes(self) -> list[TaskNode]:
        done_ids = {n.task_id for n in self.nodes if n.status in ("completed", "skipped")}
        ready: list[TaskNode] = []
        for n in self.nodes:
            if n.status != "pending":
                continue
            if all(dep in done_ids for dep in n.depends_on):
                ready.append(n)
        return ready

    def mark_status(self, task_id: str, status: TaskNodeStatus, *, notes: str | None = None) -> TaskNode | None:
        node = self.get_node(task_id)
        if node is None:
            return None
        node.status = status
        if notes is not None:
            node.notes = notes
        return node

    def is_finished(self) -> bool:
        return bool(self.nodes) and all(n.status in ("completed", "skipped") for n in self.nodes)

    def apply_replan(
        self,
        trigger: ReplanTrigger,
        *,
        reason: str,
        affected_sections: list[str] | None = None,
        extra_detail: str = "",
    ) -> dict[str, Any]:
        """Apply one of the 7 v2.2 dynamic replanning adjustments cleanly while preserving completed work."""
        aff = [s.strip() for s in (affected_sections or []) if s.strip()]
        inserted: list[str] = []
        requires_confirm = False

        if trigger == "missing_empirical_data":
            # Defer empirical/data nodes, prioritize theory & literature, and insert data-checklist node
            for n in self.nodes:
                if any(k in n.title for k in ("数据", "实证", "实验", "绘图")) and n.status == "pending":
                    n.status = "blocked"
                    n.notes = f"暂缓：{reason}"
            nid = f"replan_data_req_{len(self.replan_history) + 1}"
            self.nodes.append(
                TaskNode(
                    task_id=nid,
                    title="生成实证数据需求清单并先行推进理论综述",
                    goal="列出缺失数据的精确字段/样本量要求，同时完成理论框架与文献综述",
                    completion_checks=["已输出结构化数据需求清单", "理论与文献章节不编造任何实测数值"],
                    notes=extra_detail or reason,
                )
            )
            inserted.append(nid)

        elif trigger == "stat_method_inapplicable":
            requires_confirm = True
            nid = f"replan_stat_method_{len(self.replan_history) + 1}"
            self.nodes.append(
                TaskNode(
                    task_id=nid,
                    title="确认替代统计分析方法",
                    goal=f"说明原方法不适用依据（{reason}），获学生确认后切换替代检验方法",
                    status="awaiting_confirm",
                    requires_user_confirm=True,
                    completion_checks=["已展示正态性/样本量检验依据", "学生已确认替代方法"],
                    notes=extra_detail,
                )
            )
            inserted.append(nid)

        elif trigger == "dataset_replaced":
            # Mark downstream stat/figure/draft/review/ppt nodes stale and insert targeted refresh
            for n in self.nodes:
                if n.status == "completed" and (
                    (aff and n.section_id in aff)
                    or any(k in n.title for k in ("数据", "统计", "图", "实证", "结论", "审校", "PPT", "交付"))
                ):
                    n.status = "stale"
                    n.notes = f"上游数据已更换：{reason}"
            nid = f"replan_reprofile_{len(self.replan_history) + 1}"
            self.nodes.append(
                TaskNode(
                    task_id=nid,
                    title="重新剖析新版数据集并定向刷新受影响内容",
                    goal="重新执行 profile_dataset、更新受影响图表与正文数值并重跑独立审校",
                    completion_checks=["新版数据 SHA-256 已剖析", "受影响章节数值与 PPT 已同步"],
                    notes=extra_detail or reason,
                )
            )
            inserted.append(nid)

        elif trigger == "research_question_changed":
            requires_confirm = True
            nid = f"replan_rq_{len(self.replan_history) + 1}"
            self.nodes.append(
                TaskNode(
                    task_id=nid,
                    title="重审大纲与研究方法框架",
                    goal=f"围绕新研究问题重审章节大纲与方法匹配度：{reason}",
                    status="awaiting_confirm",
                    requires_user_confirm=True,
                    completion_checks=["学生确认新版研究问题与大纲调整"],
                    notes=extra_detail,
                )
            )
            inserted.append(nid)

        elif trigger == "rubric_added":
            nid = f"replan_rubric_{len(self.replan_history) + 1}"
            self.nodes.append(
                TaskNode(
                    task_id=nid,
                    title="补录新增评分要求并定位受影响章节",
                    goal=f"按来源优先级入库新要求，补充映射章节（{', '.join(aff) or '待定位'}）的证据覆盖",
                    completion_checks=["新评分点已入库并标记 requirement_level", "对应章节已补齐证据指针"],
                    notes=extra_detail or reason,
                )
            )
            inserted.append(nid)

        elif trigger == "reference_verification_failed":
            nid = f"replan_ref_alt_{len(self.replan_history) + 1}"
            self.nodes.append(
                TaskNode(
                    task_id=nid,
                    title="核查替代权威文献或调整对应论断",
                    goal=f"针对核验失败文献寻找权威替代源，或经学生确认后调整论断边界：{reason}",
                    completion_checks=["未核验/矛盾文献已替换或移除", "引用编号闭环通过"],
                    notes=extra_detail,
                )
            )
            inserted.append(nid)

        elif trigger == "temporary_preview":
            # Non-disruptive side branch: never disturb existing main-line nodes
            nid = f"replan_preview_{len(self.replan_history) + 1}"
            self.nodes.append(
                TaskNode(
                    task_id=nid,
                    title="导出草稿排版预览（不扰乱主线进度）",
                    goal="使用 delivery_level='draft_preview' 快速导出当前排版预览",
                    completion_checks=["草稿预览文件已生成", "主线交付状态未变更"],
                    notes=extra_detail or reason,
                )
            )
            inserted.append(nid)

        self.validate_acyclic()
        record = {
            "trigger": trigger,
            "reason": reason,
            "affected_sections": aff,
            "inserted_tasks": inserted,
            "requires_user_confirm": requires_confirm,
        }
        self.replan_history.append(record)
        return record
