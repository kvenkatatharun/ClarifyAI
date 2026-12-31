from datetime import datetime, timedelta, timezone
import re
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
from tests.test_phase3_projects import FakePhase3Client, FakePhase3Query, _now_iso  # noqa: E402


class FakeFullAdmin:
    def __init__(self, db: dict, lock: threading.Lock):
        self._db = db
        self._lock = lock

    def update_user_by_id(self, uid: str, attrs: dict):
        with self._lock:
            user = self._db["users"].get(uid)
            if not user:
                raise AuthApiError("User not found", 404, None)
            if "email" in attrs:
                new_email = attrs["email"].strip().lower()
                for other_id, other in self._db["users"].items():
                    if other_id != uid and other["email"] == new_email:
                        raise AuthApiError("A user with this email address has already been registered", 422, None)
                user["email"] = new_email
            if "password" in attrs:
                user["password"] = attrs["password"]
            return SimpleNamespace(user=SimpleNamespace(id=uid, email=user["email"]))

    def generate_link(self, params: dict):
        with self._lock:
            email = params["email"].lower()
            user = next((u for u in self._db["users"].values() if u["email"] == email), None)
            if not user:
                raise AuthApiError("User with this email not found", 404, None)
            otp = f"91{len(self._db['active_otps']) + 1024}"
            self._db["active_otps"][email] = otp
            return SimpleNamespace(
                properties=SimpleNamespace(
                    email_otp=otp,
                    action_link="https://example.supabase.co/auth/v1/verify?type=magiclink",
                )
            )

    def sign_out(self, jwt: str, scope: str = "global"):
        with self._lock:
            self._db["signed_out"].append((jwt, scope))


class FakeFullAuth:
    def __init__(self, db: dict, lock: threading.Lock):
        self._db = db
        self._lock = lock
        self.admin = FakeFullAdmin(db, lock)

    def sign_in_with_password(self, creds: dict):
        with self._lock:
            email = creds["email"].strip().lower()
            password = creds["password"]
            user = next((u for u in self._db["users"].values() if u["email"] == email), None)
            if not user or user["password"] != password:
                raise AuthApiError("Invalid login credentials", 400, None)
            tok = f"pwd-only-{user['id']}-{uuid.uuid4().hex[:6]}"
            self._db["tokens"][tok] = {
                "user_id": user["id"],
                "email": user["email"],
                "session_id": f"pwd-sess-{uuid.uuid4().hex[:6]}",
            }
            return SimpleNamespace(
                user=SimpleNamespace(id=user["id"], email=user["email"]),
                session=SimpleNamespace(access_token=tok),
            )

    def verify_otp(self, params: dict):
        with self._lock:
            email = params["email"].lower()
            token = params["token"]
            expected = self._db["active_otps"].get(email)
            if not expected or expected != token:
                raise AuthApiError("Token has expired or is invalid", 401, None)
            del self._db["active_otps"][email]
            user = next(u for u in self._db["users"].values() if u["email"] == email)
            seq = self._db["seq"] = self._db.get("seq", 0) + 1
            sid = f"login-sess-{seq}"
            jwt = f"login-jwt-{seq}"
            self._db["tokens"][jwt] = {
                "user_id": user["id"],
                "email": user["email"],
                "session_id": sid,
            }
            return SimpleNamespace(
                user=SimpleNamespace(id=user["id"], email=user["email"]),
                session=SimpleNamespace(
                    access_token=jwt,
                    refresh_token=f"ref-{seq}",
                    expires_at=9999999999,
                    expires_in=3600,
                    token_type="bearer",
                ),
            )

    def get_user(self, jwt: str | None = None):
        entry = self._db["tokens"].get(jwt or "")
        if not entry:
            raise AuthApiError("Invalid JWT", 401, None)
        return SimpleNamespace(user=SimpleNamespace(id=entry["user_id"], email=entry["email"]))

    def get_claims(self, jwt: str | None = None):
        entry = self._db["tokens"].get(jwt or "")
        if not entry:
            raise AuthApiError("Invalid JWT", 401, None)
        return {"claims": {"sub": entry["user_id"], "session_id": entry["session_id"]}}


class FakeEmailQuery(FakePhase3Query):
    def upsert(self, payload, on_conflict=None, **_kwargs):
        self._op = "upsert"
        self._payload = payload
        self._on_conflict = on_conflict
        return self

    def execute(self):
        if self._op == "upsert":
            with self._lock:
                rows = self._db.setdefault(self._table, [])
                item = dict(self._payload)
                key_col = getattr(self, "_on_conflict", None) or (
                    "session_id" if self._table == "verified_sessions" else "user_id" if self._table in {"user_preferences", "developer_profiles"} else "id"
                )
                rows[:] = [r for r in rows if r.get(key_col) != item.get(key_col)]
                rows.append(item)
                return SimpleNamespace(data=[dict(item)])
        return super().execute()


class FakeEmailPhaseClient(FakePhase3Client):
    def __init__(self, db: dict, lock: threading.Lock):
        super().__init__(db, lock)
        self.auth = FakeFullAuth(db, lock)

    def table(self, name: str):
        return FakeEmailQuery(self._db, self._lock, name)


def _extract_6digit_otp(text_body: str) -> str:
    match = re.search(r"\b(\d{6})\b", text_body)
    if not match:
        raise AssertionError(f"Could not find 6-digit OTP in email text: {text_body}")
    return match.group(1)


class EmailSettingsAndRecoveryTestCase(unittest.TestCase):
    def setUp(self):
        rate_limiter.reset()
        pending_login_store._items.clear()
        self.lock = threading.Lock()
        self.c1 = str(uuid.uuid4())
        self.d1 = str(uuid.uuid4())
        self.project_id = str(uuid.uuid4())
        now = _now_iso()

        self.db = {
            "users": {
                self.c1: {"id": self.c1, "email": "client1@example.com", "password": "Password123"},
                self.d1: {"id": self.d1, "email": "dev1@example.com", "password": "Password123"},
            },
            "profiles": [
                {
                    "id": self.c1,
                    "username": "client_one",
                    "email": "client1@example.com",
                    "role": "client",
                    "backup_email": None,
                    "backup_email_verified": False,
                    "backup_email_verified_at": None,
                    "created_at": now,
                    "updated_at": now,
                },
                {
                    "id": self.d1,
                    "username": "dev_one",
                    "email": "dev1@example.com",
                    "role": "developer",
                    "backup_email": None,
                    "backup_email_verified": False,
                    "backup_email_verified_at": None,
                    "created_at": now,
                    "updated_at": now,
                },
            ],
            "verified_sessions": [
                {"session_id": "sess-c1", "user_id": self.c1, "verified_at": now},
                {"session_id": "sess-d1", "user_id": self.d1, "verified_at": now},
            ],
            "tokens": {
                "tok-c1": {"user_id": self.c1, "email": "client1@example.com", "session_id": "sess-c1"},
                "tok-d1": {"user_id": self.d1, "email": "dev1@example.com", "session_id": "sess-d1"},
            },
            "projects": [
                {
                    "id": self.project_id,
                    "client_id": self.c1,
                    "title": "Sweet Shop Platform",
                    "description": "Online catalog and cash delivery.",
                    "category": "E-Commerce",
                    "objectives": "",
                    "expected_features": "",
                    "target_audience": "",
                    "optional_technologies": [],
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
            "email_verification_requests": [],
            "active_otps": {},
            "signed_out": [],
        }

        self.outbox: list[dict] = []

        def fake_send_html(to_email: str, subject: str, html_body: str, text_body: str):
            self.outbox.append(
                {"to": to_email, "subject": subject, "html": html_body, "text": text_body}
            )

        self.fake_client = FakeEmailPhaseClient(self.db, self.lock)
        self.app = create_app()
        self.client = self.app.test_client()

        self.patchers = [
            patch("routes.auth.create_admin_client", return_value=self.fake_client),
            patch("routes.auth.create_public_client", return_value=self.fake_client),
            patch("routes.email_settings.create_admin_client", return_value=self.fake_client),
            patch("routes.email_settings.create_public_client", return_value=self.fake_client),
            patch("routes.projects.create_admin_client", return_value=self.fake_client),
            patch("routes.workspace.create_admin_client", return_value=self.fake_client),
            patch("routes.dashboard.create_admin_client", return_value=self.fake_client),
            patch("email_service._send_html_email", side_effect=fake_send_html),
            patch("email_service.dispatch_email_async", side_effect=lambda fn, *a, **kw: fn(*a, **kw)),
            patch("routes.email_settings.email_service.dispatch_email_async", side_effect=lambda fn, *a, **kw: fn(*a, **kw)),
            patch("routes.auth.dispatch_email_async", side_effect=lambda fn, *a, **kw: fn(*a, **kw)),
            patch("routes.workspace.dispatch_email_async", side_effect=lambda fn, *a, **kw: fn(*a, **kw)),
            patch("routes.email_settings.email_service.prewarm_smtp_connection"),
            patch("routes.auth.prewarm_smtp_connection"),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self):
        for p in reversed(self.patchers):
            p.stop()

    def test_dashboards_isolated_and_validation_rules(self):
        # Unauthenticated blocked
        self.assertEqual(self.client.get("/api/account/email-settings").status_code, 401)

        # Client & Developer load independently
        c_res = self.client.get("/api/account/email-settings", headers={"Authorization": "Bearer tok-c1"})
        d_res = self.client.get("/api/account/email-settings", headers={"Authorization": "Bearer tok-d1"})
        self.assertEqual(c_res.status_code, 200)
        self.assertEqual(d_res.status_code, 200)
        self.assertEqual(c_res.get_json()["primary_email"], "client1@example.com")
        self.assertEqual(d_res.get_json()["primary_email"], "dev1@example.com")
        self.assertEqual(c_res.get_json()["verification_status"], "NOT_ADDED")

        # Invalid format rejected
        bad_fmt = self.client.post(
            "/api/account/email-settings/primary/initiate",
            headers={"Authorization": "Bearer tok-c1"},
            json={"new_email": "not-an-email", "current_password": "Password123"},
        )
        self.assertEqual(bad_fmt.status_code, 400)

        # Wrong password rejected without sending OTP or altering email
        bad_pw = self.client.post(
            "/api/account/email-settings/primary/initiate",
            headers={"Authorization": "Bearer tok-c1"},
            json={"new_email": "client1.new@example.com", "current_password": "WrongPassword9"},
        )
        self.assertEqual(bad_pw.status_code, 401)
        self.assertEqual(len(self.outbox), 0)

        # Already registered email (dev1) rejected cleanly with 409
        dup_reg = self.client.post(
            "/api/account/email-settings/primary/initiate",
            headers={"Authorization": "Bearer tok-c1"},
            json={"new_email": "dev1@example.com", "current_password": "Password123"},
        )
        self.assertEqual(dup_reg.status_code, 409)
        self.assertEqual(self.db["profiles"][0]["email"], "client1@example.com")

        # Developer starts valid primary email change
        init_d = self.client.post(
            "/api/account/email-settings/primary/initiate",
            headers={"Authorization": "Bearer tok-d1"},
            json={"new_email": "dev1.updated@example.com", "current_password": "Password123"},
        )
        self.assertEqual(init_d.status_code, 200)
        req_id_d = init_d.get_json()["request_id"]
        dev_otp_mail = next(m for m in self.outbox if m["to"] == "dev1.updated@example.com")
        otp_d = _extract_6digit_otp(dev_otp_mail["text"])

        # Cross-user isolation: Client c1 MUST NOT verify or hijack Developer d1's request_id
        hijack = self.client.post(
            "/api/account/email-settings/primary/verify",
            headers={"Authorization": "Bearer tok-c1"},
            json={"request_id": req_id_d, "otp": otp_d},
        )
        self.assertEqual(hijack.status_code, 404)
        self.assertEqual(self.db["profiles"][1]["email"], "dev1@example.com")

    def test_change_primary_email_wrong_expired_otp_and_future_flow(self):
        # Add & verify a backup email first to confirm primary change retains it
        bak_init = self.client.post(
            "/api/account/email-settings/backup/initiate",
            headers={"Authorization": "Bearer tok-c1"},
            json={"backup_email": "client1.bak@example.com", "current_password": "Password123"},
        )
        self.assertEqual(bak_init.status_code, 200)
        bak_req_id = bak_init.get_json()["request_id"]
        bak_otp_mail = next(
            m for m in self.outbox if m["to"] == "client1.bak@example.com" and "verification code" in m["text"].lower()
        )
        bak_verify = self.client.post(
            "/api/account/email-settings/backup/verify",
            headers={"Authorization": "Bearer tok-c1"},
            json={"request_id": bak_req_id, "otp": _extract_6digit_otp(bak_otp_mail["text"])},
        )
        self.assertEqual(bak_verify.status_code, 200)
        self.assertEqual(bak_verify.get_json()["settings"]["verification_status"], "VERIFIED")
        self.outbox.clear()

        # Initiate primary change to new email
        init_res = self.client.post(
            "/api/account/email-settings/primary/initiate",
            headers={"Authorization": "Bearer tok-c1"},
            json={"new_email": "client1.new@example.com", "current_password": "Password123"},
        )
        self.assertEqual(init_res.status_code, 200)
        req_id = init_res.get_json()["request_id"]

        # Verify initiated notification went to OLD email and OTP went to NEW email
        recipients = {m["to"] for m in self.outbox}
        self.assertIn("client1@example.com", recipients)
        self.assertIn("client1.new@example.com", recipients)
        otp_mail = next(m for m in self.outbox if m["to"] == "client1.new@example.com")
        valid_otp = _extract_6digit_otp(otp_mail["text"])

        # Wrong OTP decrements remaining attempts & refuses update
        wrong_otp = "000000" if valid_otp != "000000" else "111111"
        wrong_res = self.client.post(
            "/api/account/email-settings/primary/verify",
            headers={"Authorization": "Bearer tok-c1"},
            json={"request_id": req_id, "otp": wrong_otp},
        )
        self.assertEqual(wrong_res.status_code, 401)
        self.assertEqual(wrong_res.get_json()["remaining_attempts"], 4)
        self.assertEqual(self.db["users"][self.c1]["email"], "client1@example.com")

        # Expired OTP rejection test on a separate expired request row
        past_iso = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        self.db["email_verification_requests"][-1]["expires_at"] = past_iso
        exp_res = self.client.post(
            "/api/account/email-settings/primary/verify",
            headers={"Authorization": "Bearer tok-c1"},
            json={"request_id": req_id, "otp": valid_otp},
        )
        self.assertEqual(exp_res.status_code, 400)
        self.assertEqual(exp_res.get_json()["code"], "OTP_EXPIRED")

        # Start fresh request & verify valid OTP
        self.outbox.clear()
        init_res2 = self.client.post(
            "/api/account/email-settings/primary/initiate",
            headers={"Authorization": "Bearer tok-c1"},
            json={"new_email": "client1.new@example.com", "current_password": "Password123"},
        )
        self.assertEqual(init_res2.status_code, 200)
        req_id2 = init_res2.get_json()["request_id"]
        valid_otp2 = _extract_6digit_otp(
            next(m for m in self.outbox if m["to"] == "client1.new@example.com")["text"]
        )
        self.outbox.clear()

        ok_res = self.client.post(
            "/api/account/email-settings/primary/verify",
            headers={"Authorization": "Bearer tok-c1"},
            json={"request_id": req_id2, "otp": valid_otp2},
        )
        self.assertEqual(ok_res.status_code, 200)
        ok_data = ok_res.get_json()
        self.assertEqual(ok_data["primary_email"], "client1.new@example.com")
        self.assertEqual(ok_data["settings"]["backup_email"], "client1.bak@example.com")
        self.assertEqual(ok_data["settings"]["verification_status"], "VERIFIED")

        # Replay of consumed OTP request rejected
        replay = self.client.post(
            "/api/account/email-settings/primary/verify",
            headers={"Authorization": "Bearer tok-c1"},
            json={"request_id": req_id2, "otp": valid_otp2},
        )
        self.assertEqual(replay.status_code, 400)

        # Supabase Auth, PostgreSQL profile, UUID, and existing project relationships remain synced & intact
        self.assertEqual(self.db["users"][self.c1]["email"], "client1.new@example.com")
        prof = next(p for p in self.db["profiles"] if p["id"] == self.c1)
        self.assertEqual(prof["email"], "client1.new@example.com")
        self.assertEqual(self.db["projects"][0]["client_id"], self.c1)
        self.assertEqual(self.db["project_members"][0]["client_id"], self.c1)

        # Confirmation alerts dispatched to BOTH old & new primary emails
        changed_tos = [m["to"] for m in self.outbox]
        self.assertIn("client1.new@example.com", changed_tos)
        self.assertIn("client1@example.com", changed_tos)

        # Old email can NO LONGER log in
        old_login = self.client.post(
            "/api/auth/login",
            json={"role": "client", "email": "client1@example.com", "password": "Password123"},
        )
        self.assertEqual(old_login.status_code, 401)

        # New primary email login succeeds & sends OTP + login alert ONLY to new primary email
        self.outbox.clear()
        new_login = self.client.post(
            "/api/auth/login",
            json={"role": "client", "email": "client1.new@example.com", "password": "Password123"},
        )
        self.assertEqual(new_login.status_code, 200)
        pending_tok = new_login.get_json()["pending_login_token"]
        self.assertEqual(self.outbox[-1]["to"], "client1.new@example.com")

        login_otp = self.db["active_otps"]["client1.new@example.com"]
        self.outbox.clear()
        verify_login = self.client.post(
            "/api/auth/verify-otp",
            json={"pending_login_token": pending_tok, "otp": login_otp},
        )
        self.assertEqual(verify_login.status_code, 200)
        self.assertEqual(self.outbox[-1]["to"], "client1.new@example.com")

        # Workspace notifications from developer also route to updated primary email
        self.outbox.clear()
        msg_res = self.client.post(
            f"/api/projects/{self.project_id}/messages",
            headers={"Authorization": "Bearer tok-d1"},
            json={"body": "Checking project delivery milestones"},
        )
        self.assertEqual(msg_res.status_code, 201)
        self.assertTrue(any(m["to"] == "client1.new@example.com" for m in self.outbox))

    def test_backup_email_rules_and_unverified_recovery_blocked_neutrally(self):
        # Backup email == primary email blocked
        same_bak = self.client.post(
            "/api/account/email-settings/backup/initiate",
            headers={"Authorization": "Bearer tok-d1"},
            json={"backup_email": "dev1@example.com", "current_password": "Password123"},
        )
        self.assertEqual(same_bak.status_code, 400)

        # Add unverified backup email on Developer (do not verify OTP yet)
        pend_bak = self.client.post(
            "/api/account/email-settings/backup/initiate",
            headers={"Authorization": "Bearer tok-d1"},
            json={"backup_email": "dev1.pending@example.com", "current_password": "Password123"},
        )
        self.assertEqual(pend_bak.status_code, 200)
        self.assertEqual(pend_bak.get_json()["settings"]["verification_status"], "VERIFICATION_PENDING")
        # Primary email untouched
        self.assertEqual(self.db["profiles"][1]["email"], "dev1@example.com")
        self.outbox.clear()

        # Attempt recovery with UNVERIFIED backup email & NON-EXISTENT email -> identical neutral 200 & NO email sent
        r_unv = self.client.post(
            "/api/account/recovery/initiate",
            json={"backup_email": "dev1.pending@example.com"},
        )
        r_unk = self.client.post(
            "/api/account/recovery/initiate",
            json={"backup_email": "doesnotexist@example.com"},
        )
        self.assertEqual(r_unv.status_code, 200)
        self.assertEqual(r_unk.status_code, 200)
        self.assertEqual(r_unv.get_json()["message"], r_unk.get_json()["message"])
        self.assertEqual(set(r_unv.get_json().keys()), set(r_unk.get_json().keys()))
        self.assertEqual(len(self.outbox), 0)

        # Attempting OTP check on decoy recovery challenge rejects identically without leaking existence
        verify_unv = self.client.post(
            "/api/account/recovery/verify-backup-otp",
            json={"recovery_token": r_unv.get_json()["recovery_token"], "otp": "123456"},
        )
        self.assertEqual(verify_unv.status_code, 401)

    def test_full_account_recovery_workflow_and_session_invalidation(self):
        # 1. Verify backup email for Client
        bak_init = self.client.post(
            "/api/account/email-settings/backup/initiate",
            headers={"Authorization": "Bearer tok-c1"},
            json={"backup_email": "client1.backup@example.com", "current_password": "Password123"},
        )
        self.assertEqual(bak_init.status_code, 200)
        bak_otp = _extract_6digit_otp(
            next(m for m in self.outbox if m["to"] == "client1.backup@example.com")["text"]
        )
        self.assertEqual(
            self.client.post(
                "/api/account/email-settings/backup/verify",
                headers={"Authorization": "Bearer tok-c1"},
                json={"request_id": bak_init.get_json()["request_id"], "otp": bak_otp},
            ).status_code,
            200,
        )
        self.outbox.clear()

        # 2. Initiate recovery using verified backup email
        rec_init = self.client.post(
            "/api/account/recovery/initiate",
            json={"backup_email": "client1.backup@example.com"},
        )
        self.assertEqual(rec_init.status_code, 200)
        rec_token = rec_init.get_json()["recovery_token"]

        rec_otp_mail = next(m for m in self.outbox if m["to"] == "client1.backup@example.com")
        rec_otp = _extract_6digit_otp(rec_otp_mail["text"])
        # Old primary also receives initiated alert
        self.assertTrue(any(m["to"] == "client1@example.com" for m in self.outbox))

        # 3. Verify backup recovery OTP -> receives single-use grant token (not logged in)
        v_rec = self.client.post(
            "/api/account/recovery/verify-backup-otp",
            json={"recovery_token": rec_token, "otp": rec_otp},
        )
        self.assertEqual(v_rec.status_code, 200)
        grant_token = v_rec.get_json()["recovery_grant_token"]
        # Primary email STILL unchanged until new primary email verified
        self.assertEqual(self.db["users"][self.c1]["email"], "client1@example.com")

        # Cannot set new primary email == backup email or == another user's email
        self.assertEqual(
            self.client.post(
                "/api/account/recovery/new-email/initiate",
                json={"recovery_grant_token": grant_token, "new_email": "client1.backup@example.com"},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/account/recovery/new-email/initiate",
                json={"recovery_grant_token": grant_token, "new_email": "dev1@example.com"},
            ).status_code,
            409,
        )

        # 4. Initiate new primary email OTP
        self.outbox.clear()
        new_init = self.client.post(
            "/api/account/recovery/new-email/initiate",
            json={"recovery_grant_token": grant_token, "new_email": "client1.recovered@example.com"},
        )
        self.assertEqual(new_init.status_code, 200)
        new_token = new_init.get_json()["new_email_token"]
        new_otp = _extract_6digit_otp(
            next(m for m in self.outbox if m["to"] == "client1.recovered@example.com")["text"]
        )
        self.outbox.clear()

        # 5. Complete recovery
        done = self.client.post(
            "/api/account/recovery/new-email/verify",
            json={
                "recovery_grant_token": grant_token,
                "new_email_token": new_token,
                "otp": new_otp,
            },
        )
        self.assertEqual(done.status_code, 200)
        self.assertEqual(done.get_json()["recovered_email"], "client1.recovered@example.com")

        # UUID, backup email, projects & project_members intact
        self.assertEqual(self.db["users"][self.c1]["email"], "client1.recovered@example.com")
        prof = next(p for p in self.db["profiles"] if p["id"] == self.c1)
        self.assertEqual(prof["email"], "client1.recovered@example.com")
        self.assertEqual(prof["backup_email"], "client1.backup@example.com")
        self.assertTrue(prof["backup_email_verified"])
        self.assertEqual(self.db["projects"][0]["client_id"], self.c1)

        # All previous verified sessions for recovered user are invalidated
        old_dash = self.client.get("/api/client/dashboard", headers={"Authorization": "Bearer tok-c1"})
        self.assertEqual(old_dash.status_code, 401)

        # Notifications sent to new primary email, backup email, and old primary email
        tos = {m["to"] for m in self.outbox}
        self.assertIn("client1.recovered@example.com", tos)
        self.assertIn("client1.backup@example.com", tos)
        self.assertIn("client1@example.com", tos)

        # Grant token cannot be replayed
        self.assertEqual(
            self.client.post(
                "/api/account/recovery/new-email/initiate",
                json={"recovery_grant_token": grant_token, "new_email": "another@example.com"},
            ).status_code,
            400,
        )

        # Finally verify removal of backup email requires password & updates status to NOT_ADDED
        # First re-establish a verified session token simulating post-recovery login
        login_res = self.client.post(
            "/api/auth/login",
            json={"role": "client", "email": "client1.recovered@example.com", "password": "Password123"},
        )
        self.assertEqual(login_res.status_code, 200)
        otp_code = self.db["active_otps"]["client1.recovered@example.com"]
        v_res = self.client.post(
            "/api/auth/verify-otp",
            json={"pending_login_token": login_res.get_json()["pending_login_token"], "otp": otp_code},
        )
        self.assertEqual(v_res.status_code, 200)
        new_jwt = v_res.get_json()["session"]["access_token"]

        rem_fail = self.client.post(
            "/api/account/email-settings/backup/remove",
            headers={"Authorization": f"Bearer {new_jwt}"},
            json={"current_password": "wrong"},
        )
        self.assertEqual(rem_fail.status_code, 401)

        rem_ok = self.client.post(
            "/api/account/email-settings/backup/remove",
            headers={"Authorization": f"Bearer {new_jwt}"},
            json={"current_password": "Password123"},
        )
        self.assertEqual(rem_ok.status_code, 200)
        self.assertEqual(rem_ok.get_json()["settings"]["verification_status"], "NOT_ADDED")
        self.assertIsNone(rem_ok.get_json()["settings"]["backup_email"])


if __name__ == "__main__":
    unittest.main()
