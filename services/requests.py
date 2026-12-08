"""Request and reservation operations for nonprofit staff.

Every function takes the request's database connection (`db`) first.
Services raise the simple exceptions below; handlers turn them into messages.
"""

import logging
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from psycopg import errors

from queries import requests as queries
from timeutil import attach_local

log = logging.getLogger(__name__)

STATES = ("PENDING", "RESERVED", "COLLECTED", "CANCELLED", "REJECTED")
RESERVATION_STATES = ("RESERVED", "COLLECTED", "CANCELLED")
GRACE_PERIOD = timedelta(minutes=15)  # time after pick_window_end before a missed pickup is cancelled
MAX_NOTES_LENGTH = 500
MAX_QTY = Decimal("999999999.999")  # numeric(12,3)


class NotFound(Exception):
    pass


class ListingClosed(Exception):
    pass


class InactiveOrganization(ListingClosed):
    pass


class DuplicatePending(Exception):
    pass


class AlreadyReviewed(Exception):
    pass


class InsufficientQuantity(Exception):
    pass


class AlreadyCancelledOrCollected(Exception):
    def __init__(self, collected):
        super().__init__()
        self.collected = collected


class InvalidRequest(Exception):
    """The message is written for the user and is safe to show."""


# ---------------------------------------------------------------- input parsing


def parse_quantity(text):
    try:
        qty = Decimal((text or "").strip())
    except InvalidOperation:
        raise InvalidRequest("Enter the quantity as a number.") from None
    if not qty.is_finite() or qty <= 0:
        raise InvalidRequest("Quantity must be greater than 0.")
    if qty.as_tuple().exponent < -3:
        raise InvalidRequest("Quantity can have at most 3 decimal places.")
    if qty > MAX_QTY:
        raise InvalidRequest("Quantity is too large.")
    return qty


def parse_pickup(text):
    """Blank means no planned pickup.

    Expects the 'YYYY-MM-DDTHH:MM' browser format, typed in New York time.
    Returns a timezone-aware datetime.
    """
    text = (text or "").strip()
    if not text:
        return None
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        raise InvalidRequest("Enter the planned pickup as a date and time.") from None
    if value.tzinfo is not None:
        raise InvalidRequest("Enter the planned pickup as a date and time.")
    return attach_local(value)


def clean_notes(text):
    text = (text or "").strip()
    if len(text) > MAX_NOTES_LENGTH:
        raise InvalidRequest(f"Notes can be at most {MAX_NOTES_LENGTH} characters.")
    return text or None


def cancelled_by_label(account_type):
    """Describe the recorded cancellation actor for the delegate."""
    if account_type == "NONPROFIT_ADMIN":
        return "Cancelled by your organization"
    if account_type == "DONOR_STAFF":
        return "Cancelled by the donor"
    if account_type is None:
        return None
    return "Cancelled"


# --------------------------------------------------------------------- listings


def list_open_listings(db, *, future_only=False):
    return db.execute(queries.LIST_OPEN_LISTINGS, {"future_only": future_only}).fetchall()


def get_open_listing(db, listing_id):
    listing = db.execute(queries.GET_OPEN_LISTING, {"listing_id": listing_id}).fetchone()
    if listing is None:
        raise NotFound
    return listing


# --------------------------------------------------------------- create request


def _lock_organizations(db, listing_id, nonprofit_id):
    """SHARE blocks deactivation until the request or reservation is committed."""
    business = db.execute(queries.LOCK_LISTING_BUSINESS, {"listing_id": listing_id}).fetchone()
    nonprofit = db.execute(queries.LOCK_NONPROFIT, {"nonprofit_id": nonprofit_id}).fetchone()
    if business is None or nonprofit is None:
        raise NotFound
    if not business["is_active"] or not nonprofit["is_active"]:
        raise InactiveOrganization


def create_request(db, user, listing_id, qty_text, pickup_text, notes_text):
    """Check organization access and insert the request in one transaction.

    The nonprofit and account come from `user` (g.user), never from the form.
    """
    qty = parse_quantity(qty_text)
    pickup = parse_pickup(pickup_text)
    notes = clean_notes(notes_text)
    params = {
        "qty": qty,
        "pickup": pickup,
        "notes": notes,
        "listing_id": listing_id,
        "account_id": user["account_id"],
        "nonprofit_id": user["nonprofit_id"],
    }
    try:
        with db.transaction():
            _lock_organizations(db, listing_id, user["nonprofit_id"])
            # Keep the listing's unit and pickup window stable through the insert.
            db.execute(queries.LOCK_LISTING_FOR_REQUEST, {"listing_id": listing_id}).fetchone()
            row = db.execute(queries.CREATE_REQUEST, params).fetchone()
    except errors.UniqueViolation:
        raise DuplicatePending from None
    except (errors.RaiseException, errors.CheckViolation):
        raise InvalidRequest(
            "The request could not be saved. Check the details and try again."
        ) from None
    if row is not None:
        return row["request_id"]

    # Nothing was inserted. Look again only to choose a helpful message.
    listing = db.execute(
        queries.GET_LISTING_REQUEST_LIMITS,
        {"listing_id": listing_id},
    ).fetchone()
    if listing is None:
        raise NotFound
    if listing["listing_state"] != "OPEN" or not listing["window_open"]:
        raise ListingClosed
    if qty > listing["offered_qty"]:
        raise InvalidRequest("Quantity cannot be more than the amount offered.")
    raise InvalidRequest("The planned pickup must be inside the listing's pickup window.")


# ------------------------------------------------------------ delegate's requests


def count_my_requests_by_state(db, account_id):
    rows = db.execute(
        queries.COUNT_MY_REQUESTS_BY_STATE,
        {"account_id": account_id},
    ).fetchall()
    counts = {state: 0 for state in STATES}
    counts.update({row["state"]: row["n"] for row in rows})
    return counts


def list_my_requests(db, account_id, state=None, limit=None):
    return db.execute(
        queries.LIST_MY_REQUESTS,
        {"account_id": account_id, "state": state, "limit": limit},
    ).fetchall()


def get_my_request(db, account_id, request_id):
    """Return one of the delegate's own requests. Anyone else's raises NotFound."""
    row = db.execute(
        queries.GET_MY_REQUEST,
        {"request_id": request_id, "account_id": account_id},
    ).fetchone()
    if row is None:
        raise NotFound
    row["cancelled_label"] = (
        cancelled_by_label(row["cancelled_by_type"]) if row["cancelled_at"] else None
    )
    return row


# ------------------------------------------------------------ admin: org requests
# Every query below is scoped to the admin's nonprofit_id (from g.user).


def get_org_dashboard(db, nonprofit_id):
    """Counts for the admin dashboard. Overdue is derived: reserved, window ended."""
    return db.execute(
        queries.GET_ORG_DASHBOARD,
        {"nonprofit_id": nonprofit_id},
    ).fetchone()


def list_upcoming_pickups(db, nonprofit_id, limit=None):
    return db.execute(
        queries.LIST_UPCOMING_PICKUPS,
        {"nonprofit_id": nonprofit_id, "limit": limit},
    ).fetchall()


def list_org_requests(db, nonprofit_id, state=None):
    return db.execute(
        queries.LIST_ORG_REQUESTS,
        {"nonprofit_id": nonprofit_id, "state": state},
    ).fetchall()


def get_org_request(db, nonprofit_id, request_id):
    """Review-page data. Another nonprofit's request raises NotFound."""
    row = db.execute(
        queries.GET_ORG_REQUEST,
        {"request_id": request_id, "nonprofit_id": nonprofit_id},
    ).fetchone()
    if row is None:
        raise NotFound
    return row


# ------------------------------------------------------- admin: approve / reject


def _database_refused(error):
    """Turn a trigger/constraint error into a message the admin can read."""
    detail = (getattr(error.diag, "message_primary", None) or "").strip()
    message = "The database refused this change."
    return InvalidRequest(f"{message} ({detail[:200]})" if detail else message)


def approve_request(db, user, request_id, notes_text=""):
    """Approve a request and create its reservation in one transaction.

    Locks the request, both organizations, then the listing. The listing lock
    prevents overselling; organization locks serialize approval and deactivation.
    """
    notes = clean_notes(notes_text)
    try:
        with db.transaction():
            req = db.execute(
                queries.LOCK_REQUEST,
                {"request_id": request_id, "nonprofit_id": user["nonprofit_id"]},
            ).fetchone()
            if req is None:
                raise NotFound
            if req["decision"] is not None:
                raise AlreadyReviewed

            _lock_organizations(db, req["listing_id"], user["nonprofit_id"])
            listing = db.execute(queries.LOCK_LISTING, {"listing_id": req["listing_id"]}).fetchone()
            if listing is None:
                raise NotFound
            if listing["listing_state"] != "OPEN" or not listing["window_open"]:
                raise ListingClosed

            pickup = req["planned_pickup_at"]
            if pickup is not None and not (
                listing["pick_window_start"] <= pickup <= listing["pick_window_end"]
            ):
                raise InvalidRequest(
                    "The planned pickup no longer fits the listing's pickup window. "
                    "This request has not been approved."
                )

            reserved = db.execute(
                queries.RESERVED_QUANTITY, {"listing_id": req["listing_id"]}
            ).fetchone()["reserved"]
            if req["requested_qty"] > listing["offered_qty"] - reserved:
                raise InsufficientQuantity

            db.execute(
                queries.APPROVE_REQUEST,
                {
                    "reviewer_account_id": user["account_id"],
                    "notes": notes,
                    "request_id": request_id,
                },
            )
            db.execute(
                queries.CREATE_RESERVATION,
                {"request_id": request_id, "listing_id": req["listing_id"]},
            )
    except (errors.RaiseException, errors.CheckViolation, errors.UniqueViolation) as error:
        raise _database_refused(error) from None


def reject_request(db, user, request_id, notes_text=""):
    """Reject a request. Notes are required."""
    notes = clean_notes(notes_text)
    if notes is None:
        raise InvalidRequest("Enter a reason for rejecting this request.")
    try:
        with db.transaction():
            req = db.execute(
                queries.LOCK_REQUEST,
                {"request_id": request_id, "nonprofit_id": user["nonprofit_id"]},
            ).fetchone()
            if req is None:
                raise NotFound
            if req["decision"] is not None:
                raise AlreadyReviewed
            db.execute(
                queries.REJECT_REQUEST,
                {
                    "reviewer_account_id": user["account_id"],
                    "notes": notes,
                    "request_id": request_id,
                },
            )
    except (errors.RaiseException, errors.CheckViolation, errors.UniqueViolation) as error:
        raise _database_refused(error) from None


# ------------------------------------------------- admin: reservations and cancel


def list_org_reservations(db, nonprofit_id, state=None):
    return db.execute(
        queries.LIST_ORG_RESERVATIONS,
        {"nonprofit_id": nonprofit_id, "state": state},
    ).fetchall()


def cancel_reservation(db, user, res_id, reason_text):
    """Cancel one of the admin's nonprofit's active reservations.

    One guarded UPDATE: it only matches a reservation that is neither cancelled
    nor collected, so two cancels (or a cancel and a pickup) cannot both win.
    """
    reason = clean_notes(reason_text)
    if reason is None:
        raise InvalidRequest("Enter a reason for cancelling this reservation.")
    try:
        result = db.execute(
            queries.CANCEL_RESERVATION,
            {
                "reason": reason,
                "account_id": user["account_id"],
                "res_id": res_id,
                "nonprofit_id": user["nonprofit_id"],
            },
        )
    except (errors.RaiseException, errors.CheckViolation) as error:
        raise _database_refused(error) from None
    if result.rowcount == 1:
        return

    # Nothing changed. Find out why, only to choose the message.
    row = db.execute(
        queries.GET_RESERVATION_STATUS,
        {"res_id": res_id, "nonprofit_id": user["nonprofit_id"]},
    ).fetchone()
    if row is None:
        raise NotFound
    if row["picked_up_at"] is not None:
        raise AlreadyCancelledOrCollected(collected=True)
    if row["cancelled_at"] is not None:
        raise AlreadyCancelledOrCollected(collected=False)
    raise InvalidRequest("The reservation could not be cancelled. Reload the page and try again.")


# ------------------------------------------------------------------ lazy sweep


def sweep_missed_pickups(db):
    """Cancel reservations still uncollected GRACE_PERIOD after their pickup window ended.

    The system cancels with cancelled_by_account_id = NULL. The WHERE clause is the
    guard: a reservation collected or cancelled meanwhile is never touched.
    Returns the number of reservations cancelled.
    """
    result = db.execute(
        queries.SWEEP_MISSED_PICKUPS,
        {"grace_period": GRACE_PERIOD},
    )
    return result.rowcount


def run_sweep(db):
    """Sweep at the start of a page. A failed sweep is logged and must not break the page."""
    try:
        return sweep_missed_pickups(db)
    except errors.Error:
        log.exception("Missed-pickup sweep failed")
        return 0
