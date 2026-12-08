"""Listing and pickup operations for business staff."""

from datetime import datetime
from decimal import Decimal, InvalidOperation

from timeutil import attach_local

MY_BUSINESS = (
    "(select a.business_id from second_serving.account as a "
    "where a.account_id = %s)"
)
LIMITS = {"title": 200, "description": 2000, "food_category": 100, "unit": 30}
LABELS = {
    "title": "Title", "description": "Description",
    "food_category": "Category", "unit": "Unit",
}


class NotFound(Exception):
    pass

def parse_local_time(text):
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    return attach_local(value) if value.tzinfo is None else value


def parse_listing_form(values):
    names = ("title", "description", "food_category", "unit", "offered_qty",
             "pick_window_start", "pick_window_end")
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
        f"""
        select fl.listing_id, fl.title, fl.food_category, fl.unit,
               fl.offered_qty, fl.pick_window_start, fl.pick_window_end,
               fl.listing_state,
               fl.offered_qty - coalesce(
                   sum(req.requested_qty) filter (where res.cancelled_at is null), 0
               ) as available_qty
        from second_serving.food_listing as fl
        left join second_serving.reservation as res on res.listing_id = fl.listing_id
        left join second_serving.request as req on req.request_id = res.request_id
        where fl.business_id = {MY_BUSINESS}
        group by fl.listing_id
        order by fl.pick_window_start desc
        """,
        (account_id,),
    ).fetchall()


def _lock_active_business(db, account_id):
    business = db.execute("""
        select b.is_active from second_serving.business as b
        join second_serving.account as a on a.business_id = b.business_id
        where a.account_id = %s for share of b
    """, (account_id,)).fetchone()
    if business is None or not business["is_active"]:
        raise NotFound


def create_listing(db, account_id, values):
    form, data, errors = parse_listing_form(values)
    if not errors:
        with db.transaction():
            _lock_active_business(db, account_id)
            db.execute(
                """
                insert into second_serving.food_listing
                    (title, description, food_category, unit, offered_qty,
                     pick_window_start, pick_window_end, business_id)
                select %s, %s, %s, %s, %s, %s, %s, a.business_id
                from second_serving.account as a
                where a.account_id = %s
                """,
                (form["title"], form["description"], form["food_category"],
                 form["unit"], data["qty"], data["start"], data["end"], account_id),
            )
    return form, errors


def get_listing(db, account_id, listing_id, *, for_update=False):
    lock = " for update" if for_update else ""
    listing = db.execute(
        f"""
        select fl.listing_id, fl.title, fl.description, fl.food_category,
               fl.unit, fl.offered_qty, fl.pick_window_start,
               fl.pick_window_end, fl.listing_state
        from second_serving.food_listing as fl
        where fl.listing_id = %s and fl.business_id = {MY_BUSINESS}{lock}
        """,
        (listing_id, account_id),
    ).fetchone()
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

        if not errors:
            commitments = db.execute(
                """
                select coalesce(sum(req.requested_qty), 0) as reserved_qty,
                       count(*) filter (
                           where req.planned_pickup_at is not null
                             and (req.planned_pickup_at < %s
                                  or req.planned_pickup_at > %s)
                       ) as outside_window
                from second_serving.reservation as res
                join second_serving.request as req on req.request_id = res.request_id
                where res.listing_id = %s and res.cancelled_at is null
                """,
                (data["start"], data["end"], listing_id),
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
                    """
                    select count(*) as n
                    from second_serving.request as req
                    left join second_serving.reservation as res
                           on res.request_id = req.request_id
                    where req.listing_id = %s
                      and (req.decision is null
                           or (res.res_id is not null and res.cancelled_at is null))
                    """,
                    (listing_id,),
                ).fetchone()
                if open_items["n"]:
                    errors.append(
                        "The unit can't change while there are pending requests "
                        "or active reservations."
                    )

        if not errors:
            db.execute(
                """
                update second_serving.food_listing
                set title = %s, description = %s, food_category = %s, unit = %s,
                    offered_qty = %s, pick_window_start = %s,
                    pick_window_end = %s, listing_state = %s
                where listing_id = %s
                """,
                (form["title"], form["description"], form["food_category"],
                 form["unit"], data["qty"], data["start"], data["end"], state, listing_id),
            )
    return form, state, errors


def list_reservations(db, account_id):
    return db.execute(
        f"""
        select res.res_id, res.reserved_at, res.cancelled_at,
               res.cancellation_reason, res.picked_up_at, res.confirmation_notes,
               fl.title, fl.unit, req.requested_qty, req.planned_pickup_at,
               n.organization_name, n.phone, confirmer.name as confirmer_name,
               case
                   when res.cancelled_at is not null then 'CANCELLED'
                   when res.picked_up_at is not null then 'COLLECTED'
                   else 'RESERVED'
               end as reservation_state
        from second_serving.reservation as res
        join second_serving.food_listing as fl on fl.listing_id = res.listing_id
        join second_serving.request as req on req.request_id = res.request_id
        join second_serving.nonprofit as n on n.nonprofit_id = req.nonprofit_id
        left join second_serving.account as confirmer
               on confirmer.account_id = res.confirmer_account_id
        where fl.business_id = {MY_BUSINESS}
        order by (res.cancelled_at is null and res.picked_up_at is null) desc,
                 res.reserved_at desc
        """,
        (account_id,),
    ).fetchall()


def get_reservation(db, account_id, res_id):
    reservation = db.execute(
        f"""
        select res.res_id, res.cancelled_at, res.picked_up_at,
               fl.title, fl.unit, req.requested_qty, n.organization_name
        from second_serving.reservation as res
        join second_serving.food_listing as fl on fl.listing_id = res.listing_id
        join second_serving.request as req on req.request_id = res.request_id
        join second_serving.nonprofit as n on n.nonprofit_id = req.nonprofit_id
        where res.res_id = %s and fl.business_id = {MY_BUSINESS}
        """,
        (res_id, account_id),
    ).fetchone()
    if reservation is None:
        raise NotFound
    return reservation


def confirm_pickup(db, account_id, res_id, notes):
    done = db.execute(
        f"""
        update second_serving.reservation as res
        set confirmer_account_id = %s,
            picked_up_at = current_timestamp,
            confirmation_notes = %s
        where res.res_id = %s
          and res.cancelled_at is null
          and res.picked_up_at is null
          and res.listing_id in (
              select fl.listing_id from second_serving.food_listing as fl
              where fl.business_id = {MY_BUSINESS})
        returning res.res_id
        """,
        (account_id, notes or None, res_id, account_id),
    ).fetchone()
    return done is not None
