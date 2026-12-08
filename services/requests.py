"""SQL for the nonprofit side. Handlers stay thin and call these functions.

Every function takes the request's database connection (`db`) first.
Services raise the simple exceptions below; handlers turn them into messages.
"""

import logging
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from psycopg import errors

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

_OPEN_LISTING_SELECT = """
    select l.listing_id, l.title, l.description, l.food_category, l.unit,
           l.offered_qty, l.pick_window_start, l.pick_window_end,
           b.business_name,
           coalesce(a.available_qty, l.offered_qty) as available_qty
      from second_serving.food_listing as l
      join second_serving.business as b on b.business_id = l.business_id
      left join second_serving.listing_availability as a on a.listing_id = l.listing_id
     where b.is_active and l.listing_state = 'OPEN' and l.pick_window_end > now()
"""


def list_open_listings(db):
    query = _OPEN_LISTING_SELECT + " order by l.pick_window_start, l.listing_id"
    return db.execute(query).fetchall()


def get_open_listing(db, listing_id):
    query = _OPEN_LISTING_SELECT + " and l.listing_id = %s"
    listing = db.execute(query, (listing_id,)).fetchone()
    if listing is None:
        raise NotFound
    return listing


# --------------------------------------------------------------- create request

_INSERT_REQUEST = """
    insert into second_serving.request
        (requested_qty, submitted_at, planned_pickup_at, request_notes,
         submitted_by_account_id, nonprofit_id, listing_id)
    select %(qty)s::numeric, now(), %(pickup)s::timestamptz, %(notes)s::text,
           %(account_id)s, %(nonprofit_id)s, l.listing_id
      from second_serving.food_listing as l
     where l.listing_id = %(listing_id)s
       and l.listing_state = 'OPEN'
       and l.pick_window_end > now()
       and %(qty)s::numeric > 0
       and %(qty)s::numeric <= l.offered_qty
       and (%(pickup)s::timestamptz is null
            or (%(pickup)s::timestamptz >= l.pick_window_start
                and %(pickup)s::timestamptz <= l.pick_window_end))
    returning request_id
"""


def _lock_organizations(db, listing_id, nonprofit_id):
    """SHARE blocks deactivation until the request or reservation is committed."""
    business = db.execute("""
        select b.is_active from second_serving.business as b
        join second_serving.food_listing as l on l.business_id = b.business_id
        where l.listing_id = %s for share of b
    """, (listing_id,)).fetchone()
    nonprofit = db.execute("select is_active from second_serving.nonprofit where nonprofit_id = %s for share", (nonprofit_id,)).fetchone()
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
        "qty": qty, "pickup": pickup, "notes": notes, "listing_id": listing_id,
        "account_id": user["account_id"], "nonprofit_id": user["nonprofit_id"],
    }
    try:
        with db.transaction():
            _lock_organizations(db, listing_id, user["nonprofit_id"])
            # Keep the listing's unit and pickup window stable through the insert.
            db.execute("select listing_id from second_serving.food_listing where listing_id = %s for share", (listing_id,)).fetchone()
            row = db.execute(_INSERT_REQUEST, params).fetchone()
    except errors.UniqueViolation:
        raise DuplicatePending from None
    except (errors.RaiseException, errors.CheckViolation):
        raise InvalidRequest("The request could not be saved. Check the details and try again.") from None
    if row is not None:
        return row["request_id"]

    # Nothing was inserted. Look again only to choose a helpful message.
    listing = db.execute(
        """select listing_state, offered_qty, pick_window_end > now() as window_open
             from second_serving.food_listing where listing_id = %s""",
        (listing_id,),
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
        """select s.state::text as state, count(*) as n
             from second_serving.request as r
             join second_serving.request_status as s on s.request_id = r.request_id
            where r.submitted_by_account_id = %s
            group by s.state""",
        (account_id,),
    ).fetchall()
    counts = {state: 0 for state in STATES}
    counts.update({row["state"]: row["n"] for row in rows})
    return counts


def list_my_requests(db, account_id, state=None, limit=None):
    return db.execute(
        """select r.request_id, r.requested_qty, r.submitted_at,
                  l.title, l.unit, l.pick_window_end,
                  s.state::text as state,
                  (s.state::text = 'RESERVED' and l.pick_window_end < now()) as is_overdue
             from second_serving.request as r
             join second_serving.request_status as s on s.request_id = r.request_id
             join second_serving.food_listing as l on l.listing_id = r.listing_id
            where r.submitted_by_account_id = %(account_id)s
              and (%(state)s::text is null or s.state::text = %(state)s::text)
            order by r.submitted_at desc, r.request_id desc
            limit %(limit)s""",
        {"account_id": account_id, "state": state, "limit": limit},
    ).fetchall()


def get_my_request(db, account_id, request_id):
    """Return one of the delegate's own requests. Anyone else's raises NotFound."""
    row = db.execute(
        """select r.request_id, r.requested_qty, r.submitted_at, r.planned_pickup_at,
                  r.request_notes, r.decision, r.reviewed_at, r.review_notes,
                  l.title, l.unit, l.pick_window_start, l.pick_window_end,
                  b.business_name,
                  s.state::text as state,
                  (s.state::text = 'RESERVED' and l.pick_window_end < now()) as is_overdue,
                  v.res_id, v.reserved_at, v.picked_up_at,
                  v.cancelled_at, v.cancellation_reason,
                  ca.account_type as cancelled_by_type
             from second_serving.request as r
             join second_serving.request_status as s on s.request_id = r.request_id
             join second_serving.food_listing as l on l.listing_id = r.listing_id
             join second_serving.business as b on b.business_id = l.business_id
             left join second_serving.reservation as v on v.request_id = r.request_id
             left join second_serving.account as ca on ca.account_id = v.cancelled_by_account_id
            where r.request_id = %s and r.submitted_by_account_id = %s""",
        (request_id, account_id),
    ).fetchone()
    if row is None:
        raise NotFound
    row["cancelled_label"] = cancelled_by_label(row["cancelled_by_type"]) if row["cancelled_at"] else None
    return row


# ------------------------------------------------------------ admin: org requests
# Every query below is scoped to the admin's nonprofit_id (from g.user).

def get_org_dashboard(db, nonprofit_id):
    """Counts for the admin dashboard. Overdue is derived: reserved, window ended."""
    return db.execute(
        """select count(*) filter (where s.state::text = 'PENDING') as pending,
                  count(*) filter (where s.state::text = 'RESERVED'
                                   and l.pick_window_end >= now()) as upcoming,
                  count(*) filter (where s.state::text = 'RESERVED'
                                   and l.pick_window_end < now()) as overdue
             from second_serving.request as r
             join second_serving.request_status as s on s.request_id = r.request_id
             join second_serving.food_listing as l on l.listing_id = r.listing_id
            where r.nonprofit_id = %s""",
        (nonprofit_id,),
    ).fetchone()


def list_upcoming_pickups(db, nonprofit_id, limit=None):
    return db.execute(
        """select r.request_id, r.requested_qty, r.planned_pickup_at,
                  l.title, l.unit, l.pick_window_start, l.pick_window_end,
                  d.name as delegate_name
             from second_serving.request as r
             join second_serving.request_status as s on s.request_id = r.request_id
             join second_serving.food_listing as l on l.listing_id = r.listing_id
             join second_serving.account as d on d.account_id = r.submitted_by_account_id
            where r.nonprofit_id = %s
              and s.state::text = 'RESERVED' and l.pick_window_end >= now()
            order by l.pick_window_start, r.request_id
            limit %s""",
        (nonprofit_id, limit),
    ).fetchall()


def list_org_requests(db, nonprofit_id, state=None):
    return db.execute(
        """select r.request_id, r.requested_qty, r.submitted_at,
                  l.title, l.unit, d.name as delegate_name,
                  s.state::text as state,
                  (s.state::text = 'RESERVED' and l.pick_window_end < now()) as is_overdue
             from second_serving.request as r
             join second_serving.request_status as s on s.request_id = r.request_id
             join second_serving.food_listing as l on l.listing_id = r.listing_id
             join second_serving.account as d on d.account_id = r.submitted_by_account_id
            where r.nonprofit_id = %(nonprofit_id)s
              and (%(state)s::text is null or s.state::text = %(state)s::text)
            order by r.submitted_at desc, r.request_id desc""",
        {"nonprofit_id": nonprofit_id, "state": state},
    ).fetchall()


def get_org_request(db, nonprofit_id, request_id):
    """Review-page data. Another nonprofit's request raises NotFound."""
    row = db.execute(
        """select r.request_id, r.requested_qty, r.submitted_at, r.planned_pickup_at,
                  r.request_notes, r.decision, r.reviewed_at, r.review_notes,
                  l.listing_id, l.title, l.description, l.food_category, l.unit,
                  l.offered_qty, l.listing_state, l.pick_window_start, l.pick_window_end,
                  (l.pick_window_end > now()) as window_open,
                  b.business_name,
                  coalesce(a.available_qty, l.offered_qty) as available_qty,
                  d.name as delegate_name, d.email as delegate_email,
                  rv.name as reviewer_name,
                  s.state::text as state,
                  (s.state::text = 'RESERVED' and l.pick_window_end < now()) as is_overdue,
                  v.res_id, v.reserved_at, v.picked_up_at,
                  v.cancelled_at, v.cancellation_reason
             from second_serving.request as r
             join second_serving.request_status as s on s.request_id = r.request_id
             join second_serving.food_listing as l on l.listing_id = r.listing_id
             join second_serving.business as b on b.business_id = l.business_id
             join second_serving.account as d on d.account_id = r.submitted_by_account_id
             left join second_serving.listing_availability as a on a.listing_id = l.listing_id
             left join second_serving.account as rv on rv.account_id = r.reviewer_account_id
             left join second_serving.reservation as v on v.request_id = r.request_id
            where r.request_id = %s and r.nonprofit_id = %s""",
        (request_id, nonprofit_id),
    ).fetchone()
    if row is None:
        raise NotFound
    return row


# ------------------------------------------------------- admin: approve / reject

_LOCK_REQUEST = """
    select request_id, listing_id, requested_qty, decision, planned_pickup_at
      from second_serving.request
     where request_id = %s and nonprofit_id = %s
       for update
"""

_LOCK_LISTING = """
    select listing_state, offered_qty, pick_window_start, pick_window_end,
           pick_window_end > now() as window_open
      from second_serving.food_listing
     where listing_id = %s
       for update
"""

_RESERVED_QTY = """
    select coalesce(sum(r.requested_qty), 0) as reserved
      from second_serving.reservation as v
      join second_serving.request as r on r.request_id = v.request_id
     where v.listing_id = %s and v.cancelled_at is null
"""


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
            req = db.execute(_LOCK_REQUEST, (request_id, user["nonprofit_id"])).fetchone()
            if req is None:
                raise NotFound
            if req["decision"] is not None:
                raise AlreadyReviewed

            _lock_organizations(db, req["listing_id"], user["nonprofit_id"])
            listing = db.execute(_LOCK_LISTING, (req["listing_id"],)).fetchone()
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

            reserved = db.execute(_RESERVED_QTY, (req["listing_id"],)).fetchone()["reserved"]
            if req["requested_qty"] > listing["offered_qty"] - reserved:
                raise InsufficientQuantity

            db.execute(
                """update second_serving.request
                      set decision = 'APPROVED', reviewer_account_id = %s,
                          reviewed_at = now(), review_notes = %s
                    where request_id = %s""",
                (user["account_id"], notes, request_id),
            )
            db.execute(
                """insert into second_serving.reservation (reserved_at, request_id, listing_id)
                   values (now(), %s, %s)""",
                (request_id, req["listing_id"]),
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
            req = db.execute(_LOCK_REQUEST, (request_id, user["nonprofit_id"])).fetchone()
            if req is None:
                raise NotFound
            if req["decision"] is not None:
                raise AlreadyReviewed
            db.execute(
                """update second_serving.request
                      set decision = 'REJECTED', reviewer_account_id = %s,
                          reviewed_at = now(), review_notes = %s
                    where request_id = %s""",
                (user["account_id"], notes, request_id),
            )
    except (errors.RaiseException, errors.CheckViolation, errors.UniqueViolation) as error:
        raise _database_refused(error) from None


# ------------------------------------------------- admin: reservations and cancel

def list_org_reservations(db, nonprofit_id, state=None):
    return db.execute(
        """select v.res_id, v.reserved_at, v.picked_up_at, v.cancelled_at, v.cancellation_reason,
                  r.request_id, r.requested_qty, r.planned_pickup_at,
                  l.title, l.unit, l.pick_window_start, l.pick_window_end,
                  d.name as delegate_name,
                  ca.name as cancelled_by_name,
                  s.state::text as state,
                  (s.state::text = 'RESERVED' and l.pick_window_end < now()) as is_overdue
             from second_serving.reservation as v
             join second_serving.request as r on r.request_id = v.request_id
             join second_serving.request_status as s on s.request_id = r.request_id
             join second_serving.food_listing as l on l.listing_id = r.listing_id
             join second_serving.account as d on d.account_id = r.submitted_by_account_id
             left join second_serving.account as ca on ca.account_id = v.cancelled_by_account_id
            where r.nonprofit_id = %(nonprofit_id)s
              and (%(state)s::text is null or s.state::text = %(state)s::text)
            order by v.reserved_at desc, v.res_id desc""",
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
            """update second_serving.reservation as v
                  set cancelled_at = now(), cancellation_reason = %s, cancelled_by_account_id = %s
                 from second_serving.request as r
                where v.res_id = %s and r.request_id = v.request_id and r.nonprofit_id = %s
                  and v.cancelled_at is null and v.picked_up_at is null""",
            (reason, user["account_id"], res_id, user["nonprofit_id"]),
        )
    except (errors.RaiseException, errors.CheckViolation) as error:
        raise _database_refused(error) from None
    if result.rowcount == 1:
        return

    # Nothing changed. Find out why, only to choose the message.
    row = db.execute(
        """select v.cancelled_at, v.picked_up_at
             from second_serving.reservation as v
             join second_serving.request as r on r.request_id = v.request_id
            where v.res_id = %s and r.nonprofit_id = %s""",
        (res_id, user["nonprofit_id"]),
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
        """update second_serving.reservation as v
              set cancelled_at = now(), cancellation_reason = 'Missed pickup',
                  cancelled_by_account_id = null
             from second_serving.food_listing as l
            where l.listing_id = v.listing_id
              and v.cancelled_at is null and v.picked_up_at is null
              and l.pick_window_end + %s < now()""",
        (GRACE_PERIOD,),
    )
    return result.rowcount


def run_sweep(db):
    """Sweep at the start of a page. A failed sweep is logged and must not break the page."""
    try:
        return sweep_missed_pickups(db)
    except errors.Error:
        log.exception("Missed-pickup sweep failed")
        return 0
