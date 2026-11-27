// ============================================================================
// PyTodo web client: js/mobile-bar.js
// The quick-key bar shown on phones, including the one-tap task ID picker.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// Mobile bar button names -> terminal key sequences
const MOBILE_KEY_MAP = {
  tab: "\t",
  up: "\x1b[A",
  down: "\x1b[B",
  left: "\x1b[D",
  right: "\x1b[C"
};

// After tapping 'done' or 'focus' on the mobile bar, offer the open task IDs as buttons
async function showIdPicker(verb) {
  const bar = document.getElementById("mobile-bar");
  if (!bar || !pyodide || currentMode !== TerminalMode.SHELL) return;
  let ids = [];
  try {
    ids = JSON.parse(await pyodide.runPythonAsync(`get_open_ids_json(${JSON.stringify(verb)})`));
  } catch (e) {
    ids = [];
  }
  if (!Array.isArray(ids) || ids.length === 0 || currentMode !== TerminalMode.SHELL) return;

  idPickerActive = true;
  bar.innerHTML = "";
  const makeBtn = (label, cls, onTap) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = cls;
    btn.textContent = label;
    btn.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      unlockAudioGesture();
      onTap();
    });
    bar.appendChild(btn);
    return btn;
  };
  const label = document.createElement("span");
  label.className = "m-label m-slide";
  label.textContent = `${verb}:`;
  bar.appendChild(label);
  ids.forEach((id, idx) => {
    const btn = makeBtn(String(id), "m-key m-id m-slide", () => {
      closeIdPicker();
      setCommandLine(`${verb} ${id}`);
      handleTerminalInput("\r");
    });
    btn.style.animationDelay = `${(idx + 1) * 25}ms`; // buttons slide in one after another
  });
  makeBtn("✕", "m-key m-narrow m-slide", () => {
    closeIdPicker();
    setCommandLine("");
    term.focus();
  });
}

function closeIdPicker() {
  if (!idPickerActive) return;
  idPickerActive = false;
  updateMobileBarForMode(currentMode);
}

// While a command asks a question (askLine): one-tap answers instead of the usual keys
function showAskBar(promptText) {
  const bar = document.getElementById("mobile-bar");
  if (!bar) return;
  idPickerActive = false;
  const plain = stripAnsi(promptText);
  let answers;
  if (/\[y\/N\]/i.test(plain)) {
    answers = [["Yes", "y"], ["No", "n"]];
  } else if (/I quit/.test(plain)) {
    answers = [["I quit", "I quit"], ["Keep it", ""]];
  } else {
    answers = [["Enter", null], ["Cancel", "\x1b"]];
  }
  bar.innerHTML = "";
  answers.forEach(([label, text]) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "m-key m-slide";
    btn.textContent = label;
    btn.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      unlockAudioGesture();
      if (text === "\x1b") {
        handleTerminalInput("\x1b");
        return;
      }
      if (text) handleTerminalInput(text);
      handleTerminalInput("\r");
    });
    bar.appendChild(btn);
  });
}

// Mobile Quick-Key Accessory Bar Setup & Mode Switching
function updateMobileBarForMode(mode) {
  const bar = document.getElementById("mobile-bar");
  if (!bar) return;
  idPickerActive = false;
  if (mode === TerminalMode.FOCUS) {
    bar.innerHTML = `
      <button type="button" class="m-key" data-key=" ">Pause</button>
      <button type="button" class="m-key" data-key="d">Done</button>
      <button type="button" class="m-key" data-key="+">+5m</button>
      <button type="button" class="m-key" data-key="-">-5m</button>
      <button type="button" class="m-key" data-key="n">Sound</button>
      <button type="button" class="m-key" data-key="q">Exit</button>
    `;
  } else if (mode === TerminalMode.TOP) {
    bar.innerHTML = `
      <button type="button" class="m-key" data-key="q">Quit</button>
    `;
  } else {
    bar.innerHTML = `
      <button type="button" class="m-key m-narrow" data-key="left" aria-label="Cursor left">←</button>
      <button type="button" class="m-key m-narrow" data-key="right" aria-label="Cursor right">→</button>
      <button type="button" class="m-key m-narrow" data-key="up" aria-label="Previous command">↑</button>
      <button type="button" class="m-key m-narrow" data-key="down" aria-label="Next command">↓</button>
      <button type="button" class="m-key" data-cmd="ls">ls</button>
      <button type="button" class="m-key" data-cmd="add ">add</button>
      <button type="button" class="m-key" data-cmd="done " data-pick="1">done</button>
      <button type="button" class="m-key" data-cmd="focus " data-pick="1">focus</button>
      <button type="button" class="m-key" data-cmd="undo">undo</button>
    `;
  }
  setupMobileBar();
}

function setupMobileBar() {
  const bar = document.getElementById("mobile-bar");
  if (!bar) return;

  bar.querySelectorAll(".m-key").forEach((btn) => {
    const onTrigger = (e) => {
      e.preventDefault();
      unlockAudioGesture();
      const key = btn.getAttribute("data-key");
      const cmd = btn.getAttribute("data-cmd");

      if (key) {
        handleTerminalInput(MOBILE_KEY_MAP[key] || key);
      } else if (cmd) {
        if (cmd.endsWith(" ")) {
          if (!inputBuffer.trim()) {
            setCommandLine(cmd);
            if (btn.getAttribute("data-pick")) showIdPicker(cmd.trim());
          } else {
            setCommandLine(inputBuffer.trimEnd() + " " + cmd.trimStart());
          }
          term.focus();
        } else {
          setCommandLine(cmd);
          handleTerminalInput("\r");
        }
      }
    };

    btn.addEventListener("pointerdown", onTrigger);
  });
}
