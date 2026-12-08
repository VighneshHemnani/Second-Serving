"""Business staff listing and pickup pages."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from auth import role_required
from db import get_db
from filters import format_qty
from services import business as business_service
from timeutil import format_input_time

bp = Blueprint("business", __name__, url_prefix="/business")


@bp.get("/listings")
@role_required("DONOR_STAFF")
def my_listings():
    listings = business_service.list_listings(get_db(), g.user["account_id"])
    return render_template("business_listings.html", title="My Listings", listings=listings)


@bp.route("/listings/new", methods=["GET", "POST"])
@role_required("DONOR_STAFF")
def new_listing():
    form, errors = {}, []
    if request.method == "POST":
        try:
            form, errors = business_service.create_listing(
                get_db(), g.user["account_id"], request.form
            )
        except business_service.NotFound:
            abort(404)
        if not errors:
            flash("Listing posted.")
            return redirect(url_for("business.my_listings"))
    return render_template(
        "business_listing_form.html",
        title="Post a listing",
        heading="Post a new listing",
        form=form,
        errors=errors,
        is_edit=False,
        state="OPEN",
    ), (400 if errors else 200)


@bp.route("/listings/<int:listing_id>/edit", methods=["GET", "POST"])
@role_required("DONOR_STAFF")
def edit_listing(listing_id):
    db = get_db()
    errors = []
    try:
        if request.method == "POST":
            form, state, errors = business_service.update_listing(
                db, g.user["account_id"], listing_id, request.form
            )
            if not errors:
                flash("Listing updated.")
                return redirect(url_for("business.my_listings"))
        else:
            listing = business_service.get_listing(db, g.user["account_id"], listing_id)
            form = {
                name: listing[name] for name in ("title", "description", "food_category", "unit")
            }
            form["offered_qty"] = format_qty(listing["offered_qty"])
            form["pick_window_start"] = format_input_time(listing["pick_window_start"])
            form["pick_window_end"] = format_input_time(listing["pick_window_end"])
            state = listing["listing_state"]
    except business_service.NotFound:
        abort(404)
    return render_template(
        "business_listing_form.html",
        title="Edit listing",
        heading=f"Edit listing #{listing_id}",
        form=form,
        errors=errors,
        is_edit=True,
        state=state,
    ), (400 if errors else 200)


@bp.get("/reservations")
@role_required("DONOR_STAFF")
def my_reservations():
    reservations = business_service.list_reservations(get_db(), g.user["account_id"])
    return render_template(
        "business_reservations.html", title="Reservations", reservations=reservations
    )


@bp.route("/reservations/<int:res_id>/confirm", methods=["GET", "POST"])
@role_required("DONOR_STAFF")
def confirm_pickup(res_id):
    db = get_db()
    try:
        reservation = business_service.get_reservation(db, g.user["account_id"], res_id)
    except business_service.NotFound:
        abort(404)
    if reservation["cancelled_at"] or reservation["picked_up_at"]:
        flash("That reservation is already collected or cancelled, so it can't be confirmed.")
        return redirect(url_for("business.my_reservations"))

    errors, notes = [], ""
    if request.method == "POST":
        notes = request.form.get("confirmation_notes", "").strip()
        if len(notes) > 1000:
            errors.append("Notes must be 1000 characters or fewer.")
        else:
            if business_service.confirm_pickup(db, g.user["account_id"], res_id, notes):
                flash("Pickup confirmed.")
            else:
                flash("Couldn't confirm that pickup. It may have just been updated.")
            return redirect(url_for("business.my_reservations"))
    return render_template(
        "business_confirm_pickup.html",
        title="Confirm pickup",
        reservation=reservation,
        errors=errors,
        notes=notes,
    ), (400 if errors else 200)
