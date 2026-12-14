// ============================================================================
// PyTodo web client: js/boot.js
// Startup: loads Pyodide and the Python code, shows the boot screen, registers the service worker.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// Helper to update staged boot steps in the void
function updateBootStep(stepNum, status) {
  const el = document.getElementById(`b-step-${stepNum}`);
  if (!el) return;
  if (status === "active") {
    el.className = "boot-line active";
    const text = el.textContent.replace(/^[\s▹✔●◐]*/, "").trim();
    el.innerHTML = `<span class="boot-spinner">◐</span> ${text}`;
  } else if (status === "done") {
    el.className = "boot-line done";
    const text = el.textContent.replace(/^[\s▹✔●◐]*/, "").trim();
    el.innerHTML = `<span style="color:#3fb950; font-weight:bold;">✔</span> ${text}`;
  }
}

// --- Loading the Python engine (main.py + the pytodo/ package) ---
// py_bundle.js lists every file (window.PYTODO_PY_FILES: path -> base64). Over http(s) the
// live files are fetched so edits show up without rebuilding the bundle; if any of them
// can't be fetched, the whole bundled set is used instead, so versions never get mixed.
const PY_HOME = "/home/pyodide";

function decodeBase64Utf8(b64) {
  const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  return new TextDecoder("utf-8").decode(bytes);
}

async function loadPythonSources() {
  const bundled = window.PYTODO_PY_FILES || {};
  const paths = Object.keys(bundled);
  if (paths.length === 0) {
    throw new Error("Unable to load the Python engine (py_bundle.js is missing)");
  }
  if (window.location.protocol !== "file:") {
    try {
      const stamp = Date.now();
      const texts = await Promise.all(paths.map(async (path) => {
        const res = await fetch(`${path}?v=${stamp}`);
        if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
        return res.text();
      }));
      return Object.fromEntries(paths.map((path, i) => [path, texts[i]]));
    } catch (err) {
      console.warn("[PyTodo] Live Python files unavailable, using the bundled copy:", err);
    }
  }
  return Object.fromEntries(paths.map((path) => [path, decodeBase64Utf8(bundled[path])]));
}

// Writes the sources into Pyodide's in-memory file system so `import pytodo` works
function installPythonSources(files) {
  for (const [path, code] of Object.entries(files)) {
    const full = `${PY_HOME}/${path}`;
    pyodide.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
    pyodide.FS.writeFile(full, code);
  }
}

// --- Boot sequence ---
// A visitor counts as returning if they've booted before or already have data from an older version
function isReturningVisitor() {
  try {
    const ls = window.localStorage;
    if (ls.getItem("py_todo_booted") === "1") return true;
    const todos = JSON.parse(ls.getItem("py_pwa_todos") || "[]");
    if (Array.isArray(todos) && todos.length > 0) return true;
    return !!(ls.getItem("py_todo_pairing_code") || ls.getItem("py_todo_streak") || ls.getItem(HISTORY_STORAGE_KEY));
  } catch (e) {
    return false;
  }
}

async function init() {
  const returningVisitor = isReturningVisitor();
  // Full 3.5s intro on the first visit only; returning visitors (and reduced motion) get a short one
  const BOOT_MIN_MS = (returningVisitor || prefersReducedMotion) ? 600 : 3500;
  const stepScale = BOOT_MIN_MS / 3500;
  const bootLoaderElem = document.getElementById("boot-loader");

  // Scheduled telemetry step timings across the boot window
  const step2Timer = setTimeout(() => {
    updateBootStep(1, "done");
    updateBootStep(2, "active");
  }, 1000 * stepScale);

  const step3Timer = setTimeout(() => {
    updateBootStep(2, "done");
    updateBootStep(3, "active");
  }, 2200 * stepScale);

  const step4Timer = setTimeout(() => {
    updateBootStep(3, "done");
    updateBootStep(4, "active");
  }, 3200 * stepScale);

  try {
    const engineBootPromise = (async () => {
      pyodide = await loadPyodide();
      window.pyodide = pyodide;
      const files = await loadPythonSources();
      installPythonSources(files);
      // Exposes handle_command(), get_dashboard_frame(), ... as globals for the other js/ files
      await pyodide.runPythonAsync(
        `import sys\nif ${JSON.stringify(PY_HOME)} not in sys.path:\n    sys.path.insert(0, ${JSON.stringify(PY_HOME)})\nfrom main import *`
      );
      return pyodide;
    })();

    const timerPromise = new Promise((resolve) => setTimeout(resolve, BOOT_MIN_MS));

    // Await both Pyodide WebAssembly compilation and the mandatory 3.5s timer
    await Promise.all([engineBootPromise, timerPromise]);

    clearTimeout(step2Timer);
    clearTimeout(step3Timer);
    clearTimeout(step4Timer);
    updateBootStep(1, "done");
    updateBootStep(2, "done");
    updateBootStep(3, "done");
    updateBootStep(4, "done");

    // Play retro 8-bit startup chime
    playTone("boot");
    if (retroEnabled() && animationsEnabled()) {
      replayClass(document.getElementById("terminal-container"), "fx-crt-on");
    }

    // Smoothly fade bootloader overlay into interactive shell
    if (bootLoaderElem) {
      bootLoaderElem.classList.add("fade-out");
      setTimeout(() => {
        bootLoaderElem.style.display = "none";
      }, 350);
    }

    if (fitAddon) {
      try { fitAddon.fit(); } catch (e) {}
    }

    term.writeln("\x1b[32m[✔] PyTodo CLI ready. Type 'help' for commands.\x1b[0m");
    if (!returningVisitor) {
      try {
        const welcome = await pyodide.runPythonAsync("get_welcome_message()");
        await printOutput(String(welcome));
      } catch (e) {}
    }
    try { window.localStorage.setItem("py_todo_booted", "1"); } catch (e) {}
    shellReady = true;
    renderPrompt();
    term.focus();
    // Run anything typed while the engine was still starting
    drainPendingInput();
    offerUnsubscribeFromLink();

    // Initialize mobile quick-key accessory bar
    updateMobileBarForMode(TerminalMode.SHELL);

    // Initial background sync check on boot
    debounceSync();
  } catch (err) {
    clearTimeout(step2Timer);
    clearTimeout(step3Timer);
    clearTimeout(step4Timer);
    if (bootLoaderElem) {
      bootLoaderElem.classList.add("fade-out");
      setTimeout(() => {
        bootLoaderElem.style.display = "none";
      }, 350);
    }
    term.writeln(`\r\n\x1b[31m[✘] Fatal engine boot failure: ${err.message}\x1b[0m`);
    term.writeln("\x1b[90mEnsure your network connection allows loading WebAssembly from jsdelivr CDN.\x1b[0m");
  }
}

// Opened from the "Stop these emails" link in a reminder email (?unsubscribe=<token>):
// fill in the command and let the user confirm it with Enter. Nothing happens on its own,
// because email link scanners open links too.
function offerUnsubscribeFromLink() {
  try {
    const url = new URL(window.location.href);
    const token = url.searchParams.get("unsubscribe");
    if (!token) return;
    url.searchParams.delete("unsubscribe");
    window.history.replaceState(null, "", url.pathname + url.search + url.hash);
    if (!/^[0-9a-f]{64}$/.test(token)) return;
    term.write("\r\x1b[K\x1b[33mTo stop PyTodo reminder emails, press Enter.\x1b[0m\r\n");
    setCommandLine(`config email unsubscribe ${token}`);
  } catch (e) {}
}

// --- 12. Service Worker Registration ---
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    try {
      const swUrl = new URL("sw.js", window.location.href).href;
      navigator.serviceWorker.register(swUrl, { scope: "./" }).catch((err) => {
        console.warn("[SW] Registration skipped:", err);
      });
      // Push notifications: re-check this device's sign-up once per start (js/push.js)
      if (typeof refreshPush === "function") refreshPush().catch(() => {});
    } catch (e) {
      console.warn("[SW] Registration error:", e);
    }
  });
}

// Start the app (last, so every other file has loaded)
init();
