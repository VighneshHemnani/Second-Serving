"""Platform dashboard totals and Activity Summary aggregates."""

DASHBOARD = """
    SELECT (
            SELECT count(*)
              FROM second_serving.business
           ) AS businesses,
           (
            SELECT count(*)
              FROM second_serving.business
             WHERE is_active
           ) AS active_businesses,
           (
            SELECT count(*)
              FROM second_serving.nonprofit
           ) AS nonprofits,
           (
            SELECT count(*)
              FROM second_serving.nonprofit
             WHERE is_active
           ) AS active_nonprofits,
           (
            SELECT count(*)
              FROM second_serving.account
           ) AS accounts,
           (
            SELECT count(*)
              FROM second_serving.account
             WHERE is_active
           ) AS active_accounts,
           count(*) filter (WHERE s.state = 'PENDING') AS pending,
           count(*) filter (WHERE s.state = 'COLLECTED') AS collected,
           count(*) filter (WHERE s.state = 'RESERVED' AND l.pick_window_end >= now()) AS upcoming,
           count(*) filter (WHERE s.state = 'RESERVED' AND l.pick_window_end < now()) AS overdue
      FROM second_serving.request_status AS s
      JOIN second_serving.food_listing AS l
        ON l.listing_id = s.listing_id
"""

START_SUMMARY_SNAPSHOT = """
    SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY
"""

MONTHLY_PICKUPS = """
    WITH completed AS (
            SELECT v.picked_up_at,
                   r.requested_qty,
                   l.unit,
                   b.business_id,
                   b.business_name,
                   n.nonprofit_id,
                   n.organization_name
              FROM second_serving.reservation AS v
              JOIN second_serving.request AS r
                ON r.request_id = v.request_id
              JOIN second_serving.food_listing AS l
                ON l.listing_id = v.listing_id
              JOIN second_serving.business AS b
                ON b.business_id = l.business_id
              JOIN second_serving.nonprofit AS n
                ON n.nonprofit_id = r.nonprofit_id
             WHERE v.picked_up_at >= %(start)s
               AND v.picked_up_at < %(end)s
               AND v.cancelled_at IS NULL
               AND r.decision = 'APPROVED'
           ),
           months AS (
            SELECT generate_series(date_trunc( 'month' , %(start)s::timestamptz AT TIME ZONE %(timezone)s),
                date_trunc( 'month' , (%(end)s::timestamptz AT TIME ZONE %(timezone)s) - INTERVAL '1 day' ),
                INTERVAL '1 month' ) AS
             month
           )
    SELECT m.month,
           COUNT(c.picked_up_at) AS pickups
      FROM months AS m
      LEFT JOIN completed AS c
        ON date_trunc('month', c.picked_up_at AT TIME ZONE %(timezone)s) = m.month
     GROUP BY m.month
     ORDER BY m.month
"""

MONTHLY_QUANTITIES = """
    WITH completed AS (
            SELECT v.picked_up_at,
                   r.requested_qty,
                   l.unit,
                   b.business_id,
                   b.business_name,
                   n.nonprofit_id,
                   n.organization_name
              FROM second_serving.reservation AS v
              JOIN second_serving.request AS r
                ON r.request_id = v.request_id
              JOIN second_serving.food_listing AS l
                ON l.listing_id = v.listing_id
              JOIN second_serving.business AS b
                ON b.business_id = l.business_id
              JOIN second_serving.nonprofit AS n
                ON n.nonprofit_id = r.nonprofit_id
             WHERE v.picked_up_at >= %(start)s
               AND v.picked_up_at < %(end)s
               AND v.cancelled_at IS NULL
               AND r.decision = 'APPROVED'
           )
    SELECT date_trunc('month', picked_up_at AT TIME ZONE %(timezone)s) AS
     month,
           unit,
           COUNT(*) AS pickups,
           SUM(requested_qty) AS quantity
      FROM completed
     GROUP BY
        month,
              unit
     ORDER BY
        month,
              unit
"""

TOP_BUSINESSES = """
    WITH completed AS (
            SELECT v.picked_up_at,
                   r.requested_qty,
                   l.unit,
                   b.business_id,
                   b.business_name,
                   n.nonprofit_id,
                   n.organization_name
              FROM second_serving.reservation AS v
              JOIN second_serving.request AS r
                ON r.request_id = v.request_id
              JOIN second_serving.food_listing AS l
                ON l.listing_id = v.listing_id
              JOIN second_serving.business AS b
                ON b.business_id = l.business_id
              JOIN second_serving.nonprofit AS n
                ON n.nonprofit_id = r.nonprofit_id
             WHERE v.picked_up_at >= %(start)s
               AND v.picked_up_at < %(end)s
               AND v.cancelled_at IS NULL
               AND r.decision = 'APPROVED'
           )
    SELECT business_id AS id,
           business_name AS label,
           COUNT(*) AS pickups
      FROM completed
     GROUP BY business_id,
              business_name
     ORDER BY pickups DESC,
              label,
              id
     LIMIT 10
"""

TOP_NONPROFITS = """
    WITH completed AS (
            SELECT v.picked_up_at,
                   r.requested_qty,
                   l.unit,
                   b.business_id,
                   b.business_name,
                   n.nonprofit_id,
                   n.organization_name
              FROM second_serving.reservation AS v
              JOIN second_serving.request AS r
                ON r.request_id = v.request_id
              JOIN second_serving.food_listing AS l
                ON l.listing_id = v.listing_id
              JOIN second_serving.business AS b
                ON b.business_id = l.business_id
              JOIN second_serving.nonprofit AS n
                ON n.nonprofit_id = r.nonprofit_id
             WHERE v.picked_up_at >= %(start)s
               AND v.picked_up_at < %(end)s
               AND v.cancelled_at IS NULL
               AND r.decision = 'APPROVED'
           )
    SELECT nonprofit_id AS id,
           organization_name AS label,
           COUNT(*) AS pickups
      FROM completed
     GROUP BY nonprofit_id,
              organization_name
     ORDER BY pickups DESC,
              label,
              id
     LIMIT 10
"""
