#!/usr/bin/env python3
"""revised_board.py — REVISED / FRESH board labelling (14 Dec 2026).

A revised board is a fresh re-analysis + re-booking that supersedes
the morning board (Peter's order, 14 Dec 2026). It is NOT the
--corrected recovery board, which supersedes a WITHHELD page; the two
must never share wording (the prep defect: --corrected WhatsApp text
said "supersedes the WITHHELD page" for a board that superseded the
morning codes).

Every message builder (report, Telegram codes text, WhatsApp board
job + main-chat package, Feeling Lucky message) renders the same
note from here so the channels cannot drift. The superseded morning
codes are passed in by the coordinator (--old-code "Name=CODE",
repeatable) — never hardcoded, never read from a stale file — and
the Feeling Lucky code is never accepted or listed here: Feeling
Lucky is WhatsApp-only and its revised message carries no old code.

Builders import this module lazily, only when --revised is passed,
so a run folder that has not synced it yet still builds the normal
board; a --revised build without it fails loud instead of shipping
an unlabelled board.
"""
import html
import re
import unicodedata

_CODE_RE = re.compile(r"^[A-Za-z0-9]{4,10}$")

# Default ignorable code points (Unicode DerivedCoreProperties):
# assigned shapes that render as nothing, so a slip name holding
# one can hide planted text in the plain revised note. Named as
# ranges so the whole set is refused at once (lane 4857), not
# shape by shape as each review finds the next one. Unassigned,
# private use and surrogate code points are refused by category
# in parse_old_codes beside this table.
_DEFAULT_IGNORABLE_RANGES = (
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C),
    (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F),
    (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F),
    (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0), (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D182),
    (0xE0000, 0xE0FFF),
)


def _is_default_ignorable(ch):
    """True when ch renders as nothing by default."""
    return any(lo <= ord(ch) <= hi
               for lo, hi in _DEFAULT_IGNORABLE_RANGES)


def parse_old_codes(specs):
    """['3 odds=ABC123', ...] -> [('3 odds', 'ABC123'), ...].

    Raises ValueError on anything malformed: a wrong do-not-place
    list is worse than no revised board, so this fails closed.
    """
    pairs = []
    seen_names = set()
    seen_codes = set()
    for spec in specs or []:
        name, sep, code = str(spec).partition("=")
        name, code = name.strip(), code.strip()
        if not sep or not name or not code:
            raise ValueError(
                f"--old-code must be 'Slip name=CODE', got {spec!r}")
        # The name prints verbatim in the plain revised note
        # (lane 4805): a control character such as a newline
        # could inject a planted instruction line into the
        # do-not-place safety text, so refuse it at parse.
        # C1 controls and the unicode line and paragraph
        # separators count too (lane 4827): some renderers
        # honour them as a new line inside the safety text.
        # Unicode format characters, category Cf, count too
        # (lane 4836): a bidi override such as U+202E can
        # visually reverse the text after it inside the
        # safety note, and zero width characters can hide
        # planted text in plain sight. Invisible shapes in
        # other categories count too (lane 4849): unassigned
        # (Cn), private use (Co) and surrogate (Cs) code
        # points print as nothing and can hide planted text
        # the same way. The full default ignorable set counts
        # too (lane 4857): the Khmer inherent vowels U+17B4
        # and U+17B5 and the Mongolian free variation
        # selectors U+180B to U+180F are category Mn, so a
        # category check alone missed them. The range table
        # above names the whole set at once. Honest accented
        # and right-to-left script names carry none of these
        # and parse unchanged.
        if any(ord(ch) < 32 or 127 <= ord(ch) <= 159
               or ord(ch) in (0x2028, 0x2029)
               or _is_default_ignorable(ch)
               or unicodedata.category(ch) in ("Cf", "Cn",
                                               "Co", "Cs")
               for ch in name):
            raise ValueError(
                "--old-code name must not hold control, "
                "format or invisible characters")
        if "feeling lucky" in name.lower():
            raise ValueError(
                "the Feeling Lucky code is never listed in board "
                f"messages (got --old-code {spec!r})")
        if not _CODE_RE.match(code):
            raise ValueError(
                f"--old-code code {code!r} is not a share code "
                "(4-10 letters/digits)")
        # One code in two cases is one code (lane 4773): the
        # cancelled list must never name it twice.
        if name.lower() in seen_names or code.upper() in seen_codes:
            raise ValueError(f"duplicate --old-code entry: {spec!r}")
        seen_names.add(name.lower())
        seen_codes.add(code.upper())
        pairs.append((name, code))
    return pairs


def require_old_codes(pairs):
    """A revised board without the superseded codes named would let
    the morning codes be placed by mistake — refuse to build it."""
    if not pairs:
        raise ValueError(
            "--revised requires at least one --old-code 'Name=CODE' "
            "naming this morning's superseded codes (DO NOT PLACE)")
    return pairs


def assert_disjoint(pairs, new_codes):
    """An old code that is also a new code means the coordinator
    passed the wrong list (or the re-booking did not happen).

    One code in two cases is one code (lane 4773), and a new
    code value may be comma-joined, so both sides compare by
    upper-case part. A cancelled code can never ride again as
    a new code in another case or inside a joined value. A
    plain string new_codes is one code value (lane 4805),
    never a list of characters to walk past the guard.
    A non-string entry such as bytes or a nested list
    refuses by name (lane 4827) instead of walking past
    the guard unseen. None and empty entries stay lawful,
    as existing callers pass them for codeless slips.
    """
    if isinstance(new_codes, (bytes, bytearray)):
        raise ValueError(
            "new board codes must be strings, got "
            f"{type(new_codes).__name__} - refusing to label")
    if isinstance(new_codes, str):
        new_codes = [new_codes]
    new = set()
    for c in new_codes or []:
        if c is None or (isinstance(c, str) and not c.strip()):
            continue
        if not isinstance(c, str):
            raise ValueError(
                "new board codes must be strings, got "
                f"{type(c).__name__} - refusing to label")
        if c.strip():
            new.update(part.strip().upper()
                       for part in c.split(",") if part.strip())
    clash = [code for _name, code in pairs if code.upper() in new]
    if clash:
        raise ValueError(
            "superseded --old-code(s) also appear as new board "
            f"codes: {', '.join(clash)} — refusing to label")
    return pairs


def revised_note(date_label, pairs):
    """Compact revised note: instruction first, old codes grouped.

    The cancelled codes stay named for safety, with no load link,
    but they no longer form one dense paragraph before the summary.
    """
    require_old_codes(pairs)
    grouped = []
    for index in range(0, len(pairs), 2):
        grouped.append("; ".join(
            f"{name} SportyBet code: {code}"
            for name, code in pairs[index:index + 2]))
    old_lines = "\n".join(grouped)
    return (
        f"REVISED / FRESH BOARD - {date_label}\n"
        "Use only the codes below. This morning's codes are "
        "cancelled. Do not place them.\n"
        f"Cancelled morning codes ({len(pairs)}), do not place:\n"
        f"{old_lines}\n"
        "Fixtures that had already kicked off could not be booked "
        "again. Any affected slip is labelled short in the board.")


def revised_banner_html(date_label, pairs):
    """Report banner: short warning first, old codes collapsed."""
    require_old_codes(pairs)
    items = "".join(
        "<li>%s SportyBet code: <b>%s</b></li>"
        % (html.escape(name), html.escape(code))
        for name, code in pairs)
    return (
        '<div class="revised-banner" role="alert" '
        'style="border:3px solid #b00020;background:#fff3f3;'
        'color:#7a0016;padding:12px 16px;margin:16px 0;'
        'font-weight:600">'
        f"<p><b>REVISED / FRESH BOARD - {html.escape(date_label)}</b></p>"
        "<p>Use only the codes below. This morning's codes are "
        "cancelled. Do not place them.</p>"
        f"<details><summary>Cancelled morning codes ({len(pairs)})"
        "</summary><ul>" + items + "</ul></details>"
        "<p>Fixtures that had already kicked off could not be "
        "booked again. Any affected slip is labelled short in "
        "the board.</p></div>")


def feeling_lucky_label(date_label):
    """Feeling Lucky revised label. No old code, ever — the morning
    Feeling Lucky code stays out of every message."""
    return (
        f"REVISED Feeling Lucky — {date_label} (supersedes this "
        "morning's Feeling Lucky — use only the code below; do not "
        "place this morning's Feeling Lucky code)")
