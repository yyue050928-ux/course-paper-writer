"""Tests for local MCP bridge, Codex/Antigravity CLI adapters, parsers, and desktop-only security gates."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from course_paper_writer.agent import CourseworkAgent
from course_paper_writer.cli_backend import (
    AntigravityEventParser,
    CLIAgentRunner,
    CLIModelOption,
    CLIProviderStatus,
    CLITurnOutput,
    CodexEventParser,
    build_antigravity_exec_argv,
    build_codex_exec_argv,
    parse_agy_models_output,
    prepare_antigravity_workspace,
)
from course_paper_writer.config import Settings
from course_paper_writer.mcp_bridge import (
    MCP_SERVER_NAME,
    CourseworkMCPServer,
    build_mcp_server_spec,
    sanitize_mcp_schema,
)
from course_paper_writer.prompts import PromptManager
from course_paper_writer.server.api import create_app
from course_paper_writer.state import SessionState, SQLiteSessionStore


@pytest.fixture()
def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def test_mcp_bridge_jsonrpc_and_schema_sanitization(tmp_path: Path, project_root: Path) -> None:
    # Empty strings in enum must be stripped recursively for strict MCP clients (Gemini/Antigravity).
    cleaned = sanitize_mcp_schema(
        {
            "type": "object",
            "properties": {
                "discipline": {"type": "string", "enum": ["", "engineering", "science"]},
            },
        }
    )
    assert "" not in cleaned["properties"]["discipline"]["enum"]
    assert cleaned["properties"]["discipline"]["enum"] == ["engineering", "science"]

    settings = Settings(
        project_root=project_root,
        data_dir=tmp_path / "data",
        desktop_mode=True,
        sandbox_backend="local",
        web_search_provider="tavily",
        web_search_api_key="tvly-super-secret-token",
    )
    settings.ensure_dirs()

    # Sensitive keys must flow via env, never CLI argv.
    cmd, args, env = build_mcp_server_spec(settings, "sess_mcp_1")
    assert cmd
    assert "--session-id" in args and "sess_mcp_1" in args
    assert "tvly-super-secret-token" not in " ".join(args)
    assert env["CPW_MCP_WEB_SEARCH_API_KEY"] == "tvly-super-secret-token"

    server = CourseworkMCPServer(settings=settings, session_id="sess_mcp_1")

    async def _run() -> None:
        init_res = await server.handle_request(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}
        )
        assert init_res is not None
        assert init_res["result"]["protocolVersion"] == "2025-03-26"
        assert init_res["result"]["serverInfo"]["name"] == MCP_SERVER_NAME

        # Notification has no id -> no response
        notif = await server.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"})
        assert notif is None

        ping_res = await server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "ping"})
        assert ping_res == {"jsonrpc": "2.0", "id": 2, "result": {}}

        list_res = await server.handle_request({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        assert list_res is not None
        tools = list_res["result"]["tools"]
        names = {t["name"] for t in tools}
        assert "confirm_step" not in names
        assert {"load_skill", "update_session_state", "academic_search", "document_exporter"} <= names

        # Verify no empty-string enum survives anywhere in exported tool schemas
        serialized = json.dumps(tools, ensure_ascii=False)
        assert '""' not in serialized or '"enum": [""' not in serialized
        for t in tools:
            if t["name"] == "update_session_state":
                disc_enum = t["inputSchema"]["properties"]["project_meta"]["properties"]["discipline"]["enum"]
                assert "" not in disc_enum

        # Call update_session_state via MCP and verify persistence in shared SQLite DB
        call_res = await server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "update_session_state",
                    "arguments": {
                        "stage": "outline_review",
                        "project_meta": {
                            "title": "MCP 集成课设报告",
                            "discipline": "engineering",
                            "discipline_confirmed": True,
                        },
                    },
                },
            }
        )
        assert call_res is not None
        assert call_res["result"]["isError"] is False
        payload = json.loads(call_res["result"]["content"][0]["text"])
        assert payload["ok"] is True
        assert payload["stage"] == "outline_review"

        loaded = SQLiteSessionStore(settings.db_path).load_state("sess_mcp_1")
        assert loaded is not None
        assert loaded.project_meta.title == "MCP 集成课设报告"
        assert loaded.project_meta.discipline == "engineering"

        # Unknown tool returns JSON-RPC invalid params error
        bad_res = await server.handle_request(
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "confirm_step", "arguments": {}}}
        )
        assert bad_res is not None and "error" in bad_res

    asyncio.run(_run())


def test_cli_argv_builders_and_sandbox_isolation(tmp_path: Path, project_root: Path) -> None:
    settings = Settings(
        project_root=project_root,
        data_dir=tmp_path / "data",
        desktop_mode=True,
        llm_provider="codex_cli",
        cli_model="gpt-5.4",
        sandbox_backend="local",
    )
    settings.ensure_dirs()
    sid = "sess_argv_01"
    workspace = (settings.sandbox_dir / sid).resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    uploads = (settings.uploads_dir / sid).resolve()
    uploads.mkdir(parents=True, exist_ok=True)

    # Codex first turn (confirm mode -> workspace-write sandbox + scoped MCP approval, never dangerous bypass)
    codex_argv = build_codex_exec_argv(
        cmd_prefix=["codex"],
        settings=settings,
        session_id=sid,
        workspace=workspace,
        approval_mode="confirm",
        reasoning_effort="high",
    )
    assert codex_argv[:4] == ["codex", "exec", "--json", "--skip-git-repo-check"]
    assert "--sandbox" in codex_argv and "workspace-write" in codex_argv
    assert "--dangerously-bypass-approvals-and-sandbox" not in codex_argv
    assert any("default_tools_approval_mode=\"approve\"" in a for a in codex_argv)
    assert any('model_reasoning_effort="high"' in a for a in codex_argv)
    assert "-m" in codex_argv and "gpt-5.4" in codex_argv
    assert "--add-dir" in codex_argv and str(uploads) in codex_argv
    assert codex_argv[-1] == "-"

    # Codex strict mode -> read-only sandbox + read-only MCP tools allowlisted only
    codex_strict = build_codex_exec_argv(
        cmd_prefix=["codex"],
        settings=settings,
        session_id=sid,
        workspace=workspace,
        approval_mode="strict",
    )
    assert "read-only" in codex_strict
    assert not any("default_tools_approval_mode" in a for a in codex_strict)
    assert any("tools.academic_search.approval_mode=\"approve\"" in a for a in codex_strict)
    assert not any("tools.python_sandbox.approval_mode" in a for a in codex_strict)

    # Codex resume turn
    codex_resume = build_codex_exec_argv(
        cmd_prefix=["codex"],
        settings=settings,
        session_id=sid,
        workspace=workspace,
        approval_mode="confirm",
        resume_thread_id="thread-abc-123",
    )
    assert codex_resume[1:3] == ["exec", "resume"]
    assert "-C" not in codex_resume
    assert codex_resume[-2:] == ["thread-abc-123", "-"]

    # Antigravity workspace preparation & argv
    agy_settings = replace(settings, llm_provider="antigravity_cli", cli_model="gemini-4-neon-high")
    ws_agy, settings_file = prepare_antigravity_workspace(
        settings=agy_settings,
        session_id=sid,
        approval_mode="confirm",
    )
    mcp_cfg_path = ws_agy / ".agents" / "mcp_config.json"
    assert mcp_cfg_path.is_file()
    mcp_cfg = json.loads(mcp_cfg_path.read_text(encoding="utf-8"))
    assert MCP_SERVER_NAME in mcp_cfg["mcpServers"]
    assert mcp_cfg["mcpServers"][MCP_SERVER_NAME]["tools"]["update_session_state"]["eager"] is True

    perm_cfg = json.loads(settings_file.read_text(encoding="utf-8"))
    assert perm_cfg["permissions"]["allow"] == [f"mcp({MCP_SERVER_NAME}/*)"]

    agy_argv = build_antigravity_exec_argv(
        cmd_prefix=["agy"],
        settings=agy_settings,
        session_id=sid,
        settings_file=settings_file,
        reasoning_effort="off",
        resume_conversation_id="conv-xyz-999",
    )
    assert "--input-format" in agy_argv and "stream-json" in agy_argv
    assert "--output-format" in agy_argv
    assert "--sandbox" in agy_argv
    assert "--disable-slash-commands" in agy_argv
    assert "--dangerously-skip-permissions" not in agy_argv
    assert "--settings" in agy_argv and str(settings_file) in agy_argv
    assert "--effort" in agy_argv and "none" in agy_argv
    assert "--conversation" in agy_argv and "conv-xyz-999" in agy_argv


def test_codex_and_antigravity_jsonl_parsers() -> None:
    async def _run() -> None:
        # 1. Codex JSONL events
        c_tokens: list[str] = []
        c_tools: list[tuple[str, str]] = []
        cp = CodexEventParser()
        codex_lines = [
            json.dumps({"type": "thread.started", "thread_id": "t_001"}),
            # Benign config warning should not fail the turn
            json.dumps({"type": "item.completed", "item": {"id": "i0", "type": "error", "message": "ignored key"}}),
            json.dumps(
                {
                    "type": "item.started",
                    "item": {
                        "id": "i1",
                        "type": "mcp_tool_call",
                        "tool": f"mcp_{MCP_SERVER_NAME}_load_skill",
                        "arguments": {"skill_name": "term_paper"},
                    },
                }
            ),
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {
                        "id": "i1",
                        "type": "mcp_tool_call",
                        "tool": f"mcp_{MCP_SERVER_NAME}_load_skill",
                        "arguments": {"skill_name": "term_paper"},
                        "result": {"content": [{"type": "text", "text": '{"ok": true, "skill_name": "term_paper"}'}]},
                    },
                }
            ),
            json.dumps({"type": "item.updated", "item": {"id": "i2", "type": "agent_message", "text": "你好"}}),
            json.dumps({"type": "item.completed", "item": {"id": "i2", "type": "agent_message", "text": "你好，同学！"}}),
        ]
        for ln in codex_lines:
            await cp.feed_line(
                ln,
                on_token=lambda t: asyncio.sleep(0, result=c_tokens.append(t)),
                on_tool_start=lambda n, a: asyncio.sleep(0, result=c_tools.append(("start", n))),
                on_tool_end=lambda n, r: asyncio.sleep(0, result=c_tools.append(("end", n))),
            )
        assert cp.thread_id == "t_001"
        assert "".join(c_tokens) == "你好，同学！"
        assert c_tools == [("start", "load_skill"), ("end", "load_skill")]
        assert cp.tool_events[0]["result"]["ok"] is True
        assert cp.fatal_error == ""

        # 2. Antigravity NDJSON events
        a_tokens: list[str] = []
        a_tools: list[tuple[str, str]] = []
        ap = AntigravityEventParser()
        agy_lines = [
            json.dumps({"event": "init", "conversation_id": "conv_777", "init": {"cwd": "/tmp"}}),
            json.dumps(
                {
                    "event": "step_update",
                    "step_update": {
                        "conversation_id": "conv_777",
                        "step_index": 2,
                        "state": "DONE",
                        "step_type": "tool",
                        "tool_name": "call_mcp_tool",
                        "tool_info": {
                            "name": "call_mcp_tool",
                            "parameters": {"ToolName": "academic_search", "Arguments": {"query": "transformer"}},
                            "output": '{"ok": true, "count": 3}',
                        },
                    },
                }
            ),
            json.dumps(
                {
                    "event": "step_update",
                    "step_update": {
                        "conversation_id": "conv_777",
                        "step_index": 3,
                        "state": "ACTIVE",
                        "step_type": "agent_response",
                        "text_delta": "检索完成，",
                    },
                }
            ),
            json.dumps(
                {
                    "event": "step_update",
                    "step_update": {
                        "conversation_id": "conv_777",
                        "step_index": 3,
                        "state": "DONE",
                        "step_type": "agent_response",
                        "text_delta": "共找到 3 篇文献。",
                    },
                }
            ),
            json.dumps(
                {
                    "event": "result",
                    "result": {
                        "conversation_id": "conv_777",
                        "status": "SUCCESS",
                        "response": "检索完成，共找到 3 篇文献。",
                    },
                }
            ),
        ]
        for ln in agy_lines:
            await ap.feed_line(
                ln,
                on_token=lambda t: asyncio.sleep(0, result=a_tokens.append(t)),
                on_tool_start=lambda n, a: asyncio.sleep(0, result=a_tools.append(("start", n))),
                on_tool_end=lambda n, r: asyncio.sleep(0, result=a_tools.append(("end", n))),
            )
        assert ap.conversation_id == "conv_777"
        assert "".join(a_tokens) == "检索完成，共找到 3 篇文献。"
        assert a_tools == [("start", "academic_search"), ("end", "academic_search")]
        assert ap.tool_events[0]["result"]["count"] == 3
        assert ap.fatal_error == ""

        # 3. `agy models` parser
        parsed_models = parse_agy_models_output(
            "Fetching available models...\n"
            "gemini-4-neon-high\tGemini 4 Neon (High)\n"
            "claude-sonnet-5-5-medium\tClaude Sonnet 5.5 (Medium)\n"
        )
        assert [m.id for m in parsed_models] == ["gemini-4-neon-high", "claude-sonnet-5-5-medium"]

    asyncio.run(_run())


def test_desktop_only_security_gate_and_sse_cli_chat(tmp_path: Path, project_root: Path) -> None:
    web_settings = Settings(
        project_root=project_root,
        llm_api_key="",
        data_dir=tmp_path / "web_data",
        jwt_secret="cli-gate-test-secret-2026",
        sandbox_backend="local",
        desktop_mode=False,
        allow_user_api_keys=True,
    )
    desktop_settings = replace(web_settings, data_dir=tmp_path / "desk_data", desktop_mode=True)

    async def _fake_detector() -> dict[str, CLIProviderStatus]:
        return {
            "codex_cli": CLIProviderStatus(
                provider="codex_cli",
                display_name="OpenAI Codex CLI",
                binary_name="codex",
                installed=True,
                version="codex-cli 0.175.0",
                logged_in=True,
                ready=True,
                status_detail="已就绪（Logged in using ChatGPT）",
            ),
            "antigravity_cli": CLIProviderStatus(
                provider="antigravity_cli",
                display_name="Google Antigravity CLI",
                binary_name="agy",
                installed=True,
                version="1.5.30",
                logged_in=True,
                ready=True,
                status_detail="已就绪（已登录，检测到 2 个可用模型）",
                models=[
                    CLIModelOption(id="gemini-4-neon-high", label="Gemini 4 Neon (High)"),
                    CLIModelOption(id="gemini-4-carbon-medium", label="Gemini 4 Carbon (Medium)"),
                ],
            ),
        }

    class _FakeCLIRunner:
        def __init__(self, effective_cfg: Settings) -> None:
            self.cfg = effective_cfg

        async def run_turn(
            self,
            *,
            provider: str,
            state: SessionState,
            user_message: str,
            uploaded_files: list[str],
            approval_mode: str = "confirm",
            reasoning_effort: str | None = None,
            on_stream_start: Any = None,
            on_token: Any = None,
            on_stream_end: Any = None,
            on_tool_start: Any = None,
            on_tool_end: Any = None,
        ) -> CLITurnOutput:
            # Simulate MCP bridge updating SQLite state + writing hidden config + real export
            store = SQLiteSessionStore(self.cfg.db_path)
            st = store.load_state(state.session_id) or state
            st.project_meta.title = "本地 CLI 写作测试"
            st.stage = "outline_review"
            store.save_state(st)

            ws = self.cfg.sandbox_dir / state.session_id
            ws.mkdir(parents=True, exist_ok=True)
            (ws / ".cpw_agy_settings.json").write_text("{}", encoding="utf-8")
            (ws / "plot_result.png").write_bytes(b"PNG")

            if on_tool_start:
                await on_tool_start("update_session_state", {"project_meta": {"title": "本地 CLI 写作测试"}})
            if on_tool_end:
                await on_tool_end("update_session_state", {"ok": True})
            if on_token:
                await on_token("已通过官方本地 CLI ")
                await on_token(f"({provider}) 完成大纲规划。")
            return CLITurnOutput(
                reply=f"已通过官方本地 CLI ({provider}) 完成大纲规划。",
                thread_id="conv_mock_888",
            )

    web_app = create_app(web_settings, cli_status_detector=_fake_detector)
    desktop_app = create_app(
        desktop_settings,
        cli_runner_factory=_FakeCLIRunner,
        cli_status_detector=_fake_detector,
    )

    async def _run() -> None:
        # Direct CLIAgentRunner guard when desktop_mode=False
        raw_runner = CLIAgentRunner(
            settings=web_settings,
            prompts=PromptManager(web_settings),
            store=SQLiteSessionStore(web_settings.db_path),
        )
        with pytest.raises(PermissionError):
            await raw_runner.run_turn(
                provider="codex_cli",
                state=SessionState(),
                user_message="hi",
                uploaded_files=[],
            )

        # 1. Web server MUST block all CLI endpoints and provider switching
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=web_app), base_url="http://test") as wc:
            hw = (await wc.get("/api/health")).json()
            assert hw["cli_backends_enabled"] is False
            reg = await wc.post("/api/auth/register", json={"username": "web_stu", "password": "password123"})
            wh = {"Authorization": f"Bearer {reg.json()['token']}"}

            assert (await wc.get("/api/cli/status", headers=wh)).status_code == 403
            assert (
                await wc.put("/api/settings", headers=wh, json={"llm_provider": "codex_cli"})
            ).status_code == 403
            assert (
                await wc.post("/api/settings/test", headers=wh, json={"llm_provider": "antigravity_cli"})
            ).status_code == 403

        # 2. Desktop server allows CLI discovery, provider switch, readiness test, and SSE chat without API key
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=desktop_app), base_url="http://test") as dc:
            hd = (await dc.get("/api/health")).json()
            assert hd["cli_backends_enabled"] is True
            desk_auth = await dc.post("/api/auth/desktop")
            dh = {"Authorization": f"Bearer {desk_auth.json()['token']}"}

            cli_st = await dc.get("/api/cli/status", headers=dh)
            assert cli_st.status_code == 200
            assert cli_st.json()["providers"]["codex_cli"]["ready"] is True
            assert len(cli_st.json()["providers"]["antigravity_cli"]["models"]) == 2

            # Test invalid vs valid Antigravity model slug
            bad_model = await dc.post(
                "/api/settings/test",
                headers=dh,
                json={"llm_provider": "antigravity_cli", "cli_model": "nonexistent-model"},
            )
            assert bad_model.status_code == 200
            assert bad_model.json()["ok"] is False

            good_model = await dc.post(
                "/api/settings/test",
                headers=dh,
                json={"llm_provider": "antigravity_cli", "cli_model": "gemini-4-neon-high"},
            )
            assert good_model.status_code == 200
            assert good_model.json()["ok"] is True

            # Switch desktop settings to Antigravity CLI without any API key
            saved = await dc.put(
                "/api/settings",
                headers=dh,
                json={"llm_provider": "antigravity_cli", "cli_model": "gemini-4-neon-high"},
            )
            assert saved.status_code == 200
            sbody = saved.json()
            assert sbody["llm_provider"] == "antigravity_cli"
            assert sbody["has_effective_api_key"] is False
            assert sbody["has_effective_backend"] is True

            # Start session & stream chat via mocked CLI runner
            sid = (await dc.post("/api/sessions", json={}, headers=dh)).json()["session_id"]
            seen_events: list[str] = []
            tokens: list[str] = []
            done_payload: dict[str, Any] = {}

            async with dc.stream(
                "POST",
                f"/api/sessions/{sid}/chat",
                json={"message": "帮我规划人工智能导论结课论文大纲", "reasoning_effort": "medium"},
                headers=dh,
            ) as resp:
                assert resp.status_code == 200
                ev_name = ""
                async for line in resp.aiter_lines():
                    if line.startswith("event:"):
                        ev_name = line[6:].strip()
                    elif line.startswith("data:"):
                        data = json.loads(line[5:].strip())
                        seen_events.append(ev_name)
                        if ev_name == "token":
                            tokens.append(data["text"])
                        elif ev_name == "done":
                            done_payload = data

            assert "tool_start" in seen_events
            assert "tool_end" in seen_events
            assert "state_update" in seen_events
            assert "done" in seen_events
            assert "antigravity_cli" in "".join(tokens)
            assert done_payload["state"]["project_meta"]["title"] == "本地 CLI 写作测试"
            assert done_payload["state"]["cli_threads"]["antigravity"] == "conv_mock_888"
            # Hidden internal CLI files must not leak into student artifacts
            artifact_names = [a["name"] for a in done_payload["artifacts"]]
            assert "plot_result.png" in artifact_names
            assert ".cpw_agy_settings.json" not in artifact_names

    asyncio.run(_run())
