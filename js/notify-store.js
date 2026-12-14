// ============================================================================
// PyTodo web client: js/notify-store.js
// Which reminders this device has already shown, shared by the page (js/notify.js) and the
// service worker (sw.js loads this file with importScripts). A reminder can reach a device
// twice: from the page's own timer while PyTodo is open, and as a push from the server
// (supabase/functions/pytodo-push). Both record it here under its tag, so it buzzes once.
// Kept in Cache Storage, which the page and the service worker can both use: one entry per
// tag, holding the time it was shown. Entries older than two days are dropped.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

const SHOWN_CACHE = "pytodo-shown";
const SHOWN_KEEP_MS = 2 * 86400000;

// Cache Storage keys must be URLs. This host never resolves: nothing is ever fetched from it.
function shownReminderUrl(tag) {
  return "https://pytodo.invalid/shown/" + encodeURIComponent(String(tag));
}

async function wasReminderShown(tag) {
  try {
    if (typeof caches === "undefined") return false;
    const cache = await caches.open(SHOWN_CACHE);
    return Boolean(await cache.match(shownReminderUrl(tag)));
  } catch (e) {
    return false;
  }
}

async function markReminderShown(tag) {
  try {
    if (typeof caches === "undefined") return;
    const cache = await caches.open(SHOWN_CACHE);
    const now = Date.now();
    await cache.put(shownReminderUrl(tag), new Response(String(now)));
    for (const req of await cache.keys()) {
      const res = await cache.match(req);
      const at = res ? Number(await res.text()) : 0;
      if (!(at > now - SHOWN_KEEP_MS)) await cache.delete(req);
    }
  } catch (e) {}
}
