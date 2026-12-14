// ============================================================================
// PyTodo web client: js/notify.js
// Browser notifications ('config notifications on'): 15 minutes before each deadline and at
// 23:00 / 23:45 while tasks are still open. The plan comes from Python (get_reminder_schedule)
// and is checked every 30 seconds. They're shown through the service worker, so they appear
// while PyTodo is open in a background tab or minimised window (and on Android, where pages
// can't use `new Notification`). With a pairing key, js/push.js also signs the device up for
// push, so the server sends the same reminders when PyTodo is closed; this timer then waits a
// few minutes for each push and only shows what didn't arrive (js/notify-store.js records
// what was shown, so nothing buzzes twice).
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

const NOTIFY_KEY = "py_todo_notifications";   // "on" / "off": the user's choice
const NOTIFIED_KEY = "py_todo_notified";       // { reminder key: time shown } so each shows once
const NOTIFY_LATE_MS = 10 * 60 * 1000;         // skip reminders more than 10 min late (laptop asleep)
const PUSH_GRACE_MS = 3 * 60 * 1000;           // with push on, how long to wait for the server's push

function notificationsSupported() {
  return typeof window.Notification !== "undefined";
}

// "on", "off", "blocked" (denied in the browser) or "unsupported"
function notificationState() {
  if (!notificationsSupported()) return "unsupported";
  if (Notification.permission === "denied") return "blocked";
  let saved = "off";
  try {
    saved = window.localStorage.getItem(NOTIFY_KEY) === "on" ? "on" : "off";
  } catch (e) {}
  return saved === "on" && Notification.permission === "granted" ? "on" : "off";
}

// Asks for permission when needed. Resolves to "on", "off", "blocked", "unsupported" or
// "default" (the permission prompt was dismissed).
async function setNotificationsEnabled(on) {
  if (!on) {
    try { window.localStorage.setItem(NOTIFY_KEY, "off"); } catch (e) {}
    if (typeof unregisterPush === "function") await unregisterPush();
    return "off";
  }
  if (!notificationsSupported()) return "unsupported";
  let permission = Notification.permission;
  if (permission === "default") {
    try {
      permission = await Notification.requestPermission();
    } catch (e) {
      permission = Notification.permission;
    }
  }
  if (permission === "granted") {
    try { window.localStorage.setItem(NOTIFY_KEY, "on"); } catch (e) {}
    if (typeof refreshPush === "function") await refreshPush();
    checkReminders();
    return "on";
  }
  return permission === "denied" ? "blocked" : "default";
}

async function showNotification(title, body, tag) {
  const options = { body, tag, icon: "icon-192.png", badge: "badge-96.png", data: { url: window.location.href } };
  try {
    const reg = navigator.serviceWorker && (await navigator.serviceWorker.getRegistration());
    if (reg && reg.showNotification) {
      await reg.showNotification(title, options);
      return true;
    }
  } catch (e) {}
  try {
    new Notification(title, options); // desktop browsers without a service worker
    return true;
  } catch (e) {
    return false;
  }
}

// "sent" (shown here), "queued" (the server sends one within a minute), "limit", "failed",
// or the notification state when they're not on
async function testNotification() {
  const state = notificationState();
  if (state !== "on") return state;
  if (typeof pushState === "function" && pushState() === "active") {
    const result = await sendTestPush();
    if (result === "queued" || result === "limit") return result;
  }
  return (await showNotification("PyTodo", "Notifications are working. You'll hear from me before deadlines.", "pytodo-test"))
    ? "sent"
    : "failed";
}

function loadNotified() {
  try {
    const map = JSON.parse(window.localStorage.getItem(NOTIFIED_KEY) || "{}");
    return map && typeof map === "object" ? map : {};
  } catch (e) {
    return {};
  }
}

function saveNotified(map) {
  const cutoff = Date.now() - 2 * 86400000; // keep two days
  for (const key of Object.keys(map)) {
    if (!(map[key] > cutoff)) delete map[key];
  }
  try { window.localStorage.setItem(NOTIFIED_KEY, JSON.stringify(map)); } catch (e) {}
}

// "2026-11-27T17:00:00" as local time, in milliseconds
function parseLocalDateTime(text) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(String(text || ""));
  return m ? new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]).getTime() : NaN;
}

let reminderCheckRunning = false;

async function checkReminders() {
  if (reminderCheckRunning || !pyodide || notificationState() !== "on") return;
  reminderCheckRunning = true;
  try {
    const events = JSON.parse(await pyodide.runPythonAsync("get_reminder_schedule()"));
    const now = Date.now();
    const shown = loadNotified();
    // With push on, the server sends these too: give its push a head start
    const grace = typeof pushState === "function" && pushState() === "active" ? PUSH_GRACE_MS : 0;
    let changed = false;
    for (const ev of events) {
      if (shown[ev.key]) continue;
      const due = parseLocalDateTime(ev.due);
      if (isNaN(due)) continue;
      const at = due - (Number(ev.lead_min) || 15) * 60000 + grace;
      if (now < at) continue;
      shown[ev.key] = now;
      changed = true;
      if (now >= due || now - at > NOTIFY_LATE_MS) continue; // missed (asleep): don't show it late
      if (typeof wasReminderShown === "function" && (await wasReminderShown(ev.key))) continue; // the push brought it
      const minutes = Math.max(1, Math.round((due - now) / 60000));
      const title = ev.kind === "due" ? `Due in ${minutes} min` : ev.title;
      if ((await showNotification(title, ev.body, ev.key)) && typeof markReminderShown === "function") {
        await markReminderShown(ev.key);
      }
    }
    if (changed) saveNotified(shown);
  } catch (e) {
    console.warn("[Notify] reminder check failed:", e);
  } finally {
    reminderCheckRunning = false;
  }
}

// Background tabs still run this (browsers slow timers to about once a minute)
setInterval(checkReminders, 30000);
document.addEventListener("visibilitychange", checkReminders);
