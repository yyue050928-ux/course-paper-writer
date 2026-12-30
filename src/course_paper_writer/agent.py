"""Core async streaming + step-confirmation agent loop built on the OpenAI-compatible SDK (v2.2)."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from course_paper_writer.approval import ApprovalDecision, ApprovalPolicy
from course_paper_writer.config import Settings
from course_paper_writer.context_manager import ContextBudgetExceeded, ContextManager, PreparedContext
from course_paper_writer.profile_store import ProfileStore
from course_paper_writer.prompts import PromptManager
from course_paper_writer.session_runtime import (
    SessionFileService,
    SessionLockManager,
    SessionRuntimeStore,
    StateConflictError,
)
from course_paper_writer.state import SessionState, SQLiteSessionStore
from course_paper_writer.task_scope import (
    TaskScope,
    enforce_task_scope,
    infer_task_scope_from_message,
    strip_server_only_args,
)
from course_paper_writer.telemetry import (
    TelemetryStore,
    TokenUsage,
    call_llm_single_retry,
    extract_usage_from_response,
)
from course_paper_writer.tool_specs import get_tool_spec
from course_paper_writer.tools import ToolRegistry

StreamStartHook = Callable[[], Awaitable[None]]
TokenHook = Callable[[str], Awaitable[None]]
StreamEndHook = Callable[[str], Awaitable[None]]
ToolApproveHook = Callable[[str, dict[str, Any], bool], Awaitable[ApprovalDecision]]
ConfirmStepHook = Callable[[str, str, list[str], bool], Awaitable[dict[str, Any]]]
ToolStartHook = Callable[[str, dict[str, Any]], Awaitable[None]]
ToolEndHook = Callable[[str, dict[str, Any]], Awaitable[None]]

_INLINE_FILE_RE = re.compile(r'@(?:"([^"]+)"|\'([^\']+)\'|([^\s,;，；]+))')


@dataclass(slots=True)
class AgentTurnResult:
    session_id: str
    reply: str
    state: SessionState
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    generated_files: list[str] = field(default_factory=list)
    run_id: str = ""
    run_status: str = "completed"
    usage: dict[str, int] = field(default_factory=dict)
    context_meta: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class _NormalizedToolCall:
    id: str
    name: str
    arguments: str


def extract_inline_file_mentions(text: str, base_dir: Path | None = None) -> list[Path]:
    """Extract existing local files referenced with @path syntax (like Codex CLI)."""
    cwd = (base_dir or Path.cwd()).resolve()
    found: list[Path] = []
    seen: set[Path] = set()
    for m in _INLINE_FILE_RE.finditer(text):
        raw = (m.group(1) or m.group(2) or m.group(3) or "").strip()
        if not raw:
            continue
        p = Path(raw)
        cand = p.resolve() if p.is_absolute() else (cwd / p).resolve()
        if cand.is_file() and cand not in seen:
            seen.add(cand)
            found.append(cand)
    return found


class CourseworkAgent:
    """Transparent, framework-free interactive coursework agent with context governance, tracing, and guardrails."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: Any | None = None,
        approval_policy: ApprovalPolicy | None = None,
        cli_runner: Any | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.settings.ensure_dirs()
        self.store = SQLiteSessionStore(self.settings.db_path)
        self.runtime = SessionRuntimeStore(self.settings.db_path)
        self.locks = SessionLockManager(self.runtime)
        self.file_service = SessionFileService(
            db_path=self.settings.db_path,
            uploads_dir=self.settings.uploads_dir,
        )
        self.telemetry = TelemetryStore(
            self.settings.db_path,
            jsonl_dir=(self.settings.data_dir / "traces") if self.settings.telemetry_jsonl else None,
        )
        self.context_manager = ContextManager(db_path=self.settings.db_path)
        self.profiles = ProfileStore(self.settings.db_path)
        self.prompts = PromptManager(self.settings)
        self.tools = ToolRegistry(self.settings, self.prompts, self.store)
        self.approval_policy = approval_policy or ApprovalPolicy(mode="confirm")
        self._client = client
        self._cli_runner = cli_runner
        self.reasoning_effort: str | None = None
        self._reasoning_unsupported = False
        self._stream_usage_unsupported = False

    def _get_client(self) -> Any:
        if self._client is None:
            if not self.settings.llm_api_key:
                raise RuntimeError(
                    "未检测到 API Key。请点击界面右上角「模型设置」自定义填写 API Key，或在 .env 中配置 LLM_API_KEY。"
                )
            import httpx
            from openai import AsyncOpenAI

            url_lower = self.settings.llm_base_url.lower()
            is_local = "://127.0.0.1" in url_lower or "://localhost" in url_lower
            http_client = httpx.AsyncClient(trust_env=False) if is_local else None
            # Fix D10: max_retries=0 on SDK; single retry layer lives in telemetry.call_llm_single_retry
            self._client = AsyncOpenAI(
                api_key=self.settings.llm_api_key,
                base_url=self.settings.llm_base_url,
                http_client=http_client,
                max_retries=0,
            )
        return self._client

    def attach_file(self, session_id: str, source_path: str | Path) -> Path:
        """Register and copy a user-provided file into the session upload directory via SessionFileService (fixes D5)."""
        src = Path(source_path).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"上传失败，文件不存在：{src}")
        uid = self.store.get_session_user_id(session_id)
        rec = self.file_service.register_file(
            session_id=session_id,
            source_path=src,
            user_id=uid,
            source="attach",
        )
        return Path(rec["file_path"])

    def list_session_files(self, session_id: str) -> list[str]:
        dest_dir = self.settings.uploads_dir / session_id
        if not dest_dir.is_dir():
            return []
        return [p.name for p in sorted(dest_dir.iterdir()) if p.is_file()]

    async def _call_model(
        self,
        client: Any,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]],
        stream: bool,
        on_stream_start: StreamStartHook | None,
        on_token: TokenHook | None,
        on_stream_end: StreamEndHook | None,
    ) -> tuple[str, list[_NormalizedToolCall], TokenUsage, float]:
        kwargs: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": self.settings.llm_temperature,
        }
        if stream:
            kwargs["stream"] = True
            if not self._stream_usage_unsupported:
                kwargs["stream_options"] = {"include_usage": True}

        effort = self.reasoning_effort
        if effort and effort != "off" and not self._reasoning_unsupported:
            kwargs["reasoning_effort"] = effort

        stream_started = False

        async def _invoke() -> Any:
            try:
                return await client.chat.completions.create(**kwargs)
            except Exception as exc:
                low = str(exc).lower()
                if "reasoning_effort" in kwargs and "reasoning" in low:
                    self._reasoning_unsupported = True
                    kwargs.pop("reasoning_effort", None)
                    return await client.chat.completions.create(**kwargs)
                if "stream_options" in kwargs and ("stream_options" in low or "include_usage" in low or "unknown" in low):
                    self._stream_usage_unsupported = True
                    kwargs.pop("stream_options", None)
                    return await client.chat.completions.create(**kwargs)
                raise

        response, _retries, latency_ms = await call_llm_single_retry(
            _invoke,
            max_retries=3,
            stream_started_ref=lambda: stream_started,
        )

        # Streamed path
        if stream and hasattr(response, "__aiter__"):
            text_parts: list[str] = []
            tc_acc: dict[int, dict[str, str]] = {}
            usage = TokenUsage()

            async for chunk in response:
                chunk_usage = extract_usage_from_response(chunk)
                if chunk_usage.total_tokens > 0:
                    usage = chunk_usage
                choices = getattr(chunk, "choices", None) or []
                if not choices:
                    continue
                delta = getattr(choices[0], "delta", None)
                if delta is None:
                    continue

                piece = getattr(delta, "content", None)
                if piece:
                    if not stream_started:
                        stream_started = True
                        if on_stream_start:
                            await on_stream_start()
                    text_parts.append(piece)
                    if on_token:
                        await on_token(piece)

                for tc_delta in getattr(delta, "tool_calls", None) or []:
                    idx = getattr(tc_delta, "index", 0)
                    slot = tc_acc.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                    if getattr(tc_delta, "id", None):
                        slot["id"] = tc_delta.id
                    fn = getattr(tc_delta, "function", None)
                    if fn is not None:
                        if getattr(fn, "name", None):
                            slot["name"] += fn.name
                        if getattr(fn, "arguments", None):
                            slot["arguments"] += fn.arguments

            full_text = "".join(text_parts)
            if stream_started and on_stream_end:
                await on_stream_end(full_text)

            calls = [
                _NormalizedToolCall(
                    id=slot["id"] or f"call_{idx}",
                    name=slot["name"],
                    arguments=slot["arguments"] or "{}",
                )
                for idx, slot in sorted(tc_acc.items())
                if slot["name"]
            ]
            return full_text, calls, usage, latency_ms

        # Non-stream fallback
        msg = response.choices[0].message
        usage = extract_usage_from_response(response)
        full_text = msg.content or ""
        if full_text:
            if on_stream_start:
                await on_stream_start()
            if on_token:
                await on_token(full_text)
            if on_stream_end:
                await on_stream_end(full_text)

        calls = [
            _NormalizedToolCall(
                id=tc.id,
                name=tc.function.name,
                arguments=tc.function.arguments or "{}",
            )
            for tc in (msg.tool_calls or [])
        ]
        return full_text, calls, usage, latency_ms

    async def chat(
        self,
        user_message: str,
        *,
        session_id: str | None = None,
        stream: bool = True,
        task_scope: TaskScope | None = None,
        on_stream_start: StreamStartHook | None = None,
        on_token: TokenHook | None = None,
        on_stream_end: StreamEndHook | None = None,
        on_tool_approve: ToolApproveHook | None = None,
        on_confirm_step: ConfirmStepHook | None = None,
        on_tool_start: ToolStartHook | None = None,
        on_tool_end: ToolEndHook | None = None,
    ) -> AgentTurnResult:
        state = self.store.get_or_create_state(session_id)
        session_uid = self.store.get_session_user_id(state.session_id)

        effective_scope = task_scope or infer_task_scope_from_message(user_message, state.task_scope)
        state.task_scope = effective_scope
        self.store.save_state(state, user_id=session_uid)

        history, msg_ids = self.store.load_messages_with_ids(state.session_id, limit=200)
        user_msg = {"role": "user", "content": user_message}
        history.append(user_msg)
        uid_msg = self.store.append_message(state.session_id, user_msg)
        msg_ids.append(uid_msg)

        if self.settings.llm_provider in {"codex_cli", "antigravity_cli", "doubao_cli"} and self._client is None:
            return await self._chat_via_local_cli(
                state=state,
                user_message=user_message,
                on_stream_start=on_stream_start,
                on_token=on_token,
                on_stream_end=on_stream_end,
                on_tool_start=on_tool_start,
                on_tool_end=on_tool_end,
            )

        client = self._get_client()
        run_rec = self.runtime.create_run(
            session_id=state.session_id,
            user_id=session_uid,
            goal=user_message[:200],
            task_scope=effective_scope.model_dump(),
            base_state_revision=state.state_revision,
            runtime_fingerprint={
                "model": self.settings.llm_model,
                "provider": self.settings.llm_provider,
                "stage": state.stage,
            },
            status="running",
        )
        run_id = run_rec["run_id"]
        tool_events: list[dict[str, Any]] = []
        generated_files: list[str] = []
        total_usage = TokenUsage()
        last_context_meta: dict[str, Any] = {}
        run_status = "completed"

        async with self.locks.session_guard(state.session_id):
            for step_idx in range(self.settings.max_tool_steps):
                u_prof, act_mems = self.profiles.get_prompt_context(
                    session_uid,
                    discipline=state.project_meta.discipline,
                    stage=state.stage,
                )
                system_prompt = self.prompts.build_system_prompt(
                    state,
                    uploaded_files=self.list_session_files(state.session_id),
                    user_profile=u_prof,
                    active_memories=act_mems,
                )

                try:
                    prepared: PreparedContext = await self.context_manager.prepare_context(
                        session_id=state.session_id,
                        system_prompt=system_prompt,
                        history=history,
                        all_openai_tools=self.tools.openai_tools,
                        stage=state.stage,
                        scenario=state.scenario,
                        model_name=self.settings.llm_model,
                        context_window_override=self.settings.llm_context_window or None,
                        pinned_constraints=effective_scope.pinned_constraints,
                        locked_blocks=[b.model_dump() for b in state.locked_blocks],
                        allowed_tool_names=(
                            frozenset(effective_scope.allowed_tools)
                            if effective_scope.allowed_tools is not None
                            else None
                        ),
                        forbidden_tool_names=frozenset(effective_scope.forbidden_tools),
                        msg_ids=msg_ids,
                    )
                except ContextBudgetExceeded as exc:
                    run_status = "paused"
                    self.runtime.update_run(run_id, status="paused", pause_reason=str(exc))
                    self.store.save_state(state, user_id=session_uid)
                    return AgentTurnResult(
                        session_id=state.session_id,
                        reply=str(exc),
                        state=state,
                        tool_events=tool_events,
                        generated_files=generated_files,
                        run_id=run_id,
                        run_status=run_status,
                        usage=total_usage.to_dict(),
                        context_meta={"budget_exceeded": True, "window": exc.window_tokens},
                    )

                last_context_meta = {
                    "estimated_tokens": prepared.estimated_total_tokens,
                    "context_window": prepared.context_window,
                    "mounted_tools": len(prepared.tools),
                    "compacted_groups": prepared.compacted_groups,
                    "masked_tool_outputs": prepared.masked_tool_outputs,
                    "compact_tools_activated": prepared.compact_tools_activated,
                }

                assistant_text, tool_calls, step_usage, llm_ms = await self._call_model(
                    client,
                    prepared.messages,
                    tools=prepared.tools,
                    stream=stream,
                    on_stream_start=on_stream_start,
                    on_token=on_token,
                    on_stream_end=on_stream_end,
                )
                total_usage.add(step_usage)
                self.telemetry.record_span(
                    run_id=run_id,
                    session_id=state.session_id,
                    user_id=session_uid,
                    span_kind="llm_turn",
                    role="main",
                    name=f"step_{step_idx}",
                    model=self.settings.llm_model,
                    usage=step_usage,
                    latency_ms=llm_ms,
                    meta=last_context_meta,
                )

                if not tool_calls:
                    assistant_msg = {"role": "assistant", "content": assistant_text}
                    history.append(assistant_msg)
                    msg_ids.append(self.store.append_message(state.session_id, assistant_msg))
                    self.store.save_state(state, user_id=session_uid)
                    self.runtime.update_run(run_id, status="completed")
                    return AgentTurnResult(
                        session_id=state.session_id,
                        reply=assistant_text,
                        state=state,
                        tool_events=tool_events,
                        generated_files=generated_files,
                        run_id=run_id,
                        run_status="completed",
                        usage=total_usage.to_dict(),
                        context_meta=last_context_meta,
                    )

                serialized_calls = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": tc.arguments},
                    }
                    for tc in tool_calls
                ]
                assistant_call_msg = {
                    "role": "assistant",
                    "content": assistant_text or None,
                    "tool_calls": serialized_calls,
                }
                history.append(assistant_call_msg)
                msg_ids.append(self.store.append_message(state.session_id, assistant_call_msg))

                awaiting_user_pause = False

                for tc in tool_calls:
                    fn_name = tc.name
                    t_tool_0 = time.perf_counter()
                    try:
                        parsed_args = json.loads(tc.arguments)
                        if not isinstance(parsed_args, dict):
                            raise ValueError("tool arguments must be a JSON object")
                    except Exception as exc:
                        parsed_args = {}
                        result: dict[str, Any] = {
                            "ok": False,
                            "error": f"工具参数 JSON 解析失败，请修正后重试：{exc}",
                        }
                    else:
                        # Strip server-only authorization fields that models must not self-assert (D7)
                        parsed_args, stripped_fields = strip_server_only_args(fn_name, parsed_args)

                        # Enforce Level 1 & 2: PinnedConstraints + TaskScope + LockedBlocks
                        scope_block = enforce_task_scope(
                            effective_scope,
                            tool_name=fn_name,
                            args=parsed_args,
                            locked_blocks=[b.model_dump() for b in state.locked_blocks],
                        )
                        if scope_block is not None:
                            result = scope_block
                        elif fn_name == "confirm_step":
                            step_title = str(parsed_args.get("step_title", "步骤确认"))
                            summary = str(parsed_args.get("summary", ""))
                            options = [str(o) for o in (parsed_args.get("options") or ["确认继续", "需要调整"])]
                            allow_custom = bool(parsed_args.get("allow_custom_input", True))
                            if on_confirm_step:
                                result = await on_confirm_step(step_title, summary, options, allow_custom)
                            else:
                                # Fix D7: never forge confirmed=True when callback is missing
                                req_id = f"cfm_{tc.id[:10]}"
                                self.runtime.create_approval_request(
                                    request_id=req_id,
                                    run_id=run_id,
                                    session_id=state.session_id,
                                    user_id=session_uid,
                                    kind="confirm_step",
                                    tool_name="confirm_step",
                                    args={"step_title": step_title, "summary": summary, "options": options},
                                )
                                self.runtime.update_run(
                                    run_id,
                                    status="awaiting_approval",
                                    pause_reason=f"等待学生确认步骤：{step_title}",
                                )
                                run_status = "awaiting_approval"
                                awaiting_user_pause = True
                                result = {
                                    "ok": False,
                                    "confirmed": False,
                                    "confirmed_by": "auto_fallback",
                                    "awaiting_approval": True,
                                    "request_id": req_id,
                                    "error": f"当前缺少交互确认通道，已挂起等待学生确认「{step_title}」，严禁自动冒充用户确认。",
                                }
                        else:
                            export_exists = False
                            if fn_name in ("document_exporter", "export_defense_pptx"):
                                export_exists = self.tools.preview_export_target(
                                    parsed_args, state.session_id, tool_name=fn_name
                                ).exists()

                            approved = True
                            trusted_overwrite = False
                            if self.approval_policy.needs_approval(fn_name, parsed_args, export_target_exists=export_exists):
                                if on_tool_approve:
                                    decision = await on_tool_approve(fn_name, parsed_args, export_exists)
                                    if decision.decision == "approve_session":
                                        self.approval_policy.allow_for_session(fn_name)
                                    elif decision.decision == "reject":
                                        approved = False
                                        result = {
                                            "ok": False,
                                            "rejected_by_user": True,
                                            "user_feedback": decision.feedback or "用户拒绝执行此步骤，请根据反馈调整方案。",
                                        }
                                    if approved and decision.modified_args:
                                        parsed_args = {**parsed_args, **decision.modified_args}
                                    if approved and fn_name in ("document_exporter", "export_defense_pptx") and export_exists:
                                        trusted_overwrite = True
                                else:
                                    # Fix D7: fail-closed when approval is required but no interactive callback exists
                                    approved = False
                                    req_id = f"apr_{tc.id[:10]}"
                                    self.runtime.create_approval_request(
                                        request_id=req_id,
                                        run_id=run_id,
                                        session_id=state.session_id,
                                        user_id=session_uid,
                                        kind="tool_approve",
                                        tool_name=fn_name,
                                        args=parsed_args,
                                    )
                                    self.runtime.update_run(
                                        run_id,
                                        status="awaiting_approval",
                                        pause_reason=f"工具 `{fn_name}` 需要学生审批",
                                    )
                                    run_status = "awaiting_approval"
                                    awaiting_user_pause = True
                                    result = {
                                        "ok": False,
                                        "awaiting_approval": True,
                                        "request_id": req_id,
                                        "error": (
                                            f"审批拦截：工具 `{fn_name}` 在当前审批模式下需要学生授权，"
                                            "但未提供交互审批回调；已持久化待审批请求并暂停执行。"
                                        ),
                                    }

                            if approved:
                                if trusted_overwrite:
                                    parsed_args["overwrite_confirmed"] = True
                                spec = get_tool_spec(fn_name)
                                side_effects = [spec.side_effect_kind] if spec.side_effect_kind != "none" else []
                                step_id, _idem_key, _existing = self.runtime.record_step_start(
                                    run_id=run_id,
                                    step_idx=step_idx,
                                    tool_call_id=tc.id,
                                    tool_name=fn_name,
                                    args=parsed_args,
                                    side_effects=side_effects,
                                )
                                if on_tool_start:
                                    await on_tool_start(fn_name, parsed_args)
                                try:
                                    result = await self.tools.execute(
                                        fn_name,
                                        parsed_args,
                                        state,
                                        task_scope=effective_scope,
                                    )
                                    if stripped_fields:
                                        result.setdefault("stripped_server_fields", stripped_fields)
                                    self.runtime.record_step_end(
                                        step_id,
                                        status="completed" if result.get("ok", True) else "failed",
                                        result_ref=str(result.get("output_path") or ""),
                                    )
                                except StateConflictError as conflict_exc:
                                    self.runtime.record_step_end(step_id, status="failed")
                                    self.runtime.update_run(
                                        run_id,
                                        status="paused",
                                        pause_reason=str(conflict_exc),
                                    )
                                    run_status = "paused"
                                    awaiting_user_pause = True
                                    result = {"ok": False, **conflict_exc.to_payload()}
                                if on_tool_end:
                                    await on_tool_end(fn_name, result)

                    tool_ms = (time.perf_counter() - t_tool_0) * 1000.0
                    self.telemetry.record_span(
                        run_id=run_id,
                        session_id=state.session_id,
                        user_id=session_uid,
                        span_kind="tool_call",
                        role="tool",
                        name=fn_name,
                        latency_ms=tool_ms,
                        status="ok" if result.get("ok", True) else "error",
                        error_code=str(result.get("error") or "")[:120] if not result.get("ok", True) else "",
                    )

                    tool_events.append({"tool": fn_name, "args": parsed_args, "result": result})
                    if result.get("ok"):
                        for fpath in result.get("generated_files") or []:
                            if fpath not in generated_files:
                                generated_files.append(fpath)
                        if result.get("output_path") and result["output_path"] not in generated_files:
                            generated_files.append(result["output_path"])

                    tool_msg = {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                    history.append(tool_msg)
                    msg_ids.append(self.store.append_message(state.session_id, tool_msg))

                if awaiting_user_pause:
                    pause_msg = "当前有操作等待你的审批确认或冲突处理，请先在界面确认后再继续。"
                    self.store.save_state(state, user_id=session_uid)
                    return AgentTurnResult(
                        session_id=state.session_id,
                        reply=pause_msg,
                        state=state,
                        tool_events=tool_events,
                        generated_files=generated_files,
                        run_id=run_id,
                        run_status=run_status,
                        usage=total_usage.to_dict(),
                        context_meta=last_context_meta,
                    )

        fallback = "已达到本轮最大工具调用步数上限，请发送“继续”让我基于已收集的资料继续完成下一步。"
        self.runtime.update_run(run_id, status="paused", pause_reason="达到单轮最大工具步数上限")
        self.store.save_state(state, user_id=session_uid)
        return AgentTurnResult(
            session_id=state.session_id,
            reply=fallback,
            state=state,
            tool_events=tool_events,
            generated_files=generated_files,
            run_id=run_id,
            run_status="paused",
            usage=total_usage.to_dict(),
            context_meta=last_context_meta,
        )

    async def _chat_via_local_cli(
        self,
        *,
        state: SessionState,
        user_message: str,
        on_stream_start: StreamStartHook | None,
        on_token: TokenHook | None,
        on_stream_end: StreamEndHook | None,
        on_tool_start: ToolStartHook | None,
        on_tool_end: ToolEndHook | None,
    ) -> AgentTurnResult:
        from course_paper_writer.cli_backend import CLIAgentRunner

        if not self.settings.desktop_mode:
            raise PermissionError("本地官方 CLI 模式仅允许在单机桌面端使用。")

        runner = self._cli_runner or CLIAgentRunner(
            settings=self.settings,
            prompts=self.prompts,
            store=self.store,
        )
        provider = self.settings.llm_provider
        out = await runner.run_turn(
            provider=provider,  # type: ignore[arg-type]
            state=state,
            user_message=user_message,
            uploaded_files=self.list_session_files(state.session_id),
            approval_mode=self.approval_policy.mode,
            reasoning_effort=self.reasoning_effort,
            on_stream_start=on_stream_start,
            on_token=on_token,
            on_stream_end=on_stream_end,
            on_tool_start=on_tool_start,
            on_tool_end=on_tool_end,
        )

        fresh_state = self.store.load_state(state.session_id) or state
        thread_key_map = {
            "codex_cli": "codex",
            "antigravity_cli": "antigravity",
            "doubao_cli": "doubao",
        }
        thread_key = thread_key_map.get(provider, provider)
        if out.thread_id:
            fresh_state.cli_threads[thread_key] = out.thread_id
        self.store.save_state(fresh_state)

        assistant_msg = {"role": "assistant", "content": out.reply}
        self.store.append_message(fresh_state.session_id, assistant_msg)
        return AgentTurnResult(
            session_id=fresh_state.session_id,
            reply=out.reply,
            state=fresh_state,
            tool_events=out.tool_events,
            generated_files=out.generated_files,
        )
