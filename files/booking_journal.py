"""Booking journal integrity: one schema, one atomic writer.

QA security review, 24 Dec 2026, high findings 8 and 9 and the
medium atomic-write and share-code findings. The journal is the
record that stops a rerun minting duplicate codes, so it is a
trust boundary: a corrupt entry must abort booking, never fall
through to rebooking, and a journal-skipped code may keep its
verified flag only when the leg identity hash in the journal
matches both the recorded booked legs and the current slip legs.
Legacy entries without a hash are unverified until a reload
proves identity. Load URLs are rebuilt locally from a validated
share code, never trusted from a server response or an old file.

Every booker writes through atomic_write_json: unique staging
file in the same folder, owner-only permissions, file sync,
atomic replace, folder sync. A crash after mint therefore leaves
either the old journal or the new one, never a torn file, and
concurrent writers cannot share one staging path.
"""
import fcntl
import hashlib
import json
import math
import sys
import os
import re
import tempfile

import booking_links

_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_STATUSES = ("ambiguous", "booked", "failed", "not_booked",
             "intent", "pending")


def atomic_write_json(path, obj):
    """Durable atomic JSON write, owner-only permissions."""
    path = str(path)
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, staging = tempfile.mkstemp(
        dir=folder, prefix=os.path.basename(path) + ".",
        suffix=".staging")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(staging, path)
    except BaseException:
        try:
            os.unlink(staging)
        except OSError:
            pass
        raise
    try:
        dir_fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError as exc:
        print("atomic write: folder sync failed for %s: %s"
              % (path, exc), file=sys.stderr)
    return path


def acquire_journal_lock(journal_path):
    """Exclusive lock beside one journal, held by the caller.

    All three bookers take this for the whole run so two bookers
    sharing a journal cannot lose each other's entries to a
    last-writer-wins atomic replace. Returns the open file
    object; keep it referenced until the run ends. Raises
    BlockingIOError when another booker holds it."""
    lock_path = str(journal_path) + ".lock"
    folder = os.path.dirname(os.path.abspath(lock_path))
    os.makedirs(folder, exist_ok=True)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    os.fchmod(fd, 0o600)
    fh = os.fdopen(fd, "r+")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BaseException:
        fh.close()
        raise
    return fh


def _canonical_specifier(specifier):
    """One identity for equivalent specifier spellings.

    Same rules as the API booker reload check: pair order and
    numeric spelling do not change a market, and a colon handicap
    is the signed line the binder accepts.
    """
    parts = []
    for raw in str(specifier or "").split("&"):
        raw = raw.strip()
        if not raw:
            continue
        if "=" not in raw:
            parts.append(raw)
            continue
        key, value = [part.strip() for part in raw.split("=", 1)]
        colon = re.fullmatch(
            r"([+-]?\d+(?:\.\d+)?):([+-]?\d+(?:\.\d+)?)", value)
        if key == "hcp" and colon:
            line = float(colon.group(1)) - float(colon.group(2))
            value = str(int(line)) if line.is_integer() else str(line)
        else:
            try:
                number = float(value)
            except ValueError:
                pass
            else:
                value = (str(int(number)) if number.is_integer()
                         else ("%f" % number).rstrip("0").rstrip("."))
        parts.append("%s=%s" % (key, value))
    return "&".join(sorted(parts))


def _leg_identity(leg, with_odds):
    if not isinstance(leg, dict):
        raise ValueError("booked leg is not a record: %r" % (leg,))
    market = (leg.get("bound_market") or leg.get("_market")
              or leg.get("market") or "")
    outcome = (leg.get("bound_outcome") or leg.get("_outcome")
               or leg.get("outcome") or "")
    specifier = leg.get("bound_specifier")
    if specifier is None:
        specifier = leg.get("specifier")
    if not str(leg.get("eventId") or "").strip() \
            or not str(market).strip() \
            or not str(outcome).strip():
        raise ValueError(
            "booked leg identity is empty: %r" % (leg,))
    row = [
        str(leg.get("eventId") or ""),
        booking_links.canonical_market_name(
            market, specifier=specifier or "",
            home=leg.get("home") or "", away=leg.get("away") or ""),
        _canonical_specifier(specifier),
        " ".join(str(outcome).split()),
    ]
    if with_odds:
        odds = leg.get("bound_odds")
        if odds is None:
            odds = leg.get("odds")
        try:
            row.append(round(float(odds), 6))
        except (TypeError, ValueError):
            row.append(None)
    return row


def _hash_legs(legs, category, with_odds):
    rows = sorted(_leg_identity(leg, with_odds)
                  for leg in legs or [])
    payload = json.dumps(
        {"category": category or "", "legs": rows},
        sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def leg_identity_hash(legs, category=None):
    """Hash of event, canonical market, specifier, outcome and
    booked odds for every leg, bound to the slip category."""
    return _hash_legs(legs, category, with_odds=True)


def leg_set_hash(legs, category=None):
    """Same identity without odds, so a rerun at drifted live
    prices still proves it is the same leg set. The booked odds
    themselves stay bound by leg_identity_hash."""
    return _hash_legs(legs, category, with_odds=False)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value):
    return (isinstance(value, (int, float))
            and not isinstance(value, bool))


def validate_journal_entry(name, entry):
    """Strict schema for one journal entry. Raises ValueError
    naming the entry. A bad loadUrl is rebuilt from the code,
    never trusted and never a reason to rebook."""
    where = "journal entry %r" % (name,)
    if not isinstance(entry, dict) or not entry:
        raise ValueError("%s is not a record" % where)
    status = entry.get("status")
    if status is not None and status not in _STATUSES:
        raise ValueError("%s has unknown status %r" % (where, status))
    verified = entry.get("verified")
    if verified is not None and not isinstance(verified, bool):
        raise ValueError("%s verified is not a boolean" % where)
    booked = entry.get("booked")
    if booked is not None and (not _is_int(booked) or booked < 0):
        raise ValueError("%s booked is not a count" % where)
    for key in ("requested", "requested_legs"):
        value = entry.get(key)
        if value is not None and (not _is_int(value) or value < 0):
            raise ValueError("%s %s is not a count" % (where, key))
    total = entry.get("totalOdds")
    if total is not None and (not _is_number(total)
                              or not math.isfinite(total)
                              or total <= 0):
        raise ValueError("%s totalOdds is not positive" % where)
    for key in ("leg_identity_hash", "leg_set_hash"):
        value = entry.get(key)
        if value is not None and not (
                isinstance(value, str) and _HASH_RE.match(value)):
            raise ValueError("%s %s is not a hash" % (where, key))
    code = entry.get("code")
    claims_booked = bool(
        status == "booked" or verified is True
        or (_is_int(booked) and booked > 0))
    if claims_booked and not code:
        raise ValueError(
            "%s claims booked legs but carries no code" % where)
    if code is not None:
        booking_links.validate_share_code(code)
        if not _is_int(booked) or booked < 1:
            raise ValueError(
                "%s carries a code but no booked leg count" % where)
        if not _is_number(total) or not math.isfinite(total) \
                or total <= 0:
            raise ValueError(
                "%s carries a code but no total odds" % where)
        entry["loadUrl"] = booking_links.load_url(
            code, entry.get("loadUrl"))
    # Recognised shapes only. Anything else is corrupt and
    # blocks rebooking, including under --force: a garbage or
    # pre-mint intent record may sit beside a live code.
    if code is not None:
        if status not in (None, "booked"):
            raise ValueError(
                "%s status %r contradicts its code"
                % (where, status))
    elif status in ("ambiguous", "intent", "pending"):
        if verified is True or (_is_int(booked) and booked > 0):
            raise ValueError(
                "%s %s entry claims booked legs with no code"
                % (where, status))
        if not (entry.get("error") or entry.get("note")):
            raise ValueError(
                "%s %s entry names no reason" % (where, status))
    elif status in ("failed", "not_booked"):
        if verified is True:
            raise ValueError(
                "%s failed entry claims verified" % where)
        if not entry.get("error"):
            raise ValueError(
                "%s failed entry names no error" % where)
    else:
        raise ValueError(
            "%s is not a recognised journal shape" % where)
    superseded = entry.get("superseded")
    if superseded is not None:
        if not isinstance(superseded, list):
            raise ValueError("%s superseded is not a list" % where)
        for row in superseded:
            if not isinstance(row, dict):
                raise ValueError(
                    "%s superseded row is not a record" % where)
            if row.get("code") is not None:
                booking_links.validate_share_code(row["code"])
                row["loadUrl"] = booking_links.load_url(
                    row["code"], row.get("loadUrl"))
    return entry


def validate_journal(doc):
    """Strict schema for a whole journal document."""
    if not isinstance(doc, dict) \
            or not isinstance(doc.get("slips"), dict):
        raise ValueError("journal has wrong shape")
    if doc.get("drops") is not None \
            and not isinstance(doc["drops"], list):
        raise ValueError("journal drops is not a list")
    for name, entry in doc["slips"].items():
        validate_journal_entry(name, entry)
    return doc


def journal_entry_blocks_retry(entry, force=False):
    """True when a journal entry stops this slip booking again.

    No entry means nothing booked yet. A corrupt entry blocks
    even under --force: it may hold a live code, and rebooking
    would mint a duplicate. An ambiguous entry blocks even under
    --force. A sound booked entry blocks unless --force
    deliberately re-books."""
    if entry is None:
        return False
    try:
        validate_journal_entry("entry", dict(entry)
                               if isinstance(entry, dict) else entry)
    except (ValueError, TypeError):
        return True
    if entry.get("status") in ("ambiguous", "intent", "pending"):
        return True
    if entry.get("status") in ("failed", "not_booked") \
            and not entry.get("code"):
        return False
    return not force


def journal_skip_proof(entry, current_legs, prev_legs,
                       category=None):
    """(ok, reason): may a journal-skipped code stay verified?

    Only when the journal itself says verified, carries leg
    hashes, the recorded booked legs match those hashes with
    booked odds, and the current slip legs are the same leg set.
    Anything else needs reload proof and ships unverified until
    that proof lands. It never authorises a re-mint."""
    if not isinstance(entry, dict) or not entry:
        return False, "journal entry is corrupt; reload proof required"
    if entry.get("status") not in (None, "booked") \
            or not entry.get("code"):
        return False, ("journal entry is not a booked code; "
                       "identity unproven")
    if entry.get("verified") is not True:
        return False, ("journal code is not verified; "
                       "reload proof required")
    identity = entry.get("leg_identity_hash")
    leg_set = entry.get("leg_set_hash")
    if not identity or not leg_set:
        return False, ("legacy journal entry carries no leg "
                       "identity hash; reload proof required")
    category = category or entry.get("category")
    booked = entry.get("booked")
    if not prev_legs or len(prev_legs) != booked:
        return False, ("recorded booked legs do not match the "
                       "journal leg count; identity unproven")
    try:
        if leg_identity_hash(prev_legs, category) != identity \
                or leg_set_hash(prev_legs, category) != leg_set:
            return False, ("recorded booked legs do not match the "
                           "journal leg identity hash")
        if not current_legs or len(current_legs) != booked \
                or leg_set_hash(current_legs, category) != leg_set:
            return False, ("current slip legs do not match the "
                           "journal leg identity; the board changed "
                           "under a journaled code")
    except ValueError as exc:
        return False, "leg identity cannot be computed: %s" % exc
    return True, "leg identity hash matches journal, booked legs and current slip"
