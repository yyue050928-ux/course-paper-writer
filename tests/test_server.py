"""API tests covering multi-user JWT auth, tenant isolation, API key guard, SSE interactive approvals, and Docker sandbox."""

from __future__ import annotations

import asyncio
import json
import socket
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import uvicorn

from course_paper_writer.config import Settings
from course_paper_writer.server.api import create_app
from course_paper_writer.tools.python_sandbox import build_docker_sandbox_command, run_python_sandbox


def _make_mock_sse_client() -> Any:
    """Test-only streaming LLM mock exercising tool approval, confirm_step, and token streaming."""

    class _MockCompletions:
        def __init__(self) -> None:
            self.round = 0

        async def create(self, **kwargs: Any) -> Any:
            self.round += 1

            async def _gen(chunks: list[Any]) -> Any:
                for ch in chunks:
                    await asyncio.sleep(0.005)
                    yield ch

            def _txt(tok: str) -> Any:
                return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=tok, tool_calls=None))])

            def _tc(idx: int, cid: str, name: str, args_str: str) -> Any:
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            delta=SimpleNamespace(
                                content=None,
                                tool_calls=[
                                    SimpleNamespace(
                                        index=idx,
                                        id=cid,
                                        function=SimpleNamespace(name=name, arguments=args_str),
                                    )
                                ],
                            )
                        )
                    ]
                )

            if self.round == 1:
                return _gen(
                    [
                        _tc(0, "s1", "load_skill", '{"skill_name": "lab_report"}'),
                        _tc(1, "s2", "python_sandbox", '{"purpose": "uncertainty", "code": "print(9.800)"}'),
                    ]
                )
            if self.round == 2:
                return _gen(
                    [
                        _tc(
                            0,
                            "s3",
                            "confirm_step",
                            json.dumps(
                                {
                                    "step_title": "确认实验报告大纲",
                                    "summary": "大纲已就绪",
                                    "options": ["确认大纲", "修改大纲"],
                                },
                                ensure_ascii=False,
                            ),
                        )
                    ]
                )
            reply = "已完成实验计算与大纲确认。"
            self.round = 0
            return _gen([_txt(reply[i : i + 4]) for i in range(0, len(reply), 4)])

    return SimpleNamespace(chat=SimpleNamespace(completions=_MockCompletions()))


@pytest.fixture()
def server_settings(tmp_path: Path) -> Settings:
    project_root = Path(__file__).resolve().parents[1]
    s = Settings(
        project_root=project_root,
        llm_api_key="",
        data_dir=tmp_path / "data",
        jwt_secret="unit-test-super-secret-key-2026",
        sandbox_backend="local",
    )
    s.ensure_dirs()
    return s


def test_docker_sandbox_command_and_strict_enforcement(tmp_path: Path) -> None:
    cmd = build_docker_sandbox_command(
        work_dir=tmp_path,
        script_name="calc.py",
        docker_image="course-paper-sandbox:latest",
    )
    assert "--network=none" in cmd
    assert "--read-only" in cmd
    assert "--cap-drop=ALL" in cmd
    assert "--memory=512m" in cmd
    assert "--pids-limit=64" in cmd
    assert "course-paper-sandbox:latest" in cmd

    # Explicit docker backend must NEVER silently downgrade when image/docker is unavailable
    res = run_python_sandbox(
        code="print(1)",
        purpose="statistics",
        sandbox_root=tmp_path,
        session_id="s_docker",
        backend="docker",
        docker_image="nonexistent-sandbox-image:9999",
    )
    assert res["ok"] is False
    assert res["sandbox_backend"] == "docker"


def test_multi_user_auth_and_tenant_isolation(server_settings: Settings) -> None:
    app = create_app(server_settings)

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # Register Student A and Student B
            ra = await client.post(
                "/api/auth/register",
                json={"username": "alice_2026", "password": "password123", "student_id": "20260101"},
            )
            assert ra.status_code == 200
            token_a = ra.json()["token"]

            rb = await client.post(
                "/api/auth/register",
                json={"username": "bob_2026", "password": "password456", "student_id": "20260102"},
            )
            assert rb.status_code == 200
            token_b = rb.json()["token"]

            hdr_a = {"Authorization": f"Bearer {token_a}"}
            hdr_b = {"Authorization": f"Bearer {token_b}"}

            # Student A creates a session and uploads a lab CSV
            cs = await client.post("/api/sessions", json={"course_name": "大学物理"}, headers=hdr_a)
            assert cs.status_code == 200
            sid_a = cs.json()["session_id"]

            up = await client.post(
                f"/api/sessions/{sid_a}/files",
                files={"file": ("pendulum.csv", b"trial,time_s\n1,89.72\n", "text/csv")},
                headers=hdr_a,
            )
            assert up.status_code == 200
            assert up.json()["name"] == "pendulum.csv"

            # Student B must NOT see, read, upload to, or delete Student A's session
            list_b = await client.get("/api/sessions", headers=hdr_b)
            assert list_b.json()["sessions"] == []

            assert (await client.get(f"/api/sessions/{sid_a}", headers=hdr_b)).status_code == 404
            assert (await client.delete(f"/api/sessions/{sid_a}", headers=hdr_b)).status_code == 404

            # Student A sees own session & uploaded file
            detail_a = await client.get(f"/api/sessions/{sid_a}", headers=hdr_a)
            assert detail_a.status_code == 200
            assert detail_a.json()["files"][0]["name"] == "pendulum.csv"

            # Chatting without an API key must cleanly reject with 400 (no demo fallback)
            no_key = await client.post(
                f"/api/sessions/{sid_a}/chat",
                json={"message": "开始写论文"},
                headers=hdr_a,
            )
            assert no_key.status_code == 400
            assert "API Key" in no_key.json()["detail"]

            # Demo endpoint is completely removed
            demo_resp = await client.post("/api/auth/demo")
            assert demo_resp.status_code in (404, 405)

    asyncio.run(_run())


def test_sse_streaming_with_interactive_approval(server_settings: Settings) -> None:
    app = create_app(server_settings, llm_client_factory=_make_mock_sse_client)

    async def _run() -> None:
        # Bind a real ephemeral localhost port so SSE chunks stream genuinely over HTTP/TCP
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()

        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
        server = uvicorn.Server(config)
        srv_task = asyncio.create_task(server.serve())
        while not server.started:
            await asyncio.sleep(0.02)

        try:
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port}",
                timeout=20.0,
                trust_env=False,
            ) as client:
                # Verify built React frontend SPA is served cleanly on /
                spa = await client.get("/")
                assert spa.status_code == 200
                assert "Course Paper Writer" in spa.text

                reg = await client.post(
                    "/api/auth/register",
                    json={"username": "carol_lab", "password": "password123"},
                )
                token = reg.json()["token"]
                headers = {"Authorization": f"Bearer {token}"}

                sid = (await client.post("/api/sessions", json={}, headers=headers)).json()["session_id"]

                seen_events: list[str] = []
                tokens_acc: list[str] = []

                async with client.stream(
                    "POST",
                    f"/api/sessions/{sid}/chat",
                    json={"message": "处理单摆实验数据"},
                    headers=headers,
                ) as resp:
                    assert resp.status_code == 200
                    event_name = ""
                    async for line in resp.aiter_lines():
                        if line.startswith("event:"):
                            event_name = line[6:].strip()
                        elif line.startswith("data:"):
                            data: dict[str, Any] = json.loads(line[5:].strip())
                            seen_events.append(event_name)
                            if event_name == "token":
                                tokens_acc.append(data["text"])
                            elif event_name == "tool_approve_request":
                                res = await client.post(
                                    f"/api/approvals/{data['request_id']}",
                                    json={"decision": "approve"},
                                    headers=headers,
                                )
                                assert res.status_code == 200
                            elif event_name == "confirm_step_request":
                                res = await client.post(
                                    f"/api/approvals/{data['request_id']}",
                                    json={"confirmed": True, "selected_option": data["options"][0]},
                                    headers=headers,
                                )
                                assert res.status_code == 200

                assert "tool_approve_request" in seen_events
                assert "confirm_step_request" in seen_events
                assert "done" in seen_events
                assert "已完成实验计算与大纲确认" in "".join(tokens_acc)

                # Citation style endpoint updates and persists per-session citation style
                patch_ok = await client.patch(
                    f"/api/sessions/{sid}/citation-style",
                    json={"citation_style": "ieee"},
                    headers=headers,
                )
                assert patch_ok.status_code == 200
                assert patch_ok.json()["state"]["project_meta"]["citation_style"] == "ieee"
                fetched = await client.get(f"/api/sessions/{sid}", headers=headers)
                assert fetched.status_code == 200
                assert fetched.json()["state"]["project_meta"]["citation_style"] == "ieee"

                patch_bad = await client.patch(
                    f"/api/sessions/{sid}/citation-style",
                    json={"citation_style": "unknown_style"},
                    headers=headers,
                )
                assert patch_bad.status_code == 422

                # Rename session endpoint updates title and persists in session list
                rename_ok = await client.patch(
                    f"/api/sessions/{sid}/title",
                    json={"title": "  单摆重力加速度实验报告  "},
                    headers=headers,
                )
                assert rename_ok.status_code == 200
                assert rename_ok.json()["state"]["project_meta"]["title"] == "单摆重力加速度实验报告"
                sessions_after = (await client.get("/api/sessions", headers=headers)).json()["sessions"]
                assert any(
                    item["session_id"] == sid and item["title"] == "单摆重力加速度实验报告"
                    for item in sessions_after
                )

                rename_blank = await client.patch(
                    f"/api/sessions/{sid}/title",
                    json={"title": "   "},
                    headers=headers,
                )
                assert rename_blank.status_code == 422

                # Scenario endpoint updates primary scenario & loaded_skills cleanly
                scen_ok = await client.patch(
                    f"/api/sessions/{sid}/scenario",
                    json={"scenario": "course_design"},
                    headers=headers,
                )
                assert scen_ok.status_code == 200
                scen_state = scen_ok.json()["state"]
                assert scen_state["scenario"] == "course_design"
                assert "course_design" in scen_state["loaded_skills"]
                assert "lab_report" not in scen_state["loaded_skills"]

                scen_clear = await client.patch(
                    f"/api/sessions/{sid}/scenario",
                    json={"scenario": None},
                    headers=headers,
                )
                assert scen_clear.status_code == 200
                assert scen_clear.json()["state"]["scenario"] is None

                scen_bad = await client.patch(
                    f"/api/sessions/{sid}/scenario",
                    json={"scenario": "invalid_scenario"},
                    headers=headers,
                )
                assert scen_bad.status_code == 422
        finally:
            server.should_exit = True
            await srv_task

    asyncio.run(_run())
