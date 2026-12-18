"""Codex-style tool execution approval policy and interactive decision models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

ApprovalMode = Literal["strict", "confirm", "auto"]
DecisionKind = Literal["approve", "approve_session", "reject"]

# Safe read/internal tools auto-approved under balanced "confirm" mode
READ_ONLY_TOOLS: frozenset[str] = frozenset(
    {
        "load_skill",
        "parse_assignment_brief",
        "file_parser",
        "profile_dataset",
        "update_session_state",
        "save_section_draft",
        "read_section_draft",
        "run_independent_review",
        "resolve_review_issue",
    }
)


@dataclass(slots=True)
class ApprovalDecision:
    decision: DecisionKind
    feedback: str = ""
    modified_args: dict[str, Any] | None = None


@dataclass(slots=True)
class ApprovalPolicy:
    """Determines whether a tool call requires interactive terminal approval."""

    mode: ApprovalMode = "confirm"
    session_allowed_tools: set[str] = field(default_factory=set)

    def set_mode(self, mode: ApprovalMode) -> None:
        if mode not in ("strict", "confirm", "auto"):
            raise ValueError(f"Unsupported approval mode: {mode}")
        self.mode = mode

    def allow_for_session(self, tool_name: str) -> None:
        self.session_allowed_tools.add(tool_name)

    def reset_session_allows(self) -> None:
        self.session_allowed_tools.clear()

    def needs_approval(
        self,
        tool_name: str,
        args: dict[str, Any],
        *,
        export_target_exists: bool = False,
    ) -> bool:
        # confirm_step has its own dedicated interactive milestone dialog
        if tool_name == "confirm_step":
            return False

        # Overwriting an existing local document ALWAYS asks unless explicitly confirmed
        if (
            tool_name in ("document_exporter", "export_defense_pptx")
            and export_target_exists
            and not args.get("overwrite_confirmed")
        ):
            return True

        if self.mode == "auto":
            return False

        if tool_name in self.session_allowed_tools:
            return False

        if self.mode == "strict":
            return tool_name != "load_skill"

        # Default "confirm" mode: auto-allow read-only/internal tools, confirm execution/network/export
        return tool_name not in READ_ONLY_TOOLS
