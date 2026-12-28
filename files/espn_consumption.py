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
present, with source and retrieved time, and a value equal to the
event block value for the same eventId.

Outputs: counts arrived, present, joined, consumed, and affected
over the eligible fixture denominator, plus one named reason per
non-counted fixture from a closed list. Affected counts only when a
supplied ablation verdict differs from the real verdict in market,
outcome, or probability. No ablation means affected zero, named,
never asserted. Simulated fixtures are refused and never counted.
No fixture is added. No network, no credential, no booking.
"""

FAMILY = "espn_fixture_discovery"

REASON_NO_RECORD = "no lawful record acquired for this fixture yet"
REASON_NULL_VALUE = "value null"
REASON_WRONG_JOIN = "identity mismatch on Sportradar event identifier"
REASON_PRINT_ONLY = "print only, verdict did not read ESPN context"
REASON_ABLATION_NOT_RUN = "ablation not run"
REASON_SIMULATED = "simulated fixtures never enter the board"


def _is_simulated(event):
    """True when the fixture is simulated and must never count."""
    if not isinstance(event, dict):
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


def _verdict_read_espn(event_row, verdict):
    """True when the verdict carries the same ESPN row it decided on.

    The verdict row must be present, carry source and retrieved
    time, and hold a value equal to the event block value. A row
    printed in rationale text alone never reaches this check,
    because only the structured context field is read.
    """
    verdict_row = _espn_row(verdict)
    if not _row_is_present(verdict_row):
        return False
    if not verdict_row.get("source"):
        return False
    if not verdict_row.get("retrieved_at"):
        return False
    return verdict_row.get("value") == event_row.get("value")


def _pick_identity(verdict):
    """Return the comparable pick identity of a verdict, or None."""
    if not isinstance(verdict, dict):
        return None
    return (verdict.get("market"), verdict.get("outcome"),
            verdict.get("probability"))


def census_espn(events, verdicts_by_event_id=None,
                ablation_by_event_id=None):
    """Count ESPN arrived, present, joined, consumed, affected.

    Events are the eligible SportyBet Nigeria fixtures. Verdicts and
    ablation verdicts are mappings from eventId to verdict record.
    Every non-counted fixture carries one named reason. The result
    never adds a fixture and never claims affected without an
    ablation difference.
    """
    verdicts_by_event_id = verdicts_by_event_id or {}
    ablation_by_event_id = ablation_by_event_id or {}
    counts = {"arrived": 0, "present": 0, "joined": 0,
              "consumed": 0, "affected": 0}
    reasons = {}
    eligible = 0
    refused_simulated = 0
    for event in events or []:
        if _is_simulated(event):
            refused_simulated += 1
            reasons[REASON_SIMULATED] = \
                reasons.get(REASON_SIMULATED, 0) + 1
            continue
        eligible += 1
        event_id = event.get("eventId")
        row = _espn_row(event)
        if row is None or row.get("status") != "present":
            reason = (row or {}).get("reason") or REASON_NO_RECORD
            reasons[reason] = reasons.get(reason, 0) + 1
            continue
        counts["arrived"] += 1
        if row.get("value") is None:
            reasons[REASON_NULL_VALUE] = \
                reasons.get(REASON_NULL_VALUE, 0) + 1
            continue
        counts["present"] += 1
        verdict = verdicts_by_event_id.get(event_id)
        if verdict is not None and \
                verdict.get("eventId") not in (None, event_id):
            reasons[REASON_WRONG_JOIN] = \
                reasons.get(REASON_WRONG_JOIN, 0) + 1
            continue
        counts["joined"] += 1
        if not _verdict_read_espn(row, verdict):
            reasons[REASON_PRINT_ONLY] = \
                reasons.get(REASON_PRINT_ONLY, 0) + 1
            continue
        counts["consumed"] += 1
        ablation = ablation_by_event_id.get(event_id)
        if ablation is None:
            reasons[REASON_ABLATION_NOT_RUN] = \
                reasons.get(REASON_ABLATION_NOT_RUN, 0) + 1
        elif _pick_identity(ablation) != _pick_identity(verdict):
            counts["affected"] += 1
    return {"family": FAMILY, "eligible": eligible,
            "refused_simulated": refused_simulated,
            "counts": counts, "reasons": reasons,
            "consumed_above_zero": counts["consumed"] > 0}
