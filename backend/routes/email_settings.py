from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
import uuid
from zoneinfo import ZoneInfo

from flask import Blueprint, g, jsonify, request
from supabase_auth.errors import AuthApiError, AuthError

import email_service
from config import Config, ConfigError
from preferences_service import (
    get_user_preferences,
    update_notification_preferences,
    update_privacy_preferences,
)
from rate_limit import rate_limit
from routes.auth import (
    _json_body,
    _validate_email,
    _validate_password,
    require_verified_session,
    send_recovery_email_for_account,
    update_account_username,
)
from routes.projects import _is_missing_schema_error, create_notification
from supabase_client import create_admin_client, create_public_client

email_settings_bp = Blueprint("email_settings", __name__, url_prefix="/api/account")

_REAL_SEND_CHANGED = email_service.send_primary_email_changed_email
_REAL_SEND_CHANGE_INIT = email_service.send_primary_email_change_initiated_email
_REAL_SEND_BACKUP_EVENT = email_service.send_backup_email_event_email
_REAL_SEND_RECOVERY_ALERT = email_service.send_account_recovery_alert_email
_REAL_SEND_PWD_CHANGED = email_service.send_password_changed_email


def _otp_expiry_seconds() -> int:
    return max(60, int(Config.OTP_EXPIRY_SECONDS or 300))


def _resend_cooldown_seconds() -> int:
    return max(10, int(Config.OTP_RESEND_COOLDOWN_SECONDS or 30))


def _max_otp_attempts() -> int:
    return max(3, int(Config.OTP_MAX_ATTEMPTS or 5))


_RECOVERY_GRANT_TTL_SECONDS = 600


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now_utc().isoformat()


def _ist_formatted() -> str:
    return datetime.now(ZoneInfo(Config.TIMEZONE)).strftime("%d %b %Y, %I:%M %p IST")


def _parse_iso(ts: str | None) -> datetime:
    if not ts:
        return datetime.fromtimestamp(0, tz=timezone.utc)
    return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))


def _server_pepper() -> str:
    return Config.SUPABASE_SERVICE_ROLE_KEY or Config.GMAIL_APP_PASSWORD or "clarifyai-dev-pepper"


def _generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _hash_otp(otp: str, salt_hex: str) -> str:
    key = hashlib.sha256(f"{_server_pepper()}:{salt_hex}".encode("utf-8")).digest()
    return hmac.new(key, otp.strip().encode("utf-8"), hashlib.sha256).hexdigest()


def _verify_otp_hash(otp: str, salt_hex: str, expected_hash: str) -> bool:
    candidate = _hash_otp(otp, salt_hex)
    return hmac.compare_digest(candidate, expected_hash or "")


def _hash_grant_token(raw_token: str) -> str:
    return hashlib.sha256(f"{_server_pepper()}:{raw_token.strip()}".encode("utf-8")).hexdigest()


def _is_fake_client(client) -> bool:
    return type(client).__name__.startswith("Fake")


def _dispatch_nonblocking(fn, real_ref, *args, **kwargs) -> None:
    """Send audit/secondary notifications asynchronously unless patched in tests."""
    if fn is real_ref:
        email_service.dispatch_email_async(fn, *args, **kwargs)
    else:
        try:
            fn(*args, **kwargs)
        except Exception:
            pass


def _verify_current_password(public_client, admin_client, primary_email: str, password: str) -> bool:
    if not password:
        return False
    try:
        resp = public_client.auth.sign_in_with_password(
            {"email": primary_email, "password": password}
        )
        user = getattr(resp, "user", None)
        session = getattr(resp, "session", None)
        if not user or not getattr(user, "id", None):
            return False
        temp_jwt = getattr(session, "access_token", None) if session else None
        if temp_jwt:
            try:
                admin_client.auth.admin.sign_out(str(temp_jwt), "local")
            except Exception:
                pass
        return True
    except (AuthError, Exception):
        return False


def _fetch_email_profile(admin_client, user_id: str) -> dict | None:
    resp = (
        admin_client.table("profiles")
        .select(
            "id, username, email, role, backup_email, backup_email_verified, backup_email_verified_at, updated_at"
        )
        .eq("id", str(user_id))
        .limit(1)
        .execute()
    )
    rows = getattr(resp, "data", None) or []
    return rows[0] if rows else None


def _check_email_available_for_primary(
    admin_client, target_email: str, exclude_user_id: str
) -> tuple[str | None, int]:
    """Ensure target_email is not registered as another account's primary or verified backup email."""
    normalized = target_email.strip().lower()
    primary_rows = (
        admin_client.table("profiles")
        .select("id")
        .ilike("email", normalized)
        .limit(5)
        .execute()
        .data
        or []
    )
    for row in primary_rows:
        if str(row.get("id")) != str(exclude_user_id):
            return "That email address is already registered to another account.", 409

    backup_rows = (
        admin_client.table("profiles")
        .select("id, backup_email_verified")
        .ilike("backup_email", normalized)
        .limit(5)
        .execute()
        .data
        or []
    )
    for row in backup_rows:
        if row.get("backup_email_verified") and str(row.get("id")) != str(exclude_user_id):
            return "That email address is already reserved as a verified backup email on another account.", 409

    return None, 200


def _check_email_available_for_backup(
    admin_client, backup_email: str, own_user_id: str
) -> tuple[str | None, int]:
    normalized = backup_email.strip().lower()
    rows = (
        admin_client.table("profiles")
        .select("id, backup_email_verified")
        .ilike("backup_email", normalized)
        .limit(5)
        .execute()
        .data
        or []
    )
    for row in rows:
        if row.get("backup_email_verified") and str(row.get("id")) != str(own_user_id):
            return "This email address is already verified as a backup email for another account.", 409
    return None, 200


def _expire_if_needed(admin_client, req_row: dict) -> dict:
    if req_row.get("verification_status") == "PENDING":
        if _now_utc() > _parse_iso(req_row.get("expires_at")):
            now_iso = _now_iso()
            admin_client.table("email_verification_requests").update(
                {"verification_status": "EXPIRED", "updated_at": now_iso}
            ).eq("id", str(req_row["id"])).execute()
            return {**req_row, "verification_status": "EXPIRED", "updated_at": now_iso}
    return req_row


def _cancel_pending_requests(admin_client, user_id: str, purpose: str) -> None:
    now_iso = _now_iso()
    rows = (
        admin_client.table("email_verification_requests")
        .select("id")
        .eq("user_id", str(user_id))
        .eq("purpose", purpose)
        .eq("verification_status", "PENDING")
        .execute()
        .data
        or []
    )
    for row in rows:
        admin_client.table("email_verification_requests").update(
            {"verification_status": "CANCELLED", "updated_at": now_iso}
        ).eq("id", str(row["id"])).execute()


def _create_otp_request(
    admin_client,
    *,
    user_id: str | None,
    purpose: str,
    target_email: str,
    previous_email: str | None,
    otp_code: str,
    parent_request_id: str | None = None,
) -> dict:
    now = _now_utc()
    salt_hex = secrets.token_hex(16)
    otp_hash = _hash_otp(otp_code, salt_hex)
    exp = now + timedelta(seconds=_otp_expiry_seconds())
    resend_at = now + timedelta(seconds=_resend_cooldown_seconds())

    payload = {
        "id": str(uuid.uuid4()),
        "user_id": str(user_id) if user_id else None,
        "purpose": purpose,
        "target_email": target_email.strip().lower(),
        "previous_email": previous_email.strip().lower() if previous_email else None,
        "otp_hash": otp_hash,
        "otp_salt": salt_hex,
        "parent_request_id": parent_request_id,
        "verification_status": "PENDING",
        "attempts": 0,
        "max_attempts": _max_otp_attempts(),
        "resend_available_at": resend_at.isoformat(),
        "expires_at": exp.isoformat(),
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
    }
    resp = admin_client.table("email_verification_requests").insert(payload).execute()
    rows = getattr(resp, "data", None) or []
    return rows[0] if rows else payload


def _refresh_otp_request(admin_client, req_id: str, new_otp: str) -> dict:
    now = _now_utc()
    salt_hex = secrets.token_hex(16)
    otp_hash = _hash_otp(new_otp, salt_hex)
    exp = now + timedelta(seconds=_otp_expiry_seconds())
    resend_at = now + timedelta(seconds=_resend_cooldown_seconds())
    patch = {
        "otp_hash": otp_hash,
        "otp_salt": salt_hex,
        "attempts": 0,
        "resend_available_at": resend_at.isoformat(),
        "expires_at": exp.isoformat(),
        "updated_at": now.isoformat(),
    }
    admin_client.table("email_verification_requests").update(patch).eq("id", str(req_id)).execute()
    return patch


def _apply_primary_email_change(
    admin_client, user_id: str, old_email: str, new_email: str
) -> tuple[bool, str | None, int]:
    """
    Atomically swap primary email in Supabase Auth + public.profiles keeping user UUID unchanged.
    Rolls back Auth email if PostgreSQL profile update fails.
    """
    conflict_msg, conflict_code = _check_email_available_for_primary(
        admin_client, new_email, exclude_user_id=user_id
    )
    if conflict_msg:
        return False, conflict_msg, conflict_code

    try:
        admin_client.auth.admin.update_user_by_id(
            str(user_id),
            {"email": new_email, "email_confirm": True},
        )
    except AuthApiError as exc:
        msg = (getattr(exc, "message", "") or str(exc)).lower()
        if "already" in msg or "exists" in msg or "registered" in msg:
            return False, "That email address is already registered to another account.", 409
        return False, getattr(exc, "message", "Unable to update authentication email."), 400
    except Exception:
        return False, "Unable to update Supabase authentication email right now.", 500

    try:
        admin_client.table("profiles").update(
            {"email": new_email, "updated_at": _now_iso()}
        ).eq("id", str(user_id)).execute()
    except Exception:
        try:
            admin_client.auth.admin.update_user_by_id(
                str(user_id),
                {"email": old_email, "email_confirm": True},
            )
        except Exception:
            pass
        return False, "Could not synchronize profile email. No changes were committed.", 500

    return True, None, 200


def _build_settings_summary(admin_client, user_id: str) -> dict:
    profile = _fetch_email_profile(admin_client, user_id)
    if not profile:
        return {}

    pending_rows = (
        admin_client.table("email_verification_requests")
        .select(
            "id, purpose, target_email, verification_status, attempts, max_attempts, resend_available_at, expires_at, created_at"
        )
        .eq("user_id", str(user_id))
        .eq("verification_status", "PENDING")
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )

    pending_primary = None
    pending_backup = None
    for row in pending_rows:
        row = _expire_if_needed(admin_client, row)
        if row.get("verification_status") != "PENDING":
            continue
        secs_left = max(0, int((_parse_iso(row["expires_at"]) - _now_utc()).total_seconds()))
        resend_left = max(0, int((_parse_iso(row["resend_available_at"]) - _now_utc()).total_seconds()))
        remaining_attempts = max(0, int(row.get("max_attempts", 5)) - int(row.get("attempts", 0)))
        item = {
            "request_id": row["id"],
            "target_email": row["target_email"],
            "expires_at": row["expires_at"],
            "expires_in_seconds": secs_left,
            "resend_cooldown_seconds": resend_left,
            "remaining_attempts": remaining_attempts,
        }
        if row.get("purpose") == "PRIMARY_CHANGE" and pending_primary is None:
            pending_primary = item
        elif row.get("purpose") == "BACKUP_VERIFY" and pending_backup is None:
            pending_backup = item

    backup_email = profile.get("backup_email")
    backup_verified = bool(profile.get("backup_email_verified"))
    if backup_email and backup_verified:
        backup_status = "VERIFIED"
        backup_status_label = "Verified"
    elif backup_email or pending_backup:
        backup_status = "VERIFICATION_PENDING"
        backup_status_label = "Verification Pending"
    else:
        backup_status = "NOT_ADDED"
        backup_status_label = "Not Added"

    return {
        "schema_ready": True,
        "user_id": profile["id"],
        "role": profile.get("role"),
        "primary_email": profile["email"],
        "backup_email": backup_email or (pending_backup["target_email"] if pending_backup else None),
        "backup_email_verified": backup_verified,
        "backup_email_verified_at": profile.get("backup_email_verified_at"),
        "verification_status": backup_status,
        "verification_status_label": backup_status_label,
        "pending_primary_change": pending_primary,
        "pending_backup_verification": pending_backup,
    }


def _safe_notify(admin_client, user_id: str, event_type: str, title: str, body: str) -> None:
    try:
        create_notification(
            admin_client,
            user_id=str(user_id),
            project_id=None,
            event_type=event_type,
            title=title,
            body=body,
            target_tab="settings",
        )
    except Exception:
        pass


def _seconds_until_resend(req_row: dict) -> int:
    diff = (_parse_iso(req_row.get("resend_available_at")) - _now_utc()).total_seconds()
    return max(0, int(diff) + (1 if diff > 0 and diff % 1 > 0 else 0))


def _verify_challenge_attempt(
    admin_client, req_row: dict, otp_code: str
) -> tuple[str, dict | None, int | None]:
    """
    Validate request status, expiry, brute-force attempts, and salted HMAC OTP digest.
    Returns (outcome, error_response_tuple_or_None, remaining_attempts).
    """
    req_row = _expire_if_needed(admin_client, req_row)
    status = req_row.get("verification_status")
    if status == "EXPIRED":
        return (
            "expired",
            (
                jsonify(
                    {
                        "error": "Verification code expired. Please request a new code.",
                        "code": "OTP_EXPIRED",
                    }
                ),
                400,
            ),
            0,
        )
    if status == "LOCKED":
        return (
            "locked",
            (
                jsonify(
                    {
                        "error": "Maximum verification attempts reached. Please start a new request.",
                        "code": "OTP_LOCKED",
                    }
                ),
                429,
            ),
            0,
        )
    if status != "PENDING":
        return (
            "invalid_state",
            (
                jsonify(
                    {
                        "error": "This verification request is no longer active.",
                        "code": "REQUEST_INVALID",
                    }
                ),
                400,
            ),
            0,
        )

    attempts = int(req_row.get("attempts") or 0)
    max_attempts = int(req_row.get("max_attempts") or _max_otp_attempts())
    if attempts >= max_attempts:
        admin_client.table("email_verification_requests").update(
            {"verification_status": "LOCKED", "updated_at": _now_iso()}
        ).eq("id", str(req_row["id"])).execute()
        return (
            "locked",
            (
                jsonify(
                    {
                        "error": "Maximum verification attempts reached. Please start a new request.",
                        "code": "OTP_LOCKED",
                    }
                ),
                429,
            ),
            0,
        )

    matched = bool(req_row.get("user_id")) and _verify_otp_hash(
        otp_code, str(req_row.get("otp_salt") or ""), str(req_row.get("otp_hash") or "")
    )
    if not matched:
        new_attempts = attempts + 1
        remaining = max(0, max_attempts - new_attempts)
        new_status = "LOCKED" if remaining == 0 else "PENDING"
        admin_client.table("email_verification_requests").update(
            {
                "attempts": new_attempts,
                "verification_status": new_status,
                "updated_at": _now_iso(),
            }
        ).eq("id", str(req_row["id"])).execute()
        if remaining == 0:
            return (
                "locked",
                (
                    jsonify(
                        {
                            "error": "Incorrect verification code. Maximum attempts reached; please start again.",
                            "remaining_attempts": 0,
                            "locked": True,
                        }
                    ),
                    429,
                ),
                0,
            )
        return (
            "mismatch",
            (
                jsonify(
                    {
                        "error": f"Invalid verification code. {remaining} attempt(s) remaining.",
                        "remaining_attempts": remaining,
                        "locked": False,
                    }
                ),
                401,
            ),
            remaining,
        )

    return "ok", None, max(0, max_attempts - attempts)


# ----------------------------------------------------------------------------
# FEATURE 1 & FEATURE 2: Authenticated Email Services Settings
# ----------------------------------------------------------------------------

@email_settings_bp.get("/email-settings")
@require_verified_session
def get_email_settings():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    try:
        data = _build_settings_summary(admin_client, user_id)
        return jsonify(data), 200
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return (
                jsonify(
                    {
                        "schema_ready": False,
                        "user_id": user_id,
                        "role": ctx["role"],
                        "primary_email": ctx["profile"]["email"],
                        "backup_email": None,
                        "backup_email_verified": False,
                        "verification_status": "NOT_ADDED",
                        "verification_status_label": "Not Added",
                        "pending_primary_change": None,
                        "pending_backup_verification": None,
                        "message": "Run backend/phase7_email_settings_migration.sql in Supabase SQL Editor to enable Email Services.",
                    }
                ),
                200,
            )
        return jsonify({"error": "Unable to load email settings right now."}), 500


@email_settings_bp.post("/email-settings/primary/initiate")
@require_verified_session
@rate_limit(max_requests=8, window_seconds=60, scope="email_primary_init")
def initiate_primary_email_change():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    body = _json_body()
    new_email = str(body.get("new_email", "")).strip().lower()
    current_password = str(body.get("current_password", ""))

    if err := _validate_email(new_email):
        return jsonify({"error": err}), 400
    if not current_password:
        return jsonify({"error": "Current password is required to verify your identity."}), 400

    try:
        public_client = create_public_client()
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    try:
        profile = _fetch_email_profile(admin_client, user_id)
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return jsonify({"error": "Database migration phase7_email_settings_migration.sql is required first."}), 503
        return jsonify({"error": "Unable to verify account details."}), 500

    if not profile:
        return jsonify({"error": "Account profile not found."}), 404

    old_email = str(profile["email"]).strip().lower()
    if new_email == old_email:
        return jsonify({"error": "New email must be different from your current registered email."}), 400

    own_backup = (profile.get("backup_email") or "").strip().lower()
    if own_backup and new_email == own_backup:
        return (
            jsonify(
                {
                    "error": "New primary email cannot match your configured backup email. Remove or change your backup email first."
                }
            ),
            400,
        )

    if not _verify_current_password(public_client, admin_client, old_email, current_password):
        return jsonify({"error": "Current password is incorrect."}), 401

    conflict_msg, conflict_code = _check_email_available_for_primary(
        admin_client, new_email, exclude_user_id=user_id
    )
    if conflict_msg:
        return jsonify({"error": conflict_msg}), conflict_code

    _cancel_pending_requests(admin_client, user_id, "PRIMARY_CHANGE")

    otp_code = _generate_otp()
    email_service.prewarm_smtp_connection()
    req_row = _create_otp_request(
        admin_client,
        user_id=user_id,
        purpose="PRIMARY_CHANGE",
        target_email=new_email,
        previous_email=old_email,
        otp_code=otp_code,
    )

    try:
        email_service.send_email_verification_otp_email(
            to_email=new_email,
            username=profile["username"],
            otp_code=otp_code,
            expiry_seconds=_otp_expiry_seconds(),
            purpose_title="Verify New Primary Email",
            context_summary=(
                f"Enter this verification code in ClarifyAI Settings to confirm {new_email} "
                "as your new primary registered email."
            ),
            role=profile.get("role") or ctx["role"],
        )
    except email_service.EmailSendError:
        admin_client.table("email_verification_requests").update(
            {"verification_status": "CANCELLED", "updated_at": _now_iso()}
        ).eq("id", str(req_row["id"])).execute()
        return jsonify({"error": "Unable to send verification code to the new email address. Please retry.", "retryable": True}), 503

    _dispatch_nonblocking(
        email_service.send_primary_email_change_initiated_email,
        _REAL_SEND_CHANGE_INIT,
        to_old_email=old_email,
        username=profile["username"],
        new_email=new_email,
        formatted_ist_time=_ist_formatted(),
        role=profile.get("role") or ctx["role"],
    )

    return (
        jsonify(
            {
                "message": f"Verification code sent to {new_email}. Enter it to complete your primary email change.",
                "request_id": req_row["id"],
                "new_email": new_email,
                "expires_in_seconds": _otp_expiry_seconds(),
                "resend_cooldown_seconds": _resend_cooldown_seconds(),
                "max_attempts": _max_otp_attempts(),
                "settings": _build_settings_summary(admin_client, user_id),
            }
        ),
        200,
    )


@email_settings_bp.post("/email-settings/primary/verify")
@require_verified_session
@rate_limit(max_requests=12, window_seconds=60, scope="email_primary_verify")
def verify_primary_email_change():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    body = _json_body()
    request_id = str(body.get("request_id", "")).strip()
    otp_code = str(body.get("otp", "")).strip()

    if not request_id or not otp_code:
        return jsonify({"error": "Verification request ID and OTP code are required."}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    rows = (
        admin_client.table("email_verification_requests")
        .select("*")
        .eq("id", request_id)
        .eq("user_id", user_id)
        .eq("purpose", "PRIMARY_CHANGE")
        .limit(1)
        .execute()
        .data
        or []
    )
    if not rows:
        return jsonify({"error": "Email verification request not found."}), 404

    req_row = rows[0]
    outcome, err_resp, _ = _verify_challenge_attempt(admin_client, req_row, otp_code)
    if err_resp is not None:
        return err_resp

    profile = _fetch_email_profile(admin_client, user_id)
    if not profile:
        return jsonify({"error": "Account profile not found."}), 404

    old_email = str(profile["email"]).strip().lower()
    new_email = str(req_row["target_email"]).strip().lower()
    own_backup = (profile.get("backup_email") or "").strip().lower()
    if own_backup and new_email == own_backup:
        return jsonify({"error": "New primary email cannot match your backup email."}), 400

    ok, swap_err, swap_code = _apply_primary_email_change(
        admin_client, user_id, old_email, new_email
    )
    if not ok:
        return jsonify({"error": swap_err}), swap_code

    now_iso = _now_iso()
    admin_client.table("email_verification_requests").update(
        {
            "verification_status": "CONSUMED",
            "verified_at": now_iso,
            "updated_at": now_iso,
        }
    ).eq("id", request_id).execute()

    ist_now = _ist_formatted()
    role = profile.get("role") or ctx["role"]
    _dispatch_nonblocking(
        email_service.send_primary_email_changed_email,
        _REAL_SEND_CHANGED,
        to_email=new_email,
        username=profile["username"],
        old_email=old_email,
        new_email=new_email,
        formatted_ist_time=ist_now,
        role=role,
        is_recovery=False,
    )
    _dispatch_nonblocking(
        email_service.send_primary_email_changed_email,
        _REAL_SEND_CHANGED,
        to_email=old_email,
        username=profile["username"],
        old_email=old_email,
        new_email=new_email,
        formatted_ist_time=ist_now,
        role=role,
        is_recovery=False,
    )
    _safe_notify(
        admin_client,
        user_id,
        "EMAIL_PRIMARY_CHANGED",
        "Primary email updated",
        f"Your primary login and notification email is now {new_email}.",
    )

    updated_profile = _fetch_email_profile(admin_client, user_id) or {**profile, "email": new_email}
    return (
        jsonify(
            {
                "message": f"Primary registered email updated to {new_email}. All future logins and notifications will use this address.",
                "primary_email": new_email,
                "user": {
                    "id": updated_profile["id"],
                    "username": updated_profile["username"],
                    "email": updated_profile["email"],
                    "role": updated_profile["role"],
                },
                "settings": _build_settings_summary(admin_client, user_id),
            }
        ),
        200,
    )


@email_settings_bp.post("/email-settings/primary/resend")
@require_verified_session
@rate_limit(max_requests=6, window_seconds=60, scope="email_primary_resend")
def resend_primary_email_otp():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    body = _json_body()
    request_id = str(body.get("request_id", "")).strip()
    if not request_id:
        return jsonify({"error": "Verification request ID is required."}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    rows = (
        admin_client.table("email_verification_requests")
        .select("*")
        .eq("id", request_id)
        .eq("user_id", user_id)
        .eq("purpose", "PRIMARY_CHANGE")
        .limit(1)
        .execute()
        .data
        or []
    )
    if not rows:
        return jsonify({"error": "Pending email change request not found."}), 404

    req_row = _expire_if_needed(admin_client, rows[0])
    if req_row.get("verification_status") != "PENDING":
        return jsonify({"error": "This verification request is no longer active."}), 400

    wait_secs = _seconds_until_resend(req_row)
    if wait_secs > 0:
        return (
            jsonify(
                {
                    "error": f"Please wait {wait_secs} seconds before requesting another code.",
                    "retry_after": wait_secs,
                }
            ),
            429,
        )

    profile = _fetch_email_profile(admin_client, user_id)
    if not profile:
        return jsonify({"error": "Account profile not found."}), 404

    new_otp = _generate_otp()
    email_service.prewarm_smtp_connection()
    try:
        email_service.send_email_verification_otp_email(
            to_email=req_row["target_email"],
            username=profile["username"],
            otp_code=new_otp,
            expiry_seconds=_otp_expiry_seconds(),
            purpose_title="Verify New Primary Email",
            context_summary=(
                f"Use this refreshed code to confirm {req_row['target_email']} as your new primary ClarifyAI email."
            ),
            role=profile.get("role") or ctx["role"],
        )
    except email_service.EmailSendError:
        return jsonify({"error": "Unable to resend verification code. Please try again.", "retryable": True}), 503

    _refresh_otp_request(admin_client, request_id, new_otp)
    return (
        jsonify(
            {
                "message": f"A new verification code was sent to {req_row['target_email']}.",
                "expires_in_seconds": _otp_expiry_seconds(),
                "resend_cooldown_seconds": _resend_cooldown_seconds(),
                "max_attempts": _max_otp_attempts(),
                "settings": _build_settings_summary(admin_client, user_id),
            }
        ),
        200,
    )


@email_settings_bp.post("/email-settings/primary/cancel")
@require_verified_session
def cancel_primary_email_change():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    try:
        admin_client = create_admin_client()
        _cancel_pending_requests(admin_client, user_id, "PRIMARY_CHANGE")
        return (
            jsonify(
                {
                    "message": "Pending primary email change cancelled.",
                    "settings": _build_settings_summary(admin_client, user_id),
                }
            ),
            200,
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception:
        return jsonify({"error": "Unable to cancel pending request right now."}), 500


@email_settings_bp.post("/email-settings/backup/initiate")
@require_verified_session
@rate_limit(max_requests=8, window_seconds=60, scope="email_backup_init")
def initiate_backup_email():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    body = _json_body()
    backup_email = str(body.get("backup_email", "")).strip().lower()
    current_password = str(body.get("current_password", ""))

    if err := _validate_email(backup_email):
        return jsonify({"error": err}), 400
    if not current_password:
        return jsonify({"error": "Current password is required before configuring a backup email."}), 400

    try:
        public_client = create_public_client()
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    try:
        profile = _fetch_email_profile(admin_client, user_id)
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return jsonify({"error": "Database migration phase7_email_settings_migration.sql is required first."}), 503
        return jsonify({"error": "Unable to verify account details."}), 500

    if not profile:
        return jsonify({"error": "Account profile not found."}), 404

    primary_email = str(profile["email"]).strip().lower()
    if backup_email == primary_email:
        return jsonify({"error": "Backup email must be different from your primary registered email."}), 400

    if (
        profile.get("backup_email")
        and str(profile["backup_email"]).strip().lower() == backup_email
        and profile.get("backup_email_verified")
    ):
        return jsonify({"error": "This backup email is already verified on your account."}), 400

    if not _verify_current_password(public_client, admin_client, primary_email, current_password):
        return jsonify({"error": "Current password is incorrect."}), 401

    conflict_msg, conflict_code = _check_email_available_for_backup(
        admin_client, backup_email, own_user_id=user_id
    )
    if conflict_msg:
        return jsonify({"error": conflict_msg}), conflict_code

    previous_backup = profile.get("backup_email")
    was_verified = bool(profile.get("backup_email_verified"))

    _cancel_pending_requests(admin_client, user_id, "BACKUP_VERIFY")
    otp_code = _generate_otp()
    email_service.prewarm_smtp_connection()
    req_row = _create_otp_request(
        admin_client,
        user_id=user_id,
        purpose="BACKUP_VERIFY",
        target_email=backup_email,
        previous_email=previous_backup,
        otp_code=otp_code,
    )

    try:
        email_service.send_email_verification_otp_email(
            to_email=backup_email,
            username=profile["username"],
            otp_code=otp_code,
            expiry_seconds=_otp_expiry_seconds(),
            purpose_title="Verify Backup Recovery Email",
            context_summary=(
                "Enter this code in ClarifyAI Email Services to verify this address as your account backup recovery email."
            ),
            role=profile.get("role") or ctx["role"],
        )
    except email_service.EmailSendError:
        admin_client.table("email_verification_requests").update(
            {"verification_status": "CANCELLED", "updated_at": _now_iso()}
        ).eq("id", str(req_row["id"])).execute()
        return jsonify({"error": "Unable to send verification code to backup email. Please retry.", "retryable": True}), 503

    # Store pending backup email cleanly without marking it verified or changing primary email
    admin_client.table("profiles").update(
        {
            "backup_email": backup_email,
            "backup_email_verified": False,
            "backup_email_verified_at": None,
            "updated_at": _now_iso(),
        }
    ).eq("id", user_id).execute()

    role = profile.get("role") or ctx["role"]
    ist_now = _ist_formatted()
    event_heading = "Backup Email Update Initiated" if previous_backup else "Backup Email Added"
    summary_text = (
        f"You requested to {'replace your previous backup email with' if previous_backup else 'add'} "
        f"{backup_email} as a backup recovery email. Verification via OTP is still pending."
    )
    _dispatch_nonblocking(
        email_service.send_backup_email_event_email,
        _REAL_SEND_BACKUP_EVENT,
        to_email=primary_email,
        username=profile["username"],
        backup_email=backup_email,
        event_heading=event_heading,
        summary_text=summary_text,
        formatted_ist_time=ist_now,
        role=role,
    )
    if was_verified and previous_backup and previous_backup.lower() != backup_email:
        _dispatch_nonblocking(
            email_service.send_backup_email_event_email,
            _REAL_SEND_BACKUP_EVENT,
            to_email=previous_backup,
            username=profile["username"],
            backup_email=previous_backup,
            event_heading="Backup Email Replaced",
            summary_text="This email was replaced as the backup recovery address on your ClarifyAI account.",
            formatted_ist_time=ist_now,
            role=role,
        )

    return (
        jsonify(
            {
                "message": f"Verification code sent to {backup_email}. Enter it to mark your backup email as Verified.",
                "request_id": req_row["id"],
                "backup_email": backup_email,
                "expires_in_seconds": _otp_expiry_seconds(),
                "resend_cooldown_seconds": _resend_cooldown_seconds(),
                "max_attempts": _max_otp_attempts(),
                "settings": _build_settings_summary(admin_client, user_id),
            }
        ),
        200,
    )


@email_settings_bp.post("/email-settings/backup/verify")
@require_verified_session
@rate_limit(max_requests=12, window_seconds=60, scope="email_backup_verify")
def verify_backup_email():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    body = _json_body()
    request_id = str(body.get("request_id", "")).strip()
    otp_code = str(body.get("otp", "")).strip()

    if not request_id or not otp_code:
        return jsonify({"error": "Verification request ID and OTP code are required."}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    rows = (
        admin_client.table("email_verification_requests")
        .select("*")
        .eq("id", request_id)
        .eq("user_id", user_id)
        .eq("purpose", "BACKUP_VERIFY")
        .limit(1)
        .execute()
        .data
        or []
    )
    if not rows:
        return jsonify({"error": "Backup email verification request not found."}), 404

    req_row = rows[0]
    _, err_resp, _ = _verify_challenge_attempt(admin_client, req_row, otp_code)
    if err_resp is not None:
        return err_resp

    profile = _fetch_email_profile(admin_client, user_id)
    if not profile:
        return jsonify({"error": "Account profile not found."}), 404

    backup_email = str(req_row["target_email"]).strip().lower()
    primary_email = str(profile["email"]).strip().lower()
    if backup_email == primary_email:
        return jsonify({"error": "Backup email must be different from your primary registered email."}), 400

    conflict_msg, conflict_code = _check_email_available_for_backup(
        admin_client, backup_email, own_user_id=user_id
    )
    if conflict_msg:
        return jsonify({"error": conflict_msg}), conflict_code

    now_iso = _now_iso()
    admin_client.table("profiles").update(
        {
            "backup_email": backup_email,
            "backup_email_verified": True,
            "backup_email_verified_at": now_iso,
            "updated_at": now_iso,
        }
    ).eq("id", user_id).execute()

    admin_client.table("email_verification_requests").update(
        {
            "verification_status": "CONSUMED",
            "verified_at": now_iso,
            "updated_at": now_iso,
        }
    ).eq("id", request_id).execute()

    role = profile.get("role") or ctx["role"]
    ist_now = _ist_formatted()
    _dispatch_nonblocking(
        email_service.send_backup_email_event_email,
        _REAL_SEND_BACKUP_EVENT,
        to_email=primary_email,
        username=profile["username"],
        backup_email=backup_email,
        event_heading="Backup Email Verified",
        summary_text=f"{backup_email} is now verified and active for ClarifyAI account recovery.",
        formatted_ist_time=ist_now,
        role=role,
    )
    _dispatch_nonblocking(
        email_service.send_backup_email_event_email,
        _REAL_SEND_BACKUP_EVENT,
        to_email=backup_email,
        username=profile["username"],
        backup_email=backup_email,
        event_heading="Backup Email Verified",
        summary_text="Your email address has been verified as the recovery backup email for your ClarifyAI account.",
        formatted_ist_time=ist_now,
        role=role,
    )
    _safe_notify(
        admin_client,
        user_id,
        "EMAIL_BACKUP_VERIFIED",
        "Backup email verified",
        f"{backup_email} is now verified for account recovery.",
    )

    return (
        jsonify(
            {
                "message": f"{backup_email} has been verified as your backup recovery email.",
                "settings": _build_settings_summary(admin_client, user_id),
            }
        ),
        200,
    )


@email_settings_bp.post("/email-settings/backup/resend")
@require_verified_session
@rate_limit(max_requests=6, window_seconds=60, scope="email_backup_resend")
def resend_backup_email_otp():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    body = _json_body()
    request_id = str(body.get("request_id", "")).strip()
    if not request_id:
        return jsonify({"error": "Verification request ID is required."}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    rows = (
        admin_client.table("email_verification_requests")
        .select("*")
        .eq("id", request_id)
        .eq("user_id", user_id)
        .eq("purpose", "BACKUP_VERIFY")
        .limit(1)
        .execute()
        .data
        or []
    )
    if not rows:
        return jsonify({"error": "Pending backup email verification request not found."}), 404

    req_row = _expire_if_needed(admin_client, rows[0])
    if req_row.get("verification_status") != "PENDING":
        return jsonify({"error": "This verification request is no longer active."}), 400

    wait_secs = _seconds_until_resend(req_row)
    if wait_secs > 0:
        return (
            jsonify(
                {
                    "error": f"Please wait {wait_secs} seconds before requesting another code.",
                    "retry_after": wait_secs,
                }
            ),
            429,
        )

    profile = _fetch_email_profile(admin_client, user_id)
    if not profile:
        return jsonify({"error": "Account profile not found."}), 404

    new_otp = _generate_otp()
    email_service.prewarm_smtp_connection()
    try:
        email_service.send_email_verification_otp_email(
            to_email=req_row["target_email"],
            username=profile["username"],
            otp_code=new_otp,
            expiry_seconds=_otp_expiry_seconds(),
            purpose_title="Verify Backup Recovery Email",
            context_summary="Use this refreshed verification code to verify your ClarifyAI backup recovery email.",
            role=profile.get("role") or ctx["role"],
        )
    except email_service.EmailSendError:
        return jsonify({"error": "Unable to resend verification code. Please try again.", "retryable": True}), 503

    _refresh_otp_request(admin_client, request_id, new_otp)
    return (
        jsonify(
            {
                "message": f"A new verification code was sent to {req_row['target_email']}.",
                "expires_in_seconds": _otp_expiry_seconds(),
                "resend_cooldown_seconds": _resend_cooldown_seconds(),
                "max_attempts": _max_otp_attempts(),
                "settings": _build_settings_summary(admin_client, user_id),
            }
        ),
        200,
    )


@email_settings_bp.post("/email-settings/backup/remove")
@require_verified_session
@rate_limit(max_requests=8, window_seconds=60, scope="email_backup_remove")
def remove_backup_email():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    body = _json_body()
    current_password = str(body.get("current_password", ""))

    if not current_password:
        return jsonify({"error": "Current password is required to remove your backup email."}), 400

    try:
        public_client = create_public_client()
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    profile = _fetch_email_profile(admin_client, user_id)
    if not profile:
        return jsonify({"error": "Account profile not found."}), 404

    primary_email = str(profile["email"]).strip().lower()
    old_backup = profile.get("backup_email")
    was_verified = bool(profile.get("backup_email_verified"))

    if not _verify_current_password(public_client, admin_client, primary_email, current_password):
        return jsonify({"error": "Current password is incorrect."}), 401

    _cancel_pending_requests(admin_client, user_id, "BACKUP_VERIFY")
    admin_client.table("profiles").update(
        {
            "backup_email": None,
            "backup_email_verified": False,
            "backup_email_verified_at": None,
            "updated_at": _now_iso(),
        }
    ).eq("id", user_id).execute()

    if old_backup:
        ist_now = _ist_formatted()
        role = profile.get("role") or ctx["role"]
        _dispatch_nonblocking(
            email_service.send_backup_email_event_email,
            _REAL_SEND_BACKUP_EVENT,
            to_email=primary_email,
            username=profile["username"],
            backup_email=old_backup,
            event_heading="Backup Email Removed",
            summary_text=f"Backup recovery email {old_backup} was removed from your ClarifyAI account.",
            formatted_ist_time=ist_now,
            role=role,
        )
        if was_verified:
            _dispatch_nonblocking(
                email_service.send_backup_email_event_email,
                _REAL_SEND_BACKUP_EVENT,
                to_email=old_backup,
                username=profile["username"],
                backup_email=old_backup,
                event_heading="Backup Email Removed",
                summary_text="This address was removed as the backup recovery email on your ClarifyAI account.",
                formatted_ist_time=ist_now,
                role=role,
            )
        _safe_notify(
            admin_client,
            user_id,
            "EMAIL_BACKUP_REMOVED",
            "Backup email removed",
            f"Backup recovery email {old_backup} was removed from your account.",
        )

    return (
        jsonify(
            {
                "message": "Backup email removed.",
                "settings": _build_settings_summary(admin_client, user_id),
            }
        ),
        200,
    )


# ----------------------------------------------------------------------------
# FEATURE 3: Account Recovery via Verified Backup Email (Zero Account Enumeration)
# ----------------------------------------------------------------------------

_NEUTRAL_RECOVERY_MSG = (
    "If this verified backup email matches an account, a time-limited verification code has been sent."
)


@email_settings_bp.post("/recovery/initiate")
@rate_limit(max_requests=6, window_seconds=60, scope="recovery_initiate")
def initiate_account_recovery():
    body = _json_body()
    backup_email = str(body.get("backup_email", "")).strip().lower()
    if err := _validate_email(backup_email):
        return jsonify({"error": err}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    try:
        matched_rows = (
            admin_client.table("profiles")
            .select("id, username, email, role, backup_email, backup_email_verified")
            .ilike("backup_email", backup_email)
            .eq("backup_email_verified", True)
            .limit(1)
            .execute()
            .data
            or []
        )
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return jsonify({"error": "Account recovery schema migration is not installed yet."}), 503
        return jsonify({"error": "Unable to process recovery request right now."}), 500

    profile = matched_rows[0] if matched_rows else None
    otp_code = _generate_otp()

    if profile:
        _cancel_pending_requests(admin_client, str(profile["id"]), "RECOVERY_BACKUP_OTP")
        email_service.prewarm_smtp_connection()
        req_row = _create_otp_request(
            admin_client,
            user_id=str(profile["id"]),
            purpose="RECOVERY_BACKUP_OTP",
            target_email=backup_email,
            previous_email=profile["email"],
            otp_code=otp_code,
        )
        try:
            email_service.send_email_verification_otp_email(
                to_email=backup_email,
                username=profile["username"],
                otp_code=otp_code,
                expiry_seconds=_otp_expiry_seconds(),
                purpose_title="Account Recovery Verification",
                context_summary=(
                    "Enter this one-time code on ClarifyAI Account Recovery to verify your backup email "
                    "and establish a new primary registered email address."
                ),
                role=profile.get("role") or "client",
            )
        except email_service.EmailSendError:
            admin_client.table("email_verification_requests").update(
                {"verification_status": "CANCELLED", "updated_at": _now_iso()}
            ).eq("id", str(req_row["id"])).execute()
            return jsonify({"error": "Unable to send recovery code right now. Please try again.", "retryable": True}), 503

        _dispatch_nonblocking(
            email_service.send_account_recovery_alert_email,
            _REAL_SEND_RECOVERY_ALERT,
            to_email=profile["email"],
            username=profile["username"],
            event_heading="Account Recovery Initiated",
            summary_text=(
                f"Account recovery was started using your verified backup email ({backup_email}). "
                "Your primary email remains unchanged unless both the backup OTP and new email OTP are verified."
            ),
            formatted_ist_time=_ist_formatted(),
        )
    else:
        # Unmatched or unverified backup email: create decoy challenge (no email sent, identical response shape)
        req_row = _create_otp_request(
            admin_client,
            user_id=None,
            purpose="RECOVERY_BACKUP_OTP",
            target_email=backup_email,
            previous_email=None,
            otp_code=secrets.token_hex(16),
        )

    return (
        jsonify(
            {
                "message": _NEUTRAL_RECOVERY_MSG,
                "recovery_token": req_row["id"],
                "expires_in_seconds": _otp_expiry_seconds(),
                "resend_cooldown_seconds": _resend_cooldown_seconds(),
                "max_attempts": _max_otp_attempts(),
            }
        ),
        200,
    )


@email_settings_bp.post("/recovery/resend-backup-otp")
@rate_limit(max_requests=5, window_seconds=60, scope="recovery_resend")
def resend_recovery_backup_otp():
    body = _json_body()
    recovery_token = str(body.get("recovery_token", "")).strip()
    if not recovery_token:
        return jsonify({"error": "Recovery session token is required."}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    rows = (
        admin_client.table("email_verification_requests")
        .select("*")
        .eq("id", recovery_token)
        .eq("purpose", "RECOVERY_BACKUP_OTP")
        .limit(1)
        .execute()
        .data
        or []
    )
    if not rows:
        return jsonify({"error": "Recovery session not found. Please start again."}), 400

    req_row = _expire_if_needed(admin_client, rows[0])
    if req_row.get("verification_status") != "PENDING":
        return jsonify({"error": "Recovery session has expired or is no longer valid."}), 400

    wait_secs = _seconds_until_resend(req_row)
    if wait_secs > 0:
        return (
            jsonify(
                {
                    "error": f"Please wait {wait_secs} seconds before requesting another code.",
                    "retry_after": wait_secs,
                }
            ),
            429,
        )

    uid = req_row.get("user_id")
    if uid:
        profile = _fetch_email_profile(admin_client, str(uid))
        if (
            not profile
            or not profile.get("backup_email_verified")
            or (profile.get("backup_email") or "").strip().lower() != str(req_row["target_email"]).strip().lower()
        ):
            _refresh_otp_request(admin_client, recovery_token, secrets.token_hex(16))
        else:
            new_otp = _generate_otp()
            email_service.prewarm_smtp_connection()
            try:
                email_service.send_email_verification_otp_email(
                    to_email=req_row["target_email"],
                    username=profile["username"],
                    otp_code=new_otp,
                    expiry_seconds=_otp_expiry_seconds(),
                    purpose_title="Account Recovery Verification",
                    context_summary="Use this refreshed recovery verification code to continue recovering your ClarifyAI account.",
                    role=profile.get("role") or "client",
                )
            except email_service.EmailSendError:
                return jsonify({"error": "Unable to resend recovery code right now. Please try again.", "retryable": True}), 503
            _refresh_otp_request(admin_client, recovery_token, new_otp)
    else:
        _refresh_otp_request(admin_client, recovery_token, secrets.token_hex(16))

    return (
        jsonify(
            {
                "message": _NEUTRAL_RECOVERY_MSG,
                "expires_in_seconds": _otp_expiry_seconds(),
                "resend_cooldown_seconds": _resend_cooldown_seconds(),
                "max_attempts": _max_otp_attempts(),
            }
        ),
        200,
    )


@email_settings_bp.post("/recovery/verify-backup-otp")
@rate_limit(max_requests=10, window_seconds=60, scope="recovery_verify_backup")
def verify_recovery_backup_otp():
    body = _json_body()
    recovery_token = str(body.get("recovery_token", "")).strip()
    otp_code = str(body.get("otp", "")).strip()

    if not recovery_token or not otp_code:
        return jsonify({"error": "Recovery session token and OTP code are required."}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    rows = (
        admin_client.table("email_verification_requests")
        .select("*")
        .eq("id", recovery_token)
        .eq("purpose", "RECOVERY_BACKUP_OTP")
        .limit(1)
        .execute()
        .data
        or []
    )
    if not rows:
        return jsonify({"error": "Recovery session not found. Please start again."}), 400

    req_row = rows[0]
    _, err_resp, _ = _verify_challenge_attempt(admin_client, req_row, otp_code)
    if err_resp is not None:
        return err_resp

    user_id = str(req_row["user_id"])
    profile = _fetch_email_profile(admin_client, user_id)
    if (
        not profile
        or not profile.get("backup_email_verified")
        or (profile.get("backup_email") or "").strip().lower() != str(req_row["target_email"]).strip().lower()
    ):
        return jsonify({"error": "Backup email verification is no longer valid for this account."}), 400

    raw_grant = secrets.token_urlsafe(32)
    now = _now_utc()
    grant_exp = now + timedelta(seconds=_RECOVERY_GRANT_TTL_SECONDS)
    admin_client.table("email_verification_requests").update(
        {
            "verification_status": "VERIFIED",
            "verified_at": now.isoformat(),
            "grant_token_hash": _hash_grant_token(raw_grant),
            "grant_expires_at": grant_exp.isoformat(),
            "updated_at": now.isoformat(),
        }
    ).eq("id", recovery_token).execute()

    return (
        jsonify(
            {
                "message": "Backup email verified. Enter the new primary email address you want to use for your account.",
                "recovery_grant_token": raw_grant,
                "expires_in_seconds": _RECOVERY_GRANT_TTL_SECONDS,
            }
        ),
        200,
    )


def _find_active_recovery_grant(admin_client, raw_grant: str) -> tuple[dict | None, tuple | None]:
    if not raw_grant:
        return None, (jsonify({"error": "Recovery authorization token is required."}), 400)
    grant_hash = _hash_grant_token(raw_grant)
    rows = (
        admin_client.table("email_verification_requests")
        .select("*")
        .eq("grant_token_hash", grant_hash)
        .eq("purpose", "RECOVERY_BACKUP_OTP")
        .limit(1)
        .execute()
        .data
        or []
    )
    if not rows:
        return None, (jsonify({"error": "Recovery session is invalid or expired."}), 401)
    row = rows[0]
    if row.get("grant_consumed_at") or row.get("verification_status") != "VERIFIED":
        return None, (jsonify({"error": "Recovery authorization was already used."}), 400)
    if _now_utc() > _parse_iso(row.get("grant_expires_at")):
        admin_client.table("email_verification_requests").update(
            {"verification_status": "EXPIRED", "updated_at": _now_iso()}
        ).eq("id", str(row["id"])).execute()
        return None, (jsonify({"error": "Recovery session expired. Please verify your backup email again."}), 400)
    return row, None


@email_settings_bp.post("/recovery/new-email/initiate")
@rate_limit(max_requests=6, window_seconds=60, scope="recovery_new_email_init")
def initiate_recovery_new_primary():
    body = _json_body()
    raw_grant = str(body.get("recovery_grant_token", "")).strip()
    new_email = str(body.get("new_email", "")).strip().lower()

    if err := _validate_email(new_email):
        return jsonify({"error": err}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    grant_row, err_resp = _find_active_recovery_grant(admin_client, raw_grant)
    if err_resp is not None:
        return err_resp

    user_id = str(grant_row["user_id"])
    profile = _fetch_email_profile(admin_client, user_id)
    if not profile or not profile.get("backup_email_verified"):
        return jsonify({"error": "Account recovery could not be completed."}), 400

    backup_email = (profile.get("backup_email") or "").strip().lower()
    if backup_email and new_email == backup_email:
        return (
            jsonify(
                {
                    "error": "New primary email must be different from your verified backup recovery email."
                }
            ),
            400,
        )

    conflict_msg, conflict_code = _check_email_available_for_primary(
        admin_client, new_email, exclude_user_id=user_id
    )
    if conflict_msg:
        return jsonify({"error": conflict_msg}), conflict_code

    _cancel_pending_requests(admin_client, user_id, "RECOVERY_NEW_PRIMARY")
    otp_code = _generate_otp()
    email_service.prewarm_smtp_connection()
    req_row = _create_otp_request(
        admin_client,
        user_id=user_id,
        purpose="RECOVERY_NEW_PRIMARY",
        target_email=new_email,
        previous_email=profile["email"],
        otp_code=otp_code,
        parent_request_id=str(grant_row["id"]),
    )

    try:
        email_service.send_email_verification_otp_email(
            to_email=new_email,
            username=profile["username"],
            otp_code=otp_code,
            expiry_seconds=_otp_expiry_seconds(),
            purpose_title="Verify New Primary Email (Recovery)",
            context_summary=(
                f"Enter this code to confirm ownership of {new_email} and complete recovery of your ClarifyAI account."
            ),
            role=profile.get("role") or "client",
        )
    except email_service.EmailSendError:
        admin_client.table("email_verification_requests").update(
            {"verification_status": "CANCELLED", "updated_at": _now_iso()}
        ).eq("id", str(req_row["id"])).execute()
        return jsonify({"error": "Unable to send verification code to the new email address. Please retry.", "retryable": True}), 503

    return (
        jsonify(
            {
                "message": f"Verification code sent to {new_email}. Enter it to finish recovering your account.",
                "new_email_token": req_row["id"],
                "new_email": new_email,
                "expires_in_seconds": _otp_expiry_seconds(),
                "resend_cooldown_seconds": _resend_cooldown_seconds(),
                "max_attempts": _max_otp_attempts(),
            }
        ),
        200,
    )


@email_settings_bp.post("/recovery/new-email/resend")
@rate_limit(max_requests=5, window_seconds=60, scope="recovery_new_email_resend")
def resend_recovery_new_primary_otp():
    body = _json_body()
    raw_grant = str(body.get("recovery_grant_token", "")).strip()
    new_email_token = str(body.get("new_email_token", "")).strip()
    if not new_email_token:
        return jsonify({"error": "Verification token is required."}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    grant_row, err_resp = _find_active_recovery_grant(admin_client, raw_grant)
    if err_resp is not None:
        return err_resp

    rows = (
        admin_client.table("email_verification_requests")
        .select("*")
        .eq("id", new_email_token)
        .eq("user_id", str(grant_row["user_id"]))
        .eq("purpose", "RECOVERY_NEW_PRIMARY")
        .limit(1)
        .execute()
        .data
        or []
    )
    if not rows:
        return jsonify({"error": "New email verification session not found."}), 404

    req_row = _expire_if_needed(admin_client, rows[0])
    if req_row.get("verification_status") != "PENDING":
        return jsonify({"error": "This verification session is no longer active."}), 400

    wait_secs = _seconds_until_resend(req_row)
    if wait_secs > 0:
        return (
            jsonify(
                {
                    "error": f"Please wait {wait_secs} seconds before requesting another code.",
                    "retry_after": wait_secs,
                }
            ),
            429,
        )

    profile = _fetch_email_profile(admin_client, str(grant_row["user_id"]))
    if not profile:
        return jsonify({"error": "Account profile not found."}), 404

    new_otp = _generate_otp()
    email_service.prewarm_smtp_connection()
    try:
        email_service.send_email_verification_otp_email(
            to_email=req_row["target_email"],
            username=profile["username"],
            otp_code=new_otp,
            expiry_seconds=_otp_expiry_seconds(),
            purpose_title="Verify New Primary Email (Recovery)",
            context_summary="Use this refreshed verification code to complete your ClarifyAI account recovery.",
            role=profile.get("role") or "client",
        )
    except email_service.EmailSendError:
        return jsonify({"error": "Unable to resend verification code. Please try again.", "retryable": True}), 503

    _refresh_otp_request(admin_client, new_email_token, new_otp)
    return (
        jsonify(
            {
                "message": f"A new verification code was sent to {req_row['target_email']}.",
                "expires_in_seconds": _otp_expiry_seconds(),
                "resend_cooldown_seconds": _resend_cooldown_seconds(),
                "max_attempts": _max_otp_attempts(),
            }
        ),
        200,
    )


@email_settings_bp.post("/recovery/new-email/verify")
@rate_limit(max_requests=10, window_seconds=60, scope="recovery_new_email_verify")
def verify_recovery_new_primary():
    body = _json_body()
    raw_grant = str(body.get("recovery_grant_token", "")).strip()
    new_email_token = str(body.get("new_email_token", "")).strip()
    otp_code = str(body.get("otp", "")).strip()

    if not raw_grant or not new_email_token or not otp_code:
        return jsonify({"error": "Recovery grant, verification token, and OTP are required."}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    grant_row, err_resp = _find_active_recovery_grant(admin_client, raw_grant)
    if err_resp is not None:
        return err_resp

    user_id = str(grant_row["user_id"])
    rows = (
        admin_client.table("email_verification_requests")
        .select("*")
        .eq("id", new_email_token)
        .eq("user_id", user_id)
        .eq("purpose", "RECOVERY_NEW_PRIMARY")
        .limit(1)
        .execute()
        .data
        or []
    )
    if not rows:
        return jsonify({"error": "New email verification session not found."}), 404

    req_row = rows[0]
    _, challenge_err, _ = _verify_challenge_attempt(admin_client, req_row, otp_code)
    if challenge_err is not None:
        return challenge_err

    profile = _fetch_email_profile(admin_client, user_id)
    if not profile:
        return jsonify({"error": "Account profile not found."}), 404

    old_email = str(profile["email"]).strip().lower()
    new_email = str(req_row["target_email"]).strip().lower()
    backup_email = (profile.get("backup_email") or "").strip().lower()
    if backup_email and new_email == backup_email:
        return jsonify({"error": "New primary email must differ from your backup email."}), 400

    ok, swap_err, swap_code = _apply_primary_email_change(
        admin_client, user_id, old_email, new_email
    )
    if not ok:
        return jsonify({"error": swap_err}), swap_code

    now_iso = _now_iso()
    admin_client.table("email_verification_requests").update(
        {
            "verification_status": "CONSUMED",
            "verified_at": now_iso,
            "updated_at": now_iso,
        }
    ).eq("id", new_email_token).execute()

    admin_client.table("email_verification_requests").update(
        {
            "verification_status": "CONSUMED",
            "grant_consumed_at": now_iso,
            "updated_at": now_iso,
        }
    ).eq("id", str(grant_row["id"])).execute()

    # Revoke all prior verified dashboard sessions after account recovery
    try:
        admin_client.table("verified_sessions").delete().eq("user_id", user_id).execute()
    except Exception:
        pass

    ist_now = _ist_formatted()
    role = profile.get("role") or "client"
    _dispatch_nonblocking(
        email_service.send_primary_email_changed_email,
        _REAL_SEND_CHANGED,
        to_email=new_email,
        username=profile["username"],
        old_email=old_email,
        new_email=new_email,
        formatted_ist_time=ist_now,
        role=role,
        is_recovery=True,
    )
    if backup_email:
        _dispatch_nonblocking(
            email_service.send_account_recovery_alert_email,
            _REAL_SEND_RECOVERY_ALERT,
            to_email=backup_email,
            username=profile["username"],
            event_heading="Account Recovery Completed",
            summary_text=f"Your ClarifyAI account was recovered and its primary email is now {new_email}.",
            formatted_ist_time=ist_now,
        )
    if old_email and old_email != new_email:
        _dispatch_nonblocking(
            email_service.send_account_recovery_alert_email,
            _REAL_SEND_RECOVERY_ALERT,
            to_email=old_email,
            username=profile["username"],
            event_heading="Account Recovered — Primary Email Changed",
            summary_text=(
                f"Account recovery was completed via your verified backup email. Primary login moved to {new_email}."
            ),
            formatted_ist_time=ist_now,
        )
    _safe_notify(
        admin_client,
        user_id,
        "ACCOUNT_RECOVERED",
        "Account recovery completed",
        f"Your primary email was updated to {new_email} via verified backup recovery.",
    )

    return (
        jsonify(
            {
                "message": "Account recovery complete! Your primary registered email has been updated. Please sign in with your new primary email.",
                "recovered_email": new_email,
                "role": role,
                "redirect_to": "/login",
            }
        ),
        200,
    )


# ----------------------------------------------------------------------------
# PHASE 8: In-Dashboard Password Management & Recovery
# ----------------------------------------------------------------------------

@email_settings_bp.post("/password/change")
@require_verified_session
@rate_limit(max_requests=6, window_seconds=60, scope="account_password_change")
def change_dashboard_password():
    ctx = g.auth_context
    profile = ctx["profile"]
    user_id = str(profile["id"])
    role = ctx["role"]
    current_session_id = str(ctx["session_id"])
    current_access_token = str(ctx["access_token"])

    body = _json_body()
    current_password = str(body.get("current_password", ""))
    new_password = str(body.get("new_password", ""))
    confirm_password = str(body.get("confirm_password", ""))

    if not current_password:
        return jsonify({"error": "Current password is required."}), 400
    if err := _validate_password(new_password):
        return jsonify({"error": err}), 400
    if not confirm_password:
        return jsonify({"error": "Please confirm your new password."}), 400
    if new_password != confirm_password:
        return jsonify({"error": "New password and confirmation do not match."}), 400
    if new_password == current_password:
        return (
            jsonify(
                {
                    "error": "New password must be different from your current password."
                }
            ),
            400,
        )

    try:
        public_client = create_public_client()
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    fresh_profile = _fetch_email_profile(admin_client, user_id) or profile
    primary_email = str(fresh_profile["email"]).strip().lower()
    username = fresh_profile.get("username") or profile.get("username") or "User"

    if not _verify_current_password(public_client, admin_client, primary_email, current_password):
        return jsonify({"error": "Current password is incorrect."}), 401

    try:
        admin_client.auth.admin.update_user_by_id(user_id, {"password": new_password})
    except AuthApiError as exc:
        return jsonify({"error": getattr(exc, "message", "Unable to update password.")}), 400
    except Exception:
        return jsonify({"error": "Unable to update password right now."}), 500

    # Safely invalidate ALL OTHER sessions while preserving the current session
    other_sessions_revoked = True
    try:
        admin_client.table("verified_sessions").delete().eq("user_id", user_id).neq(
            "session_id", current_session_id
        ).execute()
    except Exception:
        other_sessions_revoked = False

    try:
        admin_client.auth.admin.sign_out(current_access_token, "others")
    except Exception:
        pass

    ist_now = _ist_formatted()
    _dispatch_nonblocking(
        email_service.send_password_changed_email,
        _REAL_SEND_PWD_CHANGED,
        to_email=primary_email,
        username=username,
        formatted_ist_time=ist_now,
        role=role,
        via_recovery=False,
    )
    _safe_notify(
        admin_client,
        user_id,
        "PASSWORD_CHANGED",
        "Password changed successfully",
        "Your account password was updated in Settings and other active sessions were signed out.",
    )

    return (
        jsonify(
            {
                "message": "Your password has been updated. All other active sessions have been signed out.",
                "other_sessions_revoked": other_sessions_revoked,
                "current_session_preserved": True,
            }
        ),
        200,
    )


@email_settings_bp.post("/password/forgot")
@require_verified_session
@rate_limit(max_requests=5, window_seconds=60, scope="account_password_forgot")
def dashboard_forgot_password():
    """Send Supabase recovery email strictly to the verified primary email of the signed-in user."""
    ctx = g.auth_context
    profile = ctx["profile"]
    user_id = str(profile["id"])
    body = _json_body()

    if "email" in body or "backup_email" in body:
        return (
            jsonify(
                {
                    "error": "Dashboard password reset always uses your verified primary registered email."
                }
            ),
            400,
        )

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    fresh_profile = _fetch_email_profile(admin_client, user_id) or profile
    primary_email = str(fresh_profile["email"]).strip().lower()
    username = fresh_profile.get("username") or primary_email.split("@")[0]

    ok, err_code = send_recovery_email_for_account(admin_client, primary_email, username)
    if not ok:
        if err_code == "EMAIL_FAILED":
            return (
                jsonify(
                    {
                        "error": "Unable to send the password reset email right now. Please try again.",
                        "retryable": True,
                    }
                ),
                503,
            )
        return (
            jsonify(
                {
                    "error": "Unable to generate a password reset link right now. Please try again.",
                    "retryable": True,
                }
            ),
            503,
        )

    return (
        jsonify(
            {
                "message": (
                    "A password reset link has been sent to your registered primary email. "
                    "Completing that reset will establish a new password and sign out active sessions."
                ),
                "sent_to": primary_email,
            }
        ),
        200,
    )


# ----------------------------------------------------------------------------
# PHASE 8: Notification & Role-Specific Privacy Preferences
# ----------------------------------------------------------------------------

@email_settings_bp.get("/preferences")
@require_verified_session
def get_account_preferences():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    role = ctx["role"]
    try:
        admin_client = create_admin_client()
        data = get_user_preferences(admin_client, user_id, role)
        return jsonify(data), 200
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception:
        return jsonify({"error": "Unable to load preferences right now."}), 500


@email_settings_bp.put("/preferences/notifications")
@require_verified_session
@rate_limit(max_requests=25, window_seconds=60, scope="account_notif_prefs")
def save_notification_preferences():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    role = ctx["role"]
    body = _json_body()

    try:
        admin_client = create_admin_client()
        updated, err_msg, code = update_notification_preferences(
            admin_client, user_id, role, body
        )
        if err_msg:
            return jsonify({"error": err_msg}), code
        return jsonify({"message": "Notification preferences saved.", **updated}), 200
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return (
                jsonify(
                    {
                        "error": "Database migration phase8_account_settings_migration.sql is required first.",
                        "code": "SCHEMA_MISSING",
                    }
                ),
                503,
            )
        return jsonify({"error": "Unable to save notification preferences right now."}), 500


@email_settings_bp.put("/preferences/privacy")
@require_verified_session
@rate_limit(max_requests=25, window_seconds=60, scope="account_privacy_prefs")
def save_privacy_preferences():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    role = ctx["role"]
    body = _json_body()

    try:
        admin_client = create_admin_client()
        updated, err_msg, code = update_privacy_preferences(
            admin_client, user_id, role, body
        )
        if err_msg:
            return jsonify({"error": err_msg}), code
        return jsonify({"message": "Privacy preferences saved.", **updated}), 200
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return (
                jsonify(
                    {
                        "error": "Database migration phase8_account_settings_migration.sql is required first.",
                        "code": "SCHEMA_MISSING",
                    }
                ),
                503,
            )
        return jsonify({"error": "Unable to save privacy preferences right now."}), 500


@email_settings_bp.put("/username")
@require_verified_session
@rate_limit(max_requests=15, window_seconds=60, scope="account_username_update")
def change_account_username():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    body = _json_body()
    raw_username = body.get("username")

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    updated_name, err_msg, code = update_account_username(admin_client, user_id, raw_username)
    if err_msg:
        return jsonify({"error": err_msg}), code

    updated_profile = _fetch_email_profile(admin_client, user_id) or {
        **ctx["profile"],
        "username": updated_name,
    }
    return (
        jsonify(
            {
                "message": f"Username updated to {updated_name}.",
                "username": updated_name,
                "user": {
                    "id": updated_profile["id"],
                    "username": updated_name,
                    "email": updated_profile["email"],
                    "role": updated_profile.get("role") or ctx["role"],
                },
            }
        ),
        200,
    )
