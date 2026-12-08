-- Database objects required by PR #2; already present in Neon.
BEGIN;

ALTER TABLE second_serving.reservation
    ADD COLUMN cancelled_by_account_id BIGINT,
    ADD CONSTRAINT reservation_cancelled_by_account_id_fkey
        FOREIGN KEY (cancelled_by_account_id)
        REFERENCES second_serving.account (account_id) ON DELETE RESTRICT;

CREATE VIEW second_serving.listing_availability AS
SELECT fl.listing_id,
       fl.offered_qty,
       fl.offered_qty - COALESCE(
           SUM(r.requested_qty) FILTER (WHERE res.cancelled_at IS NULL), 0::numeric
       ) AS available_qty
FROM second_serving.food_listing AS fl
LEFT JOIN second_serving.reservation AS res ON res.listing_id = fl.listing_id
LEFT JOIN second_serving.request AS r ON r.request_id = res.request_id
GROUP BY fl.listing_id, fl.offered_qty;

CREATE VIEW second_serving.request_status AS
SELECT r.request_id,
       r.nonprofit_id,
       r.submitted_by_account_id,
       r.listing_id,
       r.requested_qty,
       res.res_id,
       CASE
           WHEN r.decision IS NULL THEN 'PENDING'::text
           WHEN r.decision::text = 'REJECTED'::text THEN 'REJECTED'::text
           WHEN res.cancelled_at IS NOT NULL THEN 'CANCELLED'::text
           WHEN res.picked_up_at IS NOT NULL THEN 'COLLECTED'::text
           ELSE 'RESERVED'::text
       END AS state
FROM second_serving.request AS r
LEFT JOIN second_serving.reservation AS res ON res.request_id = r.request_id;

COMMIT;
