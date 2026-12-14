// Tests for message.mjs: the notification text for each pytodo_push_outbox() item.
// Run: node --test supabase/functions/pytodo-push/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { buildPushMessage } from "./message.mjs";

const app = { appUrl: "https://pytodo.netlify.app" };

test("deadline reminder", () => {
  const m = buildPushMessage(
    { kind: "due", key: "due:u1:2026-12-12:17:00", title: "Report", parent: null, due_time: "17:00", minutes_left: 15, ttl: 900 },
    app,
  );
  assert.deepEqual(m, {
    payload: { title: "Due in 15 min", body: "Report", tag: "due:u1:2026-12-12:17:00", url: "https://pytodo.netlify.app/", kind: "due" },
    ttl: 900,
    urgency: "high",
  });
});

test("subtask names its task", () => {
  const m = buildPushMessage(
    { kind: "due", key: "due:s1:2026-12-12:14:00", title: "Draft", parent: "Launch v2", due_time: "14:00", minutes_left: 12, ttl: 720 },
    { appUrl: "https://pytodo.netlify.app/" },
  );
  assert.equal(m.payload.title, "Due in 12 min");
  assert.equal(m.payload.body, "Draft (in Launch v2)");
  assert.equal(m.payload.url, "https://pytodo.netlify.app/");
});

test("never says 'Due in 0 min'", () => {
  const m = buildPushMessage({ kind: "due", key: "due:u1:2026-12-12:17:00", title: "Report", minutes_left: 0, ttl: 60 }, app);
  assert.equal(m.payload.title, "Due in 1 min");
});

test("midnight warnings", () => {
  const hour = buildPushMessage(
    { kind: "midnight", key: "midnight:2026-12-12:60", lead_min: 60, open_count: 5, tasks: ["A", "B", "C", "D"], ttl: 3600 },
    app,
  );
  assert.equal(hour.payload.title, "1 hour to midnight");
  assert.equal(hour.payload.body, "5 open tasks move to history at midnight: A, B, C, D and 1 more");
  assert.equal(hour.payload.tag, "midnight:2026-12-12:60");
  assert.equal(hour.urgency, "high");
  const quarter = buildPushMessage(
    { kind: "midnight", key: "midnight:2026-12-12:15", lead_min: 15, open_count: 1, tasks: ["A"], ttl: 900 },
    app,
  );
  assert.equal(quarter.payload.title, "15 minutes to midnight");
  assert.equal(quarter.payload.body, "1 open task moves to history at midnight: A");
});

test("test push", () => {
  const m = buildPushMessage({ kind: "test", key: "test:1765540000", ttl: 600 }, app);
  assert.deepEqual(m, {
    payload: {
      title: "PyTodo",
      body: "Push works: this came from the server, so reminders arrive even with PyTodo closed.",
      tag: "test:1765540000",
      url: "https://pytodo.netlify.app/",
      kind: "test",
    },
    ttl: 600,
    urgency: "normal",
  });
});

test("long and messy titles", () => {
  const messy = "ab\u0000\n" + "é😀".repeat(200); // cut lands mid-emoji if sliced by UTF-16 units
  const due = buildPushMessage({ kind: "due", key: "due:u1:2026-12-12:17:00", title: messy, minutes_left: 15, ttl: 900 }, app);
  assert.doesNotMatch(due.payload.body, /[\u0000-\u001f\u007f]/);
  assert.ok(due.payload.body.startsWith("ab é😀"));
  assert.ok(Array.from(due.payload.body).length <= 120);
  assert.ok(due.payload.body.endsWith("…"));
  assert.ok(due.payload.body.isWellFormed(), "no emoji cut in half");
  const night = buildPushMessage(
    { kind: "midnight", key: "midnight:2026-12-12:60", lead_min: 60, open_count: 9, tasks: [messy, messy, messy, messy], ttl: 3600 },
    app,
  );
  assert.ok(night.payload.body.isWellFormed());
  assert.ok(new TextEncoder().encode(JSON.stringify(night.payload)).length <= 3993);
});

test("ttl is kept between 60 and 86400, 600 when missing", () => {
  const ttl = (value) => buildPushMessage({ kind: "test", key: "test:1", ttl: value }, app).ttl;
  assert.equal(ttl(30), 60);
  assert.equal(ttl(999999), 86400);
  assert.equal(ttl(undefined), 600);
  assert.equal(ttl("oops"), 600);
});

test("unknown kind gives null", () => {
  assert.equal(buildPushMessage({ kind: "spam", key: "x", ttl: 60 }, app), null);
  assert.equal(buildPushMessage(null, app), null);
});
