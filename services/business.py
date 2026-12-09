"""Listing and pickup operations for business staff."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from queries import business as queries
from timeutil import attach_local


LIMITS = {"title": 200, "description": 2000, "food_category": 100, "unit": 30}
LABELS = {
    "title": "Title",
    "description": "Description",
    "food_category": "Category",
    "unit": "Unit",
}


class NotFound(Exception):
    pass


def parse_local_time(text):
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    return attach_local(value) if value.tzinfo is None else value

def _minute(value):
    return value.astimezone(timezone.utc).replace(second=0, microsecond=0)

def parse_listing_form(values):
    names = (
        "title",
        "description",
        "food_category",
        "unit",
        "offered_qty",
        "pick_window_start",
        "pick_window_end",
    )
    form = {name: values.get(name, "").strip() for name in names}
    errors = []
    for name, limit in LIMITS.items():
        if not form[name]:
            errors.append(f"{LABELS[name]} is required.")
        elif len(form[name]) > limit:
            errors.append(f"{LABELS[name]} must be {limit} characters or fewer.")

    qty = None
    try:
        qty = Decimal(form["offered_qty"])
        if not qty.is_finite() or qty <= 0 or qty >= 10**9:
            raise ValueError
        if qty.as_tuple().exponent < -3:
            raise ValueError
    except (InvalidOperation, ValueError):
        qty = None
        errors.append("Quantity must be a number greater than 0 (up to 3 decimal places).")

    start = parse_local_time(form["pick_window_start"])
    end = parse_local_time(form["pick_window_end"])
    if start is None or end is None:
        errors.append("Both the pickup window start and end are required.")
    elif end <= start:
        errors.append("The pickup window must start before it ends.")
    return form, {"qty": qty, "start": start, "end": end}, errors


def list_listings(db, account_id):
    return db.execute(
        queries.LIST_LISTINGS,
        {"account_id": account_id},
    ).fetchall()


def _lock_active_business(db, account_id):
    business = db.execute(queries.LOCK_ACTIVE_BUSINESS, {"account_id": account_id}).fetchone()
    if business is None or not business["is_active"]:
        raise NotFound


def create_listing(db, account_id, values):
    form, data, errors = parse_listing_form(values)
    if data["start"] and data["start"] <= datetime.now(timezone.utc):
        errors.append("The pickup window must start in the future.")
    if not errors:
        with db.transaction():
            _lock_active_business(db, account_id)
            db.execute(
                queries.CREATE_LISTING,
                {
                    **form,
                    "offered_qty": data["qty"],
                    "pick_window_start": data["start"],
                    "pick_window_end": data["end"],
                    "account_id": account_id,
                },
            )
    return form, errors


def get_listing(db, account_id, listing_id, *, for_update=False):
    query = queries.LOCK_LISTING if for_update else queries.GET_LISTING
    listing = db.execute(query, {"listing_id": listing_id, "account_id": account_id}).fetchone()
    if listing is None:
        raise NotFound
    return listing


def update_listing(db, account_id, listing_id, values):
    # Keep the listing lock through the commitment checks and update.
    with db.transaction():
        _lock_active_business(db, account_id)
        listing = get_listing(db, account_id, listing_id, for_update=True)
        form, data, errors = parse_listing_form(values)
        state = values.get("listing_state", "")
        if state not in ("OPEN", "CLOSED"):
            state = listing["listing_state"]
            now = datetime.now(timezone.utc)
        if data["start"] and _minute(data["start"]) != _minute(listing["pick_window_start"]):
            if data["start"] <= now:
                errors.append("The pickup window must start in the future.")
        if data["end"] and _minute(data["end"]) != _minute(listing["pick_window_end"]):
            if data["end"] <= now:
                errors.append("The pickup window must end in the future.")

        if not errors:
            commitments = db.execute(
                queries.GET_LISTING_COMMITMENTS,
                {"start": data["start"], "end": data["end"], "listing_id": listing_id},
            ).fetchone()
            if data["qty"] < commitments["reserved_qty"]:
                reserved_qty = f"{commitments['reserved_qty'].normalize():f}"
                errors.append(
                    "The quantity can't be lower than what is already reserved "
                    f"({reserved_qty} {listing['unit']})."
                )
            if commitments["outside_window"]:
                errors.append(
                    "The new pickup window would leave an existing reservation's "
                    "planned pickup time outside the window."
                )
            if form["unit"] != listing["unit"]:
                open_items = db.execute(
                    queries.COUNT_OPEN_REQUESTS,
                    {"listing_id": listing_id},
                ).fetchone()
                if open_items["n"]:
                    errors.append(
                        "The unit can't change while there are pending requests "
                        "or active reservations."
                    )

        if not errors:
            db.execute(
                queries.UPDATE_LISTING,
                {
                    **form,
                    "offered_qty": data["qty"],
                    "pick_window_start": data["start"],
                    "pick_window_end": data["end"],
                    "listing_state": state,
                    "listing_id": listing_id,
                },
            )
    return form, state, errors


def list_reservations(db, account_id):
    return db.execute(
        queries.LIST_RESERVATIONS,
        {"account_id": account_id},
    ).fetchall()


def get_reservation(db, account_id, res_id):
    reservation = db.execute(
        queries.GET_RESERVATION,
        {"res_id": res_id, "account_id": account_id},
    ).fetchone()
    if reservation is None:
        raise NotFound
    return reservation


def confirm_pickup(db, account_id, res_id, notes):
    done = db.execute(
        queries.CONFIRM_PICKUP,
        {"account_id": account_id, "notes": notes or None, "res_id": res_id},
    ).fetchone()
    return done is not None
