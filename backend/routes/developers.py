from concurrent.futures import ThreadPoolExecutor
import re
from urllib.parse import urlparse
import uuid

from flask import Blueprint, g, jsonify, request

from config import ConfigError
from preferences_service import sync_developer_privacy_from_profile
from rate_limit import rate_limit
from routes.auth import require_role, update_account_username
from supabase_client import create_admin_client

developers_bp = Blueprint("developers", __name__, url_prefix="/api")

AVATAR_BUCKET = "profile-avatars"
MAX_AVATAR_BYTES = 2 * 1024 * 1024
ALLOWED_EXPERIENCE_LEVELS = ("", "Junior", "Mid-Level", "Senior", "Lead", "Principal")
PORTFOLIO_PLATFORMS = ("github", "linkedin", "portfolio")

DEFAULT_VISIBILITY = {
    "avatar": True,
    "headline": True,
    "about": True,
    "experience_level": True,
    "specialization": True,
    "languages": True,
    "frameworks": True,
    "tools": True,
    "skills": True,
    "experience": True,
    "github": True,
    "linkedin": True,
    "portfolio": True,
    "stats": True,
}

IMAGE_SIGNATURES = {
    "image/png": (".png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
    "image/jpeg": (".jpg", lambda b: b.startswith(b"\xff\xd8\xff")),
    "image/webp": (".webp", lambda b: len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"WEBP"),
}


def _json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _is_missing_schema_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "pgrst205" in msg
        or "pgrst204" in msg
        or "42703" in msg
        or "could not find the table" in msg
        or ("column" in msg and ("does not exist" in msg or "could not find" in msg))
        or ("relation" in msg and "does not exist" in msg)
    )


def _is_missing_column_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "pgrst204" in msg
        or "42703" in msg
        or ("column" in msg and ("does not exist" in msg or "could not find" in msg))
    )


def _clean_unique_tag_list(raw: object, label: str, max_items: int = 30, max_len: int = 50) -> tuple[list[str], str | None]:
    if raw is None:
        return [], None
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",")]
    elif isinstance(raw, list):
        items = [str(item).strip() for item in raw]
    else:
        return [], f"{label} must be a list of items."

    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not item:
            continue
        if len(item) > max_len:
            return [], f"Each {label.lower()} entry must be {max_len} characters or fewer."
        key = item.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(item)
    if len(cleaned) > max_items:
        return [], f"You can add up to {max_items} {label.lower()} entries."
    return cleaned, None


def _validate_http_url(raw_url: object, field_label: str) -> tuple[str | None, str | None]:
    if raw_url is None:
        return None, None
    url = str(raw_url).strip()
    if not url:
        return None, None
    if len(url) > 300:
        return None, f"{field_label} URL must be 300 characters or fewer."
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or "." not in parsed.netloc and "localhost" not in parsed.netloc:
        return None, f"{field_label} must be a valid http:// or https:// URL."
    return url, None


def _normalize_visibility(raw: object, existing: dict | None = None) -> dict[str, bool]:
    merged = dict(DEFAULT_VISIBILITY)
    if isinstance(existing, dict):
        for key in DEFAULT_VISIBILITY:
            if key in existing:
                merged[key] = bool(existing[key])
    if isinstance(raw, dict):
        for key in DEFAULT_VISIBILITY:
            if key in raw:
                merged[key] = bool(raw[key])
    return merged


def _detect_image_type(data: bytes, claimed_mime: str | None) -> tuple[str | None, str | None]:
    for mime, (ext, matcher) in IMAGE_SIGNATURES.items():
        if matcher(data):
            if claimed_mime and claimed_mime.lower() not in {"", "application/octet-stream", mime, "image/jpg"}:
                # Allow image/jpg alias for image/jpeg
                if not (mime == "image/jpeg" and claimed_mime.lower() == "image/jpg"):
                    return None, None
            return mime, ext
    return None, None


def _create_signed_avatar_url(admin_client, avatar_path: str | None) -> str | None:
    if not avatar_path:
        return None
    try:
        res = admin_client.storage.from_(AVATAR_BUCKET).create_signed_url(avatar_path, 900)
        if isinstance(res, dict):
            return res.get("signedURL") or res.get("signedUrl")
        return getattr(res, "signedURL", None) or getattr(res, "signed_url", None)
    except Exception:
        return None


def _fetch_developer_bundle(
    admin_client,
    developer_ids: list[str],
    *,
    include_experience: bool = True,
) -> dict[str, dict]:
    """Fetch normalized developer tables concurrently for the given user_ids."""
    if not developer_ids:
        return {}

    def q_profiles():
        try:
            return (
                admin_client.table("developer_profiles")
                .select(
                    "user_id, headline, about, experience_level, specialization, tools, "
                    "current_company, city_name, present_address, "
                    "avatar_path, is_listed, visibility_settings, created_at, updated_at"
                )
                .in_("user_id", developer_ids)
                .execute()
                .data
                or []
            )
        except Exception as exc:
            if not _is_missing_column_error(exc):
                raise
            return (
                admin_client.table("developer_profiles")
                .select(
                    "user_id, headline, about, experience_level, specialization, tools, "
                    "avatar_path, is_listed, visibility_settings, created_at, updated_at"
                )
                .in_("user_id", developer_ids)
                .execute()
                .data
                or []
            )

    def q_langs():
        return (
            admin_client.table("developer_languages")
            .select("developer_id, name")
            .in_("developer_id", developer_ids)
            .execute()
            .data
            or []
        )

    def q_fws():
        return (
            admin_client.table("developer_frameworks")
            .select("developer_id, name")
            .in_("developer_id", developer_ids)
            .execute()
            .data
            or []
        )

    def q_skills():
        return (
            admin_client.table("developer_skills")
            .select("developer_id, name")
            .in_("developer_id", developer_ids)
            .execute()
            .data
            or []
        )

    def q_exp():
        if not include_experience:
            return []
        return (
            admin_client.table("developer_experience")
            .select(
                "id, developer_id, project_name, description, technologies, "
                "role, outcome, link_url, sort_order"
            )
            .in_("developer_id", developer_ids)
            .order("sort_order")
            .execute()
            .data
            or []
        )

    def q_links():
        return (
            admin_client.table("developer_portfolio_links")
            .select("developer_id, platform, url")
            .in_("developer_id", developer_ids)
            .execute()
            .data
            or []
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        f_prof = pool.submit(q_profiles)
        f_lang = pool.submit(q_langs)
        f_fw = pool.submit(q_fws)
        f_skill = pool.submit(q_skills)
        f_exp = pool.submit(q_exp)
        f_links = pool.submit(q_links)
        profiles_rows = f_prof.result()
        langs_rows = f_lang.result()
        fws_rows = f_fw.result()
        skills_rows = f_skill.result()
        exp_rows = f_exp.result()
        links_rows = f_links.result()

    bundle: dict[str, dict] = {}
    for uid in developer_ids:
        bundle[uid] = {
            "profile": None,
            "languages": [],
            "frameworks": [],
            "skills": [],
            "experience": [],
            "portfolio_links": {"github": "", "linkedin": "", "portfolio": ""},
        }

    for row in profiles_rows:
        uid = str(row["user_id"])
        if uid in bundle:
            bundle[uid]["profile"] = row
    for row in langs_rows:
        uid = str(row["developer_id"])
        if uid in bundle:
            bundle[uid]["languages"].append(row["name"])
    for row in fws_rows:
        uid = str(row["developer_id"])
        if uid in bundle:
            bundle[uid]["frameworks"].append(row["name"])
    for row in skills_rows:
        uid = str(row["developer_id"])
        if uid in bundle:
            bundle[uid]["skills"].append(row["name"])
    for row in exp_rows:
        uid = str(row["developer_id"])
        if uid in bundle:
            bundle[uid]["experience"].append(
                {
                    "id": row.get("id"),
                    "project_name": row.get("project_name", ""),
                    "description": row.get("description", ""),
                    "technologies": list(row.get("technologies") or []),
                    "role": row.get("role", ""),
                    "outcome": row.get("outcome", ""),
                    "link_url": row.get("link_url") or "",
                }
            )
    for row in links_rows:
        uid = str(row["developer_id"])
        platform = row.get("platform")
        if uid in bundle and platform in PORTFOLIO_PLATFORMS:
            bundle[uid]["portfolio_links"][platform] = row.get("url") or ""

    return bundle


def _developer_lifecycle_stats_map(admin_client, developer_ids: list[str]) -> dict[str, dict[str, int]]:
    """Return dynamic per-developer assigned project lifecycle statistics from project_members + projects."""
    stats = {
        str(uid): {
            "total_assigned_projects": 0,
            "completed_projects": 0,
            "active_projects": 0,
            "pending_projects": 0,
            "cancelled_projects": 0,
        }
        for uid in developer_ids
    }
    if not developer_ids:
        return stats
    try:
        def q_members():
            return (
                admin_client.table("project_members")
                .select("project_id, developer_id")
                .in_("developer_id", developer_ids)
                .execute()
                .data
                or []
            )

        def q_projects():
            try:
                return (
                    admin_client.table("projects")
                    .select("id, status, developer_started_at")
                    .in_("status", ["ACTIVE", "COMPLETED", "CANCELLED"])
                    .execute()
                    .data
                    or []
                )
            except Exception as exc:
                if not _is_missing_column_error(exc):
                    raise
                return (
                    admin_client.table("projects")
                    .select("id, status")
                    .in_("status", ["ACTIVE", "COMPLETED", "CANCELLED"])
                    .execute()
                    .data
                    or []
                )

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_mem = pool.submit(q_members)
            f_proj = pool.submit(q_projects)
            members = f_mem.result()
            proj_rows = f_proj.result()

        proj_by_id = {str(r["id"]): r for r in proj_rows}
        for m in members:
            pid = str(m.get("project_id", ""))
            did = str(m.get("developer_id", ""))
            proj = proj_by_id.get(pid)
            if not proj or did not in stats:
                continue
            status = str(proj.get("status") or "").upper()
            if status == "DRAFT":
                continue
            entry = stats[did]
            entry["total_assigned_projects"] += 1
            if status == "COMPLETED":
                entry["completed_projects"] += 1
            elif status == "CANCELLED":
                entry["cancelled_projects"] += 1
            elif status == "ACTIVE":
                if proj.get("developer_started_at"):
                    entry["active_projects"] += 1
                else:
                    entry["pending_projects"] += 1
    except Exception:
        return stats
    return stats


def _completed_projects_count_map(admin_client, developer_ids: list[str]) -> dict[str, int]:
    """Return real COMPLETED project counts per developer from project_members + projects."""
    stats_map = _developer_lifecycle_stats_map(admin_client, developer_ids)
    return {uid: entry["completed_projects"] for uid, entry in stats_map.items()}


def _completed_projects_count(admin_client, user_id: str) -> int:
    return _completed_projects_count_map(admin_client, [str(user_id)]).get(str(user_id), 0)


def _build_public_developer_view(
    admin_client,
    base_profile: dict,
    dev_data: dict,
    include_full: bool = False,
    completed_count: int | None = None,
    avatar_url_override: str | None = None,
    stats_override: dict[str, int] | None = None,
    include_lifecycle_stats: bool = False,
) -> dict:
    """
    Build a strictly privacy-safe public developer object.
    Never exposes email, phone, private fields, or internal visibility flags.
    """
    dp = dev_data.get("profile") or {}
    vis = _normalize_visibility(dp.get("visibility_settings"))

    if not vis["avatar"] or not dp.get("avatar_path"):
        avatar_url = None
    elif avatar_url_override is not None:
        avatar_url = avatar_url_override or None
    else:
        avatar_url = _create_signed_avatar_url(admin_client, dp.get("avatar_path"))
    headline = (dp.get("headline") or "") if vis["headline"] else ""
    about = (dp.get("about") or "") if vis["about"] else ""
    experience_level = (dp.get("experience_level") or "") if vis["experience_level"] else ""
    specialization = (dp.get("specialization") or "") if vis["specialization"] else ""
    languages = list(dev_data.get("languages") or []) if vis["languages"] else []
    frameworks = list(dev_data.get("frameworks") or []) if vis["frameworks"] else []
    tools = list(dp.get("tools") or []) if vis["tools"] else []
    skills = list(dev_data.get("skills") or []) if vis["skills"] else []

    if vis["stats"]:
        if stats_override is not None:
            resolved_completed = int(stats_override.get("completed_projects", 0))
            stats = {"completed_projects": resolved_completed}
            if include_lifecycle_stats:
                stats["pending_projects"] = int(stats_override.get("pending_projects", 0))
                stats["active_projects"] = int(stats_override.get("active_projects", 0))
        elif include_lifecycle_stats:
            live = _developer_lifecycle_stats_map(admin_client, [str(base_profile["id"])]).get(
                str(base_profile["id"]), {}
            )
            stats = {
                "completed_projects": int(live.get("completed_projects", 0)),
                "pending_projects": int(live.get("pending_projects", 0)),
                "active_projects": int(live.get("active_projects", 0)),
            }
        else:
            resolved_completed = (
                completed_count
                if completed_count is not None
                else _completed_projects_count(admin_client, str(base_profile["id"]))
            )
            stats = {"completed_projects": resolved_completed}
    else:
        stats = None

    payload = {
        "username": base_profile.get("username", ""),
        "avatar_url": avatar_url,
        "headline": headline,
        "about": about if include_full else (about[:200] + ("..." if len(about) > 200 else "")),
        "experience_level": experience_level,
        "specialization": specialization,
        "languages": languages,
        "frameworks": frameworks,
        "tools": tools,
        "skills": skills,
        "stats": stats,
        "completed_projects": stats["completed_projects"] if stats else None,
        "invite_enabled": True,
    }

    if include_full:
        links = dev_data.get("portfolio_links") or {}
        payload["portfolio_links"] = {
            "github": links.get("github", "") if vis["github"] else "",
            "linkedin": links.get("linkedin", "") if vis["linkedin"] else "",
            "portfolio": links.get("portfolio", "") if vis["portfolio"] else "",
        }
        payload["experience"] = list(dev_data.get("experience") or []) if vis["experience"] else []
        payload["recent_activity"] = []
        payload["empty_activity_message"] = "No public recent activity yet"

    return payload


def _build_own_developer_response(admin_client, base_profile: dict, dev_data: dict) -> dict:
    dp = dev_data.get("profile")
    exists = dp is not None
    dp = dp or {}
    vis = _normalize_visibility(dp.get("visibility_settings"))
    avatar_url = _create_signed_avatar_url(admin_client, dp.get("avatar_path"))

    uid = str(base_profile["id"])
    full_stats = _developer_lifecycle_stats_map(admin_client, [uid]).get(
        uid,
        {
            "total_assigned_projects": 0,
            "completed_projects": 0,
            "active_projects": 0,
            "pending_projects": 0,
            "cancelled_projects": 0,
        },
    )
    editable = {
        "username": base_profile.get("username", ""),
        "headline": dp.get("headline", ""),
        "about": dp.get("about", ""),
        "experience_level": dp.get("experience_level", ""),
        "specialization": dp.get("specialization", ""),
        "current_company": dp.get("current_company", ""),
        "city_name": dp.get("city_name", ""),
        "present_address": dp.get("present_address", ""),
        "languages": list(dev_data.get("languages") or []),
        "frameworks": list(dev_data.get("frameworks") or []),
        "tools": list(dp.get("tools") or []),
        "skills": list(dev_data.get("skills") or []),
        "experience": list(dev_data.get("experience") or []),
        "portfolio_links": dict(
            dev_data.get("portfolio_links") or {"github": "", "linkedin": "", "portfolio": ""}
        ),
        "avatar_url": avatar_url,
        "has_avatar": bool(dp.get("avatar_path")),
        "is_listed": bool(dp.get("is_listed", True)),
        "visibility_settings": vis,
        "profile_exists": exists,
        "stats": full_stats,
    }

    public_preview = (
        _build_public_developer_view(
            admin_client,
            base_profile,
            dev_data,
            include_full=True,
            avatar_url_override=avatar_url or "",
            stats_override=full_stats,
            include_lifecycle_stats=True,
        )
        if editable["is_listed"]
        else None
    )

    return {
        "profile": editable,
        "public_preview": public_preview,
    }


@developers_bp.get("/developer/profile")
@require_role("developer")
def get_own_developer_profile():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    try:
        admin_client = create_admin_client()
        bundle = _fetch_developer_bundle(admin_client, [user_id])
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return (
                jsonify(
                    {
                        "error": "Developer profile tables are not created yet. Please run the Phase 2 SQL migration.",
                        "code": "SCHEMA_MISSING",
                    }
                ),
                503,
            )
        return jsonify({"error": "Unable to load developer profile right now."}), 500

    return jsonify(_build_own_developer_response(admin_client, ctx["profile"], bundle[user_id])), 200


@developers_bp.put("/developer/profile")
@rate_limit(max_requests=20, window_seconds=60, scope="dev_profile_update")
@require_role("developer")
def update_own_developer_profile():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    body = _json_body()

    headline = str(body.get("headline", "")).strip()
    about = str(body.get("about", "")).strip()
    specialization = str(body.get("specialization", "")).strip()
    experience_level = str(body.get("experience_level", "")).strip()
    current_company = str(body.get("current_company", "")).strip()
    city_name = str(body.get("city_name", "")).strip()
    present_address = str(body.get("present_address", "")).strip()
    is_listed = bool(body.get("is_listed", True))

    if len(headline) > 140:
        return jsonify({"error": "Headline must be 140 characters or fewer."}), 400
    if len(about) > 2500:
        return jsonify({"error": "About section must be 2500 characters or fewer."}), 400
    if len(specialization) > 120:
        return jsonify({"error": "Specialization must be 120 characters or fewer."}), 400
    if len(current_company) > 140:
        return jsonify({"error": "Current company must be 140 characters or fewer."}), 400
    if len(city_name) > 100:
        return jsonify({"error": "City name must be 100 characters or fewer."}), 400
    if len(present_address) > 500:
        return jsonify({"error": "Present address must be 500 characters or fewer."}), 400
    if experience_level not in ALLOWED_EXPERIENCE_LEVELS:
        allowed_non_empty = [lvl for lvl in ALLOWED_EXPERIENCE_LEVELS if lvl]
        return (
            jsonify(
                {
                    "error": f"Experience level must be empty or one of: {', '.join(allowed_non_empty)}."
                }
            ),
            400,
        )

    languages, err = _clean_unique_tag_list(body.get("languages"), "Programming languages")
    if err:
        return jsonify({"error": err}), 400
    frameworks, err = _clean_unique_tag_list(body.get("frameworks"), "Frameworks")
    if err:
        return jsonify({"error": err}), 400
    tools, err = _clean_unique_tag_list(body.get("tools"), "Tools")
    if err:
        return jsonify({"error": err}), 400
    skills, err = _clean_unique_tag_list(body.get("skills"), "Skills")
    if err:
        return jsonify({"error": err}), 400

    # Validate previous experience entries
    raw_exp = body.get("experience")
    if raw_exp is None:
        raw_exp = []
    if not isinstance(raw_exp, list):
        return jsonify({"error": "Previous experience must be a list of project entries."}), 400
    if len(raw_exp) > 15:
        return jsonify({"error": "You can add up to 15 previous experience entries."}), 400

    cleaned_experience: list[dict] = []
    seen_exp_keys: set[tuple[str, str]] = set()
    for idx, item in enumerate(raw_exp):
        if not isinstance(item, dict):
            return jsonify({"error": "Each experience item must be an object."}), 400
        proj_name = str(item.get("project_name", "")).strip()
        desc = str(item.get("description", "")).strip()
        role_title = str(item.get("role", "")).strip()
        outcome = str(item.get("outcome", "")).strip()
        if not proj_name:
            return jsonify({"error": f"Experience entry #{idx + 1} requires a project name."}), 400
        if len(proj_name) > 120 or len(desc) > 1200 or len(role_title) > 100 or len(outcome) > 600:
            return jsonify({"error": f"Experience entry #{idx + 1} exceeds allowed field length."}), 400

        techs, tech_err = _clean_unique_tag_list(item.get("technologies"), "Technologies", max_items=20)
        if tech_err:
            return jsonify({"error": tech_err}), 400

        link_url, link_err = _validate_http_url(item.get("link_url"), f"Experience #{idx + 1} link")
        if link_err:
            return jsonify({"error": link_err}), 400

        dedup_key = (proj_name.lower(), role_title.lower())
        if dedup_key in seen_exp_keys:
            return (
                jsonify(
                    {
                        "error": f"Duplicate previous experience entry for '{proj_name}' ({role_title or 'same role'})."
                    }
                ),
                400,
            )
        seen_exp_keys.add(dedup_key)
        cleaned_experience.append(
            {
                "project_name": proj_name,
                "description": desc,
                "technologies": techs,
                "role": role_title,
                "outcome": outcome,
                "link_url": link_url,
                "sort_order": idx,
            }
        )

    # Validate portfolio links (github, linkedin, portfolio)
    raw_links = body.get("portfolio_links") or {}
    if not isinstance(raw_links, dict):
        return jsonify({"error": "Portfolio links must be an object."}), 400
    cleaned_links: dict[str, str] = {}
    for platform in PORTFOLIO_PLATFORMS:
        val, url_err = _validate_http_url(raw_links.get(platform), platform.capitalize())
        if url_err:
            return jsonify({"error": url_err}), 400
        if val:
            cleaned_links[platform] = val

    try:
        admin_client = create_admin_client()
        updated_base_profile = dict(ctx["profile"])
        if "username" in body:
            requested_username = str(body.get("username") or "").strip()
            if requested_username != str(updated_base_profile.get("username") or "").strip():
                clean_user, u_err, u_code = update_account_username(
                    admin_client, user_id, requested_username
                )
                if u_err:
                    return jsonify({"error": u_err}), u_code
                updated_base_profile["username"] = clean_user

        existing_rows = (
            admin_client.table("developer_profiles")
            .select("avatar_path, visibility_settings")
            .eq("user_id", user_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        existing_vis = existing_rows[0].get("visibility_settings") if existing_rows else None
        visibility = _normalize_visibility(body.get("visibility_settings"), existing=existing_vis)

        upsert_payload = {
            "user_id": user_id,
            "headline": headline,
            "about": about,
            "experience_level": experience_level,
            "specialization": specialization,
            "current_company": current_company,
            "city_name": city_name,
            "present_address": present_address,
            "tools": tools,
            "is_listed": is_listed,
            "visibility_settings": visibility,
        }
        try:
            admin_client.table("developer_profiles").upsert(
                upsert_payload,
                on_conflict="user_id",
            ).execute()
        except Exception as up_exc:
            if not _is_missing_column_error(up_exc):
                raise
            if current_company or city_name or present_address:
                return (
                    jsonify(
                        {
                            "error": "Database migration phase9_profile_enhancement_migration.sql must be executed in Supabase SQL Editor to save Current Company, City, or Address.",
                            "code": "SCHEMA_MISSING",
                        }
                    ),
                    503,
                )
            fallback_payload = {
                k: v
                for k, v in upsert_payload.items()
                if k not in {"current_company", "city_name", "present_address"}
            }
            admin_client.table("developer_profiles").upsert(
                fallback_payload,
                on_conflict="user_id",
            ).execute()

        # Replace normalized child lists cleanly without duplicates
        for tbl, values in (
            ("developer_languages", languages),
            ("developer_frameworks", frameworks),
            ("developer_skills", skills),
        ):
            admin_client.table(tbl).delete().eq("developer_id", user_id).execute()
            if values:
                admin_client.table(tbl).insert(
                    [{"developer_id": user_id, "name": v} for v in values]
                ).execute()

        admin_client.table("developer_experience").delete().eq("developer_id", user_id).execute()
        if cleaned_experience:
            admin_client.table("developer_experience").insert(
                [{**exp, "developer_id": user_id} for exp in cleaned_experience]
            ).execute()

        admin_client.table("developer_portfolio_links").delete().eq("developer_id", user_id).execute()
        if cleaned_links:
            admin_client.table("developer_portfolio_links").insert(
                [
                    {"developer_id": user_id, "platform": platform, "url": url}
                    for platform, url in cleaned_links.items()
                ]
            ).execute()

        bundle = _fetch_developer_bundle(admin_client, [user_id])
        sync_developer_privacy_from_profile(
            admin_client,
            user_id,
            is_listed=is_listed,
            visibility_settings=visibility,
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return (
                jsonify(
                    {
                        "error": "Developer profile tables are not created yet. Please run the Phase 2 SQL migration.",
                        "code": "SCHEMA_MISSING",
                    }
                ),
                503,
            )
        return jsonify({"error": "Unable to save developer profile right now."}), 500

    res = _build_own_developer_response(admin_client, updated_base_profile, bundle[user_id])
    res["message"] = "Developer profile updated successfully."
    res["user"] = {
        "id": updated_base_profile["id"],
        "username": updated_base_profile["username"],
        "email": updated_base_profile["email"],
        "role": "developer",
    }
    return jsonify(res), 200


@developers_bp.put("/developer/profile/visibility")
@rate_limit(max_requests=25, window_seconds=60, scope="dev_profile_visibility")
@require_role("developer")
def update_developer_visibility():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])
    body = _json_body()

    try:
        admin_client = create_admin_client()
        existing_rows = (
            admin_client.table("developer_profiles")
            .select("visibility_settings, is_listed")
            .eq("user_id", user_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        existing_vis = existing_rows[0].get("visibility_settings") if existing_rows else None
        existing_listed = existing_rows[0].get("is_listed", True) if existing_rows else True

        visibility = _normalize_visibility(body.get("visibility_settings"), existing=existing_vis)
        is_listed = bool(body["is_listed"]) if "is_listed" in body else bool(existing_listed)

        admin_client.table("developer_profiles").upsert(
            {
                "user_id": user_id,
                "is_listed": is_listed,
                "visibility_settings": visibility,
            },
            on_conflict="user_id",
        ).execute()

        bundle = _fetch_developer_bundle(admin_client, [user_id])
        sync_developer_privacy_from_profile(
            admin_client,
            user_id,
            is_listed=is_listed,
            visibility_settings=visibility,
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return (
                jsonify(
                    {
                        "error": "Developer profile tables are not created yet. Please run the Phase 2 SQL migration.",
                        "code": "SCHEMA_MISSING",
                    }
                ),
                503,
            )
        return jsonify({"error": "Unable to update visibility settings right now."}), 500

    res = _build_own_developer_response(admin_client, ctx["profile"], bundle[user_id])
    res["message"] = "Visibility settings updated."
    return jsonify(res), 200


@developers_bp.post("/developer/profile/avatar")
@rate_limit(max_requests=10, window_seconds=60, scope="dev_avatar_upload")
@require_role("developer")
def upload_developer_avatar():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])

    file_obj = request.files.get("avatar")
    if not file_obj or not file_obj.filename:
        return jsonify({"error": "Please select an image file (PNG, JPEG, or WebP)."}), 400

    data = file_obj.read(MAX_AVATAR_BYTES + 1)
    if not data:
        return jsonify({"error": "Uploaded file is empty."}), 400
    if len(data) > MAX_AVATAR_BYTES:
        return jsonify({"error": "Profile picture must be 2 MB or smaller."}), 400

    mime_type, ext = _detect_image_type(data, file_obj.mimetype)
    if not mime_type or not ext:
        return jsonify({"error": "Only valid PNG, JPEG, or WebP images are permitted."}), 400

    storage_path = f"avatars/{user_id}/{uuid.uuid4().hex}{ext}"

    try:
        admin_client = create_admin_client()
        existing_rows = (
            admin_client.table("developer_profiles")
            .select("avatar_path")
            .eq("user_id", user_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        old_path = existing_rows[0].get("avatar_path") if existing_rows else None

        admin_client.storage.from_(AVATAR_BUCKET).upload(
            storage_path,
            data,
            file_options={"content-type": mime_type, "upsert": "false"},
        )

        admin_client.table("developer_profiles").upsert(
            {
                "user_id": user_id,
                "avatar_path": storage_path,
            },
            on_conflict="user_id",
        ).execute()

        if old_path and old_path != storage_path:
            try:
                admin_client.storage.from_(AVATAR_BUCKET).remove([old_path])
            except Exception:
                pass

        signed_url = _create_signed_avatar_url(admin_client, storage_path)
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc) or "bucket" in str(exc).lower():
            return (
                jsonify(
                    {
                        "error": "Developer tables or profile-avatars bucket are not configured yet. Please run the Phase 2 SQL migration.",
                        "code": "SCHEMA_MISSING",
                    }
                ),
                503,
            )
        return jsonify({"error": "Unable to upload profile picture right now."}), 500

    return (
        jsonify(
            {
                "message": "Profile picture updated.",
                "avatar_url": signed_url,
                "has_avatar": True,
            }
        ),
        200,
    )


@developers_bp.delete("/developer/profile/avatar")
@rate_limit(max_requests=10, window_seconds=60, scope="dev_avatar_delete")
@require_role("developer")
def delete_developer_avatar():
    ctx = g.auth_context
    user_id = str(ctx["profile"]["id"])

    try:
        admin_client = create_admin_client()
        existing_rows = (
            admin_client.table("developer_profiles")
            .select("avatar_path")
            .eq("user_id", user_id)
            .limit(1)
            .execute()
            .data
            or []
        )
        old_path = existing_rows[0].get("avatar_path") if existing_rows else None
        if old_path:
            try:
                admin_client.storage.from_(AVATAR_BUCKET).remove([old_path])
            except Exception:
                pass

        if existing_rows:
            admin_client.table("developer_profiles").update(
                {"avatar_path": None}
            ).eq("user_id", user_id).execute()
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception:
        return jsonify({"error": "Unable to remove profile picture right now."}), 500

    return jsonify({"message": "Profile picture removed.", "avatar_url": None, "has_avatar": False}), 200


@developers_bp.get("/developers")
@rate_limit(max_requests=40, window_seconds=60, scope="client_find_developers")
@require_role("client")
def list_public_developers():
    q = str(request.args.get("q", "")).strip().lower()
    skill_filter = str(request.args.get("skill", "")).strip().lower()
    language_filter = str(request.args.get("language", "")).strip().lower()
    framework_filter = str(request.args.get("framework", "")).strip().lower()
    level_filter = str(request.args.get("experience_level", "")).strip()

    try:
        admin_client = create_admin_client()
        # Fetch ONLY safe public identification fields (username, id) — NEVER email
        dev_users = (
            admin_client.table("profiles")
            .select("id, username")
            .eq("role", "developer")
            .order("created_at", desc=True)
            .execute()
            .data
            or []
        )
        dev_ids = [str(u["id"]) for u in dev_users]
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_bundle = pool.submit(_fetch_developer_bundle, admin_client, dev_ids, include_experience=False)
            f_counts = pool.submit(_completed_projects_count_map, admin_client, dev_ids)
            bundle = f_bundle.result()
            completed_map = f_counts.result()

        # Batch sign visible avatars concurrently rather than sequentially inside card build loop
        avatar_tasks: dict[str, object] = {}
        with ThreadPoolExecutor(max_workers=6) as avatar_pool:
            for uid in dev_ids:
                dp = (bundle.get(uid) or {}).get("profile") or {}
                vis = _normalize_visibility(dp.get("visibility_settings"))
                if dp.get("is_listed", True) and vis["avatar"] and dp.get("avatar_path"):
                    avatar_tasks[uid] = avatar_pool.submit(
                        _create_signed_avatar_url, admin_client, dp["avatar_path"]
                    )
            avatar_urls = {uid: (fut.result() or "") for uid, fut in avatar_tasks.items()}
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return (
                jsonify(
                    {
                        "developers": [],
                        "filters": {
                            "languages": [],
                            "frameworks": [],
                            "skills": [],
                            "experience_levels": [lvl for lvl in ALLOWED_EXPERIENCE_LEVELS if lvl],
                        },
                        "schema_ready": False,
                        "message": "No developers yet",
                    }
                ),
                200,
            )
        return jsonify({"error": "Unable to load developer directory right now."}), 500

    public_cards: list[dict] = []
    avail_langs: set[str] = set()
    avail_fws: set[str] = set()
    avail_skills: set[str] = set()

    for user_row in dev_users:
        uid = str(user_row["id"])
        dev_data = bundle.get(uid) or {}
        dp = dev_data.get("profile")
        if not dp or not dp.get("is_listed", True):
            continue

        public_card = _build_public_developer_view(
            admin_client,
            user_row,
            dev_data,
            include_full=False,
            completed_count=completed_map.get(uid, 0),
            avatar_url_override=avatar_urls.get(uid, ""),
        )

        for item in public_card["languages"]:
            avail_langs.add(item)
        for item in public_card["frameworks"]:
            avail_fws.add(item)
        for item in public_card["skills"]:
            avail_skills.add(item)

        # Filter ONLY against already visibility-masked public fields (never leak private data!)
        if level_filter and public_card["experience_level"] != level_filter:
            continue
        if skill_filter and not any(skill_filter in s.lower() for s in public_card["skills"]):
            continue
        if language_filter and not any(language_filter in l.lower() for l in public_card["languages"]):
            continue
        if framework_filter and not any(framework_filter in f.lower() for f in public_card["frameworks"]):
            continue
        if q:
            searchable = " ".join(
                [
                    public_card["username"],
                    public_card["headline"],
                    public_card["about"],
                    public_card["specialization"],
                    public_card["experience_level"],
                    " ".join(public_card["skills"]),
                    " ".join(public_card["languages"]),
                    " ".join(public_card["frameworks"]),
                    " ".join(public_card["tools"]),
                ]
            ).lower()
            if q not in searchable:
                continue

        public_cards.append(public_card)

    raw_limit = request.args.get("limit")
    raw_offset = request.args.get("offset")
    try:
        limit = max(1, min(int(raw_limit), 100)) if raw_limit is not None else 50
        offset = max(0, int(raw_offset)) if raw_offset is not None else 0
    except ValueError:
        return jsonify({"error": "Pagination parameters must be valid integers."}), 400

    paged_cards = public_cards[offset : offset + limit]

    return (
        jsonify(
            {
                "developers": paged_cards,
                "total": len(public_cards),
                "limit": limit,
                "offset": offset,
                "has_more": (offset + len(paged_cards)) < len(public_cards),
                "schema_ready": True,
                "filters": {
                    "languages": sorted(avail_langs, key=str.lower),
                    "frameworks": sorted(avail_fws, key=str.lower),
                    "skills": sorted(avail_skills, key=str.lower),
                    "experience_levels": [lvl for lvl in ALLOWED_EXPERIENCE_LEVELS if lvl],
                },
            }
        ),
        200,
    )


@developers_bp.get("/developers/<username>")
@rate_limit(max_requests=40, window_seconds=60, scope="client_view_developer")
@require_role("client")
def get_public_developer_detail(username: str):
    cleaned = username.strip()
    if not cleaned or not re.match(r"^[A-Za-z0-9_-]{3,30}$", cleaned):
        return jsonify({"error": "Developer profile not found."}), 404

    try:
        admin_client = create_admin_client()
        rows = (
            admin_client.table("profiles")
            .select("id, username")
            .eq("role", "developer")
            .ilike("username", cleaned)
            .limit(1)
            .execute()
            .data
            or []
        )
        if not rows:
            return jsonify({"error": "Developer profile not found."}), 404

        user_row = rows[0]
        uid = str(user_row["id"])
        bundle = _fetch_developer_bundle(admin_client, [uid])
        dev_data = bundle.get(uid) or {}
        dp = dev_data.get("profile")
        if not dp or not dp.get("is_listed", True):
            return jsonify({"error": "Developer profile not found."}), 404

        completed_count = _completed_projects_count(admin_client, uid)
        full_public = _build_public_developer_view(
            admin_client,
            user_row,
            dev_data,
            include_full=True,
            completed_count=completed_count,
        )
    except ConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        if _is_missing_schema_error(exc):
            return jsonify({"error": "Developer profiles are not configured yet."}), 503
        return jsonify({"error": "Unable to load developer profile."}), 500

    return jsonify({"developer": full_public}), 200
