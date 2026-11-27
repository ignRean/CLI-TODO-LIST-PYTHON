// ============================================================================
// PyTodo web client: js/state.js
// Shared shell state (mode, input line, history) and saved preferences (text size, reduced motion).
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// --- Shell State, Key History & Modes ---
const TerminalMode = {
  SHELL: "SHELL",
  TOP: "TOP",
  FOCUS: "FOCUS"
};

let currentMode = TerminalMode.SHELL;
let pyodide = null;
let inputBuffer = "";
let cursorIndex = 0;
// Command history is kept across reloads (last 100 commands, per browser).
const HISTORY_STORAGE_KEY = "py_todo_cmd_history";
const HISTORY_MAX = 100;
function loadCommandHistory() {
  try {
    const parsed = JSON.parse(window.localStorage.getItem(HISTORY_STORAGE_KEY) || "[]");
    return Array.isArray(parsed) ? parsed.filter((c) => typeof c === "string").slice(-HISTORY_MAX) : [];
  } catch (e) {
    return [];
  }
}
const commandHistory = loadCommandHistory();
function rememberCommand(command) {
  if (commandHistory.length > 0 && commandHistory[commandHistory.length - 1] === command) return;
  commandHistory.push(command);
  if (commandHistory.length > HISTORY_MAX) commandHistory.splice(0, commandHistory.length - HISTORY_MAX);
  try {
    // Long lines (e.g. pasted import JSON) stay in this session's history but aren't saved
    const saved = commandHistory.filter((c) => c.length <= 500);
    window.localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(saved));
  } catch (e) {}
}
let historyIndex = -1;
let draftBuffer = "";
let syncStatus = navigator.onLine ? "SYNCED" : "OFFLINE";
let topDashboardInterval = null;
let promptTickerInterval = null;
let activeFocusSession = null;
let focusInterval = null;
let lastKnownDate = new Date().toLocaleDateString("en-CA");
let lastTimerAdjustTime = 0;
let isCommandRunning = false;
let idPickerActive = false;
// True once boot has printed its messages and the first prompt; the live banner only redraws after that
let shellReady = false;

const PROMPT_STR = "\x1b[1;36mtodo>\x1b[0m ";

// Accessibility: honour the OS "reduce motion" setting
const prefersReducedMotion = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);

// Text size (config fontsize): 10 - 24px, default 13.5px
const FONT_SIZE_KEY = "py_todo_font_size";
const DEFAULT_FONT_SIZE = 13.5;
function getSavedFontSize() {
  try {
    const val = parseFloat(window.localStorage.getItem(FONT_SIZE_KEY));
    if (!isNaN(val) && val >= 10 && val <= 24) return val;
  } catch (e) {}
  return DEFAULT_FONT_SIZE;
}
