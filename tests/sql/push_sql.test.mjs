// Tests for db/migrations/2026-12-12-push-notifications.sql, run in PGlite (Postgres compiled to
// WebAssembly, so no database server is needed). Test-only package, not part of the app:
//   npm install --no-save --no-package-lock --prefix . @electric-sql/pglite@0.6.3
//   node --test tests/sql/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { PGlite } from "@electric-sql/pglite";

const ROOT = new URL("../../", import.meta.url);
const MIGRATIONS = [
  "db/schema.sql",
  "db/migrations/2026-11-11-lockdown-rpc.sql",
  "db/migrations/2026-11-27-task-meta-and-email.sql",
  "db/migrations/2026-12-12-push-notifications.sql",
];

const A = "AAAA2345";
const B = "BBBB2345";
const P256DH = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4";
const AUTH = "BTBZMqHH6r4Tts7J_aSIgg";
const endpoint = (n = 1) => `https://fcm.googleapis.com/fcm/send/device-${n}-abcdefghijklmnop`;

async function freshDb() {
  const db = new PGlite();
  await db.exec("create role anon; create role authenticated; create role service_role;");
  for (const file of MIGRATIONS) await db.exec(readFileSync(new URL(file, ROOT), "utf8"));
  return db;
}

function subscribe(db, code, { ep = endpoint(), tz = "Asia/Kolkata", offset = 330, p256dh = P256DH, auth = AUTH } = {}) {
  return db.query("select pytodo_push_subscribe($1, $2, $3, $4, $5, $6)", [code, ep, p256dh, auth, tz, offset]);
}

// Rows as the app sends them (pytodo/commands/sync.py)
function addTasks(db, code, rows) {
  const full = rows.map((r) => ({
    task_date: "2026-12-12", due_time: null, done: false, subtasks: [], updated_at: "2026-12-12T05:00:00Z", ...r,
  }));
  return db.query("select pytodo_upsert_todos($1, $2::jsonb)", [code, JSON.stringify(full)]);
}

async function outbox(db, iso) {
  const { rows } = await db.query("select pytodo_push_outbox($1::timestamptz) as out", [iso]);
  return rows[0].out;
}

async function count(db, where = "true") {
  const { rows } = await db.query(`select count(*)::int as n from todo_push_subscriptions where ${where}`);
  return rows[0].n;
}

const device = { endpoint: endpoint(), p256dh: P256DH, auth: AUTH };

test("subscribe rejects bad input", async () => {
  const db = await freshDb();
  await assert.rejects(subscribe(db, "bad"), /invalid pairing code/);
  await assert.rejects(subscribe(db, A, { ep: "http://example.com/push/abcdefghijk" }), /invalid push subscription/);
  await assert.rejects(subscribe(db, A, { p256dh: "short" }), /invalid push subscription/);
  await assert.rejects(subscribe(db, A, { auth: "not base64url!!" }), /invalid push subscription/);
  await assert.rejects(subscribe(db, A, { ep: "https://example.com/push/abcdefghijklmnop" }), /invalid push subscription/,
    "only browsers' push services");
  for (const ep of [
    "https://updates.push.services.mozilla.com/wpush/v2/abcdefghijklmnop",
    "https://web.push.apple.com/QGuQyavXutnMHabcdefgh",
    "https://wns2-par02p.notify.windows.com/w/?token=abcdefgh",
    "https://android.googleapis.com/gcm/send/abcdefghijklmnop",
  ]) await subscribe(db, A, { ep });
  assert.equal(await count(db), 4);
});

test("subscribing with another key moves the device", async () => {
  const db = await freshDb();
  await subscribe(db, A);
  await subscribe(db, B);
  const { rows } = await db.query("select pairing_code from todo_push_subscriptions");
  assert.deepEqual(rows, [{ pairing_code: B }]);
});

test("keeps the 10 newest devices per key", async () => {
  const db = await freshDb();
  for (let n = 1; n <= 11; n++) await subscribe(db, A, { ep: endpoint(n) });
  assert.equal(await count(db), 10);
  assert.equal(await count(db, `endpoint = '${endpoint(1)}'`), 0, "the device seen longest ago goes");
  await subscribe(db, B, { ep: endpoint(99) });
  assert.equal(await count(db), 11, "other keys are not affected");
});

test("due reminder 15 minutes before, once, in Asia/Kolkata", async () => {
  const db = await freshDb();
  await addTasks(db, A, [{ id: "u1", title: "Report", due_time: "17:00" }]); // 17:00 IST = 11:30 UTC
  await subscribe(db, A, { tz: "Asia/Kolkata", offset: 0 }); // a wrong offset: the zone name must win
  assert.deepEqual(await outbox(db, "2026-12-12T11:14:00Z"), []);
  assert.deepEqual(await outbox(db, "2026-12-12T11:15:00Z"), [
    { ...device, kind: "due", key: "due:u1:2026-12-12:17:00", title: "Report", parent: null, due_time: "17:00", minutes_left: 15, ttl: 900 },
  ]);
  assert.deepEqual(await outbox(db, "2026-12-12T11:16:00Z"), [], "already sent to this device");
});

test("daylight saving time: New York in July", async () => {
  const db = await freshDb();
  await addTasks(db, A, [{ id: "u1", title: "Report", due_time: "17:00", task_date: "2026-07-01" }]); // EDT: 21:00 UTC
  await subscribe(db, A, { tz: "America/New_York", offset: -300 }); // winter offset, wrong in July
  assert.deepEqual(await outbox(db, "2026-07-01T21:44:00Z"), []);
  assert.deepEqual((await outbox(db, "2026-07-01T20:45:00Z")).map((i) => i.key), ["due:u1:2026-07-01:17:00"]);
});

test("each device gets its own copy", async () => {
  const db = await freshDb();
  await addTasks(db, A, [{ id: "u1", title: "Report", due_time: "17:00" }]);
  await subscribe(db, A, { ep: endpoint(1) });
  await subscribe(db, A, { ep: endpoint(2) });
  const items = await outbox(db, "2026-12-12T11:15:00Z");
  assert.deepEqual(items.map((i) => i.endpoint).sort(), [endpoint(1), endpoint(2)]);
});

test("subtask key uses the subtask uuid", async () => {
  const db = await freshDb();
  await addTasks(db, A, [{
    id: "u1",
    title: "Report",
    subtasks: [
      { id: "1.1", uuid: "s1", title: "Draft", due_time: "14:00", done: false },
      { id: "1.2", title: "Polish", due_time: "14:00", done: false },
      { id: "1.3", uuid: "s3", title: "Done already", due_time: "14:00", done: true },
    ],
  }]);
  await subscribe(db, A);
  const items = await outbox(db, "2026-12-12T08:15:00Z"); // 14:00 IST = 08:30 UTC
  assert.deepEqual(items.map((i) => [i.key, i.title, i.parent]).sort(), [
    ["due:1.2:2026-12-12:14:00", "Polish", "Report"],
    ["due:s1:2026-12-12:14:00", "Draft", "Report"],
  ]);
});

test("done, deleted and other days are skipped", async () => {
  const db = await freshDb();
  await addTasks(db, A, [
    { id: "u1", title: "Live", due_time: "17:00" },
    { id: "u2", title: "Done", due_time: "17:00", done: true },
    { id: "u3", title: "Tomorrow", due_time: "17:00", task_date: "2026-12-13" },
    { id: "u4", title: "Deleted", due_time: "17:00" },
  ]);
  await db.query("select pytodo_delete_todos($1, $2)", [A, ["u4"]]);
  await subscribe(db, A);
  const items = await outbox(db, "2026-12-12T11:15:00Z");
  assert.deepEqual(items.map((i) => i.key), ["due:u1:2026-12-12:17:00"]);
});

test("a moved deadline is a new reminder", async () => {
  const db = await freshDb();
  await addTasks(db, A, [{ id: "u1", title: "Report", due_time: "17:00" }]);
  await subscribe(db, A);
  assert.equal((await outbox(db, "2026-12-12T11:15:00Z")).length, 1);
  await addTasks(db, A, [{ id: "u1", title: "Report", due_time: "18:00", updated_at: "2026-12-12T11:20:00Z" }]);
  assert.deepEqual(await outbox(db, "2026-12-12T11:21:00Z"), [], "nothing for the old 17:00");
  const items = await outbox(db, "2026-12-12T12:15:00Z");
  assert.deepEqual(items.map((i) => i.key), ["due:u1:2026-12-12:18:00"]);
});

test("sent up to 10 minutes late, then skipped", async () => {
  const late = await freshDb();
  await addTasks(late, A, [{ id: "u1", title: "Report", due_time: "17:00" }]);
  await subscribe(late, A);
  const items = await outbox(late, "2026-12-12T11:24:00Z");
  assert.deepEqual(items.map((i) => [i.minutes_left, i.ttl]), [[6, 360]]);
  const tooLate = await freshDb();
  await addTasks(tooLate, A, [{ id: "u1", title: "Report", due_time: "17:00" }]);
  await subscribe(tooLate, A);
  assert.deepEqual(await outbox(tooLate, "2026-12-12T11:25:00Z"), []);
});

test("offset-only time zone", async () => {
  for (const tz of [null, "Mars/Olympus_Mons"]) {
    const db = await freshDb();
    await addTasks(db, A, [{ id: "u1", title: "Report", due_time: "17:00" }]);
    await subscribe(db, A, { tz, offset: 330 });
    assert.deepEqual((await outbox(db, "2026-12-12T11:15:00Z")).map((i) => i.key), ["due:u1:2026-12-12:17:00"], `tz ${tz}`);
  }
});

test("midnight warnings at 23:00 and 23:45 while tasks are open", async () => {
  const db = await freshDb();
  await addTasks(db, A, [
    { id: "u1", title: "Gym" },
    { id: "u2", title: "Taxes", due_time: "09:00" },
    { id: "u3", title: "Read" },
    { id: "u4", title: "Call mum" },
    { id: "u5", title: "Write" },
  ]);
  await subscribe(db, A);
  assert.deepEqual(await outbox(db, "2026-12-12T17:29:00Z"), []);
  assert.deepEqual(await outbox(db, "2026-12-12T17:30:00Z"), [ // 23:00 IST
    { ...device, kind: "midnight", key: "midnight:2026-12-12:60", lead_min: 60, open_count: 5, tasks: ["Taxes", "Call mum", "Gym", "Read"], ttl: 3600 },
  ]);
  assert.deepEqual(await outbox(db, "2026-12-12T17:31:00Z"), []);
  const quarter = await outbox(db, "2026-12-12T18:15:00Z"); // 23:45 IST
  assert.deepEqual(quarter.map((i) => [i.key, i.lead_min, i.ttl]), [["midnight:2026-12-12:15", 15, 900]]);
});

test("no midnight warning when everything is done", async () => {
  const db = await freshDb();
  await addTasks(db, A, [{ id: "u1", title: "Gym", done: true }]);
  await subscribe(db, A);
  assert.deepEqual(await outbox(db, "2026-12-12T17:30:00Z"), []);
});

test("test notification: once, then rate limited", async () => {
  const db = await freshDb();
  await subscribe(db, A);
  const ask = async (code = A) => (await db.query("select pytodo_push_test($1, $2) as ok", [code, endpoint()])).rows[0].ok;
  assert.equal(await ask(B), false, "only the key the device belongs to");
  assert.equal(await ask(), true);
  const now = new Date().toISOString();
  const items = await outbox(db, now);
  assert.equal(items.length, 1);
  assert.equal(items[0].kind, "test");
  assert.match(items[0].key, /^test:\d+$/);
  assert.equal(items[0].ttl, 600);
  assert.equal(items[0].endpoint, endpoint());
  assert.deepEqual(await outbox(db, now), []);
  for (let i = 2; i <= 10; i++) assert.equal(await ask(), true);
  await assert.rejects(ask(), /too many test notifications today/);
});

test("unsubscribe deletes; report 410 deletes; report 201 sets last_ok_at", async () => {
  const db = await freshDb();
  await subscribe(db, A, { ep: endpoint(1) });
  await subscribe(db, A, { ep: endpoint(2) });
  const unsub = async (ep) => (await db.query("select pytodo_push_unsubscribe($1) as ok", [ep])).rows[0].ok;
  assert.equal(await unsub(endpoint(1)), true);
  assert.equal(await unsub(endpoint(1)), false);
  const report = (status) => db.query("select pytodo_push_report($1, $2)", [endpoint(2), status]);
  await report(201);
  let { rows } = await db.query("select last_status, last_ok_at is not null as ok from todo_push_subscriptions");
  assert.deepEqual(rows, [{ last_status: 201, ok: true }]);
  await report(500);
  ({ rows } = await db.query("select last_status, last_ok_at is not null as ok from todo_push_subscriptions"));
  assert.deepEqual(rows, [{ last_status: 500, ok: true }], "a failure keeps the device");
  await report(410);
  assert.equal(await count(db), 0);
});

test("devices not refreshed for 60 days are dropped", async () => {
  const db = await freshDb();
  await subscribe(db, A);
  await outbox(db, new Date(Date.now() + 59 * 86400000).toISOString());
  assert.equal(await count(db), 1);
  await outbox(db, new Date(Date.now() + 61 * 86400000).toISOString());
  assert.equal(await count(db), 0);
});

test("a device that keeps receiving pushes stays, even if PyTodo isn't opened there", async () => {
  const db = await freshDb();
  await subscribe(db, A, { ep: endpoint(1) });
  await subscribe(db, A, { ep: endpoint(2) });
  await db.exec("update todo_push_subscriptions set updated_at = now() - interval '61 days'");
  await db.query("select pytodo_push_report($1, 201)", [endpoint(1)]);
  await outbox(db, new Date().toISOString());
  const { rows } = await db.query("select endpoint from todo_push_subscriptions");
  assert.deepEqual(rows, [{ endpoint: endpoint(1) }]);
});

test("the public key can't read subscriptions or call the outbox", async () => {
  const db = await freshDb();
  await db.exec("set role anon");
  await subscribe(db, A); // allowed: the app does this
  await assert.rejects(db.query("select * from todo_push_subscriptions"), /permission denied/);
  await assert.rejects(db.query("select pytodo_push_outbox()"), /permission denied/);
  await assert.rejects(db.query("select pytodo_push_report($1, 410)", [endpoint()]), /permission denied/);
  await db.exec("reset role");
  assert.equal(await count(db), 1);
});
