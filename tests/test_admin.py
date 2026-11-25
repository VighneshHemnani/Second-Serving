"""Admin-side tests. No database: the connection or the service layer is faked."""

import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import mock

from psycopg import errors

import app as app_module
from services import requests as svc
from test_plumbing import PASSWORD, fake_find_account

NOW = datetime(2030, 1, 1, 15, 0, tzinfo=timezone.utc)  # 10:00 EST
ADMIN = {"account_id": 3, "nonprofit_id": 1}

UPCOMING = {
    "request_id": 5, "requested_qty": Decimal("2.000"), "planned_pickup_at": NOW,
    "title": "Pasta trays", "unit": "tray", "pick_window_start": NOW, "pick_window_end": NOW,
    "delegate_name": "Jamie",
}
QUEUE_ROW = {
    "request_id": 5, "requested_qty": Decimal("2.000"), "submitted_at": NOW,
    "title": "Pasta trays", "unit": "tray", "delegate_name": "Jamie",
    "state": "PENDING", "is_overdue": False,
}
DETAIL = dict(
    QUEUE_ROW, planned_pickup_at=None, request_notes="<i>soon</i>", decision=None,
    reviewed_at=None, review_notes=None, listing_id=7, description="Cooked pasta",
    food_category="Prepared", offered_qty=Decimal("10.000"), listing_state="OPEN",
    pick_window_start=NOW, pick_window_end=NOW, window_open=True, business_name="Test Catering",
    available_qty=Decimal("1.000"), delegate_email="jamie@example.org", reviewer_name=None,
    res_id=None, reserved_at=None, picked_up_at=None, cancelled_at=None, cancellation_reason=None,
)


def cursor(row):
    result = mock.Mock()
    result.fetchone.return_value = row
    return result


def fake_db(*rows):
    """A connection whose execute() returns the given rows in order."""
    db = mock.MagicMock()
    db.execute.side_effect = [cursor(row) for row in rows]
    return db


REQUEST_ROW = {"request_id": 5, "listing_id": 7, "requested_qty": Decimal("2"), "decision": None}
OPEN_LISTING = {"listing_state": "OPEN", "offered_qty": Decimal("10"), "window_open": True}


class ApproveTests(unittest.TestCase):
    def test_success_runs_locks_in_order_then_writes(self):
        db = fake_db(REQUEST_ROW, OPEN_LISTING, {"reserved": Decimal("8")}, None, None)
        svc.approve_request(db, ADMIN, 5, "ok")
        sqls = [call.args[0] for call in db.execute.call_args_list]
        self.assertEqual(len(sqls), 5)
        self.assertIn("second_serving.request", sqls[0])
        self.assertIn("for update", sqls[0])
        self.assertIn("second_serving.food_listing", sqls[1])
        self.assertIn("for update", sqls[1])
        self.assertIn("second_serving.reservation", sqls[2])
        self.assertIn("update second_serving.request", sqls[3])
        self.assertIn("insert into second_serving.reservation", sqls[4])
        self.assertEqual(db.execute.call_args_list[0].args[1], (5, 1))  # scoped to the admin's nonprofit
        self.assertEqual(db.execute.call_args_list[3].args[1], (3, "ok", 5))
        self.assertEqual(db.execute.call_args_list[4].args[1], (5, 7))

    def test_exact_fit_is_allowed(self):
        db = fake_db(REQUEST_ROW, OPEN_LISTING, {"reserved": Decimal("8")}, None, None)
        svc.approve_request(db, ADMIN, 5)  # 2 requested, 10 - 8 left

    def assert_refused_without_writes(self, db, exception):
        with self.assertRaises(exception):
            svc.approve_request(db, ADMIN, 5)
        for call in db.execute.call_args_list:
            self.assertNotIn("update second_serving.request", call.args[0])
            self.assertNotIn("insert into", call.args[0])

    def test_other_nonprofits_request_is_not_found(self):
        self.assert_refused_without_writes(fake_db(None), svc.NotFound)

    def test_already_reviewed(self):
        db = fake_db(dict(REQUEST_ROW, decision="APPROVED"))
        self.assert_refused_without_writes(db, svc.AlreadyReviewed)

    def test_listing_closed_or_window_ended(self):
        for listing in (dict(OPEN_LISTING, listing_state="CLOSED"), dict(OPEN_LISTING, window_open=False)):
            with self.subTest(listing=listing):
                self.assert_refused_without_writes(fake_db(REQUEST_ROW, listing), svc.ListingClosed)

    def test_not_enough_quantity(self):
        db = fake_db(REQUEST_ROW, OPEN_LISTING, {"reserved": Decimal("8.001")})
        self.assert_refused_without_writes(db, svc.InsufficientQuantity)

    def test_trigger_error_becomes_readable_message(self):
        db = fake_db(REQUEST_ROW, OPEN_LISTING, {"reserved": Decimal("0")})
        db.execute.side_effect = list(db.execute.side_effect) + [errors.RaiseException("boom")]
        with self.assertRaisesRegex(svc.InvalidRequest, "database refused"):
            svc.approve_request(db, ADMIN, 5)

    def test_notes_too_long(self):
        with self.assertRaises(svc.InvalidRequest):
            svc.approve_request(fake_db(), ADMIN, 5, "x" * 501)


class RejectTests(unittest.TestCase):
    def test_notes_required(self):
        db = fake_db()
        for text in ("", "   "):
            with self.subTest(text=text), self.assertRaisesRegex(svc.InvalidRequest, "reason"):
                svc.reject_request(db, ADMIN, 5, text)
        db.execute.assert_not_called()

    def test_success(self):
        db = fake_db(REQUEST_ROW, None)
        svc.reject_request(db, ADMIN, 5, "Not needed")
        sqls = [call.args[0] for call in db.execute.call_args_list]
        self.assertIn("for update", sqls[0])
        self.assertIn("'REJECTED'", sqls[1])
        self.assertEqual(db.execute.call_args_list[1].args[1], (3, "Not needed", 5))

    def test_not_found_and_already_reviewed(self):
        with self.assertRaises(svc.NotFound):
            svc.reject_request(fake_db(None), ADMIN, 5, "no")
        with self.assertRaises(svc.AlreadyReviewed):
            svc.reject_request(fake_db(dict(REQUEST_ROW, decision="REJECTED")), ADMIN, 5, "no")

    def test_check_violation_becomes_readable_message(self):
        db = fake_db(REQUEST_ROW)
        db.execute.side_effect = list(db.execute.side_effect) + [errors.CheckViolation("bad")]
        with self.assertRaisesRegex(svc.InvalidRequest, "database refused"):
            svc.reject_request(db, ADMIN, 5, "no")


RESERVATION_ROW = {
    "res_id": 11, "reserved_at": NOW, "picked_up_at": None, "cancelled_at": None,
    "cancellation_reason": None, "request_id": 5, "requested_qty": Decimal("2.000"),
    "planned_pickup_at": None, "title": "Pasta trays", "unit": "tray",
    "pick_window_start": NOW, "pick_window_end": NOW, "delegate_name": "Jamie",
    "cancelled_by_name": None, "state": "RESERVED", "is_overdue": True,
}


def result(rowcount=0, row=None):
    out = mock.Mock(rowcount=rowcount)
    out.fetchone.return_value = row
    return out


class SweepTests(unittest.TestCase):
    def test_grace_period_is_fifteen_minutes(self):
        self.assertEqual(svc.GRACE_PERIOD, timedelta(minutes=15))

    def test_sweep_sql_and_params(self):
        db = mock.Mock()
        db.execute.return_value = result(rowcount=2)
        self.assertEqual(svc.sweep_missed_pickups(db), 2)
        sql, params = db.execute.call_args.args
        self.assertEqual(params, (svc.GRACE_PERIOD,))
        for fragment in ("cancelled_at is null", "picked_up_at is null", "'Missed pickup'",
                         "cancelled_by_account_id = null", "pick_window_end + %s < now()"):
            self.assertIn(fragment, sql)

    def test_failed_sweep_does_not_break_the_page(self):
        db = mock.Mock()
        db.execute.side_effect = errors.RaiseException("boom")
        with self.assertLogs("services.requests", level="ERROR"):
            self.assertEqual(svc.run_sweep(db), 0)


class CancelTests(unittest.TestCase):
    def test_success_records_admin_and_scopes_to_nonprofit(self):
        db = mock.Mock()
        db.execute.return_value = result(rowcount=1)
        svc.cancel_reservation(db, ADMIN, 11, "  Donor closed  ")
        sql, params = db.execute.call_args.args
        self.assertEqual(params, ("Donor closed", 3, 11, 1))
        self.assertIn("cancelled_at is null", sql)
        self.assertIn("picked_up_at is null", sql)
        self.assertEqual(db.execute.call_count, 1)

    def test_reason_required(self):
        db = mock.Mock()
        for text in ("", "   "):
            with self.subTest(text=text), self.assertRaisesRegex(svc.InvalidRequest, "reason"):
                svc.cancel_reservation(db, ADMIN, 11, text)
        db.execute.assert_not_called()

    def test_collected_and_already_cancelled_and_missing(self):
        cases = (
            ({"cancelled_at": None, "picked_up_at": NOW}, True),
            ({"cancelled_at": NOW, "picked_up_at": None}, False),
        )
        for row, collected in cases:
            with self.subTest(collected=collected):
                db = mock.Mock()
                db.execute.side_effect = [result(0), result(row=row)]
                with self.assertRaises(svc.AlreadyCancelledOrCollected) as caught:
                    svc.cancel_reservation(db, ADMIN, 11, "why")
                self.assertEqual(caught.exception.collected, collected)
        db = mock.Mock()
        db.execute.side_effect = [result(0), result(row=None)]
        with self.assertRaises(svc.NotFound):
            svc.cancel_reservation(db, ADMIN, 11, "why")

    def test_trigger_error_becomes_readable_message(self):
        db = mock.Mock()
        db.execute.side_effect = errors.CheckViolation("nope")
        with self.assertRaisesRegex(svc.InvalidRequest, "database refused"):
            svc.cancel_reservation(db, ADMIN, 11, "why")

    def test_reservation_list_is_scoped(self):
        db = mock.Mock()
        svc.list_org_reservations(db, 1, state="RESERVED")
        self.assertEqual(db.execute.call_args.args[1], {"nonprofit_id": 1, "state": "RESERVED"})


class ReadQueryTests(unittest.TestCase):
    def test_queries_are_scoped_to_the_nonprofit(self):
        db = mock.Mock()
        db.execute.return_value.fetchone.return_value = {"x": 1}
        svc.get_org_dashboard(db, 1)
        self.assertEqual(db.execute.call_args.args[1], (1,))
        svc.list_upcoming_pickups(db, 1, limit=5)
        self.assertEqual(db.execute.call_args.args[1], (1, 5))
        svc.list_org_requests(db, 1, state="PENDING")
        self.assertEqual(db.execute.call_args.args[1], {"nonprofit_id": 1, "state": "PENDING"})
        svc.get_org_request(db, 1, 5)
        self.assertEqual(db.execute.call_args.args[1], (5, 1))

    def test_other_nonprofits_request_is_not_found(self):
        db = mock.Mock()
        db.execute.return_value.fetchone.return_value = None
        with self.assertRaises(svc.NotFound):
            svc.get_org_request(db, 1, 5)


class RouteTests(unittest.TestCase):
    def setUp(self):
        for patcher in (
            mock.patch.object(app_module, "find_account", fake_find_account),
            mock.patch("blueprints.nonprofit_admin.get_db", return_value=mock.Mock()),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        app = app_module.create_app({"SECRET_KEY": "t", "DATABASE_URL": "postgresql://unused", "TESTING": True})
        self.client = app.test_client()

    def login(self, email="taylor@example.org"):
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

    def test_pages_render(self):
        self.patch_service("get_org_dashboard", return_value={"pending": 2, "upcoming": 1, "overdue": 3})
        self.patch_service("list_upcoming_pickups", return_value=[UPCOMING])
        self.patch_service("list_org_requests", return_value=[QUEUE_ROW])
        self.patch_service("get_org_request", return_value=DETAIL)
        self.login()
        for path in ("/dashboard/nonprofit-admin", "/org/requests", "/org/requests?state=PENDING",
                     "/org/requests/5"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        dashboard = self.client.get("/dashboard/nonprofit-admin").data
        self.assertIn(b"Pending requests</a>: 2", dashboard)
        self.assertIn(b"Overdue pickups: 3", dashboard)
        self.assertIn(b"2030-01-01 10:00 EST", dashboard)  # New York time
        review = self.client.get("/org/requests/5").data
        self.assertIn(b"1 tray", review)  # available now
        self.assertIn(b"jamie@example.org", review)
        self.assertIn(b"No specific time given", review)
        self.assertIn(b"&lt;i&gt;soon&lt;/i&gt;", review)  # notes are escaped
        self.assertIn(b"approval will be refused", review)  # 2 requested, 1 available
        self.assertIn(b"/org/requests/5/approve", review)
        self.assertIn(b"/org/requests/5/reject", review)
        self.assertIn(b"/org/requests", self.client.get("/org/requests").data)  # nav link

    def test_reviewed_request_has_no_forms(self):
        self.patch_service("get_org_request", return_value=dict(DETAIL, decision="APPROVED", reviewer_name="Taylor"))
        self.login()
        review = self.client.get("/org/requests/5").data
        self.assertNotIn(b"/approve", review)
        self.assertIn(b"Taylor", review)

    def test_unknown_state_and_other_orgs_ids_are_404(self):
        self.patch_service("list_org_requests", return_value=[])
        self.patch_service("get_org_request", side_effect=svc.NotFound)
        self.patch_service("approve_request", side_effect=svc.NotFound)
        self.patch_service("reject_request", side_effect=svc.NotFound)
        token = self.login()
        self.assertEqual(self.client.get("/org/requests?state=BOGUS").status_code, 404)
        self.assertEqual(self.client.get("/org/requests?state=pending").status_code, 404)
        self.assertEqual(self.client.get("/org/requests/999").status_code, 404)
        for action in ("approve", "reject"):
            response = self.client.post(f"/org/requests/999/{action}", data={"csrf_token": token})
            self.assertEqual(response.status_code, 404)

    def test_other_roles_are_blocked(self):
        self.login("jamie@example.org")
        for path in ("/org/requests", "/org/requests/5", "/dashboard/nonprofit-admin"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 403)
        response = self.client.post("/org/requests/5/approve", data={"csrf_token": "test-token"})
        self.assertEqual(response.status_code, 403)

    def test_review_outcomes_show_clear_messages(self):
        self.patch_service("get_org_request", return_value=DETAIL)
        token = self.login()
        cases = (
            ("approve", None, b"Request approved. A reservation was created."),
            ("reject", None, b"Request rejected."),
            ("approve", svc.AlreadyReviewed, b"already been reviewed"),
            ("approve", svc.ListingClosed, b"closed or its pickup window has ended"),
            ("approve", svc.InsufficientQuantity, b"not enough quantity"),
            ("approve", svc.InvalidRequest("The database refused this change. (nope)"), b"database refused"),
            ("reject", svc.InvalidRequest("Enter a reason for rejecting this request."), b"Enter a reason"),
        )
        for action, error, expected in cases:
            with self.subTest(action=action, error=error):
                self.patch_service(f"{action}_request", side_effect=error)
                response = self.client.post(
                    f"/org/requests/5/{action}", data={"csrf_token": token, "review_notes": "x"},
                    follow_redirects=True)
                self.assertEqual(response.status_code, 200)
                self.assertIn(expected, response.data)

    def test_reservations_page(self):
        cancelled = dict(RESERVATION_ROW, res_id=12, state="CANCELLED", is_overdue=False, cancelled_at=NOW,
                         cancellation_reason="Missed pickup")
        self.patch_service("list_org_reservations", return_value=[RESERVATION_ROW, cancelled])
        self.login()
        page = self.client.get("/org/reservations").data
        self.assertIn(b"[Overdue]", page)
        self.assertIn(b"/org/reservations/11/cancel", page)
        self.assertNotIn(b"/org/reservations/12/cancel", page)  # cancelled rows have no cancel form
        self.assertIn(b"Reason: Missed pickup", page)
        self.assertIn(b"by the system", page)
        self.assertIn(b"/org/reservations", page)  # nav link
        self.assertEqual(self.client.get("/org/reservations?state=CANCELLED").status_code, 200)
        self.assertEqual(self.client.get("/org/reservations?state=PENDING").status_code, 404)
        self.assertEqual(self.client.get("/org/reservations?state=BOGUS").status_code, 404)

    def test_cancel_outcomes(self):
        token = self.login()
        cases = (
            (None, b"Reservation cancelled"),
            (svc.AlreadyCancelledOrCollected(collected=True), b"already been collected"),
            (svc.AlreadyCancelledOrCollected(collected=False), b"already cancelled"),
            (svc.InvalidRequest("Enter a reason for cancelling this reservation."), b"Enter a reason"),
        )
        self.patch_service("list_org_reservations", return_value=[])
        for error, expected in cases:
            with self.subTest(error=error):
                self.patch_service("cancel_reservation", side_effect=error)
                response = self.client.post(
                    "/org/reservations/11/cancel",
                    data={"csrf_token": token, "cancellation_reason": "x"}, follow_redirects=True)
                self.assertEqual(response.status_code, 200)
                self.assertIn(expected, response.data)
        self.patch_service("cancel_reservation", side_effect=svc.NotFound)
        response = self.client.post("/org/reservations/999/cancel", data={"csrf_token": token})
        self.assertEqual(response.status_code, 404)

    def test_sweep_runs_on_every_admin_reservation_page(self):
        self.patch_service("get_org_dashboard", return_value={"pending": 0, "upcoming": 0, "overdue": 0})
        self.patch_service("list_upcoming_pickups", return_value=[])
        self.patch_service("list_org_requests", return_value=[])
        self.patch_service("get_org_request", return_value=DETAIL)
        self.patch_service("list_org_reservations", return_value=[])
        sweep = mock.Mock()
        self.patch_service("run_sweep", new=sweep)
        self.login()
        for path in ("/dashboard/nonprofit-admin", "/org/requests", "/org/requests/5", "/org/reservations"):
            with self.subTest(path=path):
                sweep.reset_mock()
                self.assertEqual(self.client.get(path).status_code, 200)
                sweep.assert_called_once()

    def test_other_roles_cannot_cancel(self):
        self.login("jamie@example.org")
        response = self.client.post("/org/reservations/11/cancel", data={"csrf_token": "test-token"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/org/reservations").status_code, 403)

    def test_post_without_csrf_is_rejected(self):
        self.login()
        self.assertEqual(self.client.post("/org/requests/5/approve").status_code, 400)


if __name__ == "__main__":
    unittest.main()
