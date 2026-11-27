// Tests for the reminder email builder: node --test supabase/functions/pytodo-email/email.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { buildEmail, escapeHtml, oneLine } from "./email.mjs";

const links = { appUrl: "https://pytodo.netlify.app", unsubscribeUrl: "https://pytodo.netlify.app/?unsubscribe=abc" };

test("confirmation email carries the code and the verify command", () => {
  const msg = buildEmail({ kind: "verify", to: "me@example.com", code: "042731" }, links);
  assert.equal(msg.subject, "Your PyTodo code: 042731");
  assert.match(msg.text, /config email verify 042731/);
  assert.match(msg.text, /Stop these emails: https:\/\/pytodo\.netlify\.app\/\?unsubscribe=abc/);
});

test("bad confirmation codes and unknown kinds produce no email", () => {
  assert.equal(buildEmail({ kind: "verify", to: "me@example.com", code: "12" }, links), null);
  assert.equal(buildEmail({ kind: "spam", to: "me@example.com" }, links), null);
  assert.equal(buildEmail({ kind: "due", to: "not-an-address" }, links), null);
});

test("deadline reminder names the task, its parent and the time left", () => {
  const msg = buildEmail({ kind: "due", to: "a@b.co", title: "Draft", parent: "Launch", due_time: "17:00", minutes_left: 14 }, links);
  assert.equal(msg.subject, "Due in 14 min: Draft (part of Launch)");
  assert.match(msg.text, /due at 17:00, in 14 minutes/);
});

test("task titles can't break the subject line or inject HTML", () => {
  const msg = buildEmail({ kind: "due", to: "a@b.co", title: "x\r\nBcc: evil@example.com <script>", due_time: "09:00", minutes_left: 1 }, links);
  assert.ok(!/[\r\n]/.test(msg.subject));
  assert.ok(!msg.html.includes("<script>"));
  assert.match(msg.html, /&lt;script&gt;/);
  assert.match(msg.text, /in 1 minute\./);
});

test("end-of-day summary lists open tasks and counts the rest", () => {
  const msg = buildEmail({
    kind: "digest", to: "a@b.co", open_count: 3, minutes_to_midnight: 95,
    tasks: [{ title: "Report", due_time: "23:00" }, { title: "Gym", due_time: null }],
  }, links);
  assert.equal(msg.subject, "3 tasks still open, 1h 35m to midnight");
  assert.match(msg.text, /- Report \(due 23:00\)/);
  assert.match(msg.text, /- Gym\n/);
  assert.match(msg.text, /and 1 more/);
});

test("helpers", () => {
  assert.equal(escapeHtml(`<a href="x">'&'</a>`), "&lt;a href=&quot;x&quot;&gt;&#39;&amp;&#39;&lt;/a&gt;");
  assert.equal(oneLine("a\n\tb   c"), "a b c");
  assert.equal(oneLine("x".repeat(200), 10).length, 10);
});
