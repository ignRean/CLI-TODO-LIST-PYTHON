# pytodo-push: push notifications

A Supabase Edge Function that sends PyTodo's reminders as **Web Push** notifications, so they
arrive even when PyTodo is closed (phone in your pocket, laptop tab closed):

- a reminder **15 minutes before** each open task or subtask deadline;
- **23:00 and 23:45** (local time) while tasks are still open;
- a **test** notification when you ask for one.

Users turn it on in the app with `config notifications on` on a device with a pairing key
(`link generate`). Each device signs up on its own; `config notifications off` or unlinking signs
it out. Without a pairing key, or in a browser without push (iPhone outside the Home Screen app),
the app keeps showing reminders itself while it's open, as before.

No third-party service or account is involved: the browser's own push service (Google, Mozilla,
Apple, Microsoft) delivers the messages, which are encrypted so only that browser can read them.

## How it fits together

```
the app ('config notifications on') --rpc pytodo_push_subscribe--> todo_push_subscriptions

pg_cron (every minute) --POST + Vault secret--> pytodo-push (this function)
                                                  |-- rpc pytodo_cron_secret_ok()  is the caller our cron job?
                                                  |-- rpc pytodo_push_outbox()     what's due now (logged as sent)
                                                  |-- each device's push service   encrypted message (webpush.mjs)
                                                  '-- rpc pytodo_push_report()     404/410 = device gone, deleted
```

- `webpush.mjs`: encryption (RFC 8291, `aes128gcm`) and VAPID signing (RFC 8292), WebCrypto only.
- `message.mjs`: the notification text for each outbox item (same texts as the app's own).
- `handler.mjs`: the request handling; `index.ts` connects it to Deno and the database.

The reminder keys (`due:<task uuid>:<date>:<time>`, `midnight:<date>:<60|15>`) are the app's own,
used as the notification tag. If PyTodo is open when a reminder is due, the app waits a few
minutes for the push and only shows the reminder itself if the push didn't come, and a late
push for something already shown replaces it silently. So you're notified once.

## Setting it up

1. **Database:** run `db/migrations/2026-12-12-push-notifications.sql` in the Supabase SQL editor.
2. **Keys:** `node scripts/generate_vapid_keys.mjs <somewhere outside the repo>/pytodo-push.env`
   writes the key pair, and prints the public key. Put that in `js/config.js` as `PUSH_PUBLIC_KEY`.
3. **Secrets** (Supabase CLI, logged in with `npx supabase login`):
   ```bash
   npx supabase secrets set --env-file <path>/pytodo-push.env --remote=<project-ref>
   ```
   Then delete the file: the private key only needs to live in Supabase. Optional:
   `PYTODO_APP_URL` (default `https://pytodo.netlify.app`), used for the link a notification opens
   and as the VAPID contact (`PYTODO_VAPID_SUBJECT`).
4. **Deploy:**
   ```bash
   npx supabase functions deploy pytodo-push --remote=<project-ref> --no-verify-jwt --use-api
   ```
   No JWT check: the cron job proves itself with the Vault secret.
5. **Schedule it:** run `db/migrations/2026-12-12-push-schedule.sql` (change the project URL in it
   if yours differs). It calls the function every minute.
6. Deploy the web app with the new `js/config.js`.

New keys later? Run step 2-4 again and deploy the app: devices sign up again with the new key the
next time PyTodo starts.

## Checking it

`select status_code, content, created from net._http_response order by created desc limit 10;`
shows the last calls of both cron jobs: `{"sent":N,"failed":M,"gone":G}` is this function, healthy.
"Not configured" means a secret is missing, "Unauthorized" that the Vault secret doesn't match.
`select endpoint ~ 'apple' as iphone, last_status, last_ok_at from todo_push_subscriptions;` shows
the devices and how their last push went.

Tests (no Deno needed):

```bash
node --test supabase/functions/pytodo-push/*.test.mjs      # encryption, texts, handler, key script
npm install --no-save --no-package-lock --prefix . @electric-sql/pglite@0.6.3
node --test tests/sql/*.test.mjs                            # the SQL, in PGlite
```

Limits: push services hold a message only until its deadline (TTL), so a phone that was offline
doesn't get a pile of old reminders. The free Supabase plan pauses after about a week without use;
while it's paused nothing is sent (resume it in the dashboard).
