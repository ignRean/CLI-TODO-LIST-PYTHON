"""Builds the PyTodo user guide PDF (what the `guide` command opens).

    python scripts/build_guide.py

Writes guide.pdf at the site root (served and cached offline by sw.js) and a copy at
docs/PyTodo_CLI_User_Guide.pdf. Needs reportlab (dev only). Uses the free DejaVu fonts that
ship with matplotlib when they're installed, so box-drawing characters and ✓ print; without
them it falls back to the built-in PDF fonts.

Every command in a terminal example is checked against the real command table, so the guide
fails to build rather than describe a command that doesn't exist.
"""

import os
import re
import shutil
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_CENTER  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402
from reportlab.platypus import (  # noqa: E402
    CondPageBreak, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from pytodo.dispatch import COMMANDS  # noqa: E402
from pytodo.help import HELP_ROWS  # noqa: E402

VERSION = "2.9"
SITE = "pytodo.netlify.app"

# --- fonts -----------------------------------------------------------------------------------
SANS, SANS_B, MONO, MONO_B = "Helvetica", "Helvetica-Bold", "Courier", "Courier-Bold"
UNICODE = False
try:
    import matplotlib
    _fd = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")
    for name, file in (("DV", "DejaVuSans.ttf"), ("DV-B", "DejaVuSans-Bold.ttf"),
                       ("DVM", "DejaVuSansMono.ttf"), ("DVM-B", "DejaVuSansMono-Bold.ttf")):
        pdfmetrics.registerFont(TTFont(name, os.path.join(_fd, file)))
    SANS, SANS_B, MONO, MONO_B = "DV", "DV-B", "DVM", "DVM-B"
    UNICODE = True
except Exception:
    pass


def u(text: str) -> str:
    """Swap characters the built-in fonts can't draw."""
    if UNICODE:
        return text
    for a, b in (("└──", "`--"), ("✓", "x"), ("►", ">"), ("≡", "="), ("→", "->"), ("—", "-"),
                 ("░", "."), ("▒", ":"), ("▓", "#"), ("█", "#"), ("·", "-"), ("’", "'"), ("“", '"'), ("”", '"')):
        text = text.replace(a, b)
    return text


# --- colours & styles ------------------------------------------------------------------------
INK = colors.HexColor("#1d2430")
MUTED = colors.HexColor("#5b6575")
ACCENT = colors.HexColor("#0f9d8a")
ACCENT_SOFT = colors.HexColor("#e6f5f2")
WARN_SOFT = colors.HexColor("#fff5e0")
RULE = colors.HexColor("#d9dee6")
TERM_BG = colors.HexColor("#141a22")
TERM_FG = "#d8dee9"
T_PROMPT, T_CMD, T_DIM = "#5fd3bc", "#ffffff", "#7b8494"
T_GREEN, T_YELLOW, T_ORANGE, T_RED = "#8fd18f", "#f2d36b", "#f2a65a", "#ff6b6b"

body = ParagraphStyle("body", fontName=SANS, fontSize=10, leading=14.5, textColor=INK, spaceAfter=6)
small = ParagraphStyle("small", parent=body, fontSize=8.6, leading=11.5, textColor=MUTED, spaceAfter=2)
lead = ParagraphStyle("lead", parent=body, fontSize=11.5, leading=16.5, textColor=INK, spaceAfter=10)
h1 = ParagraphStyle("h1", fontName=SANS_B, fontSize=21, leading=26, textColor=INK, spaceAfter=4)
kicker = ParagraphStyle("kicker", fontName=SANS_B, fontSize=8.5, leading=11, textColor=ACCENT, spaceAfter=2)
h2 = ParagraphStyle("h2", fontName=SANS_B, fontSize=12.5, leading=16, textColor=INK, spaceBefore=10, spaceAfter=4)
cell = ParagraphStyle("cell", parent=body, fontSize=9, leading=12, spaceAfter=0)
cell_b = ParagraphStyle("cellb", parent=cell, fontName=SANS_B)
cell_code = ParagraphStyle("cellc", parent=cell, fontName=MONO, fontSize=8.4, leading=11.5, textColor=ACCENT)
term = ParagraphStyle("term", fontName=MONO, fontSize=8.3, leading=11.4, textColor=colors.HexColor(TERM_FG))


def P(text, style=body):
    return Paragraph(u(text), style)


def code(s):
    return f'<font name="{MONO}" color="#0b7d6e">{s}</font>'


# --- terminal blocks -------------------------------------------------------------------------
_USED_COMMANDS = set()


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def terminal(lines, width=None):
    """A dark terminal box. Lines starting with '$ ' are commands (checked against COMMANDS);
    '{g}', '{y}', '{o}', '{r}', '{d}' prefixes colour a whole output line."""
    out = []
    for line in lines:
        line = u(line)
        if line.startswith("$ "):
            cmd = line[2:]
            _USED_COMMANDS.add(cmd.split()[0].lower())
            out.append(f'<font color="{T_PROMPT}">pytodo&gt;</font> <font color="{T_CMD}"><b>{_esc(cmd)}</b></font>')
            continue
        colour = {"{g}": T_GREEN, "{y}": T_YELLOW, "{o}": T_ORANGE, "{r}": T_RED, "{d}": T_DIM}.get(line[:3])
        text = _esc(line[3:] if colour else line).replace(" ", "&nbsp;")
        out.append(f'<font color="{colour}">{text}</font>' if colour else text)
    t = Table([[Paragraph("<br/>".join(out) or "&nbsp;", term)]], colWidths=[width or CONTENT_W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), TERM_BG),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ("ROUNDEDCORNERS", [5, 5, 5, 5]),
    ]))
    return KeepTogether([t, Spacer(1, 8)])


def callout(title, text, bg=ACCENT_SOFT, bar=ACCENT):
    t = Table([[Paragraph(u(f"<b>{title}</b>&nbsp;&nbsp;{text}"), cell)]], colWidths=[CONTENT_W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg), ("LINEBEFORE", (0, 0), (0, -1), 3, bar),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return KeepTogether([t, Spacer(1, 8)])


def table(rows, widths, header=True, code_cols=(), compact=False):
    pad = 2.5 if compact else 4
    data = []
    for r, row in enumerate(rows):
        cells = []
        for c, val in enumerate(row):
            style = cell_b if (header and r == 0) else (cell_code if c in code_cols else cell)
            if compact:
                style = ParagraphStyle(style.name + "-c", parent=style, fontSize=style.fontSize - 0.6, leading=10.4)
            cells.append(Paragraph(u(_esc(val) if c in code_cols and not (header and r == 0) else val), style))
        data.append(cells)
    t = Table(data, colWidths=[CONTENT_W * w for w in widths], repeatRows=1 if header else 0)
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad + 1),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), ACCENT_SOFT), ("LINEBELOW", (0, 0), (-1, 0), 0.8, ACCENT)]
    t.setStyle(TableStyle(style))
    return KeepTogether([t, Spacer(1, 8)])


def section(num, title, intro=None):
    out = [P(f"CHAPTER {num}", kicker), P(title, h1)]
    if intro:
        out.append(P(intro, lead))
    return out


# --- page furniture --------------------------------------------------------------------------
PAGE_W, PAGE_H = A4
MARGIN = 20 * mm
CONTENT_W = PAGE_W - 2 * MARGIN


def _furniture(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(ACCENT)
    canvas.rect(0, PAGE_H - 5, PAGE_W, 5, stroke=0, fill=1)
    if doc.page > 1:
        canvas.setFont(SANS, 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(MARGIN, 12 * mm, u(f"PyTodo user guide · v{VERSION} · type 'guide' to open it again"))
        canvas.drawRightString(PAGE_W - MARGIN, 12 * mm, f"{doc.page}")
        canvas.setStrokeColor(RULE)
        canvas.line(MARGIN, 15 * mm, PAGE_W - MARGIN, 15 * mm)
    canvas.restoreState()


# --- content ---------------------------------------------------------------------------------
def cover():
    title = ParagraphStyle("title", fontName=SANS_B, fontSize=38, leading=42, textColor=INK)
    sub = ParagraphStyle("sub", fontName=SANS, fontSize=14, leading=20, textColor=MUTED)
    s = [Spacer(1, 30 * mm), P("THE PYTODO USER GUIDE", kicker), P("Finish today.", title), Spacer(1, 6),
         P("A to-do list where every task ends at midnight — so you pick what really matters, "
           "do it, and start tomorrow with a clean slate.", sub), Spacer(1, 14 * mm)]
    s.append(terminal([
        "$ add Finish report by 5pm for 45m",
        "{g}[+] Task added: [1] Finish report (Due: 17:00, Est: 45m)",
        "$ done 1",
        "{g}[✔] Task completed: [1] Finish report",
    ]))
    s.append(Spacer(1, 10 * mm))
    toc = [["", "What's inside", ""],
           ["1", "Why PyTodo is different", "The idea in one page"],
           ["2", "Your first five minutes", "Add, list, tick off"],
           ["3", "Reading your list", "IDs, subtasks, deadline colours"],
           ["4", "A day with PyTodo", "Plan, focus, review"],
           ["5", "When a day goes wrong", "Give up honestly, revive, mercy tokens"],
           ["6", "On every device", "Sync, reminders, settings, backups"],
           ["7", "Cheat sheet", "Every command on one page"]]
    s.append(table(toc, [0.07, 0.45, 0.48]))
    s.append(Spacer(1, 6 * mm))
    s.append(P(f"Open PyTodo at <b>{SITE}</b>, or run <b>python main.py</b> in a terminal. "
               f"Type {code('guide')} at any time to open this guide again. Version {VERSION}.", small))
    s.append(PageBreak())
    return s


def why():
    s = section(1, "Why PyTodo is different",
                "Most to-do apps let tasks pile up. Anything you don't finish quietly moves to tomorrow, "
                "then the day after, until the list is a record of things you meant to do. "
                "PyTodo is built the other way round: it only holds <b>today</b>.")
    ideas = [
        ("Today only.", "Every task belongs to today and ends at midnight. Nothing rolls over by itself, "
         "so the list in front of you is always one you can finish."),
        ("A short list.", "You can have 6 open tasks at a time (change it with "
         f"{code('config max.tasks')}). {code('plan')} asks you to pick your top 3 first."),
        ("Honest endings.", f"After its first 5 minutes an open task can't be quietly deleted. You either finish it or "
         f"{code('giveup')} — and giving up is written down in {code('history')}."),
        ("A streak worth keeping.", "Finish everything before midnight and your streak grows. Every 7 days in a row "
         "earns a mercy token for the day life gets in the way."),
        ("No account.", "It works the moment it opens, offline too. To use it on a second device, pair them with "
         "an 8-character key — no email, no password."),
    ]
    rows = [[Paragraph(u(f"<b>{a}</b>"), cell_b), Paragraph(u(b), cell)] for a, b in ideas]
    t = Table(rows, colWidths=[CONTENT_W * 0.26, CONTENT_W * 0.74])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
                           ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    s += [t, Spacer(1, 10), P("Compared with a typical to-do app", h2)]
    s.append(table([
        ["", "A typical to-do app", "PyTodo"],
        ["Unfinished tasks", "Roll over forever", "End at midnight and go to history, where you can bring one back"],
        ["List size", "Unlimited", "6 open tasks by default; top 3 marked ►1–►3"],
        ["Deleting", "Any time, no trace", "Free for 5 minutes, then “giveup” with a reason on record"],
        ["Motivation", "Badges, if any", "A daily streak, protected by tokens you earn"],
        ["Getting started", "Sign up first", "Type your first task; pair devices later if you want"],
        ["Where it runs", "One app", "Browser, installed app (offline), or a real terminal with Python"],
    ], [0.22, 0.30, 0.48]))
    s.append(callout("Who it's for.", "People who keep long lists and still feel behind. PyTodo isn't a project "
                     "manager for next month — keep that elsewhere, and use PyTodo to decide what gets done today."))
    s.append(PageBreak())
    return s


def first_steps():
    s = section(2, "Your first five minutes",
                f"Open <b>{SITE}</b> (or run <b>python main.py</b> with Python 3.10+). "
                "You'll see a prompt. Everything is a short typed command; type a task the way you'd say it.")
    s.append(P("1. Add a few tasks", h2))
    s.append(terminal([
        "$ add Finish report by 5pm for 45m",
        "{g}[+] Task added: [1] Finish report (Due: 17:00, Est: 45m)",
        "$ add Gym at 18:30",
        "{g}[+] Task added: [2] Gym (Due: 18:30)",
        "$ add Call the bank",
        "{g}[+] Task added: [3] Call the bank",
    ]))
    s.append(P("PyTodo reads times out of the title. You never have to use them — a task without a time is due at midnight.", body))
    s.append(table([
        ["You type", "It means"],
        ["by 5pm  ·  at 18:30", "Deadline today"],
        ["for 45m  ·  for 1h", "How long you expect it to take"],
        ["in 45m", "Deadline 45 minutes from now"],
        ["--due tomorrow", "A task for tomorrow (it waits until then)"],
    ], [0.35, 0.65], code_cols=(0,)))
    s.append(P("2. See your list, then tick something off", h2))
    s.append(terminal([
        "$ ls",
        "[=====>................]  33% (1/3 Done) | 05h 26m to Midnight",
        "ID    STATUS   DEADLINE / HEATMAP    TASK",
        "{d}------------------------------------------------------------",
        "1     [DONE]   DONE                  Finish report (45m)",
        "{y}2     [TODO]   [SOON: 2h 10m]        Gym",
        "3     [TODO]   -                     Call the bank",
        "$ done 3",
        "{g}[✔] Task completed: [3] Call the bank",
    ]))
    s.append(P(f"Made a mistake? {code('undone 3')} reopens a task, {code('undo')} brings back the last thing you "
               f"deleted, and {code('edit 2 --due 19:00')} changes a deadline.", body))
    s.append(callout("Getting help.", f"{code('help')} lists every command; {code('help add')} shows examples for one. "
                     "Tab completes commands and task IDs, and ↑ / ↓ bring back earlier commands. "
                     "On a phone, the bar under the terminal has the common commands as buttons."))
    s.append(PageBreak())
    return s


def reading():
    s = section(3, "Reading your list",
                f"{code('ls')} (or {code('l')}, {code('today')}) is the screen you'll see most. "
                "The bar at the top shows how much of today's list is done and how long until midnight.")
    s.append(P("IDs and subtasks", h2))
    s.append(P(f"Tasks are numbered 1, 2, 3 for the day. Big tasks can be broken into steps with "
               f"{code('subtask')}; those get IDs like 1.1 and 1.2 and are ticked off the same way. "
               "When every step is done, the task is done.", body))
    s.append(terminal([
        "$ subtask 1 Draft summary",
        "$ subtask 1 Make the charts at 4pm for 20m",
        "$ done 1.1",
        "$ ls",
        "1     [TODO]   [SOON: 2h 10m]        Finish report (45m) [1/2 done]",
        "{d}                                      └── [✓] 1.1  Draft summary",
        "{d}                                      └── [ ] 1.2  Make the charts",
    ]))
    s.append(P("The deadline colours", h2))
    s.append(P("Each open task shows how close it is to its deadline. The colour changes as time runs out, "
               "so you can see at a glance what needs you next.", body))
    s.append(table([
        ["Badge", "What it means"],
        ["-", "Plenty of time (no deadline, and more than 3 hours to midnight)"],
        ["[SOON: 2h 10m]", "Yellow — getting close"],
        ["[URGENT: 1h 05m]", "Orange — 90 minutes or less"],
        ["[CRITICAL: 30m LEFT]", "Blinking red — 45 minutes or less"],
        ["[OVERDUE: 5m AGO]", "The deadline passed; finish it or move it"],
    ], [0.35, 0.65], code_cols=(0,)))
    s.append(P("More detail on one task", h2))
    s.append(P(f"{code('note 2 https://gym.example/booking')} attaches a link, a command or any text (tasks with notes show ≡ in the list). "
               f"{code('show 2')} shows everything about a task: notes, subtasks, deadline and the time you've spent in focus on it.", body))
    s.append(PageBreak())
    return s


def day():
    s = section(4, "A day with PyTodo",
                "You can use PyTodo as a plain list. But it works best as a small daily rhythm: "
                "pick a few things in the morning, work on one at a time, and look back at the end of the week.")
    s.append(P("Morning: choose your top 3", h2))
    s.append(P(f"{code('plan')} walks you through today's open tasks and asks for your three most important, "
               f"offering a deadline for each. They're marked ►1, ►2 and ►3 in the list. {code('standup')} does the same "
               f"but starts with how yesterday went. Already know? {code('plan 3 1 4')} sets them directly.", body))
    s.append(P(f"Habits you do every day — the gym, a standup, reading — can be routines: "
               f"{code('routine add Gym at 6pm for 45m')} or {code('routine add Standup at 9:30am --days weekdays')}. "
               "They appear on your list by themselves each day.", body))
    s.append(P("During the day: one task at a time", h2))
    s.append(terminal([
        "$ focus 1 -time 25m",
        "{d}  Finish report            [=========>..........]  12:31 left",
        "{d}  + / -  more or less time   Space  pause   n  sound   d  done   q  quit",
    ]))
    s.append(P(f"{code('focus')} gives a task your whole screen with a countdown. It can play brown, pink or white noise "
               f"or a soft tick ({code('--noise brown')}), and the time you spend is saved on the task. "
               f"{code('top')} is a live dashboard you can leave open on a second screen.", body))
    s.append(P("Evening and weekly: look back", h2))
    s.append(P(f"{code('streak')} shows your current streak, your best and your tokens. {code('stats')} draws a calendar of "
               f"finished days, with what you planned against the time you actually focused. Once a week, {code('retro')} "
               "compares this week with last week and suggests one thing to change.", body))
    s.append(terminal([
        "$ stats 28",
        "{g}  ░▒▓█▓▓█  ▒▓██▓▒█  ▓██▓█▒░  ▒▓▓██▓█",
        "{d}  Completion 86%   ·   Planned 14h   ·   Focused 11h 20m",
    ]))
    s.append(PageBreak())
    return s


def bad_days():
    s = section(5, "When a day goes wrong",
                "PyTodo is strict on purpose, but it isn't cruel. Here's what happens when plans change, "
                "and the ways back.")
    s.append(table([
        ["Situation", "What to do"],
        ["You added a task by mistake", f"{code('rm 3')} deletes it freely in its first 5 minutes. {code('undo')} brings it back."],
        ["A task no longer makes sense", f"{code('giveup 3 waiting on the client')} removes it and records it, with your reason, "
                                         "in history. It counts as unfinished for today's streak."],
        ["You really want it gone", f"After 5 minutes {code('rm')} asks you to type “I quit”. Finished tasks can always be deleted."],
        ["Midnight passed with tasks open", "They move to history and the streak resets. The first command of the new day "
                                            "tells you what happened."],
        ["You still need yesterday's task", f"{code('history')} lists unfinished tasks from past days as H1, H2… "
                                            f"{code('revive H1')} brings one into today."],
    ], [0.32, 0.68]))
    s.append(P("Mercy tokens", h2))
    s.append(P("Every 7 days in a row at 100% earns one mercy token; you can hold two. There are two ways to spend one, "
               "and PyTodo always asks before it does:", body))
    s.append(table([
        ["Command", "When", "What it does"],
        ["freeze", "Before midnight", "Protects today: if the day ends unfinished, your streak is kept (it doesn't grow)."],
        ["mercy", "Until 12:00 the next day", "Undoes last night's reset. mercy H1 also carries that task over to today."],
    ], [0.17, 0.25, 0.58], code_cols=(0,)))
    s.append(callout("Tip.", f"Keep the list short. The cap of 6 open tasks exists because a short list gets finished. "
                     f"If you really need more today, add {code('--force')}, or change the cap with {code('config max.tasks 8')}.",
                     bg=WARN_SOFT, bar=colors.HexColor("#e0a030")))
    s.append(PageBreak())
    return s


def devices():
    s = section(6, "On every device",
                "PyTodo saves everything on the device first, so it's instant and works offline. "
                "Pairing adds a free cloud copy that keeps your devices in step.")
    s.append(P("Pair a second device", h2))
    s.append(terminal([
        "$ pair new",
        "{g}[✔] Pairing key generated: 4F7K2Q9X",
        "{d}Run 'link 4F7K2Q9X' on your other phone/laptop to sync instantly without passwords.",
    ]))
    s.append(P(f"Type {code('pair link 4F7K2Q9X')} on the other device and both share one list. "
               f"{code('code')} shows your key again, {code('sync')} syncs right now, and {code('unlink')} disconnects a device. "
               "Treat the key like a password: anyone who has it can see your tasks.", body))
    s.append(P("Install it as an app", h2))
    s.append(P(f"In Chrome or Edge, use “Install app” in the address bar; on iPhone, Share → Add to Home Screen. "
               "The installed app opens without a browser frame and works with no connection.", body))
    s.append(P("Reminders", h2))
    s.append(table([
        ["Command", "What you get"],
        ["config notifications on", "A notification 15 minutes before each deadline, and at 23:00 and 23:45 while tasks are "
                                    "open. With a pairing key they arrive even when PyTodo is closed."],
        ["config email you@example.com", "Deadline reminders and an end-of-day summary by email (you confirm the address first)."],
        ["calendar", "A calendar file with your timed tasks and alarms, for your phone's own calendar."],
    ], [0.38, 0.62], code_cols=(0,)))
    s.append(P("Make it yours", h2))
    s.append(table([
        ["Command", "What it changes"],
        ["theme dracula", "Colours (7 themes; theme on its own lists them)"],
        ["sound off", "Sound effects"],
        ["config fontsize 16", "Text size, 10 to 24"],
        ["config animations off", "Motion effects (off automatically if your device asks for reduced motion)"],
        ["config retro on", "An old CRT-screen look"],
        ["config retention 7", "How many days unfinished tasks stay in history (1 to 7)"],
        ["export  ·  import merge <json>", "Back up to a file, and restore from one"],
    ], [0.38, 0.62], code_cols=(0,)))
    s.append(PageBreak())
    return s


def cheat_sheet():
    s = section(7, "Cheat sheet")
    rows = [["Command", "What it does"]] + [[c, d] for c, d in HELP_ROWS]
    s.append(table(rows, [0.42, 0.58], code_cols=(0,), compact=True))
    s.append(P("Keys", h2))
    s.append(table([
        ["Key", "Does"],
        ["Tab", "Complete a command or task ID"],
        ["↑ / ↓", "Earlier commands"],
        ["Ctrl+L", "Clear the screen"],
        ["Ctrl+A / Ctrl+E, Ctrl+W, Ctrl+U", "Start / end of line, delete a word, delete the line"],
        ["Any key while output prints", "Show the rest at once"],
    ], [0.42, 0.58], code_cols=(0,), compact=True))
    return s


def check_commands():
    words = set(_USED_COMMANDS)
    for c, _ in HELP_ROWS:
        words.add(c.split()[0])
    missing = sorted(w for w in words if w not in COMMANDS and w not in ("clear", "guide"))
    if missing:
        raise SystemExit(f"build_guide: the guide shows commands that don't exist: {', '.join(missing)}")
    # Inline code(...) mentions, e.g. code('revive H1'): check their first word too.
    src = open(__file__, encoding="utf-8").read()
    inline = {m.split()[0] for m in re.findall(r"code\('([^']+)'\)", src)}
    inline -= {"--force", "--noise", "guide"}
    bad = sorted(w for w in inline if w not in COMMANDS)
    if bad:
        raise SystemExit(f"build_guide: inline commands that don't exist: {', '.join(bad)}")


def build(out_path: str) -> None:
    doc = SimpleDocTemplate(out_path, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                            topMargin=18 * mm, bottomMargin=20 * mm, title="PyTodo user guide",
                            author="PyTodo", subject="How PyTodo works and how to use it well")
    story = cover() + why() + first_steps() + reading() + day() + bad_days() + devices() + cheat_sheet()
    check_commands()
    doc.build(story, onFirstPage=_furniture, onLaterPages=_furniture)


if __name__ == "__main__":
    site_copy = os.path.join(ROOT, "guide.pdf")
    build(site_copy)
    docs_copy = os.path.join(ROOT, "docs", "PyTodo_CLI_User_Guide.pdf")
    shutil.copyfile(site_copy, docs_copy)
    print(f"Wrote {site_copy} ({os.path.getsize(site_copy) // 1024} KB) and {docs_copy}")
