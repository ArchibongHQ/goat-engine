#!/usr/bin/env python3
"""Send GOAT AI board deliveries through the dedicated Telegram bot.

Uses Secure Vault surrogate custom.telegram (Peter override
17 Dec 2026; VM .env cannot be edited by Peter). No raw token here.
The token is never in this file, never in any process argument (neither
this script's nor curl's), never printed and never in a log. Telegram
requires the token in the request URL path, so that URL is fed to curl
through its stdin config (-K -), never as a curl argument: argv is
world-readable via ps / /proc/<pid>/cmdline for the life of the process.
There is no --token flag; tests inject a fake token only through the
token_override function parameter.

Commands:
    send_telegram.py verify
    send_telegram.py get-chat-id
    send_telegram.py send-text --chat-id <id> --file <text file> [--artifact <name>]
    send_telegram.py send-document --chat-id <id> --file <path> [--caption <text>] [--artifact <name>]

--artifact names the ledger artifact (F-336, 12 Dec 2026): send-text
defaults to codes_text and send-document to the file basename, but a
withheld/other notice MUST pass its own artifact (e.g.
all_fixtures_withheld) -- hardcoding codes_text made the 12 Dec
all-fixtures withheld notice clash with the already-SENT codes text,
so it was refused and completeness reported NEVER_ATTEMPTED.

The chat id comes from --chat-id, from hidden_files/telegram.json,
or from TELEGRAM_CHAT_ID in the .env — in that order. It is never invented.

Transport is curl, the same style as the Bookie scripts (E2/E3),
because urllib truncates responses on this egress path and curl handles
the multipart upload for sendDocument. Text is sent with NO parse mode,
so no markup escaping can fail a send. A 429 waits the returned
retry_after and retries once. A 403 fails clearly (bot blocked, or
Start never pressed) and is never retried silently.
"""
import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import goat_env

# ORACLE import item 1: the delivery ledger (dedupe + 2xx != delivery).
# Lives beside this file in the goal files dir; stdlib only.
import delivery_ledger as dl
import delivery_deadline as dd
import reader_wording
def _load_withheld_page():
    """Load the withheld_page.py beside this file, by path.

    A plain import can return a stale copy another module loaded
    from a different tree (live drift): the gate then runs old
    rules or crashes on a new signature. The sibling file is the
    version synced with this one; absence fails closed upstream.
    """
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "withheld_page.py")
    loaded = sys.modules.get("withheld_page")
    if loaded is not None and os.path.abspath(
            getattr(loaded, "__file__", "") or "") == path:
        return loaded
    try:
        spec = importlib.util.spec_from_file_location(
            "withheld_page", path)
        mod = importlib.util.module_from_spec(spec)
        # Register under the plain name: a private alias splits
        # WithheldPageUnsafeError identity, so callers catching the
        # imported class miss the sibling copy's raises.
        sys.modules["withheld_page"] = mod
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None

_withheld_page = _load_withheld_page()

API_TEMPLATE = "https://api.telegram.org/bot{}/"
CHAT_FILE = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/hidden_files/telegram.json"
)
MAX_TEXT = 4096          # Bot API: sendMessage text is 1-4096 characters
MAX_CAPTION = 1024       # Bot API: captions are 1024 characters
MAX_DOCUMENT = 50 * 1024 * 1024   # Bot API: sendDocument up to 50 MB
PACE_SECONDS = 1.1       # Bot API: about 1 message per second per chat
MAX_RETRY_WAIT = 120     # never sleep longer than this on a 429

# Adaptive egress setup budget (18 Dec 2026 evening). Proxy CONNECT
# plus TLS setup is intermittent: 3 to 5 s in quiet samples, over
# 30 s in the spikes that killed poll windows with curl rc=28 after
# fixed 15 s and 30 s connect caps. Every curl call reports its
# setup time (time_pretransfer) in the write-out; the allowance for
# the next call is twice the slowest recent setup plus 15 s, held
# between 45 s and 90 s. It rises at once on a slow sample and
# decays slowly, so one fast sample cannot reopen the failure.
SETUP_ALLOWANCE_MIN = 45
SETUP_ALLOWANCE_MAX = 90
_LAST_SETUP_SECONDS = None


def last_setup_seconds():
    """Slowest recent measured connection setup, or None."""
    return _LAST_SETUP_SECONDS


def setup_allowance_seconds():
    """Connect budget for the next call, from measured setup."""
    if _LAST_SETUP_SECONDS is None:
        return SETUP_ALLOWANCE_MIN
    return max(SETUP_ALLOWANCE_MIN, min(
        SETUP_ALLOWANCE_MAX,
        int(math.ceil(_LAST_SETUP_SECONDS * 2 + 15))))


def _record_setup(sample):
    global _LAST_SETUP_SECONDS
    if sample is None or sample <= 0:
        return
    if _LAST_SETUP_SECONDS is None:
        _LAST_SETUP_SECONDS = float(sample)
    else:
        _LAST_SETUP_SECONDS = max(float(sample),
                                  _LAST_SETUP_SECONDS * 0.85)


class TelegramError(RuntimeError):
    """A failed Bot API call, with a message safe to show the operator."""

    def __init__(self, message, *, http_code=None, error_code=None, kind=None):
        super().__init__(message)
        self.http_code = http_code
        self.error_code = error_code
        self.kind = kind  # "terminal" | "rate_limited" | "api_error" | "transport" | "unparseable"


# Whole-send deadline (2 Jan 2027): the withheld send timed out
# twice at the caller with no ledger record, because each curl
# call was bounded but the send as a whole was not, and an
# outside kill left no named outcome. The send loop now runs
# under one deadline; expiry raises a transport TelegramError,
# which the caller records as AMBIGUOUS in the ledger, and the
# ledger then refuses any duplicate retry. 180 seconds covers
# the adaptive connect allowance plus a 429 wait; a caller with
# a shorter budget passes --timeout-seconds.
DEFAULT_SEND_TIMEOUT_SECONDS = 180.0


def _validated_send_budget(args):
    """Whole-send budget in seconds, validated before any send.

    Only a missing or None budget earns the default. Zero,
    negative, non-finite and non-number budgets refuse by name:
    zero used to fall through to the default, and a negative
    budget used to reach the deadline only after the ledger
    intent was recorded, so a purely local argument error was
    written up as an ambiguous send and blocked the corrected
    retry. Callers validate before recording any ledger intent,
    so an invalid budget leaves no ledger trace at all.
    """
    budget = getattr(args, "timeout_seconds", None)
    if budget is None:
        return DEFAULT_SEND_TIMEOUT_SECONDS
    if isinstance(budget, bool) \
            or not isinstance(budget, (int, float)) \
            or not math.isfinite(float(budget)) \
            or float(budget) <= 0:
        raise TelegramError(
            "invalid send timeout %r: --timeout-seconds must be "
            "a positive number of seconds; nothing was sent and "
            "no ledger intent was recorded" % (budget,))
    return float(budget)


def _send_deadline(args, step):
    """Deadline context naming expiry as a transport timeout."""
    from contextlib import contextmanager

    @contextmanager
    def _ctx():
        budget = _validated_send_budget(args)
        try:
            with dd.deadline(budget, step):
                yield
        except dd.DeliveryTimeout as exc:
            if str(exc).startswith("delivery_timeout_invalid"):
                # A local argument error, not a send outcome:
                # never dress it up as an ambiguous delivery.
                raise TelegramError(str(exc)) from None
            raise TelegramError(
                "%s; the message may or may not have reached "
                "Telegram, so the ledger records AMBIGUOUS and "
                "no duplicate retry is allowed" % exc,
                kind="transport") from None
    return _ctx()


def build_url(method, token_override=None):
    """The method URL with the credential in the path, as /bot{}/ requires.

    The credential is a Secure Vault surrogate, or token_override in tests
    (fake tokens only) — never from a command-line argument, never
    printed, never logged. The returned URL carries the token, so it
    must only ever reach curl via the stdin config in call_api(); it
    is never printed or logged anywhere in this script.
    """
    if token_override:
        return ("https://api.telegram.org/bot"
                + urllib.parse.quote(token_override, safe="") + "/" + method)
    sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
    try:
        from dynamic_credentials import dynamic_credential_entry
    except ImportError as exc:
        # Fail closed by name anywhere the vault helper is absent
        # (hosted CI, a fresh box), never a bare ModuleNotFound.
        raise TelegramError(
            "Telegram vault helper unavailable: %s" % exc,
            kind="transport")
    entry = dynamic_credential_entry("custom.telegram")
    if entry.get("placement") != {"url_path_segment": "/bot{}"}:
        raise TelegramError("Telegram vault placement mismatch", kind="transport")
    surrogate = str(entry["surrogate"]).strip()
    if not surrogate.startswith("hsurr:"):
        raise TelegramError("Telegram vault surrogate missing", kind="transport")
    # Raw surrogate required: quoting hsurr: breaks Sentinel swap (404).
    return "https://api.telegram.org/bot" + surrogate + "/" + method


def _curl_config_line(option, value):
    """One curl -K config line: option = "value", safely quoted.

    Backslash, double-quote, CR, LF and tab are escaped for curl's
    config parser (verified against curl 8.5.0: it un-escapes \\, \",
    \r, \n, \t inside a quoted value). A raw newline could otherwise
    inject extra config options; the escaped form cannot, and a
    multi-line caption survives the trip byte-for-byte.
    """
    escaped = (value.replace("\\", "\\\\").replace('"', '\\"')
               .replace("\r", "\\r").replace("\n", "\\n")
               .replace("\t", "\\t"))
    return '%s = "%s"' % (option, escaped)


def curl_call(args, timeout, config_lines=(), connect_timeout=None):
    """Run curl with non-secret argv only. Returns (rc, stdout).

    The token-bearing URL (and any form fields) travel in config_lines,
    fed to curl on stdin via -K -, so they never appear in curl's argv
    (world-readable in ps / /proc/<pid>/cmdline). As a regression guard,
    any argv entry that looks like a Bot API URL is refused before exec,
    without echoing it.
    """
    for arg in args:
        if "api.telegram.org" in arg:
            raise TelegramError(
                "refusing to pass a Bot API URL as a curl argument; "
                "it must go through the stdin config", kind="transport")
    config = ("\n".join(config_lines) + "\n").encode("utf-8")
    if connect_timeout is None:
        connect_timeout = setup_allowance_seconds()
    connect_timeout = max(5, min(int(connect_timeout),
                                 SETUP_ALLOWANCE_MAX))
    try:
        # --connect-timeout is the adaptive setup allowance above,
        # or the caller's budget-capped value. The -m cap still
        # bounds the whole call, so a dead proxy cannot eat past
        # the caller's deadline.
        out = subprocess.run(
            ["curl", "-s", "--connect-timeout", str(connect_timeout),
             "-m", str(timeout), "-K", "-"] + args,
            input=config, capture_output=True, timeout=timeout + 5)
    except subprocess.TimeoutExpired:
        raise TelegramError(
            "curl timed out after %ss; the request may or may not have "
            "reached Telegram, so check the chat history on Peter's "
            "device before retrying a send (getUpdates returns only "
            "inbound updates and cannot confirm an outbound send)"
            % timeout, kind="transport")
    return out.returncode, out.stdout


def curl_json(args, timeout, config_lines=(), connect_timeout=None):
    """Run curl with non-secret args; URL/fields in config_lines (stdin).

    Body goes to a temp file, HTTP code comes from -w. Returns
    (http_code, parsed_json). Raises TelegramError on a curl failure or
    an unparseable body. The URL is never in argv and never included in
    an error message.
    """
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix="send_telegram_", suffix=".json")
        os.close(fd)
        rc, stdout = curl_call(
            args + ["-o", tmp, "-w",
                    "%{http_code} %{time_appconnect} "
                    "%{time_pretransfer} %{time_total}"],
            timeout, config_lines, connect_timeout=connect_timeout)
        # Write-out timing feeds the adaptive allowance even on a
        # failed call: on rc=28 the elapsed total is a lower bound
        # for setup, which is exactly the sample the next call
        # needs. Old fakes that print only the code still parse.
        fields = stdout.decode("utf-8", errors="replace").split()
        http_code = None
        if fields:
            try:
                http_code = int(fields[0])
            except ValueError:
                http_code = None
        if len(fields) >= 4:
            try:
                pretransfer = float(fields[2])
                total = float(fields[3])
            except ValueError:
                pretransfer = total = 0.0
            _record_setup(pretransfer if pretransfer > 0 else
                          (total if rc == 28 else 0.0))
        if rc != 0:
            raise TelegramError(
                "curl failed (rc=%d) calling the Bot API; check the network "
                "and retry" % rc, kind="transport")
        if http_code is None:
            raise TelegramError("curl returned no HTTP code",
                                kind="unparseable")
        with open(tmp, "rb") as f:
            raw = f.read()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise TelegramError(
                "Telegram returned HTTP %d with a body that is not JSON"
                % http_code, http_code=http_code, kind="unparseable")
        return http_code, payload
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)


def call_api(url, curl_args, timeout, config_lines=(),
             connect_timeout=None):
    """One Bot API call with the 404/429/403/401 rules. Returns result.

    A 404 retries once inside the same total timeout budget: the
    request was rejected before the Bot API method ran, so the retry
    cannot duplicate a send or reply. A second 404 is terminal. A 429
    waits the returned retry_after (capped) and retries once, also
    inside the budget. A 403 fails at once with a clear message. A 401
    fails at once: the token is bad. Any other non-ok reply fails with
    Telegram's own description. The token-bearing URL is passed to curl
    only via its stdin config (-K -); it is never in any argv, printed,
    or logged. curl_args must therefore contain non-secret options only.
    """
    config = [_curl_config_line("url", url)] + list(config_lines)
    wait = None
    started = time.monotonic()
    retried_404 = False
    retried_429 = False
    while True:
        if wait is not None:
            time.sleep(wait)
            wait = None
        # The timeout is a total budget across retries, so a retry
        # can never push a poll past its window deadline.
        remaining = timeout - (time.monotonic() - started)
        if remaining < 1:
            raise TelegramError(
                "no timeout budget left to retry the Bot API call",
                kind="transport")
        http_code, payload = curl_json(
            curl_args, remaining, config,
            connect_timeout=connect_timeout)
        if payload.get("ok"):
            return payload.get("result")
        error_code = payload.get("error_code", http_code)
        description = payload.get("description", "no description")
        if error_code == 404 and not retried_404:
            retried_404 = True
            print("transient 404 from the Bot API, retrying once "
                  "inside the timeout budget", file=sys.stderr)
            continue
        if error_code == 404:
            raise TelegramError(
                "Telegram returned HTTP 404 twice. The credential may "
                "be invalid or revoked; replace it through Secure "
                "Vault, never paste a token in chat, then run verify "
                "again.",
                http_code=error_code, error_code=error_code,
                kind="terminal")
        if error_code == 429 and not retried_429:
            retried_429 = True
            retry_after = payload.get("parameters", {}).get("retry_after")
            if retry_after is None:
                retry_after = 5
            wait = min(int(retry_after), MAX_RETRY_WAIT)
            remaining = timeout - (time.monotonic() - started)
            if wait + 10 > remaining:
                raise TelegramError(
                    "rate limited (429) with no budget left to retry",
                    kind="rate_limited")
            print("rate limited (429), waiting %ss and retrying once"
                  % wait, file=sys.stderr)
            continue
        if error_code == 429:
            raise TelegramError(
                "rate limited (429) twice; retry the send later",
                kind="rate_limited")
        if error_code == 401:
            raise TelegramError(
                "Telegram rejected the token (401 Unauthorized). "
                "The bot token is invalid or revoked; replace it "
                "through Secure Vault, never paste a token in chat, "
                "then run verify again.",
                http_code=error_code, error_code=error_code, kind="terminal")
        if error_code == 403:
            raise TelegramError(
                "Telegram refused (403 Forbidden): %s. The bot was blocked "
                "by the user, or the user never pressed Start on the bot. "
                "Ask Peter to press Start, run get-chat-id, and try again. "
                "This is not retried." % description,
                http_code=error_code, error_code=error_code, kind="terminal")
        raise TelegramError(
            "Telegram returned HTTP %s: %s" % (error_code, description),
            http_code=error_code, error_code=error_code, kind="api_error")


def api_get(method, token_override=None, timeout=None, query=None,
            connect_timeout=None):
    url = build_url(method, token_override)
    if query:
        url += "?" + urllib.parse.urlencode(query)
    if timeout is None:
        timeout = setup_allowance_seconds() + 15
    return call_api(url, ["-X", "GET"], timeout,
                    connect_timeout=connect_timeout)


def api_post_json(method, payload, token_override=None, timeout=None,
                  connect_timeout=None):
    """JSON POST. The payload (chat id, message text) goes to curl as
    -d @<path> from a 0600 temp file, never as an argv string; stdin is
    already taken by the -K config, so -d @- is not available. The temp
    file lives across call_api's one 429 retry and is deleted in finally.
    """
    url = build_url(method, token_override)
    fd, path = tempfile.mkstemp(prefix="send_telegram_payload_",
                                suffix=".json")
    try:
        os.fchmod(fd, 0o600)  # mkstemp is already 0600; make it explicit
        with os.fdopen(fd, "wb") as f:
            f.write(json.dumps(payload).encode("utf-8"))
        if timeout is None:
            timeout = setup_allowance_seconds() + 15
        return call_api(url, ["-X", "POST",
                              "-H", "Content-Type: application/json",
                              "-d", "@" + path], timeout,
                        connect_timeout=connect_timeout)
    finally:
        if os.path.exists(path):
            os.remove(path)


def api_post_multipart(method, fields, token_override=None, timeout=180,
                       connect_timeout=None):
    """Multipart POST for sendDocument. fields is a list of curl -F /
    --form-string argument pairs (the existing caller shape).

    The pairs are translated into stdin-config lines (form / form-string)
    so chat id, caption and the document path never sit in curl argv
    either. Text fields use --form-string so a value starting with @ is
    sent literally instead of being read as a file by curl. Any other
    argument shape is refused (fail closed) rather than passed through
    to argv.
    """
    url = build_url(method, token_override)
    config = []
    it = iter(fields)
    for flag in it:
        if flag in ("-F", "--form"):
            option = "form"
        elif flag == "--form-string":
            option = "form-string"
        else:
            raise TelegramError(
                "unsupported multipart argument %r; only -F/--form and "
                "--form-string pairs are accepted" % flag,
                kind="transport")
        try:
            value = next(it)
        except StopIteration:
            raise TelegramError(
                "multipart flag %s without a value" % flag,
                kind="transport")
        config.append(_curl_config_line(option, value))
    return call_api(url, ["-X", "POST"], timeout, config,
                    connect_timeout=connect_timeout)


def utf16_len(text):
    """Length in UTF-16 code units, the unit the Bot API counts."""
    return len(text.encode("utf-16-le")) // 2


def hard_split(line, limit):
    """Split one over-long line into pieces of at most limit UTF-16 units,
    never splitting a surrogate pair."""
    pieces, current, current_len = [], "", 0
    for char in line:
        char_len = 2 if ord(char) > 0xFFFF else 1
        if current and current_len + char_len > limit:
            pieces.append(current)
            current, current_len = "", 0
        current += char
        current_len += char_len
    if current:
        pieces.append(current)
    return pieces


def split_text(text, limit=MAX_TEXT):
    """Split text into messages of at most limit characters, on line
    boundaries where possible. A single line longer than the limit is
    hard-split. No chunk is empty and none exceeds the limit."""
    chunks, current, current_len = [], "", 0
    for line in text.splitlines():
        line_len = utf16_len(line)
        if line_len > limit:
            if current:
                chunks.append(current)
                current, current_len = "", 0
            chunks.extend(hard_split(line, limit))
            continue
        join_len = 1 if current else 0
        if current and current_len + join_len + line_len > limit:
            chunks.append(current)
            current, current_len = line, line_len
        else:
            current = current + ("\n" if current else "") + line
            current_len += join_len + line_len
    if current:
        chunks.append(current)
    return chunks


def load_chat_id(flag):
    """Chat id from --chat-id, else the file get-chat-id wrote, else
    TELEGRAM_CHAT_ID from the .env. Never invented: without any of
    those, the command fails with instructions."""
    if flag:
        if not flag.lstrip("-").isdigit():
            raise TelegramError(
                "--chat-id must be a number (the id get-chat-id printed)")
        return int(flag)
    if os.path.exists(CHAT_FILE):
        try:
            with open(CHAT_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except (ValueError, OSError) as exc:
            raise TelegramError(
                "saved chat file %s is unreadable: %s; run get-chat-id "
                "again" % (CHAT_FILE, exc))
        chat_id = data.get("chat_id")
        if isinstance(chat_id, int):
            return chat_id
    env_chat = goat_env.get("TELEGRAM_CHAT_ID")
    if env_chat and env_chat.lstrip("-").isdigit():
        return int(env_chat)
    raise TelegramError(
        "no chat id known. Pass --chat-id, or run get-chat-id after Peter "
        "presses Start on the bot.")


def save_chat_id(chat_id, username, first_name):
    """Record a real, discovered chat id atomically. Called only by
    get-chat-id, only with a chat id Telegram itself returned."""
    os.makedirs(os.path.dirname(CHAT_FILE), exist_ok=True)
    data = {"chat_id": chat_id, "username": username,
            "first_name": first_name,
            "saved_at_utc": datetime.now(timezone.utc).isoformat(),
            "source": "getUpdates, most recent private message"}
    tmp = CHAT_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, CHAT_FILE)


def cmd_verify(args):
    result = api_get("getMe")
    username = result.get("username", "?")
    print("Bot verified: @%s (id %s, name %s)"
          % (username, result.get("id"), result.get("first_name", "")))
    return 0


def cmd_get_chat_id(args):
    result = api_get("getUpdates", query={"limit": 100})
    private = []
    for update in result or []:
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        if chat.get("type") == "private":
            private.append((update, message, chat))
    if not private:
        raise TelegramError(
            "no private message found in getUpdates. Peter must press "
            "Start on the bot first, then run get-chat-id again.")
    update, message, chat = private[-1]
    chat_id = chat.get("id")
    sender = message.get("from") or {}
    username = sender.get("username") or chat.get("username") or ""
    first_name = sender.get("first_name") or chat.get("first_name") or ""
    text = (message.get("text") or "")[:80]
    distinct = sorted({c.get("id") for _, _, c in private})
    if len(distinct) > 1:
        print("warning: %d different private chats messaged the bot "
              "(%s); using the most recent one, confirm it is Peter's"
              % (len(distinct), ", ".join(str(x) for x in distinct)),
              file=sys.stderr)
    print("chat_id: %s" % chat_id)
    print("from: %s (@%s)" % (first_name, username))
    if text:
        print("last message: %s" % text)
    save_chat_id(chat_id, username, first_name)
    print("saved to %s" % CHAT_FILE)
    return 0


def today_wat():
    """Today's date YYYY-MM-DD in Africa/Lagos (the run date)."""
    from zoneinfo import ZoneInfo
    from datetime import datetime as _dt
    return _dt.now(ZoneInfo("Africa/Lagos")).strftime("%Y-%m-%d")


def _result_message_id(result):
    """The message_id of a Bot API result, or None.

    call_api returns payload.get("result"), which is None when the body
    says ok:true but carries no result object. A missing id must flow
    into the ledger as AMBIGUOUS, never crash the sender (a crash here
    would leave an INTENDED entry with no outcome and no explanation).

    A message_id of 0 is NOT a usable id either (E4, Bot API 10.5,
    Message: 0 is returned for ephemeral messages and for messages the
    server scheduled instead of sending immediately — "unusable until it
    is actually sent"), so 0 maps to None here, exactly like a missing id.
    """
    if isinstance(result, dict):
        mid = result.get("message_id")
        return mid if mid not in (None, 0) else None
    return None


_ARTIFACT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def resolve_artifact(flag, default):
    """Ledger artifact name: explicit --artifact wins, else default.
    Names are bare labels, never paths (the ledger key is pipe-joined)."""
    artifact = flag or default
    if not _ARTIFACT_RE.match(str(artifact)) or "|" in str(artifact):
        raise TelegramError(
            "--artifact must be a bare label [A-Za-z0-9._-], got %r"
            % (artifact,))
    return artifact


def validate_artifact_family(artifact, filename):
    """Slice G (16 Dec 2026): the ledger label must not name a
    different artefact family from the file actually sent. A
    withheld page labelled report.html, or a feeling-lucky text
    labelled codes_text, would satisfy completeness for a board
    artefact that never went out. When either side names a known
    board family, both sides must name the same family: a board
    label over an unclassifiable file, and a correction label over
    a board file, both refuse. Two unclassifiable names (a
    withheld page, a late-added text) stay allowed. Refusal is
    before any ledger write or network call."""
    label = str(artifact or "")
    base = os.path.basename(str(filename or ""))
    label_family = dl.artifact_family(label)
    file_family = dl.artifact_family(base)
    if (label_family or file_family) \
            and label_family != file_family:
        raise TelegramError(
            "--artifact %r is family %s but file %r is family %s; "
            "refusing to mislabel the delivery"
            % (label, label_family, base, file_family))
    if "withheld" in base.lower() and label_family \
            and "withheld" not in label.lower():
        raise TelegramError(
            "file %r is a withheld artefact but --artifact %r "
            "labels it %s; refusing" % (base, label, label_family))
    if "withheld" in label.lower() and file_family \
            and "withheld" not in base.lower():
        raise TelegramError(
            "--artifact %r is a withheld label but file %r is "
            "family %s; refusing" % (label, base, file_family))


def with_cosmetic_disclosure(text, disclosure):
    """Board-face cosmetic disclosure (Slice C item 4): the line
    rides at the top of the sent text/caption itself, never only
    on stderr where the reader never sees it."""
    if not disclosure:
        return text
    return disclosure + ("\n\n" + text if text else "")


def clean_caption(caption):
    """Channel wording proof for a caller supplied caption.

    A caption has no producer in this repository, so the
    sender is its boundary: the finished caption, disclosure
    included, cleans and scans whole before caption fitting
    and content proof. Codes named in load links inside the
    caption are exact values and keep their exact bytes.
    Producer built message text is not cleaned here, so sent
    bytes stay equal to producer file bytes.
    """
    if not caption:
        return caption
    exact = re.findall(
        r"shareCode=([A-Za-z0-9_-]{4,32})(?![A-Za-z0-9_-])",
        caption)
    exact += re.findall(
        r"code: ([A-Za-z0-9_-]{4,32})(?![A-Za-z0-9_-])",
        caption, flags=re.IGNORECASE)
    return reader_wording.clean_and_scan_channel(
        caption, "telegram", exact_values=exact)


SENT_MANIFEST = "telegram_sent_manifest.json"
SENT_SNAPSHOT = "telegram_codes_sent.txt"


def write_sent_snapshot(run_dir, artifact, source_file, source_text,
                        sent_text, disclosure, evidence=None):
    """F-365: bind the exact sent text to its source file at send time.

    The ledger hashes sent_text, which may carry a prepended cosmetic
    disclosure the raw source file does not. Without this snapshot,
    health can only hash the raw file and a proven SENT reads as a
    fingerprint mismatch once checklist.json is refreshed. The
    manifest records source sha -> sent sha; health trusts the sent
    sha only while the current source still hashes to source sha,
    so a regenerated board still alerts. Atomic writes, run folder
    only. Returns the manifest entry."""
    os.makedirs(run_dir, exist_ok=True)
    def digest(text):
        data = text.encode("utf-8")
        return hashlib.sha256(data).hexdigest(), len(data)
    source_sha, _ = digest(source_text)
    sent_sha, sent_len = digest(sent_text)
    sent_file = (SENT_SNAPSHOT if artifact == "codes_text"
                 else "telegram_artifact_%s_sent.txt" % artifact)
    entry = {
        "artifact": artifact,
        "source_file": os.path.basename(source_file),
        "source_sha256": source_sha,
        "sent_file": sent_file,
        "sent_sha256": sent_sha,
        "sent_byte_length": sent_len,
        "disclosure": disclosure or None,
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    if evidence:
        entry["evidence"] = evidence
    snap = os.path.join(run_dir, sent_file)
    tmp = snap + ".tmp-%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(sent_text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, snap)
    manifest_path = os.path.join(run_dir, SENT_MANIFEST)
    manifest = {}
    try:
        with open(manifest_path, encoding="utf-8") as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            manifest = loaded
    except (OSError, ValueError):
        manifest = {}
    manifest[artifact] = entry
    tmp = manifest_path + ".tmp-%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, manifest_path)
    return entry



def is_exact_withheld_notice(artifact, filename):
    """True only for the exact withheld artefacts that may send
    while the board gate is failed: the emitted withheld page,
    the withheld notice text, or the all fixtures withheld
    notice text. The match is exact on artifact label and file
    name, never name based, so a board artefact cannot borrow
    the exemption. 22 Dec 2026: the hand naming withheld notice
    was refused by the picks as text guard, which exists for
    the codes text companion, so the failing checks could not
    be named on Telegram at all. 31 Dec 2026: the withheld
    text was refused by the stale board proof gate for the
    same reason in reverse. A withheld notice carries no
    codes and is not a shipped board, so shipped board proof
    must never gate it. The caller must still label it
    withheld or withheld_text, and the send boundary still
    requires it to be code-free."""
    artifact = str(artifact or "")
    fname = os.path.basename(str(filename or ""))
    return (
        (fname == "withheld.html"
         and artifact in ("withheld.html", "withheld"))
        or (fname == "telegram_withheld_message.txt"
            and artifact in ("withheld", "withheld_text"))
        or (artifact == "all_fixtures_withheld"
            and fname.startswith("all_fixtures_withheld")
            and fname.endswith(".txt")))


def is_exact_watchdog_alert(artifact, filename):
    """True only for the exact watchdog alert artefact.

    24 Dec 2026: the watchdog alert about stale board proof was
    blocked by the stale board proof it was reporting, so the
    failure could not reach Telegram. The exemption is exact on
    artifact label and file name and still requires the text to
    be code-free at the send boundary, so no board artefact can
    borrow it.
    """
    return (str(artifact or "") == "watchdog_alert"
            and os.path.basename(str(filename or ""))
            == "watchdog_alert_text.txt")


def cmd_send_text(args):
    # Budget first, before the ledger intent below: an invalid
    # budget is a local error and must leave no ledger trace.
    _validated_send_budget(args)
    chat_id = load_chat_id(args.chat_id)
    run_date = args.run_date or today_wat()
    artifact = resolve_artifact(getattr(args, "artifact", None),
                                dl.ARTIFACT_CODES_TEXT)
    validate_artifact_family(artifact, args.file)
    # Correction C6 (1 Dec 2026): ORACLE_ALLOW_PICKS_TEXT is doc-only in
    # ORACLE (daily_run.md:59) — no code enforces it. GOAT AI enforces
    # its own flag: picks-as-text (the codes-text companion) is REFUSED
    # unless GOAT_ALLOW_PICKS_TEXT=on (env) or --allow-picks-text is
    # passed. The HTML report is the canonical delivery; the codes-text
    # message is an allowed companion only when explicitly enabled. The
    # approved Telegram delivery step passes the flag (see the cron
    # amendment draft); nothing else may send picks as text. Checked
    # FIRST, before any file read or ledger write, so a refused send
    # leaves no trace.
    if not (args.allow_picks_text
            or os.environ.get("GOAT_ALLOW_PICKS_TEXT") == "on"
            or is_exact_withheld_notice(artifact, args.file)
            or is_exact_watchdog_alert(artifact, args.file)):
        raise TelegramError(
            "picks-as-text refused: GOAT_ALLOW_PICKS_TEXT is not 'on' and "
            "--allow-picks-text was not passed. The HTML report is the "
            "canonical delivery; the codes-text companion may only be sent "
            "when explicitly enabled (correction C6, 1 Dec 2026).")
    # Local validation BEFORE the ledger intent: a missing/empty file or an
    # unsplittable text means nothing was sent, so no INTENDED entry may
    # be left behind to block a fixed re-run. The intent is recorded
    # immediately before the send loop below (crash-mid-send stays
    # ambiguous, as the ledger requires).
    try:
        with open(args.file, encoding="utf-8") as f:
            text = f.read()
    except OSError as exc:
        raise TelegramError("cannot read %s: %s" % (args.file, exc))
    if not text.strip():
        raise TelegramError("nothing to send: %s is empty" % args.file)
    source_text = text
    text = with_cosmetic_disclosure(
        text, getattr(args, "cosmetic_disclosure", None))
    # Path A (4 Dec 2026, board v2 test send): an inline keyboard file
    # (JSON) attached as reply_markup on the FIRST chunk only. Read +
    # validated BEFORE the ledger intent, like the text file above, so
    # a bad markup file fails before any INTENDED entry exists.
    reply_markup = None
    if getattr(args, "reply_markup_file", None):
        try:
            with open(args.reply_markup_file, encoding="utf-8") as f:
                reply_markup = json.load(f)
        except OSError as exc:
            raise TelegramError("cannot read reply markup %s: %s"
                                % (args.reply_markup_file, exc))
        except json.JSONDecodeError as exc:
            raise TelegramError("reply markup %s is not valid JSON: %s"
                                % (args.reply_markup_file, exc))
        if not isinstance(reply_markup, dict) \
                or not isinstance(reply_markup.get("inline_keyboard"), list):
            raise TelegramError(
                "reply markup %s is not an inline keyboard object "
                "(need {\"inline_keyboard\": [[...]]})"
                % args.reply_markup_file)
    try:
        chunks = dl.split_text_safe(text)   # raises FittingError if a code would be split
    except dl.FittingError as exc:
        raise TelegramError("codes text cannot be split safely: %s" % exc)
    # D-30 content proof: the byte length + SHA-256 of exactly what
    # goes out, recorded on the intent and the result.
    proof = dl.proof_for_text(text)
    # B28: when a cosmetic disclosure rides on the sent text, the
    # sent hash differs from the source file hash by design. Carry
    # both hashes and the disclosure into the ledger receipt.
    if text != source_text:
        proof["source_sha256"] = dl.proof_for_text(
            source_text)["content_sha256"]
        proof["disclosure"] = getattr(
            args, "cosmetic_disclosure", None)
    # Pre-send dedupe check; a corrupt ledger raises CorruptLedgerError
    # here and aborts BEFORE any send (load inside record_intent).
    allowed, reason, existing = dl.check_before_send(
        dl.load_ledger(args.ledger), run_date, artifact, chat_id)
    if not allowed:
        # Ledger override (4 Dec 2026, board v2 test send): only a SENT
        # entry can be overridden, only with an explicit authorisation
        # note, and the override is recorded in the ledger (the prior
        # delivery stays in the attempts history as SUPERSEDED). An
        # unresolved attempt (INTENDED / AMBIGUOUS / FAILED_TERMINAL) is
        # never overridden — it must be resolved first.
        if getattr(args, "ledger_override", None) \
                and existing == dl.SENT:
            prior = dl.record_override(
                args.ledger, run_date, artifact, chat_id,
                args.ledger_override)
            print("ledger override: prior SENT message_id %s superseded "
                  "(%s)" % (prior, args.ledger_override))
        else:
            raise TelegramError("delivery ledger refuses send: %s" % reason)
    # D-30: record_intent returns the key — after an override the intent
    # creates a suffixed attempt-N key, so the returned key MUST be used
    # for record_result (the pre-computed base key would hit the old
    # SUPERSEDED entry and raise).
    key = dl.record_intent(args.ledger, run_date, artifact,
                           chat_id,
                           note=getattr(args, "ledger_override", None),
                           content=proof)
    message_ids = []
    try:
        with _send_deadline(args, "telegram_send_text"):
            for i, chunk in enumerate(chunks):
                payload = {"chat_id": chat_id, "text": chunk}
                if reply_markup is not None and i == 0:
                    # The keyboard rides the first chunk only: a split text
                    # is one message in parts, and a keyboard on every part
                    # would show the same buttons several times.
                    payload["reply_markup"] = reply_markup
                result = api_post_json("sendMessage", payload)
                # May be None: the ledger then records AMBIGUOUS, not SENT
                # (and a multi-chunk send with ANY chunk missing its id is
                # AMBIGUOUS — see delivery_ledger.record_result).
                message_ids.append(_result_message_id(result))
                print("sent message %d/%d (message_id %s)" % (i + 1, len(chunks), _result_message_id(result)))
                if i + 1 < len(chunks):
                    time.sleep(PACE_SECONDS)
    except TelegramError as exc:
        dl.record_result(args.ledger, key, ok=False, http_code=exc.http_code,
                         error_code=exc.error_code, kind=exc.kind, error=str(exc),
                         content=proof)
        raise
    except BaseException as exc:
        # Interrupted mid-send (kill, KeyboardInterrupt, a vault
        # helper fault): the outcome is unknown, so name it
        # AMBIGUOUS in the ledger before re-raising. An INTENDED
        # entry left silent is what let the 2 Jan 2027 timeouts
        # read as no record at all.
        dl.record_result(
            args.ledger, key, ok=False,
            kind="delivery_interrupted_ambiguous",
            error="send interrupted (%s); outcome ambiguous, "
                  "never blindly retried" % type(exc).__name__,
            content=proof)
        raise
    # The full id list goes to the ledger even when a chunk lacks one:
    # record_result keeps the ids the API DID return (chunk 1's id is
    # needed for the read-back resolve) and classifies AMBIGUOUS when
    # any chunk is missing its id. The exit code agrees with the ledger
    # (E4 patch 01 / ruling 8: AMBIGUOUS exits 1, never 0).
    status = dl.record_result(
        args.ledger, key, ok=True, message_id=message_ids,
        content=proof,
        run_dir=getattr(args, "run_dir", None) or os.path.dirname(
            os.path.abspath(args.file)))
    if status == dl.AMBIGUOUS:
        print("ERROR: Telegram answered ok but returned no usable "
              "message_id; delivery is AMBIGUOUS, not SENT. Verify via "
              "read-back before re-sending.", file=sys.stderr)
        return 1
    # F-365: snapshot only after a proven SENT. A snapshot failure
    # must never turn a delivered board into a resend risk, so warn.
    try:
        run_dir = getattr(args, "run_dir", None) or os.path.dirname(
            os.path.abspath(args.file))
        write_sent_snapshot(
            run_dir, artifact, args.file, source_text, text,
            getattr(args, "cosmetic_disclosure", None))
    except OSError as exc:
        print("WARNING: sent snapshot not written (%r); health may "
              "alert on fingerprint until reconciled, do not resend"
              % (exc,), file=sys.stderr)
    return 0


def cmd_send_document(args):
    # Budget first, before the ledger intent below: an invalid
    # budget is a local error and must leave no ledger trace.
    _validated_send_budget(args)
    chat_id = load_chat_id(args.chat_id)
    run_date = args.run_date or today_wat()
    # Local validation BEFORE the ledger intent (see cmd_send_text):
    # size and caption checks happen before any INTENDED entry exists.
    try:
        size = os.path.getsize(args.file)
    except OSError as exc:
        raise TelegramError("cannot read %s: %s" % (args.file, exc))
    if size > MAX_DOCUMENT:
        raise TelegramError(
            "%s is %d bytes, over the 50 MB sendDocument limit"
            % (args.file, size))
    caption = with_cosmetic_disclosure(
        args.caption or "",
        getattr(args, "cosmetic_disclosure", None))
    try:
        caption = clean_caption(caption)
        caption = dl.fit_caption(caption) if caption else ""
    except reader_wording.ReaderWordingError as exc:
        raise TelegramError(
            "caption fails the channel wording proof: %s" % exc)
    except dl.FittingError as exc:
        raise TelegramError(
            "caption cannot be fitted without dropping a code: %s" % exc)
    # D-30 content proof: the byte length + SHA-256 of exactly what
    # goes out (file bytes, plus the caption when present).
    proof = dl.proof_for_file(args.file, caption)
    # F-265 (10 Dec 2026): record the ACTUAL filename as the ledger
    # artifact, never the hardcoded "report.html". The early-pass
    # WITHHELD page (withheld.html) was sent through this path and
    # recorded as report.html, so the ledger then blocked the main
    # board's report.html send as "already SENT" and the delivery
    # needed a --ledger-override. A withheld.html send now keys
    # "withheld.html"; a report.html send still keys "report.html".
    artifact = resolve_artifact(getattr(args, "artifact", None),
                                os.path.basename(args.file))
    validate_artifact_family(artifact, args.file)
    allowed, reason, existing = dl.check_before_send(
        dl.load_ledger(args.ledger), run_date, artifact, chat_id)
    if not allowed:
        # Ledger override: same rule as send-text (SENT only, explicit
        # authorisation note, recorded in the ledger).
        if getattr(args, "ledger_override", None) \
                and existing == dl.SENT:
            prior = dl.record_override(
                args.ledger, run_date, artifact, chat_id,
                args.ledger_override)
            print("ledger override: prior SENT message_id %s superseded "
                  "(%s)" % (prior, args.ledger_override))
        else:
            raise TelegramError("delivery ledger refuses send: %s" % reason)
    # D-30: record_intent returns the key (see cmd_send_text).
    # F-265: the artifact is the actual filename, not ARTIFACT_REPORT.
    key = dl.record_intent(args.ledger, run_date, artifact,
                           chat_id,
                           note=getattr(args, "ledger_override", None),
                           content=proof)
    fields = ["--form-string", "chat_id=%d" % chat_id,
              "-F", "document=@%s" % args.file]
    if caption:
        fields += ["--form-string", "caption=%s" % caption]
    try:
        with _send_deadline(args, "telegram_send_document"):
            result = api_post_multipart("sendDocument", fields)
    except TelegramError as exc:
        dl.record_result(args.ledger, key, ok=False, http_code=exc.http_code,
                         error_code=exc.error_code, kind=exc.kind, error=str(exc),
                         content=proof)
        raise
    except BaseException as exc:
        dl.record_result(
            args.ledger, key, ok=False,
            kind="delivery_interrupted_ambiguous",
            error="send interrupted (%s); outcome ambiguous, "
                  "never blindly retried" % type(exc).__name__,
            content=proof)
        raise
    message_id = _result_message_id(result)
    status = dl.record_result(
        args.ledger, key, ok=True, message_id=message_id,
        content=proof,
        run_dir=getattr(args, "run_dir", None) or os.path.dirname(
            os.path.abspath(args.file)))
    print("sent document %s (%d bytes) as message_id %s"
          % (os.path.basename(args.file), size, message_id))
    if status == dl.AMBIGUOUS:
        print("ERROR: Telegram answered ok but returned no usable "
              "message_id; delivery is AMBIGUOUS, not SENT. Verify via "
              "read-back before re-sending.", file=sys.stderr)
        return 1
    return 0


def main(argv):
    parser = argparse.ArgumentParser(
        description="Send GOAT AI board deliveries via the Telegram bot. "
                    "The token comes only from the project .env "
                    "(TELEGRAM_BOT_TOKEN); there is deliberately no "
                    "token flag, so a credential can never sit in this "
                    "process's argv or shell history.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("verify", help="call getMe and print the bot username")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("get-chat-id",
                       help="read the chat id from Peter's Start message")
    p.set_defaults(func=cmd_get_chat_id)

    p = sub.add_parser("send-text", help="send a text file as plain text")
    p.add_argument("--chat-id", default=None)
    p.add_argument("--file", required=True)
    p.add_argument("--ledger", default=dl.DEFAULT_LEDGER_PATH)
    p.add_argument("--run-date", default=None,
                   help="run date YYYY-MM-DD (default: today in Africa/Lagos)")
    p.add_argument("--allow-picks-text", action="store_true",
                   help="enforced picks-as-text flag (correction C6, 1 Dec "
                        "2026): the codes-text companion may only be sent "
                        "when this flag is passed or GOAT_ALLOW_PICKS_TEXT=on")
    p.add_argument("--artifact", default=None,
                   help="ledger artifact label (default codes_text); pass "
                        "e.g. all_fixtures_withheld for a withheld notice "
                        "so it never clashes with the codes text (F-336)")
    p.add_argument("--reply-markup-file", default=None,
                   help="attach an inline keyboard: path to a JSON file "
                        "with {\"inline_keyboard\": [[...]]}; attached to "
                        "the first chunk only (board v2, 4 Dec 2026)")
    p.add_argument("--run-dir", default=None,
                   help="run folder holding checklist.json for the "
                        "blocking-FAIL withheld gate (default: beside "
                        "--file)")
    p.add_argument("--timeout-seconds", type=float,
                   default=DEFAULT_SEND_TIMEOUT_SECONDS,
                   help="whole-send deadline; expiry is recorded "
                        "AMBIGUOUS in the ledger and blocks any "
                        "duplicate retry (default 180)")
    p.add_argument("--ledger-override", default=None, metavar="NOTE",
                   help="authorised ledger override: re-send even though "
                        "this run-date/artifact already shows SENT. The "
                        "note must name the authorisation (who, when, "
                        "why); it is recorded in the ledger and the prior "
                        "delivery is kept as SUPERSEDED, never erased.")
    p.set_defaults(func=cmd_send_text)

    p = sub.add_parser("send-document", help="send a file as a document")
    p.add_argument("--chat-id", default=None)
    p.add_argument("--file", required=True)
    p.add_argument("--caption", default=None)
    p.add_argument("--artifact", default=None,
                   help="ledger artifact label (default: file basename); "
                        "pass e.g. all_fixtures for the fixtures file "
                        "(F-336)")
    p.add_argument("--ledger", default=dl.DEFAULT_LEDGER_PATH)
    p.add_argument("--run-date", default=None,
                   help="run date YYYY-MM-DD (default: today in Africa/Lagos)")
    p.add_argument("--run-dir", default=None,
                   help="run folder holding checklist.json for the "
                        "blocking-FAIL withheld gate (default: beside "
                        "--file)")
    p.add_argument("--timeout-seconds", type=float,
                   default=DEFAULT_SEND_TIMEOUT_SECONDS,
                   help="whole-send deadline; expiry is recorded "
                        "AMBIGUOUS in the ledger and blocks any "
                        "duplicate retry (default 180)")
    p.add_argument("--ledger-override", default=None, metavar="NOTE",
                   help="authorised ledger override (see send-text): "
                        "re-send an already-SENT report, recording the "
                        "authorisation and keeping the prior delivery as "
                        "SUPERSEDED.")
    p.set_defaults(func=cmd_send_document)

    args = parser.parse_args(argv)
    # Slice 3 + Slice C item 4 (16 Dec 2026): hard checklist
    # FAIL/PENDING and validator exit 1 withhold on Telegram too;
    # cosmetic failures are disclosed on the board face (the sent
    # text/caption), never only on stderr. Withheld/notice
    # artifacts are exempt: the WITHHELD page itself must still
    # send. The checklist is read from --run-dir when given, else
    # beside the file being sent; no checklist is a hard PENDING,
    # never a pass.
    args.cosmetic_disclosure = None
    if getattr(args, "command", None) in ("send-text", "send-document"):
        artifact = str(getattr(args, "artifact", "") or "")
        fname = os.path.basename(getattr(args, "file", "") or "")
        # 20 Dec 2026 P0: exemption is exact, never name-based. Only
        # the emitted withheld page or the all-fixtures withheld
        # notice, code-free at the send boundary, may skip the gate.
        _exact_withheld = is_exact_withheld_notice(artifact, fname)
        _exact_watchdog = is_exact_watchdog_alert(artifact, fname)
        if _exact_withheld or _exact_watchdog:
            if _withheld_page is None:
                print("send_telegram: WITHHELD -- withheld_page "
                      "module absent; delivery refused",
                      file=sys.stderr)
                return 3
            try:
                with open(args.file, encoding="utf-8",
                          errors="ignore") as fh:
                    _withheld_page.assert_code_free(fh.read())
            except Exception as exc:  # noqa: BLE001 - fail closed
                print("send_telegram: WITHHELD -- withheld artifact "
                      "not code-free at send boundary: %s" % exc,
                      file=sys.stderr)
                return 3
        if not _exact_withheld and not _exact_watchdog:
            run_dir = getattr(args, "run_dir", None) or os.path.dirname(
                os.path.abspath(args.file))
            checklist = os.path.join(run_dir, "checklist.json")
            if _withheld_page is None:
                print("send_telegram: WITHHELD -- withheld_page "
                      "module absent; delivery refused",
                      file=sys.stderr)
                return 3
            # Rebook proof (17 Dec 2026): refresh a stale checklist
            # fingerprint and bundle commitment before delivery.
            try:
                import rebook_commit
                stale = rebook_commit.ensure_current(run_dir)
            except Exception as e:  # noqa: BLE001 - fail closed
                print(f"send_telegram: WITHHELD -- rebook proof "
                      f"refresh failed ({e}); delivery refused",
                      file=sys.stderr)
                return 3
            if stale:
                print("send_telegram: WITHHELD -- stale board proof "
                      "after rebook: " + "; ".join(stale)
                      + "; board not delivered", file=sys.stderr)
                return 3
            if not os.path.exists(checklist):
                print("send_telegram: WITHHELD -- checklist.json "
                      "absent in run folder; delivery refused until "
                      "run_checklist.py --final passes",
                      file=sys.stderr)
                return 3
            try:
                with open(checklist, encoding="utf-8") as f:
                    checklist_doc = json.load(f)
                items = checklist_doc.get("items") or []
            except (OSError, ValueError, AttributeError) as e:
                print(f"send_telegram: WITHHELD -- checklist "
                      f"unreadable ({e}); delivery refused",
                      file=sys.stderr)
                return 3
            decision = _withheld_page.delivery_decision(
                items, checklist=checklist_doc, run_dir=run_dir)
            if decision["withhold"]:
                print("send_telegram: WITHHELD -- hard "
                      "checklist failure(s): " + ", ".join(
                          f"{i.get('id')} {i.get('status')}"
                          for i in decision["blocking"])
                      + "; board not delivered", file=sys.stderr)
                return 3
            if decision["cosmetic"]:
                args.cosmetic_disclosure = _withheld_page \
                    .cosmetic_disclosure(decision["cosmetic"])
    try:
        return args.func(args)
    except TelegramError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 1
    except goat_env.EnvError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
