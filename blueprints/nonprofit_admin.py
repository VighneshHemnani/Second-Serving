"""Nonprofit admin pages: dashboard, requests, review, approve/reject, reservations, cancel.

`bp` (url_prefix "/org") holds the /org/... pages. The dashboard lives at
/dashboard/nonprofit-admin, outside that prefix, so it uses its own
prefix-free blueprint.

Every query is scoped to g.user["nonprofit_id"]. Ids from URLs are never
trusted to pick the organization. Pages that show reservation state run the
missed-pickup sweep first.
"""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from auth import role_required
from db import get_db
from services import requests as request_service

bp = Blueprint("nonprofit_admin", __name__, url_prefix="/org")
dashboard_bp = Blueprint("nonprofit_admin_dashboard", __name__)

UPCOMING_PICKUPS = 5

REVIEW_FAILURES = {
    request_service.InactiveOrganization: "The business or nonprofit is inactive. Reactivate it before approving this request.",
    request_service.AlreadyReviewed: "This request has already been reviewed.",
    request_service.ListingClosed: "The listing is closed or its pickup window has ended, so it cannot be approved.",
    request_service.InsufficientQuantity: "There is not enough quantity left on the listing to approve this request.",
}


@dashboard_bp.get("/dashboard/nonprofit-admin")
@role_required("NONPROFIT_ADMIN")
def dashboard():
    db, nonprofit_id = get_db(), g.user["nonprofit_id"]
    request_service.run_sweep(db)
    return render_template(
        "admin/dashboard.html",
        title="Nonprofit administrator dashboard",
        summary=request_service.get_org_dashboard(db, nonprofit_id),
        upcoming=request_service.list_upcoming_pickups(db, nonprofit_id, limit=UPCOMING_PICKUPS),
    )


@bp.get("/requests")
@role_required("NONPROFIT_ADMIN")
def requests_queue():
    state = request.args.get("state") or None
    if state is not None and state not in request_service.STATES:
        abort(404)
    db = get_db()
    request_service.run_sweep(db)
    return render_template(
        "admin/requests.html",
        title="Requests",
        states=request_service.STATES,
        state=state,
        requests=request_service.list_org_requests(db, g.user["nonprofit_id"], state=state),
    )


@bp.get("/requests/<int:request_id>")
@role_required("NONPROFIT_ADMIN")
def request_review(request_id):
    db = get_db()
    request_service.run_sweep(db)
    try:
        req = request_service.get_org_request(db, g.user["nonprofit_id"], request_id)
    except request_service.NotFound:
        abort(404)
    return render_template("admin/request_detail.html", title=f"Request {request_id}", req=req)


def _review(action, request_id, success_message):
    """Run approve or reject, flash the outcome, and return to the review page."""
    try:
        action(get_db(), g.user, request_id, request.form.get("review_notes", ""))
    except request_service.NotFound:
        abort(404)
    except tuple(REVIEW_FAILURES) as error:
        flash(REVIEW_FAILURES[type(error)], "error")
    except request_service.InvalidRequest as error:
        flash(str(error), "error")
    else:
        flash(success_message, "success")
    return redirect(url_for("nonprofit_admin.request_review", request_id=request_id))


@bp.post("/requests/<int:request_id>/approve")
@role_required("NONPROFIT_ADMIN")
def approve(request_id):
    return _review(
        request_service.approve_request, request_id, "Request approved. A reservation was created."
    )


@bp.post("/requests/<int:request_id>/reject")
@role_required("NONPROFIT_ADMIN")
def reject(request_id):
    return _review(request_service.reject_request, request_id, "Request rejected.")


@bp.get("/reservations")
@role_required("NONPROFIT_ADMIN")
def reservations():
    state = request.args.get("state") or None
    if state is not None and state not in request_service.RESERVATION_STATES:
        abort(404)
    db = get_db()
    request_service.run_sweep(db)
    return render_template(
        "admin/reservations.html",
        title="Reservations",
        states=request_service.RESERVATION_STATES,
        state=state,
        reservations=request_service.list_org_reservations(db, g.user["nonprofit_id"], state=state),
    )


@bp.post("/reservations/<int:res_id>/cancel")
@role_required("NONPROFIT_ADMIN")
def cancel_reservation(res_id):
    try:
        request_service.cancel_reservation(
            get_db(), g.user, res_id, request.form.get("cancellation_reason", "")
        )
    except request_service.NotFound:
        abort(404)
    except request_service.AlreadyCancelledOrCollected as error:
        if error.collected:
            flash(
                "This reservation has already been collected, so it cannot be cancelled.", "error"
            )
        else:
            flash("This reservation was already cancelled.", "error")
    except request_service.InvalidRequest as error:
        flash(str(error), "error")
    else:
        flash("Reservation cancelled. The quantity is available again.", "success")
    return redirect(url_for("nonprofit_admin.reservations"))
