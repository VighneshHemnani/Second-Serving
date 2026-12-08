"""Platform administration pages. All writes use POST and the app's CSRF check."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for

from auth import role_required
from db import get_db
from services import platform_admin as service

bp = Blueprint("platform_admin", __name__, url_prefix="/platform")
dashboard_bp = Blueprint("platform_admin_dashboard", __name__)


@bp.errorhandler(service.NotFound)
def not_found(error):
    return render_template("platform/error.html", title="Record not found", message="That record does not exist."), 404


@bp.errorhandler(service.InvalidInput)
def invalid_input(error):
    return render_template("platform/error.html", title="Check your input", message=str(error)), 400


def record_id(value):
    if value > 9223372036854775807:
        abort(404)
    return value


def active_value():
    value = request.form.get("active")
    if value not in ("true", "false"):
        raise service.InvalidInput("Choose deactivate or reactivate.")
    return value == "true"


@dashboard_bp.get("/dashboard/platform-admin")
@role_required("PLATFORM_ADMIN")
def dashboard():
    return render_template("platform/dashboard.html", title="Platform administrator dashboard", summary=service.dashboard(get_db()))

@bp.get("/<kind>")
@role_required("PLATFORM_ADMIN")
def organizations(kind):
    config = service.organization_config(kind)
    filters = {key: request.args.get(key, "") for key in ("q", "active")}
    result = service.list_organizations(get_db(), kind, **filters, page=request.args.get("page", 1))
    return render_template(
        "platform/organizations.html",
        title=kind.capitalize(),
        kind=kind,
        config=config,
        result=result,
        filters=filters,
        pagination_query={"kind": kind, **filters},
    )


def organization_form(kind, organization_id=None):
    config = service.organization_config(kind)
    db = get_db()
    original = (
        service.get_organization(db, kind, record_id(organization_id))
        if organization_id is not None
        else None
    )
    form, error = original or {}, None
    if request.method == "POST":
        form = {field: request.form.get(field, "") for field in config["fields"]}
        try:
            saved_id = service.save_organization(db, kind, request.form, organization_id)
        except service.InvalidInput as exc:
            error = str(exc)
        else:
            flash(f"{config['label']} saved.", "success")
            return redirect(
                url_for("platform_admin.edit_organization", kind=kind, organization_id=saved_id)
            )
    title = f"{'Edit' if original else 'Add'} {config['label'].lower()}"
    return render_template(
        "platform/organization_form.html",
        title=title,
        kind=kind,
        config=config,
        form=form,
        original=original,
        organization_id=organization_id,
        error=error,
    ), (400 if error else 200)


@bp.route("/<kind>/new", methods=["GET", "POST"])
@role_required("PLATFORM_ADMIN")
def new_organization(kind):
    return organization_form(kind)


@bp.route("/<kind>/<int:organization_id>/edit", methods=["GET", "POST"])
@role_required("PLATFORM_ADMIN")
def edit_organization(kind, organization_id):
    return organization_form(kind, organization_id)


@bp.post("/<kind>/<int:organization_id>/status")
@role_required("PLATFORM_ADMIN")
def organization_status(kind, organization_id):
    try:
        service.set_organization_active(get_db(), kind, record_id(organization_id), active_value())
    except service.InvalidInput as error:
        flash(str(error), "error")
    else:
        flash("Organization access updated.", "success")
    return redirect(
        url_for("platform_admin.edit_organization", kind=kind, organization_id=organization_id)
    )


@bp.get("/accounts")
@role_required("PLATFORM_ADMIN")
def accounts():
    filters = {key: request.args.get(key, "") for key in ("q", "active", "role")}
    has_requests = request.args.get("has_requests", "")
    if has_requests not in ("", "1"):
        raise service.InvalidInput("Choose whether to show delegates with requests.")
    if has_requests == "1":
        filters["role"] = "DELEGATE"
    result = service.list_accounts(
        get_db(), **filters, has_requests=has_requests == "1", page=request.args.get("page", 1)
    )
    filters["has_requests"] = has_requests
    return render_template(
        "platform/accounts.html",
        title="Accounts",
        result=result,
        filters=filters,
        roles=service.ROLES,
        pagination_query=filters,
    )


@bp.route("/accounts/new", methods=["GET", "POST"])
@role_required("PLATFORM_ADMIN")
def new_account():
    error = None
    form = {
        key: request.form.get(key, "")
        for key in ("name", "email", "account_type", "business_id", "nonprofit_id")
    }
    if request.method == "POST":
        try:
            account_id = service.create_account(get_db(), request.form)
        except service.InvalidInput as exc:
            error = str(exc)
        else:
            flash("Account created. Share the initial password with its owner.", "success")
            return redirect(url_for("platform_admin.edit_account", account_id=account_id))
    return render_template(
        "platform/account_form.html",
        title="Add account",
        form=form,
        account=None,
        roles=service.ROLES,
        choices=service.organization_choices(get_db(), active_only=True),
        error=error,
    ), (400 if error else 200)


@bp.route("/accounts/<int:account_id>/edit", methods=["GET", "POST"])
@role_required("PLATFORM_ADMIN")
def edit_account(account_id):
    account = service.get_account(get_db(), record_id(account_id))
    form, error = account, None
    if request.method == "POST":
        form = {key: request.form.get(key, "") for key in ("name", "email")}
        try:
            service.edit_account(get_db(), account_id, request.form)
        except service.InvalidInput as exc:
            error = str(exc)
        else:
            flash("Account saved.", "success")
            return redirect(url_for("platform_admin.edit_account", account_id=account_id))
    return render_template(
        "platform/account_form.html", title="Edit account", form=form, account=account, error=error
    ), (400 if error else 200)


@bp.post("/accounts/<int:account_id>/status")
@role_required("PLATFORM_ADMIN")
def account_status(account_id):
    active = active_value()
    try:
        service.set_account_active(get_db(), record_id(account_id), active)
    except service.InvalidInput as error:
        flash(str(error), "error")
    else:
        if account_id == g.user["account_id"] and not active:
            session.clear()
            flash("Your account has been deactivated.", "success")
            return redirect(url_for("login"))
        flash("Account access updated.", "success")
    return redirect(url_for("platform_admin.edit_account", account_id=account_id))


@bp.post("/accounts/<int:account_id>/password")
@role_required("PLATFORM_ADMIN")
def password_reset(account_id):
    try:
        service.reset_password(get_db(), record_id(account_id), request.form)
    except service.InvalidInput as error:
        flash(str(error), "error")
    else:
        flash("Password reset. Share the new password with its owner.", "success")
    return redirect(url_for("platform_admin.edit_account", account_id=account_id))


@bp.get("/activity-summary")
@role_required("PLATFORM_ADMIN")
def activity_summary():
    return render_template(
        "platform/activity_summary.html",
        title="Activity Summary",
        **service.activity_summary(get_db(), request.args),
    )
