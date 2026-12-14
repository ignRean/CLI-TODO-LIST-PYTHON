# Push Notifications Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** PyTodo's reminders (15 min before deadlines, 23:00 and 23:45 while tasks are open) arrive as Web Push notifications even when PyTodo is closed, on every device that switches them on.

**Architecture:** Each device's push subscription is stored in Supabase next to its pairing key. A SQL outbox function works out what's due (like the email outbox), and a new Edge Function `pytodo-push`, called by pg_cron every minute, encrypts and sends each push with a dependency-free WebCrypto module. The service worker shows pushes; the page keeps its own scheduler as a fallback and both record what they showed so a reminder never buzzes twice.

**Tech Stack:** Supabase (Postgres, pg_cron, pg_net, Vault, Edge Functions on Deno), WebCrypto, vanilla JS (service worker + classic scripts), Python 3.10+ (Pyodide in the browser), `node:test`. Test-only: PGlite 0.6.3 (Postgres in WASM), playwright-core with the installed Chrome.

**Spec:** `docs/superpowers/specs/2026-12-12-push-notifications-design.md`

## Global Constraints

- Paths are relative to `github-upload/` (the app). It is **not** a git repo: there are no per-task commits. Before Task 1, copy it to `../_archive/backups/2026-12-12-before-push-notifications/` (without `.pytest_cache`, `__pycache__`, `node_modules`). Committing happens once, at the end, by mirroring into `../CLI-TODO-LIST-PYTHON`, and only with the owner's OK.
- Reminder timing is unchanged: lead 15 min before each open task/subtask deadline today; midnight warnings with leads 60 and 15 min (`"1 hour"`, `"15 minutes"`) while tasks are open; a reminder is sent only in the 10 minutes after its time (`[at, at + 10 min)`), never after the deadline.
- Reminder keys, identical on the page and the server: `due:<task or subtask uuid, else id>:<YYYY-MM-DD>:<HH:MM>`, `midnight:<YYYY-MM-DD>:<60|15>`; test pushes use `test:<unix seconds>`. The key is the notification `tag`.
- Every push shows a notification. Never skip one (Safari revokes push for silent pushes, Chrome shows a generic notice).
- No runtime dependencies in the web app or the Edge Function. PGlite and playwright-core are test-only and never land in `deploy/` zips.
- Payload limit: plaintext ≤ 3993 bytes (one 4096-byte record).
- The VAPID private key lives only in Supabase secrets (never in a file under `github-upload/`; the repo is public). Default VAPID subject and app URL: `https://pytodo.netlify.app`.
- Client server access only through `pytodo_*` RPC functions.
- New `js/` files go into `index.html` and the `APP_SCRIPTS` list in `sw.js`; web version becomes `2.9.0` (`?v=2.9.0`, boot text `PyTodo CLI v2.9.0`, `CACHE_NAME = "pytodo-v2.9.0"`). `APP_VERSION` in `pytodo/commands/backup.py` stays `2.8.0` (backup format unchanged).
- After any Python edit: `python scripts/build_bundle.py`. CI checks it.

## Review Focus

1. **Odd time zones:** a phone in `Asia/Kolkata` (+05:30) or with only a UTC offset (no zone name) gets its 17:00 reminder at 16:45 local, not an hour or 30 minutes off. Pinned in Task 3 (`due reminder ... Asia/Kolkata`, `offset-only time zone`).
2. **Switching keys / unlinking / turning off:** the device stops getting the old key's reminders, also when the RPC fails because it's offline (the browser-side unsubscribe still runs). Pinned in Task 3 (`moves the device`) and Task 6 (`unlink unregisters`, `off unregisters even if the server call fails`).
3. **Dead or failing subscriptions:** 404/410 deletes the device; 5xx or network errors are counted and logged, never retried in a loop. Pinned in Task 4 (`reports each result`, `fetch that throws`) and Task 3 (`report 410 deletes`).
4. **Long titles, emoji, control characters:** notification text stays one line, ≤ 120 chars per title, payload under the limit. Pinned in Task 2 (`long and messy titles`).
5. **PyTodo open while push is active:** one buzz per reminder. Pinned in Task 5 (`duplicate push is silent`), Task 6 (`page waits for the push`) and checked for real in Task 8.

---

### Task 1: Push encryption and VAPID signing (`webpush.mjs`)

**Files:**
- Create: `supabase/functions/pytodo-push/webpush.mjs`
- Test: `supabase/functions/pytodo-push/webpush.test.mjs`

**Interfaces:**
- Produces (all exported; base64url strings are unpadded):
  - `MAX_PAYLOAD_BYTES = 3993`
  - `b64urlEncode(bytes: Uint8Array): string`, `b64urlDecode(text: string): Uint8Array` (accepts padding and `+/`)
  - `generateVapidKeys(): Promise<{ publicKey: string /* 65-byte point */, privateKey: string /* 32-byte d */ }>`
  - `vapidHeaders({ endpoint, publicKey, privateKey, subject, now? /* unix s */ }): Promise<{ Authorization: string }>`
  - `encryptPayload({ p256dh, auth, payload: string | Uint8Array, salt?: Uint8Array, serverKeys?: { publicKey, privateKey } }): Promise<Uint8Array>`
  - `buildPushRequest(sub: { endpoint, p256dh, auth }, payload: string, { ttl: number, urgency?: string, vapid: { publicKey, privateKey, subject } }): Promise<{ url: string, headers: Record<string,string>, body: Uint8Array }>`

- [ ] **Step 0: Take the backup** (Global Constraints), then confirm it has `index.html`, `js/`, `pytodo/`, `db/`, `supabase/`.

- [ ] **Step 1: Write the failing tests** (RFC 8291 Appendix A values, checked against the RFC text)

```js
const RFC = {
  plaintext: "When I grow up, I want to be a watermelon",
  asPublic: "BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8",
  asPrivate: "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw",
  uaPublic: "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
  uaPrivate: "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94",
  salt: "DGv6ra1nlYgDCS1FRnbzlw",
  auth: "BTBZMqHH6r4Tts7J_aSIgg",
  header: "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8",
  ciphertext: "8pfeW0KbunFT06SuDKoJH9Ql87S1QUrdirN6GcG7sFz1y1sqLgVi1VhjVkHsUoEsbI_0LpXMuGvnzQ",
};
test("matches the RFC 8291 example byte for byte", async () => {
  const body = await encryptPayload({ p256dh: RFC.uaPublic, auth: RFC.auth, payload: RFC.plaintext,
    salt: b64urlDecode(RFC.salt), serverKeys: { publicKey: RFC.asPublic, privateKey: RFC.asPrivate } });
  assert.deepEqual(body, concat(b64urlDecode(RFC.header), b64urlDecode(RFC.ciphertext))); // 86 + 58 bytes
});
test("a fresh message decrypts with the subscriber's private key", ...);   // decrypt helper in the test file, random salt/server keys
test("refuses payloads over the limit", () => assert.rejects(encryptPayload({ ..., payload: "x".repeat(3994) }), /too large/));
test("VAPID: ES256 JWT for the endpoint's origin, under 24h, verifiable with k", async () => {
  // endpoint "https://fcm.googleapis.com/fcm/send/abc", subject "https://pytodo.netlify.app", now 1800000000
  // Authorization matches /^vapid t=([\w-]+\.[\w-]+\.[\w-]+), k=([\w-]+)$/, k === publicKey
  // header {typ:"JWT", alg:"ES256"}; claims.aud "https://fcm.googleapis.com", claims.sub as given,
  // 3600 <= claims.exp - now <= 86400; signature verifies with crypto.subtle ECDSA P-256 SHA-256
});
test("generated keys: 65-byte point starting 0x04, 32-byte private key");
test("buildPushRequest sets the Web Push headers", async () => {
  // url === endpoint; "Content-Encoding" "aes128gcm"; "Content-Type" "application/octet-stream";
  // TTL "600"; Urgency "high"; Authorization starts "vapid t="; body.length === 86 + bytes + 1 + 16
});
test("base64url round trip, no padding");
```

- [ ] **Step 2: Run, expect failure** — `node --test supabase/functions/pytodo-push/webpush.test.mjs` → FAIL (module not found).

- [ ] **Step 3: Implement `webpush.mjs`** with `globalThis.crypto.subtle` only, no imports (Deno and Node load it). Algorithm (RFC 8291/8188, one record):
  `IKM = HKDF(salt=auth, ikm=ECDH(server_priv, ua_pub), info="WebPush: info\0"‖ua_pub‖server_pub, 32)`;
  `CEK = HKDF(salt, IKM, "Content-Encoding: aes128gcm\0", 16)`; `NONCE = HKDF(salt, IKM, "Content-Encoding: nonce\0", 12)`;
  `body = salt ‖ uint32be(4096) ‖ 0x41 ‖ server_pub ‖ AES-128-GCM(CEK, NONCE, payload ‖ 0x02)`.
  Server keys default to a fresh ECDH pair and salt to 16 random bytes. Private keys import as JWK built from `d` plus `x`,`y` of the public point. JWT `exp` defaults to `now + 12h`.

- [ ] **Step 4: Run, expect PASS** — same command, 7 tests pass.

---

### Task 2: Notification text from an outbox item (`message.mjs`)

**Files:**
- Create: `supabase/functions/pytodo-push/message.mjs`
- Test: `supabase/functions/pytodo-push/message.test.mjs`

**Interfaces:**
- Consumes: outbox items from Task 3 (`kind`, `key`, `title`, `parent`, `due_time`, `minutes_left`, `lead_min`, `open_count`, `tasks`, `ttl`).
- Produces: `buildPushMessage(item, { appUrl }): { payload: { title, body, tag, url, kind }, ttl: number, urgency: "high" | "normal" } | null`

- [ ] **Step 1: Write the failing tests**

```js
const app = { appUrl: "https://pytodo.netlify.app" };
test("deadline reminder", () => {
  const m = buildPushMessage({ kind: "due", key: "due:u1:2026-12-12:17:00", title: "Report", parent: null, due_time: "17:00", minutes_left: 15, ttl: 900 }, app);
  assert.deepEqual(m, { payload: { title: "Due in 15 min", body: "Report", tag: "due:u1:2026-12-12:17:00", url: "https://pytodo.netlify.app/", kind: "due" }, ttl: 900, urgency: "high" });
});
test("subtask names its task", () => /* parent "Launch v2" → body "Draft (in Launch v2)" */);
test("midnight warnings", () => {
  // lead_min 60, open_count 5, tasks ["A","B","C","D"] → title "1 hour to midnight",
  //   body "5 open tasks move to history at midnight: A, B, C, D and 1 more"
  // lead_min 15, open_count 1, tasks ["A"] → title "15 minutes to midnight", body "1 open task moves to history at midnight: A"
});
test("test push", () => /* kind "test", key "test:1765540000" → title "PyTodo", body "Push works: this came from the server, so reminders arrive even with PyTodo closed.", tag "test:1765540000", ttl 600, urgency "normal" */);
test("long and messy titles", () => /* title "a\u0000b\n" + "é😀".repeat(200): no control chars, ≤ 120 chars ending "…"; JSON.stringify(payload) bytes ≤ 3993 with 4 such tasks */);
test("ttl is kept between 60 and 86400, 600 when missing");
test("unknown kind gives null");
```

- [ ] **Step 2: Run, expect failure** — `node --test supabase/functions/pytodo-push/message.test.mjs`.
- [ ] **Step 3: Implement** — a local `oneLine(value, max = 120)` like `pytodo-email/email.mjs` (copied: functions deploy separately); singular `moves`, plural `move`.
- [ ] **Step 4: Run, expect PASS.**

---

### Task 3: Database: subscriptions, outbox, schedule

**Files:**
- Create: `db/migrations/2026-12-12-push-notifications.sql` (tables, RPCs; safe to run twice, wrapped in `begin; … commit;`)
- Create: `db/migrations/2026-12-12-push-schedule.sql` (pg_cron job; re-creates `pytodo_cron_secret_ok` and the Vault secret only if missing, so it doesn't depend on the email setup)
- Test: `tests/sql/push_sql.test.mjs`
- Modify: `.github/workflows/ci.yml`, `.gitignore` (`node_modules/`)

**Interfaces:**
- Consumes: `todo_accounts`, `todos`, `pytodo_valid_code`, `pytodo_local_now`, `pytodo_local_to_utc` (earlier migrations).
- Produces:
  - Table `todo_push_subscriptions(id bigint identity pk, endpoint text unique, pairing_code text → todo_accounts on delete cascade, p256dh text, auth text, tz text, utc_offset_min int, test_requested_at timestamptz, tests_day date, tests_count int, last_ok_at timestamptz, last_status int, created_at, updated_at)`; table `todo_push_log(subscription_id → todo_push_subscriptions on delete cascade, reminder_key text, sent_at timestamptz, pk(subscription_id, reminder_key))`. RLS on, all revoked from anon/authenticated.
  - anon/authenticated: `pytodo_push_subscribe(p_code text, p_endpoint text, p_p256dh text, p_auth text, p_tz text, p_utc_offset_min integer) returns void`, `pytodo_push_unsubscribe(p_endpoint text) returns boolean`, `pytodo_push_test(p_code text, p_endpoint text) returns boolean`
  - service_role only: `pytodo_push_outbox(p_now timestamptz default now()) returns jsonb`, `pytodo_push_report(p_endpoint text, p_status integer) returns void`
  - Outbox item: `{endpoint, p256dh, auth, kind, key, ttl}` plus `due`: `title, parent, due_time, minutes_left`; `midnight`: `lead_min, open_count, tasks` (up to 4 titles, by due time then title).
  - Cron job name `pytodo-push-reminders`, every minute, POST `https://hbmjlfdvrjmmqufbtieb.supabase.co/functions/v1/pytodo-push` with header `x-pytodo-cron-secret`.

Rules the SQL must keep: endpoint `^https://\S{10,1000}$`, p256dh `^[A-Za-z0-9_-]{80,100}$`, auth `^[A-Za-z0-9_-]{16,32}$` (else `invalid push subscription`, 22023); unknown zone names fall back to the offset; subscribing upserts by endpoint (moves it to `p_code`), registers the account if missing, keeps the 10 newest devices per key; tests: 10 per device per UTC day (`too many test notifications today`, 54000), a request older than 10 minutes is dropped; report 404/410 deletes, 2xx sets `last_ok_at`, every status is stored in `last_status`; housekeeping deletes log rows older than 3 days and devices not refreshed for 60 days. Due/midnight items are logged before they're returned (at most once per device).

- [ ] **Step 1: Write the failing tests** — `freshDb()` creates roles `anon`, `authenticated`, `service_role`, then runs `db/schema.sql`, `2026-11-11-lockdown-rpc.sql`, `2026-11-27-task-meta-and-email.sql`, and the new migration in a PGlite instance. Tasks are added with `pytodo_upsert_todos`, as the app does.

```js
test("subscribe rejects bad input");            // bad code → /invalid pairing code/; "http://x", short p256dh → /invalid push subscription/
test("subscribing with another key moves the device"); // same endpoint, codes A then B → 1 row, code B
test("keeps the 10 newest devices per key");
test("due reminder 15 minutes before, once, in Asia/Kolkata", async () => {
  // task uuid "u1", task_date 2026-12-12, due 17:00, tz "Asia/Kolkata"
  // outbox at 2026-12-12T11:14:00Z → []; at 11:15:00Z → one item {kind:"due", key:"due:u1:2026-12-12:17:00", minutes_left:15, ttl:900}
  // at 11:16:00Z → [] (already sent)
});
test("subtask key uses the subtask uuid");      // "due:s1:2026-12-12:14:00"
test("done, deleted and other days are skipped");
test("a moved deadline is a new reminder");      // 17:00 sent, edited to 18:00 → "due:u1:2026-12-12:18:00" at 12:15Z
test("sent up to 10 minutes late, then skipped"); // 11:24Z → sent; fresh db at 11:25Z → []
test("offset-only time zone");                   // tz null, offset 330 → same result as Asia/Kolkata
test("midnight warnings at 23:00 and 23:45 while tasks are open"); // 17:30Z → lead 60 key "midnight:2026-12-12:60"; 18:15Z → lead 15; no open tasks → []
test("test notification: once, then rate limited"); // pytodo_push_test → true; outbox → [{kind:"test", key:/^test:\d+$/, ttl:600}]; next → []; 11th → /too many test notifications today/
test("unsubscribe deletes; report 410 deletes; report 201 sets last_ok_at");
test("the public key can't read subscriptions or call the outbox"); // set role anon → /permission denied/ for both
```

- [ ] **Step 2: Run, expect failure** — `npm install --no-save --no-package-lock @electric-sql/pglite@0.6.3` then `node --test tests/sql/` → FAIL (migration file missing).
- [ ] **Step 3: Write both migrations** following the email migration's style (comments saying how to apply, `security definer`, `set search_path = public`, explicit revokes for service-only functions).
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: CI** — add after the email builder step: `npm install --no-save --no-package-lock @electric-sql/pglite@0.6.3 && node --test tests/sql/` (bash shell). Add `node_modules/` to `.gitignore`.

---

### Task 4: Edge Function `pytodo-push`

**Files:**
- Create: `supabase/functions/pytodo-push/handler.mjs`, `supabase/functions/pytodo-push/index.ts`, `supabase/functions/pytodo-push/README.md`, `scripts/generate_vapid_keys.mjs`
- Test: `supabase/functions/pytodo-push/handler.test.mjs`

**Interfaces:**
- Consumes: `buildPushRequest`, `generateVapidKeys` (Task 1); `buildPushMessage` (Task 2); RPCs `pytodo_cron_secret_ok`, `pytodo_push_outbox`, `pytodo_push_report` (Task 3).
- Produces: `createPushHandler({ rpc: ((fn, params) => Promise<unknown>) | null, fetch, vapid: { publicKey, privateKey, subject }, appUrl }): (req: Request) => Promise<Response>`. Env read by `index.ts`: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `PYTODO_VAPID_PUBLIC_KEY`, `PYTODO_VAPID_PRIVATE_KEY`, `PYTODO_VAPID_SUBJECT`, `PYTODO_APP_URL`.
- Produces: `node scripts/generate_vapid_keys.mjs <file.env>` writes `PYTODO_VAPID_PUBLIC_KEY=…`, `PYTODO_VAPID_PRIVATE_KEY=…`, `PYTODO_VAPID_SUBJECT=https://pytodo.netlify.app`, refuses to overwrite, prints only the public key and the next commands.

- [ ] **Step 1: Write the failing tests** (fake `rpc` and `fetch`; secret = 40 × "s")

```js
test("only POST");                                  // GET → 404
test("needs the cron secret");                      // none → 401; 10 chars → 401 and rpc not called
test("not configured without VAPID keys");          // → 500 /Not configured/; rpc null → 500
test("sends each item and reports each result", async () => {
  // outbox: due → E1 (201), midnight → E2 (410), test → E3 (500)
  // response JSON {sent:1, gone:1, failed:1}; 3 fetches, each POST with Content-Encoding aes128gcm, TTL from the message;
  // pytodo_push_report called with (E1,201), (E2,410), (E3,500)
});
test("unknown kind is skipped");                     // no fetch, counts unchanged
test("a fetch that throws counts as failed");         // and the run still answers 200
```

- [ ] **Step 2: Run, expect failure** — `node --test supabase/functions/pytodo-push/handler.test.mjs`.
- [ ] **Step 3: Implement** `handler.mjs` (checks in the email function's order: config → secret → VAPID; sends up to 6 at a time), `index.ts` (env + the same `rpc` helper as `pytodo-email/index.ts` + `Deno.serve(createPushHandler(...))`), the key script, and `README.md` (how it fits together, setup: run both SQL files, generate keys, `npx supabase secrets set --env-file <file> --remote=<project-ref>`, deploy with `--no-verify-jwt`, put the public key in `js/config.js`; checking it with `net._http_response`).
- [ ] **Step 4: Run, expect PASS**, plus `node --check scripts/generate_vapid_keys.mjs`.

---

### Task 5: Service worker shows pushes; shared "shown" record

**Files:**
- Create: `js/notify-store.js` (loaded by the page and by the service worker)
- Modify: `sw.js`
- Test: `tests/web/harness.mjs`, `tests/web/notify_store.test.mjs`, `tests/web/sw_push.test.mjs`

**Interfaces:**
- Produces (globals in `js/notify-store.js`): `SHOWN_CACHE = "pytodo-shown"`, `wasReminderShown(tag: string): Promise<boolean>`, `markReminderShown(tag: string): Promise<void>` (keys `https://pytodo.invalid/shown/<encodeURIComponent(tag)>`, value = time shown; prunes entries older than 2 days; both resolve quietly when `caches` is missing).
- Produces (`sw.js`): `push` handler; activation keeps `SHOWN_CACHE`; `importScripts("js/notify-store.js")` inside `try` so a missing file can't break installation.
- Produces (`tests/web/harness.mjs`): `loadScripts(files: string[], globals: object): { ctx, run(expr: string): Promise<any> }` — runs classic scripts in one `node:vm` context; plus fakes `fakeCaches()`, `fakeStorage()`.

- [ ] **Step 1: Write the failing tests**

```js
// notify_store.test.mjs
test("remembers a shown tag");               // false → mark → true
test("forgets after two days");               // entry older than 2 days pruned on the next mark
test("no caches: quietly false");             // no throw
// sw_push.test.mjs (sw.js in a vm with fake self.registration, clients, caches, importScripts)
test("push shows the notification from the payload", async () => {
  // data {title:"Due in 15 min", body:"Report", tag:"due:u1:2026-12-12:17:00", url:"https://pytodo.netlify.app/"}
  // → showNotification("Due in 15 min", {body:"Report", tag:<tag>, icon:"icon-192.png", badge:"icon-192.png", renotify:false, silent:false, data:{url}})
  // → wasReminderShown(tag) === true afterwards
});
test("duplicate push is silent");             // tag already marked → same call with silent:true
test("unreadable payload still shows a notification"); // data.json() throws → title "PyTodo"
test("activation keeps the shown record");    // caches "pytodo-v2.8.1" deleted, "pytodo-shown" kept
```

- [ ] **Step 2: Run, expect failure** — `node --test tests/web/`.
- [ ] **Step 3: Implement** `js/notify-store.js` and the `sw.js` changes (`push` handler uses `event.waitUntil`; `notificationclick` unchanged).
- [ ] **Step 4: Run, expect PASS**, and `node --check sw.js js/notify-store.js`.

---

### Task 6: The page signs up for push

**Files:**
- Create: `js/push.js`
- Modify: `js/config.js` (`const PUSH_PUBLIC_KEY = "";` filled in Task 9), `js/notify.js`, `js/bridge.js`, `js/boot.js`, `index.html`, `sw.js` (`APP_SCRIPTS`: `…"background", "notify-store", "notify", "push", "modes"…`)
- Modify: `.github/workflows/ci.yml` (the JS check loop already covers `js/*.js`; add `node --test tests/web/`)
- Test: `tests/web/push_client.test.mjs`, `tests/web/notify_client.test.mjs`

**Interfaces:**
- Consumes: `wasReminderShown`, `markReminderShown` (Task 5); RPCs `pytodo_push_subscribe`, `pytodo_push_unsubscribe`, `pytodo_push_test` (Task 3); `notificationState()` (`js/notify.js`); pairing code in `localStorage["py_todo_pairing_code"]`; `window.supabaseClient`.
- Produces (globals in `js/push.js`):
  - `pushSupported(): boolean` (service worker, `PushManager`, `Notification`, secure context)
  - `pushState(): "active" | "off" | "no-key" | "unsupported" | "not-configured" | "server-missing" | "error"` (checked in that order: notifications not on → off; empty `PUSH_PUBLIC_KEY` → not-configured; unsupported; no pairing code → no-key; else the last result saved in `localStorage["py_todo_push"]`, "error" if none)
  - `refreshPush(): Promise<string>` — the one entry point: notifications on + key → subscribe (re-subscribing when the browser's key differs from `PUSH_PUBLIC_KEY`) and call `pytodo_push_subscribe` with `p_tz` (Intl zone) and `p_utc_offset_min` (`-getTimezoneOffset()`); no key or notifications not on while a subscription exists → `unregisterPush()`. Returns `pushState()`.
  - `unregisterPush(): Promise<void>` — `pytodo_push_unsubscribe` (best effort), then always `subscription.unsubscribe()`.
  - `sendTestPush(): Promise<"queued" | "limit" | "failed">`
- `js/notify.js`: `setNotificationsEnabled(true)` awaits `refreshPush()` after permission; `(false)` awaits `unregisterPush()`. `testNotification()` returns `"queued"`/`"limit"` when push is active, else shows locally (`"sent"`). `checkReminders()` adds `PUSH_GRACE_MS = 3 * 60 * 1000` while `pushState() === "active"`, skips a reminder that `wasReminderShown`, and marks what it shows.
- `js/bridge.js`: `getPushState: () => pushState()`; `setPairingCode` calls `refreshPush()` (not awaited, errors caught).
- `js/boot.js`: once the service worker is ready, `refreshPush()` (keeps the time zone current, re-registers dropped subscriptions).

- [ ] **Step 1: Write the failing tests** (harness from Task 5; fake `navigator.serviceWorker.ready` with a `pushManager`, fake `supabaseClient.rpc`)

```js
// push_client.test.mjs
test("state: off, not-configured, unsupported, no-key, active");
test("on with a key subscribes and registers", async () => {
  // subscribe called with {userVisibleOnly:true, applicationServerKey: bytes of PUSH_PUBLIC_KEY}
  // rpc("pytodo_push_subscribe", {p_code:"ABCD2345", p_endpoint, p_p256dh, p_auth, p_tz:"Asia/Kolkata", p_utc_offset_min:330}); state "active"
});
test("a subscription for an old key is replaced");
test("server without the migration → server-missing"); // rpc error "Could not find the function public.pytodo_push_subscribe…"
test("unlink unregisters");                    // code removed → rpc("pytodo_push_unsubscribe", {p_endpoint}) and subscription.unsubscribe(); state "no-key"
test("off unregisters even if the server call fails"); // rpc rejects → unsubscribe() still called; state "off"
test("test push: queued, limit");              // rpc true → "queued"; error "too many test notifications today" → "limit"
// notify_client.test.mjs (fake pyodide.runPythonAsync returns a due event 15 min ahead)
test("without push the reminder shows right away");
test("page waits for the push");               // push active: nothing at 0 min; at +3 min shows only if not already shown by the push
test("what the page shows is recorded");       // markReminderShown(key) after showing
```

- [ ] **Step 2: Run, expect failure** — `node --test tests/web/`.
- [ ] **Step 3: Implement** the files above; script order in `index.html`: `notify-store.js` before `notify.js`, `push.js` right after it.
- [ ] **Step 4: Run, expect PASS**, then `for f in js/*.js sw.js; do node --check "$f"; done`.

---

### Task 7: `config notifications` explains push

**Files:**
- Modify: `pytodo/commands/reminders.py`, `pytodo/commands/settings.py` (help line), `py_bundle.js` (regenerated)
- Test: `tests/test_v28_features.py` (fake `Bridge` gets `push_state = "no-key"`, `push_after_on = "active"`, `test_result = "sent"`, `getPushState()`)

**Interfaces:**
- Consumes: bridge `getPushState()` and `testNotification()` results from Task 6.
- Produces (exact text, after the existing `[●]`/`[✔]` prefixes; `what` unchanged):
  - status, push active: `Notifications are on: {what}. They arrive even with PyTodo closed.`
  - status, other state: `Notifications are on: {what}, only while PyTodo is open ({reason}).`
  - `on`, active: second line `They arrive even with PyTodo closed. 'config notifications test' sends one through the server.`; other: `They need PyTodo open in a tab ({reason}). 'config notifications test' sends one now.`
  - reasons: no-key `link a pairing key ('link generate') to get them with PyTodo closed`; unsupported `this browser can't receive push; on iPhone, add PyTodo to the Home Screen`; not-configured `push isn't set up for this site`; server-missing `push isn't set up on the server yet`; error `couldn't sign this device up for push; it tries again when PyTodo starts`
  - `test`: queued `[✔] Test sent through the server. It arrives within a minute, even if you close PyTodo now.`; limit `[!] That's enough test notifications for today. Try again tomorrow.`
  - A bridge without `getPushState` keeps today's messages. Midnight body singular fixed to `moves` (matches Task 2).
  - Help line: `notifications <on|off|test>  (Alerts 15 min before deadlines and before midnight; with a pairing key also when PyTodo is closed)`

- [ ] **Step 1: Write the failing tests**

```python
def test_notifications_status_with_push_active():      # notify "on", push "active" → "arrive even with PyTodo closed"
def test_notifications_status_says_why_push_is_off():  # "no-key" → "only while PyTodo is open" and "link generate"; "unsupported" → "Home Screen"; "server-missing" → "set up on the server"
def test_notifications_on_reports_push_mode():         # push_after_on "active" → "arrive even with PyTodo closed"; "no-key" → "need PyTodo open" and "link generate"
def test_notifications_test_through_the_server():      # "queued" → "arrives within a minute"; "limit" → "enough test notifications"
def test_bridge_without_push_keeps_old_messages():     # del Bridge.getPushState → "Notifications are on" and not "only while"
```

- [ ] **Step 2: Run, expect failure** — `python -m pytest tests/test_v28_features.py -q -k notifications`.
- [ ] **Step 3: Implement**, then `python scripts/build_bundle.py`.
- [ ] **Step 4: Run, expect PASS** — `python -m pytest -q` (whole suite) and `python scripts/build_bundle.py --check`.

---

### Task 8: End-to-end check with real Chrome and a real push service

**Files:**
- Create: `tests/push_e2e.mjs` (manual, not in CI; needs `npm install --no-save playwright-core`, Chrome and internet)

**Interfaces:**
- Consumes: everything above; `generateVapidKeys`, `buildPushRequest` (Task 1).

The script serves `github-upload/` on `http://localhost:8766` with `js/config.js` rewritten to a throwaway VAPID public key, fakes the Supabase RPC endpoints with Playwright routes (recording calls), sets pairing key `E2ETEST2` before boot, and launches Chrome (`channel: "chrome"`, temporary profile, notifications granted, `ignoreDefaultArgs: ["--disable-background-networking"]` so push can register).

- [ ] **Step 1: Write the script** with these checks, printing `PASS`/`FAIL` for each and exiting non-zero on any failure:
  1. `config notifications on` prints "arrive even with PyTodo closed"; the recorded `pytodo_push_subscribe` call has an `https://` endpoint, `p256dh`, `auth`.
  2. A real push (`buildPushRequest` → `fetch`) is accepted by the push service (201) and the service worker shows it: `registration.getNotifications({ tag: "due:e2e:2026-12-12:17:00" })` has title "Due in 15 min", `silent === false`.
  3. The same tag pushed again is shown with `silent === true`.
  4. `config notifications test` records `pytodo_push_test`.
  5. `config notifications off` records `pytodo_push_unsubscribe` and `pushManager.getSubscription()` is `null`.
- [ ] **Step 2: Run** — `node tests/push_e2e.mjs` → all PASS (try headless first; if the push service won't register headless, rerun headed and say so).

---

### Task 9: Version 2.9.0, docs, production keys, Netlify zip

**Files:**
- Modify: `index.html`, `sw.js` (version), `js/config.js` (production public key), `README.md`, `FEATURES.md`, `pytodo/commands/reminders.py` docstring, `../have to check things.md`
- Create: `../deploy/pytodo-v2.9.0-netlify.zip`

- [ ] **Step 1: Production keys** — `node scripts/generate_vapid_keys.mjs "<scratchpad>/pytodo-push.env"` (scratchpad, outside OneDrive and the repo); copy only the printed public key into `PUSH_PUBLIC_KEY`.
- [ ] **Step 2: Version and docs** — 2.9.0 everywhere in Global Constraints; README: reminders paragraph, repo tree (`pytodo-push`), test commands (`node --test supabase/functions/pytodo-push/`, `tests/web/`, `tests/sql/`), Cloud Sync Setup step for push; FEATURES.md v2.9.0 entry; "have to check things.md": push go-live, health query for `pytodo-push`, iPhone needs Home Screen.
- [ ] **Step 3: Full check** — `python scripts/build_bundle.py --check`, `python -m pytest -q`, `node --test supabase/functions/pytodo-email/email.test.mjs`, `node --test supabase/functions/pytodo-push/`, `node --test tests/web/`, `node --test tests/sql/`, `node --check` loop → all pass.
- [ ] **Step 4: Zip** — same layout as `pytodo-v2.8.1-netlify.zip` (web files only) plus `js/notify-store.js` and `js/push.js`; list it and confirm no `supabase/`, `tests/`, `db/`, `docs/`, `node_modules/` or `.env` inside. Then delete `node_modules/` (test-only packages).

---

### Task 10: Go live (each outward step only with the owner's OK)

- [ ] Run `db/migrations/2026-12-12-push-notifications.sql`, then `2026-12-12-push-schedule.sql`, in the Supabase SQL editor (resume the project first if it's paused).
- [ ] `npx supabase secrets set --env-file "<scratchpad>/pytodo-push.env" --remote=hbmjlfdvrjmmqufbtieb` (check the flag with `--help` first; the email setup used `--remote=`), then delete the env file.
- [ ] `npx supabase functions deploy pytodo-push --remote=hbmjlfdvrjmmqufbtieb --no-verify-jwt --use-api --yes`
- [ ] Drag `deploy/pytodo-v2.9.0-netlify.zip` onto the Netlify `pytodo` site.
- [ ] On the phone: open PyTodo, `config notifications on`, `config notifications test`, close the app, see it arrive. Check `select status_code, content from net._http_response order by created desc limit 5;` shows `{"sent":…}` for `pytodo-push`.
- [ ] Mirror `github-upload/` into `../CLI-TODO-LIST-PYTHON`, run the tests there, commit and push `main`.
