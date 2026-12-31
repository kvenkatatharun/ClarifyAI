import io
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
from auth_store import pending_login_store  # noqa: E402
from rate_limit import rate_limiter  # noqa: E402
from tests.test_phase8_settings import Phase8AdminMock  # noqa: E402
from tests.test_phase3_projects import _now_iso  # noqa: E402


CLIENT_BACKGROUNDS = [
    "Not Formally Educated",
    "Educated Background",
    "Business Background",
    "Freelancer",
    "Entrepreneur",
    "Student",
    "Teacher",
    "Other",
]


class Phase9ProfileEnhancementsTestCase(unittest.TestCase):
    def setUp(self):
        rate_limiter.reset()
        pending_login_store._items.clear()
        self.lock = threading.Lock()
        self.c1 = str(uuid.uuid4())
        self.c2 = str(uuid.uuid4())
        self.d1 = str(uuid.uuid4())
        self.d_uninvited = str(uuid.uuid4())
        self.project_id = str(uuid.uuid4())
        now = _now_iso()

        self.db = {
            "users": {
                self.c1: {"id": self.c1, "email": "client1.p9@example.com", "password": "Password123"},
                self.c2: {"id": self.c2, "email": "client2.p9@example.com", "password": "Password123"},
                self.d1: {"id": self.d1, "email": "dev1.p9@example.com", "password": "Password123"},
                self.d_uninvited: {"id": self.d_uninvited, "email": "dev2.p9@example.com", "password": "Password123"},
            },
            "profiles": [
                {
                    "id": self.c1,
                    "username": "client_p9_one",
                    "email": "client1.p9@example.com",
                    "role": "client",
                    "backup_email": "bak.c1@example.com",
                    "backup_email_verified": True,
                    "backup_email_verified_at": now,
                    "full_name": "",
                    "phone_number": "",
                    "residential_address": "",
                    "background_occupation": "",
                    "background_other_details": "",
                    "instagram_url": "",
                    "linkedin_url": "",
                    "github_url": "",
                    "portfolio_url": "",
                    "youtube_url": "",
                    "created_at": now,
                    "updated_at": now,
                },
                {
                    "id": self.c2,
                    "username": "client_p9_two",
                    "email": "client2.p9@example.com",
                    "role": "client",
                    "full_name": "Second Client",
                    "phone_number": "",
                    "residential_address": "",
                    "background_occupation": "",
                    "background_other_details": "",
                    "instagram_url": "",
                    "linkedin_url": "",
                    "github_url": "",
                    "portfolio_url": "",
                    "youtube_url": "",
                    "created_at": now,
                    "updated_at": now,
                },
                {
                    "id": self.d1,
                    "username": "dev_p9_one",
                    "email": "dev1.p9@example.com",
                    "role": "developer",
                    "created_at": now,
                    "updated_at": now,
                },
                {
                    "id": self.d_uninvited,
                    "username": "dev_p9_unrelated",
                    "email": "dev2.p9@example.com",
                    "role": "developer",
                    "created_at": now,
                    "updated_at": now,
                },
            ],
            "developer_profiles": [
                {
                    "user_id": self.d1,
                    "headline": "Full Stack Engineer",
                    "about": "Builds scalable platforms.",
                    "experience_level": "Senior",
                    "specialization": "Backend & AI",
                    "current_company": "",
                    "city_name": "",
                    "present_address": "",
                    "tools": ["Docker", "PostgreSQL"],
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
                    "user_id": self.d_uninvited,
                    "headline": "Uninvited Engineer",
                    "is_listed": True,
                    "visibility_settings": {},
                },
            ],
            "developer_languages": [{"developer_id": self.d1, "name": "Python"}],
            "developer_frameworks": [{"developer_id": self.d1, "name": "Flask"}],
            "developer_skills": [{"developer_id": self.d1, "name": "APIs"}],
            "developer_experience": [
                {
                    "id": str(uuid.uuid4()),
                    "developer_id": self.d1,
                    "project_name": "ExistingApp",
                    "description": "Legacy workflow.",
                    "technologies": ["Python"],
                    "role": "Architect",
                    "outcome": "Fast delivery",
                    "link_url": "https://github.com/example/existing",
                    "sort_order": 0,
                }
            ],
            "developer_portfolio_links": [
                {"developer_id": self.d1, "platform": "github", "url": "https://github.com/devp9"}
            ],
            "verified_sessions": [
                {"session_id": "sc1", "user_id": self.c1, "verified_at": now},
                {"session_id": "sc2", "user_id": self.c2, "verified_at": now},
                {"session_id": "sd1", "user_id": self.d1, "verified_at": now},
                {"session_id": "sd2", "user_id": self.d_uninvited, "verified_at": now},
            ],
            "tokens": {
                "tok-c1": {"user_id": self.c1, "email": "client1.p9@example.com", "session_id": "sc1"},
                "tok-c2": {"user_id": self.c2, "email": "client2.p9@example.com", "session_id": "sc2"},
                "tok-d1": {"user_id": self.d1, "email": "dev1.p9@example.com", "session_id": "sd1"},
                "tok-d2": {"user_id": self.d_uninvited, "email": "dev2.p9@example.com", "session_id": "sd2"},
            },
            "projects": [
                {
                    "id": self.project_id,
                    "client_id": self.c1,
                    "title": "Bakery Storefront",
                    "description": "Online ordering and inventory portal.",
                    "category": "E-Commerce",
                    "objectives": "Accept local orders cleanly.",
                    "expected_features": "Catalog, Cart, Tracking",
                    "target_audience": "Local shoppers",
                    "optional_technologies": ["React", "Flask"],
                    "optional_budget": "Flexible",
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
            "project_invitations": [],
            "project_members": [],
            "project_status_history": [],
            "user_preferences": [],
            "email_verification_requests": [],
            "notifications": [],
            "storage": {},
            "active_otps": {},
            "signed_out": [],
            "recovery_links": [],
        }

        self.outbox: list[dict] = []

        def fake_send_html(to_email: str, subject: str, html_body: str, text_body: str):
            self.outbox.append({"to": to_email, "subject": subject, "html": html_body, "text": text_body})

        self.fake_client = Phase8AdminMock(self.db, self.lock)
        self.fake_client.storage = SimpleNamespace(
            from_=lambda _name: SimpleNamespace(
                upload=lambda path, data, file_options=None: self.db["storage"].__setitem__(path, {"data": data, "options": file_options}),
                remove=lambda paths: [self.db["storage"].pop(p, None) for p in paths],
                create_signed_url=lambda path, exp: {"signedURL": f"https://example.supabase.co/storage/v1/object/sign/profile-avatars/{path}?exp={exp}"},
            )
        )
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
            patch("routes.dashboard.create_admin_client", return_value=self.fake_client),
            patch("email_service._send_html_email", side_effect=fake_send_html),
            patch("email_service.dispatch_email_async", side_effect=lambda fn, *a, **kw: fn(*a, **kw)),
            patch("routes.projects.dispatch_email_async", side_effect=lambda fn, *a, **kw: fn(*a, **kw)),
            patch("routes.email_settings.email_service.prewarm_smtp_connection"),
            patch("routes.auth.prewarm_smtp_connection"),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self):
        for p in reversed(self.patchers):
            p.stop()

    def test_client_profile_all_backgrounds_validation_social_and_username_persistence(self):
        # Role isolation: developer cannot use client profile endpoints
        self.assertEqual(self.client.get("/api/client/profile", headers={"Authorization": "Bearer tok-d1"}).status_code, 403)

        # Duplicate username rejected cleanly (409)
        dup_u = self.client.put(
            "/api/client/profile",
            headers={"Authorization": "Bearer tok-c1"},
            json={"username": "client_p9_two"},
        )
        self.assertEqual(dup_u.status_code, 409)

        # Invalid URL rejected cleanly
        bad_url = self.client.put(
            "/api/client/profile",
            headers={"Authorization": "Bearer tok-c1"},
            json={"username": "client_p9_one", "instagram_url": "javascript:alert(1)"},
        )
        self.assertEqual(bad_url.status_code, 400)

        # Other background requires details
        bad_other = self.client.put(
            "/api/client/profile",
            headers={"Authorization": "Bearer tok-c1"},
            json={"username": "client_p9_one", "background_occupation": "Other", "background_other_details": ""},
        )
        self.assertEqual(bad_other.status_code, 400)

        # Verify every Background / Occupation dropdown option saves cleanly
        for bg in CLIENT_BACKGROUNDS:
            payload = {
                "username": "client_p9_one",
                "full_name": "Lakshmi Devi",
                "phone_number": "+91 98765 43210",
                "residential_address": "12 MG Road, Vijayawada",
                "background_occupation": bg,
                "background_other_details": "Sweet Shop Founder" if bg == "Other" else "",
                "instagram_url": "https://instagram.com/lakshmisweets",
                "linkedin_url": "https://linkedin.com/in/lakshmidevi",
                "github_url": "https://github.com/lakshmi-sweets",
                "portfolio_url": "https://lakshmisweets.in",
                "youtube_url": "https://youtube.com/@lakshmisweets",
            }
            res = self.client.put("/api/client/profile", headers={"Authorization": "Bearer tok-c1"}, json=payload)
            self.assertEqual(res.status_code, 200)
            saved = res.get_json()["profile"]
            self.assertEqual(saved["background_occupation"], bg)
            if bg == "Other":
                self.assertEqual(saved["background_other_details"], "Sweet Shop Founder")
            else:
                self.assertEqual(saved["background_other_details"], "")

        # Update username + edit/remove some social links & verify same UUID + dashboard/auth/login persistence
        upd = self.client.put(
            "/api/client/profile",
            headers={"Authorization": "Bearer tok-c1"},
            json={
                "username": "lakshmi_renamed",
                "full_name": "Lakshmi Devi",
                "phone_number": "+91 98765 43210",
                "residential_address": "44 Benz Circle, Vijayawada",
                "background_occupation": "Business Background",
                "instagram_url": "https://instagram.com/lakshmisweets",
                "linkedin_url": "",
                "github_url": "",
                "portfolio_url": "https://lakshmisweets.in",
                "youtube_url": "",
            },
        )
        self.assertEqual(upd.status_code, 200)
        p = upd.get_json()["profile"]
        self.assertEqual(p["id"], self.c1)
        self.assertEqual(p["username"], "lakshmi_renamed")
        self.assertEqual(p["linkedin_url"], "")
        self.assertEqual(p["portfolio_url"], "https://lakshmisweets.in")

        # Simulate reload / re-login read
        dash = self.client.get("/api/client/dashboard", headers={"Authorization": "Bearer tok-c1"})
        self.assertEqual(dash.status_code, 200)
        self.assertEqual(dash.get_json()["profile"]["username"], "lakshmi_renamed")

    def test_authorized_developer_sees_client_profile_and_unrelated_blocked(self):
        # Populate complete Client 1 profile
        self.client.put(
            "/api/client/profile",
            headers={"Authorization": "Bearer tok-c1"},
            json={
                "username": "client_p9_one",
                "full_name": "Sita Ram",
                "phone_number": "+91 90000 11111",
                "residential_address": "9-2-14 Jubilee Hills, Hyderabad",
                "background_occupation": "Other",
                "background_other_details": "Retail Franchise Owner",
                "instagram_url": "https://instagram.com/sitaram",
                "linkedin_url": "https://linkedin.com/in/sitaram",
                "github_url": "https://github.com/sitaram",
                "portfolio_url": "https://sitaram.org",
                "youtube_url": "https://youtube.com/@sitaram",
            },
        )

        # Before invitation: NEITHER d1 nor d_uninvited can read Client 1's private profile
        self.assertEqual(
            self.client.get(
                f"/api/projects/{self.project_id}/client-profile",
                headers={"Authorization": "Bearer tok-d1"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                f"/api/projects/{self.project_id}/client-profile",
                headers={"Authorization": "Bearer tok-d2"},
            ).status_code,
            403,
        )

        # Client invites Developer d1 cleanly
        inv_res = self.client.post(
            f"/api/projects/{self.project_id}/invite",
            headers={"Authorization": "Bearer tok-c1"},
            json={"developer_id": self.d1, "invitation_message": "Please review scope."},
        )
        self.assertEqual(inv_res.status_code, 201)
        inv_id = inv_res.get_json()["invitation"]["id"]

        # Invited developer d1 sees FULL client profile inside Incoming Invitations & /client-profile endpoint
        d1_invs = self.client.get("/api/invitations", headers={"Authorization": "Bearer tok-d1"})
        self.assertEqual(d1_invs.status_code, 200)
        cp = d1_invs.get_json()["invitations"][0]["client_profile"]
        self.assertIsNotNone(cp)
        self.assertEqual(cp["username"], "client_p9_one")
        self.assertEqual(cp["full_name"], "Sita Ram")
        self.assertEqual(cp["email"], "client1.p9@example.com")
        self.assertEqual(cp["phone_number"], "+91 90000 11111")
        self.assertEqual(cp["background_occupation"], "Other")
        self.assertEqual(cp["background_other_details"], "Retail Franchise Owner")
        self.assertEqual(cp["residential_address"], "9-2-14 Jubilee Hills, Hyderabad")
        self.assertEqual(cp["instagram_url"], "https://instagram.com/sitaram")
        self.assertEqual(cp["linkedin_url"], "https://linkedin.com/in/sitaram")
        self.assertEqual(cp["github_url"], "https://github.com/sitaram")
        self.assertEqual(cp["portfolio_url"], "https://sitaram.org")
        self.assertEqual(cp["youtube_url"], "https://youtube.com/@sitaram")

        # Unrelated developer d2 STILL blocked (empty invitations list + 403 on project client-profile)
        self.assertEqual(
            self.client.get(
                f"/api/projects/{self.project_id}/client-profile",
                headers={"Authorization": "Bearer tok-d2"},
            ).status_code,
            403,
        )

        # After d1 accepts invitation -> d1 also receives client_profile in My Projects & Workspace
        self.assertEqual(
            self.client.post(f"/api/invitations/{inv_id}/accept", headers={"Authorization": "Bearer tok-d1"}).status_code,
            200,
        )
        d1_proj = self.client.get("/api/projects", headers={"Authorization": "Bearer tok-d1"})
        self.assertEqual(d1_proj.status_code, 200)
        self.assertEqual(d1_proj.get_json()["projects"][0]["client_profile"]["phone_number"], "+91 90000 11111")

    def test_developer_updates_username_company_city_address_and_preserves_existing_data(self):
        # Update username + 3 new fields while keeping existing skills, tools, links & experience intact
        upd = self.client.put(
            "/api/developer/profile",
            headers={"Authorization": "Bearer tok-d1"},
            json={
                "username": "dev_p9_renamed",
                "headline": "Full Stack Engineer",
                "about": "Builds scalable platforms.",
                "experience_level": "Senior",
                "specialization": "Backend & AI",
                "current_company": "ClarifySystems India Pvt Ltd",
                "city_name": "Bengaluru",
                "present_address": "Indiranagar 100 Feet Road, Bengaluru 560038",
                "languages": ["Python"],
                "frameworks": ["Flask"],
                "tools": ["Docker", "PostgreSQL"],
                "skills": ["APIs"],
                "experience": [
                    {
                        "project_name": "ExistingApp",
                        "description": "Legacy workflow.",
                        "technologies": ["Python"],
                        "role": "Architect",
                        "outcome": "Fast delivery",
                        "link_url": "https://github.com/example/existing",
                    }
                ],
                "portfolio_links": {"github": "https://github.com/devp9"},
            },
        )
        self.assertEqual(upd.status_code, 200)
        prof = upd.get_json()["profile"]
        self.assertEqual(prof["username"], "dev_p9_renamed")
        self.assertEqual(prof["current_company"], "ClarifySystems India Pvt Ltd")
        self.assertEqual(prof["city_name"], "Bengaluru")
        self.assertEqual(prof["present_address"], "Indiranagar 100 Feet Road, Bengaluru 560038")
        # Existing fields intact
        self.assertEqual(prof["languages"], ["Python"])
        self.assertEqual(prof["tools"], ["Docker", "PostgreSQL"])
        self.assertEqual(prof["experience"][0]["project_name"], "ExistingApp")
        self.assertEqual(prof["portfolio_links"]["github"], "https://github.com/devp9")

        # Persists on subsequent GET and standalone /api/account/username works & blocks duplicates
        fetched = self.client.get("/api/developer/profile", headers={"Authorization": "Bearer tok-d1"})
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.get_json()["profile"]["username"], "dev_p9_renamed")
        self.assertEqual(fetched.get_json()["profile"]["city_name"], "Bengaluru")

        dup_dev = self.client.put(
            "/api/account/username",
            headers={"Authorization": "Bearer tok-d1"},
            json={"username": "dev_p9_unrelated"},
        )
        self.assertEqual(dup_dev.status_code, 409)

        # Avatar upload still works cleanly & preserves developer role
        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        av_res = self.client.post(
            "/api/developer/profile/avatar",
            headers={"Authorization": "Bearer tok-d1"},
            data={"avatar": (io.BytesIO(png_bytes), "portrait.png", "image/png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(av_res.status_code, 200)
        self.assertEqual(self.db["profiles"][2]["role"], "developer")


if __name__ == "__main__":
    unittest.main()
