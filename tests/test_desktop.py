"""Tests for desktop mode auto-login, per-user model settings isolation, and frozen sandbox execution."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from course_paper_writer.config import Settings
from course_paper_writer.desktop import (
    build_desktop_settings,
    find_free_port,
    run_internal_sandbox_script,
)
from course_paper_writer.server.api import create_app


@pytest.fixture()
def base_settings(tmp_path: Path) -> Settings:
    project_root = Path(__file__).resolve().parents[1]
    s = Settings(
        project_root=project_root,
        llm_api_key="",
        data_dir=tmp_path / "data",
        jwt_secret="desktop-unit-test-secret-2026",
        sandbox_backend="local",
        desktop_mode=False,
        allow_user_api_keys=True,
    )
    s.ensure_dirs()
    return s


def test_user_model_settings_masking_and_isolation(base_settings: Settings) -> None:
    app = create_app(base_settings)

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            ra = await client.post(
                "/api/auth/register",
                json={"username": "student_a", "password": "password123"},
            )
            rb = await client.post(
                "/api/auth/register",
                json={"username": "student_b", "password": "password123"},
            )
            hdr_a = {"Authorization": f"Bearer {ra.json()['token']}"}
            hdr_b = {"Authorization": f"Bearer {rb.json()['token']}"}

            # Initially no API key configured
            init_a = (await client.get("/api/settings", headers=hdr_a)).json()
            assert init_a["has_user_api_key"] is False
            assert init_a["has_effective_api_key"] is False
            assert init_a["llm_api_key_masked"] == ""

            # Student A saves a secret API key and custom Qwen provider
            saved_a = await client.put(
                "/api/settings",
                headers=hdr_a,
                json={
                    "llm_api_key": "sk-secret-alice-99887766",
                    "llm_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                    "llm_model": "qwen-plus",
                    "llm_temperature": 0.2,
                    "academic_contact_email": "alice@campus.edu",
                },
            )
            assert saved_a.status_code == 200
            body_a = saved_a.json()
            assert body_a["has_user_api_key"] is True
            assert body_a["has_effective_api_key"] is True
            # Never expose raw plaintext key back over HTTP
            assert "9988" not in body_a["llm_api_key_masked"]
            assert body_a["llm_api_key_masked"].startswith("sk-s")
            assert body_a["llm_api_key_masked"].endswith("7766")
            assert body_a["llm_model"] == "qwen-plus"

            # Updating model with empty llm_api_key preserves existing saved key
            upd_a = await client.put(
                "/api/settings",
                headers=hdr_a,
                json={"llm_model": "qwen-max"},
            )
            assert upd_a.status_code == 200
            assert upd_a.json()["has_user_api_key"] is True
            assert upd_a.json()["llm_model"] == "qwen-max"

            # Student B must NOT see Student A's API key or model override
            get_b = (await client.get("/api/settings", headers=hdr_b)).json()
            assert get_b["has_user_api_key"] is False
            assert get_b["has_effective_api_key"] is False
            assert get_b["llm_model"] == "deepseek-chat"

            # Reject invalid Base URL
            bad = await client.put(
                "/api/settings",
                headers=hdr_a,
                json={"llm_base_url": "ftp://invalid-host"},
            )
            assert bad.status_code == 400

            # Explicit clear removes saved key
            cleared = await client.put(
                "/api/settings",
                headers=hdr_a,
                json={"clear_llm_api_key": True},
            )
            assert cleared.status_code == 200
            assert cleared.json()["has_user_api_key"] is False
            assert cleared.json()["has_effective_api_key"] is False

    asyncio.run(_run())


def test_desktop_auto_login_gate(base_settings: Settings) -> None:
    web_app = create_app(base_settings)
    desktop_app = create_app(replace(base_settings, desktop_mode=True))

    async def _run() -> None:
        # Web server must reject /api/auth/desktop with 403
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=web_app), base_url="http://test") as wc:
            h_web = (await wc.get("/api/health")).json()
            assert h_web["desktop_mode"] is False
            r_web = await wc.post("/api/auth/desktop")
            assert r_web.status_code == 403

        # Desktop server must allow /api/auth/desktop and return working JWT
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=desktop_app), base_url="http://test") as dc:
            h_desk = (await dc.get("/api/health")).json()
            assert h_desk["desktop_mode"] is True
            r_desk = await dc.post("/api/auth/desktop")
            assert r_desk.status_code == 200
            data = r_desk.json()
            assert data["user"]["role"] == "desktop"
            token = data["token"]

            me = await dc.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
            assert me.status_code == 200
            assert me.json()["user"]["username"] == "desktop_student"

        # Passwordless guest entry works in web mode and isolates distinct visitors
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=web_app), base_url="http://test") as wc:
            g1 = await wc.post("/api/auth/guest")
            g2 = await wc.post("/api/auth/guest")
            assert g1.status_code == 200 and g2.status_code == 200
            u1, u2 = g1.json()["user"], g2.json()["user"]
            assert u1["role"] == "guest" and u2["role"] == "guest"
            assert u1["user_id"] != u2["user_id"]
            me_g1 = await wc.get("/api/auth/me", headers={"Authorization": f"Bearer {g1.json()['token']}"})
            assert me_g1.status_code == 200
            assert me_g1.json()["user"]["user_id"] == u1["user_id"]

    asyncio.run(_run())


def test_desktop_helpers_and_internal_sandbox(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    port = find_free_port("127.0.0.1")
    assert 1024 <= port <= 65535

    cfg = build_desktop_settings(port=port, data_dir=tmp_path / "desk_data")
    assert cfg.desktop_mode is True
    assert cfg.allow_user_api_keys is True
    assert f"http://127.0.0.1:{port}" in cfg.cors_origins

    script = tmp_path / "sample_calc.py"
    out_txt = tmp_path / "result.txt"
    script.write_text(
        f"import numpy as np\n"
        f"val = float(np.mean([1.0, 2.0, 3.0]))\n"
        f"open(r'{out_txt}', 'w', encoding='utf-8').write(f'{{val:.2f}}')\n"
        f"print(f'mean={{val:.2f}}')\n",
        encoding="utf-8",
    )
    rc = run_internal_sandbox_script(script)
    captured = capsys.readouterr()
    assert rc == 0
    assert "mean=2.00" in captured.out
    assert out_txt.read_text(encoding="utf-8") == "2.00"
