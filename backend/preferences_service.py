from datetime import datetime, timezone
from typing import Any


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

NOTIFICATION_CATEGORIES: tuple[dict[str, str], ...] = (
    {
        "key": "project_invitations",
        "label": "Project Invitations",
        "description": "New project invitations received, plus accepted or declined invitation responses.",
    },
    {
        "key": "project_status_updates",
        "label": "Project Status Updates",
        "description": "Project cancellations, completion requests, approvals, and workspace document uploads.",
    },
    {
        "key": "client_developer_messages",
        "label": "Client–Developer Messages",
        "description": "Direct project chat messages, file attachments, clarification questions, and answers.",
    },
    {
        "key": "ai_requirement_analysis",
        "label": "AI Requirement Analysis Updates",
        "description": "Shared AI requirement reports, final brief publications, confirmations, and change requests.",
    },
    {
        "key": "account_activity",
        "label": "Account Activity Notifications",
        "description": "Routine sign-in and workspace session activity summaries.",
    },
    {
        "key": "product_announcements",
        "label": "Product Announcements & Updates",
        "description": "Occasional ClarifyAI platform releases, workflow enhancements, and feature notices.",
    },
)

VALID_CATEGORY_KEYS = {item["key"] for item in NOTIFICATION_CATEGORIES}

MANDATORY_SECURITY_NOTIFICATIONS: tuple[dict[str, str], ...] = (
    {
        "key": "password_changed",
        "label": "Password changed",
        "description": "Always alerts your registered primary email whenever your password is changed or reset.",
    },
    {
        "key": "primary_email_changed",
        "label": "Primary email changed",
        "description": "Always alerts both previous and new primary addresses when primary email updates.",
    },
    {
        "key": "backup_email_events",
        "label": "Backup email added, updated, or removed",
        "description": "Always protects backup recovery email enrollment, verification, replacement, and removal.",
    },
    {
        "key": "account_recovery_activity",
        "label": "Account recovery activity",
        "description": "Always notifies verified addresses when backup-email recovery starts or finishes.",
    },
    {
        "key": "suspicious_account_activity",
        "label": "Suspicious account activity",
        "description": "Always flags failed OTP attempts, locked challenges, and security anomalies.",
    },
    {
        "key": "important_security_alerts",
        "label": "Important security alerts",
        "description": "Critical platform security notices that cannot be silenced.",
    },
)

MANDATORY_SECURITY_KEYS = {item["key"] for item in MANDATORY_SECURITY_NOTIFICATIONS}

MANDATORY_EVENT_TYPES = {
    "PASSWORD_CHANGED",
    "EMAIL_PRIMARY_CHANGED",
    "EMAIL_BACKUP_ADDED",
    "EMAIL_BACKUP_VERIFIED",
    "EMAIL_BACKUP_REMOVED",
    "ACCOUNT_RECOVERED",
    "SUSPICIOUS_ACTIVITY",
    "SECURITY_ALERT",
}

EVENT_TO_CATEGORY = {
    "INVITATION_SENT": "project_invitations",
    "INVITATION_ACCEPTED": "project_invitations",
    "INVITATION_DECLINED": "project_invitations",
    "PROJECT_WORK_STARTED": "project_status_updates",
    "COMPLETION_REQUESTED": "project_status_updates",
    "PROJECT_COMPLETED": "project_status_updates",
    "PROJECT_CANCELLED": "project_status_updates",
    "DOCUMENT_UPLOADED": "project_status_updates",
    "CHAT_MESSAGE": "client_developer_messages",
    "CLARIFICATION_ASKED": "client_developer_messages",
    "CLARIFICATION_ANSWERED": "client_developer_messages",
    "AI_REPORT": "ai_requirement_analysis",
    "FINAL_BRIEF": "ai_requirement_analysis",
    "BRIEF_CONFIRMED": "ai_requirement_analysis",
    "BRIEF_CHANGES_REQUESTED": "ai_requirement_analysis",
    "ACCOUNT_ACTIVITY": "account_activity",
    "LOGIN_ACTIVITY": "account_activity",
    "PRODUCT_ANNOUNCEMENT": "product_announcements",
}

DEVELOPER_PORTFOLIO_VISIBILITY_KEYS = (
    "avatar",
    "headline",
    "about",
    "experience_level",
    "specialization",
    "languages",
    "frameworks",
    "tools",
    "skills",
    "experience",
    "github",
    "linkedin",
    "portfolio",
    "stats",
)

DEVELOPER_PRIVACY_ONLY_KEYS = {
    "discoverable_in_directory",
    "portfolio_visibility",
    "allow_project_invitations",
    "developer_fields",
}

CLIENT_PRIVACY_ONLY_KEYS = {
    "show_profile_to_invited_developers",
    "allow_developer_followup_messages",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_notification_preferences() -> dict[str, Any]:
    return {
        "channels": {
            "in_app": True,
            "email": True,
        },
        "categories": {
            item["key"]: {
                "enabled": True,
                "in_app": True,
                "email": True,
            }
            for item in NOTIFICATION_CATEGORIES
        },
        "mandatory_security": {key: True for key in MANDATORY_SECURITY_KEYS},
    }


def default_privacy_preferences(role: str) -> dict[str, Any]:
    if role == "developer":
        return {
            "public_profile_visibility": True,
            "discoverable_in_directory": True,
            "portfolio_visibility": True,
            "allow_project_invitations": True,
            "include_details_in_email_alerts": True,
            "developer_fields": {k: True for k in DEVELOPER_PORTFOLIO_VISIBILITY_KEYS},
        }
    return {
        "public_profile_visibility": True,
        "show_profile_to_invited_developers": True,
        "allow_developer_followup_messages": True,
        "include_details_in_email_alerts": True,
    }


def normalize_notification_preferences(raw: object) -> dict[str, Any]:
    normalized = default_notification_preferences()
    if not isinstance(raw, dict):
        return normalized

    raw_channels = raw.get("channels")
    if isinstance(raw_channels, dict):
        if "in_app" in raw_channels:
            normalized["channels"]["in_app"] = bool(raw_channels["in_app"])
        if "email" in raw_channels:
            normalized["channels"]["email"] = bool(raw_channels["email"])

    raw_cats = raw.get("categories")
    if isinstance(raw_cats, dict):
        for key in VALID_CATEGORY_KEYS:
            val = raw_cats.get(key)
            if isinstance(val, bool):
                normalized["categories"][key]["enabled"] = val
            elif isinstance(val, dict):
                if "enabled" in val:
                    normalized["categories"][key]["enabled"] = bool(val["enabled"])
                if "in_app" in val:
                    normalized["categories"][key]["in_app"] = bool(val["in_app"])
                if "email" in val:
                    normalized["categories"][key]["email"] = bool(val["email"])

    # Mandatory security alerts are permanently locked ON
    normalized["mandatory_security"] = {key: True for key in MANDATORY_SECURITY_KEYS}
    return normalized


def _validate_mandatory_not_disabled(raw: object) -> str | None:
    if not isinstance(raw, dict):
        return None
    raw_sec = raw.get("mandatory_security")
    if isinstance(raw_sec, dict):
        for key, value in raw_sec.items():
            if value is False:
                return "Mandatory security notifications are locked ON and cannot be disabled."
    return None


def _normalize_privacy_dict(role: str, raw: object, dev_profile_row: dict | None = None) -> dict[str, Any]:
    prefs = default_privacy_preferences(role)
    if isinstance(raw, dict):
        if "public_profile_visibility" in raw:
            prefs["public_profile_visibility"] = bool(raw["public_profile_visibility"])
        if "include_details_in_email_alerts" in raw:
            prefs["include_details_in_email_alerts"] = bool(raw["include_details_in_email_alerts"])

        if role == "developer":
            if "discoverable_in_directory" in raw:
                prefs["discoverable_in_directory"] = bool(raw["discoverable_in_directory"])
            if "portfolio_visibility" in raw:
                prefs["portfolio_visibility"] = bool(raw["portfolio_visibility"])
            if "allow_project_invitations" in raw:
                prefs["allow_project_invitations"] = bool(raw["allow_project_invitations"])
            raw_fields = raw.get("developer_fields")
            if isinstance(raw_fields, dict):
                for fk in DEVELOPER_PORTFOLIO_VISIBILITY_KEYS:
                    if fk in raw_fields:
                        prefs["developer_fields"][fk] = bool(raw_fields[fk])
        else:
            if "show_profile_to_invited_developers" in raw:
                prefs["show_profile_to_invited_developers"] = bool(raw["show_profile_to_invited_developers"])
            if "allow_developer_followup_messages" in raw:
                prefs["allow_developer_followup_messages"] = bool(raw["allow_developer_followup_messages"])

    if role == "developer" and dev_profile_row:
        if "is_listed" in dev_profile_row:
            prefs["discoverable_in_directory"] = bool(dev_profile_row["is_listed"])
        vis = dev_profile_row.get("visibility_settings")
        if isinstance(vis, dict):
            for fk in DEVELOPER_PORTFOLIO_VISIBILITY_KEYS:
                if fk in vis:
                    prefs["developer_fields"][fk] = bool(vis[fk])
            prefs["portfolio_visibility"] = any(
                prefs["developer_fields"].get(k, True)
                for k in ("experience", "github", "linkedin", "portfolio")
            )

    return prefs


def _read_preferences_row(admin_client, user_id: str) -> tuple[dict | None, bool]:
    """Return (row_or_None, schema_ready). Handles missing Phase 8 table gracefully."""
    try:
        rows = (
            admin_client.table("user_preferences")
            .select("user_id, notification_preferences, privacy_preferences, updated_at")
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        return (rows[0] if rows else None), True
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return None, False
        return None, True


def _read_dev_profile_row(admin_client, user_id: str) -> dict | None:
    try:
        rows = (
            admin_client.table("developer_profiles")
            .select("user_id, is_listed, visibility_settings")
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
            .data
            or []
        )
        return rows[0] if rows else None
    except Exception:
        return None


def get_user_preferences(admin_client, user_id: str, role: str) -> dict[str, Any]:
    row, schema_ready = _read_preferences_row(admin_client, user_id)
    dev_row = _read_dev_profile_row(admin_client, user_id) if role == "developer" else None

    notifications = normalize_notification_preferences(
        row.get("notification_preferences") if row else None
    )
    privacy = _normalize_privacy_dict(
        role,
        row.get("privacy_preferences") if row else None,
        dev_profile_row=dev_row,
    )

    return {
        "schema_ready": schema_ready,
        "user_id": str(user_id),
        "role": role,
        "notifications": notifications,
        "privacy": privacy,
        "category_metadata": list(NOTIFICATION_CATEGORIES),
        "mandatory_security_metadata": list(MANDATORY_SECURITY_NOTIFICATIONS),
        "updated_at": row.get("updated_at") if row else None,
        "message": (
            ""
            if schema_ready
            else "Run backend/phase8_account_settings_migration.sql in Supabase SQL Editor to persist notification & privacy preferences."
        ),
    }


def update_notification_preferences(
    admin_client, user_id: str, role: str, payload: object
) -> tuple[dict | None, str | None, int]:
    if not isinstance(payload, dict):
        return None, "Notification preferences payload must be an object.", 400

    lock_err = _validate_mandatory_not_disabled(payload)
    if lock_err:
        return None, lock_err, 400

    existing_row, schema_ready = _read_preferences_row(admin_client, user_id)
    if not schema_ready:
        return None, "Run backend/phase8_account_settings_migration.sql in Supabase SQL Editor first.", 503

    base_notif = normalize_notification_preferences(
        existing_row.get("notification_preferences") if existing_row else None
    )

    if isinstance(payload.get("channels"), dict):
        for ch in ("in_app", "email"):
            if ch in payload["channels"]:
                base_notif["channels"][ch] = bool(payload["channels"][ch])

    if isinstance(payload.get("categories"), dict):
        for key in VALID_CATEGORY_KEYS:
            val = payload["categories"].get(key)
            if isinstance(val, bool):
                base_notif["categories"][key]["enabled"] = val
            elif isinstance(val, dict):
                for sub_key in ("enabled", "in_app", "email"):
                    if sub_key in val:
                        base_notif["categories"][key][sub_key] = bool(val[sub_key])

    base_notif["mandatory_security"] = {key: True for key in MANDATORY_SECURITY_KEYS}

    existing_privacy = (
        existing_row.get("privacy_preferences")
        if existing_row and isinstance(existing_row.get("privacy_preferences"), dict)
        else default_privacy_preferences(role)
    )
    now_iso = _now_iso()
    admin_client.table("user_preferences").upsert(
        {
            "user_id": str(user_id),
            "notification_preferences": base_notif,
            "privacy_preferences": existing_privacy,
            "updated_at": now_iso,
        },
        on_conflict="user_id",
    ).execute()

    return get_user_preferences(admin_client, user_id, role), None, 200


def update_privacy_preferences(
    admin_client, user_id: str, role: str, payload: object
) -> tuple[dict | None, str | None, int]:
    if not isinstance(payload, dict):
        return None, "Privacy preferences payload must be an object.", 400

    # Strict role-boundary enforcement
    if role == "client":
        forbidden = sorted(DEVELOPER_PRIVACY_ONLY_KEYS.intersection(payload.keys()))
        if forbidden:
            return None, "Client accounts cannot modify Developer privacy preferences.", 403
    elif role == "developer":
        forbidden = sorted(CLIENT_PRIVACY_ONLY_KEYS.intersection(payload.keys()))
        if forbidden:
            return None, "Developer accounts cannot modify Client privacy preferences.", 403
    else:
        return None, "Invalid account role.", 403

    existing_row, schema_ready = _read_preferences_row(admin_client, user_id)
    if not schema_ready:
        return None, "Run backend/phase8_account_settings_migration.sql in Supabase SQL Editor first.", 503

    dev_row = _read_dev_profile_row(admin_client, user_id) if role == "developer" else None
    merged_privacy = _normalize_privacy_dict(
        role,
        existing_row.get("privacy_preferences") if existing_row else None,
        dev_profile_row=dev_row,
    )

    if "public_profile_visibility" in payload:
        merged_privacy["public_profile_visibility"] = bool(payload["public_profile_visibility"])
    if "include_details_in_email_alerts" in payload:
        merged_privacy["include_details_in_email_alerts"] = bool(payload["include_details_in_email_alerts"])

    if role == "developer":
        if "discoverable_in_directory" in payload:
            merged_privacy["discoverable_in_directory"] = bool(payload["discoverable_in_directory"])
        if "allow_project_invitations" in payload:
            merged_privacy["allow_project_invitations"] = bool(payload["allow_project_invitations"])
        if "portfolio_visibility" in payload:
            port_on = bool(payload["portfolio_visibility"])
            merged_privacy["portfolio_visibility"] = port_on
            for pk in ("experience", "github", "linkedin", "portfolio"):
                merged_privacy["developer_fields"][pk] = port_on
        if isinstance(payload.get("developer_fields"), dict):
            for fk in DEVELOPER_PORTFOLIO_VISIBILITY_KEYS:
                if fk in payload["developer_fields"]:
                    merged_privacy["developer_fields"][fk] = bool(payload["developer_fields"][fk])
            merged_privacy["portfolio_visibility"] = any(
                merged_privacy["developer_fields"].get(pk, True)
                for pk in ("experience", "github", "linkedin", "portfolio")
            )

        # Synchronize cleanly with existing developer_profiles table so Find Developers uses one truth
        try:
            admin_client.table("developer_profiles").upsert(
                {
                    "user_id": str(user_id),
                    "is_listed": bool(merged_privacy["discoverable_in_directory"])
                    and bool(merged_privacy["public_profile_visibility"]),
                    "visibility_settings": dict(merged_privacy["developer_fields"]),
                },
                on_conflict="user_id",
            ).execute()
        except Exception:
            pass
    else:
        if "show_profile_to_invited_developers" in payload:
            merged_privacy["show_profile_to_invited_developers"] = bool(
                payload["show_profile_to_invited_developers"]
            )
        if "allow_developer_followup_messages" in payload:
            merged_privacy["allow_developer_followup_messages"] = bool(
                payload["allow_developer_followup_messages"]
            )

    existing_notif = normalize_notification_preferences(
        existing_row.get("notification_preferences") if existing_row else None
    )
    now_iso = _now_iso()
    admin_client.table("user_preferences").upsert(
        {
            "user_id": str(user_id),
            "notification_preferences": existing_notif,
            "privacy_preferences": merged_privacy,
            "updated_at": now_iso,
        },
        on_conflict="user_id",
    ).execute()

    return get_user_preferences(admin_client, user_id, role), None, 200


def should_deliver_notification(
    admin_client,
    user_id: str | None,
    *,
    event_type: str,
    channel: str = "in_app",
) -> bool:
    """
    Evaluate whether an in-app notification or non-critical email should be sent.
    Mandatory security events ALWAYS return True regardless of stored preferences.
    """
    if not user_id:
        return False
    normalized_event = str(event_type or "").strip().upper()
    if normalized_event in MANDATORY_EVENT_TYPES or normalized_event.startswith("SECURITY_"):
        return True

    category = EVENT_TO_CATEGORY.get(normalized_event)
    if not category:
        return True

    row, schema_ready = _read_preferences_row(admin_client, str(user_id))
    if not schema_ready or not row:
        return True

    prefs = normalize_notification_preferences(row.get("notification_preferences"))
    if channel == "email" and not prefs["channels"].get("email", True):
        return False
    if channel == "in_app" and not prefs["channels"].get("in_app", True):
        return False

    cat_cfg = prefs["categories"].get(category) or {}
    if not cat_cfg.get("enabled", True):
        return False
    return bool(cat_cfg.get(channel, True))


def should_mask_email_preview(admin_client, user_id: str | None) -> bool:
    """Return True if the recipient prefers hiding detailed message previews in emails."""
    if not user_id:
        return False
    row, schema_ready = _read_preferences_row(admin_client, str(user_id))
    if not schema_ready or not row:
        return False
    privacy = row.get("privacy_preferences")
    if isinstance(privacy, dict) and "include_details_in_email_alerts" in privacy:
        return not bool(privacy["include_details_in_email_alerts"])
    return False


def developer_accepts_invitations(admin_client, developer_id: str) -> bool:
    """Check optional Developer privacy flag allow_project_invitations (defaults True)."""
    row, schema_ready = _read_preferences_row(admin_client, developer_id)
    if not schema_ready or not row:
        return True
    privacy = row.get("privacy_preferences")
    if isinstance(privacy, dict):
        if privacy.get("public_profile_visibility") is False:
            return False
        if privacy.get("allow_project_invitations") is False:
            return False
    return True


def sync_developer_privacy_from_profile(
    admin_client, user_id: str, *, is_listed: bool, visibility_settings: dict[str, bool]
) -> None:
    """Keep user_preferences.privacy_preferences synchronized when DeveloperProfileEditor saves."""
    row, schema_ready = _read_preferences_row(admin_client, user_id)
    if not schema_ready:
        return
    try:
        existing_notif = normalize_notification_preferences(
            row.get("notification_preferences") if row else None
        )
        privacy = _normalize_privacy_dict(
            "developer",
            row.get("privacy_preferences") if row else None,
            dev_profile_row={"is_listed": is_listed, "visibility_settings": visibility_settings},
        )
        privacy["discoverable_in_directory"] = bool(is_listed)
        privacy["developer_fields"] = dict(visibility_settings)
        privacy["portfolio_visibility"] = any(
            visibility_settings.get(k, True)
            for k in ("experience", "github", "linkedin", "portfolio")
        )
        admin_client.table("user_preferences").upsert(
            {
                "user_id": str(user_id),
                "notification_preferences": existing_notif,
                "privacy_preferences": privacy,
                "updated_at": _now_iso(),
            },
            on_conflict="user_id",
        ).execute()
    except Exception:
        pass
