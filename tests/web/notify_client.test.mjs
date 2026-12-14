// Tests for js/notify.js's own reminder timer when push is on or off: the page waits for the
// push and only shows what the push didn't bring. Run: node --test tests/web/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { fakeCaches, fakeStorage, loadScripts } from "./harness.mjs";

const KEY = "due:u1:2026-12-12:17:00";
const SCHEDULE = JSON.stringify([
  { key: KEY, kind: "due", title: "Due at 17:00", body: "[1] Report", due: "2026-12-12T17:00:00", lead_min: 15 },
]);

function page({ pushActive }) {
  const shown = [];
  const reg = {
    showNotification: async (title, options) => {
      shown.push({ title, tag: options.tag });
    },
  };
  const storage = fakeStorage({
    py_todo_notifications: "on",
    ...(pushActive
      ? { py_todo_pairing_code: "ABCD2345", py_todo_push: JSON.stringify({ state: "active", endpoint: "https://fcm.googleapis.com/fcm/send/x" }) }
      : {}),
  });
  const p = loadScripts(["js/notify-store.js", "js/notify.js", "js/push.js"], {
    localStorage: storage,
    caches: fakeCaches(),
    Notification: { permission: "granted" },
    PushManager: function PushManager() {},
    isSecureContext: true,
    navigator: { serviceWorker: { getRegistration: async () => reg, ready: Promise.resolve(reg) } },
    pyodide: { runPythonAsync: async () => SCHEDULE },
    document: { addEventListener: () => {} },
    location: { href: "https://pytodo.netlify.app/" },
    PUSH_PUBLIC_KEY: "BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8",
  });
  const at = (h, m) => p.run(`Date.now = () => new Date(2026, 11, 12, ${h}, ${m}).getTime()`);
  return { ...p, shown, at };
}

test("without push the reminder shows right away", async () => {
  const p = page({ pushActive: false });
  assert.equal(p.run("pushState()"), "no-key");
  p.at(16, 45);
  await p.run("checkReminders()");
  assert.deepEqual(p.shown, [{ title: "Due in 15 min", tag: KEY }]);
});

test("page waits for the push", async () => {
  const p = page({ pushActive: true });
  assert.equal(p.run("pushState()"), "active");
  p.at(16, 45);
  await p.run("checkReminders()");
  assert.deepEqual(p.shown, [], "the push is due now: give it a few minutes");
  p.at(16, 48);
  await p.run("checkReminders()");
  assert.deepEqual(p.shown, [{ title: "Due in 12 min", tag: KEY }], "no push came: show it here");

  const q = page({ pushActive: true });
  q.at(16, 45);
  await q.run("checkReminders()");
  await q.run(`markReminderShown("${KEY}")`); // the service worker showed the push
  q.at(16, 48);
  await q.run("checkReminders()");
  assert.deepEqual(q.shown, [], "the push brought it: not again");
});

test("what the page shows is recorded", async () => {
  const p = page({ pushActive: false });
  p.at(16, 45);
  await p.run("checkReminders()");
  assert.equal(await p.run(`wasReminderShown("${KEY}")`), true);
});
