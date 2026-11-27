"""Text helpers: cleaning input, measuring on-screen width (emoji/CJK), truncating and padding."""

import re
import unicodedata

from . import runtime


# 1. Sanitization & Visual Cell Alignment
ANSI_ESCAPE_RE = re.compile(r'\x1b(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])|[\x00-\x08\x0b-\x1f\x7f-\x9f]')


def sanitize_text(text: str) -> str:
    """Strips terminal escape sequences and non-printable control characters."""
    if not text:
        return ""
    return ANSI_ESCAPE_RE.sub('', str(text)).strip()


def is_wide_or_emoji(c: str) -> bool:
    cp = ord(c)
    if unicodedata.east_asian_width(c) in ('W', 'F'):
        return True
    if (0x1F300 <= cp <= 0x1FAFF) or (0x2600 <= cp <= 0x27BF) or (0x1F1E6 <= cp <= 0x1F1FF):
        return True
    return False


def get_visual_width(s: str) -> int:
    """Calculates visible terminal cell width, accounting for wide East-Asian characters & emojis."""
    clean = ANSI_ESCAPE_RE.sub('', s)
    width = 0
    for c in clean:
        cp = ord(c)
        if cp in (0x200D, 0xFE0E, 0xFE0F) or (0xE0100 <= cp <= 0xE01EF):
            continue
        width += 2 if is_wide_or_emoji(c) else 1
    return width


def truncate_visual(s: str, max_cells: int, suffix: str = "…") -> str:
    """Safely truncates raw string to max visual cells, appending suffix if truncated."""
    if max_cells <= 0:
        return ""
    clean = ANSI_ESCAPE_RE.sub('', s)
    if get_visual_width(clean) <= max_cells:
        return clean
    
    suffix_w = get_visual_width(suffix)
    target = max(1, max_cells - suffix_w)
    accum = []
    curr_w = 0
    for c in clean:
        cp = ord(c)
        if cp in (0x200D, 0xFE0E, 0xFE0F) or (0xE0100 <= cp <= 0xE01EF):
            accum.append(c)
            continue
        w = 2 if is_wide_or_emoji(c) else 1
        if curr_w + w > target:
            break
        accum.append(c)
        curr_w += w
    return "".join(accum) + suffix


def get_terminal_width() -> int:
    """Returns the current terminal column width via JS bridge with robust fallbacks."""
    try:
        cols = int(runtime.window.PyTodoBridge.getTerminalCols())
        if cols > 20:
            return cols
    except Exception:
        pass
    try:
        if hasattr(runtime.window, "term") and runtime.window.term.cols:
            return int(runtime.window.term.cols)
    except Exception:
        pass
    return 80


def pad_string(s: str, target_width: int, align: str = "left") -> str:
    """Pads a string to target terminal cell width, taking wide characters into account."""
    current_width = get_visual_width(s)
    pad_needed = max(0, target_width - current_width)
    if align == "right":
        return (" " * pad_needed) + s
    return s + (" " * pad_needed)
