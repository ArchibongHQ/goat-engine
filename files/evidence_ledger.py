"""Evidence row ledger for launch proof findings.

Purpose: one record per audit finding, so a finding can only read
closed when a frozen generation evidence backs it. A synthetic ledger
validates shape only and closes zero rows. Landing this module
closes zero rows by itself.

Inputs are plain dictionaries. Outputs are lists of refusal strings;
an empty list means the ledger shape is valid, never that a finding
is proven. Failure behaviour is refusal by name, never a silent pass.
"""

import math
import re
from datetime import date, datetime, timedelta, timezone

# Wave sizes for the board-blocking subset, plus launch-only rows.
WAVE_SIZES = {1: 10, 2: 30, 3: 25}
BOARD_BLOCKING_TOTAL = 65
LAUNCH_ONLY_TOTAL = 68
FINDING_TOTAL = 133

# Evidence kinds that can never close a row on their own.
NON_CLOSING_KINDS = frozenset({"blank", "carried", "synthetic", "branch", "cheap_gate"})

# The only evidence kind that can close a row. Any kind outside the
# known set, including an invented one, is refused by name.
CLOSING_KINDS = frozenset({"frozen_generation"})
KNOWN_KINDS = NON_CLOSING_KINDS | CLOSING_KINDS

REQUIRED_FIELDS = (
    "identity", "wave", "landed_head", "landed_tree", "live_surface",
    "artefact_path", "artefact_hash", "generation_identity",
    "proof_time_wat", "producer", "evaluator", "method", "expiry",
    "verdict", "evidence_kind",
)

VERDICTS = frozenset({"open", "closed", "waived"})

_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_SHA256 = re.compile(r"^sha256:[0-9a-f]{64}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TOKEN_EDGE = r"A-Za-z0-9_-"
_LAGOS = timezone(timedelta(hours=1))


def _blank(value):
    """Return True when a field carries no usable value."""
    return value is None or (isinstance(value, str) and not value.strip())


def _norm_name(value):
    """Normalise a producer or evaluator name for inequality checking.

    Case and all whitespace are ignored, so a case or spacing change
    cannot pretend one agent is two separate reviewers.
    """
    return re.sub(r"\s+", "", str(value)).casefold()


def _parse_wat(value):
    """Parse a Nigerian time stamp, or return None when unparsed.

    Accepted forms are ``YYYY-MM-DD HH:MM[:SS] WAT`` and an ISO time
    carrying the fixed +01:00 offset. A naive or foreign-offset stamp
    returns None because it is not Nigerian time.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith(" WAT"):
        body = text[:-4].strip()
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(body, fmt).replace(tzinfo=_LAGOS)
            except ValueError:
                continue
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(hours=1):
        return None
    return parsed


def _parse_expiry(value):
    """Parse an expiry date or Nigerian time stamp, or return None."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if _DATE.match(text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None
    return _parse_wat(text)


def _reference_time(value):
    """Resolve the reference time expiry is judged against, or None.

    Inputs: None for the current Nigerian time, a Nigerian time stamp
    string, a date, or a datetime. A naive datetime is read as
    Nigerian time. Output: an aware datetime in Nigerian time, or
    None when the value cannot be read, so the caller fails closed.
    """
    if value is None:
        return datetime.now(_LAGOS)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=_LAGOS)
        return value.astimezone(_LAGOS)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=_LAGOS)
    parsed = _parse_expiry(value)
    if parsed is None:
        return None
    if isinstance(parsed, datetime):
        return parsed
    return datetime(parsed.year, parsed.month, parsed.day, tzinfo=_LAGOS)


def _expiry_deadline(parsed):
    """Return the last moment a parsed expiry still counts as valid.

    A date-only expiry stays valid through that whole Nigerian day.
    A time stamp expiry is valid up to that exact moment.
    """
    if isinstance(parsed, datetime):
        return parsed
    return datetime(parsed.year, parsed.month, parsed.day,
                    23, 59, 59, 999999, tzinfo=_LAGOS)


def _count(value):
    """Return True when value is a finite, non-negative, non-boolean number.

    Infinity and not-a-number are refused because a count of evidence
    items is always a finite whole share of a finite whole.
    """
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value >= 0)


def validate_row(row, frozen_generation=None, now=None):
    """Validate one evidence row.

    Inputs: a row dictionary, when known the frozen generation
    identity every board-related row must match, and the reference
    time expiry is judged against. The reference time defaults to
    the current Nigerian time.
    Output: refusal strings naming each defect. Empty means shape
    valid only. A closed verdict needs non-blank proof fields, a
    recognised closing evidence kind, and an evaluator different from
    producer after case and whitespace are ignored. A waived verdict
    needs Peter exact words naming the identity as a whole token.
    A closed or waived row whose expiry has passed at the reference
    time is refused, because stale proof cannot keep a row closed.
    A proof time after the reference time is refused for the same
    reason: future proof cannot close a row today. A percentage must
    agree with its whole-number counts to the nearest whole percent,
    and only a full count may read 100 or an empty count read 0.
    """
    refusals = []
    if not isinstance(row, dict):
        return ["row_not_a_record"]
    identity = row.get("identity") or "unknown"
    for field in REQUIRED_FIELDS:
        value = row.get(field)
        if _blank(value):
            refusals.append(f"{identity}:blank_{field}")
        elif field != "wave" and not isinstance(value, str):
            # Every required field except wave is text. A number or a
            # list in one is refused by name, never coerced, and never
            # reaches a set lookup that would crash on it.
            refusals.append(f"{identity}:{field}_not_text")
    verdict = row.get("verdict")
    if isinstance(verdict, str) and verdict not in VERDICTS:
        refusals.append(f"{identity}:verdict_not_open_closed_or_waived")
    wave = row.get("wave")
    if type(wave) is not int or (wave not in WAVE_SIZES and wave != 0):
        refusals.append(f"{identity}:wave_not_0_1_2_or_3")
    kind = row.get("evidence_kind")
    if isinstance(kind, str) and not _blank(kind) and kind not in KNOWN_KINDS:
        refusals.append(f"{identity}:unknown_evidence_kind_{kind}")
    if isinstance(row.get("producer"), str) \
            and isinstance(row.get("evaluator"), str) \
            and not _blank(row.get("producer")) \
            and not _blank(row.get("evaluator")) \
            and _norm_name(row.get("producer")) == _norm_name(row.get("evaluator")):
        refusals.append(f"{identity}:producer_equals_evaluator")
    if "percentage" in row:
        percentage = row.get("percentage")
        numerator = row.get("numerator")
        denominator = row.get("denominator")
        # A percentage is a share of a whole, so it must be a finite
        # number from 0 to 100 inclusive. Infinity, not-a-number,
        # boolean, and text forms are refused by name, never coerced.
        if not _count(percentage):
            if isinstance(percentage, (int, float)) \
                    and not isinstance(percentage, bool):
                refusals.append(f"{identity}:percentage_out_of_bounds")
            else:
                refusals.append(f"{identity}:percentage_not_number")
        elif percentage > 100:
            refusals.append(f"{identity}:percentage_out_of_bounds")
        if _blank(numerator) or _blank(denominator):
            refusals.append(f"{identity}:percentage_without_counts")
        elif not _count(numerator) or not _count(denominator):
            refusals.append(f"{identity}:percentage_count_not_number")
        elif denominator <= 0:
            refusals.append(f"{identity}:percentage_denominator_not_positive")
        elif numerator > denominator:
            refusals.append(
                f"{identity}:percentage_numerator_above_denominator")
        elif not float(numerator).is_integer() \
                or not float(denominator).is_integer():
            refusals.append(f"{identity}:percentage_count_not_whole")
        elif _count(percentage) and percentage <= 100 and (
                abs(percentage - 100 * numerator / denominator) > 0.5
                or (percentage == 100 and numerator != denominator)
                or (percentage == 0 and numerator != 0)):
            # The printed share must be the counts rounded to the
            # nearest whole percent. A claim of all or none needs a
            # full or empty count, so 9 of 10 can never read 100.
            refusals.append(f"{identity}:percentage_mismatch_counts")
    if frozen_generation and row.get("generation_identity") != frozen_generation:
        refusals.append(f"{identity}:generation_mismatch")
    if verdict == "closed" and isinstance(kind, str) \
            and kind in NON_CLOSING_KINDS:
        refusals.append(f"{identity}:non_closing_evidence_kind_{kind}")
    head = row.get("landed_head")
    if not _blank(head) and not (isinstance(head, str) and _HEX40.match(head)):
        refusals.append(f"{identity}:landed_head_bad_format")
    tree = row.get("landed_tree")
    if not _blank(tree) and not (isinstance(tree, str) and _HEX40.match(tree)):
        refusals.append(f"{identity}:landed_tree_bad_format")
    artefact_hash = row.get("artefact_hash")
    if not _blank(artefact_hash) and not (
            isinstance(artefact_hash, str) and _SHA256.match(artefact_hash)):
        refusals.append(f"{identity}:artefact_hash_bad_format")
    proof_time = row.get("proof_time_wat")
    parsed_proof = None if _blank(proof_time) else _parse_wat(proof_time)
    if not _blank(proof_time) and parsed_proof is None:
        refusals.append(f"{identity}:proof_time_unparsed")
    expiry = row.get("expiry")
    parsed_expiry = None if _blank(expiry) else _parse_expiry(expiry)
    if not _blank(expiry) and parsed_expiry is None:
        refusals.append(f"{identity}:expiry_unparsed")
    if parsed_expiry is not None:
        deadline = _expiry_deadline(parsed_expiry)
        if parsed_proof is not None and deadline < parsed_proof:
            refusals.append(f"{identity}:expiry_before_proof_time")
    if verdict in ("closed", "waived"):
        reference = _reference_time(now)
        if reference is None:
            refusals.append(f"{identity}:reference_time_unparsed")
        else:
            if parsed_proof is not None and parsed_proof > reference:
                refusals.append(f"{identity}:proof_time_in_future")
            if parsed_expiry is not None \
                    and reference > _expiry_deadline(parsed_expiry):
                refusals.append(f"{identity}:evidence_expired")
    if verdict == "waived":
        words = row.get("waiver_exact_words") or ""
        pattern = ("(?<![" + _TOKEN_EDGE + "])" + re.escape(str(identity))
                   + "(?![" + _TOKEN_EDGE + "])")
        if _blank(words) or not re.search(pattern, str(words)):
            refusals.append(f"{identity}:waiver_without_exact_words_naming_identity")
        for field in ("waiver_reason", "waiver_compensating_control"):
            if _blank(row.get(field)):
                refusals.append(f"{identity}:blank_{field}")
    return refusals


def validate_ledger(rows, expected_identities, frozen_generation=None,
                    now=None):
    """Validate a whole ledger against the expected finding list.

    Inputs: row dictionaries, the expected identities in order, the
    frozen generation identity when known, and the reference time
    expiry is judged against.
    Output: refusal strings. Duplicate, missing, or unexpected rows
    fail whole. Wave counts must sum to 65 board-blocking plus 68
    launch-only equals 133 when the full register is supplied.
    """
    refusals = []
    seen = []
    for row in rows:
        refusals.extend(validate_row(row, frozen_generation, now=now))
        seen.append(row.get("identity") if isinstance(row, dict) else None)
    for identity in expected_identities:
        if seen.count(identity) == 0:
            refusals.append(f"{identity}:missing_row")
        elif seen.count(identity) > 1:
            refusals.append(f"{identity}:duplicate_row")
    for identity in seen:
        if identity not in expected_identities:
            refusals.append(f"{identity}:unexpected_row")
    if len(expected_identities) == FINDING_TOTAL:
        for wave, size in WAVE_SIZES.items():
            count = sum(1 for row in rows
                        if isinstance(row, dict) and type(row.get("wave")) is int
                        and row.get("wave") == wave)
            if count != size:
                refusals.append(f"wave{wave}:count_{count}_not_{size}")
        launch_only = sum(1 for row in rows
                          if isinstance(row, dict) and type(row.get("wave")) is int
                          and row.get("wave") == 0)
        if launch_only != LAUNCH_ONLY_TOTAL:
            refusals.append(f"launch_only:count_{launch_only}_not_{LAUNCH_ONLY_TOTAL}")
    return refusals


def subset_open_count(rows, frozen_generation=None, now=None):
    """Count board-blocking rows not validly closed or waived.

    Inputs: row dictionaries, the frozen generation identity when
    known, and the reference time expiry is judged against. Output:
    the open count. A closed or waived row counts as not open only
    when it validates against that generation at the reference time,
    so an expired, mismatched, or otherwise invalid row counts open
    again. A row that is not a record, or whose wave is not a known
    wave, counts open: it cannot be waved away as launch-only. Only
    a true wave 0 row is launch-only and outside this count. The
    proof spin bar is this count at zero with Peter confirmation of
    the 65.
    """
    count = 0
    for row in rows:
        if not isinstance(row, dict) or type(row.get("wave")) is not int \
                or (row.get("wave") not in WAVE_SIZES
                    and row.get("wave") != 0):
            count += 1
        elif row.get("wave") in WAVE_SIZES and (
                row.get("verdict") not in ("closed", "waived")
                or validate_row(row, frozen_generation, now=now)):
            count += 1
    return count
