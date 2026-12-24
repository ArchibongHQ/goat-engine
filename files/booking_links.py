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
_CODE_RE = re.compile(r"^[A-Za-z0-9_-]+$")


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
        r"(Home|Away)(?: Team)? [Oo]r Any Clean Sheet", name)
    if clean_sheet:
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
    """Booked codes from a codes.json value (comma-joined parts)."""
    if not isinstance(code, str):
        return []
    return [part.strip() for part in code.split(",") if part.strip()]


def load_url(code, recorded=None):
    """Verified SportyBet Nigeria load URL for one booked code."""
    code = str(code or "").strip()
    if not _CODE_RE.match(code):
        raise ValueError(f"not a booking code: {code!r}")
    if isinstance(recorded, str) and recorded:
        parsed = urlparse(recorded)
        if (parsed.scheme == "https"
                and parsed.netloc == "www.sportybet.com"
                and parsed.path == "/ng/"
                and parse_qs(parsed.query).get("shareCode") == [code]):
            return recorded
    return "https://www.sportybet.com/ng/?shareCode=" + quote(code, safe="")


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
