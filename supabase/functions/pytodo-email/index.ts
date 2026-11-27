// PyTodo email reminders: Supabase Edge Function (Deno). See README.md in this folder.
//
// POST  (from pg_cron every minute, with the x-pytodo-cron-secret header)
//       -> asks pytodo_email_outbox() what's due and sends it through Resend.
// POST  ?unsubscribe=<token>  (one-click unsubscribe from mail apps, RFC 8058)
// GET   ?unsubscribe=<token>  -> redirects to the app, which asks you to confirm.
import { buildEmail } from "./email.mjs";

const SUPABASE_URL = (Deno.env.get("SUPABASE_URL") ?? "").replace(/\/+$/, "");
const SERVICE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "";
const RESEND_API_KEY = Deno.env.get("RESEND_API_KEY") ?? "";
const EMAIL_FROM = Deno.env.get("PYTODO_EMAIL_FROM") ?? ""; // e.g. "PyTodo <reminders@yourdomain.com>"
const CRON_SECRET = Deno.env.get("PYTODO_CRON_SECRET") ?? "";
const APP_URL = (Deno.env.get("PYTODO_APP_URL") ?? "https://pytodo.netlify.app").replace(/\/+$/, "");
const FUNCTION_URL = `${SUPABASE_URL}/functions/v1/pytodo-email`;
const TOKEN_RE = /^[0-9a-f]{64}$/;

async function rpc(fn: string, params: Record<string, unknown>): Promise<unknown> {
  const headers: Record<string, string> = { apikey: SERVICE_KEY, "Content-Type": "application/json" };
  if (SERVICE_KEY.startsWith("eyJ")) headers.Authorization = `Bearer ${SERVICE_KEY}`; // legacy JWT key
  const res = await fetch(`${SUPABASE_URL}/rest/v1/rpc/${fn}`, {
    method: "POST",
    headers,
    body: JSON.stringify(params),
  });
  if (!res.ok) throw new Error(`${fn}: HTTP ${res.status} ${await res.text()}`);
  return await res.json();
}

function sameSecret(given: string, expected: string): boolean {
  const a = new TextEncoder().encode(given);
  const b = new TextEncoder().encode(expected);
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) diff |= (a[i] ?? 0) ^ (b[i] ?? 0);
  return diff === 0 && expected.length > 0;
}

async function sendEmail(msg: { to: string; subject: string; text: string; html: string }, oneClickUrl: string) {
  const res = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: { Authorization: `Bearer ${RESEND_API_KEY}`, "Content-Type": "application/json" },
    body: JSON.stringify({
      from: EMAIL_FROM,
      to: [msg.to],
      subject: msg.subject,
      text: msg.text,
      html: msg.html,
      headers: {
        "List-Unsubscribe": `<${oneClickUrl}>`,
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
      },
    }),
  });
  if (!res.ok) throw new Error(`Resend: HTTP ${res.status} ${await res.text()}`);
}

Deno.serve(async (req: Request) => {
  const url = new URL(req.url);
  const token = url.searchParams.get("unsubscribe");

  if (token !== null) {
    if (!TOKEN_RE.test(token)) return new Response("Invalid link.", { status: 400 });
    if (req.method === "GET") {
      // Link scanners open links in emails, so a GET never unsubscribes by itself.
      return Response.redirect(`${APP_URL}/?unsubscribe=${token}`, 302);
    }
    if (req.method === "POST") {
      const ok = (await rpc("pytodo_email_unsubscribe", { p_token: token }).catch(() => false)) === true;
      return new Response(ok ? "Unsubscribed." : "Already unsubscribed.", { status: 200 });
    }
    return new Response("Method not allowed", { status: 405 });
  }

  if (req.method !== "POST") return new Response("Not found", { status: 404 });
  if (!sameSecret(req.headers.get("x-pytodo-cron-secret") ?? "", CRON_SECRET)) {
    return new Response("Unauthorized", { status: 401 });
  }
  if (!SUPABASE_URL || !SERVICE_KEY || !RESEND_API_KEY || !EMAIL_FROM) {
    return new Response("Not configured: set RESEND_API_KEY and PYTODO_EMAIL_FROM (see README.md)", { status: 500 });
  }

  const outbox = await rpc("pytodo_email_outbox", {});
  let sent = 0;
  let failed = 0;
  for (const item of Array.isArray(outbox) ? outbox : []) {
    const token = String((item as { token?: string }).token ?? "");
    const msg = buildEmail(item, {
      appUrl: APP_URL,
      unsubscribeUrl: `${APP_URL}/?unsubscribe=${encodeURIComponent(token)}`,
    });
    if (!msg) continue;
    try {
      await sendEmail(msg, `${FUNCTION_URL}?unsubscribe=${encodeURIComponent(token)}`);
      sent++;
    } catch (err) {
      failed++;
      console.error("[pytodo-email] send failed:", err);
    }
  }
  return Response.json({ sent, failed });
});
