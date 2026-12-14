-- PyTodo push notifications, part 2: run the pytodo-push Edge Function every minute.
-- Run AFTER 2026-12-12-push-notifications.sql and after deploying the function
-- (supabase/functions/pytodo-push/README.md). Safe to run more than once.
--
-- The function only works for callers that send the shared secret below. It's the same Vault
-- secret the email reminders use (2026-12-09-email-schedule.sql); it's created here only if it
-- doesn't exist yet, so push works without the email setup. Nobody has to copy it anywhere.
-- If your project ref isn't hbmjlfdvrjmmqufbtieb, change the URL in cron.schedule below.

create extension if not exists pg_cron with schema pg_catalog;
create extension if not exists pg_net with schema extensions;

create or replace function public.pytodo_cron_secret_ok(p_secret text)
returns boolean
language sql stable security definer
set search_path = public
as $$
  select coalesce(length(p_secret) >= 32, false)
     and exists (select 1 from vault.decrypted_secrets
                  where name = 'pytodo_cron_secret' and decrypted_secret = p_secret);
$$;
revoke all on function public.pytodo_cron_secret_ok(text) from public, anon, authenticated;
grant execute on function public.pytodo_cron_secret_ok(text) to service_role;

select vault.create_secret(replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', ''), 'pytodo_cron_secret')
 where not exists (select 1 from vault.secrets where name = 'pytodo_cron_secret');

select cron.unschedule('pytodo-push-reminders')
 where exists (select 1 from cron.job where jobname = 'pytodo-push-reminders');

select cron.schedule('pytodo-push-reminders', '* * * * *', $job$
  select net.http_post(
    url := 'https://hbmjlfdvrjmmqufbtieb.supabase.co/functions/v1/pytodo-push',
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'x-pytodo-cron-secret',
      (select decrypted_secret from vault.decrypted_secrets where name = 'pytodo_cron_secret')),
    body := '{}'::jsonb,
    timeout_milliseconds := 20000);
$job$);

-- To stop push notifications: select cron.unschedule('pytodo-push-reminders');
