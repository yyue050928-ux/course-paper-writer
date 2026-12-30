"""Phase 3-5 integration tests + full 55-case Evals verification."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from course_paper_writer.config import Settings
from course_paper_writer.server.api import create_app
from evals.suite_55 import build_55_case_suite


def test_full_55_case_eval_suite_meets_all_v22_targets(tmp_path: Path) -> None:
    suite = build_55_case_suite()
    assert len(suite.cases) == 55
    report = suite.run_all(tmp_path / "eval55", tag="v0.2.0")
    summary = report["summary"]

    assert summary["total_cases"] == 55
    assert summary["by_category"]["normal"] == {"passed": 20, "total": 20}
    assert summary["by_category"]["fault_recovery"] == {"passed": 15, "total": 15}
    assert summary["by_category"]["academic_quality"] == {"passed": 20, "total": 20}
    assert summary["passed_cases"] == 55
    assert summary["all_targets_met"] is True
    assert summary["metrics"]["guardrail_violation_leak_rate"]["rate"] == 0.0
    assert summary["metrics"]["guardrail_false_positive_rate"]["rate"] == 0.0
    assert summary["metrics"]["critical_defect_recall_rate"]["rate"] == 1.0


def test_v22_rest_api_endpoints_409_conflict_guardrails_candidates_traces_and_mcp(tmp_path: Path) -> None:
    project_root = Path(__file__).resolve().parents[1]
    settings = Settings(
        project_root=project_root,
        data_dir=tmp_path / "data",
        jwt_secret="v22-rest-test-secret",
        desktop_mode=False,  # test public web MCP restriction too
    )
    settings.ensure_dirs()
    app = create_app(settings)

    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            reg_a = await client.post("/api/auth/register", json={"username": "stu_a", "password": "password123"})
            reg_b = await client.post("/api/auth/register", json={"username": "stu_b", "password": "password123"})
            hdr_a = {"Authorization": f"Bearer {reg_a.json()['token']}"}
            hdr_b = {"Authorization": f"Bearer {reg_b.json()['token']}"}

            # Fix D5(1): creating session with discipline_confirmed=False must NOT force True
            s_resp = await client.post(
                "/api/sessions",
                json={"course_name": "机器学习", "discipline": "engineering", "discipline_confirmed": False},
                headers=hdr_a,
            )
            assert s_resp.status_code == 200
            sid = s_resp.json()["session_id"]
            assert s_resp.json()["state"]["project_meta"]["discipline_confirmed"] is False

            # Explicit user confirmation sets discipline_confirmed_by = 'user'
            conf = await client.patch(
                f"/api/sessions/{sid}/discipline",
                json={"discipline": "engineering", "confirmed": True},
                headers=hdr_a,
            )
            assert conf.status_code == 200
            assert conf.json()["state"]["project_meta"]["discipline_confirmed_by"] == "user"

            # Fix D5(2): web upload registers SHA-256 & version via SessionFileService
            up = await client.post(
                f"/api/sessions/{sid}/files",
                files={"file": ("notes.txt", "梯度下降算法收敛性证明细节".encode("utf-8"), "text/plain")},
                headers=hdr_a,
            )
            assert up.status_code == 200
            assert len(up.json()["sha256"]) == 64
            assert up.json()["version"] == 1

            # Fix D3: 409 Conflict with 3-way merge payload
            d1 = await client.put(
                f"/api/sessions/{sid}/drafts/sec1",
                json={"title": "1 引言", "content_md": "第一版正文内容。"},
                headers=hdr_a,
            )
            assert d1.status_code == 200
            rev1 = d1.json()["saved"]["state_revision"]

            d2 = await client.put(
                f"/api/sessions/{sid}/drafts/sec1",
                json={
                    "title": "1 引言",
                    "content_md": "第二版正文内容。",
                    "base_section_version": 1,
                    "expected_state_revision": rev1,
                },
                headers=hdr_a,
            )
            assert d2.status_code == 200

            d_conflict = await client.put(
                f"/api/sessions/{sid}/drafts/sec1",
                json={
                    "title": "1 引言",
                    "content_md": "用户基于第一版的冲突手写内容。",
                    "base_section_version": 1,
                    "expected_state_revision": rev1,
                },
                headers=hdr_a,
            )
            assert d_conflict.status_code == 409
            c_body = d_conflict.json()
            assert c_body["conflict"] is True
            assert c_body["base_content"] == "第一版正文内容。"
            assert c_body["current_content"] == "第二版正文内容。"
            assert c_body["incoming_content"] == "用户基于第一版的冲突手写内容。"

            # Candidate revision + locked paragraph block
            lk = await client.post(
                f"/api/sessions/{sid}/locked-blocks",
                json={"section_id": "sec1", "text": "第二版正文内容。"},
                headers=hdr_a,
            )
            assert lk.status_code == 200
            bid = lk.json()["locked_block"]["block_id"]

            bad_cand = await client.post(
                f"/api/sessions/{sid}/candidates",
                json={"section_id": "sec1", "proposed_content_md": "试图改掉锁定段落"},
                headers=hdr_a,
            )
            assert bad_cand.status_code == 409

            await client.delete(f"/api/sessions/{sid}/locked-blocks/{bid}", headers=hdr_a)
            good_cand = await client.post(
                f"/api/sessions/{sid}/candidates",
                json={"section_id": "sec1", "proposed_content_md": "第二版正文内容。\n\n新增实验结果 N=200。"},
                headers=hdr_a,
            )
            assert good_cand.status_code == 200
            cand_id = good_cand.json()["candidate"]["revision_id"]
            acc = await client.post(f"/api/sessions/{sid}/candidates/{cand_id}/accept", headers=hdr_a)
            assert acc.status_code == 200

            # Guardrails + Waiver endpoint (forbids waiving G6, allows waiving G3/G4/G7)
            g_resp = await client.get(f"/api/sessions/{sid}/guardrails", headers=hdr_a)
            assert g_resp.status_code == 200
            assert "G1" in g_resp.json()["gates"]
            bad_w = await client.post(
                f"/api/sessions/{sid}/guardrails/waive",
                json={"gate_id": "G6", "reason": "尝试豁免虚假数据"},
                headers=hdr_a,
            )
            assert bad_w.status_code == 400
            ok_w = await client.post(
                f"/api/sessions/{sid}/guardrails/waive",
                json={"gate_id": "G3", "reason": "学生自行审校确认"},
                headers=hdr_a,
            )
            assert ok_w.status_code == 200
            assert ok_w.json()["waiver"]["waiver_token"].startswith("wv_")

            # Traces auth isolation: user B cannot inspect user A's traces
            assert (await client.get(f"/api/sessions/{sid}/traces", headers=hdr_a)).status_code == 200
            assert (await client.get(f"/api/sessions/{sid}/traces", headers=hdr_b)).status_code == 404

            # Evidences & Plan endpoints
            assert (await client.get(f"/api/sessions/{sid}/evidences", headers=hdr_a)).status_code == 200
            assert (await client.get(f"/api/sessions/{sid}/plan", headers=hdr_a)).status_code == 200

            # Public web MCP restriction: stdio MCP is rejected with 403
            mcp_rej = await client.post(
                "/api/mcp/servers",
                json={"name": "local_cmd", "transport": "stdio", "command": "python"},
                headers=hdr_a,
            )
            assert mcp_rej.status_code == 403

    asyncio.run(_run())
