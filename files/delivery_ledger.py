#!/usr/bin/env python3
"""Delivery ledger for GOAT AI Telegram sends (ORACLE import item 1).

ORACLE's delivery failures, adapted to GOAT AI (review H2, MANDATORY):
  1. No document dedupe -- a crashed-then-restarted 06:00 run could
     double-post the board.
  2. A 2xx logged as DELIVERED on a non-``{"ok": true}`` body -- 2xx is
     NOT delivery. Delivered means ``ok: true`` AND a returned
     ``message_id``.
  3. Caption truncation eating codes -- the codes text (1,882 chars on
     1 Dec) cannot fit a 1024-char caption, so it must never be squeezed
     into one.

Adaptation (review H2): ORACLE's verbatim single-delivery law ("one HTML
document, picks-as-text suppressed") is NOT imported -- it conflicts
with the delivery Peter already chose. In GOAT AI:

  * the HTML document (``report.html``) is the CANONICAL delivery and
    the dedupe key that matters most;
  * the codes-text Telegram message (``codes_text``) stays as an ALLOWED
    COMPANION -- the Telegram equivalent of the caption, since the
    caption cannot hold 1,882 chars.

Dedupe key: ``(run_date, artifact, chat_id)``, e.g.
``("2026-12-02", "report.html", "<chat_id>")`` and
``("2026-12-02", "codes_text", "<chat_id>")``. One ledger entry per key.

Send lifecycle (the sender MUST follow this order):
  1. ``check_before_send`` -- refuse if the key is already SENT, or if a
     previous attempt is unresolved (INTENDED / AMBIGUOUS / FAILED_TERMINAL).
  2. ``record_intent`` -- record the intended send BEFORE sending.
  3. Send via the Bot API.
  4. ``record_result`` -- record the outcome. Delivered ONLY on
     ``ok: true`` AND a returned ``message_id``.

Outcome classes (``classify_outcome``):
  * ``SENT``            -- ok:true AND message_id present (for a
                          multi-chunk send, EVERY chunk's message_id).
  * ``FAILED_TERMINAL`` -- 401 / 403 / persistent 404. Never retried blind;
                          bot blocked / Start never pressed) must be fixed
                          first, then an operator clears the entry with
                          ``resolve_attempt(..., verdict="not-sent")``.
  * ``AMBIGUOUS``       -- timeout, 5xx, ok:false with any other code,
                          unparseable body, or ok:true with NO message_id.
                          NEVER blind-retried: the send may have gone
                          through. Resolve only by a read-back verify
                          (the message visible in the chat history on
                          Peter's device) and then ``resolve_attempt``.
                          NOTE (research, 1 Dec 2026 — see research_note.md):
                          ``getUpdates`` returns only INBOUND updates to
                          the bot; it cannot confirm an outbound send,
                          and the Bot API has no getMessage/read-history
                          method, so the valid read-back for a send the
                          bot made is the chat history itself, not
                          getUpdates. The Bot API also has no idempotency
                          key for sends, so this ledger is the only
                          dedupe — which is why a corrupt ledger aborts
                          instead of looking empty.

WITHHELD notices (kind ``notice``, plan §A1 / C1 §8.1): a WITHHELD page
is a delivery too — it is recorded in the ledger as a notice, in a
separate ``notices`` list that never participates in send dedupe (a
notice must never block the later corrected-board delivery). See
``record_notice``.

429 policy: honour ``retry_after``, capped at 120 s, ONE retry only
(``retry_delay_429`` / ``should_retry_429``). A second 429 is AMBIGUOUS,
not a failure to hammer through.

Ledger writes are atomic (write-temp + fsync + rename + dir fsync),
and every mutator holds an inter-process file lock across its whole
load, check and save, so concurrent claimants cannot both pass a
check or overwrite each other. A payload claim binds run date,
generation, channel kind and payload hash, never the chat label, so
the same payload cannot be sent again under another label of the
same kind while SENT, INTENDED or AMBIGUOUS. Dashboard is a channel
kind with codes, report and all-fixtures expected families, so an
absent dashboard leg is named in completeness instead of passing
unseen.
A corrupt ledger ABORTS (``CorruptLedgerError``) -- it is never treated
as empty, because an empty-looking ledger would allow a double-post.
A missing ledger ABORTS too (``MissingLedgerError``, 19 Dec 2026):
absent history must never read as no deliveries. A brand new ledger
starts only through explicit init (``init_ledger``, ``init=True`` on
a record call, or the CLI ``init`` command), which never overwrites
existing history. The canonical path constant lives in
``pipeline_health.CANONICAL_LEDGER_PATH`` and equals
``DEFAULT_LEDGER_PATH`` here. Every record path also runs the
post-delivery reconciliation: ledger proof closes the checklist
wa-deliver and rep-deliver items with the summary recomputed in the
same write, and reconciles the deliver stage append-only when
Telegram and WhatsApp are both SENT. Entries carry a structured
``codes`` field with the share codes the send carried.

Stdlib only. No network, no Telegram calls, no bets. The sender
(``send_telegram.py``) calls this module; this module never sends.

Append-only contract (D-30, 10 Dec 2026): one entry = the record of
ONE send. Its ``attempts`` list is append-only: every state change is
an appended attempt; a completed entry (SENT / NOT_SENT) is never
mutated again. A re-send never reuses an entry — it creates a new one
under ``base|attempt-N``. Overwrite attempts are refused, not applied.
Every send records the byte length and SHA-256 of exactly what went
out (see ``content_digest`` / ``proof_for_text`` / ``proof_for_file``).
Resolution of an unresolved entry is completion, not a rewrite.

WhatsApp/main-chat coverage (F-320, 11 Dec 2026): record_channel_delivery
records those sends from evidence (cron run verified / read-back), and
completeness expectations are channel-aware (WhatsApp board +
all-fixtures + Feeling Lucky; main codes/report/all-fixtures).

Delivery completeness guard (F-317, 11 Dec 2026): the 8 Dec codes
message was never attempted -- no INTENDED entry, so dedupe and
integrity both stayed silent and the gap surfaced only in a later
audit. ``delivery_completeness`` therefore checks ABSENCE: for a run
date, every expected artifact family (codes / report / all-fixtures)
must have a SENT entry per channel once any board artifact has gone
out. A withheld-only day is complete (the notice IS the delivery);
a partial board is not. Wired into ``pipeline_health.py check`` so
the 06:05 tick alerts the same morning.

Notice dedup + integrity (Batch E2, 11 Dec 2026): a notice carries a
PERMANENT business ID ``date|channel|artifact|content_sha256`` (research:
exactly-once delivery is impossible; effectively-once = at-least-once +
idempotent effect keyed by a stable producer-generated ID, retained
permanently, not a time window). Re-recording the same business ID is a
no-op that returns the original notice -- the 1,464-notice runaway
(~1,244 duplicates for one withheld event) cannot recur. The artifact
label is derived from the file actually sent (``source_file`` basename),
never trusted from the caller. An AMBIGUOUS entry is resolved only by
read-back (``resolve_attempt``) or escalated append-only
(``escalate_ambiguous``); it is never resent. ``ledger_integrity_check``
is the close-out gate: no AMBIGUOUS / NOT_SENT entry without a written
reason, and every AMBIGUOUS entry is listed as an escalation.
"""
import argparse
import contextlib
import fcntl
import functools
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone

LEDGER_VERSION = 1

DEFAULT_LEDGER_PATH = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/hidden_files/"
    "delivery_ledger.json"
)

# Canonical delivery artifact; the companion is "codes_text".
# The WITHHELD page artifact for kind-"notice" ledger records.
ARTIFACT_REPORT = "report.html"
ARTIFACT_CODES_TEXT = "codes_text"
NOTICE_ARTIFACT = "withheld.html"

# Entry statuses.
INTENDED = "INTENDED"              # intent recorded, send not yet attempted
SENT = "SENT"                      # delivered: ok:true + message_id
FAILED_TERMINAL = "FAILED_TERMINAL"  # 401/403/404 -- never retried blind
AMBIGUOUS = "AMBIGUOUS"            # outcome unknown -- never blind-retried
NOT_SENT = "NOT_SENT"              # operator verified (read-back) nothing
                                   # was delivered; a fresh intent is allowed
SUPERSEDED = "SUPERSEDED"          # a SENT delivery overridden by an
                                   # authorised ledger override (see
                                   # record_override); a fresh intent is
                                   # allowed, the prior delivery stays in
                                   # the attempts history

MAX_RETRY_WAIT = 120    # never sleep longer than this on a 429
MAX_TEXT = 4096         # Bot API: sendMessage text is 1-4096 UTF-16 units
MAX_CAPTION = 1024      # Bot API: captions are 1024 UTF-16 units

# Share codes are 6-char uppercase alphanumerics (e.g. QV2EF0, HQS04D).
_CODE_RE = re.compile(r"\b[A-Z0-9]{6}\b")


class LedgerError(RuntimeError):
    """Base class for delivery-ledger errors."""


class MissingLedgerError(LedgerError):
    """The ledger file does not exist.

    Raised -- never treated as an empty ledger (19 Dec 2026: an
    absent ledger hid the delivery history, so completeness and
    the checklist could not prove what had been sent). A new
    ledger starts only through explicit init: ``init_ledger()``,
    ``load_ledger(path, init=True)``, a record call with
    ``init=True``, or the CLI ``init`` command.
    """


class CorruptLedgerError(LedgerError):
    """The ledger file exists but is unreadable or the wrong shape.

    Raised -- never treated as an empty ledger.
    """


class AlreadyDeliveredError(LedgerError):
    """The dedupe key is already marked SENT; a re-send is refused."""


class UnresolvedAttemptError(LedgerError):
    """A previous attempt for this key is unresolved (INTENDED, AMBIGUOUS
    or FAILED_TERMINAL). Re-sending blind could double-post; resolve it
    first with resolve_attempt() after a read-back verify."""


class FittingError(ValueError):
    """Text cannot be fitted into the limit without losing a code.

    ``lost_codes`` lists the share codes the fit would have dropped.
    Raised instead of silently truncating.
    """


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


_LEDGER_LOCK_STATE = {}
_LEDGER_LOCK_GUARD = threading.Lock()


@contextlib.contextmanager
def _ledger_lock(path):
    """Exclusive inter-process lock for one ledger load-check-save.

    Atomic rename alone cannot stop two claimants loading the same
    ledger, both passing a check, then overwriting each other. The
    lock file sits beside the ledger and is held across the whole
    mutator. Re-entrant for the owning thread because presentation
    recording calls channel recording for each family.
    """
    lock_path = os.path.realpath(str(path)) + ".lock"
    thread_id = threading.get_ident()
    with _LEDGER_LOCK_GUARD:
        state = _LEDGER_LOCK_STATE.get(lock_path)
        if state is not None and state[2] != os.getpid():
            # Forked child inherited the parent state but not the
            # flock ownership. It must acquire its own lock.
            del _LEDGER_LOCK_STATE[lock_path]
            state = None
        if state is not None and state[0] == thread_id:
            state[1] += 1
            nested = True
        else:
            nested = False
    if nested:
        try:
            yield
        finally:
            with _LEDGER_LOCK_GUARD:
                state = _LEDGER_LOCK_STATE[lock_path]
                state[1] -= 1
                if state[1] == 0:
                    del _LEDGER_LOCK_STATE[lock_path]
        return
    os.makedirs(os.path.dirname(lock_path) or ".", exist_ok=True)
    try:
        fd = os.open(lock_path,
                     os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    except OSError as exc:
        raise LedgerError(
            "delivery ledger lock %s cannot be opened safely (%s); "
            "refusing an unlocked write" % (lock_path, exc))
    try:
        deadline = time.monotonic() + 60
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise LedgerError(
                        "delivery ledger lock %s held for over 60 "
                        "seconds; refusing an unlocked write"
                        % lock_path)
                time.sleep(0.05)
        with _LEDGER_LOCK_GUARD:
            _LEDGER_LOCK_STATE[lock_path] = [thread_id, 1, os.getpid()]
        try:
            yield
        finally:
            with _LEDGER_LOCK_GUARD:
                _LEDGER_LOCK_STATE.pop(lock_path, None)
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _locked_ledger(func):
    """Run a ledger mutator under _ledger_lock (first arg is path)."""
    @functools.wraps(func)
    def wrapper(path=DEFAULT_LEDGER_PATH, *args, **kwargs):
        # One canonical inode for aliased paths: a symlinked ledger
        # writes its target, never replaces the symlink and splits
        # history between aliases.
        canonical = os.path.realpath(str(path))
        try:
            links = os.stat(canonical).st_nlink
        except OSError:
            links = 1
        if links > 1:
            raise LedgerError(
                "delivery ledger %s has %d hard links; aliased "
                "paths would split history, refusing the write"
                % (canonical, links))
        with _ledger_lock(canonical):
            return func(canonical, *args, **kwargs)
    return wrapper


def utf16_len(text):
    """Length in UTF-16 code units, the unit the Bot API counts."""
    return len(text.encode("utf-16-le")) // 2


def make_key(run_date, artifact, chat_id, attempt=1):
    """Dedupe key string for (run_date, artifact, chat_id).

    Attempt 1 is the base key ``run_date|artifact|chat_id``. A re-send
    (fresh intent after NOT_SENT or SUPERSEDED) gets a suffixed key
    ``base|attempt-N`` (N = 2, 3, ...) — one entry per send (D-30).
    """
    base = "%s|%s|%s" % (run_date, artifact, chat_id)
    if attempt == 1:
        return base
    return "%s|attempt-%d" % (base, attempt)


def parse_key(key):
    """Split a dedupe key back into (run_date, artifact, chat_id,
    attempt_number). Attempt defaults to 1 for a base key."""
    parts = key.split("|")
    if len(parts) == 3:
        return (parts[0], parts[1], parts[2], 1)
    if len(parts) == 4 and (parts[3].startswith("attempt-")
                            or parts[3].isdigit()):
        raw = parts[3][len("attempt-"):] \
            if parts[3].startswith("attempt-") else parts[3]
        try:
            attempt = int(raw)
        except ValueError:
            raise ValueError("malformed dedupe key: %r" % key)
        if attempt < 1 or (parts[3].startswith("attempt-")
                           and attempt < 2):
            raise ValueError("malformed dedupe key: %r" % key)
        return (parts[0], parts[1], parts[2], attempt)
    raise ValueError("malformed dedupe key: %r" % key)


def make_claim_key(run_date, generation, channel, payload_sha256):
    """Atomic claim identity for one payload on one channel kind.

    The chat label is deliberately absent: renaming the destination
    label must not create a second claim for the same generation,
    channel kind and exact payload bytes.
    """
    return "%s|%s|%s|%s" % (
        run_date, generation or "unspecified", channel_kind(channel),
        payload_sha256 or "unhashed")


_HASH_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_GENERATION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")


def _canonical_hash(value):
    """Canonical SHA-256 hex, or None. Spelling variants of one hash
    are one claim, never a bypass."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if text.startswith("sha256:"):
        text = text[len("sha256:"):].strip()
    return text if _HASH_RE.match(text) else None


def _canonical_generation(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if not _GENERATION_RE.match(text):
        raise ValueError("malformed board generation %r" % (value,))
    return re.sub(r"[._:-]+", "-", text.lower()).strip("-")


def _generation_of(generation, content):
    if generation:
        return _canonical_generation(generation)
    if isinstance(content, dict):
        value = content.get("generation") or content.get("generation_id")
        if value:
            return _canonical_generation(value)
    # Board owner route: one generation for the whole delivery
    # process, so senders that cannot take a generation argument
    # still bind every claim to the same board.
    return _canonical_generation(os.environ.get("GOAT_BOARD_GENERATION"))


def _normalise_content(content, source_file=None):
    """Copy of a content proof with a canonical hash, verified
    against the source file when both are supplied."""
    if content is None:
        return None
    if not isinstance(content, dict):
        raise ValueError("content proof must be a mapping")
    out = dict(content)
    raw_hash = out.get("content_sha256")
    canonical = _canonical_hash(raw_hash)
    if raw_hash is not None and canonical is None:
        raise ValueError("malformed content_sha256 %r" % (raw_hash,))
    out["content_sha256"] = canonical
    raw_source0 = out.get("source_sha256")
    if raw_source0 is not None:
        source0 = _canonical_hash(raw_source0)
        if source0 is None:
            raise ValueError(
                "malformed source_sha256 %r" % (raw_source0,))
        out["source_sha256"] = source0
    if source_file is not None:
        file_hash = proof_for_file(source_file)["content_sha256"]
        raw_source = out.get("source_sha256")
        source_hash = _canonical_hash(raw_source)
        if raw_source is not None and source_hash is None:
            raise ValueError(
                "malformed source_sha256 %r" % (raw_source,))
        # Disclosure explains a sent hash that differs from the
        # source only when the source hash itself binds the file.
        if source_hash is not None:
            out["source_sha256"] = source_hash
            if source_hash != file_hash:
                raise ValueError(
                    "source_sha256 does not match source file %s; "
                    "refusing a caller-invented payload identity"
                    % os.path.basename(str(source_file)))
        disclosure = out.get("disclosure")
        written = isinstance(disclosure, str) and disclosure.strip()
        bound = source_hash if written else canonical
        if bound != file_hash and canonical is not None:
            raise ValueError(
                "content proof hash does not match source file %s; "
                "refusing a caller-invented payload identity"
                % os.path.basename(str(source_file)))
        if canonical is None:
            out["content_sha256"] = file_hash
    return out


_CONFUSABLES = {
    "\u0430": "a", "\u0435": "e", "\u043e": "o",
    "\u0440": "p", "\u0441": "c", "\u0445": "x",
    "\u0456": "i", "\u0458": "j", "\u04bb": "h",
    "\u043c": "m", "\u0442": "t", "\u0432": "b",
    "\u043a": "k", "\u043d": "h",
    "\u03b1": "a", "\u03b5": "e", "\u03bf": "o",
    "\u03c1": "p", "\u03c4": "t", "\u03b9": "i",
    "\u03ba": "k", "\u03bd": "v", "\u03c7": "x",
    "\u03bc": "u", "\u03b7": "n",
}


def _fold_identity(text):
    """Unicode-fold an identity label: compatibility forms and
    common confusables collapse to their ASCII reading."""
    import unicodedata
    folded = unicodedata.normalize(
        "NFKC", str(text or "")).lower()
    folded = "".join(_CONFUSABLES.get(c, c) for c in folded)
    folded = unicodedata.normalize("NFKD", folded)
    return "".join(c for c in folded
                   if not unicodedata.combining(c))


def _canonical_artifact(artifact):
    """Artifact label with spelling variants collapsed, so a
    padded or re-separated board name keeps its family."""
    name = _fold_identity(artifact).strip().lower()
    name = re.sub(r"[^a-z0-9]+", "_", name).strip("_")
    return name


def _is_withheld_artifact(artifact):
    name = _canonical_artifact(artifact).replace("_", "")
    if name.startswith("withheld"):
        return True
    return "withheld" in name and artifact_family(artifact) is None


def _validate_key_fields(run_date, artifact, channel,
                         require_date=True):
    """Pipe and control characters in key fields would let one
    label parse as another label plus an attempt suffix."""
    import unicodedata
    for value in (artifact, channel):
        if any(ord(c) > 127 for c in str(value or "")):
            raise ValueError(
                "delivery key field %r contains a non-ASCII "
                "identity spelling; refused" % (value,))
    for value in (run_date, artifact, channel):
        text = str(value or "")
        if "|" in text or any(
                ord(c) < 32 or ord(c) == 127
                or unicodedata.category(c) == "Cf" for c in text):
            raise ValueError(
                "delivery key field %r contains a pipe, control or "
                "format character; refused" % (value,))
    if require_date and not run_date:
        raise ValueError("run date is required; refused")
    if run_date:
        try:
            parsed = datetime.strptime(str(run_date), "%Y-%m-%d")
        except ValueError:
            raise ValueError(
                "run date %r is not a strict ISO calendar date; "
                "refused" % (run_date,))
        if parsed.strftime("%Y-%m-%d") != str(run_date):
            raise ValueError(
                "run date %r is not a strict ISO calendar date; "
                "refused" % (run_date,))


def _require_bound_claim(artifact, content, channel=None):
    """Board intents, dashboard receipts and the withheld page need
    a payload hash. A hashless claim cannot be deduplicated by
    identity. Legacy WhatsApp/main evidence receipts stay recordable
    and are named by fingerprint completeness instead."""
    if _is_withheld_artifact(artifact) or (
            artifact_family(artifact)
            and (channel is None
                 or channel_kind(channel) in ("dashboard",
                                              "telegram"))):
        if not content or not content.get("content_sha256"):
            raise ValueError(
                "board delivery claim for %s requires a content "
                "hash; hashless claim refused" % artifact)


def _canonical_label(channel):
    """Channel label identity: case and separator spelling do
    not make a distinct surface."""
    text = _fold_identity(channel).strip().lower()
    text = re.sub(r"-(?=\d)", ":\x00", text)
    label = re.sub(r"[^a-z0-9\x00]+", ":", text).strip(":")
    label = label.replace("\x00", "-")
    for joined, kind in (("whats:app", "whatsapp"),
                         ("dash:board", "dashboard"),
                         ("tele:gram", "telegram")):
        if label == joined or label.startswith(joined + ":"):
            label = kind + label[len(joined):]
    return label


def _validate_channel_label(channel):
    """Named label required for prefixed kinds. Bare numeric ids
    stay legacy Telegram; bare dashboard/whatsapp/main refuse."""
    text = str(channel or "").strip()
    _validate_key_fields("", "", text, require_date=False)
    kind = channel_kind(text)
    if kind == "telegram" and not re.match(
            r"(?i)^telegram\s*[:/_-]\s*$", text):
        if not text:
            raise ValueError("channel label is required")
        if re.search(r"[\s:/_.-]", text) and not re.match(
                r"(?i)^tele[\s_.-]*gram[\s:/_.-]", text) \
                and not re.fullmatch(r"-?\d+", text):
            raise ValueError(
                "channel %r must name its kind as the first "
                "token" % (channel,))
        return text
    match = re.match(
        r"(?i)^(dashboard|whats[\s_.-]*app|main|telegram)"
        r"[\s:/_.-]+(.+)$", text)
    if not match or not re.search(r"[A-Za-z0-9]", match.group(2)):
        raise ValueError(
            "channel %r must name a label, for example "
            "dashboard:primary" % (channel,))
    return text

def content_digest(data):
    """(byte_length, sha256_hex) of exactly what went out (D-30).

    ``data`` is bytes, or str (encoded UTF-8). The digest is the proof
    a later check can recompute from the source bytes.
    """
    if isinstance(data, str):
        data = data.encode("utf-8")
    return len(data), hashlib.sha256(data).hexdigest()


def proof_for_text(text):
    """Content proof for a sendMessage text (D-30).

    Returns {"content_sha256", "byte_length", "chunks"}: the SHA-256 and
    byte length of the full text, and the number of chunks
    ``split_text_safe`` splits it into. The digest is over the whole
    text, not per chunk.
    """
    byte_length, sha256_hex = content_digest(text)
    return {"content_sha256": sha256_hex,
            "byte_length": byte_length,
            "codes": extract_codes(text),
            "chunks": len(split_text_safe(text))}


def proof_for_file(path, caption=""):
    """Content proof for a sendDocument file (D-30).

    Returns {"content_sha256", "byte_length"} for the file bytes, plus
    "caption_sha256" / "caption_byte_length" only when a caption is
    present.
    """
    with open(path, "rb") as f:
        data = f.read()
    byte_length, sha256_hex = content_digest(data)
    proof = {"content_sha256": sha256_hex, "byte_length": byte_length}
    if os.path.splitext(str(path))[1].lower() in (
            ".txt", ".md", ".text"):
        # Share codes ride in the codes text file. HTML reports are
        # not scraped: markup tokens would invent codes.
        proof["codes"] = extract_codes(
            data.decode("utf-8", errors="ignore"))
    if caption:
        cap_length, cap_sha = content_digest(caption)
        proof["caption_sha256"] = cap_sha
        proof["caption_byte_length"] = cap_length
    return proof


def _empty_ledger():
    return {"version": LEDGER_VERSION, "entries": {}, "notices": []}


def load_ledger(path=DEFAULT_LEDGER_PATH, init=False):
    """Load the ledger.

    A missing file raises MissingLedgerError: absent history must
    never read as no deliveries. ``init=True`` is the explicit
    opt-in for a brand new ledger and returns an empty ledger
    without writing the file. Raises CorruptLedgerError if the
    file exists but is not valid JSON or not the expected shape.
    Never returns an empty ledger for a corrupt file.
    """
    if not os.path.exists(path):
        if init:
            return _empty_ledger()
        raise MissingLedgerError(
            "delivery ledger %s is missing; refusing to treat absent "
            "history as empty. Restore or reconcile the ledger at "
            "the canonical path; only a brand new ledger with no "
            "history may be started explicitly: "
            "delivery_ledger.py --ledger %s init" % (path, path))
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, UnicodeDecodeError, OSError) as exc:
        raise CorruptLedgerError(
            "delivery ledger %s is unreadable (%s); aborting -- refusing "
            "to treat a corrupt ledger as empty" % (path, exc))
    if (not isinstance(data, dict) or data.get("version") != LEDGER_VERSION
            or not isinstance(data.get("entries"), dict)):
        raise CorruptLedgerError(
            "delivery ledger %s has the wrong shape (expected version %d "
            "with an 'entries' object); aborting" % (path, LEDGER_VERSION))
    # Notices are a later addition: a pre-notice ledger loads fine with
    # an empty list. A present-but-wrongly-shaped notices value is
    # corruption, not an empty list.
    if "notices" not in data:
        data["notices"] = []
    elif not isinstance(data.get("notices"), list):
        raise CorruptLedgerError(
            "delivery ledger %s has a malformed 'notices' list; aborting"
            % path)
    return data


def _save_ledger(path, ledger):
    """Atomic save: write temp in the same dir, fsync, rename, fsync dir.

    A crash mid-write leaves either the old ledger or the new one, never
    a partial file.
    """
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".delivery_ledger_", suffix=".tmp",
                               dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(ledger, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    # fsync the directory so the rename itself is durable.
    try:
        dir_fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        pass  # directory fsync is best-effort on some filesystems


@_locked_ledger
def init_ledger(path=DEFAULT_LEDGER_PATH):
    """Explicitly start a ledger at ``path`` if none exists.

    Returns the ledger. An existing valid ledger is returned
    unchanged (init never overwrites history); a corrupt one
    raises CorruptLedgerError. This, the CLI ``init`` command, and
    ``init=True`` on a record call are the only ways a missing
    ledger becomes an empty one.
    """
    if os.path.exists(path):
        return load_ledger(path)
    ledger = _empty_ledger()
    _save_ledger(path, ledger)
    return ledger


def _entry_identity(key, entry):
    """(run_date, artifact, label, attempt) when key and present
    fields agree, else None. Absent fields fall back to the key;
    present contradictory fields make the entry not count."""
    try:
        k_date, k_artifact, k_chat, k_attempt = parse_key(key)
    except (ValueError, IndexError, TypeError):
        return None
    if entry.get("run_date") and k_date \
            and entry["run_date"] != k_date:
        return None
    if entry.get("artifact") and k_artifact and \
            _canonical_artifact(entry["artifact"]) \
            != _canonical_artifact(k_artifact):
        return None
    label = entry.get("channel") or entry.get("chat_id")
    if label and k_chat and _canonical_label(label) \
            != _canonical_label(k_chat):
        return None
    if entry.get("attempt_number") is not None:
        value = entry["attempt_number"]
        if type(value) is not int or value != k_attempt:
            return None
    return (entry.get("run_date") or k_date,
            entry.get("artifact") or k_artifact,
            label or k_chat, k_attempt)


def _family_entries(ledger, run_date, artifact, chat_id):
    """All entries of one send family, oldest first (D-30).

    A family is the base key plus its re-send entries
    (``base|attempt-N``). Returns a list of (key, entry) tuples sorted
    by attempt_number. Entries without an attempt_number (written
    before D-30) count as attempt 1.
    """
    family = []
    for key, entry in ledger.get("entries", {}).items():
        if not isinstance(entry, dict):
            continue
        identity = _entry_identity(key, entry)
        if identity is None or identity[0] != run_date:
            continue
        if _canonical_artifact(identity[1]) \
                != _canonical_artifact(artifact):
            continue
        if _canonical_label(identity[2]) \
                != _canonical_label(chat_id):
            continue
        family.append((key, entry))
    family.sort(key=lambda kv: parse_key(kv[0])[3])
    return family


def _next_attempt(ledger, run_date, artifact, chat_id):
    family = _family_entries(ledger, run_date, artifact, chat_id)
    if not family:
        return 1
    return max(parse_key(k)[3] for k, _e in family) + 1


def _latest_entry(ledger, run_date, artifact, chat_id):
    """The latest (key, entry) of one send family, or (None, None)."""
    family = _family_entries(ledger, run_date, artifact, chat_id)
    if not family:
        return None, None
    return family[-1]


def _later_settled_attempt(ledger, entry_key):
    """True when a later attempt on the same label settled an
    unresolved legacy entry as not sent or superseded. A SENT
    entry is never erased by a later attempt."""
    earlier = (ledger.get("entries") or {}).get(entry_key) or {}
    if earlier.get("status") not in (INTENDED, AMBIGUOUS,
                                     FAILED_TERMINAL):
        return False
    try:
        run_date, artifact, chat_id, attempt = parse_key(entry_key)
    except (ValueError, TypeError):
        return False
    for other_key, other in (ledger.get("entries") or {}).items():
        if other_key == entry_key or not isinstance(other, dict):
            continue
        if other.get("status") not in (NOT_SENT, SUPERSEDED):
            continue
        identity = _entry_identity(other_key, other)
        if identity is None:
            continue
        o_date, o_artifact, o_chat, o_attempt = identity
        if o_date == run_date and o_attempt > attempt \
                and _canonical_artifact(o_artifact) \
                == _canonical_artifact(artifact) \
                and _canonical_label(o_chat) \
                == _canonical_label(chat_id):
            return True
    return False


def _payload_claim_entry(ledger, run_date, artifact, chat_id,
                         payload_hash, generation=None,
                         statuses=(SENT, INTENDED, AMBIGUOUS),
                         require_artifact=False, prefer_label=None,
                         source_sha256=None):
    """Existing claim for this payload on this channel kind.

    Identity is run date, generation, channel kind and payload hash.
    Neither the chat label nor the artifact label is identity, so a
    second label, or the same label under an artifact variant,
    cannot send the same payload again. When either side has no
    generation recorded the claim still blocks: absent generation
    cannot prove a different board. Two different recorded
    generations are different claims. A legacy hashless board entry
    of the same family and kind also blocks, because it cannot
    prove it carried different bytes.
    """
    payload_hash = _canonical_hash(payload_hash)
    source_hash = _canonical_hash(source_sha256)
    new_identity = {h for h in (payload_hash, source_hash) if h}
    generation = _canonical_generation(generation)
    kind = channel_kind(chat_id)
    family = artifact_family(artifact)
    first_match = (None, None)
    same_surface = (None, None)
    for key, entry in ledger.get("entries", {}).items():
        if not isinstance(entry, dict):
            continue
        identity = _entry_identity(key, entry)
        if identity is None:
            continue
        key_date, key_artifact, key_chat, _attempt = identity
        if key_date != run_date:
            continue
        entry_artifact = key_artifact
        if require_artifact and not (
                _is_withheld_artifact(entry_artifact)
                and _is_withheld_artifact(artifact)):
            continue
        entry_channel = key_chat
        if channel_kind(entry_channel) != kind:
            continue
        entry_generation = _canonical_generation(
            entry.get("generation"))
        if generation and entry_generation \
                and generation != entry_generation:
            continue
        if entry.get("status") not in statuses:
            continue
        entry_hash = _canonical_hash(entry.get("content_sha256"))
        attempt_hashes = []
        for a in entry.get("attempts") or []:
            if isinstance(a, dict):
                content = a.get("content") or {}
                attempt_hashes.append(
                    _canonical_hash(content.get("source_sha256")))
                attempt_hashes.append(
                    _canonical_hash(content.get("content_sha256")))
        entry_identity = {h for h in (
            [entry_hash,
             _canonical_hash(entry.get("source_sha256")),
             _canonical_hash(entry.get("evidence_sha256"))]
            + attempt_hashes) if h}
        hashless = not entry_identity
        matched = (
            bool(new_identity & entry_identity)
            or (hashless and not _later_settled_attempt(ledger, key)
                and ((family is not None
                      and artifact_family(entry_artifact) == family)
                     or (_is_withheld_artifact(artifact)
                         and _is_withheld_artifact(
                             entry_artifact)))))
        if matched:
            # An unresolved claim anywhere outranks a SENT claim:
            # first-match order must not mask it.
            if entry.get("status") in (INTENDED, AMBIGUOUS):
                return key, entry
            if first_match[0] is None:
                first_match = (key, entry)
            if prefer_label is not None and same_surface[0] is None:
                if _canonical_label(key_chat) == _canonical_label(
                        prefer_label):
                    same_surface = (key, entry)
    return same_surface if same_surface[0] is not None else first_match

def _withheld_page_hash_entry(ledger, run_date, artifact,
                              chat_id, page_hash):
    """Existing withheld send for this exact page and channel kind."""
    if not _is_withheld_artifact(artifact) or not page_hash:
        return None, None
    return _payload_claim_entry(
        ledger, run_date, artifact, chat_id, page_hash,
        statuses=(SENT, INTENDED, AMBIGUOUS, FAILED_TERMINAL),
        require_artifact=True)

def check_before_send(ledger, run_date, artifact, chat_id,
                      content_sha256=None, generation=None,
                      source_sha256=None):
    """Pre-send dedupe check. Returns (allowed, reason, existing_status).

    The check resolves the send family and applies the rules to the
    LATEST entry only (D-30): allowed is False when the latest entry is
    already SENT, or when a previous attempt is unresolved. NOT_SENT
    (operator-verified nothing went out), SUPERSEDED (authorised
    override) and a missing key are allowed — a re-send then creates a
    NEW entry under ``base|attempt-N`` (see record_intent), never
    reusing the old one.
    """
    content_sha256 = _canonical_hash(content_sha256)
    generation = _canonical_generation(generation)
    page_key, page_entry = _payload_claim_entry(
        ledger, run_date, artifact, chat_id, content_sha256,
        generation=generation, source_sha256=source_sha256,
        statuses=(SENT, INTENDED, AMBIGUOUS, FAILED_TERMINAL)
        if _is_withheld_artifact(artifact) else (SENT, INTENDED, AMBIGUOUS),
        require_artifact=_is_withheld_artifact(artifact))
    if page_entry is not None:
        return (False,
                "payload claim %s already %s for %s channel kind "
                "(%s); refusing a duplicate send of the same exact "
                "payload under another chat label"
                % (make_claim_key(run_date, generation, chat_id,
                                  content_sha256),
                   page_entry.get("status"), channel_kind(chat_id),
                   page_key),
                page_entry.get("status"))
    key, entry = _latest_entry(ledger, run_date, artifact, chat_id)
    if entry is None:
        return True, "no prior send for %s" % make_key(
            run_date, artifact, chat_id), None
    status = entry.get("status")
    if status == SENT:
        return (False,
                "already SENT for %s (message_id %s); refusing to re-send"
                % (key, entry.get("message_id")),
                status)
    if status == NOT_SENT:
        return True, ("previous attempt for %s verified NOT_SENT; fresh "
                      "intent allowed" % key), status
    if status == SUPERSEDED:
        return True, ("previous send for %s superseded by an authorised "
                      "ledger override; fresh intent allowed" % key), status
    if status == INTENDED:
        return (False,
                "previous attempt for %s is INTENDED with no recorded "
                "outcome (sender may have crashed mid-send); verify via "
                "read-back before re-sending" % key,
                status)
    if status == AMBIGUOUS:
        return (False,
                "previous attempt for %s is AMBIGUOUS (outcome unknown); "
                "verify via read-back before re-sending -- never blind-"
                "retry" % key,
                status)
    if status == FAILED_TERMINAL:
        return (False,
                "previous attempt for %s FAILED_TERMINAL (%s); fix the "
                "cause, then resolve with verdict=not-sent before "
                "re-sending" % (key, entry.get("error", "")),
                status)
    return False, "unknown ledger status %r for %s" % (status, key), status


@_locked_ledger
def record_intent(path, run_date, artifact, chat_id, note=None,
                  content=None, source_file=None, init=False,
                  generation=None):
    """Record an intended send BEFORE sending. Returns the dedupe key.

    One entry = ONE send (D-30): the first intent in a family uses the
    base key; a fresh intent after a NOT_SENT or SUPERSEDED entry
    creates a NEW entry under ``base|attempt-N`` (N = 2, 3, ...) and
    leaves the old entry byte-identical. The intent appends an attempt
    (kind "intent", status INTENDED) carrying the content proof, so the
    INTENDED state itself is provable. ``content`` is a proof dict from
    ``proof_for_text`` / ``proof_for_file`` (byte length + SHA-256 of
    exactly what will go out); it is stored on the entry and the intent
    attempt.

    Raises AlreadyDeliveredError if the latest entry is already SENT,
    and UnresolvedAttemptError if a previous attempt is unresolved. A
    NOT_SENT entry (verified nothing went out) or a SUPERSEDED entry
    (authorised override) may be re-intended — as a new entry.
    """
    if source_file is not None:
        # E2: the label comes from the file actually sent, not the caller.
        artifact = derive_artifact_label(source_file)
        if content is None:
            content = proof_for_file(source_file)
    _validate_key_fields(run_date, artifact, chat_id)
    _validate_channel_label(chat_id)
    content = _normalise_content(content, source_file=source_file)
    _require_bound_claim(artifact, content)
    generation = _generation_of(generation, content)
    ledger = load_ledger(path, init=init)
    allowed, reason, _ = check_before_send(
        ledger, run_date, artifact, chat_id,
        content_sha256=(content or {}).get("content_sha256"),
        generation=generation,
        source_sha256=(content or {}).get("source_sha256"))
    if not allowed:
        _, entry = _latest_entry(ledger, run_date, artifact, chat_id)
        _, page_entry = _payload_claim_entry(
            ledger, run_date, artifact, chat_id,
            (content or {}).get("content_sha256"),
            generation=generation,
            statuses=(SENT, INTENDED, AMBIGUOUS, FAILED_TERMINAL)
            if _is_withheld_artifact(artifact)
            else (SENT, INTENDED, AMBIGUOUS),
            require_artifact=_is_withheld_artifact(artifact))
        if (entry or {}).get("status") == SENT or \
                (page_entry or {}).get("status") == SENT:
            raise AlreadyDeliveredError(reason)
        raise UnresolvedAttemptError(reason)
    now = _now_iso()
    latest_key, latest = _latest_entry(ledger, run_date, artifact, chat_id)
    if latest is not None and latest.get("status") in (NOT_SENT, SUPERSEDED):
        attempt_number = _next_attempt(
            ledger, run_date, artifact, chat_id)
        prior_key = latest_key
    else:
        attempt_number = 1
        prior_key = None
    key = make_key(run_date, artifact, chat_id, attempt=attempt_number)
    while key in ledger["entries"]:
        attempt_number += 1
        key = make_key(run_date, artifact, chat_id,
                       attempt=attempt_number)
    intent_attempt = {
        "at_utc": now,
        "ok": None,
        "http_code": None,
        "error_code": None,
        "kind": "intent",
        "error": None,
        "message_ids": [],
        "status": INTENDED,
    }
    if content is not None:
        intent_attempt["content"] = content
    ledger["entries"][key] = {
        "run_date": run_date,
        "artifact": artifact,
        "chat_id": str(chat_id),
        "channel": str(chat_id),
        "channel_kind": channel_kind(chat_id),
        "generation": generation,
        "claim_key": make_claim_key(
            run_date, generation, chat_id,
            content.get("content_sha256") if content else None),
        "status": INTENDED,
        "message_id": None,
        "message_ids": [],
        "created_at_utc": now,
        "updated_at_utc": now,
        "note": note,
        "attempt_number": attempt_number,
        "prior_key": prior_key,
        "source_file": os.path.basename(source_file) if source_file else None,
        "artifact_label_derived": source_file is not None,
        "content_sha256": content.get("content_sha256") if content else None,
        "source_sha256": content.get("source_sha256") if content else None,
        "disclosure": content.get("disclosure") if content else None,
        "byte_length": content.get("byte_length") if content else None,
        # B28: a disclosed cosmetic prefix makes the sent hash
        # differ from the source file hash on purpose. Record both
        # plus the disclosure, so the difference is explained in
        # the receipt itself, not only in a side manifest.
        "source_sha256": content.get("source_sha256") if content else None,
        "disclosure": content.get("disclosure") if content else None,
        # Share codes carried by this send, structured, so a later
        # check never re-scrapes prose for them.
        "codes": list(content.get("codes") or []) if content else [],
        "attempts": [intent_attempt],
    }
    _save_ledger(path, ledger)
    return key


def classify_outcome(*, ok, message_id=None, http_code=None,
                     error_code=None, kind=None, message_ids=None):
    """Classify a send outcome. Pure function -- no I/O.

    ok: the Bot API body's ``ok`` field (True/False/None if unparseable).
    message_id: the returned message_id, or None.
    message_ids: for a multi-chunk send, the full list of returned
        message_ids. SENT requires EVERY chunk to carry an id: a 2xx
        whose second chunk came back without one is AMBIGUOUS, never
        SENT (a partial send is an unknown send, not a delivered one).
    http_code / error_code: HTTP status / Telegram error_code, if known.
    kind: free-form hint, e.g. "timeout", "network", "unparseable",
        "http_5xx". Only used for the recorded note, not the decision,
        except that a 5xx http_code is ambiguous by the code rule below.

    Delivered (SENT) ONLY when ok is True AND a message_id is present.
    A 2xx with ok:false, or ok:true with no message_id, is NOT delivered.
    A message_id of 0 is NOT a usable id: the Bot API returns 0 for
    ephemeral messages and for messages the server scheduled instead of
    sending immediately (Bot API 10.5, Message), so 0 is AMBIGUOUS.
    401/403 and persistent 404 are terminal: a 404 rejects before
    the Bot API method runs, so nothing was sent. Everything else
    unknown is AMBIGUOUS.
    """
    def usable(mid):
        return type(mid) is int and mid > 0
    if message_ids is not None:
        ids = list(message_ids)
        if ok is True and ids and all(usable(mid) for mid in ids):
            return SENT
    elif ok is True and usable(message_id):
        return SENT
    code = error_code if error_code is not None else http_code
    if code in (401, 403, 404):
        return FAILED_TERMINAL
    return AMBIGUOUS


@_locked_ledger
def record_result(path, key, *, ok, message_id=None, http_code=None,
                  error_code=None, kind=None, error=None, content=None,
                  run_dir=None):
    """Record the outcome of a send attempt. Returns the new status.

    A completed entry is never rewritten (D-30): the entry must be
    INTENDED, or LedgerError is raised. message_id may be a single id
    or a list (multi-chunk send-text). Appends to the entry's attempts
    list and updates its status. ``content`` is a proof dict from
    ``proof_for_text`` / ``proof_for_file``; the result attempt carries
    it and the entry-level digest updates to it. Digest verification:
    if the intent recorded a digest and the result supplies a different
    one, the outcome is forced AMBIGUOUS (kind "content-mismatch"),
    never SENT — what went out is not what was intended. If the intent
    has a digest and the result omits it, the outcome is AMBIGUOUS
    (kind "content-digest-missing"). If neither has a digest (legacy
    callers), the classify-by-ok/message_id behaviour is unchanged.

    Raises CorruptLedgerError on a corrupt ledger, KeyError if the key
    has no entry (record_result without record_intent is a bug).
    """
    ledger = load_ledger(path)
    entry = ledger["entries"].get(key)
    if entry is None:
        raise KeyError("no ledger entry for %r; call record_intent "
                       "before sending" % key)
    if _entry_identity(key, entry) is None:
        raise LedgerError(
            "entry %s fields contradict its key; settlement refused"
            % key)
    if entry.get("status") != INTENDED:
        raise LedgerError("entry %s is %s, not INTENDED; a completed "
                          "entry is never rewritten" % (key,
                                                        entry.get("status")))
    ids = []
    if message_id is not None:
        ids = list(message_id) if isinstance(message_id, (list, tuple)) \
            else [message_id]
    first_id = ids[0] if ids else None
    # The full id list is passed so a multi-chunk send with ANY chunk
    # missing its message_id classifies AMBIGUOUS, never SENT.
    status = classify_outcome(ok=ok, message_id=first_id,
                              http_code=http_code, error_code=error_code,
                              kind=kind, message_ids=ids if ids else None)
    # D-30 digest verification: the proof of what went out must match
    # the proof of what was intended.
    content = _normalise_content(content)
    intent_digest = _canonical_hash(entry.get("content_sha256"))
    result_digest = content.get("content_sha256") if content else None
    if intent_digest is not None and result_digest is not None \
            and intent_digest != result_digest:
        status = AMBIGUOUS
        kind = "content-mismatch"
        error = ("content digest mismatch: intent %s, result %s; what "
                 "went out is not what was intended" % (intent_digest,
                                                        result_digest))
    elif intent_digest is not None and result_digest is None:
        status = AMBIGUOUS
        kind = "content-digest-missing"
        error = ("result supplied no content digest although the intent "
                 "recorded %s" % intent_digest)
    now = _now_iso()
    attempt = {
        "at_utc": now,
        "ok": ok,
        "http_code": http_code,
        "error_code": error_code,
        "kind": kind,
        "error": error,
        "message_ids": ids,
        "status": status,
    }
    if content is not None:
        attempt["content"] = content
    entry["attempts"].append(attempt)
    entry["status"] = status
    entry["updated_at_utc"] = now
    # Record the ids the API actually returned even when the outcome is
    # AMBIGUOUS: the read-back resolve needs chunk 1's id to check
    # whether it landed. Only SENT promotes an id to the entry's
    # delivered message_id.
    entry["message_ids"] = [mid for mid in ids if mid is not None]
    if status == SENT:
        entry["message_id"] = first_id
    if error is not None:
        entry["error"] = error
    if content is not None:
        # An AMBIGUOUS outcome keeps the intent hash as the claim
        # identity. Overwriting it with a mismatched or missing
        # result hash would free the original payload to send again.
        if status != AMBIGUOUS or not intent_digest:
            entry["content_sha256"] = content.get("content_sha256")
            entry["claim_key"] = make_claim_key(
                entry.get("run_date"), entry.get("generation"),
                entry.get("channel") or entry.get("chat_id"),
                entry["content_sha256"])
        entry["byte_length"] = content.get("byte_length")
        if content.get("source_sha256") is not None \
                and not entry.get("source_sha256"):
            entry["source_sha256"] = content.get("source_sha256")
        if content.get("disclosure") is not None \
                and not entry.get("disclosure"):
            entry["disclosure"] = content.get("disclosure")
        if content.get("codes") is not None:
            entry["codes"] = list(content.get("codes") or [])
    _save_ledger(path, ledger)
    if status == SENT and run_dir:
        _post_delivery_reconcile(path, entry.get("run_date"), run_dir)
    return status


@_locked_ledger
def resolve_attempt(path, key, verdict, message_id=None, note=None,
                    run_dir=None):
    """Operator resolution of an INTENDED / AMBIGUOUS / FAILED_TERMINAL
    entry after a read-back verify (the message visible in the chat
    history on Peter's device — getUpdates returns only inbound updates
    and cannot confirm an outbound send; see the module docstring).

    verdict="delivered" -- the message DID go out (read-back found it);
        requires message_id; entry becomes SENT.
    verdict="not-sent" -- the message did NOT go out (read-back found
        nothing); entry becomes NOT_SENT and a fresh intent is allowed.

    Only an INTENDED / AMBIGUOUS / FAILED_TERMINAL entry may be
    resolved, and only once (D-30: a completed entry is never
    rewritten). SENT, NOT_SENT and SUPERSEDED entries raise
    LedgerError — a re-send needs a new intent, not a re-resolve, and
    flipping verified history would rewrite it. The manual-resolve
    attempt append and the delivered/not-sent transitions for
    unresolved entries stay exactly as before — this preserves the
    8 Dec codes settlement path (resolve_attempt is its ONLY
    settlement path).

    Returns the new status. This is the ONLY way an unresolved entry
    becomes sendable again -- there is no automatic retry.
    """
    if verdict not in ("delivered", "not-sent"):
        raise ValueError("verdict must be 'delivered' or 'not-sent'")
    ledger = load_ledger(path)
    entry = ledger["entries"].get(key)
    if entry is None:
        raise KeyError("no ledger entry for %r" % key)
    if _entry_identity(key, entry) is None:
        raise LedgerError(
            "entry %s fields contradict its key; settlement refused"
            % key)
    status = entry.get("status")
    if status == SENT:
        raise LedgerError("entry %s is already SENT; it cannot be "
                          "re-resolved (a re-send needs a new intent, "
                          "not a re-resolve)" % key)
    if status == NOT_SENT:
        raise LedgerError("entry %s is already NOT_SENT; verified "
                          "history cannot be flipped to SENT" % key)
    if status == SUPERSEDED:
        raise LedgerError("entry %s is SUPERSEDED (history); resolve "
                          "the follow-up entry instead" % key)
    if status not in (INTENDED, AMBIGUOUS, FAILED_TERMINAL):
        raise LedgerError("entry %s has status %r; only an INTENDED / "
                          "AMBIGUOUS / FAILED_TERMINAL entry can be "
                          "resolved" % (key, status))
    now = _now_iso()
    if verdict == "delivered":
        if type(message_id) is not int or message_id <= 0:
            raise ValueError(
                "verdict='delivered' requires a positive integer "
                "message_id")
        entry["status"] = SENT
        entry["message_id"] = message_id
        entry["message_ids"] = [message_id]
    else:
        entry["status"] = NOT_SENT
    entry["updated_at_utc"] = now
    entry.setdefault("attempts", []).append({
        "at_utc": now,
        "ok": None,
        "http_code": None,
        "error_code": None,
        "kind": "manual-resolve",
        "error": None,
        "message_ids": [message_id] if message_id is not None else [],
        "status": entry["status"],
        "note": note or ("operator read-back: %s" % verdict),
    })
    _save_ledger(path, ledger)
    if entry["status"] == SENT and run_dir:
        _post_delivery_reconcile(path, entry.get("run_date"), run_dir)
    return entry["status"]


@_locked_ledger
def record_override(path, run_date, artifact, chat_id, note,
                    init=False):
    """Operator override of a SENT entry, authorised by Peter only.

    Appends a manual-override attempt (kind "manual-override", with the
    authorisation note and the prior message_id) to the entry's attempts
    list and moves the entry to SUPERSEDED, so a fresh intent is allowed.
    The prior delivery is NOT erased: its SENT attempt and message_id
    stay in the attempts history, and the entry's status says superseded
    rather than pretending nothing went out. The entry-level
    ``message_id`` / ``message_ids`` stay intact (never cleared by an
    override). The override targets the LATEST entry of the send
    family (D-30): after a re-send that is the attempt-N entry, not the
    base key.

    Only a SENT entry can be overridden. INTENDED / AMBIGUOUS /
    FAILED_TERMINAL entries must go through the normal resolve path —
    an override never clears an unresolved attempt. The note is
    required: it must name the authorisation (who, when, why). There is
    no automatic override anywhere; the sender only calls this when
    --ledger-override is passed explicitly.

    Returns the prior message_id (None if the entry had none).
    """
    if not note:
        raise ValueError("record_override requires an authorisation note")
    ledger = load_ledger(path, init=init)
    key, entry = _latest_entry(ledger, run_date, artifact, chat_id)
    if entry is None:
        raise KeyError("no ledger entry for %r"
                       % make_key(run_date, artifact, chat_id))
    if entry.get("status") != SENT:
        raise LedgerError("only a SENT entry can be overridden; entry %s "
                          "has status %r" % (key, entry.get("status")))
    prior_id = entry.get("message_id")
    now = _now_iso()
    entry.setdefault("attempts", []).append({
        "at_utc": now,
        "ok": None,
        "http_code": None,
        "error_code": None,
        "kind": "manual-override",
        "error": None,
        "message_ids": [prior_id] if prior_id is not None else [],
        "status": SUPERSEDED,
        "note": note,
    })
    entry["status"] = SUPERSEDED
    entry["updated_at_utc"] = now
    _save_ledger(path, ledger)
    return prior_id



def derive_artifact_label(file_path):
    """Artifact label derived from the file actually sent (E2).

    The basename only -- a caller-supplied label is how an all-fixtures
    send got recorded as report.html and a WITHHELD page as an
    early-pass report. Raises ValueError on an empty label.
    """
    label = os.path.basename(str(file_path).rstrip("/"))
    if not label:
        raise ValueError("cannot derive artifact label from %r" % (file_path,))
    return label


def notice_business_id(run_date, channel, artifact, content_sha256):
    """Permanent dedup business ID for a notice (E2).

    ``date|channel|artifact|content_sha256`` -- stable across retries,
    retained permanently (no dedup time window; a window would let the
    daily-burst duplicate writer back in after it expired).
    """
    artifact_id = ("withheld" if _is_withheld_artifact(artifact)
                   else _canonical_artifact(artifact))
    return "%s|%s|%s|%s" % (
        run_date, _canonical_label(channel), artifact_id,
        _canonical_hash(content_sha256) or content_sha256)


def _notice_content_hash(content_hash, dedupe_content, source_file,
                         event, note, artifact):
    if content_hash:
        canonical = _canonical_hash(content_hash)
        if canonical is None:
            raise ValueError(
                "malformed content_hash %r" % (content_hash,))
        return canonical
    if dedupe_content is not None:
        if isinstance(dedupe_content, (dict, list)):
            raw = json.dumps(dedupe_content, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")
        elif isinstance(dedupe_content, str):
            raw = dedupe_content.encode("utf-8")
        else:
            raw = bytes(dedupe_content)
        return hashlib.sha256(raw).hexdigest()
    if source_file is not None:
        return proof_for_file(source_file)["content_sha256"]
    # Legacy callers supply no content: hash the identifying fields so
    # an identical re-record still dedupes instead of appending forever.
    artifact_id = ("withheld" if _is_withheld_artifact(artifact)
                   else _canonical_artifact(artifact))
    raw = json.dumps({"event": event, "note": note,
                      "artifact": artifact_id},
                     sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _existing_notice_business_id(notice):
    stored = notice.get("business_id")
    if stored:
        parts = str(stored).split("|")
        if len(parts) == 4:
            return notice_business_id(*parts)
        return stored
    content_hash = notice.get("content_sha256") or _notice_content_hash(
        None, None, None, notice.get("event"), notice.get("note"),
        notice.get("artifact"))
    return notice_business_id(notice.get("run_date"),
                              notice.get("chat_id"),
                              notice.get("artifact"), content_hash)

@_locked_ledger
def record_notice(path, run_date, *, artifact=None,
                  chat_id="chat", event=None, note=None,
                  content_hash=None, dedupe_content=None, source_file=None,
                  source_sha256=None, source_byte_length=None,
                  init=False):
    """Record a WITHHELD page (or a WITHHELD_PAGE_UNSAFE escalation) in
    the ledger as kind ``notice`` (plan \u00a7A1, C1 \u00a78.1), deduplicated
    by permanent business ID (Batch E2, 11 Dec 2026).

    Business ID = ``run_date|channel|artifact|content_sha256`` where
    channel is ``chat_id``. ``source_file`` derives the artifact label
    from the file actually sent and, absent explicit content, hashes
    its bytes. ``dedupe_content`` (str/bytes/dict/list) hashes stable
    content -- callers whose file embeds a timestamp must pass the
    stable fields, or every re-emit looks like new content. Legacy
    callers with neither hash the (event, note, artifact) identity.

    A repeat of an existing business ID appends NOTHING and returns the
    original notice with ``deduplicated: True``; history is never
    rewritten or pruned. Notices never participate in send dedupe.
    Returns the notice record. Atomic write, like every ledger write.
    """
    if source_file is not None:
        artifact = derive_artifact_label(source_file)
    elif artifact is None:
        artifact = NOTICE_ARTIFACT
    _validate_key_fields(run_date, artifact, chat_id)
    if source_sha256 is not None:
        canonical_source = _canonical_hash(source_sha256)
        if canonical_source is None:
            raise ValueError(
                "malformed source_sha256 %r" % (source_sha256,))
        source_sha256 = canonical_source
    digest = _notice_content_hash(content_hash, dedupe_content,
                                  source_file, event, note, artifact)
    # Lane 131: the dedupe digest names stable fields, so it can
    # never prove which page bytes stood when the notice was
    # recorded. The source hash binds the exact current bytes of
    # the file actually emitted, beside the dedupe digest, so an
    # edited page is visible as a changed source hash instead of
    # drifting silently away from its notice.
    source_proof = None
    if source_sha256 is not None:
        # Explicit bound record: the caller hashed a canonical
        # record that must not change when the ledger result is
        # written back beside it, so file bytes cannot be the
        # bound surface. The explicit hash wins over file proof.
        source_proof = {"content_sha256": source_sha256,
                        "byte_length": source_byte_length}
    elif source_file is not None:
        try:
            source_proof = proof_for_file(source_file)
        except OSError:
            source_proof = None
    business_id = notice_business_id(run_date, chat_id, artifact, digest)
    page_hash = _canonical_hash(
        (source_proof or {}).get("content_sha256"))
    page_hashes = {page_hash} if page_hash else set()
    page_hashes.update(
        h.lower() for h in re.findall(
            r"\b[0-9a-fA-F]{64}\b", str(note or "")))
    page_hash_business_id = (
        notice_business_id(run_date, "withheld-page", artifact,
                           page_hash) if page_hash else None)
    ledger = load_ledger(path, init=init)
    for existing in ledger.get("notices", []):
        if _existing_notice_business_id(existing) == business_id:
            out = dict(existing)
            out["business_id"] = business_id
            out["deduplicated"] = True
            return out
        if not _is_withheld_artifact(artifact) or not page_hashes:
            continue
        if existing.get("run_date") != run_date:
            continue
        if not _is_withheld_artifact(existing.get("artifact")):
            continue
        existing_hashes = {
            _canonical_hash(existing.get("source_sha256")),
            _canonical_hash(existing.get("page_sha256")),
            _canonical_hash(existing.get("content_sha256")),
        }
        existing_hashes.update(
            h.lower() for h in re.findall(
                r"\b[0-9a-fA-F]{64}\b",
                str(existing.get("note") or "")))
        if page_hashes.intersection(existing_hashes):
            out = dict(existing)
            out["business_id"] = _existing_notice_business_id(existing)
            out["page_hash_business_id"] = page_hash_business_id
            out["deduplicated"] = True
            return out
    notice = {
        "run_date": run_date,
        "artifact": artifact,
        "chat_id": str(chat_id),
        "channel": str(chat_id),
        "kind": "notice",
        "recorded_at_utc": _now_iso(),
        "event": event,
        "note": note,
        "content_sha256": digest,
        "business_id": business_id,
        "source_file": (os.path.basename(source_file)
                        if source_file else None),
        "source_sha256": (source_proof or {}).get("content_sha256"),
        "source_byte_length": (source_proof or {}).get("byte_length"),
        "page_sha256": page_hash,
        "page_hash_business_id": page_hash_business_id,
    }
    ledger.setdefault("notices", []).append(notice)
    _save_ledger(path, ledger)
    out = dict(notice)
    out["deduplicated"] = False
    return out


@_locked_ledger
def escalate_ambiguous(path, key, note, init=False):
    """Append-only escalation of an AMBIGUOUS entry (E2).

    The entry stays AMBIGUOUS and is NEVER resent: the only exits are
    this escalation (a written, dated record that a human read-back is
    owed) and ``resolve_attempt`` after that read-back. Requires a
    note naming who must read back what. Returns the escalation record.
    """
    if not note:
        raise ValueError("escalate_ambiguous requires a written note")
    ledger = load_ledger(path, init=init)
    entry = ledger["entries"].get(key)
    if entry is None:
        raise KeyError("no ledger entry for %r" % key)
    if entry.get("status") != AMBIGUOUS:
        raise LedgerError("entry %s is %s, not AMBIGUOUS; only an "
                          "AMBIGUOUS entry can be escalated"
                          % (key, entry.get("status")))
    now = _now_iso()
    escalation = {"at_utc": now, "note": note,
                  "resolution": "operator read-back only; never resend"}
    entry.setdefault("attempts", []).append({
        "at_utc": now, "ok": None, "http_code": None, "error_code": None,
        "kind": "ambiguous-escalation", "error": None,
        "message_ids": [], "status": AMBIGUOUS, "note": note})
    entry.setdefault("escalations", []).append(escalation)
    entry["updated_at_utc"] = now
    _save_ledger(path, ledger)
    return escalation


@_locked_ledger
def record_correction(path, key, note, corrected_artifact=None,
                      init=False):
    """Append-only correction of a recorded entry (E2).

    History is never rewritten: a mislabelled artifact keeps its
    recorded label and gains a correction attempt naming the artifact
    actually sent. Status and attempts history are untouched apart
    from the appended correction. Returns the correction record.
    """
    if not note:
        raise ValueError("record_correction requires a written note")
    ledger = load_ledger(path, init=init)
    entry = ledger["entries"].get(key)
    if entry is None:
        raise KeyError("no ledger entry for %r" % key)
    now = _now_iso()
    correction = {"at_utc": now, "note": note,
                  "recorded_artifact": entry.get("artifact"),
                  "corrected_artifact": corrected_artifact}
    entry.setdefault("attempts", []).append({
        "at_utc": now, "ok": None, "http_code": None, "error_code": None,
        "kind": "correction", "error": None, "message_ids": [],
        "status": entry.get("status"), "note": note,
        "corrected_artifact": corrected_artifact})
    entry.setdefault("corrections", []).append(correction)
    entry["updated_at_utc"] = now
    _save_ledger(path, ledger)
    return correction


def _written_reason(entry):
    if entry.get("note") or entry.get("error"):
        return entry.get("note") or entry.get("error")
    for attempt in reversed(entry.get("attempts", []) or []):
        if attempt.get("note") or attempt.get("error"):
            return attempt.get("note") or attempt.get("error")
    return None


def ledger_integrity_check(ledger_or_path, init=False):
    """Close-out ledger-integrity check (E2). Read-only.

    Fails (``ok`` False) when any AMBIGUOUS or NOT_SENT entry lacks a
    written reason, or an entry's artifact label contradicts its
    recorded source file. Every AMBIGUOUS entry is also listed under
    ``escalations`` with its resolution path (read-back, never resend)
    whether or not it has a reason -- an ambiguous send must stay
    visible at close-out until resolved. Historical duplicate notices
    (pre-dedup) are counted as a warning, never rewritten.
    """
    ledger = (load_ledger(ledger_or_path, init=init)
              if isinstance(ledger_or_path, (str, os.PathLike))
              else ledger_or_path)
    problems, escalations = [], []
    counts = {}
    for key in sorted(ledger.get("entries", {})):
        entry = ledger["entries"][key]
        status = entry.get("status")
        counts[status] = counts.get(status, 0) + 1
        if status in (AMBIGUOUS, NOT_SENT) and not _written_reason(entry):
            problems.append(
                "%s is %s without a written reason" % (key, status))
        if status == AMBIGUOUS:
            escalations.append({
                "key": key,
                "reason": _written_reason(entry),
                "escalated": bool(entry.get("escalations")),
                "resolution": "operator read-back only; never resend"})
        source = entry.get("source_file")
        if source and entry.get("artifact") != os.path.basename(source):
            problems.append(
                "%s artifact %r contradicts source file %r"
                % (key, entry.get("artifact"), source))
    notices = ledger.get("notices", []) or []
    seen, dupes = set(), 0
    for notice in notices:
        bid = _existing_notice_business_id(notice)
        if bid in seen:
            dupes += 1
        seen.add(bid)
    return {"ok": not problems, "problems": problems,
            "escalations": escalations, "entry_counts": counts,
            "notices": len(notices), "unique_notices": len(seen),
            "duplicate_notices": dupes}


ATTEMPTED_STATUSES = ("AMBIGUOUS", "FAILED_TERMINAL", "INTENDED",
                      "NOT_SENT")
_PRESENTATION_RE = re.compile(r"\[presentation_id: ([^\]]+)\]")


def presentation_id_of(evidence):
    match = _PRESENTATION_RE.search(str(evidence or ""))
    return match.group(1).strip() if match else None


# B28 (18 Dec 2026) record consistency: structured clock and hash
# fields beside the free-text note, so a receipt cannot disagree
# with itself. WAT is UTC+1 year round (Africa/Lagos, no DST).
_WAT = timezone(timedelta(hours=1))
_EVIDENCE_SHA_RE = re.compile(r"artifact sha256:([0-9a-fA-F]{64})")
_PRESENTED_RE = re.compile(
    r"presented[^0-9]*(\d{1,2}):(\d{2})\s*WAT", re.IGNORECASE)


def _wat_iso(utc_iso):
    parsed = _parse_time(utc_iso)
    return parsed.astimezone(_WAT).isoformat() if parsed else None


def evidence_sha256_of(evidence):
    match = _EVIDENCE_SHA_RE.search(str(evidence or ""))
    return match.group(1) if match else None


def presented_at_wat_of(run_date, evidence):
    """Structured presentation time from a main-chat note, or None.

    The note names a WAT clock time; the entry stamps are UTC.
    Reading one against the other looks like a clock conflict, so
    the record carries both clocks explicitly (B28)."""
    match = _PRESENTED_RE.search(str(evidence or ""))
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        raise ValueError(
            "presentation time %02d:%02d WAT in evidence is not a "
            "clock time; refusing to record" % (hour, minute))
    return "%sT%02d:%02d:00+01:00" % (run_date, hour, minute)


def _atomic_write_json(path, doc):
    tmp = path + ".tmp-%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _mark_whatsapp_job_registered(source_file, artifact, recorded_wat):
    """B28: a WhatsApp self-record proves its job was registered
    and fired, so the specs file must not keep saying registered
    false. Marks only the matching job; the top-level flag is true
    only when every job is registered. Best effort: a missing or
    unreadable specs file never blocks the ledger receipt."""
    if not source_file:
        return False
    specs_path = os.path.join(os.path.dirname(
        os.path.abspath(source_file)), "whatsapp_job_specs.json")
    try:
        with open(specs_path, encoding="utf-8") as f:
            doc = json.load(f)
        jobs = doc.get("jobs") or []
        hit = False
        for job in jobs:
            if (job.get("ledger") or {}).get("artifact") == artifact:
                job["registered"] = True
                job["recorded_at_wat"] = recorded_wat
                hit = True
        if not hit:
            return False
        doc["registered"] = bool(jobs) and all(
            job.get("registered") for job in jobs)
        _atomic_write_json(specs_path, doc)
        return True
    except (OSError, ValueError, AttributeError):
        return False


def redact_feeling_lucky_code(text, run_dir=None):
    """Scrub the Feeling Lucky booking code from evidence text.

    The code belongs only in feeling_lucky_code.json and the
    WhatsApp message file. Reconciliation, checklist, stage and
    ledger evidence carry hashes, never the plaintext (19 Dec
    2026 QA/security finding). Reads the code from the run
    folder so the exact value is removed; no-op when absent."""
    if not text or not run_dir:
        return text
    try:
        with open(os.path.join(run_dir, "feeling_lucky_code.json"),
                  encoding="utf-8") as f:
            code = (json.load(f) or {}).get("code")
    except (OSError, ValueError, AttributeError):
        return text
    if code and str(code) in str(text):
        return str(text).replace(str(code), "[REDACTED]")
    return text


def _close_checklist_items(run_dir, updates):
    """Close checklist items and recompute the summary in the
    same atomic write (19 Dec 2026).

    ``updates`` maps item id to evidence. Only non-PASS items
    move. The summary counts and, when present, the final_gate
    record are recomputed from the items in that same write, so
    the checklist face can never show PENDING 0 beside a stale
    summary, or PASS items beside a blocked gate. A missing or
    unreadable checklist never blocks the ledger receipt.
    Returns the item ids closed."""
    if not run_dir or not updates:
        return []
    path = os.path.join(run_dir, "checklist.json")
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        items = doc.get("items") or []
        closed = []
        for item in items:
            evidence = redact_feeling_lucky_code(
                updates.get(item.get("id")), run_dir)
            if evidence and item.get("status") != "PASS":
                item["status"] = "PASS"
                item["evidence"] = evidence
                closed.append(item["id"])
        if not closed:
            return []
        doc["summary"] = {
            status: sum(1 for item in items
                        if item.get("status") == status)
            for status in ("PASS", "FAIL", "WARN", "N/A", "PENDING")}
        gate = doc.get("final_gate")
        if isinstance(gate, dict):
            nonblocking = [item["id"] for item in items
                           if item.get("status") == "FAIL"
                           and not item.get("blocking")]
            blocking_bad = any(
                item.get("blocking")
                and item.get("status") in ("FAIL", "PENDING")
                for item in items)
            ship_reason = (gate.get("ship_with_fail_reason")
                           or "").strip()
            gate["blocked"] = bool(
                blocking_bad or (
                    [i for i in nonblocking if i != "rep-fixtures"]
                    and not ship_reason))
            gate["nonblocking_fails"] = nonblocking
        _atomic_write_json(path, doc)
        return closed
    except (OSError, ValueError, AttributeError):
        return []


def _close_rep_deliver(run_dir, presentation_id):
    """B28: the main presentation receipt closes rep-deliver."""
    return bool(_close_checklist_items(run_dir, {
        "rep-deliver": (
            "main presentation recorded in delivery ledger "
            "[presentation_id: %s]" % presentation_id)}))


def _sent_families(ledger, run_date):
    """{channel_kind: {label: {family}}} SENT for a date, plus
    main presentation groups {(label, presentation_id): {family}}.
    One named surface must carry every family; split labels never
    union into a complete channel."""
    sent, presentations = {}, {}
    for key, entry in (ledger.get("entries") or {}).items():
        identity = _entry_identity(key, entry)
        if identity is None or identity[0] != run_date \
                or entry.get("status") != SENT:
            continue
        family = artifact_family(identity[1])
        if family is None:
            continue
        label = _canonical_label(identity[2] or "")
        kind = channel_kind(label)
        sent.setdefault(kind, {}).setdefault(label, set()).add(family)
        if kind == "main":
            pid = presentation_id_of(entry.get("evidence"))
            if pid:
                presentations.setdefault((label, pid), set()).add(
                    family)
    return sent, presentations


def _post_delivery_reconcile(path, run_date, run_dir,
                             presentation_id=None):
    """Post-delivery bookkeeping, called from every record path.

    When the ledger proves it, close wa-deliver (WhatsApp board
    and all-fixtures SENT) and rep-deliver (main codes, report
    and all-fixtures SENT in one presentation) with the summary
    recomputed in the same write, and reconcile the deliver
    stage append-only when Telegram and WhatsApp are both SENT.
    Idempotent: a deduplicated re-record closes and appends
    nothing twice. Best effort: bookkeeping never undoes or
    blocks a recorded delivery."""
    if not run_dir or not run_date:
        return
    try:
        ledger = load_ledger(path)
    except LedgerError:
        return
    sent, presentations = _sent_families(ledger, run_date)
    updates = {}
    if any({"board", "all_fixtures"}.issubset(fams)
           for fams in sent.get("whatsapp", {}).values()):
        updates["wa-deliver"] = (
            "WhatsApp board and all-fixtures SENT in delivery "
            "ledger for %s" % run_date)
    main_complete = any(
        set(EXPECTED_FAMILIES).issubset(group)
        for group in presentations.values())
    if main_complete:
        pid = presentation_id or next(
            pid for (_label, pid), group in presentations.items()
            if set(EXPECTED_FAMILIES).issubset(group))
        updates["rep-deliver"] = (
            "main presentation recorded in delivery ledger "
            "[presentation_id: %s]" % pid)
    if updates:
        _close_checklist_items(run_dir, updates)
    try:
        import importlib.util
        health_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "pipeline_health.py")
        spec = importlib.util.spec_from_file_location(
            "_goat_pipeline_health", health_path)
        health = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(health)
        health.reconcile_deliver_stage(run_dir, ledger_path=path,
                                       date=run_date)
    except Exception:  # noqa: BLE001 - best effort bookkeeping
        pass


@_locked_ledger
def record_channel_delivery(path, run_date, channel, artifact, evidence,
                            source_file=None, content=None, init=False,
                            run_dir=None, generation=None):
    """Record a WhatsApp/main-chat delivery from evidence (F-320).

    These channels have no Bot-API message_id; SENT requires a written
    evidence string (cron run id verified succeeded, message id, or
    read-back note) -- never a bare claim, never a resend. Append-only:
    re-recording identical evidence is a deduplicated no-op returning
    the existing key; new evidence (corrected board) creates a new
    attempt-N entry, history untouched. ``channel`` is prefixed, e.g.
    ``whatsapp:<chat_id>`` / ``main:<chat_id>``.

    Dedupe also requires a content-hash match when a source file (or
    content proof) is supplied (14 Dec 2026): the revised WhatsApp
    jobs reused the morning job ids, so their evidence string was
    identical to the morning entry while the artifact bytes had
    changed, and evidence-only dedupe swallowed the revised delivery.
    Same evidence + different hash is a new attempt; same evidence +
    same hash deduplicates. A supplied hash against a hash-less
    latest entry cannot prove identical content, so it also records
    a new attempt.
    """
    if not evidence or not str(evidence).strip():
        raise ValueError("record_channel_delivery requires evidence")
    evidence = redact_feeling_lucky_code(
        evidence,
        run_dir or (os.path.dirname(os.path.abspath(source_file))
                    if source_file else None))
    _validate_key_fields(run_date, artifact, channel)
    _validate_channel_label(channel)
    if channel_kind(channel) == "telegram" and not re.match(
            r"(?i)^telegram[\s:/_.-]", str(channel).strip()):
        raise ValueError(
            "channel must be prefixed whatsapp:/main:/telegram:/"
            "dashboard:")
    if source_file is not None and content is None:
        content = proof_for_file(source_file)
    # B28: the evidence note may carry the artifact hash from job
    # creation. If the file changed since (18 Dec: report
    # regenerated after the WhatsApp spec was written), that hash
    # is stale and the receipt would disagree with itself. Refuse
    # before writing; the caller re-records with fresh evidence.
    evidence_sha = evidence_sha256_of(evidence)
    content_sha = content.get("content_sha256") if content else None
    if evidence_sha and content_sha and evidence_sha != content_sha:
        raise ValueError(
            "stale evidence hash for %s %s: note says artifact "
            "sha256:%s but the file sent hashes to %s; refusing to "
            "record an inconsistent receipt, re-record with fresh "
            "evidence" % (channel, artifact, evidence_sha, content_sha))
    presented_wat = presented_at_wat_of(run_date, evidence)
    if presented_wat:
        presented = _parse_time(presented_wat)
        if presented > datetime.now(timezone.utc) + timedelta(
                minutes=2):
            raise ValueError(
                "presentation time %s is in the future at recording "
                "time; clock conflict, refusing to record"
                % presented_wat)
    content = _normalise_content(content, source_file=source_file)
    _require_bound_claim(artifact, content, channel=channel)
    generation = _generation_of(generation, content)
    ledger = load_ledger(path, init=init)
    new_hash = content.get("content_sha256") if content else None
    page_key, page_entry = _payload_claim_entry(
        ledger, run_date, artifact, channel, new_hash,
        generation=generation,
        statuses=(SENT, INTENDED, AMBIGUOUS, FAILED_TERMINAL)
        if _is_withheld_artifact(artifact)
        else (SENT, INTENDED, AMBIGUOUS),
        require_artifact=_is_withheld_artifact(artifact),
        prefer_label=channel,
        source_sha256=(content or {}).get("source_sha256"))
    if page_entry is not None and page_entry.get("status") in (
            INTENDED, AMBIGUOUS):
        raise UnresolvedAttemptError(
            "payload claim %s already %s for %s channel kind (%s); "
            "refusing to record the same payload under another chat "
            "label" % (make_claim_key(run_date, generation, channel,
                                      new_hash),
                       page_entry.get("status"), channel_kind(channel),
                       page_key))
    # A distinct main presentation, or a distinct dashboard
    # surface, records its own receipt: deduplicating it to a
    # partial earlier surface would leave both surfaces partial.
    # Send-intent claims are unchanged.
    distinct_surface = False
    if page_entry is not None and page_entry.get("status") == SENT:
        kind = channel_kind(channel)
        if kind == "dashboard":
            page_label = page_entry.get("channel") \
                or page_entry.get("chat_id")
            if not page_label:
                try:
                    _d, _a, page_label, _n = parse_key(page_key)
                except (ValueError, TypeError):
                    page_label = None
            distinct_surface = (
                _canonical_label(page_label)
                != _canonical_label(channel))
        elif kind == "main":
            new_pid0 = presentation_id_of(evidence)
            old_pid0 = presentation_id_of(page_entry.get("evidence"))
            distinct_surface = bool(
                new_pid0 and old_pid0 and new_pid0 != old_pid0)
    if page_entry is not None and page_entry.get("status") == SENT \
            and not distinct_surface:
        if channel_kind(channel) == "whatsapp":
            _mark_whatsapp_job_registered(
                source_file, artifact, _wat_iso(_now_iso()))
        _post_delivery_reconcile(
            path, run_date,
            run_dir or (os.path.dirname(os.path.abspath(source_file))
                        if source_file else None))
        return {"key": page_key, "status": SENT,
                "deduplicated": True}
    _k, latest = _latest_entry(ledger, run_date, artifact, channel)
    new_pid = presentation_id_of(evidence)
    old_pid = presentation_id_of(latest.get("evidence")) if latest else None
    distinct_presentation = bool(
        channel_kind(channel) == "main" and new_pid and old_pid
        and new_pid != old_pid)
    if latest is not None and latest.get("status") == SENT \
            and not distinct_presentation and (
            # Same content already SENT: a retry with reworded
            # evidence is still the same delivery (F-362), unless it
            # carries a different presentation_id (a distinct
            # presentation is recorded, never silently discarded).
            (new_hash is not None
             and new_hash == latest.get("content_sha256"))
            or (latest.get("evidence") == evidence
                and (new_hash is None
                     or new_hash == latest.get("content_sha256")))):
        if channel_kind(channel) == "whatsapp":
            _mark_whatsapp_job_registered(
                source_file, artifact, _wat_iso(_now_iso()))
        _post_delivery_reconcile(
            path, run_date,
            run_dir or (os.path.dirname(os.path.abspath(source_file))
                        if source_file else None))
        return {"key": _k, "status": SENT, "deduplicated": True}
    attempt_number = _next_attempt(
        ledger, run_date, artifact, channel) if latest else 1
    key = make_key(run_date, artifact, channel, attempt=attempt_number)
    while key in ledger["entries"]:
        attempt_number += 1
        key = make_key(run_date, artifact, channel,
                       attempt=attempt_number)
    now = _now_iso()
    ledger["entries"][key] = {
        "run_date": run_date, "artifact": artifact,
        "chat_id": str(channel), "channel": str(channel),
        "channel_kind": channel_kind(channel), "status": SENT,
        "generation": generation,
        "claim_key": make_claim_key(run_date, generation, channel,
                                    new_hash),
        "message_id": None, "message_ids": [], "evidence": evidence,
        "evidence_sha256": evidence_sha,
        "recorded_at_wat": _wat_iso(now),
        **({"presented_at_wat": presented_wat} if presented_wat
           else {}),
        "created_at_utc": now, "updated_at_utc": now,
        "note": evidence, "attempt_number": attempt_number,
        "prior_key": _k,
        "source_file": (os.path.basename(source_file) if source_file
                        and os.path.basename(source_file) == artifact else None),
        "artifact_label_derived": False,
        "content_sha256": content.get("content_sha256") if content else None,
        "byte_length": content.get("byte_length") if content else None,
        "codes": list(content.get("codes") or []) if content else [],
        "attempts": [{"at_utc": now, "ok": True, "http_code": None,
                      "error_code": None, "kind": "channel-delivery",
                      "error": None, "message_ids": [], "status": SENT,
                      "note": evidence,
                      **({"content": content} if content else {})}],
    }
    _save_ledger(path, ledger)
    if channel_kind(channel) == "whatsapp":
        _mark_whatsapp_job_registered(
            source_file, artifact, _wat_iso(now))
    _post_delivery_reconcile(
        path, run_date,
        run_dir or (os.path.dirname(os.path.abspath(source_file))
                    if source_file else None))
    return {"key": key, "status": SENT, "deduplicated": False}


# --------------------------------------- delivery completeness (F-317) ---
# Expected artifact families per channel for a delivered board. Names
# in the ledger vary by sender vintage (codes_text_regen,
# report_regen_v2.html, "GOAT AI Punter Report - ... .html",
# all_fixtures_replacement), so completeness is judged on the family,
# never the exact label.
EXPECTED_FAMILIES = ("codes", "report", "all_fixtures")
# F-320: channel-aware expectations. WhatsApp board job carries codes
# text + report attachment in ONE message, so its family is "board";
# Feeling Lucky is WhatsApp-only. Main chat gets codes/report/fixtures.
CHANNEL_EXPECTED_FAMILIES = {
    "dashboard": EXPECTED_FAMILIES,
    "telegram": EXPECTED_FAMILIES,
    "whatsapp": ("board", "all_fixtures", "feeling_lucky"),
    "main": EXPECTED_FAMILIES,
}


def channel_kind(channel):
    """Channel kind from a ledger channel id. Prefixed ids name
    their kind, with separator and spacing variants canonicalised
    so a label spelling cannot change kind. Bare ids are legacy
    Telegram chat ids, apart from bare kind names."""
    name = _fold_identity(channel).strip().lower()
    compact = re.sub(r"[^a-z]", "", name)
    found = [(compact.find(kind), kind)
             for kind in ("dashboard", "whatsapp", "telegram",
                          "main")
             if compact.find(kind) >= 0]
    if found:
        return min(found)[1]
    return "telegram"

def expected_families(channel):
    return CHANNEL_EXPECTED_FAMILIES[channel_kind(channel)]


def artifact_family(artifact):
    """Canonical delivery family for a ledger artifact label, or None
    for sends outside the board set (corrections, late-added, agent
    replies, withheld notices)."""
    name = _canonical_artifact(artifact)
    joined = name.replace("_", "")
    if "feelinglucky" in joined:
        return "feeling_lucky"
    if "whatsappboard" in joined or joined.startswith("board"):
        return "board"
    if "codes" in joined or (name.startswith("main_chat_")
                              and name.endswith("_delivery_txt")):
        return "codes"
    if "allfixtures" in joined:
        return "all_fixtures"
    if "punterreport" in joined or "report" in joined:
        return "report"
    return None


def _entry_time(entry):
    for key in ("updated_at_utc", "created_at_utc"):
        val = entry.get(key)
        if val:
            return str(val)
    return None


def _parse_time(value):
    """Aware datetime for an ISO stamp, or None. String compare
    misorders offsets (04:30-01:00 is later than 05:00+00:00), so
    freshness and latest-SENT ordering parse, never compare text.
    A naive stamp reads as UTC, matching the *_utc field names."""
    if not value:
        return None
    try:
        from datetime import datetime, timezone
        parsed = datetime.fromisoformat(
            str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def delivery_completeness(ledger_or_path, run_date,
                          board_generated_at=None,
                          expected_channel_kinds=None,
                          expected_fingerprints=None, init=False):
    """Same-day completeness verdict for one run date. Read-only.

    Per channel (chat_id in the entry key): if any board family was
    SENT, every expected family must be SENT -- a family with no
    entry at all (never attempted, the 8 Dec codes case), or only
    INTENDED / AMBIGUOUS / NOT_SENT / FAILED_TERMINAL entries, is
    named in ``missing`` with its latest status. SUPERSEDED entries
    never satisfy a family on their own; the superseding SENT does.
    A channel whose only send is a withheld notice is complete.
    A date with no sends at all is ``ok`` here -- absence of the
    whole board is the pipeline dead-man's switch, not this guard.

    F-333 board-time freshness: when ``board_generated_at`` (ISO UTC)
    is given, only SENT entries recorded at/after it satisfy a
    family, and every channel that has any board-family entry that
    day (even a stale one from a superseded board) must show fresh
    sends. ``expected_channel_kinds`` (e.g. telegram/whatsapp/main)
    makes a wholly absent channel a named gap instead of vacuous
    ok — the 11 Dec fresh board passed completeness on second-board
    WhatsApp/main entries.

    Slice 7 (15 Dec 2026) delivery truth: a withheld notice only
    covers when it is itself fresh for this board, and when
    ``expected_fingerprints`` names the current artefact hash for a
    family (keyed by family, or by (channel_kind, family)), a SENT
    entry satisfies that family only with a matching
    ``content_sha256``. A hashless or mismatched SENT is named
    FINGERPRINT_MISSING / FINGERPRINT_MISMATCH, never vacuous ok.

    Slice G (16 Dec 2026): a supplied fingerprint map binds every
    family. A family absent from the map, or present with no hash
    (the current artefact file is missing), is FINGERPRINT_MISSING,
    never a pass for an older SENT. The latest fresh SENT per
    family decides: an older matching SENT cannot hide a newer
    mismatched re-send, and a newer matching re-send clears an
    older mismatch. Ordering parses timestamps (offsets included)
    and breaks ties by attempt. A withheld notice never hides a
    fingerprint mismatch. A value may name several acceptable
    hashes, but callers must name one canonical candidate: the
    file that would be sent now, never every stale copy present.
    """
    ledger = (load_ledger(ledger_or_path, init=init)
              if isinstance(ledger_or_path, (str, os.PathLike))
              else ledger_or_path)
    channels = {}
    for key in sorted(ledger.get("entries", {})):
        entry = ledger["entries"][key]
        identity = _entry_identity(key, entry)
        if identity is None or identity[0] != run_date:
            continue
        _date, _artifact, key_chat, attempt = identity
        # Key and present fields must agree: neither a crafted key
        # nor crafted fields may union distinct surfaces.
        chat_id = str(key_chat or "unknown")
        chat_id = _canonical_label(chat_id)
        chan = channels.setdefault(chat_id, {"sent": set(),
                                             "statuses": {},
                                             "stale_sent": set(),
                                             "presentations": {},
                                             "fingerprint_bad": {},
                                             "latest_sent": {},
                                             "withheld_sent": False})
        family = artifact_family(_artifact)
        if _is_withheld_artifact(_artifact) \
                and entry.get("status") == SENT:
            when = _parse_time(_entry_time(entry))
            board_at = _parse_time(board_generated_at)
            if not board_generated_at or (
                    when and board_at and when >= board_at):
                chan["withheld_sent"] = True
        if family is None:
            continue
        chan["statuses"].setdefault(family, []).append(
            entry.get("status"))
        if entry.get("status") == SENT:
            when = _parse_time(_entry_time(entry))
            fresh = True
            if board_generated_at:
                board_at = _parse_time(board_generated_at)
                fresh = bool(when and board_at and when >= board_at)
            if fresh:
                chan["sent"].add(family)
                # Latest by absolute time, attempt breaks ties: a
                # same-second re-send is the newer truth.
                from datetime import datetime, timezone
                rank = (when or datetime.min.replace(
                    tzinfo=timezone.utc), attempt)
                prior = chan["latest_sent"].get(family)
                if prior is None or rank >= prior[0]:
                    chan["latest_sent"][family] = (
                        rank, entry.get("content_sha256"))
                pid = presentation_id_of(entry.get("evidence"))
                if pid:
                    chan["presentations"].setdefault(pid, set()).add(family)
            else:
                chan["stale_sent"].add(family)
    if expected_fingerprints is not None:
        for chat_id, chan in channels.items():
            for family, (_when, got) in chan["latest_sent"].items():
                kind_key = (channel_kind(chat_id), family)
                if kind_key in expected_fingerprints:
                    want = expected_fingerprints[kind_key]
                elif family in expected_fingerprints:
                    want = expected_fingerprints[family]
                else:
                    want = None
                wants = ({want} if isinstance(want, str)
                         else set(want or ()))
                if got and got in wants:
                    continue
                chan["fingerprint_bad"][family] = (
                    "FINGERPRINT_MISSING" if not got or not wants
                    else "FINGERPRINT_MISMATCH")
                chan["sent"].discard(family)
                for group in chan["presentations"].values():
                    group.discard(family)
    missing, detail, satisfied_by_label = [], {}, {}
    for chat_id in sorted(channels):
        chan = channels[chat_id]
        detail[chat_id] = {
            "sent": sorted(chan["sent"]),
            "stale_sent": sorted(chan["stale_sent"]),
            "withheld_sent": chan["withheld_sent"],
            "fingerprint_bad": dict(chan["fingerprint_bad"]),
            "statuses": {f: sorted(set(v))
                         for f, v in sorted(chan["statuses"].items())},
        }
        # With freshness, a channel with only stale sends is partial
        # for THIS board, not complete. Without it, withheld-only or
        # nothing-sent stays non-partial as before.
        if not chan["sent"] and not chan["fingerprint_bad"] and not (
                board_generated_at and chan["statuses"]):
            continue
        if chan["withheld_sent"] and not chan["sent"] \
                and not chan["fingerprint_bad"] \
                and not board_generated_at:
            continue
        satisfied = set(chan["sent"])
        if channel_kind(chat_id) == "main":
            # Peter, 15 Dec 2026: main delivery counts only when
            # codes, report and all-fixtures are all shown in ONE
            # presentation. Families satisfy only as the largest
            # single-presentation group; separate partial
            # presentations never add up to complete.
            groups = sorted(chan["presentations"].values(),
                            key=lambda g: (len(g), sorted(g)))
            satisfied = set(groups[-1]) if groups else set()
        satisfied_by_label[chat_id] = satisfied
        for family in expected_families(chat_id):
            seen_all = sorted(set(chan["statuses"].get(family, [])))
            unresolved = [x for x in (INTENDED, AMBIGUOUS)
                          if x in seen_all]
            if family in satisfied and unresolved:
                missing.append({
                    "channel": chat_id, "family": family,
                    "status": unresolved[0],
                    "statuses_seen": seen_all})
            if family not in satisfied:
                seen = sorted(set(chan["statuses"].get(family, [])))
                attempted = [x for x in ATTEMPTED_STATUSES if x in seen]
                if family in chan["fingerprint_bad"]:
                    status = chan["fingerprint_bad"][family]
                elif attempted:
                    # Attempted-but-unresolved always wins over a
                    # stale SENT: it must alert, never read scheduled.
                    status = attempted[0]
                elif family in chan["sent"]:
                    status = "PARTIAL_PRESENTATION"
                elif family in chan["stale_sent"]:
                    status = "STALE_BEFORE_BOARD"
                else:
                    status = seen[-1] if seen else "NEVER_ATTEMPTED"
                missing.append({
                    "channel": chat_id, "family": family,
                    "status": status,
                    "statuses_seen": seen})
    # One whole dashboard or main surface satisfies its kind. A
    # partial extra label of that kind is detail, not a missing
    # board family. Telegram and WhatsApp gaps stay per label.
    whole_kinds = {
        channel_kind(label) for label, satisfied
        in satisfied_by_label.items()
        if channel_kind(label) in ("dashboard", "main")
        and set(expected_families(label)).issubset(satisfied)}
    missing = [m for m in missing
               if channel_kind(m["channel"]) not in whole_kinds
               or m["status"] in ATTEMPTED_STATUSES
               or m["status"].startswith("FINGERPRINT_")]
    for kind in expected_channel_kinds or ():
        if kind not in CHANNEL_EXPECTED_FAMILIES:
            raise ValueError("unknown expected channel kind %r" % (kind,))
        # Slice A (15 Dec 2026): presence in the ledger is not
        # coverage. A channel with only non-board, superseded or
        # otherwise unsent entries and nothing SENT read ok
        # (vacuous ok). An expected kind is covered only when a
        # channel of that kind has a SENT board family or a SENT
        # withheld notice; partial SENT is named per channel above.
        kind_channels = [c for c in channels
                         if channel_kind(c) == kind]
        covered = any(channels[c]["sent"]
                      or channels[c]["fingerprint_bad"]
                      or channels[c]["withheld_sent"]
                      for c in kind_channels)
        if not covered:
            for family in CHANNEL_EXPECTED_FAMILIES[kind]:
                seen = sorted({
                    status
                    for c in kind_channels
                    for status in channels[c]["statuses"].get(
                        family, [])})
                missing.append({
                    "channel": kind_channels[0] if kind_channels
                    else kind,
                    "family": family,
                    "status": seen[-1] if seen
                    else "NEVER_ATTEMPTED",
                    "statuses_seen": seen})
    return {"ok": not missing, "run_date": run_date,
            "board_generated_at": board_generated_at,
            "expected_families": list(EXPECTED_FAMILIES),
            "channel_expected_families": {
                k: list(v) for k, v in CHANNEL_EXPECTED_FAMILIES.items()},
            "channels": detail, "missing": missing}


# ---------------------------------------------------------------- 429 ---

def retry_delay_429(retry_after):
    """Seconds to wait on a 429: honour retry_after, capped at 120 s."""
    if retry_after is None:
        retry_after = 5
    try:
        wait = int(retry_after)
    except (TypeError, ValueError):
        wait = 5
    return max(0, min(wait, MAX_RETRY_WAIT))


def should_retry_429(attempt_index):
    """One retry only: attempt 0 may retry, attempt 1 must not."""
    return attempt_index == 0


# ------------------------------------------- caption / text fitting ---

def extract_codes(text):
    """Share codes in first-appearance order (6-char [A-Z0-9] tokens)."""
    seen, codes = set(), []
    for token in _CODE_RE.findall(text):
        if token not in seen:
            seen.add(token)
            codes.append(token)
    return codes


def fit_caption(text, limit=MAX_CAPTION):
    """Fit text into a caption of at most ``limit`` UTF-16 units.

    Returns the text unchanged if it fits. Otherwise drops trailing
    lines that contain NO share code, one at a time, and appends a
    truncation note -- but only while every code survives. If a
    code-bearing line would have to be dropped, raises FittingError
    listing the codes that would be lost. Never silently truncates.
    """
    if utf16_len(text) <= limit:
        return text
    codes_before = set(extract_codes(text))
    lines = text.splitlines()
    note = "\n[…truncated: full text is in the attached report]"
    # Drop trailing code-free lines until it fits (or we run out).
    while lines:
        candidate = "\n".join(lines) + note
        if utf16_len(candidate) <= limit:
            if set(extract_codes(candidate)) == codes_before:
                return candidate
            break  # codes lost even though it fits -- refuse
        if extract_codes(lines[-1]):
            break  # the next line to drop carries a code -- refuse
        lines.pop()
    # Refusing: name every code a truncation-to-fit would have dropped.
    # Simulate dropping trailing lines until it fits, collecting the
    # codes on the dropped lines.
    sim_lines = text.splitlines()
    lost = []
    while sim_lines and utf16_len("\n".join(sim_lines) + note) > limit:
        lost.extend(extract_codes(sim_lines[-1]))
        sim_lines.pop()
    lost = sorted(set(lost)) or sorted(codes_before)
    raise FittingError(
        "caption is %d UTF-16 units (limit %d) and cannot be shortened "
        "without dropping share codes: %s. Do not send it as a caption; "
        "send the text as a sendMessage companion instead."
        % (utf16_len(text), limit, ", ".join(lost) if lost else "n/a"))


def split_text_safe(text, limit=MAX_TEXT):
    """Split text into sendMessage chunks of at most ``limit`` UTF-16
    units, on line boundaries where possible (same shape as
    send_telegram.split_text).

    Verifies afterwards that the union of codes across chunks equals
    the codes in the original. A single line longer than the limit that
    contains a code is never hard-split (that would split the code
    itself): FittingError is raised instead. No chunk is empty.
    """
    codes_before = set(extract_codes(text))
    chunks, current, current_len = [], "", 0
    for line in text.splitlines():
        line_len = utf16_len(line)
        if line_len > limit:
            if extract_codes(line):
                raise FittingError(
                    "a single line of %d UTF-16 units (limit %d) contains "
                    "share code(s) %s and cannot be split without breaking "
                    "them; shorten the line first"
                    % (line_len, limit, ", ".join(extract_codes(line))))
            if current:
                chunks.append(current)
                current, current_len = "", 0
            # Hard-split a code-free over-long line on char boundaries,
            # never splitting a surrogate pair.
            piece, piece_len = "", 0
            for char in line:
                char_len = 2 if ord(char) > 0xFFFF else 1
                if piece and piece_len + char_len > limit:
                    chunks.append(piece)
                    piece, piece_len = "", 0
                piece += char
                piece_len += char_len
            if piece:
                chunks.append(piece)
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
    codes_after = set()
    for chunk in chunks:
        codes_after.update(extract_codes(chunk))
    if codes_after != codes_before:
        raise FittingError(
            "splitting would lose share codes: %s"
            % ", ".join(sorted(codes_before - codes_after)))
    return chunks


# -------------------------------------------------------------- CLI ---

def _cli_init(args):
    existed = os.path.exists(args.ledger)
    init_ledger(args.ledger)
    print("ledger %s %s" % (args.ledger,
                            "already exists, unchanged" if existed
                            else "initialised"))
    return 0


def _cli_list(args):
    ledger = load_ledger(args.ledger)
    entries = ledger["entries"]
    if not entries and not ledger.get("notices"):
        print("ledger %s is empty" % args.ledger)
        return 0
    for key in sorted(entries):
        entry = entries[key]
        print("%-45s %-15s message_id=%s attempts=%d attempt=%s updated=%s"
              % (key, entry.get("status"), entry.get("message_id"),
                 len(entry.get("attempts", [])),
                 entry.get("attempt_number", 1),
                 entry.get("updated_at_utc", "")))
    for notice in ledger.get("notices", []):
        print("NOTICE %-38s %-15s event=%s recorded=%s"
              % ("%s|%s|%s" % (notice.get("run_date"),
                               notice.get("artifact"),
                               notice.get("chat_id")),
                 notice.get("kind"), notice.get("event"),
                 notice.get("recorded_at_utc", "")))
    return 0


def _cli_notices(args):
    ledger = load_ledger(args.ledger)
    notices = ledger.get("notices", [])
    if not notices:
        print("no notices recorded in %s" % args.ledger)
        return 0
    for notice in notices:
        print("%s|%s|%s kind=%s event=%s recorded=%s%s"
              % (notice.get("run_date"), notice.get("artifact"),
                 notice.get("chat_id"), notice.get("kind"),
                 notice.get("event"), notice.get("recorded_at_utc", ""),
                 (" note=%s" % notice.get("note"))
                 if notice.get("note") else ""))
    return 0


def _cli_status(args):
    ledger = load_ledger(args.ledger)
    allowed, reason, status = check_before_send(
        ledger, args.run_date, args.artifact, args.chat_id)
    print("key: %s" % make_key(args.run_date, args.artifact, args.chat_id,
                               attempt=args.attempt))
    print("existing status: %s" % status)
    print("allowed to send: %s" % allowed)
    print("reason: %s" % reason)
    return 0 if allowed else 1


def _cli_integrity(args):
    report = ledger_integrity_check(args.ledger)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


def _cli_completeness(args):
    report = delivery_completeness(
        args.ledger, args.run_date,
        board_generated_at=getattr(args, "board_generated_at", None),
        expected_channel_kinds=(
            getattr(args, "expect_channel", None)
            or ["dashboard", "telegram", "whatsapp", "main"]))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 2


def _cli_record_delivery(args):
    # Slice 7: a WhatsApp/main board record without the sent file is
    # a hashless claim completeness cannot verify. Refuse it; the
    # caller records immediately after delivery with the file sent.
    kind = channel_kind(args.channel)
    family = artifact_family(args.artifact)
    if kind in ("dashboard", "whatsapp", "main") and family in (
            "board", "codes", "report", "all_fixtures",
            "feeling_lucky"):
        if not args.source_file or not os.path.isfile(
                args.source_file) or not os.path.getsize(
                args.source_file):
            raise ValueError(
                "--source-file <file sent> is REQUIRED for a "
                "%s %s board record; hashless channel board "
                "record refused" % (kind, args.artifact))
    out = record_channel_delivery(args.ledger, args.run_date, args.channel,
                                  args.artifact, args.evidence,
                                  source_file=args.source_file,
                                  init=getattr(args, "init", False),
                                  generation=getattr(args, "generation",
                                                     None))
    print(json.dumps(out, sort_keys=True))
    return 0


def _cli_record_main_presentation(args):
    # F-361/F-362: one command for the three main families, owned by
    # the parent/close-out agent AFTER the board is presented in
    # main chat. --run-dir binds each entry to the presented
    # artifact hash/size and makes retries deduplicate on content.
    out = record_main_chat_presentation(
        args.ledger, args.run_date, args.chat_id,
        evidence=args.evidence, run_dir=args.run_dir,
        message_ref=args.message_ref,
        init=getattr(args, "init", False))
    print(json.dumps(out, sort_keys=True))
    return 0


def _cli_escalate(args):
    key = make_key(args.run_date, args.artifact, args.chat_id,
                   attempt=args.attempt)
    escalate_ambiguous(args.ledger, key, args.note)
    print("escalated %s (still AMBIGUOUS; read-back only, never resend)"
          % key)
    return 0


def _cli_resolve(args):
    status = resolve_attempt(args.ledger,
                             make_key(args.run_date, args.artifact,
                                      args.chat_id, attempt=args.attempt),
                             args.verdict, message_id=args.message_id,
                             note=args.note)
    print("resolved to %s" % status)
    return 0


def _main_artifact_source(run_dir, run_date, artifact):
    """Presented file for a main family, or raise (fail loud)."""
    import glob as _glob
    family = artifact_family(artifact)
    candidates = {
        # Fresh/second package is the revised board actually
        # presented; it must never be shadowed by the stale
        # original package.
        "codes": ["main_chat_fresh_board_delivery.txt",
                  "main_chat_second_board_delivery.txt",
                  "main_chat_board_delivery.txt"],
        "report": ["report.html"],
        "all_fixtures": ["all_fixtures_%s.html" % run_date,
                         "all_fixtures_withheld_%s.txt" % run_date],
    }.get(family, [])
    for name in candidates:
        candidate = os.path.join(run_dir, name)
        if os.path.isfile(candidate):
            return candidate
    if family == "report":
        found = sorted(_glob.glob(os.path.join(
            run_dir, "*Punter Report*.html")))
        if found:
            return found[0]
    raise ValueError(
        "main presentation artifact %r not found in run dir %s; "
        "refusing to record without the presented file"
        % (artifact, run_dir))


@_locked_ledger
def record_main_chat_presentation(path, run_date, chat_id,
                                  artifacts=None, evidence=None,
                                  run_dir=None, message_ref=None,
                                  presentation_id=None, init=False,
                                  generation=None):
    """F-351/F-362: record main-chat entries AFTER presentation.

    One complete presentation only (Peter, 15 Dec 2026): codes,
    report and all-fixtures together, bound to the presented files
    in ``run_dir`` by hash/size. ``run_dir`` is required; a missing,
    empty or non-regular presented file fails loud before any entry
    is written. All three entries share one presentation_id
    (message_ref when known, else derived from the artifact hashes,
    so a retry deduplicates and a distinct presentation does not).
    Never call before presentation, never from package existence
    alone. Returns {artifact: result}."""
    _validate_key_fields(run_date, "", chat_id)
    artifacts = tuple(artifacts or ("codes_text", "report",
                                    "all_fixtures"))
    families = {artifact_family(a) for a in artifacts}
    if families != set(EXPECTED_FAMILIES) or len(artifacts) != 3:
        raise ValueError(
            "main presentation must record codes, report and "
            "all_fixtures together in one presentation; partial "
            "recording refused")
    if not evidence or not str(evidence).strip():
        raise ValueError("record_main_chat_presentation needs evidence")
    if not run_dir:
        raise ValueError(
            "record_main_chat_presentation needs run_dir so entries "
            "bind to presented artifact hashes; hashless recording "
            "refused")
    sources, proofs = {}, {}
    for artifact in artifacts:
        source = _main_artifact_source(run_dir, run_date, artifact)
        proof = proof_for_file(source)
        if not proof.get("byte_length"):
            raise ValueError(
                "presented artifact %r is empty; refusing to record"
                % source)
        sources[artifact], proofs[artifact] = source, proof
    if not presentation_id:
        if message_ref:
            presentation_id = str(message_ref)
        else:
            import hashlib
            digest = hashlib.sha256("|".join(
                proofs[a]["content_sha256"] for a in artifacts)
                .encode()).hexdigest()[:16]
            presentation_id = "%s:%s:%s" % (run_date, chat_id, digest)
    evidence = _PRESENTATION_RE.sub("", str(evidence)).strip()
    evidence = "%s [presentation_id: %s]" % (evidence, presentation_id)
    if message_ref:
        evidence = "%s [message_ref: %s]" % (evidence, message_ref)
    results = {artifact: record_channel_delivery(
        path, run_date, "main:%s" % chat_id, artifact, evidence,
        source_file=sources[artifact], content=proofs[artifact],
        init=init, run_dir=run_dir, generation=generation)
        for artifact in artifacts}
    _post_delivery_reconcile(path, run_date, run_dir,
                             presentation_id=presentation_id)
    return results

def main(argv):
    parser = argparse.ArgumentParser(
        description="Delivery ledger for GOAT AI Telegram sends "
                    "(ORACLE import item 1).")
    parser.add_argument("--ledger", default=DEFAULT_LEDGER_PATH,
                        help="ledger file (default: %(default)s)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser(
        "init", help="explicitly start a new ledger; a missing "
                     "ledger is otherwise refused, never read as "
                     "empty. Existing history is never overwritten")
    p.set_defaults(func=_cli_init)

    p = sub.add_parser("list", help="list all ledger entries")
    p.set_defaults(func=_cli_list)

    p = sub.add_parser("notices", help="list recorded WITHHELD notices "
                       "(kind 'notice'; never part of send dedupe)")
    p.set_defaults(func=_cli_notices)

    p = sub.add_parser("status", help="pre-send dedupe check for one key")
    p.add_argument("--run-date", required=True)
    p.add_argument("--artifact", required=True,
                   choices=[ARTIFACT_REPORT, ARTIFACT_CODES_TEXT])
    p.add_argument("--chat-id", required=True)
    p.add_argument("--attempt", type=int, default=1,
                   help="attempt number of the entry to address "
                        "(default 1, the base key)")
    p.set_defaults(func=_cli_status)

    p = sub.add_parser("resolve", help="operator resolution after a "
                       "read-back verify (never automatic)")
    p.add_argument("--run-date", required=True)
    p.add_argument("--artifact", required=True)
    p.add_argument("--chat-id", required=True)
    p.add_argument("--attempt", type=int, default=1,
                   help="attempt number of the entry to resolve "
                        "(default 1, the base key)")
    p.add_argument("--verdict", required=True,
                   choices=["delivered", "not-sent"])
    p.add_argument("--message-id", type=int, default=None)
    p.add_argument("--note", default=None)
    p.set_defaults(func=_cli_resolve)

    p = sub.add_parser("integrity", help="close-out ledger-integrity "
                       "check (no AMBIGUOUS/NOT_SENT without a written "
                       "reason; AMBIGUOUS entries listed as escalations)")
    p.set_defaults(func=_cli_integrity)

    p = sub.add_parser("completeness", help="same-day delivery "
                       "completeness guard (F-317): every expected "
                       "artifact family SENT per channel once any "
                       "board artifact went out; exit 2 naming gaps")
    p.add_argument("--run-date", required=True)
    p.add_argument("--board-generated-at", default=None,
                   help="ISO UTC board generation time; only sends "
                        "recorded at/after it satisfy (F-333)")
    p.add_argument("--expect-channel", action="append", default=None,
                   choices=["dashboard", "telegram", "whatsapp", "main"],
                   help="channel kind that must appear; repeatable")
    p.set_defaults(func=_cli_completeness)

    p = sub.add_parser("record-delivery", help="record a WhatsApp/"
                       "main-chat delivery from evidence (F-320); "
                       "identical evidence deduplicates, never resends")
    p.add_argument("--run-date", required=True)
    p.add_argument("--channel", required=True,
                   help="dashboard:<surface>, whatsapp:<chat_id> or main:<chat_id>")
    p.add_argument("--artifact", required=True,
                   help="whatsapp_board / all_fixtures / feeling_lucky / "
                        "codes_text / report.html / codes_text_early / "
                        "midday_update / all_fixtures_midday")
    p.add_argument("--evidence", required=True,
                   help="cron run id verified succeeded / message id / "
                        "read-back note")
    p.add_argument("--source-file", default=None)
    p.add_argument("--generation", default=None,
                   help="board generation bound into the claim key")
    p.add_argument("--init", action="store_true",
                   help="explicitly start a new ledger if missing")
    p.set_defaults(func=_cli_record_delivery)

    p = sub.add_parser("record-main-presentation",
                       help="record main-chat codes/report/all-fixtures "
                            "SENT after presentation, one command "
                            "(F-361); evidence required, never resends")
    p.add_argument("--run-date", required=True)
    p.add_argument("--chat-id", required=True)
    p.add_argument("--evidence", required=True,
                   help="presentation evidence / reconciled-at note")
    p.add_argument("--run-dir", required=True,
                   help="run folder: bind entries to presented "
                        "artifact hashes/sizes, fail loud if missing")
    p.add_argument("--message-ref", default=None,
                   help="main-chat message reference, when known")
    p.add_argument("--init", action="store_true",
                   help="explicitly start a new ledger if missing")
    p.set_defaults(func=_cli_record_main_presentation)

    p = sub.add_parser("escalate", help="append-only escalation of an "
                       "AMBIGUOUS entry (never a resend)")
    p.add_argument("--run-date", required=True)
    p.add_argument("--artifact", required=True)
    p.add_argument("--chat-id", required=True)
    p.add_argument("--attempt", type=int, default=1)
    p.add_argument("--note", required=True)
    p.set_defaults(func=_cli_escalate)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (LedgerError, KeyError, ValueError) as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
