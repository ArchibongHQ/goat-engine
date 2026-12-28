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
with no key cap, so a correct record is never hidden beyond a
scan bound. Every record under a duplicate normalised key is
considered and the record whose inside identity matches wins
over a wrong identity or null record. Truthy simulated shapes
refuse and claim their identity so no second row with that
identity counts, empty top level container values read absent,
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
and never counted twice. Hostile shapes fail closed, never crash.
No fixture is added. No network, no credential, no booking.
"""

import math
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

_CLOSED_ABSENT_REASONS = frozenset({REASON_NO_RECORD, REASON_NULL_VALUE})


def _safe_get(mapping, key):
    """Mapping read that fails closed on a hostile mapping."""
    try:
        return mapping.get(key)
    except Exception:
        return None


def _normalised_id(value):
    """Return the stripped event identity, or None when malformed."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text if text and len(text) <= 256 else None


def _canonical_value(value, depth=0):
    """Return a type strict canonical form, or None when refused.

    Only bounded structured shapes count, so hostile equality never
    runs, boolean never equals integer, and deep or huge values
    refuse instead of crashing or dressing as present. A top level
    empty string, a null, and an empty list, tuple, or dict read
    absent. Nested empty text and nested empty containers are
    data, and zero and false are real values.
    """
    if value is None or depth > 8:
        return None
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, int):
        return ("int", value) if abs(value) < 10 ** 18 else None
    if isinstance(value, float):
        return ("float", value) if math.isfinite(value) else None
    if isinstance(value, str):
        if len(value) > 4096 or (depth == 0 and not value.strip()):
            return None
        return ("str", value)
    if isinstance(value, (list, tuple)):
        if len(value) > 256 or (depth == 0 and not value):
            return None
        items = []
        for item in value:
            canon = _canonical_value(item, depth + 1)
            if canon is None and item is not None:
                return None
            items.append(canon)
        return ("seq", tuple(items))
    if isinstance(value, dict):
        if len(value) > 256 or (depth == 0 and not value):
            return None
        items = []
        for key in value:
            if not isinstance(key, str) or len(key) > 256:
                return None
            item = _safe_get(value, key)
            canon = _canonical_value(item, depth + 1)
            if canon is None and item is not None:
                return None
            items.append((key, canon))
        return ("map", tuple(sorted(items)))
    return None


def _is_simulated(event):
    """True when the fixture is simulated and must never count.

    Any flag shape outside the explicit false shapes refuses, so
    1, yes, and text 1 count beside boolean true and text true.
    The team and league text counts beside the flag.
    """
    for key in ("simulated", "is_simulated", "isSimulated"):
        flag = _safe_get(event, key)
        if flag is None or flag is False:
            continue
        if isinstance(flag, (int, float)) \
                and not isinstance(flag, bool) and flag == 0:
            continue
        if isinstance(flag, str) and flag.strip().lower() in \
                ("", "false", "0", "no"):
            continue
        return True
    text = " ".join(value for key in
                    ("home", "away", "league", "competition")
                    if isinstance((value := _safe_get(event, key)), str))
    return "simulated" in text.lower()


def _espn_row(container):
    """Return the ESPN context row from a context block, or None.

    The container may be an event or a verdict. Both carry the row
    under restored_endpoint_context keyed by family name. Anything
    that is not a mapping reads as no row, never as a crash.
    """
    if not isinstance(container, dict):
        return None
    block = _safe_get(container, "restored_endpoint_context")
    if not isinstance(block, dict):
        return None
    row = _safe_get(block, FAMILY)
    return row if isinstance(row, dict) else None


def _row_is_present(row):
    """True when a context row is present with a real value.

    A present block with a null, empty, or unbounded value counts
    absent, per the lane 4368 failing-first list.
    """
    return bool(row) and _safe_get(row, "status") == "present" \
        and _canonical_value(_safe_get(row, "value")) is not None


def _provenance(row):
    """Return bound source and retrieved time, or None.

    Source must be bounded non-empty text. Retrieved time must be
    a full timestamp with a time part, so a date only value, an
    integer source, or a boolean time never dresses a row as
    provenanced.
    """
    source = _safe_get(row, "source")
    if not isinstance(source, str) or not source.strip() \
            or len(source) > 256:
        return None
    retrieved = _safe_get(row, "retrieved_at")
    if not isinstance(retrieved, str) or not retrieved.strip() \
            or len(retrieved) > 64:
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
    if not isinstance(verdict, dict):
        return None
    market = _safe_get(verdict, "market")
    outcome = _safe_get(verdict, "outcome")
    probability = _safe_get(verdict, "probability")
    if not isinstance(market, str) or not market.strip():
        return None
    if not isinstance(outcome, str) or not outcome.strip():
        return None
    if isinstance(probability, bool) \
            or not isinstance(probability, (int, float)) \
            or not math.isfinite(probability) \
            or not 0 <= probability <= 1:
        return None
    return (market.strip(), outcome.strip(), probability)


def _mapping_or_empty(value):
    """Return value when it is a mapping, else an empty mapping."""
    return value if isinstance(value, dict) else {}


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
    try:
        keys = list(mapping)
    except Exception:
        return {}
    for key in keys:
        event_id = _normalised_id(key)
        if event_id is None:
            continue
        record = _safe_get(mapping, key)
        if isinstance(record, dict) and _normalised_id(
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
    verdicts_refused = verdicts_by_event_id is not None \
        and not isinstance(verdicts_by_event_id, dict)
    ablation_refused = ablation_by_event_id is not None \
        and not isinstance(ablation_by_event_id, dict)
    verdicts_index = _normalised_index(
        _mapping_or_empty(verdicts_by_event_id))
    ablation_index = _normalised_index(
        _mapping_or_empty(ablation_by_event_id))
    container_refused = not isinstance(events, (list, tuple))
    if container_refused:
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
    if verdicts_refused:
        note(REASON_VERDICTS_CONTAINER)
    if ablation_refused:
        note(REASON_ABLATION_CONTAINER)

    simulated_ids = set()
    for event in events:
        if isinstance(event, dict) and _is_simulated(event):
            sim_id = _normalised_id(_safe_get(event, "eventId"))
            if sim_id is not None:
                simulated_ids.add(sim_id)

    for event in events:
        if not isinstance(event, dict):
            note(REASON_MALFORMED_EVENT)
            continue
        raw_event_id = _safe_get(event, "eventId")
        event_id = _normalised_id(raw_event_id)
        if _is_simulated(event) or event_id in simulated_ids:
            if event_id is not None:
                seen_event_ids.add(event_id)
            refused_simulated += 1
            note(REASON_SIMULATED)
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
        if row is None or _safe_get(row, "status") != "present":
            reason = _safe_get(row, "reason") if row else None
            if not isinstance(reason, str) \
                    or reason not in _CLOSED_ABSENT_REASONS:
                reason = REASON_NO_RECORD
            note(reason)
            continue
        counts["arrived"] += 1
        if _canonical_value(_safe_get(row, "value")) is None:
            note(REASON_NULL_VALUE)
            continue
        counts["present"] += 1
        verdict = verdicts_index.get(event_id)
        if verdict is None:
            if not verdicts_refused:
                note(REASON_PRINT_ONLY)
            continue
        if not isinstance(verdict, dict) \
                or _normalised_id(_safe_get(verdict, "eventId")) \
                != event_id:
            note(REASON_WRONG_JOIN)
            continue
        counts["joined"] += 1
        if not _verdict_read_espn(row, verdict):
            note(REASON_PRINT_ONLY)
            continue
        counts["consumed"] += 1
        ablation = ablation_index.get(event_id)
        if ablation is None:
            if not ablation_refused:
                note(REASON_ABLATION_NOT_RUN)
            continue
        ablation_pick = _pick_identity(ablation)
        verdict_pick = _pick_identity(verdict)
        if not isinstance(ablation, dict) \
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
