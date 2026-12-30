"""Runtime configuration loaded from environment variables / .env."""

from __future__ import annotations

import os
import secrets
import sys
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


def is_frozen_bundle() -> bool:
    """Return True when running inside a PyInstaller frozen executable."""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def _default_project_root() -> Path:
    if is_frozen_bundle():
        meipass = Path(getattr(sys, "_MEIPASS")).resolve()
        if (meipass / "prompts").is_dir():
            return meipass
    candidate = Path(__file__).resolve().parents[2]
    if (candidate / "prompts").is_dir():
        return candidate
    return Path.cwd()


def default_desktop_data_dir() -> Path:
    """Persistent user-writable data directory for packaged desktop installations."""
    if sys.platform == "win32":
        base = os.getenv("LOCALAPPDATA") or os.getenv("APPDATA")
        if base:
            return (Path(base) / "CoursePaperWriter").resolve()
    elif sys.platform == "darwin":
        return (Path.home() / "Library" / "Application Support" / "CoursePaperWriter").resolve()
    xdg = os.getenv("XDG_DATA_HOME")
    if xdg:
        return (Path(xdg) / "course-paper-writer").resolve()
    return (Path.home() / ".local" / "share" / "course-paper-writer").resolve()


@dataclass(slots=True)
class Settings:
    project_root: Path = field(default_factory=_default_project_root)
    llm_provider: str = "api"  # api | codex_cli | antigravity_cli | doubao_cli
    cli_model: str = ""
    cli_timeout_sec: int = 600
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_model: str = "deepseek-chat"
    llm_temperature: float = 0.3
    llm_context_window: int = 0  # 0 = infer from model name
    max_tool_steps: int = 12
    telemetry_jsonl: bool = False
    web_search_provider: str = ""
    web_search_api_key: str = ""
    academic_contact_email: str = ""
    data_dir: Path = field(default_factory=lambda: Path("data"))
    # Multi-user Web service & desktop runtime settings
    jwt_secret: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    jwt_expire_hours: int = 168
    sandbox_backend: str = "auto"  # auto | docker | local
    sandbox_docker_image: str = "course-paper-sandbox:latest"
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    desktop_mode: bool = False
    allow_user_api_keys: bool = True

    def __post_init__(self) -> None:
        self.project_root = Path(self.project_root).resolve()
        if not self.data_dir.is_absolute():
            self.data_dir = (self.project_root / self.data_dir).resolve()

    @classmethod
    def from_env(cls, project_root: Path | None = None) -> "Settings":
        root = Path(project_root).resolve() if project_root else _default_project_root()
        if load_dotenv is not None:
            env_path = root / ".env"
            if env_path.is_file():
                load_dotenv(env_path, override=False)

        desktop_mode = os.getenv("CPW_DESKTOP_MODE", "").strip().lower() in {"1", "true", "yes", "on"}
        data_dir_env = os.getenv("DATA_DIR", "").strip()
        if data_dir_env:
            data_dir = Path(data_dir_env)
        elif desktop_mode and is_frozen_bundle():
            data_dir = default_desktop_data_dir()
        else:
            data_dir = Path("./data")
        jwt_secret = os.getenv("JWT_SECRET", "").strip() or secrets.token_urlsafe(32)
        cors_raw = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").strip()
        cors = tuple(o.strip() for o in cors_raw.split(",") if o.strip())
        sandbox_backend = os.getenv("SANDBOX_BACKEND", "auto").strip().lower() or "auto"
        allow_user_keys = os.getenv("ALLOW_USER_API_KEYS", "true").strip().lower() in {"1", "true", "yes", "on"}

        llm_provider = os.getenv("LLM_PROVIDER", "api").strip().lower() or "api"
        if llm_provider not in {"api", "codex_cli", "antigravity_cli", "doubao_cli"} or not desktop_mode:
            llm_provider = "api"

        return cls(
            project_root=root,
            llm_provider=llm_provider,
            cli_model=os.getenv("CLI_MODEL", "").strip() if desktop_mode else "",
            cli_timeout_sec=int(os.getenv("CLI_TIMEOUT_SEC", "600")),
            llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
            llm_base_url=os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1").strip(),
            llm_model=os.getenv("LLM_MODEL", "deepseek-chat").strip(),
            llm_temperature=float(os.getenv("LLM_TEMPERATURE", "0.3")),
            llm_context_window=int(os.getenv("LLM_CONTEXT_WINDOW", "0")),
            max_tool_steps=int(os.getenv("MAX_TOOL_STEPS", "12")),
            telemetry_jsonl=os.getenv("CPW_TELEMETRY_JSONL", "").strip().lower() in {"1", "true", "yes", "on"},
            web_search_provider=os.getenv("WEB_SEARCH_PROVIDER", "").strip().lower(),
            web_search_api_key=os.getenv("WEB_SEARCH_API_KEY", "").strip(),
            academic_contact_email=os.getenv("ACADEMIC_CONTACT_EMAIL", "").strip(),
            data_dir=data_dir,
            jwt_secret=jwt_secret,
            jwt_expire_hours=int(os.getenv("JWT_EXPIRE_HOURS", "168")),
            sandbox_backend=sandbox_backend,
            sandbox_docker_image=os.getenv("SANDBOX_DOCKER_IMAGE", "course-paper-sandbox:latest").strip(),
            cors_origins=cors,
            desktop_mode=desktop_mode,
            allow_user_api_keys=allow_user_keys,
        )

    @property
    def prompts_dir(self) -> Path:
        return self.project_root / "prompts"

    @property
    def skills_dir(self) -> Path:
        return self.prompts_dir / "skills"

    @property
    def skill_refs_dir(self) -> Path:
        return self.prompts_dir / "skill_refs"

    @property
    def schemas_dir(self) -> Path:
        return self.project_root / "schemas"

    @property
    def frontend_dist_dir(self) -> Path:
        return self.project_root / "frontend" / "dist"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "sessions.db"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def sandbox_dir(self) -> Path:
        return self.data_dir / "sandbox"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    def ensure_dirs(self) -> None:
        for directory in (
            self.data_dir,
            self.uploads_dir,
            self.sandbox_dir,
            self.exports_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
