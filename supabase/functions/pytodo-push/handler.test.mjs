// Tests for handler.mjs: the pytodo-push Edge Function's request handling, with the database
// (rpc) and the push services (fetch) replaced by fakes.
// Run: node --test supabase/functions/pytodo-push/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { createPushHandler } from "./handler.mjs";
import { generateVapidKeys } from "./webpush.mjs";
import { SUBSCRIBER, decryptPush } from "./testing.mjs";

const SECRET = "s".repeat(40);
const APP_URL = "https://pytodo.netlify.app";
const vapid = { ...(await generateVapidKeys()), subject: APP_URL };
const E1 = "https://fcm.googleapis.com/fcm/send/device-1";
const E2 = "https://updates.push.services.mozilla.com/wpush/v2/device-2";
const E3 = "https://web.push.apple.com/device-3";
const keys = { p256dh: SUBSCRIBER.p256dh, auth: SUBSCRIBER.auth };

const DUE = { endpoint: E1, ...keys, kind: "due", key: "due:u1:2026-12-12:17:00", title: "Report", parent: null, due_time: "17:00", minutes_left: 15, ttl: 900 };
const MIDNIGHT = { endpoint: E2, ...keys, kind: "midnight", key: "midnight:2026-12-12:60", lead_min: 60, open_count: 1, tasks: ["Gym"], ttl: 3600 };
const TEST = { endpoint: E3, ...keys, kind: "test", key: "test:1765540000", ttl: 600 };

function fakeRpc(outbox) {
  const calls = [];
  async function rpc(fn, params) {
    calls.push([fn, params]);
    if (fn === "pytodo_cron_secret_ok") return params.p_secret === SECRET;
    if (fn === "pytodo_push_outbox") {
      if (outbox instanceof Error) throw outbox;
      return outbox;
    }
    if (fn === "pytodo_push_report") return null;
    throw new Error(`unexpected rpc ${fn}`);
  }
  return { rpc, calls };
}

function fakeFetch(statusByEndpoint) {
  const requests = [];
  async function fetch(url, init) {
    requests.push({ url, ...init });
    const status = statusByEndpoint[url];
    if (status instanceof Error) throw status;
    if (status === "hang") {
      return new Promise((_, reject) => init.signal?.addEventListener("abort", () => reject(new Error("timed out"))));
    }
    return new Response(status === 201 ? null : "push service says no", { status });
  }
  return { fetch, requests };
}

function post(secret = SECRET) {
  return new Request("https://abc.supabase.co/functions/v1/pytodo-push", {
    method: "POST",
    headers: secret ? { "x-pytodo-cron-secret": secret } : {},
    body: "{}",
  });
}

function handler({ outbox = [], statuses = {}, keysOverride, sendTimeoutMs } = {}) {
  const db = fakeRpc(outbox);
  const net = fakeFetch(statuses);
  const handle = createPushHandler({ rpc: db.rpc, fetch: net.fetch, vapid: keysOverride ?? vapid, appUrl: APP_URL, sendTimeoutMs });
  return { handle, db, net };
}

test("only POST", async () => {
  const { handle } = handler();
  const res = await handle(new Request("https://abc.supabase.co/functions/v1/pytodo-push"));
  assert.equal(res.status, 404);
});

test("needs the cron secret", async () => {
  const none = handler();
  assert.equal((await none.handle(post(""))).status, 401);
  const short = handler();
  assert.equal((await short.handle(post("s".repeat(10)))).status, 401);
  assert.deepEqual(short.db.calls, [], "a short secret is refused without asking the database");
  const wrong = handler();
  assert.equal((await wrong.handle(post("w".repeat(40)))).status, 401);
  assert.deepEqual(wrong.net.requests, []);
});

test("not configured without VAPID keys or database access", async () => {
  const noKeys = handler({ outbox: [DUE], keysOverride: { publicKey: "", privateKey: "", subject: APP_URL } });
  const res = await noKeys.handle(post());
  assert.equal(res.status, 500);
  assert.match(await res.text(), /Not configured/);
  assert.deepEqual(noKeys.net.requests, []);
  const noDb = createPushHandler({ rpc: null, fetch: fakeFetch({}).fetch, vapid, appUrl: APP_URL });
  assert.equal((await noDb(post())).status, 500);
});

test("sends each item and reports each result", async () => {
  const { handle, db, net } = handler({ outbox: [DUE, MIDNIGHT, TEST], statuses: { [E1]: 201, [E2]: 410, [E3]: 500 } });
  const res = await handle(post());
  assert.equal(res.status, 200);
  assert.deepEqual(await res.json(), { sent: 1, gone: 1, failed: 1 });

  const byUrl = Object.fromEntries(net.requests.map((r) => [r.url, r]));
  assert.deepEqual(Object.keys(byUrl).sort(), [E1, E2, E3].sort());
  for (const r of net.requests) {
    assert.equal(r.method, "POST");
    assert.equal(r.headers["Content-Encoding"], "aes128gcm");
    assert.match(r.headers.Authorization, /^vapid t=[\w-]+\.[\w-]+\.[\w-]+, k=[\w-]+$/);
  }
  assert.deepEqual([byUrl[E1].headers.TTL, byUrl[E2].headers.TTL, byUrl[E3].headers.TTL], ["900", "3600", "600"]);
  assert.deepEqual([byUrl[E1].headers.Urgency, byUrl[E3].headers.Urgency], ["high", "normal"]);

  const { plaintext } = await decryptPush(byUrl[E1].body);
  assert.deepEqual(JSON.parse(plaintext), {
    title: "Due in 15 min", body: "Report", tag: "due:u1:2026-12-12:17:00", url: "https://pytodo.netlify.app/", kind: "due",
  });

  const reports = db.calls.filter(([fn]) => fn === "pytodo_push_report").map(([, p]) => [p.p_endpoint, p.p_status]);
  assert.deepEqual(reports.sort(), [[E1, 201], [E2, 410], [E3, 500]].sort());
});

test("unknown kind is skipped", async () => {
  const { handle, net } = handler({ outbox: [{ ...DUE, kind: "spam" }], statuses: { [E1]: 201 } });
  const res = await handle(post());
  assert.deepEqual(await res.json(), { sent: 0, gone: 0, failed: 0 });
  assert.deepEqual(net.requests, []);
});

test("a fetch that throws counts as failed", async () => {
  const { handle, db } = handler({ outbox: [DUE], statuses: { [E1]: new Error("network down") } });
  const res = await handle(post());
  assert.equal(res.status, 200);
  assert.deepEqual(await res.json(), { sent: 0, gone: 0, failed: 1 });
  const reports = db.calls.filter(([fn]) => fn === "pytodo_push_report").map(([, p]) => [p.p_endpoint, p.p_status]);
  assert.deepEqual(reports, [[E1, 0]], "status 0: no answer from the push service");
});

test("a push service that never answers is given up on, and the rest still go out", async () => {
  const many = [1, 2, 3, 4, 5, 6, 7].map((n) => ({ ...DUE, endpoint: `${E1}-${n}` }));
  const statuses = Object.fromEntries(many.map((m) => [m.endpoint, 201]));
  statuses[`${E1}-1`] = "hang";
  const { handle, net } = handler({ outbox: many, statuses, sendTimeoutMs: 50 });
  // AbortSignal.timeout's timer doesn't keep Node running, and nothing else would while the fake
  // push service hangs: without this, Node may stop before the timeout fires (seen on Windows CI).
  const keepAlive = setInterval(() => {}, 1000);
  try {
    const res = await handle(post());
    assert.deepEqual(await res.json(), { sent: 6, gone: 0, failed: 1 });
    assert.equal(net.requests.length, 7);
  } finally {
    clearInterval(keepAlive);
  }
});

test("only known push services are contacted", async () => {
  const { handle, net } = handler({ outbox: [{ ...DUE, endpoint: "https://example.com/push/abcdefghijk" }], statuses: {} });
  const res = await handle(post());
  assert.deepEqual(await res.json(), { sent: 0, gone: 0, failed: 1 });
  assert.deepEqual(net.requests, []);
});

test("an outbox error answers 500", async () => {
  const { handle, net } = handler({ outbox: new Error("database paused") });
  assert.equal((await handle(post())).status, 500);
  assert.deepEqual(net.requests, []);
});
