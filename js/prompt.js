// ============================================================================
// PyTodo web client: js/prompt.js
// The status line above the prompt (countdown, progress, sync badge) and drawing the prompt.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// --- 6. Live Telemetry Prompt & Header Banner ---
function formatCountdown(sec) {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return `${String(h).padStart(2, "0")}h ${String(m).padStart(2, "0")}m ${String(s).padStart(2, "0")}s`;
}

function getSyncBadge() {
  if (!navigator.onLine || syncStatus === "OFFLINE") {
    return "\x1b[90m[○ OFFLINE]\x1b[0m";
  }
  if (syncStatus === "SYNCING") {
    return "\x1b[33m[◐ SYNCING]\x1b[0m";
  }
  return "\x1b[32m[● SYNCED]\x1b[0m";
}

function stripAnsi(str) {
  return (str || "").replace(/\x1b\[[0-9;]*[a-zA-Z]/g, "");
}

function getDisplayWidth(str) {
  const clean = stripAnsi(str);
  let w = 0;
  for (const ch of clean) {
    const code = ch.codePointAt(0);
    if (
      (code >= 0x1f300 && code <= 0x1f9ff) ||
      (code >= 0x2600 && code <= 0x27bf) ||
      (code >= 0x2e80 && code <= 0x9fff) ||
      (code >= 0xff01 && code <= 0xff60)
    ) {
      w += 2;
    } else {
      w += 1;
    }
  }
  return w;
}

function truncateAnsi(str, maxCols) {
  if (maxCols <= 0) return "";
  let cur = 0;
  let out = "";
  let esc = "";
  let inEsc = false;

  for (let i = 0; i < str.length; i++) {
    const c = str[i];
    if (c === "\x1b") {
      inEsc = true;
      esc = c;
      continue;
    }
    if (inEsc) {
      esc += c;
      if (/[a-zA-Z]/.test(c)) {
        inEsc = false;
        out += esc;
      }
      continue;
    }
    const code = c.codePointAt(0);
    const cw = ((code >= 0x1f300 && code <= 0x1f9ff) || (code >= 0x2600 && code <= 0x27bf)) ? 2 : 1;
    if (cur + cw > maxCols) break;
    out += c;
    cur += cw;
  }
  return out + "\x1b[0m";
}

function getPromptBanner() {
  const now = new Date();
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  const diffSec = Math.max(0, Math.floor((midnight - now) / 1000));
  const countdownStr = formatCountdown(diffSec);
  const miniCountdown = `${Math.floor(diffSec / 3600)}h${Math.floor((diffSec % 3600) / 60)}m`;
  const dateStr = now.toLocaleDateString("en-CA");
  const cols = term && term.cols ? term.cols : 80;
  const maxSafeWidth = Math.max(16, cols - 1);

  let taskProgress = "";
  let doneCount = 0;
  let totalCount = 0;
  try {
    const raw = window.localStorage.getItem("py_pwa_todos");
    if (raw) {
      const todos = JSON.parse(raw);
      if (Array.isArray(todos) && todos.length > 0) {
        totalCount = todos.length;
        doneCount = todos.filter((t) => t.done).length;
        taskProgress = ` | ${doneCount}/${totalCount} Done`;
      }
    }
  } catch (e) {}

  // Discipline streak flame indicator
  let streakBadge = "";
  let streakNum = 0;
  try {
    const rawStreak = window.localStorage.getItem("py_todo_streak");
    if (rawStreak) {
      const streakObj = JSON.parse(rawStreak);
      streakNum = parseInt(streakObj.current_streak, 10) || 0;
      // ❄ when today is protected with 'freeze'
      const frozen = Array.isArray(streakObj.frozen_dates) && streakObj.frozen_dates.includes(dateStr) ? "\x1b[36m❄" : "";
      if (streakNum > 0) {
        streakBadge = ` | \x1b[1;33m🔥${streakNum}${frozen}\x1b[90m`;
      }
    }
  } catch (e) {}

  const pairing = window.localStorage.getItem("py_todo_pairing_code") || "";
  const linkBadge = pairing ? ` | \x1b[36m#${pairing}\x1b[90m` : "";
  const syncBadge = getSyncBadge();

  let banner = "";
  if (cols >= 78) {
    banner = `\x1b[90m[${dateStr}${streakBadge} | ${countdownStr} to Midnight${taskProgress}${linkBadge} | ${syncBadge}\x1b[90m]\x1b[0m`;
  } else if (cols >= 55) {
    const taskPart = totalCount > 0 ? ` | ${doneCount}/${totalCount}` : "";
    banner = `\x1b[90m[${countdownStr}${streakBadge}${taskPart} | ${syncBadge}\x1b[90m]\x1b[0m`;
  } else if (cols >= 36) {
    const sPart = streakNum > 0 ? ` \x1b[1;33m🔥${streakNum}\x1b[90m` : "";
    const taskPart = totalCount > 0 ? ` ${doneCount}/${totalCount}` : "";
    const sBadge = navigator.onLine ? "\x1b[32m[●]\x1b[90m" : "\x1b[90m[○]\x1b[90m";
    banner = `\x1b[90m[${miniCountdown}${sPart}${taskPart} | ${sBadge}]\x1b[0m`;
  } else {
    const sPart = streakNum > 0 ? ` \x1b[1;33m🔥${streakNum}\x1b[90m` : "";
    const sDot = navigator.onLine ? "\x1b[32m●\x1b[90m" : "\x1b[90m○\x1b[90m";
    banner = `\x1b[90m[${miniCountdown}${sPart} ${sDot}]\x1b[0m`;
  }

  if (getDisplayWidth(banner) > maxSafeWidth) {
    banner = truncateAnsi(banner, maxSafeWidth);
  }
  return banner;
}

function renderPrompt(newline = true) {
  if (currentMode !== TerminalMode.SHELL) return;
  const banner = getPromptBanner();
  if (newline) {
    term.write(`\x1b[0m\r\n\x1b[?7l${banner}\x1b[?7h\r\n${PROMPT_STR}`);
  } else {
    updatePromptHeader();
  }
}

function updatePromptHeader() {
  // Update in place only when the prompt is idle: engine ready, nothing typed, and no command
  // running or printing (the cursor is then not on the prompt line, so redrawing would overwrite output)
  const promptIdle = !isCommandRunning && !drainingInput && !printing;
  if (shellReady && promptIdle && pyodide && currentMode === TerminalMode.SHELL && inputBuffer.length === 0) {
    const banner = getPromptBanner();
    term.write(`\x1b[?7l\r\x1b[K\x1b[1A\r\x1b[K${banner}\x1b[1E\r\x1b[K${PROMPT_STR}\x1b[?7h`);
  }
}

// Background idle ticker for the countdown banner
promptTickerInterval = setInterval(() => {
  if (pyodide && currentMode === TerminalMode.SHELL && inputBuffer.length === 0) {
    updatePromptHeader();
  }
}, 1000);
