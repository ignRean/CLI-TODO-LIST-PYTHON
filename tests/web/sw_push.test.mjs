// Tests for the service worker's push handling (sw.js). Run: node --test tests/web/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { dispatch, fakeCaches, loadScripts, plain } from "./harness.mjs";

function loadServiceWorker() {
  const listeners = {};
  const shown = [];
  const caches = fakeCaches();
  const sw = loadScripts(["sw.js"], {
    caches,
    fetch: async () => new Response(""),
    location: { pathname: "/sw.js", origin: "https://pytodo.test", href: "https://pytodo.test/sw.js" },
    addEventListener: (type, fn) => {
      listeners[type] = fn;
    },
    skipWaiting: () => {},
    clients: { claim: async () => {}, matchAll: async () => [], openWindow: async () => null },
    registration: {
      showNotification: async (title, options) => {
        shown.push({ title, options });
      },
    },
  });
  return { ...sw, listeners, shown, caches };
}

const pushEvent = (payload) => ({ data: { json: () => payload } });

const DUE = {
  title: "Due in 15 min",
  body: "Report",
  tag: "due:u1:2026-12-12:17:00",
  url: "https://pytodo.netlify.app/",
  kind: "due",
};

test("push shows the notification from the payload", async () => {
  const sw = loadServiceWorker();
  await dispatch(sw.listeners, "push", pushEvent(DUE));
  assert.deepEqual(plain(sw.shown), [
    {
      title: "Due in 15 min",
      options: {
        body: "Report",
        tag: "due:u1:2026-12-12:17:00",
        icon: "icon-192.png",
        badge: "badge-96.png",
        renotify: false,
        silent: false,
        data: { url: "https://pytodo.netlify.app/" },
      },
    },
  ]);
  assert.equal(await sw.run(`wasReminderShown("${DUE.tag}")`), true, "recorded for the page");
});

test("duplicate push is silent", async () => {
  const sw = loadServiceWorker();
  await sw.run(`markReminderShown("${DUE.tag}")`); // the page showed it already
  await dispatch(sw.listeners, "push", pushEvent(DUE));
  assert.equal(sw.shown.length, 1, "still shown: every push shows a notification");
  assert.equal(sw.shown[0].options.silent, true);
  assert.equal(sw.shown[0].options.tag, DUE.tag, "same tag, so it replaces the page's one");
});

test("unreadable payload still shows a notification", async () => {
  const sw = loadServiceWorker();
  await dispatch(sw.listeners, "push", {
    data: {
      json: () => {
        throw new SyntaxError("not JSON");
      },
    },
  });
  await dispatch(sw.listeners, "push", { data: null });
  assert.deepEqual(
    sw.shown.map((n) => n.title),
    ["PyTodo", "PyTodo"],
  );
});

test("activation keeps the shown record", async () => {
  const sw = loadServiceWorker();
  const current = sw.run("CACHE_NAME");
  for (const name of ["pytodo-v1-old", current, "pytodo-shown"]) await sw.caches.open(name);
  await dispatch(sw.listeners, "activate");
  assert.deepEqual([...sw.caches.stores.keys()].sort(), [current, "pytodo-shown"].sort());
});
