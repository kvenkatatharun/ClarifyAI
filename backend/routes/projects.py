from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import re
import uuid
from zoneinfo import ZoneInfo

from flask import Blueprint, g, jsonify, request

from config import Config, ConfigError
from email_service import (
    EmailSendError,
    dispatch_email_async,
    send_invitation_accepted_email,
    send_invitation_declined_email,
    send_project_invitation_email,
)
from rate_limit import rate_limit
from routes.auth import require_role, require_verified_session
from supabase_client import create_admin_client

projects_bp = Blueprint("projects", __name__, url_prefix="/api")
_REAL_SEND_INVITE_EMAIL = send_project_invitation_email
_REAL_SEND_ACCEPT_EMAIL = send_invitation_accepted_email
_REAL_SEND_DECLINE_EMAIL = send_invitation_declined_email

ALLOWED_PROJECT_STATUSES = {"DRAFT", "ACTIVE", "COMPLETED", "CANCELLED"}
ALLOWED_INVITATION_STATUSES = {"PENDING", "ACCEPTED", "DECLINED", "EXPIRED"}
PROJECT_CATEGORIES = (
    "Web Application",
    "Mobile Application",
    "AI & Automation",
    "SaaS Platform",
    "API & Backend",
    "E-Commerce",
    "Internal Tooling",
    "Data & Analytics",
    "Other",
)
INVITATION_EXPIRY_DAYS = 7


def _json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _is_valid_uuid(raw: object) -> bool:
    if not isinstance(raw, str) or not raw.strip():
        return False
    try:
        uuid.UUID(raw.strip())
        return True
    except (ValueError, AttributeError):
        return False


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _format_ist(iso_or_dt: object) -> str:
    tz = ZoneInfo(Config.TIMEZONE)
    if isinstance(iso_or_dt, datetime):
        dt = iso_or_dt.astimezone(tz)
    elif isinstance(iso_or_dt, str) and iso_or_dt.strip():
        cleaned = iso_or_dt.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned).astimezone(tz)
    else:
        dt = datetime.now(tz)
    return dt.strftime("%d %b %Y, %I:%M %p IST")


def _is_missing_schema_error(exc: Exception) -> bool:
    msg = str(exc)
    markers = (
        "PGRST205",
        "PGRST202",
        "42P01",
        "42883",
        "Could not find the table",
        "Could not find the function",
        "does not exist",
        "schema cache",
    )
    return any(marker in msg for marker in markers)


def create_notification(
    admin_client,
    *,
    user_id: str | None,
    project_id: str | None,
    event_type: str,
    title: str,
    body: str,
    target_tab: str,
) -> None:
    """Create an in-app notification row cleanly without failing caller mutations."""
    if not user_id:
        return
    try:
        admin_client.table("notifications").insert(
            {
                "user_id": str(user_id),
                "project_id": str(project_id) if project_id else None,
                "event_type": event_type,
                "title": title[:160],
                "body": body[:500],
                "target_tab": target_tab,
                "is_read": False,
                "created_at": _now_utc().isoformat(),
            }
        ).execute()
    except Exception:
        pass


def _schema_missing_response():
    return (
        jsonify(
            {
                "error": "Phase 3 database tables and functions are not created yet. Please run the Phase 3 SQL migration in Supabase SQL Editor first.",
                "code": "SCHEMA_MISSING",
            }
        ),
        503,
    )


def _rpc_http_status(code: str | None) -> int:
    mapping = {
        "NOT_FOUND": 404,
        "FORBIDDEN": 403,
        "INVALID_STATUS": 400,
        "INVALID_TRANSITION": 400,
        "EXPIRED": 409,
        "ALREADY_ASSIGNED": 409,
        "NOT_PENDING": 409,
        "PROJECT_NOT_ACTIVE": 409,
        "ALREADY_CANCELLED": 409,
        "ALREADY_COMPLETED": 409,
        "NOT_ACTIVE": 409,
        "ALREADY_REQUESTED": 409,
        "LOCKED_STATUS": 409,
        "NO_COMPLETION_REQUEST": 409,
        "CONFLICT": 409,
    }
    return mapping.get(code or "", 400)


def expire_overdue_invitations(
    admin_client,
    *,
    project_id: str | None = None,
    client_id: str | None = None,
    developer_id: str | None = None,
) -> list[dict]:
    """Enforce the 7-day invitation TTL in the backend before reads or responses."""
    now_iso = _now_utc().isoformat()
    query = (
        admin_client.table("project_invitations")
        .update({"status": "EXPIRED", "updated_at": now_iso})
        .eq("status", "PENDING")
        .lte("expires_at", now_iso)
    )
    if project_id:
        query = query.eq("project_id", str(project_id))
    if client_id:
        query = query.eq("client_id", str(client_id))
    if developer_id:
        query = query.eq("developer_id", str(developer_id))
    res = query.execute()
    return getattr(res, "data", None) or []


def _clean_tech_tags(raw: object) -> tuple[list[str], str | None]:
    if raw is None:
        return [], None
    if not isinstance(raw, list):
        return [], "Optional technologies must be provided as a list."
    if len(raw) > 20:
        return [], "You can list up to 20 optional technologies."
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            return [], "Each technology item must be a text label."
        val = item.strip()
        if not val:
            continue
        if len(val) > 50:
            return [], "Each technology name must be 50 characters or fewer."
        low = val.lower()
        if low not in seen:
            seen.add(low)
            cleaned.append(val)
    return cleaned, None


def _validate_project_payload(data: dict, *, target_status: str) -> tuple[dict | None, str | None]:
    title = str(data.get("title") or "").strip()
    description = str(data.get("description") or "").strip()
    category = str(data.get("category") or "").strip()
    objectives = str(data.get("objectives") or "").strip()
    expected_features = str(data.get("expected_features") or "").strip()
    target_audience = str(data.get("target_audience") or "").strip()
    optional_budget = str(data.get("optional_budget") or "").strip()
    raw_date = data.get("expected_completion_date")

    if len(title) < 3 or len(title) > 120:
        return None, "Project name must be between 3 and 120 characters."
    if len(description) < 10 or len(description) > 5000:
        return None, "Project description must be between 10 and 5,000 characters."
    if len(category) > 80:
        return None, "Project category must be 80 characters or fewer."
    if len(objectives) > 3000:
        return None, "Objectives must be 3,000 characters or fewer."
    if len(expected_features) > 4000:
        return None, "Expected features must be 4,000 characters or fewer."
    if len(target_audience) > 1000:
        return None, "Target audience must be 1,000 characters or fewer."
    if len(optional_budget) > 80:
        return None, "Optional budget must be 80 characters or fewer."

    if target_status == "ACTIVE":
        if len(category) < 2:
            return None, "Please specify a project category before publishing."
        if len(objectives) < 5:
            return None, "Please include project objectives before creating an active project."
        if len(expected_features) < 5:
            return None, "Please list expected features before creating an active project."

    tech_tags, tech_err = _clean_tech_tags(data.get("optional_technologies"))
    if tech_err:
        return None, tech_err

    parsed_date: str | None = None
    if isinstance(raw_date, str) and raw_date.strip():
        cleaned_date = raw_date.strip()
        try:
            date.fromisoformat(cleaned_date)
        except ValueError:
            return None, "Expected completion date must use YYYY-MM-DD format."
        parsed_date = cleaned_date

    return {
        "title": title,
        "description": description,
        "category": category,
        "objectives": objectives,
        "expected_features": expected_features,
        "target_audience": target_audience,
        "optional_technologies": tech_tags,
        "optional_budget": optional_budget,
        "expected_completion_date": parsed_date,
    }, None


def _fetch_usernames_map(admin_client, user_ids: set[str]) -> dict[str, dict]:
    if not user_ids:
        return {}
    rows = (
        admin_client.table("profiles")
        .select("id, username, role")
        .in_("id", sorted(user_ids))
        .execute()
        .data
        or []
    )
    return {
        str(r["id"]): {
            "id": str(r["id"]),
            "username": r.get("username") or "User",
            "role": r.get("role"),
        }
        for r in rows
    }


def _enrich_projects(admin_client, project_rows: list[dict], *, include_history: bool = True) -> list[dict]:
    if not project_rows:
        return []
    project_ids = [str(p["id"]) for p in project_rows]

    def q_members():
        return (
            admin_client.table("project_members")
            .select("project_id, client_id, developer_id, invitation_id, joined_at")
            .in_("project_id", project_ids)
            .execute()
            .data
            or []
        )

    def q_pending_invites():
        return (
            admin_client.table("project_invitations")
            .select("id, project_id, developer_id, status")
            .in_("project_id", project_ids)
            .eq("status", "PENDING")
            .execute()
            .data
            or []
        )

    def q_history():
        if not include_history:
            return []
        return (
            admin_client.table("project_status_history")
            .select("id, project_id, previous_status, new_status, event_type, actor_id, requested_by, approved_by, note, created_at")
            .in_("project_id", project_ids)
            .order("created_at", desc=True)
            .limit(max(20, len(project_ids) * 10))
            .execute()
            .data
            or []
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        f_mem = pool.submit(q_members)
        f_inv = pool.submit(q_pending_invites)
        f_hist = pool.submit(q_history)
        members = f_mem.result()
        invitations = f_inv.result()
        history_rows = f_hist.result()

    member_by_proj = {str(m["project_id"]): m for m in members}
    pending_count_by_proj: dict[str, int] = {}
    for inv in invitations:
        pid = str(inv["project_id"])
        pending_count_by_proj[pid] = pending_count_by_proj.get(pid, 0) + 1
    history_by_proj: dict[str, list[dict]] = {}
    user_ids: set[str] = set()
    for p in project_rows:
        user_ids.add(str(p["client_id"]))
        if p.get("completion_requested_by"):
            user_ids.add(str(p["completion_requested_by"]))
        if p.get("completed_by"):
            user_ids.add(str(p["completed_by"]))
    for m in members:
        user_ids.add(str(m["developer_id"]))
        user_ids.add(str(m["client_id"]))
    for h in history_rows:
        for col in ("actor_id", "requested_by", "approved_by"):
            if h.get(col):
                user_ids.add(str(h[col]))

    user_map = _fetch_usernames_map(admin_client, user_ids)

    for h in history_rows:
        pid = str(h["project_id"])
        actor = user_map.get(str(h.get("actor_id") or ""))
        history_by_proj.setdefault(pid, []).append(
            {
                "id": h.get("id"),
                "previous_status": h.get("previous_status"),
                "new_status": h.get("new_status"),
                "event_type": h.get("event_type"),
                "actor_username": actor["username"] if actor else "System",
                "note": h.get("note") or "",
                "created_at": h.get("created_at"),
            }
        )

    enriched: list[dict] = []
    for p in project_rows:
        pid = str(p["id"])
        client_info = user_map.get(str(p["client_id"])) or {"id": str(p["client_id"]), "username": "Client"}
        member = member_by_proj.get(pid)
        assigned_dev = None
        if member:
            dev_info = user_map.get(str(member["developer_id"])) or {
                "id": str(member["developer_id"]),
                "username": "Developer",
            }
            assigned_dev = {
                "id": dev_info["id"],
                "username": dev_info["username"],
                "joined_at": member.get("joined_at"),
            }

        enriched.append(
            {
                "id": pid,
                "title": p.get("title") or "",
                "description": p.get("description") or "",
                "category": p.get("category") or "",
                "objectives": p.get("objectives") or "",
                "expected_features": p.get("expected_features") or "",
                "target_audience": p.get("target_audience") or "",
                "optional_technologies": p.get("optional_technologies") or [],
                "optional_budget": p.get("optional_budget") or "",
                "expected_completion_date": p.get("expected_completion_date"),
                "status": p.get("status"),
                "client": {"id": client_info["id"], "username": client_info["username"]},
                "assigned_developer": assigned_dev,
                "pending_invitations_count": pending_count_by_proj.get(pid, 0),
                "completion_requested": bool(p.get("completion_requested_at")),
                "completion_requested_at": p.get("completion_requested_at"),
                "completion_request_note": p.get("completion_request_note") or "",
                "completed_at": p.get("completed_at"),
                "cancelled_at": p.get("cancelled_at"),
                "created_at": p.get("created_at"),
                "updated_at": p.get("updated_at"),
                "status_history": history_by_proj.get(pid, []),
                "planned_modules": {
                    "documents": "Active",
                    "clarifications": "Active",
                    "messages": "Active",
                    "briefs": "Active",
                    "ai_analysis": Config.ai_status_summary()["status"],
                },
            }
        )
    return enriched


@projects_bp.get("/projects")
@rate_limit(max_requests=45, window_seconds=60, scope="list_projects")
@require_verified_session
def list_projects():
    ctx = g.auth_context
    role = ctx["role"]
    user_id = str(ctx["profile"]["id"])

    q = (request.args.get("q") or "").strip().lower()
    status_filter = (request.args.get("status") or "").strip().upper()
    category_filter = (request.args.get("category") or "").strip().lower()
    sort_by = (request.args.get("sort") or "updated_desc").strip().lower()

    if status_filter and status_filter not in ALLOWED_PROJECT_STATUSES:
        return jsonify({"error": "Invalid project status filter."}), 400

    try:
        admin_client = create_admin_client()
        expire_overdue_invitations(
            admin_client,
            client_id=user_id if role == "client" else None,
            developer_id=user_id if role == "developer" else None,
        )

        if role == "client":
            raw_projects = (
                admin_client.table("projects")
                .select("*")
                .eq("client_id", user_id)
                .order("updated_at", desc=True)
                .execute()
                .data
                or []
            )
        else:
            # Developers MUST ONLY see projects they actually accepted (never drafts or unaccepted invitations)
            member_rows = (
                admin_client.table("project_members")
                .select("project_id")
                .eq("developer_id", user_id)
                .execute()
                .data
                or []
            )
            accepted_ids = [str(m["project_id"]) for m in member_rows]
            if not accepted_ids:
                raw_projects = []
            else:
                all_accepted = (
                    admin_client.table("projects")
                    .select("*")
                    .in_("id", accepted_ids)
                    .order("updated_at", desc=True)
                    .execute()
                    .data
                    or []
                )
                raw_projects = [p for p in all_accepted if p.get("status") != "DRAFT"]

        enriched = _enrich_projects(admin_client, raw_projects)
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return (
                jsonify(
                    {
                        "projects": [],
                        "total": 0,
                        "categories": list(PROJECT_CATEGORIES),
                        "schema_ready": False,
                        "message": "No projects yet",
                    }
                ),
                200,
            )
        return jsonify({"error": "Unable to load projects right now."}), 500

    filtered: list[dict] = []
    for proj in enriched:
        if status_filter and proj["status"] != status_filter:
            continue
        if category_filter and category_filter not in proj["category"].lower():
            continue
        if q:
            haystack = " ".join(
                [
                    proj["title"],
                    proj["description"],
                    proj["category"],
                    proj["objectives"],
                    proj["expected_features"],
                    proj["target_audience"],
                    " ".join(proj["optional_technologies"]),
                    proj["assigned_developer"]["username"] if proj["assigned_developer"] else "",
                    proj["client"]["username"],
                ]
            ).lower()
            if q not in haystack:
                continue
        filtered.append(proj)

    if sort_by == "updated_asc":
        filtered.sort(key=lambda r: r.get("updated_at") or "")
    elif sort_by == "created_desc":
        filtered.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    elif sort_by == "created_asc":
        filtered.sort(key=lambda r: r.get("created_at") or "")
    elif sort_by == "title_asc":
        filtered.sort(key=lambda r: (r.get("title") or "").lower())
    else:
        filtered.sort(key=lambda r: r.get("updated_at") or "", reverse=True)

    raw_limit = request.args.get("limit")
    raw_offset = request.args.get("offset")
    try:
        limit = max(1, min(int(raw_limit), 100)) if raw_limit is not None else 50
        offset = max(0, int(raw_offset)) if raw_offset is not None else 0
    except ValueError:
        return jsonify({"error": "Pagination parameters must be valid integers."}), 400

    paged_projects = filtered[offset : offset + limit]

    return (
        jsonify(
            {
                "projects": paged_projects,
                "total": len(filtered),
                "limit": limit,
                "offset": offset,
                "has_more": (offset + len(paged_projects)) < len(filtered),
                "categories": list(PROJECT_CATEGORIES),
                "schema_ready": True,
                "message": "No projects yet" if not filtered else "",
            }
        ),
        200,
    )


@projects_bp.post("/projects")
@rate_limit(max_requests=20, window_seconds=60, scope="create_project")
@require_role("client")
def create_project():
    ctx = g.auth_context
    client_id = str(ctx["profile"]["id"])
    data = _json_body()

    raw_status = str(data.get("status") or "ACTIVE").strip().upper()
    if raw_status not in {"DRAFT", "ACTIVE"}:
        return jsonify({"error": "Project must be saved as DRAFT or created as ACTIVE."}), 400

    cleaned, val_err = _validate_project_payload(data, target_status=raw_status)
    if val_err:
        return jsonify({"error": val_err}), 400

    try:
        admin_client = create_admin_client()
        rpc_res = admin_client.rpc(
            "create_client_project",
            {
                "p_client_id": client_id,
                "p_title": cleaned["title"],
                "p_description": cleaned["description"],
                "p_category": cleaned["category"],
                "p_objectives": cleaned["objectives"],
                "p_expected_features": cleaned["expected_features"],
                "p_target_audience": cleaned["target_audience"],
                "p_optional_technologies": cleaned["optional_technologies"],
                "p_optional_budget": cleaned["optional_budget"],
                "p_expected_completion_date": cleaned["expected_completion_date"],
                "p_status": raw_status,
            },
        ).execute()
        payload = getattr(rpc_res, "data", None) or {}
        if not payload.get("ok"):
            return jsonify({"error": payload.get("error") or "Unable to save project."}), _rpc_http_status(
                payload.get("code")
            )
        proj_row = payload["project"]
        enriched = _enrich_projects(admin_client, [proj_row])[0]
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_response()
        return jsonify({"error": "Unable to save project right now."}), 500

    return (
        jsonify(
            {
                "message": "Project draft saved privately." if raw_status == "DRAFT" else "Project created and marked ACTIVE.",
                "project": enriched,
            }
        ),
        201,
    )


@projects_bp.patch("/projects/<project_id>")
@rate_limit(max_requests=25, window_seconds=60, scope="update_project")
@require_role("client")
def update_project(project_id: str):
    if not _is_valid_uuid(project_id):
        return jsonify({"error": "Invalid project ID."}), 400

    ctx = g.auth_context
    client_id = str(ctx["profile"]["id"])
    data = _json_body()

    try:
        admin_client = create_admin_client()
        existing_rows = (
            admin_client.table("projects")
            .select("*")
            .eq("id", project_id.strip())
            .eq("client_id", client_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        if not existing_rows:
            return jsonify({"error": "Project not found."}), 404

        current = existing_rows[0]
        target_status = str(data.get("status") or current.get("status") or "ACTIVE").strip().upper()
        if target_status not in {"DRAFT", "ACTIVE"}:
            return jsonify({"error": "Project status can only be DRAFT or ACTIVE here."}), 400
        if current.get("status") == "ACTIVE" and target_status == "DRAFT":
            return jsonify({"error": "An ACTIVE project cannot revert to DRAFT."}), 400

        merged_input = {
            "title": data.get("title", current.get("title")),
            "description": data.get("description", current.get("description")),
            "category": data.get("category", current.get("category")),
            "objectives": data.get("objectives", current.get("objectives")),
            "expected_features": data.get("expected_features", current.get("expected_features")),
            "target_audience": data.get("target_audience", current.get("target_audience")),
            "optional_technologies": data.get("optional_technologies", current.get("optional_technologies")),
            "optional_budget": data.get("optional_budget", current.get("optional_budget")),
            "expected_completion_date": data.get(
                "expected_completion_date", current.get("expected_completion_date")
            ),
        }
        cleaned, val_err = _validate_project_payload(merged_input, target_status=target_status)
        if val_err:
            return jsonify({"error": val_err}), 400

        rpc_res = admin_client.rpc(
            "update_client_project",
            {
                "p_project_id": project_id.strip(),
                "p_client_id": client_id,
                "p_title": cleaned["title"],
                "p_description": cleaned["description"],
                "p_category": cleaned["category"],
                "p_objectives": cleaned["objectives"],
                "p_expected_features": cleaned["expected_features"],
                "p_target_audience": cleaned["target_audience"],
                "p_optional_technologies": cleaned["optional_technologies"],
                "p_optional_budget": cleaned["optional_budget"],
                "p_expected_completion_date": cleaned["expected_completion_date"],
                "p_new_status": target_status,
            },
        ).execute()
        payload = getattr(rpc_res, "data", None) or {}
        if not payload.get("ok"):
            return jsonify({"error": payload.get("error") or "Unable to update project."}), _rpc_http_status(
                payload.get("code")
            )
        enriched = _enrich_projects(admin_client, [payload["project"]])[0]
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_response()
        return jsonify({"error": "Unable to update project right now."}), 500

    return jsonify({"message": "Project updated successfully.", "project": enriched}), 200


@projects_bp.post("/projects/<project_id>/cancel")
@rate_limit(max_requests=15, window_seconds=60, scope="cancel_project")
@require_role("client")
def cancel_project(project_id: str):
    if not _is_valid_uuid(project_id):
        return jsonify({"error": "Invalid project ID."}), 400

    ctx = g.auth_context
    client_id = str(ctx["profile"]["id"])

    try:
        admin_client = create_admin_client()
        rpc_res = admin_client.rpc(
            "cancel_client_project",
            {
                "p_project_id": project_id.strip(),
                "p_client_id": client_id,
            },
        ).execute()
        payload = getattr(rpc_res, "data", None) or {}
        if not payload.get("ok"):
            return jsonify({"error": payload.get("error") or "Unable to cancel project."}), _rpc_http_status(
                payload.get("code")
            )
        enriched = _enrich_projects(admin_client, [payload["project"]])[0]
        expired_count = int(payload.get("expired_invitations") or 0)
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_response()
        return jsonify({"error": "Unable to cancel project right now."}), 500

    msg = "Project cancelled."
    if expired_count > 0:
        msg = f"Project cancelled and {expired_count} pending invitation(s) expired."
    return jsonify({"message": msg, "project": enriched, "expired_invitations": expired_count}), 200


@projects_bp.post("/projects/<project_id>/request-completion")
@rate_limit(max_requests=15, window_seconds=60, scope="request_completion")
@require_role("developer")
def request_completion(project_id: str):
    if not _is_valid_uuid(project_id):
        return jsonify({"error": "Invalid project ID."}), 400

    ctx = g.auth_context
    developer_id = str(ctx["profile"]["id"])
    note = str(_json_body().get("note") or "").strip()
    if len(note) > 600:
        return jsonify({"error": "Completion note must be 600 characters or fewer."}), 400

    try:
        admin_client = create_admin_client()
        rpc_res = admin_client.rpc(
            "request_project_completion",
            {
                "p_project_id": project_id.strip(),
                "p_developer_id": developer_id,
                "p_note": note,
            },
        ).execute()
        payload = getattr(rpc_res, "data", None) or {}
        if not payload.get("ok"):
            return jsonify(
                {"error": payload.get("error") or "Unable to request project completion."}
            ), _rpc_http_status(payload.get("code"))
        enriched = _enrich_projects(admin_client, [payload["project"]])[0]
        create_notification(
            admin_client,
            user_id=enriched["client"]["id"],
            project_id=enriched["id"],
            event_type="COMPLETION_REQUESTED",
            title=f"Completion requested on {enriched['title']}",
            body=f"{ctx['profile']['username']} requested completion approval.",
            target_tab="my-projects",
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_response()
        return jsonify({"error": "Unable to request project completion right now."}), 500

    return (
        jsonify(
            {
                "message": "Completion requested. Waiting for the client's approval.",
                "project": enriched,
            }
        ),
        200,
    )


@projects_bp.post("/projects/<project_id>/approve-completion")
@rate_limit(max_requests=15, window_seconds=60, scope="approve_completion")
@require_role("client")
def approve_completion(project_id: str):
    if not _is_valid_uuid(project_id):
        return jsonify({"error": "Invalid project ID."}), 400

    ctx = g.auth_context
    client_id = str(ctx["profile"]["id"])

    try:
        admin_client = create_admin_client()
        rpc_res = admin_client.rpc(
            "approve_project_completion",
            {
                "p_project_id": project_id.strip(),
                "p_client_id": client_id,
            },
        ).execute()
        payload = getattr(rpc_res, "data", None) or {}
        if not payload.get("ok"):
            return jsonify(
                {"error": payload.get("error") or "Unable to approve project completion."}
            ), _rpc_http_status(payload.get("code"))
        enriched = _enrich_projects(admin_client, [payload["project"]])[0]
        if enriched.get("assigned_developer"):
            create_notification(
                admin_client,
                user_id=enriched["assigned_developer"]["id"],
                project_id=enriched["id"],
                event_type="PROJECT_COMPLETED",
                title=f"{enriched['title']} marked COMPLETED",
                body=f"{ctx['profile']['username']} approved your completion request.",
                target_tab="my-projects",
            )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_response()
        return jsonify({"error": "Unable to approve project completion right now."}), 500

    return (
        jsonify(
            {
                "message": "Project marked COMPLETED.",
                "project": enriched,
            }
        ),
        200,
    )


@projects_bp.post("/projects/<project_id>/invite")
@rate_limit(max_requests=20, window_seconds=60, scope="invite_developer")
@require_role("client")
def invite_developer_to_project(project_id: str):
    if not _is_valid_uuid(project_id):
        return jsonify({"error": "Invalid project ID."}), 400

    ctx = g.auth_context
    client_profile = ctx["profile"]
    client_id = str(client_profile["id"])
    client_username = client_profile["username"]
    data = _json_body()

    dev_username = str(data.get("developer_username") or "").strip()
    dev_id_input = str(data.get("developer_id") or "").strip()
    invitation_message = str(data.get("invitation_message") or "").strip()

    if not dev_username and not _is_valid_uuid(dev_id_input):
        return jsonify({"error": "Please select a developer to invite."}), 400
    if len(invitation_message) > 1000:
        return jsonify({"error": "Invitation message must be 1,000 characters or fewer."}), 400

    try:
        admin_client = create_admin_client()
        proj_rows = (
            admin_client.table("projects")
            .select("*")
            .eq("id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not proj_rows:
            return jsonify({"error": "Project not found."}), 404

        project = proj_rows[0]
        if str(project["client_id"]) != client_id:
            return jsonify({"error": "Only the project owner can send invitations."}), 403
        if project.get("status") != "ACTIVE":
            return jsonify({"error": "Only ACTIVE projects can send developer invitations."}), 400

        existing_members = (
            admin_client.table("project_members")
            .select("id")
            .eq("project_id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if existing_members:
            return jsonify({"error": "This project already has an accepted developer."}), 409

        expire_overdue_invitations(admin_client, project_id=project_id.strip())

        if dev_username:
            dev_rows = (
                admin_client.table("profiles")
                .select("id, username, email, role")
                .eq("role", "developer")
                .ilike("username", dev_username)
                .limit(1)
                .execute()
                .data
                or []
            )
        else:
            dev_rows = (
                admin_client.table("profiles")
                .select("id, username, email, role")
                .eq("role", "developer")
                .eq("id", dev_id_input)
                .limit(1)
                .execute()
                .data
                or []
            )

        if not dev_rows:
            return jsonify({"error": "Developer not found or not available for invitations."}), 404

        dev_user = dev_rows[0]
        developer_id = str(dev_user["id"])

        dev_prof_rows = (
            admin_client.table("developer_profiles")
            .select("user_id, is_listed")
            .eq("user_id", developer_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        if not dev_prof_rows or not dev_prof_rows[0].get("is_listed", False):
            return (
                jsonify({"error": "Only listed developers in Find Developers can be invited."}),
                400,
            )

        existing_pending = (
            admin_client.table("project_invitations")
            .select("id")
            .eq("project_id", project_id.strip())
            .eq("developer_id", developer_id)
            .eq("status", "PENDING")
            .limit(1)
            .execute()
            .data
            or []
        )
        if existing_pending:
            return (
                jsonify(
                    {
                        "error": f"A pending invitation already exists for {dev_user['username']} on this project."
                    }
                ),
                409,
            )

        now_dt = _now_utc()
        now_iso = now_dt.isoformat()
        expires_dt = now_dt + timedelta(days=INVITATION_EXPIRY_DAYS)
        expires_iso = expires_dt.isoformat()

        try:
            inserted = (
                admin_client.table("project_invitations")
                .insert(
                    {
                        "project_id": project_id.strip(),
                        "client_id": client_id,
                        "developer_id": developer_id,
                        "invitation_message": invitation_message,
                        "status": "PENDING",
                        "expires_at": expires_iso,
                        "created_at": now_iso,
                        "updated_at": now_iso,
                    }
                )
                .execute()
                .data
                or []
            )
        except Exception as ins_exc:
            msg = str(ins_exc).lower()
            if "23505" in msg or "duplicate" in msg or "unique" in msg:
                return (
                    jsonify(
                        {
                            "error": f"A pending invitation already exists for {dev_user['username']} on this project."
                        }
                    ),
                    409,
                )
            raise

        inv_row = inserted[0]
        admin_client.table("project_status_history").insert(
            {
                "project_id": project_id.strip(),
                "previous_status": project.get("status"),
                "new_status": project.get("status"),
                "event_type": "INVITATION_SENT",
                "actor_id": client_id,
                "note": f"Invited developer {dev_user['username']}.",
                "created_at": now_iso,
            }
        ).execute()
        create_notification(
            admin_client,
            user_id=developer_id,
            project_id=project_id.strip(),
            event_type="INVITATION_SENT",
            title=f"New invitation: {project.get('title')}",
            body=f"{client_username} invited you to collaborate on this project.",
            target_tab="incoming-invitations",
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_response()
        return jsonify({"error": "Unable to send invitation right now."}), 500

    email_sent = True
    email_warning = None
    if dev_user.get("email"):
        mail_kwargs = {
            "to_email": dev_user["email"],
            "developer_username": dev_user["username"],
            "client_username": client_username,
            "project_title": project.get("title") or "Untitled Project",
            "category": project.get("category") or "General",
            "expiry_ist": _format_ist(expires_dt),
            "invitation_message": invitation_message,
        }
        if send_project_invitation_email is _REAL_SEND_INVITE_EMAIL:
            dispatch_email_async(send_project_invitation_email, **mail_kwargs)
        else:
            try:
                send_project_invitation_email(**mail_kwargs)
            except (EmailSendError, Exception):
                email_sent = False
                email_warning = "Invitation saved, but the notification email could not be delivered."

    return (
        jsonify(
            {
                "message": f"Invitation sent to {dev_user['username']}.",
                "email_sent": email_sent,
                "warning": email_warning,
                "invitation": {
                    "id": inv_row.get("id"),
                    "project_id": inv_row.get("project_id"),
                    "project_title": project.get("title") or "",
                    "developer": {"id": developer_id, "username": dev_user["username"]},
                    "invitation_message": inv_row.get("invitation_message") or "",
                    "status": inv_row.get("status"),
                    "expires_at": inv_row.get("expires_at"),
                    "created_at": inv_row.get("created_at"),
                },
            }
        ),
        201,
    )


@projects_bp.get("/invitations")
@rate_limit(max_requests=45, window_seconds=60, scope="list_invitations")
@require_verified_session
def list_invitations():
    ctx = g.auth_context
    role = ctx["role"]
    user_id = str(ctx["profile"]["id"])
    status_filter = (request.args.get("status") or "").strip().upper()
    if status_filter and status_filter not in ALLOWED_INVITATION_STATUSES:
        return jsonify({"error": "Invalid invitation status filter."}), 400

    try:
        admin_client = create_admin_client()
        expire_overdue_invitations(
            admin_client,
            client_id=user_id if role == "client" else None,
            developer_id=user_id if role == "developer" else None,
        )

        owner_col = "client_id" if role == "client" else "developer_id"
        raw_invites = (
            admin_client.table("project_invitations")
            .select("*")
            .eq(owner_col, user_id)
            .order("created_at", desc=True)
            .execute()
            .data
            or []
        )
        if status_filter:
            raw_invites = [inv for inv in raw_invites if inv.get("status") == status_filter]

        if not raw_invites:
            return (
                jsonify(
                    {
                        "invitations": [],
                        "total": 0,
                        "schema_ready": True,
                        "message": "No invitations yet",
                    }
                ),
                200,
            )

        project_ids = sorted({str(inv["project_id"]) for inv in raw_invites})
        proj_rows = (
            admin_client.table("projects")
            .select(
                "id, client_id, title, description, category, objectives, expected_features, optional_technologies, optional_budget, expected_completion_date, status"
            )
            .in_("id", project_ids)
            .execute()
            .data
            or []
        )
        proj_map = {str(p["id"]): p for p in proj_rows}

        member_rows = (
            admin_client.table("project_members")
            .select("project_id, developer_id")
            .in_("project_id", project_ids)
            .execute()
            .data
            or []
        )
        assigned_proj_ids = {str(m["project_id"]) for m in member_rows}

        user_ids: set[str] = set()
        for inv in raw_invites:
            user_ids.add(str(inv["client_id"]))
            user_ids.add(str(inv["developer_id"]))
        user_map = _fetch_usernames_map(admin_client, user_ids)

        enriched: list[dict] = []
        for inv in raw_invites:
            pid = str(inv["project_id"])
            proj = proj_map.get(pid) or {}
            client_info = user_map.get(str(inv["client_id"])) or {
                "id": str(inv["client_id"]),
                "username": "Client",
            }
            dev_info = user_map.get(str(inv["developer_id"])) or {
                "id": str(inv["developer_id"]),
                "username": "Developer",
            }
            enriched.append(
                {
                    "id": str(inv["id"]),
                    "project_id": pid,
                    "status": inv.get("status"),
                    "invitation_message": inv.get("invitation_message") or "",
                    "expires_at": inv.get("expires_at"),
                    "responded_at": inv.get("responded_at"),
                    "created_at": inv.get("created_at"),
                    "updated_at": inv.get("updated_at"),
                    "client": {"id": client_info["id"], "username": client_info["username"]},
                    "developer": {"id": dev_info["id"], "username": dev_info["username"]},
                    "project": {
                        "id": pid,
                        "title": proj.get("title") or "Untitled Project",
                        "description": proj.get("description") or "",
                        "category": proj.get("category") or "",
                        "objectives": proj.get("objectives") or "",
                        "expected_features": proj.get("expected_features") or "",
                        "optional_technologies": proj.get("optional_technologies") or [],
                        "optional_budget": proj.get("optional_budget") or "",
                        "expected_completion_date": proj.get("expected_completion_date"),
                        "status": proj.get("status") or "ACTIVE",
                        "has_accepted_developer": pid in assigned_proj_ids,
                    },
                }
            )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return (
                jsonify(
                    {
                        "invitations": [],
                        "total": 0,
                        "schema_ready": False,
                        "message": "No invitations yet",
                    }
                ),
                200,
            )
        return jsonify({"error": "Unable to load invitations right now."}), 500

    raw_limit = request.args.get("limit")
    raw_offset = request.args.get("offset")
    try:
        limit = max(1, min(int(raw_limit), 100)) if raw_limit is not None else 50
        offset = max(0, int(raw_offset)) if raw_offset is not None else 0
    except ValueError:
        return jsonify({"error": "Pagination parameters must be valid integers."}), 400

    paged_invitations = enriched[offset : offset + limit]

    return (
        jsonify(
            {
                "invitations": paged_invitations,
                "total": len(enriched),
                "limit": limit,
                "offset": offset,
                "has_more": (offset + len(paged_invitations)) < len(enriched),
                "schema_ready": True,
                "message": "No invitations yet" if not enriched else "",
            }
        ),
        200,
    )


@projects_bp.post("/invitations/<invitation_id>/accept")
@rate_limit(max_requests=20, window_seconds=60, scope="accept_invitation")
@require_role("developer")
def accept_invitation(invitation_id: str):
    if not _is_valid_uuid(invitation_id):
        return jsonify({"error": "Invalid invitation ID."}), 400

    ctx = g.auth_context
    dev_profile = ctx["profile"]
    developer_id = str(dev_profile["id"])
    developer_username = dev_profile["username"]

    try:
        admin_client = create_admin_client()
        rpc_res = admin_client.rpc(
            "accept_project_invitation",
            {
                "p_invitation_id": invitation_id.strip(),
                "p_developer_id": developer_id,
            },
        ).execute()
        payload = getattr(rpc_res, "data", None) or {}
        if not payload.get("ok"):
            return jsonify(
                {"error": payload.get("error") or "Unable to accept invitation."}
            ), _rpc_http_status(payload.get("code"))

        client_id = str(payload.get("client_id") or "")
        project_title = payload.get("project_title") or "your ClarifyAI project"
        client_rows = (
            admin_client.table("profiles")
            .select("id, username, email")
            .eq("id", client_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        create_notification(
            admin_client,
            user_id=client_id,
            project_id=str(payload.get("project_id") or ""),
            event_type="INVITATION_ACCEPTED",
            title=f"Invitation accepted: {project_title}",
            body=f"{developer_username} joined {project_title}. Shared workspace is now open.",
            target_tab="my-projects",
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_response()
        return jsonify({"error": "Unable to accept invitation right now."}), 500

    email_sent = True
    email_warning = None
    if client_rows and client_rows[0].get("email"):
        mail_kwargs = {
            "to_email": client_rows[0]["email"],
            "client_username": client_rows[0]["username"],
            "developer_username": developer_username,
            "project_title": project_title,
        }
        if send_invitation_accepted_email is _REAL_SEND_ACCEPT_EMAIL:
            dispatch_email_async(send_invitation_accepted_email, **mail_kwargs)
        else:
            try:
                send_invitation_accepted_email(**mail_kwargs)
            except (EmailSendError, Exception):
                email_sent = False
                email_warning = "Invitation accepted, but notification email to the client could not be sent."

    return (
        jsonify(
            {
                "message": f"You accepted {project_title}. It is now in My Projects.",
                "invitation_id": payload.get("invitation_id"),
                "project_id": payload.get("project_id"),
                "email_sent": email_sent,
                "warning": email_warning,
            }
        ),
        200,
    )


@projects_bp.post("/invitations/<invitation_id>/decline")
@rate_limit(max_requests=20, window_seconds=60, scope="decline_invitation")
@require_role("developer")
def decline_invitation(invitation_id: str):
    if not _is_valid_uuid(invitation_id):
        return jsonify({"error": "Invalid invitation ID."}), 400

    ctx = g.auth_context
    dev_profile = ctx["profile"]
    developer_id = str(dev_profile["id"])
    developer_username = dev_profile["username"]

    try:
        admin_client = create_admin_client()
        expire_overdue_invitations(admin_client, developer_id=developer_id)

        rows = (
            admin_client.table("project_invitations")
            .select("*")
            .eq("id", invitation_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows:
            return jsonify({"error": "Invitation not found."}), 404

        inv = rows[0]
        if str(inv["developer_id"]) != developer_id:
            return jsonify({"error": "Only the invited developer can decline this invitation."}), 403
        if inv.get("status") != "PENDING":
            return (
                jsonify({"error": f"This invitation is already {inv.get('status')}."}),
                409,
            )

        now_iso = _now_utc().isoformat()
        updated = (
            admin_client.table("project_invitations")
            .update({"status": "DECLINED", "responded_at": now_iso, "updated_at": now_iso})
            .eq("id", invitation_id.strip())
            .eq("developer_id", developer_id)
            .eq("status", "PENDING")
            .execute()
            .data
            or []
        )
        if not updated:
            return jsonify({"error": "This invitation was already handled concurrently."}), 409

        proj_rows = (
            admin_client.table("projects")
            .select("id, title, status, client_id")
            .eq("id", str(inv["project_id"]))
            .limit(1)
            .execute()
            .data
            or []
        )
        proj = proj_rows[0] if proj_rows else {"id": str(inv["project_id"]), "title": "Project", "status": "ACTIVE"}

        admin_client.table("project_status_history").insert(
            {
                "project_id": str(inv["project_id"]),
                "previous_status": proj.get("status") or "ACTIVE",
                "new_status": proj.get("status") or "ACTIVE",
                "event_type": "INVITATION_DECLINED",
                "actor_id": developer_id,
                "note": f"Developer {developer_username} declined the project invitation.",
                "created_at": now_iso,
            }
        ).execute()

        client_rows = (
            admin_client.table("profiles")
            .select("id, username, email")
            .eq("id", str(inv["client_id"]))
            .limit(1)
            .execute()
            .data
            or []
        )
        create_notification(
            admin_client,
            user_id=str(inv["client_id"]),
            project_id=str(inv["project_id"]),
            event_type="INVITATION_DECLINED",
            title=f"Invitation declined: {proj.get('title')}",
            body=f"{developer_username} declined your invitation.",
            target_tab="invited-developers",
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_response()
        return jsonify({"error": "Unable to decline invitation right now."}), 500

    email_sent = True
    email_warning = None
    if client_rows and client_rows[0].get("email"):
        mail_kwargs = {
            "to_email": client_rows[0]["email"],
            "client_username": client_rows[0]["username"],
            "developer_username": developer_username,
            "project_title": proj.get("title") or "your ClarifyAI project",
        }
        if send_invitation_declined_email is _REAL_SEND_DECLINE_EMAIL:
            dispatch_email_async(send_invitation_declined_email, **mail_kwargs)
        else:
            try:
                send_invitation_declined_email(**mail_kwargs)
            except (EmailSendError, Exception):
                email_sent = False
                email_warning = "Invitation declined, but notification email to the client could not be sent."

    return (
        jsonify(
            {
                "message": "Invitation declined.",
                "invitation_id": invitation_id.strip(),
                "email_sent": email_sent,
                "warning": email_warning,
            }
        ),
        200,
    )
