#!/usr/bin/env python3
"""Synthetic fixture builders for endpoint family census tests.

Every value here is synthetic and labelled as such. No network call,
no real source quote, no booking.
"""
NOW = "2026-12-28T06:00:00+00:00"


def event(event_id="sr:match:900001", **extra):
    row = {
        "eventId": event_id,
        "home": "Synthetic Home",
        "away": "Synthetic Away",
        "league": "Synthetic Test League",
        "kickoff_wat": "2026-12-28T15:00:00+00:00",
    }
    row.update(extra)
    return row


def present_row(source="synthetic lawful producer row", value=None,
                retrieved_at=NOW):
    return {
        "status": "present",
        "value": {"news_count": 1} if value is None else value,
        "source": source,
        "retrieved_at": retrieved_at,
    }


def with_row(row, family, event_id="sr:match:900001", **extra):
    ev = event(event_id, **extra)
    ev["restored_endpoint_context"] = {family: row}
    return ev


def context_verdict(event_id, family, row, market="1X2",
                    outcome="Home", probability=0.55):
    return {
        "eventId": event_id,
        "restored_endpoint_context": {family: dict(row)},
        "endpoint_family_reads": [family],
        "selection": {"market": market, "outcome": outcome,
                      "final_p": probability},
    }


def decision_verdict(event_id, family, row, weight=0.12,
                     market="1X2", outcome="Home", probability=0.55,
                     moved=True, source_probability=0.6):
    contribution = {
        "family": family,
        "weight": weight,
        "named_weight": weight,
        "source_probability": source_probability,
        "source": row.get("source"),
        "retrieved_at": row.get("retrieved_at"),
        "market": market,
        "outcome": outcome,
        "p_stats_before": 0.5,
        "p_stats_after": 0.512 if moved else 0.5,
    }
    return {
        "eventId": event_id,
        "selection": {"market": market, "outcome": outcome,
                      "final_p": probability},
        "decision_source_contributions": [contribution],
    }


def consumed_verdict(module, ev, family, row):
    """A verdict that consumed this family for the given event row."""
    if module.ROLE == "decision_maker":
        weight = module.NAMED_WEIGHT
        if not weight:
            weight = 0.05
        return decision_verdict(
            ev["eventId"], family, row, weight=weight,
            moved=not getattr(module, "AUDIT_ONLY", False))
    return context_verdict(ev["eventId"], family, row)


def absent_event(family, event_id="sr:match:900002",
                 reason="no lawful record acquired for this fixture yet"):
    ev = event(event_id)
    ev["restored_endpoint_context"] = {
        family: {"status": "missing", "value": None,
                 "reason": reason, "source": None,
                 "retrieved_at": NOW}}
    return ev
