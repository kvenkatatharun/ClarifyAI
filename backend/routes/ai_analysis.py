from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from flask import Blueprint, g, jsonify, request

from ai_service import (
    PROJECT_FILES_BUCKET,
    _format_ist,
    _normalize_classified_list,
    assemble_project_context,
    generate_report_pdf_bytes,
    recover_stale_ai_runs,
    store_report_pdf_document,
    submit_background_ai_run,
)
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
    _is_missing_schema_error,
    _is_valid_uuid,
    _now_utc,
    create_notification,
)
from routes.workspace import _require_project_participant
from supabase_client import create_admin_client

ai_bp = Blueprint("ai_analysis", __name__, url_prefix="/api")
_REAL_SEND_AI_EMAIL = send_workspace_notification_email

ALLOWED_RUN_MODES = {"INITIAL_ANALYSIS", "REANALYSIS", "FINAL_BRIEF"}

_RUN_COLS = (
    "id, project_id, run_mode, status, provider, model_name, attempt_number, "
    "retry_of_run_id, based_on_report_id, input_snapshot, unreadable_documents, "
    "error_code, error_message, retry_after_seconds, timeout_at, started_at, "
    "completed_at, created_at"
)
_REPORT_COLS = (
    "id, project_id, run_id, version_number, report_kind, status, visibility_scope, "
    "title, summary, structured_content, suggested_questions, unreadable_documents, "
    "pdf_document_id, brief_version_id, sent_message_id, edited_at, approved_at, "
    "sent_at, created_at, updated_at"
)
_BRIEF_COLS = (
    "id, project_id, current_version, latest_version_id, status, confirmed_by, "
    "confirmed_at, created_at, updated_at"
)


def _json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _schema_missing_phase5():
    return (
        jsonify(
            {
                "error": "Phase 5 AI tables are not configured yet. Please run the Phase 5 SQL migration in Supabase SQL Editor.",
                "code": "SCHEMA_MISSING",
            }
        ),
        503,
    )


def _send_email_safe(
    admin_client,
    *,
    recipient_id: str,
    actor_username: str,
    project_title: str,
    event_heading: str,
    summary_text: str,
    action_hint: str,
    event_type: str = "AI_REPORT",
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
            "A new AI analysis or brief update is available in your ClarifyAI workspace."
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
        if send_workspace_notification_email is _REAL_SEND_AI_EMAIL:
            dispatch_email_async(send_workspace_notification_email, **mail_kwargs)
        else:
            send_workspace_notification_email(**mail_kwargs)
        return True
    except (EmailSendError, Exception):
        return False


def _serialize_run(run: dict) -> dict:
    return {
        "id": str(run["id"]),
        "project_id": str(run["project_id"]),
        "run_mode": run.get("run_mode"),
        "status": run.get("status"),
        "provider": run.get("provider"),
        "model_name": run.get("model_name"),
        "attempt_number": int(run.get("attempt_number") or 1),
        "retry_of_run_id": str(run["retry_of_run_id"]) if run.get("retry_of_run_id") else None,
        "based_on_report_id": str(run["based_on_report_id"]) if run.get("based_on_report_id") else None,
        "input_snapshot": run.get("input_snapshot") or {},
        "unreadable_documents": run.get("unreadable_documents") or [],
        "error_code": run.get("error_code"),
        "error_message": run.get("error_message") or "",
        "retry_after_seconds": run.get("retry_after_seconds"),
        "timeout_at": run.get("timeout_at"),
        "started_at": run.get("started_at"),
        "completed_at": run.get("completed_at"),
        "created_at": run.get("created_at"),
    }


def _serialize_report(rep: dict) -> dict:
    return {
        "id": str(rep["id"]),
        "project_id": str(rep["project_id"]),
        "run_id": str(rep["run_id"]),
        "version_number": int(rep.get("version_number") or 1),
        "report_kind": rep.get("report_kind") or "AI_ANALYSIS_REPORT",
        "status": rep.get("status") or "DRAFT_REVIEW",
        "visibility_scope": rep.get("visibility_scope") or "DEVELOPER_ONLY",
        "title": rep.get("title") or "",
        "summary": rep.get("summary") or "",
        "structured_content": rep.get("structured_content") or {},
        "suggested_questions": rep.get("suggested_questions") or [],
        "unreadable_documents": rep.get("unreadable_documents") or [],
        "pdf_document_id": str(rep["pdf_document_id"]) if rep.get("pdf_document_id") else None,
        "brief_version_id": str(rep["brief_version_id"]) if rep.get("brief_version_id") else None,
        "sent_message_id": str(rep["sent_message_id"]) if rep.get("sent_message_id") else None,
        "edited_at": rep.get("edited_at"),
        "approved_at": rep.get("approved_at"),
        "sent_at": rep.get("sent_at"),
        "created_at": rep.get("created_at"),
        "updated_at": rep.get("updated_at"),
    }


@ai_bp.get("/projects/<project_id>/ai/status")
@rate_limit(max_requests=60, window_seconds=60, scope="ai_status")
@require_role("developer")
def get_project_ai_status(project_id: str):
    ctx = g.auth_context
    developer_id = str(ctx["profile"]["id"])
    lightweight = str(request.args.get("poll") or request.args.get("light") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }

    try:
        admin_client = create_admin_client()
        project, _member, err = _require_project_participant(
            admin_client,
            project_id,
            developer_id,
            "developer",
            require_assigned_dev=True,
        )
        if err:
            return err

        pid = project_id.strip()

        if lightweight:
            runs = (
                admin_client.table("ai_analysis_runs")
                .select(_RUN_COLS)
                .eq("project_id", pid)
                .order("created_at", desc=True)
                .limit(20)
                .execute()
                .data
                or []
            )
            now_dt = _now_utc()
            has_overdue = False
            for r in runs:
                if r.get("status") in {"QUEUED", "RUNNING"} and r.get("timeout_at"):
                    try:
                        t_dt = datetime.fromisoformat(str(r["timeout_at"]).replace("Z", "+00:00"))
                        if t_dt <= now_dt:
                            has_overdue = True
                            break
                    except ValueError:
                        continue
            if has_overdue:
                recover_stale_ai_runs(admin_client, project_id=pid)
                runs = (
                    admin_client.table("ai_analysis_runs")
                    .select(_RUN_COLS)
                    .eq("project_id", pid)
                    .order("created_at", desc=True)
                    .limit(20)
                    .execute()
                    .data
                    or []
                )
            reports = []
            brief_rows = []
        else:
            recover_stale_ai_runs(admin_client, project_id=pid)
            with ThreadPoolExecutor(max_workers=3) as pool:
                f_runs = pool.submit(
                    lambda: admin_client.table("ai_analysis_runs")
                    .select(_RUN_COLS)
                    .eq("project_id", pid)
                    .order("created_at", desc=True)
                    .limit(20)
                    .execute()
                    .data
                    or []
                )
                f_reports = pool.submit(
                    lambda: admin_client.table("ai_analysis_reports")
                    .select(_REPORT_COLS)
                    .eq("project_id", pid)
                    .order("created_at", desc=True)
                    .limit(25)
                    .execute()
                    .data
                    or []
                )
                f_briefs = pool.submit(
                    lambda: admin_client.table("project_briefs")
                    .select(_BRIEF_COLS)
                    .eq("project_id", pid)
                    .limit(1)
                    .execute()
                    .data
                    or []
                )
                runs = f_runs.result()
                reports = f_reports.result()
                brief_rows = f_briefs.result()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return (
                jsonify(
                    {
                        "ai_config": Config.ai_status_summary(),
                        "schema_ready": False,
                        "runs": [],
                        "reports": [],
                        "active_run": None,
                        "brief": None,
                    }
                ),
                200,
            )
        return jsonify({"error": "Unable to load AI analysis status right now."}), 500

    serialized_runs = [_serialize_run(r) for r in runs]
    active_run = next((r for r in serialized_runs if r["status"] in {"QUEUED", "RUNNING"}), None)

    if lightweight:
        return (
            jsonify(
                {
                    "ai_config": Config.ai_status_summary(),
                    "schema_ready": True,
                    "lightweight": True,
                    "project_status": project.get("status"),
                    "runs": serialized_runs,
                    "active_run": active_run,
                }
            ),
            200,
        )

    return (
        jsonify(
            {
                "ai_config": Config.ai_status_summary(),
                "schema_ready": True,
                "project_status": project.get("status"),
                "runs": serialized_runs,
                "active_run": active_run,
                "reports": [_serialize_report(r) for r in reports],
                "brief": brief_rows[0] if brief_rows else None,
            }
        ),
        200,
    )


@ai_bp.post("/projects/<project_id>/ai/analyze")
@rate_limit(max_requests=12, window_seconds=60, scope="ai_analyze")
@require_role("developer")
def start_project_ai_analysis(project_id: str):
    if not Config.ai_configured():
        return (
            jsonify(
                {
                    "error": "AI provider is not configured on the backend. Set AI_PROVIDER, AI_API_KEY, and AI_MODEL in backend/.env.",
                    "code": "AI_UNCONFIGURED",
                }
            ),
            503,
        )

    ctx = g.auth_context
    developer_id = str(ctx["profile"]["id"])
    data = _json_body()
    run_mode = str(data.get("run_mode") or "INITIAL_ANALYSIS").strip().upper()
    if run_mode not in ALLOWED_RUN_MODES:
        return jsonify({"error": "Invalid AI run mode."}), 400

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

        recover_stale_ai_runs(admin_client, project_id=project_id.strip())

        active = (
            admin_client.table("ai_analysis_runs")
            .select("id, status")
            .eq("project_id", project_id.strip())
            .in_("status", ["QUEUED", "RUNNING"])
            .limit(1)
            .execute()
            .data
            or []
        )
        if active:
            return (
                jsonify(
                    {
                        "error": "An AI analysis job is already running for this project. Wait for it to finish before starting another.",
                        "active_run_id": str(active[0]["id"]),
                    }
                ),
                409,
            )

        based_on_report = None
        if run_mode in {"REANALYSIS", "FINAL_BRIEF"}:
            prev = (
                admin_client.table("ai_analysis_reports")
                .select("*")
                .eq("project_id", project_id.strip())
                .order("created_at", desc=True)
                .limit(1)
                .execute()
                .data
                or []
            )
            based_on_report = prev[0] if prev else None

        context_preview = assemble_project_context(
            admin_client, project_id.strip(), based_on_report=based_on_report
        )

        try:
            run_row = submit_background_ai_run(
                admin_client,
                project_id=project_id.strip(),
                developer_id=developer_id,
                run_mode=run_mode,
                attempt_number=1,
                based_on_report_id=str(based_on_report["id"]) if based_on_report else None,
                snapshot_summary=context_preview["snapshot_summary"],
                unreadable_docs=context_preview["unreadable_documents"],
                preassembled_context=context_preview,
            )
        except Exception as ins_exc:
            msg = str(ins_exc).lower()
            if "23505" in msg or "duplicate" in msg or "unique" in msg:
                return (
                    jsonify(
                        {
                            "error": "An AI analysis job is already queued or running for this project."
                        }
                    ),
                    409,
                )
            raise
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase5()
        return jsonify({"error": "Unable to start AI analysis right now."}), 500

    return (
        jsonify(
            {
                "message": "AI analysis queued in the background.",
                "run": _serialize_run(run_row),
            }
        ),
        202,
    )


@ai_bp.post("/projects/<project_id>/ai/runs/<run_id>/retry")
@rate_limit(max_requests=12, window_seconds=60, scope="ai_retry")
@require_role("developer")
def retry_project_ai_run(project_id: str, run_id: str):
    if not _is_valid_uuid(run_id):
        return jsonify({"error": "Invalid AI run ID."}), 400
    if not Config.ai_configured():
        return jsonify({"error": "AI provider is not configured on the backend.", "code": "AI_UNCONFIGURED"}), 503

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

        recover_stale_ai_runs(admin_client, project_id=project_id.strip())

        old_rows = (
            admin_client.table("ai_analysis_runs")
            .select("*")
            .eq("id", run_id.strip())
            .eq("project_id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not old_rows:
            return jsonify({"error": "AI run not found."}), 404
        old_run = old_rows[0]

        if old_run.get("status") not in {"FAILED", "TIMED_OUT", "RATE_LIMITED"}:
            return jsonify({"error": "Only failed, timed-out, or rate-limited runs can be retried."}), 409

        active = (
            admin_client.table("ai_analysis_runs")
            .select("id")
            .eq("project_id", project_id.strip())
            .in_("status", ["QUEUED", "RUNNING"])
            .limit(1)
            .execute()
            .data
            or []
        )
        if active:
            return jsonify({"error": "Another AI run is currently active for this project."}), 409

        run_row = submit_background_ai_run(
            admin_client,
            project_id=project_id.strip(),
            developer_id=developer_id,
            run_mode=old_run.get("run_mode") or "INITIAL_ANALYSIS",
            attempt_number=int(old_run.get("attempt_number") or 1) + 1,
            retry_of_run_id=str(old_run["id"]),
            based_on_report_id=old_run.get("based_on_report_id"),
            snapshot_summary=old_run.get("input_snapshot") or {},
            unreadable_docs=old_run.get("unreadable_documents") or [],
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase5()
        return jsonify({"error": "Unable to retry AI run right now."}), 500

    return jsonify({"message": "AI analysis retry queued.", "run": _serialize_run(run_row)}), 202


@ai_bp.patch("/projects/<project_id>/ai/reports/<report_id>")
@rate_limit(max_requests=25, window_seconds=60, scope="ai_edit_report")
@require_role("developer")
def edit_draft_ai_report(project_id: str, report_id: str):
    if not _is_valid_uuid(report_id):
        return jsonify({"error": "Invalid report ID."}), 400

    ctx = g.auth_context
    developer_id = str(ctx["profile"]["id"])
    data = _json_body()

    try:
        admin_client = create_admin_client()
        _project, _member, err = _require_project_participant(
            admin_client,
            project_id,
            developer_id,
            "developer",
            require_assigned_dev=True,
        )
        if err:
            return err

        rep_rows = (
            admin_client.table("ai_analysis_reports")
            .select("*")
            .eq("id", report_id.strip())
            .eq("project_id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rep_rows:
            return jsonify({"error": "Report not found."}), 404
        rep = rep_rows[0]

        if rep.get("approved_at") is not None or rep.get("status") != "DRAFT_REVIEW":
            return (
                jsonify(
                    {
                        "error": "Approved and sent reports are locked. Trigger a new AI run or revision instead."
                    }
                ),
                409,
            )

        title = str(data.get("title") if "title" in data else rep.get("title") or "").strip()[:160]
        summary = str(data.get("summary") if "summary" in data else rep.get("summary") or "").strip()[:1500]
        if len(title) < 3 or len(summary) < 5:
            return jsonify({"error": "Report title and summary cannot be empty."}), 400

        # Ground any developer-edited structured items against actual client corpus so developers
        # also cannot mark unaccepted AI suggestions as CLIENT_CONFIRMED on the client's behalf.
        structured = dict(rep.get("structured_content") or {})
        if isinstance(data.get("structured_content"), dict):
            incoming = data["structured_content"]
            context = assemble_project_context(admin_client, project_id.strip())
            client_corpus = context["client_corpus"]

            if isinstance(incoming.get("project_overview"), str):
                structured["project_overview"] = incoming["project_overview"].strip()[:2500]

            classified_keys = (
                "main_objectives", "functional_requirements", "non_functional_requirements",
                "expected_features", "technical_requirements", "assumptions_and_confirmations",
                "suggested_technical_approach", "suggested_development_plan",
                "confirmed_objectives", "final_functional_requirements", "final_non_functional_requirements",
                "agreed_features", "technology_decisions", "deliverables",
                "scope_and_exclusions", "dependencies", "remaining_assumptions", "agreed_milestones",
            )
            for key in classified_keys:
                if key in incoming:
                    structured[key] = _normalize_classified_list(incoming.get(key), client_corpus, key)

            for str_list_key in ("incomplete_details", "risks_and_human_confirmations", "unresolved_items"):
                if str_list_key in incoming and isinstance(incoming[str_list_key], list):
                    structured[str_list_key] = [
                        str(x or "").strip()[:500] for x in incoming[str_list_key][:30] if str(x or "").strip()
                    ]

            if isinstance(incoming.get("clarification_status"), str):
                structured["clarification_status"] = incoming["clarification_status"].strip()[:800]

        suggested_questions = rep.get("suggested_questions") or []
        if "suggested_questions" in data and isinstance(data["suggested_questions"], list):
            cleaned_q = []
            for q in data["suggested_questions"][:20]:
                if isinstance(q, dict) and str(q.get("question_text") or "").strip():
                    cleaned_q.append(
                        {
                            "question_text": str(q.get("question_text")).strip()[:600],
                            "context_note": str(q.get("context_note") or "").strip()[:400],
                            "target_topic": str(q.get("target_topic") or "Requirements").strip()[:80],
                        }
                    )
            suggested_questions = cleaned_q

        now_iso = _now_utc().isoformat()
        updated = (
            admin_client.table("ai_analysis_reports")
            .update(
                {
                    "title": title,
                    "summary": summary,
                    "structured_content": structured,
                    "suggested_questions": suggested_questions,
                    "edited_by": developer_id,
                    "edited_at": now_iso,
                    "updated_at": now_iso,
                }
            )
            .eq("id", report_id.strip())
            .is_("approved_at", "null")
            .execute()
            .data
            or []
        )
        if not updated:
            return jsonify({"error": "Report is locked or was modified concurrently."}), 409
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase5()
        return jsonify({"error": "Unable to save report edits right now."}), 500

    return jsonify({"message": "Draft report updated.", "report": _serialize_report(updated[0])}), 200


@ai_bp.post("/projects/<project_id>/ai/reports/<report_id>/send-questions")
@rate_limit(max_requests=20, window_seconds=60, scope="ai_send_questions")
@require_role("developer")
def send_ai_suggested_questions(project_id: str, report_id: str):
    if not _is_valid_uuid(report_id):
        return jsonify({"error": "Invalid report ID."}), 400

    ctx = g.auth_context
    profile = ctx["profile"]
    developer_id = str(profile["id"])
    data = _json_body()
    raw_questions = data.get("questions")

    if not isinstance(raw_questions, list) or not raw_questions:
        return jsonify({"error": "Select at least one clarification question to send."}), 400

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

        rep_rows = (
            admin_client.table("ai_analysis_reports")
            .select("id")
            .eq("id", report_id.strip())
            .eq("project_id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rep_rows:
            return jsonify({"error": "Report not found."}), 404

        now_iso = _now_utc().isoformat()
        to_insert = []
        for q in raw_questions[:15]:
            q_text = str(q.get("question_text") if isinstance(q, dict) else q or "").strip()
            if len(q_text) < 5:
                continue
            note = str(q.get("context_note") or "").strip() if isinstance(q, dict) else ""
            to_insert.append(
                {
                    "project_id": project_id.strip(),
                    "created_by": developer_id,
                    "question_text": q_text[:2000],
                    "context_note": note[:1500],
                    "source_type": "AI_SUGGESTED_EDITED",
                    "status": "OPEN",
                    "ai_source_report_id": report_id.strip(),
                    "created_at": now_iso,
                    "updated_at": now_iso,
                }
            )
        if not to_insert:
            return jsonify({"error": "Questions must be at least 5 characters long."}), 400

        inserted = admin_client.table("clarifications").insert(to_insert).execute().data or []
        admin_client.table("project_status_history").insert(
            {
                "project_id": project_id.strip(),
                "previous_status": project.get("status"),
                "new_status": project.get("status"),
                "event_type": "AI_QUESTIONS_SENT",
                "actor_id": developer_id,
                "note": f"Developer reviewed and sent {len(inserted)} clarification question(s).",
                "created_at": now_iso,
            }
        ).execute()

        create_notification(
            admin_client,
            user_id=str(project["client_id"]),
            project_id=project_id.strip(),
            event_type="CLARIFICATION_ASKED",
            title=f"{len(inserted)} new clarification question(s) on {project.get('title')}",
            body=f"{profile['username']} sent clarification questions for your review.",
            target_tab="clarifications",
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase5()
        return jsonify({"error": "Unable to send clarification questions right now."}), 500

    email_sent = _send_email_safe(
        admin_client,
        recipient_id=str(project["client_id"]),
        actor_username=profile["username"],
        project_title=project.get("title") or "ClarifyAI Project",
        event_heading="New Clarification Questions",
        summary_text=f"{len(inserted)} developer-reviewed clarification question(s) are waiting for your answers.",
        action_hint="Open Clarifications in your Client Dashboard to answer or attach supporting documents.",
        event_type="CLARIFICATION_ASKED",
    )
    return (
        jsonify(
            {
                "message": f"Sent {len(inserted)} clarification question(s) to the client.",
                "sent_count": len(inserted),
                "email_sent": email_sent,
            }
        ),
        201,
    )


@ai_bp.post("/projects/<project_id>/ai/reports/<report_id>/approve")
@rate_limit(max_requests=20, window_seconds=60, scope="ai_approve_report")
@require_role("developer")
def approve_ai_report(project_id: str, report_id: str):
    if not _is_valid_uuid(report_id):
        return jsonify({"error": "Invalid report ID."}), 400

    ctx = g.auth_context
    profile = ctx["profile"]
    developer_id = str(profile["id"])

    try:
        admin_client = create_admin_client()
        project, _member, err = _require_project_participant(
            admin_client,
            project_id,
            developer_id,
            "developer",
            require_assigned_dev=True,
        )
        if err:
            return err

        rep_rows = (
            admin_client.table("ai_analysis_reports")
            .select("*")
            .eq("id", report_id.strip())
            .eq("project_id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rep_rows:
            return jsonify({"error": "Report not found."}), 404
        rep = rep_rows[0]

        if rep.get("approved_at") is not None or rep.get("status") != "DRAFT_REVIEW":
            return jsonify({"error": "This report version is already approved and locked."}), 409

        client_rows = (
            admin_client.table("profiles")
            .select("id, username")
            .eq("id", str(project["client_id"]))
            .limit(1)
            .execute()
            .data
            or []
        )
        client_username = client_rows[0]["username"] if client_rows else "Client"
        now_dt = _now_utc()
        now_iso = now_dt.isoformat()
        gen_ist = _format_ist(now_dt)

        pdf_bytes = generate_report_pdf_bytes(
            report_title=rep.get("title") or project.get("title") or "ClarifyAI Report",
            report_kind=rep.get("report_kind") or "AI_ANALYSIS_REPORT",
            version_number=int(rep.get("version_number") or 1),
            project_title=project.get("title") or "Project",
            project_id=project_id.strip(),
            client_username=client_username,
            developer_username=profile["username"],
            generated_at_ist=gen_ist,
            summary=rep.get("summary") or "",
            structured_content=rep.get("structured_content") or {},
        )

        kind_slug = "Final_Brief" if rep.get("report_kind") == "FINAL_BRIEF" else "Analysis_Report"
        pdf_name = f"ClarifyAI_{kind_slug}_v{int(rep.get('version_number') or 1)}.pdf"
        doc_row = store_report_pdf_document(
            admin_client,
            project_id=project_id.strip(),
            developer_id=developer_id,
            file_name=pdf_name,
            pdf_bytes=pdf_bytes,
            category="REPORT_DRAFT",
            visibility_scope="DEVELOPER_ONLY",
            description=f"Approved & locked {kind_slug.replace('_', ' ')} v{rep.get('version_number')}",
        )

        # Ensure parent project_briefs row exists and create an immutable project_brief_versions snapshot
        brief_rows = (
            admin_client.table("project_briefs")
            .select("*")
            .eq("project_id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not brief_rows:
            brief_row = (
                admin_client.table("project_briefs")
                .insert(
                    {
                        "project_id": project_id.strip(),
                        "current_version": 0,
                        "status": "PENDING",
                        "created_at": now_iso,
                        "updated_at": now_iso,
                    }
                )
                .execute()
                .data[0]
            )
        else:
            brief_row = brief_rows[0]

        existing_bv = (
            admin_client.table("project_brief_versions")
            .select("version_number")
            .eq("brief_id", str(brief_row["id"]))
            .order("version_number", desc=True)
            .limit(1)
            .execute()
            .data
            or []
        )
        bv_num = (int(existing_bv[0]["version_number"]) + 1) if existing_bv else 1

        bv_row = (
            admin_client.table("project_brief_versions")
            .insert(
                {
                    "brief_id": str(brief_row["id"]),
                    "project_id": project_id.strip(),
                    "version_number": bv_num,
                    "kind": rep.get("report_kind") or "AI_ANALYSIS_REPORT",
                    "visibility_scope": "DEVELOPER_ONLY",
                    "title": rep.get("title") or pdf_name,
                    "summary": rep.get("summary") or "",
                    "structured_content": rep.get("structured_content") or {},
                    "document_id": str(doc_row["id"]),
                    "source_run_id": str(rep["run_id"]),
                    "created_by": developer_id,
                    "approved_by": developer_id,
                    "approved_at": now_iso,
                    "created_at": now_iso,
                }
            )
            .execute()
            .data[0]
        )

        updated = (
            admin_client.table("ai_analysis_reports")
            .update(
                {
                    "status": "APPROVED",
                    "pdf_document_id": str(doc_row["id"]),
                    "brief_version_id": str(bv_row["id"]),
                    "approved_by": developer_id,
                    "approved_at": now_iso,
                    "updated_at": now_iso,
                }
            )
            .eq("id", report_id.strip())
            .is_("approved_at", "null")
            .execute()
            .data
            or []
        )
        if not updated:
            return jsonify({"error": "Report approval raced concurrently."}), 409

        admin_client.table("project_status_history").insert(
            {
                "project_id": project_id.strip(),
                "previous_status": project.get("status"),
                "new_status": project.get("status"),
                "event_type": "AI_REPORT_APPROVED",
                "actor_id": developer_id,
                "approved_by": developer_id,
                "note": f"Developer approved and locked {pdf_name}.",
                "created_at": now_iso,
            }
        ).execute()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase5()
        return jsonify({"error": "Unable to approve and generate PDF right now."}), 500

    return (
        jsonify(
            {
                "message": "Report approved, PDF generated, and version locked. Click Send to Client to share via Project Chat.",
                "report": _serialize_report(updated[0]),
            }
        ),
        200,
    )


@ai_bp.post("/projects/<project_id>/ai/reports/<report_id>/send-to-client")
@rate_limit(max_requests=20, window_seconds=60, scope="ai_send_to_client")
@require_role("developer")
def send_report_to_client(project_id: str, report_id: str):
    if not _is_valid_uuid(report_id):
        return jsonify({"error": "Invalid report ID."}), 400

    ctx = g.auth_context
    profile = ctx["profile"]
    developer_id = str(profile["id"])

    try:
        admin_client = create_admin_client()
        project, _member, err = _require_project_participant(
            admin_client,
            project_id,
            developer_id,
            "developer",
            require_assigned_dev=True,
        )
        if err:
            return err

        rep_rows = (
            admin_client.table("ai_analysis_reports")
            .select("*")
            .eq("id", report_id.strip())
            .eq("project_id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rep_rows:
            return jsonify({"error": "Report not found."}), 404
        rep = rep_rows[0]

        if rep.get("status") == "SENT":
            return jsonify({"error": "This approved report has already been sent to the client."}), 409
        if rep.get("status") != "APPROVED" or not rep.get("approved_at") or not rep.get("pdf_document_id"):
            return jsonify({"error": "You must approve the edited report before sending it to the client."}), 409

        now_iso = _now_utc().isoformat()
        is_final = rep.get("report_kind") == "FINAL_BRIEF"
        doc_category = "FINAL_BRIEF" if is_final else "AI_ANALYSIS_REPORT"
        msg_type = "FINAL_BRIEF" if is_final else "AI_REPORT"
        ver_num = int(rep.get("version_number") or 1)

        # Promote document and brief version from DEVELOPER_ONLY -> SHARED cleanly
        admin_client.table("project_documents").update(
            {"visibility_scope": "SHARED", "category": doc_category}
        ).eq("id", str(rep["pdf_document_id"])).execute()

        if rep.get("brief_version_id"):
            admin_client.table("project_brief_versions").update(
                {"visibility_scope": "SHARED"}
            ).eq("id", str(rep["brief_version_id"])).execute()

            bv_rows = (
                admin_client.table("project_brief_versions")
                .select("brief_id, version_number")
                .eq("id", str(rep["brief_version_id"]))
                .limit(1)
                .execute()
                .data
                or []
            )
            if bv_rows:
                admin_client.table("project_briefs").update(
                    {
                        "current_version": int(bv_rows[0]["version_number"]),
                        "latest_version_id": str(rep["brief_version_id"]),
                        "status": "PUBLISHED",
                        "updated_at": now_iso,
                    }
                ).eq("id", str(bv_rows[0]["brief_id"])).execute()

        sc = rep.get("structured_content") or {}
        highlights = {
            "kind": rep.get("report_kind"),
            "title": rep.get("title"),
            "summary": rep.get("summary"),
            "generated_at_ist": _format_ist(rep.get("approved_at") or now_iso),
            "unreadable_documents_count": len(rep.get("unreadable_documents") or []),
            "open_questions_count": len(rep.get("suggested_questions") or []),
            "unresolved_count": len(sc.get("unresolved_items") or []),
        }

        if is_final:
            chat_body = (
                f"Final Project Brief v{ver_num} has been published for your confirmation.\n\n"
                f"Summary: {rep.get('summary')}\n\n"
                "Please review the attached PDF and confirm the requirements or request changes under Project Briefs."
            )
        else:
            chat_body = (
                f"Project Requirements Analysis Report (v{ver_num}) is ready.\n\n"
                f"Summary: {rep.get('summary')}\n\n"
                "Please review the attached PDF and respond to the clarification questions so we can refine the final project brief."
            )

        msg_row = (
            admin_client.table("project_messages")
            .insert(
                {
                    "project_id": project_id.strip(),
                    "sender_id": developer_id,
                    "message_type": msg_type,
                    "body": chat_body,
                    "attachment_document_id": str(rep["pdf_document_id"]),
                    "summary_highlights": highlights,
                    "report_version": ver_num,
                    "created_at": now_iso,
                }
            )
            .execute()
            .data[0]
        )

        sent_rep = (
            admin_client.table("ai_analysis_reports")
            .update(
                {
                    "status": "SENT",
                    "visibility_scope": "SHARED",
                    "sent_by": developer_id,
                    "sent_at": now_iso,
                    "sent_message_id": str(msg_row["id"]),
                    "updated_at": now_iso,
                }
            )
            .eq("id", report_id.strip())
            .eq("status", "APPROVED")
            .execute()
            .data
            or []
        )

        admin_client.table("projects").update({"updated_at": now_iso}).eq("id", project_id.strip()).execute()
        admin_client.table("project_status_history").insert(
            {
                "project_id": project_id.strip(),
                "previous_status": project.get("status"),
                "new_status": project.get("status"),
                "event_type": "FINAL_BRIEF_PUBLISHED" if is_final else "AI_REPORT_SENT",
                "actor_id": developer_id,
                "note": f"Shared {doc_category.replace('_', ' ')} v{ver_num} through project chat.",
                "created_at": now_iso,
            }
        ).execute()

        create_notification(
            admin_client,
            user_id=str(project["client_id"]),
            project_id=project_id.strip(),
            event_type=msg_type,
            title=f"{'Final Project Brief' if is_final else 'New AI Report'} v{ver_num} in {project.get('title')}",
            body=f"{profile['username']} posted v{ver_num} in Project Chat & Project Briefs.",
            target_tab="messages",
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase5()
        return jsonify({"error": "Unable to send approved report to the client right now."}), 500

    email_sent = _send_email_safe(
        admin_client,
        recipient_id=str(project["client_id"]),
        actor_username=profile["username"],
        project_title=project.get("title") or "ClarifyAI Project",
        event_heading="Final Project Brief Published" if is_final else "New AI Requirements Report Available",
        summary_text=(
            f"Version v{ver_num} is now available inside your ClarifyAI Project Chat and Project Briefs."
        ),
        action_hint="Sign in and open Messages or Project Briefs to preview and download the PDF.",
        event_type=msg_type,
    )
    return (
        jsonify(
            {
                "message": "Approved PDF report and summary delivered via Project Chat.",
                "report": _serialize_report(sent_rep[0]),
                "chat_message_id": str(msg_row["id"]),
                "email_sent": email_sent,
            }
        ),
        200,
    )


@ai_bp.get("/projects/<project_id>/ai/reports/<report_id>/pdf")
@rate_limit(max_requests=40, window_seconds=60, scope="ai_download_pdf")
@require_verified_session
def download_ai_report_pdf(project_id: str, report_id: str):
    if not _is_valid_uuid(report_id):
        return jsonify({"error": "Invalid report ID."}), 400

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
        )
        if err:
            return err

        rep_rows = (
            admin_client.table("ai_analysis_reports")
            .select("*")
            .eq("id", report_id.strip())
            .eq("project_id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rep_rows:
            return jsonify({"error": "Report not found."}), 404
        rep = rep_rows[0]

        if role == "client" and (
            rep.get("visibility_scope") != "SHARED"
            or rep.get("status") != "SENT"
            or not rep.get("approved_at")
        ):
            return jsonify({"error": "Draft and unapproved reports cannot be accessed by the client."}), 403

        if not rep.get("pdf_document_id"):
            return jsonify({"error": "PDF has not been generated yet. Approve the report first."}), 409

        doc_rows = (
            admin_client.table("project_documents")
            .select("*")
            .eq("id", str(rep["pdf_document_id"]))
            .limit(1)
            .execute()
            .data
            or []
        )
        if not doc_rows:
            return jsonify({"error": "Report PDF record not found."}), 404
        doc = doc_rows[0]

        signed = admin_client.storage.from_(PROJECT_FILES_BUCKET).create_signed_url(doc["storage_path"], 300)
        url = (
            signed.get("signedURL") or signed.get("signedUrl")
            if isinstance(signed, dict)
            else getattr(signed, "signedURL", None) or getattr(signed, "signed_url", None)
        )
        if not url:
            return jsonify({"error": "Unable to generate PDF download URL."}), 500
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase5()
        return jsonify({"error": "Unable to retrieve PDF download link."}), 500

    return jsonify({"download_url": url, "file_name": doc.get("file_name") or "ClarifyAI_Report.pdf"}), 200


@ai_bp.post("/projects/<project_id>/briefs/versions/<version_id>/confirm")
@rate_limit(max_requests=15, window_seconds=60, scope="client_confirm_brief")
@require_role("client")
def confirm_project_brief_version(project_id: str, version_id: str):
    if not _is_valid_uuid(version_id):
        return jsonify({"error": "Invalid brief version ID."}), 400

    ctx = g.auth_context
    profile = ctx["profile"]
    client_id = str(profile["id"])
    data = _json_body()
    accepted_suggestions = data.get("accepted_suggestions") or []
    if not isinstance(accepted_suggestions, list):
        return jsonify({"error": "accepted_suggestions must be a list of items."}), 400
    cleaned_accepts = [str(s or "").strip()[:300] for s in accepted_suggestions if str(s or "").strip()]

    try:
        admin_client = create_admin_client()
        project, member, err = _require_project_participant(
            admin_client,
            project_id,
            client_id,
            "client",
            require_assigned_dev=True,
        )
        if err:
            return err

        bv_rows = (
            admin_client.table("project_brief_versions")
            .select("*")
            .eq("id", version_id.strip())
            .eq("project_id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not bv_rows:
            return jsonify({"error": "Project brief version not found."}), 404
        bv = bv_rows[0]

        if bv.get("visibility_scope") != "SHARED" or not bv.get("approved_at"):
            return jsonify({"error": "Unapproved or internal brief drafts cannot be confirmed."}), 403

        if bv.get("client_confirmed_at"):
            return jsonify({"error": "This brief version is already confirmed."}), 409

        now_iso = _now_utc().isoformat()
        admin_client.table("project_brief_versions").update(
            {
                "client_confirmed_by": client_id,
                "client_confirmed_at": now_iso,
            }
        ).eq("id", version_id.strip()).execute()

        admin_client.table("project_briefs").update(
            {
                "status": "CONFIRMED",
                "confirmed_by": client_id,
                "confirmed_at": now_iso,
                "updated_at": now_iso,
            }
        ).eq("id", str(bv["brief_id"])).execute()

        accept_summary = (
            f" Accepted suggestions: {'; '.join(cleaned_accepts)}"
            if cleaned_accepts
            else ""
        )
        admin_client.table("project_status_history").insert(
            {
                "project_id": project_id.strip(),
                "previous_status": project.get("status"),
                "new_status": project.get("status"),
                "event_type": "BRIEF_REQUIREMENTS_CONFIRMED",
                "actor_id": client_id,
                "approved_by": client_id,
                "note": f"Client confirmed brief v{bv.get('version_number')}.{accept_summary}"[:500],
                "created_at": now_iso,
            }
        ).execute()

        if cleaned_accepts:
            # Record explicit client acceptance as a traceable client message so future re-analysis
            # sees verified client evidence for only those accepted AI suggestions.
            admin_client.table("project_messages").insert(
                {
                    "project_id": project_id.strip(),
                    "sender_id": client_id,
                    "message_type": "TEXT",
                    "body": f"Confirmed requirements (v{bv.get('version_number')}). Accepted optional AI suggestions: " + "; ".join(cleaned_accepts),
                    "created_at": now_iso,
                }
            ).execute()

        create_notification(
            admin_client,
            user_id=str(member["developer_id"]),
            project_id=project_id.strip(),
            event_type="BRIEF_CONFIRMED",
            title=f"Client confirmed requirements on {project.get('title')}",
            body=f"{profile['username']} confirmed brief version v{bv.get('version_number')}.",
            target_tab="project-briefs",
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase5()
        return jsonify({"error": "Unable to confirm brief right now."}), 500

    email_sent = _send_email_safe(
        admin_client,
        recipient_id=str(member["developer_id"]),
        actor_username=profile["username"],
        project_title=project.get("title") or "ClarifyAI Project",
        event_heading="Project Requirements Confirmed",
        summary_text=f"{profile['username']} clicked Confirm Requirements on brief version v{bv.get('version_number')}.",
        action_hint="Open Project Briefs or My Projects in your Developer Dashboard.",
        event_type="BRIEF_CONFIRMED",
    )
    return (
        jsonify(
            {
                "message": f"Requirements confirmed for version v{bv.get('version_number')}.",
                "email_sent": email_sent,
            }
        ),
        200,
    )


@ai_bp.post("/projects/<project_id>/briefs/versions/<version_id>/request-changes")
@rate_limit(max_requests=15, window_seconds=60, scope="client_request_brief_changes")
@require_role("client")
def request_project_brief_changes(project_id: str, version_id: str):
    if not _is_valid_uuid(version_id):
        return jsonify({"error": "Invalid brief version ID."}), 400

    ctx = g.auth_context
    profile = ctx["profile"]
    client_id = str(profile["id"])
    note = str(_json_body().get("note") or "").strip()
    if len(note) < 5 or len(note) > 2000:
        return jsonify({"error": "Please enter specific change notes (5 to 2,000 characters)."}), 400

    try:
        admin_client = create_admin_client()
        project, member, err = _require_project_participant(
            admin_client,
            project_id,
            client_id,
            "client",
            require_assigned_dev=True,
        )
        if err:
            return err

        bv_rows = (
            admin_client.table("project_brief_versions")
            .select("*")
            .eq("id", version_id.strip())
            .eq("project_id", project_id.strip())
            .limit(1)
            .execute()
            .data
            or []
        )
        if not bv_rows:
            return jsonify({"error": "Project brief version not found."}), 404
        bv = bv_rows[0]

        if bv.get("visibility_scope") != "SHARED" or not bv.get("approved_at"):
            return jsonify({"error": "Draft versions cannot be accessed or reviewed by the client."}), 403

        now_iso = _now_utc().isoformat()
        admin_client.table("project_brief_versions").update(
            {"client_change_note": note}
        ).eq("id", version_id.strip()).execute()

        admin_client.table("project_briefs").update(
            {
                "status": "CHANGES_REQUESTED",
                "updated_at": now_iso,
            }
        ).eq("id", str(bv["brief_id"])).execute()

        # Log into project chat as well so re-analysis naturally captures client's exact words
        admin_client.table("project_messages").insert(
            {
                "project_id": project_id.strip(),
                "sender_id": client_id,
                "message_type": "TEXT",
                "body": f"Requested changes on brief v{bv.get('version_number')}: {note}",
                "created_at": now_iso,
            }
        ).execute()

        admin_client.table("project_status_history").insert(
            {
                "project_id": project_id.strip(),
                "previous_status": project.get("status"),
                "new_status": project.get("status"),
                "event_type": "BRIEF_CHANGES_REQUESTED",
                "actor_id": client_id,
                "requested_by": client_id,
                "note": f"Client requested changes on v{bv.get('version_number')}: {note[:300]}",
                "created_at": now_iso,
            }
        ).execute()

        create_notification(
            admin_client,
            user_id=str(member["developer_id"]),
            project_id=project_id.strip(),
            event_type="BRIEF_CHANGES_REQUESTED",
            title=f"Changes requested on {project.get('title')} (v{bv.get('version_number')})",
            body=note[:200],
            target_tab="ai-analysis",
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return _schema_missing_phase5()
        return jsonify({"error": "Unable to submit change request right now."}), 500

    email_sent = _send_email_safe(
        admin_client,
        recipient_id=str(member["developer_id"]),
        actor_username=profile["username"],
        project_title=project.get("title") or "ClarifyAI Project",
        event_heading="Client Requested Brief Changes",
        summary_text=note[:350],
        action_hint="Open AI Analysis to re-analyze with the client's feedback and publish a new version.",
        event_type="BRIEF_CHANGES_REQUESTED",
    )
    return (
        jsonify(
            {
                "message": "Change request sent to the developer. A new version will be created without overwriting previous versions.",
                "email_sent": email_sent,
            }
        ),
        200,
    )
