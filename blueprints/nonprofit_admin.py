"""Nonprofit admin pages. Step 1 only has the dashboard placeholder.

`bp` (url_prefix "/org") will hold the /org/... pages in later steps.
The dashboard lives at /dashboard/nonprofit-admin, outside that prefix,
so it uses its own prefix-free blueprint.
"""

from flask import Blueprint, render_template

from auth import role_required

bp = Blueprint("nonprofit_admin", __name__, url_prefix="/org")
dashboard_bp = Blueprint("nonprofit_admin_dashboard", __name__)


@dashboard_bp.get("/dashboard/nonprofit-admin")
@role_required("NONPROFIT_ADMIN")
def dashboard():
    return render_template(
        "dashboard.html",
        title="Nonprofit administrator dashboard",
        description="Review your organization's requests.",
    )
