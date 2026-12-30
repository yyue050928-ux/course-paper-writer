"""Context window governance, protocol-safe atomic message grouping, and two-level compaction (v2.2 §2)."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterator

from course_paper_writer.task_scope import PinnedConstraint
from course_paper_writer.tool_specs import filter_openai_tools_for_stage

try:
    import tiktoken  # type: ignore[import-not-found]
except Exception:  # pragma: no cover
    tiktoken = None

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")

# Model context window heuristics (tokens)
MODEL_CONTEXT_WINDOWS: tuple[tuple[str, int], ...] = (
    ("gemini-2.5", 1_000_000),
    ("gemini-2.0", 1_000_000),
    ("gemini-1.5", 1_000_000),
    ("claude-3", 200_000),
    ("claude-4", 200_000),
    ("gpt-4o", 128_000),
    ("gpt-4.1", 128_000),
    ("gpt-5", 200_000),
    ("o1", 128_000),
    ("o3", 200_000),
    ("deepseek", 64_000),
    ("qwen-long", 128_000),
    ("qwen", 32_000),
    ("doubao", 128_000),
    ("glm-4", 128_000),
    ("moonshot-v1-8k", 8_192),
    ("moonshot-v1-32k", 32_768),
    ("moonshot-v1-128k", 128_000),
    ("kimi", 128_000),
)


class ContextBudgetExceeded(RuntimeError):
    """Raised when even after tool contraction and compaction the minimum context cannot fit."""

    def __init__(self, message: str, *, estimated_tokens: int, window_tokens: int) -> None:
        super().__init__(message)
        self.estimated_tokens = estimated_tokens
        self.window_tokens = window_tokens


def get_model_context_window(model_name: str, configured_override: int | None = None) -> int:
    if configured_override and configured_override > 0:
        return int(configured_override)
    low = (model_name or "").strip().lower()
    for prefix, win in MODEL_CONTEXT_WINDOWS:
        if prefix in low:
            return win
    # Conservative fallback (never blindly assume 128K for unknown local models)
    return 32_768


def estimate_tokens(payload: Any) -> int:
    """Zero-dependency deterministic token estimator (optional tiktoken when available)."""
    if payload is None:
        return 0
    if isinstance(payload, str):
        text = payload
    else:
        try:
            text = json.dumps(payload, ensure_ascii=False)
        except Exception:
            text = str(payload)
    if not text:
        return 0
    if tiktoken is not None:
        try:
            enc = tiktoken.get_encoding("cl100k_base")
            return len(enc.encode(text)) + (12 if not isinstance(payload, str) else 0)
        except Exception:
            pass
    cjk_count = len(_CJK_RE.findall(text))
    non_cjk_count = max(0, len(text) - cjk_count)
    base = int(cjk_count * 1.6 + non_cjk_count * 0.35)
    overhead = 12 if not isinstance(payload, str) else 0
    return max(1, base + overhead)


@dataclass(slots=True)
class MessageGroup:
    """Atomic conversation unit that cannot be split across assistant(tool_calls) and matching tool results."""

    group_id: str
    messages: list[dict[str, Any]]
    msg_ids: list[int] = field(default_factory=list)
    masked: bool = False

    def estimate_tokens(self) -> int:
        return sum(estimate_tokens(m) for m in self.messages)


@dataclass(slots=True)
class PreparedContext:
    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]]
    estimated_total_tokens: int
    context_window: int
    reserved_output_tokens: int
    compacted_groups: int = 0
    masked_tool_outputs: int = 0
    compaction_summary_used: bool = False
    compact_tools_activated: bool = False


def sanitize_and_group_messages(
    raw_messages: list[dict[str, Any]],
    *,
    raw_msg_ids: list[int] | None = None,
) -> list[MessageGroup]:
    """Bi-directional OpenAI tool-call protocol sanitization and atomic MessageGroup packing.

    Guarantees:
    1. No orphan `tool` messages without a preceding matching `assistant(tool_calls)`.
    2. No dangling `assistant(tool_calls)` missing a `tool` response (fills synthetic error response
       or strips dangling calls when no tool replies exist).
    3. Deduplicates duplicate `tool_call_id` replies within the same assistant turn.
    """
    n = len(raw_messages)
    ids = raw_msg_ids if (raw_msg_ids and len(raw_msg_ids) == n) else list(range(1, n + 1))

    groups: list[MessageGroup] = []
    i = 0
    while i < n:
        msg = dict(raw_messages[i])
        role = str(msg.get("role") or "")
        mid = ids[i]

        if role == "tool":
            # Orphan tool message with no preceding assistant(tool_calls): drop safely
            i += 1
            continue

        if role == "assistant" and isinstance(msg.get("tool_calls"), list) and msg["tool_calls"]:
            declared_calls: list[dict[str, Any]] = []
            seen_call_ids: set[str] = set()
            for idx_c, tc in enumerate(msg["tool_calls"]):
                if not isinstance(tc, dict):
                    continue
                tc_id = str(tc.get("id") or f"call_{mid}_{idx_c}").strip()
                if tc_id in seen_call_ids:
                    continue
                seen_call_ids.add(tc_id)
                declared_calls.append({**tc, "id": tc_id})

            # Collect immediately following tool responses belonging to this assistant turn
            j = i + 1
            matched_tools: dict[str, tuple[int, dict[str, Any]]] = {}
            while j < n and str(raw_messages[j].get("role") or "") == "tool":
                tmsg = dict(raw_messages[j])
                tc_id = str(tmsg.get("tool_call_id") or "").strip()
                if tc_id in seen_call_ids and tc_id not in matched_tools:
                    matched_tools[tc_id] = (ids[j], tmsg)
                # Unknown or duplicate tool_call_id is discarded
                j += 1

            if not declared_calls:
                msg.pop("tool_calls", None)
                if msg.get("content"):
                    groups.append(MessageGroup(group_id=f"g_{mid}", messages=[msg], msg_ids=[mid]))
                i = j
                continue

            if not matched_tools:
                # Dangling interrupted assistant tool_calls with zero responses:
                # strip tool_calls if assistant had text, otherwise drop broken partial turn
                if msg.get("content"):
                    clean_asst = {"role": "assistant", "content": msg["content"]}
                    groups.append(MessageGroup(group_id=f"g_{mid}", messages=[clean_asst], msg_ids=[mid]))
                i = j
                continue

            # Keep exact tool_calls order and synthesize missing interrupted tool responses if partial
            ordered_msgs = [{**msg, "tool_calls": declared_calls}]
            ordered_ids = [mid]
            for tc in declared_calls:
                tc_id = tc["id"]
                if tc_id in matched_tools:
                    tid, tmsg = matched_tools[tc_id]
                    ordered_msgs.append(tmsg)
                    ordered_ids.append(tid)
                else:
                    ordered_msgs.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc_id,
                            "content": json.dumps(
                                {
                                    "ok": False,
                                    "interrupted": True,
                                    "error": "上次执行在该工具返回前异常中断，未记录返回结果。",
                                },
                                ensure_ascii=False,
                            ),
                        }
                    )
                    ordered_ids.append(-mid)

            groups.append(MessageGroup(group_id=f"g_{mid}", messages=ordered_msgs, msg_ids=ordered_ids))
            i = j
            continue

        # Standard user / assistant / system message
        groups.append(MessageGroup(group_id=f"g_{mid}", messages=[msg], msg_ids=[mid]))
        i += 1

    return groups


def _fold_tool_content(content: str, *, msg_id: int, tool_call_id: str, max_chars: int = 320) -> str:
    """Fold an oversized or older tool observation into a structured pointer referencing SQLite history."""
    text = str(content or "")
    try:
        parsed = json.loads(text)
    except Exception:
        parsed = None

    if isinstance(parsed, dict):
        ok_flag = parsed.get("ok")
        keys = [k for k in parsed.keys() if not str(k).startswith("_")][:8]
        preview = ""
        for field_name in ("summary", "error", "warning", "output_path", "file_name", "engine"):
            if parsed.get(field_name):
                preview = str(parsed[field_name])[:140]
                break
        if not preview:
            preview = text[:160]
        folded = {
            "_folded_observation": True,
            "source_msg_id": msg_id,
            "tool_call_id": tool_call_id,
            "ok": ok_flag,
            "keys": keys,
            "original_chars": len(text),
            "preview": preview,
            "hint": f"原文已保存在历史消息 #{msg_id} 中，如需核对细节可按需重新读取。",
        }
        return json.dumps(folded, ensure_ascii=False)

    snippet = text[:max_chars].replace("\n", " ")
    return (
        f"[已折叠长工具输出 | source_msg_id={msg_id} | orig_chars={len(text)}] "
        f"{snippet}..."
    )


def _deterministic_compact_summary(groups: list[MessageGroup], max_chars: int = 1200) -> str:
    """Zero-dependency fallback compaction summary when no LLM summarizer callback is supplied."""
    lines: list[str] = ["【早期对话滚动摘要（可按 source_msg_ids 回溯原文）】"]
    for g in groups:
        for m in g.messages:
            role = m.get("role", "")
            if role == "user":
                txt = re.sub(r"\s+", " ", str(m.get("content") or "")).strip()
                if txt:
                    lines.append(f"- 学生：{txt[:140]}")
            elif role == "assistant":
                tcs = m.get("tool_calls") or []
                if tcs:
                    names = [str((tc.get("function") or {}).get("name") or "") for tc in tcs]
                    lines.append(f"- 助手调用工具：{', '.join(n for n in names if n)}")
                txt = re.sub(r"\s+", " ", str(m.get("content") or "")).strip()
                if txt:
                    lines.append(f"- 助手：{txt[:140]}")
    joined = "\n".join(lines)
    if len(joined) > max_chars:
        return joined[: max_chars - 24] + "\n…（更多细节见历史消息表）"
    return joined


class CompactionStore:
    """Persists traceable rolling compaction records in SQLite `session_compactions`."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("PRAGMA journal_mode = WAL")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS session_compactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    covered_from_msg_id INTEGER NOT NULL,
                    covered_until_msg_id INTEGER NOT NULL,
                    source_msg_ids_json TEXT NOT NULL,
                    summary_text TEXT NOT NULL,
                    token_estimate INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_compactions_session
                    ON session_compactions(session_id, id DESC);
                """
            )

    def save_compaction(
        self,
        *,
        session_id: str,
        source_msg_ids: list[int],
        summary_text: str,
    ) -> dict[str, Any]:
        valid_ids = [int(x) for x in source_msg_ids if int(x) > 0]
        from_id = min(valid_ids) if valid_ids else 0
        until_id = max(valid_ids) if valid_ids else 0
        tok = estimate_tokens(summary_text)
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO session_compactions (
                    session_id, covered_from_msg_id, covered_until_msg_id,
                    source_msg_ids_json, summary_text, token_estimate, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    from_id,
                    until_id,
                    json.dumps(valid_ids),
                    summary_text,
                    tok,
                    now,
                ),
            )
        return {
            "session_id": session_id,
            "covered_from_msg_id": from_id,
            "covered_until_msg_id": until_id,
            "source_msg_ids": valid_ids,
            "summary_text": summary_text,
            "token_estimate": tok,
            "created_at": now,
        }

    def list_compactions(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, covered_from_msg_id, covered_until_msg_id,
                       source_msg_ids_json, summary_text, token_estimate, created_at
                FROM session_compactions
                WHERE session_id = ?
                ORDER BY id ASC
                """,
                (session_id,),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            out.append(
                {
                    "id": r["id"],
                    "covered_from_msg_id": r["covered_from_msg_id"],
                    "covered_until_msg_id": r["covered_until_msg_id"],
                    "source_msg_ids": json.loads(r["source_msg_ids_json"] or "[]"),
                    "summary_text": r["summary_text"],
                    "token_estimate": r["token_estimate"],
                    "created_at": r["created_at"],
                }
            )
        return out


class ContextManager:
    """Budget-driven context governance with PinnedConstraints, dynamic tools, masking, and rolling compaction."""

    def __init__(
        self,
        *,
        db_path: Path | None = None,
        reserved_output_tokens: int = 4096,
        single_tool_max_chars: int = 4000,
        min_recent_groups: int = 2,
    ) -> None:
        self.reserved_output_tokens = reserved_output_tokens
        self.single_tool_max_chars = single_tool_max_chars
        self.min_recent_groups = max(2, min_recent_groups)
        self.compaction_store = CompactionStore(db_path) if db_path is not None else None

    @staticmethod
    def format_pinned_constraints(
        constraints: list[PinnedConstraint] | None = None,
        locked_blocks: list[dict[str, Any]] | None = None,
    ) -> str:
        lines: list[str] = []
        for c in constraints or []:
            lines.append(f"- [{c.kind}] {c.text}")
        for blk in locked_blocks or []:
            sid = blk.get("section_id", "")
            bid = blk.get("block_id", "")
            snippet = str(blk.get("text") or "")[:60].replace("\n", " ")
            lines.append(f"- [locked_block:{sid}/{bid}] 禁止修改已锁定段落：「{snippet}…」")
        if not lines:
            return ""
        return (
            "<pinned_constraints immutable=\"true\">\n"
            "以下用户禁令、任务边界与已锁定段落永不压缩，必须严格遵守：\n"
            + "\n".join(lines)
            + "\n</pinned_constraints>"
        )

    async def prepare_context(
        self,
        *,
        session_id: str,
        system_prompt: str,
        history: list[dict[str, Any]],
        all_openai_tools: list[dict[str, Any]],
        stage: str,
        scenario: str | None = None,
        model_name: str = "deepseek-chat",
        context_window_override: int | None = None,
        pinned_constraints: list[PinnedConstraint] | None = None,
        locked_blocks: list[dict[str, Any]] | None = None,
        allowed_tool_names: frozenset[str] | None = None,
        forbidden_tool_names: frozenset[str] | None = None,
        msg_ids: list[int] | None = None,
        summarizer: Callable[[list[MessageGroup]], Awaitable[str]] | None = None,
    ) -> PreparedContext:
        window = get_model_context_window(model_name, context_window_override)
        reserved = min(self.reserved_output_tokens, max(512, window // 4))

        pinned_block = self.format_pinned_constraints(pinned_constraints, locked_blocks)
        effective_system = f"{system_prompt}\n\n{pinned_block}".strip() if pinned_block else system_prompt

        active_tools = filter_openai_tools_for_stage(
            all_openai_tools,
            stage=stage,
            scenario=scenario,
            allowed_names=allowed_tool_names,
            forbidden_names=forbidden_tool_names,
            compact_mode=False,
        )

        fixed_tokens = estimate_tokens({"role": "system", "content": effective_system}) + estimate_tokens(active_tools) + reserved
        compact_tools_activated = False
        if fixed_tokens >= int(window * 0.85):
            active_tools = filter_openai_tools_for_stage(
                all_openai_tools,
                stage=stage,
                scenario=scenario,
                allowed_names=allowed_tool_names,
                forbidden_names=forbidden_tool_names,
                compact_mode=True,
            )
            compact_tools_activated = True
            fixed_tokens = estimate_tokens({"role": "system", "content": effective_system}) + estimate_tokens(active_tools) + reserved

        available_history_budget = window - fixed_tokens
        groups = sanitize_and_group_messages(history, raw_msg_ids=msg_ids)

        if available_history_budget <= 256:
            raise ContextBudgetExceeded(
                f"当前模型上下文窗口（{window} tokens）无法同时容纳系统规范、置顶约束与最小对话上下文（固定占用 {fixed_tokens} tokens）。"
                "建议切换更大上下文窗口的模型，或分步处理超长材料。",
                estimated_tokens=fixed_tokens,
                window_tokens=window,
            )

        masked_count = 0
        single_budget_cap = max(300, int(available_history_budget * 0.20))

        # Step 1: Immediate folding of oversized single tool outputs (>4000 chars or >20% budget)
        for g in groups:
            for idx_m, m in enumerate(g.messages):
                if m.get("role") == "tool":
                    raw_c = str(m.get("content") or "")
                    if len(raw_c) > self.single_tool_max_chars or estimate_tokens(raw_c) > single_budget_cap:
                        mid = g.msg_ids[idx_m] if idx_m < len(g.msg_ids) else 0
                        g.messages[idx_m] = {
                            **m,
                            "content": _fold_tool_content(
                                raw_c,
                                msg_id=mid,
                                tool_call_id=str(m.get("tool_call_id") or ""),
                            ),
                        }
                        g.masked = True
                        masked_count += 1

        def _history_tokens(gs: list[MessageGroup], summary_msg: dict[str, Any] | None = None) -> int:
            base = sum(g.estimate_tokens() for g in gs)
            if summary_msg is not None:
                base += estimate_tokens(summary_msg)
            return base

        # Step 2: Level 1 Observation Masking on older groups (protecting at least min_recent_groups)
        soft_threshold = int(available_history_budget * 0.75)
        if _history_tokens(groups) > soft_threshold and len(groups) > self.min_recent_groups:
            for g in groups[: -self.min_recent_groups]:
                if g.masked:
                    continue
                changed = False
                for idx_m, m in enumerate(g.messages):
                    if m.get("role") == "tool":
                        raw_c = str(m.get("content") or "")
                        if len(raw_c) > 260 and "_folded_observation" not in raw_c:
                            mid = g.msg_ids[idx_m] if idx_m < len(g.msg_ids) else 0
                            g.messages[idx_m] = {
                                **m,
                                "content": _fold_tool_content(
                                    raw_c,
                                    msg_id=mid,
                                    tool_call_id=str(m.get("tool_call_id") or ""),
                                ),
                            }
                            changed = True
                            masked_count += 1
                if changed:
                    g.masked = True
                if _history_tokens(groups) <= soft_threshold:
                    break

        # Step 3: Level 2 Traceable Rolling Compaction when still above soft threshold
        compacted_groups = 0
        summary_msg: dict[str, Any] | None = None
        kept_groups = list(groups)
        if _history_tokens(kept_groups) > soft_threshold and len(kept_groups) > self.min_recent_groups:
            to_compact: list[MessageGroup] = []
            while len(kept_groups) > self.min_recent_groups and _history_tokens(kept_groups) > soft_threshold:
                to_compact.append(kept_groups.pop(0))
            if to_compact:
                compacted_groups = len(to_compact)
                if summarizer is not None:
                    try:
                        summary_text = await summarizer(to_compact)
                    except Exception:
                        summary_text = _deterministic_compact_summary(to_compact)
                else:
                    summary_text = _deterministic_compact_summary(to_compact)
                src_ids = [mid for g in to_compact for mid in g.msg_ids if mid > 0]
                if self.compaction_store is not None:
                    self.compaction_store.save_compaction(
                        session_id=session_id,
                        source_msg_ids=src_ids,
                        summary_text=summary_text,
                    )
                summary_msg = {
                    "role": "user",
                    "content": (
                        f"<rolling_compaction covered_msg_ids=\"{src_ids[:10]}{'...' if len(src_ids) > 10 else ''}\">\n"
                        f"{summary_text}\n</rolling_compaction>"
                    ),
                }

        # Step 4: Hard window check — shrink tools if not yet shrunk, or raise explicit ContextBudgetExceeded
        final_hist_tokens = _history_tokens(kept_groups, summary_msg)
        total_est = fixed_tokens + final_hist_tokens
        if total_est > window and not compact_tools_activated:
            active_tools = filter_openai_tools_for_stage(
                all_openai_tools,
                stage=stage,
                scenario=scenario,
                allowed_names=allowed_tool_names,
                forbidden_names=forbidden_tool_names,
                compact_mode=True,
            )
            compact_tools_activated = True
            fixed_tokens = estimate_tokens({"role": "system", "content": effective_system}) + estimate_tokens(active_tools) + reserved
            total_est = fixed_tokens + final_hist_tokens

        if total_est > window and summary_msg is not None:
            # Trim compaction summary (never pinned_constraints or kept user instructions)
            allowed_summary_chars = max(200, int((window - fixed_tokens - _history_tokens(kept_groups)) * 0.5))
            if allowed_summary_chars < len(summary_msg["content"]):
                summary_msg["content"] = summary_msg["content"][:allowed_summary_chars] + "\n</rolling_compaction>"
                total_est = fixed_tokens + _history_tokens(kept_groups, summary_msg)

        if total_est > window:
            raise ContextBudgetExceeded(
                f"上下文预算超限：当前最小必要上下文估算 {total_est} tokens，超过模型窗口 {window} tokens（含 {reserved} 输出预留）。"
                "系统已拒绝静默删除你的要求与置顶禁令，请切换更大窗口模型或将超长文本拆分处理。",
                estimated_tokens=total_est,
                window_tokens=window,
            )

        out_messages: list[dict[str, Any]] = [{"role": "system", "content": effective_system}]
        if summary_msg is not None:
            out_messages.append(summary_msg)
        for g in kept_groups:
            out_messages.extend(g.messages)

        return PreparedContext(
            messages=out_messages,
            tools=active_tools,
            estimated_total_tokens=total_est,
            context_window=window,
            reserved_output_tokens=reserved,
            compacted_groups=compacted_groups,
            masked_tool_outputs=masked_count,
            compaction_summary_used=summary_msg is not None,
            compact_tools_activated=compact_tools_activated,
        )
