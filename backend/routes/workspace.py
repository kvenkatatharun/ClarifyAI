from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import re
import uuid

from flask import Blueprint, g, jsonify, request

from config import Config, ConfigError
from email_service import (
    EmailSendError,
    dispatch_email_async,
    send_workspace_notification_email,
)
from preferences_service import should_deliver_notification, should_mask_email_preview
from rate_limit import rate_limit
from routes.auth import require_role, require_verified_session
from routes.projects import (
    _enrich_projects,
    _fetch_usernames_map,
    _is_missing_schema_error,
    _is_valid_uuid,
    _now_utc,
    create_notification,
)
from supabase_client import create_admin_client

workspace_bp = Blueprint("workspace", __name__, url_prefix="/api")
_REAL_SEND_WORKSPACE_EMAIL = send_workspace_notification_email

PROJECT_FILES_BUCKET = "project-files"
MAX_DOC_BYTES = 10 * 1024 * 1024  # 10 MB

ALLOWED_UPLOAD_CATEGORIES = {
    "GENERAL",
    "REQUIREMENT_DOC",
    "CLARIFICATION_SUPPORT",
    "CHAT_ATTACHMENT",
}

ALLOWED_DOC_SIGNATURES = {
    ".pdf": ("application/pdf", lambda b: b.startswith(b"%PDF-")),
    ".png": ("image/png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
    ".jpg": ("image/jpeg", lambda b: b.startswith(b"\xff\xd8\xff")),
    ".jpeg": ("image/jpeg", lambda b: b.startswith(b"\xff\xd8\xff")),
    ".webp": ("image/webp", lambda b: len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"WEBP"),
    ".docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        lambda b: b.startswith(b"PK\x03\x04"),
    ),
    ".txt": ("text/plain", lambda b: b"\x00" not in b),
    ".md": ("text/markdown", lambda b: b"\x00" not in b),
}


def _json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _schema_missing_phase4():
    return (
        jsonify(
            {
                "error": "Phase 4 workspace tables and storage bucket are not configured yet. Please run the Phase 4 SQL migration in Supabase SQL Editor.",
                "code": "SCHEMA_MISSING",
            }
        ),
        503,
    )


def _notify_user_email_nonblocking(
    admin_client,
    *,
    recipient_id: str,
    actor_username: str,
    project_title: str,
    event_heading: str,
    summary_text: str,
    action_hint: str,
    event_type: str = "CHAT_MESSAGE",
) -> bool:
    try:
        if not should_deliver_notification(
            admin_client, str(recipient_id), event_type=event_type, channel="email"
        ):
            return False
        rows = (
            admin_client.table("profiles")
            .select("id, username, email")
            .eq("id", str(recipient_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows or not rows[0].get("email"):
            return False
        safe_summary = (
            "You have a new update in your ClarifyAI project workspace. Sign in to view details."
            if should_mask_email_preview(admin_client, str(recipient_id))
            else summary_text
        )
        mail_kwargs = {
            "to_email": rows[0]["email"],
            "recipient_username": rows[0]["username"],
            "actor_username": actor_username,
            "project_title": project_title,
            "event_heading": event_heading,
            "summary_text": safe_summary,
            "action_hint": action_hint,
        }
        if send_workspace_notification_email is _REAL_SEND_WORKSPACE_EMAIL:
            dispatch_email_async(send_workspace_notification_email, **mail_kwargs)
        else:
            send_workspace_notification_email(**mail_kwargs)
        return True
    except (EmailSendError, Exception):
        return False


def _sanitize_filename(raw_name: str | None) -> str:
    base = (raw_name or "document").replace("\\", "/").split("/")[-1].strip()
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    cleaned = cleaned.strip("._") or "document"
    if len(cleaned) > 120:
        stem, dot, ext = cleaned.rpartition(".")
        if dot and len(ext) <= 10:
            cleaned = f"{stem[: 119 - len(ext)]}.{ext}"
        else:
            cleaned = cleaned[:120]
    return cleaned


def _validate_and_detect_file(raw_bytes: bytes, raw_filename: str | None, claimed_mime: str | None) -> tuple[str | None, str | None, str | None, str | None]:
    if not raw_bytes:
        return None, None, None, "Uploaded file cannot be empty."
    if len(raw_bytes) > MAX_DOC_BYTES:
        return None, None, None, "File exceeds the 10 MB upload limit."

    safe_name = _sanitize_filename(raw_filename)
    low = safe_name.lower()
    matched_ext = next((ext for ext in ALLOWED_DOC_SIGNATURES if low.endswith(ext)), None)
    if not matched_ext:
        return None, None, None, "Allowed file types: PDF, DOCX, TXT, MD, PNG, JPG, WebP."

    canonical_mime, checker = ALLOWED_DOC_SIGNATURES[matched_ext]
    if not checker(raw_bytes):
        return None, None, None, f"File content does not match a valid {matched_ext} document."

    if matched_ext in {".txt", ".md"}:
        try:
            raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return None, None, None, "Text and Markdown files must use valid UTF-8 encoding."

    if claimed_mime:
        claimed_low = claimed_mime.lower().split(";")[0].strip()
        allowed_claimed = {
            canonical_mime,
            "application/octet-stream",
            "image/jpg" if canonical_mime == "image/jpeg" else canonical_mime,
            "text/x-markdown" if canonical_mime == "text/markdown" else canonical_mime,
            "text/plain" if canonical_mime == "text/markdown" else canonical_mime,
        }
        if claimed_low and claimed_low not in allowed_claimed:
            return None, None, None, f"File MIME type ({claimed_low}) does not match {matched_ext}."

    return safe_name, canonical_mime, matched_ext, None


def _upload_project_file(
    admin_client,
    *,
    project_id: str,
    user_id: str,
    uploader_role: str,
    file_storage,
    category: str,
    description: str = "",
) -> tuple[dict | None, str | None]:
    raw_bytes = file_storage.read(MAX_DOC_BYTES + 1)
    safe_name, canonical_mime, _ext, err = _validate_and_detect_file(
        raw_bytes, getattr(file_storage, "filename", None), getattr(file_storage, "mimetype", None)
    )
    if err:
        return None, err

    storage_path = f"projects/{project_id}/{uuid.uuid4()}_{safe_name}"
    admin_client.storage.from_(PROJECT_FILES_BUCKET).upload(
        storage_path,
        raw_bytes,
        {"content-type": canonical_mime, "upsert": "false"},
    )

    now_iso = _now_utc().isoformat()
    try:
        inserted = (
            admin_client.table("project_documents")
            .insert(
                {
                    "project_id": project_id,
                    "uploaded_by": user_id,
                    "uploader_role": uploader_role,
                    "category": category,
                    "visibility_scope": "SHARED",
                    "file_name": safe_name,
                    "storage_path": storage_path,
                    "mime_type": canonical_mime,
                    "file_size": len(raw_bytes),
                    "description": description[:300],
                    "created_at": now_iso,
                }
            )
            .execute()
            .data
            or []
        )
    except Exception:
        try:
            admin_client.storage.from_(PROJECT_FILES_BUCKET).remove([storage_path])
        except Exception:
            pass
        raise

    return inserted[0], None


def _require_project_participant(
    admin_client,
    project_id: str,
    user_id: str,
    role: str,
    *,
    allow_draft_for_client: bool = False,
    require_assigned_dev: bool = False,
    require_active: bool = False,
) -> tuple[dict | None, dict | None, tuple | None]:
    if not _is_valid_uuid(project_id):
        return None, None, (jsonify({"error": "Invalid project ID."}), 400)

    pid = project_id.strip()
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_proj = pool.submit(
            lambda: admin_client.table("projects")
            .select(
                "id, client_id, title, description, category, objectives, expected_features, "
                "target_audience, optional_technologies, optional_budget, expected_completion_date, "
                "status, completion_requested_by, completion_requested_at, completion_request_note, "
                "completed_by, completed_at, cancelled_at, created_at, updated_at"
            )
            .eq("id", pid)
            .limit(1)
            .execute()
            .data
            or []
        )
        f_mem = pool.submit(
            lambda: admin_client.table("project_members")
            .select("id, project_id, client_id, developer_id, invitation_id, joined_at")
            .eq("project_id", pid)
            .limit(1)
            .execute()
            .data
            or []
        )
        proj_rows = f_proj.result()
        member_rows = f_mem.result()

    if not proj_rows:
        return None, None, (jsonify({"error": "Project not found."}), 404)
    project = proj_rows[0]
    member = member_rows[0] if member_rows else None

    if role == "client":
        if str(project.get("client_id")) != str(user_id):
            return None, None, (jsonify({"error": "You do not have access to this project workspace."}), 403)
        if not allow_draft_for_client and project.get("status") == "DRAFT":
            return None, None, (jsonify({"error": "Publish this draft as ACTIVE to open team collaboration."}), 400)
    elif role == "developer":
        if not member or str(member.get("developer_id")) != str(user_id) or project.get("status") == "DRAFT":
            return None, None, (jsonify({"error": "Only the accepted developer can access this project workspace."}), 403)
    else:
        return None, None, (jsonify({"error": "Access forbidden."}), 403)

    if require_assigned_dev and not member:
        return None, None, (jsonify({"error": "This project does not have an accepted developer yet."}), 409)

    if require_active and project.get("status") != "ACTIVE":
        return None, None, (jsonify({"error": f"Project is {project.get('status')} and is read-only for new submissions."}), 409)

    return project, member, None


def _serialize_documents(admin_client, docs: list[dict], role: str) -> list[dict]:
    visible_docs = [
        d for d in docs
        if role == "developer" or d.get("visibility_scope", "SHARED") == "SHARED"
    ]
    user_ids = {str(d["uploaded_by"]) for d in visible_docs if d.get("uploaded_by")}
    user_map = _fetch_usernames_map(admin_client, user_ids)
    out: list[dict] = []
    for d in visible_docs:
        uploader = user_map.get(str(d.get("uploaded_by") or "")) or {"username": "User"}
        out.append(
            {
                "id": str(d["id"]),
                "project_id": str(d["project_id"]),
                "file_name": d.get("file_name") or "document",
                "mime_type": d.get("mime_type") or "application/octet-stream",
                "file_size": int(d.get("file_size") or 0),
                "category": d.get("category") or "GENERAL",
                "visibility_scope": d.get("visibility_scope") or "SHARED",
                "description": d.get("description") or "",
                "uploader_role": d.get("uploader_role") or "client",
                "uploaded_by_username": uploader["username"],
                "created_at": d.get("created_at"),
            }
        )
    return out


def _serialize_clarifications(admin_client, project_id: str, role: str) -> list[dict]:
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_clars = pool.submit(
            lambda: admin_client.table("clarifications")
            .select("id, project_id, created_by, question_text, context_note, source_type, status, follow_up_of, resolved_at, created_at, updated_at")
            .eq("project_id", project_id)
            .order("created_at", desc=True)
            .execute()
            .data
            or []
        )
        f_ans = pool.submit(
            lambda: admin_client.table("clarification_answers")
            .select("id, clarification_id, project_id, answered_by, answer_text, document_id, created_at")
            .eq("project_id", project_id)
            .order("created_at", desc=False)
            .execute()
            .data
            or []
        )
        clars = f_clars.result()
        answers = f_ans.result()

    doc_ids = {str(a["document_id"]) for a in answers if a.get("document_id")}
    user_ids: set[str] = set()
    for c in clars:
        user_ids.add(str(c["created_by"]))
    for a in answers:
        user_ids.add(str(a["answered_by"]))

    docs_map: dict[str, dict] = {}
    user_map: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_docs = (
            pool.submit(
                lambda: admin_client.table("project_documents")
                .select("id, file_name, mime_type, file_size, visibility_scope")
                .in_("id", sorted(doc_ids))
                .execute()
                .data
                or []
            )
            if doc_ids
            else None
        )
        f_users = pool.submit(_fetch_usernames_map, admin_client, user_ids) if user_ids else None
        if f_docs is not None:
            for d in f_docs.result():
                if role == "developer" or d.get("visibility_scope", "SHARED") == "SHARED":
                    docs_map[str(d["id"])] = d
        if f_users is not None:
            user_map = f_users.result()

    answers_by_clar: dict[str, list[dict]] = {}
    for a in answers:
        cid = str(a["clarification_id"])
        responder = user_map.get(str(a["answered_by"])) or {"username": "Client", "role": "client"}
        doc = docs_map.get(str(a.get("document_id") or ""))
        answers_by_clar.setdefault(cid, []).append(
            {
                "id": str(a["id"]),
                "clarification_id": cid,
                "answer_text": a.get("answer_text") or "",
                "answered_by_username": responder["username"],
                "answered_by_role": responder.get("role") or "client",
                "document": (
                    {
                        "id": str(doc["id"]),
                        "file_name": doc.get("file_name"),
                        "mime_type": doc.get("mime_type"),
                        "file_size": int(doc.get("file_size") or 0),
                    }
                    if doc
                    else None
                ),
                "created_at": a.get("created_at"),
            }
        )

    out: list[dict] = []
    for c in clars:
        cid = str(c["id"])
        creator = user_map.get(str(c["created_by"])) or {"username": "Developer"}
        out.append(
            {
                "id": cid,
                "project_id": str(c["project_id"]),
                "question_text": c.get("question_text") or "",
                "context_note": c.get("context_note") or "",
                "source_type": c.get("source_type") or "MANUAL",
                "status": c.get("status") or "OPEN",
                "follow_up_of": c.get("follow_up_of"),
                "created_by_username": creator["username"],
                "resolved_at": c.get("resolved_at"),
                "created_at": c.get("created_at"),
                "updated_at": c.get("updated_at"),
                "answers": answers_by_clar.get(cid, []),
            }
        )
    return out


def _serialize_messages(admin_client, project_id: str, role: str) -> list[dict]:
    msgs = (
        admin_client.table("project_messages")
        .select(
            "id, project_id, sender_id, message_type, body, attachment_document_id, "
            "summary_highlights, report_version, created_at"
        )
        .eq("project_id", project_id)
        .order("created_at", desc=False)
        .execute()
        .data
        or []
    )
    doc_ids = {str(m["attachment_document_id"]) for m in msgs if m.get("attachment_document_id")}
    user_ids = {str(m["sender_id"]) for m in msgs if m.get("sender_id")}
    docs_map: dict[str, dict] = {}
    user_map: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_docs = (
            pool.submit(
                lambda: admin_client.table("project_documents")
                .select("id, file_name, mime_type, file_size, visibility_scope")
                .in_("id", sorted(doc_ids))
                .execute()
                .data
                or []
            )
            if doc_ids
            else None
        )
        f_users = pool.submit(_fetch_usernames_map, admin_client, user_ids) if user_ids else None
        if f_docs is not None:
            for d in f_docs.result():
                if role == "developer" or d.get("visibility_scope", "SHARED") == "SHARED":
                    docs_map[str(d["id"])] = d
        if f_users is not None:
            user_map = f_users.result()

    out: list[dict] = []
    for m in msgs:
        sender = user_map.get(str(m["sender_id"])) or {"username": "Participant", "role": "client"}
        doc = docs_map.get(str(m.get("attachment_document_id") or ""))
        out.append(
            {
                "id": str(m["id"]),
                "project_id": str(m["project_id"]),
                "message_type": m.get("message_type") or "TEXT",
                "body": m.get("body") or "",
                "sender_username": sender["username"],
                "sender_role": sender.get("role") or "client",
                "summary_highlights": m.get("summary_highlights"),
                "report_version": m.get("report_version"),
                "attachment": (
                    {
                        "id": str(doc["id"]),
                        "file_name": doc.get("file_name"),
                        "mime_type": doc.get("mime_type"),
                        "file_size": int(doc.get("file_size") or 0),
                    }
                    if doc
                    else None
                ),
                "created_at": m.get("created_at"),
            }
        )
    return out


def _serialize_briefs(admin_client, project_id: str, role: str) -> dict:
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_brief = pool.submit(
            lambda: admin_client.table("project_briefs")
            .select("id, project_id, current_version, latest_version_id, status, confirmed_by, confirmed_at, created_at, updated_at")
            .eq("project_id", project_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        f_vers = pool.submit(
            lambda: admin_client.table("project_brief_versions")
            .select("id, brief_id, project_id, version_number, kind, visibility_scope, title, summary, structured_content, document_id, approved_at, client_confirmed_at, client_change_note, created_at")
            .eq("project_id", project_id)
            .order("version_number", desc=True)
            .execute()
            .data
            or []
        )
        brief_rows = f_brief.result()
        version_rows = f_vers.result()
    # CRITICAL RULE (Section 16.5): Client NEVER sees draft/unapproved or DEVELOPER_ONLY versions
    visible_versions = [
        v
        for v in version_rows
        if role == "developer"
        or (v.get("visibility_scope") == "SHARED" and v.get("approved_at") is not null_sentinel())
    ]

    brief = brief_rows[0] if brief_rows else {
        "project_id": project_id,
        "current_version": 0,
        "status": "PENDING",
        "confirmed_at": None,
    }
    return {
        "brief": {
            "project_id": str(brief.get("project_id") or project_id),
            "current_version": int(brief.get("current_version") or 0),
            "status": brief.get("status") or "PENDING",
            "confirmed_at": brief.get("confirmed_at"),
        },
        "versions": [
            {
                "id": str(v["id"]),
                "version_number": int(v["version_number"]),
                "kind": v.get("kind") or "FINAL_BRIEF",
                "title": v.get("title") or "",
                "summary": v.get("summary") or "",
                "structured_content": v.get("structured_content") or {},
                "document_id": str(v["document_id"]) if v.get("document_id") else None,
                "approved_at": v.get("approved_at"),
                "client_confirmed_at": v.get("client_confirmed_at"),
                "client_change_note": v.get("client_change_note") or "",
                "created_at": v.get("created_at"),
            }
            for v in visible_versions
        ],
        "ai_status": Config.ai_status_summary(),
    }


def null_sentinel():
    return None


@workspace_bp.get("/projects/<project_id>/workspace")
@rate_limit(max_requests=45, window_seconds=60, scope="get_workspace")
@require_verified_session
def get_project_workspace(project_id: str):
    ctx = g.auth_context
    role = ctx["role"]
    user_id = str(ctx["profile"]["id"])

    try:
        admin_client = create_admin_client()
        project, member, err = _require_project_participant(
            admin_client,
            project_id,
            user_id,
            role,
            allow_draft_for_client=True,
        )
        if err:
            return err

        pid = project_id.strip()
        if project.get("status") != "DRAFT":
            with ThreadPoolExecutor(max_workers=5) as pool:
                f_proj = pool.submit(_enrich_projects, admin_client, [project])
                f_docs = pool.submit(
                    lambda: admin_client.table("project_documents")
                    .select(
                        "id, project_id, uploaded_by, uploader_role, category, visibility_scope, "
                        "file_name, mime_type, file_size, description, created_at"
                    )
                    .eq("project_id", pid)
                    .order("created_at", desc=True)
                    .limit(100)
                    .execute()
                    .data
                    or []
                )
                f_clar = pool.submit(_serialize_clarifications, admin_client, pid, role)
                f_msgs = pool.submit(_serialize_messages, admin_client, pid, role)
                f_briefs = pool.submit(_serialize_briefs, admin_client, pid, role)

                enriched_proj = f_proj.result()[0]
                raw_docs = f_docs.result()
                clarifications = f_clar.result()
                messages = f_msgs.result()
                briefs = f_briefs.result()
        else:
            enriched_proj = _enrich_projects(admin_client, [project])[0]
            raw_docs = (
                admin_client.table("project_documents")
                .select(
                    "id, project_id, uploaded_by, uploader_role, category, visibility_scope, "
                    "file_name, mime_type, file_size, description, created_at"
                )
                .eq("project_id", pid)
                .order("created_at", desc=True)
                .limit(100)
                .execute()
                .data
                or []
            )
            clarifications = []
            messages = []
            briefs = {
                "brief": {"project_id": pid, "current_version": 0, "status": "PENDING"},
                "versions": [],
                "ai_status": Config.ai_status_summary(),
            }
        docs = _serialize_documents(admin_client, raw_docs, role)
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase4()
        return jsonify({"error": "Unable to load project workspace right now."}), 500

    return (
        jsonify(
            {
                "project": enriched_proj,
                "collaboration_open": bool(member and project.get("status") != "DRAFT"),
                "documents": docs,
                "clarifications": clarifications,
                "messages": messages,
                "briefs": briefs,
                "ai_status": Config.ai_status_summary(),
            }
        ),
        200,
    )


@workspace_bp.get("/projects/<project_id>/documents")
@rate_limit(max_requests=45, window_seconds=60, scope="list_documents")
@require_verified_session
def list_project_documents(project_id: str):
    ctx = g.auth_context
    role = ctx["role"]
    user_id = str(ctx["profile"]["id"])

    try:
        admin_client = create_admin_client()
        _project, _member, err = _require_project_participant(
            admin_client,
            project_id,
            user_id,
            role,
            allow_draft_for_client=True,
        )
        if err:
            return err

        raw_docs = (
            admin_client.table("project_documents")
            .select(
                "id, project_id, uploaded_by, uploader_role, category, visibility_scope, "
                "file_name, mime_type, file_size, description, created_at"
            )
            .eq("project_id", project_id.strip())
            .order("created_at", desc=True)
            .execute()
            .data
            or []
        )
        docs = _serialize_documents(admin_client, raw_docs, role)
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return (
                jsonify({"documents": [], "schema_ready": False, "message": "No documents yet"}),
                200,
            )
        return jsonify({"error": "Unable to load project documents right now."}), 500

    raw_limit = request.args.get("limit")
    raw_offset = request.args.get("offset")
    try:
        limit = max(1, min(int(raw_limit), 100)) if raw_limit is not None else 50
        offset = max(0, int(raw_offset)) if raw_offset is not None else 0
    except ValueError:
        return jsonify({"error": "Pagination parameters must be valid integers."}), 400

    paged_docs = docs[offset : offset + limit]

    return (
        jsonify(
            {
                "documents": paged_docs,
                "total": len(docs),
                "limit": limit,
                "offset": offset,
                "has_more": (offset + len(paged_docs)) < len(docs),
                "schema_ready": True,
            }
        ),
        200,
    )


@workspace_bp.post("/projects/<project_id>/documents")
@rate_limit(max_requests=20, window_seconds=60, scope="upload_document")
@require_verified_session
def upload_project_document(project_id: str):
    ctx = g.auth_context
    role = ctx["role"]
    profile = ctx["profile"]
    user_id = str(profile["id"])

    file_storage = request.files.get("file")
    if not file_storage:
        return jsonify({"error": "Please attach a document file to upload."}), 400

    category = str(request.form.get("category") or "GENERAL").strip().upper()
    if category not in ALLOWED_UPLOAD_CATEGORIES:
        return jsonify({"error": "Invalid document category."}), 400
    description = str(request.form.get("description") or "").strip()

    try:
        admin_client = create_admin_client()
        project, member, err = _require_project_participant(
            admin_client,
            project_id,
            user_id,
            role,
            allow_draft_for_client=True,
        )
        if err:
            return err

        if project.get("status") in {"COMPLETED", "CANCELLED"}:
            return (
                jsonify({"error": f"Cannot upload documents to a {project.get('status')} project."}),
                409,
            )

        doc_row, upload_err = _upload_project_file(
            admin_client,
            project_id=project_id.strip(),
            user_id=user_id,
            uploader_role=role,
            file_storage=file_storage,
            category=category,
            description=description,
        )
        if upload_err:
            return jsonify({"error": upload_err}), 400

        admin_client.table("project_status_history").insert(
            {
                "project_id": project_id.strip(),
                "previous_status": project.get("status"),
                "new_status": project.get("status"),
                "event_type": "DOCUMENT_UPLOADED",
                "actor_id": user_id,
                "note": f"Uploaded document: {doc_row['file_name']}",
                "created_at": _now_utc().isoformat(),
            }
        ).execute()

        counterpart_id = (
            str(member["developer_id"]) if (role == "client" and member) else (str(project["client_id"]) if role == "developer" else None)
        )
        if counterpart_id:
            create_notification(
                admin_client,
                user_id=counterpart_id,
                project_id=project_id.strip(),
                event_type="DOCUMENT_UPLOADED",
                title=f"New document on {project.get('title')}",
                body=f"{profile['username']} uploaded {doc_row['file_name']}.",
                target_tab="project-briefs",
            )

        serialized = _serialize_documents(admin_client, [doc_row], role)[0]
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase4()
        return jsonify({"error": "Unable to upload document right now."}), 500

    return jsonify({"message": "Document uploaded securely.", "document": serialized}), 201


@workspace_bp.get("/projects/<project_id>/documents/<doc_id>/download")
@rate_limit(max_requests=40, window_seconds=60, scope="download_document")
@require_verified_session
def download_project_document(project_id: str, doc_id: str):
    if not _is_valid_uuid(doc_id):
        return jsonify({"error": "Invalid document ID."}), 400

    ctx = g.auth_context
    role = ctx["role"]
    user_id = str(ctx["profile"]["id"])

    try:
        admin_client = create_admin_client()
        _project, _member, err = _require_project_participant(
            admin_client,
            project_id,
            user_id,
            role,
            allow_draft_for_client=True,
        )
        if err:
            return err

        rows = (
            admin_client.table("project_documents")
            .select("*")
            .eq("id", doc_id.strip())
            .eq("project_id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows:
            return jsonify({"error": "Document not found."}), 404

        doc = rows[0]
        if role == "client" and doc.get("visibility_scope", "SHARED") != "SHARED":
            return jsonify({"error": "This document is not shared with the client."}), 403

        signed = admin_client.storage.from_(PROJECT_FILES_BUCKET).create_signed_url(doc["storage_path"], 300)
        url = (
            signed.get("signedURL") or signed.get("signedUrl")
            if isinstance(signed, dict)
            else getattr(signed, "signedURL", None) or getattr(signed, "signed_url", None)
        )
        if not url:
            return jsonify({"error": "Unable to generate download link right now."}), 500
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase4()
        return jsonify({"error": "Unable to authorize document download right now."}), 500

    return (
        jsonify(
            {
                "download_url": url,
                "file_name": doc.get("file_name") or "document",
                "mime_type": doc.get("mime_type") or "application/octet-stream",
                "file_size": int(doc.get("file_size") or 0),
                "expires_in": 300,
            }
        ),
        200,
    )


@workspace_bp.get("/projects/<project_id>/clarifications")
@rate_limit(max_requests=45, window_seconds=60, scope="list_clarifications")
@require_verified_session
def list_clarifications(project_id: str):
    ctx = g.auth_context
    role = ctx["role"]
    user_id = str(ctx["profile"]["id"])

    try:
        admin_client = create_admin_client()
        project, _member, err = _require_project_participant(
            admin_client,
            project_id,
            user_id,
            role,
            allow_draft_for_client=False,
        )
        if err:
            return err

        items = _serialize_clarifications(admin_client, project_id.strip(), role)
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return jsonify({"clarifications": [], "schema_ready": False}), 200
        return jsonify({"error": "Unable to load clarifications right now."}), 500

    return (
        jsonify(
            {
                "project_status": project.get("status"),
                "clarifications": items,
                "total": len(items),
                "schema_ready": True,
            }
        ),
        200,
    )


@workspace_bp.post("/projects/<project_id>/clarifications")
@rate_limit(max_requests=25, window_seconds=60, scope="create_clarification")
@require_role("developer")
def create_clarification(project_id: str):
    ctx = g.auth_context
    profile = ctx["profile"]
    developer_id = str(profile["id"])
    data = _json_body()

    question_text = str(data.get("question_text") or "").strip()
    context_note = str(data.get("context_note") or "").strip()
    follow_up_of = str(data.get("follow_up_of") or "").strip() or None

    if len(question_text) < 5 or len(question_text) > 2000:
        return jsonify({"error": "Clarification question must be between 5 and 2,000 characters."}), 400
    if len(context_note) > 1500:
        return jsonify({"error": "Context note must be 1,500 characters or fewer."}), 400
    if follow_up_of and not _is_valid_uuid(follow_up_of):
        return jsonify({"error": "Invalid follow-up reference ID."}), 400

    try:
        admin_client = create_admin_client()
        project, _member, err = _require_project_participant(
            admin_client,
            project_id,
            developer_id,
            "developer",
            require_assigned_dev=True,
            require_active=True,
        )
        if err:
            return err

        if follow_up_of:
            parent_rows = (
                admin_client.table("clarifications")
                .select("id")
                .eq("id", follow_up_of)
                .eq("project_id", project_id.strip())
                .limit(1)
                .execute()
                .data
                or []
            )
            if not parent_rows:
                return jsonify({"error": "Referenced clarification thread does not exist on this project."}), 404

        now_iso = _now_utc().isoformat()
        inserted = (
            admin_client.table("clarifications")
            .insert(
                {
                    "project_id": project_id.strip(),
                    "created_by": developer_id,
                    "question_text": question_text,
                    "context_note": context_note,
                    "source_type": "MANUAL",
                    "status": "OPEN",
                    "follow_up_of": follow_up_of,
                    "created_at": now_iso,
                    "updated_at": now_iso,
                }
            )
            .execute()
            .data
            or []
        )

        admin_client.table("project_status_history").insert(
            {
                "project_id": project_id.strip(),
                "previous_status": project.get("status"),
                "new_status": project.get("status"),
                "event_type": "CLARIFICATION_ASKED",
                "actor_id": developer_id,
                "note": f"Developer asked a clarification question.",
                "created_at": now_iso,
            }
        ).execute()

        create_notification(
            admin_client,
            user_id=str(project["client_id"]),
            project_id=project_id.strip(),
            event_type="CLARIFICATION_ASKED",
            title=f"New clarification question on {project.get('title')}",
            body=f"{profile['username']}: {question_text[:180]}",
            target_tab="clarifications",
        )
        items = _serialize_clarifications(admin_client, project_id.strip(), "developer")
        created_item = next((i for i in items if i["id"] == str(inserted[0]["id"])), items[0])
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase4()
        return jsonify({"error": "Unable to send clarification question right now."}), 500

    email_sent = _notify_user_email_nonblocking(
        admin_client,
        recipient_id=str(project["client_id"]),
        actor_username=profile["username"],
        project_title=project.get("title") or "ClarifyAI Project",
        event_heading="New Clarification Question",
        summary_text=question_text[:400],
        action_hint="Open Clarifications in your Client Dashboard to answer or attach supporting documents.",
        event_type="CLARIFICATION_ASKED",
    )
    return jsonify({"message": "Clarification question sent to the client.", "clarification": created_item, "email_sent": email_sent}), 201


@workspace_bp.post("/projects/<project_id>/clarifications/<clarification_id>/answer")
@rate_limit(max_requests=25, window_seconds=60, scope="answer_clarification")
@require_role("client")
def answer_clarification(project_id: str, clarification_id: str):
    if not _is_valid_uuid(clarification_id):
        return jsonify({"error": "Invalid clarification ID."}), 400

    ctx = g.auth_context
    profile = ctx["profile"]
    client_id = str(profile["id"])

    if request.content_type and "multipart/form-data" in request.content_type.lower():
        answer_text = str(request.form.get("answer_text") or "").strip()
        file_storage = request.files.get("document") or request.files.get("file")
        existing_doc_id = str(request.form.get("document_id") or "").strip() or None
    else:
        data = _json_body()
        answer_text = str(data.get("answer_text") or "").strip()
        file_storage = None
        existing_doc_id = str(data.get("document_id") or "").strip() or None

    if len(answer_text) < 2 or len(answer_text) > 3000:
        return jsonify({"error": "Answer must be between 2 and 3,000 characters."}), 400
    if existing_doc_id and not _is_valid_uuid(existing_doc_id):
        return jsonify({"error": "Invalid supporting document ID."}), 400

    try:
        admin_client = create_admin_client()
        project, member, err = _require_project_participant(
            admin_client,
            project_id,
            client_id,
            "client",
            require_assigned_dev=True,
            require_active=True,
        )
        if err:
            return err

        clar_rows = (
            admin_client.table("clarifications")
            .select("*")
            .eq("id", clarification_id.strip())
            .eq("project_id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not clar_rows:
            return jsonify({"error": "Clarification question not found."}), 404

        doc_id_to_link = None
        if file_storage:
            doc_row, upload_err = _upload_project_file(
                admin_client,
                project_id=project_id.strip(),
                user_id=client_id,
                uploader_role="client",
                file_storage=file_storage,
                category="CLARIFICATION_SUPPORT",
                description="Supporting document for clarification answer",
            )
            if upload_err:
                return jsonify({"error": upload_err}), 400
            doc_id_to_link = str(doc_row["id"])
        elif existing_doc_id:
            own_doc = (
                admin_client.table("project_documents")
                .select("id")
                .eq("id", existing_doc_id)
                .eq("project_id", project_id.strip())
                .limit(1)
                .execute()
                .data
                or []
            )
            if not own_doc:
                return jsonify({"error": "Selected supporting document does not belong to this project."}), 404
            doc_id_to_link = existing_doc_id

        now_iso = _now_utc().isoformat()
        admin_client.table("clarification_answers").insert(
            {
                "clarification_id": clarification_id.strip(),
                "project_id": project_id.strip(),
                "answered_by": client_id,
                "answer_text": answer_text,
                "document_id": doc_id_to_link,
                "created_at": now_iso,
            }
        ).execute()

        if clar_rows[0].get("status") != "RESOLVED":
            admin_client.table("clarifications").update(
                {"status": "ANSWERED", "updated_at": now_iso}
            ).eq("id", clarification_id.strip()).execute()

        admin_client.table("project_status_history").insert(
            {
                "project_id": project_id.strip(),
                "previous_status": project.get("status"),
                "new_status": project.get("status"),
                "event_type": "CLARIFICATION_ANSWERED",
                "actor_id": client_id,
                "note": "Client answered a clarification question.",
                "created_at": now_iso,
            }
        ).execute()

        create_notification(
            admin_client,
            user_id=str(member["developer_id"]),
            project_id=project_id.strip(),
            event_type="CLARIFICATION_ANSWERED",
            title=f"Client answered clarification on {project.get('title')}",
            body=f"{profile['username']}: {answer_text[:180]}",
            target_tab="clarifications",
        )
        items = _serialize_clarifications(admin_client, project_id.strip(), "client")
        updated_item = next((i for i in items if i["id"] == clarification_id.strip()), None)
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase4()
        return jsonify({"error": "Unable to submit clarification answer right now."}), 500

    email_sent = _notify_user_email_nonblocking(
        admin_client,
        recipient_id=str(member["developer_id"]),
        actor_username=profile["username"],
        project_title=project.get("title") or "ClarifyAI Project",
        event_heading="Clarification Answered by Client",
        summary_text=answer_text[:400],
        action_hint="Open Clarifications in your Developer Dashboard to review the response and any attached files.",
        event_type="CLARIFICATION_ANSWERED",
    )
    return jsonify({"message": "Answer submitted.", "clarification": updated_item, "email_sent": email_sent}), 201


@workspace_bp.post("/projects/<project_id>/clarifications/<clarification_id>/resolve")
@rate_limit(max_requests=25, window_seconds=60, scope="resolve_clarification")
@require_role("developer")
def resolve_clarification(project_id: str, clarification_id: str):
    if not _is_valid_uuid(clarification_id):
        return jsonify({"error": "Invalid clarification ID."}), 400

    ctx = g.auth_context
    developer_id = str(ctx["profile"]["id"])

    try:
        admin_client = create_admin_client()
        _project, _member, err = _require_project_participant(
            admin_client,
            project_id,
            developer_id,
            "developer",
            require_assigned_dev=True,
            require_active=True,
        )
        if err:
            return err

        now_iso = _now_utc().isoformat()
        updated = (
            admin_client.table("clarifications")
            .update({"status": "RESOLVED", "resolved_at": now_iso, "updated_at": now_iso})
            .eq("id", clarification_id.strip())
            .eq("project_id", project_id.strip())
            .execute()
            .data
            or []
        )
        if not updated:
            return jsonify({"error": "Clarification question not found."}), 404
        items = _serialize_clarifications(admin_client, project_id.strip(), "developer")
        resolved_item = next((i for i in items if i["id"] == clarification_id.strip()), None)
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase4()
        return jsonify({"error": "Unable to resolve clarification right now."}), 500

    return jsonify({"message": "Clarification marked resolved.", "clarification": resolved_item}), 200


@workspace_bp.get("/projects/<project_id>/messages")
@rate_limit(max_requests=60, window_seconds=60, scope="list_messages")
@require_verified_session
def list_project_messages(project_id: str):
    ctx = g.auth_context
    role = ctx["role"]
    user_id = str(ctx["profile"]["id"])

    try:
        admin_client = create_admin_client()
        project, member, err = _require_project_participant(
            admin_client,
            project_id,
            user_id,
            role,
            allow_draft_for_client=False,
        )
        if err:
            return err

        items = _serialize_messages(admin_client, project_id.strip(), role)
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return jsonify({"messages": [], "schema_ready": False}), 200
        return jsonify({"error": "Unable to load messages right now."}), 500

    raw_limit = request.args.get("limit")
    raw_offset = request.args.get("offset")
    try:
        limit = max(1, min(int(raw_limit), 100)) if raw_limit is not None else 60
        offset = max(0, int(raw_offset)) if raw_offset is not None else 0
    except ValueError:
        return jsonify({"error": "Pagination parameters must be valid integers."}), 400

    paged_items = items[offset : offset + limit]

    return (
        jsonify(
            {
                "messages": paged_items,
                "total": len(items),
                "limit": limit,
                "offset": offset,
                "has_more": (offset + len(paged_items)) < len(items),
                "can_send": bool(member and project.get("status") == "ACTIVE"),
                "project_status": project.get("status"),
                "schema_ready": True,
            }
        ),
        200,
    )


@workspace_bp.post("/projects/<project_id>/messages")
@rate_limit(max_requests=35, window_seconds=60, scope="send_message")
@require_verified_session
def send_project_message(project_id: str):
    ctx = g.auth_context
    role = ctx["role"]
    profile = ctx["profile"]
    user_id = str(profile["id"])

    if request.content_type and "multipart/form-data" in request.content_type.lower():
        body = str(request.form.get("body") or "").strip()
        file_storage = request.files.get("attachment") or request.files.get("file")
    else:
        body = str(_json_body().get("body") or "").strip()
        file_storage = None

    if not body and not file_storage:
        return jsonify({"error": "Enter a message or attach a permitted file."}), 400
    if len(body) > 4000:
        return jsonify({"error": "Message must be 4,000 characters or fewer."}), 400

    try:
        admin_client = create_admin_client()
        project, member, err = _require_project_participant(
            admin_client,
            project_id,
            user_id,
            role,
            require_assigned_dev=True,
            require_active=True,
        )
        if err:
            return err

        doc_id = None
        if file_storage:
            doc_row, upload_err = _upload_project_file(
                admin_client,
                project_id=project_id.strip(),
                user_id=user_id,
                uploader_role=role,
                file_storage=file_storage,
                category="CHAT_ATTACHMENT",
                description="Shared via project chat",
            )
            if upload_err:
                return jsonify({"error": upload_err}), 400
            doc_id = str(doc_row["id"])

        now_iso = _now_utc().isoformat()
        inserted = (
            admin_client.table("project_messages")
            .insert(
                {
                    "project_id": project_id.strip(),
                    "sender_id": user_id,
                    "message_type": "ATTACHMENT" if doc_id else "TEXT",
                    "body": body,
                    "attachment_document_id": doc_id,
                    "created_at": now_iso,
                }
            )
            .execute()
            .data
            or []
        )

        admin_client.table("projects").update({"updated_at": now_iso}).eq("id", project_id.strip()).execute()

        counterpart_id = str(member["developer_id"]) if role == "client" else str(project["client_id"])
        preview = body[:160] if body else "Sent a file attachment"
        create_notification(
            admin_client,
            user_id=counterpart_id,
            project_id=project_id.strip(),
            event_type="CHAT_MESSAGE",
            title=f"New message in {project.get('title')}",
            body=f"{profile['username']}: {preview}",
            target_tab="messages",
        )

        items = _serialize_messages(admin_client, project_id.strip(), role)
        created_msg = next((m for m in items if m["id"] == str(inserted[0]["id"])), items[-1])
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase4()
        return jsonify({"error": "Unable to send message right now."}), 500

    email_sent = _notify_user_email_nonblocking(
        admin_client,
        recipient_id=counterpart_id,
        actor_username=profile["username"],
        project_title=project.get("title") or "ClarifyAI Project",
        event_heading="New Project Chat Message",
        summary_text=body[:300] if body else "A new project document attachment was shared in project chat.",
        action_hint="Open Messages in your ClarifyAI dashboard to reply and preview attachments.",
        event_type="CHAT_MESSAGE",
    )
    return jsonify({"message": created_msg, "email_sent": email_sent}), 201


@workspace_bp.get("/projects/<project_id>/briefs")
@rate_limit(max_requests=45, window_seconds=60, scope="get_project_briefs")
@require_verified_session
def get_project_briefs(project_id: str):
    ctx = g.auth_context
    role = ctx["role"]
    user_id = str(ctx["profile"]["id"])

    try:
        admin_client = create_admin_client()
        _project, _member, err = _require_project_participant(
            admin_client,
            project_id,
            user_id,
            role,
            allow_draft_for_client=False,
        )
        if err:
            return err

        briefs_payload = _serialize_briefs(admin_client, project_id.strip(), role)
        briefs_payload["schema_ready"] = True
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return (
                jsonify(
                    {
                        "brief": {"project_id": project_id.strip(), "current_version": 0, "status": "PENDING"},
                        "versions": [],
                        "schema_ready": False,
                        "ai_status": Config.ai_status_summary(),
                    }
                ),
                200,
            )
        return jsonify({"error": "Unable to load project briefs right now."}), 500

    return jsonify(briefs_payload), 200


@workspace_bp.get("/notifications")
@rate_limit(max_requests=60, window_seconds=60, scope="list_notifications")
@require_verified_session
def list_notifications():
    user_id = str(g.auth_context["profile"]["id"])
    try:
        admin_client = create_admin_client()
        rows = (
            admin_client.table("notifications")
            .select("id, user_id, project_id, event_type, title, body, target_tab, is_read, read_at, created_at")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .limit(30)
            .execute()
            .data
            or []
        )
        unread_count = sum(1 for r in rows if not r.get("is_read"))
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return jsonify({"notifications": [], "unread_count": 0, "schema_ready": False}), 200
        return jsonify({"error": "Unable to load notifications right now."}), 500

    return (
        jsonify(
            {
                "notifications": rows,
                "unread_count": unread_count,
                "schema_ready": True,
            }
        ),
        200,
    )


@workspace_bp.post("/notifications/<notification_id>/read")
@rate_limit(max_requests=40, window_seconds=60, scope="read_notification")
@require_verified_session
def mark_notification_read(notification_id: str):
    if not _is_valid_uuid(notification_id):
        return jsonify({"error": "Invalid notification ID."}), 400
    user_id = str(g.auth_context["profile"]["id"])
    try:
        admin_client = create_admin_client()
        now_iso = _now_utc().isoformat()
        updated = (
            admin_client.table("notifications")
            .update({"is_read": True, "read_at": now_iso})
            .eq("id", notification_id.strip())
            .eq("user_id", user_id)
            .execute()
            .data
            or []
        )
        if not updated:
            return jsonify({"error": "Notification not found."}), 404
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase4()
        return jsonify({"error": "Unable to update notification right now."}), 500

    return jsonify({"notification": updated[0]}), 200


@workspace_bp.post("/notifications/read-all")
@rate_limit(max_requests=20, window_seconds=60, scope="read_all_notifications")
@require_verified_session
def mark_all_notifications_read():
    user_id = str(g.auth_context["profile"]["id"])
    try:
        admin_client = create_admin_client()
        now_iso = _now_utc().isoformat()
        admin_client.table("notifications").update(
            {"is_read": True, "read_at": now_iso}
        ).eq("user_id", user_id).eq("is_read", False).execute()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase4()
        return jsonify({"error": "Unable to mark notifications read right now."}), 500

    return jsonify({"message": "All notifications marked read."}), 200
