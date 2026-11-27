# pytodo-email: email reminders (optional)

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
pg_cron (every minute) --POST--> pytodo-email (this function)
                                   |-- rpc pytodo_email_outbox()   what's due now (marked as sent)
                                   '-- Resend API                  sends each email
```

The SQL side (tables, the client RPCs, `pytodo_email_outbox`, `pytodo_email_unsubscribe`) is in
`db/migrations/2026-11-27-task-meta-and-email.sql`.

## Setting it up

1. **Database:** run `db/migrations/2026-11-27-task-meta-and-email.sql` in the Supabase SQL editor.
2. **Resend:** create an account, verify a sending domain, create an API key.
3. **Secrets** (Supabase CLI, logged in and linked to the project):
   ```bash
   supabase secrets set RESEND_API_KEY=re_xxx
   supabase secrets set PYTODO_EMAIL_FROM="PyTodo <reminders@your-domain.com>"
   supabase secrets set PYTODO_CRON_SECRET=<long random string>
   supabase secrets set PYTODO_APP_URL=https://pytodo.netlify.app   # optional, this is the default
   ```
   `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are provided to the function automatically.
4. **Deploy** (no JWT check: the cron job proves itself with `PYTODO_CRON_SECRET`, and mail apps
   call the one-click unsubscribe without a login):
   ```bash
   supabase functions deploy pytodo-email --no-verify-jwt
   ```
5. **Schedule:** enable the `pg_cron` and `pg_net` extensions, store the same secret in Vault and
   schedule the call. The exact SQL is at the end of the migration file.

## Testing

`node --test supabase/functions/pytodo-email/email.test.mjs` tests the email builder (`email.mjs`).
To try the whole path, sign up your own address, add a task due in 20 minutes, and watch the
function's logs in the Supabase dashboard.

Times: tasks are stored in the user's local time. The app sends its time zone (`Europe/Berlin`)
when you sign up, or a UTC offset if there's none (the terminal on Windows), and the database
converts deadlines with it.
