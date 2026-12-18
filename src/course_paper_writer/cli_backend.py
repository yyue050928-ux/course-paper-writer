"""Safe desktop-only subprocess runner for unmodified official local CLIs (Codex, Antigravity & Doubao).

Compliance & anti-ban design principles:
1. Hard-gated to `settings.desktop_mode == True` (strictly single-user local desktop usage;
   multi-user web deployments can never invoke local CLI subprocesses).
2. Invokes only unmodified official CLI binaries discovered on the student's machine
   (`codex` / `agy` / `doubao`), without reading, copying, proxying, or spoofing any auth tokens.
3. Delegates each student turn as a native agent session (not a raw completion proxy) inside
   an isolated per-session sandbox directory, attaching Course Paper Writer domain tools
   exclusively via standard local stdio MCP or local single-shot bridge (`course_paper_writer.mcp_bridge`).
4. Enforces single-flight execution per workspace, `shell=False`, sandbox flags, and full
   process-tree termination on cancellation or timeout.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from course_paper_writer import __version__
from course_paper_writer.config import Settings
from course_paper_writer.mcp_bridge import MCP_SERVER_NAME, build_mcp_server_spec
from course_paper_writer.prompts import PromptManager
from course_paper_writer.state import SessionState, SQLiteSessionStore

CLIProviderId = Literal["codex_cli", "antigravity_cli", "doubao_cli"]
CLI_PROVIDER_IDS: frozenset[str] = frozenset({"codex_cli", "antigravity_cli", "doubao_cli"})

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
    "parse_assignment_brief",
    "file_parser",
    "academic_search",
    "textbook_search",
    "verify_references",
    "profile_dataset",
    "web_search",
    "save_section_draft",
    "read_section_draft",
    "run_independent_review",
    "resolve_review_issue",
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
    description: str = ""
    is_default: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "description": self.description,
            "is_default": self.is_default,
        }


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
class CLIQuotaBucket:
    id: str
    label: str
    window: str
    remaining_percent: float
    used_percent: float
    reset_at: str = ""
    reset_hint: str = ""
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "window": self.window,
            "remaining_percent": self.remaining_percent,
            "used_percent": self.used_percent,
            "reset_at": self.reset_at,
            "reset_hint": self.reset_hint,
            "description": self.description,
        }


@dataclass(slots=True)
class CLIQuotaGroup:
    name: str
    description: str = ""
    buckets: list[CLIQuotaBucket] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "buckets": [b.to_dict() for b in self.buckets],
        }


@dataclass(slots=True)
class CLIQuotaInfo:
    provider: CLIProviderId
    display_name: str
    available: bool = False
    plan_label: str = ""
    summary: str = ""
    note: str = ""
    credits_label: str = ""
    source: str = ""
    fetched_at: str = ""
    groups: list[CLIQuotaGroup] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "display_name": self.display_name,
            "available": self.available,
            "plan_label": self.plan_label,
            "summary": self.summary,
            "note": self.note,
            "credits_label": self.credits_label,
            "source": self.source,
            "fetched_at": self.fetched_at,
            "groups": [g.to_dict() for g in self.groups],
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


def resolve_doubao_command() -> tuple[list[str], str] | None:
    """Resolve official ByteDance Doubao CLI (`@bytedance/doubao-cli`) into a safe `shell=False` prefix.

    On Windows, npm installs a `doubao.cmd` / `doubao.ps1` shim pointing at
    `node_modules/@bytedance/doubao-cli/scripts/run.cjs`. Executing `node <run.cjs>`
    directly avoids `cmd.exe` argument quoting quirks while preserving official runtime env.
    """
    raw = shutil.which("doubao")
    if not raw:
        return None
    resolved = Path(raw).resolve()
    if sys.platform == "win32" and resolved.suffix.lower() in {".cmd", ".bat", ".ps1"}:
        run_cjs = (
            resolved.parent
            / "node_modules"
            / "@bytedance"
            / "doubao-cli"
            / "scripts"
            / "run.cjs"
        )
        if run_cjs.is_file():
            bundled_node = resolved.parent / "node.exe"
            node_exe = str(bundled_node) if bundled_node.is_file() else (shutil.which("node") or "")
            if node_exe:
                return [node_exe, str(run_cjs)], str(resolved)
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


def parse_codex_models_payload(payload: dict[str, Any]) -> list[CLIModelOption]:
    """Parse `codex app-server --stdio` `model/list` JSON-RPC result into selectable models."""
    raw_items = payload.get("data")
    if not isinstance(raw_items, list):
        return []
    options: list[CLIModelOption] = []
    seen: set[str] = set()
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        if item.get("hidden") is True:
            continue
        model_id = str(item.get("model") or item.get("id") or "").strip()
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        label = str(item.get("displayName") or model_id).strip() or model_id
        desc = str(item.get("description") or "").strip()
        is_default = bool(item.get("isDefault"))
        options.append(
            CLIModelOption(
                id=model_id,
                label=label,
                description=desc,
                is_default=is_default,
            )
        )
    options.sort(key=lambda m: (0 if m.is_default else 1))
    return options


async def fetch_codex_models(cmd_prefix: list[str] | None = None) -> list[CLIModelOption]:
    """Query available models from official Codex CLI via ephemeral `codex app-server --stdio` JSON-RPC."""
    prefix = cmd_prefix
    if not prefix:
        found = resolve_codex_command()
        if not found:
            return []
        prefix, _ = found

    proc: asyncio.subprocess.Process | None = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *prefix,
            "app-server",
            "--stdio",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **_subprocess_creation_kwargs(),
        )
        assert proc.stdin is not None and proc.stdout is not None
        messages = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"clientInfo": {"name": "course-paper-writer", "version": __version__}},
            },
            {"jsonrpc": "2.0", "method": "initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "model/list", "params": {}},
        ]
        for msg in messages:
            proc.stdin.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        await proc.stdin.drain()

        deadline = time.monotonic() + 8.0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return []
            raw_line = await asyncio.wait_for(proc.stdout.readline(), timeout=remaining)
            if not raw_line:
                return []
            line_str = raw_line.decode("utf-8", errors="replace").strip()
            if not line_str or not line_str.startswith("{"):
                continue
            try:
                obj = json.loads(line_str)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict) or obj.get("id") != 2:
                continue
            if "error" in obj:
                return []
            result = obj.get("result")
            return parse_codex_models_payload(result if isinstance(result, dict) else {})
    except Exception:
        return []
    finally:
        if proc is not None:
            if proc.stdin is not None:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
            await _terminate_process_tree(proc)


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
        status.models = await fetch_codex_models(prefix)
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


def parse_doubao_models_output(raw_text: str) -> list[CLIModelOption]:
    """Parse `doubao model list --json` output into selectable `CLIModelOption` entries."""
    payload: dict[str, Any] | None = None
    for line in raw_text.splitlines():
        cleaned = line.strip()
        if not cleaned or not cleaned.startswith("{"):
            continue
        try:
            obj = json.loads(cleaned)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("type") == "result":
            payload = obj
            break
    if payload is None:
        return []
    result = payload.get("result")
    if not isinstance(result, dict):
        return []
    raw_models = result.get("models")
    if not isinstance(raw_models, list):
        return []

    options: list[CLIModelOption] = []
    seen: set[str] = set()
    for item in raw_models:
        if not isinstance(item, dict):
            continue
        model_id = str(item.get("id") or "").strip()
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        label = str(item.get("name") or model_id).strip() or model_id
        is_default = bool(item.get("is_default"))
        efforts = item.get("efforts")
        desc = ""
        if isinstance(efforts, list) and efforts:
            effort_str = " / ".join(str(e).strip() for e in efforts if str(e).strip())
            if effort_str:
                desc = f"推理强度：{effort_str}"
        options.append(
            CLIModelOption(
                id=model_id,
                label=label,
                description=desc,
                is_default=is_default,
            )
        )
    options.sort(key=lambda m: (0 if m.is_default else 1))
    return options


async def detect_doubao_status() -> CLIProviderStatus:
    """Detect official ByteDance Doubao CLI installation, auth status, and available models."""
    status = CLIProviderStatus(
        provider="doubao_cli",
        display_name="豆包 CLI",
        binary_name="doubao",
        install_hint="npm install -g @bytedance/doubao-cli --foreground-scripts",
        login_hint="doubao login",
    )
    found = resolve_doubao_command()
    if not found:
        status.status_detail = "未检测到本机 doubao 命令，请先安装官方 @bytedance/doubao-cli。"
        return status

    prefix, display_path = found
    status.installed = True
    status.binary_path = display_path

    (v_rc, v_out, v_err), (a_rc, a_out, a_err) = await asyncio.gather(
        _run_probe_cmd([*prefix, "--version"], timeout_sec=8.0),
        _run_probe_cmd([*prefix, "auth", "status"], timeout_sec=10.0),
    )

    version_line = (v_out or v_err).splitlines()[0].strip() if (v_out or v_err) else ""
    status.version = version_line

    auth_text = "\n".join(part for part in (a_out, a_err) if part).strip()
    lower = auth_text.lower()
    is_logged_in = (
        a_rc == 0
        and any(tok in auth_text or tok in lower for tok in ("登录成功", "已通过验证", "logged in", "authenticated"))
        and not any(tok in auth_text or tok in lower for tok in ("未登录", "尚未登录", "not logged in"))
    )

    if is_logged_in:
        status.logged_in = True
        status.ready = True
        m_rc, m_out, _m_err = await _run_probe_cmd([*prefix, "model", "list", "--json"], timeout_sec=14.0)
        models = parse_doubao_models_output(m_out) if m_rc == 0 else []
        status.models = models
        if models:
            status.status_detail = f"已就绪（已登录，检测到 {len(models)} 个可用模型）"
        else:
            status.status_detail = "已就绪（豆包官方账号已验证）"
    elif v_rc != 0:
        status.status_detail = f"检测到 doubao 但运行异常：{version_line or a_err or '未知错误'}"
    else:
        status.logged_in = False
        status.ready = False
        status.status_detail = "已安装但尚未登录，请在终端运行 `doubao login` 扫码完成官方授权。"
    return status


async def detect_all_cli_providers() -> dict[str, CLIProviderStatus]:
    """Probe all supported official CLIs concurrently."""
    codex_st, agy_st, doubao_st = await asyncio.gather(
        detect_codex_status(),
        detect_antigravity_status(),
        detect_doubao_status(),
    )
    return {
        "codex_cli": codex_st,
        "antigravity_cli": agy_st,
        "doubao_cli": doubao_st,
    }


# ---------------------------------------------------------------------------
# Official Read-Only CLI Quota / Rate-Limit Probes (Desktop Only)
# ---------------------------------------------------------------------------

_CLI_QUOTA_CACHE_TTL_SEC = 45.0
_CLI_QUOTA_CACHE: tuple[float, dict[str, CLIQuotaInfo]] | None = None

_CODEX_PLAN_LABELS: dict[str, str] = {
    "free": "ChatGPT Free",
    "go": "ChatGPT Go",
    "plus": "ChatGPT Plus",
    "pro": "ChatGPT Pro",
    "prolite": "ChatGPT Pro Lite",
    "promax": "ChatGPT Pro Max",
    "team": "ChatGPT Team",
    "business": "ChatGPT Business",
    "enterprise": "ChatGPT Enterprise",
    "edu": "ChatGPT Edu",
    "edu_plus": "ChatGPT Edu Plus",
    "edu_pro": "ChatGPT Edu Pro",
}

_AGY_GROUP_LABELS: dict[str, str] = {
    "gemini models": "Gemini 系列模型",
    "claude and gpt models": "Claude / GPT 系列模型",
}


def clear_cli_quota_cache() -> None:
    """Clear the in-memory CLI quota snapshot cache."""
    global _CLI_QUOTA_CACHE
    _CLI_QUOTA_CACHE = None


def _utc_now(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso_utc(raw: str) -> datetime | None:
    text = (raw or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_reset_hint(reset_dt: datetime | None, *, now: datetime | None = None) -> str:
    if reset_dt is None:
        return ""
    ref = _utc_now(now)
    secs = int((reset_dt - ref).total_seconds())
    if secs <= 60:
        return "即将刷新"
    total_mins = secs // 60
    if total_mins < 60:
        return f"约 {total_mins} 分钟后刷新"
    total_hours, mins = divmod(total_mins, 60)
    if total_hours < 24:
        return f"约 {total_hours} 小时 {mins} 分后刷新" if mins else f"约 {total_hours} 小时后刷新"
    days, hours = divmod(total_hours, 24)
    return f"约 {days} 天 {hours} 小时后刷新" if hours else f"约 {days} 天后刷新"


def _format_codex_window(duration_mins: int | None, fallback_slot: str) -> tuple[str, str]:
    if isinstance(duration_mins, int) and duration_mins > 0:
        if duration_mins < 60:
            return f"{duration_mins}m", f"{duration_mins} 分钟窗口"
        if duration_mins == 300:
            return "5h", "5 小时窗口"
        if duration_mins < 1440 and duration_mins % 60 == 0:
            hrs = duration_mins // 60
            return f"{hrs}h", f"{hrs} 小时窗口"
        if duration_mins == 10080:
            return "weekly", "每周窗口"
        if duration_mins == 43200:
            return "30d", "30 天窗口"
        if duration_mins % 1440 == 0:
            days = duration_mins // 1440
            return f"{days}d", f"{days} 天窗口"
        hrs = max(1, round(duration_mins / 60))
        return f"{hrs}h", f"约 {hrs} 小时窗口"
    if fallback_slot == "primary":
        return "primary", "主窗口额度"
    return "secondary", "周期窗口额度"


def _format_pct_short(value: float) -> str:
    rounded = round(value, 1)
    if abs(rounded - round(rounded)) < 0.05:
        return f"{int(round(rounded))}%"
    return f"{rounded:.1f}%"


def _build_quota_summary(groups: list[CLIQuotaGroup]) -> str:
    parts: list[str] = []
    for grp in groups:
        if not grp.buckets:
            continue
        short_group = grp.name
        if "Gemini" in short_group:
            short_group = "Gemini"
        elif "Claude" in short_group:
            short_group = "Claude/GPT"
        elif short_group == "Codex 订阅额度":
            short_group = ""
        bucket_bits: list[str] = []
        for b in grp.buckets[:2]:
            win_tag = "周" if b.window == "weekly" else b.window
            bucket_bits.append(f"{win_tag} {_format_pct_short(b.remaining_percent)}")
        joined = " / ".join(bucket_bits)
        parts.append(f"{short_group} {joined}".strip())
    return " · ".join(parts)


def parse_antigravity_usage_output(
    raw_text: str,
    *,
    now: datetime | None = None,
) -> CLIQuotaInfo:
    """Parse official `agy usage --json` (or TSV fallback) into unified `CLIQuotaInfo`."""
    ref_now = _utc_now(now)
    info = CLIQuotaInfo(
        provider="antigravity_cli",
        display_name="Google Antigravity CLI",
        plan_label="Google Antigravity",
        source="agy usage --json",
        fetched_at=_iso_utc(ref_now),
    )
    text = (raw_text or "").strip()
    if not text:
        info.note = "官方 agy usage 未返回额度信息。"
        return info

    # 1. Try structured JSON output from `agy usage --json`
    parsed_json: dict[str, Any] | None = None
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            parsed_json = obj
    except json.JSONDecodeError:
        for line in reversed(text.splitlines()):
            s = line.strip()
            if s.startswith("{") and s.endswith("}"):
                try:
                    obj = json.loads(s)
                    if isinstance(obj, dict):
                        parsed_json = obj
                        break
                except json.JSONDecodeError:
                    continue

    if parsed_json is not None:
        cmd_data = (parsed_json.get("command") or {}).get("data")
        if isinstance(cmd_data, dict) and isinstance(cmd_data.get("groups"), list):
            groups: list[CLIQuotaGroup] = []
            for raw_grp in cmd_data["groups"]:
                if not isinstance(raw_grp, dict):
                    continue
                raw_name = str(raw_grp.get("name") or "").strip() or "Antigravity 模型"
                display_grp = _AGY_GROUP_LABELS.get(raw_name.lower(), raw_name)
                raw_desc = str(raw_grp.get("description") or "").strip()
                if raw_desc.lower().startswith("models within this group:"):
                    raw_desc = "含模型：" + raw_desc.split(":", 1)[1].strip()
                buckets: list[CLIQuotaBucket] = []
                for idx, raw_b in enumerate(raw_grp.get("buckets") or []):
                    if not isinstance(raw_b, dict):
                        continue
                    frac = raw_b.get("remaining_fraction")
                    if not isinstance(frac, (int, float)):
                        continue
                    clamped = max(0.0, min(1.0, float(frac)))
                    rem_pct = round(clamped * 100.0, 1)
                    used_pct = round(100.0 - rem_pct, 1)
                    win = str(raw_b.get("window") or "").strip() or f"w{idx}"
                    if win == "5h":
                        label = "5 小时额度"
                    elif win == "weekly":
                        label = "每周额度"
                    else:
                        label = str(raw_b.get("name") or win).strip()
                    reset_raw = str(raw_b.get("reset_time") or "").strip()
                    reset_dt = _parse_iso_utc(reset_raw)
                    buckets.append(
                        CLIQuotaBucket(
                            id=str(raw_b.get("id") or f"{raw_name}-{win}-{idx}"),
                            label=label,
                            window=win,
                            remaining_percent=rem_pct,
                            used_percent=used_pct,
                            reset_at=_iso_utc(reset_dt) if reset_dt else reset_raw,
                            reset_hint=_format_reset_hint(reset_dt, now=ref_now),
                            description=str(raw_b.get("description") or "").strip(),
                        )
                    )
                if buckets:
                    groups.append(CLIQuotaGroup(name=display_grp, description=raw_desc, buckets=buckets))
            if groups:
                info.available = True
                info.groups = groups
                info.summary = _build_quota_summary(groups)
                return info

    # 2. Fallback: parse TSV lines from plain `agy usage`
    # Example: "Gemini Models\tFive Hour Limit Remaining\t74%\t2026-12-12T12:46:02Z"
    grouped: dict[str, CLIQuotaGroup] = {}
    for idx, line in enumerate(text.splitlines()):
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) < 3:
            continue
        raw_name, raw_bucket, raw_pct = parts[0], parts[1], parts[2]
        m = re.search(r"(\d+(?:\.\d+)?)\s*%", raw_pct)
        if not m:
            continue
        rem_pct = round(max(0.0, min(100.0, float(m.group(1)))), 1)
        used_pct = round(100.0 - rem_pct, 1)
        lower_b = raw_bucket.lower()
        if "five hour" in lower_b or "5-hour" in lower_b or "5h" in lower_b:
            win, label = "5h", "5 小时额度"
        elif "week" in lower_b:
            win, label = "weekly", "每周额度"
        else:
            win, label = f"b{idx}", raw_bucket
        reset_raw = parts[3] if len(parts) >= 4 else ""
        reset_dt = _parse_iso_utc(reset_raw)
        display_grp = _AGY_GROUP_LABELS.get(raw_name.lower(), raw_name)
        grp = grouped.setdefault(display_grp, CLIQuotaGroup(name=display_grp))
        grp.buckets.append(
            CLIQuotaBucket(
                id=f"agy-{len(grouped)}-{len(grp.buckets)}",
                label=label,
                window=win,
                remaining_percent=rem_pct,
                used_percent=used_pct,
                reset_at=_iso_utc(reset_dt) if reset_dt else reset_raw,
                reset_hint=_format_reset_hint(reset_dt, now=ref_now),
            )
        )

    if grouped:
        info.available = True
        info.source = "agy usage"
        info.groups = list(grouped.values())
        info.summary = _build_quota_summary(info.groups)
        return info

    info.note = "未能解析 agy usage 返回内容，请确认 Antigravity CLI 已登录并更新到最新版本。"
    return info


def parse_codex_rate_limits_payload(
    payload: dict[str, Any],
    *,
    now: datetime | None = None,
) -> CLIQuotaInfo:
    """Parse official Codex `account/rateLimits/read` JSON-RPC result into `CLIQuotaInfo`."""
    ref_now = _utc_now(now)
    info = CLIQuotaInfo(
        provider="codex_cli",
        display_name="OpenAI Codex CLI",
        source="codex app-server (account/rateLimits/read)",
        fetched_at=_iso_utc(ref_now),
    )
    if not isinstance(payload, dict):
        info.note = "Codex CLI 未返回有效的额度数据结构。"
        return info

    raw_snapshots: list[tuple[str, dict[str, Any]]] = []
    by_id = payload.get("rateLimitsByLimitId")
    if isinstance(by_id, dict) and by_id:
        # Keep canonical "codex" bucket first if present
        ordered_keys = sorted(by_id.keys(), key=lambda k: (0 if k == "codex" else 1, k))
        for key in ordered_keys:
            snap = by_id.get(key)
            if isinstance(snap, dict):
                raw_snapshots.append((str(key), snap))
    elif isinstance(payload.get("rateLimits"), dict):
        snap = payload["rateLimits"]
        raw_snapshots.append((str(snap.get("limitId") or "codex"), snap))

    groups: list[CLIQuotaGroup] = []
    plan_label = ""
    credits_label = ""
    notes: list[str] = []

    if payload.get("ordinaryUsageAllowed") is False:
        notes.append("当前订阅额度已触达上限，建议暂时切换其他 CLI 或等待窗口刷新。")

    for limit_key, snap in raw_snapshots:
        raw_plan = str(snap.get("planType") or "").strip().lower()
        if raw_plan and not plan_label:
            plan_label = _CODEX_PLAN_LABELS.get(raw_plan, f"ChatGPT {raw_plan.title()}")

        credits = snap.get("credits")
        if isinstance(credits, dict) and not credits_label:
            if credits.get("unlimited"):
                credits_label = "附加额度：无限制"
            elif credits.get("hasCredits") and credits.get("balance") not in (None, ""):
                credits_label = f"附加余额：{credits['balance']}"

        if snap.get("spendControlReached") is True or snap.get("rateLimitReachedType"):
            warn = "已触发速率或消费上限，请等待窗口重置或合理分流任务。"
            if warn not in notes:
                notes.append(warn)

        raw_limit_name = str(snap.get("limitName") or "").strip()
        if raw_limit_name:
            group_name = raw_limit_name
        elif limit_key == "codex":
            group_name = "Codex 订阅额度"
        else:
            group_name = f"Codex ({limit_key})"

        group_desc = f"当前套餐：{plan_label}" if plan_label else ""
        buckets: list[CLIQuotaBucket] = []
        for slot in ("primary", "secondary"):
            win_obj = snap.get(slot)
            if not isinstance(win_obj, dict):
                continue
            used_raw = win_obj.get("usedPercent")
            if not isinstance(used_raw, (int, float)):
                continue
            used_pct = round(max(0.0, min(100.0, float(used_raw))), 1)
            rem_pct = round(100.0 - used_pct, 1)
            dur = win_obj.get("windowDurationMins")
            win_code, win_label = _format_codex_window(dur if isinstance(dur, int) else None, slot)
            reset_ts = win_obj.get("resetsAt")
            reset_dt = (
                datetime.fromtimestamp(int(reset_ts), tz=timezone.utc)
                if isinstance(reset_ts, (int, float)) and reset_ts > 0
                else None
            )
            buckets.append(
                CLIQuotaBucket(
                    id=f"{limit_key}-{slot}",
                    label=win_label,
                    window=win_code,
                    remaining_percent=rem_pct,
                    used_percent=used_pct,
                    reset_at=_iso_utc(reset_dt) if reset_dt else "",
                    reset_hint=_format_reset_hint(reset_dt, now=ref_now),
                )
            )
        if buckets:
            groups.append(CLIQuotaGroup(name=group_name, description=group_desc, buckets=buckets))

    info.plan_label = plan_label
    info.credits_label = credits_label
    if groups:
        info.available = True
        info.groups = groups
        info.summary = _build_quota_summary(groups)
        info.note = " ".join(notes)
    else:
        info.available = False
        info.note = (
            " ".join(notes)
            or "当前 Codex 账号未返回订阅时间窗口额度（若使用 OpenAI API Key 登录，请在 OpenAI 控制台查看余额）。"
        )
    return info


async def fetch_codex_quota(*, now: datetime | None = None) -> CLIQuotaInfo:
    """Query official Codex CLI rate limits via ephemeral `codex app-server --stdio` JSON-RPC."""
    ref_now = _utc_now(now)
    found = resolve_codex_command()
    if not found:
        return CLIQuotaInfo(
            provider="codex_cli",
            display_name="OpenAI Codex CLI",
            available=False,
            note="未检测到本机 codex 命令，请先安装官方 Codex CLI。",
            fetched_at=_iso_utc(ref_now),
        )

    prefix, _ = found
    proc: asyncio.subprocess.Process | None = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *prefix,
            "app-server",
            "--stdio",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **_subprocess_creation_kwargs(),
        )
        assert proc.stdin is not None and proc.stdout is not None
        messages = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"clientInfo": {"name": "course-paper-writer", "version": __version__}},
            },
            {"jsonrpc": "2.0", "method": "initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "account/rateLimits/read", "params": None},
        ]
        for msg in messages:
            proc.stdin.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        await proc.stdin.drain()

        deadline = time.monotonic() + 10.0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return CLIQuotaInfo(
                    provider="codex_cli",
                    display_name="OpenAI Codex CLI",
                    available=False,
                    note="查询 Codex 额度超时，请稍后点击刷新重试。",
                    fetched_at=_iso_utc(ref_now),
                )
            raw_line = await asyncio.wait_for(proc.stdout.readline(), timeout=remaining)
            if not raw_line:
                break
            line_str = raw_line.decode("utf-8", errors="replace").strip()
            if not line_str or not line_str.startswith("{"):
                continue
            try:
                obj = json.loads(line_str)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            if obj.get("id") == 2:
                if "error" in obj:
                    err = obj["error"]
                    err_msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                    lower_err = err_msg.lower()
                    if any(tok in lower_err for tok in ("auth", "login", "unauthorized", "unauthenticated", "api key")):
                        hint = "当前 Codex 尚未完成 ChatGPT 订阅登录（或正在使用 API Key 计费），暂无订阅窗口额度可展示。"
                    else:
                        hint = f"Codex 额度接口返回异常：{err_msg[:180]}"
                    return CLIQuotaInfo(
                        provider="codex_cli",
                        display_name="OpenAI Codex CLI",
                        available=False,
                        note=hint,
                        fetched_at=_iso_utc(ref_now),
                    )
                result = obj.get("result")
                return parse_codex_rate_limits_payload(result if isinstance(result, dict) else {}, now=ref_now)

        stderr_text = ""
        if proc.stderr is not None:
            try:
                err_b = await asyncio.wait_for(proc.stderr.read(), timeout=1.0)
                stderr_text = err_b.decode("utf-8", errors="replace").strip()
            except Exception:
                pass
        return CLIQuotaInfo(
            provider="codex_cli",
            display_name="OpenAI Codex CLI",
            available=False,
            note=stderr_text[:180] or "Codex app-server 提前退出，未获取到额度信息（请确认已完成 `codex login`）。",
            fetched_at=_iso_utc(ref_now),
        )
    except asyncio.TimeoutError:
        return CLIQuotaInfo(
            provider="codex_cli",
            display_name="OpenAI Codex CLI",
            available=False,
            note="查询 Codex 额度超时，请稍后重试。",
            fetched_at=_iso_utc(ref_now),
        )
    except Exception as exc:
        return CLIQuotaInfo(
            provider="codex_cli",
            display_name="OpenAI Codex CLI",
            available=False,
            note=f"读取 Codex 额度失败：{exc}",
            fetched_at=_iso_utc(ref_now),
        )
    finally:
        if proc is not None:
            if proc.stdin is not None:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
            await _terminate_process_tree(proc)


async def fetch_antigravity_quota(*, now: datetime | None = None) -> CLIQuotaInfo:
    """Query official Antigravity CLI quota via `agy usage --json`."""
    ref_now = _utc_now(now)
    found = resolve_antigravity_command()
    if not found:
        return CLIQuotaInfo(
            provider="antigravity_cli",
            display_name="Google Antigravity CLI",
            available=False,
            note="未检测到本机 agy 命令，请先安装官方 Antigravity CLI。",
            fetched_at=_iso_utc(ref_now),
        )

    prefix, _ = found
    rc, out, err = await _run_probe_cmd([*prefix, "usage", "--json"], timeout_sec=16.0)
    combined = (err + "\n" + out).lower()
    if rc != 0:
        if any(tok in combined for tok in ("auth", "login", "sign in", "unauthenticated")):
            note = "尚未登录 Antigravity CLI，请先在终端运行 `agy` 完成 Google 官方登录。"
        elif rc == 124:
            note = "查询 Antigravity 额度超时，请检查网络后刷新重试。"
        else:
            first_err = (err or out).splitlines()[0].strip() if (err or out) else "未知错误"
            note = f"读取 Antigravity 额度失败：{first_err[:180]}"
        return CLIQuotaInfo(
            provider="antigravity_cli",
            display_name="Google Antigravity CLI",
            available=False,
            plan_label="Google Antigravity",
            note=note,
            fetched_at=_iso_utc(ref_now),
        )
    return parse_antigravity_usage_output(out, now=ref_now)


async def fetch_doubao_quota(now: datetime | None = None) -> CLIQuotaInfo:
    """Return read-only status summary for Doubao CLI (no official local quota % endpoint yet)."""
    ref_now = now or datetime.now(timezone.utc)
    st = await detect_doubao_status()
    if not st.installed:
        return CLIQuotaInfo(
            provider="doubao_cli",
            display_name="豆包 CLI",
            available=False,
            plan_label="豆包个人账号",
            note="未检测到本机官方 `doubao` CLI，安装并登录后可直接使用豆包客户端额度。",
            fetched_at=_iso_utc(ref_now),
        )
    if not st.logged_in:
        return CLIQuotaInfo(
            provider="doubao_cli",
            display_name="豆包 CLI",
            available=False,
            plan_label="豆包个人账号",
            note="已安装豆包 CLI 但尚未登录，请在终端运行 `doubao login` 完成扫码授权。",
            fetched_at=_iso_utc(ref_now),
        )
    model_count = len(st.models)
    summary = f"已登录（{model_count} 个模型可用）" if model_count else "已登录豆包官方账号"
    return CLIQuotaInfo(
        provider="doubao_cli",
        display_name="豆包 CLI",
        available=False,
        plan_label="豆包个人账号",
        summary=summary,
        note="豆包 CLI 当前未开放本地剩余额度百分比查询，实际用量与限流以豆包客户端个人账号为准。",
        source="doubao auth status",
        fetched_at=_iso_utc(ref_now),
    )


async def fetch_all_cli_quotas(*, force_refresh: bool = False) -> tuple[dict[str, CLIQuotaInfo], bool]:
    """Fetch official quota snapshots for all supported local CLIs with a polite short TTL cache."""
    global _CLI_QUOTA_CACHE
    now_mono = time.monotonic()
    if not force_refresh and _CLI_QUOTA_CACHE is not None:
        cached_at, cached_data = _CLI_QUOTA_CACHE
        if (now_mono - cached_at) < _CLI_QUOTA_CACHE_TTL_SEC:
            return cached_data, True

    codex_q, agy_q, doubao_q = await asyncio.gather(
        fetch_codex_quota(),
        fetch_antigravity_quota(),
        fetch_doubao_quota(),
    )
    result: dict[str, CLIQuotaInfo] = {
        "codex_cli": codex_q,
        "antigravity_cli": agy_q,
        "doubao_cli": doubao_q,
    }
    _CLI_QUOTA_CACHE = (time.monotonic(), result)
    return result, False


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
    tool_bridge_mode: Literal["mcp", "workspace_cli"] = "mcp",
    user_profile: dict[str, Any] | None = None,
    active_memories: list[dict[str, Any]] | None = None,
) -> str:
    """Assemble either the initial full coursework brief or a compact resume delta for a CLI turn."""
    uploads_dir = (settings.uploads_dir / state.session_id).resolve()
    exports_dir = (settings.exports_dir / state.session_id).resolve()

    if not is_resume:
        system_prompt = prompts.build_system_prompt(
            state,
            uploaded_files=uploaded_files,
            user_profile=user_profile,
            active_memories=active_memories,
        )
        if tool_bridge_mode == "workspace_cli":
            bridge_cmd = ".\\cpw_tool.cmd" if sys.platform == "win32" else "./cpw_tool.sh"
            cli_addendum = (
                "# Local Official CLI Mode Instructions（桌面端官方豆包 CLI 协作约定）\n"
                f"- 当前会话工作区为独立隔离目录；所有课程领域专属工具已通过工作区脚本 `{bridge_cmd}` 桥接（详细用法见本目录 `AGENTS.md`）："
                "`load_skill`、`update_session_state`、`parse_assignment_brief`、`file_parser`、`academic_search`、`textbook_search`、`verify_references`、"
                "`profile_dataset`、`web_search`、`save_section_draft`、`read_section_draft`、`run_independent_review`、`resolve_review_issue`、`python_sandbox`、`document_exporter`、`export_defense_pptx`。\n"
                f"- **优先通过 `{bridge_cmd} --call-tool <工具名> --args-file <json文件>`（或 `--args-json`）调用上述工具**"
                "同步全局一致性账本（`update_session_state`）、加载专项写作规范（`load_skill`）、"
                "检索并核验真实文献（`academic_search` / `verify_references`）、剖析数据与导出 Word/LaTeX/PPTX"
                f"（导出目录：`{exports_dir}`；已上传课程资料目录：`{uploads_dir}`）。\n"
                "- **关于关键节点确认**：本模式为单轮委托执行（无弹窗阻塞工具 `confirm_step`）。"
                "当遇到需要学生拍板的门禁（如确认学科大类、课程题目、大纲方向）时，请直接在回复中给出清晰的编号选项并等待学生下一条回复；"
                "**特别是准备绘图（示意图或科研数据图）且用户未事先指定图型、风格与配色时，必须在回复中输出标准 ` ```visual-picker ` JSON 代码块**（含 `ai_recommendation`、`chart_types`、`styles`、`palettes`），前端会自动将其渲染为可视化风格与色卡选项卡供学生一键点选。"
            )
        else:
            cli_addendum = (
                "# Local Official CLI Mode Instructions（桌面端官方 CLI 协作约定）\n"
                f"- 当前会话工作区为独立隔离目录；所有课程领域专属工具已通过 `{MCP_SERVER_NAME}` MCP 服务器挂载："
                "`load_skill`、`update_session_state`、`parse_assignment_brief`、`file_parser`、`academic_search`、`textbook_search`、`verify_references`、"
                "`profile_dataset`、`web_search`、`save_section_draft`、`read_section_draft`、`run_independent_review`、`resolve_review_issue`、`python_sandbox`、`document_exporter`、`export_defense_pptx`。\n"
                "- **优先调用上述 MCP 工具**同步全局一致性账本（`update_session_state`）、加载专项写作规范（`load_skill`）、"
                "检索并核验真实文献（`academic_search` / `verify_references`）、剖析数据与导出 Word/LaTeX/PPTX"
                f"（导出目录：`{exports_dir}`；已上传课程资料目录：`{uploads_dir}`）。\n"
                "- **关于关键节点确认**：本模式为单轮委托执行（无弹窗阻塞工具 `confirm_step`）。"
                "当遇到需要学生拍板的门禁（如确认学科大类、课程题目、大纲方向）时，请直接在回复中给出清晰的编号选项并等待学生下一条回复；"
                "**特别是准备绘图（示意图或科研数据图）且用户未事先指定图型、风格与配色时，必须在回复中输出标准 ` ```visual-picker ` JSON 代码块**（含 `ai_recommendation`、`chart_types`、`styles`、`palettes`），前端会自动将其渲染为可视化风格与色卡选项卡供学生一键点选。"
            )
        return (
            f"{system_prompt}\n\n---\n\n{cli_addendum}\n\n---\n\n"
            f"# Student Request（学生当前消息）\n{user_message}"
        )

    # Resuming an existing native CLI session: only send fresh state delta.
    update_hint = (
        f"当前会话账本最新状态（如有更新请通过工作区 `cpw_tool` 调用 `update_session_state` 保持同步）："
        if tool_bridge_mode == "workspace_cli"
        else f"当前会话账本最新状态（如有更新请调用 `{MCP_SERVER_NAME}` 的 `update_session_state` 保持同步）："
    )
    parts: list[str] = [
        "<session_state_sync>",
        update_hint,
        state.render_for_prompt(),
    ]
    active_skills, folded_skills = prompts.resolve_stage_skills(state)
    if active_skills or folded_skills:
        scope_line = f"阶段技能作用域（stage={state.stage}）：当前展开 [{', '.join(active_skills) or '无'}]"
        if folded_skills:
            scope_line += f"；已自动折叠非本阶段长文 [{', '.join(folded_skills)}]（核心红线仍生效，如需重温完整细则可调 load_skill）"
        parts.append(scope_line)
    if state.draft_sections:
        total_draft_words = sum(d.word_count for d in state.draft_sections)
        parts.append(
            f"章节草稿库同步：已保存 {len(state.draft_sections)} 个章节（共约 {total_draft_words} 字）；"
            "改写前先调 `read_section_draft`，写完/改完立即调 `save_section_draft` 落盘，导出可传 `use_saved_drafts=true`。"
        )
    elif state.stage == "drafting":
        parts.append("章节草稿提醒：分章撰写完成每一章后，必须调用 `save_section_draft` 将正文持久化保存。")
    open_rev_cnt = sum(1 for i in state.review_issues if i.status == "open")
    if open_rev_cnt > 0:
        parts.append(f"审校建议同步：当前仍有 {open_rev_cnt} 条未处理审校建议，按建议改完后请用 `resolve_review_issue` 或 `save_section_draft(resolved_issue_ids=[...])` 标记闭环。")
    if state.stage in ("drafting", "auditing") and active_memories:
        mem_snippets = [
            str(m.get("pattern_summary") or "").strip()
            for m in active_memories[:5]
            if isinstance(m, dict) and str(m.get("pattern_summary") or "").strip()
        ]
        if mem_snippets:
            parts.append("该学生历史写作高频易错点提醒（撰写与审校时请主动规避）：" + " | ".join(mem_snippets))
    if uploaded_files:
        parts.append("当前已上传文件：" + ", ".join(uploaded_files))
    elif state.stage == "intake":
        parts.append(
            "资料引导提醒：当前尚无上传文件。若学生刚刚选定要做的任务，请在进入大纲/正文前主动提示上传"
            "【课程课件、电子版教材（或告知书名+出版社）、结课论文/课设/实验报告要求模板】（若学生表示暂无资料则直接继续）。"
        )
    if state.stage in ("drafting", "auditing") and "rubric_peer_review" not in state.loaded_skills:
        parts.append(
            "终审强提醒：进入终审（auditing）或提交四轮门禁前，必须先调用 `load_skill` 加载 `rubric_peer_review`（12 轴法医一致性与三视角盲审清单），严禁跳过加载。"
        )
    parts.append(
        "绘图强提醒：准备生成新图且学生未事先指定图型、视觉风格与配色时，必须在回复中输出标准 ` ```visual-picker ` JSON 代码块（含 ai_recommendation、chart_types、styles、palettes）供学生点选。"
    )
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


def prepare_doubao_workspace(
    *,
    settings: Settings,
    session_id: str,
    approval_mode: str,
) -> tuple[Path, dict[str, str]]:
    """Create isolated workspace + non-secret `cpw_tool` wrapper + `AGENTS.md` for official Doubao CLI.

    Secrets (e.g., optional web search API key) are never written to disk; they are returned
    as `extra_env` to be inherited strictly by the ephemeral child process.
    """
    workspace = (settings.sandbox_dir / session_id).resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    uploads_dir = (settings.uploads_dir / session_id).resolve()
    exports_dir = (settings.exports_dir / session_id).resolve()

    mcp_cmd, mcp_args, mcp_env = build_mcp_server_spec(
        settings,
        session_id,
        auto_overwrite_exports=(approval_mode == "auto"),
    )
    bridge_args = [*mcp_args]
    if approval_mode == "strict":
        bridge_args.append("--read-only")

    if sys.platform == "win32":
        quoted_parts = [f'"{mcp_cmd}"'] + [f'"{a}"' for a in bridge_args]
        wrapper_path = workspace / "cpw_tool.cmd"
        wrapper_path.write_text(
            "@echo off\r\n" + " ".join(quoted_parts) + " %*\r\n",
            encoding="utf-8",
        )
        invoke_hint = ".\\cpw_tool.cmd"
    else:
        import shlex

        quoted = " ".join(shlex.quote(part) for part in [mcp_cmd, *bridge_args])
        wrapper_path = workspace / "cpw_tool.sh"
        wrapper_path.write_text(
            f"#!/bin/sh\nexec {quoted} \"$@\"\n",
            encoding="utf-8",
        )
        try:
            wrapper_path.chmod(0o700)
        except OSError:
            pass
        invoke_hint = "./cpw_tool.sh"

    readonly_note = (
        "\n- **当前为逐步确认（只读）模式**：`python_sandbox`、`document_exporter`、`export_defense_pptx` 已被锁禁。"
        "若需执行代码或导出文件，请先在回复中说明方案并请学生确认或切换模式。\n"
        if approval_mode == "strict"
        else ""
    )
    agents_md = (
        "# Course Paper Writer 本地课程论文工具桥接指南\n\n"
        f"- 隔离工作目录：`{workspace}`\n"
        f"- 学生上传资料目录：`{uploads_dir}`\n"
        f"- 论文与答辩产物导出目录：`{exports_dir}`\n"
        f"{readonly_note}\n"
        "## 一、领域工具调用方式（强烈推荐 `--args-file`）\n"
        "通过终端执行统一桥接脚本调用课程论文专属工具（返回 UTF-8 JSON，自动与前端右侧栏实时同步）：\n"
        f"- **Windows 强烈推荐先写入下划线开头的临时 JSON 文件再调用**（下划线开头文件会自动在前端隐藏，且避免命令行引号转义报错）：\n"
        f"  `{invoke_hint} --call-tool <工具名> --args-file _cpw_args.json`\n"
        f"- 简单无嵌套参数也可直接：`{invoke_hint} --call-tool <工具名> --args-json \"{{\\\"skill_name\\\": \\\"term_paper\\\"}}\"`\n\n"
        "## 二、核心工具清单与关键 JSON Schema（防参数校验报错）\n"
        "1. `load_skill`：`{\"skill_name\": \"...\", \"reference\": \"可选：原版参考手册相对路径或 list\"}`\n"
        "   - 主场景：`term_paper` | `lab_report` | `course_design` | `polish_and_defense`\n"
        "   - 专项：`data_viz_advisor` | `citation_verifier` | `anti_defensive_polish` | `rubric_peer_review` | `literature_card` | `diagram_architect` | `math_modeling`\n"
        "   - **原版参考手册直读（严禁精简）**：加载主技能后会返回 `available_references`，凡主规范指明需要按需读取的风格手册、决策矩阵、算法 Cookbook、Playbook、18 条绘图禁忌、12 轴法医审计或 PPT 布局规范，必须继续调用 `load_skill(skill_name=\"...\", reference=\"<路径>\")` 完整读取并严格落实。\n"
        "   - **终审红线**：进入 `auditing` 阶段或更新 `audit_gates` 前，**必须先调用 `load_skill(skill_name=\"rubric_peer_review\")`**。\n"
        "2. `update_session_state`（注意嵌套对象字段名，严格按以下结构传入）：\n"
        "```json\n"
        "{\n"
        "  \"stage\": \"intake | grounding | outline_review | drafting | auditing | delivered\",\n"
        "  \"project_meta\": {\n"
        "    \"course_name\": \"课程名\", \"discipline\": \"engineering|science|econ_mgmt|humanities|medical_interdisciplinary\",\n"
        "    \"discipline_confirmed\": true, \"title\": \"论文题目\", \"target_word_count\": 3000,\n"
        "    \"citation_style\": \"gbt7714|apa|ieee\", \"output_format\": \"docx|latex|markdown\", \"language\": \"zh-CN\"\n"
        "  },\n"
        "  \"rubric_items\": [{\"rubric_id\": \"R1\", \"criterion\": \"评分点描述\", \"weight\": \"20%\", \"coverage_status\": \"uncovered|planned|partial|covered\", \"covered\": false, \"evidence_pointer\": \"第3.2节表2\"}],\n"
        "  \"outline_sections\": [{\"section_id\": \"sec1\", \"title\": \"1 引言\", \"target_words\": 500, \"status\": \"pending|in_progress|completed|revised\", \"summary\": \"两句摘要\", \"rubric_ids\": [\"R1\"]}],\n"
        "  \"symbol_table\": [{\"symbol\": \"v_i\", \"meaning\": \"虚拟运行时间\", \"unit\": \"ns\"}],\n"
        "  \"terminology_ledger\": [{\"canonical\": \"完全公平调度器（CFS）\", \"first_use_definition\": \"Linux内核加权公平调度机制\", \"variants_avoided\": \"完全公平算法\"}],\n"
        "  \"figure_table_registry\": [{\"kind\": \"figure|table|equation\", \"number\": \"图 1\", \"caption\": \"标题\", \"section_id\": \"sec2\"}],\n"
        "  \"placeholders\": [{\"placeholder_id\": \"p1\", \"section_id\": \"sec4\", \"description\": \"待补截图\", \"resolved\": false}],\n"
        "  \"audit_gates\": [{\"gate_id\": \"logic|evidence_refs|narrative_deai|format_consistency\", \"status\": \"pending|passed|warning|failed\", \"notes\": \"核查说明\"}]\n"
        "}\n"
        "```\n"
        "2b. `parse_assignment_brief`：`{\"file_paths\": [\"任务书.pdf\", \"要求截图.png\"], \"raw_text\": \"可选粘贴文本\", \"apply_to_state\": true}`（一键从任务书文档/截图中提取字数、文献下限、交付物与采分点）\n"
        "3. `file_parser`：`{\"file_path\": \"文件名\", \"mode\": \"outline|full|page_range|table_extract\", \"start_page\": 1, \"end_page\": 5}`\n"
        "4. `academic_search`：`{\"query\": \"英文或中文检索词\", \"sources\": [\"openalex\", \"crossref\", \"semantic_scholar\", \"arxiv\"], \"year_from\": 2018, \"limit\": 8}`\n"
        "4b. `textbook_search`：`{\"title\": \"教材书名\", \"publisher\": \"出版社\", \"author\": \"可选作者\", \"limit\": 6, \"save_top_match\": true}`（根据学生提供的教材书名+出版社在线查找电子书籍并自动导入教材档案）\n"
        "5. `verify_references`：`{\"references\": [{\"ref_index\": 1, \"raw_citation\": \"...\", \"title\": \"...\", \"doi\": \"...\"}], \"citation_style\": \"gbt7714\"}`\n"
        "6. `profile_dataset`：`{\"file_path\": \"data.csv\", \"group_by\": \"可选分组列\"}`（画数据图前必先调用）\n"
        "7. `web_search`：`{\"query\": \"标准/文档关键词\", \"category\": \"standard|tech_docs|datasheet|public_data|general\", \"max_results\": 5}`\n"
        "8. `python_sandbox`：`{\"code\": \"完整Python脚本\", \"purpose\": \"statistics|uncertainty|curve_fitting|plotting|diagram|algorithm_check\", \"input_files\": [], \"timeout_sec\": 30}`\n"
        "8b. `save_section_draft`：`{\"section_id\": \"sec1\", \"title\": \"1 引言\", \"content_md\": \"本章完整Markdown\", \"status\": \"drafted|revised\", \"change_note\": \"初稿落盘\", \"resolved_issue_ids\": [\"ISS-1\"]}`（写完或改完每章必调落盘）\n"
        "8c. `read_section_draft`：`{\"section_id\": \"sec1或*\", \"version\": 1, \"assemble_full\": false}`（改写已有章节前先读取最新底稿）\n"
        "8d. `run_independent_review`：`{\"section_id\": \"可选单章ID\", \"replace_open\": true, \"issues\": [{\"dimension\": \"logic|evidence_refs|narrative_deai|format_consistency|rubric_gap\", \"severity\": \"critical|major|minor\", \"section_id\": \"sec2\", \"problem\": \"问题描述\", \"suggestion\": \"修改建议\"}]}`（终审时写入结构化审校建议）\n"
        "8e. `resolve_review_issue`：`{\"issue_id\": \"ISS-1\", \"status\": \"accepted\", \"decision_note\": \"已完成修改\"}`\n"
        "9. `document_exporter`：`{\"use_saved_drafts\": true, \"source_markdown\": \"可选：未用草稿库时传全文Markdown\", \"target_format\": \"docx|tex|pdf\", \"output_path\": \"论文终稿.docx\", \"citation_style\": \"gbt7714\", \"overwrite_confirmed\": false}`\n"
        "   - 内置导出器已原生支持 Markdown 图片嵌入、学术三线表、块级 LaTeX 公式（300 DPI 高清渲染）与行内公式上下标，无需手写额外 docx 脚本。\n"
        "10. `export_defense_pptx`：`{\"deck_title\": \"答辩标题\", \"subtitle\": \"副标题\", \"output_path\": \"defense_slides.pptx\", \"slides\": [{\"title\": \"结论式标题\", \"layout\": \"claim_led|figure_dominant|comparison|process|summary\", \"bullets\": [...], \"speaker_notes\": \"...\"}]}`\n\n"
        "## 三、绘前「风格与颜色搭配选项卡 + AI 智能推荐」硬规范\n"
        "准备调用 `python_sandbox(purpose=\"plotting\"|\"diagram\")` 绘图前，若学生尚未同时指定**图型、视觉风格与配色方案**，"
        "必须在回复中输出标准 ` ```visual-picker ` JSON 代码块（前端自动渲染为带**高清例图与灯箱放大**的交互式选项卡，并自动呈现完整 16 类图型、12 种视觉风格与 14 套学术色板，切勿退化为纯文本提问）：\n"
        "```visual-picker\n"
        "{\n"
        "  \"title\": \"请确认「图 1」的类型、视觉风格与配色方案\",\n"
        "  \"figure_name\": \"图 1\",\n"
        "  \"summary\": \"每类图型与视觉风格均附真实高清例图（支持点击放大），可自由组合或一键采用 AI 推荐。\",\n"
        "  \"ai_recommendation\": {\n"
        "    \"chart_type\": \"timeline_evolution\", \"style\": \"pastel_airy\", \"palette\": \"academic_blue_violet\",\n"
        "    \"reason\": \"结合本文主题与数据结构说明为何推荐该搭配\"\n"
        "  },\n"
        "  \"chart_types\": [\n"
        "    {\"id\": \"timeline_evolution\", \"label\": \"横向演进时间线\", \"description\": \"清晰展示机制或学术演进脉络\", \"recommended\": true},\n"
        "    {\"id\": \"layered_architecture\", \"label\": \"分层系统架构 / 张量拓扑图\", \"description\": \"突出模块解耦与数据控制流层级\"},\n"
        "    {\"id\": \"pipeline_flow\", \"label\": \"方法 Pipeline / 机制流程图\", \"description\": \"端到端研究路线与柔彩概念框架\"}\n"
        "  ],\n"
        "  \"styles\": [\n"
        "    {\"id\": \"pastel_airy\", \"recommended\": true},\n"
        "    {\"id\": \"modern_technical\"},\n"
        "    {\"id\": \"illustrated_modular\"},\n"
        "    {\"id\": \"semantic_zones\"},\n"
        "    {\"id\": \"contrast_ablation\"},\n"
        "    {\"id\": \"dual_fidelity_loop\"},\n"
        "    {\"id\": \"course\"},\n"
        "    {\"id\": \"zh_core\"},\n"
        "    {\"id\": \"nature\"},\n"
        "    {\"id\": \"science\"},\n"
        "    {\"id\": \"ieee\"},\n"
        "    {\"id\": \"elsevier\"}\n"
        "  ],\n"
        "  \"palettes\": [\n"
        "    {\"id\": \"academic_blue_violet\", \"recommended\": true},\n"
        "    {\"id\": \"okabe_ito\"},\n"
        "    {\"id\": \"nature_npg\"},\n"
        "    {\"id\": \"p2_cool_research\"},\n"
        "    {\"id\": \"i1_illustrated_zones\"},\n"
        "    {\"id\": \"muted_morandi\"},\n"
        "    {\"id\": \"science_aaas\"},\n"
        "    {\"id\": \"grayscale_print\"}\n"
        "  ]\n"
        "}\n"
        "```\n"
    )
    (workspace / "AGENTS.md").write_text(agents_md, encoding="utf-8")
    return workspace, mcp_env


def build_doubao_exec_argv(
    *,
    cmd_prefix: list[str],
    settings: Settings,
    workspace: Path,
    approval_mode: str,
    reasoning_effort: str | None = None,
    resume_session_id: str | None = None,
) -> list[str]:
    """Build safe `shell=False` argv for unmodified official `doubao -p - --output-format stream-json`."""
    argv: list[str] = [*cmd_prefix, "-C", str(workspace)]

    if resume_session_id:
        argv.extend(["--resume", resume_session_id])

    if settings.cli_model.strip():
        argv.extend(["--model", settings.cli_model.strip()])

    if reasoning_effort:
        # All Doubao CLI models support low/medium/high; clamp higher levels safely to avoid CLI rejection.
        effort_map = {"low": "low", "medium": "medium", "high": "high", "xhigh": "high", "max": "high"}
        mapped = effort_map.get(reasoning_effort.strip().lower())
        if mapped:
            argv.extend(["--effort", mapped])

    perm_mode = "always_allow" if approval_mode == "auto" else "ask_risky"
    argv.extend(["--permission-mode", perm_mode, "-p", "-", "--output-format", "stream-json"])
    return argv


_DOUBAO_CALL_TOOL_RE = re.compile(r"--call-tool\s+['\"]?([A-Za-z0-9_.-]+)['\"]?")
_DOUBAO_SHELL_TOOLS = frozenset(
    {"bash", "shell", "command", "terminal", "run_command", "execute_command", "exec_command", "powershell", "cmd"}
)


def _extract_doubao_bridge_call(raw_name: str, params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Map Doubao CLI Bash/shell invocations of `cpw_tool --call-tool <name>` back to canonical tool names."""
    cmd = ""
    for key in ("command", "cmd", "script", "shell_command"):
        val = params.get(key)
        if isinstance(val, str) and val.strip():
            cmd = val
            break
    if cmd and (raw_name.lower() in _DOUBAO_SHELL_TOOLS or "--call-tool" in cmd):
        match = _DOUBAO_CALL_TOOL_RE.search(cmd)
        if match:
            canonical = _normalize_tool_name(match.group(1))
            parsed_args: dict[str, Any] = {"command": cmd}
            args_idx = cmd.find("--args-json")
            if args_idx >= 0:
                tail = cmd[args_idx + len("--args-json") :].strip()
                brace_start = tail.find("{")
                brace_end = tail.rfind("}")
                if brace_start >= 0 and brace_end > brace_start:
                    try:
                        maybe = json.loads(tail[brace_start : brace_end + 1])
                        if isinstance(maybe, dict):
                            parsed_args = maybe
                    except json.JSONDecodeError:
                        pass
            return canonical, parsed_args
    return _normalize_tool_name(raw_name), params


def _extract_doubao_tool_output(raw_text: str, *, is_error: bool) -> dict[str, Any]:
    """Parse Doubao CLI Bash/tool text output (stripping `Command '...' exited... stdout:` wrapper)."""
    cleaned = raw_text.strip()
    marker = "stdout:"
    idx = cleaned.find(marker)
    if idx >= 0:
        candidate = cleaned[idx + len(marker) :].strip()
        if candidate:
            cleaned = candidate
    if cleaned.startswith("{"):
        parsed = _parse_maybe_json_result(cleaned, default_ok=not is_error)
        return parsed
    # Attempt to locate the final JSON object line printed by cpw_tool.
    for line in reversed(cleaned.splitlines()):
        stripped = line.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                obj = json.loads(stripped)
                if isinstance(obj, dict):
                    obj.setdefault("ok", not is_error)
                    return obj
            except json.JSONDecodeError:
                continue
    return _parse_maybe_json_result(cleaned, default_ok=not is_error)


class DoubaoEventParser:
    """Incremental NDJSON parser for `doubao -p - --output-format stream-json` stdout events."""

    def __init__(self) -> None:
        self.session_id: str | None = None
        self.streamed_parts: list[str] = []
        self.assistant_texts: list[str] = []
        self.final_content: str = ""
        self.fatal_error: str = ""
        self.tool_events: list[dict[str, Any]] = []
        self.generated_files: list[str] = []
        self._tool_calls: dict[str, tuple[str, dict[str, Any]]] = {}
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

        sid = ev.get("session_id")
        if isinstance(sid, str) and sid:
            self.session_id = sid

        ev_type = str(ev.get("type") or "")

        if ev_type == "system":
            return

        if ev_type == "stream_event":
            inner = ev.get("event")
            if not isinstance(inner, dict):
                return
            if inner.get("type") == "content_block_delta":
                delta = inner.get("delta")
                if isinstance(delta, dict) and delta.get("type") == "text_delta":
                    text = str(delta.get("text") or "")
                    if text:
                        if not self._stream_started:
                            self._stream_started = True
                            if on_stream_start:
                                await on_stream_start()
                        self.streamed_parts.append(text)
                        if on_token:
                            await on_token(text)
            return

        if ev_type == "assistant":
            msg = ev.get("message")
            if not isinstance(msg, dict):
                return
            blocks = msg.get("content")
            if not isinstance(blocks, list):
                return
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                btype = str(block.get("type") or "")
                if btype == "tool_use":
                    use_id = str(block.get("id") or "")
                    raw_name = str(block.get("name") or "cli_tool")
                    raw_input = block.get("input")
                    params = raw_input if isinstance(raw_input, dict) else {}
                    tool_name, norm_params = _extract_doubao_bridge_call(raw_name, params)
                    if use_id:
                        self._tool_calls[use_id] = (tool_name, norm_params)
                    if on_tool_start:
                        await on_tool_start(tool_name, norm_params)
                elif btype == "text":
                    txt = str(block.get("text") or "").strip()
                    if txt:
                        self.assistant_texts.append(txt)
            return

        if ev_type == "user":
            msg = ev.get("message")
            if not isinstance(msg, dict):
                return
            blocks = msg.get("content")
            if not isinstance(blocks, list):
                return
            for block in blocks:
                if not isinstance(block, dict) or block.get("type") != "tool_result":
                    continue
                use_id = str(block.get("tool_use_id") or "")
                tool_name, params = self._tool_calls.get(use_id, ("cli_tool", {}))
                is_err = bool(block.get("is_error"))
                raw_content = block.get("content")
                if isinstance(raw_content, list):
                    raw_text = "\n".join(
                        str(item.get("text") or "")
                        for item in raw_content
                        if isinstance(item, dict) and item.get("text") is not None
                    )
                else:
                    raw_text = str(raw_content or "")
                result = _extract_doubao_tool_output(raw_text, is_error=is_err)
                self.tool_events.append({"tool": tool_name, "args": params, "result": result})
                _collect_generated_files_from_result(result, self.generated_files)
                if on_tool_end:
                    await on_tool_end(tool_name, result)
            return

        if ev_type == "result":
            is_err = bool(ev.get("is_error")) or str(ev.get("subtype") or "") == "error_during_execution"
            if is_err:
                errors = ev.get("errors")
                err_obj = ev.get("error")
                if isinstance(errors, list) and errors:
                    self.fatal_error = "；".join(str(e) for e in errors if e)
                elif isinstance(err_obj, dict) and err_obj.get("message"):
                    self.fatal_error = str(err_obj["message"])
                else:
                    self.fatal_error = "豆包 CLI 执行失败，请检查账号登录状态或模型可用性。"
                return
            res_obj = ev.get("result")
            if isinstance(res_obj, dict):
                content = str(res_obj.get("content") or "").strip()
                if content:
                    self.final_content = content
            elif isinstance(res_obj, str) and res_obj.strip():
                self.final_content = res_obj.strip()
            if not self.streamed_parts:
                fallback = self.final_content or ("\n\n".join(self.assistant_texts).strip())
                if fallback:
                    if not self._stream_started:
                        self._stream_started = True
                        if on_stream_start:
                            await on_stream_start()
                    self.streamed_parts.append(fallback)
                    if on_token:
                        await on_token(fallback)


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
    """Desktop-only runner delegating coursework turns to official Codex, Antigravity, or Doubao CLIs."""

    def __init__(
        self,
        settings: Settings,
        prompts: PromptManager,
        store: SQLiteSessionStore,
    ) -> None:
        from course_paper_writer.profile_store import ProfileStore

        self.settings = settings
        self.prompts = prompts
        self.store = store
        self.profiles = ProfileStore(settings.db_path)

    def _resolve_profile_context(self, state: SessionState) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        uid = self.store.get_session_user_id(state.session_id)
        return self.profiles.get_prompt_context(
            uid,
            discipline=state.project_meta.discipline,
            stage=state.stage,
        )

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
            if provider == "doubao_cli":
                return await self._run_doubao_turn(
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

        u_prof, act_mems = self._resolve_profile_context(state)
        prompt = build_cli_turn_prompt(
            prompts=self.prompts,
            settings=self.settings,
            state=state,
            user_message=user_message,
            uploaded_files=uploaded_files,
            is_resume=bool(prior_thread),
            user_profile=u_prof,
            active_memories=act_mems,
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

        u_prof, act_mems = self._resolve_profile_context(state)
        prompt = build_cli_turn_prompt(
            prompts=self.prompts,
            settings=self.settings,
            state=state,
            user_message=user_message,
            uploaded_files=uploaded_files,
            is_resume=bool(prior_conv),
            user_profile=u_prof,
            active_memories=act_mems,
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

    async def _run_doubao_turn(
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
        found = resolve_doubao_command()
        if not found:
            raise RuntimeError(
                "未检测到本机官方 `doubao` CLI。请先安装 `@bytedance/doubao-cli` 并在终端运行 `doubao login`。"
            )
        cmd_prefix, _ = found

        workspace, bridge_env = prepare_doubao_workspace(
            settings=self.settings,
            session_id=state.session_id,
            approval_mode=approval_mode,
        )
        prior_sid = None if _retry_fresh else (state.cli_threads.get("doubao") or None)

        u_prof, act_mems = self._resolve_profile_context(state)
        prompt = build_cli_turn_prompt(
            prompts=self.prompts,
            settings=self.settings,
            state=state,
            user_message=user_message,
            uploaded_files=uploaded_files,
            is_resume=bool(prior_sid),
            tool_bridge_mode="workspace_cli",
            user_profile=u_prof,
            active_memories=act_mems,
        )
        argv = build_doubao_exec_argv(
            cmd_prefix=cmd_prefix,
            settings=self.settings,
            workspace=workspace,
            approval_mode=approval_mode,
            reasoning_effort=reasoning_effort,
            resume_session_id=prior_sid,
        )

        parser = DoubaoEventParser()
        bridge_log_path = workspace / f".cpw_tool_events_{uuid.uuid4().hex[:8]}.jsonl"
        turn_env = {**bridge_env, "CPW_TOOL_EVENT_LOG": str(bridge_log_path)}

        # Deduplicated coordinator: combines Doubao CLI stdout tool_use/tool_result events
        # with deterministic local `cpw_tool` bridge events so resumed/truncated sessions
        # never miss real-time SSE `tool_start`/`tool_end`/`state_update` pushes.
        event_lock = asyncio.Lock()
        parser_starts: Counter[str] = Counter()
        log_starts: Counter[str] = Counter()
        parser_ends: Counter[str] = Counter()
        log_ends: Counter[str] = Counter()
        bridge_call_args: dict[str, dict[str, Any]] = {}
        log_offset = 0
        stop_watcher = asyncio.Event()

        async def _emit_tool_start(source: str, tool_name: str, args: dict[str, Any]) -> None:
            async with event_lock:
                if source == "parser":
                    if log_starts[tool_name] > 0:
                        log_starts[tool_name] -= 1
                        return
                    parser_starts[tool_name] += 1
                else:
                    if parser_starts[tool_name] > 0:
                        parser_starts[tool_name] -= 1
                        return
                    log_starts[tool_name] += 1
            if on_tool_start:
                await on_tool_start(tool_name, args)

        async def _emit_tool_end(
            source: str,
            tool_name: str,
            result: dict[str, Any],
            *,
            args: dict[str, Any] | None = None,
        ) -> None:
            async with event_lock:
                if source == "parser":
                    if log_ends[tool_name] > 0:
                        log_ends[tool_name] -= 1
                        return
                    parser_ends[tool_name] += 1
                else:
                    if parser_ends[tool_name] > 0:
                        parser_ends[tool_name] -= 1
                        return
                    log_ends[tool_name] += 1
                    parser.tool_events.append({"tool": tool_name, "args": args or {}, "result": result})
                    _collect_generated_files_from_result(result, parser.generated_files)
            if on_tool_end:
                await on_tool_end(tool_name, result)

        async def _drain_bridge_log() -> None:
            nonlocal log_offset
            if not bridge_log_path.is_file():
                return
            try:
                raw_bytes = bridge_log_path.read_bytes()
            except OSError:
                return
            if len(raw_bytes) <= log_offset:
                return
            chunk = raw_bytes[log_offset:]
            last_nl = chunk.rfind(b"\n")
            if last_nl < 0:
                return
            complete = chunk[: last_nl + 1]
            log_offset += last_nl + 1
            for line in complete.decode("utf-8", errors="replace").splitlines():
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    rec = json.loads(stripped)
                except json.JSONDecodeError:
                    continue
                if not isinstance(rec, dict):
                    continue
                ev_kind = str(rec.get("event") or "")
                tname = _normalize_tool_name(str(rec.get("tool") or "cli_tool"))
                cid = str(rec.get("call_id") or "")
                if ev_kind == "tool_start":
                    targs = rec.get("args") if isinstance(rec.get("args"), dict) else {}
                    if cid:
                        bridge_call_args[cid] = targs
                    await _emit_tool_start("log", tname, targs)
                elif ev_kind == "tool_end":
                    tres = rec.get("result") if isinstance(rec.get("result"), dict) else {"ok": True}
                    targs = bridge_call_args.pop(cid, {})
                    await _emit_tool_end("log", tname, tres, args=targs)

        async def _watch_bridge_log() -> None:
            while not stop_watcher.is_set():
                await _drain_bridge_log()
                try:
                    await asyncio.wait_for(stop_watcher.wait(), timeout=0.15)
                except asyncio.TimeoutError:
                    pass
            await _drain_bridge_log()

        watcher_task = asyncio.create_task(_watch_bridge_log())
        try:
            rc, stderr_text = await self._execute_streaming_cli(
                argv=argv,
                cwd=workspace,
                stdin_payload=prompt.encode("utf-8"),
                extra_env=turn_env,
                line_handler=lambda line: parser.feed_line(
                    line,
                    on_stream_start=on_stream_start,
                    on_token=on_token,
                    on_tool_start=lambda name, args: _emit_tool_start("parser", name, args),
                    on_tool_end=lambda name, res: _emit_tool_end("parser", name, res),
                ),
            )
        finally:
            stop_watcher.set()
            try:
                await watcher_task
            except Exception:
                pass
            try:
                bridge_log_path.unlink(missing_ok=True)
            except OSError:
                pass

        if prior_sid and not _retry_fresh and (rc != 0 or parser.fatal_error) and not parser.streamed_parts:
            err_hint = (parser.fatal_error + "\n" + stderr_text).lower()
            if any(
                k in err_hint
                for k in ("not found", "session", "conversation", "unknown", "expired", "不存在", "无效")
            ):
                state.cli_threads.pop("doubao", None)
                return await self._run_doubao_turn(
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

        reply = (
            "".join(parser.streamed_parts)
            or parser.final_content
            or "\n\n".join(parser.assistant_texts)
        ).strip()
        if parser.fatal_error and not reply:
            raise RuntimeError(f"豆包 CLI 执行失败：{parser.fatal_error}")
        if rc != 0 and not reply:
            detail = parser.fatal_error or stderr_text
            raise RuntimeError(
                f"豆包 CLI 退出异常（code={rc}）：{detail[:500] or '请确认已在终端运行 doubao login 完成登录'}"
            )

        if parser._stream_started and on_stream_end:
            await on_stream_end(reply)

        return CLITurnOutput(
            reply=reply,
            thread_id=parser.session_id or prior_sid,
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
        extra_env: dict[str, str] | None = None,
    ) -> tuple[int, str]:
        """Spawn official CLI subprocess with `shell=False`, stream stdout lines, and kill tree on cancel."""
        env = os.environ.copy()
        env.setdefault("PYTHONIOENCODING", "utf-8")
        env.setdefault("PYTHONUTF8", "1")
        env.setdefault("NO_COLOR", "1")
        if extra_env:
            env.update(extra_env)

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
