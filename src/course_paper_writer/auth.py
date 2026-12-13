"""Multi-user authentication (PBKDF2-SHA256 + HS256 JWT) and isolated per-user model settings."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_\u4e00-\u9fa5-]{2,32}$")


class AuthError(Exception):
    """Authentication or registration failure."""


@dataclass(slots=True)
class UserRecord:
    user_id: str
    username: str
    student_id: str
    email: str
    role: str
    created_at: str

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "username": self.username,
            "student_id": self.student_id,
            "email": self.email,
            "role": self.role,
            "created_at": self.created_at,
        }


@dataclass(slots=True)
class UserModelSettings:
    llm_provider: str = "api"  # api | codex_cli | antigravity_cli | doubao_cli
    cli_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""
    llm_temperature: float | None = None
    web_search_provider: str = ""
    web_search_api_key: str = ""
    academic_contact_email: str = ""


def mask_secret(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 8:
        return "*" * len(cleaned)
    return f"{cleaned[:4]}••••{cleaned[-4:]}"


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + pad).encode("ascii"))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 210_000)
    return f"pbkdf2_sha256$210000${_b64url_encode(salt)}${_b64url_encode(dk)}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iters_s, salt_b64, dk_b64 = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        salt = _b64url_decode(salt_b64)
        expected = _b64url_decode(dk_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iters_s))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_jwt(payload: dict[str, Any], secret: str, expire_hours: int = 168) -> str:
    now = int(time.time())
    body = {**payload, "iat": now, "exp": now + expire_hours * 3600}
    header_b64 = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    body_b64 = _b64url_encode(json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    signing_input = f"{header_b64}.{body_b64}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{body_b64}.{_b64url_encode(sig)}"


def decode_jwt(token: str, secret: str) -> dict[str, Any]:
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise AuthError("无效的登录令牌格式。")
    header_b64, body_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{body_b64}".encode("ascii")
    expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise AuthError("令牌签名损坏。") from exc
    if not hmac.compare_digest(actual_sig, expected_sig):
        raise AuthError("令牌签名校验失败。")
    try:
        payload = json.loads(_b64url_decode(body_b64).decode("utf-8"))
    except Exception as exc:
        raise AuthError("令牌载荷解析失败。") from exc
    if int(payload.get("exp", 0)) < int(time.time()):
        raise AuthError("登录已过期，请重新登录。")
    return payload


class AuthStore:
    """SQLite-backed multi-user store and isolated per-user model settings."""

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
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    username TEXT UNIQUE NOT NULL,
                    student_id TEXT NOT NULL DEFAULT '',
                    email TEXT NOT NULL DEFAULT '',
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'student',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS user_settings (
                    user_id TEXT PRIMARY KEY,
                    llm_provider TEXT NOT NULL DEFAULT 'api',
                    cli_model TEXT NOT NULL DEFAULT '',
                    llm_api_key TEXT NOT NULL DEFAULT '',
                    llm_base_url TEXT NOT NULL DEFAULT '',
                    llm_model TEXT NOT NULL DEFAULT '',
                    llm_temperature REAL,
                    web_search_provider TEXT NOT NULL DEFAULT '',
                    web_search_api_key TEXT NOT NULL DEFAULT '',
                    academic_contact_email TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                """
            )
            # Seamless migration for existing databases created prior to local CLI provider support
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_settings)").fetchall()}
            if "llm_provider" not in cols:
                conn.execute("ALTER TABLE user_settings ADD COLUMN llm_provider TEXT NOT NULL DEFAULT 'api'")
            if "cli_model" not in cols:
                conn.execute("ALTER TABLE user_settings ADD COLUMN cli_model TEXT NOT NULL DEFAULT ''")

    def register_user(
        self,
        *,
        username: str,
        password: str,
        student_id: str = "",
        email: str = "",
        role: str = "student",
    ) -> UserRecord:
        uname = username.strip()
        if not _USERNAME_RE.match(uname):
            raise AuthError("用户名需为 2–32 位中英文、数字、下划线或短横线。")
        if len(password) < 6:
            raise AuthError("密码长度至少需要 6 位。")

        uid = f"u_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc).isoformat()
        pw_hash = hash_password(password)

        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO users (user_id, username, student_id, email, password_hash, role, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (uid, uname, student_id.strip(), email.strip().lower(), pw_hash, role, now),
                )
        except sqlite3.IntegrityError as exc:
            raise AuthError(f"用户名 `{uname}` 已被注册。") from exc

        return UserRecord(
            user_id=uid,
            username=uname,
            student_id=student_id.strip(),
            email=email.strip().lower(),
            role=role,
            created_at=now,
        )

    def authenticate(self, username_or_email: str, password: str) -> UserRecord:
        ident = username_or_email.strip()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? OR (email != '' AND email = ?)",
                (ident, ident.lower()),
            ).fetchone()
        if row is None or not verify_password(password, row["password_hash"]):
            raise AuthError("用户名或密码错误。")
        return self._row_to_user(row)

    def get_user(self, user_id: str) -> UserRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return self._row_to_user(row) if row else None

    def get_or_create_desktop_user(self) -> UserRecord:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = 'desktop_student'").fetchone()
        if row:
            return self._row_to_user(row)
        return self.register_user(
            username="desktop_student",
            password=secrets.token_urlsafe(24),
            student_id="桌面本地版",
            email="",
            role="desktop",
        )

    def create_guest_user(self) -> UserRecord:
        """Create an isolated workspace user for passwordless direct entry."""
        suffix = secrets.token_hex(4)
        return self.register_user(
            username=f"workspace_{suffix}",
            password=secrets.token_urlsafe(24),
            student_id="免登录工作台",
            email="",
            role="guest",
        )

    def get_user_settings(self, user_id: str) -> UserModelSettings:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            return UserModelSettings()
        return UserModelSettings(
            llm_provider=row["llm_provider"] or "api",
            cli_model=row["cli_model"] or "",
            llm_api_key=row["llm_api_key"] or "",
            llm_base_url=row["llm_base_url"] or "",
            llm_model=row["llm_model"] or "",
            llm_temperature=float(row["llm_temperature"]) if row["llm_temperature"] is not None else None,
            web_search_provider=row["web_search_provider"] or "",
            web_search_api_key=row["web_search_api_key"] or "",
            academic_contact_email=row["academic_contact_email"] or "",
        )

    def save_user_settings(
        self,
        user_id: str,
        *,
        llm_provider: str | None = None,
        cli_model: str | None = None,
        llm_api_key: str | None = None,
        clear_llm_api_key: bool = False,
        llm_base_url: str | None = None,
        llm_model: str | None = None,
        llm_temperature: float | None = None,
        web_search_provider: str | None = None,
        web_search_api_key: str | None = None,
        clear_web_search_api_key: bool = False,
        academic_contact_email: str | None = None,
    ) -> UserModelSettings:
        existing = self.get_user_settings(user_id)
        if clear_llm_api_key:
            final_llm_key = ""
        elif llm_api_key is not None and llm_api_key.strip():
            final_llm_key = llm_api_key.strip()
        else:
            final_llm_key = existing.llm_api_key

        if clear_web_search_api_key:
            final_web_key = ""
        elif web_search_api_key is not None and web_search_api_key.strip():
            final_web_key = web_search_api_key.strip()
        else:
            final_web_key = existing.web_search_api_key

        final_provider = llm_provider.strip() if llm_provider is not None else existing.llm_provider
        if final_provider not in {"api", "codex_cli", "antigravity_cli", "doubao_cli"}:
            final_provider = "api"
        final_cli_model = cli_model.strip() if cli_model is not None else existing.cli_model
        final_base_url = llm_base_url.strip() if llm_base_url is not None else existing.llm_base_url
        final_model = llm_model.strip() if llm_model is not None else existing.llm_model
        final_temp = llm_temperature if llm_temperature is not None else existing.llm_temperature
        final_web_provider = (
            web_search_provider.strip().lower()
            if web_search_provider is not None
            else existing.web_search_provider
        )
        final_email = (
            academic_contact_email.strip()
            if academic_contact_email is not None
            else existing.academic_contact_email
        )
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_settings (
                    user_id, llm_provider, cli_model, llm_api_key, llm_base_url, llm_model, llm_temperature,
                    web_search_provider, web_search_api_key, academic_contact_email, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    llm_provider = excluded.llm_provider,
                    cli_model = excluded.cli_model,
                    llm_api_key = excluded.llm_api_key,
                    llm_base_url = excluded.llm_base_url,
                    llm_model = excluded.llm_model,
                    llm_temperature = excluded.llm_temperature,
                    web_search_provider = excluded.web_search_provider,
                    web_search_api_key = excluded.web_search_api_key,
                    academic_contact_email = excluded.academic_contact_email,
                    updated_at = excluded.updated_at
                """,
                (
                    user_id,
                    final_provider,
                    final_cli_model,
                    final_llm_key,
                    final_base_url,
                    final_model,
                    final_temp,
                    final_web_provider,
                    final_web_key,
                    final_email,
                    now,
                ),
            )
        return self.get_user_settings(user_id)

    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> UserRecord:
        return UserRecord(
            user_id=row["user_id"],
            username=row["username"],
            student_id=row["student_id"],
            email=row["email"],
            role=row["role"],
            created_at=row["created_at"],
        )
