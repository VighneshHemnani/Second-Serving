"""Plumbing tests. find_account is replaced by a fake, so no database is used."""

import unittest
from unittest import mock

from werkzeug.security import generate_password_hash

import app as app_module

PASSWORD = "correct horse"
ACCOUNTS = {
    1: ("alex@example.org", "DONOR_STAFF", "/dashboard/donor"),
    2: ("jamie@example.org", "DELEGATE", "/dashboard/delegate"),
    3: ("taylor@example.org", "NONPROFIT_ADMIN", "/dashboard/nonprofit-admin"),
    4: ("morgan@example.org", "PLATFORM_ADMIN", "/dashboard/platform-admin"),
}


def fake_find_account(value, *, by_email=False):
    for account_id, (email, account_type, _) in ACCOUNTS.items():
        if (email if by_email else account_id) == value:
            return {
                "account_id": account_id, "name": email.split("@")[0].title(),
                "email": email, "account_type": account_type,
                "credential_hash": generate_password_hash(PASSWORD),
                "business_id": 1 if account_type == "DONOR_STAFF" else None,
                "nonprofit_id": 1 if account_type in ("DELEGATE", "NONPROFIT_ADMIN") else None,
                "is_active": True, "organization": "Test org",
            }
    return None


class PlumbingTests(unittest.TestCase):
    def setUp(self):
        patchers = [
            mock.patch.object(app_module, "find_account", fake_find_account),
            mock.patch("blueprints.delegate.get_db", return_value=mock.Mock()),
            mock.patch("services.requests.count_my_requests_by_state", return_value={}),
            mock.patch("services.requests.list_my_requests", return_value=[]),
            mock.patch("blueprints.nonprofit_admin.get_db", return_value=mock.Mock()),
            mock.patch("services.requests.get_org_dashboard",
                       return_value={"pending": 0, "upcoming": 0, "overdue": 0}),
            mock.patch("services.requests.list_upcoming_pickups", return_value=[]),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        app = app_module.create_app({
            "SECRET_KEY": "test", "DATABASE_URL": "postgresql://unused", "TESTING": True,
        })
        self.client = app.test_client()

    def login(self, email):
        self.client.get("/login")
        with self.client.session_transaction() as s:
            token = s["csrf_token"]
        return self.client.post("/login", data={
            "email": email, "password": PASSWORD, "csrf_token": token,
        })

    def test_each_role_logs_in_and_sees_own_dashboard(self):
        for email, _, path in ACCOUNTS.values():
            with self.subTest(email=email):
                with self.client.session_transaction() as s:
                    s.clear()
                response = self.login(email)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith(path))
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_wrong_role_gets_403(self):
        self.login("jamie@example.org")
        self.assertEqual(self.client.get("/dashboard/nonprofit-admin").status_code, 403)
        self.assertEqual(self.client.get("/dashboard/donor").status_code, 403)

    def test_signed_out_redirects_to_login(self):
        for path in ("/dashboard/delegate", "/dashboard/nonprofit-admin", "/dashboard/donor"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/login"))

    def test_bad_password_shows_error(self):
        self.client.get("/login")
        with self.client.session_transaction() as s:
            token = s["csrf_token"]
        response = self.client.post("/login", data={
            "email": "jamie@example.org", "password": "wrong", "csrf_token": token,
        })
        self.assertIn(b"Invalid email or password.", response.data)
        self.assertIn(b'role="alert"', response.data)


if __name__ == "__main__":
    unittest.main()
