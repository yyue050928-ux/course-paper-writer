"""Pydantic v2 SessionState ledger and SQLite persistence store."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Literal

from pydantic import BaseModel, Field, model_validator

from course_paper_writer.session_runtime import StateConflictError
from course_paper_writer.task_scope import TaskScope

CURRENT_SCHEMA_VERSION = 2

ScenarioType = Literal["term_paper", "lab_report", "course_design", "polish_and_defense"]
DisciplineType = Literal[
    "",
    "engineering",
    "science",
    "econ_mgmt",
    "humanities",
    "medical_interdisciplinary",
]
SpecialistSkillType = Literal[
    "data_viz_advisor",
    "citation_verifier",
    "anti_defensive_polish",
    "rubric_peer_review",
    "literature_card",
    "diagram_architect",
    "math_modeling",
]
SkillName = Literal[
    "term_paper",
    "lab_report",
    "course_design",
    "polish_and_defense",
    "data_viz_advisor",
    "citation_verifier",
    "anti_defensive_polish",
    "rubric_peer_review",
    "literature_card",
    "diagram_architect",
    "math_modeling",
]
StageType = Literal["intake", "grounding", "outline_review", "drafting", "auditing", "delivered"]
CitationStyle = Literal["gbt7714", "apa", "ieee"]
VerificationStatus = Literal[
    "unverified",
    "verified",
    "check_suggested",
    "needs_fix",
    "unverifiable",
    "legacy_unverified_needs_check",
]
ExistenceStatus = Literal["unchecked", "verified", "not_found", "unverifiable"]
MetadataStatus = Literal["unchecked", "matched", "partial_mismatch", "needs_fix"]
FulltextStatus = Literal["none", "abstract_only", "fulltext_accessible"]
RequirementSourceType = Literal[
    "assignment_brief",
    "rubric",
    "teacher_notice",
    "sample_paper",
    "user_outline",
]
RequirementLevel = Literal["mandatory", "recommended", "reference"]
DisciplineConfirmedBy = Literal["", "user", "legacy", "auto_fallback"]
AuditGateId = Literal["logic", "evidence_refs", "narrative_deai", "format_consistency"]
AuditGateStatus = Literal["pending", "passed", "warning", "failed", "waived", "not_applicable"]
RubricCoverageStatus = Literal["uncovered", "planned", "partial", "covered"]
DeliverableKind = Literal["paper", "code", "slides", "dataset", "appendix", "other"]
DraftSectionStatus = Literal["drafting", "drafted", "revised", "approved"]
ReviewDimension = Literal[
    "logic",
    "evidence_refs",
    "narrative_deai",
    "format_consistency",
    "rubric_gap",
]
ReviewSeverity = Literal["critical", "major", "minor"]
ReviewIssueStatus = Literal[
    "open",
    "proposed_fix",
    "pending_verification",
    "verified",
    "reopened",
    "accepted",
    "user_edited",
    "dismissed",
    "user_dismissed",
    "legacy_accepted_unverified",
]
ReviewIssueSource = Literal["isolated_reviewer", "active_agent", "user"]
DeliveryLevel = Literal["draft_preview", "for_review", "final_delivery"]


def estimate_academic_word_count(markdown_text: str) -> int:
    """Count Chinese characters + English/numeric tokens (excluding fenced code blocks & URLs)."""
    cleaned = re.sub(r"```.*?```", " ", markdown_text or "", flags=re.DOTALL)
    cleaned = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", cleaned))
    ascii_words = len(re.findall(r"[A-Za-z0-9]+(?:[-_'][A-Za-z0-9]+)*", cleaned))
    return cjk_chars + ascii_words

PRIMARY_SCENARIOS: frozenset[str] = frozenset(
    {"term_paper", "lab_report", "course_design", "polish_and_defense"}
)

DISCIPLINE_LABELS: dict[str, str] = {
    "engineering": "工科",
    "science": "理科",
    "econ_mgmt": "经管社科",
    "humanities": "文史哲法",
    "medical_interdisciplinary": "医农交叉 / 通识",
}

DISCIPLINE_DEFAULT_CITATION: dict[str, CitationStyle] = {
    "engineering": "gbt7714",
    "science": "gbt7714",
    "econ_mgmt": "gbt7714",
    "humanities": "gbt7714",
    "medical_interdisciplinary": "gbt7714",
}

DISCIPLINE_BRIEFS: dict[str, str] = {
    "engineering": (
        "【工科定制规范（计算机 / 电子 / 机械 / 自动化 / 土木 / 化工）】\n"
        "- 结构重心：问题痛点与量化指标 → 多方案技术选型对比表 → 总体架构与核心模块设计 → 实现/消融/压测验证 → 需求↔测试逐条闭环。\n"
        "- 图表与技能偏好：优先 `diagram_architect`（系统架构图、时序图、E-R 图、状态机，严格剔除 Logger/ConfigParser 等无关工程脚手架，锚定真实源码/器件）与 `data_viz_advisor`（性能基准/消融对比多面板图）；涉及算法优化或规划建模时叠加 `math_modeling`。\n"
        "- 审校重点：零脑补未实现模块或虚假 QPS、代码/表/接口名称与实测完全一致、真实排错复盘与安全/性能边界。"
    ),
    "science": (
        "【理科定制规范（数学 / 物理 / 化学 / 生物 / 统计 / 地学 / 材料基础研究）】\n"
        "- 结构重心：科学问题与假设 → 机理/数学公式严格推导（锁定符号与量纲） → 实验设计/独立重复与对照 → 统计推断或 A/B 类合成不确定度实算 → 方向性误差物理归因与机理讨论。\n"
        "- 图表与技能偏好：优先 `data_viz_advisor`（先 `profile_dataset` 剖析，严禁小样本裸均值柱，多面板按推断角色递进并做灰度校验）与 `math_modeling`（公式推导与灵敏度检验）；文献综述叠加 `literature_card`。\n"
        "- 审校重点：区分独立实验单元 n 与技术重复、有效数字与不确定度末位对齐、严格区分 SD/SEM/95% CI 与预测区间/置信区间。"
    ),
    "econ_mgmt": (
        "【经管社科定制规范（经济 / 管理 / 金融 / 会计 / 公共管理 / 社会学 / 心理）】\n"
        "- 结构重心：现实议题与研究缺口 → 课程理论模型与研究假设 → 样本/数据来源、变量定义表与实证/案例框架 → 核心结果（三线回归/描述统计表）与稳健性/异质性检验 → 机制阐释与可落地政策/管理建议。\n"
        "- 图表与技能偏好：优先 `literature_card`（按流派建对比表）与 `data_viz_advisor`（三线表 + 规范分布/趋势图，严禁将相关性夸大为因果性）；涉及评价/预测/博弈/运筹时叠加 `math_modeling`。\n"
        "- 审校重点：紧扣教材理论框架、明确样本偏差与内生性/适用边界、禁止空喊口号式对策，每条建议须对应实证/案例发现。"
    ),
    "humanities": (
        "【文史哲法定制规范（文学 / 历史 / 哲学 / 法学 / 思政 / 新闻传播 / 艺术）】\n"
        "- 结构重心：核心议题与学术史脉络 → 一手文献/史料/法条/经典文本细读 → 多维思辨与正反观点交锋 → 反例检视与立论边界 → 总结升华。\n"
        "- 图表与技能偏好：优先 `literature_card`（严格区分原始史料/作者原话 vs 本人 `[分析]` 评述，保留精准页码/章节溯源）与 `diagram_architect`（思想演进时间线、概念关系图，**切忌强行硬凑无关统计图**）。\n"
        "- 审校重点：一手史料/法条与学术引文忠实核验（`citation_verifier`）、核心概念定义前后唯一（术语账本）、论证克制严谨、禁用空心抒情与绝对化断言。"
    ),
    "medical_interdisciplinary": (
        "【医农交叉 / 通识定制规范（医学 / 农学 / 交叉学科 / 通识课）】\n"
        "- 结构重心：跨学科议题背景 → 多维视角与理论整合 → 真实数据/病例/案例交叉证据链 → 伦理合规与数据来源边界 → 综合结论。\n"
        "- 图表与技能偏好：按具体任务灵活组合 `literature_card`、`data_viz_advisor` 与 `diagram_architect`；涉及临床/人体/公共数据时强化脱敏、样本代表性与数据可用性声明。\n"
        "- 审校重点：跨学科术语口径前后锁定、严禁过度外推因果或临床疗效、数据来源与伦理限制透明披露。"
    ),
}

DEFAULT_AUDIT_GATE_LABELS: dict[AuditGateId, str] = {
    "logic": "论证逻辑与采分闭环",
    "evidence_refs": "数据真实与引文核验",
    "narrative_deai": "反防御叙事与去AI味",
    "format_consistency": "符号图表与格式一致",
}


class ProjectMeta(BaseModel):
    course_name: str = ""
    discipline: DisciplineType = ""
    discipline_confirmed: bool = False
    discipline_confirmed_by: DisciplineConfirmedBy = ""
    onboarding_completed: bool = False
    major: str = ""
    title: str = ""
    target_word_count: int | None = Field(default=None, ge=100)
    citation_style: CitationStyle = "gbt7714"
    output_format: Literal["markdown", "latex", "docx"] = "markdown"
    language: Literal["zh-CN", "en-US"] = "zh-CN"


class TerminologyEntry(BaseModel):
    canonical: str
    first_use_definition: str = ""
    variants_avoided: str = ""


class DeliverableItem(BaseModel):
    name: str
    kind: DeliverableKind = "paper"
    required: bool = True
    completed: bool = False


class FormatConstraints(BaseModel):
    min_words: int | None = None
    max_words: int | None = None
    min_references: int | None = None
    required_sections: list[str] = Field(default_factory=list)
    font_and_layout_notes: str = ""
    template_file: str = ""


class AssignmentBrief(BaseModel):
    source_files: list[str] = Field(default_factory=list)
    raw_excerpt: str = ""
    task_summary: str = ""
    deadline: str = ""
    deliverables: list[DeliverableItem] = Field(default_factory=list)
    format_constraints: FormatConstraints = Field(default_factory=FormatConstraints)
    prohibitions: list[str] = Field(default_factory=list)
    confirmed_by_user: bool = False


class RubricItem(BaseModel):
    rubric_id: str = ""
    criterion: str
    weight: str = ""
    evidence_requirement: str = ""
    mapped_sections: list[str] = Field(default_factory=list)
    coverage_status: RubricCoverageStatus = "uncovered"
    covered: bool = False
    evidence_pointer: str = ""
    source_type: RequirementSourceType = "rubric"
    source_location: str = ""
    requirement_level: RequirementLevel = "mandatory"
    effective_date: str = ""
    supersedes: str = ""
    confirmed_by_user: bool = False
    evidence_stale: bool = False

    @model_validator(mode="after")
    def _sync_coverage_flags(self) -> "RubricItem":
        # Prevent sample_paper references from being mistakenly escalated into mandatory hard gates
        if self.source_type == "sample_paper" and not self.confirmed_by_user and self.requirement_level == "mandatory":
            self.requirement_level = "reference"
        if self.coverage_status == "covered":
            self.covered = True
        elif self.coverage_status in ("planned", "partial"):
            self.covered = False
        elif self.coverage_status == "uncovered" and self.covered:
            self.coverage_status = "covered"
        return self


class OutlineSection(BaseModel):
    section_id: str
    title: str
    target_words: int | None = None
    status: Literal["pending", "in_progress", "completed", "revised"] = "pending"
    summary: str = ""
    rubric_ids: list[str] = Field(default_factory=list)


class SymbolEntry(BaseModel):
    symbol: str
    meaning: str
    unit: str = ""


class FigureTableEntry(BaseModel):
    kind: Literal["figure", "table", "equation"]
    number: str
    caption: str
    section_id: str = ""


class VerifiedReference(BaseModel):
    ref_index: int = Field(ge=1)
    title: str = ""
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    doi: str = ""
    formatted_citation: str
    source: Literal["academic_search", "user_upload", "web_standard"] = "academic_search"
    verification_status: VerificationStatus = "unverified"
    verification_note: str = ""
    existence_status: ExistenceStatus = "unchecked"
    metadata_status: MetadataStatus = "unchecked"
    fulltext_status: FulltextStatus = "none"
    verified_at: str = ""
    verification_source: str = ""


class LockedBlock(BaseModel):
    block_id: str
    section_id: str
    text: str
    reason: str = ""
    locked_at: str = ""


class DatasetProfileRecord(BaseModel):
    file_name: str
    sha256: str = ""
    actual_sheet_name: str = ""
    range_sig: str = ""
    total_rows: int = 0
    processed_rows: int = 0
    is_truncated: bool = False
    calculation_scope: Literal["full", "sampled", "filtered"] = "full"
    profiled_at: str = ""


class PlaceholderItem(BaseModel):
    placeholder_id: str
    section_id: str = ""
    description: str
    resolved: bool = False


class AuditGate(BaseModel):
    gate_id: AuditGateId
    label: str = ""
    status: AuditGateStatus = "pending"
    notes: str = ""


class DraftSectionMeta(BaseModel):
    section_id: str
    title: str
    version: int = 1
    word_count: int = 0
    status: DraftSectionStatus = "drafted"
    rubric_ids: list[str] = Field(default_factory=list)
    summary: str = ""
    updated_at: str = ""


class ReviewIssue(BaseModel):
    issue_id: str = ""
    dimension: ReviewDimension = "logic"
    severity: ReviewSeverity = "major"
    section_id: str = ""
    quote: str = ""
    problem: str
    suggestion: str = ""
    status: ReviewIssueStatus = "open"
    decision_note: str = ""
    source: ReviewIssueSource = "isolated_reviewer"
    review_run_id: str = ""
    snapshot_id: str = ""
    origin_kind: Literal["user_draft", "agent_draft", "unknown"] = "unknown"
    created_at: str = ""
    resolved_at: str = ""


def migrate_legacy_state_dict(raw: dict[str, Any]) -> dict[str, Any]:
    """Idempotent v1 -> v2 SessionState migration (v2.2 §10.3)."""
    data = dict(raw)
    ver = int(data.get("schema_version") or 1)
    if ver >= CURRENT_SCHEMA_VERSION:
        return data

    # 1. Legacy discipline_confirmed without explicit actor -> mark 'legacy'
    pm = data.get("project_meta")
    if isinstance(pm, dict):
        pm_copy = dict(pm)
        if pm_copy.get("discipline_confirmed") and not pm_copy.get("discipline_confirmed_by"):
            pm_copy["discipline_confirmed_by"] = "legacy"
        data["project_meta"] = pm_copy

    # 2. Legacy ReviewIssue status='accepted' -> 'legacy_accepted_unverified'
    raw_issues = data.get("review_issues")
    if isinstance(raw_issues, list):
        migrated_issues: list[Any] = []
        for item in raw_issues:
            if isinstance(item, dict) and item.get("status") == "accepted":
                ic = dict(item)
                ic["status"] = "legacy_accepted_unverified"
                migrated_issues.append(ic)
            else:
                migrated_issues.append(item)
        data["review_issues"] = migrated_issues

    # 3. Legacy references defaulting to 'verified' without verified_at/verification_source
    raw_refs = data.get("verified_references")
    if isinstance(raw_refs, list):
        migrated_refs: list[Any] = []
        for item in raw_refs:
            if (
                isinstance(item, dict)
                and item.get("verification_status", "verified") == "verified"
                and not item.get("verified_at")
                and not item.get("verification_source")
            ):
                rc = dict(item)
                rc["verification_status"] = "legacy_unverified_needs_check"
                migrated_refs.append(rc)
            else:
                migrated_refs.append(item)
        data["verified_references"] = migrated_refs

    data["schema_version"] = CURRENT_SCHEMA_VERSION
    data.setdefault("state_revision", 1)
    return data


class SessionState(BaseModel):
    """Global Consistency Ledger matching schemas/session_state.schema.json."""

    session_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    schema_version: int = CURRENT_SCHEMA_VERSION
    state_revision: int = 1
    scenario: ScenarioType | None = None
    loaded_skills: list[SkillName] = Field(default_factory=list)
    pinned_skill: SkillName | None = None
    stage: StageType = "intake"
    task_scope: TaskScope | None = None
    profiled_datasets: list[str] = Field(default_factory=list)
    profiled_dataset_records: list[DatasetProfileRecord] = Field(default_factory=list)
    locked_blocks: list[LockedBlock] = Field(default_factory=list)
    active_snapshot_id: str = ""
    latest_review_run_id: str = ""
    latest_delivery_id: str = ""
    pptx_snapshot_id: str = ""
    project_meta: ProjectMeta = Field(default_factory=ProjectMeta)
    assignment_brief: AssignmentBrief | None = None
    rubric_items: list[RubricItem] = Field(default_factory=list)
    outline_sections: list[OutlineSection] = Field(default_factory=list)
    draft_sections: list[DraftSectionMeta] = Field(default_factory=list)
    symbol_table: list[SymbolEntry] = Field(default_factory=list)
    terminology_ledger: list[TerminologyEntry] = Field(default_factory=list)
    figure_table_registry: list[FigureTableEntry] = Field(default_factory=list)
    verified_references: list[VerifiedReference] = Field(default_factory=list)
    placeholders: list[PlaceholderItem] = Field(default_factory=list)
    audit_gates: list[AuditGate] = Field(default_factory=list)
    review_issues: list[ReviewIssue] = Field(default_factory=list)
    cli_threads: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _normalize_ledger_links(self) -> "SessionState":
        self.sync_rubric_outline_links()
        return self

    def sync_rubric_outline_links(self) -> None:
        """Assign stable R1..Rn IDs and keep RubricItem.mapped_sections <-> OutlineSection.rubric_ids aligned."""
        used_ids = {r.rubric_id.strip() for r in self.rubric_items if r.rubric_id.strip()}
        next_idx = 1
        for item in self.rubric_items:
            if not item.rubric_id.strip():
                while f"R{next_idx}" in used_ids:
                    next_idx += 1
                item.rubric_id = f"R{next_idx}"
                used_ids.add(item.rubric_id)
                next_idx += 1

        rubric_by_id = {r.rubric_id: r for r in self.rubric_items}
        section_by_id = {s.section_id: s for s in self.outline_sections}

        for sec in self.outline_sections:
            dedup_rids: list[str] = []
            for rid in sec.rubric_ids:
                clean_rid = str(rid).strip()
                if clean_rid and clean_rid not in dedup_rids:
                    dedup_rids.append(clean_rid)
                if clean_rid in rubric_by_id:
                    r_item = rubric_by_id[clean_rid]
                    if sec.section_id not in r_item.mapped_sections:
                        r_item.mapped_sections.append(sec.section_id)
            sec.rubric_ids = dedup_rids

        for r_item in self.rubric_items:
            dedup_secs: list[str] = []
            for sid in r_item.mapped_sections:
                clean_sid = str(sid).strip()
                if clean_sid and clean_sid not in dedup_secs:
                    dedup_secs.append(clean_sid)
                if clean_sid in section_by_id:
                    sec = section_by_id[clean_sid]
                    if r_item.rubric_id not in sec.rubric_ids:
                        sec.rubric_ids.append(r_item.rubric_id)
            r_item.mapped_sections = dedup_secs
            if r_item.mapped_sections and r_item.coverage_status == "uncovered" and not r_item.covered:
                r_item.coverage_status = "planned"

    def mark_skill_loaded(self, skill_name: SkillName) -> None:
        if skill_name in PRIMARY_SCENARIOS:
            if self.scenario is None or skill_name != "polish_and_defense":
                self.scenario = skill_name  # type: ignore[assignment]
        if skill_name not in self.loaded_skills:
            self.loaded_skills.append(skill_name)

    def mark_dataset_profiled(
        self,
        file_path: str,
        *,
        sha256: str = "",
        actual_sheet_name: str = "",
        range_sig: str = "",
        total_rows: int = 0,
        processed_rows: int = 0,
        is_truncated: bool = False,
        calculation_scope: Literal["full", "sampled", "filtered"] = "full",
    ) -> None:
        cleaned = str(file_path or "").strip().replace("\\", "/")
        if not cleaned:
            return
        basename = Path(cleaned).name
        for token in (basename, cleaned):
            if token and token not in self.profiled_datasets:
                self.profiled_datasets.append(token)
        rec = DatasetProfileRecord(
            file_name=basename,
            sha256=sha256,
            actual_sheet_name=actual_sheet_name,
            range_sig=range_sig,
            total_rows=total_rows,
            processed_rows=processed_rows,
            is_truncated=is_truncated,
            calculation_scope=calculation_scope,
            profiled_at=datetime.now(timezone.utc).isoformat(),
        )
        updated = False
        for idx, existing in enumerate(self.profiled_dataset_records):
            if existing.file_name.lower() == basename.lower() and existing.actual_sheet_name == actual_sheet_name:
                self.profiled_dataset_records[idx] = rec
                updated = True
                break
        if not updated:
            self.profiled_dataset_records.append(rec)

    def add_reference(
        self,
        *,
        formatted_citation: str,
        title: str = "",
        authors: list[str] | None = None,
        year: int | None = None,
        doi: str = "",
        source: Literal["academic_search", "user_upload", "web_standard"] = "academic_search",
        verification_status: VerificationStatus = "unverified",
        verification_note: str = "",
        existence_status: ExistenceStatus | None = None,
        metadata_status: MetadataStatus | None = None,
        fulltext_status: FulltextStatus | None = None,
        verification_source: str = "",
        force_upgrade: bool = False,
    ) -> VerifiedReference:
        """Add or update a reference without defaulting to verified or overwriting needs_fix (fixes D4)."""
        norm_doi = doi.strip().lower()
        norm_title = title.strip().lower()
        now_iso = datetime.now(timezone.utc).isoformat()
        eff_exist: ExistenceStatus = existence_status or (
            "verified" if verification_status == "verified" else "unchecked"
        )
        eff_meta: MetadataStatus = metadata_status or (
            "matched"
            if verification_status == "verified"
            else ("needs_fix" if verification_status == "needs_fix" else "unchecked")
        )
        eff_fulltext: FulltextStatus = fulltext_status or "none"

        for existing in self.verified_references:
            if (norm_doi and existing.doi.strip().lower() == norm_doi) or (
                norm_title and existing.title.strip().lower() == norm_title
            ):
                # Never overwrite an existing needs_fix with a lower/unforced registration
                if existing.verification_status == "needs_fix" and verification_status != "needs_fix" and not force_upgrade:
                    if verification_note and verification_note not in existing.verification_note:
                        existing.verification_note = f"{existing.verification_note}；{verification_note}".strip("；")
                    return existing
                if formatted_citation:
                    existing.formatted_citation = formatted_citation
                if existing.verification_status != "verified" or verification_status == "needs_fix" or force_upgrade:
                    existing.verification_status = verification_status
                if existence_status is not None or (verification_status == "verified" and existing.existence_status == "unchecked"):
                    existing.existence_status = eff_exist
                if metadata_status is not None or verification_status in ("verified", "needs_fix"):
                    existing.metadata_status = eff_meta
                if fulltext_status is not None:
                    existing.fulltext_status = eff_fulltext
                if verification_status == "verified":
                    existing.verified_at = now_iso
                    if verification_source:
                        existing.verification_source = verification_source
                if verification_note:
                    existing.verification_note = verification_note
                return existing

        ref = VerifiedReference(
            ref_index=len(self.verified_references) + 1,
            title=title,
            authors=authors or [],
            year=year,
            doi=doi,
            formatted_citation=formatted_citation,
            source=source,
            verification_status=verification_status,
            verification_note=verification_note,
            existence_status=eff_exist,
            metadata_status=eff_meta,
            fulltext_status=eff_fulltext,
            verified_at=now_iso if verification_status == "verified" else "",
            verification_source=verification_source or (source if verification_status == "verified" else ""),
        )
        self.verified_references.append(ref)
        return ref

    def apply_patch(self, patch: dict[str, Any]) -> None:
        """Apply partial structured updates from update_session_state tool."""
        if "stage" in patch and patch["stage"]:
            next_stage = patch["stage"]
            if next_stage != self.stage:
                self.pinned_skill = None
            self.stage = next_stage
        if "scenario" in patch and patch["scenario"]:
            self.scenario = patch["scenario"]

        if isinstance(patch.get("project_meta"), dict):
            merged = self.project_meta.model_dump()
            merged.update({k: v for k, v in patch["project_meta"].items() if v is not None})
            self.project_meta = ProjectMeta.model_validate(merged)

        if "assignment_brief" in patch:
            raw_brief = patch["assignment_brief"]
            if raw_brief is None:
                self.assignment_brief = None
            elif isinstance(raw_brief, dict):
                base_brief = self.assignment_brief.model_dump() if self.assignment_brief else {}
                for k, v in raw_brief.items():
                    if v is None:
                        continue
                    if k == "format_constraints" and isinstance(v, dict):
                        fc_base = dict(base_brief.get("format_constraints") or {})
                        fc_base.update({fk: fv for fk, fv in v.items() if fv is not None})
                        base_brief["format_constraints"] = fc_base
                    else:
                        base_brief[k] = v
                self.assignment_brief = AssignmentBrief.model_validate(base_brief)
            elif isinstance(raw_brief, AssignmentBrief):
                self.assignment_brief = raw_brief

        if isinstance(patch.get("rubric_items"), list):
            self.sync_rubric_outline_links()
            existing_by_id = {r.rubric_id: r for r in self.rubric_items if r.rubric_id}
            existing_by_crit = {r.criterion.strip(): r for r in self.rubric_items if r.criterion.strip()}
            ordered_items = list(self.rubric_items)

            def _upsert_rubric(new_item: RubricItem) -> None:
                for idx, cur in enumerate(ordered_items):
                    if (new_item.rubric_id and cur.rubric_id == new_item.rubric_id) or (
                        cur.criterion.strip() == new_item.criterion.strip()
                    ):
                        ordered_items[idx] = new_item
                        return
                ordered_items.append(new_item)

            for x in patch["rubric_items"]:
                if isinstance(x, str) and x.strip():
                    crit = x.strip()
                    base = existing_by_crit.get(crit)
                    if base is not None:
                        _upsert_rubric(base)
                    else:
                        _upsert_rubric(RubricItem(criterion=crit))
                elif isinstance(x, dict):
                    item_dict = dict(x)
                    if "criterion" not in item_dict:
                        for alias in ("item", "requirement", "name", "description", "text"):
                            if isinstance(item_dict.get(alias), str) and item_dict[alias].strip():
                                item_dict["criterion"] = item_dict[alias].strip()
                                break
                    rid = str(item_dict.get("rubric_id") or "").strip()
                    crit = str(item_dict.get("criterion") or "").strip()
                    base = existing_by_id.get(rid) if rid else None
                    if base is None and crit:
                        base = existing_by_crit.get(crit)
                    merged_item = base.model_dump() if base is not None else {}
                    if "covered" in item_dict and "coverage_status" not in item_dict:
                        if bool(item_dict["covered"]):
                            item_dict["coverage_status"] = "covered"
                        elif merged_item.get("coverage_status") == "covered":
                            item_dict["coverage_status"] = "uncovered"
                    elif "coverage_status" in item_dict and "covered" not in item_dict:
                        item_dict["covered"] = item_dict["coverage_status"] == "covered"
                    merged_item.update({k: v for k, v in item_dict.items() if v is not None})
                    _upsert_rubric(RubricItem.model_validate(merged_item))
                else:
                    _upsert_rubric(RubricItem.model_validate(x))
            self.rubric_items = ordered_items

        if isinstance(patch.get("outline_sections"), list):
            by_id = {s.section_id: s for s in self.outline_sections}
            for item in patch["outline_sections"]:
                if isinstance(item, dict):
                    sid = str(item.get("section_id") or "").strip()
                    base_sec = by_id[sid].model_dump() if sid in by_id else {}
                    base_sec.update({k: v for k, v in item.items() if v is not None})
                    sec = OutlineSection.model_validate(base_sec)
                else:
                    sec = OutlineSection.model_validate(item)
                by_id[sec.section_id] = sec
            self.outline_sections = list(by_id.values())

        self.sync_rubric_outline_links()

        if isinstance(patch.get("symbol_table"), list):
            by_sym = {s.symbol: s for s in self.symbol_table}
            for item in patch["symbol_table"]:
                if isinstance(item, dict):
                    item_dict = dict(item)
                    if not item_dict.get("meaning"):
                        for alias in ("definition", "description", "desc"):
                            if isinstance(item_dict.get(alias), str) and item_dict[alias].strip():
                                item_dict["meaning"] = item_dict[alias].strip()
                                break
                    entry = SymbolEntry.model_validate(item_dict)
                else:
                    entry = SymbolEntry.model_validate(item)
                by_sym[entry.symbol] = entry
            self.symbol_table = list(by_sym.values())

        if isinstance(patch.get("terminology_ledger"), list):
            by_term = {t.canonical: t for t in self.terminology_ledger}
            for item in patch["terminology_ledger"]:
                if isinstance(item, dict):
                    item_dict = dict(item)
                    if not item_dict.get("canonical"):
                        for alias in ("term", "name"):
                            if isinstance(item_dict.get(alias), str) and item_dict[alias].strip():
                                item_dict["canonical"] = item_dict[alias].strip()
                                break
                    if not item_dict.get("first_use_definition"):
                        for alias in ("definition", "desc", "description", "meaning"):
                            if isinstance(item_dict.get(alias), str) and item_dict[alias].strip():
                                item_dict["first_use_definition"] = item_dict[alias].strip()
                                break
                    entry = TerminologyEntry.model_validate(item_dict)
                else:
                    entry = TerminologyEntry.model_validate(item)
                by_term[entry.canonical] = entry
            self.terminology_ledger = list(by_term.values())

        if isinstance(patch.get("figure_table_registry"), list):
            by_key = {(e.kind, e.number): e for e in self.figure_table_registry}
            for item in patch["figure_table_registry"]:
                entry = FigureTableEntry.model_validate(item)
                by_key[(entry.kind, entry.number)] = entry
            self.figure_table_registry = list(by_key.values())

        if isinstance(patch.get("placeholders"), list):
            by_pid = {p.placeholder_id: p for p in self.placeholders}
            for item in patch["placeholders"]:
                entry = PlaceholderItem.model_validate(item)
                by_pid[entry.placeholder_id] = entry
            self.placeholders = list(by_pid.values())

        if isinstance(patch.get("audit_gates"), list):
            by_gid = {g.gate_id: g for g in self.audit_gates}
            for item in patch["audit_gates"]:
                entry = AuditGate.model_validate(item)
                if not entry.label:
                    entry.label = DEFAULT_AUDIT_GATE_LABELS.get(entry.gate_id, entry.gate_id)
                by_gid[entry.gate_id] = entry
            order = ("logic", "evidence_refs", "narrative_deai", "format_consistency")
            self.audit_gates = [by_gid[gid] for gid in order if gid in by_gid]

        if isinstance(patch.get("review_issues_replace_open"), list):
            self.upsert_review_issues(patch["review_issues_replace_open"], replace_open=True)
        elif isinstance(patch.get("review_issues_upsert"), list):
            self.upsert_review_issues(patch["review_issues_upsert"], replace_open=False)
        elif isinstance(patch.get("review_issues"), list):
            self.upsert_review_issues(patch["review_issues"], replace_open=False)

    def upsert_review_issues(
        self,
        items: list[Any],
        *,
        replace_open: bool = False,
        scope_section_id: str = "",
    ) -> list[ReviewIssue]:
        """Merge structured review issues while preserving historical human/agent decisions."""
        now_iso = datetime.now(timezone.utc).isoformat()
        if replace_open:
            kept: list[ReviewIssue] = [
                iss
                for iss in self.review_issues
                if iss.status != "open" or (scope_section_id and iss.section_id != scope_section_id)
            ]
        else:
            kept = list(self.review_issues)

        by_id: dict[str, int] = {iss.issue_id: idx for idx, iss in enumerate(kept) if iss.issue_id}
        used_ids: set[str] = {iss.issue_id for iss in self.review_issues if iss.issue_id} | set(by_id.keys())
        dismissed_sigs: set[tuple[str, str, str]] = {
            (iss.dimension, iss.section_id, iss.problem.strip()[:32])
            for iss in kept
            if iss.status in ("dismissed", "user_dismissed")
        }
        next_num = 1

        def _alloc_id() -> str:
            nonlocal next_num
            while f"ISS-{next_num}" in used_ids:
                next_num += 1
            iid = f"ISS-{next_num}"
            used_ids.add(iid)
            next_num += 1
            return iid

        for raw in items:
            raw_dict = raw.model_dump() if isinstance(raw, ReviewIssue) else dict(raw)
            iid = str(raw_dict.get("issue_id") or "").strip()
            if iid and iid in by_id:
                existing = kept[by_id[iid]]
                merged = existing.model_dump()
                # Preserve non-open decision unless caller explicitly passes a new status
                explicit_status = raw_dict.get("status")
                for k, v in raw_dict.items():
                    if v is None or (k == "status" and existing.status != "open" and explicit_status == "open" and not replace_open):
                        continue
                    merged[k] = v
                if merged.get("status") != "open" and not merged.get("resolved_at"):
                    merged["resolved_at"] = now_iso
                kept[by_id[iid]] = ReviewIssue.model_validate(merged)
                continue

            prob = str(raw_dict.get("problem") or "").strip()
            if not prob:
                continue
            dim = str(raw_dict.get("dimension") or "logic")
            sec = str(raw_dict.get("section_id") or "")
            if replace_open and (dim, sec, prob[:32]) in dismissed_sigs and raw_dict.get("status", "open") == "open":
                continue

            if not iid:
                iid = _alloc_id()
            else:
                used_ids.add(iid)
            raw_dict["issue_id"] = iid
            if not raw_dict.get("created_at"):
                raw_dict["created_at"] = now_iso
            if raw_dict.get("status", "open") != "open" and not raw_dict.get("resolved_at"):
                raw_dict["resolved_at"] = now_iso
            entry = ReviewIssue.model_validate(raw_dict)
            by_id[entry.issue_id] = len(kept)
            kept.append(entry)

        self.review_issues = kept
        return self.review_issues

    def resolve_review_issue(
        self,
        issue_id: str,
        *,
        status: ReviewIssueStatus = "accepted",
        decision_note: str | None = None,
    ) -> ReviewIssue | None:
        clean_id = str(issue_id or "").strip()
        if not clean_id:
            return None
        now_iso = datetime.now(timezone.utc).isoformat()
        for iss in self.review_issues:
            if iss.issue_id == clean_id:
                iss.status = status
                if decision_note is not None:
                    iss.decision_note = decision_note.strip()
                iss.resolved_at = "" if status == "open" else now_iso
                return iss
        return None

    def render_for_prompt(self) -> str:
        """Compact XML-wrapped ledger for system prompt injection (never embeds full draft prose)."""
        payload = self.model_dump(exclude_none=True, exclude={"cli_threads"})
        if "review_issues" in payload:
            # Only inject currently open review issues into every turn's prompt ledger to prevent bloat
            payload["review_issues"] = [
                {
                    "issue_id": i["issue_id"],
                    "dimension": i["dimension"],
                    "severity": i["severity"],
                    "section_id": i["section_id"],
                    "problem": i["problem"],
                    "suggestion": i["suggestion"],
                }
                for i in payload["review_issues"]
                if i.get("status") == "open"
            ]
        # Keep empty collections out to save tokens when session starts
        compact = {
            k: v
            for k, v in payload.items()
            if v not in (None, "", [], {})
        }
        return "<session_state>\n" + json.dumps(compact, ensure_ascii=False, indent=2) + "\n</session_state>"


class SQLiteSessionStore:
    """Lightweight SQLite persistence for SessionState and chat message history."""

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
        # Automatic pre-migration backup when upgrading an existing v1 SQLite database (v2.2 §10.3)
        existed_before = self.db_path.is_file() and self.db_path.stat().st_size > 0
        if existed_before:
            need_backup = False
            try:
                chk = sqlite3.connect(self.db_path, timeout=10.0)
                try:
                    tables = {
                        r[0]
                        for r in chk.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                    }
                    if "sessions" in tables:
                        if "schema_version" not in tables:
                            need_backup = True
                        else:
                            row_v = chk.execute("SELECT MAX(version) FROM schema_version").fetchone()
                            if not row_v or int(row_v[0] or 0) < CURRENT_SCHEMA_VERSION:
                                need_backup = True
                finally:
                    chk.close()
            except Exception:
                need_backup = False
            if need_backup:
                ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
                bak = self.db_path.with_name(f"{self.db_path.name}.bak.{ts}")
                try:
                    shutil.copy2(self.db_path, bak)
                except OSError:
                    pass

        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_version (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL DEFAULT 'local',
                    state_json TEXT NOT NULL,
                    state_revision INTEGER NOT NULL DEFAULT 1,
                    schema_version INTEGER NOT NULL DEFAULT 2,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
                CREATE TABLE IF NOT EXISTS section_drafts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    section_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    content_md TEXT NOT NULL,
                    word_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'drafted',
                    change_note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    UNIQUE(session_id, section_id, version)
                );
                CREATE INDEX IF NOT EXISTS idx_section_drafts_lookup
                    ON section_drafts(session_id, section_id, version DESC);
                """
            )
            # Idempotent column migrations for existing SQLite files
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()}
            if "user_id" not in cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT NOT NULL DEFAULT 'local'")
            if "state_revision" not in cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN state_revision INTEGER NOT NULL DEFAULT 1")
            if "schema_version" not in cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN schema_version INTEGER NOT NULL DEFAULT 2")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id, updated_at)")
            conn.execute(
                "INSERT OR IGNORE INTO schema_version (version, applied_at) VALUES (?, ?)",
                (CURRENT_SCHEMA_VERSION, datetime.now(timezone.utc).isoformat()),
            )

    def save_state(
        self,
        state: SessionState,
        *,
        user_id: str | None = None,
        expected_revision: int | None = None,
    ) -> int:
        """Persist SessionState with optional optimistic CAS concurrency control (fixes D3)."""
        now = datetime.now(timezone.utc).isoformat()
        state.schema_version = CURRENT_SCHEMA_VERSION
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT state_revision, user_id FROM sessions WHERE session_id = ?",
                (state.session_id,),
            ).fetchone()
            if row is None:
                if expected_revision is not None and int(expected_revision) > 1:
                    raise StateConflictError(
                        "会话不存在或版本号冲突。",
                        session_id=state.session_id,
                        expected_revision=expected_revision,
                        current_revision=0,
                    )
                state.state_revision = 1
                conn.execute(
                    """
                    INSERT INTO sessions (session_id, user_id, state_json, state_revision, schema_version, updated_at)
                    VALUES (?, ?, ?, 1, ?, ?)
                    """,
                    (state.session_id, user_id or "local", state.model_dump_json(), CURRENT_SCHEMA_VERSION, now),
                )
                return 1

            current_rev = int(row["state_revision"] or 1)
            if expected_revision is not None and int(expected_revision) != current_rev:
                raise StateConflictError(
                    f"会话状态版本冲突：期望版本 v{expected_revision}，当前最新版本为 v{current_rev}。",
                    session_id=state.session_id,
                    expected_revision=int(expected_revision),
                    current_revision=current_rev,
                )
            next_rev = current_rev + 1
            state.state_revision = next_rev
            cur = conn.execute(
                """
                UPDATE sessions
                SET state_json = ?, state_revision = ?, schema_version = ?, updated_at = ?
                WHERE session_id = ? AND state_revision = ?
                """,
                (state.model_dump_json(), next_rev, CURRENT_SCHEMA_VERSION, now, state.session_id, current_rev),
            )
            if cur.rowcount == 0:
                raise StateConflictError(
                    "并发写入检测到会话状态变更，请重新加载后合并保存。",
                    session_id=state.session_id,
                    expected_revision=expected_revision or current_rev,
                    current_revision=current_rev,
                )
            return next_rev

    def load_state(self, session_id: str, *, user_id: str | None = None) -> SessionState | None:
        with self._connect() as conn:
            if user_id is not None:
                row = conn.execute(
                    "SELECT state_json, state_revision FROM sessions WHERE session_id = ? AND user_id = ?",
                    (session_id, user_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT state_json, state_revision FROM sessions WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
        if row is None:
            return None
        raw_dict = json.loads(row["state_json"])
        migrated = migrate_legacy_state_dict(raw_dict)
        migrated["state_revision"] = int(row["state_revision"] or migrated.get("state_revision") or 1)
        return SessionState.model_validate(migrated)

    def get_or_create_state(self, session_id: str | None = None, *, user_id: str | None = None) -> SessionState:
        if session_id:
            existing = self.load_state(session_id, user_id=user_id)
            if existing is not None:
                return existing
            state = SessionState(session_id=session_id)
        else:
            state = SessionState()
        self.save_state(state, user_id=user_id)
        return state

    def delete_session(self, session_id: str, *, user_id: str | None = None) -> bool:
        with self._connect() as conn:
            if user_id is not None:
                cur = conn.execute(
                    "DELETE FROM sessions WHERE session_id = ? AND user_id = ?",
                    (session_id, user_id),
                )
            else:
                cur = conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
            if cur.rowcount > 0:
                conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
                conn.execute("DELETE FROM section_drafts WHERE session_id = ?", (session_id,))
                return True
        return False

    def get_session_user_id(self, session_id: str) -> str:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT user_id FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        return str(row["user_id"]) if row and row["user_id"] else "local"

    @staticmethod
    def _summarize_draft_content(content_md: str, max_chars: int = 76) -> str:
        cleaned = re.sub(r"```.*?```", " ", content_md or "", flags=re.DOTALL)
        lines = [
            ln.strip()
            for ln in cleaned.splitlines()
            if ln.strip() and not ln.lstrip().startswith("#")
        ]
        blob = re.sub(r"\s+", " ", " ".join(lines[:2])).strip()
        return (blob[: max_chars - 1] + "…") if len(blob) > max_chars else blob

    def save_section_draft(
        self,
        session_id: str,
        section_id: str,
        title: str,
        content_md: str,
        *,
        status: DraftSectionStatus = "drafted",
        change_note: str = "",
        summary: str = "",
        rubric_ids: list[str] | None = None,
        resolved_issue_ids: list[str] | None = None,
        user_id: str | None = None,
        base_section_version: int | None = None,
        expected_state_revision: int | None = None,
        enforce_locked_blocks: bool = True,
    ) -> dict[str, Any]:
        clean_sid = str(section_id or "").strip()
        if not clean_sid:
            raise ValueError("section_id 不能为空。")
        state = self.get_or_create_state(session_id, user_id=user_id)
        outline_by_id = {s.section_id: s for s in state.outline_sections}
        resolved_title = str(title or "").strip()
        if not resolved_title:
            resolved_title = outline_by_id[clean_sid].title if clean_sid in outline_by_id else clean_sid

        body = str(content_md or "").strip()
        if enforce_locked_blocks and state.locked_blocks:
            for blk in state.locked_blocks:
                if blk.section_id == clean_sid and blk.text.strip() and blk.text.strip() not in body:
                    raise ValueError(
                        f"章节 `{clean_sid}` 的锁定段落 `{blk.block_id}` 受到保护，保存内容必须保留该段落原文。"
                    )

        wc = estimate_academic_word_count(body)
        now = datetime.now(timezone.utc).isoformat()

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            sess_row = conn.execute(
                "SELECT state_revision FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            current_rev = int(sess_row["state_revision"]) if sess_row else 1

            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS max_ver FROM section_drafts WHERE session_id = ? AND section_id = ?",
                (session_id, clean_sid),
            ).fetchone()
            current_sec_ver = int(row["max_ver"] if row else 0)

            conflict_detected = (
                expected_state_revision is not None and int(expected_state_revision) != current_rev
            ) or (
                base_section_version is not None and int(base_section_version) != current_sec_ver
            )
            if conflict_detected:
                base_row = (
                    conn.execute(
                        "SELECT content_md FROM section_drafts WHERE session_id = ? AND section_id = ? AND version = ?",
                        (session_id, clean_sid, int(base_section_version)),
                    ).fetchone()
                    if base_section_version is not None
                    else None
                )
                cur_row = conn.execute(
                    "SELECT content_md FROM section_drafts WHERE session_id = ? AND section_id = ? AND version = ?",
                    (session_id, clean_sid, current_sec_ver),
                ).fetchone()
                raise StateConflictError(
                    f"章节 `{clean_sid}` 已被更新（当前版本 v{current_sec_ver}，会话版本 r{current_rev}），请先合并冲突。",
                    session_id=session_id,
                    expected_revision=expected_state_revision,
                    current_revision=current_rev,
                    section_id=clean_sid,
                    base_section_version=base_section_version,
                    current_section_version=current_sec_ver,
                    base_content=str(base_row["content_md"]) if base_row else "",
                    current_content=str(cur_row["content_md"]) if cur_row else "",
                    incoming_content=body,
                )

            next_version = current_sec_ver + 1
            effective_status: DraftSectionStatus = (
                "revised" if (next_version > 1 and status == "drafted") else status
            )
            conn.execute(
                """
                INSERT INTO section_drafts (
                    session_id, section_id, version, title, content_md,
                    word_count, status, change_note, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    clean_sid,
                    next_version,
                    resolved_title,
                    body,
                    wc,
                    effective_status,
                    str(change_note or "").strip(),
                    now,
                ),
            )

            digest = str(summary or "").strip()[:80] or self._summarize_draft_content(body)
            linked_rids: list[str] = list(rubric_ids or [])
            if clean_sid in outline_by_id:
                out_sec = outline_by_id[clean_sid]
                for rid in out_sec.rubric_ids:
                    if rid not in linked_rids:
                        linked_rids.append(rid)
                for rid in linked_rids:
                    if rid not in out_sec.rubric_ids:
                        out_sec.rubric_ids.append(rid)
                if effective_status == "drafting":
                    out_sec.status = "in_progress"
                elif effective_status == "revised" or next_version > 1:
                    out_sec.status = "revised"
                else:
                    out_sec.status = "completed"
                if digest and not out_sec.summary:
                    out_sec.summary = digest

            state.sync_rubric_outline_links()
            for r_item in state.rubric_items:
                if clean_sid in r_item.mapped_sections or r_item.rubric_id in linked_rids:
                    if r_item.rubric_id and r_item.rubric_id not in linked_rids:
                        linked_rids.append(r_item.rubric_id)
                    if r_item.coverage_status in ("uncovered", "planned") and wc > 0:
                        r_item.coverage_status = "partial"
                        r_item.covered = False

            meta_entry = DraftSectionMeta(
                section_id=clean_sid,
                title=resolved_title,
                version=next_version,
                word_count=wc,
                status=effective_status,
                rubric_ids=linked_rids,
                summary=digest,
                updated_at=now,
            )
            existing_idx = next(
                (idx for idx, d in enumerate(state.draft_sections) if d.section_id == clean_sid),
                None,
            )
            if existing_idx is not None:
                state.draft_sections[existing_idx] = meta_entry
            else:
                state.draft_sections.append(meta_entry)

            order_index = {s.section_id: idx for idx, s in enumerate(state.outline_sections)}
            state.draft_sections.sort(
                key=lambda d: (0, order_index[d.section_id]) if d.section_id in order_index else (1, 0)
            )

            # Non-self-attestation fix (D1): agent draft saves transition issues to pending_verification,
            # NOT verified/accepted, until independent review re-verifies the new snapshot.
            resolved_now: list[str] = []
            if resolved_issue_ids:
                for iid in resolved_issue_ids:
                    updated_iss = state.resolve_review_issue(
                        str(iid),
                        status="pending_verification",
                        decision_note=change_note or f"已在章节 {clean_sid} (v{next_version}) 提交修订，待独立复核验证",
                    )
                    if updated_iss is not None:
                        resolved_now.append(updated_iss.issue_id)

            # Invalidate stale review snapshot pointer on draft edit
            state.active_snapshot_id = ""
            next_rev = current_rev + 1
            state.state_revision = next_rev
            state.schema_version = CURRENT_SCHEMA_VERSION
            conn.execute(
                """
                UPDATE sessions
                SET state_json = ?, state_revision = ?, schema_version = ?, updated_at = ?
                WHERE session_id = ?
                """,
                (state.model_dump_json(), next_rev, CURRENT_SCHEMA_VERSION, now, session_id),
            )

        return {
            "session_id": session_id,
            "section_id": clean_sid,
            "title": resolved_title,
            "version": next_version,
            "state_revision": state.state_revision,
            "word_count": wc,
            "status": effective_status,
            "change_note": str(change_note or "").strip(),
            "summary": digest,
            "rubric_ids": linked_rids,
            "resolved_issue_ids": resolved_now,
            "created_at": now,
        }

    def get_section_draft(
        self,
        session_id: str,
        section_id: str,
        version: int | None = None,
    ) -> dict[str, Any] | None:
        clean_sid = str(section_id or "").strip()
        with self._connect() as conn:
            if version is not None:
                row = conn.execute(
                    """
                    SELECT section_id, version, title, content_md, word_count, status, change_note, created_at
                    FROM section_drafts
                    WHERE session_id = ? AND section_id = ? AND version = ?
                    """,
                    (session_id, clean_sid, int(version)),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT section_id, version, title, content_md, word_count, status, change_note, created_at
                    FROM section_drafts
                    WHERE session_id = ? AND section_id = ?
                    ORDER BY version DESC
                    LIMIT 1
                    """,
                    (session_id, clean_sid),
                ).fetchone()
        return dict(row) if row is not None else None

    def list_section_draft_versions(self, session_id: str, section_id: str) -> list[dict[str, Any]]:
        clean_sid = str(section_id or "").strip()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT section_id, version, title, content_md, word_count, status, change_note, created_at
                FROM section_drafts
                WHERE session_id = ? AND section_id = ?
                ORDER BY version DESC
                """,
                (session_id, clean_sid),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_latest_section_drafts(self, session_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT sd.section_id, sd.version, sd.title, sd.content_md,
                       sd.word_count, sd.status, sd.change_note, sd.created_at
                FROM section_drafts sd
                INNER JOIN (
                    SELECT section_id, MAX(version) AS max_ver
                    FROM section_drafts
                    WHERE session_id = ?
                    GROUP BY section_id
                ) latest
                ON sd.section_id = latest.section_id AND sd.version = latest.max_ver
                WHERE sd.session_id = ?
                ORDER BY sd.id ASC
                """,
                (session_id, session_id),
            ).fetchall()
        items = [dict(r) for r in rows]
        state = self.load_state(session_id)
        if state and state.outline_sections:
            order_index = {s.section_id: idx for idx, s in enumerate(state.outline_sections)}
            items.sort(
                key=lambda d: (0, order_index[d["section_id"]])
                if d["section_id"] in order_index
                else (1, 0)
            )
        return items

    def assemble_full_draft_markdown(
        self,
        session_id: str,
        *,
        include_title: bool = True,
        append_verified_references: bool = True,
        delivery_level: DeliveryLevel = "draft_preview",
    ) -> dict[str, Any]:
        state = self.load_state(session_id)
        drafts = self.list_latest_section_drafts(session_id)
        saved_ids = {d["section_id"] for d in drafts}

        missing_sections: list[dict[str, str]] = []
        if state and state.outline_sections:
            for sec in state.outline_sections:
                if sec.section_id not in saved_ids:
                    missing_sections.append({"section_id": sec.section_id, "title": sec.title})

        blocks: list[str] = []
        paper_title = (state.project_meta.title.strip() if state else "")
        first_body = drafts[0]["content_md"].lstrip() if drafts else ""
        if include_title and paper_title and not first_body.startswith("# "):
            blocks.append(f"# {paper_title}")

        for d in drafts:
            sec_body = str(d.get("content_md") or "").strip()
            sec_title = str(d.get("title") or d.get("section_id") or "").strip()
            if not sec_body:
                continue
            if sec_body.lstrip().startswith("#"):
                blocks.append(sec_body)
            else:
                blocks.append(f"## {sec_title}\n\n{sec_body}")

        combined = "\n\n".join(blocks).strip()
        blocked_references: list[dict[str, Any]] = []
        if (
            append_verified_references
            and combined
            and state
            and state.verified_references
            and not re.search(r"(?:^|\n)#{1,3}\s*(?:\d+\s*[.、]?\s*)?(?:参考文献|References)\b", combined, re.IGNORECASE)
        ):
            ref_lines: list[str] = []
            for r in sorted(state.verified_references, key=lambda x: x.ref_index):
                is_unverified = r.verification_status in (
                    "unverified",
                    "needs_fix",
                    "unverifiable",
                    "legacy_unverified_needs_check",
                )
                if is_unverified and delivery_level in ("for_review", "final_delivery"):
                    blocked_references.append(
                        {
                            "ref_index": r.ref_index,
                            "title": r.title,
                            "verification_status": r.verification_status,
                            "note": r.verification_note,
                        }
                    )
                    continue
                suffix = " [未核验]" if (is_unverified and delivery_level == "draft_preview") else ""
                ref_lines.append(f"[{r.ref_index}] {r.formatted_citation}{suffix}")
            if ref_lines:
                combined = combined + "\n\n## 参考文献\n\n" + "\n".join(ref_lines)

        total_wc = estimate_academic_word_count(combined) if combined else 0
        return {
            "session_id": session_id,
            "markdown": combined,
            "total_word_count": total_wc,
            "section_count": len(drafts),
            "sections": [
                {
                    "section_id": d["section_id"],
                    "title": d["title"],
                    "version": d["version"],
                    "word_count": d["word_count"],
                    "status": d["status"],
                    "updated_at": d["created_at"],
                }
                for d in drafts
            ],
            "missing_outline_sections": missing_sections,
            "blocked_references": blocked_references,
        }

    def append_message(self, session_id: str, message: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO messages (session_id, role, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, str(message.get("role", "user")), json.dumps(message, ensure_ascii=False), now),
            )
            return int(cur.lastrowid or 0)

    def load_messages_with_ids(self, session_id: str, limit: int = 200) -> tuple[list[dict[str, Any]], list[int]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, payload_json FROM (
                    SELECT id, payload_json FROM messages
                    WHERE session_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                ) ORDER BY id ASC
                """,
                (session_id, limit),
            ).fetchall()
        return [json.loads(r["payload_json"]) for r in rows], [int(r["id"]) for r in rows]

    def load_messages(self, session_id: str, limit: int = 80) -> list[dict[str, Any]]:
        msgs, _ = self.load_messages_with_ids(session_id, limit=limit)
        return msgs

    def list_sessions(self, limit: int = 20, *, user_id: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if user_id is not None:
                rows = conn.execute(
                    """
                    SELECT session_id, state_json, updated_at
                    FROM sessions
                    WHERE user_id = ?
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (user_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT session_id, state_json, updated_at
                    FROM sessions
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            data = json.loads(r["state_json"])
            meta = data.get("project_meta") or {}
            result.append(
                {
                    "session_id": r["session_id"],
                    "scenario": data.get("scenario"),
                    "stage": data.get("stage"),
                    "course_name": meta.get("course_name", ""),
                    "discipline": meta.get("discipline", ""),
                    "title": meta.get("title", ""),
                    "updated_at": r["updated_at"],
                }
            )
        return result
