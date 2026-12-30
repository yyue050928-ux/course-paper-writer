"""Lightweight Bidirectional MCP Client (JSON-RPC 2.0 over stdio / Streamable HTTP) with deployment-mode isolation (v2.2 §7.3)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Literal

import httpx
from pydantic import BaseModel, Field

from course_paper_writer.config import Settings
from course_paper_writer.task_scope import TaskScope, enforce_task_scope
from course_paper_writer.tool_specs import wrap_untrusted_external_data

MCPTransport = Literal["stdio", "http"]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MCPServerConfig(BaseModel):
    server_id: str = Field(default_factory=lambda: f"mcp_{uuid.uuid4().hex[:8]}")
    name: str
    transport: MCPTransport = "http"
    command: str = ""
    args: list[str] = Field(default_factory=list)
    url: str = ""
    headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True
    read_only_hint: bool = True
    allowed_in_web: bool = False


class MCPClientManager:
    """Manages external MCP server configs & JSON-RPC 2.0 tool discovery/calls with strict desktop vs public-web policy."""

    def __init__(self, settings: Settings, *, admin_http_whitelist: tuple[str, ...] = ()) -> None:
        self.settings = settings
        self.db_path = settings.db_path
        self.admin_http_whitelist = tuple(u.rstrip("/") for u in admin_http_whitelist if u.strip())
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
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS mcp_servers (
                    server_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL DEFAULT 'local',
                    name TEXT NOT NULL,
                    transport TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    def check_server_policy(self, cfg: MCPServerConfig) -> tuple[bool, str]:
        """Enforce §5.4 deployment-mode isolation: public Web forbids stdio & non-whitelisted HTTP MCPs."""
        if not self.settings.desktop_mode:
            if cfg.transport == "stdio":
                return False, "公网多用户 Web 模式默认禁止自定义本地 stdio MCP 命令，仅单机桌面端可用。"
            if cfg.transport == "http":
                clean_url = cfg.url.rstrip("/")
                if not cfg.allowed_in_web and (
                    not self.admin_http_whitelist
                    or not any(clean_url.startswith(prefix) for prefix in self.admin_http_whitelist)
                ):
                    return False, f"公网 Web 模式仅允许管理员白名单内的 HTTP MCP 服务（未授权：{cfg.url}）。"
        return True, ""

    def save_server(self, cfg: MCPServerConfig, *, user_id: str = "local") -> dict[str, Any]:
        allowed, reason = self.check_server_policy(cfg)
        if not allowed:
            raise PermissionError(reason)
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO mcp_servers (server_id, user_id, name, transport, config_json, enabled, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(server_id) DO UPDATE SET
                    name = excluded.name,
                    transport = excluded.transport,
                    config_json = excluded.config_json,
                    enabled = excluded.enabled,
                    updated_at = excluded.updated_at
                """,
                (cfg.server_id, user_id, cfg.name, cfg.transport, cfg.model_dump_json(), 1 if cfg.enabled else 0, now, now),
            )
        return cfg.model_dump()

    def list_servers(self, *, user_id: str = "local") -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT config_json, enabled FROM mcp_servers WHERE user_id = ? ORDER BY created_at ASC",
                (user_id,),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            data = json.loads(r["config_json"])
            data["enabled"] = bool(r["enabled"])
            out.append(data)
        return out

    def delete_server(self, server_id: str, *, user_id: str = "local") -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM mcp_servers WHERE server_id = ? AND user_id = ?",
                (server_id, user_id),
            )
            return cur.rowcount > 0

    async def _rpc_http(
        self,
        cfg: MCPServerConfig,
        method: str,
        params: dict[str, Any],
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        payload = {"jsonrpc": "2.0", "id": uuid.uuid4().hex[:8], "method": method, "params": params}
        close_after = http_client is None
        client = http_client or httpx.AsyncClient(timeout=20.0)
        try:
            resp = await client.post(cfg.url, json=payload, headers=cfg.headers or None)
            resp.raise_for_status()
            return resp.json()
        finally:
            if close_after:
                await client.aclose()

    async def _rpc_stdio(self, cfg: MCPServerConfig, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if not cfg.command:
            raise ValueError("stdio MCP 服务缺少 command 配置。")
        proc = await asyncio.create_subprocess_exec(
            cfg.command,
            *cfg.args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            init_req = json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "cpw", "version": "0.2.0"}},
                }
            )
            call_req = json.dumps({"jsonrpc": "2.0", "id": 2, "method": method, "params": params})
            raw_in = (init_req + "\n" + call_req + "\n").encode("utf-8")
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(raw_in), timeout=25.0)
            lines = [ln.strip() for ln in (stdout_b or b"").decode("utf-8", errors="replace").splitlines() if ln.strip()]
            for ln in reversed(lines):
                try:
                    msg = json.loads(ln)
                    if isinstance(msg, dict) and msg.get("id") == 2:
                        return msg
                except json.JSONDecodeError:
                    continue
            raise RuntimeError((stderr_b or b"").decode("utf-8", errors="replace")[:200] or "stdio MCP 未返回有效 JSON-RPC 响应")
        finally:
            if proc.returncode is None:
                proc.kill()

    async def discover_tools(
        self,
        cfg: MCPServerConfig,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        """Discover external tools gracefully: a failing MCP server only emits a warning and never crashes the agent."""
        allowed, reason = self.check_server_policy(cfg)
        if not allowed:
            return {"ok": False, "degraded": True, "server": cfg.name, "error": reason, "tools": []}
        try:
            if cfg.transport == "http":
                resp = await self._rpc_http(cfg, "tools/list", {}, http_client=http_client)
            else:
                resp = await self._rpc_stdio(cfg, "tools/list", {})
            tools = (resp.get("result") or {}).get("tools") or []
            return {"ok": True, "server": cfg.name, "tools": tools}
        except Exception as exc:
            return {
                "ok": False,
                "degraded": True,
                "server": cfg.name,
                "error": f"外部 MCP 服务 `{cfg.name}` 连接失败，已自动降级跳过（不阻塞主流程）：{exc}",
                "tools": [],
            }

    async def call_tool(
        self,
        cfg: MCPServerConfig,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        task_scope: TaskScope | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        """Call an external MCP tool subject to deployment policy, TaskScope, and prompt-injection fencing."""
        allowed, reason = self.check_server_policy(cfg)
        if not allowed:
            return {"ok": False, "policy_blocked": True, "error": reason}

        scoped_name = f"mcp__{cfg.name}__{tool_name}"
        blocked = enforce_task_scope(task_scope, tool_name=scoped_name, args=arguments, phase="execute")
        if blocked is not None:
            return blocked

        try:
            if cfg.transport == "http":
                resp = await self._rpc_http(
                    cfg,
                    "tools/call",
                    {"name": tool_name, "arguments": arguments},
                    http_client=http_client,
                )
            else:
                resp = await self._rpc_stdio(cfg, "tools/call", {"name": tool_name, "arguments": arguments})
            if "error" in resp:
                return {"ok": False, "error": str(resp["error"])}
            result = resp.get("result") or {}
            return wrap_untrusted_external_data(
                f"mcp:{cfg.name}:{tool_name}",
                {"ok": not bool(result.get("isError")), "server": cfg.name, "tool": tool_name, "result": result},
            )
        except Exception as exc:
            return {
                "ok": False,
                "degraded": True,
                "error": f"外部 MCP 工具 `{cfg.name}/{tool_name}` 调用失败，已降级告警：{exc}",
            }
