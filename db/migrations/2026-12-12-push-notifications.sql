-- PyTodo v2.9 migration: push notifications (reminders that arrive with PyTodo closed).
--
-- Each device that runs 'config notifications on' with a pairing key registers its browser's
-- push subscription here: the push service address and the two public keys the browser made
-- for it. Nothing personal. The pytodo-push Edge Function, called by pg_cron every minute
-- (migrations/2026-12-12-push-schedule.sql), asks pytodo_push_outbox() what's due and sends it:
--   * a reminder 15 minutes before each open task / subtask deadline today
--   * at 23:00 and 23:45 local time while tasks are still open
--   * a test notification when asked ('config notifications test')
-- The reminder keys are the web app's own (js/notify.js), so a device that also has PyTodo
-- open shows each reminder once.
--
-- HOW TO APPLY: Supabase dashboard -> SQL Editor -> run this file AFTER schema.sql,
-- migrations/2026-11-11-lockdown-rpc.sql and migrations/2026-11-27-task-meta-and-email.sql.
-- Then deploy supabase/functions/pytodo-push and run migrations/2026-12-12-push-schedule.sql.
-- Safe to run more than once. Tests: tests/sql/push_sql.test.mjs (PGlite).

begin;

create table if not exists public.todo_push_subscriptions (
  id                bigint generated always as identity primary key,
  endpoint          text not null unique check (char_length(endpoint) between 20 and 1024),
  pairing_code      text not null references public.todo_accounts(pairing_code) on delete cascade,
  p256dh            text not null,   -- the browser's public key for this subscription (base64url)
  auth              text not null,   -- the browser's auth secret for this subscription (base64url)
  tz                text,            -- IANA time zone from the browser, e.g. 'Asia/Kolkata'
  utc_offset_min    integer not null default 0 check (utc_offset_min between -840 and 840),
  test_requested_at timestamptz,
  tests_day         date,
  tests_count       integer not null default 0,
  last_ok_at        timestamptz,     -- last push the push service accepted
  last_status       integer,         -- HTTP status of the last push
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()   -- the app refreshes this on every start
);
create index if not exists idx_push_subscriptions_code on public.todo_push_subscriptions(pairing_code);

-- One row per reminder already sent to a device, so each goes out once (kept 3 days).
create table if not exists public.todo_push_log (
  subscription_id bigint not null references public.todo_push_subscriptions(id) on delete cascade,
  reminder_key    text not null,
  sent_at         timestamptz not null default now(),
  primary key (subscription_id, reminder_key)
);

-- Same lockdown as the other tables: no direct access with the public key.
alter table public.todo_push_subscriptions enable row level security;
alter table public.todo_push_log           enable row level security;
revoke all on table public.todo_push_subscriptions from anon, authenticated;
revoke all on table public.todo_push_log           from anon, authenticated;

-- Client: register (or refresh) this device. Moves the device to p_code if it was registered
-- under another key, and keeps the 10 most recently seen devices per key.
create or replace function public.pytodo_push_subscribe(p_code text, p_endpoint text, p_p256dh text, p_auth text,
                                                        p_tz text, p_utc_offset_min integer)
returns void
language plpgsql security definer
set search_path = public
as $$
declare
  v_tz     text := nullif(btrim(coalesce(p_tz, '')), '');
  v_offset integer := greatest(-840, least(840, coalesce(p_utc_offset_min, 0)));
begin
  if not pytodo_valid_code(p_code) then
    raise exception 'invalid pairing code' using errcode = '22023';
  end if;
  -- Only browsers' push services (Google, Mozilla, Apple, Microsoft): the pytodo-push function
  -- POSTs to this address, so it must not be just any URL. Same list in handler.mjs.
  if coalesce(p_endpoint, '') !~ '^https://(fcm\.googleapis\.com|android\.googleapis\.com|([a-z0-9-]+\.)*push\.services\.mozilla\.com|web\.push\.apple\.com|[a-z0-9-]+\.notify\.windows\.com)/[^[:space:]]+$'
     or char_length(p_endpoint) not between 20 and 1024
     or coalesce(p_p256dh, '') !~ '^[A-Za-z0-9_-]{80,100}$'
     or coalesce(p_auth, '') !~ '^[A-Za-z0-9_-]{16,32}$' then
    raise exception 'invalid push subscription' using errcode = '22023';
  end if;
  if v_tz is not null and not exists (select 1 from pg_timezone_names where name = v_tz) then
    v_tz := null;  -- unknown zone name: fall back to the UTC offset
  end if;

  insert into todo_accounts (pairing_code) values (p_code) on conflict (pairing_code) do nothing;

  insert into todo_push_subscriptions (endpoint, pairing_code, p256dh, auth, tz, utc_offset_min)
  values (p_endpoint, p_code, p_p256dh, p_auth, v_tz, v_offset)
  on conflict (endpoint) do update
     set pairing_code   = excluded.pairing_code,
         p256dh         = excluded.p256dh,
         auth           = excluded.auth,
         tz             = excluded.tz,
         utc_offset_min = excluded.utc_offset_min,
         updated_at     = now();

  delete from todo_push_subscriptions
   where pairing_code = p_code
     and id not in (select id from todo_push_subscriptions
                     where pairing_code = p_code
                     order by updated_at desc, id desc
                     limit 10);
end;
$$;

-- Client: this device stops getting pushes ('config notifications off', unlinking).
-- The endpoint is a long random address only the browser and this server know.
create or replace function public.pytodo_push_unsubscribe(p_endpoint text)
returns boolean
language plpgsql security definer
set search_path = public
as $$
begin
  delete from todo_push_subscriptions where endpoint = p_endpoint;
  return found;
end;
$$;

-- Client: ask for a test push to this device (sent within a minute; 10 a day).
create or replace function public.pytodo_push_test(p_code text, p_endpoint text)
returns boolean
language plpgsql security definer
set search_path = public
as $$
declare
  v_row   public.todo_push_subscriptions%rowtype;
  v_today date := (now() at time zone 'UTC')::date;
begin
  if not pytodo_valid_code(p_code) then
    raise exception 'invalid pairing code' using errcode = '22023';
  end if;
  select * into v_row from todo_push_subscriptions
   where endpoint = p_endpoint and pairing_code = p_code
   for update;
  if not found then
    return false;
  end if;
  if v_row.tests_day = v_today and v_row.tests_count >= 10 then
    raise exception 'too many test notifications today' using errcode = '54000';
  end if;
  update todo_push_subscriptions
     set test_requested_at = now(),
         tests_count = case when tests_day = v_today then tests_count + 1 else 1 end,
         tests_day = v_today
   where id = v_row.id;
  return true;
end;
$$;

-- Edge Function only (service role): every push to send now, as a JSON array of
-- {endpoint, p256dh, auth, kind, key, ttl, ...}. Reminders are logged as sent before they're
-- returned, so a failed run never sends one twice (it may skip one instead). Each reminder is
-- sent in the 10 minutes after its time and expires (ttl) at the deadline / midnight.
create or replace function public.pytodo_push_outbox(p_now timestamptz default now())
returns jsonb
language plpgsql security definer
set search_path = public
as $$
declare
  v_out   jsonb := '[]'::jsonb;
  s       record;
  t       record;
  v_base  jsonb;
  v_local timestamp;
  v_day   date;
  v_due   timestamptz;
  v_mid   timestamptz;
  v_at    timestamptz;
  v_lead  integer;
  v_key   text;
  v_count integer;
  v_names jsonb;
begin
  for s in select * from todo_push_subscriptions for update skip locked
  loop
    v_base := jsonb_build_object('endpoint', s.endpoint, 'p256dh', s.p256dh, 'auth', s.auth);

    -- 1. A test push asked for in the last 10 minutes
    if s.test_requested_at is not null then
      if s.test_requested_at > p_now - interval '10 minutes' then
        v_out := v_out || jsonb_build_array(v_base || jsonb_build_object(
          'kind', 'test', 'key', 'test:' || floor(extract(epoch from s.test_requested_at))::bigint, 'ttl', 600));
      end if;
      update todo_push_subscriptions set test_requested_at = null where id = s.id;
    end if;

    v_local := pytodo_local_now(s.tz, s.utc_offset_min, p_now);
    v_day := v_local::date;

    -- 2. 15 minutes before each open task / subtask deadline today. Keys as in the web app:
    --    the task's or subtask's uuid (its id when it has none), date and time.
    for t in
      select td.id as id, td.title, td.due_time as due, null::text as parent
        from todos td
       where td.pairing_code = s.pairing_code and td.deleted_at is null and not td.done
         and td.task_date = v_day and coalesce(td.due_time, '') ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'
      union all
      select coalesce(nullif(sub->>'uuid', ''), sub->>'id'), sub->>'title', sub->>'due_time', td.title
        from todos td
       cross join lateral jsonb_array_elements(
               case when jsonb_typeof(td.subtasks) = 'array' then td.subtasks else '[]'::jsonb end) as sub
       where td.pairing_code = s.pairing_code and td.deleted_at is null and not td.done
         and td.task_date = v_day
         and jsonb_typeof(sub) = 'object'
         and coalesce(sub->>'done', 'false') <> 'true'
         and coalesce(sub->>'due_time', '') ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'
         and coalesce(nullif(sub->>'uuid', ''), sub->>'id', '') <> ''
    loop
      v_due := pytodo_local_to_utc(s.tz, s.utc_offset_min, v_day + t.due::time);
      v_at := v_due - interval '15 minutes';
      if p_now >= v_at and p_now < v_at + interval '10 minutes' then
        v_key := 'due:' || t.id || ':' || v_day || ':' || t.due;
        insert into todo_push_log (subscription_id, reminder_key) values (s.id, v_key)
        on conflict do nothing;
        if found then
          v_out := v_out || jsonb_build_array(v_base || jsonb_build_object(
            'kind', 'due', 'key', v_key,
            'title', left(coalesce(t.title, ''), 200), 'parent', left(t.parent, 200), 'due_time', t.due,
            'minutes_left', greatest(1, ceil(extract(epoch from (v_due - p_now)) / 60)::integer),
            'ttl', greatest(60, floor(extract(epoch from (v_due - p_now)))::integer)));
        end if;
      end if;
    end loop;

    -- 3. 23:00 and 23:45 while tasks are still open
    select count(*)::integer into v_count
      from todos td
     where td.pairing_code = s.pairing_code and td.deleted_at is null and not td.done
       and td.task_date = v_day;
    if v_count > 0 then
      v_mid := pytodo_local_to_utc(s.tz, s.utc_offset_min, (v_day + 1)::timestamp);
      foreach v_lead in array array[60, 15]
      loop
        v_at := v_mid - make_interval(mins => v_lead);
        if p_now >= v_at and p_now < v_at + interval '10 minutes' then
          v_key := 'midnight:' || v_day || ':' || v_lead;
          insert into todo_push_log (subscription_id, reminder_key) values (s.id, v_key)
          on conflict do nothing;
          if found then
            select coalesce(jsonb_agg(x.title order by x.due_time nulls last, x.title), '[]'::jsonb)
              into v_names
              from (select left(td.title, 200) as title, td.due_time
                      from todos td
                     where td.pairing_code = s.pairing_code and td.deleted_at is null and not td.done
                       and td.task_date = v_day
                     order by td.due_time nulls last, td.title
                     limit 4) as x;
            v_out := v_out || jsonb_build_array(v_base || jsonb_build_object(
              'kind', 'midnight', 'key', v_key, 'lead_min', v_lead, 'open_count', v_count, 'tasks', v_names,
              'ttl', greatest(60, floor(extract(epoch from (v_mid - p_now)))::integer)));
          end if;
        end if;
      end loop;
    end if;
  end loop;

  -- Housekeeping
  delete from todo_push_log where sent_at < p_now - interval '3 days';
  -- Devices neither opened nor reached for 60 days (one that only receives pushes stays)
  delete from todo_push_subscriptions
   where greatest(updated_at, coalesce(last_ok_at, updated_at)) < p_now - interval '60 days';
  return v_out;
end;
$$;

-- Edge Function only: what the push service said about one push. 404 / 410 mean the
-- browser dropped the subscription (notifications turned off, app uninstalled): delete it.
create or replace function public.pytodo_push_report(p_endpoint text, p_status integer)
returns void
language plpgsql security definer
set search_path = public
as $$
begin
  if p_status in (404, 410) then
    delete from todo_push_subscriptions where endpoint = p_endpoint;
  else
    update todo_push_subscriptions
       set last_status = p_status,
           last_ok_at = case when p_status between 200 and 299 then now() else last_ok_at end
     where endpoint = p_endpoint;
  end if;
end;
$$;

-- Who may call what. Supabase grants new functions to anon/authenticated by default, so the
-- service-only ones are revoked from them explicitly.
revoke all on function public.pytodo_push_subscribe(text, text, text, text, text, integer) from public;
revoke all on function public.pytodo_push_unsubscribe(text)                               from public;
revoke all on function public.pytodo_push_test(text, text)                                from public;
revoke all on function public.pytodo_push_outbox(timestamptz)                             from public, anon, authenticated;
revoke all on function public.pytodo_push_report(text, integer)                           from public, anon, authenticated;

grant execute on function public.pytodo_push_subscribe(text, text, text, text, text, integer) to anon, authenticated;
grant execute on function public.pytodo_push_unsubscribe(text)                               to anon, authenticated;
grant execute on function public.pytodo_push_test(text, text)                                to anon, authenticated;
grant execute on function public.pytodo_push_outbox(timestamptz)                             to service_role;
grant execute on function public.pytodo_push_report(text, integer)                           to service_role;

commit;

-- SCHEDULE: run migrations/2026-12-12-push-schedule.sql after deploying the function.
