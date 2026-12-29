import io
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import create_app  # noqa: E402
from config import Config  # noqa: E402
from rate_limit import rate_limiter  # noqa: E402


class FakeDevQuery:
    def __init__(self, db: dict, table_name: str):
        self._db = db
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

    def upsert(self, payload, on_conflict=None):
        self._op = "upsert"
        self._payload = payload
        self._on_conflict = on_conflict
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

    def ilike(self, col, val):
        self._filters.append(("ilike", col, val))
        return self

    def in_(self, col, vals):
        self._filters.append(("in", col, set(vals)))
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
            if op == "ilike" and (rv is None or str(rv).lower() != str(val).lower()):
                return False
            if op == "in" and rv not in val:
                return False
        return True

    def execute(self):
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
                    seq = self._db["seq"] = self._db.get("seq", 0) + 1
                    item["id"] = f"{self._table}-{seq}"
                rows.append(item)
                inserted.append(item)
            return SimpleNamespace(data=inserted)

        if self._op == "upsert":
            item = dict(self._payload)
            key_col = getattr(self, "_on_conflict", None) or "user_id"
            existing = next((r for r in rows if r.get(key_col) == item.get(key_col)), None)
            if existing:
                existing.update(item)
                return SimpleNamespace(data=[dict(existing)])
            rows.append(item)
            return SimpleNamespace(data=[item])

        if self._op == "update":
            updated = []
            for row in rows:
                if self._matches(row):
                    row.update(self._payload)
                    updated.append(dict(row))
            return SimpleNamespace(data=updated)

        if self._op == "delete":
            remaining = [r for r in rows if not self._matches(r)]
            removed = [r for r in rows if self._matches(r)]
            rows[:] = remaining
            return SimpleNamespace(data=removed)

        return SimpleNamespace(data=[])


class FakeBucket:
    def __init__(self, db: dict, name: str):
        self._db = db
        self._name = name

    def upload(self, path: str, data: bytes, file_options=None):
        self._db["storage"][path] = {"data": data, "options": file_options}
        return {"path": path}

    def remove(self, paths: list[str]):
        for p in paths:
            self._db["storage"].pop(p, None)
        return []

    def create_signed_url(self, path: str, expires_in: int):
        return {"signedURL": f"https://example.supabase.co/storage/v1/object/sign/{self._name}/{path}?exp={expires_in}"}


class FakeStorage:
    def __init__(self, db: dict):
        self._db = db

    def from_(self, name: str):
        return FakeBucket(self._db, name)


class FakeClient:
    def __init__(self, db: dict):
        self._db = db
        self.storage = FakeStorage(db)
        self.auth = FakeAuth(db)

    def table(self, name: str):
        return FakeDevQuery(self._db, name)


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


class Phase2DeveloperTestCase(unittest.TestCase):
    def setUp(self):
        rate_limiter.reset()
        self.db = {
            "profiles": [
                {
                    "id": "client-1",
                    "username": "claire_client",
                    "email": "claire.private@example.com",
                    "role": "client",
                    "created_at": "2026-12-29T08:00:00Z",
                },
                {
                    "id": "dev-1",
                    "username": "dev_alice",
                    "email": "alice.private@example.com",
                    "role": "developer",
                    "created_at": "2026-12-29T08:05:00Z",
                },
                {
                    "id": "dev-2",
                    "username": "dev_bob_hidden",
                    "email": "bob.private@example.com",
                    "role": "developer",
                    "created_at": "2026-12-29T08:10:00Z",
                },
            ],
            "verified_sessions": [
                {"session_id": "sess-c1", "user_id": "client-1", "verified_at": "2026-12-29T08:01:00Z"},
                {"session_id": "sess-d1", "user_id": "dev-1", "verified_at": "2026-12-29T08:06:00Z"},
                {"session_id": "sess-d2", "user_id": "dev-2", "verified_at": "2026-12-29T08:11:00Z"},
            ],
            "tokens": {
                "tok-client": {"user_id": "client-1", "email": "claire.private@example.com", "session_id": "sess-c1"},
                "tok-dev1": {"user_id": "dev-1", "email": "alice.private@example.com", "session_id": "sess-d1"},
                "tok-dev2": {"user_id": "dev-2", "email": "bob.private@example.com", "session_id": "sess-d2"},
            },
            "developer_profiles": [],
            "developer_languages": [],
            "developer_frameworks": [],
            "developer_skills": [],
            "developer_experience": [],
            "developer_portfolio_links": [],
            "storage": {},
        }

        self.app = create_app()
        self.client = self.app.test_client()

        self.patchers = [
            patch.object(Config, "SUPABASE_URL", "https://example.supabase.co"),
            patch.object(Config, "SUPABASE_PUBLISHABLE_KEY", "pub_key"),
            patch.object(Config, "SUPABASE_SERVICE_ROLE_KEY", "srv_key"),
            patch("routes.auth.create_admin_client", side_effect=lambda: FakeClient(self.db)),
            patch("routes.auth.create_public_client", side_effect=lambda: FakeClient(self.db)),
            patch("routes.auth.extract_claims_safely", side_effect=lambda cli, jwt: cli.auth.get_claims(jwt).claims),
            patch("routes.developers.create_admin_client", side_effect=lambda: FakeClient(self.db)),
            patch("routes.dashboard.create_admin_client", side_effect=lambda: FakeClient(self.db)),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self):
        for p in reversed(self.patchers):
            p.stop()

    def test_role_permissions_on_developer_endpoints(self):
        # Client cannot read or edit developer profile editor endpoints
        self.assertEqual(
            self.client.get("/api/developer/profile", headers={"Authorization": "Bearer tok-client"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.put("/api/developer/profile", headers={"Authorization": "Bearer tok-client"}, json={}).status_code,
            403,
        )
        # Developer cannot browse Find Developers client directory
        self.assertEqual(
            self.client.get("/api/developers", headers={"Authorization": "Bearer tok-dev1"}).status_code,
            403,
        )
        # Unauthenticated blocked
        self.assertEqual(self.client.get("/api/developers").status_code, 401)

    def test_developer_profile_crud_dedup_and_validation(self):
        # Empty initial profile
        init_resp = self.client.get("/api/developer/profile", headers={"Authorization": "Bearer tok-dev1"})
        self.assertEqual(init_resp.status_code, 200)
        self.assertFalse(init_resp.get_json()["profile"]["profile_exists"])
        self.assertEqual(init_resp.get_json()["profile"]["experience_level"], "")

        # Reject invalid portfolio URL (e.g., javascript: XSS)
        bad_url = self.client.put(
            "/api/developer/profile",
            headers={"Authorization": "Bearer tok-dev1"},
            json={
                "headline": "Backend Engineer",
                "experience_level": "Senior",
                "portfolio_links": {"github": "javascript:alert(1)"},
            },
        )
        self.assertEqual(bad_url.status_code, 400)

        # Reject duplicate previous experience entries
        dup_exp = self.client.put(
            "/api/developer/profile",
            headers={"Authorization": "Bearer tok-dev1"},
            json={
                "headline": "Backend Engineer",
                "experience_level": "Senior",
                "experience": [
                    {"project_name": "Clarify", "role": "Lead"},
                    {"project_name": "clarify", "role": "lead"},
                ],
            },
        )
        self.assertEqual(dup_exp.status_code, 400)

        # Valid save deduplicates tags case-insensitively and ignores role tampering
        save_resp = self.client.put(
            "/api/developer/profile",
            headers={"Authorization": "Bearer tok-dev1"},
            json={
                "role": "client",  # must be ignored
                "headline": "Senior Full-Stack AI Builder",
                "about": "Designs clear requirement pipelines and scalable backends.",
                "experience_level": "Senior",
                "specialization": "Full-Stack & APIs",
                "languages": ["Python", "python", "JavaScript"],
                "frameworks": ["Flask", "React", "react"],
                "tools": ["PostgreSQL", "Docker", "docker"],
                "skills": ["API Design", "System Architecture", "api design"],
                "experience": [
                    {
                        "project_name": "SpecFlow",
                        "description": "Built automated requirement tracking.",
                        "technologies": ["Python", "React"],
                        "role": "Lead Developer",
                        "outcome": "Reduced onboarding ambiguities by 40%.",
                        "link_url": "https://github.com/example/specflow",
                    }
                ],
                "portfolio_links": {
                    "github": "https://github.com/dev-alice",
                    "linkedin": "https://linkedin.com/in/dev-alice",
                    "portfolio": "https://alice.dev",
                },
            },
        )
        self.assertEqual(save_resp.status_code, 200)
        saved = save_resp.get_json()["profile"]
        self.assertEqual(saved["languages"], ["Python", "JavaScript"])
        self.assertEqual(saved["frameworks"], ["Flask", "React"])
        self.assertEqual(saved["tools"], ["PostgreSQL", "Docker"])
        self.assertEqual(saved["skills"], ["API Design", "System Architecture"])
        self.assertEqual(saved["stats"]["completed_projects"], 0)
        # Ensure base profiles role wasn't altered
        self.assertEqual(self.db["profiles"][1]["role"], "developer")

    def test_avatar_upload_validation_and_removal(self):
        # Reject invalid/non-image payload even if named .png
        bad_img = self.client.post(
            "/api/developer/profile/avatar",
            headers={"Authorization": "Bearer tok-dev1"},
            data={"avatar": (io.BytesIO(b"<svg>xss</svg>"), "fake.png", "image/png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_img.status_code, 400)

        # Reject > 2MB image
        oversized = self.client.post(
            "/api/developer/profile/avatar",
            headers={"Authorization": "Bearer tok-dev1"},
            data={"avatar": (io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024 + 10)), "big.png", "image/png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(oversized.status_code, 400)

        # Valid PNG upload returns signed URL and replaces old file cleanly
        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        ok_up = self.client.post(
            "/api/developer/profile/avatar",
            headers={"Authorization": "Bearer tok-dev1"},
            data={"avatar": (io.BytesIO(png_bytes), "avatar.png", "image/png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(ok_up.status_code, 200)
        self.assertIn("object/sign/profile-avatars/avatars/dev-1/", ok_up.get_json()["avatar_url"])
        self.assertEqual(len(self.db["storage"]), 1)

        # Delete removes file from storage
        del_resp = self.client.delete(
            "/api/developer/profile/avatar",
            headers={"Authorization": "Bearer tok-dev1"},
        )
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(len(self.db["storage"]), 0)

    def test_directory_privacy_visibility_and_search(self):
        # Alice: listed, hides GitHub & Skills
        self.client.put(
            "/api/developer/profile",
            headers={"Authorization": "Bearer tok-dev1"},
            json={
                "headline": "Full-Stack Architect",
                "about": "Public introduction text.",
                "experience_level": "Senior",
                "specialization": "SaaS Platforms",
                "languages": ["Python", "TypeScript"],
                "frameworks": ["Flask", "React"],
                "tools": ["Docker"],
                "skills": ["SecretSkillXYZ", "System Design"],
                "portfolio_links": {"github": "https://github.com/secret-alice"},
                "is_listed": True,
                "visibility_settings": {
                    "skills": False,
                    "github": False,
                    "languages": True,
                    "headline": True,
                },
            },
        )
        # Bob: listed = False (must not appear in directory or detail)
        self.client.put(
            "/api/developer/profile",
            headers={"Authorization": "Bearer tok-dev2"},
            json={
                "headline": "Hidden Developer",
                "experience_level": "Lead",
                "languages": ["Rust"],
                "is_listed": False,
            },
        )

        # Directory list never exposes email, Bob, or Alice's hidden skills/github
        list_resp = self.client.get("/api/developers", headers={"Authorization": "Bearer tok-client"})
        self.assertEqual(list_resp.status_code, 200)
        data = list_resp.get_json()
        self.assertEqual(data["total"], 1)
        alice_card = data["developers"][0]
        self.assertEqual(alice_card["username"], "dev_alice")
        self.assertNotIn("email", alice_card)
        self.assertEqual(alice_card["skills"], [])
        self.assertEqual(alice_card["languages"], ["Python", "TypeScript"])

        # Searching by a HIDDEN skill must NOT match or leak Alice!
        leak_check = self.client.get(
            "/api/developers?q=SecretSkillXYZ",
            headers={"Authorization": "Bearer tok-client"},
        )
        self.assertEqual(leak_check.status_code, 200)
        self.assertEqual(leak_check.get_json()["total"], 0)

        # Searching by a PUBLIC language matches Alice
        pub_search = self.client.get(
            "/api/developers?language=python",
            headers={"Authorization": "Bearer tok-client"},
        )
        self.assertEqual(pub_search.status_code, 200)
        self.assertEqual(pub_search.get_json()["total"], 1)

        # Full detail for Alice omits hidden github & skills, never includes email
        detail_resp = self.client.get(
            "/api/developers/dev_alice",
            headers={"Authorization": "Bearer tok-client"},
        )
        self.assertEqual(detail_resp.status_code, 200)
        detail = detail_resp.get_json()["developer"]
        self.assertNotIn("email", detail)
        self.assertEqual(detail["skills"], [])
        self.assertEqual(detail["portfolio_links"]["github"], "")
        self.assertEqual(detail["empty_activity_message"], "No public recent activity yet")

        # Unlisted Bob returns 404
        bob_detail = self.client.get(
            "/api/developers/dev_bob_hidden",
            headers={"Authorization": "Bearer tok-client"},
        )
        self.assertEqual(bob_detail.status_code, 404)

    def test_independent_visibility_endpoint_updates_public_preview(self):
        self.client.put(
            "/api/developer/profile",
            headers={"Authorization": "Bearer tok-dev1"},
            json={
                "headline": "Backend Lead",
                "experience_level": "Lead",
                "languages": ["Python"],
                "is_listed": True,
            },
        )
        vis_resp = self.client.put(
            "/api/developer/profile/visibility",
            headers={"Authorization": "Bearer tok-dev1"},
            json={"visibility_settings": {"headline": False}, "is_listed": True},
        )
        self.assertEqual(vis_resp.status_code, 200)
        self.assertEqual(vis_resp.get_json()["public_preview"]["headline"], "")
        self.assertFalse(vis_resp.get_json()["profile"]["visibility_settings"]["headline"])

        unlist_resp = self.client.put(
            "/api/developer/profile/visibility",
            headers={"Authorization": "Bearer tok-dev1"},
            json={"is_listed": False},
        )
        self.assertEqual(unlist_resp.status_code, 200)
        self.assertIsNone(unlist_resp.get_json()["public_preview"])


if __name__ == "__main__":
    unittest.main()
