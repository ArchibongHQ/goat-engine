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
    return (f"{BOOKMAKER} code: {code} — Load: "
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
