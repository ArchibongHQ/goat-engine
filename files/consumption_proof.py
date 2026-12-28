#!/usr/bin/env python3
"""S2 consumption proof standard (25 Dec 2026, lanes 233 and 254).

Peter directive, 14:42 Nigerian time, 25 Dec 2026: fix the six
causes permanently. Cause two: lane stage claims were accepted, so
present but not consumed work was reported as done.

One ledger row per mechanism, bound to one generation and one code
head. A row counts as done only when every part holds:

- status is consumed_proven outright. Present, merged, shadow,
  wired and not_done are stages. Any of them fails the gate as
  status_not_done unless a valid Peter ruling covers the row, and
  a ruled row is disclosed, never done.
- the ledger carries a producer stamp. The producer that froze the
  board artefacts stamps the ledger with its name, the source
  artefacts and their hashes, and a stamp hash over the ledger
  bytes. A hand-written ledger with no stamp, or a ledger edited
  after stamping, refuses by name.
- evidence is structured, never bare text. Caller trace carries an
  evidence kind and hash. Artefact and board reflection carry the
  artefact hash and the readback value. The mutation control
  carries a replay artefact hash and before and after hashes that
  differ. The checker judges these records; the wiring contract
  below is what makes them producer-generated rather than asserted.
- counts carry every layer and one unit: gap, queried, answered,
  returned, preserved, parsed, accepted, joined, consumed,
  affected, missing. Missing equals gap minus consumed. Queried
  cannot exceed gap plus the named requery count.
- zero consumed fails unless a ruling on that exact row names
  Peter Archibong exactly as decider, a ruling date that parses,
  is not in the future and does not predate the generation date
  in the generation identifier, an affirmative scope naming the
  generation with no negation or voiding word anywhere in it.
  The one exception is the honest "not done" or "never done"
  disclosure, with or without "counted as" between, as a
  trailing clause at the end of the scope, never inside a verb
  phrase and never mid-scope. The exact separator set before
  that trailing clause is comma, semicolon, colon, full stop
  plus space, the word and, or opening parenthesis, with an
  optional closing parenthesis and final full stop after it.
  Dash-separated, hyphenated not-done, counted as not done and
  is not done shapes refuse fail-closed; reword with a comma,
  for example "ships with this gap disclosed, not done". A ruling on a generation whose
  identifier carries no parseable date refuses by name, because
  its date floor cannot be checked. The ruling also needs an
  expiry or review date today or later in Nigerian time. A ruled
  row needs mechanism, counts, unit, ruling and a disclosed reader
  sentence. The verdict prints which proof fields are absent under
  the ruling, so the gap stays visible.
- the caller supplies the expected generation and head from the
  board generation record. The pair is mandatory. A ledger binding
  only to itself refuses, and a failed verdict forwards no done or
  ruled list for a consumer to quote out of context.

Gate boundary. check_consumption_ledger judges the ledger record.
A stamp is self-asserted until files are read back, so that record
verdict alone is never booking permission. verify_consumption_gate
is the boundary a caller must use: it reads only the pinned
consumption_ledger.json beside board_generation.json in the run
folder, requires the expected generation, head and producer
identity, reads the board generation head back and compares it
when the record carries one while naming its absence when it does
not, recomputes source, caller evidence, artefact, board
reflection, mutation replay, before and after hashes from files on
disk, extracts artefact readback, board reflection and requeries
values from the named JSON fields itself, checks caller trace
evidence names the entrypoint and production path, checks mutation
replay content against the replay schema naming mechanism, kind,
target, passed, and before and after values equal to the target
field in the before and after artefacts, and refuses forged,
shadow, expired-ruling and zero-consumed ledgers by name. A ruled
row is disclosed, never done, and any proof-shaped field it
carries is verified from disk the same way or listed absent under
the ruling, so unverified proof never reads present. Mechanism names
are canonicalised by stripping surrounding whitespace on every path,
record and gate alike, so a padded name cannot skip verification.
Gate values compare by exact type, so boolean true never matches
integer one on disk, and a reflection string zero is zero in
every finite spelling. Hostile ledger shapes that cannot be
stamp hashed refuse by name, a null stamp hash never matches
them, and failure messages bound and clean every echoed value. Paths must
stay inside the run folder. Requeries are accepted at the gate
only from the named census artefact field, never from the count
alone. The judging date is the Nigerian date taken internally.
There is no caller today argument, so a caller cannot revive an
expired ruling by choosing the clock, and the test-only clock
seam must never be passed by wiring. verified_hashes is keyed by
relative path, one entry per path, not one entry per claim.

Wiring contract, merge train, serialised behind the suite owner.
Provenance is the wiring half this checker cannot supply alone.
Only the board producer may write consumption_ledger.json and the
evidence artefacts it names in the run folder. That producer-only
write boundary, with the run folder frozen before the gate reads
it, is what stops a packet author minting a done packet for a
mechanism that never ran. The board producer will write the
ledger beside board_generation.json from frozen artefacts, stamp
the head into board_generation.json, write caller trace evidence
naming entrypoint and production path, write mutation replay
records to the replay schema, and stamp the ledger with
stamp_ledger. Release gate will import this checker beside the
AI Mode census and call verify_consumption_gate bound to the
expected generation, head and producer, with
expected_proof_identity pinning, per mechanism, the artefact path
and field and the reflection artefact and field that mechanism
must reflect in, and withhold naming mechanism and failure code.
Every identity entry must carry all four pinned values as
non-empty strings. A null, empty or partial entry refuses as
gate_expected_identity_invalid naming the missing fields, so an
incompletely built mapping never reads pinned. Every entry in
the mapping is validated, including entries for mechanisms
outside the ledger, and an unknown field beside the four
pinned values refuses by name. The command line
accepts the same mapping as a JSON file argument. A command line
pass without that pin is never booking permission. The caller
never passes a today value or the private test clock seam
_today_for_tests. Wiring review must grep for _today_for_tests
outside tests and refuse any production caller passing it. The
checklist will read the same verdict file and hash and never
recompute a second verdict. The booker will refuse through
release gate composition before journal entry or code minting
when the verdict failed or is absent. Receipts will carry the
ledger hash beside the generation identity. Boundary tests in
the wiring change must prove a self-authored junk packet, forged
stamp, shadow and expired-ruling ledgers refusing through the
wired gate, the four today-shape ledgers refusing by name, a
synthetic consumed packet passing, ruled rows disclosed with
expiry and absent fields and never in the done count, and a fresh
held board carrying the ledger through the wired caller. Until
that caller lands with the producer-only write boundary, this is
a proven checker with a gate boundary function, not a proven
production gate, and permanent is not claimed.
"""
import copy
import hashlib
import json
import math
import os
import re
import sys
import unicodedata
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

__all__ = ["check_consumption_ledger", "verify_consumption_gate",
           "stamp_ledger", "COUNT_FIELDS", "STATUS_WORDS"]

SCHEMA = "consumption-ledger-v1"
COUNT_FIELDS = (
    "gap", "queried", "answered", "returned", "preserved", "parsed",
    "accepted", "joined", "consumed", "affected", "missing",
)
CHAIN = (
    "queried", "answered", "returned", "preserved", "parsed",
    "accepted", "joined", "consumed", "affected",
)
STATUS_WORDS = ("present", "merged", "shadow", "wired",
                "consumed_proven", "not_done")
PROOF_FIELDS = ("caller_trace", "artefact", "board_reflection",
                "mutation_control")
_HASH = re.compile(r"^[0-9a-f]{64}$")
_MESSAGE_LIMIT = 600
_MECHANISM_LIMIT = 120


def _clean_echo(text, limit):
    """Bounded clean text for a failure record.

    Echoed ledger values ride inside failure messages, so control,
    format, separator and surrogate characters read as a space and
    anything past the named limit reads as a shape only marker.
    Short honest values stay readable.
    """
    cleaned = "".join(
        " " if unicodedata.category(char) in ("Cc", "Cf", "Cs",
                                              "Zl", "Zp")
        else char for char in str(text))
    if len(cleaned) > limit:
        return cleaned[:limit] + " [truncated]"
    return cleaned


def _fail(failures, mechanism_id, code, message):
    failures.append({
        "mechanism_id": _clean_echo(mechanism_id, _MECHANISM_LIMIT),
        "code": code,
        "message": _clean_echo(message, _MESSAGE_LIMIT)})


def _mechanism_id(row):
    """The one canonical mechanism name, record and gate alike."""
    return str(row.get("mechanism_id") or "").strip()


def _exact_equal(left, right):
    """Exact type equality. JSON true and one are different values."""
    return type(left) is type(right) and left == right


def _record(value):
    """A record value, or the missing record for anything else.

    A hostile or corrupted ledger can carry a plain string where
    a record belongs. Reading it as the missing record lets the
    existing named failures fire instead of crashing.
    """
    return value if isinstance(value, dict) else {}


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool) \
        and value >= 0


def _is_hash(value):
    return isinstance(value, str) and bool(_HASH.match(value))


def _is_scalar(value):
    """A single readback value. Containers prove nothing."""
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, bool):
        return True
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def _is_reflection_value(value):
    if not _is_scalar(value) or value in (0, False):
        return False
    if not isinstance(value, str):
        return True
    # A string zero is the zero this check exists to refuse, in
    # every finite spelling: plain, decimal point on either side,
    # exponent and unicode digit forms alike. A non-finite numeric
    # spelling refuses the same way a float nan or infinity does.
    # Non-numeric text is a reflection value, and an honest nonzero
    # number stays kept.
    text = unicodedata.normalize("NFKC", value.strip())
    text = text.replace("\u2212", "-")
    try:
        number = float(text)
    except ValueError:
        return True
    return math.isfinite(number) and number != 0


def _today_lagos():
    return datetime.now(ZoneInfo("Africa/Lagos")).date()


def _stamp_hash(ledger):
    """Stamp hash, or None when the ledger cannot be hashed.

    A set, bytes, circular or deeply nested ledger value is a
    hostile shape the checker refuses by name, never a crash in
    stamp hashing on the direct record API.
    """
    try:
        body = copy.deepcopy(ledger)
        stamp = body.get("producer_stamp")
        if isinstance(stamp, dict):
            stamp.pop("stamp_sha256", None)
        raw = json.dumps(body, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        return None
    return hashlib.sha256(raw).hexdigest()


def stamp_ledger(ledger, producer, generated_from):
    """Producer side: stamp a ledger built from frozen artefacts.

    generated_from names each source artefact with its sha256.
    The stamp hash covers the whole ledger, so any later edit to a
    row, count or binding refuses at check time. A ledger that
    cannot be hashed raises ValueError instead of minting a null
    hash.
    """
    try:
        stamped = copy.deepcopy(ledger)
    except RecursionError:
        stamped = dict(ledger)
    stamped["producer_stamp"] = {
        "producer": producer,
        "generated_from": generated_from,
    }
    digest = _stamp_hash(stamped)
    if digest is None:
        # Never mint a null hash: a ledger that cannot be hashed
        # cannot be stamped, and the producer must hear that here
        # rather than ship a stamp the checker has to refuse.
        raise ValueError(
            "ledger cannot be stamp hashed: it carries a value "
            "with no JSON form, a circular reference, or nesting "
            "too deep to hash")
    stamped["producer_stamp"]["stamp_sha256"] = digest
    return stamped


def _check_stamp(ledger, failures):
    stamp = ledger.get("producer_stamp")
    if not isinstance(stamp, dict) \
            or not str(stamp.get("producer") or "").strip():
        _fail(failures, "", "producer_stamp_missing",
              "The ledger has no producer stamp, so it reads as "
              "hand-written. Only the board producer stamps a "
              "ledger, from frozen artefacts.")
        return
    sources = stamp.get("generated_from")
    if not isinstance(sources, list) or not sources or any(
            not isinstance(s, dict)
            or not str(s.get("path") or "").strip()
            or not _is_hash(s.get("sha256")) for s in sources):
        _fail(failures, "", "producer_stamp_sources_invalid",
              "The producer stamp does not name source artefacts "
              "with sha256 hashes.")
    claimed = stamp.get("stamp_sha256")
    computed = _stamp_hash(ledger)
    # A null claimed hash must never equal the None an unhashable
    # ledger computes to. Only a plain 64 hex claimed hash that
    # equals a computed hash passes.
    if type(claimed) is not str or not _is_hash(claimed) \
            or computed is None or claimed != computed:
        _fail(failures, "", "producer_stamp_mismatch",
              "The stamp hash does not match the ledger bytes. "
              "The ledger was edited after stamping, or the stamp "
              "was copied from another ledger.")


def _parse_date(value):
    """Full ISO date only. A suffix never rides along."""
    if not isinstance(value, str) \
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _ruling_valid(row, mechanism_id, ledger, today, failures):
    """True only for a complete, live ruling on this exact row."""
    ruling = row.get("ruling")
    if not isinstance(ruling, dict):
        return False
    ok = True
    if ruling.get("mechanism_id") != mechanism_id:
        _fail(failures, mechanism_id, "ruling_row_mismatch",
              "The ruling names a different row, so it cannot "
              "excuse this mechanism.")
        ok = False
    if ruling.get("decided_by") != "Peter Archibong":
        _fail(failures, mechanism_id, "ruling_decider_invalid",
              "The ruling decider is not exactly Peter Archibong. "
              "A lane cannot rule its own gap away.")
        ok = False
    ruling_date = _parse_date(ruling.get("date"))
    if ruling_date is None:
        _fail(failures, mechanism_id, "ruling_date_invalid",
              "The ruling date does not parse as a date.")
        ok = False
    elif ruling_date > today:
        _fail(failures, mechanism_id, "ruling_date_future",
              "The ruling date is in the future, so the ruling "
              "cannot cover this board.")
        ok = False
    generation_date = _parse_date(
        str(ledger.get("generation_id") or "")[:10])
    if generation_date is None:
        _fail(failures, mechanism_id,
              "ruling_generation_undated",
              "The generation identifier %r carries no parseable "
              "date at its head, so the ruling date floor cannot "
              "be checked and the ruling cannot excuse this "
              "board. Generation identifiers are dated, and a "
              "ruling on an undated one refuses."
              % (ledger.get("generation_id"),))
        ok = False
    if ruling_date is not None and generation_date is not None \
            and ruling_date < generation_date:
        _fail(failures, mechanism_id,
              "ruling_date_before_generation",
              "The ruling is dated %s and the generation it "
              "names is dated %s. A ruling cannot name a "
              "generation before that generation exists."
              % (ruling_date.isoformat(),
                 generation_date.isoformat()))
        ok = False
    scope = str(ruling.get("scope") or "")
    generation = str(ledger.get("generation_id") or "")
    words = re.findall(r"[a-z0-9_-]+", scope.lower())
    meaningful = len(words) >= 5 and bool(
        {"generation", "board", "gap", "ships", "ship", "disclosed",
         "disclose", "cover", "covers", "covered", "applies"}
        & set(words))
    bounded = bool(generation) and bool(re.search(
        r"(?<![A-Za-z0-9_-])" + re.escape(generation)
        + r"(?![A-Za-z0-9_-])", scope))
    structured = ruling.get("generation_id")
    bound = meaningful and (
        structured == generation
        or (structured is None and bounded))
    # Negation and voiding words are judged clause-wide. The one
    # named exception is the honest disclosure phrase "not done"
    # or "never done", with or without "counted as" between, and
    # it counts only as a trailing clause at the end of the
    # scope. The exact separator set before it is comma,
    # semicolon, colon, full stop plus space, the word "and",
    # or opening parenthesis, with an optional closing
    # parenthesis and final full stop after it. Dash-separated,
    # hyphenated not-done, counted as not done and is not done
    # shapes refuse fail-closed and are rewordable with a comma.
    # Inserted into a
    # verb phrase or mid-scope it erases nothing and the negation
    # word itself refuses. A scope saying the ruling is void,
    # inapplicable, fails to cover, leaves the gap exempt or
    # outside the ruling, or refuses to apply never excuses zero
    # consumed, however long the clause around the voiding word.
    scope_checked = re.sub(
        r"(?:[,;:]\s*|\.\s+|\s+and\s+|\(\s*)"
        r"(?:not|never)\s+(?:counted\s+as\s+)?done"
        r"\s*\)?\s*\.?\s*$",
        "", scope.lower())
    negated = bool(re.search(
        r"\b(not|no|never|without|excluded|excludes|excluding|"
        r"doesn't|does not|isn't|is not|cannot|can't|won't|"
        r"void|voided|inapplicable|unapplicable|non-applicable|"
        r"fails|fail|failed|failing|exempt|exemption|outside|"
        r"refuse|refuses|refused|refusal|uncovered|invalid|"
        r"revoked|withdrawn|annulled|cancelled|canceled|"
        r"superseded|lapsed|expired|inoperative|ineffective|"
        r"null)\b",
        scope_checked))
    if negated or not bound:
        _fail(failures, mechanism_id, "ruling_scope_unbound",
              "The ruling scope does not affirmatively name this "
              "generation as a bounded token or structured field "
              "in meaningful words, so it does not cover this "
              "board. A negated or substring scope never counts.")
        ok = False
    expiry = _parse_date(ruling.get("expiry")
                         or ruling.get("review_date"))
    if expiry is None:
        _fail(failures, mechanism_id, "ruling_expiry_invalid",
              "The ruling has no readable expiry or review date.")
        ok = False
    elif expiry < today:
        _fail(failures, mechanism_id, "ruling_expired",
              "The ruling expired before today in Nigerian time, "
              "so zero consumed stands unexcused.")
        ok = False
    elif expiry > today + timedelta(days=366):
        _fail(failures, mechanism_id, "ruling_expiry_too_far",
              "The ruling expiry is more than a year ahead. A "
              "ruling for one generation carries a near review "
              "date, never an open-ended pass.")
        ok = False
    return ok


def _check_counts(row, mechanism_id, failures):
    counts = _record(row.get("counts"))
    if not str(row.get("unit") or "").strip():
        _fail(failures, mechanism_id, "unit_missing",
              "The counts carry no unit, so the denominator "
              "cannot be read. Name what one count means.")
    for field in COUNT_FIELDS:
        if field not in counts:
            _fail(failures, mechanism_id, "count_missing",
                  "The counts have no %s layer." % field)
        elif not _is_count(counts[field]):
            _fail(failures, mechanism_id, "count_invalid",
                  "The %s count is not a whole number at or above "
                  "zero." % field)
    for earlier, later in zip(CHAIN, CHAIN[1:]):
        if _is_count(counts.get(earlier)) \
                and _is_count(counts.get(later)) \
                and counts[later] > counts[earlier]:
            _fail(failures, mechanism_id, "count_chain_broken",
                  "%s is %d and %s before it is %d. A later layer "
                  "cannot hold more than the layer before it."
                  % (later, counts[later], earlier, counts[earlier]))
    requeries = counts.get("requeries", 0)
    if not _is_count(requeries):
        _fail(failures, mechanism_id, "count_invalid",
              "The requeries count is not a whole number at or "
              "above zero.")
        requeries = 0
    if requeries:
        source = row.get("requeries_source")
        if not isinstance(source, dict) \
                or not str(source.get("path") or "").strip() \
                or not str(source.get("field") or "").strip() \
                or not _is_hash(source.get("sha256")):
            _fail(failures, mechanism_id, "requeries_source_missing",
                  "Requeries are named without a census artefact "
                  "path, field and sha256. The gate reads the "
                  "requery count from that census field, never "
                  "from the count alone.")
    if _is_count(counts.get("gap")) and _is_count(counts.get("queried")) \
            and counts["queried"] > counts["gap"] + requeries:
        _fail(failures, mechanism_id, "queried_exceeds_gap",
              "Queried is %d, gap is %d and named requeries are "
              "%d. Queries cannot exceed the gap they fill plus "
              "named requeries."
              % (counts["queried"], counts["gap"], requeries))
    if _is_count(counts.get("gap")) \
            and _is_count(counts.get("consumed")) \
            and _is_count(counts.get("missing")) \
            and counts["missing"] != counts["gap"] - counts["consumed"]:
        _fail(failures, mechanism_id, "missing_denominator_broken",
              "Missing is %d, gap is %d and consumed is %d. "
              "Missing must equal gap minus consumed, in the "
              "named unit."
              % (counts["missing"], counts["gap"],
                 counts["consumed"]))
    return counts


def _trace_proof_shaped(row):
    trace = row.get("caller_trace")
    if not isinstance(trace, dict):
        return False
    path = trace.get("production_path")
    return bool(str(trace.get("entrypoint") or "").strip()) \
        and isinstance(path, list) and bool(path) \
        and all(isinstance(step, str) and step.strip()
                for step in path) \
        and trace.get("evidence_kind") in ("runtime_trace",
                                           "import_graph") \
        and _is_hash(trace.get("evidence_sha256"))


def _artefact_proof_shaped(row):
    artefact = row.get("artefact")
    return isinstance(artefact, dict) \
        and bool(str(artefact.get("path") or "").strip()) \
        and bool(str(artefact.get("field") or "").strip()) \
        and _is_hash(artefact.get("sha256")) \
        and _is_scalar(artefact.get("readback_value"))


def _reflection_proof_shaped(row):
    reflection = row.get("board_reflection")
    return isinstance(reflection, dict) \
        and bool(str(reflection.get("artefact") or "").strip()) \
        and bool(str(reflection.get("field") or "").strip()) \
        and _is_hash(reflection.get("sha256")) \
        and _is_reflection_value(reflection.get("value"))


def _mutation_proof_shaped(row):
    control = row.get("mutation_control")
    if not isinstance(control, dict):
        return False
    return all(str(control.get(field) or "").strip()
               for field in ("kind", "target", "expected_effect",
                             "observed_effect",
                             "replay_artefact")) \
        and control.get("kind") in ("removal", "mutation") \
        and _is_hash(control.get("replay_sha256")) \
        and _is_hash(control.get("before_sha256")) \
        and _is_hash(control.get("after_sha256")) \
        and control.get("before_sha256") != control.get("after_sha256") \
        and control.get("passed") is True \
        and str(control.get("observed_effect") or "").strip().lower() \
        not in ("", "no change", "nothing changed")


def _absent_proof_fields(row):
    """Absent means not proof-shaped, partial junk included."""
    shaped = {
        "caller_trace": _trace_proof_shaped(row),
        "artefact": _artefact_proof_shaped(row),
        "board_reflection": _reflection_proof_shaped(row),
        "mutation_control": _mutation_proof_shaped(row),
    }
    return [field for field in PROOF_FIELDS if not shaped[field]]


def _check_proof_fields(row, mechanism_id, failures):
    trace = _record(row.get("caller_trace"))
    path = trace.get("production_path")
    if not str(trace.get("entrypoint") or "").strip() \
            or not isinstance(path, list) or not path \
            or not all(isinstance(step, str) and step.strip()
                       for step in path):
        _fail(failures, mechanism_id, "caller_trace_missing",
              "No caller trace names an entrypoint and a "
              "production path, so nothing proves the mechanism "
              "is called.")
    elif trace.get("evidence_kind") not in ("runtime_trace",
                                            "import_graph") \
            or not _is_hash(trace.get("evidence_sha256")):
        _fail(failures, mechanism_id, "caller_trace_evidence_missing",
              "The caller trace carries no evidence kind and hash. "
              "Asserted paths are not a trace.")

    artefact = _record(row.get("artefact"))
    if not str(artefact.get("path") or "").strip() \
            or not str(artefact.get("field") or "").strip():
        _fail(failures, mechanism_id, "artefact_field_missing",
              "No artefact path and field name where the value "
              "lands.")
    elif not _is_hash(artefact.get("sha256")) \
            or not _is_scalar(artefact.get("readback_value")):
        _fail(failures, mechanism_id, "artefact_hash_missing",
              "The artefact carries no sha256 and readback value, "
              "so the field claim cannot be checked against the "
              "frozen bytes.")

    reflection = _record(row.get("board_reflection"))
    if not str(reflection.get("artefact") or "").strip() \
            or not str(reflection.get("field") or "").strip():
        _fail(failures, mechanism_id, "board_reflection_missing",
              "No board artefact and field name where the reader "
              "sees the value.")
    elif not _is_reflection_value(reflection.get("value")):
        _fail(failures, mechanism_id, "board_reflection_null",
              "The board reflection value is empty, zero or "
              "false. The value was computed and never reached "
              "the board.")
    elif not _is_hash(reflection.get("sha256")):
        _fail(failures, mechanism_id, "board_reflection_hash_missing",
              "The board reflection carries no artefact sha256, "
              "so the reader value cannot be checked against "
              "the frozen board bytes.")

    control = row.get("mutation_control")
    if not isinstance(control, dict):
        _fail(failures, mechanism_id, "mutation_control_missing",
              "No mutation or removal control is recorded, so "
              "consumption is claimed and not proven.")
        return
    for field in ("kind", "target", "expected_effect",
                  "observed_effect"):
        if not str(control.get(field) or "").strip():
            _fail(failures, mechanism_id,
                  "mutation_control_field_missing",
                  "The mutation control is missing its %s." % field)
    if control.get("kind") not in ("removal", "mutation"):
        _fail(failures, mechanism_id, "mutation_control_kind",
              "The control kind must be removal or mutation.")
    if not str(control.get("replay_artefact") or "").strip() \
            or not _is_hash(control.get("replay_sha256")) \
            or not _is_hash(control.get("before_sha256")) \
            or not _is_hash(control.get("after_sha256")):
        _fail(failures, mechanism_id, "mutation_replay_hash_missing",
              "The mutation control carries no replay artefact "
              "hash and before and after hashes. An observed "
              "effect in words alone is an assertion.")
    elif control["before_sha256"] == control["after_sha256"]:
        _fail(failures, mechanism_id, "mutation_control_failed",
              "Before and after hashes are identical, so removing "
              "the value moved nothing.")
    if control.get("passed") is not True \
            or str(control.get("observed_effect") or "").strip() \
            .lower() in ("", "no change", "nothing changed"):
        _fail(failures, mechanism_id, "mutation_control_failed",
              "Removing or mutating the value did not move the "
              "output, so the value is not consumed.")


def _check_row(row, ledger, today, failures):
    mechanism_id = _mechanism_id(row)
    if not mechanism_id:
        _fail(failures, "", "mechanism_id_missing",
              "A ledger row has no mechanism name.")
        return "failed", []
    before = len(failures)

    claimed = row.get("claimed_done")
    if "claimed_done" in row and not isinstance(claimed, bool):
        _fail(failures, mechanism_id, "claimed_done_not_boolean",
              "claimed_done must be a real boolean. A string "
              "that reads false is not a stage record.")

    if row.get("generation_id") != ledger.get("generation_id"):
        _fail(failures, mechanism_id, "generation_mismatch",
              "The row binds generation %r and the ledger binds %r."
              % (row.get("generation_id"), ledger.get("generation_id")))
    if row.get("head") != ledger.get("head"):
        _fail(failures, mechanism_id, "head_mismatch",
              "The row binds head %r and the ledger binds %r."
              % (row.get("head"), ledger.get("head")))

    counts = _check_counts(row, mechanism_id, failures)
    consumed = counts.get("consumed")
    status = row.get("status")
    if status not in STATUS_WORDS:
        _fail(failures, mechanism_id, "status_unknown",
              "Status %r is not in the agreed vocabulary." % (status,))

    ruled = False
    if _is_count(consumed) and consumed == 0:
        ruled = _ruling_valid(row, mechanism_id, ledger, today,
                              failures)
        if ruled and (claimed is True or status == "consumed_proven"):
            _fail(failures, mechanism_id, "ruled_row_claimed_done",
                  "A ruled zero-consumed row is disclosed, never "
                  "done.")
            ruled = False
        if ruled and not str(row.get("disclosed_sentence")
                             or "").strip():
            _fail(failures, mechanism_id, "disclosed_sentence_missing",
                  "A ruled row needs the reader sentence that "
                  "discloses the gap on the board.")
            ruled = False
        if not ruled:
            _fail(failures, mechanism_id, "zero_consumed",
                  "Consumed is zero and no complete live Peter "
                  "ruling for this exact row and generation is "
                  "recorded. The gate fails.")
    elif "ruling" in row:
        _ruling_valid(row, mechanism_id, ledger, today, failures)

    if ruled:
        absent = _absent_proof_fields(row)
        if len(failures) > before:
            return "failed", absent
        return "ruled", absent

    if status in STATUS_WORDS and status != "consumed_proven":
        _fail(failures, mechanism_id, "status_not_done",
              "Status %s is a stage, not done. Done requires "
              "consumed_proven outright, claimed or not." % status)
    if status == "consumed_proven" and claimed is False:
        _fail(failures, mechanism_id, "claimed_done_contradiction",
              "Status claims consumed_proven and claimed_done "
              "says false. The row contradicts itself.")
    _check_proof_fields(row, mechanism_id, failures)

    if len(failures) > before:
        return "failed", []
    return "done", []


def check_consumption_ledger(ledger, expected_generation_id=None,
                             expected_head=None,
                             _today_for_tests=None):
    """Judge one consumption ledger. Returns a plain verdict dict.

    expected_generation_id and expected_head come from the board
    generation record, supplied by the gate caller. Both are
    mandatory: without the pair there is no gate verdict. The
    judging date is the Nigerian date taken internally. There is
    no caller today argument, so a caller cannot revive an
    expired ruling by choosing the clock. _today_for_tests is a
    private test-only seam for replay tests and wiring must
    never pass it; wiring review greps for _today_for_tests
    outside tests. This judges the ledger record only. Booking
    permission
    needs verify_consumption_gate reading the files on disk.
    """
    failures = []
    today = _today_for_tests if _today_for_tests is not None \
        else _today_lagos()
    if not isinstance(ledger, dict) or ledger.get("schema") != SCHEMA:
        _fail(failures, "", "schema_mismatch",
              "The ledger schema is not %s." % SCHEMA)
        return {"passed": False, "done": [], "ruled": [],
                "ruled_absent_proof_fields": {},
                "failures": failures}
    for field in ("generation_id", "head"):
        if not str(ledger.get(field) or "").strip():
            _fail(failures, "", "ledger_binding_missing",
                  "The ledger does not bind its %s." % field)
    if not str(expected_generation_id or "").strip() \
            or not str(expected_head or "").strip():
        _fail(failures, "", "expected_binding_missing",
              "The caller did not supply the expected generation "
              "and head pair from the board generation record. "
              "A ledger binding only to itself is not a gate "
              "verdict.")
    else:
        if ledger.get("generation_id") != expected_generation_id:
            _fail(failures, "", "expected_generation_mismatch",
                  "The ledger binds generation %r and the board "
                  "generation record binds %r."
                  % (ledger.get("generation_id"),
                     expected_generation_id))
        if ledger.get("head") != expected_head:
            _fail(failures, "", "expected_head_mismatch",
                  "The ledger binds head %r and the board "
                  "generation record binds %r."
                  % (ledger.get("head"), expected_head))
    _check_stamp(ledger, failures)
    rows = ledger.get("rows")
    if not isinstance(rows, list) or not rows:
        _fail(failures, "", "rows_missing",
              "The ledger has no mechanism rows.")
        rows = []
    seen = set()
    done, ruled, ruled_absent = [], [], {}
    for row in rows:
        if not isinstance(row, dict):
            _fail(failures, "", "row_invalid",
                  "A ledger row is not a record.")
            continue
        mechanism_id = _mechanism_id(row)
        if mechanism_id and mechanism_id in seen:
            _fail(failures, mechanism_id, "mechanism_duplicated",
                  "The mechanism appears twice in one ledger.")
            continue
        seen.add(mechanism_id)
        verdict, absent = _check_row(row, ledger, today, failures)
        if verdict == "done":
            done.append(mechanism_id)
        elif verdict == "ruled":
            ruled.append(mechanism_id)
            ruled_absent[mechanism_id] = absent
    if failures:
        # A failed verdict forwards nothing a consumer can quote
        # as done or ruled without the failure beside it.
        done, ruled, ruled_absent = [], [], {}
    return {"passed": not failures, "done": done, "ruled": ruled,
            "ruled_absent_proof_fields": ruled_absent,
            "failures": failures}



_MISSING = object()


def _gate_file(run_dir, relative, mechanism_id, failures, label):
    """Read one run-folder file. Paths never escape the folder."""
    if not isinstance(relative, str) or not relative.strip() \
            or os.path.isabs(relative):
        _fail(failures, mechanism_id, "gate_path_outside_run_folder",
              "The %s path %r is not a relative run-folder path."
              % (label, relative))
        return None, None
    root = os.path.realpath(run_dir)
    path = os.path.realpath(os.path.join(root, relative))
    if os.path.commonpath([root, path]) != root:
        _fail(failures, mechanism_id, "gate_path_outside_run_folder",
              "The %s path %r leaves the run folder."
              % (label, relative))
        return None, None
    try:
        with open(path, "rb") as handle:
            return path, handle.read()
    except FileNotFoundError:
        _fail(failures, mechanism_id, "gate_file_missing",
              "The %s file %s is missing from the run folder, so "
              "its claimed hash proves nothing." % (label, relative))
    except OSError as error:
        _fail(failures, mechanism_id, "gate_file_unreadable",
              "The %s file %s could not be read: %s."
              % (label, relative, error))
    return None, None


def _verify_gate_hash(run_dir, relative, claimed, mechanism_id,
                      failures, verified, label):
    path, raw = _gate_file(run_dir, relative, mechanism_id,
                           failures, label)
    if raw is None:
        return None
    actual = hashlib.sha256(raw).hexdigest()
    verified[relative] = actual
    if claimed != actual:
        _fail(failures, mechanism_id, "gate_hash_mismatch",
              "The %s file %s hashes to %s on disk and the ledger "
              "claims %r. The gate recomputes hashes from frozen "
              "files, so an invented hash refuses."
              % (label, relative, actual, claimed))
    return raw


def _extract_field(document, field):
    current = document
    for part in str(field or "").split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isascii() and part.isdigit() \
                and len(part) <= 10 and int(part) < len(current):
            current = current[int(part)]
        else:
            return _MISSING
    return current


def _verify_gate_json_value(run_dir, relative, claimed_hash, field,
                            claimed_value, mechanism_id, failures,
                            verified, label, mismatch_code):
    raw = _verify_gate_hash(run_dir, relative, claimed_hash,
                            mechanism_id, failures, verified, label)
    if raw is None:
        return
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        document = _MISSING
    actual = _extract_field(document, field) \
        if document is not _MISSING else _MISSING
    if actual is _MISSING or not _exact_equal(actual, claimed_value):
        _fail(failures, mechanism_id, mismatch_code,
              "The %s field %s in %s reads %r on disk and the "
              "ledger claims %r. The gate extracts the value "
              "itself, so a copied claim refuses."
              % (label, field, relative,
                 None if actual is _MISSING else actual,
                 claimed_value))


def _json_document(raw):
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, AttributeError,
            RecursionError):
        return _MISSING


IDENTITY_FIELDS = ("artefact_path", "artefact_field",
                   "reflection_artefact", "reflection_field")


def _identity_entry_faults(mechanism_id, entry):
    """Plain fault sentences for one identity entry, or empty.

    A null, empty, partial or wrongly shaped entry pins nothing
    or only part of the identity, and an unknown field means
    the caller built the entry to a different contract. Every
    fault names the fields involved so the refusal is fixable
    without reading the checker.
    """
    if entry is None:
        return ["does not pin %s as non-empty strings. A null "
                "entry pins nothing and never reads pinned, so "
                "the entry must name artefact path and field and "
                "reflection artefact and field in full"
                % ", ".join(IDENTITY_FIELDS)]
    if not isinstance(entry, dict):
        return ["is not a record naming artefact and reflection "
                "path and field"]
    faults = []
    missing = [name for name in IDENTITY_FIELDS
               if not isinstance(entry.get(name), str)
               or not entry.get(name).strip()]
    if missing:
        faults.append(
            "does not pin %s as non-empty strings. A partial "
            "identity pin leaves the rest unpinned and never "
            "reads verified, so the entry must name artefact "
            "path and field and reflection artefact and field "
            "in full" % ", ".join(missing))
    unknown = sorted(str(name) for name in entry
                     if name not in IDENTITY_FIELDS)
    if unknown:
        faults.append(
            "carries unknown field %s beside the four pinned "
            "identity values, so the entry was built to a "
            "different contract than the gate checks"
            % ", ".join(unknown))
    return faults


def _validate_extra_identity_entries(expected, ledger_ids, failures):
    """Validate mapping entries for mechanisms outside the ledger.

    Every entry the caller supplies is checked, so a junk,
    empty or null entry for another mechanism refuses by name
    instead of riding beside a full pin for the ledger rows.
    Entries for ledger mechanisms are validated with their row.
    """
    if not isinstance(expected, dict):
        return
    for mechanism_id, entry in expected.items():
        if mechanism_id in ledger_ids:
            continue
        if not isinstance(mechanism_id, str) \
                or not mechanism_id.strip():
            _fail(failures, "", "gate_expected_identity_invalid",
                  "The caller expected proof identity carries an "
                  "entry keyed by %r, which names no mechanism, "
                  "so that entry pins nothing the gate can "
                  "check." % (mechanism_id,))
            continue
        for fault in _identity_entry_faults(mechanism_id, entry):
            _fail(failures, mechanism_id,
                  "gate_expected_identity_invalid",
                  "The caller expected proof identity for %s %s."
                  % (mechanism_id, fault))


def _check_expected_identity(row, mechanism_id, expected, failures):
    """Caller-pinned artefact and reflection identity for one row.

    expected maps mechanism_id to artefact_path, artefact_field,
    reflection_artefact and reflection_field. Every entry must
    carry all four pinned values as non-empty strings. A null,
    empty or partial entry refuses as
    gate_expected_identity_invalid naming the missing fields,
    so a caller that builds the mapping incompletely never
    gets a pass that reads pinned. A row pointing at any other
    path or field refuses, so a self-authored packet cannot
    rename its way to done. Returns True when an entry exists
    for this mechanism.
    """
    if expected is None:
        return False
    if not isinstance(expected, dict):
        _fail(failures, mechanism_id, "gate_expected_identity_invalid",
              "The caller expected proof identity is not a record "
              "keyed by mechanism, so no identity pin can be "
              "checked.")
        return False
    if mechanism_id not in expected:
        return False
    entry = expected[mechanism_id]
    faults = _identity_entry_faults(mechanism_id, entry)
    if faults:
        for fault in faults:
            _fail(failures, mechanism_id,
                  "gate_expected_identity_invalid",
                  "The caller expected proof identity for %s %s."
                  % (mechanism_id, fault))
        return True
    artefact = _record(row.get("artefact"))
    reflection = _record(row.get("board_reflection"))
    for label, claimed, pinned in (
            ("artefact path", artefact.get("path"),
             entry.get("artefact_path")),
            ("artefact field", artefact.get("field"),
             entry.get("artefact_field")),
            ("board reflection artefact", reflection.get("artefact"),
             entry.get("reflection_artefact")),
            ("board reflection field", reflection.get("field"),
             entry.get("reflection_field"))):
        if claimed != pinned:
            _fail(failures, mechanism_id,
                  "gate_expected_identity_mismatch",
                  "The %s is %r and the caller pins %r for %s. "
                  "The mechanism must reflect in the artefact "
                  "and field the caller names, never in a field "
                  "the packet author chose."
                  % (label, claimed, pinned, mechanism_id))
    return True


def _verify_trace_evidence(run_dir, row, mechanism_id, failures,
                           verified, required):
    """Returns True when carried trace proof could not be verified."""
    trace = _record(row.get("caller_trace"))
    if not required and not _trace_proof_shaped(row):
        return False
    if not str(trace.get("evidence_artefact") or "").strip():
        if required:
            _fail(failures, mechanism_id,
                  "gate_evidence_artefact_missing",
                  "The caller trace names no evidence artefact, "
                  "so the gate cannot recompute its hash from "
                  "disk.")
            return False
        return True
    raw = _verify_gate_hash(
        run_dir, trace.get("evidence_artefact"),
        trace.get("evidence_sha256"), mechanism_id, failures,
        verified, "caller trace evidence")
    if raw is None:
        return False
    document = _json_document(raw)
    if not isinstance(document, dict) \
            or document.get("entrypoint") != trace.get("entrypoint") \
            or document.get("production_path") \
            != trace.get("production_path"):
        _fail(failures, mechanism_id,
              "gate_trace_evidence_schema_invalid",
              "The caller trace evidence artefact %s does not "
              "name this entrypoint and production path. An "
              "unrelated file with a correct hash is not a "
              "trace of this mechanism."
              % trace.get("evidence_artefact"))
    return False


def _verify_mutation_evidence(run_dir, row, mechanism_id, failures,
                              verified, required):
    """Returns True when carried mutation proof is unverifiable.

    Replay content schema: a JSON record naming mechanism_id,
    kind and target matching the control, passed true, and
    before_value and after_value that differ and equal the target
    field extracted from the before and after artefacts. An
    arbitrary file with a correct hash is not a replay.
    """
    control = _record(row.get("mutation_control"))
    if not required and not _mutation_proof_shaped(row):
        return False
    raws = {}
    unverifiable = False
    for path_field, hash_field, label in (
            ("replay_artefact", "replay_sha256", "mutation replay"),
            ("before_artefact", "before_sha256", "mutation before"),
            ("after_artefact", "after_sha256", "mutation after")):
        if not str(control.get(path_field) or "").strip():
            if required:
                _fail(failures, mechanism_id,
                      "gate_mutation_artefact_missing",
                      "The mutation control names no %s artefact, "
                      "so the gate cannot recompute its hash "
                      "from disk." % label)
            else:
                unverifiable = True
            continue
        raws[path_field] = _verify_gate_hash(
            run_dir, control.get(path_field),
            control.get(hash_field), mechanism_id, failures,
            verified, label)
    if raws.get("replay_artefact") is None:
        return unverifiable
    replay = _json_document(raws["replay_artefact"])
    reasons = []
    if not isinstance(replay, dict):
        reasons.append("the replay artefact is not a JSON record")
        replay = {}
    if replay.get("mechanism_id") != mechanism_id:
        reasons.append("it does not name this mechanism")
    if replay.get("kind") != control.get("kind"):
        reasons.append("its kind does not match the control")
    if replay.get("target") != control.get("target"):
        reasons.append("its target does not match the control")
    if replay.get("passed") is not True:
        reasons.append("it does not record passed true")
    for value_field, artefact_field in (
            ("before_value", "before_artefact"),
            ("after_value", "after_artefact")):
        if value_field not in replay:
            reasons.append("it carries no %s" % value_field)
            continue
        value = replay[value_field]
        if value is not None and not _is_scalar(value):
            reasons.append("its %s is not a single value"
                           % value_field)
            continue
        raw = raws.get(artefact_field)
        if raw is not None:
            document = _json_document(raw)
            actual = _extract_field(document, control.get("target")) \
                if document is not _MISSING else _MISSING
            if actual is _MISSING or not _exact_equal(actual, value):
                reasons.append(
                    "its %s %r does not equal the target field "
                    "in the %s artefact" % (value_field, value,
                                            artefact_field))
    if "before_value" in replay and "after_value" in replay \
            and _exact_equal(replay["before_value"],
                             replay["after_value"]):
        reasons.append("before and after values are identical, "
                       "so removing the value moved nothing")
    if reasons:
        _fail(failures, mechanism_id,
              "gate_mutation_replay_schema_invalid",
              "The mutation replay artefact %s fails the replay "
              "content schema: %s."
              % (control.get("replay_artefact"),
                 "; ".join(reasons)))
    return unverifiable


def _verify_row_proof_at_gate(run_dir, row, mechanism_id, failures,
                              verified, expected_identity, required):
    """Verify carried proof fields from disk for one row.

    Required rows are done claims: every field must verify.
    Ruled rows are disclosed gaps: any proof-shaped field they
    carry is verified the same way, and a carried field the gate
    cannot verify is returned so the verdict lists it absent
    under the ruling instead of present.
    """
    _check_expected_identity(row, mechanism_id, expected_identity,
                             failures)
    unverified = []
    if _verify_trace_evidence(run_dir, row, mechanism_id, failures,
                              verified, required):
        unverified.append("caller_trace")
    artefact = _record(row.get("artefact"))
    if required or _artefact_proof_shaped(row):
        _verify_gate_json_value(
            run_dir, artefact.get("path"), artefact.get("sha256"),
            artefact.get("field"), artefact.get("readback_value"),
            mechanism_id, failures, verified, "artefact readback",
            "gate_readback_mismatch")
    reflection = _record(row.get("board_reflection"))
    if required or _reflection_proof_shaped(row):
        _verify_gate_json_value(
            run_dir, reflection.get("artefact"),
            reflection.get("sha256"), reflection.get("field"),
            reflection.get("value"), mechanism_id, failures,
            verified, "board reflection",
            "gate_reflection_mismatch")
    if _verify_mutation_evidence(run_dir, row, mechanism_id,
                                 failures, verified, required):
        unverified.append("mutation_control")
    return unverified


def verify_consumption_gate(run_dir, expected_generation_id=None,
                            expected_head=None,
                            expected_producer=None,
                            expected_proof_identity=None,
                            _today_for_tests=None):
    """Gate verdict: ledger record plus files read back from disk.

    The ledger path is pinned to consumption_ledger.json beside
    board_generation.json in run_dir. The expected generation,
    head and producer identity are mandatory caller pins. The
    board generation record head is read back and compared when
    the record carries one, and its absence is named in the
    verdict notes when it does not. Every claimed hash is
    recomputed from the frozen file, artefact readback, board
    reflection and requeries values are extracted from the named
    JSON fields, caller trace evidence must name the entrypoint
    and production path, and mutation replay content must match
    the replay schema. Ruled rows are disclosed, never done, and
    any proof-shaped field a ruled row carries is verified the
    same way or listed absent under the ruling. The caller may
    pin expected_proof_identity, mapping each mechanism to the
    artefact path and field and reflection artefact and field it
    must reflect in; a done mechanism with no entry then refuses,
    and an entry missing any of the four pinned values as
    non-empty strings refuses as gate_expected_identity_invalid
    naming the missing fields. The judging date is the Nigerian
    date taken internally. There is no caller today argument.
    _today_for_tests is a private test-only seam and wiring must
    never pass it; wiring review greps for _today_for_tests
    outside tests. A forged stamp
    with invented hashes refuses here even when the record shape
    is perfect. verified_hashes is keyed by relative path, one
    entry per path, not one entry per claim; two rows claiming
    different hashes for one path both check against disk and
    the wrong claim refuses.
    """
    failures = []
    verified = {}
    ledger_path = os.path.join(str(run_dir or ""),
                               "consumption_ledger.json")
    result = {"passed": False, "done": [], "ruled": [],
              "ruled_absent_proof_fields": {}, "failures": failures,
              "ledger_path": ledger_path, "ledger_sha256": None,
              "board_head": None, "notes": [],
              "verified_hashes": verified,
              "verified_hashes_note":
                  "verified_hashes is keyed by relative path, "
                  "one entry per path, not one entry per claim. "
                  "Two rows claiming different hashes for one "
                  "path both check against disk and the wrong "
                  "claim refuses, so never read the map as one "
                  "entry per claim."}
    if not str(run_dir or "").strip():
        _fail(failures, "", "gate_run_folder_missing",
              "No run folder was supplied, so no frozen file can "
              "be read back.")
        return result
    board_path, board_raw = _gate_file(
        run_dir, "board_generation.json", "", failures,
        "board generation")
    if board_raw is None:
        # Rename the generic missing code: the pinned neighbour
        # file has its own named absence.
        for failure in failures:
            if failure["code"] == "gate_file_missing":
                failure["code"] = "gate_board_generation_missing"
    else:
        try:
            board = json.loads(board_raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            board = {}
        if not isinstance(board, dict):
            board = {}
        if str(expected_generation_id or "").strip() \
                and board.get("generation_id") \
                != expected_generation_id:
            _fail(failures, "", "expected_generation_mismatch",
                  "board_generation.json binds generation %r and "
                  "the caller expects %r."
                  % (board.get("generation_id"),
                     expected_generation_id))
        board_head = board.get("head")
        if board_head is None or not str(board_head).strip():
            result["notes"].append(
                "board_generation.json carries no head, so the "
                "expected head is checked against the ledger "
                "alone. The wiring producer should stamp the "
                "head into the board generation record.")
        else:
            result["board_head"] = board_head
            if str(expected_head or "").strip() \
                    and board_head != expected_head:
                _fail(failures, "", "expected_head_mismatch",
                      "board_generation.json binds head %r and "
                      "the caller expects %r. The expected pair "
                      "must come from the board generation "
                      "record, so a board record naming another "
                      "head refuses."
                      % (board_head, expected_head))
    path, raw = _gate_file(run_dir, "consumption_ledger.json", "",
                           failures, "consumption ledger")
    if raw is None:
        for failure in failures:
            if failure["code"] == "gate_file_missing" \
                    and "consumption_ledger" in failure["message"]:
                failure["code"] = "gate_ledger_missing"
        if not str(expected_generation_id or "").strip() \
                or not str(expected_head or "").strip():
            _fail(failures, "", "expected_binding_missing",
                  "The caller did not supply the expected "
                  "generation and head pair from the board "
                  "generation record.")
        return result
    result["ledger_path"] = path
    result["ledger_sha256"] = hashlib.sha256(raw).hexdigest()
    try:
        ledger = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        _fail(failures, "", "gate_ledger_unreadable",
              "The pinned consumption ledger could not be read: %s."
              % error)
        return result
    if not isinstance(ledger, dict):
        _fail(failures, "", "gate_ledger_unreadable",
              "The pinned consumption ledger is not a record.")
        return result

    record = check_consumption_ledger(
        ledger, expected_generation_id=expected_generation_id,
        expected_head=expected_head,
        _today_for_tests=_today_for_tests)
    failures.extend(record["failures"])

    stamp = _record(ledger.get("producer_stamp"))
    if not str(expected_producer or "").strip() \
            or stamp.get("producer") != expected_producer:
        _fail(failures, "", "producer_identity_mismatch",
              "The ledger stamp producer is %r and the caller "
              "pins %r. Producer identity is a caller pin, never "
              "whatever the ledger asserts."
              % (stamp.get("producer"), expected_producer))
    sources = stamp.get("generated_from")
    if isinstance(sources, list):
        for source in sources:
            if isinstance(source, dict):
                _verify_gate_hash(
                    run_dir, source.get("path"), source.get("sha256"),
                    "", failures, verified, "producer source")

    rows = ledger.get("rows")
    ledger_ids = {_mechanism_id(row)
                  for row in rows if isinstance(row, dict)} \
        if isinstance(rows, list) else set()
    _validate_extra_identity_entries(
        expected_proof_identity, ledger_ids, failures)
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        mechanism_id = _mechanism_id(row)
        counts = _record(row.get("counts"))
        source = row.get("requeries_source")
        if isinstance(source, dict) and source.get("path"):
            _verify_gate_json_value(
                run_dir, source.get("path"), source.get("sha256"),
                source.get("field"), counts.get("requeries"),
                mechanism_id, failures, verified, "census requeries",
                "gate_requeries_mismatch")
        if row.get("status") == "consumed_proven":
            if expected_proof_identity is not None \
                    and isinstance(expected_proof_identity, dict) \
                    and mechanism_id not in expected_proof_identity:
                _fail(failures, mechanism_id,
                      "gate_expected_identity_missing",
                      "The caller pins expected proof identity "
                      "per mechanism and names no entry for %s, "
                      "so this done claim has no pinned artefact "
                      "and reflection identity to check against."
                      % mechanism_id)
            _verify_row_proof_at_gate(
                run_dir, row, mechanism_id, failures, verified,
                expected_proof_identity, required=True)
        elif mechanism_id in record["ruled"]:
            # A ruled row is disclosed, never done. Any
            # proof-shaped field it carries is verified from
            # disk the same way, and a carried field the gate
            # cannot verify joins the absent list under the
            # ruling, so unverified proof never reads present.
            unverified = _verify_row_proof_at_gate(
                run_dir, row, mechanism_id, failures, verified,
                expected_proof_identity, required=False)
            if unverified:
                absent = record["ruled_absent_proof_fields"].setdefault(
                    mechanism_id, [])
                for field in PROOF_FIELDS:
                    if field in unverified and field not in absent:
                        absent.append(field)
                absent.sort(key=PROOF_FIELDS.index)

    if failures:
        result["done"] = []
        result["ruled"] = []
        result["ruled_absent_proof_fields"] = {}
    else:
        result["passed"] = True
        result["done"] = record["done"]
        result["ruled"] = record["ruled"]
        result["ruled_absent_proof_fields"] = \
            record["ruled_absent_proof_fields"]
    return result



def main(argv):
    if len(argv) not in (5, 6):
        print("Usage: consumption_proof.py RUN_DIR "
              "EXPECTED_GENERATION EXPECTED_HEAD EXPECTED_PRODUCER "
              "[EXPECTED_IDENTITY_JSON_FILE]")
        print("The gate reads the pinned consumption_ledger.json "
              "beside board_generation.json and recomputes every "
              "hash from disk. There is no standalone mode that "
              "prints a gate pass from the ledger record alone. "
              "The optional identity file is a JSON record "
              "mapping each mechanism to artefact_path, "
              "artefact_field, reflection_artefact and "
              "reflection_field, all four as non-empty strings. "
              "Without that identity pin a command line pass is "
              "never booking permission, because a self-authored "
              "packet can name its own artefact and field.")
        return 2
    identity = None
    if len(argv) == 6:
        try:
            with open(argv[5], encoding="utf-8") as handle:
                identity = json.load(handle)
        except (OSError, ValueError) as error:
            print("The expected identity pin file %r could not "
                  "be read as JSON: %s. No gate verdict is "
                  "printed without a readable identity mapping."
                  % (argv[5], error))
            return 2
        if not isinstance(identity, dict):
            print("The expected identity pin file %r does not "
                  "hold a JSON record mapping each mechanism to "
                  "its four pinned identity values. No gate "
                  "verdict is printed." % (argv[5],))
            return 2
    result = verify_consumption_gate(
        argv[1], expected_generation_id=argv[2],
        expected_head=argv[3], expected_producer=argv[4],
        expected_proof_identity=identity)
    for name in result["done"]:
        print("Done and consumed: %s." % name)
    for name in result["ruled"]:
        absent = ", ".join(
            result["ruled_absent_proof_fields"].get(name) or []) \
            or "none"
        print("Zero consumed, disclosed under a Peter ruling, "
              "not done: %s. Absent proof fields under the "
              "ruling: %s." % (name, absent))
    for note in result["notes"]:
        print("Note: %s" % note)
    for failure in result["failures"]:
        print("Fail %s: %s" % (failure["mechanism_id"] or "ledger",
                               failure["message"]))
    print("Consumption gate %s." % ("passed" if result["passed"]
                                   else "failed"))
    if identity is None:
        print("Note: no expected proof identity pin was "
              "supplied, so this command line result is never "
              "booking permission. Booking needs the wired gate "
              "caller supplying the full identity pin per "
              "mechanism.")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
