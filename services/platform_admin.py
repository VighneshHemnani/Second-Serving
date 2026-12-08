"""Organization, account-access and Activity Summary operations."""

from datetime import date, datetime, time, timedelta
import re

from psycopg import errors
from werkzeug.security import generate_password_hash

from queries import platform_accounts as account_queries
from queries import platform_organizations as organization_queries
from queries import platform_summary as summary_queries
from timeutil import APP_TZ, attach_local

PAGE_SIZE = 20
ROLES = ("DONOR_STAFF", "DELEGATE", "NONPROFIT_ADMIN", "PLATFORM_ADMIN")
CONTACT_FIELDS = {
    "email": 254,
    "phone": 30,
    "street": 200,
    "city": 100,
    "state": 100,
    "zip_code": 20,
}
ORGANIZATIONS = {
    "businesses": {
        "label": "Business",
        "fields": {"business_name": 200, "business_type": 200, **CONTACT_FIELDS},
    },
    "nonprofits": {"label": "Nonprofit", "fields": {"organization_name": 200, **CONTACT_FIELDS}},
}

ORGANIZATION_QUERIES = {
    "businesses": {
        "count": organization_queries.COUNT_BUSINESSES,
        "list": organization_queries.LIST_BUSINESSES,
        "get": organization_queries.GET_BUSINESS,
        "lock": organization_queries.LOCK_BUSINESS,
        "create": organization_queries.CREATE_BUSINESS,
        "update": organization_queries.UPDATE_BUSINESS,
        "pending_pickups": organization_queries.COUNT_BUSINESS_PENDING_PICKUPS,
        "set_active": organization_queries.SET_BUSINESS_ACTIVE,
        "choices": organization_queries.BUSINESS_CHOICES,
    },
    "nonprofits": {
        "count": organization_queries.COUNT_NONPROFITS,
        "list": organization_queries.LIST_NONPROFITS,
        "get": organization_queries.GET_NONPROFIT,
        "lock": organization_queries.LOCK_NONPROFIT,
        "create": organization_queries.CREATE_NONPROFIT,
        "update": organization_queries.UPDATE_NONPROFIT,
        "pending_pickups": organization_queries.COUNT_NONPROFIT_PENDING_PICKUPS,
        "set_active": organization_queries.SET_NONPROFIT_ACTIVE,
        "choices": organization_queries.NONPROFIT_CHOICES,
    },
}


class NotFound(Exception):
    pass


class InvalidInput(Exception):
    """A validation message safe to show in a form."""


def organization_config(kind):
    if kind not in ORGANIZATIONS:
        raise NotFound
    return ORGANIZATIONS[kind]


def _page(db, count_query, list_query, params, page):
    try:
        number = int(page)
        if number < 1:
            raise ValueError
    except (TypeError, ValueError):
        raise InvalidInput("Page must be a positive whole number.") from None
    total = db.execute(count_query, params).fetchone()["n"]
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    number = min(number, pages)
    rows = db.execute(
        list_query,
        {
            **params,
            "limit": PAGE_SIZE,
            "offset": (number - 1) * PAGE_SIZE,
        },
    ).fetchall()
    return {"rows": rows, "total": total, "page": number, "pages": pages}


def _search(value):
    text = (value or "").strip()
    if "\x00" in text:
        raise InvalidInput("Search contains an invalid character.")
    if len(text) > 200:
        raise InvalidInput("Search must be 200 characters or fewer.")
    return "%" + text.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"


def _active_filter(value):
    if value not in ("", "active", "inactive"):
        raise InvalidInput("Choose all, active, or inactive records.")
    return None if not value else value == "active"


def _clean_fields(values, fields):
    form = {field: values.get(field, "").strip() for field in fields}
    for field, limit in fields.items():
        label = field.replace("_", " ").capitalize()
        if "\x00" in form[field]:
            raise InvalidInput(f"{label} contains an invalid character.")
        if not form[field] or len(form[field]) > limit:
            raise InvalidInput(f"{label} is required and must be {limit} characters or fewer.")
    if "email" in form:
        form["email"] = form["email"].lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", form["email"]):
            raise InvalidInput("Enter a valid email address.")
    return form


def list_organizations(db, kind, *, q="", active="", page=1):
    organization_config(kind)
    statements = ORGANIZATION_QUERIES[kind]
    params = {"q": _search(q), "active": _active_filter(active)}
    return _page(db, statements["count"], statements["list"], params, page)


def get_organization(db, kind, organization_id, *, lock=False):
    organization_config(kind)
    query = ORGANIZATION_QUERIES[kind]["lock" if lock else "get"]
    row = db.execute(query, {"organization_id": organization_id}).fetchone()
    if row is None:
        raise NotFound
    return row


def save_organization(db, kind, values, organization_id=None):
    config = organization_config(kind)
    form = _clean_fields(values, config["fields"])
    statements = ORGANIZATION_QUERIES[kind]
    query = statements["create"] if organization_id is None else statements["update"]
    row = db.execute(query, {**form, "organization_id": organization_id}).fetchone()
    if row is None:
        raise NotFound
    return row["id"]


def set_organization_active(db, kind, organization_id, active):
    organization_config(kind)
    statements = ORGANIZATION_QUERIES[kind]
    params = {"organization_id": organization_id, "active": active}
    with db.transaction():
        get_organization(db, kind, organization_id, lock=True)
        if not active:
            # Approvals retain SHARE locks through reservation creation.
            pending = db.execute(statements["pending_pickups"], params).fetchone()["n"]
            if pending:
                raise InvalidInput(
                    f"Resolve the {pending} outstanding pickup reservation(s) before deactivating this organization."
                )
        db.execute(statements["set_active"], params)


def organization_choices(db, *, active_only=False):
    return {
        kind: db.execute(statements["choices"], {"active_only": active_only}).fetchall()
        for kind, statements in ORGANIZATION_QUERIES.items()
    }


def list_accounts(db, *, q="", active="", role="", has_requests=False, page=1):
    if role and role not in ROLES:
        raise InvalidInput("Choose a valid account role.")
    params = {
        "q": _search(q),
        "active": _active_filter(active),
        "role": role,
        "has_requests": has_requests,
    }
    return _page(db, account_queries.COUNT_ACCOUNTS, account_queries.LIST_ACCOUNTS, params, page)


def get_account(db, account_id):
    row = db.execute(account_queries.GET_ACCOUNT, {"account_id": account_id}).fetchone()
    if row is None:
        raise NotFound
    return row


def _check_email(db, email, account_id=None):
    if db.execute(
        account_queries.CHECK_EMAIL, {"email": email, "account_id": account_id}
    ).fetchone():
        raise InvalidInput("An account with this email already exists.")


def _password(values):
    password = values.get("password", "")
    if not 8 <= len(password) <= 128:
        raise InvalidInput("Password must be between 8 and 128 characters.")
    if password != values.get("password_confirm", ""):
        raise InvalidInput("Passwords must match.")
    return generate_password_hash(password)


def _optional_id(value):
    if value in (None, ""):
        return None
    try:
        result = int(value)
        if result <= 0 or result > 9223372036854775807:
            raise ValueError
        return result
    except (TypeError, ValueError):
        raise InvalidInput("Choose a valid organization.") from None


def create_account(db, values):
    form = _clean_fields(values, {"name": 200, "email": 254})
    role = values.get("account_type", "")
    business_id = _optional_id(values.get("business_id"))
    nonprofit_id = _optional_id(values.get("nonprofit_id"))
    valid = (
        (role == "DONOR_STAFF" and business_id is not None and nonprofit_id is None)
        or (
            role in ("DELEGATE", "NONPROFIT_ADMIN")
            and business_id is None
            and nonprofit_id is not None
        )
        or (role == "PLATFORM_ADMIN" and business_id is None and nonprofit_id is None)
    )
    if not valid:
        raise InvalidInput(
            "Donor staff need one business; nonprofit roles need one nonprofit; platform admins have neither."
        )
    password_hash = _password(values)
    try:
        with db.transaction():
            if business_id or nonprofit_id:
                query = (
                    organization_queries.LOCK_BUSINESS_ACCESS
                    if business_id
                    else organization_queries.LOCK_NONPROFIT_ACCESS
                )
                org = db.execute(query, {"organization_id": business_id or nonprofit_id}).fetchone()
                if org is None or not org["is_active"]:
                    raise InvalidInput("Choose an active organization.")
            _check_email(db, form["email"])
            return db.execute(
                account_queries.CREATE_ACCOUNT,
                {
                    **form,
                    "credential_hash": password_hash,
                    "account_type": role,
                    "business_id": business_id,
                    "nonprofit_id": nonprofit_id,
                },
            ).fetchone()["account_id"]
    except errors.UniqueViolation:
        raise InvalidInput("An account with this email already exists.") from None


def edit_account(db, account_id, values):
    form = _clean_fields(values, {"name": 200, "email": 254})
    try:
        with db.transaction():
            account = get_account(db, account_id)
            for field in ("account_type", "business_id", "nonprofit_id"):
                if field in values and str(values[field] or "") != str(account[field] or ""):
                    raise InvalidInput(
                        "Role and affiliation are fixed. Create a separate account to change them."
                    )
            _check_email(db, form["email"], account_id)
            db.execute(account_queries.UPDATE_ACCOUNT, {**form, "account_id": account_id})
    except errors.UniqueViolation:
        raise InvalidInput("An account with this email already exists.") from None


def reset_password(db, account_id, values):
    password_hash = _password(values)
    row = db.execute(
        account_queries.RESET_PASSWORD,
        {
            "credential_hash": password_hash,
            "account_id": account_id,
        },
    ).fetchone()
    if row is None:
        raise NotFound


def set_account_active(db, account_id, active):
    with db.transaction():
        account = get_account(db, account_id)
        if account["account_type"] == "PLATFORM_ADMIN":
            # Lock all admin rows in ID order so concurrent deactivations cannot leave zero.
            admins = db.execute(account_queries.LOCK_PLATFORM_ADMINS).fetchall()
            if not active and not any(
                a["is_active"] and a["account_id"] != account_id for a in admins
            ):
                raise InvalidInput("Keep at least one active platform administrator.")
        if active and (account["business_id"] or account["nonprofit_id"]):
            query = (
                organization_queries.LOCK_BUSINESS_ACCESS
                if account["business_id"]
                else organization_queries.LOCK_NONPROFIT_ACCESS
            )
            org = db.execute(
                query,
                {
                    "organization_id": account["business_id"] or account["nonprofit_id"],
                },
            ).fetchone()
            if not org["is_active"]:
                raise InvalidInput("Reactivate the organization before reactivating this account.")
        db.execute(account_queries.SET_ACCOUNT_ACTIVE, {"active": active, "account_id": account_id})


def dashboard(db):
    return db.execute(summary_queries.DASHBOARD).fetchone()


def date_range(values, *, report=False):
    today = datetime.now(APP_TZ).date()
    month_index = today.year * 12 + today.month - 1 - 5
    defaults = (
        {
            "start": date(month_index // 12, month_index % 12 + 1, 1).isoformat(),
            "end": today.isoformat(),
        }
        if report
        else {}
    )
    form = {key: values.get(key, defaults.get(key, "")).strip() for key in ("start", "end")}
    dates = {}
    for key, value in form.items():
        try:
            parsed = date.fromisoformat(value) if value else None
            dates[key] = attach_local(datetime.combine(parsed, time.min)) if parsed else None
        except ValueError:
            raise InvalidInput("Enter dates as YYYY-MM-DD.") from None
    if report and not all(dates.values()):
        raise InvalidInput("Choose both a start and end date for the report.")
    if dates["start"] and dates["end"] and dates["end"] < dates["start"]:
        raise InvalidInput("End date must be on or after start date.")
    try:
        dates["end"] = dates["end"] + timedelta(days=1) if dates["end"] else None
    except OverflowError:
        raise InvalidInput("End date is too far in the future.") from None
    return form, dates


def activity_summary(db, values):
    form, dates = date_range(values, report=True)
    params = {**dates, "timezone": APP_TZ.key}
    # Keep all four results on the same read-only snapshot.
    with db.transaction():
        db.execute(summary_queries.START_SUMMARY_SNAPSHOT)
        monthly = db.execute(summary_queries.MONTHLY_PICKUPS, params).fetchall()
        quantities = db.execute(summary_queries.MONTHLY_QUANTITIES, params).fetchall()
        leaders = {
            "businesses": db.execute(summary_queries.TOP_BUSINESSES, params).fetchall(),
            "nonprofits": db.execute(summary_queries.TOP_NONPROFITS, params).fetchall(),
        }
    return {"monthly": monthly, "quantities": quantities, "leaders": leaders, "form": form}
