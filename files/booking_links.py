"""SportyBet booking-code labels and load links for delivered boards.

Peter, 15 Dec 2026: every booked code on a daily delivered board
carries its booking/load link beside it, labelled SportyBet so the
reader knows which bookmaker the code is for. The word SportyBet is
allowed on daily delivered boards anywhere SportyBet codes appear;
that is the only exception, and it does not extend to other copy.

The URL pattern is the booker's own recorded shareURL shape,
verified in booking records: https://www.sportybet.com/ng/?shareCode=<code>
A recorded loadUrl is trusted only when it is exactly that shape for
the same code; anything else is rebuilt from the code, never carried
into a delivered board on trust.
"""
import html
import re
from urllib.parse import parse_qs, quote, urlparse

BOOKMAKER = "SportyBet"
# One strict SportyBet grammar, shared with the dashboard
# CODE_SHAPE so report and dashboard never disagree. Census
# of 352 real codes (lane 4920): every one is exactly six
# uppercase alphanumeric, 72 all letter, none lowercase,
# hyphen or underscore. Anything else is not a SportyBet
# code and fails closed by shape. Grammar never proves a
# code was booked: a six letter word passes the fence, and
# journal, reload identity and the link click prove the slip.
# Always fullmatch, never match with a dollar anchor: Python
# dollar matches before a trailing newline, which let a code
# plus newline validate and build a quoted link (lane 4962).
_CODE_RE = re.compile(r"[A-Z0-9]{6}")


def canonical_market_name(market, specifier="", home="", away=""):
    """One identity for proven SportyBet market display aliases.

    Booking identity remains market name, specifier and outcome.
    SportyBet reload names the same market differently from the
    listing name for a small proven set. Canonicalising only
    those aliases prevents a true reload reading as trimmed and
    minting a duplicate code, while specifier and outcome must
    still match exactly. Each rule is a name shape proven in
    booking logs, never a fixture.
    """
    name = " ".join(str(market or "").split())
    spec = str(specifier or "")
    if name == "Excluded Goals":
        return "Excluded Number of Goals"
    if name in ("Handicap", "Asian Handicap") or re.fullmatch(
            r"(?:Asian )?Handicap [+-]?\d+(?:[.:]\d+)?", name):
        return "Asian Handicap"
    clean_sheet = re.fullmatch(
        r"(Home|Away|Draw)(?: Team)? [Oo]r Any Clean Sheet", name)
    if clean_sheet:
        if clean_sheet.group(1) == "Draw":
            return "Draw or Any Clean Sheet"
        return "%s Team or Any Clean Sheet" % clean_sheet.group(1)
    half_clean_sheet = re.fullmatch(
        r"((?:1st|2nd) Half - )?(Home|Away)(?: Team)? Clean Sheet",
        name)
    if half_clean_sheet:
        return "%s%s Team Clean Sheet" % (
            half_clean_sheet.group(1) or "",
            half_clean_sheet.group(2))
    half_win_to_nil = re.fullmatch(
        r"(HT|1st Half|2nd Half) (Home|Away)(?: Team)? "
        r"[Tt]o Win to Nil(?: Yes/No| Y/N)?", name)
    if half_win_to_nil:
        half = ("1st Half" if half_win_to_nil.group(1) == "HT"
                else half_win_to_nil.group(1))
        return "%s %s Team to Win to Nil" % (
            half, half_win_to_nil.group(2))
    win_halves = re.fullmatch(
        r"(Home|Away)(?: Team)? [Tt]o Win (Both Halves|Either Half)",
        name)
    if win_halves:
        return "%s Team to Win %s" % (
            win_halves.group(1), win_halves.group(2))
    total = re.search(r"(?:^|&)total=([0-9]+(?:\.[0-9]+)?)", spec)
    if name.endswith(" & Total") and total:
        return name[:-len(" & Total")] + \
            " & Over/Under " + total.group(1)
    if name.endswith(" & Over/Under") and total:
        return name + " " + total.group(1)
    half_total = re.fullmatch(r"(1st|2nd) Half( -)? Total", name)
    if half_total:
        return "%s Half%s Over/Under" % (
            half_total.group(1), half_total.group(2) or "")
    if name in ("Home O/U", "Away O/U"):
        return name.replace("O/U", "Over/Under")
    for side, team in (("Home", home), ("Away", away)):
        if team and name == "%s Over/Under" % str(team).strip():
            return "%s Over/Under" % side
    if "X.5" in name:
        total = re.search(r"(?:^|&)total=([0-9]+(?:\.[0-9]+)?)", spec)
        if total:
            name = name.replace("X.5", total.group(1))
    return name


def split_codes(code):
    """Booked codes from a codes.json value (comma-joined parts).

    One code listed twice, in any case mix, is one code: dedupe
    case insensitively, first spelling and order kept, matching
    cancelled-code matching. Every caller (report links, copy
    buttons, basket metric, telegram, whatsapp, feeling lucky)
    then renders and counts the code once (lane 4737).
    """
    if not isinstance(code, str):
        return []
    parts = []
    seen = set()
    for part in code.split(","):
        part = part.strip()
        if part and part.upper() not in seen:
            seen.add(part.upper())
            parts.append(part)
    return parts


def _code_shape(code):
    """Length class and pattern class of a rejected code.

    Shape only, never the value: an invalid code can be a
    whitespace-padded valid code, and codes belong on the
    delivery surface only, never in an error that prints or
    journals (lane751 low)."""
    if not isinstance(code, str):
        if code is None:
            kind = "null"
        elif isinstance(code, bool):
            kind = "boolean"
        elif isinstance(code, (int, float)):
            kind = "number"
        elif isinstance(code, dict):
            kind = "object"
        elif isinstance(code, list):
            kind = "list"
        else:
            kind = "other"
        return "non-string", "non-string " + kind
    if not code:
        return "empty", "empty"
    if len(code) < 6:
        length = "under 6"
    elif len(code) == 6:
        length = "6"
    else:
        length = "over 6"
    if code != code.strip():
        pattern = "whitespace-padded"
    elif any(ch.isspace() for ch in code):
        pattern = "contains whitespace"
    elif "/" in code or "\\" in code:
        pattern = "contains slash"
    elif "?" in code or "#" in code:
        pattern = "contains query or fragment"
    elif not re.fullmatch(r"[A-Z0-9]+", code):
        pattern = "not six uppercase alphanumeric characters"
    else:
        pattern = "uppercase alphanumeric, length out of range"
    return length, pattern


def validate_share_code(code):
    """One share code from a server response or a stored file.

    Known codes are exactly six uppercase alphanumeric
    characters. Anything else, including slash, whitespace,
    query or path shape, lowercase, hyphen or underscore, is
    not a code and must never be stored, reloaded or delivered. The refusal
    names the shape only, never the rejected value."""
    if not isinstance(code, str) or not _CODE_RE.fullmatch(code):
        length, pattern = _code_shape(code)
        raise ValueError(
            "not a booking code (length class: %s; "
            "pattern class: %s)" % (length, pattern))
    return code


def load_url(code, recorded=None):
    """Verified SportyBet Nigeria load URL for one booked code.

    A recorded URL is used only when it is exactly the canonical
    shape for this code: https, the SportyBet host with no
    credentials or port, the Nigeria path, one shareCode query
    value and nothing else. Anything else is rebuilt locally."""
    code = validate_share_code(code)
    if isinstance(recorded, str) and recorded:
        parsed = urlparse(recorded)
        if (parsed.scheme == "https"
                and parsed.netloc == "www.sportybet.com"
                and not parsed.username and not parsed.password
                and parsed.path == "/ng/"
                and not parsed.fragment
                and parse_qs(parsed.query) == {"shareCode": [code]}):
            return recorded
    return "https://www.sportybet.com/ng/?shareCode=" + quote(code, safe="")


def validated_code_info(data):
    """(code, loadUrl) from a share response, or raise.

    The server shareURL is never stored as returned. The load
    URL is the validated recorded shape or a local rebuild."""
    data = data if isinstance(data, dict) else {}
    code = validate_share_code(data.get("shareCode"))
    return code, load_url(code, data.get("shareURL"))


def partition_code_parts(code, exclude_upper=None):
    """(valid_parts, invalid_count) for a recorded code value.

    Recorded codes are data, not a fresh booking response, so
    one corrupt part must never crash a report or message
    through link validation (lane 4956). Valid parts dedupe
    case insensitively, first spelling and order kept, matching
    split_codes. Invalid parts are distinct parts after that
    case insensitive dedupe, named by shape only by callers,
    never echoed or linked. Excluded parts (cancelled codes)
    drop silently.
    """
    valid = []
    seen = set()
    invalid = set()
    exclude = exclude_upper or set()
    for part in split_codes(code):
        if part.upper() in exclude:
            continue
        try:
            validate_share_code(part)
        except ValueError:
            invalid.add(part)
            continue
        if part.upper() not in seen:
            seen.add(part.upper())
            valid.append(part)
    return valid, len(invalid)


def numbered_basket_values(codes):
    """Singles Basket numbered code values in numeric order.

    Numbered keys sort on their numeric tail, so 2 comes
    before 10 in copy buttons, links and telegram lines
    (lane 4956). Duplicate values keep first position.
    A tail counts only as bounded ASCII digits: isdigit also
    accepts shapes int refuses, such as a superscript, and a
    huge digit tail passes the int conversion limit, so one
    corrupt key crashed the whole report (lane 4983). Corrupt
    tails drop here, honest numbering sits far below the bound.
    """
    numbered = []
    for key in codes or {}:
        if not codes.get(key):
            continue
        text = str(key)
        if text.startswith("Singles Basket "):
            tail = text.rsplit(" ", 1)[-1]
        elif text.startswith("singles_basket_"):
            tail = text.rsplit("_", 1)[-1]
        else:
            continue
        if tail.isascii() and tail.isdigit() and len(tail) <= 6:
            numbered.append((int(tail), text, codes[key]))
    values = []
    for _number, _key, value in sorted(numbered):
        if value not in values:
            values.append(value)
    return values


def code_text(code, recorded=None):
    """Plain-text label + link, for Telegram, WhatsApp and chat."""
    return (f"{BOOKMAKER} code: {code} - Load: "
            f"{load_url(code, recorded)}")


def codes_text(code, recorded=None):
    """code_text for every part of a comma-joined booked code."""
    parts = split_codes(code)
    if len(parts) == 1:
        return code_text(parts[0], recorded)
    return "; ".join(code_text(part) for part in parts)


def code_html(code, recorded=None, bold=False):
    """HTML label + clickable full load URL, for report/scorecard."""
    url = load_url(code, recorded)
    shown = f"<b>{html.escape(str(code))}</b>" if bold else html.escape(str(code))
    return (f"{BOOKMAKER} code: {shown}<br>"
            f'<a href="{html.escape(url, quote=True)}">'
            f"Load: {html.escape(url)}</a>")


def codes_html(code, recorded=None, bold=False):
    parts = split_codes(code)
    if len(parts) == 1:
        return code_html(parts[0], recorded, bold=bold)
    return "<br>".join(code_html(part, bold=bold) for part in parts)
