"""Core async streaming + step-confirmation agent loop built on the OpenAI-compatible SDK."""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from course_paper_writer.approval import ApprovalDecision, ApprovalPolicy
from course_paper_writer.config import Settings
from course_paper_writer.profile_store import ProfileStore
from course_paper_writer.prompts import PromptManager
from course_paper_writer.state import SessionState, SQLiteSessionStore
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
    """Transparent, framework-free interactive coursework agent with streaming & step approvals."""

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
        self.profiles = ProfileStore(self.settings.db_path)
        self.prompts = PromptManager(self.settings)
        self.tools = ToolRegistry(self.settings, self.prompts, self.store)
        self.approval_policy = approval_policy or ApprovalPolicy(mode="confirm")
        self._client = client
        self._cli_runner = cli_runner
        # Optional thinking strength: "off" | "low" | "medium" | "high" (None = provider default)
        self.reasoning_effort: str | None = None
        self._reasoning_unsupported = False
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
            self._client = AsyncOpenAI(
                api_key=self.settings.llm_api_key,
                base_url=self.settings.llm_base_url,
                http_client=http_client,
            )
        return self._client

    def attach_file(self, session_id: str, source_path: str | Path) -> Path:
        """Copy a user-provided file into the session upload directory."""
        src = Path(source_path).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"上传失败，文件不存在：{src}")
        dest_dir = self.settings.uploads_dir / session_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / src.name
        if src != dest.resolve():
            shutil.copy2(src, dest)
        return dest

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
        stream: bool,
        on_stream_start: StreamStartHook | None,
        on_token: TokenHook | None,
        on_stream_end: StreamEndHook | None,
    ) -> tuple[str, list[_NormalizedToolCall]]:
        kwargs: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": messages,
            "tools": self.tools.openai_tools,
            "tool_choice": "auto",
            "temperature": self.settings.llm_temperature,
        }
        if stream:
            kwargs["stream"] = True

        effort = self.reasoning_effort
        if effort and effort != "off" and not self._reasoning_unsupported:
            kwargs["reasoning_effort"] = effort

        try:
            response = await client.chat.completions.create(**kwargs)
        except Exception as exc:
            # Providers / models without reasoning support reject the parameter: retry once without it.
            if "reasoning_effort" in kwargs and "reasoning" in str(exc).lower():
                self._reasoning_unsupported = True
                kwargs.pop("reasoning_effort", None)
                response = await client.chat.completions.create(**kwargs)
            else:
                raise

        # Streamed path (OpenAI AsyncStream / any async iterator of chunks)
        if stream and hasattr(response, "__aiter__"):
            text_parts: list[str] = []
            tc_acc: dict[int, dict[str, str]] = {}
            stream_started = False

            async for chunk in response:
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
            return full_text, calls

        # Non-stream fallback (or mock clients returning a single completion object)
        msg = response.choices[0].message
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
        return full_text, calls

    async def chat(
        self,
        user_message: str,
        *,
        session_id: str | None = None,
        stream: bool = True,
        on_stream_start: StreamStartHook | None = None,
        on_token: TokenHook | None = None,
        on_stream_end: StreamEndHook | None = None,
        on_tool_approve: ToolApproveHook | None = None,
        on_confirm_step: ConfirmStepHook | None = None,
        on_tool_start: ToolStartHook | None = None,
        on_tool_end: ToolEndHook | None = None,
    ) -> AgentTurnResult:
        state = self.store.get_or_create_state(session_id)
        history = self.store.load_messages(state.session_id)

        user_msg = {"role": "user", "content": user_message}
        history.append(user_msg)
        self.store.append_message(state.session_id, user_msg)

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
        tool_events: list[dict[str, Any]] = []
        generated_files: list[str] = []

        session_uid = self.store.get_session_user_id(state.session_id)
        for _ in range(self.settings.max_tool_steps):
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
            messages = [{"role": "system", "content": system_prompt}, *history]

            assistant_text, tool_calls = await self._call_model(
                client,
                messages,
                stream=stream,
                on_stream_start=on_stream_start,
                on_token=on_token,
                on_stream_end=on_stream_end,
            )

            if not tool_calls:
                assistant_msg = {"role": "assistant", "content": assistant_text}
                history.append(assistant_msg)
                self.store.append_message(state.session_id, assistant_msg)
                self.store.save_state(state)
                return AgentTurnResult(
                    session_id=state.session_id,
                    reply=assistant_text,
                    state=state,
                    tool_events=tool_events,
                    generated_files=generated_files,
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
            self.store.append_message(state.session_id, assistant_call_msg)

            for tc in tool_calls:
                fn_name = tc.name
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
                    if fn_name == "confirm_step":
                        step_title = str(parsed_args.get("step_title", "步骤确认"))
                        summary = str(parsed_args.get("summary", ""))
                        options = [str(o) for o in (parsed_args.get("options") or ["确认继续", "需要调整"])]
                        allow_custom = bool(parsed_args.get("allow_custom_input", True))
                        if on_confirm_step:
                            result = await on_confirm_step(step_title, summary, options, allow_custom)
                        else:
                            result = {
                                "ok": True,
                                "confirmed": True,
                                "selected_option": options[0],
                                "note": "非交互模式默认采用首选推荐项。",
                            }
                    else:
                        export_exists = False
                        if fn_name in ("document_exporter", "export_defense_pptx"):
                            export_exists = self.tools.preview_export_target(
                                parsed_args, state.session_id, tool_name=fn_name
                            ).exists()

                        approved = True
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
                                    parsed_args["overwrite_confirmed"] = True

                        if approved:
                            if on_tool_start:
                                await on_tool_start(fn_name, parsed_args)
                            result = await self.tools.execute(fn_name, parsed_args, state)
                            if on_tool_end:
                                await on_tool_end(fn_name, result)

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
                self.store.append_message(state.session_id, tool_msg)

        fallback = "已达到本轮最大工具调用步数上限，请发送“继续”让我基于已收集的资料继续完成下一步。"
        self.store.save_state(state)
        return AgentTurnResult(
            session_id=state.session_id,
            reply=fallback,
            state=state,
            tool_events=tool_events,
            generated_files=generated_files,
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

        # Reload session ledger updated by the local MCP bridge subprocess during this turn.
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
