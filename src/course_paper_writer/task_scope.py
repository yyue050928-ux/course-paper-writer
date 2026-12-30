"""TaskScope execution enforcement, five-level authority hierarchy, Definition of Done, and Autonomy Policy."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

TaskScopeMode = Literal[
    "full_workflow",
    "review_only",
    "polish_sections",
    "format_only",
    "preview_only",
]

# Server-owned authorization / audit fields that the LLM must NEVER set directly via tool arguments (D7)
SERVER_ONLY_TOOL_ARG_FIELDS: frozenset[str] = frozenset(
    {
        "overwrite_confirmed",
        "discipline_confirmed_by",
        "override_token",
    }
)

# Autonomy policy matrix shared by Planner, ToolSpec, Guardrails, and Approval (v2.2 §6.2)
AUTONOMY_DECISION_MATRIX: dict[str, dict[str, str]] = {
    "retry_search_keywords": {"level": "auto", "label": "搜索无结果后更换关键词/补充检索源"},
    "transient_tool_retry": {"level": "auto", "label": "工具临时失败退避重试或切换备用源"},
    "fix_reference_format": {"level": "auto_logged", "label": "修正文末参考文献编号与纯格式对齐"},
    "fix_typos_punctuation": {"level": "configurable_auto", "label": "修改纯错别字与标点符号"},
    "adjust_outline_structure": {"level": "plan_visible", "label": "调整章节结构/增删小节大纲"},
    "change_statistical_method": {"level": "require_confirm", "label": "改变统计分析方法"},
    "change_research_question": {"level": "require_confirm", "label": "更换研究问题或核心框架"},
    "drop_outliers_or_filter_data": {"level": "require_confirm", "label": "删除异常样本或改变数据筛选口径"},
    "rewrite_core_conclusion": {"level": "require_confirm", "label": "改写核心研究结论"},
    "relax_mandatory_requirement": {"level": "forbid_autonomous", "label": "放宽教师硬性要求"},
}


class DefinitionOfDone(BaseModel):
    """Explicit task completion contract preventing scope creep and post-completion spinning."""

    goal: str = ""
    scope: TaskScopeMode = "full_workflow"
    target_sections: list[str] = Field(default_factory=list)
    required_outputs: list[str] = Field(default_factory=list)
    forbidden_actions: list[str] = Field(default_factory=list)
    completion_checks: list[str] = Field(default_factory=list)


class PinnedConstraint(BaseModel):
    constraint_id: str
    text: str
    kind: Literal["forbid", "goal", "locked_block", "requirement"] = "forbid"
    source: Literal["user", "system"] = "user"


class TaskScope(BaseModel):
    """Execution-layer constraint enforced across REST API, ToolRegistry, CLI, and MCP."""

    mode: TaskScopeMode = "full_workflow"
    allowed_sections: list[str] = Field(default_factory=list)
    allowed_tools: list[str] | None = None
    forbidden_tools: list[str] = Field(default_factory=list)
    auto_accept_low_risk_edits: bool = False
    definition_of_done: DefinitionOfDone | None = None
    pinned_constraints: list[PinnedConstraint] = Field(default_factory=list)

    @classmethod
    def for_mode(
        cls,
        mode: TaskScopeMode,
        *,
        goal: str = "",
        target_sections: list[str] | None = None,
    ) -> "TaskScope":
        secs = [s.strip() for s in (target_sections or []) if s.strip()]
        if mode == "review_only":
            return cls(
                mode="review_only",
                allowed_sections=secs,
                forbidden_tools=[
                    "save_section_draft",
                    "resolve_review_issue",
                    "document_exporter",
                    "export_defense_pptx",
                ],
                definition_of_done=DefinitionOfDone(
                    goal=goal or "仅审查当前文稿并输出带原文定位的审查报告",
                    scope="review_only",
                    target_sections=secs,
                    required_outputs=["review_report"],
                    forbidden_actions=["modify_manuscript", "commit_references", "write_memory", "final_export"],
                    completion_checks=[
                        "审查报告已生成",
                        "问题具备原文定位与依据",
                        "正式正文与参考文献账本未发生变化",
                    ],
                ),
                pinned_constraints=[
                    PinnedConstraint(
                        constraint_id="scope_review_only",
                        text="仅审查模式：严禁修改正式正文、大纲、正式参考文献账本或执行正式导出。",
                        kind="forbid",
                    )
                ],
            )
        if mode == "polish_sections":
            return cls(
                mode="polish_sections",
                allowed_sections=secs,
                forbidden_tools=["python_sandbox", "export_defense_pptx"],
                definition_of_done=DefinitionOfDone(
                    goal=goal or f"润色指定章节（{', '.join(secs) or '指定章'}）并展示修订对比",
                    scope="polish_sections",
                    target_sections=secs,
                    required_outputs=["candidate_revision_diff"],
                    forbidden_actions=["modify_other_sections", "recompute_statistics"],
                    completion_checks=["目标章节候选修订稿已生成", "非目标章节未改动"],
                ),
            )
        if mode == "format_only":
            return cls(
                mode="format_only",
                allowed_sections=secs,
                forbidden_tools=["python_sandbox"],
                definition_of_done=DefinitionOfDone(
                    goal=goal or "仅调整格式、引用规范与排版，不改动正文数值与核心结论",
                    scope="format_only",
                    target_sections=secs,
                    required_outputs=["formatted_output"],
                    forbidden_actions=["modify_numbers", "modify_conclusions"],
                    completion_checks=["格式规范已对齐", "正文核心数值与结论未变"],
                ),
            )
        if mode == "preview_only":
            return cls(
                mode="preview_only",
                allowed_sections=secs,
                definition_of_done=DefinitionOfDone(
                    goal=goal or "导出草稿预览文件查看排版效果",
                    scope="preview_only",
                    target_sections=secs,
                    required_outputs=["draft_preview_file"],
                    forbidden_actions=["overwrite_final_delivery", "mark_delivered"],
                    completion_checks=["草稿预览文件已生成", "未修改正式交付状态"],
                ),
            )
        return cls(
            mode="full_workflow",
            allowed_sections=secs,
            definition_of_done=DefinitionOfDone(
                goal=goal or "完成完整学术论文写作、独立审校与四步正式交付",
                scope="full_workflow",
                target_sections=secs,
                required_outputs=["verified_manuscript", "delivery_package"],
                completion_checks=["全部必选评分点已覆盖", "独立审校无未决关键阻塞", "四步正式交付验收通过"],
            ),
        )


def strip_server_only_args(
    tool_name: str,
    args: dict[str, Any],
    *,
    allow_trusted_server_fields: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """Strip unauthorized server-owned fields if the model tried to self-assert them (D7)."""
    if allow_trusted_server_fields:
        return dict(args), []
    cleaned = dict(args)
    stripped: list[str] = []
    for key in list(cleaned.keys()):
        if key in SERVER_ONLY_TOOL_ARG_FIELDS:
            cleaned.pop(key, None)
            stripped.append(key)
    if tool_name == "update_session_state":
        if "audit_gates" in cleaned:
            cleaned.pop("audit_gates", None)
            stripped.append("audit_gates")
        pm = cleaned.get("project_meta")
        if isinstance(pm, dict):
            pm_copy = dict(pm)
            for restricted in ("discipline_confirmed", "discipline_confirmed_by"):
                if restricted in pm_copy:
                    pm_copy.pop(restricted, None)
                    stripped.append(f"project_meta.{restricted}")
            cleaned["project_meta"] = pm_copy
    return cleaned, stripped


def enforce_task_scope(
    scope: TaskScope | None,
    *,
    tool_name: str,
    args: dict[str, Any],
    phase: Literal["execute", "commit"] = "execute",
    locked_blocks: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Enforce Level-1 PinnedConstraints and Level-2 TaskScope BEFORE tool execution or commit.

    Returns an error payload dict when blocked, or None when permitted.
    """
    if scope is None:
        return None

    # Explicit tool allow/forbid checks
    if tool_name in scope.forbidden_tools:
        return {
            "ok": False,
            "scope_blocked": True,
            "task_scope": scope.mode,
            "error": (
                f"TaskScope 权限拦截：当前处于 `{scope.mode}` 任务模式，禁止执行工具 `{tool_name}`。"
                "如需修改正文或导出，请先请示学生切换任务范围。"
            ),
        }
    if scope.allowed_tools is not None and tool_name not in scope.allowed_tools:
        return {
            "ok": False,
            "scope_blocked": True,
            "task_scope": scope.mode,
            "error": f"TaskScope 权限拦截：工具 `{tool_name}` 不在当前任务允许清单内。",
        }

    if scope.mode == "review_only":
        if phase == "commit" and tool_name in ("academic_search", "textbook_search", "verify_references"):
            return {
                "ok": False,
                "scope_blocked": True,
                "task_scope": "review_only",
                "error": (
                    f"TaskScope 权限拦截：仅审查模式允许 `{tool_name}` 执行只读检索（compute），"
                    "但严禁写入正式参考文献账本（commit）。"
                ),
            }
        if tool_name == "update_session_state":
            mutating_keys = {
                "outline_sections",
                "stage",
                "project_meta",
                "rubric_items",
                "assignment_brief",
            }
            if any(k in args for k in mutating_keys):
                return {
                    "ok": False,
                    "scope_blocked": True,
                    "task_scope": "review_only",
                    "error": "TaskScope 权限拦截：仅审查模式严禁修改大纲、阶段、项目元信息或评分标准。",
                }
        if tool_name in ("save_section_draft", "resolve_review_issue", "document_exporter", "export_defense_pptx"):
            return {
                "ok": False,
                "scope_blocked": True,
                "task_scope": "review_only",
                "error": f"TaskScope 权限拦截：仅审查模式严禁调用写操作工具 `{tool_name}`。",
            }

    if scope.mode == "polish_sections":
        if tool_name == "save_section_draft":
            sid = str(args.get("section_id") or "").strip()
            if scope.allowed_sections and sid not in scope.allowed_sections:
                return {
                    "ok": False,
                    "scope_blocked": True,
                    "task_scope": "polish_sections",
                    "error": (
                        f"TaskScope 权限拦截：当前仅授权润色章节 {scope.allowed_sections}，"
                        f"禁止跨章节修改 `{sid}`。"
                    ),
                }

    if scope.mode == "preview_only":
        if tool_name in ("document_exporter", "export_defense_pptx"):
            level = str(args.get("delivery_level") or "draft_preview").strip()
            if level != "draft_preview":
                return {
                    "ok": False,
                    "scope_blocked": True,
                    "task_scope": "preview_only",
                    "error": "TaskScope 权限拦截：仅看排版模式只允许 `delivery_level='draft_preview'`，禁止正式交付或覆盖正式文件。",
                }
        if tool_name == "update_session_state" and args.get("stage") == "delivered":
            return {
                "ok": False,
                "scope_blocked": True,
                "task_scope": "preview_only",
                "error": "TaskScope 权限拦截：仅看排版模式禁止将状态变更为 `delivered`。",
            }

    # Check locked paragraph blocks when attempting to overwrite section drafts
    if tool_name == "save_section_draft" and locked_blocks:
        sid = str(args.get("section_id") or "").strip()
        new_content = str(args.get("content_md") or "")
        for blk in locked_blocks:
            if str(blk.get("section_id") or "").strip() != sid:
                continue
            locked_text = str(blk.get("text") or "").strip()
            if locked_text and locked_text not in new_content:
                return {
                    "ok": False,
                    "scope_blocked": True,
                    "locked_block_id": blk.get("block_id"),
                    "error": (
                        f"段落锁定拦截：章节 `{sid}` 的锁定段落 `{blk.get('block_id', '')}` 被尝试修改或删除。"
                        "请完整保留已锁定段落原文，或请学生先解锁。"
                    ),
                }

    return None


def infer_task_scope_from_message(user_message: str, current_scope: TaskScope | None = None) -> TaskScope:
    """Heuristically detect explicit user scope restrictions such as '只审查不要改稿' or '先看排版'."""
    text = (user_message or "").strip()
    low = text.lower()
    if any(
        kw in text
        for kw in ("只审查", "只审校", "仅审查", "不要改稿", "别改正文", "只给意见不修改", "不要修改正文")
    ) or "review only" in low:
        return TaskScope.for_mode("review_only", goal=text[:120])
    if any(kw in text for kw in ("只看排版", "先看排版", "草稿预览", "先导出预览")):
        return TaskScope.for_mode("preview_only", goal=text[:120])
    if any(kw in text for kw in ("只调格式", "仅调格式", "只改格式", "不要动数据")):
        return TaskScope.for_mode("format_only", goal=text[:120])
    if current_scope is not None:
        return current_scope
    return TaskScope.for_mode("full_workflow", goal=text[:120])
