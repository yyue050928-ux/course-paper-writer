"""API tests covering multi-user JWT auth, tenant isolation, quota/rate-limit, SSE interactive approvals, and Docker sandbox."""

from __future__ import annotations

import asyncio
import json
import socket
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn

from course_paper_writer.cli import _build_offline_demo_client
from course_paper_writer.config import Settings
from course_paper_writer.server.api import create_app
from course_paper_writer.tools.python_sandbox import build_docker_sandbox_command, run_python_sandbox


@pytest.fixture()
def server_settings(tmp_path: Path) -> Settings:
    project_root = Path(__file__).resolve().parents[1]
    s = Settings(
        project_root=project_root,
        llm_api_key="",
        data_dir=tmp_path / "data",
        jwt_secret="unit-test-super-secret-key-2026",
        daily_turn_quota=3,
        rate_limit_per_minute=2,
        sandbox_backend="local",
        allow_demo_mode=True,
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
    app = create_app(server_settings, llm_client_factory=_build_offline_demo_client)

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

    asyncio.run(_run())


def test_sse_streaming_with_interactive_approval_and_rate_limit(server_settings: Settings) -> None:
    app = create_app(server_settings, llm_client_factory=_build_offline_demo_client)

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
                    json={"message": "处理单摆实验数据", "demo_mode": True},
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
                assert "离线演示模式" in "".join(tokens_acc)

                # Verify rate limit triggers on 3rd turn within 1 minute (limit=2 in fixture)
                await client.patch(f"/api/sessions/{sid}/mode", json={"mode": "auto"}, headers=headers)
                async with client.stream(
                    "POST",
                    f"/api/sessions/{sid}/chat",
                    json={"message": "继续", "demo_mode": True},
                    headers=headers,
                ) as r2:
                    assert r2.status_code == 200
                    ev = ""
                    async for line in r2.aiter_lines():
                        if line.startswith("event:"):
                            ev = line[6:].strip()
                        elif line.startswith("data:") and ev == "confirm_step_request":
                            d = json.loads(line[5:].strip())
                            await client.post(
                                f"/api/approvals/{d['request_id']}",
                                json={"confirmed": True, "selected_option": d["options"][0]},
                                headers=headers,
                            )

                # 3rd turn within 60s must be blocked with HTTP 429!
                r3 = await client.post(
                    f"/api/sessions/{sid}/chat",
                    json={"message": "再来一次", "demo_mode": True},
                    headers=headers,
                )
                assert r3.status_code == 429
        finally:
            server.should_exit = True
            await srv_task

    asyncio.run(_run())
