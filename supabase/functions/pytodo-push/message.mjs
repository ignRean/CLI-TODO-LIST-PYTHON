// Builds the notification for each item returned by the pytodo_push_outbox() SQL function.
// The texts match the ones the web app shows by itself (js/notify.js and
// get_reminder_schedule() in pytodo/commands/reminders.py), and the tag is the same reminder
// key, so the service worker can tell when the page already showed one.
// Plain JavaScript with no imports, like webpush.mjs.

// One line of display text: no control characters, at most `max` characters (an emoji is
// never cut in half). Same idea as oneLine() in ../pytodo-email/email.mjs; functions are
// deployed separately, so each keeps its own copy.
function oneLine(value, max = 120) {
  const text = String(value ?? "").replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/\s+/g, " ").trim();
  const chars = Array.from(text);
  return chars.length > max ? chars.slice(0, max - 1).join("") + "…" : text;
}

function clampTtl(value) {
  const n = Math.floor(Number(value));
  return Number.isFinite(n) && n > 0 ? Math.min(86400, Math.max(60, n)) : 600;
}

/**
 * One outbox item -> { payload: {title, body, tag, url, kind}, ttl, urgency }, or null for an
 * unknown kind. The payload is the JSON the service worker reads (sw.js, "push").
 * @param {object} item  {kind: "due"|"midnight"|"test", key, ttl, ...}
 * @param {{appUrl: string}} options
 */
export function buildPushMessage(item, { appUrl }) {
  if (!item || typeof item !== "object") return null;
  let title;
  let body;
  let urgency = "high";
  if (item.kind === "due") {
    title = `Due in ${Math.max(1, Math.round(Number(item.minutes_left) || 0))} min`;
    body = oneLine(item.title);
    if (item.parent) body = oneLine(`${body} (in ${oneLine(item.parent, 60)})`);
  } else if (item.kind === "midnight") {
    const count = Math.max(0, Math.round(Number(item.open_count) || 0));
    const tasks = (Array.isArray(item.tasks) ? item.tasks : []).slice(0, 4).map((t) => oneLine(t));
    let names = tasks.join(", ");
    if (count > tasks.length) names += ` and ${count - tasks.length} more`;
    title = Number(item.lead_min) === 60 ? "1 hour to midnight" : "15 minutes to midnight";
    body = `${count} open task${count === 1 ? " moves" : "s move"} to history at midnight: ${names}`;
  } else if (item.kind === "test") {
    title = "PyTodo";
    body = "Push works: this came from the server, so reminders arrive even with PyTodo closed.";
    urgency = "normal";
  } else {
    return null;
  }
  return {
    payload: {
      title,
      body,
      tag: String(item.key ?? ""),
      url: `${String(appUrl ?? "").replace(/\/+$/, "")}/`,
      kind: item.kind,
    },
    ttl: clampTtl(item.ttl),
    urgency,
  };
}
