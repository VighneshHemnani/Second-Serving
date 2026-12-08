"""Organization, access and activity-summary SQL for platform administrators."""

from datetime import date, datetime, time, timedelta
import re

from psycopg import errors, sql
from werkzeug.security import generate_password_hash

from timeutil import APP_TZ, attach_local

PAGE_SIZE = 20
ROLES = ("DONOR_STAFF", "DELEGATE", "NONPROFIT_ADMIN", "PLATFORM_ADMIN")
CONTACT_FIELDS = {"email": 254, "phone": 30, "street": 200,
                  "city": 100, "state": 100, "zip_code": 20}
ORGANIZATIONS = {
    "businesses": {"table": "business", "id": "business_id", "name": "business_name",
                   "label": "Business", "fields": {"business_name": 200, "business_type": 200, **CONTACT_FIELDS}},
    "nonprofits": {"table": "nonprofit", "id": "nonprofit_id", "name": "organization_name",
                  "label": "Nonprofit", "fields": {"organization_name": 200, **CONTACT_FIELDS}},
}

class NotFound(Exception):
    pass

class InvalidInput(Exception):
    """A validation message safe to show in a form."""

def organization_config(kind):
    if kind not in ORGANIZATIONS:
        raise NotFound
    return ORGANIZATIONS[kind]


def _table(name):
    return sql.Identifier("second_serving", name)

def _page(db, source, columns, where, params, order, page):
    try:
        number = int(page)
        if number < 1:
            raise ValueError
    except (TypeError, ValueError):
        raise InvalidInput("Page must be a positive whole number.") from None
    total = db.execute(sql.SQL("select count(*) as n from {} where {}").format(source, where), params).fetchone()["n"]
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    number = min(number, pages)
    rows = db.execute(
        sql.SQL("select {} from {} where {} order by {} limit %(limit)s offset %(offset)s").format(
            columns, source, where, order),
        {**params, "limit": PAGE_SIZE, "offset": (number - 1) * PAGE_SIZE},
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
    config = organization_config(kind)
    where = sql.SQL("({name} ilike %(q)s escape '!' or email ilike %(q)s escape '!') "
                    "and (%(active)s::boolean is null or is_active = %(active)s)").format(name=sql.Identifier(config["name"]))
    return _page(db, _table(config["table"]), sql.SQL("*, {} as label, {} as id").format(
        sql.Identifier(config["name"]), sql.Identifier(config["id"])), where,
        {"q": _search(q), "active": _active_filter(active)},
        sql.SQL("lower({}), {}").format(sql.Identifier(config["name"]), sql.Identifier(config["id"])), page)

def get_organization(db, kind, organization_id, *, lock=False):
    config = organization_config(kind)
    row = db.execute(sql.SQL("select * from {} where {} = %s{}").format(
        _table(config["table"]), sql.Identifier(config["id"]),
        sql.SQL(" for update" if lock else "")), (organization_id,)).fetchone()
    if row is None:
        raise NotFound
    return row

def save_organization(db, kind, values, organization_id=None):
    config = organization_config(kind)
    form = _clean_fields(values, config["fields"])
    if organization_id is None:
        return db.execute(sql.SQL("insert into {} ({}) values ({}) returning {} as id").format(
            _table(config["table"]), sql.SQL(", ").join(map(sql.Identifier, form)),
            sql.SQL(", ").join(sql.Placeholder() for _ in form), sql.Identifier(config["id"])),
            tuple(form.values())).fetchone()["id"]
    row = db.execute(sql.SQL("update {} set {} where {} = %s returning {} as id").format(
        _table(config["table"]), sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(field)) for field in form),
        sql.Identifier(config["id"]), sql.Identifier(config["id"])), (*form.values(), organization_id)).fetchone()
    if row is None:
        raise NotFound
    return row["id"]

def set_organization_active(db, kind, organization_id, active):
    config = organization_config(kind)
    with db.transaction():
        get_organization(db, kind, organization_id, lock=True)
        if not active:
            # Approvals hold SHARE locks on both organizations through reservation creation.
            scope = "l.business_id" if kind == "businesses" else "r.nonprofit_id"
            pending = db.execute(sql.SQL("""
                select count(*) as n from second_serving.reservation as v
                join second_serving.request as r on r.request_id = v.request_id
                join second_serving.food_listing as l on l.listing_id = v.listing_id
                where {} = %s and v.cancelled_at is null and v.picked_up_at is null
            """).format(sql.SQL(scope)), (organization_id,)).fetchone()["n"]
            if pending:
                raise InvalidInput(f"Resolve the {pending} outstanding pickup reservation(s) before deactivating this organization.")
        db.execute(sql.SQL("update {} set is_active = %s where {} = %s").format(
            _table(config["table"]), sql.Identifier(config["id"])), (active, organization_id))

def organization_choices(db, *, active_only=False):
    result = {}
    for kind, config in ORGANIZATIONS.items():
        result[kind] = db.execute(sql.SQL("select {} as id, {} as label, is_active from {} {} order by lower({}), {}").format(
            sql.Identifier(config["id"]), sql.Identifier(config["name"]), _table(config["table"]),
            sql.SQL("where is_active" if active_only else ""),
            sql.Identifier(config["name"]), sql.Identifier(config["id"]))).fetchall()
    return result

ACCOUNT_SOURCE = sql.SQL("""
    second_serving.account as a
    left join second_serving.business as b on b.business_id = a.business_id
    left join second_serving.nonprofit as n on n.nonprofit_id = a.nonprofit_id
""")
ACCOUNT_COLUMNS = sql.SQL("""
    a.account_id, a.name, a.email, a.account_type, a.is_active, a.created_at,
    a.business_id, a.nonprofit_id, coalesce(b.business_name, n.organization_name) as organization,
    coalesce(b.is_active, n.is_active, true) as organization_active
""")

def list_accounts(db, *, q="", active="", role="", page=1):
    if role and role not in ROLES:
        raise InvalidInput("Choose a valid account role.")
    return _page(db, ACCOUNT_SOURCE, ACCOUNT_COLUMNS, sql.SQL("""
        (a.name ilike %(q)s escape '!' or a.email ilike %(q)s escape '!'
         or coalesce(b.business_name, n.organization_name, '') ilike %(q)s escape '!')
        and (%(active)s::boolean is null or a.is_active = %(active)s)
        and (%(role)s = '' or a.account_type = %(role)s)
    """), {"q": _search(q), "active": _active_filter(active), "role": role}, sql.SQL("lower(a.name), a.account_id"), page)


def get_account(db, account_id):
    row = db.execute(sql.SQL("select {} from {} where a.account_id = %s").format(ACCOUNT_COLUMNS, ACCOUNT_SOURCE), (account_id,)).fetchone()
    if row is None:
        raise NotFound
    return row

def _check_email(db, email, account_id=None):
    if db.execute("select 1 from second_serving.account where lower(email) = %s and (%s::bigint is null or account_id <> %s)",
                  (email, account_id, account_id)).fetchone():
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
    valid = ((role == "DONOR_STAFF" and business_id is not None and nonprofit_id is None)
             or (role in ("DELEGATE", "NONPROFIT_ADMIN") and business_id is None and nonprofit_id is not None)
             or (role == "PLATFORM_ADMIN" and business_id is None and nonprofit_id is None))
    if not valid:
        raise InvalidInput("Donor staff need one business; nonprofit roles need one nonprofit; platform admins have neither.")
    password_hash = _password(values)
    try:
        with db.transaction():
            if business_id or nonprofit_id:
                config = ORGANIZATIONS["businesses" if business_id else "nonprofits"]
                org = db.execute(sql.SQL("select is_active from {} where {} = %s for share").format(
                    _table(config["table"]), sql.Identifier(config["id"])), (business_id or nonprofit_id,)).fetchone()
                if org is None or not org["is_active"]:
                    raise InvalidInput("Choose an active organization.")
            _check_email(db, form["email"])
            return db.execute("""
                insert into second_serving.account (name, email, credential_hash, account_type, business_id, nonprofit_id)
                values (%s, %s, %s, %s, %s, %s) returning account_id
            """, (form["name"], form["email"], password_hash, role, business_id, nonprofit_id)).fetchone()["account_id"]
    except errors.UniqueViolation:
        raise InvalidInput("An account with this email already exists.") from None


def edit_account(db, account_id, values):
    form = _clean_fields(values, {"name": 200, "email": 254})
    try:
        with db.transaction():
            account = get_account(db, account_id)
            for field in ("account_type", "business_id", "nonprofit_id"):
                if field in values and str(values[field] or "") != str(account[field] or ""):
                    raise InvalidInput("Role and affiliation are fixed. Create a separate account to change them.")
            _check_email(db, form["email"], account_id)
            db.execute("update second_serving.account set name = %s, email = %s where account_id = %s",
                       (form["name"], form["email"], account_id))
    except errors.UniqueViolation:
        raise InvalidInput("An account with this email already exists.") from None


def reset_password(db, account_id, values):
    password_hash = _password(values)
    row = db.execute("update second_serving.account set credential_hash = %s where account_id = %s returning account_id",
                     (password_hash, account_id)).fetchone()
    if row is None:
        raise NotFound


def set_account_active(db, account_id, active):
    with db.transaction():
        account = get_account(db, account_id)
        if account["account_type"] == "PLATFORM_ADMIN":
            # Lock all admin rows in ID order so concurrent deactivations cannot leave zero.
            admins = db.execute("select account_id, is_active from second_serving.account where account_type = 'PLATFORM_ADMIN' order by account_id for update").fetchall()
            if not active and not any(a["is_active"] and a["account_id"] != account_id for a in admins):
                raise InvalidInput("Keep at least one active platform administrator.")
        if active and (account["business_id"] or account["nonprofit_id"]):
            config = ORGANIZATIONS["businesses" if account["business_id"] else "nonprofits"]
            org = db.execute(sql.SQL("select is_active from {} where {} = %s for share").format(
                _table(config["table"]), sql.Identifier(config["id"])),
                (account["business_id"] or account["nonprofit_id"],)).fetchone()
            if not org["is_active"]:
                raise InvalidInput("Reactivate the organization before reactivating this account.")
        db.execute("update second_serving.account set is_active = %s where account_id = %s", (active, account_id))


def dashboard(db):
    return db.execute("""
        select (select count(*) from second_serving.business) as businesses,
               (select count(*) from second_serving.business where is_active) as active_businesses,
               (select count(*) from second_serving.nonprofit) as nonprofits,
               (select count(*) from second_serving.nonprofit where is_active) as active_nonprofits,
               (select count(*) from second_serving.account) as accounts,
               (select count(*) from second_serving.account where is_active) as active_accounts,
               count(*) filter (where s.state = 'PENDING') as pending,
               count(*) filter (where s.state = 'COLLECTED') as collected,
               count(*) filter (where s.state = 'RESERVED' and l.pick_window_end >= now()) as upcoming,
               count(*) filter (where s.state = 'RESERVED' and l.pick_window_end < now()) as overdue
        from second_serving.request_status as s
        join second_serving.food_listing as l on l.listing_id = s.listing_id
    """).fetchone()


def date_range(values, *, report=False):
    today = datetime.now(APP_TZ).date()
    month_index = today.year * 12 + today.month - 1 - 5
    defaults = {"start": date(month_index // 12, month_index % 12 + 1, 1).isoformat(), "end": today.isoformat()} if report else {}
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


COMPLETED = """
    select v.picked_up_at, r.requested_qty, l.unit, b.business_id, b.business_name,
           n.nonprofit_id, n.organization_name
    from second_serving.reservation as v
    join second_serving.request as r on r.request_id = v.request_id
    join second_serving.food_listing as l on l.listing_id = v.listing_id
    join second_serving.business as b on b.business_id = l.business_id
    join second_serving.nonprofit as n on n.nonprofit_id = r.nonprofit_id
    where v.picked_up_at >= %(start)s and v.picked_up_at < %(end)s
      and v.cancelled_at is null and r.decision = 'APPROVED'
"""


def activity_summary(db, values):
    form, dates = date_range(values, report=True)
    params = {**dates, "timezone": APP_TZ.key}
    # All queries share one snapshot so counts and quantity tables agree.
    with db.transaction():
        db.execute("set transaction isolation level repeatable read read only")
        
        monthly = db.execute(sql.SQL("""
            with completed as ({}), months as (
                select generate_series(
                    date_trunc('month', %(start)s::timestamptz at time zone %(timezone)s),
                    date_trunc('month', (%(end)s::timestamptz at time zone %(timezone)s) - interval '1 day'),
                    interval '1 month') as month
            )
            select m.month, count(c.picked_up_at) as pickups from months as m
            left join completed as c on date_trunc('month', c.picked_up_at at time zone %(timezone)s) = m.month
            group by m.month order by m.month
        """).format(sql.SQL(COMPLETED)), params).fetchall()

        quantities = db.execute(sql.SQL("""
            with completed as ({})
            select date_trunc('month', picked_up_at at time zone %(timezone)s) as month,
                   unit, count(*) as pickups, sum(requested_qty) as quantity
            from completed group by month, unit order by month, unit
        """).format(sql.SQL(COMPLETED)), params).fetchall()

        leaders = {}

        for kind, config in ORGANIZATIONS.items():
            leaders[kind] = db.execute(sql.SQL("""
                with completed as ({})
                select {} as id, {} as label, count(*) as pickups
                from completed group by {}, {} order by pickups desc, label, id limit 10
            """).format(sql.SQL(COMPLETED), sql.Identifier(config["id"]), sql.Identifier(config["name"]),
                        sql.Identifier(config["id"]), sql.Identifier(config["name"])), params).fetchall()
    return {"monthly": monthly, "quantities": quantities, "leaders": leaders, "form": form}