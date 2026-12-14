# PyTodo CLI — Product Specification & Feature Roadmap

> **Core Philosophy**: A high-urgency, ephemeral terminal to-do system designed to eliminate procrastination through loss aversion, daily accountability, and automated cross-device synchronization.

---

## Table of Contents
- [1. Product Vision & Psychological Mechanics](#1-product-vision--psychological-mechanics)
- [2. User-Requested Core Features](#2-user-requested-core-features)
  - [2.1 Ephemeral Daily Lifecycle (Midnight Wipe)](#21-ephemeral-daily-lifecycle-midnight-wipe)
  - [2.2 Task Deadlines & Target Durations](#22-task-deadlines--target-durations)
  - [2.3 Subtask Hierarchy](#23-subtask-hierarchy)
  - [2.4 In-Place Task & Subtask Editing](#24-in-place-task--subtask-editing)
  - [2.5 Frictionless 8-Character Cross-Device Pairing](#25-frictionless-8-character-cross-device-pairing)
  - [2.6 Offline-First Storage & Automatic Background Sync](#26-offline-first-storage--automatic-background-sync)
- [3. Suggested Extended Features](#3-suggested-extended-features)
  - [3.1 Accountability & Punishment Mechanics](#31-accountability--punishment-mechanics)
  - [3.2 Visual Urgency & Live Telemetry](#32-visual-urgency--live-telemetry)
  - [3.3 Focus, Discipline & Anti-Overload Constraints](#33-focus-discipline--anti-overload-constraints)
  - [3.4 Terminal Ergonomics & Sensory Feedback](#34-terminal-ergonomics--sensory-feedback)
- [4. Technical Architecture & Data Model](#4-technical-architecture--data-model)
- [5. Feature Approval & Decision Checklist](#5-feature-approval--decision-checklist)

---

## 1. Product Vision & Psychological Mechanics

Traditional to-do apps act as digital graveyards for forgotten intentions; tasks roll over indefinitely, removing any consequence for delay.

**PyTodo CLI** treats each day as a closed, high-stakes sprint:
1. **Urgency by Design**: Every task has an inescapable expiration horizon: **midnight of the current day** (system time).
2. **Punishment / Loss Aversion**: Incomplete tasks do not roll over silently. They are either wiped or logged in a permanent tally of failed commitments.
3. **Frictionless Terminal Interface**: Runs in any browser as an instant PWA powered by WebAssembly Python (Pyodide) and xterm.js deployed live at [pytodo.netlify.app](https://pytodo.netlify.app).

---

## 2. User-Requested Core Features

### 2.1 Ephemeral Daily Lifecycle (Midnight Wipe)
* **Rule**: All tasks belong strictly to the current calendar date (`YYYY-MM-DD` in user's local system time).
* **Midnight Transition**:
  * On application boot and continuously via a background clock check, the system evaluates if the local calendar day has advanced.
  * If a date transition occurs, incomplete tasks from previous days are purged from the active view.
  * Optionally, failed tasks are recorded in an audit log (see [3.1](#31-accountability--punishment-mechanics)) before the active board resets to clean state for the new day.

### 2.2 Task Deadlines, Target Durations & Natural Language Parser
* **Syntax Support**:
  * **Natural Language (Frictionless `add`)**:
    * `add Finish presentation by 5pm for 45m` $\rightarrow$ Sets `due: 17:00`, `duration: 45m`
    * `add Team sync at 2:30pm` $\rightarrow$ Sets `due: 14:30`
    * `add Workout for 1h` $\rightarrow$ Sets `duration: 60m`
    * `add Deploy hotfix in 45m` $\rightarrow$ Sets relative deadline
    * `subtask 1 Review PR at 4pm for 20m` $\rightarrow$ Sets subtask deadline and duration
  * **Explicit POSIX Flags**:
    * Absolute Deadline: `add "Write documentation" --due 18:30` (or `by 6pm`)
    * Estimated Duration: `add "Workout" --duration 45m`
  * **Precedence**: Explicit flags strictly take precedence over natural language heuristics.
* **Display in `ls`**:
  * Shows remaining time or exact deadline next to the task and subtasks.
  * Dynamic color grading (dual percentage progression with absolute ceilings: calm green, yellow warning, orange urgent, blinking red critical).

### 2.3 Subtask Hierarchy
* **Concept**: Any primary task can hold multiple subordinate checkpoints.
* **CLI Representation**:
  * Indented hierarchical tree under the parent in `ls`:
    ```text
    ID        STATUS   SYNC  TASK
    ---------------------------------------------
    b1c8e2    [TODO]    ✔    Prepare Quarterly Report [1/3 done]
      ├─ b1c8e2.1  [DONE]  ✔  Gather analytics data
      ├─ b1c8e2.2  [TODO]  ✔  Draft executive summary (Due 16:00)
      └─ b1c8e2.3  [TODO]  ✔  Slide deck export
    ```
* **Completion Mechanics**:
  * Marking a subtask done: `done b1c8e2.1`.
  * Marking the parent done: Prompts confirmation or automatically marks all subtasks complete.

### 2.4 In-Place Task & Subtask Editing
* **Command**: `edit <id> [options]`
* **Capabilities**:
  * Rename / change title: `edit b1c8e2 --title "New Title"`
  * Adjust or remove deadline: `edit b1c8e2 --due 20:00` or `edit b1c8e2 --clear-due`
  * Add a subtask: `edit b1c8e2 --add-sub "Review formatting"` (or dedicated `subtask add b1c8e2 "..."`)
  * Delete a subtask: `edit b1c8e2 --rm-sub 2` (or `subtask rm b1c8e2.2`)

### 2.5 Frictionless 8-Character Cross-Device Pairing
* **Eliminating Email/Password Friction**:
  * Users do not need an email or password to sync across devices.
  * A user can generate a cryptographically random, collision-resistant **8-character code** of letters and digits, leaving out look-alikes such as 0/O and 1/I (e.g., `link generate` -> `Your Key: 4F7K2Q9X`). Older 6-character codes still work.
  * On a second device (phone, laptop, tablet), running `link 4F7K2Q9X` instantly connects to that dataset.
* **Persistence**:
  * The link key is saved in `localStorage`.
  * Multi-tenant data isolation in Supabase is keyed to the pairing code.

### 2.6 Offline-First Storage & Automatic Background Sync
* **Zero Latency (Optimistic UI)**:
  * Commands write instantly to browser `localStorage` (0ms delay). The terminal never pauses waiting for network responses.
  * Mutated records are marked with `synced: false`.
* **Automatic Background Synchronization**:
  * **On Mutation**: Immediately triggers a debounced asynchronous push to Supabase in the background.
  * **On Reconnect**: Binds to `window.addEventListener('online')` to immediately flush pending sync queues when network connectivity is restored.
  * **Periodic Pull (Heartbeat)**: Periodically checks for changes made by other linked devices every 30–60 seconds.
  * **Conflict Resolution**: Last-Write-Wins (LWW) resolution based on UTC ISO-8601 timestamps (`updated_at`).
* **Status Badges**:
  * Prompt / header reflects connection status:
    * `[● SYNCED]` (All data backed up)
    * `[◐ SYNCING]` (Uploading / merging changes)
    * `[○ OFFLINE]` (Working locally; changes queued safely)

---

## 3. Suggested Extended Features

### 3.1 Accountability & Punishment Mechanics
* **The "Hall of Shame" / Graveyard (`shame` or `graveyard`)**:
  * When midnight wipes uncompleted tasks, they are moved to a graveyard ledger.
  * Running `shame` outputs an ASCII tombstone with the historical count and list of abandoned tasks, keeping past failures visible.
* **The Discipline Streak (`streak`)**:
  * Tracks consecutive days where 100% of tasks were completed before midnight.
  * If even one active task expires at midnight, the streak abruptly resets to 0 with a stark terminal alert.
* **"Admit Defeat" Penalty on Deletion (`giveup <id>`)**:
  * Users cannot quietly delete difficult tasks.
  * Attempting `rm <id>` requires using `giveup <id>` or typing a confirmation phrase (e.g., "I quit").
* **Emergency Mercy Token (`mercy <id>`)**:
  * Real-world emergencies happen. A user is allocated exactly **one** Mercy Token every 7 days.
  * Lets the user carry over a single task past midnight without breaking their streak.

### 3.2 Visual Urgency & Live Telemetry
* **Live Ticking Header / Prompt**:
  * Live countdown directly in the terminal prompt or banner:
    ```text
    [TODAY REMAINING: 03h 42m 15s] [TASKS: 3/5 DONE] [● SYNCED]
    todo>
    ```
* **Visual Task Aging (Color Heatmap in `ls`)**:
  * Normal (> 4 hours remaining): Calm Cyan / Green
  * Warning (< 2 hours remaining): Amber / Yellow `[DUE SOON]`
  * Critical (< 45 mins remaining): Blinking Bold Red `[URGENT: 32m LEFT]`
* **Live Dashboard Monitor (`top` or `watch`)**:
  * Fullscreen auto-updating dashboard (like Linux `htop`) displaying:
    * Day progress bar: `[====================>..........] 68% of Day Gone`
    * Completion progress bar: `[==========>....................] 33% Completed`
    * Real-time countdowns for all active tasks.

### 3.3 Focus, Discipline & Anti-Overload Constraints
* **The "Ivy Lee" Overcommitment Cap (Max 5–7 Tasks/Day)**:
  * Psychological limit: adding more than 6 tasks triggers a warning:
    `[!] OVERCOMMITMENT BLOCKED: Finish an existing task before adding more.`
* **Terminal Focus / Pomodoro Mode (`focus <id> [minutes]`)**:
  * Launches an interactive single-task focus screen with a ticking ASCII progress bar and an audio chime upon completion.

### 3.4 Terminal Ergonomics & Sensory Feedback
* **8-Bit Terminal Audio FX (Native Web Audio API)**:
  * Zero external audio files required (generated via oscillator waveforms).
  * Completion sound: Upbeat retro 8-bit arcade chime on `done`.
  * Midnight wipe sound: Low descending 8-bit buzzer.
  * Can be toggled on/off with `sound on/off`.
* **Command History & Tab Autocompletion**:
  * `Up` and `Down` arrow keys cycle through command history.
  * `Tab` key auto-completes task IDs and subtask IDs.

---

## 4. Technical Architecture & Data Model

### 4.1 Task Entity Schema
```json
{
  "id": "b1c8e2",
  "title": "Prepare Quarterly Report",
  "content": "Include revenue, churn, and team projections",
  "date": "2026-09-17",
  "due_time": "18:00",
  "duration_minutes": 90,
  "done": false,
  "created_at": "2026-09-17T12:00:00.000Z",
  "updated_at": "2026-09-17T12:30:00.000Z",
  "synced": true,
  "subtasks": [
    {
      "id": "b1c8e2.1",
      "title": "Gather analytics data",
      "done": true,
      "updated_at": "2026-09-17T12:15:00.000Z"
    },
    {
      "id": "b1c8e2.2",
      "title": "Draft executive summary",
      "done": false,
      "updated_at": "2026-09-17T12:30:00.000Z"
    }
  ]
}
```

### 4.2 Database Schema (`db/schema.sql`)
```sql
create table if not exists public.todo_accounts (
  pairing_code text primary key,
  streak integer default 0,
  last_active_date date default current_date,
  created_at timestamptz default timezone('utc'::text, now())
);

create table if not exists public.todos (
  id text primary key,
  pairing_code text not null references public.todo_accounts(pairing_code) on delete cascade,
  task_date date not null,
  title text not null,
  content text default '',
  due_time text,
  duration_minutes integer,
  done boolean default false,
  subtasks jsonb default '[]'::jsonb,
  updated_at timestamptz default timezone('utc'::text, now()) not null
);

create table if not exists public.graveyard (
  id text primary key,
  pairing_code text not null references public.todo_accounts(pairing_code) on delete cascade,
  task_date date not null,
  title text not null,
  subtasks jsonb default '[]'::jsonb,
  failed_at timestamptz default timezone('utc'::text, now()) not null
);
```

---

## 5. Feature Approval & Decision Checklist

Use this checklist to decide which items to include in the implementation plan:

### User-Requested Core Features
- [x] **Midnight Wipe**: Incomplete tasks automatically expire and clear at 00:00 system time.
- [x] **Due Time & Duration**: Optional `--due HH:MM` and `--duration Xm` flags with color alerts.
- [x] **Natural Language Task & Subtask Parser**: Automatic deadline & duration extraction from title tokens without flags (`by 5pm`, `at 2:30pm`, `for 45m`).
- [x] **Subtask Trees**: Support nested subtasks with progress counters (`[X/Y done]`).
- [x] **Task Editing**: Modify task name, due time, description, and manage subtasks via `edit`.
- [x] **8-Character Key Device Sync**: Connect devices instantly using an 8-character code without passwords.
- [x] **Offline-First Auto-Sync**: 0ms local storage writes, auto-syncing in background on reconnect.

### Suggested Features for Confirmation
- [x] **Overdue History (`history`, `revive`)**: Unfinished tasks are kept for 1–7 days and can be brought back. (Built as `history`/`revive` rather than a permanent `shame` ledger.)
- [x] **Discipline Streak (`streak`)**: Track consecutive 100% days; reset to 0 on failure.
- [x] **Giveup Penalty (`giveup <id>`)**: Require explicit abandonment admission to drop a task. (v2.8: `rm` on an open task older than 5 minutes asks for "I quit"; given-up tasks are logged in `history` and count as unfinished.)
- [x] **Emergency Mercy Token (`freeze` / `mercy <id>`)**: 1 token per 7 days in a row at 100% (hold 2) to freeze today or rescue last night's broken streak until noon.
- [x] **Live Prompt Countdown**: Ticking countdown to midnight visible in the terminal prompt.
- [x] **Visual Task Heatmap in `ls`**: Dynamic color shift as deadlines approach.
- [x] **Live HTOP Dashboard (`top`)**: Fullscreen live-updating progress monitor.
- [x] **8-Bit Retro Audio FX**: Web Audio synthesizer chimes for completions and fails.
- [x] **Overcommitment Cap (Max 6 Tasks)**: Block adding excessive tasks in one day. (`config max.tasks <n|off>`, `add ... --force`.)
- [x] **Shell Up/Down History & Tab Completion**: Terminal navigation ergonomics. History is saved across reloads (last 100 commands).

### Usability Additions (v2.5.0)
- [x] **First-run welcome**: Short getting-started guide on the first visit; returning visitors get a 0.6 s boot instead of 3.5 s.
- [x] **`help <command>`**: Detailed page with examples for each command; the overview adapts to narrow screens.
- [x] **"Did you mean…?"**: Suggests the closest command for typos, and lists open task IDs when an ID isn't found.
- [x] **`undo` (or `z`)**: Restores the last task or subtask removed with `rm` (same day).
- [x] **Line editing**: Home/End, Ctrl+A/E, Ctrl+Left/Right, Delete, Ctrl+W / Alt+Backspace, Ctrl+U, Ctrl+K.
- [x] **Mobile bar**: ← → ↑ ↓ keys that work, plus `ls`, `add`, `done`, `focus`, `undo`; `done`/`focus` offer open task IDs as one-tap buttons.
- [x] **Accessibility**: Pinch-zoom allowed, `config fontsize <10-24>`, honours the OS "reduce motion" setting.

### Motion & Visual Polish (v2.6.0, web app)
- [x] **Line-by-line output**: Results print one line at a time (about 0.3 s at most) and each line fades in; pressing any key shows the rest at once.
- [x] **Progress bar fill**: The bar in `ls` fills from empty whenever the numbers have changed.
- [x] **Smooth cursor**: Soft fading blink instead of a hard on/off.
- [x] **Screen fades**: `clear`, `focus` and `top` fade in.
- [x] **Feedback**: Green edge glow on `done`, a bigger two-colour pulse when every task is done, a small shake on errors.
- [x] **Mobile bar motion**: Buttons dip when pressed; task-ID buttons slide in.
- [x] **`config animations on|off`**: Turns all of the above off (off by default when the OS asks for reduced motion).
- [x] **`config retro on|off`**: Optional CRT look: scanlines, vignette, glowing text, faint flicker and a power-on effect. Off by default.

### Code Structure (v2.7.0)
- [x] **Web client split by topic**: `main.js` became 13 files in `js/` and `style.css` became 4 files in `css/`; behaviour unchanged.
- [x] **Python engine as a package**: `main.py` (about 3,600 lines) became the `pytodo/` package (ansi, text, clock, storage, timeparse, deadlines, commands/, help, shell, dispatch). `main.py` is now a short entry point.
- [x] **Dead code removed**: the old direct-table Supabase fallback (blocked by the database since the RPC lockdown).
- [x] **Database files** moved to `db/`.

### Accountability, Planning, Reminders & Review (v2.8.0)
- [x] **Giveup (`giveup <id> [reason]`)**: Removes an open task or subtask, logs it in `history` as GAVE UP (with the reason), counts as unfinished for the day's streak. `revive H1` the same day undoes it.
- [x] **No quiet `rm`**: open tasks for today can be deleted only in their first 5 minutes; after that `rm` asks you to type "I quit" (or points to `giveup`). Done tasks and tasks for later days are always deletable.
- [x] **Ivy Lee cap (`config max.tasks`)**: 6 open tasks per day by default (1-50 or off); `add`/`revive` respect it, `--force` overrides. Routines and mercy carry-overs don't get blocked.
- [x] **Mercy tokens (`freeze`, `mercy`)**: earned every 7 days in a row at 100%, hold 2. `freeze` protects today (the streak is kept, not grown, if the day ends unfinished). `mercy [H#]` restores last night's reset until 12:00 and can carry a task over. Both ask before spending.
- [x] **New-day summary**: the first command of a day (or the web app at midnight) says what happened: tasks moved to history, streak result, tokens earned, routines added.
- [x] **Routines (`routine add|ls|rm`)**: habits with optional time, estimate and days (`--days weekdays`, `mon,wed,fri`) that are added back every day; same task ID on every linked device so they don't duplicate.
- [x] **Morning sprint (`plan`, `standup`)**: an interactive picker for today's top 3 (marked ►1-►3), offering a deadline for each; `plan 3 1 4` sets them directly. `standup` starts with yesterday's result.
- [x] **Notes (`note`, `show`)**: links, commands and details on a task (≡ in `ls`); `show` lists everything about a task including focus time.
- [x] **Focus sounds (`focus --noise brown|pink|white|tick`)**: generated with the Web Audio API, `n` toggles, `config focus.noise` sets a default. Focus time is saved on the task.
- [x] **Stats (`stats [days]`, `retro`)**: contribution-style `░▒▓█` heatmap, tasks per day, completion, give-ups, planned vs. focused time; `retro` compares this week with last week and suggests one change.
- [x] **Browser notifications (`config notifications on`)**: 15 minutes before each deadline and at 23:00 / 23:45 while tasks are open, through the service worker, while PyTodo is open (also in a background tab). A closed tab can't notify; that would need a push server.
- [x] **Calendar file (`calendar` / `export ics`)**: timed tasks as events with an alarm 15 minutes before the deadline, for the phone's own calendar alarms. (A live WebCal / Google Calendar feed was not built: it would need a public URL per user.)
- [x] **Email reminders (`config email`)**: confirmed address, deadline reminders and an end-of-day summary, sent by the `pytodo-email` Edge Function via Resend on a pg_cron schedule. Needs deploying (see `supabase/functions/pytodo-email/README.md`).
- [x] **Sync of the new fields**: notes, top-3 rank, focus time and routine id travel in a `meta` column (`db/migrations/2026-11-27-task-meta-and-email.sql`); subtask deadlines/estimates are no longer dropped by the sync merge.
- [x] **SRI hashes** on every CDN file in `index.html`.

### Push Notifications (v2.9.0)
- [x] **Reminders with PyTodo closed**: with a pairing key, `config notifications on` also signs the device up for Web Push. The `pytodo-push` Edge Function (pg_cron, every minute) sends the same reminders as the app: 15 minutes before each open task/subtask deadline, and at 23:00 / 23:45 while tasks are open. Each device opts in on its own; `off` or `unlink` signs it out.
- [x] **No double buzz**: reminders keep the app's keys as notification tags. With push on, the page waits 3 minutes for the push and only shows what didn't arrive; a late push for something already shown replaces it silently (`js/notify-store.js`).
- [x] **Status and test**: `config notifications` says whether reminders arrive with PyTodo closed, or why not (no pairing key, browser without push, server not set up). `config notifications test` sends a test through the server.
- [x] **No third-party service**: encryption (RFC 8291) and VAPID signing (RFC 8292) in `webpush.mjs` with WebCrypto only; checked against the RFC's example and end-to-end with Chrome and Google's push service (`tests/push_e2e.mjs`). The SQL is tested in PGlite (`tests/sql/`).

---
*(Edit or annotate this file directly, and let me know when you are ready to proceed with implementation!)*
