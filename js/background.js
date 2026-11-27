// ============================================================================
// PyTodo web client: js/background.js
// Background jobs: midnight rollover checks and automatic cloud sync.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// --- 7. Midnight Rollover & Day Transition Engine ---
async function triggerDayTransitionCheck() {
  const currentDate = new Date().toLocaleDateString("en-CA");
  if (currentDate !== lastKnownDate) {
    lastKnownDate = currentDate;
    if (pyodide) {
      try {
        // Moves unfinished tasks to history, scores the streak, adds today's routines.
        // What happened is reported by printPendingNotices() below.
        await pyodide.runPythonAsync("check_midnight_wipe()");
        updatePromptHeader();
      } catch (err) {
        console.error("Day transition check error:", err);
      }
    }
  }
  await printPendingNotices();
}

// Prints the "new day" summary (wiped tasks, streak result, routines added) while the
// shell is idle. If the user is typing, the next command's output shows it instead.
async function printPendingNotices() {
  const idle = shellReady && pyodide && currentMode === TerminalMode.SHELL && !isCommandRunning &&
    !drainingInput && !printing && !pendingAsk && inputBuffer.length === 0;
  if (!idle) return;
  let text = "";
  try {
    text = String((await pyodide.runPythonAsync("pop_notices_text()")) || "");
  } catch (e) {
    return;
  }
  if (!text) return;
  term.write("\r\x1b[K\x1b[1A\r\x1b[K"); // replace the idle banner + prompt with the notice
  await printOutput(text);
  renderPrompt();
}

// Check every 10 seconds while active
setInterval(triggerDayTransitionCheck, 10000);

// Page Visibility Lifecycle: Pause tickers when tab is hidden, wake up & check date immediately on return
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") {
    if (promptTickerInterval) {
      clearInterval(promptTickerInterval);
      promptTickerInterval = null;
    }
  } else {
    // Waking up from sleep / background: execute day transition check immediately
    triggerDayTransitionCheck();
    if (!promptTickerInterval && currentMode === TerminalMode.SHELL) {
      updatePromptHeader();
      promptTickerInterval = setInterval(() => {
        if (currentMode === TerminalMode.SHELL && inputBuffer.length === 0) {
          updatePromptHeader();
        }
      }, 1000);
    }
  }
});

window.addEventListener("focus", () => {
  triggerDayTransitionCheck();
});

// --- 8. Offline-First Auto-Sync Background Daemon ---
let syncDebounceTimer = null;

function debounceSync() {
  if (syncDebounceTimer) clearTimeout(syncDebounceTimer);
  syncDebounceTimer = setTimeout(async () => {
    if (!pyodide || !navigator.onLine) return;
    const pairing = window.localStorage.getItem("py_todo_pairing_code");
    if (!pairing) return;

    try {
      syncStatus = "SYNCING";
      updatePromptHeader();
      const res = await pyodide.runPythonAsync("cli_sync([])");
      if (res && (String(res).toLowerCase().includes("error") || String(res).includes("[!]"))) {
        syncStatus = "OFFLINE";
      } else {
        syncStatus = "SYNCED";
      }
      updatePromptHeader();
    } catch (e) {
      syncStatus = "OFFLINE";
      updatePromptHeader();
    }
  }, 500);
}

// Reconnect listener
window.addEventListener("online", () => {
  syncStatus = "SYNCING";
  updatePromptHeader();
  debounceSync();
});

window.addEventListener("offline", () => {
  syncStatus = "OFFLINE";
  updatePromptHeader();
});

// Periodic heartbeat sync every 35s
setInterval(() => {
  if (navigator.onLine && window.localStorage.getItem("py_todo_pairing_code")) {
    debounceSync();
  }
}, 35000);
