"""Zero-dependency stdio MCP server exposing Course Paper Writer domain tools to official local CLIs.

Runs as a local child process launched by unmodified official CLIs (OpenAI Codex CLI /
Google Antigravity CLI) inside an isolated per-session workspace. Shares the session's
SQLite ledger and uploads/sandbox/exports directories directly so the desktop UI's
InspectorPanel stays live-synchronized with every tool call.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

from course_paper_writer import __version__
from course_paper_writer.config import Settings, is_frozen_bundle
from course_paper_writer.prompts import PromptManager
from course_paper_writer.state import SQLiteSessionStore
from course_paper_writer.tools import ToolRegistry

# `confirm_step` is an interactive SSE UI pause hook; in headless official CLI turns,
# the agent asks the student directly in its turn response instead of blocking stdio.
_EXCLUDED_MCP_TOOLS: frozenset[str] = frozenset({"confirm_step"})

MCP_SERVER_NAME = "course_paper_writer"
DEFAULT_PROTOCOL_VERSION = "2024-11-05"


def build_mcp_server_spec(
    settings: Settings,
    session_id: str,
    *,
    auto_overwrite_exports: bool = False,
) -> tuple[str, list[str], dict[str, str]]:
    """Return `(command, args, env)` to launch this stdio MCP server for one session.

    Works transparently in both normal Python environments and PyInstaller frozen desktop
    bundles (via `--internal-mcp-server`). Sensitive optional keys (e.g., web search API key)
    are passed strictly through environment variables, never CLI arguments.
    """
    common_args = [
        "--session-id",
        session_id,
        "--data-dir",
        str(settings.data_dir.resolve()),
        "--project-root",
        str(settings.project_root.resolve()),
        "--sandbox-backend",
        settings.sandbox_backend,
    ]
    if settings.web_search_provider:
        common_args.extend(["--web-search-provider", settings.web_search_provider])
    if settings.academic_contact_email:
        common_args.extend(["--academic-contact-email", settings.academic_contact_email])
    if auto_overwrite_exports:
        common_args.append("--auto-overwrite")

    if is_frozen_bundle():
        command = sys.executable
        args = ["--internal-mcp-server", *common_args]
    else:
        command = sys.executable
        args = ["-m", "course_paper_writer.mcp_bridge", *common_args]

    env: dict[str, str] = {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }
    if settings.web_search_api_key:
        env["CPW_MCP_WEB_SEARCH_API_KEY"] = settings.web_search_api_key
    if settings.sandbox_docker_image:
        env["CPW_MCP_SANDBOX_IMAGE"] = settings.sandbox_docker_image
    return command, args, env


def sanitize_mcp_schema(schema: Any) -> Any:
    """Recursively sanitize JSON Schema for strict MCP clients (e.g., Gemini/Antigravity).

    Removes empty string entries from `enum` lists (rejected by Gemini function declarations).
    """
    if isinstance(schema, list):
        return [sanitize_mcp_schema(v) for v in schema]
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for k, v in schema.items():
        if k == "enum" and isinstance(v, list):
            cleaned = [item for item in v if item != ""]
            if cleaned:
                out[k] = cleaned
        else:
            out[k] = sanitize_mcp_schema(v)
    return out


class CourseworkMCPServer:
    """Minimal JSON-RPC 2.0 MCP server backed directly by ToolRegistry + SQLiteSessionStore."""

    def __init__(
        self,
        settings: Settings,
        session_id: str,
        *,
        auto_overwrite_exports: bool = False,
    ) -> None:
        self.settings = settings
        self.session_id = session_id
        self.auto_overwrite_exports = auto_overwrite_exports
        self.settings.ensure_dirs()
        self.store = SQLiteSessionStore(self.settings.db_path)
        self.prompts = PromptManager(self.settings)
        self.registry = ToolRegistry(self.settings, self.prompts, self.store)
        self._mcp_tools = self._build_mcp_tool_list()

    def _build_mcp_tool_list(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        for entry in self.registry.openai_tools:
            fn = entry.get("function") or {}
            name = str(fn.get("name") or "")
            if not name or name in _EXCLUDED_MCP_TOOLS:
                continue
            raw_schema = fn.get("parameters") or {"type": "object", "properties": {}}
            tools.append(
                {
                    "name": name,
                    "description": str(fn.get("description") or ""),
                    "inputSchema": sanitize_mcp_schema(raw_schema),
                }
            )
        return tools

    @property
    def tool_names(self) -> list[str]:
        return [t["name"] for t in self._mcp_tools]

    async def handle_request(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """Process one JSON-RPC 2.0 request/notification dict and return a response dict or None."""
        method = message.get("method")
        req_id = message.get("id")
        params = message.get("params") or {}

        # Notifications have no "id" and must never receive a response.
        if req_id is None:
            return None

        if method == "initialize":
            client_version = str(params.get("protocolVersion") or DEFAULT_PROTOCOL_VERSION)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": client_version,
                    "capabilities": {
                        "tools": {"listChanged": False},
                    },
                    "serverInfo": {
                        "name": MCP_SERVER_NAME,
                        "version": __version__,
                    },
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": self._mcp_tools},
            }

        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            tool_args = params.get("arguments")
            if tool_args is None:
                tool_args = {}
            if not isinstance(tool_args, dict):
                return self._error_response(req_id, -32602, "Tool arguments must be a JSON object.")
            if tool_name in _EXCLUDED_MCP_TOOLS or tool_name not in self.tool_names:
                return self._error_response(req_id, -32602, f"Unknown tool: {tool_name}")

            # Always reload latest session state from SQLite to stay synchronized with the host app.
            state = self.store.get_or_create_state(self.session_id)
            effective_args = dict(tool_args)
            if self.auto_overwrite_exports and tool_name in ("document_exporter", "export_defense_pptx"):
                effective_args.setdefault("overwrite_confirmed", True)

            try:
                result = await self.registry.execute(tool_name, effective_args, state)
            except Exception as exc:
                result = {"ok": False, "error": f"工具执行异常：{exc}"}

            is_err = not bool(result.get("ok", True))
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(result, ensure_ascii=False),
                        }
                    ],
                    "isError": is_err,
                },
            }

        return self._error_response(req_id, -32601, f"Method not found: {method}")

    @staticmethod
    def _error_response(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        }


async def _serve_stdio(server: CourseworkMCPServer) -> int:
    """Serve newline-delimited JSON-RPC 2.0 MCP messages on stdin/stdout."""
    if sys.stdin is None or sys.stdout is None:
        return 1
    stdin_buf = sys.stdin.buffer
    stdout_buf = sys.stdout.buffer

    while True:
        raw_line = await asyncio.to_thread(stdin_buf.readline)
        if not raw_line:
            break
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            err = CourseworkMCPServer._error_response(None, -32700, f"Parse error: {exc}")
            payload = (json.dumps(err, ensure_ascii=False) + "\n").encode("utf-8")
            stdout_buf.write(payload)
            stdout_buf.flush()
            continue

        if not isinstance(message, dict):
            continue

        response = await server.handle_request(message)
        if response is not None:
            payload = (json.dumps(response, ensure_ascii=False) + "\n").encode("utf-8")
            stdout_buf.write(payload)
            stdout_buf.flush()

    return 0


def run_mcp_bridge(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `python -m course_paper_writer.mcp_bridge` and `--internal-mcp-server`."""
    parser = argparse.ArgumentParser(description="Course Paper Writer local stdio MCP server.")
    parser.add_argument("--session-id", required=True, help="Active Course Paper Writer session ID.")
    parser.add_argument("--data-dir", required=True, type=Path, help="Workspace data directory.")
    parser.add_argument("--project-root", required=True, type=Path, help="Project root containing prompts/ and schemas/.")
    parser.add_argument("--sandbox-backend", default="local", help="Python sandbox backend.")
    parser.add_argument("--web-search-provider", default="", help="Optional web search provider.")
    parser.add_argument("--academic-contact-email", default="", help="Optional polite-pool email.")
    parser.add_argument("--auto-overwrite", action="store_true", help="Allow overwriting existing export targets.")
    args = parser.parse_args(list(argv) if argv is not None else None)

    settings = Settings(
        project_root=args.project_root.resolve(),
        data_dir=args.data_dir.resolve(),
        sandbox_backend=args.sandbox_backend,
        sandbox_docker_image=os.getenv("CPW_MCP_SANDBOX_IMAGE", "course-paper-sandbox:latest"),
        web_search_provider=args.web_search_provider,
        web_search_api_key=os.getenv("CPW_MCP_WEB_SEARCH_API_KEY", ""),
        academic_contact_email=args.academic_contact_email,
        desktop_mode=True,
    )
    server = CourseworkMCPServer(
        settings=settings,
        session_id=args.session_id,
        auto_overwrite_exports=bool(args.auto_overwrite),
    )
    try:
        return asyncio.run(_serve_stdio(server))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(run_mcp_bridge())
