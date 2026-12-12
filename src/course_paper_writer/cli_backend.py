"""Safe desktop-only subprocess runner for unmodified official local CLIs (Codex & Antigravity).

Compliance & anti-ban design principles:
1. Hard-gated to `settings.desktop_mode == True` (strictly single-user local desktop usage;
   multi-user web deployments can never invoke local CLI subprocesses).
2. Invokes only unmodified official CLI binaries discovered on the student's machine
   (`codex` / `agy`), without reading, copying, proxying, or spoofing any OAuth tokens.
3. Delegates each student turn as a native agent session (not a raw completion proxy) inside
   an isolated per-session sandbox directory, attaching Course Paper Writer domain tools
   exclusively via standard local stdio MCP (`course_paper_writer.mcp_bridge`).
4. Enforces single-flight execution per workspace, `shell=False`, sandbox flags, and full
   process-tree termination on cancellation or timeout.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from course_paper_writer.config import Settings
from course_paper_writer.mcp_bridge import MCP_SERVER_NAME, build_mcp_server_spec
from course_paper_writer.prompts import PromptManager
from course_paper_writer.state import SessionState, SQLiteSessionStore

CLIProviderId = Literal["codex_cli", "antigravity_cli"]
CLI_PROVIDER_IDS: frozenset[str] = frozenset({"codex_cli", "antigravity_cli"})

StreamStartHook = Callable[[], Awaitable[None]]
TokenHook = Callable[[str], Awaitable[None]]
StreamEndHook = Callable[[str], Awaitable[None]]
ToolStartHook = Callable[[str, dict[str, Any]], Awaitable[None]]
ToolEndHook = Callable[[str, dict[str, Any]], Awaitable[None]]

# Serialize local CLI executions so a single student desktop never fires burst concurrent turns.
_CLI_TURN_LOCK = asyncio.Lock()

_READ_ONLY_MCP_TOOLS: tuple[str, ...] = (
    "load_skill",
    "update_session_state",
    "file_parser",
    "academic_search",
    "verify_references",
    "profile_dataset",
    "web_search",
)

_ALL_MCP_TOOLS: tuple[str, ...] = (
    *_READ_ONLY_MCP_TOOLS,
    "python_sandbox",
    "document_exporter",
    "export_defense_pptx",
)


@dataclass(slots=True)
class CLIModelOption:
    id: str
    label: str

    def to_dict(self) -> dict[str, str]:
        return {"id": self.id, "label": self.label}


@dataclass(slots=True)
class CLIProviderStatus:
    provider: CLIProviderId
    display_name: str
    binary_name: str
    installed: bool = False
    binary_path: str = ""
    version: str = ""
    logged_in: bool = False
    ready: bool = False
    status_detail: str = ""
    install_hint: str = ""
    login_hint: str = ""
    models: list[CLIModelOption] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "display_name": self.display_name,
            "binary_name": self.binary_name,
            "installed": self.installed,
            "binary_path": self.binary_path,
            "version": self.version,
            "logged_in": self.logged_in,
            "ready": self.ready,
            "status_detail": self.status_detail,
            "install_hint": self.install_hint,
            "login_hint": self.login_hint,
            "models": [m.to_dict() for m in self.models],
        }


@dataclass(slots=True)
class CLITurnOutput:
    reply: str
    thread_id: str | None = None
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    generated_files: list[str] = field(default_factory=list)


def _subprocess_creation_kwargs() -> dict[str, Any]:
    """Return platform-specific kwargs for clean process-group cleanup and hidden Windows consoles."""
    if sys.platform == "win32":
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return {"creationflags": flags}
    return {"start_new_session": True}


async def _terminate_process_tree(proc: asyncio.subprocess.Process) -> None:
    """Forcefully terminate a child process and all of its descendants."""
    if proc.returncode is not None:
        return
    pid = proc.pid
    if pid is None:
        return
    try:
        if sys.platform == "win32":
            killer = await asyncio.create_subprocess_exec(
                "taskkill",
                "/F",
                "/T",
                "/PID",
                str(pid),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                **_subprocess_creation_kwargs(),
            )
            await asyncio.wait_for(killer.wait(), timeout=5.0)
        else:
            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            except ProcessLookupError:
                return
            try:
                await asyncio.wait_for(proc.wait(), timeout=2.0)
                return
            except asyncio.TimeoutError:
                try:
                    os.killpg(os.getpgid(pid), signal.SIGKILL)
                except ProcessLookupError:
                    return
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    try:
        await asyncio.wait_for(proc.wait(), timeout=3.0)
    except Exception:
        pass


def resolve_codex_command() -> tuple[list[str], str] | None:
    """Resolve official OpenAI Codex CLI into a safe `shell=False` command prefix + display path.

    On Windows, npm installs a `codex.cmd` shim pointing at `node_modules/@openai/codex/bin/codex.js`.
    Executing `node <codex.js>` directly avoids `cmd.exe` argument parsing quirks completely.
    """
    raw = shutil.which("codex")
    if not raw:
        return None
    resolved = Path(raw).resolve()
    if sys.platform == "win32" and resolved.suffix.lower() in {".cmd", ".bat"}:
        codex_js = resolved.parent / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
        if codex_js.is_file():
            bundled_node = resolved.parent / "node.exe"
            node_exe = str(bundled_node) if bundled_node.is_file() else (shutil.which("node") or "")
            if node_exe:
                return [node_exe, str(codex_js)], str(resolved)
    return [str(resolved)], str(resolved)


def resolve_antigravity_command() -> tuple[list[str], str] | None:
    """Resolve official Google Antigravity CLI (`agy`) into a safe `shell=False` command prefix."""
    raw = shutil.which("agy")
    if not raw:
        return None
    resolved = Path(raw).resolve()
    return [str(resolved)], str(resolved)


def _toml_string(value: str) -> str:
    """Encode a Python string as a valid TOML basic string literal."""
    return json.dumps(value, ensure_ascii=False)


def _toml_string_array(values: list[str]) -> str:
    """Encode a list of strings as a valid TOML array literal."""
    return "[" + ", ".join(_toml_string(v) for v in values) + "]"


async def _run_probe_cmd(
    argv: list[str],
    *,
    timeout_sec: float = 10.0,
) -> tuple[int, str, str]:
    """Run a lightweight read-only official CLI diagnostic command (`--version`, `login status`, `models`)."""
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **_subprocess_creation_kwargs(),
    )
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
        return (
            int(proc.returncode or 0),
            out_b.decode("utf-8", errors="replace").strip(),
            err_b.decode("utf-8", errors="replace").strip(),
        )
    except asyncio.TimeoutError:
        await _terminate_process_tree(proc)
        return 124, "", "命令检测超时"
    except Exception as exc:
        await _terminate_process_tree(proc)
        return 1, "", str(exc)


async def detect_codex_status() -> CLIProviderStatus:
    """Detect official OpenAI Codex CLI installation & login status without touching any auth files."""
    status = CLIProviderStatus(
        provider="codex_cli",
        display_name="OpenAI Codex CLI",
        binary_name="codex",
        install_hint="npm install -g @openai/codex",
        login_hint="codex login",
    )
    found = resolve_codex_command()
    if not found:
        status.status_detail = "未检测到本机 codex 命令，请先安装官方 Codex CLI。"
        return status

    prefix, display_path = found
    status.installed = True
    status.binary_path = display_path

    (v_rc, v_out, v_err), (l_rc, l_out, l_err) = await asyncio.gather(
        _run_probe_cmd([*prefix, "--version"], timeout_sec=8.0),
        _run_probe_cmd([*prefix, "login", "status"], timeout_sec=8.0),
    )

    version_line = (v_out or v_err).splitlines()[0].strip() if (v_out or v_err) else ""
    status.version = version_line

    login_text = "\n".join(part for part in (l_out, l_err) if part).strip()
    lower = login_text.lower()
    if l_rc == 0 and ("logged in" in lower or "chatgpt" in lower or "api key" in lower) and "not logged in" not in lower:
        status.logged_in = True
        status.ready = True
        first_line = login_text.splitlines()[0].strip()
        status.status_detail = f"已就绪（{first_line}）"
    elif v_rc != 0:
        status.status_detail = f"检测到 codex 但运行异常：{version_line or '未知错误'}"
    else:
        status.logged_in = False
        status.ready = False
        status.status_detail = "已安装但尚未登录，请在终端运行 `codex login` 完成官方授权。"
    return status


def parse_agy_models_output(raw_text: str) -> list[CLIModelOption]:
    """Parse `agy models` stdout (`<slug>\\t<Display Label>` lines)."""
    options: list[CLIModelOption] = []
    seen: set[str] = set()
    for line in raw_text.splitlines():
        cleaned = line.strip()
        if not cleaned or cleaned.lower().startswith("fetching "):
            continue
        if "\t" in cleaned:
            slug, label = cleaned.split("\t", 1)
        else:
            parts = cleaned.split(None, 1)
            if not parts:
                continue
            slug = parts[0]
            label = parts[1] if len(parts) > 1 else parts[0]
        slug = slug.strip()
        label = label.strip()
        if not slug or slug in seen or " " in slug:
            continue
        # Filter obvious non-slug noise lines
        if any(ch in slug for ch in (":", "/", "\\", "(", ")")):
            continue
        seen.add(slug)
        options.append(CLIModelOption(id=slug, label=label or slug))
    return options


async def detect_antigravity_status() -> CLIProviderStatus:
    """Detect official Google Antigravity CLI (`agy`) installation, auth readiness, and available models."""
    status = CLIProviderStatus(
        provider="antigravity_cli",
        display_name="Google Antigravity CLI",
        binary_name="agy",
        install_hint="请前往 antigravity.google 安装官方 Antigravity CLI",
        login_hint="agy",
    )
    found = resolve_antigravity_command()
    if not found:
        status.status_detail = "未检测到本机 agy 命令，请先安装官方 Antigravity CLI。"
        return status

    prefix, display_path = found
    status.installed = True
    status.binary_path = display_path

    (v_rc, v_out, v_err), (m_rc, m_out, m_err) = await asyncio.gather(
        _run_probe_cmd([*prefix, "--version"], timeout_sec=8.0),
        _run_probe_cmd([*prefix, "models"], timeout_sec=14.0),
    )

    version_line = (v_out or v_err).splitlines()[0].strip() if (v_out or v_err) else ""
    status.version = version_line

    models = parse_agy_models_output(m_out)
    status.models = models

    combined_err = (m_err + "\n" + m_out).lower()
    if m_rc == 0 and models:
        status.logged_in = True
        status.ready = True
        status.status_detail = f"已就绪（已登录，检测到 {len(models)} 个可用模型）"
    elif "auth" in combined_err or "login" in combined_err or "sign in" in combined_err:
        status.logged_in = False
        status.ready = False
        status.status_detail = "已安装但尚未登录，请在终端运行一次 `agy` 完成 Google 官方登录。"
    elif m_rc == 0:
        status.logged_in = True
        status.ready = True
        status.status_detail = "已就绪（已检测到官方 agy 运行时）"
    elif v_rc != 0:
        status.status_detail = f"检测到 agy 但运行异常：{version_line or m_err or '未知错误'}"
    else:
        status.status_detail = f"暂无法获取模型列表（{m_err.splitlines()[0] if m_err else '请确认已完成 agy 登录'}）"
    return status


async def detect_all_cli_providers() -> dict[str, CLIProviderStatus]:
    """Probe all supported P0 official CLIs concurrently."""
    codex_st, agy_st = await asyncio.gather(
        detect_codex_status(),
        detect_antigravity_status(),
    )
    return {
        "codex_cli": codex_st,
        "antigravity_cli": agy_st,
    }


def _normalize_tool_name(raw_name: str) -> str:
    """Normalize CLI/MCP-prefixed tool names back to Course Paper Writer canonical tool names."""
    name = (raw_name or "").strip()
    if not name:
        return "cli_tool"
    for prefix in (
        f"mcp_{MCP_SERVER_NAME}_",
        f"mcp__{MCP_SERVER_NAME}__",
        f"{MCP_SERVER_NAME}/",
        f"{MCP_SERVER_NAME}.",
        f"{MCP_SERVER_NAME}:",
    ):
        if name.startswith(prefix):
            return name[len(prefix) :]
    return name


def _parse_maybe_json_result(raw: Any, *, default_ok: bool = True) -> dict[str, Any]:
    """Parse tool output (often a JSON string or MCP content blocks) into a clean dict for the UI."""
    if isinstance(raw, dict):
        # MCP structured content list: {"content": [{"type": "text", "text": "..."}]}
        if isinstance(raw.get("content"), list):
            texts = [
                str(block.get("text", ""))
                for block in raw["content"]
                if isinstance(block, dict) and block.get("type") == "text"
            ]
            joined = "\n".join(t for t in texts if t).strip()
            if joined:
                parsed = _parse_maybe_json_result(joined, default_ok=not bool(raw.get("isError")))
                return parsed
        out = dict(raw)
        out.setdefault("ok", default_ok)
        return out
    if isinstance(raw, str):
        stripped = raw.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    parsed.setdefault("ok", default_ok)
                    return parsed
            except json.JSONDecodeError:
                pass
        return {"ok": default_ok, "output": stripped[:4000]}
    return {"ok": default_ok, "output": str(raw)[:4000]}


def _collect_generated_files_from_result(result: dict[str, Any], acc: list[str]) -> None:
    if not result.get("ok"):
        return
    for fpath in result.get("generated_files") or []:
        if isinstance(fpath, str) and fpath not in acc:
            acc.append(fpath)
    out_path = result.get("output_path")
    if isinstance(out_path, str) and out_path and out_path not in acc:
        acc.append(out_path)


def build_cli_turn_prompt(
    *,
    prompts: PromptManager,
    settings: Settings,
    state: SessionState,
    user_message: str,
    uploaded_files: list[str],
    is_resume: bool,
) -> str:
    """Assemble either the initial full coursework brief or a compact resume delta for a CLI turn."""
    uploads_dir = (settings.uploads_dir / state.session_id).resolve()
    exports_dir = (settings.exports_dir / state.session_id).resolve()

    if not is_resume:
        system_prompt = prompts.build_system_prompt(state, uploaded_files=uploaded_files)
        cli_addendum = (
            "# Local Official CLI Mode Instructions（桌面端官方 CLI 协作约定）\n"
            f"- 当前会话工作区为独立隔离目录；所有课程领域专属工具已通过 `{MCP_SERVER_NAME}` MCP 服务器挂载："
            "`load_skill`、`update_session_state`、`file_parser`、`academic_search`、`verify_references`、"
            "`profile_dataset`、`web_search`、`python_sandbox`、`document_exporter`、`export_defense_pptx`。\n"
            "- **优先调用上述 MCP 工具**同步全局一致性账本（`update_session_state`）、加载专项写作规范（`load_skill`）、"
            "检索并核验真实文献（`academic_search` / `verify_references`）、剖析数据与导出 Word/LaTeX/PPTX"
            f"（导出目录：`{exports_dir}`；已上传课程资料目录：`{uploads_dir}`）。\n"
            "- **关于关键节点确认**：本模式为单轮委托执行（无弹窗阻塞工具 `confirm_step`）。"
            "当遇到需要学生拍板的门禁（如确认学科大类、课程题目、大纲方向）时，请直接在回复中给出清晰的编号选项并等待学生下一条回复。"
        )
        return (
            f"{system_prompt}\n\n---\n\n{cli_addendum}\n\n---\n\n"
            f"# Student Request（学生当前消息）\n{user_message}"
        )

    # Resuming an existing native Codex thread / Antigravity conversation: only send fresh state delta.
    parts: list[str] = [
        "<session_state_sync>",
        f"当前会话账本最新状态（如有更新请调用 `{MCP_SERVER_NAME}` 的 `update_session_state` 保持同步）：",
        state.render_for_prompt(),
    ]
    if uploaded_files:
        parts.append("当前已上传文件：" + ", ".join(uploaded_files))
    parts.append("</session_state_sync>")
    parts.append("")
    parts.append(user_message)
    return "\n".join(parts)


def prepare_antigravity_workspace(
    *,
    settings: Settings,
    session_id: str,
    approval_mode: str,
) -> tuple[Path, Path]:
    """Write session-scoped `.agents/mcp_config.json` and transient `--settings` file for `agy`.

    Never touches the student's global `~/.gemini/config/mcp_config.json` or `settings.json`.
    """
    workspace = (settings.sandbox_dir / session_id).resolve()
    workspace.mkdir(parents=True, exist_ok=True)

    mcp_cmd, mcp_args, mcp_env = build_mcp_server_spec(
        settings,
        session_id,
        auto_overwrite_exports=(approval_mode == "auto"),
    )

    agents_dir = workspace / ".agents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    mcp_config = {
        "mcpServers": {
            MCP_SERVER_NAME: {
                "command": mcp_cmd,
                "args": mcp_args,
                "env": mcp_env,
                "timeoutSeconds": 180,
                "tools": {name: {"eager": True} for name in _ALL_MCP_TOOLS},
            }
        }
    }
    (agents_dir / "mcp_config.json").write_text(
        json.dumps(mcp_config, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if approval_mode == "strict":
        allow_rules = [f"mcp({MCP_SERVER_NAME}/{name})" for name in _READ_ONLY_MCP_TOOLS]
    else:
        allow_rules = [f"mcp({MCP_SERVER_NAME}/*)"]

    settings_file = workspace / ".cpw_agy_settings.json"
    settings_file.write_text(
        json.dumps({"permissions": {"allow": allow_rules}}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return workspace, settings_file


def build_codex_exec_argv(
    *,
    cmd_prefix: list[str],
    settings: Settings,
    session_id: str,
    workspace: Path,
    approval_mode: str,
    reasoning_effort: str | None = None,
    resume_thread_id: str | None = None,
) -> list[str]:
    """Build safe `shell=False` argv for unmodified official `codex exec` / `codex exec resume`."""
    sandbox_mode = "read-only" if approval_mode == "strict" else "workspace-write"
    mcp_cmd, mcp_args, mcp_env = build_mcp_server_spec(
        settings,
        session_id,
        auto_overwrite_exports=(approval_mode == "auto"),
    )

    config_overrides: list[str] = [
        f"mcp_servers.{MCP_SERVER_NAME}.command={_toml_string(mcp_cmd)}",
        f"mcp_servers.{MCP_SERVER_NAME}.args={_toml_string_array(mcp_args)}",
        'approval_policy="never"',
    ]
    if approval_mode == "strict":
        for tool_name in _READ_ONLY_MCP_TOOLS:
            config_overrides.append(
                f'mcp_servers.{MCP_SERVER_NAME}.tools.{tool_name}.approval_mode="approve"'
            )
    else:
        config_overrides.append(
            f'mcp_servers.{MCP_SERVER_NAME}.default_tools_approval_mode="approve"'
        )
    for env_k, env_v in mcp_env.items():
        config_overrides.append(f"mcp_servers.{MCP_SERVER_NAME}.env.{env_k}={_toml_string(env_v)}")
    if reasoning_effort in {"low", "medium", "high"}:
        config_overrides.append(f'model_reasoning_effort="{reasoning_effort}"')

    if resume_thread_id:
        argv: list[str] = [
            *cmd_prefix,
            "exec",
            "resume",
            "--json",
            "--skip-git-repo-check",
            "-c",
            f'sandbox_mode="{sandbox_mode}"',
        ]
    else:
        argv = [
            *cmd_prefix,
            "exec",
            "--json",
            "--skip-git-repo-check",
            "-C",
            str(workspace),
            "--sandbox",
            sandbox_mode,
        ]
        uploads_dir = (settings.uploads_dir / session_id).resolve()
        if uploads_dir.is_dir():
            argv.extend(["--add-dir", str(uploads_dir)])

    for ov in config_overrides:
        argv.extend(["-c", ov])

    if settings.cli_model.strip():
        argv.extend(["-m", settings.cli_model.strip()])

    if resume_thread_id:
        argv.append(resume_thread_id)

    # Always read the prompt from stdin (`-`) to avoid command-line length limits & shell escaping issues.
    argv.append("-")
    return argv


def build_antigravity_exec_argv(
    *,
    cmd_prefix: list[str],
    settings: Settings,
    session_id: str,
    settings_file: Path,
    reasoning_effort: str | None = None,
    resume_conversation_id: str | None = None,
) -> list[str]:
    """Build safe `shell=False` argv for unmodified official `agy` stream-json headless mode."""
    argv: list[str] = [
        *cmd_prefix,
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--sandbox",
        "--mode",
        "auto",
        "--disable-slash-commands",
        "--settings",
        str(settings_file),
        "--print-timeout",
        f"{max(30, int(settings.cli_timeout_sec))}s",
    ]
    uploads_dir = (settings.uploads_dir / session_id).resolve()
    if uploads_dir.is_dir():
        argv.extend(["--add-dir", str(uploads_dir)])
    if settings.cli_model.strip():
        argv.extend(["--model", settings.cli_model.strip()])
    if reasoning_effort:
        effort_map = {"off": "none", "low": "low", "medium": "medium", "high": "high"}
        mapped = effort_map.get(reasoning_effort)
        if mapped:
            argv.extend(["--effort", mapped])
    if resume_conversation_id:
        argv.extend(["--conversation", resume_conversation_id])
    return argv


class CodexEventParser:
    """Incremental JSONL parser for `codex exec --json` stdout events."""

    def __init__(self) -> None:
        self.thread_id: str | None = None
        self.reply_parts: list[str] = []
        self.tool_events: list[dict[str, Any]] = []
        self.generated_files: list[str] = []
        self.fatal_error: str = ""
        self.warning_errors: list[str] = []
        self._emitted_text_len: dict[str, int] = {}
        self._started_tools: set[str] = set()
        self._stream_started = False

    async def feed_line(
        self,
        raw_line: str,
        *,
        on_stream_start: StreamStartHook | None = None,
        on_token: TokenHook | None = None,
        on_tool_start: ToolStartHook | None = None,
        on_tool_end: ToolEndHook | None = None,
    ) -> None:
        line = raw_line.strip()
        if not line or not line.startswith("{"):
            return
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            return
        if not isinstance(ev, dict):
            return

        ev_type = str(ev.get("type") or "")
        if ev_type == "thread.started":
            tid = ev.get("thread_id")
            if isinstance(tid, str) and tid:
                self.thread_id = tid
            return

        if ev_type == "error":
            msg = str(ev.get("message") or "").strip()
            if msg:
                self.fatal_error = msg
            return

        if ev_type == "turn.failed":
            err_obj = ev.get("error")
            if isinstance(err_obj, dict):
                self.fatal_error = str(err_obj.get("message") or err_obj)
            elif err_obj:
                self.fatal_error = str(err_obj)
            return

        if ev_type not in {"item.started", "item.updated", "item.completed"}:
            return

        item = ev.get("item")
        if not isinstance(item, dict):
            return
        item_id = str(item.get("id") or "")
        item_type = str(item.get("type") or "")

        if item_type == "agent_message":
            text = str(item.get("text") or "")
            prev_len = self._emitted_text_len.get(item_id, 0)
            if len(text) > prev_len:
                delta = text[prev_len:]
                self._emitted_text_len[item_id] = len(text)
                if not self._stream_started:
                    self._stream_started = True
                    if on_stream_start:
                        await on_stream_start()
                if on_token:
                    await on_token(delta)
            if ev_type == "item.completed" and text:
                self.reply_parts.append(text)
            return

        if item_type == "error":
            msg = str(item.get("message") or "").strip()
            if msg:
                self.warning_errors.append(msg)
            return

        if item_type == "mcp_tool_call":
            raw_tool = str(item.get("tool") or item.get("name") or "mcp_tool")
            tool_name = _normalize_tool_name(raw_tool)
            args = item.get("arguments")
            if not isinstance(args, dict):
                args = {"raw": args} if args is not None else {}

            if ev_type == "item.started" or (ev_type == "item.completed" and item_id not in self._started_tools):
                self._started_tools.add(item_id)
                if on_tool_start:
                    await on_tool_start(tool_name, args)

            if ev_type == "item.completed":
                err_obj = item.get("error")
                if err_obj:
                    err_msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj)
                    result = {"ok": False, "error": str(err_msg)}
                else:
                    result = _parse_maybe_json_result(item.get("result"), default_ok=True)
                self.tool_events.append({"tool": tool_name, "args": args, "result": result})
                _collect_generated_files_from_result(result, self.generated_files)
                if on_tool_end:
                    await on_tool_end(tool_name, result)
            return

        if item_type == "command_execution":
            cmd_str = str(item.get("command") or "")
            args = {"command": cmd_str}
            if ev_type == "item.started" or (ev_type == "item.completed" and item_id not in self._started_tools):
                self._started_tools.add(item_id)
                if on_tool_start:
                    await on_tool_start("cli_command", args)
            if ev_type == "item.completed":
                exit_code = item.get("exit_code")
                ok = exit_code in (0, None) and str(item.get("status") or "") != "failed"
                result = {
                    "ok": ok,
                    "exit_code": exit_code,
                    "output": str(item.get("aggregated_output") or "")[:3000],
                }
                self.tool_events.append({"tool": "cli_command", "args": args, "result": result})
                if on_tool_end:
                    await on_tool_end("cli_command", result)
            return

        if item_type == "file_change" and ev_type == "item.completed":
            changes = item.get("changes") or []
            args = {"changes": changes}
            if on_tool_start:
                await on_tool_start("cli_file_change", args)
            result = {"ok": str(item.get("status") or "completed") != "failed", "changes": changes}
            self.tool_events.append({"tool": "cli_file_change", "args": args, "result": result})
            if on_tool_end:
                await on_tool_end("cli_file_change", result)
            return

        if item_type == "web_search":
            args = {"query": str(item.get("query") or "")}
            if ev_type == "item.started" or (ev_type == "item.completed" and item_id not in self._started_tools):
                self._started_tools.add(item_id)
                if on_tool_start:
                    await on_tool_start("web_search", args)
            if ev_type == "item.completed":
                result = {"ok": True, "query": args["query"]}
                self.tool_events.append({"tool": "web_search", "args": args, "result": result})
                if on_tool_end:
                    await on_tool_end("web_search", result)


class AntigravityEventParser:
    """Incremental NDJSON parser for `agy --output-format stream-json` stdout events."""

    def __init__(self) -> None:
        self.conversation_id: str | None = None
        self.streamed_parts: list[str] = []
        self.final_response: str = ""
        self.result_status: str = ""
        self.fatal_error: str = ""
        self.tool_events: list[dict[str, Any]] = []
        self.generated_files: list[str] = []
        self._started_steps: set[int] = set()
        self._stream_started = False

    async def feed_line(
        self,
        raw_line: str,
        *,
        on_stream_start: StreamStartHook | None = None,
        on_token: TokenHook | None = None,
        on_tool_start: ToolStartHook | None = None,
        on_tool_end: ToolEndHook | None = None,
    ) -> None:
        line = raw_line.strip()
        if not line or not line.startswith("{"):
            return
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            return
        if not isinstance(ev, dict):
            return

        ev_name = str(ev.get("event") or "")
        if ev_name == "init":
            cid = ev.get("conversation_id")
            if isinstance(cid, str) and cid:
                self.conversation_id = cid
            return

        if ev_name == "step_update":
            su = ev.get("step_update")
            if not isinstance(su, dict):
                return
            cid = su.get("conversation_id")
            if isinstance(cid, str) and cid:
                self.conversation_id = cid

            step_type = str(su.get("step_type") or "")
            state_str = str(su.get("state") or "")
            step_idx = int(su.get("step_index") or 0)

            if step_type == "agent_response":
                delta = str(su.get("text_delta") or "")
                if delta:
                    if not self._stream_started:
                        self._stream_started = True
                        if on_stream_start:
                            await on_stream_start()
                    self.streamed_parts.append(delta)
                    if on_token:
                        await on_token(delta)
                return

            if step_type == "tool":
                tool_info = su.get("tool_info") if isinstance(su.get("tool_info"), dict) else {}
                raw_name = str(tool_info.get("name") or su.get("tool_name") or "cli_tool")
                params = tool_info.get("parameters")
                if not isinstance(params, dict):
                    params = {}
                if raw_name == "call_mcp_tool" and isinstance(params.get("ToolName"), str):
                    raw_name = params["ToolName"]
                    inner_args = params.get("Arguments")
                    if isinstance(inner_args, dict):
                        params = inner_args
                tool_name = _normalize_tool_name(raw_name)

                if state_str == "ACTIVE" or (state_str == "DONE" and step_idx not in self._started_steps):
                    self._started_steps.add(step_idx)
                    if on_tool_start:
                        await on_tool_start(tool_name, params)

                if state_str == "DONE":
                    err_obj = tool_info.get("error")
                    if err_obj:
                        err_msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj)
                        result = {"ok": False, "error": str(err_msg)}
                    else:
                        result = _parse_maybe_json_result(tool_info.get("output", ""), default_ok=True)
                    self.tool_events.append({"tool": tool_name, "args": params, "result": result})
                    _collect_generated_files_from_result(result, self.generated_files)
                    if on_tool_end:
                        await on_tool_end(tool_name, result)
            return

        if ev_name == "result":
            res = ev.get("result")
            if not isinstance(res, dict):
                return
            cid = res.get("conversation_id")
            if isinstance(cid, str) and cid:
                self.conversation_id = cid
            self.result_status = str(res.get("status") or "")
            self.final_response = str(res.get("response") or "")
            if self.result_status and self.result_status != "SUCCESS":
                self.fatal_error = str(res.get("error") or f"Antigravity CLI 执行状态异常：{self.result_status}")
            elif self.final_response and not self.streamed_parts:
                if not self._stream_started:
                    self._stream_started = True
                    if on_stream_start:
                        await on_stream_start()
                self.streamed_parts.append(self.final_response)
                if on_token:
                    await on_token(self.final_response)


class CLIAgentRunner:
    """Desktop-only runner delegating coursework turns to official Codex or Antigravity CLIs."""

    def __init__(
        self,
        settings: Settings,
        prompts: PromptManager,
        store: SQLiteSessionStore,
    ) -> None:
        self.settings = settings
        self.prompts = prompts
        self.store = store

    async def run_turn(
        self,
        *,
        provider: CLIProviderId,
        state: SessionState,
        user_message: str,
        uploaded_files: list[str],
        approval_mode: str = "confirm",
        reasoning_effort: str | None = None,
        on_stream_start: StreamStartHook | None = None,
        on_token: TokenHook | None = None,
        on_stream_end: StreamEndHook | None = None,
        on_tool_start: ToolStartHook | None = None,
        on_tool_end: ToolEndHook | None = None,
    ) -> CLITurnOutput:
        if not self.settings.desktop_mode:
            raise PermissionError("本地官方 CLI 模式仅允许在单机桌面客户端使用，多人 Web 服务已禁用此功能。")
        if provider not in CLI_PROVIDER_IDS:
            raise ValueError(f"不支持的 CLI 后端：{provider}")

        async with _CLI_TURN_LOCK:
            if provider == "codex_cli":
                return await self._run_codex_turn(
                    state=state,
                    user_message=user_message,
                    uploaded_files=uploaded_files,
                    approval_mode=approval_mode,
                    reasoning_effort=reasoning_effort,
                    on_stream_start=on_stream_start,
                    on_token=on_token,
                    on_stream_end=on_stream_end,
                    on_tool_start=on_tool_start,
                    on_tool_end=on_tool_end,
                )
            return await self._run_antigravity_turn(
                state=state,
                user_message=user_message,
                uploaded_files=uploaded_files,
                approval_mode=approval_mode,
                reasoning_effort=reasoning_effort,
                on_stream_start=on_stream_start,
                on_token=on_token,
                on_stream_end=on_stream_end,
                on_tool_start=on_tool_start,
                on_tool_end=on_tool_end,
            )

    async def _run_codex_turn(
        self,
        *,
        state: SessionState,
        user_message: str,
        uploaded_files: list[str],
        approval_mode: str,
        reasoning_effort: str | None,
        on_stream_start: StreamStartHook | None,
        on_token: TokenHook | None,
        on_stream_end: StreamEndHook | None,
        on_tool_start: ToolStartHook | None,
        on_tool_end: ToolEndHook | None,
        _retry_fresh: bool = False,
    ) -> CLITurnOutput:
        found = resolve_codex_command()
        if not found:
            raise RuntimeError("未检测到本机官方 `codex` CLI。请先安装 `@openai/codex` 并在终端运行 `codex login`。")
        cmd_prefix, _ = found

        workspace = (self.settings.sandbox_dir / state.session_id).resolve()
        workspace.mkdir(parents=True, exist_ok=True)
        prior_thread = None if _retry_fresh else (state.cli_threads.get("codex") or None)

        prompt = build_cli_turn_prompt(
            prompts=self.prompts,
            settings=self.settings,
            state=state,
            user_message=user_message,
            uploaded_files=uploaded_files,
            is_resume=bool(prior_thread),
        )
        argv = build_codex_exec_argv(
            cmd_prefix=cmd_prefix,
            settings=self.settings,
            session_id=state.session_id,
            workspace=workspace,
            approval_mode=approval_mode,
            reasoning_effort=reasoning_effort,
            resume_thread_id=prior_thread,
        )

        parser = CodexEventParser()
        rc, stderr_text = await self._execute_streaming_cli(
            argv=argv,
            cwd=workspace,
            stdin_payload=prompt.encode("utf-8"),
            line_handler=lambda line: parser.feed_line(
                line,
                on_stream_start=on_stream_start,
                on_token=on_token,
                on_tool_start=on_tool_start,
                on_tool_end=on_tool_end,
            ),
        )

        # If a persisted thread ID was pruned externally, cleanly retry once as a fresh thread.
        if prior_thread and not _retry_fresh and (rc != 0 or parser.fatal_error) and not parser.reply_parts:
            err_hint = (parser.fatal_error + "\n" + stderr_text).lower()
            if any(k in err_hint for k in ("not found", "no such", "unknown thread", "invalid session", "missing")):
                state.cli_threads.pop("codex", None)
                return await self._run_codex_turn(
                    state=state,
                    user_message=user_message,
                    uploaded_files=uploaded_files,
                    approval_mode=approval_mode,
                    reasoning_effort=reasoning_effort,
                    on_stream_start=on_stream_start,
                    on_token=on_token,
                    on_stream_end=on_stream_end,
                    on_tool_start=on_tool_start,
                    on_tool_end=on_tool_end,
                    _retry_fresh=True,
                )

        reply = "\n\n".join(p.strip() for p in parser.reply_parts if p.strip()).strip()
        if parser.fatal_error and not reply:
            raise RuntimeError(f"Codex CLI 执行失败：{parser.fatal_error}")
        if rc != 0 and not reply:
            detail = parser.fatal_error or (parser.warning_errors[-1] if parser.warning_errors else "") or stderr_text
            raise RuntimeError(f"Codex CLI 退出异常（code={rc}）：{detail[:500] or '请确认已完成 codex login'}")

        if parser._stream_started and on_stream_end:
            await on_stream_end(reply)

        return CLITurnOutput(
            reply=reply,
            thread_id=parser.thread_id or prior_thread,
            tool_events=parser.tool_events,
            generated_files=parser.generated_files,
        )

    async def _run_antigravity_turn(
        self,
        *,
        state: SessionState,
        user_message: str,
        uploaded_files: list[str],
        approval_mode: str,
        reasoning_effort: str | None,
        on_stream_start: StreamStartHook | None,
        on_token: TokenHook | None,
        on_stream_end: StreamEndHook | None,
        on_tool_start: ToolStartHook | None,
        on_tool_end: ToolEndHook | None,
        _retry_fresh: bool = False,
    ) -> CLITurnOutput:
        found = resolve_antigravity_command()
        if not found:
            raise RuntimeError("未检测到本机官方 `agy`（Antigravity CLI）。请先安装并在终端运行 `agy` 完成登录。")
        cmd_prefix, _ = found

        workspace, settings_file = prepare_antigravity_workspace(
            settings=self.settings,
            session_id=state.session_id,
            approval_mode=approval_mode,
        )
        prior_conv = None if _retry_fresh else (state.cli_threads.get("antigravity") or None)

        prompt = build_cli_turn_prompt(
            prompts=self.prompts,
            settings=self.settings,
            state=state,
            user_message=user_message,
            uploaded_files=uploaded_files,
            is_resume=bool(prior_conv),
        )
        argv = build_antigravity_exec_argv(
            cmd_prefix=cmd_prefix,
            settings=self.settings,
            session_id=state.session_id,
            settings_file=settings_file,
            reasoning_effort=reasoning_effort,
            resume_conversation_id=prior_conv,
        )
        stdin_event = json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"

        parser = AntigravityEventParser()
        rc, stderr_text = await self._execute_streaming_cli(
            argv=argv,
            cwd=workspace,
            stdin_payload=stdin_event.encode("utf-8"),
            line_handler=lambda line: parser.feed_line(
                line,
                on_stream_start=on_stream_start,
                on_token=on_token,
                on_tool_start=on_tool_start,
                on_tool_end=on_tool_end,
            ),
        )

        if prior_conv and not _retry_fresh and (rc != 0 or parser.fatal_error) and not parser.streamed_parts:
            err_hint = (parser.fatal_error + "\n" + stderr_text).lower()
            if any(k in err_hint for k in ("not found", "conversation", "unknown", "expired")):
                state.cli_threads.pop("antigravity", None)
                return await self._run_antigravity_turn(
                    state=state,
                    user_message=user_message,
                    uploaded_files=uploaded_files,
                    approval_mode=approval_mode,
                    reasoning_effort=reasoning_effort,
                    on_stream_start=on_stream_start,
                    on_token=on_token,
                    on_stream_end=on_stream_end,
                    on_tool_start=on_tool_start,
                    on_tool_end=on_tool_end,
                    _retry_fresh=True,
                )

        reply = ("".join(parser.streamed_parts) or parser.final_response).strip()
        if parser.fatal_error and not reply:
            raise RuntimeError(f"Antigravity CLI 执行失败：{parser.fatal_error}")
        if rc != 0 and not reply:
            detail = parser.fatal_error or stderr_text
            raise RuntimeError(f"Antigravity CLI 退出异常（code={rc}）：{detail[:500] or '请确认已在终端运行 agy 登录'}")

        if parser._stream_started and on_stream_end:
            await on_stream_end(reply)

        return CLITurnOutput(
            reply=reply,
            thread_id=parser.conversation_id or prior_conv,
            tool_events=parser.tool_events,
            generated_files=parser.generated_files,
        )

    async def _execute_streaming_cli(
        self,
        *,
        argv: list[str],
        cwd: Path,
        stdin_payload: bytes,
        line_handler: Callable[[str], Awaitable[None]],
    ) -> tuple[int, str]:
        """Spawn official CLI subprocess with `shell=False`, stream stdout lines, and kill tree on cancel."""
        env = os.environ.copy()
        env.setdefault("PYTHONIOENCODING", "utf-8")
        env.setdefault("PYTHONUTF8", "1")
        env.setdefault("NO_COLOR", "1")

        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=str(cwd),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
            **_subprocess_creation_kwargs(),
        )

        stderr_chunks: list[str] = []

        async def _drain_stderr() -> None:
            assert proc.stderr is not None
            while True:
                chunk = await proc.stderr.read(4096)
                if not chunk:
                    break
                if sum(len(c) for c in stderr_chunks) < 16_000:
                    stderr_chunks.append(chunk.decode("utf-8", errors="replace"))

        async def _read_stdout_lines() -> None:
            assert proc.stdout is not None
            # Read arbitrarily long JSONL lines safely without hitting asyncio's 64KB readline limit.
            buf = bytearray()
            while True:
                chunk = await proc.stdout.read(8192)
                if not chunk:
                    break
                buf.extend(chunk)
                while True:
                    nl = buf.find(b"\n")
                    if nl < 0:
                        break
                    line_bytes = bytes(buf[:nl])
                    del buf[: nl + 1]
                    await line_handler(line_bytes.decode("utf-8", errors="replace"))
            if buf:
                await line_handler(bytes(buf).decode("utf-8", errors="replace"))

        stderr_task = asyncio.create_task(_drain_stderr())
        try:
            assert proc.stdin is not None
            proc.stdin.write(stdin_payload)
            await proc.stdin.drain()
            proc.stdin.close()
            try:
                await proc.stdin.wait_closed()
            except Exception:
                pass

            await asyncio.wait_for(
                asyncio.gather(_read_stdout_lines(), stderr_task, proc.wait()),
                timeout=max(30.0, float(self.settings.cli_timeout_sec)),
            )
            return int(proc.returncode or 0), "".join(stderr_chunks).strip()
        except asyncio.TimeoutError as exc:
            await _terminate_process_tree(proc)
            stderr_task.cancel()
            raise RuntimeError(
                f"本地官方 CLI 执行超时（>{int(self.settings.cli_timeout_sec)} 秒），已安全终止子进程。"
            ) from exc
        except asyncio.CancelledError:
            await _terminate_process_tree(proc)
            stderr_task.cancel()
            raise
        except Exception:
            await _terminate_process_tree(proc)
            stderr_task.cancel()
            raise
