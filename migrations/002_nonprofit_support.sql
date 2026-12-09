begin;

-- add column to record which account cancelled a reservation
alter table second_serving.reservation
  add column cancelled_by_account_id bigint
  references second_serving.account (account_id) on delete restrict;

-- checks that canceller is either an admin from nonprofit or staff from the business
-- null = cancelled automatically by the system, so skip the check
create function second_serving.reservation_canceller_check()
returns trigger language plpgsql as $$
begin
  if new.cancelled_by_account_id is null then
    return new;
  end if;

  if not exists (
    select 1
    from second_serving.account a
    join second_serving.request r on r.request_id = new.request_id
    join second_serving.food_listing fl on fl.listing_id = new.listing_id
    where a.account_id = new.cancelled_by_account_id
      and ((a.account_type = 'NONPROFIT_ADMIN' and a.nonprofit_id = r.nonprofit_id)
        or (a.account_type = 'DONOR_STAFF' and a.business_id = fl.business_id))
  ) then
    raise exception 'only the nonprofit admin or donor staff can cancel this reservation';
  end if;

  return new;
end;
$$;

-- runs the canceller check whenever cancelled_by_account_id gets changed
create trigger reservation_canceller_trg
before insert or update of cancelled_by_account_id on second_serving.reservation
for each row execute function second_serving.reservation_canceller_check();

-- "cancelled by" only makes sense when the reservation is cancelled
alter table second_serving.reservation
  add constraint reservation_cancel_who_ck
  check (cancelled_by_account_id is null or cancelled_at is not null);

-- a cancelled reservation must have a reason
alter table second_serving.reservation
  add constraint reservation_cancel_reason_req_ck
  check (cancelled_at is null or cancellation_reason is not null);


-- shows the current state of each request in one column
create view second_serving.request_status as
select r.request_id, r.nonprofit_id, r.submitted_by_account_id, r.listing_id,
       r.requested_qty, res.res_id,
       case
         when r.decision is null then 'PENDING'
         when r.decision = 'REJECTED' then 'REJECTED'
         when res.cancelled_at is not null then 'CANCELLED'
         when res.picked_up_at is not null then 'COLLECTED'
         else 'RESERVED'
       end as state
from second_serving.request r
left join second_serving.reservation res on res.request_id = r.request_id;

-- shows how much of each listing is still available
create view second_serving.listing_availability as
select fl.listing_id, fl.offered_qty,
       fl.offered_qty - coalesce(sum(r.requested_qty) filter (where res.cancelled_at is null), 0) as available_qty
from second_serving.food_listing fl
left join second_serving.reservation res on res.listing_id = fl.listing_id
left join second_serving.request r on r.request_id = res.request_id
group by fl.listing_id, fl.offered_qty;

-- makes sure the right account types are used on a request
create function second_serving.request_role_check()
returns trigger language plpgsql as $$
begin
  -- submitter must be a delegate
  if not exists (
    select 1 from second_serving.account
    where account_id = new.submitted_by_account_id
      and account_type = 'DELEGATE'
  ) then
    raise exception 'requests must be submitted by a delegate';
  end if;

  -- reviewer must be a nonprofit admin
  if new.reviewer_account_id is not null and not exists (
    select 1 from second_serving.account
    where account_id = new.reviewer_account_id
      and account_type = 'NONPROFIT_ADMIN'
  ) then
    raise exception 'requests must be reviewed by a nonprofit admin';
  end if;

  return new;
end;
$$;

-- runs the role check on new requests and when the submitter or reviewer changes
create trigger request_role_trg
before insert or update of submitted_by_account_id, reviewer_account_id
on second_serving.request
for each row execute function second_serving.request_role_check();

-- stops a reservation from being made unless the request was approved and there's still enough quantity left
-- locks the listing row so two reservations can't grab the same stock at the same time
create function second_serving.reservation_guard()
returns trigger language plpgsql as $$
declare
  v_decision text;
  v_qty numeric;
  v_offered numeric;
  v_reserved numeric;
begin
  -- get the request's decision and how much it asked for
  select decision, requested_qty into v_decision, v_qty
  from second_serving.request
  where request_id = new.request_id;

  if v_decision is distinct from 'APPROVED' then
    raise exception 'request has not been approved';
  end if;

  -- cancelled rows don't count against stock
  if new.cancelled_at is not null then
    return new;
  end if;

  -- get the listing's offered qty and lock the row
  select offered_qty into v_offered
  from second_serving.food_listing
  where listing_id = new.listing_id
  for update;

  -- total already reserved on this listing (not counting cancelled ones)
  select coalesce(sum(r.requested_qty), 0) into v_reserved
  from second_serving.reservation res
  join second_serving.request r on r.request_id = res.request_id
  where res.listing_id = new.listing_id
    and res.cancelled_at is null;

  if v_reserved + v_qty > v_offered then
    raise exception 'not enough quantity left on this listing';
  end if;

  return new;
end;
$$;

-- runs the guard on every new reservation
create trigger reservation_guard_trg
before insert on second_serving.reservation
for each row execute function second_serving.reservation_guard();

-- a delegate can only have one pending request per listing
create unique index request_one_pending_uq
  on second_serving.request (submitted_by_account_id, listing_id)
  where decision is null;

commit;