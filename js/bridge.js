// ============================================================================
// PyTodo web client: js/bridge.js
// window.PyTodoBridge: the functions Python calls (storage, sound, modes, settings, Supabase RPC).
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// --- 4. PyTodo JavaScript <-> Python Bridge API ---
window.PyTodoBridge = {
  playSound: (soundType) => {
    fxForSound(soundType);
    playTone(soundType);
  },

  // Motion & retro look ("on" / "off")
  getAnimations: () => (animationsEnabled() ? "on" : "off"),
  setAnimations: (value) => {
    window.localStorage.setItem(ANIMATIONS_KEY, value === "on" || value === true ? "on" : "off");
    applyVisualPrefs();
    return animationsEnabled() ? "on" : "off";
  },
  getRetro: () => (retroEnabled() ? "on" : "off"),
  setRetro: (value) => {
    window.localStorage.setItem(RETRO_KEY, value === "on" || value === true ? "on" : "off");
    applyVisualPrefs();
    if (retroEnabled() && animationsEnabled()) replayClass(document.getElementById("terminal-container"), "fx-crt-on");
    return retroEnabled() ? "on" : "off";
  },
  setSoundEnabled: (enabled) => {
    window.localStorage.setItem("py_sound_enabled", enabled ? "true" : "false");
  },
  isSoundEnabled: () => window.localStorage.getItem("py_sound_enabled") !== "false",

  setPairingCode: (code) => {
    if (code) {
      window.localStorage.setItem("py_todo_pairing_code", code);
    } else {
      window.localStorage.removeItem("py_todo_pairing_code");
    }
    updatePromptHeader();
    // Push follows the key: re-register under the new one, or sign out when unlinked
    if (typeof refreshPush === "function") refreshPush().catch(() => {});
  },
  getPairingCode: () => window.localStorage.getItem("py_todo_pairing_code") || "",

  setSyncStatus: (status) => {
    syncStatus = status;
    updatePromptHeader();
  },
  getSyncStatus: () => syncStatus,

  getLocalISODate: () => new Date().toLocaleDateString("en-CA"),

  triggerBackgroundSync: () => {
    debounceSync();
  },

  enterDashboardMode: (isFull = false) => {
    enterTopDashboard(isFull);
  },
  exitDashboardMode: () => {
    exitTopDashboard();
  },
  isDashboardActive: () => currentMode === TerminalMode.TOP,

  enterFocusMode: (payload) => {
    enterFocusMode(payload);
  },
  exitFocusMode: () => {
    exitFocusMode();
  },
  isFocusActive: () => currentMode === TerminalMode.FOCUS,
  getTerminalCols: () => (term && term.cols ? term.cols : 80),
  getFocusStep: () => {
    try {
      const raw = window.localStorage.getItem("py_focus_step_sec");
      if (raw !== null) {
        const val = parseInt(raw, 10);
        if (!isNaN(val) && val >= 10 && val <= 7200) {
          return val;
        }
      }
    } catch (e) {}
    return 300;
  },
  setFocusStep: (sec) => {
    const s = parseInt(sec, 10);
    if (isNaN(s) || s < 10 || s > 7200) {
      throw new Error(`Step duration must be between 10s and 120m (received ${sec})`);
    }
    window.localStorage.setItem("py_focus_step_sec", String(s));
    return true;
  },

  downloadJSON: (filename, content) => {
    window.PyTodoBridge.downloadFile(filename, content, "application/json");
  },

  // Opens a page or file (the 'guide' PDF) in a new tab. False if the browser blocked it.
  openUrl: (url) => {
    try {
      const win = window.open(new URL(String(url), document.baseURI).href, "_blank", "noopener");
      // With "noopener" some browsers return null even when the tab opened, so only
      // an exception counts as failure.
      return win !== undefined;
    } catch (e) {
      console.error("[Bridge] openUrl error:", e);
      return false;
    }
  },

  // Saves text as a file (backups, the .ics calendar file)
  downloadFile: (filename, content, mime) => {
    try {
      const blob = new Blob([content], { type: mime || "text/plain" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      console.error("[Bridge] downloadFile error:", e);
    }
  },

  // Questions asked in the middle of a command: rm's "I quit", freeze/mercy, the plan wizard
  canAsk: () => currentMode === TerminalMode.SHELL,
  askLine: (prompt) => askLine(prompt),

  // Browser notifications (js/notify.js)
  getNotifications: () => notificationState(),
  setNotifications: (value) => setNotificationsEnabled(value === "on" || value === true),
  testNotification: () => testNotification(),
  // Push (js/push.js): "active", "off", "no-key", "unsupported", "not-configured", "server-missing", "error"
  getPushState: () => (typeof pushState === "function" ? pushState() : "unsupported"),

  getTimeZone: () => {
    try {
      return Intl.DateTimeFormat().resolvedOptions().timeZone || "";
    } catch (e) {
      return "";
    }
  },

  // Text size (0 = reset to default)
  getFontSize: () => term.options.fontSize || DEFAULT_FONT_SIZE,
  setFontSize: (size) => {
    const s = parseFloat(size);
    if (s === 0) {
      try { window.localStorage.removeItem(FONT_SIZE_KEY); } catch (e) {}
    } else if (isNaN(s) || s < 10 || s > 24) {
      throw new Error(`Text size must be between 10 and 24 (received ${size})`);
    } else {
      window.localStorage.setItem(FONT_SIZE_KEY, String(s));
    }
    term.options.fontSize = s === 0 ? DEFAULT_FONT_SIZE : s;
    try { fitAddon.fit(); } catch (e) {}
    return term.options.fontSize;
  },

  // Multi-Theme Controls
  setTheme: (name) => applyTheme(name),
  getTheme: () => getActiveThemeName(),
  getAvailableThemes: () => JSON.stringify(Object.keys(THEMES)),

  // Retention Window Configuration (1 - 7 days, default 3)
  getRetentionDays: () => {
    try {
      const val = parseInt(window.localStorage.getItem("py_todo_retention_days"), 10);
      if (!isNaN(val) && val >= 1 && val <= 7) return val;
    } catch (e) {}
    return 3;
  },
  setRetentionDays: (days) => {
    const d = parseInt(days, 10);
    if (isNaN(d) || d < 1 || d > 7) {
      throw new Error(`Retention days must be between 1 and 7 (received ${days})`);
    }
    window.localStorage.setItem("py_todo_retention_days", String(d));
    return true;
  },

  // Discipline Streak & History Storage Interop
  getStreakData: () => window.localStorage.getItem("py_todo_streak") || "",
  setStreakData: (jsonStr) => {
    if (jsonStr) {
      window.localStorage.setItem("py_todo_streak", jsonStr);
    } else {
      window.localStorage.removeItem("py_todo_streak");
    }
  },
  getHistoryData: () => window.localStorage.getItem("py_todo_history") || "{}",
  setHistoryData: (jsonStr) => {
    if (jsonStr) {
      window.localStorage.setItem("py_todo_history", jsonStr);
    } else {
      window.localStorage.removeItem("py_todo_history");
    }
  },

  // --- Supabase Cloud Sync Methods (invoked natively from JS to avoid Pyodide PostgREST Thenable proxying) ---
  // All cloud access goes through scoped RPC functions (see migrations/2026-11-11-lockdown-rpc.sql).
  // The tables themselves are not readable or writable with the public key.
  supabaseInsertAccount: async (candidate) => {
    if (!window.supabaseClient) return JSON.stringify({ error: "Supabase client not initialized" });
    try {
      const { error } = await window.supabaseClient.rpc("pytodo_create_account", { p_code: candidate });
      return JSON.stringify({ error: error ? error.message : null });
    } catch (err) {
      return JSON.stringify({ error: err.message || String(err) });
    }
  },

  supabaseCheckAccount: async (code) => {
    if (!window.supabaseClient) return JSON.stringify({ error: "Supabase client not initialized" });
    try {
      const { data, error } = await window.supabaseClient.rpc("pytodo_account_exists", { p_code: code });
      const rows = data === true ? [{ pairing_code: code }] : [];
      return JSON.stringify({ data: rows, error: error ? error.message : null });
    } catch (err) {
      return JSON.stringify({ data: [], error: err.message || String(err) });
    }
  },

  supabaseDeleteTombstones: async (pairingCode, tombstonesJson) => {
    if (!window.supabaseClient) return JSON.stringify({ error: "Supabase client not initialized" });
    try {
      const tombstones = typeof tombstonesJson === "string" ? JSON.parse(tombstonesJson) : tombstonesJson;
      const { error } = await window.supabaseClient.rpc("pytodo_delete_todos", {
        p_code: pairingCode,
        p_ids: (tombstones || []).map(String)
      });
      return JSON.stringify({ error: error ? error.message : null });
    } catch (err) {
      return JSON.stringify({ error: err.message || String(err) });
    }
  },

  supabaseFetchTodos: async (pairingCode, todayDate) => {
    if (!window.supabaseClient) return JSON.stringify({ error: "Supabase client not initialized" });
    try {
      const { data, error } = await window.supabaseClient.rpc("pytodo_fetch_todos", {
        p_code: pairingCode,
        p_since: todayDate
      });
      return JSON.stringify({ data: data || [], error: error ? error.message : null });
    } catch (err) {
      return JSON.stringify({ data: [], error: err.message || String(err) });
    }
  },

  // Any other PyTodo RPC function (e.g. the email-reminder ones). Returns '{"data", "error"}'.
  supabaseRpc: async (fn, paramsJson) => {
    if (!window.supabaseClient) return JSON.stringify({ data: null, error: "Supabase client not initialized" });
    if (!/^pytodo_[a-z_]+$/.test(String(fn))) return JSON.stringify({ data: null, error: "unknown function" });
    try {
      const params = typeof paramsJson === "string" ? JSON.parse(paramsJson) : paramsJson;
      const { data, error } = await window.supabaseClient.rpc(String(fn), params || {});
      return JSON.stringify({ data: data === undefined ? null : data, error: error ? error.message : null });
    } catch (err) {
      return JSON.stringify({ data: null, error: err.message || String(err) });
    }
  },

  supabaseUpsertTodos: async (batchPayloadJson) => {
    if (!window.supabaseClient) return JSON.stringify({ error: "Supabase client not initialized" });
    try {
      const payload = typeof batchPayloadJson === "string" ? JSON.parse(batchPayloadJson) : batchPayloadJson;
      if (!Array.isArray(payload) || payload.length === 0) return JSON.stringify({ error: null });
      const code = payload[0].pairing_code;
      if (!code || payload.some((row) => row.pairing_code !== code)) {
        return JSON.stringify({ error: "Upsert batch must belong to a single pairing code" });
      }
      // Send in chunks of 500 (the server-side batch limit).
      for (let i = 0; i < payload.length; i += 500) {
        const { error } = await window.supabaseClient.rpc("pytodo_upsert_todos", {
          p_code: code,
          p_rows: payload.slice(i, i + 500)
        });
        if (error) return JSON.stringify({ error: error.message });
      }
      return JSON.stringify({ error: null });
    } catch (err) {
      return JSON.stringify({ error: err.message || String(err) });
    }
  }
};
