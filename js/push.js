// ============================================================================
// PyTodo web client: js/push.js
// Push notifications: with notifications on ('config notifications on') and a pairing key,
// this device signs up with the browser's push service and registers on the server
// (pytodo_push_subscribe), so reminders arrive even when PyTodo is closed: the pytodo-push
// Edge Function sends them (supabase/functions/pytodo-push). js/notify.js keeps its own timer
// as the fallback for when no push arrives.
// refreshPush() is the one entry point: it runs when notifications are switched on or off,
// when the pairing key changes (link / unlink), and once each time PyTodo starts, which also
// keeps the server's copy of the time zone current and re-registers a dropped subscription.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

const PUSH_RECORD_KEY = "py_todo_push";   // the last sign-up result: {state, endpoint, code}
const PUSH_READY_TIMEOUT_MS = 10000;

function pushSupported() {
  return (
    typeof navigator !== "undefined" &&
    !!navigator.serviceWorker &&
    typeof window.PushManager !== "undefined" &&
    typeof window.Notification !== "undefined" &&
    window.isSecureContext !== false
  );
}

function pushPairingCode() {
  try {
    return window.localStorage.getItem("py_todo_pairing_code") || "";
  } catch (e) {
    return "";
  }
}

function loadPushRecord() {
  try {
    const rec = JSON.parse(window.localStorage.getItem(PUSH_RECORD_KEY) || "null");
    return rec && typeof rec === "object" ? rec : {};
  } catch (e) {
    return {};
  }
}

function savePushRecord(rec) {
  try { window.localStorage.setItem(PUSH_RECORD_KEY, JSON.stringify(rec)); } catch (e) {}
}

// "active" (reminders arrive with PyTodo closed), "off" (notifications off), "no-key",
// "unsupported" (no push in this browser), "not-configured" (no PUSH_PUBLIC_KEY),
// "server-missing" (the server isn't set up for push) or "error" (sign-up failed; retried
// when PyTodo starts)
function pushState() {
  if (notificationState() !== "on") return "off";
  if (!PUSH_PUBLIC_KEY) return "not-configured";
  if (!pushSupported()) return "unsupported";
  if (!pushPairingCode()) return "no-key";
  const state = loadPushRecord().state;
  return state === "active" || state === "server-missing" ? state : "error";
}

function pushKeyBytes(text) {
  const s = String(text).replace(/-/g, "+").replace(/_/g, "/");
  const bin = atob(s + "===".slice((s.length + 3) % 4));
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}

function sameKey(buffer, bytes) {
  if (!buffer) return false;
  const a = new Uint8Array(buffer);
  return a.length === bytes.length && a.every((v, i) => v === bytes[i]);
}

function pushTimeZone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "";
  } catch (e) {
    return "";
  }
}

// navigator.serviceWorker.ready never settles without a service worker, so give up after a while
function pushRegistration() {
  let timer;
  const timeout = new Promise((resolve) => {
    timer = setTimeout(() => resolve(null), PUSH_READY_TIMEOUT_MS);
  });
  return Promise.race([navigator.serviceWorker.ready, timeout]).finally(() => clearTimeout(timer));
}

async function pushRpc(fn, params) {
  if (!window.supabaseClient) throw new Error("Supabase client not initialized");
  const { data, error } = await window.supabaseClient.rpc(fn, params);
  if (error) throw new Error(error.message || String(error));
  return data;
}

function pushFailure(err) {
  const msg = String((err && err.message) || err || "").toLowerCase();
  return msg.includes("could not find the function") || msg.includes("does not exist") || msg.includes("schema cache")
    ? "server-missing"
    : "error";
}

let pushRetryScheduled = false;

async function registerPushNow() {
  const code = pushPairingCode();
  try {
    const reg = await pushRegistration();
    if (!reg) {
      // Usually a first visit: the service worker is still installing. Try again once it's ready.
      if (!pushRetryScheduled) {
        pushRetryScheduled = true;
        navigator.serviceWorker.ready.then(() => {
          pushRetryScheduled = false;
          refreshPush().catch(() => {});
        });
      }
      throw new Error("service worker not ready yet");
    }
    if (!reg.pushManager) throw new Error("no push in this service worker");
    const key = pushKeyBytes(PUSH_PUBLIC_KEY);
    const rec = loadPushRecord();
    let sub = await reg.pushManager.getSubscription();
    if (sub && rec.code && rec.code !== code) {
      // Linked to another key: drop the old subscription, so the old key's reminders stop
      // even if the server can't be told right now (its pushes then bounce and get deleted).
      try { await pushRpc("pytodo_push_unsubscribe", { p_endpoint: sub.endpoint }); } catch (e) {}
      try { await sub.unsubscribe(); } catch (e) {}
      sub = null;
    }
    if (sub && !sameKey(sub.options && sub.options.applicationServerKey, key)) {
      try { await sub.unsubscribe(); } catch (e) {}  // made for an older server key
      sub = null;
    }
    if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    const json = sub.toJSON();
    savePushRecord({ state: rec.state || "error", endpoint: json.endpoint, code });
    await pushRpc("pytodo_push_subscribe", {
      p_code: code,
      p_endpoint: json.endpoint,
      p_p256dh: json.keys.p256dh,
      p_auth: json.keys.auth,
      p_tz: pushTimeZone(),
      p_utc_offset_min: -new Date().getTimezoneOffset(),
    });
    savePushRecord({ state: "active", endpoint: json.endpoint, code });
  } catch (err) {
    console.warn("[Push] sign-up failed:", err);
    const rec = loadPushRecord();
    savePushRecord({ state: pushFailure(err), endpoint: rec.endpoint || "", code: rec.code || "" });
  }
}

// The server forgets this device (best effort: offline it can't), then the browser drops the
// subscription, so the push service refuses anything still sent to it and the server deletes it.
async function unregisterPushNow() {
  let sub = null;
  try {
    const reg = await pushRegistration();
    sub = reg && reg.pushManager ? await reg.pushManager.getSubscription() : null;
  } catch (e) {}
  const endpoint = (sub && sub.endpoint) || loadPushRecord().endpoint || "";
  if (endpoint) {
    try {
      await pushRpc("pytodo_push_unsubscribe", { p_endpoint: endpoint });
    } catch (err) {
      console.warn("[Push] server sign-out failed:", err);
    }
  }
  if (sub) {
    try { await sub.unsubscribe(); } catch (e) {}
  }
  savePushRecord({ state: "off", endpoint: "" });
}

async function refreshPushNow() {
  const wanted = notificationState() === "on" && !!PUSH_PUBLIC_KEY && pushSupported() && !!pushPairingCode();
  if (wanted) {
    await registerPushNow();
  } else if (pushSupported()) {
    await unregisterPushNow();
  }
  return pushState();
}

// One sign-up or sign-out at a time (start-up, 'link' and 'config notifications' can overlap)
let pushQueue = Promise.resolve();

function queuePushWork(work) {
  const run = pushQueue.then(work, work);
  pushQueue = run.catch(() => {});
  return run;
}

function refreshPush() {
  return queuePushWork(refreshPushNow);
}

function unregisterPush() {
  return queuePushWork(unregisterPushNow);
}

// 'config notifications test' with push on: the server sends one (within a minute).
// "queued", "limit" (10 a day) or "failed" (then js/notify.js shows a local one instead).
async function sendTestPush() {
  const endpoint = loadPushRecord().endpoint;
  if (pushState() !== "active" || !endpoint) return "failed";
  try {
    const ok = await pushRpc("pytodo_push_test", { p_code: pushPairingCode(), p_endpoint: endpoint });
    if (ok === true) return "queued";
    refreshPush().catch(() => {});  // the server didn't know this device: sign up again
    return "failed";
  } catch (err) {
    return /too many/i.test(String(err && err.message)) ? "limit" : "failed";
  }
}
