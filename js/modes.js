// ============================================================================
// PyTodo web client: js/modes.js
// Full-screen modes: the live dashboard (top) and the focus timer.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// --- 9. Live HTOP Dashboard Engine (`top` / `watch`) ---
function enterTopDashboard(isFullscreen = false) {
  if (currentMode === TerminalMode.TOP) return;
  if (isFullscreen && document.documentElement.requestFullscreen) {
    document.documentElement.requestFullscreen().catch(() => {});
  }
  currentMode = TerminalMode.TOP;
  clearLineFades();
  term.write("\x1b[?25l\x1b[2J\x1b[H"); // Hide cursor, clear screen, home
  fxFadeIn();
  updateMobileBarForMode(TerminalMode.TOP);

  const renderFrame = async () => {
    if (currentMode !== TerminalMode.TOP || !pyodide) return;
    try {
      const frame = await pyodide.runPythonAsync("get_dashboard_frame()");
      if (currentMode === TerminalMode.TOP) {
        term.write(`\x1b[H${frame}\x1b[J`);
      }
    } catch (err) {
      console.error("Dashboard render error:", err);
    }
  };

  renderFrame();
  topDashboardInterval = setInterval(renderFrame, 1000);
}

function exitTopDashboard() {
  if (currentMode !== TerminalMode.TOP) return;
  if (topDashboardInterval) {
    clearInterval(topDashboardInterval);
    topDashboardInterval = null;
  }
  if (document.fullscreenElement && document.exitFullscreen) {
    document.exitFullscreen().catch(() => {});
  }
  currentMode = TerminalMode.SHELL;
  term.write("\x1b[?25h\x1b[2J\x1b[H"); // Restore cursor, clear screen
  fxFadeIn();
  updateMobileBarForMode(TerminalMode.SHELL);
  renderPrompt();
}

// --- 9.5. Interactive Pomodoro Focus Mode Engine ---
function fmtTime(sec) {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}m ${String(s).padStart(2, "0")}s`;
}

function fmtStep(sec) {
  if (sec >= 60 && sec % 60 === 0) {
    return `${sec / 60}m`;
  }
  if (sec < 60) {
    return `${sec}s`;
  }
  return `${Math.floor(sec / 60)}m ${sec % 60}s`;
}

function renderFocusSessionFrame() {
  if (currentMode !== TerminalMode.FOCUS || !activeFocusSession) return;
  const s = activeFocusSession;
  const cols = (term && term.cols) ? Math.max(30, term.cols) : 80;
  
  const safeTotal = Math.max(1, s.totalSec);
  const rawPct = (s.elapsedSec / safeTotal) * 100.0;
  const pct = isNaN(rawPct) ? 0.0 : Math.min(100.0, Math.max(0.0, rawPct));
  const remPct = Math.min(100.0, Math.max(0.0, (s.remainingSec / safeTotal) * 100.0));

  const barWidth = Math.max(6, Math.min(36, cols - 24));
  const filled = isNaN(pct) ? 0 : Math.min(barWidth, Math.max(0, Math.floor((pct / 100.0) * barWidth)));

  // Visual Task Ageing color coding
  let barColor = "\x1b[32m";
  if (remPct <= 5.0 || s.remainingSec <= 60) {
    barColor = "\x1b[1;5;31m";
  } else if (remPct <= 15.0 || s.remainingSec <= 180) {
    barColor = "\x1b[38;5;208m";
  } else if (remPct <= 30.0 || s.remainingSec <= 300) {
    barColor = "\x1b[1;33m";
  }

  const bar = barColor + ("=".repeat(filled)) + (filled < barWidth ? ">" : "") + (".".repeat(Math.max(0, barWidth - filled - 1))) + "\x1b[0m";
  
  let stateBadge = "\x1b[1;32m[● ACTIVE]\x1b[0m";
  if (s.remainingSec === 0) {
    stateBadge = "\x1b[1;34m[✔ ELAPSED]\x1b[0m";
  } else if (s.isPaused) {
    stateBadge = "\x1b[1;33m[⏸ PAUSED]\x1b[0m";
  }
  const soundName = s.noiseOn ? (s.noise === "tick" ? "clock tick" : `${s.noise} noise`) : "off";
  const soundBadge = cols >= 46 ? `   \x1b[90mSound: ${soundName} [n]\x1b[0m` : "";

  // Responsive Header Banner
  const titleText = " PYTODO FOCUS ENGINE ";
  let headerBanner = "";
  if (cols >= 40) {
    const remaining = Math.max(0, cols - titleText.length);
    const left = Math.floor(remaining / 2);
    const right = remaining - left;
    headerBanner = "\x1b[1;37m" + "=".repeat(left) + titleText + "=".repeat(right) + "\x1b[0m";
  } else {
    headerBanner = "\x1b[1;37m=== FOCUS ENGINE ===\x1b[0m";
  }

  const divider = "\x1b[90m" + "-".repeat(Math.min(cols, 67)) + "\x1b[0m";

  // Responsive Target Label
  const targetPrefix = `Target:    [${s.id}] `;
  const availTarget = Math.max(8, cols - targetPrefix.length);
  let safeTitle = s.title;
  if (s.parentTitle && cols >= 68) {
    const parentNote = ` (Parent: ${s.parentTitle})`;
    const availForTitle = Math.max(6, availTarget - parentNote.length);
    if (safeTitle.length > availForTitle) {
      safeTitle = safeTitle.slice(0, Math.max(1, availForTitle - 1)) + "…";
    }
    safeTitle = `${safeTitle} \x1b[90m${parentNote}\x1b[0m`;
  } else {
    if (safeTitle.length > availTarget) {
      safeTitle = safeTitle.slice(0, Math.max(1, availTarget - 1)) + "…";
    }
  }
  const targetLine = `Target:    \x1b[1;36m[${s.id}]\x1b[0m ${safeTitle}`;

  // Responsive Session Time Summary
  let sessionLine = "";
  if (cols >= 68) {
    sessionLine = `Session:   ${fmtTime(s.totalSec)} Total  |  Remaining: \x1b[1m${fmtTime(s.remainingSec)}\x1b[0m  |  Elapsed: ${fmtTime(s.elapsedSec)}`;
  } else if (cols >= 46) {
    sessionLine = `Session:   Rem: \x1b[1m${fmtTime(s.remainingSec)}\x1b[0m | Elapsed: ${fmtTime(s.elapsedSec)}`;
  } else {
    sessionLine = `Rem: \x1b[1m${fmtTime(s.remainingSec)}\x1b[0m (${fmtTime(s.totalSec)} tot)`;
  }

  const stepLabel = fmtStep(s.stepSec || 300);

  // Responsive Control Hints
  let controlLine = "";
  if (cols >= 98) {
    controlLine = `\x1b[2mControls:  [Space] Pause/Resume  |  [d] Complete & Exit  |  [+] +${stepLabel}  |  [-] -${stepLabel}  |  [n] Sound  |  [q] Quit\x1b[0m`;
  } else if (cols >= 66) {
    controlLine = `\x1b[2m[Space] Pause  |  [d] Done  |  [+/-] ±${stepLabel}  |  [n] Sound  |  [q] Quit\x1b[0m`;
  } else if (cols >= 40) {
    controlLine = `\x1b[2mSpace:Pause  d:Done  +/-:±${stepLabel}  n:Sound  q:Quit\x1b[0m`;
  } else {
    controlLine = `\x1b[2mSpace:Pause d:Done n:Sound q:Quit\x1b[0m`;
  }

  const lines = [
    headerBanner,
    targetLine,
    sessionLine,
    "",
    `Progress:  [${bar}] ${pct.toFixed(cols < 42 ? 0 : 1)}%`,
    "",
    `Status:    ${stateBadge}${soundBadge}`,
    divider,
    controlLine
  ];

  term.write(`\x1b[H${lines.join("\r\n")}\x1b[J`);
}

// Background sound during focus: 'n' switches it on and off (the session's sound, or brown noise)
function toggleFocusNoise() {
  const s = activeFocusSession;
  if (!s) return;
  if (s.noiseOn) {
    stopAmbient();
    s.noiseOn = false;
  } else {
    if (!s.noise || s.noise === "off") s.noise = "brown";
    s.noiseOn = startAmbient(s.noise);
    if (s.noiseOn && s.isPaused) pauseAmbient(true);
  }
  renderFocusSessionFrame();
}

// Saves the time spent so 'show' and 'stats' can compare it with the estimate
function recordFocusTime(id, seconds) {
  if (!pyodide || !id || !(seconds >= 15)) return Promise.resolve();
  return pyodide
    .runPythonAsync(`record_focus_time(${JSON.stringify(String(id))}, ${Math.floor(seconds)})`)
    .catch((err) => console.warn("[Focus] could not save focus time:", err));
}

function startFocusInterval() {
  if (focusInterval) clearInterval(focusInterval);
  focusInterval = setInterval(() => {
    if (currentMode !== TerminalMode.FOCUS || !activeFocusSession) return;
    if (!activeFocusSession.isPaused) {
      activeFocusSession.elapsedSec++;
      activeFocusSession.remainingSec = Math.max(0, activeFocusSession.totalSec - activeFocusSession.elapsedSec);
      if (activeFocusSession.remainingSec === 0) {
        clearInterval(focusInterval);
        focusInterval = null;
        stopAmbient(1.2);
        activeFocusSession.noiseOn = false;
        renderFocusSessionFrame();
        playTone("alarm");
        term.write("\r\n\r\n\x1b[1;32m[✔] FOCUS TIME ELAPSED! Press 'd' to mark done or 'q' to exit.\x1b[0m");
        return;
      }
    }
    renderFocusSessionFrame();
  }, 1000);
}

function enterFocusMode(payloadStr) {
  // Hard Reset: Cleanly cancel any existing interval and reset previous session state
  if (focusInterval) {
    clearInterval(focusInterval);
    focusInterval = null;
  }
  activeFocusSession = null;

  const data = typeof payloadStr === "string" ? JSON.parse(payloadStr) : payloadStr;

  if (data.is_fullscreen && document.documentElement.requestFullscreen) {
    document.documentElement.requestFullscreen().catch(() => {});
  }

  currentMode = TerminalMode.FOCUS;
  clearLineFades();
  term.write("\x1b[?25l\x1b[2J\x1b[H"); // Hide cursor, clear screen
  fxFadeIn();

  const dur = Number(data.duration_sec) || 1500;
  const step = Number(data.step_sec) || (window.PyTodoBridge ? window.PyTodoBridge.getFocusStep() : 300);

  const noise = ["brown", "pink", "white", "tick"].includes(data.noise) ? data.noise : "off";
  activeFocusSession = {
    id: String(data.id),
    title: String(data.title),
    parentTitle: String(data.parent_title || ""),
    totalSec: dur,
    remainingSec: dur,
    elapsedSec: 0,
    stepSec: step,
    isPaused: false,
    isFullscreen: Boolean(data.is_fullscreen),
    noise: noise,
    noiseOn: noise !== "off" && startAmbient(noise)
  };

  renderFocusSessionFrame();
  startFocusInterval();
  updateMobileBarForMode(TerminalMode.FOCUS);
}

// Returns a Promise that resolves once the focus time has been saved
function exitFocusMode() {
  if (currentMode !== TerminalMode.FOCUS && !activeFocusSession) return Promise.resolve();
  if (focusInterval) {
    clearInterval(focusInterval);
    focusInterval = null;
  }
  if (document.fullscreenElement && document.exitFullscreen) {
    document.exitFullscreen().catch(() => {});
  }
  stopAmbient();
  const saved = activeFocusSession ? recordFocusTime(activeFocusSession.id, activeFocusSession.elapsedSec) : Promise.resolve();
  activeFocusSession = null;
  currentMode = TerminalMode.SHELL;
  term.write("\x1b[?25h\x1b[2J\x1b[H"); // Restore cursor, clear screen
  fxFadeIn();
  updateMobileBarForMode(TerminalMode.SHELL);
  renderPrompt();
  return saved;
}
