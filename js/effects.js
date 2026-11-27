// ============================================================================
// PyTodo web client: js/effects.js
// Motion & visual effects: line-by-line output with fades, glow/shake feedback, retro look toggles.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// --- Motion & visual effects (config animations / config retro) ---
// Animations default to on, or off when the OS asks for reduced motion; 'config animations on|off' overrides.
const ANIMATIONS_KEY = "py_todo_animations";
const RETRO_KEY = "py_todo_retro";

function animationsEnabled() {
  try {
    const saved = window.localStorage.getItem(ANIMATIONS_KEY);
    if (saved === "on") return true;
    if (saved === "off") return false;
  } catch (e) {}
  return !prefersReducedMotion;
}

function retroEnabled() {
  try {
    return window.localStorage.getItem(RETRO_KEY) === "on";
  } catch (e) {
    return false;
  }
}

// Body classes drive the CSS side: .no-motion turns every animation off, .retro adds the CRT look
function applyVisualPrefs() {
  const motion = animationsEnabled();
  document.body.classList.toggle("no-motion", !motion);
  document.body.classList.toggle("retro", retroEnabled());
  if (window.term && window.term.options) {
    window.term.options.cursorBlink = motion;
  }
}
applyVisualPrefs();

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Restarts a one-shot CSS animation class on an element
function replayClass(el, cls) {
  if (!el) return;
  el.classList.remove(cls);
  void el.offsetWidth; // force reflow so the animation starts again
  el.classList.add(cls);
  el.addEventListener("animationend", () => el.classList.remove(cls), { once: true });
}

// Whole-terminal fade-in after the screen content is swapped (clear, focus, top)
function fxFadeIn() {
  if (!animationsEnabled()) return;
  replayClass(document.getElementById("terminal"), "fx-fade-in");
}

// Soft glow around the terminal edge: "done" (green) or "celebrate" (bigger, all tasks done)
function fxGlow(kind) {
  if (!animationsEnabled()) return;
  replayClass(document.getElementById("terminal-container"), kind === "celebrate" ? "fx-celebrate" : "fx-glow");
}

// Small sideways shake for errors
function fxShake() {
  if (!animationsEnabled()) return;
  replayClass(document.getElementById("terminal-container"), "fx-shake");
}

// Per-line fade-in. Fades are tracked by buffer line (not screen row), so a line keeps
// fading correctly while newer lines scroll it upwards.
const FADE_MS = 170;
const lineFades = new Map(); // absolute buffer line -> start time
let fadeRaf = null;

function registerLineFade(absLine) {
  lineFades.set(absLine, performance.now());
  if (!fadeRaf) fadeRaf = requestAnimationFrame(stepLineFades);
}

function stepLineFades(now) {
  const rowsEl = document.querySelector("#terminal .xterm-rows");
  const viewportTop = term.buffer.active.viewportY;
  const faded = new Set();
  for (const [line, start] of lineFades) {
    const t = (now - start) / FADE_MS;
    if (t >= 1) {
      lineFades.delete(line);
      continue;
    }
    const row = line - viewportTop;
    if (rowsEl && row >= 0 && row < rowsEl.children.length) {
      const eased = 1 - Math.pow(1 - Math.max(0, t), 3);
      rowsEl.children[row].style.opacity = (0.1 + 0.9 * eased).toFixed(3);
      faded.add(row);
    }
  }
  if (rowsEl) {
    for (let r = 0; r < rowsEl.children.length; r++) {
      if (!faded.has(r) && rowsEl.children[r].style.opacity) rowsEl.children[r].style.opacity = "";
    }
  }
  fadeRaf = lineFades.size > 0 ? requestAnimationFrame(stepLineFades) : null;
}

function clearLineFades() {
  lineFades.clear();
  document.querySelectorAll("#terminal .xterm-rows > div").forEach((row) => { row.style.opacity = ""; });
}

// Writes one line and resolves (with its buffer line number) once xterm has parsed it
function writeLineAsync(line) {
  return new Promise((resolve) => {
    term.write(`${line}\r\n`, () => {
      const buf = term.buffer.active;
      resolve(buf.baseY + buf.cursorY - 1);
    });
  });
}

// ls progress bar: "[====>.....]" in green. Animated from empty when the numbers change.
const PROGRESS_BAR_RE = /(\x1b\[32m)(=*)>(\.*)(\x1b\[0m)/;
let lastProgressSignature = "";

async function animateProgressLine(line) {
  const m = line.match(PROGRESS_BAR_RE);
  const signature = stripAnsi(line).replace(/\|.*$/, "").trim(); // ignore the ticking time part
  if (!m || signature === lastProgressSignature) return false;
  lastProgressSignature = signature;
  const filled = m[2].length;
  const width = m[2].length + 1 + m[3].length;
  const frames = Math.min(12, Math.max(1, filled));
  for (let f = 0; f <= frames; f++) {
    if (printSkip) break;
    const n = Math.round((filled * f) / frames);
    const bar = "=".repeat(n) + ">" + ".".repeat(Math.max(0, width - n - 1));
    term.write(`\r\x1b[K${line.replace(PROGRESS_BAR_RE, `$1${bar}$4`)}`);
    await sleep(16);
  }
  term.write("\r\x1b[K");
  return true;
}

// Prints command output line by line (up to 12ms apart, about 0.3s at most in total;
// each write also takes a few ms). Any key pressed meanwhile sets printSkip and the rest appears at once.
let printing = false;
let printSkip = false;

async function printOutput(text) {
  const lines = String(text).split("\n");
  if (!animationsEnabled()) {
    term.writeln(lines.join("\r\n"));
    return;
  }
  printing = true;
  printSkip = false;
  const gap = Math.min(12, Math.max(0, Math.floor(280 / lines.length) - 4));
  try {
    for (let i = 0; i < lines.length; i++) {
      if (printSkip) {
        term.writeln(lines.slice(i).join("\r\n"));
        break;
      }
      if (i === 0) await animateProgressLine(lines[0]);
      const absLine = await writeLineAsync(lines[i]);
      registerLineFade(absLine);
      if (gap > 0 && i < lines.length - 1) await sleep(gap);
    }
  } finally {
    printing = false;
  }
}

// Visual feedback for outcomes the Python side reports through playSound()
function fxForSound(soundType) {
  if (soundType === "celebration") fxGlow("celebrate");
  else if (soundType === "done" || soundType === "subtask") fxGlow("done");
}

const ERROR_OUTPUT_RE = /^(Error|Unknown command|Syntax Error|Execution error|No help for|Can't undo|\[!\] OVERCOMMITMENT)/;
