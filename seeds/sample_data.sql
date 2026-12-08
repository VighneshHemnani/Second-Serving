-- GROUP MEMBERS: Binti Padaliya (bap9626), Riya Sistu (rs10565), Vighnesh Laxman Hemnani (vh2307)

-- Title: Second Serving - Part 2.3 - Sample inserts

-- Apply only to empty application tables after migrations.
-- sample_hash_* values are placeholders; configure login passwords separately.

BEGIN;

-- Insert into business:

insert into second_serving.business (
    business_id, business_name, business_type, email, phone, street, city, state, zip_code, is_active
)
values
    (101, 'Brooklyn Bagel House', 'Bakery',
     'contact@brooklynbagel.example', '718-555-0101',
     '100 Jay Street', 'Brooklyn', 'NY', '11201', true),
    (102, 'Green Table Market', 'Grocery store',
     'contact@greentable.example', '718-555-0102',
     '200 Court Street', 'Brooklyn', 'NY', '11201', true),
    (103, 'Jay Street Kitchen', 'Restaurant',
     'contact@jaystreetkitchen.example', '718-555-0103',
     '300 Jay Street', 'Brooklyn', 'NY', '11201', true);

-- Insert into non profits:

insert into second_serving.nonprofit (
    nonprofit_id, organization_name, email, phone,
    street, city, state, zip_code, is_active
)
values
    (201, 'Brooklyn Community Pantry',
     'contact@brooklynpantry.example', '718-555-0201',
     '400 Atlantic Avenue', 'Brooklyn', 'NY', '11217', true),
    (202, 'Queens Food Network',
     'contact@queensfood.example', '718-555-0202',
     '500 Queens Boulevard', 'Queens', 'NY', '11101', true),
    (203, 'Downtown Meal Support',
     'contact@downtownmeals.example', '718-555-0203',
     '600 Fulton Street', 'Brooklyn', 'NY', '11201', true);

-- Inserting into Accounts:

insert into second_serving.account (
    account_id, name, email, credential_hash, account_type,
    is_active, created_at, business_id, nonprofit_id
)
values
    (301, 'Alex Rivera', 'alex@example.org', 'sample_hash_301', 'DONOR_STAFF',
     true, current_timestamp - interval '30 days', 101, null),
    (302, 'Maya Chen', 'maya@example.org', 'sample_hash_302', 'DONOR_STAFF',
     true, current_timestamp - interval '30 days', 102, null),
    (303, 'Sam Patel', 'sam@example.org', 'sample_hash_303', 'DONOR_STAFF',
     true, current_timestamp - interval '30 days', 103, null),
    (304, 'Jamie Brooks', 'jamie@example.org', 'sample_hash_304', 'DELEGATE',
     true, current_timestamp - interval '30 days', null, 201),
    (305, 'Jordan Lee', 'jordan@example.org', 'sample_hash_305', 'DELEGATE',
     true, current_timestamp - interval '30 days', null, 202),
    (306, 'Casey Morgan', 'casey@example.org', 'sample_hash_306', 'DELEGATE',
     true, current_timestamp - interval '30 days', null, 203),
    (307, 'Taylor Reed', 'taylor@example.org', 'sample_hash_307', 'NONPROFIT_ADMIN',
     true, current_timestamp - interval '30 days', null, 201),
    (308, 'Avery Singh', 'avery@example.org', 'sample_hash_308', 'NONPROFIT_ADMIN',
     true, current_timestamp - interval '30 days', null, 202),
    (309, 'Riley Park', 'riley@example.org', 'sample_hash_309', 'NONPROFIT_ADMIN',
     true, current_timestamp - interval '30 days', null, 203),
    (310, 'Morgan Blake', 'morgan@example.org', 'sample_hash_310', 'PLATFORM_ADMIN',
     true, current_timestamp - interval '30 days', null, null);

-- inserting into Food listings:

insert into second_serving.food_listing (
    listing_id, title, description, food_category, unit, offered_qty,
    pick_window_start, pick_window_end, listing_state, created_at, business_id
)
values
    (401, 'Assorted bagels', 'Fresh surplus plain and sesame bagels.',
     'Bakery', 'items', 50,
     current_date + interval '1 day 10 hours',
     current_date + interval '1 day 14 hours',
     'OPEN', current_timestamp - interval '7 days', 101),
    (402, 'Vegetable boxes', 'Boxes of mixed surplus vegetables.',
     'Produce', 'boxes', 20,
     current_date + interval '2 days 10 hours',
     current_date + interval '2 days 14 hours',
     'OPEN', current_timestamp - interval '7 days', 102),
    (403, 'Prepared vegetarian meals', 'Individually packed vegetarian meals.',
     'Prepared food', 'meals', 40,
     current_date + interval '1 day 11 hours',
     current_date + interval '1 day 15 hours',
     'OPEN', current_timestamp - interval '7 days', 103),
    (404, 'Bread loaves', 'Surplus whole-wheat bread loaves.',
     'Bakery', 'items', 30,
     current_date - interval '2 days' + interval '10 hours',
     current_date - interval '2 days' + interval '14 hours',
     'CLOSED', current_timestamp - interval '7 days', 101),
    (405, 'Mixed fresh produce', 'Loose surplus fruit and vegetables.',
     'Produce', 'kg', 25,
     current_date + interval '3 days 10 hours',
     current_date + interval '3 days 14 hours',
     'OPEN', current_timestamp - interval '7 days', 102),
    (406, 'Vegetable soup', 'Surplus soup packed in sealed containers.',
     'Prepared food', 'liters', 30,
     current_date - interval '1 day' + interval '11 hours',
     current_date - interval '1 day' + interval '15 hours',
     'CLOSED', current_timestamp - interval '7 days', 103);


-- inserting into Requests with breakdowns of each case:

insert into second_serving.request (
    request_id, requested_qty, submitted_at, planned_pickup_at, request_notes,
    submitted_by_account_id, nonprofit_id, listing_id,
    reviewer_account_id, decision, reviewed_at, review_notes
)
values
    -- 501: pending request w/ no inventory reserved
    (501, 10, current_timestamp - interval '6 hours',
     current_date + interval '1 day 12 hours', 'For the afternoon meal service.',
     304, 201, 401,
     null, null, null, null),

    -- 502: approved, reserved, awaiting pickup
    (502, 15, current_timestamp - interval '1 day',
     current_date + interval '1 day 11 hours', 'Delegate will collect the bagels.',
     305, 202, 401,
     308, 'APPROVED', current_timestamp - interval '12 hours', 'Transport confirmed.'),

    -- 503: approved & reserved, awaiting pickup
    (503, 5, current_timestamp - interval '20 hours',
     current_date + interval '2 days 12 hours', 'Five vegetable boxes requested.',
     306, 203, 402,
     309, 'APPROVED', current_timestamp - interval '10 hours', 'Collection team available.'),

    -- 504: rejected with no reservation & no inventory deduction.
    (504, 8, current_timestamp - interval '18 hours',
     current_date + interval '1 day 12 hours', 'Eight prepared meals requested.',
     304, 201, 403,
     307, 'REJECTED', current_timestamp - interval '9 hours', 'No suitable pickup transport.'),

    -- 505: approved earlier and bread has already been collected
    (505, 12, current_timestamp - interval '4 days',
     current_date - interval '2 days' + interval '12 hours', 'Bread for community distribution.',
     305, 202, 404,
     308, 'APPROVED', current_timestamp - interval '3 days', 'Collection arranged.'),

    -- 506: approved earlier but reservation cancelled
    (506, 4.5, current_timestamp - interval '12 hours',
     current_date + interval '3 days 11 hours', '4.5 kg of produce requested.',
     306, 203, 405,
     309, 'APPROVED', current_timestamp - interval '8 hours', 'Quantity and transport confirmed.'),

    -- 507: approved earlier & soup has already been collected
    (507, 10, current_timestamp - interval '3 days',
     current_date - interval '1 day' + interval '13 hours', 'Ten liters for the meal service.',
     304, 201, 406,
     307, 'APPROVED', current_timestamp - interval '2 days', 'Pickup team confirmed.'),

    -- 508: approved earlier but reservation was cancelled
    (508, 6, current_timestamp - interval '10 hours',
     current_date + interval '1 day 13 hours', 'Six meals for evening distribution.',
     305, 202, 403,
     308, 'APPROVED', current_timestamp - interval '6 hours', 'Pickup initially confirmed.'),

    -- 509: another nonprofit requests the same bagel listing; still pending
    (509, 7, current_timestamp - interval '4 hours',
     current_date + interval '1 day 13 hours', 'Seven bagels requested.',
     306, 203, 401,
     null, null, null, null);

-- Inserting into reservations:

insert into second_serving.reservation (
    res_id, reserved_at, cancelled_at, cancellation_reason, request_id,
    listing_id, confirmer_account_id, picked_up_at, confirmation_notes
)
values
    (601, current_timestamp - interval '12 hours', null, null,
     502, 401, null, null, null),

    (602, current_timestamp - interval '10 hours', null, null,
     503, 402, null, null, null),

    (603, current_timestamp - interval '3 days', null, null,
     505, 404, 301,
     current_date - interval '2 days' + interval '12 hours 5 minutes',
     'All twelve bread loaves collected.'),

    (604, current_timestamp - interval '8 hours',
     current_timestamp - interval '6 hours', 'Pickup vehicle became unavailable.',
     506, 405, null, null, null),

    (605, current_timestamp - interval '2 days', null, null,
     507, 406, 303,
     current_date - interval '1 day' + interval '13 hours 10 minutes',
     'All ten liters collected in sealed containers.'),

    (606, current_timestamp - interval '6 hours',
     current_timestamp - interval '4 hours', 'The nonprofit no longer needs the meals.',
     508, 403, null, null, null);


-- Advance identity counters past the explicitly inserted seed IDs.

alter table second_serving.business alter column business_id restart with 104;
alter table second_serving.nonprofit alter column nonprofit_id restart with 204;
alter table second_serving.account alter column account_id restart with 311;
alter table second_serving.food_listing alter column listing_id restart with 407;
alter table second_serving.request alter column request_id restart with 510;
alter table second_serving.reservation alter column res_id restart with 607;

COMMIT;
