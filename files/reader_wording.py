"""Whole report reader wording: one scan, one cleaner.

The report document is one reader surface. Every visible text
node and every reader-facing attribute must carry full words.
The banned shorthand tokens are the verifier list, plus the
short forms the report itself used for expected goals, value
margin, language model, return on stakes, not publicly
available, points per game, wins draws and losses, average,
closing line value, Coordinated Universal Time, the simulated
reality league, the negative binomial proof and harm. Lower
case spellings of the same short forms count too. A token
inside a compound field name in leg evidence text counts,
because the reader still sees the short form.

Exact values are not prose and keep their exact bytes: visible
load links and other addresses, email addresses, file names,
paths, handles, approved category names and booking code
shaped tokens. The scan masks those spans and the cleaner
protects them, so a visible code and its visible load link
always agree with the copy value and the link target.

Script, style and comment content is not reader text in the
generated documents and stays untouched. The tokeniser is
quote aware, so a greater-than sign inside a quoted attribute
value does not end the tag, and a less-than sign used as a
comparison in reader text does not swallow the words after it.

Generators fix their own strings at source where they own the
wording. This module is the output boundary for recorded text
the generator does not own, such as rationale and evidence
strings written by earlier stages, and the scan is the proof
that the finished document carries none of the banned forms.
"""
from __future__ import annotations

import html as _html
import re

BANNED_DASHES = ("\u2014", "\u2013")
SHORTHAND = ("c_hat", "lb_ev", "LB EV", "pts", "WAT", "wat",
             "NO_BET", "SELECTION", "final_p", "xG", "xg",
             "EV", "ev", "LLM", "llm", "ROI", "roi", "NPA",
             "npa", "PPG", "ppg", "WDL", "wdl", "Avg", "avg",
             "n/a", "CLV", "clv", "UTC", "utc", "SRL", "srl",
             "NB", "HARM")

_COMPOUND_REPLACEMENTS = (
    ("mean_lb_ev", "mean cautious value margin"),
    ("negative_lb_ev_share",
     "negative cautious value margin share"),
    ("lb_best_agrees_with_pick",
     "cautious value margin best agrees with the shipped pick"),
    ("mu_total", "expected total goals"),
    ("w_hat", "learned blend weight"),
    ("ev_plus_six", "value margin plus six"),
    ("xg_10", "expected goals 10"),
    ("no_xg", "no expected goals"),
    ("(H3/F5)", "(priced candidates)"),
    ("F7 INTERIM BANDS", "interim bands"),
    ("THIN-DATA", "Thin data"),
)

_TOKEN_REPLACEMENTS = (
    ("LB EV", "cautious value margin"),
    ("lb_ev", "cautious value margin"),
    ("c_hat", "estimated chance"),
    ("final_p", "final estimated chance"),
    ("NO_BET", "No bet"),
    ("SELECTION", "Selection"),
    ("WAT", "Nigerian time"),
    ("wat", "Nigerian time"),
    ("pts", "points"),
    ("xG", "expected goals"),
    ("xg", "expected goals"),
    ("EV", "value margin"),
    ("ev", "value margin"),
    ("LLM", "language model"),
    ("llm", "language model"),
    ("ROI", "return on stakes"),
    ("roi", "return on stakes"),
    ("NPA", "Not publicly available"),
    ("npa", "Not publicly available"),
    ("PPG", "points per game"),
    ("ppg", "points per game"),
    ("WDL", "wins, draws and losses"),
    ("wdl", "wins, draws and losses"),
    ("Avg", "Average"),
    ("avg", "average"),
    ("n/a", "Not publicly available"),
    ("CLV", "closing line value"),
    ("clv", "closing line value"),
    ("UTC", "Coordinated Universal Time"),
    ("utc", "Coordinated Universal Time"),
    ("SRL", "simulated reality league"),
    ("srl", "simulated reality league"),
    ("NB", "negative binomial"),
    ("HARM", "harm"),
)

# Exact values keep their exact bytes. Approved category names
# stay as approved on every channel, so the value margin plus
# six category keeps its approved name here too.
_EXACT_RE = re.compile(
    r"https?://[^\s<>\"']+"
    r"|[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
    r"|\bEV\+ Six\b"
    r"|\b[\w./-]+\.(?:json|html|py|md|txt|csv|js|css)\b"
    r"|(?:~/|/(?:home|tmp|workspace|var|etc)/)[\w./-]*"
    r"|@[\w]+"
    r"|\b(?=[A-Z0-9_]*\d)(?=[A-Z0-9_]*[A-Z])[A-Z0-9_]{4,}\b")

_READER_ATTRS = ("title", "aria-label", "aria-description",
                 "aria-valuetext", "alt", "placeholder", "label")
_ATTR_RE = re.compile(
    r"(?<![-\w])(%s)(\s*=\s*)"
    r"(?:'([^']*)'|\"([^\"]*)\"|([^\s>]+))"
    % "|".join(_READER_ATTRS), re.IGNORECASE)


def _token_pattern(token):
    # Underscore neighbours still count: a compound field name
    # such as mean_lb_ev or edge_pts shows the short form to
    # the reader exactly as the bare token does. Exact code
    # shaped spans are masked before this pattern ever runs.
    return re.compile(r"(?<![A-Za-z])%s(?![A-Za-z])"
                      % re.escape(token))


_TOKEN_PATTERNS = tuple(
    (token, _token_pattern(token)) for token in SHORTHAND)
_COMPOUND_PATTERNS = tuple(
    (_token_pattern(short), full)
    for short, full in _COMPOUND_REPLACEMENTS)
_REPLACEMENT_PATTERNS = tuple(
    (_token_pattern(short), full)
    for short, full in _TOKEN_REPLACEMENTS)


def _protect_exact(text):
    """Replace exact values with placeholders, return both."""
    kept = []

    def _keep(match):
        kept.append(match.group(0))
        return "\x00%d\x00" % (len(kept) - 1)

    return _EXACT_RE.sub(_keep, text), kept


def _restore_exact(text, kept):
    for index, value in enumerate(kept):
        text = text.replace("\x00%d\x00" % index, value)
    return text


def _mask_exact(text):
    return _EXACT_RE.sub(" ", text)


def clean_reader_text(text):
    """One reader string with every banned form in full words.

    Entities are decoded first, so a numeric dash entity or an
    entity-encoded token is cleaned like the plain form. The
    result is escaped for HTML text, so decoded angle brackets
    can never become markup.
    """
    out = _html.unescape(str(text or ""))
    out, kept = _protect_exact(out)
    for dash in BANNED_DASHES:
        out = out.replace(dash, "-")
    # Internal finding codes name no reader meaning and come
    # out with their brackets, for example a proof reference
    # recorded beside a coverage sentence.
    out = re.sub(r"\s*\(F-\d+\)", "", out)
    out = re.sub(r"(?<![A-Za-z])F-\d+(?![A-Za-z])",
                 "the recorded finding", out)
    for pattern, full in _COMPOUND_PATTERNS:
        out = pattern.sub(full, out)
    # A points field suffix reads as full words, for example
    # edge_pts becomes edge in points.
    out = re.sub(r"(?<=[A-Za-z])_pts(?![A-Za-z])",
                 " in points", out)
    for pattern, full in _REPLACEMENT_PATTERNS:
        out = pattern.sub(full, out)
    # Remaining compound codes read as separate full words:
    # a category or reason code such as lottery_ticket or
    # no_odds is internal naming, not reader wording. Exact
    # values were protected above and are restored below.
    out = re.sub(r"(?<=[A-Za-z0-9])_(?=[A-Za-z0-9])", " ", out)
    out = _restore_exact(out, kept)
    return _html.escape(out, quote=False)


def _parts(document):
    """Yield (kind, text) parts with a quote aware tokeniser.

    Kinds are text, tag, script, style and comment. A tag ends
    at the first greater-than sign outside quotes. A less-than
    sign that cannot start a tag stays reader text. An
    unclosed script, style or comment block protects the rest
    of the document instead of rewriting it as reader text.
    """
    text = str(document or "")
    index = 0
    length = len(text)
    while index < length:
        start = text.find("<", index)
        if start < 0:
            yield ("text", text[index:])
            return
        if start > index:
            yield ("text", text[index:start])
        lowered = text[start:start + 9].lower()
        if lowered.startswith("<!--"):
            end = text.find("-->", start + 4)
            if end < 0:
                yield ("comment", text[start:])
                return
            yield ("comment", text[start:end + 3])
            index = end + 3
            continue
        block = None
        for name in ("script", "style"):
            if lowered.startswith("<" + name) and (
                    start + 1 + len(name) >= length
                    or text[start + 1 + len(name)] in " \t\r\n/>"):
                block = name
                break
        if block:
            close = text.lower().find("</" + block, start)
            if close < 0:
                yield (block, text[start:])
                return
            end = text.find(">", close)
            if end < 0:
                yield (block, text[start:])
                return
            yield (block, text[start:end + 1])
            index = end + 1
            continue
        following = text[start + 1:start + 2]
        if not (following.isalpha() or following in "/!?"):
            yield ("text", "<")
            index = start + 1
            continue
        cursor = start + 1
        quote = None
        while cursor < length:
            char = text[cursor]
            if quote:
                if char == quote:
                    quote = None
            elif char in "\"'":
                quote = char
            elif char == ">":
                break
            cursor += 1
        if cursor >= length:
            yield ("tag", text[start:])
            return
        yield ("tag", text[start:cursor + 1])
        index = cursor + 1


def _reader_parts(document):
    """Yield (surface, text) for every reader string in order."""
    for kind, part in _parts(document):
        if kind == "text":
            yield ("text", _html.unescape(part))
        elif kind == "tag":
            for match in _ATTR_RE.finditer(part):
                value = match.group(3)
                if value is None:
                    value = match.group(4)
                if value is None:
                    value = match.group(5)
                yield (match.group(1).lower(),
                       _html.unescape(value or ""))


def visible_text(document):
    """All reader text in one document, space joined."""
    return " ".join(text for _surface, text
                    in _reader_parts(document) if text.strip())


def scan_reader_html(document, surface="report"):
    """Named findings for one whole reader document.

    Returns one finding per banned token with its total count
    and the reader surfaces it appeared on. Exact values are
    masked, so a booking code or file name never counts as
    shorthand. An empty list is the proof the document carries
    full words throughout.
    """
    counts = {}
    surfaces = {}
    for part_surface, text in _reader_parts(document):
        text = _mask_exact(text)
        for dash in BANNED_DASHES:
            found = text.count(dash)
            if found:
                counts["banned dash"] = \
                    counts.get("banned dash", 0) + found
                surfaces.setdefault("banned dash", set()).add(
                    part_surface)
        for token, pattern in _TOKEN_PATTERNS:
            found = len(pattern.findall(text))
            if found:
                counts[token] = counts.get(token, 0) + found
                surfaces.setdefault(token, set()).add(part_surface)
    return [{
        "code": "writing_banned_dash"
                if token == "banned dash" else "writing_shorthand",
        "surface": surface,
        "token": token,
        "count": counts[token],
        "reader_surfaces": sorted(surfaces[token]),
        "detail": "%s carries shorthand %s %d time(s) on %s. "
                  "Write the full words in a full sentence."
                  % (surface, token, counts[token],
                     ", ".join(sorted(surfaces[token]))),
    } for token in sorted(counts)]


def clean_reader_html(document):
    """One document with reader text in full words throughout.

    Only visible text nodes and reader-facing attributes are
    rewritten. Script, style, comments, links, data attributes
    and exact values keep their exact bytes. Cleaning twice
    gives the same document as cleaning once.
    """
    out = []
    for kind, part in _parts(document):
        if kind == "text":
            out.append(clean_reader_text(part))
        elif kind == "tag":
            def _clean_attr(match):
                value = match.group(3)
                quote = "'"
                if value is None:
                    value = match.group(4)
                    quote = '"'
                if value is None:
                    value = match.group(5)
                    quote = "'"
                cleaned = clean_reader_text(value or "")
                cleaned = cleaned.replace(quote, "&#39;"
                                          if quote == "'"
                                          else "&quot;")
                return "%s%s%s%s%s" % (
                    match.group(1), match.group(2), quote,
                    cleaned, quote)

            out.append(_ATTR_RE.sub(_clean_attr, part))
        else:
            out.append(part)
    return "".join(out)


def clean_and_scan(document, surface="report"):
    """Clean one document and refuse if anything banned remains.

    Returns the cleaned document. Raises ValueError naming the
    remaining findings, so a report that still carries banned
    shorthand fails closed instead of shipping.
    """
    cleaned = clean_reader_html(document)
    findings = scan_reader_html(cleaned, surface)
    if findings:
        raise ValueError(
            "%s still carries banned shorthand after cleaning: %s"
            % (surface, "; ".join(f["detail"] for f in findings)))
    return cleaned
