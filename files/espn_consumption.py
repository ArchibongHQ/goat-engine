#!/usr/bin/env python3
"""ESPN family consumption census: arrival is not use.

Purpose: prove, per fixture, whether the ESPN fixture discovery
family was only present on the event or was actually read by the
decision. The restored families ledger marks a family consumed
when a row is present. ESPN is a context family at weight zero,
outside the decision groups, so a present row can read consumed
while no verdict field carries it. This census closes that credit
gap for family 1 of the thirteen, in the lane 4368 order.

Inputs: events carrying restored_endpoint_context blocks, verdicts
keyed by Sportradar eventId, and optional ablation verdicts keyed
the same way. A verdict counts as reading ESPN only when it carries
the ESPN context row itself under restored_endpoint_context, status
present, with source and full timestamp retrieved time identical
to the event row, and a bounded structured value type strictly
equal to the event block value for the same eventId. Identity is
normalised before dedupe and in one index built once over the
whole verdicts mapping and once over the whole ablation mapping,
inside a named key budget, so a correct record inside the budget
is never hidden beyond a scan bound and a mapping past the budget
refuses by name instead of doing unbounded work. The index is
built only when a fixture reaches the join, never when there is
nothing to join. Every record under a duplicate normalised key is
considered and the record whose inside identity matches wins
over a wrong identity or null record. Truthy simulated shapes
refuse and claim their identity so no second row with that
identity counts. The claim scan reads identity and simulated
evidence by direct lookup and a whole stored mapping scan
with work proportional to input already in memory, so the
record field budget and container, stored key, field count,
or identity subclass shapes never hide a claim, and identity
padding of any length still claims the stripped core identity
without copying the padding.
Empty top level container values read absent,
and a malformed events, verdicts, or ablation container is a
named refusal noted once up front, even when no fixture reaches
that stage, never a silent zero under a false reason and never
counted again per fixture.

Outputs: counts arrived, present, joined, consumed, and affected
over the eligible fixture denominator, plus one named reason per
non-counted fixture from a closed list. Joined counts only when a
verdict record for the same eventId exists. Affected counts only
when a same fixture ablation verdict in accepted pick shape differs
from the real verdict in market, outcome, or probability. No
ablation means affected zero, named, never asserted. Simulated
fixtures, missing identities, and duplicate event rows are refused
and never counted twice. Simulated refusal mirrors the restored
families rule: the srl token or the word simulated in league,
tournament_name, category_name, or event_source text, beside the
home, away, and competition text and the flag shapes, with zero
width and format characters stripped before matching. Only exact
plain types count anywhere, so a hostile subclass shape fails
closed by name and never raises. Work is bounded by named
budgets for fixtures, mapping keys, record fields, and
canonical value nodes, and past a budget the census refuses by name instead of running
unbounded. No fixture is added. No network, no credential, no
booking.
"""

import math
import re
import unicodedata
from datetime import datetime

FAMILY = "espn_fixture_discovery"

REASON_NO_RECORD = "no lawful record acquired for this fixture yet"
REASON_NULL_VALUE = "value null"
REASON_WRONG_JOIN = "identity mismatch on Sportradar event identifier"
REASON_PRINT_ONLY = "print only, verdict did not read ESPN context"
REASON_ABLATION_NOT_RUN = "ablation not run"
REASON_ABLATION_MALFORMED = "ablation verdict malformed or wrong fixture"
REASON_SIMULATED = "simulated fixtures never enter the board"
REASON_DUPLICATE = "duplicate event row counted once"
REASON_NO_IDENTITY = "event identity missing or malformed"
REASON_MALFORMED_EVENT = "event row malformed"
REASON_EVENTS_CONTAINER = "events container malformed"
REASON_VERDICTS_CONTAINER = "verdicts container malformed"
REASON_ABLATION_CONTAINER = "ablation container malformed"
REASON_EVENTS_BUDGET = "events container exceeds fixture budget"
REASON_VERDICTS_KEY_BUDGET = "verdicts container exceeds key budget"
REASON_ABLATION_KEY_BUDGET = "ablation container exceeds key budget"

# Named work budgets. A board carries tens of fixtures and one
# verdict per fixture, so these bounds sit far above honest use
# and only refuse shapes that would do unbounded work.
MAX_EVENTS = 10000
MAX_INDEX_KEYS = 50000
MAX_VALUE_NODES = 4096
MAX_RECORD_FIELDS = 1024
# The simulated claim scan reads the whole stored mapping.
# Work is proportional to input already in memory, so no
# field count bound can stop the scan before the identity.
_CLAIM_FIELDS = frozenset({
    "eventId", "simulated", "is_simulated", "isSimulated",
    "home", "away", "league", "competition", "tournament_name",
    "category_name", "event_source"})

_CLOSED_ABSENT_REASONS = frozenset({REASON_NO_RECORD, REASON_NULL_VALUE})
_CLAIM_UNREADABLE = object()


def _safe_get(mapping, key):
    """Mapping read that fails closed on a hostile mapping.

    Only an exact plain dict reads, and keys match by exact plain
    text, so a hostile subclass mapping or a hostile stored key
    hash or equality never runs. A record past the named field
    budget reads as no field, so lookup work stays bounded.
    """
    if type(mapping) is not dict or len(mapping) > MAX_RECORD_FIELDS:
        return None
    for stored_key, value in mapping.items():
        if type(stored_key) is str and stored_key == key:
            return value
    return None


def _normalised_id(value):
    """Return the stripped event identity, or None when malformed."""
    if type(value) is not str or len(value) > 4096:
        return None
    text = value.strip()
    return text if text and len(text) <= 256 else None


def _plain_text(value, bound):
    """Copy text subclass content as plain text, or None.

    The copy uses the base text methods, so subclass strip,
    equality, and length overrides never run. The length bound
    is checked before the copy, so copy work stays bounded.
    """
    if type(value) is str:
        return value if len(value) <= bound else None
    if isinstance(value, str):
        try:
            if str.__len__(value) > bound:
                return None
            plain = str.__getitem__(value, slice(None))
        except Exception:
            return None
        if type(plain) is str:
            return plain
    return None


def _claim_scan(mapping, key):
    """Whole mapping scan for a claim field by plain key.

    A stored text subclass key is read by its underlying plain
    text, so raising or lying subclass equality never hides
    the field, however many plain fields precede it. Exact
    plain keys match the same way. Work is proportional to
    the stored mapping already in memory.
    """
    try:
        for stored_key, value in dict.items(mapping):
            plain_key = _plain_text(stored_key, 256)
            if plain_key is not None and plain_key == key:
                return value
    except Exception:
        pass
    return _CLAIM_UNREADABLE


def _claim_get(mapping, key):
    """Direct lookup for the simulated identity claim scan only.

    The plain record read hides every field past the field
    budget and refuses dict subclass containers, so a simulated
    row in either shape claimed nothing and its honest twin
    counted. This read goes straight to the underlying dict
    storage, bypassing subclass methods, so neither shape hides
    identity or simulated evidence. A hostile stored key whose
    equality raises, or a subclass stored key whose equality
    lies, falls back to a whole stored mapping scan matching
    underlying plain key text, and anything still unreadable
    returns a sentinel the simulated check refuses on, never
    a silent absent field.
    """
    if not isinstance(mapping, dict):
        return None
    try:
        value = dict.get(mapping, key)
    except Exception:
        return _claim_scan(mapping, key)
    if value is not None:
        return value
    # A lying subclass stored key reads absent above. Scan only
    # when a text subclass key is actually stored, so honest
    # records pay no scan for absent fields.
    try:
        key_types = set(map(type, dict.keys(mapping)))
    except Exception:
        return _CLAIM_UNREADABLE
    if any(kind is not str and issubclass(kind, str)
           for kind in key_types):
        scanned = _claim_scan(mapping, key)
        if scanned is not _CLAIM_UNREADABLE:
            return scanned
    return None


def _claim_id_from_raw(raw):
    """Return the stripped core identity a raw value claims.

    Padding of any length is scanned from both ends in
    bounded chunks, so a padded identity claims the same
    identity normalisation would read unpadded and no whole
    padded copy is made. A text subclass identity claims its
    underlying plain text, read through base text methods so
    subclass overrides never run. Work is proportional to
    padding already in memory.
    """
    if not isinstance(raw, str):
        return None
    try:
        length = str.__len__(raw)
        start = 0
        while start < length:
            chunk = str.__getitem__(
                raw, slice(start, min(start + 8192, length)))
            stripped = chunk.lstrip()
            if stripped:
                start += len(chunk) - len(stripped)
                break
            start += len(chunk)
        end = length
        while end > start:
            chunk_start = max(start, end - 8192)
            chunk = str.__getitem__(raw, slice(chunk_start, end))
            stripped = chunk.rstrip()
            if stripped:
                end = chunk_start + len(stripped)
                break
            end = chunk_start
        if end - start == 0 or end - start > 256:
            return None
        core = str.__getitem__(raw, slice(start, end))
    except Exception:
        return None
    return core if type(core) is str and core else None


def _claim_id(event):
    """Return the identity a simulated row claims, or None."""
    return _claim_id_from_raw(_claim_get(event, "eventId"))


def _subclass_claim_values(event):
    """Claim field values stored under text subclass keys.

    One whole stored mapping scan collects every such value,
    however many plain fields precede it, so a plain field
    beside a subclass field of the same name cannot hide
    simulated evidence or a second claimed identity. Work is
    proportional to input already in memory.
    """
    values = {}
    try:
        for stored_key, value in dict.items(event):
            if type(stored_key) is str:
                continue
            plain_key = _plain_text(stored_key, 256)
            if plain_key in _CLAIM_FIELDS:
                values.setdefault(plain_key, []).append(value)
    except Exception:
        pass
    return values


def _canonical_value(value, depth=0, budget=None):
    """Return a type strict canonical form, or None when refused.

    Only bounded structured shapes count, so hostile equality never
    runs, boolean never equals integer, and deep or huge values
    refuse instead of crashing or dressing as present. A top level
    empty string, a null, and an empty list, tuple, or dict read
    absent. Nested empty text and nested empty containers are
    data, and zero and false are real values. Only exact plain
    types count, so a hostile subclass never runs its methods,
    comparisons, or magnitude reads. A shared node budget bounds
    the whole traversal, so a shared reference value that expands
    without limit refuses instead of running unbounded.
    """
    if budget is None:
        budget = [MAX_VALUE_NODES]
    budget[0] -= 1
    if budget[0] < 0 or value is None or depth > 8:
        return None
    if type(value) is bool:
        return ("bool", value)
    if type(value) is int:
        return ("int", value) if abs(value) < 10 ** 18 else None
    if type(value) is float:
        return ("float", value) if math.isfinite(value) else None
    if type(value) is str:
        if len(value) > 4096 or (depth == 0 and not value.strip()):
            return None
        return ("str", value)
    if type(value) in (list, tuple):
        if len(value) > 256 or (depth == 0 and not value):
            return None
        items = []
        for item in value:
            canon = _canonical_value(item, depth + 1, budget)
            if canon is None and item is not None:
                return None
            items.append(canon)
        return ("seq", tuple(items))
    if type(value) is dict:
        if len(value) > 256 or (depth == 0 and not value):
            return None
        items = []
        for key, item in value.items():
            if type(key) is not str or len(key) > 256:
                return None
            canon = _canonical_value(item, depth + 1, budget)
            if canon is None and item is not None:
                return None
            items.append((key, canon))
        return ("map", tuple(sorted(items)))
    return None


def _is_simulated(event, get=_safe_get):
    """True when the fixture is simulated and must never count.

    Any flag shape outside the explicit false shapes refuses, so
    1, yes, and text 1 count beside boolean true and text true.
    Only exact plain flag types can read false, so a hostile
    subclass flag refuses instead of running its methods. The
    text check mirrors the restored families rule: the srl token
    or the word simulated in league, tournament_name,
    category_name, or event_source text refuses, beside the home,
    away, and competition text. Zero width and format characters
    are stripped and accents folded before matching, so a hidden
    character inside the word never slips past. Overlong text
    refuses, because honest fixture names are short and scanning
    unbounded text is unbounded work. The claim scan passes the
    direct lookup reader, so the same evidence is seen even when
    the plain record read would hide it.
    """
    for key in ("simulated", "is_simulated", "isSimulated"):
        flag = get(event, key)
        if flag is None or flag is False:
            continue
        if type(flag) in (int, float) and flag == 0:
            continue
        if type(flag) is str and len(flag) <= 64 \
                and flag.strip().lower() in ("", "false", "0", "no"):
            continue
        return True
    parts = []
    for key in ("home", "away", "league", "competition",
                "tournament_name", "category_name", "event_source"):
        value = get(event, key)
        if value is None:
            continue
        if type(value) is not str or len(value) > 4096:
            return True
        parts.append(value)
    text = unicodedata.normalize("NFKD", " ".join(parts))
    text = "".join(char for char in text
                   if unicodedata.category(char) != "Cf"
                   and not unicodedata.combining(char)).lower()
    return "simulated" in text \
        or "srl" in re.findall(r"[a-z0-9]+", text)


def _claim_info(event):
    """Return claimed identities and simulated evidence state.

    Computed once per event and reused by both census passes,
    so the subclass stored key scan runs once. Simulated
    evidence under a subclass stored key refuses the same way
    as evidence under a plain key, and every identity stored
    under either key shape is claimed.
    """
    if not isinstance(event, dict):
        return frozenset(), False
    subclass_values = _subclass_claim_values(event)
    claim_ids = set()
    plain_id = _claim_id(event)
    if plain_id is not None:
        claim_ids.add(plain_id)
    for raw in subclass_values.get("eventId", ()):
        claimed = _claim_id_from_raw(raw)
        if claimed is not None:
            claim_ids.add(claimed)
    simulated = _is_simulated(event, _claim_get) or any(
        _is_simulated({field: value}, _safe_get)
        for field, field_values in subclass_values.items()
        for value in field_values)
    return frozenset(claim_ids), simulated


def _espn_row(container):
    """Return the ESPN context row from a context block, or None.

    The container may be an event or a verdict. Both carry the row
    under restored_endpoint_context keyed by family name. Anything
    that is not a mapping reads as no row, never as a crash.
    """
    if type(container) is not dict:
        return None
    block = _safe_get(container, "restored_endpoint_context")
    if type(block) is not dict:
        return None
    row = _safe_get(block, FAMILY)
    return row if type(row) is dict else None


def _row_is_present(row):
    """True when a context row is present with a real value.

    A present block with a null, empty, or unbounded value counts
    absent, per the lane 4368 failing-first list.
    """
    status = _safe_get(row, "status")
    return type(row) is dict and type(status) is str \
        and status == "present" \
        and _canonical_value(_safe_get(row, "value")) is not None


def _provenance(row):
    """Return bound source and retrieved time, or None.

    Source must be bounded non-empty text. Retrieved time must be
    a full timestamp with a time part, so a date only value, an
    integer source, or a boolean time never dresses a row as
    provenanced.
    """
    source = _safe_get(row, "source")
    if type(source) is not str or len(source) > 256 \
            or not source.strip():
        return None
    retrieved = _safe_get(row, "retrieved_at")
    if type(retrieved) is not str or len(retrieved) > 64 \
            or not retrieved.strip():
        return None
    text = retrieved.strip()
    if ("T" not in text and " " not in text) or ":" not in text:
        return None
    parse_text = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        datetime.fromisoformat(parse_text)
    except ValueError:
        return None
    return (source.strip(), text)


def _verdict_read_espn(event_row, verdict):
    """True when the verdict carries the same ESPN row it decided on.

    Both rows must be present, provenance must be identical on the
    event row and the verdict row, and values must match type
    strictly in canonical form. A row printed in rationale text
    alone never reaches this check, because only the structured
    context field is read.
    """
    verdict_row = _espn_row(verdict)
    if not _row_is_present(event_row) \
            or not _row_is_present(verdict_row):
        return False
    event_prov = _provenance(event_row)
    if event_prov is None or event_prov != _provenance(verdict_row):
        return False
    return _canonical_value(_safe_get(verdict_row, "value")) == \
        _canonical_value(_safe_get(event_row, "value"))


def _pick_identity(verdict):
    """Return the comparable pick identity of a verdict, or None.

    Accepted shape only: market and outcome non-empty strings and
    probability a real number from 0 to 1. Anything else is
    malformed and can never prove affected.
    """
    if type(verdict) is not dict:
        return None
    market = _safe_get(verdict, "market")
    outcome = _safe_get(verdict, "outcome")
    probability = _safe_get(verdict, "probability")
    if type(market) is not str or len(market) > 256 \
            or not market.strip():
        return None
    if type(outcome) is not str or len(outcome) > 256 \
            or not outcome.strip():
        return None
    if type(probability) not in (int, float) \
            or not math.isfinite(probability) \
            or not 0 <= probability <= 1:
        return None
    return (market.strip(), outcome.strip(), probability)


def _mapping_or_empty(value):
    """Return value when it is a plain mapping, else empty."""
    return value if type(value) is dict else {}


def _normalised_index(mapping):
    """Index records by normalised identity key over the whole map.

    A key that differs only by surrounding whitespace still joins.
    Every record under a duplicate normalised key is considered:
    a record whose inside identity matches the key wins over a
    wrong identity or null record, and the first matching record
    wins, so a correct record is never hidden by an earlier
    duplicate or beyond a key scan cap. A lone wrong identity
    record stays indexed, so it still reads identity mismatch.
    Hostile iteration fails closed to an empty index.
    """
    index = {}
    ranks = {}
    if type(mapping) is not dict:
        return {}
    for key, record in mapping.items():
        event_id = _normalised_id(key)
        if event_id is None:
            continue
        if type(record) is dict and _normalised_id(
                _safe_get(record, "eventId")) == event_id:
            rank = 2
        elif record is not None:
            rank = 1
        else:
            rank = 0
        if rank > ranks.get(event_id, -1):
            index[event_id] = record
            ranks[event_id] = rank
    return index


def census_espn(events, verdicts_by_event_id=None,
                ablation_by_event_id=None):
    """Count ESPN arrived, present, joined, consumed, affected.

    Events are the eligible SportyBet Nigeria fixtures. Verdicts and
    ablation verdicts are mappings from eventId to verdict record.
    Every non-counted fixture carries one named reason from the
    closed list. The result never adds a fixture, never counts one
    fixture twice, and never claims affected without a same fixture
    ablation difference in accepted shape.
    """
    verdicts_over_budget = type(verdicts_by_event_id) is dict \
        and len(verdicts_by_event_id) > MAX_INDEX_KEYS
    ablation_over_budget = type(ablation_by_event_id) is dict \
        and len(ablation_by_event_id) > MAX_INDEX_KEYS
    verdicts_refused = verdicts_by_event_id is not None \
        and (type(verdicts_by_event_id) is not dict
             or verdicts_over_budget)
    ablation_refused = ablation_by_event_id is not None \
        and (type(ablation_by_event_id) is not dict
             or ablation_over_budget)
    # Indexes build lazily on first join, so a census with nothing
    # to join never pays whole mapping work.
    verdicts_index = None
    ablation_index = None
    container_refused = type(events) not in (list, tuple)
    events_over_budget = not container_refused \
        and len(events) > MAX_EVENTS
    if container_refused or events_over_budget:
        events = []
    counts = {"arrived": 0, "present": 0, "joined": 0,
              "consumed": 0, "affected": 0}
    reasons = {}
    eligible = 0
    refused_simulated = 0
    seen_event_ids = set()

    def note(reason):
        reasons[reason] = reasons.get(reason, 0) + 1

    if container_refused:
        note(REASON_EVENTS_CONTAINER)
    if events_over_budget:
        note(REASON_EVENTS_BUDGET)
    if verdicts_over_budget:
        note(REASON_VERDICTS_KEY_BUDGET)
    elif verdicts_refused:
        note(REASON_VERDICTS_CONTAINER)
    if ablation_over_budget:
        note(REASON_ABLATION_KEY_BUDGET)
    elif ablation_refused:
        note(REASON_ABLATION_CONTAINER)

    claim_infos = [_claim_info(event) for event in events]
    simulated_ids = set()
    for claim_ids, claim_simulated in claim_infos:
        if claim_simulated:
            simulated_ids.update(claim_ids)

    for event, (claim_ids, claim_simulated) in \
            zip(events, claim_infos):
        event_id = _normalised_id(_safe_get(event, "eventId")) \
            if type(event) is dict else None
        if claim_simulated or event_id in simulated_ids \
                or claim_ids & simulated_ids:
            if event_id is not None:
                seen_event_ids.add(event_id)
            seen_event_ids.update(claim_ids)
            refused_simulated += 1
            note(REASON_SIMULATED)
            continue
        if type(event) is not dict:
            note(REASON_MALFORMED_EVENT)
            continue
        if event_id is None:
            note(REASON_NO_IDENTITY)
            continue
        if event_id in seen_event_ids:
            note(REASON_DUPLICATE)
            continue
        seen_event_ids.add(event_id)
        eligible += 1
        row = _espn_row(event)
        status = _safe_get(row, "status")
        if row is None or type(status) is not str \
                or status != "present":
            reason = _safe_get(row, "reason") if row else None
            if type(reason) is not str or len(reason) > 128 \
                    or reason not in _CLOSED_ABSENT_REASONS:
                reason = REASON_NO_RECORD
            note(reason)
            continue
        counts["arrived"] += 1
        if _canonical_value(_safe_get(row, "value")) is None:
            note(REASON_NULL_VALUE)
            continue
        counts["present"] += 1
        if verdicts_index is None:
            verdicts_index = {} if verdicts_refused else \
                _normalised_index(
                    _mapping_or_empty(verdicts_by_event_id))
        verdict = verdicts_index.get(event_id)
        if verdict is None:
            if not verdicts_refused:
                note(REASON_PRINT_ONLY)
            continue
        if type(verdict) is not dict \
                or _normalised_id(_safe_get(verdict, "eventId")) \
                != event_id:
            note(REASON_WRONG_JOIN)
            continue
        counts["joined"] += 1
        if not _verdict_read_espn(row, verdict):
            note(REASON_PRINT_ONLY)
            continue
        counts["consumed"] += 1
        if ablation_index is None:
            ablation_index = {} if ablation_refused else \
                _normalised_index(
                    _mapping_or_empty(ablation_by_event_id))
        ablation = ablation_index.get(event_id)
        if ablation is None:
            if not ablation_refused:
                note(REASON_ABLATION_NOT_RUN)
            continue
        ablation_pick = _pick_identity(ablation)
        verdict_pick = _pick_identity(verdict)
        if type(ablation) is not dict \
                or _normalised_id(_safe_get(ablation, "eventId")) \
                != event_id \
                or ablation_pick is None or verdict_pick is None:
            note(REASON_ABLATION_MALFORMED)
        elif ablation_pick != verdict_pick:
            counts["affected"] += 1
    return {"family": FAMILY, "eligible": eligible,
            "refused_simulated": refused_simulated,
            "counts": counts, "reasons": reasons,
            "consumed_above_zero": counts["consumed"] > 0}
