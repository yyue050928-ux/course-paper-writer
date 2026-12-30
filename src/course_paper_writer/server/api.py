"""Production FastAPI backend with JWT auth, per-user model settings, SSE streaming & interactive approvals."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from course_paper_writer.agent import CourseworkAgent
from course_paper_writer.approval import ApprovalDecision, ApprovalMode, ApprovalPolicy
from course_paper_writer.auth import (
    AuthError,
    AuthStore,
    UserModelSettings,
    UserRecord,
    create_jwt,
    decode_jwt,
    mask_secret,
)
from course_paper_writer.cli_backend import (
    CLI_PROVIDER_IDS,
    detect_all_cli_providers,
    detect_antigravity_status,
    detect_codex_status,
    detect_doubao_status,
    fetch_all_cli_quotas,
)
from course_paper_writer.config import Settings
from course_paper_writer.server.broker import ApprovalRegistry
from course_paper_writer.state import (
    PRIMARY_SCENARIOS,
    AssignmentBrief,
    CitationStyle,
    DisciplineType,
    RubricItem,
    ScenarioType,
    SQLiteSessionStore,
)

MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB per file
_SAFE_FILENAME_RE = re.compile(r"[^a-zA-Z0-9._\u4e00-\u9fa5-]")

_API_PROVIDER_PRESETS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("api.deepseek.com", "DeepSeek API", ("deepseek-chat", "deepseek-reasoner")),
    ("dashscope.aliyuncs.com", "通义千问 Qwen", ("qwen-plus", "qwen-max", "qwen-turbo", "qwq-plus")),
    ("api.moonshot.cn", "Kimi API", ("moonshot-v1-32k", "moonshot-v1-128k", "kimi-k2-0711-preview")),
    ("open.bigmodel.cn", "智谱 GLM", ("glm-4-plus", "glm-4-air", "glm-4.5")),
    (
        "api.siliconflow.cn",
        "硅基流动",
        ("deepseek-ai/DeepSeek-V3", "deepseek-ai/DeepSeek-R1", "Qwen/Qwen2.5-72B-Instruct"),
    ),
    ("api.openai.com", "OpenAI API", ("gpt-4o", "gpt-4o-mini", "o3-mini", "gpt-5.4")),
)

_NON_CHAT_MODEL_TOKENS: tuple[str, ...] = (
    "embedding",
    "whisper",
    "tts-",
    "dall-e",
    "moderation",
    "rerank",
    "bge-",
    "davinci",
    "babbage",
    "realtime",
    "transcribe",
    "sora",
)


def _resolve_api_provider_info(base_url: str) -> tuple[str, list[str]]:
    url_clean = (base_url or "").strip()
    host = (urlparse(url_clean).netloc or "").lower()
    for match_host, label, defaults in _API_PROVIDER_PRESETS:
        if match_host in host:
            return label, list(defaults)
    if host:
        return f"API · {host}", []
    return "API Key 模式", []


def _normalize_api_model_ids(raw_ids: list[str], current_model: str) -> list[str]:
    deduped: list[str] = []
    seen: set[str] = set()
    for raw in raw_ids:
        mid = str(raw or "").strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        deduped.append(mid)

    filtered = [
        mid
        for mid in deduped
        if not any(tok in mid.lower() for tok in _NON_CHAT_MODEL_TOKENS)
    ]
    result = filtered if filtered else deduped
    cur = (current_model or "").strip()
    if cur and cur not in result:
        result.insert(0, cur)
    return result[:120]


class RegisterBody(BaseModel):
    username: str = Field(min_length=2, max_length=32)
    password: str = Field(min_length=6, max_length=128)
    student_id: str = Field(default="", max_length=32)
    email: str = Field(default="", max_length=120)


class LoginBody(BaseModel):
    username: str
    password: str


class CreateSessionBody(BaseModel):
    course_name: str = ""
    discipline: DisciplineType = ""
    discipline_confirmed: bool = False
    scenario: Literal["term_paper", "lab_report", "course_design", "polish_and_defense"] | None = None


class DisciplineBody(BaseModel):
    discipline: DisciplineType
    course_name: str | None = None
    confirmed: bool = True


class ScenarioBody(BaseModel):
    scenario: ScenarioType | None = None


class OnboardingBody(BaseModel):
    completed: bool = True


class CitationStyleBody(BaseModel):
    citation_style: CitationStyle


class RenameSessionBody(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class ChatBody(BaseModel):
    message: str = Field(min_length=1, max_length=20_000)
    reasoning_effort: Literal["off", "low", "medium", "high"] | None = None


class ApprovalBody(BaseModel):
    # For tool_approve
    decision: Literal["approve", "approve_session", "reject"] | None = None
    feedback: str = ""
    # For confirm_step
    confirmed: bool | None = None
    selected_option: str = ""
    user_comment: str = ""


class ModeBody(BaseModel):
    mode: ApprovalMode


class ModelSettingsBody(BaseModel):
    llm_provider: Literal["api", "codex_cli", "antigravity_cli", "doubao_cli"] | None = None
    cli_model: str | None = Field(default=None, max_length=128)
    llm_api_key: str | None = Field(default=None, max_length=512)
    clear_llm_api_key: bool = False
    llm_base_url: str | None = Field(default=None, max_length=512)
    llm_model: str | None = Field(default=None, max_length=128)
    llm_temperature: float | None = Field(default=None, ge=0.0, le=1.5)
    web_search_provider: Literal["", "tavily", "bocha"] | None = None
    web_search_api_key: str | None = Field(default=None, max_length=512)
    clear_web_search_api_key: bool = False
    academic_contact_email: str | None = Field(default=None, max_length=128)


class TestConnectionBody(BaseModel):
    llm_provider: Literal["api", "codex_cli", "antigravity_cli", "doubao_cli"] | None = None
    cli_model: str | None = Field(default=None, max_length=128)
    llm_api_key: str | None = Field(default=None, max_length=512)
    llm_base_url: str | None = Field(default=None, max_length=512)
    llm_model: str | None = Field(default=None, max_length=128)


class TextbookSearchBody(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    publisher: str = Field(default="", max_length=160)
    author: str = Field(default="", max_length=160)
    limit: int = Field(default=6, ge=1, le=12)


class TextbookImportBody(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    authors: list[str] = Field(default_factory=list)
    publisher: str = Field(default="", max_length=200)
    year: int | None = None
    isbn: str = Field(default="", max_length=64)
    doi: str = Field(default="", max_length=160)
    ebook_status: str = Field(default="metadata_outline", max_length=40)
    pdf_url: str = Field(default="", max_length=1024)
    reader_url: str = Field(default="", max_length=1024)
    description: str = Field(default="", max_length=2400)
    toc: str = Field(default="", max_length=12000)
    subjects: list[str] = Field(default_factory=list)
    source: str = Field(default="", max_length=160)
    formatted_citation: str = Field(default="", max_length=600)


class BriefParseBody(BaseModel):
    file_paths: list[str] = Field(default_factory=list)
    raw_text: str = Field(default="", max_length=30_000)
    apply_to_state: bool = True
    overwrite_meta: bool = False


class BriefUpdateBody(BaseModel):
    assignment_brief: dict[str, Any] | None = None
    rubric_items: list[dict[str, Any]] | None = None
    confirmed_by_user: bool | None = None


class DraftSaveBody(BaseModel):
    title: str = Field(default="", max_length=300)
    content_md: str = Field(default="", max_length=150_000)
    status: Literal["drafting", "drafted", "revised", "approved"] = "revised"
    change_note: str = Field(default="手动编辑保存", max_length=300)
    restore_version: int | None = Field(default=None, ge=1)
    base_section_version: int | None = Field(default=None, ge=0)
    expected_state_revision: int | None = Field(default=None, ge=1)


class ReviewRunBody(BaseModel):
    section_id: str = Field(default="", max_length=120)
    source_markdown: str = Field(default="", max_length=180_000)
    replace_open: bool = True


class ReviewIssuePatchBody(BaseModel):
    status: Literal[
        "open",
        "proposed_fix",
        "pending_verification",
        "verified",
        "reopened",
        "accepted",
        "user_edited",
        "dismissed",
        "user_dismissed",
    ]
    decision_note: str = Field(default="", max_length=500)


class GuardrailWaiveBody(BaseModel):
    gate_id: str = Field(min_length=2, max_length=10)
    reason: str = Field(min_length=2, max_length=500)
    snapshot_id: str = Field(default="", max_length=64)


class DeliverBody(BaseModel):
    delivery_level: Literal["draft_preview", "for_review", "final_delivery"] = "final_delivery"
    target_format: Literal["docx", "tex", "pdf"] = "docx"
    output_path: str = Field(default="course_paper.docx", max_length=200)
    require_visual: bool = False


class CandidateCreateBody(BaseModel):
    section_id: str = Field(min_length=1, max_length=120)
    proposed_content_md: str = Field(min_length=1, max_length=150_000)
    linked_issue_ids: list[str] = Field(default_factory=list)
    change_note: str = Field(default="", max_length=300)


class CandidatePartialBody(BaseModel):
    accepted_block_indices: list[int] = Field(default_factory=list)


class LockBlockBody(BaseModel):
    section_id: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=20_000)
    reason: str = Field(default="", max_length=300)


class RunResumeBody(BaseModel):
    addendum: str = Field(default="", max_length=4000)


class MCPServerBody(BaseModel):
    server_id: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=80)
    transport: Literal["stdio", "http"] = "http"
    command: str = Field(default="", max_length=300)
    args: list[str] = Field(default_factory=list)
    url: str = Field(default="", max_length=500)
    headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True
    read_only_hint: bool = True


class AcademicProfileBody(BaseModel):
    major: str | None = Field(default=None, max_length=120)
    grade_level: str | None = Field(default=None, max_length=60)
    preferred_discipline: str | None = Field(default=None, max_length=40)
    default_citation_style: CitationStyle | None = None
    writing_style_notes: str | None = Field(default=None, max_length=600)
    school_template_notes: str | None = Field(default=None, max_length=600)
    memory_auto_collect: bool | None = None


class WritingMemoryCreateBody(BaseModel):
    pattern_summary: str = Field(min_length=1, max_length=160)
    discipline: Literal[
        "general",
        "engineering",
        "science",
        "econ_mgmt",
        "humanities",
        "medical_interdisciplinary",
    ] = "general"
    dimension: Literal[
        "logic",
        "evidence_refs",
        "narrative_deai",
        "format_consistency",
        "rubric_gap",
    ] = "logic"


class WritingMemoryPatchBody(BaseModel):
    pattern_summary: str | None = Field(default=None, max_length=160)
    discipline: Literal[
        "general",
        "engineering",
        "science",
        "econ_mgmt",
        "humanities",
        "medical_interdisciplinary",
    ] | None = None
    dimension: Literal[
        "logic",
        "evidence_refs",
        "narrative_deai",
        "format_consistency",
        "rubric_gap",
    ] | None = None
    status: Literal["active", "observing", "muted"] | None = None


def _sse_pack(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _sanitize_filename(name: str) -> str:
    base = Path(name).name.strip()
    cleaned = _SAFE_FILENAME_RE.sub("_", base)
    return cleaned or "uploaded_file"


_HIDDEN_ARTIFACT_NAMES: frozenset[str] = frozenset(
    {"cpw_plot_style.py", "AGENTS.md", "cpw_tool.cmd", "cpw_tool.sh"}
)
_HIDDEN_ARTIFACT_SUFFIXES: frozenset[str] = frozenset(
    {".pyc", ".pyo", ".tmp", ".bak", ".aux", ".log", ".out", ".toc", ".fls", ".fdb_latexmk"}
)


def _is_hidden_artifact(path: Path) -> bool:
    name = path.name
    if (
        not path.is_file()
        or name.startswith((".", "_"))
        or name in _HIDDEN_ARTIFACT_NAMES
        or path.suffix.lower() in _HIDDEN_ARTIFACT_SUFFIXES
    ):
        return True
    return False


def _list_session_artifacts(settings: Settings, session_id: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for kind, root in (("sandbox", settings.sandbox_dir / session_id), ("exports", settings.exports_dir / session_id)):
        if not root.is_dir():
            continue
        for p in sorted(root.iterdir()):
            if _is_hidden_artifact(p):
                continue
            items.append(
                {
                    "kind": kind,
                    "name": p.name,
                    "size": p.stat().st_size,
                    "is_image": p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".svg"},
                    "url": f"/api/sessions/{session_id}/artifacts/{kind}/{p.name}",
                }
            )
    return items


def _serialize_chat_messages(raw_messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert stored OpenAI history into clean UI timeline entries."""
    out: list[dict[str, Any]] = []
    for idx, m in enumerate(raw_messages):
        role = m.get("role")
        content = m.get("content") or ""
        if role == "user":
            out.append({"id": f"m_{idx}", "role": "user", "content": content})
        elif role == "assistant" and content:
            out.append({"id": f"m_{idx}", "role": "assistant", "content": content})
    return out


def create_app(
    settings: Settings | None = None,
    *,
    llm_client_factory: Any | None = None,
    cli_runner_factory: Any | None = None,
    cli_status_detector: Any | None = None,
    cli_quota_fetcher: Any | None = None,
    api_models_fetcher: Any | None = None,
) -> FastAPI:
    cfg = settings or Settings.from_env()
    cfg.ensure_dirs()

    auth_store = AuthStore(cfg.db_path)
    session_store = SQLiteSessionStore(cfg.db_path)
    from course_paper_writer.candidate_revision import CandidateRevisionStore
    from course_paper_writer.dependency_graph import DependencyGraphStore
    from course_paper_writer.evidence_store import EvidenceStore
    from course_paper_writer.guardrails import WaiverStore, evaluate_guardrails, run_four_step_delivery
    from course_paper_writer.mcp_client import MCPClientManager, MCPServerConfig
    from course_paper_writer.orchestrator import AgentOrchestrator
    from course_paper_writer.profile_store import ProfileStore
    from course_paper_writer.session_runtime import SessionFileService, SessionRuntimeStore, StateConflictError
    from course_paper_writer.telemetry import TelemetryStore
    from course_paper_writer.tools.session_rag import SessionRAGIndex

    profile_store = ProfileStore(cfg.db_path)
    runtime_store = SessionRuntimeStore(cfg.db_path)
    evidence_store = EvidenceStore(cfg.db_path)
    waiver_store = WaiverStore(cfg.db_path)
    telemetry_store = TelemetryStore(cfg.db_path)
    rag_index = SessionRAGIndex(cfg.db_path)
    dep_graph = DependencyGraphStore(cfg.db_path)
    candidate_store = CandidateRevisionStore(cfg.db_path)
    orchestrator = AgentOrchestrator(cfg.db_path)
    mcp_manager = MCPClientManager(cfg)

    def _on_api_file_registered(record: dict[str, Any]) -> None:
        if record.get("changed"):
            sid = str(record.get("session_id") or "")
            fpath = Path(str(record.get("file_path") or ""))
            if sid and fpath.is_file():
                rag_index.index_file(sid, fpath, force=True)
                evidence_store.mark_source_stale(sid, fpath.name)
                dep_graph.propagate_change(
                    session_id=sid,
                    upstream_id=f"file:{fpath.name}",
                    new_hash=str(record.get("sha256") or ""),
                    reason=f"上传文件 `{fpath.name}` 已更新至 v{record.get('version', 1)}",
                )

    file_service = SessionFileService(
        db_path=cfg.db_path,
        uploads_dir=cfg.uploads_dir,
        on_file_registered=_on_api_file_registered,
    )
    approvals = ApprovalRegistry(db_path=cfg.db_path)
    # Recover any interrupted in-flight runs cleanly on startup
    runtime_store.recover_crashed_runs()
    session_policies: dict[str, ApprovalPolicy] = {}
    api_models_cache: dict[str, tuple[float, list[dict[str, Any]], str, str]] = {}
    cli_models_cache: dict[str, tuple[float, list[dict[str, Any]], str]] = {}

    def get_policy(session_id: str) -> ApprovalPolicy:
        if session_id not in session_policies:
            session_policies[session_id] = ApprovalPolicy(mode="confirm")
        return session_policies[session_id]

    def resolve_user_cfg(user: UserRecord) -> tuple[Settings, UserModelSettings]:
        u_cfg = auth_store.get_user_settings(user.user_id)
        if not (cfg.allow_user_api_keys or cfg.desktop_mode):
            return cfg, UserModelSettings()
        resolved_provider = (u_cfg.llm_provider or cfg.llm_provider or "api") if cfg.desktop_mode else "api"
        if resolved_provider not in {"api", "codex_cli", "antigravity_cli", "doubao_cli"}:
            resolved_provider = "api"
        effective = replace(
            cfg,
            llm_provider=resolved_provider,
            cli_model=(u_cfg.cli_model or cfg.cli_model) if cfg.desktop_mode else "",
            llm_api_key=u_cfg.llm_api_key or cfg.llm_api_key,
            llm_base_url=u_cfg.llm_base_url or cfg.llm_base_url,
            llm_model=u_cfg.llm_model or cfg.llm_model,
            llm_temperature=u_cfg.llm_temperature if u_cfg.llm_temperature is not None else cfg.llm_temperature,
            web_search_provider=u_cfg.web_search_provider or cfg.web_search_provider,
            web_search_api_key=u_cfg.web_search_api_key or cfg.web_search_api_key,
            academic_contact_email=u_cfg.academic_contact_email or cfg.academic_contact_email,
        )
        return effective, u_cfg

    def build_agent(session_id: str, *, effective_cfg: Settings) -> CourseworkAgent:
        policy = get_policy(session_id)
        client = llm_client_factory() if llm_client_factory is not None else None
        cli_runner = cli_runner_factory(effective_cfg) if cli_runner_factory is not None else None
        return CourseworkAgent(
            settings=effective_cfg,
            client=client,
            approval_policy=policy,
            cli_runner=cli_runner,
        )

    async def get_current_user(
        authorization: str | None = Header(default=None),
        token: str | None = Query(default=None),
    ) -> UserRecord:
        raw_token = ""
        if authorization and authorization.lower().startswith("bearer "):
            raw_token = authorization[7:].strip()
        elif token:
            raw_token = token.strip()
        if not raw_token:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录。")
        try:
            payload = decode_jwt(raw_token, cfg.jwt_secret)
        except AuthError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
        user = auth_store.get_user(str(payload.get("sub", "")))
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号不存在或已失效。")
        return user

    app = FastAPI(title="Course Paper Writer API", version="0.2.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "has_llm_key": bool(cfg.llm_api_key),
            "llm_model": cfg.llm_model,
            "sandbox_backend": cfg.sandbox_backend,
            "desktop_mode": cfg.desktop_mode,
            "allow_user_api_keys": cfg.allow_user_api_keys or cfg.desktop_mode,
            "cli_backends_enabled": cfg.desktop_mode,
        }

    # === Auth ===
    @app.post("/api/auth/register")
    async def register(body: RegisterBody) -> dict[str, Any]:
        try:
            user = auth_store.register_user(
                username=body.username,
                password=body.password,
                student_id=body.student_id,
                email=body.email,
            )
        except AuthError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        jwt_token = create_jwt({"sub": user.user_id, "username": user.username}, cfg.jwt_secret, cfg.jwt_expire_hours)
        return {
            "token": jwt_token,
            "user": user.to_public_dict(),
        }

    @app.post("/api/auth/login")
    async def login(body: LoginBody) -> dict[str, Any]:
        try:
            user = auth_store.authenticate(body.username, body.password)
        except AuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        jwt_token = create_jwt({"sub": user.user_id, "username": user.username}, cfg.jwt_secret, cfg.jwt_expire_hours)
        return {
            "token": jwt_token,
            "user": user.to_public_dict(),
        }

    @app.post("/api/auth/desktop")
    async def desktop_login() -> dict[str, Any]:
        if not cfg.desktop_mode:
            raise HTTPException(status_code=403, detail="仅本地桌面客户端支持自动登录。")
        user = auth_store.get_or_create_desktop_user()
        jwt_token = create_jwt({"sub": user.user_id, "username": user.username}, cfg.jwt_secret, cfg.jwt_expire_hours)
        return {
            "token": jwt_token,
            "user": user.to_public_dict(),
        }

    @app.post("/api/auth/guest")
    async def guest_login() -> dict[str, Any]:
        user = (
            auth_store.get_or_create_desktop_user()
            if cfg.desktop_mode
            else auth_store.create_guest_user()
        )
        jwt_token = create_jwt({"sub": user.user_id, "username": user.username}, cfg.jwt_secret, cfg.jwt_expire_hours)
        return {
            "token": jwt_token,
            "user": user.to_public_dict(),
        }

    @app.get("/api/auth/me")
    async def auth_me(user: UserRecord = Depends(get_current_user)) -> dict[str, Any]:
        return {
            "user": user.to_public_dict(),
        }

    # === User Model Settings (Desktop & BYOK) ===
    def _serialize_settings(effective: Settings, u_cfg: UserModelSettings) -> dict[str, Any]:
        is_cli_mode = cfg.desktop_mode and effective.llm_provider in CLI_PROVIDER_IDS
        return {
            "allow_edit": cfg.allow_user_api_keys or cfg.desktop_mode,
            "cli_backends_enabled": cfg.desktop_mode,
            "llm_provider": effective.llm_provider if cfg.desktop_mode else "api",
            "cli_model": effective.cli_model if cfg.desktop_mode else "",
            "llm_base_url": effective.llm_base_url,
            "llm_model": effective.llm_model,
            "llm_temperature": effective.llm_temperature,
            "has_user_api_key": bool(u_cfg.llm_api_key),
            "has_server_api_key": bool(cfg.llm_api_key),
            "has_effective_api_key": bool(effective.llm_api_key),
            "has_effective_backend": True if is_cli_mode else bool(effective.llm_api_key),
            "llm_api_key_masked": mask_secret(u_cfg.llm_api_key),
            "web_search_provider": effective.web_search_provider,
            "has_web_search_key": bool(effective.web_search_api_key),
            "web_search_api_key_masked": mask_secret(u_cfg.web_search_api_key),
            "academic_contact_email": effective.academic_contact_email,
        }

    @app.get("/api/cli/status")
    async def get_cli_status(user: UserRecord = Depends(get_current_user)) -> dict[str, Any]:
        if not cfg.desktop_mode:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="本地官方 CLI 模式仅在单机桌面客户端开放，多人 Web 服务已禁用。",
            )
        detector = cli_status_detector or detect_all_cli_providers
        statuses = await detector()
        return {
            "desktop_mode": True,
            "providers": {
                k: (v.to_dict() if hasattr(v, "to_dict") else v)
                for k, v in statuses.items()
            },
        }

    @app.get("/api/cli/quota")
    async def get_cli_quota(
        refresh: bool = Query(default=False),
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not cfg.desktop_mode:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="本地官方 CLI 额度查询仅在单机桌面客户端开放，多人 Web 服务已禁用。",
            )
        if cli_quota_fetcher is not None:
            raw_res = await cli_quota_fetcher(force_refresh=refresh)
            if isinstance(raw_res, tuple) and len(raw_res) == 2:
                quotas, cached = raw_res
            else:
                quotas, cached = raw_res, False
        else:
            quotas, cached = await fetch_all_cli_quotas(force_refresh=refresh)
        return {
            "desktop_mode": True,
            "cached": bool(cached),
            "providers": {
                k: (v.to_dict() if hasattr(v, "to_dict") else v)
                for k, v in quotas.items()
            },
        }

    @app.get("/api/models")
    async def list_available_models(
        refresh: bool = Query(default=False),
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        effective, _ = resolve_user_cfg(user)
        provider = effective.llm_provider if cfg.desktop_mode else "api"

        if provider in CLI_PROVIDER_IDS:
            provider_labels = {
                "codex_cli": "OpenAI Codex CLI",
                "antigravity_cli": "Google Antigravity CLI",
                "doubao_cli": "豆包 CLI",
            }
            provider_label = provider_labels.get(provider, provider)
            cached_entry = cli_models_cache.get(provider)
            now_mono = time.monotonic()
            if (
                not refresh
                and cli_status_detector is None
                and cached_entry is not None
                and (now_mono - cached_entry[0]) < 60.0
            ):
                models_list, note = cached_entry[1], cached_entry[2]
                return {
                    "provider": provider,
                    "provider_label": provider_label,
                    "current_model": effective.cli_model,
                    "source": "cli",
                    "allow_custom": True,
                    "cached": True,
                    "models": models_list,
                    "note": note,
                }

            if cli_status_detector is not None:
                all_st = await cli_status_detector()
                st_raw = all_st.get(provider)
                st = st_raw.to_dict() if hasattr(st_raw, "to_dict") else (st_raw or {})
            else:
                if provider == "codex_cli":
                    st_obj = await detect_codex_status()
                elif provider == "doubao_cli":
                    st_obj = await detect_doubao_status()
                else:
                    st_obj = await detect_antigravity_status()
                st = st_obj.to_dict()

            raw_models = st.get("models") or []
            models_list = [
                {
                    "id": str(m.get("id", "")).strip(),
                    "label": str(m.get("label") or m.get("id") or "").strip(),
                    "description": str(m.get("description") or "").strip(),
                    "is_default": bool(m.get("is_default", False)),
                }
                for m in raw_models
                if isinstance(m, dict) and str(m.get("id", "")).strip()
            ]
            note = ""
            if not models_list:
                note = (
                    st.get("status_detail")
                    if not st.get("ready")
                    else "沿用 CLI 默认模型，或手动输入模型名切换"
                ) or ""
            if cli_status_detector is None:
                cli_models_cache[provider] = (now_mono, models_list, note)
            return {
                "provider": provider,
                "provider_label": provider_label,
                "current_model": effective.cli_model,
                "source": "cli",
                "allow_custom": True,
                "cached": False,
                "models": models_list,
                "note": note,
            }

        provider_label, preset_models = _resolve_api_provider_info(effective.llm_base_url)
        if not effective.llm_api_key:
            return {
                "provider": "api",
                "provider_label": provider_label,
                "current_model": effective.llm_model,
                "source": "none",
                "allow_custom": True,
                "cached": False,
                "models": [],
                "note": "尚未配置 API Key",
            }

        key_hash = hashlib.sha256(effective.llm_api_key.encode("utf-8")).hexdigest()[:16]
        cache_key = f"{effective.llm_base_url.strip()}|{key_hash}"
        now_mono = time.monotonic()
        cached_api = api_models_cache.get(cache_key)
        if (
            not refresh
            and api_models_fetcher is None
            and cached_api is not None
            and (now_mono - cached_api[0]) < 120.0
        ):
            models_list, source, note = cached_api[1], cached_api[2], cached_api[3]
            if effective.llm_model and not any(m["id"] == effective.llm_model for m in models_list):
                models_list = [
                    {"id": effective.llm_model, "label": effective.llm_model, "description": "", "is_default": False},
                    *models_list,
                ]
            return {
                "provider": "api",
                "provider_label": provider_label,
                "current_model": effective.llm_model,
                "source": source,
                "allow_custom": True,
                "cached": True,
                "models": models_list,
                "note": note,
            }

        fetched_ids: list[str] = []
        fetch_error = ""
        try:
            if api_models_fetcher is not None:
                fetched_ids = list(await api_models_fetcher(effective))
            else:
                import httpx
                from openai import AsyncOpenAI

                url_lower = effective.llm_base_url.lower()
                is_local = "://127.0.0.1" in url_lower or "://localhost" in url_lower
                http_client = httpx.AsyncClient(trust_env=False, timeout=10.0) if is_local else None
                client = AsyncOpenAI(
                    api_key=effective.llm_api_key,
                    base_url=effective.llm_base_url,
                    timeout=10.0,
                    http_client=http_client,
                )
                try:
                    page = await client.models.list()
                    fetched_ids = [str(getattr(item, "id", "") or "").strip() for item in (page.data or [])]
                finally:
                    if http_client is not None:
                        await http_client.aclose()
        except Exception as exc:
            fetch_error = str(exc)[:140]

        if fetched_ids:
            normalized = _normalize_api_model_ids(fetched_ids, effective.llm_model)
            models_list = [
                {"id": mid, "label": mid, "description": "", "is_default": False}
                for mid in normalized
            ]
            source = "api"
            note = ""
        else:
            fallback_ids = _normalize_api_model_ids(preset_models, effective.llm_model)
            models_list = [
                {"id": mid, "label": mid, "description": "", "is_default": False}
                for mid in fallback_ids
            ]
            source = "preset"
            note = (
                "未能从当前接口拉取模型列表，已展示常用预设（可直接输入任意模型名切换）"
                if fetch_error
                else "当前接口未返回模型列表，可直接输入模型名切换"
            )

        if api_models_fetcher is None:
            api_models_cache[cache_key] = (now_mono, models_list, source, note)

        return {
            "provider": "api",
            "provider_label": provider_label,
            "current_model": effective.llm_model,
            "source": source,
            "allow_custom": True,
            "cached": False,
            "models": models_list,
            "note": note,
        }

    @app.get("/api/settings")
    async def get_settings(user: UserRecord = Depends(get_current_user)) -> dict[str, Any]:
        effective, u_cfg = resolve_user_cfg(user)
        return _serialize_settings(effective, u_cfg)

    @app.put("/api/settings")
    async def update_settings(
        body: ModelSettingsBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not (cfg.allow_user_api_keys or cfg.desktop_mode):
            raise HTTPException(status_code=403, detail="当前服务器不允许自定义模型配置。")
        if body.llm_provider in CLI_PROVIDER_IDS and not cfg.desktop_mode:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="本地官方 CLI 模式仅限本地桌面端个人使用，Web 服务不允许启用。",
            )
        if body.llm_base_url is not None:
            url_clean = body.llm_base_url.strip()
            if url_clean and not url_clean.startswith(("http://", "https://")):
                raise HTTPException(status_code=400, detail="Base URL 必须以 http:// 或 https:// 开头。")
        auth_store.save_user_settings(
            user.user_id,
            llm_provider=body.llm_provider if cfg.desktop_mode else "api",
            cli_model=body.cli_model if cfg.desktop_mode else None,
            llm_api_key=body.llm_api_key,
            clear_llm_api_key=body.clear_llm_api_key,
            llm_base_url=body.llm_base_url,
            llm_model=body.llm_model,
            llm_temperature=body.llm_temperature,
            web_search_provider=body.web_search_provider,
            web_search_api_key=body.web_search_api_key,
            clear_web_search_api_key=body.clear_web_search_api_key,
            academic_contact_email=body.academic_contact_email,
        )
        effective, u_cfg = resolve_user_cfg(user)
        return _serialize_settings(effective, u_cfg)

    @app.post("/api/settings/test")
    async def test_settings_connection(
        body: TestConnectionBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not (cfg.allow_user_api_keys or cfg.desktop_mode):
            raise HTTPException(status_code=403, detail="当前服务器不允许测试自定义模型配置。")
        effective, _ = resolve_user_cfg(user)
        target_provider = body.llm_provider or effective.llm_provider

        if target_provider in CLI_PROVIDER_IDS:
            if not cfg.desktop_mode:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="本地官方 CLI 模式仅在桌面客户端开放。",
                )
            if cli_status_detector is not None:
                all_st = await cli_status_detector()
                st_raw = all_st.get(target_provider)
                st = st_raw.to_dict() if hasattr(st_raw, "to_dict") else (st_raw or {})
            else:
                if target_provider == "codex_cli":
                    st_obj = await detect_codex_status()
                elif target_provider == "doubao_cli":
                    st_obj = await detect_doubao_status()
                else:
                    st_obj = await detect_antigravity_status()
                st = st_obj.to_dict()

            if not st.get("installed"):
                return {"ok": False, "message": st.get("status_detail") or "未检测到官方 CLI，请先安装。"}
            if not st.get("logged_in"):
                return {"ok": False, "message": st.get("status_detail") or "CLI 尚未登录，请先在终端完成官方登录。"}
            requested_model = (body.cli_model if body.cli_model is not None else effective.cli_model).strip()
            avail_models = st.get("models") or []
            if target_provider in {"antigravity_cli", "doubao_cli"} and requested_model and avail_models:
                valid_ids = {m["id"] for m in avail_models if isinstance(m, dict) and m.get("id")}
                valid_labels = {m["label"] for m in avail_models if isinstance(m, dict) and m.get("label")}
                allowed_vals = valid_ids | (valid_labels if target_provider == "doubao_cli" else set())
                if allowed_vals and requested_model not in allowed_vals:
                    sample = ", ".join(sorted(valid_ids)[:5])
                    cli_name = "豆包 CLI" if target_provider == "doubao_cli" else "Antigravity"
                    return {
                        "ok": False,
                        "message": f"模型 `{requested_model}` 不在当前 {cli_name} 账号可用列表中（示例：{sample}）。",
                    }
            ver = f"（{st.get('version')}）" if st.get("version") else ""
            model_note = f"，指定模型 `{requested_model}`" if requested_model else "，使用 CLI 默认模型"
            return {
                "ok": True,
                "message": f"{st.get('display_name', target_provider)}{ver} 检测通过：{st.get('status_detail', '已就绪')}{model_note}。",
            }

        api_key = (body.llm_api_key or "").strip() or effective.llm_api_key
        base_url = (body.llm_base_url or "").strip() or effective.llm_base_url
        model = (body.llm_model or "").strip() or effective.llm_model
        if not api_key:
            return {"ok": False, "message": "请先填写 API Key。"}
        if not base_url.startswith(("http://", "https://")):
            return {"ok": False, "message": "Base URL 格式不正确，需以 http:// 或 https:// 开头。"}
        try:
            import httpx
            from openai import AsyncOpenAI

            url_lower = base_url.lower()
            is_local = "://127.0.0.1" in url_lower or "://localhost" in url_lower
            http_client = httpx.AsyncClient(trust_env=False, timeout=15.0) if is_local else None
            client = AsyncOpenAI(
                api_key=api_key,
                base_url=base_url,
                timeout=15.0,
                http_client=http_client,
            )
            try:
                resp = await client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": "Reply with OK"}],
                    max_tokens=16,
                )
            except Exception as first_exc:
                if "max_tokens" in str(first_exc).lower():
                    resp = await client.chat.completions.create(
                        model=model,
                        messages=[{"role": "user", "content": "Reply with OK"}],
                    )
                else:
                    raise
            finally:
                if http_client is not None:
                    await http_client.aclose()
            text = (resp.choices[0].message.content or "").strip() if resp.choices else ""
            return {"ok": True, "message": f"连接成功！模型 `{model}` 响应正常（{text or 'OK'}）。"}
        except Exception as exc:
            return {"ok": False, "message": f"连接失败：{exc}"}

    # === Student Academic Profile & Traceable Writing Memories ===
    @app.get("/api/profile")
    async def get_academic_profile(user: UserRecord = Depends(get_current_user)) -> dict[str, Any]:
        return {
            "profile": profile_store.get_profile(user.user_id),
            "memories": profile_store.list_memories(user.user_id),
        }

    @app.put("/api/profile")
    async def update_academic_profile(
        body: AcademicProfileBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        updated = profile_store.save_profile(
            user.user_id,
            major=body.major,
            grade_level=body.grade_level,
            preferred_discipline=body.preferred_discipline,
            default_citation_style=body.default_citation_style,
            writing_style_notes=body.writing_style_notes,
            school_template_notes=body.school_template_notes,
            memory_auto_collect=body.memory_auto_collect,
        )
        return {
            "ok": True,
            "profile": updated,
            "memories": profile_store.list_memories(user.user_id),
        }

    @app.post("/api/profile/memories")
    async def create_writing_memory(
        body: WritingMemoryCreateBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        try:
            mem = profile_store.create_manual_memory(
                user.user_id,
                pattern_summary=body.pattern_summary,
                discipline=body.discipline,
                dimension=body.dimension,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "ok": True,
            "memory": mem,
            "memories": profile_store.list_memories(user.user_id),
        }

    @app.patch("/api/profile/memories/{memory_id}")
    async def patch_writing_memory(
        memory_id: str,
        body: WritingMemoryPatchBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        updated = profile_store.update_memory(
            user.user_id,
            memory_id,
            pattern_summary=body.pattern_summary,
            discipline=body.discipline,
            dimension=body.dimension,
            status=body.status,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="未找到该易错点记录或无权修改。")
        return {
            "ok": True,
            "memory": updated,
            "memories": profile_store.list_memories(user.user_id),
        }

    @app.delete("/api/profile/memories/{memory_id}")
    async def delete_writing_memory(
        memory_id: str,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        deleted = profile_store.delete_memory(user.user_id, memory_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="未找到该易错点记录或无权删除。")
        return {
            "ok": True,
            "memories": profile_store.list_memories(user.user_id),
        }

    # === Sessions ===
    @app.get("/api/sessions")
    async def list_sessions(user: UserRecord = Depends(get_current_user)) -> dict[str, Any]:
        return {"sessions": session_store.list_sessions(limit=40, user_id=user.user_id)}

    @app.post("/api/sessions")
    async def create_session(
        body: CreateSessionBody | None = None,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.get_or_create_state(user_id=user.user_id)
        prof = profile_store.get_profile(user.user_id)
        dirty = False
        if prof.get("has_custom_profile"):
            if prof.get("major") and not state.project_meta.major:
                state.project_meta.major = str(prof["major"])
                dirty = True
            pref_cit = str(prof.get("default_citation_style") or "")
            if pref_cit in ("gbt7714", "apa", "ieee") and state.project_meta.citation_style != pref_cit:
                state.project_meta.citation_style = pref_cit  # type: ignore[assignment]
                dirty = True
            pref_disc = str(prof.get("preferred_discipline") or "")
            if pref_disc and not (body and body.discipline):
                state.project_meta.discipline = pref_disc  # type: ignore[assignment]
                state.project_meta.discipline_confirmed = False
                dirty = True
        if body:
            if body.course_name:
                state.project_meta.course_name = body.course_name.strip()
                dirty = True
            if body.discipline:
                state.project_meta.discipline = body.discipline
                # Fix D5(1): never force discipline_confirmed=True when caller sent False
                state.project_meta.discipline_confirmed = bool(body.discipline_confirmed)
                if state.project_meta.discipline_confirmed:
                    state.project_meta.discipline_confirmed_by = "user"
                dirty = True
            if body.scenario:
                state.mark_skill_loaded(body.scenario)
                dirty = True
        if dirty:
            session_store.save_state(state, user_id=user.user_id)
        policy = get_policy(state.session_id)
        return {
            "session_id": state.session_id,
            "state": state.model_dump(),
            "approval_mode": policy.mode,
        }

    @app.get("/api/sessions/{session_id}")
    async def get_session(session_id: str, user: UserRecord = Depends(get_current_user)) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        upload_dir = cfg.uploads_dir / session_id
        files = [
            {"name": p.name, "size": p.stat().st_size}
            for p in (sorted(upload_dir.iterdir()) if upload_dir.is_dir() else [])
            if p.is_file()
        ]
        return {
            "state": state.model_dump(),
            "messages": _serialize_chat_messages(session_store.load_messages(session_id)),
            "files": files,
            "artifacts": _list_session_artifacts(cfg, session_id),
            "approval_mode": get_policy(session_id).mode,
        }

    @app.delete("/api/sessions/{session_id}")
    async def delete_session(session_id: str, user: UserRecord = Depends(get_current_user)) -> dict[str, Any]:
        deleted = session_store.delete_session(session_id, user_id=user.user_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="会话不存在或无权删除。")
        approvals.cancel_session(session_id)
        runtime_store.delete_session_runtime(session_id)
        evidence_store.delete_session_evidence(session_id)
        rag_index.delete_session_index(session_id)
        dep_graph.delete_session_graph(session_id)
        candidate_store.delete_session_candidates(session_id)
        telemetry_store.delete_session_traces(session_id)
        session_policies.pop(session_id, None)
        for root in (cfg.uploads_dir, cfg.sandbox_dir, cfg.exports_dir):
            target = root / session_id
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
        return {"ok": True}

    @app.patch("/api/sessions/{session_id}/mode")
    async def update_mode(
        session_id: str,
        body: ModeBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        policy = get_policy(session_id)
        policy.set_mode(body.mode)
        return {"ok": True, "approval_mode": policy.mode}

    @app.patch("/api/sessions/{session_id}/discipline")
    async def update_discipline(
        session_id: str,
        body: DisciplineBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        state.project_meta.discipline = body.discipline
        state.project_meta.discipline_confirmed = bool(body.discipline and body.confirmed)
        state.project_meta.discipline_confirmed_by = "user" if state.project_meta.discipline_confirmed else ""
        if body.course_name is not None:
            state.project_meta.course_name = body.course_name.strip()
        session_store.save_state(state, user_id=user.user_id)
        return {"ok": True, "state": state.model_dump()}

    @app.patch("/api/sessions/{session_id}/scenario")
    async def update_scenario(
        session_id: str,
        body: ScenarioBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        state.loaded_skills = [sk for sk in state.loaded_skills if sk not in PRIMARY_SCENARIOS]
        state.scenario = body.scenario
        if body.scenario:
            state.loaded_skills.insert(0, body.scenario)
        session_store.save_state(state, user_id=user.user_id)
        return {"ok": True, "state": state.model_dump()}

    @app.patch("/api/sessions/{session_id}/onboarding")
    async def update_onboarding(
        session_id: str,
        body: OnboardingBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        state.project_meta.onboarding_completed = bool(body.completed)
        session_store.save_state(state, user_id=user.user_id)
        return {"ok": True, "state": state.model_dump()}

    @app.patch("/api/sessions/{session_id}/citation-style")
    async def update_citation_style(
        session_id: str,
        body: CitationStyleBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        state.project_meta.citation_style = body.citation_style
        session_store.save_state(state, user_id=user.user_id)
        return {"ok": True, "state": state.model_dump()}

    @app.patch("/api/sessions/{session_id}/title")
    async def rename_session(
        session_id: str,
        body: RenameSessionBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        cleaned = body.title.strip()
        if not cleaned:
            raise HTTPException(status_code=422, detail="任务名称不能为空。")
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        state.project_meta.title = cleaned
        session_store.save_state(state, user_id=user.user_id)
        return {"ok": True, "state": state.model_dump()}

    @app.post("/api/sessions/{session_id}/brief/parse")
    async def parse_session_brief(
        session_id: str,
        body: BriefParseBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        from course_paper_writer.tools.brief_parser import apply_parsed_brief_to_state, parse_assignment_brief

        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        effective_cfg, _ = resolve_user_cfg(user)
        allowed_roots = [
            cfg.uploads_dir / session_id,
            cfg.sandbox_dir / session_id,
            cfg.exports_dir / session_id,
        ]
        res = await parse_assignment_brief(
            file_paths=body.file_paths,
            raw_text=body.raw_text,
            allowed_roots=allowed_roots,
            settings=effective_cfg,
        )
        if res.get("ok") and body.apply_to_state:
            apply_parsed_brief_to_state(state, res, overwrite_meta=body.overwrite_meta)
            session_store.save_state(state, user_id=user.user_id)
        return {
            **res,
            "state": state.model_dump(),
        }

    @app.put("/api/sessions/{session_id}/brief")
    async def update_session_brief(
        session_id: str,
        body: BriefUpdateBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")

        try:
            if body.assignment_brief is not None:
                base_brief = state.assignment_brief.model_dump() if state.assignment_brief else {}
                for k, v in body.assignment_brief.items():
                    if v is None:
                        continue
                    if k == "format_constraints" and isinstance(v, dict):
                        fc_base = dict(base_brief.get("format_constraints") or {})
                        fc_base.update(v)
                        base_brief["format_constraints"] = fc_base
                    else:
                        base_brief[k] = v
                state.assignment_brief = AssignmentBrief.model_validate(base_brief)
                fc = state.assignment_brief.format_constraints
                if (fc.min_words or fc.max_words) and state.project_meta.target_word_count is None:
                    wc_val = fc.min_words or fc.max_words
                    if wc_val and wc_val >= 100:
                        state.project_meta.target_word_count = wc_val

            if body.confirmed_by_user is not None:
                if state.assignment_brief is None:
                    state.assignment_brief = AssignmentBrief(confirmed_by_user=body.confirmed_by_user)
                else:
                    state.assignment_brief.confirmed_by_user = body.confirmed_by_user

            if body.rubric_items is not None:
                validated_rubrics: list[RubricItem] = []
                for idx, item in enumerate(body.rubric_items, start=1):
                    crit = str(item.get("criterion") or "").strip()
                    if not crit:
                        continue
                    row = dict(item)
                    if not str(row.get("rubric_id") or "").strip():
                        row["rubric_id"] = f"R{idx}"
                    validated_rubrics.append(RubricItem.model_validate(row))
                state.rubric_items = validated_rubrics

            state.sync_rubric_outline_links()
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"作业要求参数格式错误：{exc}") from exc

        session_store.save_state(state, user_id=user.user_id)
        return {"ok": True, "state": state.model_dump()}

    # === Section Drafts & Structured Review Loop ===
    @app.get("/api/sessions/{session_id}/drafts")
    async def list_session_drafts(
        session_id: str,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        drafts = session_store.list_latest_section_drafts(session_id)
        saved_ids = {d["section_id"] for d in drafts}
        missing = [
            {"section_id": s.section_id, "title": s.title, "target_words": s.target_words}
            for s in state.outline_sections
            if s.section_id not in saved_ids
        ]
        return {
            "ok": True,
            "drafts": drafts,
            "total_word_count": sum(int(d.get("word_count") or 0) for d in drafts),
            "section_count": len(drafts),
            "missing_outline_sections": missing,
        }

    @app.post("/api/sessions/{session_id}/drafts/assemble")
    async def assemble_session_drafts(
        session_id: str,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        from course_paper_writer.tools.exporter import run_export_preflight

        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        assembled = session_store.assemble_full_draft_markdown(session_id)
        md = str(assembled.get("markdown") or "")
        preflight = run_export_preflight(md, "docx", state=state) if md else []
        return {
            "ok": True,
            **assembled,
            "preflight_warnings": preflight,
        }

    @app.get("/api/sessions/{session_id}/drafts/{section_id}")
    async def get_session_draft_detail(
        session_id: str,
        section_id: str,
        version: int | None = Query(default=None, ge=1),
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        draft = session_store.get_section_draft(session_id, section_id, version=version)
        if draft is None:
            raise HTTPException(status_code=404, detail="未找到该章节的已保存草稿。")
        versions = session_store.list_section_draft_versions(session_id, section_id)
        return {
            "ok": True,
            "draft": draft,
            "versions": versions,
        }

    @app.put("/api/sessions/{session_id}/drafts/{section_id}")
    async def save_or_restore_session_draft(
        session_id: str,
        section_id: str,
        body: DraftSaveBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")

        content_md = body.content_md
        title = body.title.strip()
        note = body.change_note.strip() or "手动编辑保存"
        if body.restore_version is not None:
            target_ver = session_store.get_section_draft(session_id, section_id, version=body.restore_version)
            if target_ver is None:
                raise HTTPException(status_code=404, detail=f"历史版本 v{body.restore_version} 不存在。")
            content_md = str(target_ver["content_md"])
            if not title:
                title = str(target_ver["title"])
            note = f"从历史版本 v{body.restore_version} 恢复"

        if not content_md.strip():
            raise HTTPException(status_code=422, detail="草稿正文内容不能为空。")

        try:
            saved = session_store.save_section_draft(
                session_id,
                section_id=section_id,
                title=title,
                content_md=content_md,
                status=body.status,
                change_note=note,
                user_id=user.user_id,
                base_section_version=body.base_section_version,
                expected_state_revision=body.expected_state_revision,
            )
        except StateConflictError as conflict_exc:
            from fastapi.responses import JSONResponse

            return JSONResponse(status_code=409, content=conflict_exc.to_payload())  # type: ignore[return-value]
        except ValueError as ve:
            raise HTTPException(status_code=409, detail=str(ve)) from ve
        fresh_state = session_store.load_state(session_id, user_id=user.user_id) or state
        versions = session_store.list_section_draft_versions(session_id, section_id)
        latest_draft = session_store.get_section_draft(session_id, section_id)
        return {
            "ok": True,
            "saved": saved,
            "draft": latest_draft,
            "versions": versions,
            "state": fresh_state.model_dump(),
        }

    @app.post("/api/sessions/{session_id}/review/run")
    async def trigger_session_review(
        session_id: str,
        body: ReviewRunBody | None = None,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        from course_paper_writer.prompts import PromptManager
        from course_paper_writer.tools.isolated_reviewer import run_isolated_review

        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        effective_cfg, _ = resolve_user_cfg(user)
        req = body or ReviewRunBody()
        injected_client = llm_client_factory() if llm_client_factory is not None else None
        res = await run_isolated_review(
            state=state,
            store=session_store,
            prompts=PromptManager(effective_cfg),
            settings=effective_cfg,
            source_markdown=req.source_markdown,
            section_id=req.section_id,
            replace_open=req.replace_open,
            llm_client=injected_client,
        )
        session_store.save_state(state, user_id=user.user_id)
        return {
            **res,
            "state": state.model_dump(),
        }

    @app.patch("/api/sessions/{session_id}/review-issues/{issue_id}")
    async def patch_session_review_issue(
        session_id: str,
        issue_id: str,
        body: ReviewIssuePatchBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        from course_paper_writer.tools.isolated_reviewer import sync_audit_gates_from_issues

        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        updated = state.resolve_review_issue(
            issue_id,
            status=body.status,
            decision_note=body.decision_note,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail=f"未找到审校建议 `{issue_id}`。")
        sync_audit_gates_from_issues(state)
        session_store.save_state(state, user_id=user.user_id)
        recorded_mem = None
        if updated.status in ("accepted", "user_edited"):
            recorded_mem = profile_store.record_memory_from_review_decision(user.user_id, state, updated)
        return {
            "ok": True,
            "issue": updated.model_dump(),
            "recorded_memory": recorded_mem,
            "state": state.model_dump(),
        }

    # === File Uploads & Artifacts ===
    @app.post("/api/sessions/{session_id}/files")
    async def upload_file(
        session_id: str,
        file: UploadFile = File(...),
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        raw = await file.read()
        if len(raw) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="单个文件大小不能超过 15 MB。")
        safe_name = _sanitize_filename(file.filename or "document.txt")
        # Fix D5(2): register through unified SessionFileService (SHA-256 + blob + RAG index + stale graph)
        rec = file_service.register_bytes(
            session_id=session_id,
            filename=safe_name,
            data=raw,
            user_id=user.user_id,
            source="web_upload",
        )
        return {
            "ok": True,
            "name": safe_name,
            "size": len(raw),
            "sha256": rec["sha256"],
            "version": rec["version"],
            "changed": rec["changed"],
        }

    @app.post("/api/sessions/{session_id}/textbooks/search")
    async def search_session_textbooks(
        session_id: str,
        body: TextbookSearchBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        from course_paper_writer.tools.textbook_search import search_online_textbooks

        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        effective_cfg, _ = resolve_user_cfg(user)
        return await search_online_textbooks(
            title=body.title,
            publisher=body.publisher,
            author=body.author,
            limit=body.limit,
            citation_style=state.project_meta.citation_style,
            contact_email=effective_cfg.academic_contact_email,
            web_search_provider=effective_cfg.web_search_provider,
            web_search_api_key=effective_cfg.web_search_api_key,
        )

    @app.post("/api/sessions/{session_id}/textbooks/import")
    async def import_session_textbook(
        session_id: str,
        body: TextbookImportBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        from course_paper_writer.tools.textbook_search import import_textbook_to_session

        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        upload_dir = cfg.uploads_dir / session_id
        imported = await import_textbook_to_session(
            book=body.model_dump(),
            session_upload_dir=upload_dir,
            citation_style=state.project_meta.citation_style,
        )
        ref = state.add_reference(
            formatted_citation=imported.get("formatted_citation", ""),
            title=imported.get("title", ""),
            authors=imported.get("authors") or [],
            year=imported.get("year"),
            doi=imported.get("doi") or "",
            source="academic_search",
            verification_note="用户在线检索并导入的课程参考教材",
        )
        session_store.save_state(state, user_id=user.user_id)
        files = [
            {"name": p.name, "size": p.stat().st_size}
            for p in (sorted(upload_dir.iterdir()) if upload_dir.is_dir() else [])
            if p.is_file()
        ]
        return {
            **imported,
            "ref_index": ref.ref_index,
            "files": files,
            "state": state.model_dump(),
        }

    @app.get("/api/sessions/{session_id}/artifacts/{kind}/{filename}")
    async def download_artifact(
        session_id: str,
        kind: Literal["sandbox", "exports"],
        filename: str,
        user: UserRecord = Depends(get_current_user),
    ) -> FileResponse:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="无权下载该会话产物。")
        safe = Path(filename).name
        candidate_dirs = (
            [cfg.sandbox_dir / session_id, cfg.exports_dir / session_id, cfg.uploads_dir / session_id]
            if kind == "sandbox"
            else [cfg.exports_dir / session_id, cfg.sandbox_dir / session_id]
        )
        target: Path | None = None
        for base_dir in candidate_dirs:
            cand = (base_dir / safe).resolve()
            try:
                cand.relative_to(base_dir.resolve())
            except ValueError as exc:
                raise HTTPException(status_code=403, detail="非法文件路径。") from exc
            if cand.is_file():
                target = cand
                break
        if target is None:
            raise HTTPException(status_code=404, detail="产物文件不存在。")
        return FileResponse(path=str(target), filename=safe)

    # === Interactive Approvals ===
    @app.post("/api/approvals/{request_id}")
    async def resolve_approval(
        request_id: str,
        body: ApprovalBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        ok = approvals.resolve(request_id, user_id=user.user_id, payload=body.model_dump())
        if not ok:
            raise HTTPException(status_code=404, detail="审批请求不存在、已过期或无权操作。")
        return {"ok": True}

    # === Streaming Chat SSE ===
    @app.post("/api/sessions/{session_id}/chat")
    async def chat_stream(
        session_id: str,
        body: ChatBody,
        user: UserRecord = Depends(get_current_user),
    ) -> StreamingResponse:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        if not state.project_meta.onboarding_completed:
            state.project_meta.onboarding_completed = True
            session_store.save_state(state, user_id=user.user_id)

        effective_cfg, _ = resolve_user_cfg(user)
        if effective_cfg.llm_provider in CLI_PROVIDER_IDS:
            if not cfg.desktop_mode:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="本地官方 CLI 模式仅限桌面客户端使用。",
                )
        elif not effective_cfg.llm_api_key and llm_client_factory is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="尚未配置大模型 API Key，请先点击右上角「模型设置」填写你的 API Key 后再开始写作。",
            )
        agent = build_agent(session_id, effective_cfg=effective_cfg)
        agent.reasoning_effort = body.reasoning_effort

        queue: asyncio.Queue[str | None] = asyncio.Queue()

        async def on_token(piece: str) -> None:
            await queue.put(_sse_pack("token", {"text": piece}))

        async def on_tool_approve(name: str, args: dict[str, Any], export_exists: bool) -> ApprovalDecision:
            req = approvals.create(
                user_id=user.user_id,
                session_id=session_id,
                kind="tool_approve",
                tool_name=name,
                args=args,
            )
            await queue.put(
                _sse_pack(
                    "tool_approve_request",
                    {
                        "request_id": req.request_id,
                        "tool": name,
                        "args": args,
                        "export_exists": export_exists,
                    },
                )
            )
            try:
                payload = await approvals.wait(req)
            except asyncio.TimeoutError:
                return ApprovalDecision(decision="reject", feedback="审批等待超时，已自动跳过此步骤。")
            dec = payload.get("decision") or "reject"
            if dec not in {"approve", "approve_session", "reject"}:
                dec = "reject"
            mod = {"overwrite_confirmed": True} if (dec != "reject" and export_exists) else None
            return ApprovalDecision(
                decision=dec,
                feedback=str(payload.get("feedback") or ""),
                modified_args=mod,
            )

        async def on_confirm_step(
            step_title: str,
            summary: str,
            options: list[str],
            allow_custom: bool,
        ) -> dict[str, Any]:
            req = approvals.create(user_id=user.user_id, session_id=session_id, kind="confirm_step")
            await queue.put(
                _sse_pack(
                    "confirm_step_request",
                    {
                        "request_id": req.request_id,
                        "step_title": step_title,
                        "summary": summary,
                        "options": options,
                        "allow_custom_input": allow_custom,
                    },
                )
            )
            try:
                payload = await approvals.wait(req)
            except asyncio.TimeoutError:
                return {
                    "ok": True,
                    "confirmed": False,
                    "selected_option": "等待超时",
                    "user_comment": "用户暂未响应确认，请先暂停等待进一步指示。",
                }
            selected = str(payload.get("selected_option") or (options[0] if options else "确认继续"))
            comment = str(payload.get("user_comment") or "")
            confirmed = bool(payload.get("confirmed")) if payload.get("confirmed") is not None else (not comment)
            return {
                "ok": True,
                "confirmed": confirmed,
                "selected_option": selected,
                "user_comment": comment,
            }

        async def on_tool_start(name: str, args: dict[str, Any]) -> None:
            await queue.put(_sse_pack("tool_start", {"tool": name, "args": args}))

        async def on_tool_end(name: str, res: dict[str, Any]) -> None:
            await queue.put(_sse_pack("tool_end", {"tool": name, "result": res}))
            latest = session_store.load_state(session_id, user_id=user.user_id)
            if latest:
                await queue.put(
                    _sse_pack(
                        "state_update",
                        {
                            "state": latest.model_dump(),
                            "artifacts": _list_session_artifacts(cfg, session_id),
                        },
                    )
                )

        async def _runner() -> None:
            try:
                await queue.put(_sse_pack("meta", {"session_id": session_id}))
                turn = await agent.chat(
                    body.message,
                    session_id=session_id,
                    stream=True,
                    on_token=on_token,
                    on_tool_approve=on_tool_approve,
                    on_confirm_step=on_confirm_step,
                    on_tool_start=on_tool_start,
                    on_tool_end=on_tool_end,
                )
                await queue.put(
                    _sse_pack(
                        "done",
                        {
                            "reply": turn.reply,
                            "state": turn.state.model_dump(),
                            "artifacts": _list_session_artifacts(cfg, session_id),
                        },
                    )
                )
            except Exception as exc:
                await queue.put(_sse_pack("error", {"message": str(exc)}))
            finally:
                await queue.put(None)

        task = asyncio.create_task(_runner())

        async def _event_generator() -> AsyncIterator[str]:
            try:
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    yield item
            except asyncio.CancelledError:
                # Fix D5(3): on SSE disconnect/refresh, mark latest run paused gracefully instead of blind data loss
                latest_run = runtime_store.get_latest_run(session_id, user_id=user.user_id)
                if latest_run and latest_run.get("status") == "running":
                    runtime_store.update_run(
                        latest_run["run_id"],
                        status="paused",
                        pause_reason="前端连接中断或页面刷新，已完成进度已保留，可一键续跑。",
                    )
                raise
            finally:
                if not task.done():
                    # Give atomic step a brief grace window to flush state before cancelling
                    try:
                        await asyncio.wait_for(asyncio.shield(task), timeout=0.5)
                    except Exception:
                        task.cancel()

        return StreamingResponse(
            _event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    # === v2.2 Control, Evidence, Guardrails, Candidates, Plan, Traces & MCP Endpoints ===
    @app.get("/api/sessions/{session_id}/traces")
    async def get_session_traces(
        session_id: str,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        return telemetry_store.list_session_traces(session_id, user_id=user.user_id)

    @app.get("/api/sessions/{session_id}/evidences")
    async def get_session_evidences(
        session_id: str,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        return {
            "ok": True,
            "evidences": evidence_store.list_evidences(session_id),
            "claims": evidence_store.list_claims_with_links(session_id),
            "review_runs": evidence_store.list_review_runs(session_id),
            "delivery_runs": evidence_store.list_delivery_runs(session_id),
            "profiled_dataset_records": [r.model_dump() for r in state.profiled_dataset_records],
            "verified_references": [r.model_dump() for r in state.verified_references],
        }

    @app.get("/api/sessions/{session_id}/guardrails")
    async def get_session_guardrails(
        session_id: str,
        delivery_level: Literal["draft_preview", "for_review", "final_delivery"] = Query(default="final_delivery"),
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        snap = evidence_store.get_snapshot(state.active_snapshot_id) if state.active_snapshot_id else None
        res = evaluate_guardrails(
            state=state,
            evidence_store=evidence_store,
            waiver_store=waiver_store,
            uploads_dir=cfg.uploads_dir,
            exports_dir=cfg.exports_dir,
            delivery_level=delivery_level,
            snapshot=snap,
        )
        return {"ok": True, **res}

    @app.post("/api/sessions/{session_id}/guardrails/waive")
    async def waive_session_guardrail(
        session_id: str,
        body: GuardrailWaiveBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        if body.gate_id.upper() in ("G2", "G5", "G6"):
            raise HTTPException(
                status_code=400,
                detail=f"门禁 {body.gate_id.upper()} 涉及数据真实性、矛盾论断或实际交付文件完整性，不可通过豁免令牌伪标通过。",
            )
        waiver = waiver_store.issue_waiver(
            session_id=session_id,
            user_id=user.user_id,
            gate_id=body.gate_id,
            reason=body.reason,
            snapshot_id=body.snapshot_id or state.active_snapshot_id,
        )
        return {"ok": True, "waiver": waiver}

    @app.post("/api/sessions/{session_id}/deliver")
    async def deliver_session_manuscript(
        session_id: str,
        body: DeliverBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        from course_paper_writer.tools.exporter import export_document

        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        search_roots = [cfg.uploads_dir / session_id, cfg.sandbox_dir / session_id, cfg.exports_dir / session_id]

        def _staged_call(*, frozen_markdown: str, target_format: str, output_path: str, staging_dir: Path) -> dict[str, Any]:
            return export_document(
                frozen_snapshot_markdown=frozen_markdown,
                target_format=target_format,
                output_path=output_path,
                exports_dir=staging_dir,
                allowed_roots=[staging_dir, *search_roots],
                citation_style=state.project_meta.citation_style,
                overwrite_confirmed=True,
                state=state,
                use_saved_drafts=True,
                store=session_store,
                delivery_level=body.delivery_level,
            )

        res = await asyncio.to_thread(
            run_four_step_delivery,
            state=state,
            store=session_store,
            evidence_store=evidence_store,
            waiver_store=waiver_store,
            uploads_dir=cfg.uploads_dir,
            exports_dir=cfg.exports_dir,
            search_roots=search_roots,
            export_callable=_staged_call,
            delivery_level=body.delivery_level,
            target_format=body.target_format,
            output_path=body.output_path,
            require_visual=body.require_visual,
        )
        fresh = session_store.load_state(session_id, user_id=user.user_id) or state
        return {
            **res,
            "state": fresh.model_dump(),
            "artifacts": _list_session_artifacts(cfg, session_id),
        }

    @app.get("/api/sessions/{session_id}/candidates")
    async def list_session_candidates(
        session_id: str,
        section_id: str | None = Query(default=None),
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        return {
            "ok": True,
            "candidates": candidate_store.list_candidates(session_id, section_id=section_id),
            "locked_blocks": [b.model_dump() for b in state.locked_blocks],
        }

    @app.post("/api/sessions/{session_id}/candidates")
    async def create_session_candidate(
        session_id: str,
        body: CandidateCreateBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        try:
            cand = candidate_store.create_candidate(
                session_id=session_id,
                section_id=body.section_id,
                proposed_content_md=body.proposed_content_md,
                linked_issue_ids=body.linked_issue_ids,
                change_note=body.change_note,
                user_id=user.user_id,
            )
        except ValueError as ve:
            raise HTTPException(status_code=409, detail=str(ve)) from ve
        return {"ok": True, "candidate": cand}

    @app.post("/api/sessions/{session_id}/candidates/{revision_id}/accept")
    async def accept_session_candidate(
        session_id: str,
        revision_id: str,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        try:
            res = candidate_store.accept_candidate(revision_id, user_id=user.user_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        fresh = session_store.load_state(session_id, user_id=user.user_id) or state
        return {**res, "state": fresh.model_dump()}

    @app.post("/api/sessions/{session_id}/candidates/{revision_id}/partial")
    async def partial_accept_session_candidate(
        session_id: str,
        revision_id: str,
        body: CandidatePartialBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        try:
            return candidate_store.accept_partial(
                revision_id,
                accepted_block_indices=body.accepted_block_indices,
                user_id=user.user_id,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/sessions/{session_id}/candidates/{revision_id}/reject")
    async def reject_session_candidate(
        session_id: str,
        revision_id: str,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        try:
            return candidate_store.reject_candidate(revision_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/sessions/{session_id}/locked-blocks")
    async def lock_session_block(
        session_id: str,
        body: LockBlockBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        return candidate_store.lock_paragraph(
            session_id=session_id,
            section_id=body.section_id,
            text=body.text,
            reason=body.reason,
            user_id=user.user_id,
        )

    @app.delete("/api/sessions/{session_id}/locked-blocks/{block_id}")
    async def unlock_session_block(
        session_id: str,
        block_id: str,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        return candidate_store.unlock_paragraph(
            session_id=session_id,
            block_id=block_id,
            user_id=user.user_id,
        )

    @app.get("/api/sessions/{session_id}/plan")
    async def get_session_plan_and_runtime(
        session_id: str,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        latest_run = runtime_store.get_latest_run(session_id, user_id=user.user_id)
        tasks = runtime_store.list_run_tasks(latest_run["run_id"]) if latest_run else []
        return {
            "ok": True,
            "latest_run": latest_run,
            "tasks": tasks,
            "plan_revisions": runtime_store.list_plan_revisions(session_id),
            "stale_nodes": dep_graph.list_stale_nodes(session_id),
            "pending_approvals": approvals.list_pending(session_id, user_id=user.user_id),
        }

    @app.post("/api/sessions/{session_id}/runs/{run_id}/resume")
    async def resume_session_run(
        session_id: str,
        run_id: str,
        body: RunResumeBody | None = None,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        state = session_store.load_state(session_id, user_id=user.user_id)
        if state is None:
            raise HTTPException(status_code=404, detail="会话不存在或无权访问。")
        try:
            resumed = orchestrator.resume_run(run_id, addendum=(body.addendum if body else ""))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            "ok": True,
            "run": resumed["run"],
            "ready_tasks": resumed["ready_tasks"],
            "budget": resumed["budget"].to_dict(),
        }

    @app.get("/api/mcp/servers")
    async def list_mcp_servers(user: UserRecord = Depends(get_current_user)) -> dict[str, Any]:
        return {
            "ok": True,
            "desktop_mode": cfg.desktop_mode,
            "servers": mcp_manager.list_servers(user_id=user.user_id),
        }

    @app.post("/api/mcp/servers")
    async def save_mcp_server(
        body: MCPServerBody,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        payload = body.model_dump(exclude_none=True)
        srv = MCPServerConfig.model_validate(payload)
        try:
            saved = mcp_manager.save_server(srv, user_id=user.user_id)
        except PermissionError as pe:
            raise HTTPException(status_code=403, detail=str(pe)) from pe
        return {"ok": True, "server": saved, "servers": mcp_manager.list_servers(user_id=user.user_id)}

    @app.delete("/api/mcp/servers/{server_id}")
    async def delete_mcp_server(
        server_id: str,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        ok = mcp_manager.delete_server(server_id, user_id=user.user_id)
        if not ok:
            raise HTTPException(status_code=404, detail="未找到该 MCP 服务配置。")
        return {"ok": True, "servers": mcp_manager.list_servers(user_id=user.user_id)}

    @app.post("/api/mcp/servers/{server_id}/discover")
    async def discover_mcp_server_tools(
        server_id: str,
        user: UserRecord = Depends(get_current_user),
    ) -> dict[str, Any]:
        servers = mcp_manager.list_servers(user_id=user.user_id)
        target = next((s for s in servers if s.get("server_id") == server_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail="未找到该 MCP 服务配置。")
        return await mcp_manager.discover_tools(MCPServerConfig.model_validate(target))

    # Serve production-built React frontend if present
    dist_dir = cfg.frontend_dist_dir
    if dist_dir.is_dir() and (dist_dir / "index.html").is_file():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
        previews_dir = dist_dir / "visual-previews"
        if previews_dir.is_dir():
            app.mount("/visual-previews", StaticFiles(directory=str(previews_dir)), name="visual-previews")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API route not found")
            cand = (dist_dir / full_path).resolve()
            if full_path and cand.is_file() and str(cand).startswith(str(dist_dir.resolve())):
                return FileResponse(str(cand))
            return FileResponse(str(dist_dir / "index.html"))

    return app


def run_server() -> None:
    import uvicorn

    uvicorn.run(
        "course_paper_writer.server.api:create_app",
        factory=True,
        host="0.0.0.0",
        port=8000,
        reload=False,
    )
