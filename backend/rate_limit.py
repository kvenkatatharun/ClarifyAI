from functools import wraps
from typing import Callable
import time
import threading
from flask import jsonify, request


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter per client IP and route."""

    def __init__(self) -> None:
        self._buckets: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def is_allowed(self, key: str, max_requests: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            timestamps = [ts for ts in self._buckets.get(key, []) if ts > cutoff]
            if len(timestamps) >= max_requests:
                oldest = timestamps[0]
                retry_after = max(1, int(window_seconds - (now - oldest)) + 1)
                self._buckets[key] = timestamps
                return False, retry_after
            timestamps.append(now)
            self._buckets[key] = timestamps
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()


def _client_identifier() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return forwarded or request.remote_addr or "unknown"


def rate_limit(max_requests: int, window_seconds: int, scope: str | None = None) -> Callable:
    """Decorator enforcing sliding-window rate limits on Flask routes."""

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            bucket_scope = scope or fn.__name__
            key = f"{bucket_scope}:{_client_identifier()}"
            allowed, retry_after = rate_limiter.is_allowed(key, max_requests, window_seconds)
            if not allowed:
                response = jsonify(
                    {
                        "error": f"Too many requests. Please wait {retry_after} seconds before trying again.",
                        "retry_after": retry_after,
                    }
                )
                response.status_code = 429
                response.headers["Retry-After"] = str(retry_after)
                return response
            return fn(*args, **kwargs)

        return wrapper

    return decorator
