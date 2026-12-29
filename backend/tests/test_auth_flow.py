import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from supabase_auth.errors import AuthApiError  # noqa: E402
from app import create_app  # noqa: E402
from auth_store import pending_login_store  # noqa: E402
from config import Config  # noqa: E402
from email_service import (  # noqa: E402
    EmailSendError,
    send_login_notification_email,
    send_otp_email,
    send_password_reset_email,
    send_welcome_email,
)
from rate_limit import rate_limiter  # noqa: E402


class FakeQuery:
    def __init__(self, db: dict, table_name: str):
        self._db = db
        self._table = table_name
        self._op = "select"
        self._filters: list[tuple[str, str, object]] = []
        self._payload = None
        self._limit = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def upsert(self, payload):
        self._op = "upsert"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def ilike(self, col, val):
        self._filters.append(("ilike", col, val))
        return self

    def limit(self, n):
        self._limit = n
        return self

    def _matches(self, row: dict) -> bool:
        for op, col, val in self._filters:
            rv = row.get(col)
            if op == "eq" and rv != val:
                return False
            if op == "ilike" and (rv is None or str(rv).lower() != str(val).lower()):
                return False
        return True

    def execute(self):
        rows = self._db.setdefault(self._table, [])
        if self._op == "select":
            matched = [dict(r) for r in rows if self._matches(r)]
            if self._limit is not None:
                matched = matched[: self._limit]
            return SimpleNamespace(data=matched)

        if self._op == "insert":
            if self._table == "profiles" and self._db.get("fail_profile_insert"):
                raise RuntimeError("Simulated DB error saving profile")
            item = dict(self._payload)
            item.setdefault("created_at", "2026-12-29T06:30:00Z")
            rows.append(item)
            return SimpleNamespace(data=[item])

        if self._op == "upsert":
            item = dict(self._payload)
            key_col = "session_id" if self._table == "verified_sessions" else "id"
            rows[:] = [r for r in rows if r.get(key_col) != item.get(key_col)]
            rows.append(item)
            return SimpleNamespace(data=[item])

        if self._op == "delete":
            remaining = [r for r in rows if not self._matches(r)]
            removed = [r for r in rows if self._matches(r)]
            rows[:] = remaining
            return SimpleNamespace(data=removed)

        return SimpleNamespace(data=[])


class FakeSupabaseClient:
    def __init__(self, db: dict):
        self._db = db
        self.auth = FakeAuth(db)

    def table(self, name: str):
        return FakeQuery(self._db, name)


class FakeAdminAPI:
    def __init__(self, db: dict):
        self._db = db

    def create_user(self, attrs: dict):
        email = attrs["email"].lower()
        for user in self._db["users"].values():
            if user["email"] == email:
                raise AuthApiError("User already registered", 422, None)
        uid = f"user-{len(self._db['users']) + 1}"
        self._db["users"][uid] = {
            "id": uid,
            "email": email,
            "password": attrs["password"],
            "email_confirm": attrs.get("email_confirm", False),
            "user_metadata": attrs.get("user_metadata", {}),
        }
        return SimpleNamespace(
            user=SimpleNamespace(
                id=uid,
                email=email,
                user_metadata=attrs.get("user_metadata", {}),
            )
        )

    def delete_user(self, uid: str, should_soft_delete: bool = False):
        self._db["users"].pop(uid, None)
        self._db["deleted_users"].append(uid)

    def generate_link(self, params: dict):
        email = params["email"].lower()
        link_type = params["type"]
        user = next((u for u in self._db["users"].values() if u["email"] == email), None)
        if not user:
            raise AuthApiError("User with this email not found", 404, None)
        if link_type == "magiclink":
            otp = self._db.get("next_otp", "84920173")
            self._db["active_otps"][email] = otp
            return SimpleNamespace(
                properties=SimpleNamespace(
                    email_otp=otp,
                    action_link="https://example.supabase.co/auth/v1/verify?type=magiclink",
                )
            )
        if link_type == "recovery":
            redirect_to = params.get("options", {}).get("redirect_to", "")
            token = f"recovery-jwt-{user['id']}"
            self._db["tokens"][token] = {
                "user": user,
                "claims": {
                    "sub": user["id"],
                    "session_id": f"rec-sess-{user['id']}",
                    "amr": [{"method": "recovery"}],
                },
            }
            return SimpleNamespace(
                properties=SimpleNamespace(
                    action_link=f"https://example.supabase.co/auth/v1/verify?type=recovery&redirect_to={redirect_to}",
                    email_otp="00000000",
                )
            )
        raise ValueError("Unsupported link type")

    def update_user_by_id(self, uid: str, attrs: dict):
        user = self._db["users"].get(uid)
        if not user:
            raise AuthApiError("User not found", 404, None)
        if "password" in attrs:
            user["password"] = attrs["password"]
        return SimpleNamespace(user=SimpleNamespace(id=uid, email=user["email"]))

    def sign_out(self, jwt: str, scope: str = "global"):
        self._db["signed_out_tokens"].append((jwt, scope))


class FakeAuth:
    def __init__(self, db: dict):
        self._db = db
        self.admin = FakeAdminAPI(db)

    def sign_in_with_password(self, creds: dict):
        email = creds["email"].lower()
        password = creds["password"]
        user = next((u for u in self._db["users"].values() if u["email"] == email), None)
        if not user or user["password"] != password:
            raise AuthApiError("Invalid login credentials", 400, None)
        token = f"pwd-only-jwt-{user['id']}"
        self._db["tokens"][token] = {
            "user": user,
            "claims": {
                "sub": user["id"],
                "session_id": f"pwd-sess-{user['id']}",
                "amr": [{"method": "password"}],
            },
        }
        return SimpleNamespace(
            user=SimpleNamespace(
                id=user["id"],
                email=user["email"],
                user_metadata=user["user_metadata"],
            ),
            session=SimpleNamespace(access_token=token),
        )

    def verify_otp(self, params: dict):
        otp_type = params.get("type")
        if otp_type == "email":
            email = params["email"].lower()
            token = params["token"]
            expected = self._db["active_otps"].get(email)
            if not expected or expected != token:
                raise AuthApiError("Token has expired or is invalid", 401, None)
            del self._db["active_otps"][email]
            user = next(u for u in self._db["users"].values() if u["email"] == email)
            seq = self._db["session_seq"] = self._db.get("session_seq", 0) + 1
            sid = f"otp-sess-{seq}"
            jwt_token = f"verified-jwt-{seq}"
            self._db["tokens"][jwt_token] = {
                "user": user,
                "claims": {
                    "sub": user["id"],
                    "session_id": sid,
                    "amr": [{"method": "otp"}],
                },
            }
            return SimpleNamespace(
                user=SimpleNamespace(id=user["id"], email=user["email"]),
                session=SimpleNamespace(
                    access_token=jwt_token,
                    refresh_token=f"refresh-{seq}",
                    expires_at=9999999999,
                    expires_in=3600,
                    token_type="bearer",
                ),
            )
        raise AuthApiError("Unsupported verify type", 400, None)

    def get_user(self, jwt: str | None = None):
        entry = self._db["tokens"].get(jwt or "")
        if not entry:
            raise AuthApiError("Invalid JWT", 401, None)
        u = entry["user"]
        return SimpleNamespace(user=SimpleNamespace(id=u["id"], email=u["email"]))

    def get_claims(self, jwt: str | None = None):
        entry = self._db["tokens"].get(jwt or "")
        if not entry:
            raise AuthApiError("Invalid JWT", 401, None)
        return SimpleNamespace(claims=entry["claims"])


class AuthFlowTestCase(unittest.TestCase):
    def setUp(self):
        rate_limiter.reset()
        pending_login_store._items.clear()
        self.db = {
            "users": {},
            "profiles": [],
            "verified_sessions": [],
            "active_otps": {},
            "tokens": {},
            "deleted_users": [],
            "signed_out_tokens": [],
            "next_otp": "84920173",
        }
        self.app = create_app()
        self.client = self.app.test_client()

        self.patchers = [
            patch.object(Config, "SUPABASE_URL", "https://example.supabase.co"),
            patch.object(Config, "SUPABASE_PUBLISHABLE_KEY", "pub_key"),
            patch.object(Config, "SUPABASE_SERVICE_ROLE_KEY", "srv_key"),
            patch.object(Config, "GMAIL_EMAIL", "sender@example.com"),
            patch.object(Config, "GMAIL_APP_PASSWORD", "app_password"),
            patch.object(Config, "OTP_EXPIRY_SECONDS", 300),
            patch.object(Config, "OTP_MAX_ATTEMPTS", 3),
            patch.object(Config, "OTP_RESEND_COOLDOWN_SECONDS", 30),
            patch("routes.auth.create_admin_client", side_effect=lambda: FakeSupabaseClient(self.db)),
            patch("routes.auth.create_public_client", side_effect=lambda: FakeSupabaseClient(self.db)),
            patch("routes.auth.extract_claims_safely", side_effect=lambda cli, jwt: cli.auth.get_claims(jwt).claims),
            patch("routes.auth.extract_session_id", side_effect=lambda cli, jwt: cli.auth.get_claims(jwt).claims.get("session_id")),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self):
        for p in reversed(self.patchers):
            p.stop()

    def _register_sample(
        self,
        username="alice_client",
        email="alice@example.com",
        password="Password123",
        role="client",
    ):
        with patch("routes.auth.send_welcome_email") as welcome_mock:
            resp = self.client.post(
                "/api/auth/register",
                json={
                    "username": username,
                    "email": email,
                    "password": password,
                    "confirm_password": password,
                    "role": role,
                },
            )
            return resp, welcome_mock

    def _login_and_verify(self, email, password, role):
        with patch("routes.auth.send_otp_email"):
            login_resp = self.client.post(
                "/api/auth/login",
                json={"email": email, "password": password, "role": role},
            )
        self.assertEqual(login_resp.status_code, 200)
        pending = login_resp.get_json()["pending_login_token"]
        with patch("routes.auth.send_login_notification_email"):
            verify_resp = self.client.post(
                "/api/auth/verify-otp",
                json={"pending_login_token": pending, "otp": self.db["next_otp"]},
            )
        self.assertEqual(verify_resp.status_code, 200)
        return verify_resp.get_json()

    def test_register_roles_duplicates_and_rollback(self):
        # Missing or invalid role rejected
        bad_role = self.client.post(
            "/api/auth/register",
            json={
                "username": "no_role",
                "email": "norole@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
                "role": "admin",
            },
        )
        self.assertEqual(bad_role.status_code, 400)

        # Client registration (no role stored in user_metadata)
        resp_c, welcome_c = self._register_sample(
            username="alice_client", email="alice@example.com", role="client"
        )
        self.assertEqual(resp_c.status_code, 201)
        self.assertEqual(resp_c.get_json()["role"], "client")
        welcome_c.assert_called_once_with(
            to_email="alice@example.com", username="alice_client", role="client"
        )
        created_user = self.db["users"]["user-1"]
        self.assertNotIn("role", created_user["user_metadata"])

        # Developer registration
        resp_d, welcome_d = self._register_sample(
            username="bob_dev", email="bob@example.com", role="developer"
        )
        self.assertEqual(resp_d.status_code, 201)
        self.assertEqual(resp_d.get_json()["role"], "developer")
        welcome_d.assert_called_once_with(
            to_email="bob@example.com", username="bob_dev", role="developer"
        )

        # Duplicate email & duplicate username
        dup_email, _ = self._register_sample(
            username="another_user", email="alice@example.com", role="developer"
        )
        self.assertEqual(dup_email.status_code, 409)
        dup_user, _ = self._register_sample(
            username="ALICE_CLIENT", email="alice2@example.com", role="client"
        )
        self.assertEqual(dup_user.status_code, 409)

        # Profile save failure rolls back auth.users
        self.db["fail_profile_insert"] = True
        with patch("routes.auth.send_welcome_email"):
            fail_resp = self.client.post(
                "/api/auth/register",
                json={
                    "username": "dave_dev",
                    "email": "dave@example.com",
                    "password": "Password123",
                    "confirm_password": "Password123",
                    "role": "developer",
                },
            )
        self.assertEqual(fail_resp.status_code, 500)
        self.assertEqual(len(self.db["deleted_users"]), 1)

    def test_login_sequence_wrong_password_role_mismatch_and_null_role(self):
        self._register_sample(username="alice_client", email="alice@example.com", role="client")

        # Unknown email -> exact message, no OTP
        with patch("routes.auth.send_otp_email") as otp_mock:
            unknown = self.client.post(
                "/api/auth/login",
                json={"email": "unknown@example.com", "password": "Password123", "role": "client"},
            )
        self.assertEqual(unknown.status_code, 401)
        self.assertEqual(unknown.get_json()["error"], "Invalid email or password")
        otp_mock.assert_not_called()

        # Wrong password -> exact message, no OTP
        with patch("routes.auth.send_otp_email") as otp_mock:
            wrong_pw = self.client.post(
                "/api/auth/login",
                json={"email": "alice@example.com", "password": "WrongPassword9", "role": "client"},
            )
        self.assertEqual(wrong_pw.status_code, 401)
        self.assertEqual(wrong_pw.get_json()["error"], "Invalid email or password")
        otp_mock.assert_not_called()

        # Role mismatch after correct password -> blocked, NO OTP sent, NO pending login created
        with patch("routes.auth.send_otp_email") as otp_mock:
            mismatch = self.client.post(
                "/api/auth/login",
                json={"email": "alice@example.com", "password": "Password123", "role": "developer"},
            )
        self.assertEqual(mismatch.status_code, 403)
        self.assertEqual(
            mismatch.get_json()["error"],
            "This account is not registered as a developer. Please select the correct account type.",
        )
        otp_mock.assert_not_called()
        self.assertEqual(len(pending_login_store._items), 0)

        # Account with NULL role -> blocked, NO OTP sent, NO pending login created
        self.db["profiles"][0]["role"] = None
        with patch("routes.auth.send_otp_email") as otp_mock:
            no_role = self.client.post(
                "/api/auth/login",
                json={"email": "alice@example.com", "password": "Password123", "role": "client"},
            )
        self.assertEqual(no_role.status_code, 403)
        self.assertEqual(
            no_role.get_json()["error"],
            "Your account has no role yet. Please contact the administrator.",
        )
        otp_mock.assert_not_called()
        self.assertEqual(len(pending_login_store._items), 0)

    def test_role_isolation_dashboards_and_password_only_blocked(self):
        self._register_sample(username="alice_client", email="alice@example.com", role="client")
        self._register_sample(username="bob_dev", email="bob@example.com", role="developer")

        # Direct unauthenticated access blocked
        self.assertEqual(self.client.get("/api/client/dashboard").status_code, 401)
        self.assertEqual(self.client.get("/api/developer/dashboard").status_code, 401)

        # Password-only token blocked
        self.db["tokens"]["pwd-only-jwt-user-1"] = {
            "user": self.db["users"]["user-1"],
            "claims": {"sub": "user-1", "session_id": "pwd-sess-user-1", "amr": [{"method": "password"}]},
        }
        self.assertEqual(
            self.client.get(
                "/api/client/dashboard",
                headers={"Authorization": "Bearer pwd-only-jwt-user-1"},
            ).status_code,
            401,
        )

        # Verified client login -> /client/dashboard allowed, /developer/dashboard forbidden
        client_data = self._login_and_verify("alice@example.com", "Password123", "client")
        self.assertEqual(client_data["redirect_to"], "/client/dashboard")
        client_jwt = client_data["session"]["access_token"]

        c_ok = self.client.get("/api/client/dashboard", headers={"Authorization": f"Bearer {client_jwt}"})
        self.assertEqual(c_ok.status_code, 200)
        self.assertEqual(c_ok.get_json()["role"], "client")
        self.assertIn(c_ok.get_json()["ai_analysis"]["status"], {"Ready", "Unconfigured"})
        self.assertEqual(c_ok.get_json()["security"]["change_password_status"], "Planned")

        c_forbidden = self.client.get("/api/developer/dashboard", headers={"Authorization": f"Bearer {client_jwt}"})
        self.assertEqual(c_forbidden.status_code, 403)

        # Verified developer login -> /developer/dashboard allowed, /client/dashboard forbidden
        dev_data = self._login_and_verify("bob@example.com", "Password123", "developer")
        self.assertEqual(dev_data["redirect_to"], "/developer/dashboard")
        dev_jwt = dev_data["session"]["access_token"]

        d_ok = self.client.get("/api/developer/dashboard", headers={"Authorization": f"Bearer {dev_jwt}"})
        self.assertEqual(d_ok.status_code, 200)
        self.assertEqual(d_ok.get_json()["role"], "developer")
        self.assertIn(d_ok.get_json()["ai_analysis"]["status"], {"Ready", "Unconfigured"})

        d_forbidden = self.client.get("/api/client/dashboard", headers={"Authorization": f"Bearer {dev_jwt}"})
        self.assertEqual(d_forbidden.status_code, 403)

        # Logout removes session
        self.assertEqual(
            self.client.post("/api/auth/logout", headers={"Authorization": f"Bearer {client_jwt}"}).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/client/dashboard", headers={"Authorization": f"Bearer {client_jwt}"}).status_code,
            401,
        )

    def test_otp_verify_and_resend_recheck_role(self):
        self._register_sample(username="alice_client", email="alice@example.com", role="client")

        with patch("routes.auth.send_otp_email"):
            login_resp = self.client.post(
                "/api/auth/login",
                json={"email": "alice@example.com", "password": "Password123", "role": "client"},
            )
        pending = login_resp.get_json()["pending_login_token"]

        # Simulate admin changing role before resend -> resend must recheck & block without sending OTP
        pending_login_store._items[pending].last_sent_at = 0.0
        self.db["profiles"][0]["role"] = "developer"
        with patch("routes.auth.send_otp_email") as otp_mock:
            resend_blocked = self.client.post(
                "/api/auth/resend-otp",
                json={"pending_login_token": pending},
            )
        self.assertEqual(resend_blocked.status_code, 403)
        otp_mock.assert_not_called()
        self.assertNotIn(pending, pending_login_store._items)

        # Fresh login as developer, then remove role before verify_otp -> verify_otp blocks
        with patch("routes.auth.send_otp_email"):
            login_resp2 = self.client.post(
                "/api/auth/login",
                json={"email": "alice@example.com", "password": "Password123", "role": "developer"},
            )
        pending2 = login_resp2.get_json()["pending_login_token"]
        self.db["profiles"][0]["role"] = None
        verify_blocked = self.client.post(
            "/api/auth/verify-otp",
            json={"pending_login_token": pending2, "otp": self.db["next_otp"]},
        )
        self.assertEqual(verify_blocked.status_code, 403)

    def test_expired_otp_and_wrong_otp_attempts(self):
        self._register_sample(username="alice_client", email="alice@example.com", role="client")
        with patch("routes.auth.send_otp_email"):
            login_resp = self.client.post(
                "/api/auth/login",
                json={"email": "alice@example.com", "password": "Password123", "role": "client"},
            )
        pending = login_resp.get_json()["pending_login_token"]

        # Wrong OTP attempts lock after max
        for expected_rem, code in [(2, 401), (1, 401), (0, 429)]:
            bad = self.client.post(
                "/api/auth/verify-otp",
                json={"pending_login_token": pending, "otp": "00000000"},
            )
            self.assertEqual(bad.status_code, code)
            self.assertEqual(bad.get_json()["remaining_attempts"], expected_rem)

        # Expired OTP
        with patch("routes.auth.send_otp_email"):
            login_resp2 = self.client.post(
                "/api/auth/login",
                json={"email": "alice@example.com", "password": "Password123", "role": "client"},
            )
        pending2 = login_resp2.get_json()["pending_login_token"]
        pending_login_store._items[pending2].expires_at = 0.0
        exp_resp = self.client.post(
            "/api/auth/verify-otp",
            json={"pending_login_token": pending2, "otp": "84920173"},
        )
        self.assertEqual(exp_resp.status_code, 400)
        self.assertEqual(exp_resp.get_json()["code"], "OTP_EXPIRED")

    def test_forgot_and_reset_password_deletes_all_user_verified_sessions(self):
        self._register_sample(username="alice_client", email="alice@example.com", role="client")
        self._register_sample(username="bob_dev", email="bob@example.com", role="developer")

        # Create 2 active verified sessions for Alice and 1 for Bob
        alice_s1 = self._login_and_verify("alice@example.com", "Password123", "client")
        alice_s2 = self._login_and_verify("alice@example.com", "Password123", "client")
        bob_s1 = self._login_and_verify("bob@example.com", "Password123", "developer")

        self.assertEqual(
            len([r for r in self.db["verified_sessions"] if r["user_id"] == "user-1"]),
            2,
        )

        # Forgot password returns neutral message
        with patch("routes.auth.send_password_reset_email") as reset_mail_mock:
            reg = self.client.post("/api/auth/forgot-password", json={"email": "alice@example.com"})
            unreg = self.client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
        self.assertEqual(reg.status_code, 200)
        self.assertEqual(unreg.status_code, 200)
        self.assertEqual(reg.get_json()["message"], unreg.get_json()["message"])
        reset_mail_mock.assert_called_once()

        # Recovery token cannot access dashboard
        recovery_jwt = "recovery-jwt-user-1"
        self.assertEqual(
            self.client.get(
                "/api/client/dashboard",
                headers={"Authorization": f"Bearer {recovery_jwt}"},
            ).status_code,
            401,
        )

        # Reset password deletes ALL verified_sessions for Alice (user-1), leaves Bob (user-2) intact
        reset_resp = self.client.post(
            "/api/auth/reset-password",
            json={
                "access_token": recovery_jwt,
                "new_password": "NewPassword456",
                "confirm_password": "NewPassword456",
            },
        )
        self.assertEqual(reset_resp.status_code, 200)
        self.assertEqual(
            len([r for r in self.db["verified_sessions"] if r["user_id"] == "user-1"]),
            0,
        )
        self.assertEqual(
            len([r for r in self.db["verified_sessions"] if r["user_id"] == "user-2"]),
            1,
        )

        # Both old Alice sessions are now blocked from dashboard
        for jwt_token in [alice_s1["session"]["access_token"], alice_s2["session"]["access_token"]]:
            self.assertEqual(
                self.client.get(
                    "/api/client/dashboard",
                    headers={"Authorization": f"Bearer {jwt_token}"},
                ).status_code,
                401,
            )

        # Bob's session remains unaffected
        self.assertEqual(
            self.client.get(
                "/api/developer/dashboard",
                headers={"Authorization": f"Bearer {bob_s1['session']['access_token']}"},
            ).status_code,
            200,
        )

    def test_cors_rate_limit_and_role_emails(self):
        resp_allowed = self.client.get("/api/health", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(resp_allowed.headers.get("Access-Control-Allow-Origin"), "http://localhost:5173")

        resp_blocked = self.client.get("/api/health", headers={"Origin": "https://evil.example.com"})
        self.assertIsNone(resp_blocked.headers.get("Access-Control-Allow-Origin"))

        for _ in range(6):
            self.client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
        limited = self.client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
        self.assertEqual(limited.status_code, 429)

        sent_messages = []

        class FakeSMTP:
            def __init__(self, *_args, **_kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def login(self, _user, _pwd):
                return None

            def send_message(self, msg):
                sent_messages.append(msg)

        with patch("email_service.smtplib.SMTP_SSL", FakeSMTP):
            send_welcome_email("alice@example.com", "alice_client", role="client")
            send_otp_email("bob@example.com", "bob_dev", "84920173", 300, role="developer")
            send_login_notification_email(
                "bob@example.com", "bob_dev", "29 Dec 2026, 02:30 PM IST", role="developer"
            )
            send_password_reset_email(
                "alice@example.com",
                "alice_client",
                "https://szbhczgiojwcwybxhfkd.supabase.co/auth/v1/verify?type=recovery",
            )

        self.assertEqual(len(sent_messages), 4)
        self.assertIn("Client", sent_messages[0]["Subject"])
        self.assertIn("Developer", sent_messages[1]["Subject"])
        self.assertIn("Developer", sent_messages[2]["Subject"])


if __name__ == "__main__":
    unittest.main()
