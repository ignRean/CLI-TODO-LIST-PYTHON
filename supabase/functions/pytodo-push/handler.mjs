// Request handling for the pytodo-push Edge Function (index.ts wires it to Deno.serve).
// The database (rpc) and the network (fetch) are passed in, so tests can replace both.
//
// POST from pg_cron every minute, with the x-pytodo-cron-secret header (the secret lives only
// in the database's Vault; pytodo_cron_secret_ok() checks it) -> asks pytodo_push_outbox()
// what's due, sends each item as a Web Push message, and reports every answer to
// pytodo_push_report() (404 / 410: the browser dropped the subscription, so it's deleted).
// Answers {"sent", "failed", "gone"}. Nothing is retried: the outbox already logged each
// reminder as sent, so a failure skips it instead of repeating it every minute.
import { buildPushMessage } from "./message.mjs";
import { buildPushRequest } from "./webpush.mjs";

const PARALLEL = 6;
const SEND_TIMEOUT_MS = 10000; // a push service that hangs mustn't hold up everyone else's reminders
// Browsers' push services. Anything else in the table didn't come from a browser: never contacted.
// (The same list is checked in pytodo_push_subscribe.)
const PUSH_SERVICE = /^https:\/\/(fcm\.googleapis\.com|android\.googleapis\.com|([a-z0-9-]+\.)*push\.services\.mozilla\.com|web\.push\.apple\.com|[a-z0-9-]+\.notify\.windows\.com)\//;

/**
 * @param {{
 *   rpc: ((fn: string, params: object) => Promise<unknown>) | null,
 *   fetch: (url: string, init: object) => Promise<Response>,
 *   vapid: {publicKey: string, privateKey: string, subject: string},
 *   appUrl: string,
 *   sendTimeoutMs?: number,
 * }} deps
 * @returns {(req: Request) => Promise<Response>}
 */
export function createPushHandler({ rpc, fetch, vapid, appUrl, sendTimeoutMs = SEND_TIMEOUT_MS }) {
  async function sendOne(item, counts) {
    const msg = buildPushMessage(item, { appUrl });
    if (!msg || typeof item.endpoint !== "string") return;
    if (!PUSH_SERVICE.test(item.endpoint)) {
      counts.failed++;
      return;
    }
    let status = 0; // 0 = no answer from the push service
    try {
      const req = await buildPushRequest(
        { endpoint: item.endpoint, p256dh: item.p256dh, auth: item.auth },
        JSON.stringify(msg.payload),
        { ttl: msg.ttl, urgency: msg.urgency, vapid },
      );
      const res = await fetch(req.url, {
        method: "POST",
        headers: req.headers,
        body: req.body,
        signal: AbortSignal.timeout(sendTimeoutMs),
      });
      status = res.status;
      if (!res.ok && status !== 404 && status !== 410) {
        // The endpoint itself isn't logged: it works like a password for that device.
        console.error(`[pytodo-push] push service answered ${status}: ${(await res.text().catch(() => "")).slice(0, 200)}`);
      }
    } catch (err) {
      console.error("[pytodo-push] send failed:", err instanceof Error ? err.message : err);
    }
    if (status >= 200 && status < 300) counts.sent++;
    else if (status === 404 || status === 410) counts.gone++;
    else counts.failed++;
    await rpc("pytodo_push_report", { p_endpoint: item.endpoint, p_status: status }).catch((err) =>
      console.error("[pytodo-push] report failed:", err instanceof Error ? err.message : err),
    );
  }

  return async function handle(req) {
    if (req.method !== "POST") return new Response("Not found", { status: 404 });
    if (!rpc) return new Response("Not configured", { status: 500 });
    const secret = req.headers.get("x-pytodo-cron-secret") ?? "";
    const allowed =
      secret.length >= 32 && (await rpc("pytodo_cron_secret_ok", { p_secret: secret }).catch(() => false)) === true;
    if (!allowed) return new Response("Unauthorized", { status: 401 });
    if (!vapid || !vapid.publicKey || !vapid.privateKey) {
      return new Response("Not configured: set PYTODO_VAPID_PUBLIC_KEY and PYTODO_VAPID_PRIVATE_KEY (see README.md)", {
        status: 500,
      });
    }

    let outbox;
    try {
      outbox = await rpc("pytodo_push_outbox", {});
    } catch (err) {
      console.error("[pytodo-push] outbox failed:", err instanceof Error ? err.message : err);
      return new Response("Outbox failed", { status: 500 });
    }

    const counts = { sent: 0, failed: 0, gone: 0 };
    const items = Array.isArray(outbox) ? outbox : [];
    for (let i = 0; i < items.length; i += PARALLEL) {
      await Promise.all(items.slice(i, i + PARALLEL).map((item) => sendOne(item, counts)));
    }
    return Response.json(counts);
  };
}
