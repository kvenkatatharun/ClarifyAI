from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import create_app  # noqa: E402
from config import Config  # noqa: E402
from email_service import EmailSendError  # noqa: E402
from rate_limit import rate_limiter  # noqa: E402


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class FakePhase3Query:
    def __init__(self, db: dict, lock: threading.Lock, table_name: str):
        self._db = db
        self._lock = lock
        self._table = table_name
        self._op = "select"
        self._filters: list[tuple[str, str, object]] = []
        self._payload = None
        self._limit = None
        self._order_col = None
        self._order_desc = False

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def neq(self, col, val):
        self._filters.append(("neq", col, val))
        return self

    def ilike(self, col, val):
        self._filters.append(("ilike", col, val))
        return self

    def in_(self, col, vals):
        self._filters.append(("in", col, set(vals)))
        return self

    def lte(self, col, val):
        self._filters.append(("lte", col, val))
        return self

    def order(self, col, desc=False):
        self._order_col = col
        self._order_desc = bool(desc)
        return self

    def limit(self, n):
        self._limit = n
        return self

    def _matches(self, row: dict) -> bool:
        for op, col, val in self._filters:
            rv = row.get(col)
            if op == "eq" and rv != val:
                return False
            if op == "neq" and rv == val:
                return False
            if op == "ilike" and (rv is None or str(rv).lower() != str(val).lower()):
                return False
            if op == "in" and rv not in val:
                return False
            if op == "lte":
                if rv is None:
                    return False
                try:
                    rv_dt = datetime.fromisoformat(str(rv).replace("Z", "+00:00"))
                    val_dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
                    if rv_dt > val_dt:
                        return False
                except ValueError:
                    if str(rv) > str(val):
                        return False
        return True

    def execute(self):
        with self._lock:
            rows = self._db.setdefault(self._table, [])
            if self._op == "select":
                matched = [dict(r) for r in rows if self._matches(r)]
                if self._order_col:
                    matched.sort(
                        key=lambda r: (r.get(self._order_col) is None, r.get(self._order_col, "")),
                        reverse=self._order_desc,
                    )
                if self._limit is not None:
                    matched = matched[: self._limit]
                return SimpleNamespace(data=matched)

            if self._op == "insert":
                items = self._payload if isinstance(self._payload, list) else [self._payload]
                inserted = []
                for raw in items:
                    item = dict(raw)
                    if "id" not in item:
                        item["id"] = str(uuid.uuid4())
                    if self._table == "project_invitations" and item.get("status") == "PENDING":
                        dup = next(
                            (
                                r
                                for r in rows
                                if r.get("project_id") == item.get("project_id")
                                and r.get("developer_id") == item.get("developer_id")
                                and r.get("status") == "PENDING"
                            ),
                            None,
                        )
                        if dup:
                            raise RuntimeError("duplicate key value violates unique constraint (23505)")
                    rows.append(item)
                    inserted.append(dict(item))
                return SimpleNamespace(data=inserted)

            if self._op == "update":
                updated = []
                for row in rows:
                    if self._matches(row):
                        row.update(self._payload)
                        updated.append(dict(row))
                return SimpleNamespace(data=updated)

            if self._op == "delete":
                remaining = [r for r in rows if not self._matches(r)]
                removed = [dict(r) for r in rows if self._matches(r)]
                rows[:] = remaining
                return SimpleNamespace(data=removed)

            return SimpleNamespace(data=[])


class FakeRpcCall:
    def __init__(self, db: dict, lock: threading.Lock, fn_name: str, params: dict):
        self._db = db
        self._lock = lock
        self._fn_name = fn_name
        self._params = params

    def execute(self):
        with self._lock:
            now = _now_iso()
            if self._fn_name == "create_client_project":
                p_client_id = self._params["p_client_id"]
                prof = next((u for u in self._db["profiles"] if u["id"] == p_client_id), None)
                if not prof or prof.get("role") != "client":
                    return SimpleNamespace(data={"ok": False, "code": "FORBIDDEN", "error": "Only client accounts can create projects."})
                proj = {
                    "id": str(uuid.uuid4()),
                    "client_id": p_client_id,
                    "title": self._params["p_title"],
                    "description": self._params["p_description"],
                    "category": self._params["p_category"],
                    "objectives": self._params["p_objectives"],
                    "expected_features": self._params["p_expected_features"],
                    "target_audience": self._params["p_target_audience"],
                    "optional_technologies": self._params["p_optional_technologies"],
                    "optional_budget": self._params["p_optional_budget"],
                    "expected_completion_date": self._params["p_expected_completion_date"],
                    "status": self._params["p_status"],
                    "completion_requested_by": None,
                    "completion_requested_at": None,
                    "completion_request_note": "",
                    "completed_by": None,
                    "completed_at": None,
                    "cancelled_at": None,
                    "created_at": now,
                    "updated_at": now,
                }
                self._db["projects"].append(proj)
                self._db["project_status_history"].append(
                    {
                        "id": str(uuid.uuid4()),
                        "project_id": proj["id"],
                        "previous_status": None,
                        "new_status": proj["status"],
                        "event_type": "PROJECT_DRAFT_SAVED" if proj["status"] == "DRAFT" else "PROJECT_CREATED",
                        "actor_id": p_client_id,
                        "note": "Created project.",
                        "created_at": now,
                    }
                )
                return SimpleNamespace(data={"ok": True, "project": dict(proj)})

            if self._fn_name == "update_client_project":
                proj = next((p for p in self._db["projects"] if p["id"] == self._params["p_project_id"]), None)
                if not proj:
                    return SimpleNamespace(data={"ok": False, "code": "NOT_FOUND", "error": "Project not found."})
                if proj["client_id"] != self._params["p_client_id"]:
                    return SimpleNamespace(data={"ok": False, "code": "FORBIDDEN", "error": "You do not have permission to edit this project."})
                if proj["status"] in ("COMPLETED", "CANCELLED"):
                    return SimpleNamespace(data={"ok": False, "code": "LOCKED_STATUS", "error": "Completed or cancelled projects cannot be edited."})
                old_status = proj["status"]
                new_status = self._params["p_new_status"]
                if old_status == "ACTIVE" and new_status == "DRAFT":
                    return SimpleNamespace(data={"ok": False, "code": "INVALID_TRANSITION", "error": "An ACTIVE project cannot revert to DRAFT."})
                proj.update(
                    {
                        "title": self._params["p_title"],
                        "description": self._params["p_description"],
                        "category": self._params["p_category"],
                        "objectives": self._params["p_objectives"],
                        "expected_features": self._params["p_expected_features"],
                        "target_audience": self._params["p_target_audience"],
                        "optional_technologies": self._params["p_optional_technologies"],
                        "optional_budget": self._params["p_optional_budget"],
                        "expected_completion_date": self._params["p_expected_completion_date"],
                        "status": new_status,
                        "updated_at": now,
                    }
                )
                event_type = "PROJECT_ACTIVATED" if old_status == "DRAFT" and new_status == "ACTIVE" else "PROJECT_UPDATED"
                self._db["project_status_history"].append(
                    {
                        "id": str(uuid.uuid4()),
                        "project_id": proj["id"],
                        "previous_status": old_status,
                        "new_status": new_status,
                        "event_type": event_type,
                        "actor_id": self._params["p_client_id"],
                        "note": "Updated project.",
                        "created_at": now,
                    }
                )
                return SimpleNamespace(data={"ok": True, "project": dict(proj)})

            if self._fn_name == "accept_project_invitation":
                inv = next((i for i in self._db["project_invitations"] if i["id"] == self._params["p_invitation_id"]), None)
                if not inv:
                    return SimpleNamespace(data={"ok": False, "code": "NOT_FOUND", "error": "Invitation not found."})
                proj = next((p for p in self._db["projects"] if p["id"] == inv["project_id"]), None)
                if not proj:
                    return SimpleNamespace(data={"ok": False, "code": "NOT_FOUND", "error": "Project not found."})
                if inv["developer_id"] != self._params["p_developer_id"]:
                    return SimpleNamespace(data={"ok": False, "code": "FORBIDDEN", "error": "Only the invited developer can accept this invitation."})
                if inv["status"] != "PENDING":
                    return SimpleNamespace(data={"ok": False, "code": "NOT_PENDING", "error": f"This invitation is already {inv['status']}."})
                exp_dt = datetime.fromisoformat(str(inv["expires_at"]).replace("Z", "+00:00"))
                if exp_dt <= datetime.now(timezone.utc):
                    inv["status"] = "EXPIRED"
                    inv["updated_at"] = now
                    return SimpleNamespace(data={"ok": False, "code": "EXPIRED", "error": "This invitation expired after 7 days."})
                if proj["status"] != "ACTIVE":
                    return SimpleNamespace(data={"ok": False, "code": "PROJECT_NOT_ACTIVE", "error": "Invitations can only be accepted for ACTIVE projects."})
                if any(m["project_id"] == proj["id"] for m in self._db["project_members"]):
                    return SimpleNamespace(data={"ok": False, "code": "ALREADY_ASSIGNED", "error": "Another developer has already accepted this project."})

                self._db["project_members"].append(
                    {
                        "id": str(uuid.uuid4()),
                        "project_id": proj["id"],
                        "client_id": proj["client_id"],
                        "developer_id": self._params["p_developer_id"],
                        "invitation_id": inv["id"],
                        "joined_at": now,
                    }
                )
                inv["status"] = "ACCEPTED"
                inv["responded_at"] = now
                inv["updated_at"] = now
                expired_others = 0
                for other in self._db["project_invitations"]:
                    if other["project_id"] == proj["id"] and other["id"] != inv["id"] and other["status"] == "PENDING":
                        other["status"] = "EXPIRED"
                        other["updated_at"] = now
                        expired_others += 1
                proj["updated_at"] = now
                self._db["project_status_history"].append(
                    {
                        "id": str(uuid.uuid4()),
                        "project_id": proj["id"],
                        "previous_status": proj["status"],
                        "new_status": proj["status"],
                        "event_type": "DEVELOPER_ASSIGNED",
                        "actor_id": self._params["p_developer_id"],
                        "approved_by": self._params["p_developer_id"],
                        "note": "Developer accepted invitation.",
                        "created_at": now,
                    }
                )
                return SimpleNamespace(
                    data={
                        "ok": True,
                        "invitation_id": inv["id"],
                        "project_id": proj["id"],
                        "client_id": proj["client_id"],
                        "project_title": proj["title"],
                        "expired_others": expired_others,
                    }
                )

            if self._fn_name == "cancel_client_project":
                proj = next((p for p in self._db["projects"] if p["id"] == self._params["p_project_id"]), None)
                if not proj:
                    return SimpleNamespace(data={"ok": False, "code": "NOT_FOUND", "error": "Project not found."})
                if proj["client_id"] != self._params["p_client_id"]:
                    return SimpleNamespace(data={"ok": False, "code": "FORBIDDEN", "error": "Only the project owner can cancel this project."})
                if proj["status"] == "CANCELLED":
                    return SimpleNamespace(data={"ok": False, "code": "ALREADY_CANCELLED", "error": "This project is already cancelled."})
                if proj["status"] == "COMPLETED":
                    return SimpleNamespace(data={"ok": False, "code": "ALREADY_COMPLETED", "error": "Completed projects cannot be cancelled."})
                prev = proj["status"]
                proj["status"] = "CANCELLED"
                proj["cancelled_at"] = now
                proj["updated_at"] = now
                exp_cnt = 0
                for inv in self._db["project_invitations"]:
                    if inv["project_id"] == proj["id"] and inv["status"] == "PENDING":
                        inv["status"] = "EXPIRED"
                        inv["updated_at"] = now
                        exp_cnt += 1
                self._db["project_status_history"].append(
                    {
                        "id": str(uuid.uuid4()),
                        "project_id": proj["id"],
                        "previous_status": prev,
                        "new_status": "CANCELLED",
                        "event_type": "PROJECT_CANCELLED",
                        "actor_id": self._params["p_client_id"],
                        "note": f"Cancelled project ({exp_cnt} expired).",
                        "created_at": now,
                    }
                )
                return SimpleNamespace(data={"ok": True, "project": dict(proj), "expired_invitations": exp_cnt})

            if self._fn_name == "request_project_completion":
                proj = next((p for p in self._db["projects"] if p["id"] == self._params["p_project_id"]), None)
                if not proj:
                    return SimpleNamespace(data={"ok": False, "code": "NOT_FOUND", "error": "Project not found."})
                is_member = any(
                    m["project_id"] == proj["id"] and m["developer_id"] == self._params["p_developer_id"]
                    for m in self._db["project_members"]
                )
                if not is_member:
                    return SimpleNamespace(data={"ok": False, "code": "FORBIDDEN", "error": "Only the accepted developer can request completion."})
                if proj["status"] != "ACTIVE":
                    return SimpleNamespace(data={"ok": False, "code": "NOT_ACTIVE", "error": "Only ACTIVE projects can be marked ready for completion."})
                if proj["completion_requested_at"] is not None:
                    return SimpleNamespace(data={"ok": False, "code": "ALREADY_REQUESTED", "error": "Completion has already been requested for this project."})
                proj["completion_requested_by"] = self._params["p_developer_id"]
                proj["completion_requested_at"] = now
                proj["completion_request_note"] = self._params.get("p_note") or ""
                proj["updated_at"] = now
                self._db["project_status_history"].append(
                    {
                        "id": str(uuid.uuid4()),
                        "project_id": proj["id"],
                        "previous_status": proj["status"],
                        "new_status": proj["status"],
                        "event_type": "COMPLETION_REQUESTED",
                        "actor_id": self._params["p_developer_id"],
                        "requested_by": self._params["p_developer_id"],
                        "note": proj["completion_request_note"] or "Completion requested.",
                        "created_at": now,
                    }
                )
                return SimpleNamespace(data={"ok": True, "project": dict(proj)})

            if self._fn_name == "approve_project_completion":
                proj = next((p for p in self._db["projects"] if p["id"] == self._params["p_project_id"]), None)
                if not proj:
                    return SimpleNamespace(data={"ok": False, "code": "NOT_FOUND", "error": "Project not found."})
                if proj["client_id"] != self._params["p_client_id"]:
                    return SimpleNamespace(data={"ok": False, "code": "FORBIDDEN", "error": "Only the project owner can approve completion."})
                if proj["status"] == "COMPLETED":
                    return SimpleNamespace(data={"ok": False, "code": "ALREADY_COMPLETED", "error": "Project is already completed."})
                if proj["status"] != "ACTIVE":
                    return SimpleNamespace(data={"ok": False, "code": "NOT_ACTIVE", "error": "Only ACTIVE projects can be completed."})
                if proj["completion_requested_at"] is None:
                    return SimpleNamespace(data={"ok": False, "code": "NO_COMPLETION_REQUEST", "error": "Completion can only be approved after the assigned developer requests completion."})
                proj["status"] = "COMPLETED"
                proj["completed_by"] = self._params["p_client_id"]
                proj["completed_at"] = now
                proj["updated_at"] = now
                self._db["project_status_history"].append(
                    {
                        "id": str(uuid.uuid4()),
                        "project_id": proj["id"],
                        "previous_status": "ACTIVE",
                        "new_status": "COMPLETED",
                        "event_type": "PROJECT_COMPLETED",
                        "actor_id": self._params["p_client_id"],
                        "requested_by": proj["completion_requested_by"],
                        "approved_by": self._params["p_client_id"],
                        "note": "Client approved completion.",
                        "created_at": now,
                    }
                )
                return SimpleNamespace(data={"ok": True, "project": dict(proj)})

            raise NotImplementedError(f"Unknown RPC: {self._fn_name}")


class FakeAuth:
    def __init__(self, db: dict):
        self._db = db

    def get_user(self, jwt: str | None = None):
        entry = self._db["tokens"].get(jwt or "")
        if not entry:
            raise RuntimeError("Invalid JWT")
        return SimpleNamespace(user=SimpleNamespace(id=entry["user_id"], email=entry["email"]))

    def get_claims(self, jwt: str | None = None):
        entry = self._db["tokens"].get(jwt or "")
        if not entry:
            raise RuntimeError("Invalid JWT")
        return SimpleNamespace(claims={"sub": entry["user_id"], "session_id": entry["session_id"]})


class FakePhase3Client:
    def __init__(self, db: dict, lock: threading.Lock):
        self._db = db
        self._lock = lock
        self.auth = FakeAuth(db)
        self.storage = SimpleNamespace(from_=lambda _name: SimpleNamespace(create_signed_url=lambda p, exp: {"signedURL": ""}))

    def table(self, name: str):
        return FakePhase3Query(self._db, self._lock, name)

    def rpc(self, fn_name: str, params: dict):
        return FakeRpcCall(self._db, self._lock, fn_name, params)


class Phase3ProjectsTestCase(unittest.TestCase):
    def setUp(self):
        rate_limiter.reset()
        self.lock = threading.Lock()
        self.c1 = str(uuid.uuid4())
        self.c2 = str(uuid.uuid4())
        self.d1 = str(uuid.uuid4())
        self.d2 = str(uuid.uuid4())
        self.d_unlisted = str(uuid.uuid4())

        self.db = {
            "profiles": [
                {"id": self.c1, "username": "client_one", "email": "c1.private@example.com", "role": "client", "created_at": _now_iso()},
                {"id": self.c2, "username": "client_two", "email": "c2.private@example.com", "role": "client", "created_at": _now_iso()},
                {"id": self.d1, "username": "dev_one", "email": "d1.private@example.com", "role": "developer", "created_at": _now_iso()},
                {"id": self.d2, "username": "dev_two", "email": "d2.private@example.com", "role": "developer", "created_at": _now_iso()},
                {"id": self.d_unlisted, "username": "dev_hidden", "email": "d3.private@example.com", "role": "developer", "created_at": _now_iso()},
            ],
            "verified_sessions": [
                {"session_id": "sc1", "user_id": self.c1, "verified_at": _now_iso()},
                {"session_id": "sc2", "user_id": self.c2, "verified_at": _now_iso()},
                {"session_id": "sd1", "user_id": self.d1, "verified_at": _now_iso()},
                {"session_id": "sd2", "user_id": self.d2, "verified_at": _now_iso()},
                {"session_id": "sd3", "user_id": self.d_unlisted, "verified_at": _now_iso()},
            ],
            "tokens": {
                "tok-c1": {"user_id": self.c1, "email": "c1.private@example.com", "session_id": "sc1"},
                "tok-c2": {"user_id": self.c2, "email": "c2.private@example.com", "session_id": "sc2"},
                "tok-d1": {"user_id": self.d1, "email": "d1.private@example.com", "session_id": "sd1"},
                "tok-d2": {"user_id": self.d2, "email": "d2.private@example.com", "session_id": "sd2"},
                "tok-d3": {"user_id": self.d_unlisted, "email": "d3.private@example.com", "session_id": "sd3"},
            },
            "developer_profiles": [
                {"user_id": self.d1, "headline": "Python & React Dev", "experience_level": "", "is_listed": True, "visibility_settings": {}},
                {"user_id": self.d2, "headline": "Backend Systems Dev", "experience_level": "Senior", "is_listed": True, "visibility_settings": {}},
                {"user_id": self.d_unlisted, "headline": "Private Dev", "experience_level": "Lead", "is_listed": False, "visibility_settings": {}},
            ],
            "developer_languages": [],
            "developer_frameworks": [],
            "developer_skills": [],
            "developer_experience": [],
            "developer_portfolio_links": [],
            "projects": [],
            "project_invitations": [],
            "project_members": [],
            "project_status_history": [],
        }

        self.app = create_app()
        self.client = self.app.test_client()

        self.sent_emails: list[tuple[str, tuple]] = []

        self.patchers = [
            patch.object(Config, "SUPABASE_URL", "https://example.supabase.co"),
            patch.object(Config, "SUPABASE_PUBLISHABLE_KEY", "pub_key"),
            patch.object(Config, "SUPABASE_SERVICE_ROLE_KEY", "srv_key"),
            patch("routes.auth.create_admin_client", side_effect=lambda: FakePhase3Client(self.db, self.lock)),
            patch("routes.auth.create_public_client", side_effect=lambda: FakePhase3Client(self.db, self.lock)),
            patch("routes.auth.extract_claims_safely", side_effect=lambda cli, jwt: cli.auth.get_claims(jwt).claims),
            patch("routes.developers.create_admin_client", side_effect=lambda: FakePhase3Client(self.db, self.lock)),
            patch("routes.dashboard.create_admin_client", side_effect=lambda: FakePhase3Client(self.db, self.lock)),
            patch("routes.projects.create_admin_client", side_effect=lambda: FakePhase3Client(self.db, self.lock)),
            patch("routes.projects.send_project_invitation_email", side_effect=lambda *a, **kw: self.sent_emails.append(("invite", (a, kw)))),
            patch("routes.projects.send_invitation_accepted_email", side_effect=lambda *a, **kw: self.sent_emails.append(("accept", (a, kw)))),
            patch("routes.projects.send_invitation_declined_email", side_effect=lambda *a, **kw: self.sent_emails.append(("decline", (a, kw)))),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self):
        for p in reversed(self.patchers):
            p.stop()

    def test_draft_privacy_and_active_invite_rules(self):
        # Draft project stays private to client_one and cannot invite
        draft_res = self.client.post(
            "/api/projects",
            headers={"Authorization": "Bearer tok-c1"},
            json={
                "title": "Secret Startup Idea",
                "description": "Draft project requirements kept private until published.",
                "status": "DRAFT",
            },
        )
        self.assertEqual(draft_res.status_code, 201)
        draft_id = draft_res.get_json()["project"]["id"]

        # Developer sees 0 projects; client_two sees 0 projects
        self.assertEqual(self.client.get("/api/projects", headers={"Authorization": "Bearer tok-d1"}).get_json()["total"], 0)
        self.assertEqual(self.client.get("/api/projects", headers={"Authorization": "Bearer tok-c2"}).get_json()["total"], 0)

        # Inviting from a DRAFT fails cleanly
        inv_draft = self.client.post(
            f"/api/projects/{draft_id}/invite",
            headers={"Authorization": "Bearer tok-c1"},
            json={"developer_username": "dev_one"},
        )
        self.assertEqual(inv_draft.status_code, 400)

        # Publish DRAFT -> ACTIVE
        pub_res = self.client.patch(
            f"/api/projects/{draft_id}",
            headers={"Authorization": "Bearer tok-c1"},
            json={
                "category": "SaaS Platform",
                "objectives": "Clarify requirements before building.",
                "expected_features": "Auth, roles, dashboard",
                "status": "ACTIVE",
            },
        )
        self.assertEqual(pub_res.status_code, 200)
        self.assertEqual(pub_res.get_json()["project"]["status"], "ACTIVE")

        # Cannot revert ACTIVE -> DRAFT
        revert_res = self.client.patch(
            f"/api/projects/{draft_id}",
            headers={"Authorization": "Bearer tok-c1"},
            json={"status": "DRAFT"},
        )
        self.assertEqual(revert_res.status_code, 400)

        # Cannot invite an UNLISTED developer
        unlisted_inv = self.client.post(
            f"/api/projects/{draft_id}/invite",
            headers={"Authorization": "Bearer tok-c1"},
            json={"developer_username": "dev_hidden"},
        )
        self.assertEqual(unlisted_inv.status_code, 400)

        # Listed invite succeeds and blocks duplicate pending invite
        ok_inv = self.client.post(
            f"/api/projects/{draft_id}/invite",
            headers={"Authorization": "Bearer tok-c1"},
            json={"developer_username": "dev_one", "invitation_message": "Would love your help."},
        )
        self.assertEqual(ok_inv.status_code, 201)
        self.assertTrue(ok_inv.get_json()["email_sent"])
        self.assertNotIn("email", ok_inv.get_json()["invitation"]["developer"])

        dup_inv = self.client.post(
            f"/api/projects/{draft_id}/invite",
            headers={"Authorization": "Bearer tok-c1"},
            json={"developer_username": "dev_one"},
        )
        self.assertEqual(dup_inv.status_code, 409)

    def test_concurrent_accept_only_one_developer_succeeds_and_expires_other(self):
        proj_id = self.client.post(
            "/api/projects",
            headers={"Authorization": "Bearer tok-c1"},
            json={
                "title": "Concurrent Accept Portal",
                "description": "Verify only one developer can accept a project even concurrently.",
                "category": "Web Application",
                "objectives": "Guarantee single accepted developer.",
                "expected_features": "Atomic project assignment.",
                "status": "ACTIVE",
            },
        ).get_json()["project"]["id"]

        inv1 = self.client.post(
            f"/api/projects/{proj_id}/invite",
            headers={"Authorization": "Bearer tok-c1"},
            json={"developer_username": "dev_one"},
        ).get_json()["invitation"]["id"]
        inv2 = self.client.post(
            f"/api/projects/{proj_id}/invite",
            headers={"Authorization": "Bearer tok-c1"},
            json={"developer_username": "dev_two"},
        ).get_json()["invitation"]["id"]

        # dev_two cannot accept dev_one's invitation
        wrong_dev = self.client.post(
            f"/api/invitations/{inv1}/accept",
            headers={"Authorization": "Bearer tok-d2"},
        )
        self.assertEqual(wrong_dev.status_code, 403)

        # Simultaneous accept via two independent Flask test clients
        def do_accept(token: str, inv_id: str) -> int:
            local_client = self.app.test_client()
            resp = local_client.post(
                f"/api/invitations/{inv_id}/accept",
                headers={"Authorization": f"Bearer {token}"},
            )
            return resp.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(lambda args: do_accept(*args), [("tok-d1", inv1), ("tok-d2", inv2)]))

        self.assertEqual(sorted(statuses), [200, 409])
        self.assertEqual(len(self.db["project_members"]), 1)
        inv_statuses = sorted(i["status"] for i in self.db["project_invitations"])
        self.assertEqual(inv_statuses, ["ACCEPTED", "EXPIRED"])

    def test_7_day_expiry_decline_and_non_blocking_email_failure(self):
        proj_id = self.client.post(
            "/api/projects",
            headers={"Authorization": "Bearer tok-c1"},
            json={
                "title": "Expiry & Email Resilience",
                "description": "Test 7-day backend expiry and non-blocking email failures.",
                "category": "API & Backend",
                "objectives": "Maintain reliable state transitions.",
                "expected_features": "Expiry check and safe decline.",
                "status": "ACTIVE",
            },
        ).get_json()["project"]["id"]

        inv1 = self.client.post(
            f"/api/projects/{proj_id}/invite",
            headers={"Authorization": "Bearer tok-c1"},
            json={"developer_username": "dev_one"},
        ).get_json()["invitation"]["id"]

        # Simulate expired timestamp (> 7 days)
        self.db["project_invitations"][0]["expires_at"] = (
            datetime.now(timezone.utc) - timedelta(minutes=5)
        ).isoformat()

        expired_accept = self.client.post(
            f"/api/invitations/{inv1}/accept",
            headers={"Authorization": "Bearer tok-d1"},
        )
        self.assertEqual(expired_accept.status_code, 409)
        self.assertEqual(self.db["project_invitations"][0]["status"], "EXPIRED")

        # Re-invite dev_one and fail email delivery during decline -> DB STILL transitions to DECLINED
        inv2 = self.client.post(
            f"/api/projects/{proj_id}/invite",
            headers={"Authorization": "Bearer tok-c1"},
            json={"developer_username": "dev_one"},
        ).get_json()["invitation"]["id"]

        with patch("routes.projects.send_invitation_declined_email", side_effect=EmailSendError("SMTP down")):
            dec_res = self.client.post(
                f"/api/invitations/{inv2}/decline",
                headers={"Authorization": "Bearer tok-d1"},
            )
            self.assertEqual(dec_res.status_code, 200)
            self.assertFalse(dec_res.get_json()["email_sent"])

        # Double-click decline rejected cleanly
        dec_again = self.client.post(
            f"/api/invitations/{inv2}/decline",
            headers={"Authorization": "Bearer tok-d1"},
        )
        self.assertEqual(dec_again.status_code, 409)

        # Declined invitation counted separately in developer overview, NEVER as a project
        dev_dash = self.client.get("/api/developer/dashboard", headers={"Authorization": "Bearer tok-d1"}).get_json()["overview"]
        self.assertEqual(dev_dash["accepted_projects"], 0)
        self.assertEqual(dev_dash["declined_invitations"], 1)

    def test_completion_workflow_cancel_and_real_statistics(self):
        # Project A -> accepted -> request completion -> approve completion -> real stats updated
        proj_a = self.client.post(
            "/api/projects",
            headers={"Authorization": "Bearer tok-c1"},
            json={
                "title": "Completion Flow App",
                "description": "End-to-end completion request and approval verification.",
                "category": "SaaS Platform",
                "objectives": "Verify completion history and counts.",
                "expected_features": "Completion approval.",
                "status": "ACTIVE",
            },
        ).get_json()["project"]["id"]

        inv_a = self.client.post(
            f"/api/projects/{proj_a}/invite",
            headers={"Authorization": "Bearer tok-c1"},
            json={"developer_username": "dev_one"},
        ).get_json()["invitation"]["id"]

        # Client cannot approve before developer requests completion
        early_approve = self.client.post(
            f"/api/projects/{proj_a}/approve-completion",
            headers={"Authorization": "Bearer tok-c1"},
        )
        self.assertEqual(early_approve.status_code, 409)

        # Developer accepts
        self.assertEqual(
            self.client.post(f"/api/invitations/{inv_a}/accept", headers={"Authorization": "Bearer tok-d1"}).status_code,
            200,
        )

        # Still cannot approve completion before developer requests it
        no_req_approve = self.client.post(
            f"/api/projects/{proj_a}/approve-completion",
            headers={"Authorization": "Bearer tok-c1"},
        )
        self.assertEqual(no_req_approve.status_code, 409)

        # Client cannot request completion; developer requests completion once
        self.assertEqual(
            self.client.post(f"/api/projects/{proj_a}/request-completion", headers={"Authorization": "Bearer tok-c1"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/api/projects/{proj_a}/request-completion",
                headers={"Authorization": "Bearer tok-d1"},
                json={"note": "All milestones verified."},
            ).status_code,
            200,
        )
        # Double-click request rejected cleanly
        self.assertEqual(
            self.client.post(f"/api/projects/{proj_a}/request-completion", headers={"Authorization": "Bearer tok-d1"}).status_code,
            409,
        )

        # Developer cannot approve completion; client approves completion once
        self.assertEqual(
            self.client.post(f"/api/projects/{proj_a}/approve-completion", headers={"Authorization": "Bearer tok-d1"}).status_code,
            403,
        )
        approve_res = self.client.post(
            f"/api/projects/{proj_a}/approve-completion",
            headers={"Authorization": "Bearer tok-c1"},
        )
        self.assertEqual(approve_res.status_code, 200)
        self.assertEqual(approve_res.get_json()["project"]["status"], "COMPLETED")
        # Double-click approve rejected cleanly
        self.assertEqual(
            self.client.post(f"/api/projects/{proj_a}/approve-completion", headers={"Authorization": "Bearer tok-c1"}).status_code,
            409,
        )
        # Completed project cannot be cancelled
        self.assertEqual(
            self.client.post(f"/api/projects/{proj_a}/cancel", headers={"Authorization": "Bearer tok-c1"}).status_code,
            409,
        )

        # Project B -> cancel expires pending invite atomically & second cancel rejected
        proj_b = self.client.post(
            "/api/projects",
            headers={"Authorization": "Bearer tok-c1"},
            json={
                "title": "Cancelled Project Test",
                "description": "Cancel expires pending invitations cleanly.",
                "category": "Other",
                "objectives": "Check atomic cancel.",
                "expected_features": "Cancel project.",
                "status": "ACTIVE",
            },
        ).get_json()["project"]["id"]

        inv_b = self.client.post(
            f"/api/projects/{proj_b}/invite",
            headers={"Authorization": "Bearer tok-c1"},
            json={"developer_username": "dev_two"},
        ).get_json()["invitation"]["id"]

        cancel_res = self.client.post(f"/api/projects/{proj_b}/cancel", headers={"Authorization": "Bearer tok-c1"})
        self.assertEqual(cancel_res.status_code, 200)
        self.assertEqual(cancel_res.get_json()["expired_invitations"], 1)
        self.assertEqual(self.client.post(f"/api/projects/{proj_b}/cancel", headers={"Authorization": "Bearer tok-c1"}).status_code, 409)
        inv_b_row = next(i for i in self.db["project_invitations"] if i["id"] == inv_b)
        self.assertEqual(inv_b_row["status"], "EXPIRED")

        # Real statistics across Client Overview, Developer Overview & Find Developers!
        c_overview = self.client.get("/api/client/dashboard", headers={"Authorization": "Bearer tok-c1"}).get_json()["overview"]
        self.assertEqual(c_overview["total_projects"], 2)
        self.assertEqual(c_overview["completed_projects"], 1)
        self.assertEqual(c_overview["active_projects"], 0)
        self.assertEqual(c_overview["pending_invitations"], 0)
        self.assertTrue(len(c_overview["recent_activity"]) >= 2)

        d_overview = self.client.get("/api/developer/dashboard", headers={"Authorization": "Bearer tok-d1"}).get_json()["overview"]
        self.assertEqual(d_overview["accepted_projects"], 1)
        self.assertEqual(d_overview["completed_projects"], 1)
        self.assertEqual(d_overview["pending_projects"], 0)

        dir_res = self.client.get("/api/developers", headers={"Authorization": "Bearer tok-c1"}).get_json()
        dev_one_card = next(d for d in dir_res["developers"] if d["username"] == "dev_one")
        self.assertEqual(dev_one_card["completed_projects"], 1)
        self.assertNotIn("", dir_res["filters"]["experience_levels"])


if __name__ == "__main__":
    unittest.main()
