-- PyTodo security migration: close direct table access, expose scoped RPC functions.
--
-- WHY: the previous RLS policies only checked that pairing_code was 6-8 chars long,
-- so anyone holding the public (anon) key could `select * from todos` and read,
-- modify or delete every user's tasks. After this migration the browser can no
-- longer touch the tables directly. All access goes through the functions below,
-- each of which only operates on rows belonging to the pairing code passed in.
-- Knowing a pairing code is now the only way to reach its data.
--
-- HOW TO APPLY: Supabase dashboard -> SQL Editor -> paste this file -> Run.
-- Deploy the updated main.js at the same time (older clients query the tables
-- directly and will get "permission denied" once this runs).
-- Safe to run more than once.

begin;

-- 1. Remove every table-level grant and policy for public roles.
revoke all on table public.todo_accounts   from anon, authenticated;
revoke all on table public.todos           from anon, authenticated;
revoke all on table public.todo_tombstones from anon, authenticated;

drop policy if exists "Tenant isolation for todo_accounts"      on public.todo_accounts;
drop policy if exists "Tenant isolation for todos"              on public.todos;
drop policy if exists "Tenant isolation for tombstones"         on public.todo_tombstones;
drop policy if exists "Public account access by pairing key"    on public.todo_accounts;
drop policy if exists "Public task access by pairing key"       on public.todos;
drop policy if exists "Public tombstone access by pairing key"  on public.todo_tombstones;

-- RLS stays enabled with no policies = deny all for anon/authenticated.
alter table public.todo_accounts   enable row level security;
alter table public.todos           enable row level security;
alter table public.todo_tombstones enable row level security;

-- Defensive limits on stored data.
alter table public.todos drop constraint if exists todos_title_len;
alter table public.todos add constraint todos_title_len check (char_length(title) <= 500) not valid;

-- 2. Helper: validate a pairing code's format.
create or replace function public.pytodo_valid_code(p_code text)
returns boolean
language sql immutable
set search_path = public
as $$
  select p_code is not null and p_code ~ '^[A-Z0-9]{6,8}$';
$$;

-- 3. Create a new pairing account. Raises unique_violation on collision
--    (the client retries with a fresh code).
create or replace function public.pytodo_create_account(p_code text)
returns void
language plpgsql security definer
set search_path = public
as $$
begin
  if not pytodo_valid_code(p_code) then
    raise exception 'invalid pairing code' using errcode = '22023';
  end if;
  insert into todo_accounts (pairing_code) values (p_code);
end;
$$;

-- 4. Check whether a pairing code exists.
create or replace function public.pytodo_account_exists(p_code text)
returns boolean
language sql stable security definer
set search_path = public
as $$
  select pytodo_valid_code(p_code)
     and exists (select 1 from todo_accounts where pairing_code = p_code);
$$;

-- 5. Fetch tasks for one pairing code from a given date onward.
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

-- 6. Upsert a batch of tasks. pairing_code always comes from p_code, never
--    from the row payload, so a client cannot write into another account.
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
                     duration_minutes, done, subtasks, updated_at)
  select r->>'id',
         p_code,
         (r->>'task_date')::date,
         left(coalesce(r->>'title', ''), 500),
         r->>'due_time',
         nullif(r->>'duration_minutes', '')::integer,
         coalesce((r->>'done')::boolean, false),
         coalesce(r->'subtasks', '[]'::jsonb),
         coalesce((r->>'updated_at')::timestamptz, now())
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
         deleted_at       = null;

  get diagnostics n = row_count;
  update todo_accounts set last_active = now() where pairing_code = p_code;
  return n;
end;
$$;

-- 7. Delete tasks by id (tombstone propagation) for one pairing code.
create or replace function public.pytodo_delete_todos(p_code text, p_ids text[])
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
  delete from todos where pairing_code = p_code and id = any(p_ids);
  get diagnostics n = row_count;
  return n;
end;
$$;

-- 8. Only these functions are callable by the public roles.
revoke all on function public.pytodo_valid_code(text)              from public;
revoke all on function public.pytodo_create_account(text)          from public;
revoke all on function public.pytodo_account_exists(text)          from public;
revoke all on function public.pytodo_fetch_todos(text, date)       from public;
revoke all on function public.pytodo_upsert_todos(text, jsonb)     from public;
revoke all on function public.pytodo_delete_todos(text, text[])    from public;

grant execute on function public.pytodo_create_account(text)       to anon, authenticated;
grant execute on function public.pytodo_account_exists(text)       to anon, authenticated;
grant execute on function public.pytodo_fetch_todos(text, date)    to anon, authenticated;
grant execute on function public.pytodo_upsert_todos(text, jsonb)  to anon, authenticated;
grant execute on function public.pytodo_delete_todos(text, text[]) to anon, authenticated;

commit;
