// ============================================================================
// PyTodo web client: js/themes.js
// Colour themes for the terminal and page, and applying them.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// --- 2. Virtual Terminal Display & Multi-Theme Setup ---
const THEMES = {
  classic: {
    name: "Classic Stealth",
    xterm: {
      background: "#000000",
      foreground: "#f0f6fc",
      cursor: "#58a6ff",
      selectionBackground: "#264f78",
      black: "#010409",
      red: "#ff857f",
      green: "#3fb950",
      yellow: "#f2cc60",
      blue: "#58a6ff",
      magenta: "#bc8cff",
      cyan: "#39c5cf",
      white: "#f0f6fc",
      brightBlack: "#6e7681"
    },
    css: {
      "--term-bg": "#000000",
      "--bar-bg": "#0d1117",
      "--bar-border": "#30363d",
      "--key-bg": "#161b22",
      "--key-border": "#30363d",
      "--key-text": "#c9d1d9",
      "--theme-color": "#000000"
    }
  },
  matrix: {
    name: "Matrix Neon",
    xterm: {
      background: "#050d08",
      foreground: "#00ff66",
      cursor: "#00ff66",
      selectionBackground: "#003b14",
      black: "#030a05",
      red: "#ff5555",
      green: "#00ff66",
      yellow: "#a6e22e",
      blue: "#00cc66",
      magenta: "#00ffaa",
      cyan: "#50fa7b",
      white: "#e6ffe6",
      brightBlack: "#1e4a27"
    },
    css: {
      "--term-bg": "#050d08",
      "--bar-bg": "#08160d",
      "--bar-border": "rgba(0, 255, 102, 0.25)",
      "--key-bg": "#0d2215",
      "--key-border": "rgba(0, 255, 102, 0.35)",
      "--key-text": "#00ff66",
      "--theme-color": "#050d08"
    }
  },
  cyberpunk: {
    name: "Cyberpunk Volt",
    xterm: {
      background: "#0f051d",
      foreground: "#ffee00",
      cursor: "#00f0ff",
      selectionBackground: "#3a105f",
      black: "#0a0214",
      red: "#ff0055",
      green: "#00ff9f",
      yellow: "#ffee00",
      blue: "#00f0ff",
      magenta: "#ff007f",
      cyan: "#00e5ff",
      white: "#fefefe",
      brightBlack: "#5c277a"
    },
    css: {
      "--term-bg": "#0f051d",
      "--bar-bg": "#1a0a33",
      "--bar-border": "rgba(255, 0, 127, 0.35)",
      "--key-bg": "#260e4a",
      "--key-border": "rgba(0, 240, 255, 0.4)",
      "--key-text": "#ffee00",
      "--theme-color": "#0f051d"
    }
  },
  dracula: {
    name: "Dracula Night",
    xterm: {
      background: "#282a36",
      foreground: "#f8f8f2",
      cursor: "#ff79c6",
      selectionBackground: "#44475a",
      black: "#21222c",
      red: "#ff5555",
      green: "#50fa7b",
      yellow: "#f1fa8c",
      blue: "#bd93f9",
      magenta: "#ff79c6",
      cyan: "#8be9fd",
      white: "#f8f8f2",
      brightBlack: "#6272a4"
    },
    css: {
      "--term-bg": "#282a36",
      "--bar-bg": "#1e1f29",
      "--bar-border": "#44475a",
      "--key-bg": "#343746",
      "--key-border": "#6272a4",
      "--key-text": "#f8f8f2",
      "--theme-color": "#282a36"
    }
  },
  nord: {
    name: "Nord Arctic",
    xterm: {
      background: "#2e3440",
      foreground: "#eceff4",
      cursor: "#88c0d0",
      selectionBackground: "#434c5e",
      black: "#3b4252",
      red: "#bf616a",
      green: "#a3be8c",
      yellow: "#ebcb8b",
      blue: "#81a1c1",
      magenta: "#b48ead",
      cyan: "#88c0d0",
      white: "#e5e9f0",
      brightBlack: "#4c566a"
    },
    css: {
      "--term-bg": "#2e3440",
      "--bar-bg": "#242933",
      "--bar-border": "#434c5e",
      "--key-bg": "#3b4252",
      "--key-border": "#4c566a",
      "--key-text": "#eceff4",
      "--theme-color": "#2e3440"
    }
  },
  monokai: {
    name: "Monokai Pro",
    xterm: {
      background: "#272822",
      foreground: "#f8f8f2",
      cursor: "#f92672",
      selectionBackground: "#49483e",
      black: "#1e1f1c",
      red: "#f92672",
      green: "#a6e22e",
      yellow: "#e6db74",
      blue: "#66d9ef",
      magenta: "#ae81ff",
      cyan: "#a1efe4",
      white: "#f8f8f2",
      brightBlack: "#75715e"
    },
    css: {
      "--term-bg": "#272822",
      "--bar-bg": "#1e1f1c",
      "--bar-border": "#49483e",
      "--key-bg": "#3e3d32",
      "--key-border": "#75715e",
      "--key-text": "#f8f8f2",
      "--theme-color": "#272822"
    }
  },
  solarized: {
    name: "Solarized Teal",
    xterm: {
      background: "#002b36",
      foreground: "#93a1a1",
      cursor: "#268bd2",
      selectionBackground: "#073642",
      black: "#073642",
      red: "#dc322f",
      green: "#859900",
      yellow: "#b58900",
      blue: "#268bd2",
      magenta: "#d33682",
      cyan: "#2aa198",
      white: "#eee8d5",
      brightBlack: "#586e75"
    },
    css: {
      "--term-bg": "#002b36",
      "--bar-bg": "#073642",
      "--bar-border": "#586e75",
      "--key-bg": "#0a404f",
      "--key-border": "#657b83",
      "--key-text": "#93a1a1",
      "--theme-color": "#002b36"
    }
  }
};

function getActiveThemeName() {
  const saved = window.localStorage.getItem("py_todo_theme");
  return (saved && THEMES[saved]) ? saved : "classic";
}

function applyTheme(name) {
  const themeKey = THEMES[name] ? name : "classic";
  const def = THEMES[themeKey];
  window.localStorage.setItem("py_todo_theme", themeKey);

  // 1. Update xterm options live (no canvas reconstruction)
  if (window.term && window.term.options) {
    window.term.options.theme = def.xterm;
  }

  // 2. Sync CSS custom properties across root, mobile bar & layout
  const root = document.documentElement;
  for (const [prop, val] of Object.entries(def.css)) {
    root.style.setProperty(prop, val);
  }

  // 3. Update PWA meta theme-color for mobile status bars
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme && def.css["--theme-color"]) {
    metaTheme.setAttribute("content", def.css["--theme-color"]);
  }

  return themeKey;
}
