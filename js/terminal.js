// ============================================================================
// PyTodo web client: js/terminal.js
// Creates the xterm.js terminal, fits it to the window and keeps it focused.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// Initial theme activation before terminal opens
const initialThemeKey = getActiveThemeName();
const term = new Terminal({
  cursorBlink: animationsEnabled(),
  cursorStyle: "block",
  scrollback: 500,
  theme: THEMES[initialThemeKey].xterm,
  fontFamily: 'ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", "DejaVu Sans Mono", monospace',
  fontSize: getSavedFontSize(),
  lineHeight: 1.2
});

const fitAddon = new FitAddon.FitAddon();
term.loadAddon(fitAddon);

const terminalContainer = document.getElementById("terminal-container");
const terminalElem = document.getElementById("terminal");
if (terminalElem) {
  terminalElem.innerHTML = "";
}
term.open(terminalElem);
window.term = term;
applyTheme(initialThemeKey);
let resizeRaf = null;
function handleViewportResize() {
  if (resizeRaf) cancelAnimationFrame(resizeRaf);
  resizeRaf = requestAnimationFrame(() => {
    if (window.innerWidth <= 768) {
      if (window.visualViewport && terminalContainer) {
        const vvHeight = window.visualViewport.height;
        const winHeight = window.innerHeight;
        terminalContainer.style.height = `${vvHeight}px`;
        window.scrollTo(0, 0);

        // Detect virtual keyboard deployment (visualViewport shrink > 120px)
        const isKeyboardOpen = (winHeight - vvHeight) > 120;
        document.body.classList.toggle("keyboard-active", isKeyboardOpen);
      }
    } else {
      if (terminalContainer) {
        terminalContainer.style.height = "";
      }
      document.body.classList.remove("keyboard-active");
    }
    if (fitAddon && term && terminalElem && terminalElem.clientWidth > 0) {
      try { fitAddon.fit(); } catch (e) {}
    }
    if (pyodide && currentMode === TerminalMode.SHELL && inputBuffer.length === 0) {
      updatePromptHeader();
    } else if (term) {
      term.scrollToBottom();
    }
  });
}

handleViewportResize();
term.focus();

window.addEventListener("resize", handleViewportResize);
if (window.visualViewport) {
  window.visualViewport.addEventListener("resize", handleViewportResize);
  window.visualViewport.addEventListener("scroll", handleViewportResize);
}

window.addEventListener("click", () => term.focus());
window.addEventListener("touchstart", (e) => {
  const bar = document.getElementById("mobile-bar");
  if (!bar || !bar.contains(e.target)) {
    term.focus();
  }
}, { passive: true });
