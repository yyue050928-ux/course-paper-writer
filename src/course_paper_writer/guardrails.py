"""Five-state Hard Guardrails Engine (G1-G9), server-signed Waiver Tokens, and 4-Step Staged Delivery (v2.2 §5)."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Literal

from course_paper_writer.artifact_validator import ArtifactValidationResult, validate_delivery_artifact
from course_paper_writer.evidence_store import EvidenceStore
from course_paper_writer.session_runtime import sha256_file
from course_paper_writer.state import DeliveryLevel, SessionState, SQLiteSessionStore

GateState = Literal["passed", "failed", "not_applicable", "waived", "pending"]
GateId = Literal["G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9"]

_TABULAR_EXTS = {".csv", ".tsv", ".xlsx", ".xls"}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class GateEvaluation:
    gate_id: GateId
    title: str
    status: GateState
    reason: str
    waivable: bool = True
    waiver_token: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "title": self.title,
            "status": self.status,
            "reason": self.reason,
            "waivable": self.waivable,
            "waiver_token": self.waiver_token,
            "details": self.details,
        }


class WaiverStore:
    """Server-owned guardrail waiver token store (prevents LLM self-waiving; preserves honest delivery disclosures)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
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
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS guardrail_waivers (
                    waiver_token TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    gate_id TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL DEFAULT '',
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_waivers_session
                    ON guardrail_waivers(session_id, gate_id);
                """
            )

    def issue_waiver(
        self,
        *,
        session_id: str,
        user_id: str,
        gate_id: str,
        reason: str,
        snapshot_id: str = "",
    ) -> dict[str, Any]:
        token = f"wv_{uuid.uuid4().hex[:14]}"
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO guardrail_waivers (waiver_token, session_id, user_id, gate_id, snapshot_id, reason, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (token, session_id, user_id, gate_id.upper(), snapshot_id, reason.strip() or "学生知情豁免", now),
            )
        return {
            "waiver_token": token,
            "session_id": session_id,
            "user_id": user_id,
            "gate_id": gate_id.upper(),
            "snapshot_id": snapshot_id,
            "reason": reason.strip() or "学生知情豁免",
            "created_at": now,
        }

    def list_waivers(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM guardrail_waivers WHERE session_id = ? ORDER BY created_at DESC",
                (session_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def find_valid_waiver(self, session_id: str, gate_id: str, snapshot_id: str = "") -> dict[str, Any] | None:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM guardrail_waivers WHERE session_id = ? AND gate_id = ? ORDER BY created_at DESC",
                (session_id, gate_id.upper()),
            ).fetchall()
        for r in rows:
            if not r["snapshot_id"] or not snapshot_id or r["snapshot_id"] == snapshot_id:
                return dict(r)
        return None


def _session_tabular_files(uploads_dir: Path, session_id: str) -> list[Path]:
    sdir = uploads_dir / session_id
    if not sdir.is_dir():
        return []
    return [p for p in sorted(sdir.iterdir()) if p.is_file() and p.suffix.lower() in _TABULAR_EXTS]


def evaluate_guardrails(
    *,
    state: SessionState,
    evidence_store: EvidenceStore,
    waiver_store: WaiverStore,
    uploads_dir: Path,
    exports_dir: Path,
    delivery_level: DeliveryLevel = "final_delivery",
    snapshot: dict[str, Any] | None = None,
    validation_result: ArtifactValidationResult | None = None,
    staged_files: list[Path] | None = None,
    require_visual: bool = False,
) -> dict[str, Any]:
    """Evaluate all 9 guardrails (G1-G9) with 5-state semantics & automatic applicability detection."""
    snap_id = str((snapshot or {}).get("snapshot_id") or state.active_snapshot_id or "")
    snap_md = str((snapshot or {}).get("frozen_assembled_markdown") or "")
    results: dict[str, GateEvaluation] = {}
    used_waivers: list[dict[str, Any]] = []

    def _apply_waiver_if_any(gate_id: GateId, ev: GateEvaluation) -> GateEvaluation:
        if ev.status == "failed" and ev.waivable:
            w = waiver_store.find_valid_waiver(state.session_id, gate_id, snap_id)
            if w is not None:
                used_waivers.append(w)
                return GateEvaluation(
                    gate_id=gate_id,
                    title=ev.title,
                    status="waived",
                    reason=f"已由学生签发服务端豁免（原未通过项：{ev.reason}；豁免说明：{w['reason']}）",
                    waivable=ev.waivable,
                    waiver_token=w["waiver_token"],
                    details={**ev.details, "waived_original_failure": ev.reason},
                )
        return ev

    # G1: Discipline confirmation by user
    if state.project_meta.discipline and state.project_meta.discipline_confirmed and state.project_meta.discipline_confirmed_by == "user":
        g1 = GateEvaluation("G1", "学科大类确认", "passed", f"学生已确认学科：{state.project_meta.discipline}")
    elif state.project_meta.discipline_confirmed and state.project_meta.discipline_confirmed_by == "legacy":
        g1 = GateEvaluation("G1", "学科大类确认", "passed", f"历史会话已确认学科（legacy）：{state.project_meta.discipline}")
    else:
        g1 = GateEvaluation(
            "G1",
            "学科大类确认",
            "failed",
            "尚未获得学生本人确认课程学科大类（discipline_confirmed_by != 'user'）。",
            waivable=True,
        )
    results["G1"] = _apply_waiver_if_any("G1", g1)

    # G2: Dataset profiling with matching content SHA-256 before plotting/delivery (auto not_applicable for pure theory)
    tabular_files = _session_tabular_files(uploads_dir, state.session_id)
    if not tabular_files:
        g2 = GateEvaluation("G2", "绘图前数据剖析", "not_applicable", "当前会话未包含表格数据集，本门禁自动不适用。")
    else:
        missing_or_stale: list[str] = []
        rec_by_name = {r.file_name.lower(): r for r in state.profiled_dataset_records}
        for tf in tabular_files:
            cur_sha = sha256_file(tf)
            rec = rec_by_name.get(tf.name.lower())
            if rec is None or not rec.sha256 or rec.sha256 != cur_sha:
                missing_or_stale.append(tf.name)
        if not missing_or_stale:
            g2 = GateEvaluation("G2", "绘图前数据剖析", "passed", f"全部 {len(tabular_files)} 个数据文件已完成匹配内容哈希的统计剖析。")
        else:
            g2 = GateEvaluation(
                "G2",
                "绘图前数据剖析",
                "failed",
                f"数据文件 {', '.join(missing_or_stale)} 尚未剖析或文件内容已替换（SHA-256 不匹配），请重新执行 profile_dataset。",
                waivable=False,  # Honesty principle: cannot forge unprofiled data as verified
                details={"stale_files": missing_or_stale},
            )
    results["G2"] = g2

    # G3: Effective independent review bound to current snapshot_id
    valid_review = evidence_store.get_latest_valid_review_run(state.session_id, snap_id)
    if (
        valid_review is not None
        and valid_review["execution_status"] == "succeeded"
        and valid_review["reviewer_backend"] in ("api", "local_cli")
        and not valid_review["stale"]
    ):
        g3 = GateEvaluation(
            "G3",
            "快照绑定独立审校",
            "passed",
            f"已完成绑定当前快照 `{snap_id}` 的独立审校（后端：{valid_review['reviewer_backend']}，覆盖 {len(valid_review['checked_sections'])} 章）。",
            details={"review_run_id": valid_review["review_run_id"]},
        )
    elif valid_review is not None and valid_review["reviewer_backend"] == "rule_only":
        g3 = GateEvaluation(
            "G3",
            "快照绑定独立审校",
            "failed",
            f"当前快照 `{snap_id}` 仅执行了纯规则检查（rule_only），尚未完成独立模型（API/LocalCLI）审校。",
            waivable=True,
            details={"review_run_id": valid_review["review_run_id"]},
        )
    else:
        g3 = GateEvaluation(
            "G3",
            "快照绑定独立审校",
            "failed",
            "当前最新论文快照尚未完成未过期的全篇独立审校（草稿或证据变更后旧审校已自动失效）。",
            waivable=True,
        )
    results["G3"] = _apply_waiver_if_any("G3", g3)

    # G4: No unresolved critical issues (final_delivery)
    unresolved_critical = [
        i
        for i in state.review_issues
        if i.severity == "critical"
        and i.status in ("open", "reopened", "proposed_fix", "pending_verification", "legacy_accepted_unverified")
    ]
    if not unresolved_critical:
        g4 = GateEvaluation("G4", "无未决关键阻塞", "passed", "当前不存在未验证通过的关键（critical）审校缺陷。")
    else:
        ids = [i.issue_id for i in unresolved_critical[:5]]
        g4 = GateEvaluation(
            "G4",
            "无未决关键阻塞",
            "failed",
            f"存在 {len(unresolved_critical)} 项尚未经独立复核验证的关键问题：{', '.join(ids)}。",
            waivable=True,
            details={"issue_ids": ids},
        )
    results["G4"] = _apply_waiver_if_any("G4", g4)

    # G6: Fact/data/claim traceability & sampling scope honesty
    claims = evidence_store.list_claims_with_links(state.session_id)
    contradicted_claims = [
        c["claim_id"]
        for c in claims
        if any(lnk["support_status"] == "contradicted" for lnk in c["links"])
    ]
    truncated_undisclosed: list[str] = []
    for rec in state.profiled_dataset_records:
        if rec.is_truncated and snap_md:
            # Check if manuscript falsely claims full-dataset coverage without disclosing sampling
            if any(kw in snap_md for kw in ("全量数据", "全部样本", "全样本统计")) and not any(
                dk in snap_md for dk in ("抽样", "前20000", "前 20,000", "截断")
            ):
                truncated_undisclosed.append(rec.file_name)
    blocked_refs = (snapshot or {}).get("blocked_references") or []
    if contradicted_claims or truncated_undisclosed or (delivery_level == "final_delivery" and blocked_refs):
        reasons: list[str] = []
        if contradicted_claims:
            reasons.append(f"存在与证据原文相矛盾的论断：{', '.join(contradicted_claims[:4])}")
        if truncated_undisclosed:
            reasons.append(f"数据文件 {', '.join(truncated_undisclosed)} 存在 20,000 行抽样截断但正文宣称全量统计")
        if blocked_refs and delivery_level == "final_delivery":
            reasons.append(f"存在 {len(blocked_refs)} 条未核验或待修正的参考文献")
        g6 = GateEvaluation(
            "G6",
            "事实数据与口径溯源",
            "failed",
            "；".join(reasons),
            waivable=False,  # Never allow waiving contradicted/fabricated claims as verified
            details={
                "contradicted_claims": contradicted_claims,
                "truncated_undisclosed": truncated_undisclosed,
                "blocked_references": blocked_refs,
            },
        )
    else:
        g6 = GateEvaluation("G6", "事实数据与口径溯源", "passed", "核心论断、文献状态与数据计算口径核查通过。")
    results["G6"] = g6

    # G7: Mandatory rubric items coverage with non-stale evidence pointer
    mandatory_rubrics = [r for r in state.rubric_items if r.requirement_level == "mandatory"]
    if not mandatory_rubrics:
        g7 = GateEvaluation("G7", "必选评分点覆盖", "not_applicable", "当前未配置必选评分标准条目。")
    else:
        uncovered = [
            r.rubric_id or r.criterion[:16]
            for r in mandatory_rubrics
            if (not r.covered) or (not r.evidence_pointer.strip()) or r.evidence_stale
        ]
        if not uncovered:
            g7 = GateEvaluation("G7", "必选评分点覆盖", "passed", f"全部 {len(mandatory_rubrics)} 项必选评分点均具备有效证据定位。")
        else:
            g7 = GateEvaluation(
                "G7",
                "必选评分点覆盖",
                "failed",
                f"以下必选评分点缺少有效/未标脏的证据定位：{', '.join(uncovered[:6])}。",
                waivable=True,
                details={"uncovered_rubrics": uncovered},
            )
    results["G7"] = _apply_waiver_if_any("G7", g7)

    # G8: Cross-artifact snapshot consistency
    needs_ppt_check = bool(state.pptx_snapshot_id) or (
        state.assignment_brief is not None
        and any(d.kind == "slides" and d.required for d in state.assignment_brief.deliverables)
    )
    if not snap_id:
        g8 = GateEvaluation("G8", "跨产物快照一致", "pending", "尚未冻结当前论文快照。")
    elif needs_ppt_check and state.pptx_snapshot_id and state.pptx_snapshot_id != snap_id:
        g8 = GateEvaluation(
            "G8",
            "跨产物快照一致",
            "failed",
            f"答辩 PPT 绑定的快照（{state.pptx_snapshot_id}）与当前最新论文快照（{snap_id}）不一致，论文数据/正文更新后需同步重出 PPT。",
            waivable=True,
            details={"paper_snapshot_id": snap_id, "pptx_snapshot_id": state.pptx_snapshot_id},
        )
    elif not needs_ppt_check:
        g8 = GateEvaluation("G8", "跨产物快照一致", "passed", f"正文、引文与图表均绑定同一快照 `{snap_id}`（无 PPT 跨产物项）。")
    else:
        g8 = GateEvaluation("G8", "跨产物快照一致", "passed", f"主论文与配套产物均对齐快照 `{snap_id}`。")
    results["G8"] = _apply_waiver_if_any("G8", g8)

    # G5: Staged artifact validation (Step 3) — recognizes waived G4 to avoid circular deadlock
    if validation_result is None:
        g5 = GateEvaluation("G5", "交付文件验收", "pending", "尚未生成并验收候选交付文件。")
    else:
        vis_ok = (not require_visual) or validation_result.visual_passed
        g4_ok = results["G4"].status in ("passed", "waived", "not_applicable")
        if validation_result.structure_passed and vis_ok and g4_ok:
            g5 = GateEvaluation(
                "G5",
                "交付文件验收",
                "passed",
                f"文件验收通过（状态：{validation_result.status}；{validation_result.visual_note}）。",
                details=validation_result.to_dict(),
            )
        else:
            err_msg = "；".join(validation_result.errors) or "交付文件验收未通过或存在未豁免关键缺陷。"
            g5 = GateEvaluation("G5", "交付文件验收", "failed", err_msg, waivable=False, details=validation_result.to_dict())
    results["G5"] = g5

    # G9: Mandatory deliverables completeness (Step 3)
    req_delivs = (
        [d for d in state.assignment_brief.deliverables if d.required]
        if state.assignment_brief
        else []
    )
    if not req_delivs:
        g9 = GateEvaluation("G9", "必交清单齐备", "not_applicable", "任务书未规定额外的多文件必交清单。")
    elif staged_files is None:
        g9 = GateEvaluation("G9", "必交清单齐备", "pending", "待候选文件生成后核对必交清单。")
    else:
        all_export_files = list(staged_files)
        sess_exp = exports_dir / state.session_id
        if sess_exp.is_dir():
            all_export_files.extend(p for p in sess_exp.iterdir() if p.is_file())
        exts = {p.suffix.lower() for p in all_export_files}
        missing_kinds: list[str] = []
        for d in req_delivs:
            if d.completed:
                continue
            if d.kind == "paper" and not (exts & {".docx", ".pdf", ".tex", ".md"}):
                missing_kinds.append(d.name)
            elif d.kind == "slides" and ".pptx" not in exts:
                missing_kinds.append(d.name)
            elif d.kind == "code" and not (exts & {".py", ".ipynb", ".zip", ".m", ".c", ".cpp", ".java"}):
                missing_kinds.append(d.name)
        if not missing_kinds:
            g9 = GateEvaluation("G9", "必交清单齐备", "passed", "任务书规定的全部必交文件类型已齐备。")
        else:
            g9 = GateEvaluation(
                "G9",
                "必交清单齐备",
                "failed",
                f"缺少任务书必交文件：{', '.join(missing_kinds)}。",
                waivable=True,
                details={"missing_deliverables": missing_kinds},
            )
    results["G9"] = _apply_waiver_if_any("G9", g9)

    # Determine required gate subset by delivery_level (v2.2 §5.2 unified non-conflicting matrix)
    if delivery_level == "draft_preview":
        active_gate_ids: tuple[GateId, ...] = ()
    elif delivery_level == "for_review":
        active_gate_ids = ("G1", "G2", "G3", "G8")
    else:
        active_gate_ids = ("G1", "G2", "G3", "G4", "G6", "G7", "G8", "G5", "G9")

    blocking_gates = [
        results[gid].to_dict()
        for gid in active_gate_ids
        if results[gid].status == "failed"
    ]
    return {
        "delivery_level": delivery_level,
        "snapshot_id": snap_id,
        "can_proceed": len(blocking_gates) == 0,
        "blocking_gates": blocking_gates,
        "waivers": used_waivers,
        "gates": {gid: ev.to_dict() for gid, ev in results.items()},
    }


def run_four_step_delivery(
    *,
    state: SessionState,
    store: SQLiteSessionStore,
    evidence_store: EvidenceStore,
    waiver_store: WaiverStore,
    uploads_dir: Path,
    exports_dir: Path,
    search_roots: list[Path],
    export_callable: Any,
    delivery_level: DeliveryLevel,
    target_format: str,
    output_path: str,
    require_visual: bool = False,
) -> dict[str, Any]:
    """Execute v2.2 §5.2 4-step delivery: Pre-check -> Staging -> Artifact Validation -> Double-Check Publish."""
    # Step 1: Freeze Snapshot S1 & pre-export gate check
    snapshot = evidence_store.create_manuscript_snapshot(
        state=state,
        store=store,
        search_roots=search_roots,
        delivery_level=delivery_level,
    )
    snap_id = snapshot["snapshot_id"]
    rev_before = state.state_revision

    pre_eval = evaluate_guardrails(
        state=state,
        evidence_store=evidence_store,
        waiver_store=waiver_store,
        uploads_dir=uploads_dir,
        exports_dir=exports_dir,
        delivery_level=delivery_level,
        snapshot=snapshot,
        validation_result=None,
        staged_files=None,
    )
    # Step 1 checks G1,G2,G3,G4,G6,G7,G8 (G5 & G9 run in Step 3)
    pre_blocking = [g for g in pre_eval["blocking_gates"] if g["gate_id"] not in ("G5", "G9")]
    if pre_blocking:
        return {
            "ok": False,
            "guardrail_blocked": True,
            "step": "pre_export_check",
            "delivery_level": delivery_level,
            "snapshot_id": snap_id,
            "blocking_gates": pre_blocking,
            "gates": pre_eval["gates"],
            "error": "；".join(f"{g['gate_id']}({g['title']}): {g['reason']}" for g in pre_blocking),
        }

    # Step 2: Generate candidate artifact into isolated .staging/<delivery_id>/ directory
    delivery_id = f"dlv_{uuid.uuid4().hex[:12]}"
    staging_dir = exports_dir / state.session_id / ".staging" / delivery_id
    staging_dir.mkdir(parents=True, exist_ok=True)

    staged_res = export_callable(
        frozen_markdown=snapshot["frozen_assembled_markdown"],
        target_format=target_format,
        output_path=output_path,
        staging_dir=staging_dir,
    )
    if not staged_res.get("ok"):
        return {
            "ok": False,
            "step": "staging_export",
            "delivery_id": delivery_id,
            "snapshot_id": snap_id,
            "error": staged_res.get("error") or "生成候选交付文件失败。",
        }

    staged_file = Path(str(staged_res["output_path"]))
    staged_sha = sha256_file(staged_file)

    # Step 3: Validate actual candidate artifact + G5 & G9
    val_res = validate_delivery_artifact(
        staged_file,
        expected_ref_count=len(state.verified_references) or None,
        run_visual=require_visual,
        snapshot_markdown=snapshot["frozen_assembled_markdown"],
        paper_title=state.project_meta.title,
        snapshot_id=snap_id,
        pptx_snapshot_id=state.pptx_snapshot_id,
    )
    post_eval = evaluate_guardrails(
        state=state,
        evidence_store=evidence_store,
        waiver_store=waiver_store,
        uploads_dir=uploads_dir,
        exports_dir=exports_dir,
        delivery_level=delivery_level,
        snapshot=snapshot,
        validation_result=val_res,
        staged_files=[staged_file],
        require_visual=require_visual,
    )
    if not post_eval["can_proceed"]:
        evidence_store.record_delivery_run(
            delivery_id=delivery_id,
            session_id=state.session_id,
            snapshot_id=snap_id,
            state_revision=rev_before,
            delivery_level=delivery_level,
            files_manifest=[{"file": staged_file.name, "staging_path": str(staged_file), "sha256": staged_sha}],
            validation_result=val_res.to_dict(),
            waivers=post_eval["waivers"],
            status="failed",
        )
        return {
            "ok": False,
            "guardrail_blocked": True,
            "step": "artifact_validation",
            "delivery_id": delivery_id,
            "snapshot_id": snap_id,
            "staging_path": str(staged_file),
            "validation": val_res.to_dict(),
            "blocking_gates": post_eval["blocking_gates"],
            "gates": post_eval["gates"],
            "error": "；".join(f"{g['gate_id']}({g['title']}): {g['reason']}" for g in post_eval["blocking_gates"]),
        }

    # Step 4: Pre-publish double-check that live manuscript snapshot is STILL S1 & revision matches
    latest_state = store.load_state(state.session_id) or state
    latest_snapshot = evidence_store.create_manuscript_snapshot(
        state=latest_state,
        store=store,
        search_roots=search_roots,
        delivery_level=delivery_level,
    )
    if latest_snapshot["snapshot_id"] != snap_id or sha256_file(staged_file) != staged_sha:
        evidence_store.record_delivery_run(
            delivery_id=delivery_id,
            session_id=state.session_id,
            snapshot_id=snap_id,
            state_revision=rev_before,
            delivery_level=delivery_level,
            files_manifest=[{"file": staged_file.name, "staging_path": str(staged_file), "sha256": staged_sha}],
            validation_result=val_res.to_dict(),
            waivers=post_eval["waivers"],
            status="superseded",
        )
        return {
            "ok": False,
            "snapshot_superseded": True,
            "step": "pre_publish_double_check",
            "delivery_id": delivery_id,
            "candidate_snapshot_id": snap_id,
            "current_snapshot_id": latest_snapshot["snapshot_id"],
            "staging_path": str(staged_file),
            "error": (
                f"发布前二次核验拦截：草稿在导出验收期间已更新为新快照 `{latest_snapshot['snapshot_id']}`"
                f"（候选文件基于旧快照 `{snap_id}`）。已保留历史候选文件，但未标记 delivered，请基于最新快照重新审校发布。"
            ),
        }

    # Atomic publish to final session exports directory
    final_dir = exports_dir / state.session_id
    final_dir.mkdir(parents=True, exist_ok=True)
    final_name = staged_file.name
    if delivery_level == "draft_preview" and not final_name.endswith(f"_draft{staged_file.suffix}"):
        final_name = f"{staged_file.stem}_draft{staged_file.suffix}"
    final_path = final_dir / final_name
    shutil.copy2(staged_file, final_path)

    manifest = [{"file": final_path.name, "path": str(final_path), "sha256": staged_sha}]
    dlv_rec = evidence_store.record_delivery_run(
        delivery_id=delivery_id,
        session_id=state.session_id,
        snapshot_id=snap_id,
        state_revision=latest_state.state_revision,
        delivery_level=delivery_level,
        files_manifest=manifest,
        validation_result=val_res.to_dict(),
        waivers=post_eval["waivers"],
        status="published",
    )

    if delivery_level == "final_delivery":
        latest_state.stage = "delivered"
    latest_state.latest_delivery_id = delivery_id
    latest_state.active_snapshot_id = snap_id
    store.save_state(latest_state)
    for field_name in type(state).model_fields:
        setattr(state, field_name, getattr(latest_state, field_name))

    return {
        "ok": True,
        "delivery_id": delivery_id,
        "delivery_level": delivery_level,
        "snapshot_id": snap_id,
        "output_path": str(final_path),
        "sha256": staged_sha,
        "validation": val_res.to_dict(),
        "gates": post_eval["gates"],
        "waivers": post_eval["waivers"],
        "delivery_run": dlv_rec,
        "preflight_warnings": staged_res.get("preflight_warnings") or [],
        "engine": staged_res.get("engine") or "",
    }
