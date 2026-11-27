-- PyTodo v2.8 migration: sync the new task fields, and (optional) email reminders.
--
-- PART 1, task meta (needed for v2.8 clients to sync notes, top-3 ranks, focus time and
--   routine links between devices): a `meta` JSON column on todos, written by
--   pytodo_upsert_todos and returned by pytodo_fetch_todos. Older app versions keep working:
--   they don't send meta, and the upsert keeps the stored value when it's missing.
--
-- PART 2, email reminders (only does something once the pytodo-email Edge Function is
--   deployed and scheduled, see supabase/functions/pytodo-email/README.md):
--   * a reminder 15 minutes before each open task / subtask deadline
--   * an end-of-day "midnight rush" summary (default 22:00 local time) if tasks are open
--   Addresses must be confirmed with a 6-digit code before anything else is sent, every
--   email has an unsubscribe link, and unconfirmed addresses are deleted after 7 days.
--
-- HOW TO APPLY: Supabase dashboard -> SQL Editor -> run this file AFTER schema.sql and
-- migrations/2026-11-11-lockdown-rpc.sql. Safe to run more than once.

begin;

-- ---------------------------------------------------------------------------
-- PART 1. Task meta
-- ---------------------------------------------------------------------------
alter table public.todos add column if not exists meta jsonb;

create or replace function public.pytodo_upsert_todos(p_code text, p_rows jsonb)
returns integer
language plpgsql security definer
set search_path = public
as $$
declare
  n integer;
begin
  if not pytodo_valid_code(p_code) then
    raise exception 'invalid pairing code' using errcode = '22023';
  end if;
  if jsonb_typeof(p_rows) <> 'array' then
    raise exception 'rows must be a JSON array' using errcode = '22023';
  end if;
  if jsonb_array_length(p_rows) > 500 then
    raise exception 'batch too large (max 500 rows)' using errcode = '22023';
  end if;
  -- A device that generated its code while offline never registered it;
  -- register it on first push instead of failing every sync forever.
  insert into todo_accounts (pairing_code) values (p_code)
  on conflict (pairing_code) do nothing;

  insert into todos (id, pairing_code, task_date, title, due_time,
                     duration_minutes, done, subtasks, updated_at, meta)
  select r->>'id',
         p_code,
         (r->>'task_date')::date,
         left(coalesce(r->>'title', ''), 500),
         r->>'due_time',
         nullif(r->>'duration_minutes', '')::integer,
         coalesce((r->>'done')::boolean, false),
         coalesce(r->'subtasks', '[]'::jsonb),
         coalesce((r->>'updated_at')::timestamptz, now()),
         -- notes, top-3 rank, focus time, routine id; objects up to 16 KB, anything else ignored
         case when jsonb_typeof(r->'meta') = 'object' and octet_length((r->'meta')::text) <= 16384
              then r->'meta' end
    from jsonb_array_elements(p_rows) as r
   where coalesce(r->>'id', '') <> ''
  on conflict (pairing_code, id) do update
     set task_date        = excluded.task_date,
         title            = excluded.title,
         due_time         = excluded.due_time,
         duration_minutes = excluded.duration_minutes,
         done             = excluded.done,
         subtasks         = excluded.subtasks,
         updated_at       = excluded.updated_at,
         meta             = coalesce(excluded.meta, todos.meta),  -- older clients send none
         deleted_at       = null;

  get diagnostics n = row_count;
  update todo_accounts set last_active = now() where pairing_code = p_code;
  return n;
end;
$$;

-- Unchanged, re-created so it returns the new column too.
create or replace function public.pytodo_fetch_todos(p_code text, p_since date)
returns setof public.todos
language plpgsql stable security definer
set search_path = public
as $$
begin
  if not pytodo_valid_code(p_code) then
    raise exception 'invalid pairing code' using errcode = '22023';
  end if;
  return query
    select * from todos
     where pairing_code = p_code
       and task_date >= p_since
       and deleted_at is null;
end;
$$;

-- ---------------------------------------------------------------------------
-- PART 2. Email reminders
-- ---------------------------------------------------------------------------
create table if not exists public.todo_email_reminders (
  pairing_code      text primary key references public.todo_accounts(pairing_code) on delete cascade,
  email             text not null check (char_length(email) between 3 and 254),
  verified          boolean not null default false,
  code_hash         text,         -- sha256 of the 6-digit confirmation code
  code_to_send      text,         -- the code itself, kept only until the email has gone out
  code_expires_at   timestamptz,
  code_attempts     integer not null default 0,
  tz                text,         -- IANA time zone from the browser, e.g. 'Europe/Berlin'
  utc_offset_min    integer not null default 0 check (utc_offset_min between -840 and 840),
  digest_time       time default '22:00',
  last_digest_date  date,
  unsubscribe_token text not null default replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', ''),
  requests_day      date,
  requests_count    integer not null default 0,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);
create unique index if not exists idx_email_reminders_token on public.todo_email_reminders(unsubscribe_token);

-- One row per reminder already sent, so each goes out only once (kept 3 days).
create table if not exists public.todo_email_log (
  pairing_code text not null references public.todo_accounts(pairing_code) on delete cascade,
  reminder_key text not null,
  sent_at      timestamptz not null default now(),
  primary key (pairing_code, reminder_key)
);

-- Confirmation emails per address per day, so nobody can flood someone else's inbox
-- by signing up their address from many pairing codes.
create table if not exists public.todo_email_address_limits (
  email text not null,
  day   date not null,
  count integer not null default 0,
  primary key (email, day)
);

-- Same lockdown as the other tables: no direct access with the public key.
alter table public.todo_email_reminders      enable row level security;
alter table public.todo_email_log            enable row level security;
alter table public.todo_email_address_limits enable row level security;
revoke all on table public.todo_email_reminders      from anon, authenticated;
revoke all on table public.todo_email_log            from anon, authenticated;
revoke all on table public.todo_email_address_limits from anon, authenticated;

-- Local wall-clock time for a subscriber, and back. tz is checked when it's saved.
create or replace function public.pytodo_local_now(p_tz text, p_offset integer, p_at timestamptz)
returns timestamp
language sql stable
set search_path = public
as $$
  select case when p_tz is not null then p_at at time zone p_tz
              else (p_at at time zone 'UTC') + make_interval(mins => coalesce(p_offset, 0)) end;
$$;

create or replace function public.pytodo_local_to_utc(p_tz text, p_offset integer, p_local timestamp)
returns timestamptz
language sql stable
set search_path = public
as $$
  select case when p_tz is not null then p_local at time zone p_tz
              else (p_local - make_interval(mins => coalesce(p_offset, 0))) at time zone 'UTC' end;
$$;

-- Client: start (or restart) a subscription. Creates a 6-digit code that the Edge Function
-- emails within a minute; nothing else is sent until 'pytodo_email_verify' confirms it.
create or replace function public.pytodo_email_subscribe(p_code text, p_email text, p_tz text, p_utc_offset_min integer)
returns void
language plpgsql security definer
set search_path = public
as $$
declare
  v_email  text := lower(btrim(coalesce(p_email, '')));
  v_tz     text := nullif(btrim(coalesce(p_tz, '')), '');
  v_offset integer := greatest(-840, least(840, coalesce(p_utc_offset_min, 0)));
  v_today  date := (now() at time zone 'UTC')::date;
  v_row    public.todo_email_reminders%rowtype;
  v_exists boolean;
  v_code   text;
  v_sent   integer;
begin
  if not pytodo_valid_code(p_code) then
    raise exception 'invalid pairing code' using errcode = '22023';
  end if;
  if char_length(v_email) > 254 or v_email !~ '^[^@[:space:]]{1,64}@[^@[:space:]]+\.[a-z]{2,}$' then
    raise exception 'invalid email address' using errcode = '22023';
  end if;
  if v_tz is not null and not exists (select 1 from pg_timezone_names where name = v_tz) then
    v_tz := null;  -- unknown zone name: fall back to the UTC offset
  end if;

  insert into todo_accounts (pairing_code) values (p_code) on conflict (pairing_code) do nothing;

  select * into v_row from todo_email_reminders where pairing_code = p_code for update;
  v_exists := found;  -- saved now: later statements change FOUND
  if v_exists and v_row.verified and v_row.email = v_email then
    -- Already confirmed: just keep the time zone current.
    update todo_email_reminders set tz = v_tz, utc_offset_min = v_offset, updated_at = now()
     where pairing_code = p_code;
    return;
  end if;

  -- At most 5 confirmation codes per pairing code and 3 per address per day.
  if v_exists and v_row.requests_day = v_today and v_row.requests_count >= 5 then
    raise exception 'too many requests today, try again tomorrow' using errcode = '54000';
  end if;
  insert into todo_email_address_limits (email, day, count) values (v_email, v_today, 1)
  on conflict (email, day) do update set count = todo_email_address_limits.count + 1
  returning count into v_sent;
  if v_sent > 3 then
    raise exception 'too many requests for this address today, try again tomorrow' using errcode = '54000';
  end if;

  -- 6 random digits (gen_random_uuid uses a cryptographic random source)
  v_code := lpad((('x' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 8))::bit(32)::bigint % 1000000)::text, 6, '0');

  if v_exists then
    update todo_email_reminders
       set email = v_email,
           verified = false,
           code_hash = encode(sha256(convert_to(v_code, 'UTF8')), 'hex'),
           code_to_send = v_code,
           code_expires_at = now() + interval '30 minutes',
           code_attempts = 0,
           tz = v_tz,
           utc_offset_min = v_offset,
           requests_count = case when requests_day = v_today then requests_count + 1 else 1 end,
           requests_day = v_today,
           updated_at = now()
     where pairing_code = p_code;
  else
    insert into todo_email_reminders (pairing_code, email, code_hash, code_to_send, code_expires_at,
                                      tz, utc_offset_min, requests_day, requests_count)
    values (p_code, v_email, encode(sha256(convert_to(v_code, 'UTF8')), 'hex'), v_code,
            now() + interval '30 minutes', v_tz, v_offset, v_today, 1);
  end if;
end;
$$;

-- Client: confirm the address with the emailed code (5 tries, 30 minutes).
create or replace function public.pytodo_email_verify(p_code text, p_digits text)
returns boolean
language plpgsql security definer
set search_path = public
as $$
declare
  v_row public.todo_email_reminders%rowtype;
begin
  if not pytodo_valid_code(p_code) or coalesce(p_digits, '') !~ '^[0-9]{6}$' then
    return false;
  end if;
  select * into v_row from todo_email_reminders where pairing_code = p_code for update;
  if not found then
    return false;
  end if;
  if v_row.verified then
    return true;
  end if;
  if v_row.code_hash is null or v_row.code_expires_at < now() or v_row.code_attempts >= 5 then
    return false;
  end if;
  if v_row.code_hash = encode(sha256(convert_to(p_digits, 'UTF8')), 'hex') then
    update todo_email_reminders
       set verified = true, code_hash = null, code_to_send = null, code_expires_at = null,
           code_attempts = 0, updated_at = now()
     where pairing_code = p_code;
    return true;
  end if;
  update todo_email_reminders set code_attempts = code_attempts + 1 where pairing_code = p_code;
  return false;
end;
$$;

-- Client: status, with the address partly hidden (a***@example.com).
create or replace function public.pytodo_email_status(p_code text)
returns jsonb
language plpgsql stable security definer
set search_path = public
as $$
declare
  v_row public.todo_email_reminders%rowtype;
begin
  if not pytodo_valid_code(p_code) then
    raise exception 'invalid pairing code' using errcode = '22023';
  end if;
  select * into v_row from todo_email_reminders where pairing_code = p_code;
  if not found then
    return null;
  end if;
  return jsonb_build_object(
    'email', regexp_replace(v_row.email, '^(.)[^@]*(@.*)$', '\1***\2'),
    'verified', v_row.verified,
    'digest_time', left(v_row.digest_time::text, 5),
    'tz', coalesce(v_row.tz, 'UTC' || case when v_row.utc_offset_min < 0 then '-' else '+' end
                   || to_char(abs(v_row.utc_offset_min) / 60, 'FM00') || ':'
                   || to_char(abs(v_row.utc_offset_min) % 60, 'FM00')));
end;
$$;

-- Client: end-of-day summary time ('HH:MM', or null for none).
create or replace function public.pytodo_email_set_digest(p_code text, p_time text)
returns void
language plpgsql security definer
set search_path = public
as $$
begin
  if not pytodo_valid_code(p_code) then
    raise exception 'invalid pairing code' using errcode = '22023';
  end if;
  if p_time is not null and p_time !~ '^([01][0-9]|2[0-3]):[0-5][0-9]$' then
    raise exception 'time must look like 21:30' using errcode = '22023';
  end if;
  update todo_email_reminders set digest_time = p_time::time, updated_at = now()
   where pairing_code = p_code;
  if not found then
    raise exception 'no email reminders are set up for this key' using errcode = 'P0002';
  end if;
end;
$$;

-- Client: stop reminders and delete the address.
create or replace function public.pytodo_email_remove(p_code text)
returns void
language plpgsql security definer
set search_path = public
as $$
begin
  if not pytodo_valid_code(p_code) then
    raise exception 'invalid pairing code' using errcode = '22023';
  end if;
  delete from todo_email_reminders where pairing_code = p_code;
  delete from todo_email_log where pairing_code = p_code;
end;
$$;

-- Edge Function only (service role): everything that should be emailed now, as a JSON
-- array. Items are marked as sent before they're returned, so a failed run never sends
-- a reminder twice (it may skip one instead).
create or replace function public.pytodo_email_outbox(p_now timestamptz default now())
returns jsonb
language plpgsql security definer
set search_path = public
as $$
declare
  v_out   jsonb := '[]'::jsonb;
  r       record;
  t       record;
  v_local timestamp;
  v_day   date;
  v_due   timestamptz;
  v_open  jsonb;
  v_count integer;
begin
  -- 1. Confirmation codes waiting to go out
  for r in select pairing_code, email, code_to_send, unsubscribe_token
             from todo_email_reminders
            where code_to_send is not null and code_expires_at > p_now
            for update skip locked
  loop
    v_out := v_out || jsonb_build_array(jsonb_build_object(
      'kind', 'verify', 'to', r.email, 'code', r.code_to_send, 'token', r.unsubscribe_token));
    update todo_email_reminders set code_to_send = null where pairing_code = r.pairing_code;
  end loop;

  for r in select * from todo_email_reminders where verified for update skip locked
  loop
    v_local := pytodo_local_now(r.tz, r.utc_offset_min, p_now);
    v_day := v_local::date;

    -- 2. A reminder 15 minutes before each open task / subtask deadline today
    for t in
      select td.id as key, td.title, td.due_time as due, null::text as parent
        from todos td
       where td.pairing_code = r.pairing_code and td.deleted_at is null and not td.done
         and td.task_date = v_day and coalesce(td.due_time, '') ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'
      union all
      select td.id || '/' || coalesce(s->>'id', ''), s->>'title', s->>'due_time', td.title
        from todos td
       cross join lateral jsonb_array_elements(
               case when jsonb_typeof(td.subtasks) = 'array' then td.subtasks else '[]'::jsonb end) as s
       where td.pairing_code = r.pairing_code and td.deleted_at is null and not td.done
         and td.task_date = v_day
         and jsonb_typeof(s) = 'object'
         and coalesce(s->>'done', 'false') <> 'true'
         and coalesce(s->>'due_time', '') ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'
    loop
      v_due := pytodo_local_to_utc(r.tz, r.utc_offset_min, v_day + t.due::time);
      -- Sent when the 15-minute mark has passed but at least 5 minutes are still left
      if p_now >= v_due - interval '15 minutes' and p_now < v_due - interval '5 minutes' then
        insert into todo_email_log (pairing_code, reminder_key)
        values (r.pairing_code, 'due:' || t.key || ':' || v_day || ':' || t.due)
        on conflict do nothing;
        if found then
          v_out := v_out || jsonb_build_array(jsonb_build_object(
            'kind', 'due', 'to', r.email, 'token', r.unsubscribe_token,
            'title', left(coalesce(t.title, ''), 200), 'parent', left(t.parent, 200), 'due_time', t.due,
            'minutes_left', greatest(1, ceil(extract(epoch from (v_due - p_now)) / 60)::integer)));
        end if;
      end if;
    end loop;

    -- 3. End-of-day summary at the chosen time, once a day, if tasks are still open
    if r.digest_time is not null and v_local::time >= r.digest_time
       and (r.last_digest_date is null or r.last_digest_date < v_day) then
      update todo_email_reminders set last_digest_date = v_day where pairing_code = r.pairing_code;
      select count(*)::integer into v_count
        from todos td
       where td.pairing_code = r.pairing_code and td.deleted_at is null and not td.done
         and td.task_date = v_day;
      if v_count > 0 then
        select coalesce(jsonb_agg(jsonb_build_object('title', x.title, 'due_time', x.due_time)), '[]'::jsonb)
          into v_open
          from (select left(td.title, 200) as title, td.due_time
                  from todos td
                 where td.pairing_code = r.pairing_code and td.deleted_at is null and not td.done
                   and td.task_date = v_day
                 order by td.due_time nulls last, td.title
                 limit 20) as x;
        v_out := v_out || jsonb_build_array(jsonb_build_object(
          'kind', 'digest', 'to', r.email, 'token', r.unsubscribe_token,
          'open_count', v_count, 'tasks', v_open,
          'minutes_to_midnight', ceil(extract(epoch from ((v_day + 1)::timestamp - v_local)) / 60)::integer));
      end if;
    end if;
  end loop;

  -- Housekeeping
  delete from todo_email_log where sent_at < p_now - interval '3 days';
  delete from todo_email_address_limits where day < (p_now at time zone 'UTC')::date - 2;
  delete from todo_email_reminders where not verified and updated_at < p_now - interval '7 days';
  return v_out;
end;
$$;

-- The unsubscribe link in every email: the app ('config email unsubscribe <token>') or the
-- Edge Function (one-click unsubscribe). The 64-character random token is the only key.
create or replace function public.pytodo_email_unsubscribe(p_token text)
returns boolean
language plpgsql security definer
set search_path = public
as $$
begin
  if coalesce(p_token, '') !~ '^[0-9a-f]{64}$' then
    return false;
  end if;
  delete from todo_email_reminders where unsubscribe_token = p_token;
  return found;
end;
$$;

-- Who may call what. Supabase grants new functions to anon/authenticated by default, so the
-- service-only ones are revoked from them explicitly.
revoke all on function public.pytodo_upsert_todos(text, jsonb)                          from public;
revoke all on function public.pytodo_fetch_todos(text, date)                            from public;
revoke all on function public.pytodo_local_now(text, integer, timestamptz)              from public, anon, authenticated;
revoke all on function public.pytodo_local_to_utc(text, integer, timestamp)             from public, anon, authenticated;
revoke all on function public.pytodo_email_subscribe(text, text, text, integer)         from public;
revoke all on function public.pytodo_email_verify(text, text)                           from public;
revoke all on function public.pytodo_email_status(text)                                 from public;
revoke all on function public.pytodo_email_set_digest(text, text)                       from public;
revoke all on function public.pytodo_email_remove(text)                                 from public;
revoke all on function public.pytodo_email_outbox(timestamptz)                          from public, anon, authenticated;
revoke all on function public.pytodo_email_unsubscribe(text)                            from public;

grant execute on function public.pytodo_upsert_todos(text, jsonb)                       to anon, authenticated;
grant execute on function public.pytodo_fetch_todos(text, date)                         to anon, authenticated;
grant execute on function public.pytodo_email_subscribe(text, text, text, integer)      to anon, authenticated;
grant execute on function public.pytodo_email_verify(text, text)                        to anon, authenticated;
grant execute on function public.pytodo_email_status(text)                              to anon, authenticated;
grant execute on function public.pytodo_email_set_digest(text, text)                    to anon, authenticated;
grant execute on function public.pytodo_email_remove(text)                              to anon, authenticated;
grant execute on function public.pytodo_email_outbox(timestamptz)                       to service_role;
grant execute on function public.pytodo_email_unsubscribe(text)                         to anon, authenticated, service_role;

commit;

-- ---------------------------------------------------------------------------
-- SCHEDULE (run once, after deploying the Edge Function; see its README):
--   1. Dashboard -> Database -> Extensions: enable pg_cron and pg_net.
--   2. Store the shared secret you also set as PYTODO_CRON_SECRET for the function:
--        select vault.create_secret('<long random string>', 'pytodo_cron_secret');
--   3. Call the function every minute:
--        select cron.schedule('pytodo-email-reminders', '* * * * *', $job$
--          select net.http_post(
--            url := 'https://<your-project-ref>.supabase.co/functions/v1/pytodo-email',
--            headers := jsonb_build_object(
--              'Content-Type', 'application/json',
--              'x-pytodo-cron-secret',
--              (select decrypted_secret from vault.decrypted_secrets where name = 'pytodo_cron_secret')),
--            body := '{}'::jsonb,
--            timeout_milliseconds := 20000);
--        $job$);
--   To stop: select cron.unschedule('pytodo-email-reminders');
-- ---------------------------------------------------------------------------
