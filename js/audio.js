// ============================================================================
// PyTodo web client: js/audio.js
// 8-bit sound effects generated with the Web Audio API.
// Loaded as a plain <script> in the order listed in index.html; all files share one global scope.
// ============================================================================

// --- 3. Web Audio API — Zero-Asset 8-Bit Retro Audio Engine ---
let audioCtx = null;
let activeAudioVoice = null;

function getAudioContext() {
  if (!audioCtx) {
    const AudioClass = window.AudioContext || window.webkitAudioContext;
    if (AudioClass) {
      audioCtx = new AudioClass();
    }
  }
  return audioCtx;
}

// Transparently unlock audio on user's first physical interaction
function unlockAudioGesture() {
  const ctx = getAudioContext();
  if (ctx && ctx.state === "suspended") {
    ctx.resume().catch(() => {});
  }
}
["keydown", "click", "touchstart"].forEach((evt) => {
  window.addEventListener(evt, unlockAudioGesture, { passive: true, once: true });
});

function isSoundGloballyEnabled() {
  try {
    return window.localStorage.getItem("py_sound_enabled") !== "false";
  } catch (e) {
    return true;
  }
}

function playTone(soundType) {
  if (!isSoundGloballyEnabled()) return;
  const validSounds = [
    "done", "subtask", "fail", "wipe",
    "add", "rm", "undone", "alarm", "celebration", "streak",
    "revive", "click", "step_up", "step_down", "theme", "boot", "freeze"
  ];
  if (!validSounds.includes(soundType)) return;
  try {
    const ctx = getAudioContext();
    if (!ctx) return;

    const executeSound = () => {
      const now = ctx.currentTime;

      // Monophonic voice stealing: fade out prior voice over 8ms to prevent polyphonic DAC clipping
      if (activeAudioVoice) {
        try {
          activeAudioVoice.gain.gain.cancelScheduledValues(now);
          activeAudioVoice.gain.gain.linearRampToValueAtTime(0.0001, now + 0.008);
          activeAudioVoice.osc.stop(now + 0.009);
        } catch (err) {}
      }

      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.connect(gain);
      gain.connect(ctx.destination);
      activeAudioVoice = { osc, gain };

      if (soundType === "boot") {
        // Retro 8-bit System Power-On Chime: Crisp triad arpeggio C5 (523Hz) -> G5 (784Hz) -> C6 (1046Hz)
        osc.type = "square";
        gain.gain.setValueAtTime(0.08, now);
        osc.frequency.setValueAtTime(523.25, now);
        osc.frequency.setValueAtTime(783.99, now + 0.09);
        osc.frequency.setValueAtTime(1046.50, now + 0.18);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.42);
        osc.start(now);
        osc.stop(now + 0.42);
      } else if (soundType === "done") {
        // Upbeat retro arcade arpeggio: E5 (659Hz) -> G#5 (831Hz) -> B5 (988Hz) -> E6 (1319Hz)
        osc.type = "square";
        osc.frequency.setValueAtTime(659.25, now);
        osc.frequency.setValueAtTime(830.61, now + 0.06);
        osc.frequency.setValueAtTime(987.77, now + 0.12);
        osc.frequency.setValueAtTime(1318.51, now + 0.18);
        gain.gain.setValueAtTime(0.08, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.32);
        osc.start(now);
        osc.stop(now + 0.32);
      } else if (soundType === "subtask") {
        // High dual-tone chirp: A5 (880Hz) -> E6 (1319Hz)
        osc.type = "triangle";
        osc.frequency.setValueAtTime(880, now);
        osc.frequency.setValueAtTime(1318.51, now + 0.05);
        gain.gain.setValueAtTime(0.08, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.18);
        osc.start(now);
        osc.stop(now + 0.18);
      } else if (soundType === "fail") {
        // Low descending buzz: 180Hz -> 90Hz
        osc.type = "sawtooth";
        osc.frequency.setValueAtTime(180, now);
        osc.frequency.exponentialRampToValueAtTime(90, now + 0.22);
        gain.gain.setValueAtTime(0.1, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.22);
        osc.start(now);
        osc.stop(now + 0.22);
      } else if (soundType === "wipe") {
        // Descending 8-bit game-over arpeggio: C4 (261Hz) -> G3 (196Hz) -> E3 (164Hz) -> C3 (130Hz)
        osc.type = "sawtooth";
        osc.frequency.setValueAtTime(261.63, now);
        osc.frequency.setValueAtTime(196.00, now + 0.1);
        osc.frequency.setValueAtTime(164.81, now + 0.2);
        osc.frequency.setValueAtTime(130.81, now + 0.3);
        gain.gain.setValueAtTime(0.12, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.55);
        osc.start(now);
        osc.stop(now + 0.55);
      } else if (soundType === "add") {
        // Crisp Ascending Pop: 440Hz -> 880Hz -> 1175Hz
        osc.type = "triangle";
        osc.frequency.setValueAtTime(440.00, now);
        osc.frequency.exponentialRampToValueAtTime(880.00, now + 0.04);
        osc.frequency.setValueAtTime(1174.66, now + 0.05);
        gain.gain.setValueAtTime(0.09, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.085);
        osc.start(now);
        osc.stop(now + 0.085);
      } else if (soundType === "rm") {
        // Crunchy Downward Whoosh / Drop: 240Hz -> 60Hz
        osc.type = "sawtooth";
        osc.frequency.setValueAtTime(240.00, now);
        osc.frequency.exponentialRampToValueAtTime(60.00, now + 0.12);
        gain.gain.setValueAtTime(0.09, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.12);
        osc.start(now);
        osc.stop(now + 0.12);
      } else if (soundType === "undone") {
        // Springy Rubber-Band "Boing": 880Hz -> 330Hz -> 587Hz -> 440Hz
        osc.type = "sine";
        osc.frequency.setValueAtTime(880.00, now);
        osc.frequency.exponentialRampToValueAtTime(330.00, now + 0.06);
        osc.frequency.exponentialRampToValueAtTime(587.33, now + 0.11);
        osc.frequency.exponentialRampToValueAtTime(440.00, now + 0.16);
        gain.gain.setValueAtTime(0.09, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.16);
        osc.start(now);
        osc.stop(now + 0.16);
      } else if (soundType === "alarm") {
        // 3-Pulse Resonant Pomodoro Gong: C4 -> E4 -> C5
        osc.type = "triangle";
        osc.frequency.setValueAtTime(261.63, now);
        osc.frequency.setValueAtTime(329.63, now + 0.32);
        osc.frequency.setValueAtTime(523.25, now + 0.64);
        gain.gain.setValueAtTime(0.12, now);
        gain.gain.exponentialRampToValueAtTime(0.005, now + 0.30);
        gain.gain.setValueAtTime(0.13, now + 0.32);
        gain.gain.exponentialRampToValueAtTime(0.005, now + 0.62);
        gain.gain.setValueAtTime(0.15, now + 0.64);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 1.40);
        osc.start(now);
        osc.stop(now + 1.40);
      } else if (soundType === "celebration") {
        // 100% Board Clear Victory Fanfare: C5 -> E5 -> G5 -> B5 -> C6 -> E6
        osc.type = "square";
        osc.frequency.setValueAtTime(523.25, now);
        osc.frequency.setValueAtTime(659.25, now + 0.08);
        osc.frequency.setValueAtTime(783.99, now + 0.16);
        osc.frequency.setValueAtTime(987.77, now + 0.24);
        osc.frequency.setValueAtTime(1046.50, now + 0.32);
        osc.frequency.setValueAtTime(1318.51, now + 0.44);
        gain.gain.setValueAtTime(0.08, now);
        gain.gain.setValueAtTime(0.11, now + 0.32);
        gain.gain.setValueAtTime(0.12, now + 0.44);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.82);
        osc.start(now);
        osc.stop(now + 0.82);
      } else if (soundType === "streak") {
        // Ascending Brass Square Wave Fanfare with Triumph Vibrato: F4 -> A4 -> C5 -> F5 -> A5 (flutter)
        osc.type = "square";
        osc.frequency.setValueAtTime(349.23, now);
        osc.frequency.setValueAtTime(440.00, now + 0.09);
        osc.frequency.setValueAtTime(523.25, now + 0.18);
        osc.frequency.setValueAtTime(698.46, now + 0.27);
        osc.frequency.setValueAtTime(880.00, now + 0.41);
        osc.frequency.setValueAtTime(888.00, now + 0.46);
        osc.frequency.setValueAtTime(880.00, now + 0.51);
        osc.frequency.setValueAtTime(888.00, now + 0.56);
        osc.frequency.setValueAtTime(880.00, now + 0.61);
        gain.gain.setValueAtTime(0.08, now);
        gain.gain.setValueAtTime(0.11, now + 0.27);
        gain.gain.setValueAtTime(0.12, now + 0.41);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.72);
        osc.start(now);
        osc.stop(now + 0.72);
      } else if (soundType === "revive") {
        // Phoenix Resurrection 1-Up: C4 -> E4 -> G4 -> C6
        osc.type = "triangle";
        osc.frequency.setValueAtTime(261.63, now);
        osc.frequency.setValueAtTime(329.63, now + 0.07);
        osc.frequency.setValueAtTime(392.00, now + 0.14);
        osc.frequency.setValueAtTime(1046.50, now + 0.21);
        gain.gain.setValueAtTime(0.09, now);
        gain.gain.linearRampToValueAtTime(0.11, now + 0.21);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.42);
        osc.start(now);
        osc.stop(now + 0.42);
      } else if (soundType === "click") {
        // Stopwatch Pause/Resume Click: 1200Hz
        osc.type = "triangle";
        osc.frequency.setValueAtTime(1200.00, now);
        gain.gain.setValueAtTime(0.07, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.02);
        osc.start(now);
        osc.stop(now + 0.02);
      } else if (soundType === "step_up") {
        // High micro click for +: 1500Hz
        osc.type = "sine";
        osc.frequency.setValueAtTime(1500.00, now);
        gain.gain.setValueAtTime(0.06, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.028);
        osc.start(now);
        osc.stop(now + 0.028);
      } else if (soundType === "step_down") {
        // Low micro click for -: 800Hz
        osc.type = "sine";
        osc.frequency.setValueAtTime(800.00, now);
        gain.gain.setValueAtTime(0.06, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.028);
        osc.start(now);
        osc.stop(now + 0.028);
      } else if (soundType === "freeze") {
        // Icy shimmer for 'freeze': quick high triangle notes falling E7 -> B6 -> E6
        osc.type = "triangle";
        osc.frequency.setValueAtTime(2637.02, now);
        osc.frequency.setValueAtTime(1975.53, now + 0.07);
        osc.frequency.setValueAtTime(1318.51, now + 0.14);
        gain.gain.setValueAtTime(0.07, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.45);
        osc.start(now);
        osc.stop(now + 0.45);
      } else if (soundType === "theme") {
        // Sci-Fi Analog Filter Sweep: 300Hz -> 1200Hz -> 600Hz
        osc.type = "sawtooth";
        osc.frequency.setValueAtTime(300.00, now);
        osc.frequency.exponentialRampToValueAtTime(1200.00, now + 0.14);
        osc.frequency.exponentialRampToValueAtTime(600.00, now + 0.22);
        gain.gain.setValueAtTime(0.07, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.22);
        osc.start(now);
        osc.stop(now + 0.22);
      }

      osc.onended = () => {
        try {
          osc.disconnect();
          gain.disconnect();
          if (activeAudioVoice && activeAudioVoice.osc === osc) {
            activeAudioVoice = null;
          }
        } catch (err) {}
      };
    };

    if (ctx.state === "suspended") {
      ctx.resume().then(executeSound).catch(() => {});
    } else {
      executeSound();
    }
  } catch (e) {
    // Non-fatal: Audio failures should never block CLI commands
  }
}

// --- Focus background sound ('focus --noise', 'config focus.noise') ---
// Brown / pink / white noise or a soft clock tick, made from a looped 4-second buffer
// (no audio files). Quiet by design; it follows 'sound off'.
let ambientVoice = null; // { src, gain, level }

const AMBIENT_LEVELS = { brown: 0.16, pink: 0.1, white: 0.035, tick: 0.22 };

function makeAmbientBuffer(ctx, type) {
  const seconds = 4;
  const rate = ctx.sampleRate;
  const len = Math.floor(rate * seconds);
  const buf = ctx.createBuffer(1, len, rate);
  const d = buf.getChannelData(0);
  if (type === "tick") {
    // A short decaying 1.2 kHz "tok" at the start of every second
    const n = Math.floor(rate * 0.018);
    for (let s = 0; s < seconds; s++) {
      for (let i = 0; i < n; i++) {
        d[s * rate + i] = Math.sin((2 * Math.PI * 1200 * i) / rate) * Math.pow(1 - i / n, 4);
      }
    }
    return buf;
  }
  let last = 0, b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0;
  for (let i = 0; i < len; i++) {
    const white = Math.random() * 2 - 1;
    if (type === "brown") {
      last = (last + 0.02 * white) / 1.02;
      d[i] = last * 3.5;
    } else if (type === "pink") {
      // Paul Kellet's pink-noise filter
      b0 = 0.99886 * b0 + white * 0.0555179;
      b1 = 0.99332 * b1 + white * 0.0750759;
      b2 = 0.969 * b2 + white * 0.153852;
      b3 = 0.8665 * b3 + white * 0.3104856;
      b4 = 0.55 * b4 + white * 0.5329522;
      b5 = -0.7616 * b5 - white * 0.016898;
      d[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.11;
      b6 = white * 0.115926;
    } else {
      d[i] = white;
    }
  }
  // Make the end meet the start so the loop point doesn't click
  const drift = d[len - 1] - d[0];
  for (let i = 0; i < len; i++) d[i] -= (drift * i) / (len - 1);
  return buf;
}

// Starts the sound (fading in). Returns false if sound is off or audio isn't available.
function startAmbient(type) {
  stopAmbient(0.05);
  if (!AMBIENT_LEVELS[type] || !isSoundGloballyEnabled()) return false;
  const ctx = getAudioContext();
  if (!ctx) return false;
  try {
    const src = ctx.createBufferSource();
    src.buffer = makeAmbientBuffer(ctx, type);
    src.loop = true;
    const gain = ctx.createGain();
    const level = AMBIENT_LEVELS[type];
    gain.gain.setValueAtTime(0.0001, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(level, ctx.currentTime + 1.5);
    src.connect(gain);
    gain.connect(ctx.destination);
    src.start();
    ambientVoice = { src, gain, level };
    if (ctx.state === "suspended") ctx.resume().catch(() => {});
    return true;
  } catch (e) {
    ambientVoice = null;
    return false;
  }
}

function stopAmbient(fadeSec = 0.4) {
  const voice = ambientVoice;
  if (!voice) return;
  ambientVoice = null;
  try {
    const now = getAudioContext().currentTime;
    voice.gain.gain.cancelScheduledValues(now);
    voice.gain.gain.setValueAtTime(Math.max(0.0001, voice.gain.gain.value), now);
    voice.gain.gain.exponentialRampToValueAtTime(0.0001, now + fadeSec);
    voice.src.stop(now + fadeSec + 0.05);
    voice.src.onended = () => {
      try {
        voice.src.disconnect();
        voice.gain.disconnect();
      } catch (e) {}
    };
  } catch (e) {}
}

// Fades the sound out while the focus timer is paused, and back in when it resumes
function pauseAmbient(paused) {
  const voice = ambientVoice;
  if (!voice) return;
  try {
    const now = getAudioContext().currentTime;
    voice.gain.gain.cancelScheduledValues(now);
    voice.gain.gain.setValueAtTime(Math.max(0.0001, voice.gain.gain.value), now);
    voice.gain.gain.exponentialRampToValueAtTime(paused ? 0.0001 : voice.level, now + 0.3);
  } catch (e) {}
}
