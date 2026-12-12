# pytodo-email: email reminders

A Supabase Edge Function that sends PyTodo's reminder emails through [Resend](https://resend.com):

- a reminder **15 minutes before** each open task or subtask deadline;
- an **end-of-day summary** ("midnight rush", 22:00 local time by default) while tasks are still open;
- the **6-digit code** that confirms an address. Nothing else is sent until it's confirmed.

Users set it up in the app with `config email you@example.com`, then `config email verify <code>`.
`config email digest 21:30` (or `off`) changes the summary time, `config email off` stops everything
and deletes the address. Every email has a "Stop these emails" link and a one-click
`List-Unsubscribe` header.

## How it fits together

```
pg_cron (every minute) --POST + Vault secret--> pytodo-email (this function)
                                                  |-- rpc pytodo_cron_secret_ok()  is the caller our cron job?
                                                  |-- rpc pytodo_email_outbox()    what's due now (marked as sent)
                                                  '-- Resend API                   sends each email
```

The shared secret that proves a call comes from the cron job is generated inside the database
(Supabase Vault) and never leaves it: nobody copies it anywhere.

## Setting it up

1. **Database:** run `db/migrations/2026-11-27-task-meta-and-email.sql` in the Supabase SQL editor.
2. **Deploy the function** (Supabase CLI, logged in with `npx supabase login`):
   ```bash
   npx supabase functions deploy pytodo-email --remote=<project-ref> --no-verify-jwt --use-api
   ```
   No JWT check: the cron job proves itself with the Vault secret, and mail apps call the one-click
   unsubscribe without a login.
3. **Schedule it:** run `db/migrations/2026-12-09-email-schedule.sql` (change the project URL in it if
   yours differs). It enables pg_cron and pg_net, creates the Vault secret and calls the function
   every minute.
4. **Resend:** create an account and an API key with sending access. In the Supabase dashboard,
   Edge Functions → Secrets, add `RESEND_API_KEY`. Set the sender:
   ```bash
   npx supabase secrets set "PYTODO_EMAIL_FROM=PyTodo <onboarding@resend.dev>" --remote=<project-ref>
   ```
   Optional: `PYTODO_APP_URL` (default `https://pytodo.netlify.app`).

**Who can receive emails:** with Resend's shared sender `onboarding@resend.dev`, Resend only delivers
to the address the Resend account was created with, so reminders work for the owner only. To send to
other people, verify your own domain in Resend and set `PYTODO_EMAIL_FROM` to an address on it.
The free Resend plan allows about 100 emails a day.

## Checking it

`select status_code, content, created from net._http_response order by created desc limit 5;`
shows the last calls: `{"sent":N,"failed":M}` is healthy, "Not configured" means a secret is
missing, "Unauthorized" means the Vault secret doesn't match.

`node --test supabase/functions/pytodo-email/email.test.mjs` tests the email builder (`email.mjs`).

Times: tasks are stored in the user's local time. The app sends its time zone (`Europe/Berlin`)
when you sign up, or a UTC offset if there's none (the terminal on Windows), and the database
converts deadlines with it.
