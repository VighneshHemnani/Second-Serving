"""Second Serving: email/password login and four protected role dashboards."""

import os
import secrets

from dotenv import load_dotenv
from flask import (
    Flask, abort, flash, g, redirect, render_template,
    request, session, url_for,
)
from psycopg import sql
from werkzeug.security import check_password_hash
from business import bp as business_bp

from blueprints.delegate import bp as delegate_bp
from blueprints.nonprofit_admin import bp as nonprofit_admin_bp, dashboard_bp as nonprofit_admin_dashboard_bp
from db import close_db, get_db
from filters import register_filters

# Generic placeholder dashboards. Delegate and nonprofit admin have their own blueprints.
DASHBOARDS = {
    "donor": ("DONOR_STAFF", "Business dashboard", "Food listings and pickup reservations."),
    "platform-admin": ("PLATFORM_ADMIN", "Platform administrator dashboard", "Manage organizations and accounts."),
}

# Where each role lands after login: (endpoint, url values).
ROLE_HOME = {
    "DONOR_STAFF": ("dashboard", {"role": "donor"}),
    "DELEGATE": ("delegate.dashboard", {}),
    "NONPROFIT_ADMIN": ("nonprofit_admin_dashboard.dashboard", {}),
    "PLATFORM_ADMIN": ("dashboard", {"role": "platform-admin"}),
}


def home_url(account_type):
    endpoint, values = ROLE_HOME[account_type]
    return url_for(endpoint, **values)


def find_account(value, *, by_email=False):
    """Use a fixed column choice and bound values; never interpolate user input."""
    column = sql.Identifier("email" if by_email else "account_id")
    query = sql.SQL("""
        select a.account_id, a.name, a.email, a.account_type, a.credential_hash,
               a.business_id, a.nonprofit_id,
               (a.is_active and coalesce(b.is_active, true)
                            and coalesce(n.is_active, true)) as is_active,
               coalesce(b.business_name, n.organization_name, 'Platform-wide') as organization
        from second_serving.account as a
        left join second_serving.business as b on a.business_id = b.business_id
        left join second_serving.nonprofit as n on a.nonprofit_id = n.nonprofit_id
        where a.{} = %s
    """).format(column)
    return get_db().execute(query, (value,)).fetchone()


def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        DATABASE_URL=os.environ.get("DATABASE_URL"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true",
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    if not app.config["SECRET_KEY"] or not app.config["DATABASE_URL"]:
        raise RuntimeError("Set SECRET_KEY and DATABASE_URL in .env or environment variables.")

    def csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]

    app.jinja_env.globals["csrf_token"] = csrf_token
    app.teardown_appcontext(close_db)
    register_filters(app)
    app.register_blueprint(delegate_bp)
    app.register_blueprint(nonprofit_admin_bp)
    app.register_blueprint(nonprofit_admin_dashboard_bp)

    @app.before_request
    def load_user_and_check_form():
        g.user = None
        if request.endpoint == "health":
            return
        if request.method == "POST":
            expected = session.get("csrf_token", "")
            supplied = request.form.get("csrf_token", "")
            if not expected or not supplied.isascii() or not secrets.compare_digest(expected, supplied):
                abort(400, description="The form expired. Reload the page and try again.")
        account_id = session.get("account_id")
        if account_id is not None:
            g.user = find_account(account_id)
            if not g.user or not g.user["is_active"] or g.user["account_type"] not in ROLE_HOME:
                session.clear()
                g.user = None

    @app.after_request
    def prevent_cached_login_pages(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/")
    def index():
        if not g.user:
            return redirect(url_for("login"))
        return redirect(home_url(g.user["account_type"]))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user:
            return redirect(url_for("index"))
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            user = find_account(email, by_email=True) if email and password else None
            try:
                valid = bool(user and user["is_active"] and check_password_hash(user["credential_hash"], password))
            except ValueError:
                valid = False  # Original sample_hash_* placeholders cannot authenticate.
            if valid and user["account_type"] in ROLE_HOME:
                session.clear()
                session["account_id"] = user["account_id"]
                return redirect(home_url(user["account_type"]))
            flash("Invalid email or password.", "error")
        return render_template("login.html")

    @app.get("/dashboard/<role>")
    def dashboard(role):
        page = DASHBOARDS.get(role)
        if page is None:
            abort(404)
        if not g.user:
            return redirect(url_for("login"))
        if g.user["account_type"] != page[0]:
            abort(403)
        return render_template("dashboard.html", title=page[1], description=page[2])

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))
    app.register_blueprint(business_bp)
    return app
