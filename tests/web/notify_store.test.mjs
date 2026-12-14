// Tests for js/notify-store.js: the record of reminders already shown on this device, shared
// by the page and the service worker. Run: node --test tests/web/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { fakeCaches, loadScripts } from "./harness.mjs";

test("remembers a shown tag", async () => {
  const caches = fakeCaches();
  const { run } = loadScripts(["js/notify-store.js"], { caches });
  assert.equal(await run('wasReminderShown("due:u1:2026-12-12:17:00")'), false);
  await run('markReminderShown("due:u1:2026-12-12:17:00")');
  assert.equal(await run('wasReminderShown("due:u1:2026-12-12:17:00")'), true);
  assert.equal(await run('wasReminderShown("due:u2:2026-12-12:17:00")'), false);
  assert.deepEqual([...caches.stores.keys()], ["pytodo-shown"]);
});

test("forgets after two days", async () => {
  const { run } = loadScripts(["js/notify-store.js"], { caches: fakeCaches() });
  run("Date.now = () => 1000000000000");
  await run('markReminderShown("midnight:2026-12-10:60")');
  run(`Date.now = () => ${1000000000000 + 2 * 86400000 + 1}`);
  await run('markReminderShown("midnight:2026-12-12:60")');
  assert.equal(await run('wasReminderShown("midnight:2026-12-10:60")'), false);
  assert.equal(await run('wasReminderShown("midnight:2026-12-12:60")'), true);
});

test("no caches: quietly false", async () => {
  const { run } = loadScripts(["js/notify-store.js"], {});
  assert.equal(await run('wasReminderShown("x")'), false);
  assert.equal(await run('markReminderShown("x")'), undefined);
});
