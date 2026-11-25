"""Business staff (donor) pages for Second Serving.

This file is a Flask "blueprint": a self-contained group of pages that gets
plugged into the main app, so we don't edit the same lines in app.py as our
teammates.

Pages:
  /business/listings                 my listings (with available quantity)
  /business/listings/new             post a new listing
  /business/listings/<id>/edit       edit or close/reopen one of my listings
  /business/reservations             approved reservations for my listings
  /business/reservations/<id>/confirm  confirm that a pickup happened
"""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import psycopg
from flask import (
    Blueprint, abort, current_app, flash, g, redirect, render_template,
    request, url_for,
)
from psycopg.rows import dict_row

bp = Blueprint("business", __name__, url_prefix="/business")

try:
    from zoneinfo import ZoneInfo
    LOCAL_TZ = ZoneInfo("America/New_York")
except Exception:  # if timezone data is missing, fall back to UTC
    LOCAL_TZ = timezone.utc

# The business of whoever is logged in. Every query uses this, so a user can
# only ever see or change their OWN business's data. It takes one %s: the
# logged-in account id.
MY_BUSINESS = (
    "(select a.business_id from second_serving.account as a "
    "where a.account_id = %s)"
)

LIMITS = {"title": 200, "description": 2000, "food_category": 100, "unit": 30}
LABELS = {
    "title": "Title", "description": "Description",
    "food_category": "Category", "unit": "Unit",
}


# ---------- small helpers ----------

def connect():
    return psycopg.connect(
        current_app.config["DATABASE_URL"], row_factory=dict_row, connect_timeout=10
    )


def run_query(query, params=()):
    """Run one SELECT and return all rows. Values are always passed separately
    (never pasted into the text) to prevent SQL injection."""
    with connect() as connection:
        return connection.execute(query, params).fetchall()


def require_donor_staff():
    """Only logged-in DONOR_STAFF accounts may use these pages."""
    if not g.user:
        return redirect(url_for("login"))
    if g.user["account_type"] != "DONOR_STAFF":
        abort(403)
    return None


def format_qty(value):
    """50.000 -> 50, 4.500 -> 4.5"""
    return f"{value.normalize():f}"


def format_input_time(value):
    """Timestamp -> value for a <input type="datetime-local"> (New York time)."""
    if value is None:
        return ""
    return value.astimezone(LOCAL_TZ).strftime("%Y-%m-%dT%H:%M")


@bp.app_template_filter("qty")
def qty_filter(value):
    return format_qty(value)


@bp.app_template_filter("local_time")
def local_time_filter(value):
    """Show timestamps in New York time, e.g. 'Nov 10, 2026 10:00 AM'."""
    if value is None:
        return ""
    return value.astimezone(LOCAL_TZ).strftime("%b %d, %Y %I:%M %p")


def parse_local_time(text):
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    return value.replace(tzinfo=LOCAL_TZ) if value.tzinfo is None else value


def parse_listing_form(form):
    """Check the listing form. Returns (raw_values, cleaned_data, errors)."""
    names = ("title", "description", "food_category", "unit", "offered_qty",
             "pick_window_start", "pick_window_end")
    raw = {name: form.get(name, "").strip() for name in names}
    errors = []

    for name, limit in LIMITS.items():
        if not raw[name]:
            errors.append(f"{LABELS[name]} is required.")
        elif len(raw[name]) > limit:
            errors.append(f"{LABELS[name]} must be {limit} characters or fewer.")

    qty = None
    try:
        qty = Decimal(raw["offered_qty"])
        if not qty.is_finite() or qty <= 0 or qty >= 10**9:
            raise ValueError
        if qty.as_tuple().exponent < -3:
            raise ValueError
    except (InvalidOperation, ValueError):
        qty = None
        errors.append("Quantity must be a number greater than 0 (up to 3 decimal places).")

    start = parse_local_time(raw["pick_window_start"])
    end = parse_local_time(raw["pick_window_end"])
    if start is None or end is None:
        errors.append("Both the pickup window start and end are required.")
    elif end <= start:
        errors.append("The pickup window must start before it ends.")

    data = {"qty": qty, "start": start, "end": end}
    return raw, data, errors


# ---------- 1. My listings ----------

@bp.get("/listings")
def my_listings():
    blocked = require_donor_staff()
    if blocked:
        return blocked

    # Available quantity = offered quantity minus every reservation that is
    # NOT cancelled (this includes ones already picked up).
    listings = run_query(
        f"""
        select fl.listing_id, fl.title, fl.food_category, fl.unit,
               fl.offered_qty, fl.pick_window_start, fl.pick_window_end,
               fl.listing_state,
               fl.offered_qty - coalesce(
                   sum(req.requested_qty) filter (where res.cancelled_at is null), 0
               ) as available_qty
        from second_serving.food_listing as fl
        left join second_serving.reservation as res on res.listing_id = fl.listing_id
        left join second_serving.request as req on req.request_id = res.request_id
        where fl.business_id = {MY_BUSINESS}
        group by fl.listing_id
        order by fl.pick_window_start desc
        """,
        (g.user["account_id"],),
    )
    return render_template(
        "business_listings.html", title="My Listings", listings=listings
    )


# ---------- 2. Post a new listing ----------

@bp.route("/listings/new", methods=["GET", "POST"])
def new_listing():
    blocked = require_donor_staff()
    if blocked:
        return blocked

    form, errors = {}, []
    if request.method == "POST":
        form, data, errors = parse_listing_form(request.form)
        if not errors:
            with connect() as connection:
                connection.execute(
                    """
                    insert into second_serving.food_listing
                        (title, description, food_category, unit, offered_qty,
                         pick_window_start, pick_window_end, business_id)
                    select %s, %s, %s, %s, %s, %s, %s, a.business_id
                    from second_serving.account as a
                    where a.account_id = %s
                    """,
                    (form["title"], form["description"], form["food_category"],
                     form["unit"], data["qty"], data["start"], data["end"],
                     g.user["account_id"]),
                )
            flash("Listing posted.")
            return redirect(url_for("business.my_listings"))

    return render_template(
        "business_listing_form.html", title="Post a listing",
        heading="Post a new listing", form=form, errors=errors,
        is_edit=False, state="OPEN",
    ), (400 if errors else 200)


# ---------- 3. Edit a listing ----------

@bp.route("/listings/<int:listing_id>/edit", methods=["GET", "POST"])
def edit_listing(listing_id):
    blocked = require_donor_staff()
    if blocked:
        return blocked

    # On save, lock the listing row so nobody can reserve stock in the middle
    # of our checks. (Constant text only; no user input goes in here.)
    lock = " for update" if request.method == "POST" else ""

    with connect() as connection:
        listing = connection.execute(
            f"""
            select fl.listing_id, fl.title, fl.description, fl.food_category,
                   fl.unit, fl.offered_qty, fl.pick_window_start,
                   fl.pick_window_end, fl.listing_state
            from second_serving.food_listing as fl
            where fl.listing_id = %s and fl.business_id = {MY_BUSINESS}{lock}
            """,
            (listing_id, g.user["account_id"]),
        ).fetchone()
        if listing is None:
            abort(404)  # not found, or it belongs to another business

        errors = []
        if request.method == "GET":
            form = {
                "title": listing["title"],
                "description": listing["description"],
                "food_category": listing["food_category"],
                "unit": listing["unit"],
                "offered_qty": format_qty(listing["offered_qty"]),
                "pick_window_start": format_input_time(listing["pick_window_start"]),
                "pick_window_end": format_input_time(listing["pick_window_end"]),
            }
            state = listing["listing_state"]
        else:
            form, data, errors = parse_listing_form(request.form)
            state = request.form.get("listing_state", "")
            if state not in ("OPEN", "CLOSED"):
                state = listing["listing_state"]

            if not errors:
                # Edits must not break promises already made to nonprofits.
                commitments = connection.execute(
                    """
                    select coalesce(sum(req.requested_qty), 0) as reserved_qty,
                           count(*) filter (
                               where req.planned_pickup_at is not null
                                 and (req.planned_pickup_at < %s
                                      or req.planned_pickup_at > %s)
                           ) as outside_window
                    from second_serving.reservation as res
                    join second_serving.request as req on req.request_id = res.request_id
                    where res.listing_id = %s and res.cancelled_at is null
                    """,
                    (data["start"], data["end"], listing_id),
                ).fetchone()

                if data["qty"] < commitments["reserved_qty"]:
                    errors.append(
                        "The quantity can't be lower than what is already reserved "
                        f"({format_qty(commitments['reserved_qty'])} {listing['unit']})."
                    )
                if commitments["outside_window"]:
                    errors.append(
                        "The new pickup window would leave an existing reservation's "
                        "planned pickup time outside the window."
                    )
                if form["unit"] != listing["unit"]:
                    open_items = connection.execute(
                        """
                        select count(*) as n
                        from second_serving.request as req
                        left join second_serving.reservation as res
                               on res.request_id = req.request_id
                        where req.listing_id = %s
                          and (req.decision is null
                               or (res.res_id is not null and res.cancelled_at is null))
                        """,
                        (listing_id,),
                    ).fetchone()
                    if open_items["n"]:
                        errors.append(
                            "The unit can't change while there are pending requests "
                            "or active reservations."
                        )

            if not errors:
                connection.execute(
                    """
                    update second_serving.food_listing
                    set title = %s, description = %s, food_category = %s, unit = %s,
                        offered_qty = %s, pick_window_start = %s,
                        pick_window_end = %s, listing_state = %s
                    where listing_id = %s
                    """,
                    (form["title"], form["description"], form["food_category"],
                     form["unit"], data["qty"], data["start"], data["end"],
                     state, listing_id),
                )
                flash("Listing updated.")
                return redirect(url_for("business.my_listings"))

    return render_template(
        "business_listing_form.html", title="Edit listing",
        heading=f"Edit listing #{listing_id}", form=form, errors=errors,
        is_edit=True, state=state,
    ), (400 if errors else 200)


# ---------- 4. Reservations ----------

@bp.get("/reservations")
def my_reservations():
    blocked = require_donor_staff()
    if blocked:
        return blocked

    reservations = run_query(
        f"""
        select res.res_id, res.reserved_at, res.cancelled_at,
               res.cancellation_reason, res.picked_up_at, res.confirmation_notes,
               fl.title, fl.unit, req.requested_qty, req.planned_pickup_at,
               n.organization_name, n.phone, confirmer.name as confirmer_name,
               case
                   when res.cancelled_at is not null then 'CANCELLED'
                   when res.picked_up_at is not null then 'COLLECTED'
                   else 'RESERVED'
               end as reservation_state
        from second_serving.reservation as res
        join second_serving.food_listing as fl on fl.listing_id = res.listing_id
        join second_serving.request as req on req.request_id = res.request_id
        join second_serving.nonprofit as n on n.nonprofit_id = req.nonprofit_id
        left join second_serving.account as confirmer
               on confirmer.account_id = res.confirmer_account_id
        where fl.business_id = {MY_BUSINESS}
        order by (res.cancelled_at is null and res.picked_up_at is null) desc,
                 res.reserved_at desc
        """,
        (g.user["account_id"],),
    )
    return render_template(
        "business_reservations.html", title="Reservations", reservations=reservations
    )


@bp.route("/reservations/<int:res_id>/confirm", methods=["GET", "POST"])
def confirm_pickup(res_id):
    blocked = require_donor_staff()
    if blocked:
        return blocked

    rows = run_query(
        f"""
        select res.res_id, res.cancelled_at, res.picked_up_at,
               fl.title, fl.unit, req.requested_qty, n.organization_name
        from second_serving.reservation as res
        join second_serving.food_listing as fl on fl.listing_id = res.listing_id
        join second_serving.request as req on req.request_id = res.request_id
        join second_serving.nonprofit as n on n.nonprofit_id = req.nonprofit_id
        where res.res_id = %s and fl.business_id = {MY_BUSINESS}
        """,
        (res_id, g.user["account_id"]),
    )
    if not rows:
        abort(404)  # not found, or it belongs to another business
    reservation = rows[0]

    # Cancelled reservations can't be collected; collected ones are final.
    if reservation["cancelled_at"] or reservation["picked_up_at"]:
        flash("That reservation is already collected or cancelled, so it can't be confirmed.")
        return redirect(url_for("business.my_reservations"))

    errors = []
    notes = ""
    if request.method == "POST":
        notes = request.form.get("confirmation_notes", "").strip()
        if len(notes) > 1000:
            errors.append("Notes must be 1000 characters or fewer.")
        else:
            with connect() as connection:
                # The conditions repeat the checks above so two people clicking
                # at once can't overwrite an earlier confirmation.
                done = connection.execute(
                    f"""
                    update second_serving.reservation as res
                    set confirmer_account_id = %s,
                        picked_up_at = current_timestamp,
                        confirmation_notes = %s
                    where res.res_id = %s
                      and res.cancelled_at is null
                      and res.picked_up_at is null
                      and res.listing_id in (
                          select fl.listing_id from second_serving.food_listing as fl
                          where fl.business_id = {MY_BUSINESS})
                    returning res.res_id
                    """,
                    (g.user["account_id"], notes or None, res_id, g.user["account_id"]),
                ).fetchone()
            if done:
                flash("Pickup confirmed.")
            else:
                flash("Couldn't confirm that pickup. It may have just been updated.")
            return redirect(url_for("business.my_reservations"))

    return render_template(
        "business_confirm_pickup.html", title="Confirm pickup",
        reservation=reservation, errors=errors, notes=notes,
    ), (400 if errors else 200)