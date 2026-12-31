from datetime import datetime, timezone
from pathlib import Path
import sys
import threading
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
from tests.test_phase3_projects import FakePhase3Client, FakeRpcCall as Phase3RpcCall  # noqa: E402


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Phase11FakeRpcCall(Phase3RpcCall):
    def execute(self):
        if self._fn_name != "developer_update_project_lifecycle":
            return super().execute()
        with self._lock:
            now = _now_iso()
            proj_id = self._params["p_project_id"]
            dev_id = self._params["p_developer_id"]
            action = str(self._params.get("p_action") or "").strip().upper()
            url = str(self._params.get("p_deployment_url") or "").strip()
            summary = str(self._params.get("p_completion_summary") or "").strip()
            reason = str(self._params.get("p_cancellation_reason") or "").strip()

            proj = next((p for p in self._db["projects"] if p["id"] == proj_id), None)
            if not proj:
                return SimpleNamespace(data={"ok": False, "code": "NOT_FOUND", "error": "Project not found."})

            is_member = any(
                m["project_id"] == proj_id and m["developer_id"] == dev_id
                for m in self._db["project_members"]
            )
            if not is_member:
                return SimpleNamespace(
                    data={
                        "ok": False,
                        "code": "FORBIDDEN",
                        "error": "Only the assigned developer can update this project's lifecycle status.",
                    }
                )

            if action not in {"ACTIVE", "COMPLETED", "CANCELLED"}:
                return SimpleNamespace(data={"ok": False, "code": "INVALID_ACTION", "error": "Invalid action."})

            if proj["status"] == "DRAFT":
                return SimpleNamespace(data={"ok": False, "code": "INVALID_STATUS", "error": "Draft projects cannot be updated."})

            if action == "ACTIVE":
                if proj["status"] == "COMPLETED":
                    return SimpleNamespace(data={"ok": False, "code": "ALREADY_COMPLETED", "error": "Completed projects cannot move back to Active."})
                if proj["status"] == "CANCELLED":
                    return SimpleNamespace(data={"ok": False, "code": "ALREADY_CANCELLED", "error": "Cancelled projects cannot move back to Active."})
                if proj.get("developer_started_at"):
                    return SimpleNamespace(data={"ok": False, "code": "ALREADY_STARTED", "error": "This project is already marked Active and started."})
                proj["developer_started_at"] = now
                proj["developer_started_by"] = dev_id
                proj["updated_at"] = now
                self._db["project_status_history"].append(
                    {
                        "id": str(uuid.uuid4()),
                        "project_id": proj_id,
                        "previous_status": proj["status"],
                        "new_status": "ACTIVE",
                        "event_type": "PROJECT_WORK_STARTED",
                        "actor_id": dev_id,
                        "note": "Developer officially marked project Active and started working.",
                        "created_at": now,
                    }
                )
                return SimpleNamespace(data={"ok": True, "project": dict(proj)})

            if action == "COMPLETED":
                if proj["status"] == "COMPLETED":
                    return SimpleNamespace(data={"ok": False, "code": "ALREADY_COMPLETED", "error": "Project is already marked Completed."})
                if proj["status"] == "CANCELLED":
                    return SimpleNamespace(data={"ok": False, "code": "ALREADY_CANCELLED", "error": "Cancelled projects cannot be marked Completed."})
                if not url or not summary:
                    return SimpleNamespace(data={"ok": False, "code": "VALIDATION_ERROR", "error": "URL and summary required."})
                proj["status"] = "COMPLETED"
                proj["completed_by"] = dev_id
                proj["completed_at"] = now
                proj["deployment_url"] = url
                proj["developer_completion_summary"] = summary
                proj["developer_started_at"] = proj.get("developer_started_at") or now
                proj["developer_started_by"] = proj.get("developer_started_by") or dev_id
                proj["updated_at"] = now
                self._db["project_status_history"].append(
                    {
                        "id": str(uuid.uuid4()),
                        "project_id": proj_id,
                        "previous_status": "ACTIVE",
                        "new_status": "COMPLETED",
                        "event_type": "PROJECT_COMPLETED",
                        "actor_id": dev_id,
                        "approved_by": dev_id,
                        "note": f"Developer completed project. Live deployment: {url}",
                        "created_at": now,
                    }
                )
                return SimpleNamespace(data={"ok": True, "project": dict(proj)})

            # CANCELLED
            if proj["status"] == "CANCELLED":
                return SimpleNamespace(data={"ok": False, "code": "ALREADY_CANCELLED", "error": "This project is already Cancelled."})
            if proj["status"] == "COMPLETED":
                return SimpleNamespace(data={"ok": False, "code": "ALREADY_COMPLETED", "error": "Completed projects cannot be Cancelled."})
            if not reason:
                return SimpleNamespace(data={"ok": False, "code": "VALIDATION_ERROR", "error": "Cancellation reason required."})

            proj["status"] = "CANCELLED"
            proj["cancelled_at"] = now
            proj["cancelled_by"] = dev_id
            proj["cancellation_reason"] = reason
            proj["updated_at"] = now
            exp_cnt = 0
            for inv in self._db["project_invitations"]:
                if inv["project_id"] == proj_id and inv["status"] == "PENDING":
                    inv["status"] = "EXPIRED"
                    inv["updated_at"] = now
                    exp_cnt += 1
            self._db["project_status_history"].append(
                {
                    "id": str(uuid.uuid4()),
                    "project_id": proj_id,
                    "previous_status": "ACTIVE",
                    "new_status": "CANCELLED",
                    "event_type": "PROJECT_CANCELLED",
                    "actor_id": dev_id,
                    "note": f"Developer cancelled project. Reason: {reason}",
                    "created_at": now,
                }
            )
            return SimpleNamespace(data={"ok": True, "project": dict(proj), "expired_invitations": exp_cnt})


class Phase11FakeClient(FakePhase3Client):
    def rpc(self, fn_name: str, params: dict):
        return Phase11FakeRpcCall(self._db, self._lock, fn_name, params)


class Phase11ProjectLifecycleTestCase(unittest.TestCase):
    def setUp(self):
        rate_limiter.reset()
        self.lock = threading.Lock()
        self.db = {
            "profiles": [
                {
                    "id": "client-1",
                    "username": "claire_client",
                    "email": "claire@example.com",
                    "role": "client",
                    "created_at": "2027-01-01T00:00:00Z",
                },
                {
                    "id": "client-2",
                    "username": "other_client",
                    "email": "other@example.com",
                    "role": "client",
                    "created_at": "2027-01-01T00:00:00Z",
                },
                {
                    "id": "dev-1",
                    "username": "alice_dev",
                    "email": "alice.private@example.com",
                    "role": "developer",
                    "created_at": "2027-01-01T00:01:00Z",
                },
                {
                    "id": "dev-2",
                    "username": "bob_dev",
                    "email": "bob.private@example.com",
                    "role": "developer",
                    "created_at": "2027-01-01T00:02:00Z",
                },
            ],
            "verified_sessions": [
                {"session_id": "s-c1", "user_id": "client-1", "verified_at": "2027-01-01T00:01:00Z"},
                {"session_id": "s-c2", "user_id": "client-2", "verified_at": "2027-01-01T00:01:00Z"},
                {"session_id": "s-d1", "user_id": "dev-1", "verified_at": "2027-01-01T00:01:00Z"},
                {"session_id": "s-d2", "user_id": "dev-2", "verified_at": "2027-01-01T00:01:00Z"},
            ],
            "tokens": {
                "tok-c1": {"user_id": "client-1", "email": "claire@example.com", "session_id": "s-c1"},
                "tok-c2": {"user_id": "client-2", "email": "other@example.com", "session_id": "s-c2"},
                "tok-d1": {"user_id": "dev-1", "email": "alice.private@example.com", "session_id": "s-d1"},
                "tok-d2": {"user_id": "dev-2", "email": "bob.private@example.com", "session_id": "s-d2"},
            },
            "developer_profiles": [
                {
                    "user_id": "dev-1",
                    "headline": "Senior React & Flask Architect",
                    "about": "Builds clear AI-assisted production systems.",
                    "experience_level": "Senior",
                    "specialization": "SaaS & AI Platforms",
                    "current_company": "ClarifyLabs",
                    "city_name": "Hyderabad",
                    "present_address": "123 Private Street, Flat 9B",
                    "tools": ["Docker", "PostgreSQL"],
                    "avatar_path": "avatars/dev-1/pic.png",
                    "is_listed": True,
                    "visibility_settings": {
                        "avatar": True,
                        "headline": True,
                        "about": False,  # deliberately hidden by developer!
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
                {"user_id": "dev-2", "headline": "Backend Dev", "is_listed": True, "visibility_settings": {}},
            ],
            "developer_languages": [{"developer_id": "dev-1", "name": "Python"}, {"developer_id": "dev-1", "name": "JavaScript"}],
            "developer_frameworks": [{"developer_id": "dev-1", "name": "React"}, {"developer_id": "dev-1", "name": "Flask"}],
            "developer_skills": [{"developer_id": "dev-1", "name": "REST APIs"}, {"developer_id": "dev-1", "name": "Supabase RLS"}],
            "developer_experience": [],
            "developer_portfolio_links": [{"developer_id": "dev-1", "platform": "github", "url": "https://github.com/alicedev"}],
            "projects": [],
            "project_invitations": [],
            "project_members": [],
            "project_status_history": [],
            "notifications": [],
            "user_preferences": [],
        }

        self.app = create_app()
        self.client = self.app.test_client()
        self.patchers = [
            patch.object(Config, "SUPABASE_URL", "https://example.supabase.co"),
            patch.object(Config, "SUPABASE_PUBLISHABLE_KEY", "pub"),
            patch.object(Config, "SUPABASE_SERVICE_ROLE_KEY", "srv"),
            patch("routes.auth.create_admin_client", side_effect=lambda: Phase11FakeClient(self.db, self.lock)),
            patch("routes.auth.create_public_client", side_effect=lambda: Phase11FakeClient(self.db, self.lock)),
            patch("routes.auth.extract_claims_safely", side_effect=lambda c, j: c.auth.get_claims(j).claims),
            patch("routes.projects.create_admin_client", side_effect=lambda: Phase11FakeClient(self.db, self.lock)),
            patch("routes.developers.create_admin_client", side_effect=lambda: Phase11FakeClient(self.db, self.lock)),
            patch("routes.dashboard.create_admin_client", side_effect=lambda: Phase11FakeClient(self.db, self.lock)),
            patch("routes.projects.send_project_invitation_email"),
            patch("routes.projects.send_invitation_accepted_email"),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self):
        for p in reversed(self.patchers):
            p.stop()

    def _create_and_accept_project(self, title: str, dev_username: str = "alice_dev", dev_tok: str = "tok-d1") -> str:
        res_p = self.client.post(
            "/api/projects",
            headers={"Authorization": "Bearer tok-c1"},
            json={
                "title": title,
                "description": "End-to-end lifecycle management verification project.",
                "category": "SaaS Platform",
                "objectives": "Verify lifecycle actions, emails, stats and visibility.",
                "expected_features": "Active, Completed with URL, Cancelled with reason.",
                "status": "ACTIVE",
            },
        )
        self.assertEqual(res_p.status_code, 201)
        pid = res_p.get_json()["project"]["id"]

        inv_resp = self.client.post(
            f"/api/projects/{pid}/invite",
            headers={"Authorization": "Bearer tok-c1"},
            json={"developer_username": dev_username},
        )
        self.assertEqual(inv_resp.status_code, 201)
        inv = inv_resp.get_json()["invitation"]["id"]

        acc = self.client.post(f"/api/invitations/{inv}/accept", headers={"Authorization": f"Bearer {dev_tok}"})
        self.assertEqual(acc.status_code, 200)
        return pid

    def test_full_developer_lifecycle_emails_overview_and_profile_sync(self):
        p1 = self._create_and_accept_project("Alpha Portal")
        p2 = self._create_and_accept_project("Beta Commerce")
        p3 = self._create_and_accept_project("Gamma Analytics")

        # Initial overview & developer profile stats: 3 accepted, all 3 pending start
        ov0 = self.client.get("/api/developer/dashboard", headers={"Authorization": "Bearer tok-d1"}).get_json()["overview"]
        self.assertEqual(ov0["accepted_projects"], 3)
        self.assertEqual(ov0["pending_projects"], 3)
        self.assertEqual(ov0["active_projects"], 0)
        self.assertEqual(ov0["completed_projects"], 0)
        self.assertEqual(ov0["cancelled_projects"], 0)

        prof0 = self.client.get("/api/developer/profile", headers={"Authorization": "Bearer tok-d1"}).get_json()["profile"]
        self.assertEqual(prof0["stats"]["total_assigned_projects"], 3)
        self.assertEqual(prof0["stats"]["pending_projects"], 3)

        # Authorization check: unassigned developer & client cannot call developer-status
        self.assertEqual(
            self.client.post(f"/api/projects/{p1}/developer-status", headers={"Authorization": "Bearer tok-d2"}, json={"action": "ACTIVE"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(f"/api/projects/{p1}/developer-status", headers={"Authorization": "Bearer tok-c1"}, json={"action": "ACTIVE"}).status_code,
            403,
        )

        # 1) Mark p1 Active -> sends started email once; retry blocked cleanly with 409 and NO duplicate email
        with patch("routes.projects.send_developer_started_project_email") as mock_start_mail:
            r_act = self.client.post(
                f"/api/projects/{p1}/developer-status",
                headers={"Authorization": "Bearer tok-d1"},
                json={"action": "ACTIVE"},
            )
            self.assertEqual(r_act.status_code, 200)
            self.assertTrue(r_act.get_json()["project"]["is_developer_started"])
            self.assertEqual(mock_start_mail.call_count, 1)

            r_act_dup = self.client.post(
                f"/api/projects/{p1}/developer-status",
                headers={"Authorization": "Bearer tok-d1"},
                json={"action": "ACTIVE"},
            )
            self.assertEqual(r_act_dup.status_code, 409)
            self.assertEqual(mock_start_mail.call_count, 1)

        # 2) Mark p2 Completed -> rejects missing/bad deployment URL & summary; succeeds when valid
        bad_url = self.client.post(
            f"/api/projects/{p2}/developer-status",
            headers={"Authorization": "Bearer tok-d1"},
            json={"action": "COMPLETED", "deployment_url": "javascript:alert(1)", "completion_summary": "Finished everything cleanly."},
        )
        self.assertEqual(bad_url.status_code, 400)
        bad_summary = self.client.post(
            f"/api/projects/{p2}/developer-status",
            headers={"Authorization": "Bearer tok-d1"},
            json={"action": "COMPLETED", "deployment_url": "https://beta-live.vercel.app", "completion_summary": "short"},
        )
        self.assertEqual(bad_summary.status_code, 400)

        with patch("routes.projects.send_developer_completed_project_email") as mock_comp_mail:
            r_comp = self.client.post(
                f"/api/projects/{p2}/developer-status",
                headers={"Authorization": "Bearer tok-d1"},
                json={
                    "action": "COMPLETED",
                    "deployment_url": "https://beta-live.vercel.app",
                    "completion_summary": "Deployed frontend to Vercel and verified all checkout APIs.",
                },
            )
            self.assertEqual(r_comp.status_code, 200)
            proj_comp = r_comp.get_json()["project"]
            self.assertEqual(proj_comp["status"], "COMPLETED")
            self.assertEqual(proj_comp["deployment_url"], "https://beta-live.vercel.app")
            self.assertIsNotNone(proj_comp["completed_at"])
            self.assertEqual(mock_comp_mail.call_count, 1)
            self.assertEqual(mock_comp_mail.call_args.kwargs["deployment_url"], "https://beta-live.vercel.app")

            # Duplicate completion rejected (no duplicate email)
            r_comp_dup = self.client.post(
                f"/api/projects/{p2}/developer-status",
                headers={"Authorization": "Bearer tok-d1"},
                json={
                    "action": "COMPLETED",
                    "deployment_url": "https://beta-live.vercel.app",
                    "completion_summary": "Duplicate submission attempt.",
                },
            )
            self.assertEqual(r_comp_dup.status_code, 409)
            self.assertEqual(mock_comp_mail.call_count, 1)

        # 3) Mark p3 Cancelled -> rejects missing reason; succeeds with reason & email
        bad_cancel = self.client.post(
            f"/api/projects/{p3}/developer-status",
            headers={"Authorization": "Bearer tok-d1"},
            json={"action": "CANCELLED", "cancellation_reason": "too short"},
        )
        self.assertEqual(bad_cancel.status_code, 400)

        with patch("routes.projects.send_developer_cancelled_project_email") as mock_can_mail:
            r_can = self.client.post(
                f"/api/projects/{p3}/developer-status",
                headers={"Authorization": "Bearer tok-d1"},
                json={
                    "action": "CANCELLED",
                    "cancellation_reason": "Client requested indefinite timeline pause after scope change.",
                },
            )
            self.assertEqual(r_can.status_code, 200)
            self.assertEqual(r_can.get_json()["project"]["status"], "CANCELLED")
            self.assertIn("indefinite timeline pause", r_can.get_json()["project"]["cancellation_reason"])
            self.assertEqual(mock_can_mail.call_count, 1)
            self.assertIn("indefinite timeline pause", mock_can_mail.call_args.kwargs["cancellation_reason"])

        # 4) Verify Developer Overview & Developer Profile synchronized live counts
        # Now p1 = Active (started), p2 = Completed, p3 = Cancelled, pending = 0, total = 3
        ov1 = self.client.get("/api/developer/dashboard", headers={"Authorization": "Bearer tok-d1"}).get_json()["overview"]
        self.assertEqual(ov1["accepted_projects"], 3)
        self.assertEqual(ov1["active_projects"], 1)
        self.assertEqual(ov1["completed_projects"], 1)
        self.assertEqual(ov1["cancelled_projects"], 1)
        self.assertEqual(ov1["pending_projects"], 0)

        prof1 = self.client.get("/api/developer/profile", headers={"Authorization": "Bearer tok-d1"}).get_json()["profile"]
        self.assertEqual(
            prof1["stats"],
            {
                "total_assigned_projects": 3,
                "completed_projects": 1,
                "active_projects": 1,
                "pending_projects": 0,
                "cancelled_projects": 1,
            },
        )

        # Client My Projects receives deployment URL & cancellation reason cleanly
        c_projects = self.client.get("/api/projects", headers={"Authorization": "Bearer tok-c1"}).get_json()["projects"]
        p2_client = next(p for p in c_projects if p["id"] == p2)
        p3_client = next(p for p in c_projects if p["id"] == p3)
        self.assertEqual(p2_client["deployment_url"], "https://beta-live.vercel.app")
        self.assertIn("indefinite timeline pause", p3_client["cancellation_reason"])

    def test_client_assigned_developer_visibility_and_email_failure_resilience(self):
        p1 = self._create_and_accept_project("Visibility Project")
        p2 = self._create_and_accept_project("Email Resilience Project")

        # Even if developer later unlists from Find Developers, the project's client still
        # sees authorized fields while respecting field-level visibility_settings!
        self.db["developer_profiles"][0]["is_listed"] = False

        # Client owning p1 sees authorized assigned developer fields & stats, NEVER hidden about/email/address
        dev_res = self.client.get(
            f"/api/projects/{p1}/assigned-developer",
            headers={"Authorization": "Bearer tok-c1"},
        )
        self.assertEqual(dev_res.status_code, 200)
        dev = dev_res.get_json()["developer"]
        self.assertEqual(dev["username"], "alice_dev")
        self.assertEqual(dev["headline"], "Senior React & Flask Architect")
        self.assertEqual(dev["about"], "")  # developer toggled about=False!
        self.assertEqual(dev["skills"], ["REST APIs", "Supabase RLS"])
        self.assertEqual(dev["stats"], {"completed_projects": 0, "pending_projects": 2, "active_projects": 0})
        self.assertNotIn("email", dev)
        self.assertNotIn("present_address", dev)

        # Unrelated client (tok-c2) & another developer (tok-d2) strictly blocked
        self.assertEqual(
            self.client.get(f"/api/projects/{p1}/assigned-developer", headers={"Authorization": "Bearer tok-c2"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/projects/{p1}/assigned-developer", headers={"Authorization": "Bearer tok-d2"}).status_code,
            403,
        )

        # Email failure during Completed does NOT roll back or lose committed DB status
        with patch("routes.projects.send_developer_completed_project_email", side_effect=EmailSendError("SMTP down")):
            res_fail_mail = self.client.post(
                f"/api/projects/{p2}/developer-status",
                headers={"Authorization": "Bearer tok-d1"},
                json={
                    "action": "COMPLETED",
                    "deployment_url": "https://resilient.vercel.app",
                    "completion_summary": "Completed despite SMTP temporary downtime.",
                },
            )
            self.assertEqual(res_fail_mail.status_code, 200)
            body = res_fail_mail.get_json()
            self.assertFalse(body["email_sent"])
            self.assertEqual(body["project"]["status"], "COMPLETED")
            self.assertEqual(body["project"]["deployment_url"], "https://resilient.vercel.app")


if __name__ == "__main__":
    unittest.main()
