from datetime import datetime, timedelta, timezone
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
from config import Config  # noqa: E402
from email_service import EmailSendError  # noqa: E402
from rate_limit import rate_limiter  # noqa: E402
from tests.test_phase3_projects import FakePhase3Client, _now_iso  # noqa: E402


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
        return {
            "signedURL": f"https://example.supabase.co/storage/v1/object/sign/{self._name}/{path}?exp={expires_in}"
        }


class FakePhase4Client(FakePhase3Client):
    def __init__(self, db: dict, lock: threading.Lock):
        super().__init__(db, lock)
        self.storage = SimpleNamespace(from_=lambda name: FakeBucket(self._db, name))


class Phase4WorkspaceTestCase(unittest.TestCase):
    def setUp(self):
        rate_limiter.reset()
        self.lock = threading.Lock()
        self.c1 = str(uuid.uuid4())
        self.c2 = str(uuid.uuid4())
        self.d1 = str(uuid.uuid4())
        self.d2 = str(uuid.uuid4())
        self.project_id = str(uuid.uuid4())
        self.draft_id = str(uuid.uuid4())

        now = _now_iso()
        self.db = {
            "profiles": [
                {"id": self.c1, "username": "client_one", "email": "c1.secret@example.com", "role": "client", "created_at": now},
                {"id": self.c2, "username": "client_two", "email": "c2.secret@example.com", "role": "client", "created_at": now},
                {"id": self.d1, "username": "dev_one", "email": "d1.secret@example.com", "role": "developer", "created_at": now},
                {"id": self.d2, "username": "dev_two", "email": "d2.secret@example.com", "role": "developer", "created_at": now},
            ],
            "verified_sessions": [
                {"session_id": "sc1", "user_id": self.c1, "verified_at": now},
                {"session_id": "sc2", "user_id": self.c2, "verified_at": now},
                {"session_id": "sd1", "user_id": self.d1, "verified_at": now},
                {"session_id": "sd2", "user_id": self.d2, "verified_at": now},
            ],
            "tokens": {
                "tok-c1": {"user_id": self.c1, "email": "c1.secret@example.com", "session_id": "sc1"},
                "tok-c2": {"user_id": self.c2, "email": "c2.secret@example.com", "session_id": "sc2"},
                "tok-d1": {"user_id": self.d1, "email": "d1.secret@example.com", "session_id": "sd1"},
                "tok-d2": {"user_id": self.d2, "email": "d2.secret@example.com", "session_id": "sd2"},
            },
            "developer_profiles": [],
            "developer_languages": [],
            "developer_frameworks": [],
            "developer_skills": [],
            "developer_experience": [],
            "developer_portfolio_links": [],
            "projects": [
                {
                    "id": self.project_id,
                    "client_id": self.c1,
                    "title": "ClarifyAI Portal",
                    "description": "Build a collaborative project clarification workspace.",
                    "category": "SaaS Platform",
                    "objectives": "Organize requirements cleanly.",
                    "expected_features": "Chat, Clarifications, Docs",
                    "target_audience": "Software teams",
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
                },
                {
                    "id": self.draft_id,
                    "client_id": self.c1,
                    "title": "Private Draft Concept",
                    "description": "Client draft not published yet.",
                    "category": "Other",
                    "objectives": "",
                    "expected_features": "",
                    "target_audience": "",
                    "optional_technologies": [],
                    "optional_budget": "",
                    "expected_completion_date": None,
                    "status": "DRAFT",
                    "completion_requested_by": None,
                    "completion_requested_at": None,
                    "completion_request_note": "",
                    "completed_by": None,
                    "completed_at": None,
                    "cancelled_at": None,
                    "created_at": now,
                    "updated_at": now,
                },
            ],
            "project_invitations": [],
            "project_members": [
                {
                    "id": str(uuid.uuid4()),
                    "project_id": self.project_id,
                    "client_id": self.c1,
                    "developer_id": self.d1,
                    "invitation_id": None,
                    "joined_at": now,
                }
            ],
            "project_status_history": [],
            "project_documents": [],
            "clarifications": [],
            "clarification_answers": [],
            "project_messages": [],
            "project_briefs": [],
            "project_brief_versions": [],
            "notifications": [],
            "storage": {},
        }

        self.app = create_app()
        self.client = self.app.test_client()
        self.sent_emails: list[dict] = []

        self.patchers = [
            patch.object(Config, "SUPABASE_URL", "https://example.supabase.co"),
            patch.object(Config, "SUPABASE_PUBLISHABLE_KEY", "pub_key"),
            patch.object(Config, "SUPABASE_SERVICE_ROLE_KEY", "srv_key"),
            patch("routes.auth.create_admin_client", side_effect=lambda: FakePhase4Client(self.db, self.lock)),
            patch("routes.auth.create_public_client", side_effect=lambda: FakePhase4Client(self.db, self.lock)),
            patch("routes.auth.extract_claims_safely", side_effect=lambda cli, jwt: cli.auth.get_claims(jwt).claims),
            patch("routes.projects.create_admin_client", side_effect=lambda: FakePhase4Client(self.db, self.lock)),
            patch("routes.dashboard.create_admin_client", side_effect=lambda: FakePhase4Client(self.db, self.lock)),
            patch("routes.workspace.create_admin_client", side_effect=lambda: FakePhase4Client(self.db, self.lock)),
            patch(
                "routes.workspace.send_workspace_notification_email",
                side_effect=lambda **kw: self.sent_emails.append(kw),
            ),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self):
        for p in reversed(self.patchers):
            p.stop()

    def test_workspace_access_isolation_and_draft_blocking(self):
        # Uninvited developer (dev_two) and other client (client_two) blocked everywhere
        for token in ("tok-d2", "tok-c2"):
            self.assertEqual(
                self.client.get(
                    f"/api/projects/{self.project_id}/workspace",
                    headers={"Authorization": f"Bearer {token}"},
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.get(
                    f"/api/projects/{self.project_id}/messages",
                    headers={"Authorization": f"Bearer {token}"},
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.get(
                    f"/api/projects/{self.project_id}/clarifications",
                    headers={"Authorization": f"Bearer {token}"},
                ).status_code,
                403,
            )

        # Client can open own DRAFT workspace docs, but cannot open chat/clarifications on DRAFT
        self.assertEqual(
            self.client.get(
                f"/api/projects/{self.draft_id}/workspace",
                headers={"Authorization": "Bearer tok-c1"},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                f"/api/projects/{self.draft_id}/messages",
                headers={"Authorization": "Bearer tok-c1"},
            ).status_code,
            400,
        )
        # Developer cannot view DRAFT workspace at all
        self.assertEqual(
            self.client.get(
                f"/api/projects/{self.draft_id}/workspace",
                headers={"Authorization": "Bearer tok-d1"},
            ).status_code,
            403,
        )

    def test_document_upload_validation_and_developer_only_isolation(self):
        # Spoofed SVG pretending to be PDF rejected
        bad = self.client.post(
            f"/api/projects/{self.project_id}/documents",
            headers={"Authorization": "Bearer tok-c1"},
            data={"file": (io.BytesIO(b"<svg>xss</svg>"), "spec.pdf", "application/pdf"), "category": "REQUIREMENT_DOC"},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad.status_code, 400)

        # Valid PDF uploaded cleanly to private bucket & authorized download works
        pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
        ok_up = self.client.post(
            f"/api/projects/{self.project_id}/documents",
            headers={"Authorization": "Bearer tok-c1"},
            data={
                "file": (io.BytesIO(pdf_bytes), "../../Requirements v1.pdf", "application/pdf"),
                "category": "REQUIREMENT_DOC",
                "description": "Initial functional requirements",
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(ok_up.status_code, 201)
        doc_id = ok_up.get_json()["document"]["id"]
        self.assertEqual(ok_up.get_json()["document"]["file_name"], "Requirements_v1.pdf")

        # Accepted developer can download signed URL
        dl_dev = self.client.get(
            f"/api/projects/{self.project_id}/documents/{doc_id}/download",
            headers={"Authorization": "Bearer tok-d1"},
        )
        self.assertEqual(dl_dev.status_code, 200)
        self.assertIn("object/sign/project-files/projects/", dl_dev.get_json()["download_url"])

        # Seed a DEVELOPER_ONLY document (e.g., Phase 5 unapproved draft report) -> client MUST NOT see or download it!
        dev_only_doc_id = str(uuid.uuid4())
        self.db["project_documents"].append(
            {
                "id": dev_only_doc_id,
                "project_id": self.project_id,
                "uploaded_by": self.d1,
                "uploader_role": "developer",
                "category": "REPORT_DRAFT",
                "visibility_scope": "DEVELOPER_ONLY",
                "file_name": "Draft_Internal.pdf",
                "storage_path": f"projects/{self.project_id}/draft.pdf",
                "mime_type": "application/pdf",
                "file_size": 120,
                "description": "Internal AI draft",
                "created_at": _now_iso(),
            }
        )
        client_docs = self.client.get(
            f"/api/projects/{self.project_id}/documents",
            headers={"Authorization": "Bearer tok-c1"},
        ).get_json()["documents"]
        self.assertEqual([d["id"] for d in client_docs], [doc_id])

        client_dl_secret = self.client.get(
            f"/api/projects/{self.project_id}/documents/{dev_only_doc_id}/download",
            headers={"Authorization": "Bearer tok-c1"},
        )
        self.assertEqual(client_dl_secret.status_code, 403)

    def test_clarifications_answers_supporting_doc_and_notifications(self):
        # Client cannot create clarification question
        client_ask = self.client.post(
            f"/api/projects/{self.project_id}/clarifications",
            headers={"Authorization": "Bearer tok-c1"},
            json={"question_text": "Can clients ask questions?"},
        )
        self.assertEqual(client_ask.status_code, 403)

        # Developer asks clarification question (even if email fails, DB question succeeds!)
        with patch("routes.workspace.send_workspace_notification_email", side_effect=EmailSendError("SMTP offline")):
            ask_res = self.client.post(
                f"/api/projects/{self.project_id}/clarifications",
                headers={"Authorization": "Bearer tok-d1"},
                json={
                    "question_text": "Should role selection support multiple workspaces per account?",
                    "context_note": "Section 2 authentication scope",
                },
            )
        self.assertEqual(ask_res.status_code, 201)
        self.assertFalse(ask_res.get_json()["email_sent"])
        clar_id = ask_res.get_json()["clarification"]["id"]

        # Client notification created
        c_notifs = self.client.get("/api/notifications", headers={"Authorization": "Bearer tok-c1"}).get_json()
        self.assertEqual(c_notifs["unread_count"], 1)
        self.assertEqual(c_notifs["notifications"][0]["target_tab"], "clarifications")

        # Client answers with a supporting .txt document
        ans_res = self.client.post(
            f"/api/projects/{self.project_id}/clarifications/{clar_id}/answer",
            headers={"Authorization": "Bearer tok-c1"},
            data={
                "answer_text": "Single role per account only, matching Section 2 rules.",
                "document": (io.BytesIO(b"Single role policy notes.\n"), "role_notes.txt", "text/plain"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(ans_res.status_code, 201)
        updated_clar = ans_res.get_json()["clarification"]
        self.assertEqual(updated_clar["status"], "ANSWERED")
        self.assertEqual(len(updated_clar["answers"]), 1)
        self.assertEqual(updated_clar["answers"][0]["document"]["file_name"], "role_notes.txt")

        # Developer can ask follow-up & resolve parent thread
        follow_res = self.client.post(
            f"/api/projects/{self.project_id}/clarifications",
            headers={"Authorization": "Bearer tok-d1"},
            json={
                "question_text": "Understood—what about admin assignment timestamps?",
                "follow_up_of": clar_id,
            },
        )
        self.assertEqual(follow_res.status_code, 201)
        self.assertEqual(follow_res.get_json()["clarification"]["follow_up_of"], clar_id)

        resolve_res = self.client.post(
            f"/api/projects/{self.project_id}/clarifications/{clar_id}/resolve",
            headers={"Authorization": "Bearer tok-d1"},
        )
        self.assertEqual(resolve_res.status_code, 200)
        self.assertEqual(resolve_res.get_json()["clarification"]["status"], "RESOLVED")

        # Notification isolation: client cannot mark developer's notification read
        d_notifs = self.client.get("/api/notifications", headers={"Authorization": "Bearer tok-d1"}).get_json()
        self.assertEqual(d_notifs["unread_count"], 1)
        dev_notif_id = d_notifs["notifications"][0]["id"]
        self.assertEqual(
            self.client.post(f"/api/notifications/{dev_notif_id}/read", headers={"Authorization": "Bearer tok-c1"}).status_code,
            404,
        )
        self.assertEqual(
            self.client.post("/api/notifications/read-all", headers={"Authorization": "Bearer tok-d1"}).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/notifications", headers={"Authorization": "Bearer tok-d1"}).get_json()["unread_count"],
            0,
        )

    def test_project_chat_attachments_brief_versions_and_completed_readonly(self):
        # Client sends text message
        m1 = self.client.post(
            f"/api/projects/{self.project_id}/messages",
            headers={"Authorization": "Bearer tok-c1"},
            json={"body": "Hello dev_one, welcome to the workspace!"},
        )
        self.assertEqual(m1.status_code, 201)
        self.assertEqual(m1.get_json()["message"]["sender_role"], "client")
        self.assertNotIn("email", str(m1.get_json()["message"]))

        # Developer replies with PDF attachment
        m2 = self.client.post(
            f"/api/projects/{self.project_id}/messages",
            headers={"Authorization": "Bearer tok-d1"},
            data={
                "body": "Thanks! Sharing our architecture diagram.",
                "attachment": (io.BytesIO(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"), "arch.png", "image/png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(m2.status_code, 201)
        self.assertEqual(m2.get_json()["message"]["message_type"], "ATTACHMENT")
        self.assertEqual(m2.get_json()["message"]["attachment"]["file_name"], "arch.png")

        # Seed Project Brief + Versions: unapproved draft + approved shared v1
        brief_id = str(uuid.uuid4())
        self.db["project_briefs"].append(
            {
                "id": brief_id,
                "project_id": self.project_id,
                "current_version": 1,
                "status": "PUBLISHED",
                "confirmed_at": None,
            }
        )
        self.db["project_brief_versions"].extend(
            [
                {
                    "id": str(uuid.uuid4()),
                    "brief_id": brief_id,
                    "project_id": self.project_id,
                    "version_number": 1,
                    "kind": "FINAL_BRIEF",
                    "visibility_scope": "SHARED",
                    "title": "Approved Final Brief v1",
                    "summary": "Core agreed requirements",
                    "structured_content": {"scope": "Phase 4"},
                    "approved_at": _now_iso(),
                    "created_at": _now_iso(),
                },
                {
                    "id": str(uuid.uuid4()),
                    "brief_id": brief_id,
                    "project_id": self.project_id,
                    "version_number": 2,
                    "kind": "AI_ANALYSIS_REPORT",
                    "visibility_scope": "DEVELOPER_ONLY",
                    "title": "Unapproved Internal Draft v2",
                    "summary": "Pending dev review",
                    "structured_content": {},
                    "approved_at": None,
                    "created_at": _now_iso(),
                },
            ]
        )

        # Client ONLY sees approved SHARED v1; Developer sees both
        c_briefs = self.client.get(
            f"/api/projects/{self.project_id}/briefs",
            headers={"Authorization": "Bearer tok-c1"},
        ).get_json()
        self.assertEqual(len(c_briefs["versions"]), 1)
        self.assertEqual(c_briefs["versions"][0]["version_number"], 1)
        self.assertEqual(c_briefs["ai_status"]["message"], "AI service coming soon")

        d_briefs = self.client.get(
            f"/api/projects/{self.project_id}/briefs",
            headers={"Authorization": "Bearer tok-d1"},
        ).get_json()
        self.assertEqual(len(d_briefs["versions"]), 2)

        # Mark project COMPLETED -> workspace history remains readable, but new messages return 409
        self.db["projects"][0]["status"] = "COMPLETED"
        self.assertEqual(
            self.client.get(
                f"/api/projects/{self.project_id}/messages",
                headers={"Authorization": "Bearer tok-c1"},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/projects/{self.project_id}/messages",
                headers={"Authorization": "Bearer tok-c1"},
                json={"body": "Can we add after completion?"},
            ).status_code,
            409,
        )


if __name__ == "__main__":
    unittest.main()
