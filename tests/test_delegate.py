"""Delegate-side tests. No database: the service layer or the connection is faked."""

import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest import mock

import app as app_module
from filters import format_dt
from services import requests as svc
from timeutil import APP_TZ
from test_plumbing import PASSWORD, fake_find_account

NOW = datetime(2030, 1, 1, 12, 0)

LISTING = {
    "listing_id": 7, "title": "Pasta trays", "description": "Cooked pasta",
    "food_category": "Prepared", "unit": "tray", "offered_qty": Decimal("12.500"),
    "available_qty": Decimal("10.000"), "pick_window_start": NOW, "pick_window_end": NOW,
    "business_name": "Test Catering",
}
REQUEST_ROW = {
    "request_id": 5, "requested_qty": Decimal("2.000"), "submitted_at": NOW,
    "title": "Pasta trays", "unit": "tray", "pick_window_end": NOW,
    "state": "RESERVED", "is_overdue": True,
}
DETAIL = dict(
    REQUEST_ROW, planned_pickup_at=None, request_notes="<b>hi</b>", decision="APPROVED",
    reviewed_at=NOW, review_notes="ok", pick_window_start=NOW, business_name="Test Catering",
    res_id=3, reserved_at=NOW, picked_up_at=None, cancelled_at=NOW,
    cancellation_reason="Missed pickup", cancelled_by_type=None,
    cancelled_label="Cancelled automatically (missed pickup)",
)


class ParsingTests(unittest.TestCase):
    def test_quantity_accepts_valid_decimals(self):
        self.assertEqual(svc.parse_quantity(" 2.5 "), Decimal("2.5"))
        self.assertEqual(svc.parse_quantity("0.001"), Decimal("0.001"))

    def test_quantity_rejects_bad_values(self):
        for text in ("", "abc", "0", "-1", "1.2345", "NaN", "Infinity", "1000000000"):
            with self.subTest(text=text), self.assertRaises(svc.InvalidRequest):
                svc.parse_quantity(text)

    def test_pickup(self):
        self.assertIsNone(svc.parse_pickup("  "))
        winter = svc.parse_pickup("2030-01-01T10:00")
        self.assertEqual(winter, datetime(2030, 1, 1, 15, 0, tzinfo=timezone.utc))  # EST = UTC-5
        summer = svc.parse_pickup("2030-07-01T10:00")
        self.assertEqual(summer, datetime(2030, 7, 1, 14, 0, tzinfo=timezone.utc))  # EDT = UTC-4
        for text in ("tomorrow", "2030-01-01T09:30+02:00"):
            with self.subTest(text=text), self.assertRaises(svc.InvalidRequest):
                svc.parse_pickup(text)

    def test_display_converts_utc_to_new_york(self):
        self.assertEqual(format_dt(datetime(2030, 1, 1, 15, 0, tzinfo=timezone.utc)), "2030-01-01 10:00 EST")
        self.assertEqual(format_dt(datetime(2030, 7, 1, 14, 0, tzinfo=timezone.utc)), "2030-07-01 10:00 EDT")
        self.assertEqual(format_dt(datetime(2030, 1, 1, 15, 0)), "2030-01-01 10:00 EST")  # naive = UTC
        self.assertEqual(format_dt(None), "")

    def test_notes(self):
        self.assertIsNone(svc.clean_notes("   "))
        self.assertEqual(svc.clean_notes(" hi "), "hi")
        with self.assertRaises(svc.InvalidRequest):
            svc.clean_notes("x" * 501)

    def test_cancelled_by_label(self):
        self.assertEqual(svc.cancelled_by_label("NONPROFIT_ADMIN"), "Cancelled by your organization")
        self.assertEqual(svc.cancelled_by_label("DONOR_STAFF"), "Cancelled by the donor")
        self.assertEqual(svc.cancelled_by_label(None), "Cancelled automatically (missed pickup)")


class CreateRequestSqlTests(unittest.TestCase):
    """Check what create_request sends and how it reacts, using a fake connection."""

    USER = {"account_id": 2, "nonprofit_id": 9}

    def fake_db(self, *results):
        db = mock.Mock()
        db.execute.return_value.fetchone.side_effect = list(results)
        return db

    def test_success_uses_user_ids_not_form_values(self):
        db = self.fake_db({"request_id": 41})
        self.assertEqual(svc.create_request(db, self.USER, 7, "2", "", ""), 41)
        params = db.execute.call_args.args[1]
        self.assertEqual((params["account_id"], params["nonprofit_id"]), (2, 9))
        self.assertIs(params["pickup"], None)
        self.assertEqual(params["qty"], Decimal("2"))

    def test_pickup_is_sent_as_new_york_time(self):
        db = self.fake_db({"request_id": 41})
        svc.create_request(db, self.USER, 7, "2", "2030-01-01T10:00", "")
        pickup = db.execute.call_args.args[1]["pickup"]
        self.assertEqual(pickup.tzinfo, APP_TZ)
        self.assertEqual(pickup.astimezone(timezone.utc).hour, 15)

    def test_closed_listing(self):
        db = self.fake_db(None, {"listing_state": "CLOSED", "offered_qty": Decimal(5), "window_open": True})
        with self.assertRaises(svc.ListingClosed):
            svc.create_request(db, self.USER, 7, "2", "", "")

    def test_missing_listing(self):
        with self.assertRaises(svc.NotFound):
            svc.create_request(self.fake_db(None, None), self.USER, 7, "2", "", "")

    def test_too_much(self):
        db = self.fake_db(None, {"listing_state": "OPEN", "offered_qty": Decimal(5), "window_open": True})
        with self.assertRaisesRegex(svc.InvalidRequest, "more than the amount offered"):
            svc.create_request(db, self.USER, 7, "6", "", "")

    def test_pickup_outside_window(self):
        db = self.fake_db(None, {"listing_state": "OPEN", "offered_qty": Decimal(5), "window_open": True})
        with self.assertRaisesRegex(svc.InvalidRequest, "pickup window"):
            svc.create_request(db, self.USER, 7, "2", "2030-01-01T09:30", "")

    def test_duplicate_pending(self):
        from psycopg import errors
        db = mock.Mock()
        db.execute.side_effect = errors.UniqueViolation("duplicate")
        with self.assertRaises(svc.DuplicatePending):
            svc.create_request(db, self.USER, 7, "2", "", "")


class RouteTests(unittest.TestCase):
    def setUp(self):
        for patcher in (
            mock.patch.object(app_module, "find_account", fake_find_account),
            mock.patch("blueprints.delegate.get_db", return_value=mock.Mock()),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        app = app_module.create_app({"SECRET_KEY": "t", "DATABASE_URL": "postgresql://unused", "TESTING": True})
        self.client = app.test_client()

    def login(self, email="jamie@example.org"):
        self.client.get("/login")
        with self.client.session_transaction() as s:
            token = s["csrf_token"]
        self.client.post("/login", data={"email": email, "password": PASSWORD, "csrf_token": token})
        with self.client.session_transaction() as s:  # login clears the session
            s["csrf_token"] = "test-token"
        return "test-token"

    def patch_service(self, name, **kwargs):
        patcher = mock.patch.object(svc, name, **kwargs)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_pages_render_for_delegate(self):
        self.patch_service("count_my_requests_by_state", return_value={s: 1 for s in svc.STATES})
        self.patch_service("list_my_requests", return_value=[REQUEST_ROW])
        self.patch_service("list_open_listings", return_value=[LISTING])
        self.patch_service("get_open_listing", return_value=LISTING)
        self.patch_service("get_my_request", return_value=DETAIL)
        self.login()
        for path in ("/dashboard/delegate", "/listings", "/listings/7", "/my/requests",
                     "/my/requests?state=PENDING", "/my/requests/5"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        page = self.client.get("/my/requests/5").data
        self.assertIn(b"[Overdue]", page)
        self.assertIn(b"Cancelled automatically (missed pickup)", page)
        self.assertIn(b"&lt;b&gt;hi&lt;/b&gt;", page)  # notes are escaped
        self.assertIn(b"12.5 tray", self.client.get("/listings/7").data)

    def test_unknown_state_and_other_peoples_ids_are_404(self):
        self.patch_service("list_my_requests", return_value=[])
        self.patch_service("get_my_request", side_effect=svc.NotFound)
        self.patch_service("get_open_listing", side_effect=svc.NotFound)
        self.login()
        self.assertEqual(self.client.get("/my/requests?state=BOGUS").status_code, 404)
        self.assertEqual(self.client.get("/my/requests/999").status_code, 404)
        self.assertEqual(self.client.get("/listings/999").status_code, 404)

    def test_other_roles_are_blocked(self):
        self.login("taylor@example.org")
        for path in ("/listings", "/my/requests", "/dashboard/delegate"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 403)

    def test_create_request_outcomes(self):
        self.patch_service("get_open_listing", return_value=LISTING)
        token = self.login()
        post = lambda: self.client.post(  # noqa: E731
            "/listings/7/requests", data={"csrf_token": token, "requested_qty": "2"})

        self.patch_service("create_request", return_value=41)
        response = post()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/my/requests/41"))

        for error, location in ((svc.DuplicatePending, "/listings/7"), (svc.ListingClosed, "/listings")):
            self.patch_service("create_request", side_effect=error)
            response = post()
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.headers["Location"].endswith(location))

        self.patch_service("create_request", side_effect=svc.InvalidRequest("Quantity must be greater than 0."))
        response = post()
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Quantity must be greater than 0.", response.data)
        self.assertIn(b'value="2"', response.data)  # form keeps what was typed

    def test_sweep_runs_on_every_delegate_reservation_page(self):
        self.patch_service("count_my_requests_by_state", return_value={s: 0 for s in svc.STATES})
        self.patch_service("list_my_requests", return_value=[])
        self.patch_service("get_my_request", return_value=DETAIL)
        sweep = mock.Mock()
        self.patch_service("run_sweep", new=sweep)
        self.login()
        for path in ("/dashboard/delegate", "/my/requests", "/my/requests/5"):
            with self.subTest(path=path):
                sweep.reset_mock()
                self.assertEqual(self.client.get(path).status_code, 200)
                sweep.assert_called_once()

    def test_cancellation_who_and_why_for_each_canceller(self):
        self.login()
        cases = (
            ("NONPROFIT_ADMIN", b"Cancelled by your organization", "Donor closed"),
            ("DONOR_STAFF", b"Cancelled by the donor", "Out of stock"),
            (None, b"Cancelled automatically (missed pickup)", "Missed pickup"),
        )
        for account_type, label, reason in cases:
            with self.subTest(account_type=account_type):
                row = dict(DETAIL, state="CANCELLED", cancellation_reason=reason,
                           cancelled_label=svc.cancelled_by_label(account_type))
                self.patch_service("get_my_request", return_value=row)
                page = self.client.get("/my/requests/5").data
                self.assertIn(label, page)
                self.assertIn(reason.encode(), page)

    def test_post_without_csrf_is_rejected(self):
        self.login()
        self.assertEqual(self.client.post("/listings/7/requests", data={"requested_qty": "2"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
