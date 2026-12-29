from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from flask import Blueprint, g, jsonify

from config import Config
from routes.auth import require_role, require_verified_session
from routes.projects import (
    _enrich_projects,
    _fetch_usernames_map,
    _is_missing_schema_error,
    expire_overdue_invitations,
)
from supabase_client import create_admin_client

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api")

_PROJ_SUMMARY_COLS = "id, client_id, title, category, status, completion_requested_at, created_at, updated_at"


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
            "completed_projects": 0,
            "pending_projects": 0,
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
                raw_projects = (
                    admin_client.table("projects")
                    .select(_PROJ_SUMMARY_COLS)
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
            overview["pending_projects"] = sum(
                1 for p in accepted_projects if p.get("status") not in ("COMPLETED", "CANCELLED")
            )
            overview["new_invitations"] = sum(
                1 for i in inv_rows if i.get("status") == "PENDING"
            )
            overview["declined_invitations"] = sum(
                1 for i in inv_rows if i.get("status") == "DECLINED"
            )

            with ThreadPoolExecutor(max_workers=2) as pool:
                f_recent = pool.submit(_enrich_projects, admin_client, accepted_projects[:5], include_history=False)
                f_act = pool.submit(_build_recent_activity, admin_client, accepted_projects, 8)
                enriched_recent = f_recent.result()
                overview["recent_activity"] = f_act.result()

            overview["recent_projects"] = [
                {
                    "id": p["id"],
                    "title": p["title"],
                    "category": p["category"],
                    "status": p["status"],
                    "updated_at": p["updated_at"],
                    "counterpart_username": p["client"]["username"],
                    "completion_requested": p["completion_requested"],
                }
                for p in enriched_recent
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
                    .select(_PROJ_SUMMARY_COLS)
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

            with ThreadPoolExecutor(max_workers=2) as pool:
                f_recent = pool.submit(_enrich_projects, admin_client, client_projects[:5], include_history=False)
                f_act = pool.submit(_build_recent_activity, admin_client, client_projects, 8)
                enriched_recent = f_recent.result()
                overview["recent_activity"] = f_act.result()

            overview["recent_projects"] = [
                {
                    "id": p["id"],
                    "title": p["title"],
                    "category": p["category"],
                    "status": p["status"],
                    "updated_at": p["updated_at"],
                    "counterpart_username": (
                        p["assigned_developer"]["username"] if p["assigned_developer"] else None
                    ),
                    "completion_requested": p["completion_requested"],
                }
                for p in enriched_recent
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
            "change_password_status": "Planned",
        },
        "overview": overview,
        "ai_analysis": Config.ai_status_summary(),
    }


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
