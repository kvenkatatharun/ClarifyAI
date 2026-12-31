import threading
from typing import Any
import httpx
from supabase import Client, ClientOptions, create_client
from config import Config

_CLIENT_LOCK = threading.Lock()
_CLIENT_CACHE: dict[tuple[str, str], Client] = {}


def _build_pooled_http_client() -> httpx.Client:
    limits = httpx.Limits(max_connections=32, max_keepalive_connections=16, keepalive_expiry=60.0)
    transport = httpx.HTTPTransport(http2=False, retries=2, limits=limits)
    return httpx.Client(
        http2=False,
        timeout=httpx.Timeout(25.0, connect=10.0),
        limits=limits,
        transport=transport,
    )


def _get_cached_client(url: str, key: str) -> Client:
    cache_key = (url, key)
    cached = _CLIENT_CACHE.get(cache_key)
    if cached is not None:
        return cached
    with _CLIENT_LOCK:
        cached = _CLIENT_CACHE.get(cache_key)
        if cached is not None:
            return cached
        client = create_client(
            url,
            key,
            options=ClientOptions(
                auto_refresh_token=False,
                persist_session=False,
                httpx_client=_build_pooled_http_client(),
            ),
        )
        _CLIENT_CACHE[cache_key] = client
        return client


def create_admin_client() -> Client:
    Config.validate_admin_ready()
    return _get_cached_client(Config.SUPABASE_URL, Config.SUPABASE_SERVICE_ROLE_KEY)


def create_public_client() -> Client:
    if not Config.SUPABASE_URL or not Config.SUPABASE_PUBLISHABLE_KEY:
        raise RuntimeError("Missing SUPABASE_URL or SUPABASE_PUBLISHABLE_KEY")
    return _get_cached_client(Config.SUPABASE_URL, Config.SUPABASE_PUBLISHABLE_KEY)


def extract_claims_safely(public_client: Client, jwt: str) -> dict[str, Any]:
    """Verify JWT signature & expiration cleanly using Supabase get_claims (JWKS cached)."""
    claims_resp = public_client.auth.get_claims(jwt=jwt)
    raw_claims = (
        claims_resp.get("claims")
        if isinstance(claims_resp, dict)
        else getattr(claims_resp, "claims", None)
    )
    if raw_claims:
        return dict(raw_claims)
    raise ValueError("Missing verified JWT claims")


def extract_session_id(public_client: Client, jwt: str) -> str | None:
    claims = extract_claims_safely(public_client, jwt)
    session_id = claims.get("session_id")
    return str(session_id) if session_id else None


def is_recovery_token_claims(claims: dict[str, Any]) -> bool:
    amr = claims.get("amr") or []
    for entry in amr:
        if isinstance(entry, dict) and entry.get("method") == "recovery":
            return True
        if entry == "recovery":
            return True
    return False
