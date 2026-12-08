-- This index already exists in Neon; do not rerun there.
-- Check existing pending duplicates before applying:
-- SELECT submitted_by_account_id, listing_id,
--        array_agg(request_id ORDER BY request_id) AS request_ids
-- FROM second_serving.request
-- WHERE decision IS NULL
-- GROUP BY submitted_by_account_id, listing_id
-- HAVING count(*) > 1;
-- Resolve returned requests before creating the index; keep their history.

BEGIN;

CREATE UNIQUE INDEX request_one_pending_uq
ON second_serving.request USING btree (submitted_by_account_id, listing_id)
WHERE decision IS NULL;

COMMIT;
