// Tests for js/push.js: signing this device up for push and out again.
// Run: node --test tests/web/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { fakeCaches, fakeStorage, loadScripts, plain } from "./harness.mjs";

const SERVER_KEY = "BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8";
const OLD_KEY = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4";
const P256DH = "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM";
const AUTH = "tBHItJI5svbpez7KI4CCXg";
const ENDPOINT = "https://fcm.googleapis.com/fcm/send/device-1";
const bytesOf = (b64url) => [...Buffer.from(b64url, "base64url")];

// A browser with a service worker, a push manager and a Supabase client, all recording calls
function browser({ notifications = "on", code = "ABCD2345", serverKey = SERVER_KEY, push = true, existingKey = null, rpc = {}, ready, extra = {} } = {}) {
  const calls = { subscribe: [], unsubscribe: 0, rpc: [] };
  let current = null;
  const makeSub = (keyBytes) => ({
    endpoint: ENDPOINT,
    options: { applicationServerKey: new Uint8Array(keyBytes).buffer },
    toJSON: () => ({ endpoint: ENDPOINT, keys: { p256dh: P256DH, auth: AUTH } }),
    unsubscribe: async () => {
      calls.unsubscribe++;
      current = null;
      return true;
    },
  });
  if (existingKey) current = makeSub(bytesOf(existingKey));
  const pushManager = {
    getSubscription: async () => current,
    subscribe: async (opts) => {
      calls.subscribe.push({ userVisibleOnly: opts.userVisibleOnly, key: [...new Uint8Array(opts.applicationServerKey)] });
      current = makeSub([...new Uint8Array(opts.applicationServerKey)]);
      return current;
    },
  };
  const reg = { pushManager, showNotification: async () => {} };
  const storage = fakeStorage({
    py_todo_notifications: notifications,
    ...(code ? { py_todo_pairing_code: code } : {}),
  });
  const globals = {
    localStorage: storage,
    caches: fakeCaches(),
    Notification: { permission: "granted", requestPermission: async () => "granted" },
    isSecureContext: true,
    navigator: { serviceWorker: { ready: ready ? ready.then(() => reg) : Promise.resolve(reg), getRegistration: async () => reg } },
    supabaseClient: {
      rpc: async (fn, params) => {
        calls.rpc.push([fn, plain(params)]);
        const reply = rpc[fn];
        if (reply instanceof Error) throw reply;
        return reply ?? { data: null, error: null };
      },
    },
    Intl: { DateTimeFormat: () => ({ resolvedOptions: () => ({ timeZone: "Asia/Kolkata" }) }) },
    document: { addEventListener: () => {}, visibilityState: "visible" },
    location: { href: "https://pytodo.netlify.app/" },
    pyodide: null, // js/state.js declares it; not loaded here
    PUSH_PUBLIC_KEY: serverKey,
    ...extra,
  };
  if (push) globals.PushManager = function PushManager() {};
  const page = loadScripts(["js/notify-store.js", "js/notify.js", "js/push.js"], globals);
  page.run("Date.prototype.getTimezoneOffset = () => -330");
  return { ...page, calls, storage, sub: () => current };
}

test("state: off, not-configured, unsupported, no-key, active", async () => {
  assert.equal(browser({ notifications: "off" }).run("pushState()"), "off");
  assert.equal(browser({ serverKey: "" }).run("pushState()"), "not-configured");
  assert.equal(browser({ push: false }).run("pushState()"), "unsupported");
  assert.equal(browser({ code: null }).run("pushState()"), "no-key");
  const b = browser();
  assert.equal(await b.run("refreshPush()"), "active");
  assert.equal(b.run("pushState()"), "active");
});

test("on with a key subscribes and registers", async () => {
  const b = browser();
  assert.equal(await b.run("refreshPush()"), "active");
  assert.deepEqual(b.calls.subscribe, [{ userVisibleOnly: true, key: bytesOf(SERVER_KEY) }]);
  assert.deepEqual(b.calls.rpc, [[
    "pytodo_push_subscribe",
    { p_code: "ABCD2345", p_endpoint: ENDPOINT, p_p256dh: P256DH, p_auth: AUTH, p_tz: "Asia/Kolkata", p_utc_offset_min: 330 },
  ]]);
  await b.run("refreshPush()"); // every start: same subscription, registered again (keeps the time zone current)
  assert.equal(b.calls.subscribe.length, 1);
  assert.equal(b.calls.rpc.length, 2);
});

test("a subscription for an old key is replaced", async () => {
  const b = browser({ existingKey: OLD_KEY });
  assert.equal(await b.run("refreshPush()"), "active");
  assert.equal(b.calls.unsubscribe, 1);
  assert.deepEqual(b.calls.subscribe.map((s) => s.key), [bytesOf(SERVER_KEY)]);
});

test("server without the migration: server-missing", async () => {
  const b = browser({
    rpc: { pytodo_push_subscribe: { data: null, error: { message: "Could not find the function public.pytodo_push_subscribe(p_auth, p_code) in the schema cache" } } },
  });
  assert.equal(await b.run("refreshPush()"), "server-missing");
  const offline = browser({ rpc: { pytodo_push_subscribe: new TypeError("Failed to fetch") } });
  assert.equal(await offline.run("refreshPush()"), "error");
});

test("unlink unregisters", async () => {
  const b = browser();
  await b.run("refreshPush()");
  b.storage.removeItem("py_todo_pairing_code");
  assert.equal(await b.run("refreshPush()"), "no-key");
  assert.deepEqual(b.calls.rpc.at(-1), ["pytodo_push_unsubscribe", { p_endpoint: ENDPOINT }]);
  assert.equal(b.calls.unsubscribe, 1);
  assert.equal(b.sub(), null);
});

test("switching keys while offline still stops the old key's pushes", async () => {
  const b = browser();
  await b.run("refreshPush()");
  b.storage.setItem("py_todo_pairing_code", "WXYZ6789");
  b.run(`supabaseClient.rpc = async (fn, params) => { throw new TypeError("Failed to fetch"); }`);
  assert.equal(await b.run("refreshPush()"), "error");
  assert.equal(b.calls.unsubscribe, 1, "the old subscription is dropped, so the old key's pushes bounce");
  assert.equal(b.calls.subscribe.length, 2, "and a fresh one is made for the new key");
});

test("a service worker that is still installing: signs up once it's ready", async () => {
  let release;
  const ready = new Promise((r) => { release = r; });
  // the first 10 s wait runs out at once here; later ones never do (the worker is ready by then)
  let first = true;
  const setTimeout = (fn) => {
    if (first) queueMicrotask(fn);
    first = false;
    return 0;
  };
  const b = browser({ ready, extra: { setTimeout } });
  assert.equal(await b.run("refreshPush()"), "error");
  release();
  for (let i = 0; i < 20 && b.run("pushState()") !== "active"; i++) await new Promise((r) => setImmediate(r));
  assert.equal(b.run("pushState()"), "active");
  assert.equal(b.calls.rpc.filter(([fn]) => fn === "pytodo_push_subscribe").length, 1);
});

test("off unregisters even if the server call fails", async () => {
  const b = browser({ rpc: { pytodo_push_unsubscribe: new TypeError("Failed to fetch") } });
  await b.run("refreshPush()");
  assert.equal(await b.run("setNotificationsEnabled(false)"), "off");
  assert.equal(b.calls.rpc.at(-1)[0], "pytodo_push_unsubscribe");
  assert.equal(b.calls.unsubscribe, 1, "the browser drops the subscription anyway, so no more pushes");
  assert.equal(b.run("pushState()"), "off");
});

test("turning notifications on signs up for push", async () => {
  const b = browser({ notifications: "off" });
  assert.equal(await b.run("setNotificationsEnabled(true)"), "on");
  assert.equal(b.run("pushState()"), "active");
  assert.equal(b.calls.rpc[0][0], "pytodo_push_subscribe");
});

test("test push: queued, limit", async () => {
  const b = browser({ rpc: { pytodo_push_test: { data: true, error: null } } });
  await b.run("refreshPush()");
  assert.equal(await b.run("testNotification()"), "queued");
  assert.deepEqual(b.calls.rpc.at(-1), ["pytodo_push_test", { p_code: "ABCD2345", p_endpoint: ENDPOINT }]);
  const limited = browser({ rpc: { pytodo_push_test: { data: null, error: { message: "too many test notifications today" } } } });
  await limited.run("refreshPush()");
  assert.equal(await limited.run("testNotification()"), "limit");
});
