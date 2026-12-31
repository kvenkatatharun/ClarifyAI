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

from supabase_auth.errors import AuthApiError  # noqa: E402
from app import create_app  # noqa: E402
from auth_store import pending_login_store  # noqa: E402
from rate_limit import rate_limiter  # noqa: E402
from tests.test_email_settings import FakeEmailPhaseClient  # noqa: E402
from tests.test_phase3_projects import _now_iso  # noqa: E402


class Phase8AdminMock(FakeEmailPhaseClient):
    """Extends FakeEmailPhaseClient with recovery link tracking + sign_out(scope='others')."""

    def __init__(self, db: dict, lock: threading.Lock):
        super().__init__(db, lock)
        orig_gen = self.auth.admin.generate_link
        orig_signout = self.auth.admin.sign_out

        def enhanced_generate_link(params: dict):
            if params.get("type") == "recovery":
                email = params["email"].lower()
                user = next((u for u in self._db["users"].values() if u["email"] == email), None)
                if not user:
                    raise AuthApiError("User with this email not found", 404, None)
                rec_tok = f"rec-jwt-{user['id']}"
                self._db["tokens"][rec_tok] = {
                    "user_id": user["id"],
                    "email": user["email"],
                    "session_id": f"rec-sess-{uuid.uuid4().hex[:6]}",
                }
                self._db["recovery_links"].append(
                    {
                        "email": email,
                        "redirect_to": params.get("options", {}).get("redirect_to", ""),
                    }
                )
                return SimpleNamespace(
                    properties=SimpleNamespace(
                        action_link=f"https://example.supabase.co/auth/v1/verify?type=recovery&token={rec_tok}",
                        email_otp="000000",
                    )
                )
            return orig_gen(params)

        def enhanced_signout(jwt: str, scope: str = "global"):
            orig_signout(jwt, scope)
            if scope == "others":
                entry = self._db["tokens"].get(jwt)
                if entry:
                    uid = entry["user_id"]
                    keep_sid = entry["session_id"]
                    for tok_k in list(self._db["tokens"].keys()):
                        t = self._db["tokens"][tok_k]
                        if t["user_id"] == uid and t["session_id"] != keep_sid:
                            self._db["revoked_tokens"].add(tok_k)

        self.auth.admin.generate_link = enhanced_generate_link
        self.auth.admin.sign_out = enhanced_signout


class Phase8AccountSettingsTestCase(unittest.TestCase):
    def setUp(self):
        rate_limiter.reset()
        pending_login_store._items.clear()
        self.lock = threading.Lock()
        self.c1 = str(uuid.uuid4())
        self.d1 = str(uuid.uuid4())
        self.d2 = str(uuid.uuid4())
        self.project_id = str(uuid.uuid4())
        now = _now_iso()

        self.db = {
            "users": {
                self.c1: {"id": self.c1, "email": "client.p8@example.com", "password": "Password123"},
                self.d1: {"id": self.d1, "email": "dev1.p8@example.com", "password": "Password123"},
                self.d2: {"id": self.d2, "email": "dev2.p8@example.com", "password": "Password123"},
            },
            "profiles": [
                {
                    "id": self.c1,
                    "username": "client_p8",
                    "email": "client.p8@example.com",
                    "role": "client",
                    "backup_email": "client.bak.p8@example.com",
                    "backup_email_verified": True,
                    "backup_email_verified_at": now,
                    "created_at": now,
                    "updated_at": now,
                },
                {
                    "id": self.d1,
                    "username": "dev_p8_one",
                    "email": "dev1.p8@example.com",
                    "role": "developer",
                    "backup_email": None,
                    "backup_email_verified": False,
                    "backup_email_verified_at": None,
                    "created_at": now,
                    "updated_at": now,
                },
                {
                    "id": self.d2,
                    "username": "dev_p8_two",
                    "email": "dev2.p8@example.com",
                    "role": "developer",
                    "backup_email": None,
                    "backup_email_verified": False,
                    "backup_email_verified_at": None,
                    "created_at": now,
                    "updated_at": now,
                },
            ],
            "developer_profiles": [
                {
                    "user_id": self.d1,
                    "headline": "Full Stack Engineer",
                    "about": "Python and React specialist",
                    "experience_level": "Senior",
                    "specialization": "Web SaaS",
                    "tools": ["Docker"],
                    "avatar_path": None,
                    "is_listed": True,
                    "visibility_settings": {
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
                    },
                },
                {
                    "user_id": self.d2,
                    "headline": "Backend Architect",
                    "about": "Postgres & Flask",
                    "experience_level": "Lead",
                    "specialization": "APIs",
                    "tools": [],
                    "avatar_path": None,
                    "is_listed": True,
                    "visibility_settings": {},
                },
            ],
            "developer_languages": [],
            "developer_frameworks": [],
            "developer_skills": [],
            "developer_experience": [],
            "developer_portfolio_links": [],
            "verified_sessions": [
                {"session_id": "sc1-main", "user_id": self.c1, "verified_at": now},
                {"session_id": "sc1-other", "user_id": self.c1, "verified_at": now},
                {"session_id": "sd1-main", "user_id": self.d1, "verified_at": now},
                {"session_id": "sd1-other", "user_id": self.d1, "verified_at": now},
                {"session_id": "sd2-main", "user_id": self.d2, "verified_at": now},
            ],
            "tokens": {
                "tok-c1-main": {"user_id": self.c1, "email": "client.p8@example.com", "session_id": "sc1-main"},
                "tok-c1-other": {"user_id": self.c1, "email": "client.p8@example.com", "session_id": "sc1-other"},
                "tok-d1-main": {"user_id": self.d1, "email": "dev1.p8@example.com", "session_id": "sd1-main"},
                "tok-d1-other": {"user_id": self.d1, "email": "dev1.p8@example.com", "session_id": "sd1-other"},
                "tok-d2-main": {"user_id": self.d2, "email": "dev2.p8@example.com", "session_id": "sd2-main"},
            },
            "revoked_tokens": set(),
            "projects": [
                {
                    "id": self.project_id,
                    "client_id": self.c1,
                    "title": "Phase 8 Integration Portal",
                    "description": "Verify end-to-end preferences and password management.",
                    "category": "SaaS Platform",
                    "objectives": "Ensure smooth collaboration.",
                    "expected_features": "Settings & Auth",
                    "target_audience": "Teams",
                    "optional_technologies": ["React", "Flask"],
                    "optional_budget": "",
                    "expected_completion_date": None,
                    "status": "ACTIVE",
                    "completion_requested_by": None,
                    "completion_requested_at": None,
                    "completion_request_note": "",
                    "completed_by": None,
                    "completed_at": None,
                    "cancelled_at": None,
                    "created_at": now,
                    "updated_at": now,
                }
            ],
            "project_members": [
                {
                    "id": str(uuid.uuid4()),
                    "project_id": self.project_id,
                    "client_id": self.c1,
                    "developer_id": self.d1,
                    "joined_at": now,
                }
            ],
            "project_invitations": [],
            "project_status_history": [],
            "project_messages": [],
            "notifications": [],
            "user_preferences": [],
            "email_verification_requests": [],
            "active_otps": {},
            "signed_out": [],
            "recovery_links": [],
        }

        self.outbox: list[dict] = []

        def fake_send_html(to_email: str, subject: str, html_body: str, text_body: str):
            self.outbox.append({"to": to_email, "subject": subject, "html": html_body, "text": text_body})

        self.fake_client = Phase8AdminMock(self.db, self.lock)
        self.app = create_app()
        self.client = self.app.test_client()

        self.patchers = [
            patch("routes.auth.create_admin_client", return_value=self.fake_client),
            patch("routes.auth.create_public_client", return_value=self.fake_client),
            patch("routes.email_settings.create_admin_client", return_value=self.fake_client),
            patch("routes.email_settings.create_public_client", return_value=self.fake_client),
            patch("routes.developers.create_admin_client", return_value=self.fake_client),
            patch("routes.projects.create_admin_client", return_value=self.fake_client),
            patch("routes.workspace.create_admin_client", return_value=self.fake_client),
            patch("routes.ai_analysis.create_admin_client", return_value=self.fake_client),
            patch("routes.dashboard.create_admin_client", return_value=self.fake_client),
            patch("email_service._send_html_email", side_effect=fake_send_html),
            patch("email_service.dispatch_email_async", side_effect=lambda fn, *a, **kw: fn(*a, **kw)),
            patch("routes.email_settings.email_service.dispatch_email_async", side_effect=lambda fn, *a, **kw: fn(*a, **kw)),
            patch("routes.auth.dispatch_email_async", side_effect=lambda fn, *a, **kw: fn(*a, **kw)),
            patch("routes.workspace.dispatch_email_async", side_effect=lambda fn, *a, **kw: fn(*a, **kw)),
            patch("routes.projects.dispatch_email_async", side_effect=lambda fn, *a, **kw: fn(*a, **kw)),
            patch("routes.email_settings.email_service.prewarm_smtp_connection"),
            patch("routes.auth.prewarm_smtp_connection"),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self):
        for p in reversed(self.patchers):
            p.stop()

    def test_change_password_both_roles_validation_session_handling_and_email(self):
        # Unauthenticated blocked
        self.assertEqual(self.client.post("/api/account/password/change", json={}).status_code, 401)

        # Wrong current password rejected
        wrong = self.client.post(
            "/api/account/password/change",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={
                "current_password": "WrongPassword9",
                "new_password": "NewStrongPass99",
                "confirm_password": "NewStrongPass99",
            },
        )
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(len(self.outbox), 0)

        # Mismatch confirm rejected
        mismatch = self.client.post(
            "/api/account/password/change",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={
                "current_password": "Password123",
                "new_password": "NewStrongPass99",
                "confirm_password": "DifferentPass99",
            },
        )
        self.assertEqual(mismatch.status_code, 400)

        # Reusing exact same password rejected
        same_pw = self.client.post(
            "/api/account/password/change",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={
                "current_password": "Password123",
                "new_password": "Password123",
                "confirm_password": "Password123",
            },
        )
        self.assertEqual(same_pw.status_code, 400)

        # Client valid password change: preserves tok-c1-main, revokes tok-c1-other
        ok_client = self.client.post(
            "/api/account/password/change",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={
                "current_password": "Password123",
                "new_password": "NewClientPass2027",
                "confirm_password": "NewClientPass2027",
            },
        )
        self.assertEqual(ok_client.status_code, 200)
        self.assertTrue(ok_client.get_json()["current_session_preserved"])
        self.assertTrue(ok_client.get_json()["other_sessions_revoked"])

        # Current session STILL works!
        self.assertEqual(
            self.client.get("/api/client/dashboard", headers={"Authorization": "Bearer tok-c1-main"}).status_code,
            200,
        )
        # Other session was revoked!
        self.assertEqual(
            self.client.get("/api/client/dashboard", headers={"Authorization": "Bearer tok-c1-other"}).status_code,
            401,
        )
        # Security email sent to primary registered email (NOT backup email)
        self.assertEqual(len(self.outbox), 1)
        self.assertEqual(self.outbox[0]["to"], "client.p8@example.com")
        self.assertIn("Password Was Changed", self.outbox[0]["subject"])

        # Mandatory in-app notification created
        self.assertTrue(any(n["event_type"] == "PASSWORD_CHANGED" and n["user_id"] == self.c1 for n in self.db["notifications"]))

        # Developer valid password change independently
        self.outbox.clear()
        ok_dev = self.client.post(
            "/api/account/password/change",
            headers={"Authorization": "Bearer tok-d1-main"},
            json={
                "current_password": "Password123",
                "new_password": "NewDevPass2027",
                "confirm_password": "NewDevPass2027",
            },
        )
        self.assertEqual(ok_dev.status_code, 200)
        self.assertEqual(
            self.client.get("/api/developer/dashboard", headers={"Authorization": "Bearer tok-d1-main"}).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/developer/dashboard", headers={"Authorization": "Bearer tok-d1-other"}).status_code,
            401,
        )
        self.assertEqual(self.outbox[0]["to"], "dev1.p8@example.com")

    def test_login_and_dashboard_forgot_password_flows(self):
        # 1. Existing Login Forgot Password still works cleanly & sends neutral response
        f_pub = self.client.post("/api/auth/forgot-password", json={"email": "client.p8@example.com"})
        f_unk = self.client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
        self.assertEqual(f_pub.status_code, 200)
        self.assertEqual(f_unk.status_code, 200)
        self.assertEqual(f_pub.get_json()["message"], f_unk.get_json()["message"])
        self.assertEqual(len(self.outbox), 1)
        self.assertEqual(self.outbox[0]["to"], "client.p8@example.com")

        # 2. Dashboard Forgot Password rejects custom/backup email targeting
        self.outbox.clear()
        bad_body = self.client.post(
            "/api/account/password/forgot",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={"email": "dev1.p8@example.com"},
        )
        self.assertEqual(bad_body.status_code, 400)

        # Sends recovery link strictly to authenticated user's verified primary email
        dash_forgot = self.client.post(
            "/api/account/password/forgot",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={},
        )
        self.assertEqual(dash_forgot.status_code, 200)
        self.assertEqual(dash_forgot.get_json()["sent_to"], "client.p8@example.com")
        self.assertEqual(len(self.outbox), 1)
        self.assertEqual(self.outbox[0]["to"], "client.p8@example.com")

        # 3. Completing reset clears ALL verified sessions & emails mandatory alert
        self.outbox.clear()
        reset_res = self.client.post(
            "/api/auth/reset-password",
            json={
                "access_token": f"rec-jwt-{self.c1}",
                "new_password": "RecoveredPass2027",
                "confirm_password": "RecoveredPass2027",
            },
        )
        self.assertEqual(reset_res.status_code, 200)
        self.assertEqual(
            len([r for r in self.db["verified_sessions"] if r["user_id"] == self.c1]),
            0,
        )
        self.assertEqual(self.outbox[0]["to"], "client.p8@example.com")
        self.assertIn("Password Was Changed", self.outbox[0]["subject"])

    def test_notification_preferences_mandatory_locks_and_enforcement(self):
        # Mandatory security notifications CANNOT be disabled
        for bad_key in ("password_changed", "primary_email_changed", "backup_email_events", "account_recovery_activity", "suspicious_account_activity", "important_security_alerts"):
            res = self.client.put(
                "/api/account/preferences/notifications",
                headers={"Authorization": "Bearer tok-c1-main"},
                json={"mandatory_security": {bad_key: False}},
            )
            self.assertEqual(res.status_code, 400)

        # Client turns OFF project_invitations & client_developer_messages
        save_c = self.client.put(
            "/api/account/preferences/notifications",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={
                "channels": {"in_app": True, "email": True},
                "categories": {
                    "project_invitations": {"enabled": False, "in_app": False, "email": False},
                    "client_developer_messages": {"enabled": False, "in_app": False, "email": False},
                    "account_activity": {"enabled": True, "in_app": True, "email": True},
                },
            },
        )
        self.assertEqual(save_c.status_code, 200)

        # Verify persistence via GET
        get_c = self.client.get(
            "/api/account/preferences",
            headers={"Authorization": "Bearer tok-c1-main"},
        )
        self.assertEqual(get_c.status_code, 200)
        c_cats = get_c.get_json()["notifications"]["categories"]
        self.assertFalse(c_cats["project_invitations"]["enabled"])
        self.assertFalse(c_cats["client_developer_messages"]["enabled"])
        self.assertTrue(get_c.get_json()["notifications"]["mandatory_security"]["password_changed"])

        # Send chat message from Developer -> Client MUST NOT create chat notification or email when disabled
        self.outbox.clear()
        notif_before = len(self.db["notifications"])
        chat_res = self.client.post(
            f"/api/projects/{self.project_id}/messages",
            headers={"Authorization": "Bearer tok-d1-main"},
            json={"body": "Should not notify or email client"},
        )
        self.assertEqual(chat_res.status_code, 201)
        self.assertFalse(chat_res.get_json()["email_sent"])
        self.assertEqual(len(self.outbox), 0)
        self.assertEqual(len(self.db["notifications"]), notif_before)

        # Meanwhile Developer turns OFF ALL optional notifications & email channel globally
        save_d = self.client.put(
            "/api/account/preferences/notifications",
            headers={"Authorization": "Bearer tok-d1-main"},
            json={"channels": {"in_app": False, "email": False}},
        )
        self.assertEqual(save_d.status_code, 200)

        # Even with ALL optional channels OFF, mandatory PASSWORD_CHANGED STILL notifies & emails!
        self.outbox.clear()
        pwd_d = self.client.post(
            "/api/account/password/change",
            headers={"Authorization": "Bearer tok-d1-main"},
            json={
                "current_password": "Password123",
                "new_password": "MandatoryStillFires1",
                "confirm_password": "MandatoryStillFires1",
            },
        )
        self.assertEqual(pwd_d.status_code, 200)
        self.assertEqual(len(self.outbox), 1)
        self.assertEqual(self.outbox[0]["to"], "dev1.p8@example.com")
        self.assertTrue(
            any(n["event_type"] == "PASSWORD_CHANGED" and n["user_id"] == self.d1 for n in self.db["notifications"])
        )

        # Check Client invitation email respects developer's email preference
        self.outbox.clear()
        inv_res = self.client.post(
            f"/api/projects/{self.project_id}/invite",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={"developer_id": self.d2},
        )
        # Project already has d1 accepted -> let's test on a fresh ACTIVE project
        proj2 = str(uuid.uuid4())
        self.db["projects"].append(
            {
                **self.db["projects"][0],
                "id": proj2,
                "title": "Second Active Project",
            }
        )
        self.client.put(
            "/api/account/preferences/notifications",
            headers={"Authorization": "Bearer tok-d2-main"},
            json={"categories": {"project_invitations": {"enabled": True, "in_app": True, "email": False}}},
        )
        self.outbox.clear()
        inv_ok = self.client.post(
            f"/api/projects/{proj2}/invite",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={"developer_id": self.d2},
        )
        self.assertEqual(inv_ok.status_code, 201)
        self.assertFalse(inv_ok.get_json()["email_sent"])
        self.assertEqual(len(self.outbox), 0)
        self.assertTrue(any(n["event_type"] == "INVITATION_SENT" and n["user_id"] == self.d2 for n in self.db["notifications"]))

    def test_role_isolation_privacy_preferences_and_phase7_continuity(self):
        # Client CANNOT modify Developer privacy fields
        c_forbidden = self.client.put(
            "/api/account/preferences/privacy",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={"discoverable_in_directory": False},
        )
        self.assertEqual(c_forbidden.status_code, 403)

        # Developer CANNOT modify Client privacy fields
        d_forbidden = self.client.put(
            "/api/account/preferences/privacy",
            headers={"Authorization": "Bearer tok-d1-main"},
            json={"show_profile_to_invited_developers": False},
        )
        self.assertEqual(d_forbidden.status_code, 403)

        # Developer hides self from Find Developers & pauses invitations
        d_priv = self.client.put(
            "/api/account/preferences/privacy",
            headers={"Authorization": "Bearer tok-d1-main"},
            json={
                "discoverable_in_directory": False,
                "allow_project_invitations": False,
                "include_details_in_email_alerts": False,
            },
        )
        self.assertEqual(d_priv.status_code, 200)

        # Client Find Developers MUST NOT include d1 anymore (only d2 visible, zero emails leaked)
        dir_res = self.client.get("/api/developers", headers={"Authorization": "Bearer tok-c1-main"})
        self.assertEqual(dir_res.status_code, 200)
        usernames = [d["username"] for d in dir_res.get_json()["developers"]]
        self.assertNotIn("dev_p8_one", usernames)
        self.assertIn("dev_p8_two", usernames)

        # Re-list d1 in directory, keep allow_project_invitations=False -> invite blocked cleanly
        self.client.put(
            "/api/account/preferences/privacy",
            headers={"Authorization": "Bearer tok-d1-main"},
            json={"discoverable_in_directory": True, "allow_project_invitations": False},
        )
        proj3 = str(uuid.uuid4())
        self.db["projects"].append({**self.db["projects"][0], "id": proj3, "title": "Invite Privacy Check"})
        blocked_inv = self.client.post(
            f"/api/projects/{proj3}/invite",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={"developer_id": self.d1},
        )
        self.assertEqual(blocked_inv.status_code, 400)

        # Client message preview masking in email alerts
        self.outbox.clear()
        msg_mask = self.client.post(
            f"/api/projects/{self.project_id}/messages",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={"body": "CONFIDENTIAL SECRET BUDGET NUMBER 99999"},
        )
        self.assertEqual(msg_mask.status_code, 201)
        self.assertTrue(msg_mask.get_json()["email_sent"])
        self.assertEqual(len(self.outbox), 1)
        self.assertNotIn("99999", self.outbox[0]["text"])
        self.assertIn("Sign in to view details", self.outbox[0]["text"])

        # Client updates Client-specific privacy preferences & persists across re-read
        c_priv = self.client.put(
            "/api/account/preferences/privacy",
            headers={"Authorization": "Bearer tok-c1-main"},
            json={
                "show_profile_to_invited_developers": False,
                "allow_developer_followup_messages": False,
            },
        )
        self.assertEqual(c_priv.status_code, 200)
        re_read = self.client.get("/api/account/preferences", headers={"Authorization": "Bearer tok-c1-main"})
        self.assertFalse(re_read.get_json()["privacy"]["show_profile_to_invited_developers"])

        # Verify Phase 7 Email Services remains completely intact alongside Phase 8
        email_c = self.client.get("/api/account/email-settings", headers={"Authorization": "Bearer tok-c1-main"})
        self.assertEqual(email_c.status_code, 200)
        self.assertEqual(email_c.get_json()["primary_email"], "client.p8@example.com")
        self.assertEqual(email_c.get_json()["verification_status"], "VERIFIED")


if __name__ == "__main__":
    unittest.main()
