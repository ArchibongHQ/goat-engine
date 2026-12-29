#!/usr/bin/env python3
"""Shared endpoint family consumption census: arrival is not use.

One family per caller in the lane 4368 order. This module counts, per
eligible fixture: arrived (a lawful family row is attached), present
(the attached row carries a non-null bounded value and provenance),
joined (a verdict exists for the same fixture), consumed (the verdict
actually carries evidence of reading this family), and affected (the
family demonstrably moved a number or a same-fixture ablation differs).

Every eligible fixture then ends in exactly one of two lawful states:
consumed with the family effect named, or lawfully unavailable with a
reason code from the family closed list recorded for that fixture.
Anything else is unreconciled and alarms by name, never a silent drop.
No fixture is added, no price is invented, no network is opened, no
booking is made, and no guardrail is weakened.
"""
import math
import re
import unicodedata
from datetime import datetime

MAX_EVENTS = 10000
MAX_INDEX_KEYS = 50000
MAX_VALUE_NODES = 4096
MAX_DEPTH = 8

REASON_NO_RECORD = "no lawful record acquired for this fixture yet"
REASON_NULL_VALUE = "value null"
REASON_WRONG_JOIN = "verdict joined on wrong Sportradar event identifier"
REASON_PRINT_ONLY = "print only, verdict did not read the family context"
REASON_NOT_CONSUMED = "present but verdict carries no family contribution"
REASON_PROVENANCE = "verdict evidence provenance does not match the event row"
REASON_ABLATION_NOT_RUN = "ablation not run"
REASON_ABLATION_MALFORMED = "ablation verdict malformed or wrong fixture"
REASON_ABLATION_AGREES = "ablation verdict agrees with the real verdict"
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
REASON_UNAVAILABLE_MALFORMED = "unavailable evidence container malformed"
REASON_UNAVAILABLE_NOT_LISTED = "unavailable reason not in the family lawful list"


def _text(value, limit=256):
    if type(value) is not str or len(value) > limit:
        return None
    text = value.strip()
    return text or None


def _normalised_id(value):
    text = _text(value)
    if text is None:
        return None
    if any(ord(char) < 32 for char in text):
        return None
    return text


def _canonical(value, depth=0, budget=None):
    """Type-strict canonical form of a bounded value, or None."""
    if budget is None:
        budget = [MAX_VALUE_NODES]
    budget[0] -= 1
    if budget[0] < 0 or value is None or depth > MAX_DEPTH:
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
            canon = _canonical(item, depth + 1, budget)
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
            canon = _canonical(item, depth + 1, budget)
            if canon is None and item is not None:
                return None
            items.append((key, canon))
        return ("map", tuple(sorted(items)))
    return None


def _is_simulated(event):
    """True when any explicit or textual evidence says simulated."""
    if type(event) is not dict:
        return True
    for key in ("simulated", "is_simulated", "isSimulated"):
        flag = event.get(key)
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
        value = event.get(key)
        if value is None:
            continue
        if type(value) is not str or len(value) > 4096:
            return True
        parts.append(value)
    text = unicodedata.normalize("NFKD", " ".join(parts))
    text = "".join(
        char for char in text
        if unicodedata.category(char) != "Cf"
        and not unicodedata.combining(char)).lower()
    return "simulated" in text \
        or "srl" in re.findall(r"[a-z0-9]+", text)


def _row_present(row):
    return type(row) is dict and _text(row.get("status")) == "present" \
        and _canonical(row.get("value")) is not None


def _provenance(row):
    if type(row) is not dict:
        return None
    source = _text(row.get("source"), 256)
    retrieved = _text(row.get("retrieved_at"), 64)
    if source is None or retrieved is None:
        return None
    if ("T" not in retrieved and " " not in retrieved) \
            or ":" not in retrieved:
        return None
    parse_text = retrieved[:-1] + "+00:00" \
        if retrieved.endswith("Z") else retrieved
    try:
        datetime.fromisoformat(parse_text)
    except ValueError:
        return None
    return (source, retrieved)


def _context_row(container, family):
    if type(container) is not dict:
        return None
    block = container.get("restored_endpoint_context")
    if type(block) is not dict:
        return None
    row = block.get(family)
    return row if type(row) is dict else None


def _verdict_reads_row(event_row, verdict, family):
    # A copied context block is not read evidence: the selector stamp
    # in PR1154 manufactured consumption from attachment. Require an
    # explicit reader marker naming this family, written by the code
    # path that actually read the row, beside exact provenance match.
    reads = verdict.get("endpoint_family_reads") if type(verdict) is dict else None
    if type(reads) not in (list, tuple) or family not in reads:
        return False
    verdict_row = _context_row(verdict, family)
    if not _row_present(event_row) or not _row_present(verdict_row):
        return False
    event_prov = _provenance(event_row)
    if event_prov is None or event_prov != _provenance(verdict_row):
        return False
    return _canonical(verdict_row.get("value")) == \
        _canonical(event_row.get("value"))


def _lawful_prob(value):
    return type(value) in (int, float) and math.isfinite(value) \
        and 0.0 < value < 1.0


def _finite_weight(value):
    return type(value) in (int, float) and math.isfinite(value) \
        and value >= 0.0


def _decision_evidence(verdict, family, event_prov, named_weight=None):
    """Return (state, moved) from decision contribution evidence rows."""
    if type(verdict) is not dict or event_prov is None:
        return ("none", False)
    rows = verdict.get("decision_source_contributions")
    if type(rows) is dict:
        rows = rows.get("contributions")
    if type(rows) not in (list, tuple):
        return ("none", False)
    saw_family = False
    good = False
    moved = False
    for row in rows:
        if type(row) is not dict or row.get("family") != family:
            continue
        saw_family = True
        source = _text(row.get("source"), 256)
        retrieved = _text(row.get("retrieved_at"), 64)
        if source != event_prov[0] or retrieved != event_prov[1]:
            continue
        if not _lawful_prob(row.get("source_probability")):
            continue
        if not _finite_weight(row.get("weight")):
            continue
        if named_weight is not None and row.get("weight") != named_weight:
            continue
        good = True
        for before_key, after_key in (
                ("p_stats_before", "p_stats_after"),
                ("raw_prob_before", "raw_prob_after")):
            before = row.get(before_key)
            after = row.get(after_key)
            if type(before) in (int, float) \
                    and type(after) in (int, float) \
                    and math.isfinite(before) and math.isfinite(after) \
                    and before != after:
                moved = True
    if good:
        return ("consumed", moved)
    if saw_family:
        return ("mismatch", False)
    return ("none", False)


def _pick_identity(verdict):
    """Comparable pick identity (market, outcome, probability), or None."""
    if type(verdict) is not dict:
        return None
    market = _text(verdict.get("market"), 256)
    outcome = _text(verdict.get("outcome"), 256)
    probability = verdict.get("probability")
    if market is None or outcome is None or probability is None:
        selection = verdict.get("selection")
        if type(selection) is dict:
            market = market or _text(selection.get("market"), 256)
            outcome = outcome or _text(selection.get("outcome"), 256)
            if probability is None:
                probability = selection.get(
                    "probability", selection.get("final_p"))
    if market is None or outcome is None:
        return None
    if type(probability) not in (int, float) \
            or not math.isfinite(probability) \
            or not 0.0 <= probability <= 1.0:
        return None
    return (market, outcome, float(probability))


def _normalised_index(mapping):
    """Index records by normalised identity over the whole mapping."""
    if type(mapping) is not dict:
        return {}
    index = {}
    for key, record in mapping.items():
        event_id = _normalised_id(key)
        if event_id is None:
            continue
        if type(record) is dict and _normalised_id(
                record.get("eventId")) == event_id:
            rank = 2
        elif record is not None:
            rank = 1
        else:
            rank = 0
        previous = index.get(event_id)
        if previous is None or rank > previous[0]:
            index[event_id] = (rank, record)
    return {key: value[1] for key, value in index.items()}


def _lawful_unavailable_map(lawful_unavailable):
    if type(lawful_unavailable) is not dict:
        return {}
    clean = {}
    for code, description in lawful_unavailable.items():
        code_text = _text(code, 128)
        description_text = _text(description, 512)
        if code_text is not None and description_text is not None:
            clean[code_text] = description_text
    return clean


def census_family(family, group, role, named_weight, effect,
                  lawful_unavailable, events,
                  verdicts_by_event_id=None,
                  ablation_by_event_id=None,
                  unavailable_by_event=None, audit_only=False):
    """Count one family arrived, present, joined, consumed, affected."""
    family = str(family)
    group = str(group)
    role = str(role)
    effect = str(effect)
    lawful = _lawful_unavailable_map(lawful_unavailable)
    decision = role == "decision_maker"

    verdicts_refused = verdicts_by_event_id is not None and (
        type(verdicts_by_event_id) is not dict
        or len(verdicts_by_event_id) > MAX_INDEX_KEYS)
    ablation_refused = ablation_by_event_id is not None and (
        type(ablation_by_event_id) is not dict
        or len(ablation_by_event_id) > MAX_INDEX_KEYS)
    unavailable_refused = unavailable_by_event is not None and (
        type(unavailable_by_event) is not dict
        or len(unavailable_by_event) > MAX_INDEX_KEYS)
    events_refused = type(events) not in (list, tuple)
    events_over = not events_refused and len(events) > MAX_EVENTS
    if events_refused or events_over:
        events = []

    counts = {"arrived": 0, "present": 0, "joined": 0,
              "consumed": 0, "affected": 0,
              "lawful_unavailable": 0, "unreconciled": 0}
    reasons = {}
    unavailable_reasons = {}
    fixtures = {}
    seen = set()
    refused_simulated = 0
    unreconciled = []
    verdicts_index = None
    ablation_index = None

    def note(reason):
        reasons[reason] = reasons.get(reason, 0) + 1

    if events_refused:
        note(REASON_EVENTS_CONTAINER)
    if events_over:
        note(REASON_EVENTS_BUDGET)
    if verdicts_refused:
        if type(verdicts_by_event_id) is dict:
            note(REASON_VERDICTS_KEY_BUDGET)
        else:
            note(REASON_VERDICTS_CONTAINER)
    if ablation_refused:
        if type(ablation_by_event_id) is dict:
            note(REASON_ABLATION_KEY_BUDGET)
        else:
            note(REASON_ABLATION_CONTAINER)
    if unavailable_refused:
        note(REASON_UNAVAILABLE_MALFORMED)

    if verdicts_by_event_id is None or verdicts_refused:
        verdicts_map = {}
    else:
        verdicts_map = verdicts_by_event_id
    if ablation_by_event_id is None or ablation_refused:
        ablation_map = {}
    else:
        ablation_map = ablation_by_event_id
    if unavailable_by_event is None or unavailable_refused:
        unavailable_map = {}
    else:
        unavailable_map = unavailable_by_event

    simulated_ids = set()
    for event in events:
        if type(event) is not dict:
            continue
        if _is_simulated(event):
            event_id = _normalised_id(event.get("eventId"))
            if event_id is not None:
                simulated_ids.add(event_id)

    for event in events:
        if type(event) is not dict:
            note(REASON_MALFORMED_EVENT)
            continue
        event_id = _normalised_id(event.get("eventId"))
        if _is_simulated(event) or (
                event_id is not None and event_id in simulated_ids):
            if event_id is not None:
                seen.add(event_id)
            refused_simulated += 1
            note(REASON_SIMULATED)
            continue
        if event_id is None:
            note(REASON_NO_IDENTITY)
            continue
        if event_id in seen:
            note(REASON_DUPLICATE)
            continue
        seen.add(event_id)

        stage = "absent"
        reason = None
        consumed = False
        affected = False
        moved = False
        unavailable_code = None

        row = _context_row(event, family)
        if type(row) is not dict or _text(row.get("status")) != "present":
            raw_reason = row.get("reason") if type(row) is dict else None
            reason = raw_reason if type(raw_reason) is str \
                and 0 < len(raw_reason) <= 256 else REASON_NO_RECORD
            note(reason)
            stage = "absent"
        else:
            counts["arrived"] += 1
            if _canonical(row.get("value")) is None:
                reason = REASON_NULL_VALUE
                note(reason)
                stage = "arrived_null"
            else:
                counts["present"] += 1
                if verdicts_index is None:
                    verdicts_index = {} if verdicts_refused else \
                        _normalised_index(verdicts_map)
                verdict = verdicts_index.get(event_id)
                if verdict is None or (verdicts_refused and not verdicts_map):
                    if verdicts_refused:
                        reason = REASON_VERDICTS_CONTAINER \
                            if type(verdicts_by_event_id) is not dict \
                            else REASON_VERDICTS_KEY_BUDGET
                    else:
                        reason = REASON_PRINT_ONLY
                    if not verdicts_refused:
                        note(reason)
                    stage = "not_joined"
                elif type(verdict) is not dict or _normalised_id(
                        verdict.get("eventId")) != event_id:
                    reason = REASON_WRONG_JOIN
                    note(reason)
                    stage = "wrong_join"
                else:
                    counts["joined"] += 1
                    if decision:
                        state, moved = _decision_evidence(
                            verdict, family, _provenance(row), named_weight)
                        if state == "consumed":
                            consumed = True
                            stage = "consumed"
                        elif state == "mismatch":
                            reason = REASON_PROVENANCE
                            note(reason)
                            stage = "not_consumed"
                        else:
                            reason = REASON_NOT_CONSUMED
                            note(reason)
                            stage = "not_consumed"
                    else:
                        if _verdict_reads_row(row, verdict, family):
                            consumed = True
                            stage = "consumed"
                        else:
                            reason = REASON_PRINT_ONLY
                            note(reason)
                            stage = "not_consumed"

        if consumed:
            counts["consumed"] += 1
            ablation_state = "none"
            if ablation_by_event_id is not None:
                if ablation_index is None:
                    ablation_index = {} if ablation_refused else \
                        _normalised_index(ablation_map)
                ablation = ablation_index.get(event_id)
                if ablation is not None:
                    ablation_pick = _pick_identity(ablation)
                    verdict_pick = _pick_identity(
                        verdicts_index.get(event_id)
                        if verdicts_index else None)
                    if type(ablation) is not dict \
                            or _normalised_id(ablation.get("eventId")) \
                            != event_id \
                            or ablation_pick is None \
                            or verdict_pick is None:
                        ablation_state = "malformed"
                    elif ablation_pick != verdict_pick:
                        ablation_state = "differs"
                    else:
                        ablation_state = "agrees"
            if ablation_state == "differs" or (
                    not audit_only and moved):
                affected = True
            if affected:
                counts["affected"] += 1
            else:
                if ablation_state == "malformed":
                    reason = REASON_ABLATION_MALFORMED
                    note(reason)
                elif ablation_state == "agrees":
                    reason = REASON_ABLATION_AGREES
                    note(reason)
                else:
                    reason = REASON_ABLATION_NOT_RUN
                    note(reason)

        if not consumed and stage in ("absent", "arrived_null") and event_id in unavailable_map \
                and type(unavailable_by_event) is dict:
            raw_code = unavailable_map.get(event_id)
            code = _text(raw_code, 128)
            if code is not None and code in lawful:
                unavailable_code = code
                counts["lawful_unavailable"] += 1
                unavailable_reasons[code] = unavailable_reasons.get(
                    code, 0) + 1
            else:
                bad_reason = REASON_UNAVAILABLE_NOT_LISTED
                note(bad_reason)
                if reason is None:
                    reason = bad_reason

        lawful_fixture = consumed or unavailable_code is not None
        if not lawful_fixture:
            counts["unreconciled"] += 1
            unreconciled.append(event_id)

        fixtures[event_id] = {
            "stage": stage,
            "reason": reason,
            "consumed": consumed,
            "affected": affected,
            "effect": effect if consumed else None,
            "unavailable": unavailable_code,
            "unavailable_description": lawful.get(unavailable_code)
            if unavailable_code else None,
            "reconciled": lawful_fixture,
        }

    eligible = len(fixtures)
    if eligible == 0:
        alarm = ("%s consumed 0 of 0 eligible fixtures; "
                 "no eligible fixtures" % family)
    elif unreconciled:
        alarm = ("%s consumed %d of %d eligible fixtures; %d fixtures "
                 "neither consumed nor lawfully unavailable"
                 % (family, counts["consumed"], eligible,
                    len(unreconciled)))
    elif counts["consumed"] == 0:
        alarm = None
    else:
        alarm = None

    return {
        "family": family,
        "group": group,
        "role": role,
        "named_weight": named_weight,
        "effect": effect,
        "eligible": eligible,
        "refused_simulated": refused_simulated,
        "counts": counts,
        "reasons": reasons,
        "unavailable_reasons": unavailable_reasons,
        "lawful_unavailable_reasons": lawful,
        "fixtures": fixtures,
        "unreconciled_fixtures": sorted(unreconciled),
        "consumed_above_zero": counts["consumed"] > 0,
        "all_lawfully_unavailable": bool(
            eligible and counts["consumed"] == 0
            and counts["lawful_unavailable"] == eligible),
        "booked_legs": 0,
        "booking_note": ("endpoint families are context or decision "
                         "inputs, never a bookable market; booking "
                         "identity stays with offered SportyBet legs"),
        "alarm": alarm,
    }


def census_line(result):
    """One plain line naming eligible, present, consumed, affected, booked."""
    counts = result.get("counts") or {}
    line = (
        "Endpoint family census %s: offered %d, present (not considered) %d, "
        "arrived %d, joined %d, consumed %d, selected (affected) %d, "
        "lawfully unavailable %d, unreconciled %d, booked %d; "
        "effect: %s."
        % (result.get("family"), result.get("eligible", 0),
           counts.get("present", 0), counts.get("arrived", 0),
           counts.get("joined", 0), counts.get("consumed", 0),
           counts.get("affected", 0),
           counts.get("lawful_unavailable", 0),
           counts.get("unreconciled", 0),
           result.get("booked_legs", 0), result.get("effect")))
    if result.get("alarm"):
        line += " Alarm: %s." % result["alarm"]
    return line
