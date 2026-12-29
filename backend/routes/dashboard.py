from flask import Blueprint, g, jsonify

from routes.auth import require_role, require_verified_session
from routes.projects import (
    _enrich_projects,
    _fetch_usernames_map,
    _is_missing_schema_error,
    expire_overdue_invitations,
)
from supabase_client import create_admin_client

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api")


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


def _build_dashboard_payload(ctx: dict) -> dict:
    profile = ctx["profile"]
    user_id = str(profile["id"])
    role = ctx["role"]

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
            overview["developer_profile"] = _developer_profile_summary(admin_client, user_id)

            expire_overdue_invitations(admin_client, developer_id=user_id)

            member_rows = (
                admin_client.table("project_members")
                .select("project_id")
                .eq("developer_id", user_id)
                .execute()
                .data
                or []
            )
            accepted_ids = [str(m["project_id"]) for m in member_rows]
            accepted_projects: list[dict] = []
            if accepted_ids:
                raw_projects = (
                    admin_client.table("projects")
                    .select("*")
                    .in_("id", accepted_ids)
                    .order("updated_at", desc=True)
                    .execute()
                    .data
                    or []
                )
                accepted_projects = [p for p in raw_projects if p.get("status") != "DRAFT"]

            inv_rows = (
                admin_client.table("project_invitations")
                .select("id, status")
                .eq("developer_id", user_id)
                .execute()
                .data
                or []
            )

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

            enriched_recent = _enrich_projects(admin_client, accepted_projects[:5])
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
            overview["recent_activity"] = _build_recent_activity(
                admin_client, accepted_projects, limit=8
            )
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
            expire_overdue_invitations(admin_client, client_id=user_id)

            client_projects = (
                admin_client.table("projects")
                .select("*")
                .eq("client_id", user_id)
                .order("updated_at", desc=True)
                .execute()
                .data
                or []
            )
            inv_rows = (
                admin_client.table("project_invitations")
                .select("id, status")
                .eq("client_id", user_id)
                .execute()
                .data
                or []
            )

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

            enriched_recent = _enrich_projects(admin_client, client_projects[:5])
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
            overview["recent_activity"] = _build_recent_activity(
                admin_client, client_projects, limit=8
            )
        except Exception as exc:
            if _is_missing_schema_error(exc):
                overview["schema_ready"] = False

    unread_notifications = 0
    try:
        admin_client = create_admin_client()
        notif_rows = (
            admin_client.table("notifications")
            .select("id")
            .eq("user_id", user_id)
            .eq("is_read", False)
            .execute()
            .data
            or []
        )
        unread_notifications = len(notif_rows)
    except Exception:
        unread_notifications = 0

    overview["unread_notifications"] = unread_notifications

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
        "ai_analysis": {
            "status": "Planned",
            "message": "AI service coming soon",
        },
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
