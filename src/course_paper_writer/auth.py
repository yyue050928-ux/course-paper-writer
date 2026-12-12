"""Multi-user authentication (PBKDF2-SHA256 + HS256 JWT), daily quota, and sliding-window rate limiting."""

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
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_\u4e00-\u9fa5-]{2,32}$")


class AuthError(Exception):
    """Authentication or registration failure."""


class RateLimitError(Exception):
    """Raised when per-minute request limit is exceeded."""

    def __init__(self, message: str, retry_after_sec: int = 60) -> None:
        super().__init__(message)
        self.retry_after_sec = retry_after_sec


class QuotaExceededError(Exception):
    """Raised when daily turn quota is exhausted."""


@dataclass(slots=True)
class UserRecord:
    user_id: str
    username: str
    student_id: str
    email: str
    role: str
    daily_quota: int
    created_at: str

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "username": self.username,
            "student_id": self.student_id,
            "email": self.email,
            "role": self.role,
            "daily_quota": self.daily_quota,
            "created_at": self.created_at,
        }


@dataclass(slots=True)
class QuotaStatus:
    daily_limit: int
    daily_used: int
    daily_remaining: int
    per_minute_limit: int
    minute_used: int

    def to_dict(self) -> dict[str, int]:
        return {
            "daily_limit": self.daily_limit,
            "daily_used": self.daily_used,
            "daily_remaining": self.daily_remaining,
            "per_minute_limit": self.per_minute_limit,
            "minute_used": self.minute_used,
        }


@dataclass(slots=True)
class UserModelSettings:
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
    """SQLite-backed multi-user store with daily quota and per-minute rate limiting."""

    def __init__(self, db_path: Path, *, default_daily_quota: int = 40, per_minute_limit: int = 12) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.default_daily_quota = default_daily_quota
        self.per_minute_limit = per_minute_limit
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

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
                    daily_quota INTEGER NOT NULL DEFAULT 40,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS usage_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    day_utc TEXT NOT NULL,
                    created_ts REAL NOT NULL,
                    action TEXT NOT NULL DEFAULT 'chat'
                );
                CREATE TABLE IF NOT EXISTS user_settings (
                    user_id TEXT PRIMARY KEY,
                    llm_api_key TEXT NOT NULL DEFAULT '',
                    llm_base_url TEXT NOT NULL DEFAULT '',
                    llm_model TEXT NOT NULL DEFAULT '',
                    llm_temperature REAL,
                    web_search_provider TEXT NOT NULL DEFAULT '',
                    web_search_api_key TEXT NOT NULL DEFAULT '',
                    academic_contact_email TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_usage_user_day ON usage_logs(user_id, day_utc);
                CREATE INDEX IF NOT EXISTS idx_usage_user_ts ON usage_logs(user_id, created_ts);
                """
            )

    def register_user(
        self,
        *,
        username: str,
        password: str,
        student_id: str = "",
        email: str = "",
        role: str = "student",
        daily_quota: int | None = None,
    ) -> UserRecord:
        uname = username.strip()
        if not _USERNAME_RE.match(uname):
            raise AuthError("用户名需为 2–32 位中英文、数字、下划线或短横线。")
        if len(password) < 6:
            raise AuthError("密码长度至少需要 6 位。")

        uid = f"u_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc).isoformat()
        quota = daily_quota if daily_quota is not None else self.default_daily_quota
        pw_hash = hash_password(password)

        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO users (user_id, username, student_id, email, password_hash, role, daily_quota, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (uid, uname, student_id.strip(), email.strip().lower(), pw_hash, role, quota, now),
                )
        except sqlite3.IntegrityError as exc:
            raise AuthError(f"用户名 `{uname}` 已被注册。") from exc

        return UserRecord(
            user_id=uid,
            username=uname,
            student_id=student_id.strip(),
            email=email.strip().lower(),
            role=role,
            daily_quota=quota,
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

    def get_or_create_demo_user(self) -> UserRecord:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = 'demo_student'").fetchone()
        if row:
            return self._row_to_user(row)
        return self.register_user(
            username="demo_student",
            password=secrets.token_urlsafe(16),
            student_id="20260001",
            email="demo@campus.edu",
            role="demo",
            daily_quota=200,
        )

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
            daily_quota=9999,
        )

    def get_user_settings(self, user_id: str) -> UserModelSettings:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            return UserModelSettings()
        return UserModelSettings(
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
                    user_id, llm_api_key, llm_base_url, llm_model, llm_temperature,
                    web_search_provider, web_search_api_key, academic_contact_email, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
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

    def get_quota_status(self, user: UserRecord) -> QuotaStatus:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        now_ts = time.time()
        window_start = now_ts - 60.0
        with self._connect() as conn:
            day_cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM usage_logs WHERE user_id = ? AND day_utc = ?",
                    (user.user_id, today),
                ).fetchone()[0]
            )
            min_cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM usage_logs WHERE user_id = ? AND created_ts >= ?",
                    (user.user_id, window_start),
                ).fetchone()[0]
            )
        return QuotaStatus(
            daily_limit=user.daily_quota,
            daily_used=day_cnt,
            daily_remaining=max(0, user.daily_quota - day_cnt),
            per_minute_limit=self.per_minute_limit,
            minute_used=min_cnt,
        )

    def check_and_consume(self, user: UserRecord, action: str = "chat") -> QuotaStatus:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        now_ts = time.time()
        window_start = now_ts - 60.0

        with self._connect() as conn:
            min_cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM usage_logs WHERE user_id = ? AND created_ts >= ?",
                    (user.user_id, window_start),
                ).fetchone()[0]
            )
            if min_cnt >= self.per_minute_limit:
                raise RateLimitError(
                    f"请求过于频繁（每分钟上限 {self.per_minute_limit} 次），请稍候再试。",
                    retry_after_sec=30,
                )

            day_cnt = int(
                conn.execute(
                    "SELECT COUNT(*) FROM usage_logs WHERE user_id = ? AND day_utc = ?",
                    (user.user_id, today),
                ).fetchone()[0]
            )
            if day_cnt >= user.daily_quota:
                raise QuotaExceededError(
                    f"今日写作额度已用尽（{day_cnt}/{user.daily_quota} 次），明日 UTC 00:00 自动重置。"
                )

            conn.execute(
                "INSERT INTO usage_logs (user_id, day_utc, created_ts, action) VALUES (?, ?, ?, ?)",
                (user.user_id, today, now_ts, action),
            )

        return QuotaStatus(
            daily_limit=user.daily_quota,
            daily_used=day_cnt + 1,
            daily_remaining=max(0, user.daily_quota - day_cnt - 1),
            per_minute_limit=self.per_minute_limit,
            minute_used=min_cnt + 1,
        )

    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> UserRecord:
        return UserRecord(
            user_id=row["user_id"],
            username=row["username"],
            student_id=row["student_id"],
            email=row["email"],
            role=row["role"],
            daily_quota=int(row["daily_quota"]),
            created_at=row["created_at"],
        )
