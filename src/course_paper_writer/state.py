"""Pydantic v2 SessionState ledger and SQLite persistence store."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Literal

from pydantic import BaseModel, Field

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
VerificationStatus = Literal["unverified", "verified", "check_suggested", "needs_fix", "unverifiable"]
AuditGateId = Literal["logic", "evidence_refs", "narrative_deai", "format_consistency"]
AuditGateStatus = Literal["pending", "passed", "warning", "failed"]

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


class RubricItem(BaseModel):
    criterion: str
    weight: str = ""
    covered: bool = False


class OutlineSection(BaseModel):
    section_id: str
    title: str
    target_words: int | None = None
    status: Literal["pending", "in_progress", "completed", "revised"] = "pending"
    summary: str = ""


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
    verification_status: VerificationStatus = "verified"
    verification_note: str = ""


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


class SessionState(BaseModel):
    """Global Consistency Ledger matching schemas/session_state.schema.json."""

    session_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    scenario: ScenarioType | None = None
    loaded_skills: list[SkillName] = Field(default_factory=list)
    stage: StageType = "intake"
    project_meta: ProjectMeta = Field(default_factory=ProjectMeta)
    rubric_items: list[RubricItem] = Field(default_factory=list)
    outline_sections: list[OutlineSection] = Field(default_factory=list)
    symbol_table: list[SymbolEntry] = Field(default_factory=list)
    terminology_ledger: list[TerminologyEntry] = Field(default_factory=list)
    figure_table_registry: list[FigureTableEntry] = Field(default_factory=list)
    verified_references: list[VerifiedReference] = Field(default_factory=list)
    placeholders: list[PlaceholderItem] = Field(default_factory=list)
    audit_gates: list[AuditGate] = Field(default_factory=list)
    cli_threads: dict[str, str] = Field(default_factory=dict)

    def mark_skill_loaded(self, skill_name: SkillName) -> None:
        if skill_name in PRIMARY_SCENARIOS:
            if self.scenario is None or skill_name != "polish_and_defense":
                self.scenario = skill_name  # type: ignore[assignment]
        if skill_name not in self.loaded_skills:
            self.loaded_skills.append(skill_name)

    def add_reference(
        self,
        *,
        formatted_citation: str,
        title: str = "",
        authors: list[str] | None = None,
        year: int | None = None,
        doi: str = "",
        source: Literal["academic_search", "user_upload", "web_standard"] = "academic_search",
        verification_status: VerificationStatus = "verified",
        verification_note: str = "",
    ) -> VerifiedReference:
        norm_doi = doi.strip().lower()
        norm_title = title.strip().lower()
        for existing in self.verified_references:
            if (norm_doi and existing.doi.strip().lower() == norm_doi) or (
                norm_title and existing.title.strip().lower() == norm_title
            ):
                if formatted_citation:
                    existing.formatted_citation = formatted_citation
                existing.verification_status = verification_status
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
        )
        self.verified_references.append(ref)
        return ref

    def apply_patch(self, patch: dict[str, Any]) -> None:
        """Apply partial structured updates from update_session_state tool."""
        if "stage" in patch and patch["stage"]:
            self.stage = patch["stage"]
        if "scenario" in patch and patch["scenario"]:
            self.scenario = patch["scenario"]

        if isinstance(patch.get("project_meta"), dict):
            merged = self.project_meta.model_dump()
            merged.update({k: v for k, v in patch["project_meta"].items() if v is not None})
            self.project_meta = ProjectMeta.model_validate(merged)

        if isinstance(patch.get("rubric_items"), list):
            normalized_rubrics: list[RubricItem] = []
            for x in patch["rubric_items"]:
                if isinstance(x, str) and x.strip():
                    normalized_rubrics.append(RubricItem(criterion=x.strip()))
                elif isinstance(x, dict):
                    item_dict = dict(x)
                    if "criterion" not in item_dict:
                        for alias in ("item", "requirement", "name", "description", "text"):
                            if isinstance(item_dict.get(alias), str) and item_dict[alias].strip():
                                item_dict["criterion"] = item_dict[alias].strip()
                                break
                    normalized_rubrics.append(RubricItem.model_validate(item_dict))
                else:
                    normalized_rubrics.append(RubricItem.model_validate(x))
            self.rubric_items = normalized_rubrics

        if isinstance(patch.get("outline_sections"), list):
            by_id = {s.section_id: s for s in self.outline_sections}
            for item in patch["outline_sections"]:
                sec = OutlineSection.model_validate(item)
                by_id[sec.section_id] = sec
            self.outline_sections = list(by_id.values())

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

    def render_for_prompt(self) -> str:
        """Compact XML-wrapped ledger for system prompt injection."""
        payload = self.model_dump(exclude_none=True, exclude={"cli_threads"})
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
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL DEFAULT 'local',
                    state_json TEXT NOT NULL,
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
                """
            )
            # Seamless migration for existing SQLite files created before multi-user scoping
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()}
            if "user_id" not in cols:
                conn.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT NOT NULL DEFAULT 'local'")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id, updated_at)")

    def save_state(self, state: SessionState, *, user_id: str | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            if user_id is not None:
                conn.execute(
                    """
                    INSERT INTO sessions (session_id, user_id, state_json, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        state_json = excluded.state_json,
                        updated_at = excluded.updated_at
                    """,
                    (state.session_id, user_id, state.model_dump_json(), now),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO sessions (session_id, user_id, state_json, updated_at)
                    VALUES (?, 'local', ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        state_json = excluded.state_json,
                        updated_at = excluded.updated_at
                    """,
                    (state.session_id, state.model_dump_json(), now),
                )

    def load_state(self, session_id: str, *, user_id: str | None = None) -> SessionState | None:
        with self._connect() as conn:
            if user_id is not None:
                row = conn.execute(
                    "SELECT state_json FROM sessions WHERE session_id = ? AND user_id = ?",
                    (session_id, user_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT state_json FROM sessions WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
        if row is None:
            return None
        return SessionState.model_validate_json(row["state_json"])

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
                return True
        return False

    def append_message(self, session_id: str, message: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO messages (session_id, role, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, str(message.get("role", "user")), json.dumps(message, ensure_ascii=False), now),
            )

    def load_messages(self, session_id: str, limit: int = 80) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT payload_json FROM (
                    SELECT id, payload_json FROM messages
                    WHERE session_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                ) ORDER BY id ASC
                """,
                (session_id, limit),
            ).fetchall()
        return [json.loads(r["payload_json"]) for r in rows]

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
