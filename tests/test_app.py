"""Authentication tests with account lookups mocked; no database connections."""

import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from app import DASHBOARDS, create_app


class LoginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password_hash = generate_password_hash("test-password")

    def setUp(self):
        self.app = create_app({
            "TESTING": True, "SECRET_KEY": "test-only-key",
            "DATABASE_URL": "postgresql://unused", "SESSION_COOKIE_SECURE": False,
        })
        self.client = self.app.test_client()
        self.user = {
            "account_id": 301, "name": "Alex Rivera", "email": "alex@example.org",
            "account_type": "DONOR_STAFF", "credential_hash": self.password_hash,
            "is_active": True, "organization": "Brooklyn Bagel House",
        }
        lookup = patch("app.find_account", side_effect=self.lookup)
        self.find_account = lookup.start()
        self.addCleanup(lookup.stop)

    def lookup(self, value, *, by_email=False):
        key = "email" if by_email else "account_id"
        return self.user if value == self.user[key] else None

    def post(self, path, **data):
        self.client.get("/login", follow_redirects=True)
        with self.client.session_transaction() as session:
            token = session["csrf_token"]
        return self.client.post(path, data={"csrf_token": token, **data})

    def login(self, password="test-password"):
        return self.post("/login", email=self.user["email"], password=password)

    def test_anonymous_dashboard_redirects_to_login(self):
        response = self.client.get("/dashboard/donor")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith("/login"))

    def test_all_four_roles_reach_their_own_dashboard(self):
        for path, (role, title, _) in DASHBOARDS.items():
            with self.subTest(role=role):
                self.client = self.app.test_client()
                self.user["account_type"] = role
                response = self.login()
                self.assertTrue(response.location.endswith(f"/dashboard/{path}"))
                page = self.client.get(response.location)
                self.assertEqual(page.status_code, 200)
                self.assertIn(title, page.text)
                self.assertNotIn(self.password_hash, page.text)

    def test_incorrect_password_and_unknown_email_are_rejected(self):
        for email, password in [("alex@example.org", "incorrect"), ("missing@example.org", "test-password")]:
            with self.subTest(email=email):
                response = self.post("/login", email=email, password=password)
                self.assertIn("Invalid email or password.", response.text)
                with self.client.session_transaction() as session:
                    self.assertNotIn("account_id", session)

    def test_inactive_account_is_rejected(self):
        self.user["is_active"] = False
        self.assertIn("Invalid email or password.", self.login().text)

    def test_placeholder_hash_is_rejected_without_server_error(self):
        self.user["credential_hash"] = "sample_hash_301"
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertIn("Invalid email or password.", response.text)

    def test_other_roles_dashboard_is_forbidden(self):
        self.login()
        self.assertEqual(self.client.get("/dashboard/platform-admin").status_code, 403)

    def test_deactivation_invalidates_existing_session(self):
        self.login()
        self.user["is_active"] = False
        response = self.client.get("/dashboard/donor")
        self.assertTrue(response.location.endswith("/login"))
        with self.client.session_transaction() as session:
            self.assertNotIn("account_id", session)

    def test_login_and_logout_require_csrf_token(self):
        self.assertEqual(self.client.post("/login", data={"email": self.user["email"], "password": "test-password"}).status_code, 400)
        self.login()
        self.assertEqual(self.client.post("/logout").status_code, 400)
        with self.client.session_transaction() as session:
            self.assertEqual(session["account_id"], 301)

    def test_invalid_csrf_tokens_are_rejected(self):
        self.client.get("/login")
        for token in ["incorrect", "invalid-\u2603"]:
            with self.subTest(token=token):
                response = self.client.post("/login", data={"csrf_token": token})
                self.assertEqual(response.status_code, 400)

    def test_logout_removes_access(self):
        self.login()
        response = self.post("/logout")
        self.assertTrue(response.location.endswith("/login"))
        self.assertEqual(self.client.get("/dashboard/donor").status_code, 302)

    def test_health_does_not_connect_to_database(self):
        response = self.client.get("/health")
        self.assertEqual(response.json, {"status": "ok"})
        self.find_account.assert_not_called()


if __name__ == "__main__":
    unittest.main()
