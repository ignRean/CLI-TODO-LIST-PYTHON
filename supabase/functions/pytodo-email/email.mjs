// Builds PyTodo's reminder emails from the items returned by the pytodo_email_outbox() SQL
// function. Plain JavaScript with no imports, so the Edge Function (Deno) and the tests
// (Node: node --test supabase/functions/pytodo-email/email.test.mjs) can both load it.

const HTML_ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => HTML_ESCAPES[c]);
}

// Subjects and names come from task titles: keep them on one line and reasonably short.
export function oneLine(value, max = 120) {
  const text = String(value ?? "").replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/\s+/g, " ").trim();
  return text.length > max ? text.slice(0, max - 1) + "…" : text;
}

function plural(n, word) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

function untilMidnight(minutes) {
  const m = Math.max(0, Number(minutes) || 0);
  const h = Math.floor(m / 60);
  return h ? `${h}h ${String(m % 60).padStart(2, "0")}m` : `${m}m`;
}

/**
 * One outbox item -> { to, subject, text, html }, or null for an unknown kind.
 * @param {object} item  {kind: "verify"|"due"|"digest", to, token, ...}
 * @param {{appUrl: string, unsubscribeUrl: string}} links
 */
export function buildEmail(item, { appUrl, unsubscribeUrl }) {
  if (!item || typeof item.to !== "string" || !item.to.includes("@")) return null;
  let subject;
  let lines;
  if (item.kind === "verify") {
    const code = String(item.code ?? "").replace(/\D/g, "").slice(0, 6);
    if (code.length !== 6) return null;
    subject = `Your PyTodo code: ${code}`;
    lines = [
      `Your confirmation code is ${code}.`,
      "",
      "In PyTodo, run:",
      `  config email verify ${code}`,
      "",
      "It works for 30 minutes. If you didn't ask for this, you can ignore this email:",
      "nothing else is sent unless the code is entered.",
    ];
  } else if (item.kind === "due") {
    const title = oneLine(item.title);
    const what = item.parent ? `${title} (part of ${oneLine(item.parent, 60)})` : title;
    const minutes = Math.max(1, Number(item.minutes_left) || 15);
    subject = oneLine(`Due in ${minutes} min: ${what}`, 150);
    lines = [`"${what}" is due at ${oneLine(item.due_time, 5)}, in ${plural(minutes, "minute")}.`];
  } else if (item.kind === "digest") {
    const count = Math.max(0, Number(item.open_count) || 0);
    const tasks = Array.isArray(item.tasks) ? item.tasks : [];
    subject = `${plural(count, "task")} still open, ${untilMidnight(item.minutes_to_midnight)} to midnight`;
    lines = [`You still have ${plural(count, "open task")} today. At midnight they move to history.`, ""];
    for (const t of tasks) {
      lines.push(`  - ${oneLine(t && t.title)}${t && t.due_time ? ` (due ${oneLine(t.due_time, 5)})` : ""}`);
    }
    if (count > tasks.length) lines.push(`  … and ${count - tasks.length} more`);
  } else {
    return null;
  }

  const text = [...lines, "", "--", `PyTodo: ${appUrl}`, `Stop these emails: ${unsubscribeUrl}`].join("\n");
  const htmlLines = lines.map((l) => (l ? escapeHtml(l) : "")).join("<br>\n");
  const html =
    `<div style="font-family:ui-monospace,Consolas,monospace;font-size:14px;line-height:1.5">${htmlLines}</div>\n` +
    `<p style="font-family:system-ui,sans-serif;color:#777;font-size:12px;margin-top:24px">` +
    `<a href="${escapeHtml(appUrl)}">Open PyTodo</a> · <a href="${escapeHtml(unsubscribeUrl)}">Stop these emails</a></p>`;
  return { to: item.to, subject: oneLine(subject, 150), text, html };
}
