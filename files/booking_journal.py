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
from datetime import datetime, timezone

import booking_links

_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_STATUSES = ("ambiguous", "booked", "failed", "not_booked",
             "intent", "pending")

# Closed category vocabulary for refusal and failure text
# (lane781). Journal-authored category and slip names are
# arbitrary text: a code-shaped name must never echo into a
# refusal, print, journal error or assess failure. A name in
# this closed set may be printed; anything else is named by
# shape and length class only. The set mirrors the active,
# retired, alias, historical and display category names plus
# the early and Feeling Lucky booker names.
_KNOWN_CATEGORIES = frozenset((
    "three_odds", "lottery_ticket", "steady_2", "steady_5",
    "bold_10", "bold_20", "long_50", "long_100",
    "banker_treble", "single_pick", "singles_basket",
    "goal_rush", "corners_10", "three_odds_enhanced",
    "halves_10", "value_picks", "clean_sheet", "ev_plus_six",
    "xg_10", "nonsenior", "overnight",
    "top_3_slip_score", "top_5_slip_score",
    "top_8_slip_score", "non_under_three", "verified_three",
    "plus_line_away_five",
    "3_odds", "3_0_odds_enhanced", "double_pick",
    "corners_rush_10", "singles_basket_separate_codes",
    "ev_6", "ev_six", "ev_plus_6", "top_3_by_slip_score",
    "top_5_by_slip_score", "top_8_by_slip_score",
    "top_3_by_slip_score_provisional",
    "short_5_by_slip_score",
    "short_5_by_slip_score_provisional",
    "top_8_by_slip_score_provisional",
    "top_8_by_slip_score_provisional_step_up_only",
    "long_100_plus",
    "top_10", "top_40", "over15_3odds", "top_5",
    "hundred_odds", "thousand_odds", "twenty_thousand_odds",
    "defensible_10", "match_result_10",
    "early_slip", "feeling_lucky",
    "3 odds", "100 odds", "1000 odds", "Lottery ticket",
    "Lottery Ticket", "20,000 odds", "Defensible 10",
    "Match result 10", "Halves 10", "Corners 10",
    "Corners Rush 10", "3.0 Odds Enhanced", "EV+ Six",
    "Plus-Line Away Five", "xG 10", "NONSENIOR", "Overnight",
    "Goal Rush", "Steady 2", "Steady 5", "Bold 10", "Bold 20",
    "Long 50", "Long 100+", "Value Picks", "Banker Treble",
    "Clean Sheet", "Single Pick", "Double Pick",
    "Singles Basket", "Top 3 by Slip Score",
    "Top 5 by Slip Score", "Top 8 by Slip Score (step-up only)",
    "Top 3 by Slip Score (provisional)",
    "Short 5 by Slip Score (provisional)",
    "Top 8 by Slip Score (provisional, step-up only)",
    "Non-Under Three", "Singles Basket (separate codes)",
    "Verified Three", "EV +6",
    # Oracle native categories and display names (lane 4788).
    "STATS_BEST", "Stats Best 40", "STATS_BEST_TOP5",
    "Stats Best 40 (Top 5)", "STATS_BEST_TOP10",
    "Stats Best 40 (Top 10)", "STATS_GOALS", "Stats: Goals",
    "STATS_BTTS", "Both teams to score (BTTS)",
    "STATS_TEAM_GOALS", "Stats: Team goals",
    "STATS_RESULT_HANDICAP", "Stats: Result & handicap",
    "STATS_HALVES", "Stats: Halves", "STATS_CORRECT_SCORE",
    "Stats: Correct score", "STATS_CORNERS", "Stats: Corners",
    "STATS_CARDS", "Stats: Cards", "STATS_SHOTS", "Stats: Shots",
    "STATS_FOULS", "Stats: Fouls", "STATS_OFFSIDES",
    "Stats: Offsides", "STATS_PLAYER_SHOTS",
    "Stats: Player shots", "LADDER_OVER15",
    "Ladder: Over 1.5 goals", "LADDER_OVER25",
    "Ladder: Over 2.5 goals", "LADDER_WEH",
    "Ladder: Either team to win a half", "STATS_TOP20",
    "Top 20", "STATS_ODDS100", "100 odds target",
    "STATS_ODDS1000", "1,000 odds target", "MORNING_KO",
    "Morning kickoffs", "EVENING_KO", "Evening kickoffs",
    "Women's, youth & reserve", "TOP39_PRICE_ONLY",
    "Top best 40 (price only)"))
_GENERATION_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}-(main|early|remaining-fixtures)"
    r"-\d{6}-[0-9a-f]{8,64}$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9._+-]+$")


def _shape_class(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, (list, tuple)):
        return "list"
    if not isinstance(value, str):
        return "other"
    if not value:
        return "empty"
    if value != value.strip():
        return "whitespace-padded"
    if any(ch.isspace() for ch in value):
        return "contains whitespace"
    if _TOKEN_RE.match(value):
        return "token characters"
    return "illegal characters"


def _length_class(value):
    if not isinstance(value, str):
        return "non-string"
    if not value:
        return "empty"
    if len(value) <= 3:
        return "1 to 3"
    if len(value) <= 32:
        return "4 to 32"
    return "over 32"


def safe_value_label(value):
    """Shape and length class only, never the raw value."""
    return ("shape: %s, length class: %s"
            % (_shape_class(value), _length_class(value)))


def safe_category_label(value):
    """Closed category name, or shape only for arbitrary text."""
    if isinstance(value, str) and value in _KNOWN_CATEGORIES:
        return value
    return "unrecognised category (%s)" % safe_value_label(value)


def safe_generation_label(value):
    """Strict board generation, null, or hash prefix only."""
    if value is None or value == "":
        return "null generation"
    if isinstance(value, str) and _GENERATION_RE.match(value):
        return "generation %s" % value
    digest = hashlib.sha256(
        str(value).encode("utf-8", "replace")).hexdigest()
    return ("generation sha256:%s (%s)"
            % (digest[:12], safe_value_label(value)))


def safe_biz_code(response):
    """Bounded integer business code, or None.

    A string, boolean, negative, or huge integer business code
    is untrusted raw material. It is never printed or stored.
    """
    if isinstance(response, dict):
        raw = response.get("bizCode")
        if _is_int(raw) and 0 <= raw <= 999999:
            return raw
    return None


def safe_biz_code_label(response):
    code = safe_biz_code(response)
    return str(code) if code is not None else "unrecorded"


def safe_response_label(response):
    """Shape-only label for a parsed bookmaker rejection.

    A rejection body is untrusted text. It may carry a code, a
    credential-shaped value, or other raw material that must
    never reach a journal, receipt, gate, print, or log. The
    business code is kept only when it is a bounded integer.
    Every other value is represented by shape, canonical
    length, and a hash prefix, so operators can tell two
    rejections apart without reading the body.
    """
    biz_code = safe_biz_code(response)
    try:
        canonical = json.dumps(
            response, sort_keys=True, separators=(",", ":"),
            default=str)
    except (TypeError, ValueError, RecursionError):
        canonical = "uncanonicalisable response"
    digest = hashlib.sha256(
        canonical.encode("utf-8", "replace")).hexdigest()
    return (
        "parsed rejection (bizCode=%s, shape: %s, "
        "canonical length: %d, sha256:%s)" % (
            biz_code if biz_code is not None else "unrecorded",
            _shape_class(response), len(canonical), digest[:12]))


def strict_json_load(fh):
    """Load JSON refusing duplicate object keys at any depth.

    Python's default loader keeps the last duplicate key and
    silently drops the earlier value. In a booking journal
    that can hide a live code or an ambiguous intent behind a
    later entry with the same slip name. The refusal names
    the duplicate by shape only because the key itself is
    journal-authored text.
    """
    def no_duplicates(pairs):
        row = {}
        for key, value in pairs:
            if key in row:
                raise ValueError(
                    "duplicate JSON key (%s)"
                    % safe_value_label(key))
            row[key] = value
        return row

    return json.load(fh, object_pairs_hook=no_duplicates)


def load_journal_file(path):
    """Strictly load and validate one booking journal file."""
    with open(path, encoding="utf-8") as fh:
        doc = strict_json_load(fh)
    return validate_journal(doc)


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
        raise ValueError(
            "booked leg is not a record (%s)"
            % safe_value_label(leg))
    market = (leg.get("bound_market") or leg.get("_market")
              or leg.get("market") or "")
    outcome = (leg.get("bound_outcome") or leg.get("_outcome")
               or leg.get("outcome") or "")
    specifier = leg.get("bound_specifier")
    if specifier is None:
        specifier = leg.get("specifier")
    empty_parts = [
        part for part, value in (
            ("eventId", leg.get("eventId")),
            ("market", market), ("outcome", outcome))
        if not str(value or "").strip()]
    if empty_parts:
        raise ValueError(
            "booked leg identity is empty: %s"
            % ", ".join(empty_parts))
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
    if isinstance(name, str) and name in _KNOWN_CATEGORIES:
        where = "journal entry %r" % (name,)
    else:
        where = "journal entry with %s" % safe_category_label(name)
    if not isinstance(entry, dict) or not entry:
        raise ValueError("%s is not a record" % where)
    status = entry.get("status")
    if status is not None and status not in _STATUSES:
        raise ValueError(
            "%s has unknown status (%s)"
            % (where, safe_value_label(status)))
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


# Cancelled-code tombstones (lane727 c6). A cancelled code is
# remembered by hash, category, generation and leg set hash, so
# deleting the slip entry by hand can never re-mint the same leg
# set. The raw code never appears in a tombstone, a refusal, a
# log line or a packet: only hash prefixes are printed. A
# tombstone with null generation blocks every generation, and an
# unproven current generation blocks beside any tombstone for
# the category and leg set. Absence always blocks wider, never
# narrower. Hand-deleting the tombstone itself is caught only
# while the delivery receipts still name the cancelled code and
# the acceptance cross-check runs; deleting both rests on the
# receipts history, and the merge record must say so.
TOMBSTONE_FIELDS = frozenset((
    "code_hash", "category", "generation_id", "leg_set_hash",
    "cancelled_at_utc", "reason"))
# Closed allowlist of field names that may be named in a
# tombstone field refusal (lane781). An extra field outside
# this set is arbitrary journal-authored text, possibly
# code-shaped, and is named by count and shape only. Missing
# fields come from TOMBSTONE_FIELDS alone, already closed.
_KNOWN_FIELD_NAMES = TOMBSTONE_FIELDS | frozenset((
    "code", "loadUrl", "load_url", "status", "verified",
    "booked", "requested", "requested_legs", "totalOdds",
    "leg_identity_hash", "error", "note", "superseded",
    "slips", "drops", "cancelled_tombstones",
    "cancelled_codes", "corrections", "receipts",
    "correction_id", "channel", "kind", "message_id", "text",
    "text_sha256", "sent_at", "sequence",
    "board_generation_id", "artefact_generation_id",
    "artifact_generation_id", "generation_conflict",
    "prior_withheld_message_id", "supersedes_message_id",
    "schema", "name", "legs", "combined_odds"))


def code_hash(code):
    """SHA-256 of the folded share code, never the code itself.

    Folding is strip and upper, the same convention the
    acceptance gate uses to compare codes. An invalid code
    raises without echoing the value."""
    folded = str(code or "").strip().upper()
    try:
        booking_links.validate_share_code(folded)
    except ValueError:
        raise ValueError("not a booking code") from None
    return hashlib.sha256(folded.encode("utf-8")).hexdigest()


def _validate_tombstone(row):
    if not isinstance(row, dict):
        raise ValueError("cancelled tombstone is not a record")
    fields = set(row)
    if fields != TOMBSTONE_FIELDS:
        missing = sorted(TOMBSTONE_FIELDS - fields)
        extra = fields - TOMBSTONE_FIELDS
        known_extra = sorted(
            name for name in extra
            if name in _KNOWN_FIELD_NAMES)
        unknown_extra = [
            name for name in extra
            if name not in _KNOWN_FIELD_NAMES]
        extra_parts = list(known_extra)
        if unknown_extra:
            shapes = sorted({_shape_class(name)
                             for name in unknown_extra})
            lengths = sorted({_length_class(name)
                              for name in unknown_extra})
            extra_parts.append(
                "%d unrecognised field%s (shape: %s, "
                "length class: %s)" % (
                    len(unknown_extra),
                    "" if len(unknown_extra) == 1 else "s",
                    ", ".join(shapes), ", ".join(lengths)))
        raise ValueError(
            "cancelled tombstone fields are wrong: missing %s, "
            "extra %s" % (", ".join(missing) or "none",
                          ", ".join(extra_parts) or "none"))
    for field in ("code_hash", "leg_set_hash"):
        value = row[field]
        if not (isinstance(value, str)
                and _HASH_RE.match(value)):
            raise ValueError(
                "cancelled tombstone %s is not a hash" % field)
    if not isinstance(row["category"], str) \
            or not row["category"].strip():
        raise ValueError(
            "cancelled tombstone category is not a name")
    generation = row["generation_id"]
    if generation is not None and (
            not isinstance(generation, str)
            or not generation.strip()):
        raise ValueError(
            "cancelled tombstone generation_id is not a name "
            "or null")
    stamp = row["cancelled_at_utc"]
    parsed = None
    if isinstance(stamp, str):
        try:
            parsed = datetime.fromisoformat(
                stamp.replace("Z", "+00:00"))
        except ValueError:
            parsed = None
    if parsed is None or parsed.tzinfo is None:
        raise ValueError(
            "cancelled tombstone cancelled_at_utc is not a "
            "timezone-aware time")
    if not isinstance(row["reason"], str) \
            or not row["reason"].strip():
        raise ValueError(
            "cancelled tombstone reason is not recorded")
    return row


def validate_tombstones(doc):
    """Validate the tombstone list of one journal document.

    A journal written before tombstones existed has no list and
    validates as empty. A present non-list, null included, is
    the hand-deletion shape and aborts naming the field and
    the shape class only, never the raw value (lane751 low).
    No tombstone is ever backfilled by guessing fields. A
    repeated code hash, identical or not, is corruption and
    aborts naming the hash prefix only."""
    if "cancelled_tombstones" not in doc:
        return []
    rows = doc["cancelled_tombstones"]
    if not isinstance(rows, list):
        if rows is None:
            shape = "null"
        elif isinstance(rows, bool):
            shape = "boolean"
        elif isinstance(rows, str):
            shape = "string"
        elif isinstance(rows, dict):
            shape = "object"
        elif isinstance(rows, (int, float)):
            shape = "number"
        else:
            shape = "other"
        raise ValueError(
            "journal cancelled_tombstones is not a list "
            "(shape: %s)" % shape)
    seen = set()
    for row in rows:
        _validate_tombstone(row)
        if row["code_hash"] in seen:
            raise ValueError(
                "cancelled tombstone code hash %s is recorded "
                "twice; the journal is corrupt"
                % row["code_hash"][:12])
        seen.add(row["code_hash"])
    return rows


def tombstone_match(journal, category, generation_id,
                    leg_set_hash_value, recorded_code=None):
    """The tombstone blocking this mint, or None.

    A match is the same category and leg set hash with an equal
    generation, a null tombstone generation, or an unproven
    current generation. A recorded code whose hash is
    tombstoned also blocks, wherever it is still present, so a
    cancelled code is never claimed again from a journal entry.
    Force never overrides a match; callers refuse by name."""
    recorded_hash = None
    if recorded_code:
        try:
            recorded_hash = code_hash(recorded_code)
        except ValueError:
            recorded_hash = None
    for row in validate_tombstones(journal or {}):
        if recorded_hash and row["code_hash"] == recorded_hash:
            return row
        if row["category"] != category:
            continue
        if not leg_set_hash_value \
                or row["leg_set_hash"] != leg_set_hash_value:
            continue
        if row["generation_id"] is None or not generation_id \
                or row["generation_id"] == generation_id:
            return row
    return None


def category_tombstones(journal, category):
    """Every tombstone for one category, for dry-run warnings
    where no bound leg set exists yet to judge."""
    return [row for row in validate_tombstones(journal or {})
            if row["category"] == category]


def tombstone_refusal(tombstone, category, generation_id):
    """The refusal line every booker prints. Hash prefixes
    only; the raw cancelled code never appears."""
    if tombstone["generation_id"] is None:
        scope = ("tombstone generation is null generation, "
                 "which blocks every generation")
    elif not generation_id:
        scope = ("current generation is unproven, so the "
                 "tombstone for %s blocks wider"
                 % safe_generation_label(
                     tombstone["generation_id"]))
    else:
        scope = safe_generation_label(generation_id)
    return (
        "REFUSED: cancelled-code tombstone match for category "
        "%s, %s; code hash %s, leg set hash %s. The same leg "
        "set never re-mints after cancellation and force does "
        "not override a tombstone. Nothing was booked, minted "
        "or written." % (
            safe_category_label(category), scope,
            tombstone["code_hash"][:12],
            tombstone["leg_set_hash"][:12]))


def record_cancelled_tombstone(journal_path, code, category,
                               generation_id, leg_set_hash_value,
                               reason, cancelled_at_utc=None):
    """Append one tombstone under the journal lock.

    Append only: an existing tombstone is never edited or
    removed. Re-recording the same code for the same category,
    generation and leg set is a no-op returning the standing
    record. The same code hash beside a different category,
    generation or leg set refuses by field name and edits
    nothing. A second code for the same leg set appends, so a
    reissued code can also be cancelled. There is no
    production caller yet: the cancellation action that calls
    this writer is a named follow-on slot, and until it lands
    the merge record claims the check, not the writing."""
    row = _validate_tombstone({
        "code_hash": code_hash(code),
        "category": category,
        "generation_id": generation_id,
        "leg_set_hash": leg_set_hash_value,
        "cancelled_at_utc": cancelled_at_utc or
            datetime.now(timezone.utc).isoformat(),
        "reason": reason})
    lock_fh = acquire_journal_lock(journal_path)
    try:
        if os.path.exists(journal_path):
            with open(journal_path, encoding="utf-8") as fh:
                doc = strict_json_load(fh)
            validate_journal(doc)
        else:
            doc = {"slips": {}}
        rows = doc.setdefault("cancelled_tombstones", [])
        for existing in rows:
            if existing["code_hash"] != row["code_hash"]:
                continue
            for field in ("category", "generation_id",
                          "leg_set_hash"):
                if existing[field] != row[field]:
                    raise ValueError(
                        "cancelled tombstone code hash %s is "
                        "already recorded with a different %s; "
                        "refusing to edit a tombstone"
                        % (row["code_hash"][:12], field))
            return existing
        rows.append(row)
        validate_journal(doc)
        atomic_write_json(journal_path, doc)
        return row
    finally:
        lock_fh.close()


def validate_journal(doc):
    """Strict schema for a whole journal document."""
    if not isinstance(doc, dict) \
            or not isinstance(doc.get("slips"), dict):
        raise ValueError("journal has wrong shape")
    if doc.get("drops") is not None \
            and not isinstance(doc["drops"], list):
        raise ValueError("journal drops is not a list")
    validate_tombstones(doc)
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
