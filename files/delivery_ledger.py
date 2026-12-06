#!/usr/bin/env python3
"""Delivery ledger for G.O.A.T. Telegram sends (ORACLE import item 1).

ORACLE's delivery failures, adapted to G.O.A.T. (review H2, MANDATORY):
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
with the delivery Peter already chose. In G.O.A.T.:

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
  * ``FAILED_TERMINAL`` -- 401 / 403. Never retried; the cause (bad token,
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

Ledger writes are atomic (write-temp + fsync + rename + dir fsync).
A corrupt ledger ABORTS (``CorruptLedgerError``) -- it is never treated
as empty, because an empty-looking ledger would allow a double-post.

Stdlib only. No network, no Telegram calls, no bets. The sender
(``send_telegram.py``) calls this module; this module never sends.
"""
import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone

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
FAILED_TERMINAL = "FAILED_TERMINAL"  # 401/403 -- never retried blind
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


def utf16_len(text):
    """Length in UTF-16 code units, the unit the Bot API counts."""
    return len(text.encode("utf-16-le")) // 2


def make_key(run_date, artifact, chat_id):
    """Dedupe key string for (run_date, artifact, chat_id)."""
    return "%s|%s|%s" % (run_date, artifact, chat_id)


def parse_key(key):
    """Split a dedupe key back into (run_date, artifact, chat_id)."""
    parts = key.split("|", 2)
    if len(parts) != 3:
        raise ValueError("malformed dedupe key: %r" % key)
    return tuple(parts)


def _empty_ledger():
    return {"version": LEDGER_VERSION, "entries": {}, "notices": []}


def load_ledger(path=DEFAULT_LEDGER_PATH):
    """Load the ledger. Missing file -> empty ledger.

    Raises CorruptLedgerError if the file exists but is not valid JSON
    or not the expected shape. Never returns an empty ledger for a
    corrupt file.
    """
    if not os.path.exists(path):
        return _empty_ledger()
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


def check_before_send(ledger, run_date, artifact, chat_id):
    """Pre-send dedupe check. Returns (allowed, reason, existing_status).

    allowed is False when the key is already SENT, or when a previous
    attempt is unresolved. NOT_SENT (operator-verified nothing went out)
    and a missing key are allowed.
    """
    key = make_key(run_date, artifact, chat_id)
    entry = ledger.get("entries", {}).get(key)
    if entry is None:
        return True, "no prior send for %s" % key, None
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


def record_intent(path, run_date, artifact, chat_id, note=None):
    """Record an intended send BEFORE sending. Returns the dedupe key.

    Raises AlreadyDeliveredError if the key is already SENT, and
    UnresolvedAttemptError if a previous attempt is unresolved. A
    NOT_SENT entry (verified nothing went out) may be re-intended.
    """
    ledger = load_ledger(path)
    allowed, reason, _ = check_before_send(ledger, run_date, artifact,
                                           chat_id)
    if not allowed:
        entry = ledger["entries"].get(
            make_key(run_date, artifact, chat_id), {})
        if entry.get("status") == SENT:
            raise AlreadyDeliveredError(reason)
        raise UnresolvedAttemptError(reason)
    key = make_key(run_date, artifact, chat_id)
    now = _now_iso()
    entry = ledger["entries"].get(key)
    attempts = entry.get("attempts", []) if entry else []
    ledger["entries"][key] = {
        "run_date": run_date,
        "artifact": artifact,
        "chat_id": str(chat_id),
        "status": INTENDED,
        "message_id": None,
        "message_ids": [],
        "created_at_utc": entry.get("created_at_utc", now) if entry else now,
        "updated_at_utc": now,
        "note": note,
        "attempts": attempts,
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
    401/403 are terminal. Everything else unknown is AMBIGUOUS.
    """
    if message_ids is not None:
        ids = list(message_ids)
        if ok is True and ids and all(mid is not None and mid != 0 for mid in ids):
            return SENT
    elif ok is True and message_id is not None and message_id != 0:
        return SENT
    code = error_code if error_code is not None else http_code
    if code in (401, 403):
        return FAILED_TERMINAL
    return AMBIGUOUS


def record_result(path, key, *, ok, message_id=None, http_code=None,
                  error_code=None, kind=None, error=None):
    """Record the outcome of a send attempt. Returns the new status.

    message_id may be a single id or a list (multi-chunk send-text).
    Appends to the entry's attempts list and updates its status.
    Raises CorruptLedgerError on a corrupt ledger, KeyError if the key
    has no INTENDED entry (record_result without record_intent is a bug).
    """
    ledger = load_ledger(path)
    entry = ledger["entries"].get(key)
    if entry is None:
        raise KeyError("no ledger entry for %r; call record_intent "
                       "before sending" % key)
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
    now = _now_iso()
    entry["attempts"].append({
        "at_utc": now,
        "ok": ok,
        "http_code": http_code,
        "error_code": error_code,
        "kind": kind,
        "error": error,
        "message_ids": ids,
        "status": status,
    })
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
    _save_ledger(path, ledger)
    return status


def resolve_attempt(path, key, verdict, message_id=None, note=None):
    """Operator resolution of an INTENDED / AMBIGUOUS / FAILED_TERMINAL
    entry after a read-back verify (the message visible in the chat
    history on Peter's device — getUpdates returns only inbound updates
    and cannot confirm an outbound send; see the module docstring).

    verdict="delivered" -- the message DID go out (read-back found it);
        requires message_id; entry becomes SENT.
    verdict="not-sent" -- the message did NOT go out (read-back found
        nothing); entry becomes NOT_SENT and a fresh intent is allowed.

    Returns the new status. This is the ONLY way an unresolved entry
    becomes sendable again -- there is no automatic retry.
    """
    if verdict not in ("delivered", "not-sent"):
        raise ValueError("verdict must be 'delivered' or 'not-sent'")
    ledger = load_ledger(path)
    entry = ledger["entries"].get(key)
    if entry is None:
        raise KeyError("no ledger entry for %r" % key)
    if entry.get("status") == SENT and verdict == "not-sent":
        raise LedgerError("entry %s is already SENT; it cannot be "
                          "resolved to not-sent" % key)
    now = _now_iso()
    if verdict == "delivered":
        if message_id is None:
            raise ValueError("verdict='delivered' requires message_id")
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
    return entry["status"]


def record_override(path, run_date, artifact, chat_id, note):
    """Operator override of a SENT entry, authorised by Peter only.

    Appends a manual-override attempt (kind "manual-override", with the
    authorisation note and the prior message_id) to the entry's attempts
    list and moves the entry to SUPERSEDED, so a fresh intent is allowed.
    The prior delivery is NOT erased: its SENT attempt and message_id
    stay in the attempts history, and the entry's status says superseded
    rather than pretending nothing went out.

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
    ledger = load_ledger(path)
    key = make_key(run_date, artifact, chat_id)
    entry = ledger["entries"].get(key)
    if entry is None:
        raise KeyError("no ledger entry for %r" % key)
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


def record_notice(path, run_date, *, artifact=NOTICE_ARTIFACT,
                  chat_id="chat", event=None, note=None):
    """Record a WITHHELD page (or a WITHHELD_PAGE_UNSAFE escalation) in
    the ledger as kind ``notice`` (plan §A1, C1 §8.1).

    Notices live in a separate ``notices`` list and NEVER participate in
    send dedupe: a notice for a run date cannot block the later
    corrected-board delivery of report.html / codes_text for that date,
    and a notice is never itself a send entry (it carries no SENT /
    INTENDED state). ``chat_id`` defaults to ``"chat"`` — the WITHHELD
    page is delivered in this chat today; Telegram carries it too once
    wired, and that send is recorded under its own chat id. ``event`` is
    the withheld-event file name (e.g. ``withheld_2026-12-02.json``).
    Returns the notice record. Atomic write, like every ledger write.
    """
    ledger = load_ledger(path)
    notice = {
        "run_date": run_date,
        "artifact": artifact,
        "chat_id": str(chat_id),
        "kind": "notice",
        "recorded_at_utc": _now_iso(),
        "event": event,
        "note": note,
    }
    ledger.setdefault("notices", []).append(notice)
    _save_ledger(path, ledger)
    return notice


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

def _cli_list(args):
    ledger = load_ledger(args.ledger)
    entries = ledger["entries"]
    if not entries and not ledger.get("notices"):
        print("ledger %s is empty" % args.ledger)
        return 0
    for key in sorted(entries):
        entry = entries[key]
        print("%-45s %-15s message_id=%s attempts=%d updated=%s"
              % (key, entry.get("status"), entry.get("message_id"),
                 len(entry.get("attempts", [])),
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
    print("key: %s" % make_key(args.run_date, args.artifact, args.chat_id))
    print("existing status: %s" % status)
    print("allowed to send: %s" % allowed)
    print("reason: %s" % reason)
    return 0 if allowed else 1


def _cli_resolve(args):
    status = resolve_attempt(args.ledger,
                             make_key(args.run_date, args.artifact,
                                      args.chat_id),
                             args.verdict, message_id=args.message_id,
                             note=args.note)
    print("resolved to %s" % status)
    return 0


def main(argv):
    parser = argparse.ArgumentParser(
        description="Delivery ledger for G.O.A.T. Telegram sends "
                    "(ORACLE import item 1).")
    parser.add_argument("--ledger", default=DEFAULT_LEDGER_PATH,
                        help="ledger file (default: %(default)s)")
    sub = parser.add_subparsers(dest="command", required=True)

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
    p.set_defaults(func=_cli_status)

    p = sub.add_parser("resolve", help="operator resolution after a "
                       "read-back verify (never automatic)")
    p.add_argument("--run-date", required=True)
    p.add_argument("--artifact", required=True,
                   choices=[ARTIFACT_REPORT, ARTIFACT_CODES_TEXT])
    p.add_argument("--chat-id", required=True)
    p.add_argument("--verdict", required=True,
                   choices=["delivered", "not-sent"])
    p.add_argument("--message-id", type=int, default=None)
    p.add_argument("--note", default=None)
    p.set_defaults(func=_cli_resolve)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (LedgerError, KeyError, ValueError) as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
