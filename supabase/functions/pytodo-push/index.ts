// PyTodo push notifications: Supabase Edge Function (Deno). See README.md in this folder.
//
// POST from pg_cron every minute, with the x-pytodo-cron-secret header -> sends what
// pytodo_push_outbox() returns as Web Push messages (handler.mjs). Anything else: 404.
import { createPushHandler } from "./handler.mjs";

const SUPABASE_URL = (Deno.env.get("SUPABASE_URL") ?? "").replace(/\/+$/, "");
const SERVICE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "";
const APP_URL = Deno.env.get("PYTODO_APP_URL") || "https://pytodo.netlify.app";

async function rpc(fn: string, params: Record<string, unknown>): Promise<unknown> {
  const headers: Record<string, string> = { apikey: SERVICE_KEY, "Content-Type": "application/json" };
  if (SERVICE_KEY.startsWith("eyJ")) headers.Authorization = `Bearer ${SERVICE_KEY}`; // legacy JWT key
  const res = await fetch(`${SUPABASE_URL}/rest/v1/rpc/${fn}`, {
    method: "POST",
    headers,
    body: JSON.stringify(params),
  });
  if (!res.ok) throw new Error(`${fn}: HTTP ${res.status} ${await res.text()}`);
  const text = await res.text(); // empty for functions that return nothing
  return text ? JSON.parse(text) : null;
}

Deno.serve(
  createPushHandler({
    rpc: SUPABASE_URL && SERVICE_KEY ? rpc : null,
    fetch: (url: string, init: RequestInit) => fetch(url, init),
    vapid: {
      publicKey: Deno.env.get("PYTODO_VAPID_PUBLIC_KEY") ?? "",
      privateKey: Deno.env.get("PYTODO_VAPID_PRIVATE_KEY") ?? "",
      subject: Deno.env.get("PYTODO_VAPID_SUBJECT") || APP_URL,
    },
    appUrl: APP_URL,
  }),
);
