from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import re
from urllib.parse import urlparse

from flask import Blueprint, g, jsonify, request

from config import Config, ConfigError
from rate_limit import rate_limit
from routes.auth import require_role, require_verified_session, update_account_username
from routes.projects import (
    CLIENT_PROFILE_DETAIL_COLS,
    _fetch_usernames_map,
    _is_missing_column_error,
    _is_missing_schema_error,
    expire_overdue_invitations,
)
from supabase_client import create_admin_client

CLIENT_BACKGROUND_OPTIONS = (
    "Not Formally Educated",
    "Educated Background",
    "Business Background",
    "Freelancer",
    "Entrepreneur",
    "Student",
    "Teacher",
    "Other",
)
_PHONE_RE = re.compile(r"^[+\d][\d\s().-]{5,24}$")
_CLIENT_SOCIAL_KEYS = (
    "instagram_url",
    "linkedin_url",
    "github_url",
    "portfolio_url",
    "youtube_url",
)

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api")

_PROJ_SUMMARY_COLS_BASE = (
    "id, client_id, title, category, status, completion_requested_at, created_at, updated_at"
)
_PROJ_SUMMARY_COLS = f"{_PROJ_SUMMARY_COLS_BASE}, developer_started_at"


def _developer_profile_summary(admin_client, user_id: str) -> dict:
    try:
        rows = (
            admin_client.table("developer_profiles")
            .select("user_id, headline, is_listed")
            .eq("user_id", user_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        if rows:
            return {
                "profile_completed": bool(rows[0].get("headline")),
                "is_listed": bool(rows[0].get("is_listed", True)),
            }
    except Exception:
        pass
    return {"profile_completed": False, "is_listed": True}


def _has_overdue_pending(inv_rows: list[dict]) -> bool:
    now_dt = datetime.now(timezone.utc)
    for row in inv_rows:
        if row.get("status") != "PENDING":
            continue
        exp = row.get("expires_at")
        if not exp:
            continue
        try:
            exp_dt = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
            if exp_dt <= now_dt:
                return True
        except ValueError:
            continue
    return False


def _build_recent_activity(admin_client, project_rows: list[dict], limit: int = 8) -> list[dict]:
    if not project_rows:
        return []
    proj_map = {str(p["id"]): p for p in project_rows}
    history_rows = (
        admin_client.table("project_status_history")
        .select("id, project_id, previous_status, new_status, event_type, actor_id, note, created_at")
        .in_("project_id", list(proj_map.keys()))
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
        .data
        or []
    )
    actor_ids = {str(h["actor_id"]) for h in history_rows if h.get("actor_id")}
    user_map = _fetch_usernames_map(admin_client, actor_ids)

    activity: list[dict] = []
    for h in history_rows:
        pid = str(h["project_id"])
        proj = proj_map.get(pid) or {}
        actor = user_map.get(str(h.get("actor_id") or ""))
        activity.append(
            {
                "id": h.get("id"),
                "project_id": pid,
                "project_title": proj.get("title") or "Untitled Project",
                "event_type": h.get("event_type"),
                "previous_status": h.get("previous_status"),
                "new_status": h.get("new_status"),
                "actor_username": actor["username"] if actor else "System",
                "note": h.get("note") or "",
                "created_at": h.get("created_at"),
            }
        )
    return activity


def _fetch_notifications_safe(admin_client, user_id: str) -> list[dict]:
    try:
        return (
            admin_client.table("notifications")
            .select("id, user_id, project_id, event_type, title, body, target_tab, is_read, created_at")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .limit(20)
            .execute()
            .data
            or []
        )
    except Exception:
        return []


def _build_dashboard_payload(ctx: dict) -> dict:
    profile = ctx["profile"]
    user_id = str(profile["id"])
    role = ctx["role"]
    notif_rows: list[dict] = []

    if role == "developer":
        overview = {
            "accepted_projects": 0,
            "active_projects": 0,
            "completed_projects": 0,
            "pending_projects": 0,
            "cancelled_projects": 0,
            "new_invitations": 0,
            "declined_invitations": 0,
            "recent_projects": [],
            "recent_activity": [],
            "empty_projects_message": "No projects yet",
            "empty_invitations_message": "No invitations yet",
            "empty_activity_message": "No recent activity yet",
            "developer_profile": {"profile_completed": False, "is_listed": True},
            "schema_ready": True,
        }
        try:
            admin_client = create_admin_client()

            with ThreadPoolExecutor(max_workers=4) as pool:
                f_dev = pool.submit(_developer_profile_summary, admin_client, user_id)
                f_mem = pool.submit(
                    lambda: admin_client.table("project_members")
                    .select("project_id")
                    .eq("developer_id", user_id)
                    .execute()
                    .data
                    or []
                )
                f_inv = pool.submit(
                    lambda: admin_client.table("project_invitations")
                    .select("id, status, expires_at")
                    .eq("developer_id", user_id)
                    .execute()
                    .data
                    or []
                )
                f_notif = pool.submit(_fetch_notifications_safe, admin_client, user_id)

                overview["developer_profile"] = f_dev.result()
                member_rows = f_mem.result()
                inv_rows = f_inv.result()
                notif_rows = f_notif.result()

            if _has_overdue_pending(inv_rows):
                expired = expire_overdue_invitations(admin_client, developer_id=user_id)
                expired_ids = {str(r.get("id")) for r in expired}
                inv_rows = [
                    {**r, "status": "EXPIRED"} if str(r.get("id")) in expired_ids else r
                    for r in inv_rows
                ]

            accepted_ids = [str(m["project_id"]) for m in member_rows]
            accepted_projects: list[dict] = []
            if accepted_ids:
                try:
                    raw_projects = (
                        admin_client.table("projects")
                        .select(_PROJ_SUMMARY_COLS)
                        .in_("id", accepted_ids)
                        .order("updated_at", desc=True)
                        .execute()
                        .data
                        or []
                    )
                except Exception as col_exc:
                    if not _is_missing_column_error(col_exc):
                        raise
                    raw_projects = (
                        admin_client.table("projects")
                        .select(_PROJ_SUMMARY_COLS_BASE)
                        .in_("id", accepted_ids)
                        .order("updated_at", desc=True)
                        .execute()
                        .data
                        or []
                    )
                accepted_projects = [p for p in raw_projects if p.get("status") != "DRAFT"]

            overview["accepted_projects"] = len(accepted_projects)
            overview["completed_projects"] = sum(
                1 for p in accepted_projects if p.get("status") == "COMPLETED"
            )
            overview["cancelled_projects"] = sum(
                1 for p in accepted_projects if p.get("status") == "CANCELLED"
            )
            overview["active_projects"] = sum(
                1
                for p in accepted_projects
                if p.get("status") == "ACTIVE" and bool(p.get("developer_started_at"))
            )
            overview["pending_projects"] = sum(
                1
                for p in accepted_projects
                if p.get("status") == "ACTIVE" and not p.get("developer_started_at")
            )
            overview["new_invitations"] = sum(
                1 for i in inv_rows if i.get("status") == "PENDING"
            )
            overview["declined_invitations"] = sum(
                1 for i in inv_rows if i.get("status") == "DECLINED"
            )

            recent_slice = accepted_projects[:5]
            proj_ids = [str(p["id"]) for p in accepted_projects]
            history_rows = (
                admin_client.table("project_status_history")
                .select("id, project_id, previous_status, new_status, event_type, actor_id, note, created_at")
                .in_("project_id", proj_ids)
                .order("created_at", desc=True)
                .limit(8)
                .execute()
                .data
                or []
                if proj_ids
                else []
            )
            lookup_ids: set[str] = {str(p["client_id"]) for p in recent_slice if p.get("client_id")}
            for h in history_rows:
                if h.get("actor_id"):
                    lookup_ids.add(str(h["actor_id"]))
            user_map = _fetch_usernames_map(admin_client, lookup_ids)

            proj_map = {str(p["id"]): p for p in accepted_projects}
            overview["recent_activity"] = [
                {
                    "id": h.get("id"),
                    "project_id": str(h["project_id"]),
                    "project_title": (proj_map.get(str(h["project_id"])) or {}).get("title") or "Untitled Project",
                    "event_type": h.get("event_type"),
                    "previous_status": h.get("previous_status"),
                    "new_status": h.get("new_status"),
                    "actor_username": (user_map.get(str(h.get("actor_id") or "")) or {}).get("username", "System"),
                    "note": h.get("note") or "",
                    "created_at": h.get("created_at"),
                }
                for h in history_rows
            ]
            overview["recent_projects"] = [
                {
                    "id": str(p["id"]),
                    "title": p.get("title") or "",
                    "category": p.get("category") or "",
                    "status": p.get("status"),
                    "developer_started_at": p.get("developer_started_at"),
                    "updated_at": p.get("updated_at"),
                    "counterpart_username": (user_map.get(str(p.get("client_id") or "")) or {}).get("username", "Client"),
                    "completion_requested": bool(p.get("completion_requested_at")),
                }
                for p in recent_slice
            ]
        except Exception as exc:
            if _is_missing_schema_error(exc):
                overview["schema_ready"] = False
    else:
        overview = {
            "total_projects": 0,
            "active_projects": 0,
            "completed_projects": 0,
            "pending_invitations": 0,
            "recent_projects": [],
            "recent_activity": [],
            "empty_projects_message": "No projects yet",
            "empty_invitations_message": "No invitations yet",
            "empty_activity_message": "No recent activity yet",
            "schema_ready": True,
        }
        try:
            admin_client = create_admin_client()

            with ThreadPoolExecutor(max_workers=3) as pool:
                f_proj = pool.submit(
                    lambda: admin_client.table("projects")
                    .select(_PROJ_SUMMARY_COLS_BASE)
                    .eq("client_id", user_id)
                    .order("updated_at", desc=True)
                    .execute()
                    .data
                    or []
                )
                f_inv = pool.submit(
                    lambda: admin_client.table("project_invitations")
                    .select("id, status, expires_at")
                    .eq("client_id", user_id)
                    .execute()
                    .data
                    or []
                )
                f_notif = pool.submit(_fetch_notifications_safe, admin_client, user_id)

                client_projects = f_proj.result()
                inv_rows = f_inv.result()
                notif_rows = f_notif.result()

            if _has_overdue_pending(inv_rows):
                expired = expire_overdue_invitations(admin_client, client_id=user_id)
                expired_ids = {str(r.get("id")) for r in expired}
                inv_rows = [
                    {**r, "status": "EXPIRED"} if str(r.get("id")) in expired_ids else r
                    for r in inv_rows
                ]

            overview["total_projects"] = len(client_projects)
            overview["active_projects"] = sum(
                1 for p in client_projects if p.get("status") == "ACTIVE"
            )
            overview["completed_projects"] = sum(
                1 for p in client_projects if p.get("status") == "COMPLETED"
            )
            overview["pending_invitations"] = sum(
                1 for i in inv_rows if i.get("status") == "PENDING"
            )

            recent_slice = client_projects[:5]
            recent_ids = [str(p["id"]) for p in recent_slice]
            all_ids = [str(p["id"]) for p in client_projects]
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_mem = (
                    pool.submit(
                        lambda: admin_client.table("project_members")
                        .select("project_id, developer_id")
                        .in_("project_id", recent_ids)
                        .execute()
                        .data
                        or []
                    )
                    if recent_ids
                    else None
                )
                f_hist = (
                    pool.submit(
                        lambda: admin_client.table("project_status_history")
                        .select("id, project_id, previous_status, new_status, event_type, actor_id, note, created_at")
                        .in_("project_id", all_ids)
                        .order("created_at", desc=True)
                        .limit(8)
                        .execute()
                        .data
                        or []
                    )
                    if all_ids
                    else None
                )
                member_rows_recent = f_mem.result() if f_mem is not None else []
                history_rows = f_hist.result() if f_hist is not None else []

            dev_by_proj = {str(m["project_id"]): str(m["developer_id"]) for m in member_rows_recent if m.get("developer_id")}
            lookup_ids: set[str] = set(dev_by_proj.values())
            for h in history_rows:
                if h.get("actor_id"):
                    lookup_ids.add(str(h["actor_id"]))
            user_map = _fetch_usernames_map(admin_client, lookup_ids)

            proj_map = {str(p["id"]): p for p in client_projects}
            overview["recent_activity"] = [
                {
                    "id": h.get("id"),
                    "project_id": str(h["project_id"]),
                    "project_title": (proj_map.get(str(h["project_id"])) or {}).get("title") or "Untitled Project",
                    "event_type": h.get("event_type"),
                    "previous_status": h.get("previous_status"),
                    "new_status": h.get("new_status"),
                    "actor_username": (user_map.get(str(h.get("actor_id") or "")) or {}).get("username", "System"),
                    "note": h.get("note") or "",
                    "created_at": h.get("created_at"),
                }
                for h in history_rows
            ]
            overview["recent_projects"] = [
                {
                    "id": str(p["id"]),
                    "title": p.get("title") or "",
                    "category": p.get("category") or "",
                    "status": p.get("status"),
                    "updated_at": p.get("updated_at"),
                    "counterpart_username": (
                        (user_map.get(dev_by_proj.get(str(p["id"]), "")) or {}).get("username")
                        if str(p["id"]) in dev_by_proj
                        else None
                    ),
                    "completion_requested": bool(p.get("completion_requested_at")),
                }
                for p in recent_slice
            ]
        except Exception as exc:
            if _is_missing_schema_error(exc):
                overview["schema_ready"] = False

    overview["unread_notifications"] = sum(1 for r in notif_rows if not r.get("is_read"))
    overview["recent_notifications"] = notif_rows

    return {
        "welcome_message": f"Welcome back, {profile['username']}!",
        "role": role,
        "profile": profile,
        "security": {
            "otp_verified": True,
            "verified_at": ctx["verified_at"],
            "session_protected": True,
            "change_password_status": "Active",
        },
        "overview": overview,
        "ai_analysis": Config.ai_status_summary(),
    }


def _validate_client_social_url(raw_url: object, label: str) -> tuple[str, str | None]:
    url = str(raw_url or "").strip()
    if not url:
        return "", None
    if len(url) > 300:
        return "", f"{label} must be 300 characters or fewer."
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or (
        "." not in parsed.netloc and "localhost" not in parsed.netloc
    ):
        return "", f"{label} must be a valid http:// or https:// URL."
    return url, None


def _read_own_client_profile_row(admin_client, user_id: str) -> tuple[dict, bool]:
    try:
        rows = (
            admin_client.table("profiles")
            .select(CLIENT_PROFILE_DETAIL_COLS)
            .eq("id", user_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        return (rows[0] if rows else {}), True
    except Exception as exc:
        if not _is_missing_column_error(exc):
            raise
        rows = (
            admin_client.table("profiles")
            .select("id, username, email, role, created_at")
            .eq("id", user_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        return (rows[0] if rows else {}), False


def _serialize_own_client_profile(row: dict, *, verified_at: str | None, schema_ready: bool) -> dict:
    return {
        "id": str(row.get("id") or ""),
        "username": row.get("username") or "",
        "email": row.get("email") or "",
        "role": "client",
        "full_name": row.get("full_name") or "",
        "phone_number": row.get("phone_number") or "",
        "residential_address": row.get("residential_address") or "",
        "background_occupation": row.get("background_occupation") or "",
        "background_other_details": row.get("background_other_details") or "",
        "instagram_url": row.get("instagram_url") or "",
        "linkedin_url": row.get("linkedin_url") or "",
        "github_url": row.get("github_url") or "",
        "portfolio_url": row.get("portfolio_url") or "",
        "youtube_url": row.get("youtube_url") or "",
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
        "verified_at": verified_at,
        "schema_ready": schema_ready,
        "background_options": list(CLIENT_BACKGROUND_OPTIONS),
    }


@dashboard_bp.get("/client/profile")
@require_role("client")
def get_own_client_profile():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    try:
        admin_client = create_admin_client()
        row, schema_ready = _read_own_client_profile_row(admin_client, user_id)
        merged = {**ctx["profile"], **row}
        return (
            jsonify(
                {
                    "profile": _serialize_own_client_profile(
                        merged, verified_at=ctx["verified_at"], schema_ready=schema_ready
                    ),
                    "schema_ready": schema_ready,
                }
            ),
            200,
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception:
        return jsonify({"error": "Unable to load client profile right now."}), 500


@dashboard_bp.put("/client/profile")
@rate_limit(max_requests=25, window_seconds=60, scope="client_profile_update")
@require_role("client")
def update_own_client_profile():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "Invalid request body."}), 400

    try:
        admin_client = create_admin_client()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503

    # Username update (validated cleanly with uniqueness check)
    if "username" in body:
        new_username = str(body.get("username") or "").strip()
        if new_username != str(ctx["profile"].get("username") or "").strip():
            _, err_msg, code = update_account_username(admin_client, user_id, new_username)
            if err_msg:
                return jsonify({"error": err_msg}), code

    full_name = str(body.get("full_name", "")).strip()
    phone_number = str(body.get("phone_number", "")).strip()
    residential_address = str(body.get("residential_address", "")).strip()
    background_occupation = str(body.get("background_occupation", "")).strip()
    background_other_details = str(body.get("background_other_details", "")).strip()

    if len(full_name) > 120:
        return jsonify({"error": "Full name must be 120 characters or fewer."}), 400
    if phone_number:
        if len(phone_number) > 30 or not _PHONE_RE.match(phone_number):
            return jsonify({"error": "Please enter a valid phone number (including digits, spaces, or + prefix)."}), 400
    if len(residential_address) > 500:
        return jsonify({"error": "Residential address must be 500 characters or fewer."}), 400

    if background_occupation and background_occupation not in CLIENT_BACKGROUND_OPTIONS:
        return jsonify({"error": "Please choose a valid Background / Occupation option."}), 400
    if background_occupation == "Other":
        if not background_other_details:
            return jsonify({"error": "Please specify your background or occupation details."}), 400
        if len(background_other_details) > 200:
            return jsonify({"error": "Other background details must be 200 characters or fewer."}), 400
    else:
        background_other_details = ""

    social_updates: dict[str, str] = {}
    url_labels = {
        "instagram_url": "Instagram URL",
        "linkedin_url": "LinkedIn URL",
        "github_url": "GitHub URL",
        "portfolio_url": "Portfolio Website",
        "youtube_url": "YouTube URL",
    }
    for key in _CLIENT_SOCIAL_KEYS:
        cleaned_url, url_err = _validate_client_social_url(body.get(key, ""), url_labels[key])
        if url_err:
            return jsonify({"error": url_err}), 400
        social_updates[key] = cleaned_url

    now_iso = datetime.now(timezone.utc).isoformat()
    patch_payload = {
        "full_name": full_name,
        "phone_number": phone_number,
        "residential_address": residential_address,
        "background_occupation": background_occupation,
        "background_other_details": background_other_details,
        **social_updates,
        "updated_at": now_iso,
    }

    try:
        admin_client.table("profiles").update(patch_payload).eq("id", user_id).execute()
    except Exception as exc:
        if _is_missing_column_error(exc):
            return (
                jsonify(
                    {
                        "error": "Database migration phase9_profile_enhancement_migration.sql must be executed in Supabase SQL Editor first.",
                        "code": "SCHEMA_MISSING",
                    }
                ),
                503,
            )
        return jsonify({"error": "Unable to update client profile right now."}), 500

    row, schema_ready = _read_own_client_profile_row(admin_client, user_id)
    merged = {**ctx["profile"], **row}
    serialized = _serialize_own_client_profile(merged, verified_at=ctx["verified_at"], schema_ready=schema_ready)
    return (
        jsonify(
            {
                "message": "Client profile updated successfully.",
                "profile": serialized,
                "user": {
                    "id": serialized["id"],
                    "username": serialized["username"],
                    "email": serialized["email"],
                    "role": "client",
                },
            }
        ),
        200,
    )


@dashboard_bp.get("/profile")
@require_verified_session
def get_profile():
    ctx = g.auth_context
    return jsonify({"profile": ctx["profile"], "verified_at": ctx["verified_at"]}), 200


@dashboard_bp.get("/dashboard")
@require_verified_session
def get_dashboard():
    return jsonify(_build_dashboard_payload(g.auth_context)), 200


@dashboard_bp.get("/client/dashboard")
@require_role("client")
def get_client_dashboard():
    return jsonify(_build_dashboard_payload(g.auth_context)), 200


@dashboard_bp.get("/developer/dashboard")
@require_role("developer")
def get_developer_dashboard():
    return jsonify(_build_dashboard_payload(g.auth_context)), 200
