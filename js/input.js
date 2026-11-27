// ============================================================================
// PyTodo web client: js/input.js
// Keyboard handling for the shell: line editing, history, Tab completion, running commands.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// --- 11. VT100 Keystroke Parser & Shell State Machine ---
function setCommandLine(newText) {
  // Clear line from start of prompt
  term.write(`\r\x1b[K${PROMPT_STR}${newText}`);
  inputBuffer = newText;
  cursorIndex = newText.length;
}

// Redraws the input line and puts the cursor back at cursorIndex
function redrawInputLine() {
  term.write(`\r\x1b[K${PROMPT_STR}${inputBuffer}`);
  const back = inputBuffer.length - cursorIndex;
  if (back > 0) term.write(`\x1b[${back}D`);
}

// Start index of the word before the cursor (for Ctrl+W / Ctrl+Left)
function previousWordStart(text, from) {
  let i = from;
  while (i > 0 && text[i - 1] === " ") i--;
  while (i > 0 && text[i - 1] !== " ") i--;
  return i;
}

function nextWordEnd(text, from) {
  let i = from;
  while (i < text.length && text[i] === " ") i++;
  while (i < text.length && text[i] !== " ") i++;
  return i;
}

// --- Questions asked by a running command (PyTodoBridge.askLine) ---
// The command waits on the returned Promise; keys go to this small line editor until
// Enter (resolves with the text) or Ctrl+C / Esc (resolves with null).
let pendingAsk = null; // { resolve, lastLine, buffer }

function askLine(promptText) {
  return new Promise((resolve) => {
    if (pendingAsk) pendingAsk.resolve(null);
    if (currentMode !== TerminalMode.SHELL) {
      resolve(null);
      return;
    }
    const text = String(promptText || "").replace(/\r?\n/g, "\r\n");
    pendingAsk = { resolve, buffer: "", lastLine: text.slice(text.lastIndexOf("\n") + 1) };
    term.write(text);
    showAskBar(text);
  });
}

function finishAsk(value) {
  const ask = pendingAsk;
  if (!ask) return;
  pendingAsk = null;
  updateMobileBarForMode(currentMode);
  ask.resolve(value);
}

function handleAskInput(data) {
  const ask = pendingAsk;
  if (data === "\r") {
    term.write("\r\n");
    finishAsk(ask.buffer);
    return;
  }
  if (data === "\x03" || data === "\x1b") {
    term.write("^C\r\n");
    finishAsk(null);
    return;
  }
  if (data === "\u007F" || data === "\b") {
    if (ask.buffer.length > 0) {
      const chars = Array.from(ask.buffer);
      chars.pop();
      ask.buffer = chars.join("");
      term.write(`\r\x1b[K${ask.lastLine}${ask.buffer}`);
    }
    return;
  }
  if (data.startsWith("\x1b")) return; // arrows and other keys do nothing here
  const clean = data.replace(/[\r\n]+/g, " ").replace(/[\x00-\x1f\x7f]/g, "");
  if (clean) {
    ask.buffer += clean;
    term.write(clean);
  }
}

// Keys typed while a command is running are kept here and replayed in order afterwards
const pendingInput = [];
let drainingInput = false;

async function drainPendingInput() {
  if (drainingInput) return;
  drainingInput = true;
  try {
    while (pendingInput.length > 0) {
      if (currentMode !== TerminalMode.SHELL) {
        // A command switched to focus/dashboard mode: don't feed it stray keys
        pendingInput.length = 0;
        break;
      }
      await handleTerminalInput(pendingInput.shift(), true);
    }
  } finally {
    drainingInput = false;
  }
}

async function handleTerminalInput(data, fromQueue = false) {
  unlockAudioGesture();

  // Mode A: HTOP Dashboard Mode Key Handling
  if (currentMode === TerminalMode.TOP) {
    if (data === "q" || data === "Q" || data === "\x1b" || data === "\x03") {
      exitTopDashboard();
    }
    return;
  }

  // Mode A2: FOCUS Mode Key Handling
  if (currentMode === TerminalMode.FOCUS) {
    if (data === " " || data === "p" || data === "P") {
      if (activeFocusSession) {
        activeFocusSession.isPaused = !activeFocusSession.isPaused;
        pauseAmbient(activeFocusSession.isPaused);
        playTone("click");
        renderFocusSessionFrame();
      }
      return;
    }
    if (data === "n" || data === "N") {
      toggleFocusNoise();
      return;
    }
    if (data === "d" || data === "D") {
      if (activeFocusSession && pyodide) {
        const tid = activeFocusSession.id;
        await exitFocusMode(); // saves the focus time first, so today's stats include it
        try {
          const res = await pyodide.runPythonAsync(`cli_done([${JSON.stringify(tid)}])`);
          term.writeln(`\r\n${res.replace(/\n/g, "\r\n")}`);
          term.writeln("\x1b[1;32m[★] Focus session completed triumphantly!\x1b[0m");
          playTone("done");
        } catch (e) {
          term.writeln(`\r\nError completing task: ${e.message}`);
        }
        renderPrompt();
      }
      return;
    }
    if (data === "+" || data === "=") {
      const now = (typeof performance !== "undefined" && performance.now) ? performance.now() : Date.now();
      if (now - lastTimerAdjustTime < 180) return;
      lastTimerAdjustTime = now;

      if (activeFocusSession) {
        const step = activeFocusSession.stepSec || 300;
        activeFocusSession.totalSec += step;
        activeFocusSession.remainingSec += step;
        playTone("step_up");
        if (!focusInterval && !activeFocusSession.isPaused && activeFocusSession.remainingSec > 0) {
          startFocusInterval();
        }
        renderFocusSessionFrame();
      }
      return;
    }
    if (data === "-" || data === "_") {
      const now = (typeof performance !== "undefined" && performance.now) ? performance.now() : Date.now();
      if (now - lastTimerAdjustTime < 180) return;
      lastTimerAdjustTime = now;

      if (activeFocusSession) {
        const step = activeFocusSession.stepSec || 300;
        const maxDeduct = Math.max(0, activeFocusSession.remainingSec - 5);
        const actualDeduct = Math.min(step, maxDeduct);
        if (actualDeduct > 0) {
          activeFocusSession.remainingSec -= actualDeduct;
          activeFocusSession.totalSec = Math.max(
            activeFocusSession.elapsedSec + activeFocusSession.remainingSec,
            activeFocusSession.totalSec - actualDeduct
          );
          playTone("step_down");
          renderFocusSessionFrame();
        }
      }
      return;
    }
    if (data === "q" || data === "Q" || data === "\x1b" || data === "\x03") {
      exitFocusMode();
      return;
    }
    return;
  }

  // A running command asked a question: these keys are the answer
  if (pendingAsk && !fromQueue) {
    handleAskInput(data);
    return;
  }

  // Still starting up, a command is running, or queued keys are being replayed: queue this key
  // (it runs once the shell is ready / the command has finished)
  if ((!shellReady || isCommandRunning || drainingInput) && !fromQueue) {
    if (printing) printSkip = true; // a key press shows the rest of the output at once
    if (pendingInput.length < 2000) pendingInput.push(data);
    return;
  }

  // Mode B: Shell REPL Mode Key Handling

  // 1. Arrow Keys
  // Up Arrow: \x1b[A
  if (data === "\x1b[A") {
    if (commandHistory.length > 0) {
      if (historyIndex === -1) {
        draftBuffer = inputBuffer;
        historyIndex = commandHistory.length - 1;
      } else if (historyIndex > 0) {
        historyIndex--;
      }
      setCommandLine(commandHistory[historyIndex]);
    }
    return;
  }

  // Down Arrow: \x1b[B
  if (data === "\x1b[B") {
    if (historyIndex !== -1) {
      if (historyIndex < commandHistory.length - 1) {
        historyIndex++;
        setCommandLine(commandHistory[historyIndex]);
      } else {
        historyIndex = -1;
        setCommandLine(draftBuffer);
      }
    }
    return;
  }

  // Left Arrow: \x1b[D
  if (data === "\x1b[D") {
    if (cursorIndex > 0) {
      cursorIndex--;
      term.write("\x1b[D");
    }
    return;
  }

  // Right Arrow: \x1b[C
  if (data === "\x1b[C") {
    if (cursorIndex < inputBuffer.length) {
      cursorIndex++;
      term.write("\x1b[C");
    }
    return;
  }

  // 1b. Line editing keys (readline-style)
  // Home / Ctrl+A: start of line
  if (data === "\x1b[H" || data === "\x1b[1~" || data === "\x1bOH" || data === "\x01") {
    cursorIndex = 0;
    redrawInputLine();
    return;
  }
  // End / Ctrl+E: end of line
  if (data === "\x1b[F" || data === "\x1b[4~" || data === "\x1bOF" || data === "\x05") {
    cursorIndex = inputBuffer.length;
    redrawInputLine();
    return;
  }
  // Ctrl+Left / Alt+B: previous word
  if (data === "\x1b[1;5D" || data === "\x1bb") {
    cursorIndex = previousWordStart(inputBuffer, cursorIndex);
    redrawInputLine();
    return;
  }
  // Ctrl+Right / Alt+F: next word
  if (data === "\x1b[1;5C" || data === "\x1bf") {
    cursorIndex = nextWordEnd(inputBuffer, cursorIndex);
    redrawInputLine();
    return;
  }
  // Delete: remove the character under the cursor
  if (data === "\x1b[3~") {
    if (cursorIndex < inputBuffer.length) {
      inputBuffer = inputBuffer.slice(0, cursorIndex) + inputBuffer.slice(cursorIndex + 1);
      redrawInputLine();
    }
    return;
  }
  // Ctrl+W / Alt+Backspace: delete the word before the cursor
  if (data === "\x17" || data === "\x1b\x7f" || data === "\x1b\b") {
    const start = previousWordStart(inputBuffer, cursorIndex);
    inputBuffer = inputBuffer.slice(0, start) + inputBuffer.slice(cursorIndex);
    cursorIndex = start;
    redrawInputLine();
    return;
  }
  // Ctrl+U: delete everything before the cursor
  if (data === "\x15") {
    inputBuffer = inputBuffer.slice(cursorIndex);
    cursorIndex = 0;
    redrawInputLine();
    return;
  }
  // Ctrl+K: delete everything after the cursor
  if (data === "\x0b") {
    inputBuffer = inputBuffer.slice(0, cursorIndex);
    redrawInputLine();
    return;
  }

  // 2. Tab Autocompletion: \t (\x09)
  if (data === "\t") {
    try {
      const escaped = JSON.stringify(inputBuffer);
      const resRaw = await pyodide.runPythonAsync(`get_autocomplete_suggestions(${escaped})`);
      const matches = JSON.parse(resRaw);

      if (matches.length === 1) {
        // Single match -> Complete inline
        const completedWord = matches[0];
        const beforeCursor = inputBuffer.slice(0, cursorIndex);
        const afterCursor = inputBuffer.slice(cursorIndex);
        const tokens = beforeCursor.trimStart().split(/\s+/);
        if (tokens.length <= 1) {
          setCommandLine(completedWord + " " + afterCursor.trimStart());
        } else {
          tokens[tokens.length - 1] = completedWord;
          const newBefore = (beforeCursor.startsWith(" ") ? " " : "") + tokens.join(" ") + " ";
          setCommandLine(newBefore + afterCursor.trimStart());
        }
      } else if (matches.length > 1) {
        // Multiple matches -> Print candidates and restore prompt
        term.writeln(`\r\n\x1b[90m${matches.join("   ")}\x1b[0m`);
        renderPrompt();
        term.write(inputBuffer);
        if (cursorIndex < inputBuffer.length) {
          term.write(`\x1b[${inputBuffer.length - cursorIndex}D`);
        }
      }
    } catch (e) {
      // Ignore tab errors
    }
    return;
  }

  // 3. Ctrl+C: Cancel active buffer (\x03)
  if (data === "\x03") {
    inputBuffer = "";
    cursorIndex = 0;
    historyIndex = -1;
    closeIdPicker();
    term.writeln("^C");
    renderPrompt();
    return;
  }

  // 4. Ctrl+L: Clear screen (\x0c)
  if (data === "\x0c") {
    term.clear();
    renderPrompt();
    term.write(inputBuffer);
    return;
  }

  // 5. Backspace: \u007F or \b (with surrogate pair & wide-character clean redraw)
  if (data === "\u007F" || data === "\b") {
    if (cursorIndex > 0) {
      let delCount = 1;
      if (cursorIndex >= 2) {
        const prevCode = inputBuffer.charCodeAt(cursorIndex - 1);
        const leadingCode = inputBuffer.charCodeAt(cursorIndex - 2);
        if (prevCode >= 0xDC00 && prevCode <= 0xDFFF && leadingCode >= 0xD800 && leadingCode <= 0xDBFF) {
          delCount = 2;
        }
      }
      inputBuffer = inputBuffer.slice(0, cursorIndex - delCount) + inputBuffer.slice(cursorIndex);
      cursorIndex -= delCount;

      redrawInputLine();
    }
    return;
  }

  // 6. Enter Key: \r (commands never overlap: keys typed meanwhile are queued above)
  if (data === "\r") {
    term.writeln("");
    const command = inputBuffer.trim();
    inputBuffer = "";
    cursorIndex = 0;
    historyIndex = -1;
    closeIdPicker();

    if (command.length > 0) {
      // Append to history (saved across reloads) if not a repeat of the last command
      rememberCommand(command);

      isCommandRunning = true;
      try {
        const escaped = JSON.stringify(command);
        const result = await pyodide.runPythonAsync(`handle_command(${escaped})`);
        if (result === "__CLEAR_SCREEN__") {
          clearLineFades();
          term.clear();
          fxFadeIn();
        } else if (result) {
          if (ERROR_OUTPUT_RE.test(stripAnsi(String(result)).trimStart())) fxShake();
          await printOutput(String(result));
        }
      } catch (err) {
        term.writeln(`\x1b[31mExecution error: ${err.message}\x1b[0m`);
        fxShake();
        playTone("fail");
      } finally {
        isCommandRunning = false;
      }
    }

    if (currentMode === TerminalMode.SHELL) {
      renderPrompt();
    }
    if (!fromQueue) await drainPendingInput();
    return;
  }

  // 7. Printable Characters & Multi-character Pastes (sanitizes embedded newlines)
  if (!data.startsWith("\x1b") && data !== "\r" && data !== "\n") {
    const sanitized = data.replace(/[\r\n]+/g, " ");
    if (sanitized.length > 0) {
      inputBuffer = inputBuffer.slice(0, cursorIndex) + sanitized + inputBuffer.slice(cursorIndex);
      cursorIndex += sanitized.length;
      term.write(sanitized);
      if (cursorIndex < inputBuffer.length) {
        term.write(inputBuffer.slice(cursorIndex));
        term.write(`\x1b[${inputBuffer.length - cursorIndex}D`);
      }
    }
  }
}
term.onData(handleTerminalInput);
