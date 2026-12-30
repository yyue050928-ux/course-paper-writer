"""Generic 5-class No-Progress Detector & Loop Circuit Breaker (v2.2 §6.3)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Literal

StallKind = Literal[
    "repeated_tool_args",
    "zero_new_evidence_search",
    "stalled_review_revision",
    "stage_ping_pong",
    "repeated_known_question",
]


@dataclass(slots=True)
class StallSignal:
    kind: StallKind
    message: str
    recommendation: str
    should_pause: bool = True
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "stalled": True,
            "kind": self.kind,
            "message": self.message,
            "recommendation": self.recommendation,
            "should_pause": self.should_pause,
            "details": self.details,
        }


class ProgressTracker:
    """Detects all 5 classes of unproductive agent loops without inflating max_tool_steps."""

    def __init__(
        self,
        *,
        repeat_arg_limit: int = 2,
        empty_search_limit: int = 3,
        revision_no_gain_limit: int = 2,
    ) -> None:
        self.repeat_arg_limit = repeat_arg_limit
        self.empty_search_limit = empty_search_limit
        self.revision_no_gain_limit = revision_no_gain_limit

        self._tool_call_hashes: list[str] = []
        self._consecutive_zero_new_searches: int = 0
        self._section_review_counts: dict[str, list[int]] = {}
        self._stage_history: list[str] = []
        self._asked_topics: list[str] = []

    @staticmethod
    def _hash_call(tool_name: str, args: dict[str, Any]) -> str:
        raw = json.dumps({"t": tool_name, "a": args}, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]

    def record_tool_call(
        self,
        tool_name: str,
        args: dict[str, Any],
        result: dict[str, Any],
        *,
        new_evidence_count: int | None = None,
    ) -> StallSignal | None:
        # 1. Repeated identical tool + args hash
        h = self._hash_call(tool_name, args)
        self._tool_call_hashes.append(h)
        if len(self._tool_call_hashes) >= self.repeat_arg_limit + 1:
            tail = self._tool_call_hashes[-(self.repeat_arg_limit + 1) :]
            if len(set(tail)) == 1:
                return StallSignal(
                    kind="repeated_tool_args",
                    message=f"无进展熔断：工具 `{tool_name}` 使用完全相同的参数已连续重复调用 {len(tail)} 次。",
                    recommendation="停止重复调用，改换检索词/策略或向学生说明当前阻塞。",
                    details={"tool": tool_name, "repeats": len(tail)},
                )

        # 2. Consecutive searches yielding zero new evidence
        if tool_name in ("academic_search", "textbook_search", "web_search", "session_rag_search"):
            if new_evidence_count is None:
                items = result.get("results") or result.get("hits") or []
                new_evidence_count = len(items) if isinstance(items, list) else 0
            if new_evidence_count <= 0:
                self._consecutive_zero_new_searches += 1
            else:
                self._consecutive_zero_new_searches = 0
            if self._consecutive_zero_new_searches >= self.empty_search_limit:
                return StallSignal(
                    kind="zero_new_evidence_search",
                    message=f"无进展熔断：连续 {self._consecutive_zero_new_searches} 次检索均未获得任何新增有效证据。",
                    recommendation="切换更宽泛的中英文关键词、请求学生补充原始资料，或暂停等待确认。",
                    details={"consecutive_empty": self._consecutive_zero_new_searches},
                )

        return None

    def record_section_revision_review(self, section_id: str, open_issue_count: int) -> StallSignal | None:
        # 3. Same section modified >= 2 times with zero reduction in open review issues
        hist = self._section_review_counts.setdefault(section_id, [])
        hist.append(int(open_issue_count))
        if len(hist) >= self.revision_no_gain_limit + 1:
            recent = hist[-(self.revision_no_gain_limit + 1) :]
            if recent[-1] >= recent[0] and recent[-1] > 0:
                return StallSignal(
                    kind="stalled_review_revision",
                    message=f"无进展熔断：章节 `{section_id}` 连续修订 {self.revision_no_gain_limit} 轮后审校问题数未下降（{recent}）。",
                    recommendation="停止自动循环修稿，向学生精准汇报剩余问题并交由学生拍板或提供补充材料。",
                    details={"section_id": section_id, "issue_counts": recent},
                )
        return None

    def record_stage_transition(self, stage: str) -> StallSignal | None:
        # 4. Stage ping-pong (A -> B -> A -> B)
        if self._stage_history and self._stage_history[-1] == stage:
            return None
        self._stage_history.append(stage)
        if len(self._stage_history) >= 4:
            a, b, c, d = self._stage_history[-4:]
            if a == c and b == d and a != b:
                return StallSignal(
                    kind="stage_ping_pong",
                    message=f"无进展熔断：检测到工作流在 `{a}` 与 `{b}` 阶段之间来回乒乓切换。",
                    recommendation="锁定当前阶段先解决前置阻塞门禁，再推进下一阶段。",
                    details={"sequence": [a, b, c, d]},
                )
        return None

    def check_repeated_known_question(
        self,
        question_text: str,
        *,
        known_facts: dict[str, Any],
    ) -> StallSignal | None:
        # 5. Repeatedly asking questions whose answers are already confirmed in SessionState
        q = (question_text or "").strip()
        if not q:
            return None
        repeated_topic = ""
        if known_facts.get("discipline_confirmed") and any(k in q for k in ("学科大类", "属于哪个学科", "什么学科")):
            repeated_topic = "discipline"
        elif known_facts.get("title") and any(k in q for k in ("题目是什么", "论文题目", "确定题目")):
            repeated_topic = "title"
        if repeated_topic:
            self._asked_topics.append(repeated_topic)
            if self._asked_topics.count(repeated_topic) >= 2:
                return StallSignal(
                    kind="repeated_known_question",
                    message=f"无进展熔断：系统重复向学生追问账本中已确认的信息（{repeated_topic}）。",
                    recommendation="直接读取 <session_state> 已确认字段继续推进，不要重复提问。",
                    details={"topic": repeated_topic},
                )
        return None
