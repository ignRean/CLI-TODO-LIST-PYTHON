// Runs the web client's classic scripts (js/*.js, sw.js) in a node:vm context, with fakes for
// the browser APIs they touch, so their logic can be tested without a browser.
// Used by tests/web/*.test.mjs (run: node --test tests/web/*.test.mjs).
import vm from "node:vm";
import { readFileSync } from "node:fs";

const ROOT = new URL("../../", import.meta.url);

const read = (path) => readFileSync(new URL(path.split("?")[0], ROOT), "utf8");

/** Objects made inside the vm have their own prototypes; compare them as plain JSON. */
export const plain = (value) => JSON.parse(JSON.stringify(value));

/**
 * Loads `files` (paths from the repo root) into one context whose globals are `globals` plus
 * the basics every script expects. window and self both point at the context itself.
 * importScripts() loads more files into the same context, like a service worker's.
 */
export function loadScripts(files, globals = {}) {
  const ctx = vm.createContext({
    console,
    setTimeout,
    clearTimeout,
    setInterval: () => 0, // scripts start timers at load; tests call the functions themselves
    clearInterval: () => {},
    URL,
    Request,
    Response,
    Headers,
    AbortController,
    TextEncoder,
    TextDecoder,
    atob,
    btoa,
    ...globals,
  });
  ctx.window = ctx;
  ctx.self = ctx;
  ctx.importScripts = (...paths) => {
    for (const p of paths) vm.runInContext(read(p), ctx, { filename: p });
  };
  for (const file of files) vm.runInContext(read(file), ctx, { filename: file });
  return { ctx, run: (code) => vm.runInContext(code, ctx) };
}

/** Cache Storage with the methods the scripts use; `stores` shows what's inside. */
export function fakeCaches() {
  const stores = new Map();
  const key = (req) => (typeof req === "string" ? req : req.url);
  function open(name) {
    if (!stores.has(name)) stores.set(name, new Map());
    const m = stores.get(name);
    return {
      match: async (req) => (m.has(key(req)) ? new Response(m.get(key(req))) : undefined),
      put: async (req, res) => {
        m.set(key(req), await res.text());
      },
      delete: async (req) => m.delete(key(req)),
      keys: async () => [...m.keys()].map((url) => new Request(url)),
      add: async () => {},
    };
  }
  return {
    stores,
    open: async (name) => open(name),
    keys: async () => [...stores.keys()],
    delete: async (name) => stores.delete(name),
    match: async () => undefined,
  };
}

/** localStorage */
export function fakeStorage(initial = {}) {
  const m = new Map(Object.entries(initial));
  return {
    getItem: (k) => (m.has(String(k)) ? m.get(String(k)) : null),
    setItem: (k, v) => m.set(String(k), String(v)),
    removeItem: (k) => m.delete(String(k)),
    clear: () => m.clear(),
  };
}

/** Fires a service worker event at the listeners a script registered; resolves when its waitUntil work is done. */
export async function dispatch(listeners, type, event = {}) {
  const pending = [];
  const fn = listeners[type];
  if (!fn) throw new Error(`no ${type} listener`);
  fn({ ...event, waitUntil: (p) => pending.push(p), respondWith: (p) => pending.push(p) });
  await Promise.all(pending);
}
