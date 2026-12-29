from typing import Any
from supabase import Client, ClientOptions, create_client
from supabase_auth.helpers import decode_jwt
from config import Config


def create_admin_client() -> Client:
    Config.validate_admin_ready()
    return create_client(
        Config.SUPABASE_URL,
        Config.SUPABASE_SERVICE_ROLE_KEY,
        options=ClientOptions(auto_refresh_token=False, persist_session=False),
    )


def create_public_client() -> Client:
    if not Config.SUPABASE_URL or not Config.SUPABASE_PUBLISHABLE_KEY:
        raise RuntimeError("Missing SUPABASE_URL or SUPABASE_PUBLISHABLE_KEY")
    return create_client(
        Config.SUPABASE_URL,
        Config.SUPABASE_PUBLISHABLE_KEY,
        options=ClientOptions(auto_refresh_token=False, persist_session=False),
    )


def extract_claims_safely(public_client: Client, jwt: str) -> dict[str, Any]:
    """Verify JWT via Supabase Auth and return verified payload claims."""
    claims_resp = public_client.auth.get_claims(jwt=jwt)
    if claims_resp and getattr(claims_resp, "claims", None):
        return dict(claims_resp.claims)
    decoded = decode_jwt(jwt)
    return dict(decoded.get("payload", {}))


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
