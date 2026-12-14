# Push notifications (reminders with PyTodo closed): design

Date: 2026-12-12 · Status: approved · Size: one feature, several parts (database, server function, web app, tests)

## Why

PyTodo already has reminders (`config notifications on`): 15 minutes before each task or subtask
deadline, and at 23:00 and 23:45 while tasks are still open. They are scheduled by the page itself,
so they only fire while PyTodo is running. On a laptop a background tab is enough; on a phone the
browser pauses the app soon after you switch away, so in practice they rarely arrive. The owner
wants deadline reminders to reach the phone the way an installed app's do, even when PyTodo is closed.

## Goals

- The same reminders as today arrive with PyTodo closed, on any device where they're switched on.
- One switch, as now: `config notifications on|off|test`, plus a status line saying which kind you have.
- Works for anyone using the site, at no cost (unlike email, which only reaches the Resend account
  owner until a domain is verified).

## Non-goals

- New kinds of reminders (morning nudges, focus timer end, routines). Same events as today.
- Replacing email reminders or the calendar export; they stay as they are.
- Push for the terminal (CLI) version.

## Anti-goals (failure even if it "works")

- Two buzzes for one reminder on a device that has PyTodo open.
- A phone that keeps buzzing after `config notifications off`, after unlinking, or for a task that
  was already done, deleted or moved (once that change has synced).
- Storing anything personal on the server for this: only the browser's push address and keys,
  tied to the pairing key.
- A third-party push service, SDK or account.

## Constraints

- The server only knows synced tasks, so push needs a pairing key on that device. Without one,
  `config notifications on` falls back to today's behaviour and says so.
- iPhone: push only works from the Home Screen app (iOS 16.4+). Other browsers without push also
  fall back to today's behaviour.
- Supabase free plan pauses after ~7 days without use; push stops while it's paused (same as email).
- Every push must show a notification (Safari revokes push for sites that push silently; Chrome
  shows a generic "updated in the background" notice).
- The repo is public: the VAPID private key lives only in Supabase secrets.

## Approaches considered

1. **Web Push sent from the existing Supabase server (chosen).** A table of push subscriptions per
   pairing key, a SQL function that works out what's due (like the email outbox), and an Edge
   Function on a one-minute cron that sends them. Reuses the cron secret, time-zone handling and
   sync that email reminders already use. Free, no new accounts.
2. **A hosted push service (OneSignal, Firebase Cloud Messaging SDK).** Less server code, but adds
   an account, a third-party SDK and tracking, for something the existing server can do.
3. **Keep it in the page (today's scheduler, Periodic Background Sync).** Can't run once the app is
   closed; Periodic Background Sync is Chrome-only, installed-only and fires at most every few hours.

Picked in conversation: approach 1.

## The design, as decided

- `config notifications on` asks for browser permission (as now), then signs this device up for
  push with the server. Reminders: 15 minutes before each open task or subtask deadline today, and
  at 23:00 and 23:45 while tasks are still open. Tapping one opens PyTodo.
- `config notifications` shows the mode: "works with PyTodo closed", or "only while PyTodo is open"
  with the reason (no pairing key yet, browser without push, server not set up).
- Each device opts in on its own.
- If PyTodo is open when a reminder is due, one notification, not two.
- Done, deleted or re-timed tasks are respected as soon as the change has synced.
- `config notifications test` sends a test through the server (arrives within a minute), so you
  can close the app and watch it arrive. Falls back to today's local test without push.
- `config notifications off` signs this device out and deletes its entry on the server.
- Going live: one SQL file in the Supabase SQL editor, deploy one Edge Function, set the push key
  secrets, then the usual Netlify zip and GitHub mirror.

## Builder's calls (made while designing; change if they turn out wrong)

- **Separate Edge Function `pytodo-push`** with its own one-minute cron job, reusing the Vault cron
  secret. Keeps push working when email isn't configured and vice versa.
- **No push library**: a small `webpush.mjs` using only WebCrypto (VAPID JWT, RFC 8291 `aes128gcm`
  encryption), so Deno (Edge Function) and Node (tests) load the same file, like `email.mjs`.
  Checked against the RFC 8291 test vector and end-to-end with a real browser and push service.
- **No doubles**: reminders use the same `tag` locally and in pushes. With push active, the page's
  own scheduler waits a few minutes and only shows a reminder the push didn't deliver; a late push
  for something already shown is shown silently. Both sides record what they showed in a small
  shared store the page and the service worker can both read.
- **Reminder keys** match today's local ones (`due:<task or subtask uuid>:<date>:<HH:MM>`,
  `midnight:<date>:<60|15>`), so each reminder goes out once per device.
- **Pushes expire** (TTL) when they'd be useless (after the deadline / midnight), so a phone that
  was offline doesn't get a pile of stale reminders.
- **Subscriptions that the push service reports as gone (404/410) are deleted.** The app re-checks
  its subscription each time it starts and re-registers if the browser dropped it or the key
  changed, and keeps the server's time zone current.
- **Linking to another key or unlinking** moves or removes this device's subscription.
- Version bump to 2.9.0.

## Left to the builder

Exact table and function names, payload shape, TTL values, how long the shared "shown" record is
kept, wording of messages, and test layout.
