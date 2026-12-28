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
present, with a string source and a parseable retrieved time, and a
value equal to the event block value for the same eventId.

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

_CLOSED_ABSENT_REASONS = frozenset({REASON_NO_RECORD, REASON_NULL_VALUE})


def _is_simulated(event):
    """True when the fixture is simulated and must never count.

    The flag counts beside the text, because a simulated fixture
    with ordinary team names is still simulated.
    """
    if not isinstance(event, dict):
        return True
    for key in ("simulated", "is_simulated", "isSimulated"):
        flag = event.get(key)
        if flag is True or (isinstance(flag, str)
                            and flag.strip().lower() == "true"):
            return True
    text = " ".join(str(event.get(key) or "") for key in
                    ("home", "away", "league", "competition"))
    return "simulated" in text.lower()


def _espn_row(container):
    """Return the ESPN context row from a context block, or None.

    The container may be an event or a verdict. Both carry the row
    under restored_endpoint_context keyed by family name. Anything
    that is not a mapping reads as no row, never as a crash.
    """
    if not isinstance(container, dict):
        return None
    block = container.get("restored_endpoint_context")
    if not isinstance(block, dict):
        return None
    row = block.get(FAMILY)
    return row if isinstance(row, dict) else None


def _row_is_present(row):
    """True when a context row is present with a real value.

    A present block with a null value counts absent, per the
    lane 4368 failing-first list.
    """
    return bool(row) and row.get("status") == "present" \
        and row.get("value") is not None


def _source_and_time_ok(row):
    """True when source and retrieved time are in accepted shape.

    Source must be a non-empty string. Retrieved time must be a
    string that parses as a timestamp, so an integer source or a
    boolean time never dresses a row as provenanced.
    """
    source = row.get("source")
    if not isinstance(source, str) or not source.strip():
        return False
    retrieved = row.get("retrieved_at")
    if not isinstance(retrieved, str) or not retrieved.strip():
        return False
    text = retrieved.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


def _verdict_read_espn(event_row, verdict):
    """True when the verdict carries the same ESPN row it decided on.

    The verdict row must be present, carry source and retrieved
    time in accepted shape, and hold a value equal to the event
    block value. A row printed in rationale text alone never
    reaches this check, because only the structured context field
    is read.
    """
    verdict_row = _espn_row(verdict)
    if not _row_is_present(verdict_row):
        return False
    if not _source_and_time_ok(verdict_row):
        return False
    return verdict_row.get("value") == event_row.get("value")


def _pick_identity(verdict):
    """Return the comparable pick identity of a verdict, or None.

    Accepted shape only: market and outcome non-empty strings and
    probability a real number from 0 to 1. Anything else is
    malformed and can never prove affected.
    """
    if not isinstance(verdict, dict):
        return None
    market = verdict.get("market")
    outcome = verdict.get("outcome")
    probability = verdict.get("probability")
    if not isinstance(market, str) or not market.strip():
        return None
    if not isinstance(outcome, str) or not outcome.strip():
        return None
    if isinstance(probability, bool) \
            or not isinstance(probability, (int, float)) \
            or not 0 <= probability <= 1:
        return None
    return (market, outcome, probability)


def _mapping_or_empty(value):
    """Return value when it is a mapping, else an empty mapping."""
    return value if isinstance(value, dict) else {}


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
    verdicts_by_event_id = _mapping_or_empty(verdicts_by_event_id)
    ablation_by_event_id = _mapping_or_empty(ablation_by_event_id)
    if not isinstance(events, (list, tuple)):
        events = []
    counts = {"arrived": 0, "present": 0, "joined": 0,
              "consumed": 0, "affected": 0}
    reasons = {}
    eligible = 0
    refused_simulated = 0
    seen_event_ids = set()

    def note(reason):
        reasons[reason] = reasons.get(reason, 0) + 1

    for event in events:
        if _is_simulated(event):
            refused_simulated += 1
            note(REASON_SIMULATED)
            continue
        event_id = event.get("eventId")
        if not isinstance(event_id, str) or not event_id.strip():
            note(REASON_NO_IDENTITY)
            continue
        if event_id in seen_event_ids:
            note(REASON_DUPLICATE)
            continue
        seen_event_ids.add(event_id)
        eligible += 1
        row = _espn_row(event)
        if row is None or row.get("status") != "present":
            reason = (row or {}).get("reason")
            if reason not in _CLOSED_ABSENT_REASONS:
                reason = REASON_NO_RECORD
            note(reason)
            continue
        counts["arrived"] += 1
        if row.get("value") is None:
            note(REASON_NULL_VALUE)
            continue
        counts["present"] += 1
        verdict = verdicts_by_event_id.get(event_id)
        if verdict is None:
            note(REASON_PRINT_ONLY)
            continue
        if not isinstance(verdict, dict) \
                or verdict.get("eventId") != event_id:
            note(REASON_WRONG_JOIN)
            continue
        counts["joined"] += 1
        if not _verdict_read_espn(row, verdict):
            note(REASON_PRINT_ONLY)
            continue
        counts["consumed"] += 1
        ablation = ablation_by_event_id.get(event_id)
        if ablation is None:
            note(REASON_ABLATION_NOT_RUN)
            continue
        ablation_pick = _pick_identity(ablation)
        verdict_pick = _pick_identity(verdict)
        if not isinstance(ablation, dict) \
                or ablation.get("eventId") != event_id \
                or ablation_pick is None or verdict_pick is None:
            note(REASON_ABLATION_MALFORMED)
        elif ablation_pick != verdict_pick:
            counts["affected"] += 1
    return {"family": FAMILY, "eligible": eligible,
            "refused_simulated": refused_simulated,
            "counts": counts, "reasons": reasons,
            "consumed_above_zero": counts["consumed"] > 0}
