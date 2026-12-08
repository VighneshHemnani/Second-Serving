"""Complete, parameterized SQL statements for requests."""

# Part 2 Q1: future_only restricts windows to those that have not started.
LIST_OPEN_LISTINGS = """
    SELECT l.listing_id,
           l.title,
           l.description,
           l.food_category,
           l.unit,
           l.offered_qty,
           l.pick_window_start,
           l.pick_window_end,
           b.business_name,
           COALESCE(a.available_qty, l.offered_qty) AS available_qty
      FROM second_serving.food_listing AS l
      JOIN second_serving.business AS b
        ON b.business_id = l.business_id
      LEFT JOIN second_serving.listing_availability AS a
        ON a.listing_id = l.listing_id
     WHERE b.is_active
       AND l.listing_state = 'OPEN'
       AND l.pick_window_end > NOW()
       AND (NOT %(future_only)s OR l.pick_window_start > CURRENT_TIMESTAMP)
     ORDER BY l.pick_window_start,
              l.listing_id
"""

GET_OPEN_LISTING = """
    SELECT l.listing_id,
           l.title,
           l.description,
           l.food_category,
           l.unit,
           l.offered_qty,
           l.pick_window_start,
           l.pick_window_end,
           b.business_name,
           COALESCE(a.available_qty, l.offered_qty) AS available_qty
      FROM second_serving.food_listing AS l
      JOIN second_serving.business AS b
        ON b.business_id = l.business_id
      LEFT JOIN second_serving.listing_availability AS a
        ON a.listing_id = l.listing_id
     WHERE b.is_active
       AND l.listing_state = 'OPEN'
       AND l.pick_window_end > NOW()
       AND l.listing_id = %(listing_id)s
"""

LOCK_LISTING_BUSINESS = """
    SELECT b.is_active
      FROM second_serving.business AS b
      JOIN second_serving.food_listing AS l
        ON l.business_id = b.business_id
     WHERE l.listing_id = %(listing_id)s
       FOR SHARE OF b
"""

LOCK_NONPROFIT = """
    SELECT is_active
      FROM second_serving.nonprofit
     WHERE nonprofit_id = %(nonprofit_id)s
       FOR SHARE
"""

LOCK_LISTING_FOR_REQUEST = """
    SELECT listing_id
      FROM second_serving.food_listing
     WHERE listing_id = %(listing_id)s
       FOR SHARE
"""

CREATE_REQUEST = """
    INSERT INTO second_serving.request (
        requested_qty,
        submitted_at,
        planned_pickup_at,
        request_notes,
        submitted_by_account_id,
        nonprofit_id,
        listing_id
    )
    SELECT %(qty)s::NUMERIC,
           NOW(),
           %(pickup)s::TIMESTAMPTZ,
           %(notes)s::TEXT,
           %(account_id)s,
           %(nonprofit_id)s,
           l.listing_id
      FROM second_serving.food_listing AS l
     WHERE l.listing_id = %(listing_id)s
       AND l.listing_state = 'OPEN'
       AND l.pick_window_end > NOW()
       AND %(qty)s::NUMERIC > 0
       AND %(qty)s::NUMERIC <= l.offered_qty
       AND (%(pickup)s::TIMESTAMPTZ IS NULL OR (%(pickup)s::TIMESTAMPTZ >= l.pick_window_start AND
           %(pickup)s::TIMESTAMPTZ <= l.pick_window_end))
    RETURNING request_id
"""

GET_LISTING_REQUEST_LIMITS = """
    SELECT listing_state,
           offered_qty,
           pick_window_end > NOW() AS window_open
      FROM second_serving.food_listing
     WHERE listing_id = %(listing_id)s
"""

COUNT_MY_REQUESTS_BY_STATE = """
    SELECT s.state::TEXT AS state,
           COUNT(*) AS n
      FROM second_serving.request AS r
      JOIN second_serving.request_status AS s
        ON s.request_id = r.request_id
     WHERE r.submitted_by_account_id = %(account_id)s
     GROUP BY s.state
"""

LIST_MY_REQUESTS = """
    SELECT r.request_id,
           r.requested_qty,
           r.submitted_at,
           l.title,
           l.unit,
           l.pick_window_end,
           s.state::TEXT AS state,
           (s.state::TEXT = 'RESERVED' AND l.pick_window_end < NOW()) AS is_overdue
      FROM second_serving.request AS r
      JOIN second_serving.request_status AS s
        ON s.request_id = r.request_id
      JOIN second_serving.food_listing AS l
        ON l.listing_id = r.listing_id
     WHERE r.submitted_by_account_id = %(account_id)s
       AND (%(state)s::TEXT IS NULL OR s.state::TEXT = %(state)s::TEXT)
     ORDER BY r.submitted_at DESC,
              r.request_id DESC
     LIMIT %(limit)s
"""

GET_MY_REQUEST = """
    SELECT r.request_id,
           r.requested_qty,
           r.submitted_at,
           r.planned_pickup_at,
           r.request_notes,
           r.decision,
           r.reviewed_at,
           r.review_notes,
           l.title,
           l.unit,
           l.pick_window_start,
           l.pick_window_end,
           b.business_name,
           s.state::TEXT AS state,
           (s.state::TEXT = 'RESERVED' AND l.pick_window_end < NOW()) AS is_overdue,
           v.res_id,
           v.reserved_at,
           v.picked_up_at,
           v.cancelled_at,
           v.cancellation_reason,
           ca.account_type AS cancelled_by_type
      FROM second_serving.request AS r
      JOIN second_serving.request_status AS s
        ON s.request_id = r.request_id
      JOIN second_serving.food_listing AS l
        ON l.listing_id = r.listing_id
      JOIN second_serving.business AS b
        ON b.business_id = l.business_id
      LEFT JOIN second_serving.reservation AS v
        ON v.request_id = r.request_id
      LEFT JOIN second_serving.account AS ca
        ON ca.account_id = v.cancelled_by_account_id
     WHERE r.request_id = %(request_id)s
       AND r.submitted_by_account_id = %(account_id)s
"""

GET_ORG_DASHBOARD = """
    SELECT COUNT(*) FILTER (WHERE s.state::TEXT = 'PENDING') AS pending,
           COUNT(*) FILTER (WHERE s.state::TEXT = 'RESERVED' AND l.pick_window_end >= NOW()) AS upcoming,
           COUNT(*) FILTER (WHERE s.state::TEXT = 'RESERVED' AND l.pick_window_end < NOW()) AS overdue
      FROM second_serving.request AS r
      JOIN second_serving.request_status AS s
        ON s.request_id = r.request_id
      JOIN second_serving.food_listing AS l
        ON l.listing_id = r.listing_id
     WHERE r.nonprofit_id = %(nonprofit_id)s
"""

LIST_UPCOMING_PICKUPS = """
    SELECT r.request_id,
           r.requested_qty,
           r.planned_pickup_at,
           l.title,
           l.unit,
           l.pick_window_start,
           l.pick_window_end,
           d.name AS delegate_name
      FROM second_serving.request AS r
      JOIN second_serving.request_status AS s
        ON s.request_id = r.request_id
      JOIN second_serving.food_listing AS l
        ON l.listing_id = r.listing_id
      JOIN second_serving.account AS d
        ON d.account_id = r.submitted_by_account_id
     WHERE r.nonprofit_id = %(nonprofit_id)s
       AND s.state::TEXT = 'RESERVED'
       AND l.pick_window_end >= NOW()
     ORDER BY l.pick_window_start,
              r.request_id
     LIMIT %(limit)s
"""

LIST_ORG_REQUESTS = """
    SELECT r.request_id,
           r.requested_qty,
           r.submitted_at,
           l.title,
           l.unit,
           d.name AS delegate_name,
           s.state::TEXT AS state,
           (s.state::TEXT = 'RESERVED' AND l.pick_window_end < NOW()) AS is_overdue
      FROM second_serving.request AS r
      JOIN second_serving.request_status AS s
        ON s.request_id = r.request_id
      JOIN second_serving.food_listing AS l
        ON l.listing_id = r.listing_id
      JOIN second_serving.account AS d
        ON d.account_id = r.submitted_by_account_id
     WHERE r.nonprofit_id = %(nonprofit_id)s
       AND (%(state)s::TEXT IS NULL OR s.state::TEXT = %(state)s::TEXT)
     ORDER BY r.submitted_at DESC,
              r.request_id DESC
"""

GET_ORG_REQUEST = """
    SELECT r.request_id,
           r.requested_qty,
           r.submitted_at,
           r.planned_pickup_at,
           r.request_notes,
           r.decision,
           r.reviewed_at,
           r.review_notes,
           l.listing_id,
           l.title,
           l.description,
           l.food_category,
           l.unit,
           l.offered_qty,
           l.listing_state,
           l.pick_window_start,
           l.pick_window_end,
           (l.pick_window_end > NOW()) AS window_open,
           b.business_name,
           COALESCE(a.available_qty, l.offered_qty) AS available_qty,
           d.name AS delegate_name,
           d.email AS delegate_email,
           rv.name AS reviewer_name,
           s.state::TEXT AS state,
           (s.state::TEXT = 'RESERVED' AND l.pick_window_end < NOW()) AS is_overdue,
           v.res_id,
           v.reserved_at,
           v.picked_up_at,
           v.cancelled_at,
           v.cancellation_reason
      FROM second_serving.request AS r
      JOIN second_serving.request_status AS s
        ON s.request_id = r.request_id
      JOIN second_serving.food_listing AS l
        ON l.listing_id = r.listing_id
      JOIN second_serving.business AS b
        ON b.business_id = l.business_id
      JOIN second_serving.account AS d
        ON d.account_id = r.submitted_by_account_id
      LEFT JOIN second_serving.listing_availability AS a
        ON a.listing_id = l.listing_id
      LEFT JOIN second_serving.account AS rv
        ON rv.account_id = r.reviewer_account_id
      LEFT JOIN second_serving.reservation AS v
        ON v.request_id = r.request_id
     WHERE r.request_id = %(request_id)s
       AND r.nonprofit_id = %(nonprofit_id)s
"""

LOCK_REQUEST = """
    SELECT request_id,
           listing_id,
           requested_qty,
           decision,
           planned_pickup_at
      FROM second_serving.request
     WHERE request_id = %(request_id)s
       AND nonprofit_id = %(nonprofit_id)s
       FOR UPDATE
"""

LOCK_LISTING = """
    SELECT listing_state,
           offered_qty,
           pick_window_start,
           pick_window_end,
           pick_window_end > NOW() AS window_open
      FROM second_serving.food_listing
     WHERE listing_id = %(listing_id)s
       FOR UPDATE
"""

RESERVED_QUANTITY = """
    SELECT COALESCE(SUM(r.requested_qty), 0) AS reserved
      FROM second_serving.reservation AS v
      JOIN second_serving.request AS r
        ON r.request_id = v.request_id
     WHERE v.listing_id = %(listing_id)s
       AND v.cancelled_at IS NULL
"""

APPROVE_REQUEST = """
    UPDATE second_serving.request
       SET decision = 'APPROVED',
           reviewer_account_id = %(reviewer_account_id)s,
           reviewed_at = NOW(),
           review_notes = %(notes)s
     WHERE request_id = %(request_id)s
"""

CREATE_RESERVATION = """
    INSERT INTO second_serving.reservation (
        reserved_at,
        request_id,
        listing_id
    )
    VALUES (
        NOW(),
        %(request_id)s,
        %(listing_id)s
    )
"""

REJECT_REQUEST = """
    UPDATE second_serving.request
       SET decision = 'REJECTED',
           reviewer_account_id = %(reviewer_account_id)s,
           reviewed_at = NOW(),
           review_notes = %(notes)s
     WHERE request_id = %(request_id)s
"""

# Part 2 Q2: state=CANCELLED shows this nonprofit's cancelled reservations.
LIST_ORG_RESERVATIONS = """
    SELECT v.res_id,
           v.reserved_at,
           v.picked_up_at,
           v.cancelled_at,
           v.cancellation_reason,
           r.request_id,
           r.requested_qty,
           r.planned_pickup_at,
           l.title,
           l.unit,
           l.pick_window_start,
           l.pick_window_end,
           d.name AS delegate_name,
           ca.name AS cancelled_by_name,
           s.state::TEXT AS state,
           (s.state::TEXT = 'RESERVED' AND l.pick_window_end < NOW()) AS is_overdue
      FROM second_serving.reservation AS v
      JOIN second_serving.request AS r
        ON r.request_id = v.request_id
      JOIN second_serving.request_status AS s
        ON s.request_id = r.request_id
      JOIN second_serving.food_listing AS l
        ON l.listing_id = r.listing_id
      JOIN second_serving.account AS d
        ON d.account_id = r.submitted_by_account_id
      LEFT JOIN second_serving.account AS ca
        ON ca.account_id = v.cancelled_by_account_id
     WHERE r.nonprofit_id = %(nonprofit_id)s
       AND (%(state)s::TEXT IS NULL OR s.state::TEXT = %(state)s::TEXT)
     ORDER BY v.reserved_at DESC,
              v.res_id DESC
"""

CANCEL_RESERVATION = """
    UPDATE second_serving.reservation AS v
       SET cancelled_at = NOW(),
           cancellation_reason = %(reason)s,
           cancelled_by_account_id = %(account_id)s
      FROM second_serving.request AS r
     WHERE v.res_id = %(res_id)s
       AND r.request_id = v.request_id
       AND r.nonprofit_id = %(nonprofit_id)s
       AND v.cancelled_at IS NULL
       AND v.picked_up_at IS NULL
"""

GET_RESERVATION_STATUS = """
    SELECT v.cancelled_at,
           v.picked_up_at
      FROM second_serving.reservation AS v
      JOIN second_serving.request AS r
        ON r.request_id = v.request_id
     WHERE v.res_id = %(res_id)s
       AND r.nonprofit_id = %(nonprofit_id)s
"""

SWEEP_MISSED_PICKUPS = """
    UPDATE second_serving.reservation AS v
       SET cancelled_at = NOW(),
           cancellation_reason = 'Missed pickup',
           cancelled_by_account_id = NULL
      FROM second_serving.food_listing AS l
     WHERE l.listing_id = v.listing_id
       AND v.cancelled_at IS NULL
       AND v.picked_up_at IS NULL
       AND l.pick_window_end + %(grace_period)s < NOW()
"""
