"""Tests for local MCP bridge, Codex/Antigravity CLI adapters, parsers, and desktop-only security gates."""

from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import replace
from datetime import datetime, timezone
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
    CLIQuotaBucket,
    CLIQuotaGroup,
    CLIQuotaInfo,
    CLITurnOutput,
    CodexEventParser,
    build_antigravity_exec_argv,
    build_codex_exec_argv,
    parse_agy_models_output,
    parse_antigravity_usage_output,
    parse_codex_models_payload,
    parse_codex_rate_limits_payload,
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


def test_cli_quota_parsers_codex_and_antigravity() -> None:
    ref_now = datetime(2026, 12, 12, 8, 53, 0, tzinfo=timezone.utc)

    # 1. Antigravity JSON output
    agy_json = json.dumps(
        {
            "status": "SUCCESS",
            "command": {
                "name": "usage",
                "data": {
                    "groups": [
                        {
                            "name": "Gemini Models",
                            "description": "Models within this group: Gemini 4 Neon, Gemini 4 Carbon",
                            "buckets": [
                                {
                                    "id": "gemini-weekly",
                                    "name": "Weekly Limit Remaining",
                                    "window": "weekly",
                                    "remaining_fraction": 0.2748,
                                    "reset_time": "2026-12-14T10:34:46Z",
                                },
                                {
                                    "id": "gemini-5h",
                                    "name": "Five Hour Limit Remaining",
                                    "window": "5h",
                                    "remaining_fraction": 0.7366,
                                    "reset_time": "2026-12-12T12:46:02Z",
                                },
                            ],
                        },
                        {
                            "name": "Claude and GPT models",
                            "description": "Models within this group: Claude Opus 5.5, Claude Sonnet 5.5",
                            "buckets": [
                                {
                                    "id": "3p-5h",
                                    "name": "Five Hour Limit Remaining",
                                    "window": "5h",
                                    "remaining_fraction": 0.0331,
                                    "reset_time": "2026-12-12T12:11:42Z",
                                }
                            ],
                        },
                    ]
                },
            },
        }
    )
    agy_q = parse_antigravity_usage_output(agy_json, now=ref_now)
    assert agy_q.available is True
    assert agy_q.provider == "antigravity_cli"
    assert len(agy_q.groups) == 2
    assert agy_q.groups[0].name == "Gemini 系列模型"
    assert agy_q.groups[0].description.startswith("含模型：")
    assert agy_q.groups[0].buckets[0].remaining_percent == 27.5
    assert agy_q.groups[0].buckets[1].remaining_percent == 73.7
    assert "天" in agy_q.groups[0].buckets[0].reset_hint
    assert "小时" in agy_q.groups[0].buckets[1].reset_hint
    assert "Gemini" in agy_q.summary and "Claude/GPT" in agy_q.summary

    # 2. Antigravity TSV fallback
    agy_tsv = (
        "Gemini Models\tFive Hour Limit Remaining\t74%\t2026-12-12T12:46:02Z\n"
        "Claude and GPT models\tWeekly Limit Remaining\t11%\t2026-12-17T16:09:42Z\n"
    )
    agy_q_tsv = parse_antigravity_usage_output(agy_tsv, now=ref_now)
    assert agy_q_tsv.available is True
    assert len(agy_q_tsv.groups) == 2
    assert agy_q_tsv.groups[0].buckets[0].remaining_percent == 74.0
    assert agy_q_tsv.groups[1].buckets[0].remaining_percent == 11.0

    # 3. Codex app-server rateLimits payload (Plus plan with primary 5h + secondary weekly + credits)
    codex_payload = {
        "ordinaryUsageAllowed": True,
        "rateLimitsByLimitId": {
            "codex": {
                "limitId": "codex",
                "limitName": None,
                "planType": "plus",
                "primary": {
                    "usedPercent": 18,
                    "windowDurationMins": 300,
                    "resetsAt": int(datetime(2026, 12, 12, 11, 53, 0, tzinfo=timezone.utc).timestamp()),
                },
                "secondary": {
                    "usedPercent": 35,
                    "windowDurationMins": 10080,
                    "resetsAt": int(datetime(2026, 12, 16, 8, 53, 0, tzinfo=timezone.utc).timestamp()),
                },
                "credits": {"hasCredits": True, "unlimited": False, "balance": "$12.50"},
                "spendControlReached": False,
                "rateLimitReachedType": None,
            }
        },
    }
    codex_q = parse_codex_rate_limits_payload(codex_payload, now=ref_now)
    assert codex_q.available is True
    assert codex_q.plan_label == "ChatGPT Plus"
    assert codex_q.credits_label == "附加余额：$12.50"
    assert len(codex_q.groups) == 1
    assert [b.window for b in codex_q.groups[0].buckets] == ["5h", "weekly"]
    assert [b.remaining_percent for b in codex_q.groups[0].buckets] == [82.0, 65.0]
    assert "3 小时" in codex_q.groups[0].buckets[0].reset_hint
    assert "4 天" in codex_q.groups[0].buckets[1].reset_hint

    # 4. Codex reached limit warning
    codex_limited = parse_codex_rate_limits_payload(
        {
            "ordinaryUsageAllowed": False,
            "rateLimits": {
                "limitId": "codex",
                "planType": "free",
                "primary": {"usedPercent": 100, "windowDurationMins": 43200, "resetsAt": 0},
                "rateLimitReachedType": "rate_limit_reached",
            },
        },
        now=ref_now,
    )
    assert codex_limited.available is True
    assert codex_limited.groups[0].buckets[0].remaining_percent == 0.0
    assert "上限" in codex_limited.note


def test_cli_quota_api_desktop_only_and_refresh(tmp_path: Path, project_root: Path) -> None:
    calls: list[bool] = []

    async def fake_quota_fetcher(*, force_refresh: bool = False) -> tuple[dict[str, CLIQuotaInfo], bool]:
        calls.append(force_refresh)
        return (
            {
                "codex_cli": CLIQuotaInfo(
                    provider="codex_cli",
                    display_name="OpenAI Codex CLI",
                    available=True,
                    plan_label="ChatGPT Free",
                    summary="30d 100%",
                    groups=[
                        CLIQuotaGroup(
                            name="Codex 订阅额度",
                            buckets=[
                                CLIQuotaBucket(
                                    id="codex-primary",
                                    label="30 天窗口",
                                    window="30d",
                                    remaining_percent=100.0,
                                    used_percent=0.0,
                                )
                            ],
                        )
                    ],
                ),
                "antigravity_cli": CLIQuotaInfo(
                    provider="antigravity_cli",
                    display_name="Google Antigravity CLI",
                    available=True,
                    plan_label="Google Antigravity",
                    summary="Gemini 5h 74%",
                    groups=[
                        CLIQuotaGroup(
                            name="Gemini 系列模型",
                            buckets=[
                                CLIQuotaBucket(
                                    id="gemini-5h",
                                    label="5 小时额度",
                                    window="5h",
                                    remaining_percent=74.0,
                                    used_percent=26.0,
                                )
                            ],
                        )
                    ],
                ),
            },
            not force_refresh,
        )

    web_settings = Settings(
        project_root=project_root,
        data_dir=tmp_path / "web_q",
        desktop_mode=False,
        sandbox_backend="local",
    )
    desktop_settings = Settings(
        project_root=project_root,
        data_dir=tmp_path / "desk_q",
        desktop_mode=True,
        sandbox_backend="local",
    )
    web_app = create_app(web_settings, cli_quota_fetcher=fake_quota_fetcher)
    desktop_app = create_app(desktop_settings, cli_quota_fetcher=fake_quota_fetcher)

    async def _run() -> None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=web_app), base_url="http://test") as wc:
            reg = await wc.post("/api/auth/register", json={"username": "web_q_stu", "password": "password123"})
            wh = {"Authorization": f"Bearer {reg.json()['token']}"}
            assert (await wc.get("/api/cli/quota", headers=wh)).status_code == 403
            assert calls == []

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=desktop_app), base_url="http://test") as dc:
            desk_auth = await dc.post("/api/auth/desktop")
            dh = {"Authorization": f"Bearer {desk_auth.json()['token']}"}

            r1 = await dc.get("/api/cli/quota", headers=dh)
            assert r1.status_code == 200
            b1 = r1.json()
            assert b1["desktop_mode"] is True
            assert b1["cached"] is True
            assert b1["providers"]["codex_cli"]["available"] is True
            assert b1["providers"]["antigravity_cli"]["groups"][0]["buckets"][0]["remaining_percent"] == 74.0

            r2 = await dc.get("/api/cli/quota?refresh=true", headers=dh)
            assert r2.status_code == 200
            assert r2.json()["cached"] is False
            assert calls == [False, True]

    asyncio.run(_run())


def test_parse_codex_models_payload_and_models_api(tmp_path: Path, project_root: Path) -> None:
    parsed = parse_codex_models_payload(
        {
            "data": [
                {
                    "id": "hidden-internal",
                    "model": "hidden-internal",
                    "displayName": "Hidden",
                    "hidden": True,
                    "isDefault": False,
                },
                {
                    "id": "gpt-5.4-mini",
                    "model": "gpt-5.4-mini",
                    "displayName": "GPT-5.4 Mini",
                    "description": "Fast responses",
                    "hidden": False,
                    "isDefault": False,
                },
                {
                    "id": "gpt-5.4",
                    "model": "gpt-5.4",
                    "displayName": "GPT-5.4",
                    "description": "Frontier model",
                    "hidden": False,
                    "isDefault": True,
                },
                {
                    "id": "gpt-5.4",
                    "model": "gpt-5.4",
                    "displayName": "Duplicate",
                    "hidden": False,
                    "isDefault": False,
                },
            ]
        }
    )
    assert [m.id for m in parsed] == ["gpt-5.4", "gpt-5.4-mini"]
    assert parsed[0].is_default is True
    assert parsed[0].label == "GPT-5.4"
    assert parsed[0].description == "Frontier model"

    async def fake_cli_detector() -> dict[str, CLIProviderStatus]:
        return {
            "codex_cli": CLIProviderStatus(
                provider="codex_cli",
                display_name="OpenAI Codex CLI",
                binary_name="codex",
                installed=True,
                logged_in=True,
                ready=True,
                status_detail="已就绪",
                models=parsed,
            ),
            "antigravity_cli": CLIProviderStatus(
                provider="antigravity_cli",
                display_name="Google Antigravity CLI",
                binary_name="agy",
                installed=True,
                logged_in=True,
                ready=True,
                status_detail="已就绪",
                models=[
                    CLIModelOption(id="gemini-4-neon-high", label="Gemini 4 Neon (High)"),
                    CLIModelOption(id="claude-sonnet-5-5-medium", label="Claude Sonnet 5.5 (Medium)"),
                ],
            ),
        }

    api_fetch_mode = {"fail": False}

    async def fake_api_models_fetcher(_effective: Settings) -> list[str]:
        if api_fetch_mode["fail"]:
            raise RuntimeError("models endpoint disabled")
        return ["deepseek-chat", "deepseek-reasoner", "text-embedding-3-small", "whisper-1"]

    settings = Settings(
        project_root=project_root,
        data_dir=tmp_path / "models_api",
        desktop_mode=True,
        sandbox_backend="local",
    )
    app = create_app(
        settings,
        cli_status_detector=fake_cli_detector,
        api_models_fetcher=fake_api_models_fetcher,
    )

    async def _run() -> None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            auth = await client.post("/api/auth/desktop")
            hdrs = {"Authorization": f"Bearer {auth.json()['token']}"}

            # 1. Unconfigured API mode -> empty model list
            m0 = await client.get("/api/models", headers=hdrs)
            assert m0.status_code == 200
            assert m0.json()["source"] == "none"
            assert m0.json()["models"] == []

            # 2. Configure API key -> live /models filtered cleanly (no embedding/whisper)
            save_api = await client.put(
                "/api/settings",
                json={
                    "llm_provider": "api",
                    "llm_api_key": "sk-test-models-key",
                    "llm_base_url": "https://api.deepseek.com/v1",
                    "llm_model": "deepseek-chat",
                },
                headers=hdrs,
            )
            assert save_api.status_code == 200
            m1 = await client.get("/api/models", headers=hdrs)
            assert m1.status_code == 200
            body1 = m1.json()
            assert body1["provider"] == "api"
            assert body1["source"] == "api"
            assert [m["id"] for m in body1["models"]] == ["deepseek-chat", "deepseek-reasoner"]

            # Quick-switch API model without overwriting API key
            sw_api = await client.put(
                "/api/settings",
                json={"llm_provider": "api", "llm_model": "deepseek-reasoner"},
                headers=hdrs,
            )
            assert sw_api.status_code == 200
            assert sw_api.json()["llm_model"] == "deepseek-reasoner"
            assert sw_api.json()["has_user_api_key"] is True

            # Fallback to curated presets when remote /models fails
            api_fetch_mode["fail"] = True
            m_fallback = await client.get("/api/models?refresh=true", headers=hdrs)
            assert m_fallback.status_code == 200
            fb_body = m_fallback.json()
            assert fb_body["source"] == "preset"
            assert "deepseek-chat" in [m["id"] for m in fb_body["models"]]
            assert "deepseek-reasoner" in [m["id"] for m in fb_body["models"]]

            # 3. Switch to Codex CLI -> gets codex app-server models
            await client.put(
                "/api/settings",
                json={"llm_provider": "codex_cli", "cli_model": ""},
                headers=hdrs,
            )
            m_codex = await client.get("/api/models", headers=hdrs)
            assert m_codex.status_code == 200
            cb = m_codex.json()
            assert cb["provider"] == "codex_cli"
            assert cb["source"] == "cli"
            assert [m["id"] for m in cb["models"]] == ["gpt-5.4", "gpt-5.4-mini"]

            # Quick-switch Codex CLI model and reset back to default
            sw_codex = await client.put(
                "/api/settings",
                json={"llm_provider": "codex_cli", "cli_model": "gpt-5.4-mini"},
                headers=hdrs,
            )
            assert sw_codex.status_code == 200
            assert sw_codex.json()["cli_model"] == "gpt-5.4-mini"

            reset_codex = await client.put(
                "/api/settings",
                json={"llm_provider": "codex_cli", "cli_model": ""},
                headers=hdrs,
            )
            assert reset_codex.status_code == 200
            assert reset_codex.json()["cli_model"] == ""

            # 4. Switch to Antigravity CLI -> gets agy models
            await client.put(
                "/api/settings",
                json={"llm_provider": "antigravity_cli", "cli_model": "gemini-4-neon-high"},
                headers=hdrs,
            )
            m_agy = await client.get("/api/models", headers=hdrs)
            assert m_agy.status_code == 200
            ab = m_agy.json()
            assert ab["provider"] == "antigravity_cli"
            assert ab["current_model"] == "gemini-4-neon-high"
            assert [m["id"] for m in ab["models"]] == ["gemini-4-neon-high", "claude-sonnet-5-5-medium"]

    asyncio.run(_run())


def test_doubao_cli_parser_builder_and_single_shot_bridge(tmp_path: Path) -> None:
    from course_paper_writer.cli_backend import (
        DoubaoEventParser,
        build_doubao_exec_argv,
        parse_doubao_models_output,
        prepare_doubao_workspace,
    )
    from course_paper_writer.mcp_bridge import run_mcp_bridge

    # 1. Model list parser handles mixed log lines + default-first sorting
    raw_models = "\n".join(
        [
            '[cli-chat] {"level":"info","eventName":"cli_task_started"}',
            json.dumps(
                {
                    "type": "result",
                    "subtype": "success",
                    "is_error": False,
                    "result": {
                        "type": "model_list",
                        "models": [
                            {"id": "5", "name": "Doubao 2.1 Pro", "is_default": False, "efforts": ["low", "medium", "high"]},
                            {"id": "person-deepseek-v4-1-flash", "name": "DeepSeek V4.1 Flash", "is_default": True, "efforts": ["low", "high", "max"]},
                        ],
                    },
                },
                ensure_ascii=False,
            ),
        ]
    )
    parsed_models = parse_doubao_models_output(raw_models)
    assert [m.id for m in parsed_models] == ["person-deepseek-v4-1-flash", "5"]
    assert parsed_models[0].is_default is True
    assert parsed_models[0].label == "DeepSeek V4.1 Flash"
    assert "low / high / max" in parsed_models[0].description

    # 2. Workspace preparation writes non-secret wrapper + AGENTS.md; secrets stay in env only
    project_root = Path(__file__).resolve().parents[1]
    settings = Settings(
        project_root=project_root,
        data_dir=tmp_path / "db_data",
        desktop_mode=True,
        llm_provider="doubao_cli",
        cli_model="5",
        web_search_provider="tavily",
        web_search_api_key="tvly-super-secret",
        sandbox_backend="local",
    )
    workspace, extra_env = prepare_doubao_workspace(
        settings=settings,
        session_id="sess_db_1",
        approval_mode="strict",
    )
    assert (workspace / "AGENTS.md").is_file()
    agents_text = (workspace / "AGENTS.md").read_text(encoding="utf-8")
    assert "tvly-super-secret" not in agents_text
    assert extra_env["CPW_MCP_WEB_SEARCH_API_KEY"] == "tvly-super-secret"
    wrapper_name = "cpw_tool.cmd" if sys.platform == "win32" else "cpw_tool.sh"
    wrapper_text = (workspace / wrapper_name).read_text(encoding="utf-8")
    assert "--read-only" in wrapper_text
    assert "tvly-super-secret" not in wrapper_text

    # 3. Argv builder maps model, effort clamp, resume & permission mode cleanly
    argv = build_doubao_exec_argv(
        cmd_prefix=["node", "/opt/doubao/run.cjs"],
        settings=settings,
        workspace=workspace,
        approval_mode="auto",
        reasoning_effort="xhigh",
        resume_session_id="3846001",
    )
    assert argv[:4] == ["node", "/opt/doubao/run.cjs", "-C", str(workspace)]
    assert "--resume" in argv and "3846001" in argv
    assert "--model" in argv and "5" in argv
    assert "--effort" in argv and "high" in argv
    assert "--permission-mode" in argv and "always_allow" in argv
    assert argv[-4:] == ["-p", "-", "--output-format", "stream-json"]

    # 4. Stream-JSON parser normalizes cpw_tool Bash calls + extracts generated files & deltas
    async def _run_parser() -> None:
        parser = DoubaoEventParser()
        tokens: list[str] = []
        started: list[tuple[str, dict[str, Any]]] = []
        ended: list[tuple[str, dict[str, Any]]] = []

        async def _on_tok(t: str) -> None:
            tokens.append(t)

        async def _on_start(name: str, args: dict[str, Any]) -> None:
            started.append((name, args))

        async def _on_end(name: str, res: dict[str, Any]) -> None:
            ended.append((name, res))

        events = [
            json.dumps({"type": "system", "subtype": "init", "session_id": "db_sess_99"}),
            json.dumps(
                {
                    "type": "assistant",
                    "session_id": "db_sess_99",
                    "message": {
                        "role": "assistant",
                        "content": [
                            {
                                "type": "tool_use",
                                "id": "tu_1",
                                "name": "Bash",
                                "input": {
                                    "command": '.\\cpw_tool.cmd --call-tool document_exporter --args-json \'{"format": "docx"}\''
                                },
                            }
                        ],
                    },
                }
            ),
            json.dumps(
                {
                    "type": "user",
                    "session_id": "db_sess_99",
                    "message": {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": "tu_1",
                                "is_error": False,
                                "content": [
                                    {
                                        "type": "text",
                                        "text": 'Command \'...\' exited with code 0. stdout: {"ok": true, "output_path": "exports/paper.docx"}',
                                    }
                                ],
                            }
                        ],
                    },
                }
            ),
            json.dumps(
                {
                    "type": "stream_event",
                    "session_id": "db_sess_99",
                    "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "已完成导出"}},
                }
            ),
            json.dumps(
                {
                    "type": "result",
                    "subtype": "success",
                    "is_error": False,
                    "session_id": "db_sess_99",
                    "result": {"type": "text", "content": "已完成导出"},
                }
            ),
        ]
        for line in events:
            await parser.feed_line(line, on_token=_on_tok, on_tool_start=_on_start, on_tool_end=_on_end)

        assert parser.session_id == "db_sess_99"
        assert "".join(tokens) == "已完成导出"
        assert started == [("document_exporter", {"format": "docx"})]
        assert ended[0][0] == "document_exporter"
        assert ended[0][1]["ok"] is True
        assert parser.generated_files == ["exports/paper.docx"]

    asyncio.run(_run_parser())

    # 5. Single-shot mcp_bridge --call-tool updates ledger & enforces --read-only gate
    rc_ok = run_mcp_bridge(
        [
            "--session-id",
            "sess_db_1",
            "--data-dir",
            str(settings.data_dir),
            "--project-root",
            str(project_root),
            "--call-tool",
            "update_session_state",
            "--args-json",
            json.dumps({"project_meta": {"title": "豆包 CLI 论文测试"}}, ensure_ascii=False),
            "--read-only",
        ]
    )
    assert rc_ok == 0
    store = SQLiteSessionStore(settings.db_path)
    loaded = store.load_state("sess_db_1")
    assert loaded is not None and loaded.project_meta.title == "豆包 CLI 论文测试"

    rc_blocked = run_mcp_bridge(
        [
            "--session-id",
            "sess_db_1",
            "--data-dir",
            str(settings.data_dir),
            "--project-root",
            str(project_root),
            "--call-tool",
            "document_exporter",
            "--args-json",
            "{}",
            "--read-only",
        ]
    )
    assert rc_blocked == 2

    # 6. Internal Doubao helper & underscore temp files are hidden from student artifacts
    from course_paper_writer.server.api import _list_session_artifacts

    (workspace / "chart.png").write_bytes(b"\x89PNG\r\n")
    (workspace / "_cpw_update_args.json").write_text("{}", encoding="utf-8")
    (workspace / "_page1.png").write_bytes(b"\x89PNG\r\n")
    (workspace / "_preview.pdf").write_bytes(b"%PDF-1.4")
    (workspace / "_cpw_build_docx.py").write_text("print(1)", encoding="utf-8")
    art_names = [a["name"] for a in _list_session_artifacts(settings, "sess_db_1")]
    assert "chart.png" in art_names
    assert "AGENTS.md" not in art_names
    assert wrapper_name not in art_names
    assert "_cpw_update_args.json" not in art_names
    assert "_page1.png" not in art_names
    assert "_preview.pdf" not in art_names
    assert "_cpw_build_docx.py" not in art_names

    # 7. AGENTS.md includes update_session_state schema, rubric_peer_review gate & visual-picker template
    assert "first_use_definition" in agents_text
    assert "rubric_items" in agents_text
    assert "rubric_peer_review" in agents_text
    assert "```visual-picker" in agents_text

    # 8. Single-shot bridge emits structured tool_start/tool_end to CPW_TOOL_EVENT_LOG
    import os

    ev_log = workspace / ".cpw_test_events.jsonl"
    prev_env = os.environ.get("CPW_TOOL_EVENT_LOG")
    os.environ["CPW_TOOL_EVENT_LOG"] = str(ev_log)
    try:
        rc_ev = run_mcp_bridge(
            [
                "--session-id",
                "sess_db_1",
                "--data-dir",
                str(settings.data_dir),
                "--project-root",
                str(project_root),
                "--call-tool",
                "load_skill",
                "--args-json",
                json.dumps({"skill_name": "rubric_peer_review"}),
            ]
        )
        assert rc_ev == 0
    finally:
        if prev_env is None:
            os.environ.pop("CPW_TOOL_EVENT_LOG", None)
        else:
            os.environ["CPW_TOOL_EVENT_LOG"] = prev_env

    ev_lines = [json.loads(line) for line in ev_log.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert [e["event"] for e in ev_lines] == ["tool_start", "tool_end"]
    assert ev_lines[0]["tool"] == "load_skill"
    assert ev_lines[1]["tool"] == "load_skill"
    assert ev_lines[1]["result"]["ok"] is True
