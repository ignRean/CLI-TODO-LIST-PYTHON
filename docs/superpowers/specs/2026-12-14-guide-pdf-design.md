# Guide PDF + `guide` command — design (2026-12-14)

## Intent
New users land on a bare terminal prompt. Before the commands make sense they need the idea:
tasks expire at midnight, no rollover, accountability, streaks. A short PDF guide, opened from
inside the app, explains what PyTodo is, why it differs from other to-do apps, and how to use it well.

## Goals
- Rewrite `docs/PyTodo_CLI_User_Guide.pdf` for v2.9: ~8–10 pages, calm tone, accurate.
  Sections: why PyTodo is different; your first 5 minutes; a daily rhythm (plan → focus → done →
  retro); the safety nets (giveup, history/revive, mercy/freeze, undo); sync & settings; one-page cheat sheet.
- New command `guide` (alias `help pdf` / `help guide`) that opens it.
  - Browser: opens `/guide.pdf` in a new tab; service worker caches it so it works offline.
  - Local terminal: opens the PDF in the default viewer (bundled copy, else the hosted URL).
- Mention it in the first-visit welcome text and the `help` list.

## Non-goals
- No interactive tutorial; no HTML guide page.
- No changes to existing commands' behaviour.

## Anti-goals
- A guide that contradicts the app (wrong codes, missing commands) — every command shown must exist.
- A multi-MB file that slows offline install — target well under 500 KB.

## Approaches
1. **Generate the PDF from a script (reportlab) in `scripts/build_guide.py`** — picked. Reproducible,
   easy to update each release, small file, text matches `help.py`.
2. Hand-design in a doc tool and export — prettier but drifts out of date; nobody re-exports it.
3. HTML guide page instead of PDF — lighter and searchable, but the user asked for a PDF.

## Builder's calls
- Command name `guide`, because hyphenated verbs don't exist elsewhere in the app; `help pdf`/`help guide` route to it.
- Old PDF moved to `_archive`-style replacement: the generated file is written to `guide.pdf` at the site root
  (served + cached) and copied to `docs/PyTodo_CLI_User_Guide.pdf`.
- Opening in the browser goes through a new `PyTodoBridge.openUrl(url)`.
