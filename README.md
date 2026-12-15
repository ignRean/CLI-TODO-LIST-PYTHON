# PyTodo CLI ⚡

> **High-urgency, ephemeral terminal to-do system designed to eliminate procrastination through loss aversion, daily accountability, and cross-device synchronization.**

[![Live Web App](https://img.shields.io/badge/Live%20Demo-pytodo.netlify.app-00C7B7?style=for-the-badge&logo=netlify&logoColor=white)](https://pytodo.netlify.app)
[![PWA Ready](https://img.shields.io/badge/PWA-Installable-5A0FC8?style=for-the-badge&logo=pwa&logoColor=white)](https://pytodo.netlify.app)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-3776AB.svg?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge)](https://opensource.org/licenses/MIT)
[![Version 2.9.0](https://img.shields.io/badge/version-2.9.0-3FB950?style=for-the-badge)](#-whats-new-in-v290)

🌐 **Live Web Application & Online Terminal:** [https://pytodo.netlify.app](https://pytodo.netlify.app)

---

## 🌟 Overview

Traditional to-do apps act as digital graveyards for forgotten tasks where items roll over indefinitely. **PyTodo CLI** treats each day as a closed, high-stakes sprint:

- ⏳ **Urgency by Design**: Every task belongs to the current calendar day and expires at midnight.
- 🎯 **Subtask Hierarchies & Deadlines**: Add tasks with strict deadlines (`--due 18:30`), target durations (`--duration 45m`), and nested checkpoints.
- 🔥 **Discipline & Loss Aversion**: Incomplete tasks trigger accountability logs and streak tracking.
- 🌐 **Frictionless PWA & Terminal**: Run natively in your terminal with Python, or in the browser via an instant WebAssembly (Pyodide + xterm.js) Progressive Web Application at [pytodo.netlify.app](https://pytodo.netlify.app).
- 🔄 **Cross-Device Sync**: Offline-first storage with frictionless numeric pairing codes and automatic synchronization.
- 🔔 **Reminders That Reach You**: Push notifications 15 minutes before each deadline and before midnight, even when PyTodo is closed.

---

## 🆕 What's New in v2.9.0

- 🔔 **Push notifications.** `config notifications on` on a device with a pairing key, and reminders
  arrive even when PyTodo is closed: 15 minutes before each task or subtask deadline, and at 23:00
  and 23:45 while tasks are still open. Each device turns them on separately; `config notifications`
  says whether they work with PyTodo closed (and why not, if they don't); `config notifications test`
  sends one through the server. If PyTodo is open too, you're still only notified once.
  No third-party push service or account: the app's own Supabase server sends them, encrypted.
- 📖 **User guide.** `guide` opens a PDF on what PyTodo is and how to use it well.
- ✔ **New icon** (from v2.8.2): a tick and a terminal cursor, with proper maskable icons for
  Android and a monochrome notification badge.

---

## 📂 Repository Structure

```text
├── index.html           # The web page: terminal container, boot screen, mobile bar
├── main.py              # Entry point: `python main.py ...`, and what the browser imports
├── pytodo/              # The Python engine (runs in the browser via Pyodide and in a terminal)
│   ├── runtime.py       #   browser bridge or terminal stand-in (local_runtime.py)
│   ├── ansi.py, text.py, clock.py      # colours, text width, local time
│   ├── storage.py       #   tasks, history, streak + mercy tokens, daily log, midnight rollover
│   ├── rules.py         #   rm's 5-minute grace period, the open-task cap (max.tasks)
│   ├── interactive.py   #   questions in the middle of a command (I quit, y/N, plan)
│   ├── timeparse.py, deadlines.py      # "5pm" / "45m" parsing, deadline badges
│   ├── commands/        #   tasks, sync, focus, dashboard, settings, history, backup,
│   │                    #   accountability, routines, planning, notes, stats, reminders
│   ├── help.py, shell.py, dispatch.py  # help pages, web-client helpers, command table
│   └── local_runtime.py #   terminal only: ~/.pytodo storage, output, HTTP sync
├── js/                  # Web client, one topic per file (load order is in index.html)
│   ├── config, themes, state, effects, terminal, audio, bridge,
│   └── prompt, background, notify-store, notify, push, modes, input, mobile-bar, boot
├── css/                 # base.css, boot.css, mobile-bar.css, effects.css
├── py_bundle.js         # All Python files embedded for offline boot (generated: scripts/build_bundle.py)
├── sw.js                # Offline PWA service worker; shows push notifications and opens the app from one
├── manifest.json        # Web app manifest for mobile/desktop installation
├── db/                  # schema.sql + migrations/ (run in the Supabase SQL editor)
├── supabase/functions/  # Edge Functions: pytodo-push (push notifications), pytodo-email (email reminders)
├── scripts/             # Developer tools (bundle builder, push key generator)
├── FEATURES.md          # Product specification & feature checklist
├── docs/                # Handover notes, test verification & audit reports
├── tests/               # Unit, integration & browser test suites
├── .github/workflows/   # CI: runs the tests, checks py_bundle.js and the JavaScript on every push
└── LICENSE              # MIT
```

**Where to look:** a command's behaviour lives in `pytodo/commands/`, its name and aliases in
`pytodo/dispatch.py`, and its help text in `pytodo/help.py`. Anything you see or press in the
browser lives in `js/` and `css/`; Python reaches the browser only through `window.PyTodoBridge`
(`js/bridge.js`).

---

## 🚀 Quick Start

### 1. 🌐 Live Online Terminal (No Setup Required)

Experience PyTodo immediately in your browser without installing anything:

👉 **[Launch PyTodo on Netlify: https://pytodo.netlify.app](https://pytodo.netlify.app)**

- **In-Browser Python**: Powered by WebAssembly (Pyodide) and xterm.js terminal emulation.
- **Installable PWA**: Install to your home screen or desktop for a standalone offline app experience.
- **Cross-Device Sync**: Pair with your other devices using 8-character sync codes.
- **Push Notifications**: Reminders even when the app is closed (see below).
- **User Guide**: type `guide` to open the PDF guide.

#### 📱 Getting reminders on your phone

1. Open [pytodo.netlify.app](https://pytodo.netlify.app) on the phone.
   - **iPhone (iOS 16.4+):** tap Share → **Add to Home Screen**, then open PyTodo from the Home Screen
     icon. Safari tabs can't receive push on iPhone.
   - **Android:** Chrome works as is; installing it (menu → Install app) is optional.
2. Link it to your tasks: `link <code>` with the code from your other device, or `link generate`.
3. Run `config notifications on` and allow notifications when the phone asks.
4. Run `config notifications test`, close PyTodo, and a test notification arrives within a minute.

Reminders follow your synced tasks: finish a task or move its deadline on any device and the
reminder changes with it. `config notifications off` (or `unlink`) stops them on that phone.

---

### 2. Running the CLI Locally (Python 3.10+)

Run directly with Python:

```bash
# Display help and commands
python main.py --help

# Frictionless Natural Language Add (Auto-extracts deadline & duration)
python main.py add Finish presentation by 5pm for 45m

# Natural Language with Subtask checkpoint
python main.py add "Launch v2" -s "Deploy backend at 3pm for 20m"

# Traditional explicit flags (fully supported)
python main.py add "Deep Work Block" --duration 90m --due 18:00

# List active daily tasks
python main.py ls

# Mark a task complete
python main.py done 1

# Delete a task, then bring it back
python main.py rm 1
python main.py undo

# Details and examples for one command
python main.py help add

# Open the user guide (PDF): what PyTodo is and how to use it well
python main.py guide

# Interactive shell (type 'exit' to quit)
python main.py
```

#### Staying accountable, planning and reviewing (v2.8+)

```bash
python main.py plan            # pick today's top 3 (marked ►1-►3 in ls); also: plan 3 1 4
python main.py standup         # yesterday in one line, then the same top-3 picker
python main.py giveup 2 too big for today   # admit defeat: logged in history, counts as unfinished
python main.py routine add Gym at 6pm for 45m --days weekdays   # comes back every (week)day
python main.py note 1 https://example.com/spec   # attach links/commands; 'show 1' shows everything
python main.py focus 1 --noise brown   # background sound in the web app (n toggles it)
python main.py stats           # 30-day ░▒▓█ heatmap, tasks/day, estimate accuracy
python main.py retro           # this week vs last week, with one suggestion
python main.py freeze          # spend a mercy token: today can't break your streak
python main.py mercy           # undo last night's streak reset (until 12:00)
python main.py calendar        # .ics file with alarms 15 min before each deadline
```

- **No quiet deleting:** `rm` only deletes open tasks in their first 5 minutes (typos). After
  that it asks you to type "I quit" (or use `giveup`). Finished tasks and tasks for later days
  can always be deleted. A given-up task counts as unfinished for the streak.
- **Open-task cap:** at most 6 open tasks per day (`config max.tasks 4`, or `off`);
  `add ... --force` goes over it once.
- **Mercy tokens:** one for every 7 days in a row at 100%, up to 2. `freeze` protects today;
  `mercy` (before noon) restores a streak that broke at midnight, `mercy H1` also brings back a task.
- **Reminders:** `config notifications on` (web app: 15 minutes before deadlines, and at 23:00 and
  23:45 while tasks are open). With a pairing key they're **push notifications** that arrive even
  when PyTodo is closed (on iPhone: add PyTodo to the Home Screen first); without one, PyTodo has
  to be open in a tab. `config notifications test` sends one. Also `calendar` (phone alarms) and
  `config email you@example.com` (needs the server part, see below).

Mistyped a command? PyTodo suggests the closest one (`ad` → "Did you mean 'add'?").
In the web app, Home/End, Ctrl+A/E, Ctrl+W, Ctrl+U and Ctrl+K edit the command line,
your command history is kept across reloads, and `config fontsize 16` changes the text size.
Output fades in line by line; `config animations off` turns the motion off, and
`config retro on` gives the terminal an old CRT screen look.

Tasks are saved to `~/.pytodo/data.json` (set `PYTODO_HOME` to use another folder).
No packages need to be installed: the CLI uses only the Python standard library.

**Syncing with your phone:** run `python main.py link generate` (or `link <code>` with
a code from the web app). Once linked, the CLI pulls changes before each command and
pushes your changes after it. Set `PYTODO_OFFLINE=1` to skip syncing. `focus` and
`top` run in the terminal and stop with Ctrl+C. `NO_COLOR=1` turns off colours.

### 3. Running the Web Application Locally

Launch any static web server:

```bash
# Using Python's built-in HTTP server:
python -m http.server 8000
```

Open `http://localhost:8000` in your web browser. The application will initialize the terminal emulator, load Pyodide WebAssembly, and register the offline Service Worker.

---

## 🧪 Running Tests

The repository includes complete test suites covering unit logic, state transitions, subtask hierarchies, and edge cases:

```bash
pip install -r requirements-dev.txt
python -m pytest -q
node --test supabase/functions/pytodo-email/email.test.mjs   # email reminder builder
node --test supabase/functions/pytodo-push/*.test.mjs       # push: encryption, texts, sender
node --test tests/web/*.test.mjs                            # web client notification code (no browser)
# The push SQL runs in PGlite (Postgres in WebAssembly), a test-only package:
npm install --no-save --no-package-lock --prefix . @electric-sql/pglite@0.6.3 playwright-core@1.57.0
node --test tests/sql/*.test.mjs
node tests/push_e2e.mjs   # optional: real Chrome + real push service (needs Chrome and internet)
```

After editing any Python file (`main.py` or `pytodo/`), regenerate the embedded copy used by the web app:

```bash
python scripts/build_bundle.py
```

The user guide (`guide.pdf`, opened by the `guide` command) is generated too. After changing
commands or their help text, rebuild it (needs `pip install reportlab`; it fails if the guide shows a
command that doesn't exist):

```bash
python scripts/build_guide.py
```

CI fails if `py_bundle.js` is out of date. When served over http, the web app loads the separate
`.py` files directly (so edits show up on reload) and falls back to the bundle offline.

Adding a new `js/` or `css/` file? Add it to `index.html` and to the file lists at the top of `sw.js`.

---

## 🔐 Cloud Sync Setup (Supabase)

1. In the Supabase SQL editor, run `db/schema.sql`, then `db/migrations/2026-11-11-lockdown-rpc.sql`,
   then `db/migrations/2026-11-27-task-meta-and-email.sql`
   (and `db/migrations/2026-12-09-email-schedule.sql` if you use email reminders,
   `db/migrations/2026-12-12-push-notifications.sql` + `2026-12-12-push-schedule.sql` for push).
2. The migrations block direct table access with the public key. The app reads and
   writes only through RPC functions that are scoped to a single pairing code, so
   one user can't read or change another user's tasks.
3. Put the project's URL and publishable key in `js/config.js` (web) and
   `pytodo/local_runtime.py` (terminal; or set `PYTODO_SUPABASE_URL` / `PYTODO_SUPABASE_KEY`).
4. Optional, email reminders: deploy `supabase/functions/pytodo-email` and schedule it
   (steps in [its README](supabase/functions/pytodo-email/README.md)). With Resend's shared test
   sender, only the Resend account's own address gets emails; verify a domain to send to others.
5. Optional, push notifications (reminders with PyTodo closed): make a key pair, deploy
   `supabase/functions/pytodo-push` and schedule it (steps in
   [its README](supabase/functions/pytodo-push/README.md)). The public key goes in `js/config.js`.

The CDN scripts in `index.html` carry SRI `integrity` hashes. If you change a library version,
recompute its hash (the command is in the comment above them) and update the URL in `sw.js` too.

---

## 🔒 Privacy: what's stored

**Without a pairing key,** everything stays on your device (browser storage, or `~/.pytodo` in a terminal).
**With a pairing key,** your tasks (titles, deadlines, subtasks, notes) are stored in the app's Supabase
database so your devices can sync. They're tied to the key, not to a name or account.

**If you turn on email reminders** (`config email you@example.com`), the database also stores:

- your **email address**, linked to your pairing key;
- your **time zone** (or UTC offset) and your **summary time**, to send reminders at the right moment;
- a **6-digit confirmation code**: only a hash is kept for checking, and the code itself is
  removed as soon as the confirmation email has gone out;
- a random **unsubscribe token** for the link in each email;
- a short **log of which reminders were sent** (task and time, not the email text), kept for 3 days,
  and a per-address count of confirmation emails per day, kept for 2 days, to stop abuse.

Reminder emails are sent through [Resend](https://resend.com), which receives your address and the
email's content (task titles and deadlines) in order to deliver it.

**If you turn on notifications with a pairing key** (`config notifications on`), the database stores
this device's **push subscription**: the address of your browser's push service (Google, Mozilla,
Apple or Microsoft) and the keys your browser made for it, plus your **time zone**, the last push
result, and a 3-day **log of which reminders were sent** (reminder keys, no text). Push messages are
encrypted so only your browser can read them; the push service only passes them on.
`config notifications off` or `unlink` deletes the subscription; devices not seen for 60 days are
deleted automatically.

**Who can see it:** nobody can read these tables with the app's public key. Anyone who has your
pairing key can see a masked version of your address (`y***@example.com`) and turn reminders off.

**Deleting it:**
- `config email off` deletes your address, your settings and the sent log straight away.
  The "Stop these emails" link in any email deletes your address and settings; its sent log
  expires within 3 days. The daily anti-abuse count disappears within 2 days.
- Addresses that are never confirmed are deleted automatically after 7 days.
- To remove your synced tasks as well, delete them in the app (`rm` / `giveup`) while linked.

---

## 📜 License

MIT License. Feel free to use, modify, and distribute.
