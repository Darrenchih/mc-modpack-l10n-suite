"""Zero-dependency SQLite user store (scrypt), in-memory sessions, rate limiting & concurrency guards."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time
from collections import deque
from dataclasses import dataclass

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
RESERVED_USERNAMES = frozenset({"admin", "administrator", "root", "system", "__admin__"})

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


@dataclass(frozen=True)
class UserRecord:
    user_id: str
    username: str
    role: str
    created_at: float


@dataclass
class SessionRecord:
    token: str
    user_id: str
    username: str
    role: str
    expires_at: float


def hash_password(password: str) -> str:
    """Hash a password with a per-user random salt using stdlib hashlib.scrypt."""
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify password against stored scrypt hash using constant-time comparison."""
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected = bytes.fromhex(parts[5])
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def resolve_default_db_path() -> str:
    env_p = os.environ.get("MCL10N_DB_PATH", "").strip()
    if env_p:
        return os.path.abspath(env_p)
    data_dir = os.environ.get("MCL10N_DATA_DIR", "").strip() or tempfile.gettempdir()
    return os.path.join(os.path.abspath(data_dir), "mcl10n_users.sqlite3")


class UserAccountStore:
    """SQLite-backed multi-user account store (stores only opaque ID, username, salted scrypt hash)."""

    def __init__(self, db_path: str | None = None) -> None:
        self._explicit_path = db_path
        self._lock = threading.Lock()
        self._initialized_paths: set[str] = set()

    @property
    def db_path(self) -> str:
        return self._explicit_path or resolve_default_db_path()

    def _connect(self) -> sqlite3.Connection:
        path = self.db_path
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        conn = sqlite3.connect(path, timeout=15.0)
        if path not in self._initialized_paths:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    created_at REAL NOT NULL
                )
                """
            )
            conn.commit()
            self._initialized_paths.add(path)
        return conn

    def register(self, username: str, password: str) -> UserRecord:
        uname = (username or "").strip()
        if not USERNAME_RE.match(uname):
            raise ValueError("账号名须为 3–32 位字母、数字、下划线、点或连字符")
        if uname.lower() in RESERVED_USERNAMES:
            raise ValueError("该账号名为系统保留名称，请换一个")
        if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
            raise ValueError("密码长度须在 8–128 个字符之间")

        pw_hash = hash_password(password)
        uid = secrets.token_hex(12)
        now = time.time()

        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO users (user_id, username, password_hash, role, created_at) VALUES (?, ?, ?, 'user', ?)",
                    (uid, uname, pw_hash, now),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                raise ValueError("该账号名已被注册，请更换或直接登录")
            finally:
                conn.close()
        return UserRecord(user_id=uid, username=uname, role="user", created_at=now)

    def authenticate(self, username: str, password: str) -> UserRecord | None:
        uname = (username or "").strip()
        if not uname or not password:
            return None
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT user_id, username, password_hash, role, created_at FROM users WHERE username = ? COLLATE NOCASE",
                    (uname,),
                ).fetchone()
            finally:
                conn.close()
        if not row:
            # Perform dummy hash work to reduce timing side-channel
            hashlib.scrypt(b"dummy", salt=b"0123456789abcdef", n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN)
            return None
        uid, db_uname, pw_hash, role, created_at = row
        if not verify_password(password, pw_hash):
            return None
        return UserRecord(user_id=uid, username=db_uname, role=role, created_at=created_at)

    def count_users(self) -> int:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute("SELECT COUNT(*) FROM users").fetchone()
                return int(row[0]) if row else 0
            finally:
                conn.close()


class SessionManager:
    """In-memory session token registry binding each token to a user_id (never writes tokens to disk)."""

    def __init__(self, ttl_seconds: float = 12 * 3600) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, SessionRecord] = {}
        self._ttl = ttl_seconds

    def create(self, user_id: str = "admin", username: str = "admin", role: str = "admin") -> SessionRecord:
        tok = secrets.token_urlsafe(32)
        now = time.time()
        rec = SessionRecord(
            token=tok,
            user_id=user_id,
            username=username,
            role=role,
            expires_at=now + self._ttl,
        )
        with self._lock:
            self._purge_locked(now)
            self._sessions[tok] = rec
        return rec

    def verify(self, token: str | None) -> SessionRecord | None:
        if not token:
            return None
        now = time.time()
        with self._lock:
            rec = self._sessions.get(token)
            if rec is None:
                return None
            if rec.expires_at < now:
                self._sessions.pop(token, None)
                return None
            return rec

    def revoke(self, token: str | None) -> None:
        if not token:
            return
        with self._lock:
            self._sessions.pop(token, None)

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()

    def _purge_locked(self, now: float) -> None:
        expired = [k for k, v in self._sessions.items() if v.expires_at < now]
        for k in expired:
            self._sessions.pop(k, None)


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter (pure Python stdlib)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, deque[float]] = {}

    def check_and_record(self, key: str, limit: int, window_sec: float = 3600.0) -> tuple[bool, int]:
        if limit <= 0:
            return False, int(window_sec)
        now = time.monotonic()
        cutoff = now - window_sec
        with self._lock:
            dq = self._events.get(key)
            if dq is None:
                dq = deque()
                self._events[key] = dq
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(dq[0] + window_sec - now) + 1)
                return False, retry_after
            dq.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


class ConcurrencyGuard:
    """Enforces per-user concurrency (max 1) and global concurrency cap (default 2)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._global_active = 0
        self._per_user: dict[str, int] = {}

    def try_acquire(self, user_id: str, max_global: int, max_per_user: int = 1) -> tuple[bool, str]:
        with self._lock:
            cur_u = self._per_user.get(user_id, 0)
            if cur_u >= max_per_user:
                return False, "您当前已有扫描或打包任务正在运行，请等待完成后再发起下一个"
            if self._global_active >= max_global:
                return False, f"服务器当前并发任务已达上限（最多 {max_global} 个同时运行），请稍后再试"
            self._global_active += 1
            self._per_user[user_id] = cur_u + 1
            return True, ""

    def release(self, user_id: str) -> None:
        with self._lock:
            if self._global_active > 0:
                self._global_active -= 1
            cur_u = self._per_user.get(user_id, 0)
            if cur_u <= 1:
                self._per_user.pop(user_id, None)
            else:
                self._per_user[user_id] = cur_u - 1

    def reset(self) -> None:
        with self._lock:
            self._global_active = 0
            self._per_user.clear()
