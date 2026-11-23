"""Business staff (donor) pages for Second Serving.

This file is a Flask "blueprint": a self-contained group of pages that gets
plugged into the main app. Keeping it separate means we don't edit the same
lines in app.py as our teammates, which avoids merge conflicts.
"""

from datetime import timezone

import psycopg
from flask import Blueprint, abort, current_app, g, redirect, render_template, url_for
from psycopg.rows import dict_row

bp = Blueprint("business", __name__, url_prefix="/business")

try:
    from zoneinfo import ZoneInfo
    LOCAL_TZ = ZoneInfo("America/New_York")
except Exception:  # if timezone data is missing, fall back to UTC
    LOCAL_TZ = timezone.utc


def run_query(query, params=()):
    """Run one SELECT and return all rows as dictionaries. Values are always
    passed separately (never pasted into the text) to prevent SQL injection."""
    with psycopg.connect(
        current_app.config["DATABASE_URL"], row_factory=dict_row, connect_timeout=10
    ) as connection:
        return connection.execute(query, params).fetchall()


def require_donor_staff():
    """Only logged-in DONOR_STAFF accounts may use these pages."""
    if not g.user:
        return redirect(url_for("login"))
    if g.user["account_type"] != "DONOR_STAFF":
        abort(403)
    return None


@bp.app_template_filter("qty")
def format_qty(value):
    """50.000 -> 50, 4.500 -> 4.5"""
    return f"{value.normalize():f}"


@bp.app_template_filter("local_time")
def format_time(value):
    """Show timestamps in New York time, e.g. 'Nov 10, 2026 10:00 AM'."""
    if value is None:
        return ""
    return value.astimezone(LOCAL_TZ).strftime("%b %d, %Y %I:%M %p")


@bp.get("/listings")
def my_listings():
    blocked = require_donor_staff()
    if blocked:
        return blocked

    # Available quantity = offered quantity minus every reservation that is
    # NOT cancelled (this includes ones already picked up), per the proposal.
    # The business is looked up from the logged-in account, so a user can only
    # ever see their OWN business's listings.
    listings = run_query(
        """
        select fl.listing_id, fl.title, fl.food_category, fl.unit,
               fl.offered_qty, fl.pick_window_start, fl.pick_window_end,
               fl.listing_state,
               fl.offered_qty - coalesce(
                   sum(req.requested_qty) filter (where res.cancelled_at is null), 0
               ) as available_qty
        from second_serving.food_listing as fl
        left join second_serving.reservation as res on res.listing_id = fl.listing_id
        left join second_serving.request as req on req.request_id = res.request_id
        where fl.business_id = (
            select a.business_id from second_serving.account as a
            where a.account_id = %s
        )
        group by fl.listing_id
        order by fl.pick_window_start desc
        """,
        (g.user["account_id"],),
    )
    return render_template(
        "business_listings.html", listings=listings, business=g.user["organization"]
    )
