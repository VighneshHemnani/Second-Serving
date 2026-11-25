"""Delegate pages. Step 1 only has the dashboard placeholder."""

from flask import Blueprint, render_template

from auth import role_required

bp = Blueprint("delegate", __name__)


@bp.get("/dashboard/delegate")
@role_required("DELEGATE")
def dashboard():
    return render_template(
        "dashboard.html",
        title="Delegate dashboard",
        description="Browse donations and track your requests.",
    )
