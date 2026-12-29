from dataclasses import dataclass
import secrets
import threading
import time
from config import Config


@dataclass
class PendingLogin:
    token: str
    user_id: str
    email: str
    username: str
    role: str
    created_at: float
    expires_at: float
    last_sent_at: float
    attempts: int = 0
    used: bool = False


class PendingLoginStore:
    """Short-lived, thread-safe store for password- and role-verified logins awaiting OTP."""

    def __init__(self) -> None:
        self._items: dict[str, PendingLogin] = {}
        self._lock = threading.Lock()

    def _purge_expired_locked(self, now: float) -> None:
        expired_keys = [
            key
            for key, item in self._items.items()
            if item.used or now > item.expires_at
        ]
        for key in expired_keys:
            self._items.pop(key, None)

    def create(self, user_id: str, email: str, username: str, role: str) -> PendingLogin:
        now = time.time()
        token = secrets.token_urlsafe(32)
        entry = PendingLogin(
            token=token,
            user_id=user_id,
            email=email,
            username=username,
            role=role,
            created_at=now,
            expires_at=now + Config.OTP_EXPIRY_SECONDS,
            last_sent_at=now,
        )
        with self._lock:
            self._purge_expired_locked(now)
            self._items[token] = entry
        return entry

    def get(self, token: str) -> PendingLogin | None:
        if not token:
            return None
        with self._lock:
            return self._items.get(token)

    def delete(self, token: str) -> None:
        with self._lock:
            self._items.pop(token, None)

    def check_and_consume_attempt(self, token: str) -> tuple[str, PendingLogin | None]:
        """
        Validate state of pending login before calling Supabase verify_otp.
        Returns status in {'ok', 'missing', 'used', 'expired', 'locked'}.
        """
        now = time.time()
        with self._lock:
            entry = self._items.get(token)
            if not entry:
                return "missing", None
            if entry.used:
                self._items.pop(token, None)
                return "used", None
            if now > entry.expires_at:
                self._items.pop(token, None)
                return "expired", None
            if entry.attempts >= Config.OTP_MAX_ATTEMPTS:
                self._items.pop(token, None)
                return "locked", None
            return "ok", entry

    def record_failed_attempt(self, token: str) -> tuple[int, bool]:
        """Increment failed OTP attempt count. Returns (remaining_attempts, locked)."""
        with self._lock:
            entry = self._items.get(token)
            if not entry:
                return 0, True
            entry.attempts += 1
            remaining = max(0, Config.OTP_MAX_ATTEMPTS - entry.attempts)
            locked = remaining == 0
            if locked:
                self._items.pop(token, None)
            return remaining, locked

    def mark_used(self, token: str) -> None:
        with self._lock:
            entry = self._items.get(token)
            if entry:
                entry.used = True
                self._items.pop(token, None)

    def check_resend_cooldown(self, token: str) -> tuple[str, PendingLogin | None, int]:
        """Returns (status, entry, retry_after_seconds)."""
        now = time.time()
        with self._lock:
            entry = self._items.get(token)
            if not entry:
                return "missing", None, 0
            if entry.used:
                self._items.pop(token, None)
                return "used", None, 0
            if now > entry.expires_at:
                self._items.pop(token, None)
                return "expired", None, 0
            elapsed = now - entry.last_sent_at
            if elapsed < Config.OTP_RESEND_COOLDOWN_SECONDS:
                retry_after = max(1, int(Config.OTP_RESEND_COOLDOWN_SECONDS - elapsed) + 1)
                return "cooldown", entry, retry_after
            return "ok", entry, 0

    def touch_resend(self, token: str) -> None:
        now = time.time()
        with self._lock:
            entry = self._items.get(token)
            if entry:
                entry.last_sent_at = now
                entry.expires_at = now + Config.OTP_EXPIRY_SECONDS
                entry.attempts = 0


pending_login_store = PendingLoginStore()
