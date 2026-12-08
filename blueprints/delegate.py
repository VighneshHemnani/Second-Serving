"""Delegate pages: dashboard, browse listings, request a listing, my requests.

Pages that show reservation state run the missed-pickup sweep first.
"""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from auth import role_required
from db import get_db
from services import requests as request_service

bp = Blueprint("delegate", __name__)

RECENT_REQUESTS = 5


@bp.get("/dashboard/delegate")
@role_required("DELEGATE")
def dashboard():
    db, account_id = get_db(), g.user["account_id"]
    request_service.run_sweep(db)
    return render_template(
        "delegate/dashboard.html",
        title="Delegate dashboard",
        states=request_service.STATES,
        counts=request_service.count_my_requests_by_state(db, account_id),
        recent=request_service.list_my_requests(db, account_id, limit=RECENT_REQUESTS),
    )


@bp.get("/listings")
@role_required("DELEGATE")
def listings():
    future_only = request.args.get("future_only", "")
    if future_only not in ("", "1"):
        abort(400, description="Choose whether to show future pickup windows only.")
    return render_template(
        "delegate/listings.html",
        title="Available listings",
        listings=request_service.list_open_listings(get_db(), future_only=future_only == "1"),
        future_only=future_only == "1",
    )


def _listing_page(listing_id, form=None, status=200):
    try:
        listing = request_service.get_open_listing(get_db(), listing_id)
    except request_service.NotFound:
        abort(404)
    page = render_template(
        "delegate/listing_detail.html", title=listing["title"], listing=listing, form=form or {}
    )
    return page, status


@bp.get("/listings/<int:listing_id>")
@role_required("DELEGATE")
def listing_detail(listing_id):
    return _listing_page(listing_id)


@bp.post("/listings/<int:listing_id>/requests")
@role_required("DELEGATE")
def create_request(listing_id):
    try:
        request_id = request_service.create_request(
            get_db(),
            g.user,
            listing_id,
            request.form.get("requested_qty", ""),
            request.form.get("planned_pickup_at", ""),
            request.form.get("request_notes", ""),
        )
    except request_service.NotFound:
        abort(404)
    except request_service.ListingClosed:
        flash("This listing is no longer available.", "error")
        return redirect(url_for("delegate.listings"))
    except request_service.DuplicatePending:
        flash("Your earlier request for this listing is still awaiting review.", "error")
        return redirect(url_for("delegate.my_requests", state="PENDING"))
    except request_service.InvalidRequest as error:
        flash(str(error), "error")
        return _listing_page(listing_id, form=request.form, status=400)
    flash("Request submitted. An administrator of your organization will review it.", "success")
    return redirect(url_for("delegate.my_request_detail", request_id=request_id))


@bp.get("/my/requests")
@role_required("DELEGATE")
def my_requests():
    state = request.args.get("state") or None
    if state is not None and state not in request_service.STATES:
        abort(404)
    db = get_db()
    request_service.run_sweep(db)
    return render_template(
        "delegate/requests.html",
        title="My requests",
        states=request_service.STATES,
        state=state,
        requests=request_service.list_my_requests(db, g.user["account_id"], state=state),
    )


@bp.get("/my/requests/<int:request_id>")
@role_required("DELEGATE")
def my_request_detail(request_id):
    db = get_db()
    request_service.run_sweep(db)
    try:
        req = request_service.get_my_request(db, g.user["account_id"], request_id)
    except request_service.NotFound:
        abort(404)
    return render_template("delegate/request_detail.html", title=f"Request {request_id}", req=req)
