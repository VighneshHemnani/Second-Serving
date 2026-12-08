"""Second Serving: email/password login and four protected role dashboards."""

import os
import secrets

import psycopg
from dotenv import load_dotenv
from flask import (
    Flask, abort, current_app, flash, g, redirect, render_template,
    request, session, url_for,
)
from psycopg import sql
from psycopg.rows import dict_row
from werkzeug.security import check_password_hash
from business import bp as business_bp

DASHBOARDS = {
    "donor": ("DONOR_STAFF", "Business dashboard", "Food listings and pickup reservations."),
    "delegate": ("DELEGATE", "Delegate dashboard", "Browse donations and track your requests."),
    "nonprofit-admin": ("NONPROFIT_ADMIN", "Nonprofit administrator dashboard", "Review your organization's requests."),
    "platform-admin": ("PLATFORM_ADMIN", "Platform administrator dashboard", "Manage organizations and accounts."),
}
ROLE_PATHS = {page[0]: path for path, page in DASHBOARDS.items()}


def find_account(value, *, by_email=False):
    """Use a fixed column choice and bound values; never interpolate user input."""
    column = sql.Identifier("email" if by_email else "account_id")
    query = sql.SQL("""
        select a.account_id, a.name, a.email, a.account_type, a.credential_hash,
               (a.is_active and coalesce(b.is_active, true)
                            and coalesce(n.is_active, true)) as is_active,
               coalesce(b.business_name, n.organization_name, 'Platform-wide') as organization
        from second_serving.account as a
        left join second_serving.business as b on a.business_id = b.business_id
        left join second_serving.nonprofit as n on a.nonprofit_id = n.nonprofit_id
        where a.{} = %s
    """).format(column)
    with psycopg.connect(
        current_app.config["DATABASE_URL"], row_factory=dict_row, connect_timeout=10
    ) as connection:
        return connection.execute(query, (value,)).fetchone()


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
            if not g.user or not g.user["is_active"] or g.user["account_type"] not in ROLE_PATHS:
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
        return redirect(url_for("dashboard", role=ROLE_PATHS[g.user["account_type"]]))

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
            if valid and user["account_type"] in ROLE_PATHS:
                session.clear()
                session["account_id"] = user["account_id"]
                return redirect(url_for("dashboard", role=ROLE_PATHS[user["account_type"]]))
            flash("Invalid email or password.")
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
