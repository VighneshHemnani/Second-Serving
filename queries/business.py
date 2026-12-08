"""Complete, parameterized SQL statements for business."""

# Part 2 Q4: scope the business lookup to the signed-in donor.
LIST_LISTINGS = """
    SELECT fl.listing_id,
           fl.title,
           fl.food_category,
           fl.unit,
           fl.offered_qty,
           fl.pick_window_start,
           fl.pick_window_end,
           fl.listing_state,
           fl.offered_qty - COALESCE(SUM(req.requested_qty) FILTER (WHERE res.cancelled_at IS NULL), 0) AS
               available_qty
      FROM second_serving.food_listing AS fl
      LEFT JOIN second_serving.reservation AS res
        ON res.listing_id = fl.listing_id
      LEFT JOIN second_serving.request AS req
        ON req.request_id = res.request_id
     WHERE fl.business_id = (
            SELECT a.business_id
              FROM second_serving.account AS a
             WHERE a.account_id = %(account_id)s
           )
     GROUP BY fl.listing_id
     ORDER BY fl.pick_window_start DESC
"""

LOCK_ACTIVE_BUSINESS = """
    SELECT b.is_active
      FROM second_serving.business AS b
      JOIN second_serving.account AS a
        ON a.business_id = b.business_id
     WHERE a.account_id = %(account_id)s
       FOR SHARE OF b
"""

CREATE_LISTING = """
    INSERT INTO second_serving.food_listing (
        title,
        description,
        food_category,
        unit,
        offered_qty,
        pick_window_start,
        pick_window_end,
        business_id
    )
    SELECT %(title)s,
           %(description)s,
           %(food_category)s,
           %(unit)s,
           %(offered_qty)s,
           %(pick_window_start)s,
           %(pick_window_end)s,
           a.business_id
      FROM second_serving.account AS a
     WHERE a.account_id = %(account_id)s
"""

GET_LISTING = """
    SELECT fl.listing_id,
           fl.title,
           fl.description,
           fl.food_category,
           fl.unit,
           fl.offered_qty,
           fl.pick_window_start,
           fl.pick_window_end,
           fl.listing_state
      FROM second_serving.food_listing AS fl
     WHERE fl.listing_id = %(listing_id)s
       AND fl.business_id = (
            SELECT a.business_id
              FROM second_serving.account AS a
             WHERE a.account_id = %(account_id)s
           )
"""

LOCK_LISTING = """
    SELECT fl.listing_id,
           fl.title,
           fl.description,
           fl.food_category,
           fl.unit,
           fl.offered_qty,
           fl.pick_window_start,
           fl.pick_window_end,
           fl.listing_state
      FROM second_serving.food_listing AS fl
     WHERE fl.listing_id = %(listing_id)s
       AND fl.business_id = (
            SELECT a.business_id
              FROM second_serving.account AS a
             WHERE a.account_id = %(account_id)s
           )
       FOR UPDATE
"""

GET_LISTING_COMMITMENTS = """
    SELECT COALESCE(SUM(req.requested_qty), 0) AS reserved_qty,
           COUNT(*) FILTER (WHERE req.planned_pickup_at IS NOT NULL AND (req.planned_pickup_at < %(start)s OR
               req.planned_pickup_at > %(end)s)) AS outside_window
      FROM second_serving.reservation AS res
      JOIN second_serving.request AS req
        ON req.request_id = res.request_id
     WHERE res.listing_id = %(listing_id)s
       AND res.cancelled_at IS NULL
"""

COUNT_OPEN_REQUESTS = """
    SELECT COUNT(*) AS n
      FROM second_serving.request AS req
      LEFT JOIN second_serving.reservation AS res
        ON res.request_id = req.request_id
     WHERE req.listing_id = %(listing_id)s
       AND (req.decision IS NULL OR (res.res_id IS NOT NULL AND res.cancelled_at IS NULL))
"""

UPDATE_LISTING = """
    UPDATE second_serving.food_listing
       SET title = %(title)s,
           description = %(description)s,
           food_category = %(food_category)s,
           unit = %(unit)s,
           offered_qty = %(offered_qty)s,
           pick_window_start = %(pick_window_start)s,
           pick_window_end = %(pick_window_end)s,
           listing_state = %(listing_state)s
     WHERE listing_id = %(listing_id)s
"""

# Part 2 Q5: quantity comes from the request; state is derived below.
LIST_RESERVATIONS = """
    SELECT res.res_id,
           res.reserved_at,
           res.cancelled_at,
           res.cancellation_reason,
           res.picked_up_at,
           res.confirmation_notes,
           fl.title,
           fl.unit,
           req.requested_qty,
           req.planned_pickup_at,
           n.organization_name,
           n.phone,
           confirmer.name AS confirmer_name,
           CASE WHEN res.cancelled_at IS NOT NULL THEN 'CANCELLED'
                WHEN res.picked_up_at IS NOT NULL THEN 'COLLECTED'
                ELSE 'RESERVED'
                 END AS reservation_state
      FROM second_serving.reservation AS res
      JOIN second_serving.food_listing AS fl
        ON fl.listing_id = res.listing_id
      JOIN second_serving.request AS req
        ON req.request_id = res.request_id
      JOIN second_serving.nonprofit AS n
        ON n.nonprofit_id = req.nonprofit_id
      LEFT JOIN second_serving.account AS confirmer
        ON confirmer.account_id = res.confirmer_account_id
     WHERE fl.business_id = (
            SELECT a.business_id
              FROM second_serving.account AS a
             WHERE a.account_id = %(account_id)s
           )
     ORDER BY (res.cancelled_at IS NULL AND res.picked_up_at IS NULL) DESC, res.reserved_at DESC
"""

GET_RESERVATION = """
    SELECT res.res_id,
           res.cancelled_at,
           res.picked_up_at,
           fl.title,
           fl.unit,
           req.requested_qty,
           n.organization_name
      FROM second_serving.reservation AS res
      JOIN second_serving.food_listing AS fl
        ON fl.listing_id = res.listing_id
      JOIN second_serving.request AS req
        ON req.request_id = res.request_id
      JOIN second_serving.nonprofit AS n
        ON n.nonprofit_id = req.nonprofit_id
     WHERE res.res_id = %(res_id)s
       AND fl.business_id = (
            SELECT a.business_id
              FROM second_serving.account AS a
             WHERE a.account_id = %(account_id)s
           )
"""

CONFIRM_PICKUP = """
    UPDATE second_serving.reservation AS res
       SET confirmer_account_id = %(account_id)s,
           picked_up_at = CURRENT_TIMESTAMP,
           confirmation_notes = %(notes)s
     WHERE res.res_id = %(res_id)s
       AND res.cancelled_at IS NULL
       AND res.picked_up_at IS NULL
       AND res.listing_id IN (
            SELECT fl.listing_id
              FROM second_serving.food_listing AS fl
             WHERE fl.business_id = (
                    SELECT a.business_id
                      FROM second_serving.account AS a
                     WHERE a.account_id = %(account_id)s
                   )
           )
    RETURNING res.res_id
"""
