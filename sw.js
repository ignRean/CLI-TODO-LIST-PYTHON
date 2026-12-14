// Bump this on every release so returning users get the new files.
const CACHE_NAME = "pytodo-v2.9.0";

// Compute dynamic base path for subdirectory / GitHub Pages compatibility
const BASE_PATH = self.location.pathname.replace(/\/sw\.js$/, "/");

// Web client files (keep in sync with the <link>/<script> tags in index.html)
const APP_STYLES = ["base", "boot", "mobile-bar", "effects"].map((n) => `css/${n}.css`);
const APP_SCRIPTS = [
  "config", "themes", "state", "effects", "terminal", "audio", "bridge",
  "prompt", "background", "notify-store", "notify", "push", "modes", "input", "mobile-bar", "boot"
].map((n) => `js/${n}.js`);

// Which reminders this device already showed (wasReminderShown / markReminderShown), shared
// with the page. In a try, so a missing file can't stop the service worker from installing:
// pushes then still show, just without the check for a reminder the page showed already.
try {
  importScripts("js/notify-store.js");
} catch (e) {
  console.warn("[SW] js/notify-store.js not loaded:", e);
}
const KEEP_CACHES = [CACHE_NAME, typeof SHOWN_CACHE === "string" ? SHOWN_CACHE : "pytodo-shown"];

// Tier 1: Core application shell (< 400 KB total).
// The Python sources aren't listed one by one: py_bundle.js contains all of them, and
// js/boot.js falls back to it when the separate .py files can't be fetched (offline).
const CORE_SHELL = [
  BASE_PATH,
  BASE_PATH + "index.html",
  ...APP_STYLES.map((p) => BASE_PATH + p),
  ...APP_SCRIPTS.map((p) => BASE_PATH + p),
  BASE_PATH + "py_bundle.js",
  BASE_PATH + "favicon.ico",
  BASE_PATH + "icon-192.png",
  BASE_PATH + "icon-512.png",
  BASE_PATH + "favicon.svg",
  BASE_PATH + "apple-touch-icon.png",
  BASE_PATH + "icon-maskable-192.png",
  BASE_PATH + "icon-maskable-512.png",
  BASE_PATH + "badge-96.png",
  BASE_PATH + "manifest.json",
  BASE_PATH + "guide.pdf",
  "https://cdn.jsdelivr.net/npm/@xterm/xterm@5.5.0/css/xterm.css",
  "https://cdn.jsdelivr.net/npm/@xterm/xterm@5.5.0/lib/xterm.js",
  "https://cdn.jsdelivr.net/npm/@xterm/addon-fit@0.10.0/lib/addon-fit.js",
  "https://cdn.jsdelivr.net/pyodide/v0.26.2/full/pyodide.js",
  "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.119.0/dist/umd/supabase.min.js"
];

// Tier 2: Heavy WebAssembly binaries (streamed resiliently in background)
const DEFERRED_BINARIES = [
  "https://cdn.jsdelivr.net/pyodide/v0.26.2/full/pyodide.asm.wasm",
  "https://cdn.jsdelivr.net/pyodide/v0.26.2/full/pyodide.asm.js",
  "https://cdn.jsdelivr.net/pyodide/v0.26.2/full/python_stdlib.zip"
];

// Helper: Network fetch with configurable timeout (prevents 2G socket hangs)
function timeoutFetch(request, timeoutMs = 1800) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  return fetch(request, { signal: controller.signal }).finally(() => clearTimeout(timer));
}

// Resilient installation: Non-atomic caching with Promise.allSettled
self.addEventListener("install", (event) => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE_NAME).then(async (cache) => {
      // 1. Pre-cache critical core shell
      await Promise.allSettled(
        CORE_SHELL.map((url) =>
          cache.add(url).catch((err) => console.warn("[SW] Core asset cache skip:", url, err))
        )
      );

      // 2. Pre-cache heavy binaries within the install lifecycle to ensure offline capability
      await Promise.allSettled(
        DEFERRED_BINARIES.map((url) =>
          cache.add(url).catch((err) => console.warn("[SW] Heavy binary cache skip:", url, err))
        )
      );
    })
  );
});

// Purge obsolete cache buckets during activation (the record of shown reminders stays)
self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => {
      return Promise.all(
        keys.map((key) => {
          if (!KEEP_CACHES.includes(key)) return caches.delete(key);
        })
      );
    }).then(() => self.clients.claim())
  );
});

// Strategic fetch handling:
// 1. Supabase API: Pass-through (never cache live DB transactions)
// 2. App code: Network-First with 1.8s timeout, instant fallback to cache
// 3. Static CDNs & Binaries: Cache-First for instant 0ms offline execution
self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);

  // 1. Supabase API pass-through
  if (url.origin.includes("supabase.co")) {
    return;
  }

  // 2. Application code: Network-First with fast timeout fallback
  const isAppCode =
    url.origin === self.location.origin &&
    (url.pathname === BASE_PATH ||
     url.pathname === "/" ||
     url.pathname.endsWith(".html") ||
     url.pathname.endsWith(".js") ||
     url.pathname.endsWith(".py") ||
     url.pathname.endsWith(".css"));

  if (isAppCode) {
    event.respondWith(
      timeoutFetch(event.request, 1800)
        .then((response) => {
          if (response && response.status === 200) {
            const resClone = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(event.request, resClone));
          }
          return response;
        })
        .catch(() => caches.match(event.request, { ignoreSearch: true }))
    );
    return;
  }

  // 3. Heavy static CDN assets: Cache-First
  event.respondWith(
    caches.match(event.request, { ignoreSearch: true }).then((cached) => {
      return (
        cached ||
        fetch(event.request)
          .then((response) => {
            if (response && response.status === 200) {
              const resClone = response.clone();
              caches.open(CACHE_NAME).then((cache) => cache.put(event.request, resClone));
            }
            return response;
          })
          .catch(() => cached || new Response("Offline resource unavailable", { status: 503 }))
      );
    })
  );
});

// A push from the server (supabase/functions/pytodo-push): a reminder for this device, also
// when PyTodo is closed. Every push shows a notification (browsers take push away from sites
// whose pushes show nothing). If the page already showed this reminder itself, the push
// replaces it (same tag) without sound or vibration, so it only buzzes once.
self.addEventListener("push", (event) => {
  event.waitUntil(
    (async () => {
      let data = {};
      try {
        data = (event.data && event.data.json()) || {};
      } catch (e) {}
      const tag = String(data.tag || "pytodo");
      const already = typeof wasReminderShown === "function" ? await wasReminderShown(tag) : false;
      await self.registration.showNotification(String(data.title || "PyTodo"), {
        body: String(data.body || ""),
        tag,
        icon: "icon-192.png",
        badge: "badge-96.png",
        renotify: false,
        silent: already,
        data: { url: String(data.url || BASE_PATH) },
      });
      if (typeof markReminderShown === "function") await markReminderShown(tag);
    })()
  );
});

// Tapping a reminder notification (js/notify.js or a push) brings PyTodo to the front, or opens it
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      for (const client of windows) {
        if (client.url.startsWith(self.location.origin + BASE_PATH) && "focus" in client) {
          return client.focus();
        }
      }
      if (self.clients.openWindow) return self.clients.openWindow(BASE_PATH);
      return undefined;
    })
  );
});
