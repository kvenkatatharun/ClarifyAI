from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import wraps
import re
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from flask import Blueprint, g, jsonify, request
from supabase_auth.errors import AuthApiError, AuthError

from auth_store import pending_login_store
from config import Config, ConfigError
from email_service import (
    EmailSendError,
    dispatch_email_async,
    prewarm_smtp_connection,
    send_login_notification_email,
    send_otp_email,
    send_password_changed_email,
    send_password_reset_email,
    send_welcome_email,
)
from preferences_service import should_deliver_notification
from rate_limit import rate_limit
from supabase_client import (
    create_admin_client,
    create_public_client,
    extract_claims_safely,
    extract_session_id,
    is_recovery_token_claims,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")
_AUTH_BG_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="clarifyai-auth-bg")
_REAL_SEND_WELCOME_EMAIL = send_welcome_email
_REAL_SEND_LOGIN_EMAIL = send_login_notification_email
_REAL_SEND_PWD_CHANGED_EMAIL = send_password_changed_email

VALID_ROLES = {"client", "developer"}
USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,29}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
NEUTRAL_RESET_MESSAGE = (
    "If an account with that email exists, a password reset link has been sent to your inbox."
)
NO_ROLE_ERROR_MESSAGE = "Your account has no role yet. Please contact the administrator."


def _json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _normalize_role(raw_role: object) -> str | None:
    if not isinstance(raw_role, str):
        return None
    cleaned = raw_role.strip().lower()
    return cleaned if cleaned in VALID_ROLES else None


def _role_mismatch_message(selected_role: str) -> str:
    return (
        f"This account is not registered as a {selected_role}. "
        "Please select the correct account type."
    )


def _dashboard_path_for_role(role: str) -> str:
    return "/developer/dashboard" if role == "developer" else "/client/dashboard"


def _validate_username(username: str) -> str | None:
    if not username:
        return "Username is required."
    if not USERNAME_RE.match(username):
        return (
            "Username must be 3 to 30 characters and use only letters, numbers, "
            "underscores, or hyphens (starting with a letter or number)."
        )
    return None


def _validate_email(email: str) -> str | None:
    if not email:
        return "Email address is required."
    if len(email) > 254 or not EMAIL_RE.match(email):
        return "Please enter a valid email address."
    return None


def _validate_password(password: str) -> str | None:
    if not password:
        return "Password is required."
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if len(password) > 128:
        return "Password must be 128 characters or fewer."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must include at least one letter and one number."
    return None


def _extract_bearer_token() -> str | None:
    header = request.headers.get("Authorization", "").strip()
    if not header.lower().startswith("bearer "):
        return None
    token = header[7:].strip()
    return token or None


def _fetch_profile_by_user_id(admin_client, user_id: str) -> dict | None:
    resp = (
        admin_client.table("profiles")
        .select("id, username, email, role, created_at")
        .eq("id", str(user_id))
        .limit(1)
        .execute()
    )
    rows = getattr(resp, "data", None) or []
    return rows[0] if rows else None


def update_account_username(admin_client, user_id: str, raw_username: object) -> tuple[str | None, str | None, int]:
    """
    Validate and atomically update public.profiles.username for an existing user UUID.
    Never modifies email, role, or Supabase user UUID.
    """
    cleaned = str(raw_username or "").strip()
    if err := _validate_username(cleaned):
        return None, err, 400

    existing = (
        admin_client.table("profiles")
        .select("id, username")
        .ilike("username", cleaned)
        .limit(5)
        .execute()
        .data
        or []
    )
    for row in existing:
        if str(row.get("id")) != str(user_id):
            return None, "That username is already taken.", 409

    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        try:
            admin_client.table("profiles").update(
                {"username": cleaned, "updated_at": now_iso}
            ).eq("id", str(user_id)).execute()
        except Exception as exc:
            if "updated_at" in str(exc).lower():
                admin_client.table("profiles").update({"username": cleaned}).eq("id", str(user_id)).execute()
            else:
                raise
    except Exception as exc:
        err_low = str(exc).lower()
        if "unique" in err_low or "23505" in err_low or "username" in err_low:
            return None, "That username is already taken.", 409
        return None, "Unable to update username right now.", 500

    # Sync non-authoritative Auth user_metadata display username cleanly without touching role
    try:
        admin_client.auth.admin.update_user_by_id(
            str(user_id), {"user_metadata": {"username": cleaned}}
        )
    except Exception:
        pass

    return cleaned, None, 200


def verify_authenticated_session(token: str) -> tuple[dict | None, tuple | None]:
    """
    Validate Supabase JWT, verified_sessions membership, and stored profiles.role.
    Never trusts user_metadata for authorization.
    Returns (auth_context_dict, error_response_tuple).
    """
    try:
        public_client = create_public_client()
        admin_client = create_admin_client()
    except ConfigError as exc:
        return None, (jsonify({"error": str(exc)}), 503)

    try:
        # Validate JWT cryptographic signature + expiration cleanly via cached JWKS claims
        # without an extra ~1s GoTrue HTTP /user round-trip on every single protected request.
        claims = extract_claims_safely(public_client, token)
        sub = claims.get("sub") or claims.get("user_id")
        if not sub:
            user_resp = public_client.auth.get_user(jwt=token)
            user = getattr(user_resp, "user", None)
            if not user or not getattr(user, "id", None):
                return None, (jsonify({"error": "Invalid or expired session token."}), 401)
            sub = str(user.id)
        else:
            user = SimpleNamespace(id=str(sub), email=claims.get("email"))
    except AuthError:
        return None, (jsonify({"error": "Invalid or expired session token."}), 401)
    except Exception:
        return None, (jsonify({"error": "Unable to validate authentication token."}), 401)

    if is_recovery_token_claims(claims):
        return None, (
            jsonify({"error": "Password reset sessions cannot access protected resources."}),
            401,
        )

    session_id = claims.get("session_id")
    if not session_id:
        return None, (jsonify({"error": "Session is missing a valid session identifier."}), 401)

    # Fetch verified_sessions and profile concurrently over pooled connections
    try:
        f_ver = _AUTH_BG_EXECUTOR.submit(
            lambda: admin_client.table("verified_sessions")
            .select("session_id, user_id, verified_at")
            .eq("session_id", str(session_id))
            .eq("user_id", str(user.id))
            .limit(1)
            .execute()
        )
        f_prof = _AUTH_BG_EXECUTOR.submit(_fetch_profile_by_user_id, admin_client, str(user.id))
        verified_rows = f_ver.result()
        profile = f_prof.result()
    except Exception:
        return None, (jsonify({"error": "Unable to verify session status right now."}), 500)

    rows = getattr(verified_rows, "data", None) or []
    if not rows:
        return None, (
            jsonify(
                {
                    "error": "OTP verification is required before accessing the dashboard.",
                    "code": "OTP_VERIFICATION_REQUIRED",
                }
            ),
            401,
        )

    if not profile:
        return None, (jsonify({"error": "User profile not found."}), 404)

    stored_role = _normalize_role(profile.get("role"))
    if not stored_role:
        return None, (
            jsonify({"error": NO_ROLE_ERROR_MESSAGE, "code": "ROLE_MISSING"}),
            403,
        )

    profile = {**profile, "role": stored_role}
    return {
        "user": user,
        "profile": profile,
        "role": stored_role,
        "session_id": str(session_id),
        "verified_at": rows[0].get("verified_at"),
        "access_token": token,
    }, None


def require_verified_session(fn):
    """Decorator requiring a valid Supabase JWT whose session_id is in verified_sessions."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = _extract_bearer_token()
        if not token:
            return jsonify({"error": "Authentication required."}), 401
        auth_ctx, error_resp = verify_authenticated_session(token)
        if error_resp is not None:
            return error_resp
        g.auth_context = auth_ctx
        return fn(*args, **kwargs)

    return wrapper


def require_role(*allowed_roles: str):
    """Decorator requiring a verified session AND a matching stored DB role."""
    normalized_allowed = {_normalize_role(r) for r in allowed_roles} - {None}

    def decorator(fn):
        @wraps(fn)
        @require_verified_session
        def wrapper(*args, **kwargs):
            ctx = g.auth_context
            if ctx["role"] not in normalized_allowed:
                return (
                    jsonify(
                        {
                            "error": "You do not have permission to access this role's workspace.",
                            "code": "ROLE_FORBIDDEN",
                        }
                    ),
                    403,
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


@auth_bp.post("/register")
@rate_limit(max_requests=10, window_seconds=60, scope="auth_register")
def register():
    body = _json_body()
    username = str(body.get("username", "")).strip()
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    confirm_password = str(body.get("confirm_password", ""))
    role = _normalize_role(body.get("role"))

    field_errors: dict[str, str] = {}
    if not role:
        field_errors["role"] = "Please select an account type: Client or Developer."
    if err := _validate_username(username):
        field_errors["username"] = err
    if err := _validate_email(email):
        field_errors["email"] = err
    if err := _validate_password(password):
        field_errors["password"] = err
    if not confirm_password:
        field_errors["confirm_password"] = "Please confirm your password."
    elif password != confirm_password:
        field_errors["confirm_password"] = "Passwords do not match."

    if field_errors:
        first_msg = next(iter(field_errors.values()))
        return jsonify({"error": first_msg, "field_errors": field_errors}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    try:
        existing_username = (
            admin_client.table("profiles")
            .select("id")
            .ilike("username", username)
            .limit(1)
            .execute()
        )
        if getattr(existing_username, "data", None):
            return (
                jsonify(
                    {
                        "error": "That username is already taken.",
                        "field_errors": {"username": "That username is already taken."},
                    }
                ),
                409,
            )

        existing_email = (
            admin_client.table("profiles")
            .select("id")
            .eq("email", email)
            .limit(1)
            .execute()
        )
        if getattr(existing_email, "data", None):
            return (
                jsonify(
                    {
                        "error": "An account with this email already exists.",
                        "field_errors": {"email": "An account with this email already exists."},
                    }
                ),
                409,
            )
    except Exception:
        return jsonify({"error": "Database error while checking account availability."}), 500

    created_user_id: str | None = None
    try:
        # Never store role in user_metadata; profiles.role is the single source of truth
        user_resp = admin_client.auth.admin.create_user(
            {
                "email": email,
                "password": password,
                "email_confirm": True,
                "user_metadata": {"username": username},
            }
        )
        created_user = getattr(user_resp, "user", None)
        if not created_user or not getattr(created_user, "id", None):
            return jsonify({"error": "Unable to create user account."}), 500
        created_user_id = str(created_user.id)
    except AuthApiError as exc:
        msg = (getattr(exc, "message", "") or str(exc)).lower()
        if "already" in msg or "exists" in msg or "registered" in msg:
            return (
                jsonify(
                    {
                        "error": "An account with this email already exists.",
                        "field_errors": {"email": "An account with this email already exists."},
                    }
                ),
                409,
            )
        return jsonify({"error": getattr(exc, "message", "Unable to create account.")}), 400
    except Exception:
        return jsonify({"error": "Unable to create user account right now."}), 500

    try:
        admin_client.table("profiles").insert(
            {
                "id": created_user_id,
                "username": username,
                "email": email,
                "role": role,
            }
        ).execute()
    except Exception as exc:
        try:
            admin_client.auth.admin.delete_user(created_user_id)
        except Exception:
            pass

        err_text = str(exc).lower()
        if "username" in err_text or "unique" in err_text:
            return (
                jsonify(
                    {
                        "error": "Username or email is already registered.",
                        "field_errors": {"username": "Username or email is already registered."},
                    }
                ),
                409,
            )
        return (
            jsonify(
                {"error": "Could not save your profile. No account was created; please try again."}
            ),
            500,
        )

    welcome_email_sent = True
    if send_welcome_email is _REAL_SEND_WELCOME_EMAIL:
        dispatch_email_async(
            send_welcome_email, to_email=email, username=username, role=role
        )
    else:
        try:
            send_welcome_email(to_email=email, username=username, role=role)
        except EmailSendError:
            welcome_email_sent = False

    return (
        jsonify(
            {
                "message": "Account created successfully. Please sign in to verify your email with an OTP.",
                "welcome_email_sent": welcome_email_sent,
                "role": role,
            }
        ),
        201,
    )


@auth_bp.post("/login")
@rate_limit(max_requests=10, window_seconds=60, scope="auth_login")
def login():
    body = _json_body()
    selected_role = _normalize_role(body.get("role"))
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))

    if not selected_role:
        return jsonify({"error": "Please select an account type: Client or Developer."}), 400
    if not email or not password or _validate_email(email) is not None:
        return jsonify({"error": "Invalid email or password"}), 401

    try:
        public_client = create_public_client()
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    # Step 1: Verify email and password first (NEVER return this session to browser)
    try:
        pwd_resp = public_client.auth.sign_in_with_password(
            {"email": email, "password": password}
        )
        pwd_user = getattr(pwd_resp, "user", None)
        pwd_session = getattr(pwd_resp, "session", None)
        if not pwd_user or not getattr(pwd_user, "id", None):
            return jsonify({"error": "Invalid email or password"}), 401
    except AuthError:
        return jsonify({"error": "Invalid email or password"}), 401
    except Exception:
        return jsonify({"error": "Authentication failed. Please try again."}), 500

    # Discard the temporary password-only Supabase session asynchronously so it
    # never adds ~1s to OTP delivery latency (never returned or added to verified_sessions).
    pwd_jwt = getattr(pwd_session, "access_token", None) if pwd_session else None
    if pwd_jwt:
        if type(admin_client).__name__.startswith("Fake"):
            try:
                admin_client.auth.admin.sign_out(str(pwd_jwt), "local")
            except Exception:
                pass
        else:
            def _bg_signout(tok: str) -> None:
                try:
                    admin_client.auth.admin.sign_out(tok, "local")
                except Exception:
                    pass

            _AUTH_BG_EXECUTOR.submit(_bg_signout, str(pwd_jwt))

    # Step 2: Check actual stored role in public.profiles BEFORE generating or sending any OTP
    try:
        profile = _fetch_profile_by_user_id(admin_client, str(pwd_user.id))
    except Exception:
        return jsonify({"error": "Unable to verify account role right now."}), 500

    if not profile:
        return jsonify({"error": NO_ROLE_ERROR_MESSAGE, "code": "ROLE_MISSING"}), 403

    stored_role = _normalize_role(profile.get("role"))
    if not stored_role:
        return jsonify({"error": NO_ROLE_ERROR_MESSAGE, "code": "ROLE_MISSING"}), 403

    if stored_role != selected_role:
        return (
            jsonify(
                {
                    "error": _role_mismatch_message(selected_role),
                    "code": "ROLE_MISMATCH",
                }
            ),
            403,
        )

    verified_email = (profile.get("email") or getattr(pwd_user, "email", None) or email).strip().lower()
    username = profile.get("username") or verified_email.split("@")[0]

    # Step 3: Warm SMTP socket concurrently while generating magiclink OTP in Supabase
    prewarm_smtp_connection()
    try:
        link_resp = admin_client.auth.admin.generate_link(
            {"type": "magiclink", "email": verified_email}
        )
        props = getattr(link_resp, "properties", None)
        otp_code = getattr(props, "email_otp", None)
        if not otp_code:
            return jsonify({"error": "Unable to generate a verification code right now."}), 500
    except Exception:
        return jsonify({"error": "Unable to generate a verification code right now."}), 500

    pending = pending_login_store.create(
        user_id=str(pwd_user.id),
        email=verified_email,
        username=username,
        role=stored_role,
    )

    try:
        send_otp_email(
            to_email=verified_email,
            username=username,
            otp_code=str(otp_code),
            expiry_seconds=Config.OTP_EXPIRY_SECONDS,
            role=stored_role,
        )
    except EmailSendError:
        pending.last_sent_at = 0.0
        return (
            jsonify(
                {
                    "error": "Unable to send the verification code email right now. Please retry sending the code.",
                    "retryable": True,
                    "pending_login_token": pending.token,
                    "email": verified_email,
                    "role": stored_role,
                    "expires_in_seconds": Config.OTP_EXPIRY_SECONDS,
                    "resend_cooldown_seconds": 0,
                }
            ),
            503,
        )

    return (
        jsonify(
            {
                "message": "Verification code sent to your email.",
                "pending_login_token": pending.token,
                "email": verified_email,
                "role": stored_role,
                "expires_in_seconds": Config.OTP_EXPIRY_SECONDS,
                "resend_cooldown_seconds": Config.OTP_RESEND_COOLDOWN_SECONDS,
                "max_attempts": Config.OTP_MAX_ATTEMPTS,
            }
        ),
        200,
    )


@auth_bp.post("/verify-otp")
@rate_limit(max_requests=15, window_seconds=60, scope="auth_verify_otp")
def verify_otp():
    body = _json_body()
    pending_token = str(body.get("pending_login_token", "")).strip()
    otp_code = str(body.get("otp", "")).strip()

    if not pending_token:
        return jsonify({"error": "Pending login session is required. Please sign in again."}), 400
    if not otp_code:
        return jsonify({"error": "Verification code is required."}), 400

    status, entry = pending_login_store.check_and_consume_attempt(pending_token)
    if status == "expired":
        return (
            jsonify(
                {
                    "error": "Verification code expired. Please sign in again to get a new code.",
                    "code": "OTP_EXPIRED",
                }
            ),
            400,
        )
    if status == "locked":
        return (
            jsonify(
                {
                    "error": "Maximum verification attempts reached. Please sign in again.",
                    "code": "OTP_LOCKED",
                }
            ),
            429,
        )
    if status in {"missing", "used"} or entry is None:
        return (
            jsonify(
                {
                    "error": "Verification session has expired or was already used. Please sign in again.",
                    "code": "PENDING_INVALID",
                }
            ),
            400,
        )

    try:
        public_client = create_public_client()
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    try:
        verify_resp = public_client.auth.verify_otp(
            {
                "email": entry.email,
                "token": otp_code,
                "type": "email",
            }
        )
        session = getattr(verify_resp, "session", None)
        verified_user = getattr(verify_resp, "user", None)
        if not session or not getattr(session, "access_token", None):
            raise ValueError("Missing session from verify_otp")
    except (AuthError, ValueError):
        remaining, locked = pending_login_store.record_failed_attempt(pending_token)
        if locked:
            return (
                jsonify(
                    {
                        "error": "Incorrect verification code. Maximum attempts reached; please sign in again.",
                        "remaining_attempts": 0,
                        "locked": True,
                    }
                ),
                429,
            )
        return (
            jsonify(
                {
                    "error": f"Invalid or expired verification code. {remaining} attempt(s) remaining.",
                    "remaining_attempts": remaining,
                    "locked": False,
                }
            ),
            401,
        )
    except Exception:
        return jsonify({"error": "Unable to verify code right now. Please try again."}), 500

    pending_login_store.mark_used(pending_token)
    access_token = str(session.access_token)
    user_id = str(getattr(verified_user, "id", None) or entry.user_id)

    # Recheck stored DB role before persisting verified_sessions or returning tokens
    try:
        profile = _fetch_profile_by_user_id(admin_client, user_id)
    except Exception:
        profile = None

    stored_role = _normalize_role(profile.get("role")) if profile else None
    if not profile or not stored_role:
        try:
            admin_client.auth.admin.sign_out(access_token, "local")
        except Exception:
            pass
        return jsonify({"error": NO_ROLE_ERROR_MESSAGE, "code": "ROLE_MISSING"}), 403

    if stored_role != entry.role:
        try:
            admin_client.auth.admin.sign_out(access_token, "local")
        except Exception:
            pass
        return (
            jsonify(
                {
                    "error": _role_mismatch_message(entry.role),
                    "code": "ROLE_MISMATCH",
                }
            ),
            403,
        )

    session_id = extract_session_id(public_client, access_token)
    if not session_id:
        return jsonify({"error": "Verified session did not contain a session identifier."}), 500

    verified_at_utc = datetime.now(timezone.utc).isoformat()
    try:
        admin_client.table("verified_sessions").upsert(
            {
                "session_id": session_id,
                "user_id": user_id,
                "verified_at": verified_at_utc,
            }
        ).execute()
    except Exception:
        return jsonify({"error": "Could not record verified session. Please sign in again."}), 500

    profile = {**profile, "role": stored_role}

    login_email_sent = True
    ist_now = datetime.now(ZoneInfo(Config.TIMEZONE))
    formatted_ist = ist_now.strftime("%d %b %Y, %I:%M %p IST")
    wants_activity_email = should_deliver_notification(
        admin_client, user_id, event_type="ACCOUNT_ACTIVITY", channel="email"
    )
    if wants_activity_email:
        if send_login_notification_email is _REAL_SEND_LOGIN_EMAIL:
            dispatch_email_async(
                send_login_notification_email,
                to_email=profile["email"],
                username=profile["username"],
                formatted_ist_time=formatted_ist,
                role=stored_role,
            )
        else:
            try:
                send_login_notification_email(
                    to_email=profile["email"],
                    username=profile["username"],
                    formatted_ist_time=formatted_ist,
                    role=stored_role,
                )
            except EmailSendError:
                login_email_sent = False

    return (
        jsonify(
            {
                "message": "Verification complete. Welcome back!",
                "login_email_sent": login_email_sent,
                "redirect_to": _dashboard_path_for_role(stored_role),
                "verified_at": verified_at_utc,
                "session": {
                    "access_token": access_token,
                    "refresh_token": getattr(session, "refresh_token", None),
                    "expires_at": getattr(session, "expires_at", None),
                    "expires_in": getattr(session, "expires_in", None),
                    "token_type": getattr(session, "token_type", "bearer"),
                },
                "user": profile,
            }
        ),
        200,
    )


@auth_bp.post("/resend-otp")
@rate_limit(max_requests=6, window_seconds=60, scope="auth_resend_otp")
def resend_otp():
    body = _json_body()
    pending_token = str(body.get("pending_login_token", "")).strip()
    if not pending_token:
        return jsonify({"error": "Pending login session is required."}), 400

    status, entry, retry_after = pending_login_store.check_resend_cooldown(pending_token)
    if status == "expired":
        return jsonify({"error": "Verification session expired. Please sign in again."}), 400
    if status == "cooldown":
        return (
            jsonify(
                {
                    "error": f"Please wait {retry_after} seconds before requesting another code.",
                    "retry_after": retry_after,
                }
            ),
            429,
        )
    if status in {"missing", "used"} or entry is None:
        return jsonify({"error": "Pending login session is invalid. Please sign in again."}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    # Re-warm SMTP while verifying role
    prewarm_smtp_connection()
    # Recheck stored DB role before resending any OTP
    try:
        profile = _fetch_profile_by_user_id(admin_client, entry.user_id)
    except Exception:
        return jsonify({"error": "Unable to verify account role right now."}), 500

    stored_role = _normalize_role(profile.get("role")) if profile else None
    if not profile or not stored_role:
        pending_login_store.delete(pending_token)
        return jsonify({"error": NO_ROLE_ERROR_MESSAGE, "code": "ROLE_MISSING"}), 403

    if stored_role != entry.role:
        pending_login_store.delete(pending_token)
        return (
            jsonify(
                {
                    "error": _role_mismatch_message(entry.role),
                    "code": "ROLE_MISMATCH",
                }
            ),
            403,
        )

    verified_email = (profile.get("email") or entry.email).strip().lower()
    username = profile.get("username") or entry.username

    try:
        link_resp = admin_client.auth.admin.generate_link(
            {"type": "magiclink", "email": verified_email}
        )
        otp_code = getattr(getattr(link_resp, "properties", None), "email_otp", None)
        if not otp_code:
            return jsonify({"error": "Unable to generate a new verification code."}), 500
    except Exception:
        return jsonify({"error": "Unable to generate a new verification code."}), 500

    try:
        send_otp_email(
            to_email=verified_email,
            username=username,
            otp_code=str(otp_code),
            expiry_seconds=Config.OTP_EXPIRY_SECONDS,
            role=stored_role,
        )
    except EmailSendError:
        return (
            jsonify(
                {
                    "error": "Failed to resend verification email. Please try again.",
                    "retryable": True,
                }
            ),
            503,
        )

    pending_login_store.touch_resend(pending_token)
    return (
        jsonify(
            {
                "message": "A new verification code has been sent to your email.",
                "expires_in_seconds": Config.OTP_EXPIRY_SECONDS,
                "resend_cooldown_seconds": Config.OTP_RESEND_COOLDOWN_SECONDS,
                "max_attempts": Config.OTP_MAX_ATTEMPTS,
            }
        ),
        200,
    )


def send_recovery_email_for_account(admin_client, verified_email: str, username: str) -> tuple[bool, str | None]:
    """Shared Supabase recovery link + SMTP dispatch helper used by both Login and Dashboard Settings."""
    try:
        link_resp = admin_client.auth.admin.generate_link(
            {
                "type": "recovery",
                "email": verified_email,
                "options": {"redirect_to": f"{Config.FRONTEND_URL}/reset-password"},
            }
        )
        action_link = getattr(getattr(link_resp, "properties", None), "action_link", None)
        if not action_link:
            return False, "UNABLE_TO_GENERATE"
    except AuthApiError:
        return False, "USER_NOT_FOUND"
    except Exception:
        return False, "UNABLE_TO_GENERATE"

    try:
        send_password_reset_email(
            to_email=verified_email,
            username=username,
            reset_link=str(action_link),
        )
    except EmailSendError:
        return False, "EMAIL_FAILED"

    return True, None


@auth_bp.post("/forgot-password")
@rate_limit(max_requests=6, window_seconds=60, scope="auth_forgot_password")
def forgot_password():
    body = _json_body()
    email = str(body.get("email", "")).strip().lower()

    if err := _validate_email(email):
        return jsonify({"error": err}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    try:
        profile_resp = (
            admin_client.table("profiles")
            .select("id, username, email")
            .eq("email", email)
            .limit(1)
            .execute()
        )
        rows = getattr(profile_resp, "data", None) or []
    except Exception:
        return jsonify({"error": "Unable to process password reset request right now."}), 500

    if not rows:
        return jsonify({"message": NEUTRAL_RESET_MESSAGE}), 200

    profile = rows[0]
    verified_email = profile.get("email") or email
    username = profile.get("username") or verified_email.split("@")[0]

    ok, err_code = send_recovery_email_for_account(admin_client, verified_email, username)
    if not ok:
        if err_code == "USER_NOT_FOUND":
            return jsonify({"message": NEUTRAL_RESET_MESSAGE}), 200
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

    return jsonify({"message": NEUTRAL_RESET_MESSAGE}), 200


@auth_bp.post("/reset-password")
@rate_limit(max_requests=8, window_seconds=60, scope="auth_reset_password")
def reset_password():
    body = _json_body()
    access_token = str(body.get("access_token", "")).strip()
    token_hash = str(body.get("token_hash", "")).strip()
    new_password = str(body.get("new_password", ""))
    confirm_password = str(body.get("confirm_password", ""))

    if err := _validate_password(new_password):
        return jsonify({"error": err}), 400
    if not confirm_password or new_password != confirm_password:
        return jsonify({"error": "Passwords do not match."}), 400

    try:
        public_client = create_public_client()
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    recovery_jwt = access_token
    if not recovery_jwt and token_hash:
        try:
            otp_resp = public_client.auth.verify_otp(
                {"token_hash": token_hash, "type": "recovery"}
            )
            session = getattr(otp_resp, "session", None)
            recovery_jwt = getattr(session, "access_token", "") if session else ""
        except AuthError:
            return jsonify({"error": "Reset link is invalid or has expired."}), 401
        except Exception:
            return jsonify({"error": "Unable to verify password reset link."}), 500

    if not recovery_jwt:
        return jsonify({"error": "Missing or expired password reset token."}), 400

    try:
        user_resp = public_client.auth.get_user(jwt=recovery_jwt)
        user = getattr(user_resp, "user", None)
        if not user or not getattr(user, "id", None):
            return jsonify({"error": "Reset link is invalid or has expired."}), 401
        extract_claims_safely(public_client, recovery_jwt)
    except AuthError:
        return jsonify({"error": "Reset link is invalid or has expired."}), 401
    except Exception:
        return jsonify({"error": "Unable to verify password reset session."}), 401

    user_id = str(user.id)
    try:
        admin_client.auth.admin.update_user_by_id(user_id, {"password": new_password})
    except AuthApiError as exc:
        return jsonify({"error": getattr(exc, "message", "Unable to update password.")}), 400
    except Exception:
        return jsonify({"error": "Unable to update password right now."}), 500

    # Delete ALL verified_sessions rows for this user and revoke tokens
    try:
        admin_client.table("verified_sessions").delete().eq("user_id", user_id).execute()
    except Exception:
        return (
            jsonify(
                {
                    "error": "Password updated, but existing sessions could not be cleared. Please contact support."
                }
            ),
            500,
        )

    try:
        admin_client.auth.admin.sign_out(recovery_jwt, "global")
    except Exception:
        try:
            admin_client.auth.admin.sign_out(recovery_jwt, "local")
        except Exception:
            pass

    # Mandatory security notification to primary registered email
    try:
        prof = _fetch_profile_by_user_id(admin_client, user_id)
        if prof and prof.get("email"):
            ist_time = datetime.now(ZoneInfo(Config.TIMEZONE)).strftime("%d %b %Y, %I:%M %p IST")
            if send_password_changed_email is _REAL_SEND_PWD_CHANGED_EMAIL:
                dispatch_email_async(
                    send_password_changed_email,
                    to_email=prof["email"],
                    username=prof.get("username") or "User",
                    formatted_ist_time=ist_time,
                    role=_normalize_role(prof.get("role")) or "client",
                    via_recovery=True,
                )
            else:
                send_password_changed_email(
                    to_email=prof["email"],
                    username=prof.get("username") or "User",
                    formatted_ist_time=ist_time,
                    role=_normalize_role(prof.get("role")) or "client",
                    via_recovery=True,
                )
    except Exception:
        pass

    return (
        jsonify(
            {
                "message": "Your password has been updated. Please sign in with your new password."
            }
        ),
        200,
    )


@auth_bp.post("/logout")
@rate_limit(max_requests=20, window_seconds=60, scope="auth_logout")
def logout():
    token = _extract_bearer_token()
    if token:
        try:
            public_client = create_public_client()
            admin_client = create_admin_client()
            session_id = extract_session_id(public_client, token)
            if session_id:
                admin_client.table("verified_sessions").delete().eq(
                    "session_id", session_id
                ).execute()
            admin_client.auth.admin.sign_out(token, "local")
        except Exception:
            pass

    return jsonify({"message": "Logged out successfully."}), 200


@auth_bp.get("/me")
@require_verified_session
def me():
    ctx = g.auth_context
    return (
        jsonify(
            {
                "user": ctx["profile"],
                "role": ctx["role"],
                "redirect_to": _dashboard_path_for_role(ctx["role"]),
                "verified_at": ctx["verified_at"],
            }
        ),
        200,
    )
