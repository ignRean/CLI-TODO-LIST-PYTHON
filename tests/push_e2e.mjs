// End-to-end check of push notifications with a real browser and a real push service.
// Manual, not in CI: needs Google Chrome, an internet connection and the test-only package
//   npm install --no-save --no-package-lock --prefix . playwright-core@1.57.0
// Run from the repo root: node tests/push_e2e.mjs   (add --headed to watch)
//
// It serves this folder on http://localhost:8766 with js/config.js rewritten to a throwaway
// push key, fakes the Supabase RPC calls (recording them), opens PyTodo in a temporary Chrome
// profile with notifications allowed, turns notifications on, sends real pushes to the
// subscription the browser made (through Google's push service) and checks the service worker
// shows them. Nothing touches the real Supabase project.
import http from "node:http";
import { mkdtempSync, readFileSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import { buildPushRequest, generateVapidKeys } from "../supabase/functions/pytodo-push/webpush.mjs";

const ROOT = fileURLToPath(new URL("../", import.meta.url));
const PORT = 8766;
const ORIGIN = `http://localhost:${PORT}`;
const HEADED = process.argv.includes("--headed");
const TAG = "due:e2e:2026-12-12:17:00";

const vapid = { ...(await generateVapidKeys()), subject: "https://pytodo.netlify.app" };
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".png": "image/png", ".svg": "image/svg+xml", ".ico": "image/x-icon", ".py": "text/plain" };

const server = http.createServer((req, res) => {
  const path = decodeURIComponent(new URL(req.url, ORIGIN).pathname);
  const file = normalize(join(ROOT, path === "/" ? "index.html" : path));
  if (!file.startsWith(normalize(ROOT)) || !statSync(file, { throwIfNoEntry: false })?.isFile()) {
    res.writeHead(404).end();
    return;
  }
  let body = readFileSync(file);
  if (path === "/js/config.js") {
    body = body.toString().replace(/const PUSH_PUBLIC_KEY = ".*";/, `const PUSH_PUBLIC_KEY = "${vapid.publicKey}";`);
  }
  res.writeHead(200, { "Content-Type": TYPES[extname(file)] || "application/octet-stream", "Cache-Control": "no-store" });
  res.end(body);
});
await new Promise((resolve) => server.listen(PORT, resolve));

const results = [];
function check(name, ok, detail = "") {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  (${detail})` : ""}`);
}

const profile = mkdtempSync(join(tmpdir(), "pytodo-e2e-"));
const rpcCalls = [];
let context;
try {
  context = await chromium.launchPersistentContext(profile, {
    channel: "chrome",
    headless: !HEADED,
    ignoreDefaultArgs: ["--disable-background-networking"], // push needs the browser's push service connection
  });
  await context.grantPermissions(["notifications"], { origin: ORIGIN });
  const cors = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "POST, GET, OPTIONS" };
  await context.route("**/rest/v1/rpc/**", async (route) => {
    const req = route.request();
    if (req.method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors });
    const fn = new URL(req.url()).pathname.split("/").pop();
    rpcCalls.push([fn, req.postDataJSON()]);
    const body = fn === "pytodo_fetch_todos" ? "[]" : fn.startsWith("pytodo_push_") && fn !== "pytodo_push_subscribe" ? "true" : "null";
    return route.fulfill({ status: 200, headers: { ...cors, "Content-Type": "application/json" }, body });
  });
  await context.addInitScript(() => {
    if (!localStorage.getItem("py_todo_pairing_code") && !sessionStorage.getItem("e2e-unlinked")) {
      localStorage.setItem("py_todo_pairing_code", "E2ETEST2");
    }
  });

  const page = context.pages()[0] || (await context.newPage());
  await page.goto(ORIGIN, { waitUntil: "load" });
  await page.waitForFunction(() => document.querySelector(".xterm-rows")?.textContent.includes("todo>"), null, { timeout: 120000 });
  const screen = () => page.evaluate(() => document.querySelector(".xterm-rows").textContent);
  async function command(text, expect) {
    await page.locator(".xterm-helper-textarea").focus();
    await page.keyboard.type(text);
    await page.keyboard.press("Enter");
    await page.waitForFunction((e) => document.querySelector(".xterm-rows").textContent.includes(e), expect, { timeout: 30000 }).catch(() => {});
    return screen();
  }

  // 1. Turning notifications on signs this device up
  const onText = await command("config notifications on", "notifications test");
  check("'config notifications on' says push works with PyTodo closed", onText.includes("arrive even with PyTodo closed"));
  const sub = rpcCalls.find(([fn]) => fn === "pytodo_push_subscribe")?.[1];
  check("device registered with the server", !!sub && /^https:\/\//.test(sub.p_endpoint) && !!sub.p_p256dh && !!sub.p_auth && sub.p_code === "E2ETEST2",
    sub ? new URL(sub.p_endpoint).host : "no pytodo_push_subscribe call");

  if (sub) {
    const send = async () => {
      const req = await buildPushRequest({ endpoint: sub.p_endpoint, p256dh: sub.p_p256dh, auth: sub.p_auth },
        JSON.stringify({ title: "Due in 15 min", body: "E2E task", tag: TAG, url: `${ORIGIN}/`, kind: "due" }),
        { ttl: 300, urgency: "high", vapid });
      return (await fetch(req.url, { method: "POST", headers: req.headers, body: req.body })).status;
    };
    const shown = () => page.evaluate(async (tag) =>
      (await (await navigator.serviceWorker.ready).getNotifications({ tag })).map((n) => ({ title: n.title, body: n.body, silent: n.silent })), TAG);
    const waitShown = async (test) => {
      for (let i = 0; i < 40; i++) {
        const list = await shown();
        if (test(list)) return list;
        await page.waitForTimeout(500);
      }
      return shown();
    };

    // 2. A real push through the push service, shown by the service worker
    const status = await send();
    check("push service accepted the push", status >= 200 && status < 300, `HTTP ${status}`);
    const first = await waitShown((l) => l.length > 0);
    check("service worker showed it", first.length === 1 && first[0].title === "Due in 15 min" && first[0].body === "E2E task" && first[0].silent === false,
      JSON.stringify(first));

    // 3. The same reminder again: shown silently (replaces the first, no second buzz)
    await send();
    const second = await waitShown((l) => l.length === 1 && l[0].silent === true);
    check("a repeat of the same reminder is silent", second.length === 1 && second[0].silent === true, JSON.stringify(second));
  }

  // 4. Test notification goes through the server
  const testText = await command("config notifications test", "within a minute");
  check("'config notifications test' asks the server", rpcCalls.some(([fn]) => fn === "pytodo_push_test") && testText.includes("within a minute"));

  // 5. Off: signed out on the server and in the browser
  await command("config notifications off", "Notifications off");
  const unsub = rpcCalls.find(([fn]) => fn === "pytodo_push_unsubscribe")?.[1];
  const left = await page.evaluate(async () => !!(await (await navigator.serviceWorker.ready).pushManager.getSubscription()));
  check("'config notifications off' signs the device out", !!unsub && unsub.p_endpoint === sub?.p_endpoint && !left);
} catch (err) {
  check("ran without errors", false, err.message);
} finally {
  await context?.close().catch(() => {});
  server.close();
  rmSync(profile, { recursive: true, force: true });
}

const failed = results.filter((ok) => !ok).length;
console.log(failed ? `\n${failed} check(s) failed` : "\nAll checks passed");
process.exit(failed ? 1 : 0);
