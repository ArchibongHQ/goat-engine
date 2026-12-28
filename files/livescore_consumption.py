#!/usr/bin/env python3
"""Livescore family consumption census, lane 4368.

Family 5 of 13 in lane 4368 order. Context only at weight zero, never a fixture source and
never a price. The census follows the shared
endpoint_family_census contract: every eligible fixture is
consumed with the effect named or lawfully unavailable with
a code from the closed list below.
"""
from endpoint_family_census import census_family, census_line

FAMILY = "livescore_fixture_discovery"
GROUP = "fixture_discovery"
ROLE = "context"
NAMED_WEIGHT = 0.0
EFFECT = (
    "context only at weight zero: SportyBet livescore diff identity cross-check keyed by the Sportradar event identifier read into selector features under restored_endpoint_context; no leg probability or selection movement claimed")
LAWFUL_UNAVAILABLE = {
    "livescore_diff_row_absent": (
        "no in_both row in the run date livescore crosscheck diff named this fixture"),
    "no_lawful_record_acquired": (
        "no lawful record acquired for this fixture yet"),
}


def census_livescore(events, verdicts_by_event_id=None,
                 ablation_by_event_id=None,
                  unavailable_by_event=None):
    return census_family(
        FAMILY, GROUP, ROLE, NAMED_WEIGHT, EFFECT,
        LAWFUL_UNAVAILABLE, events,
        verdicts_by_event_id=verdicts_by_event_id,
        ablation_by_event_id=ablation_by_event_id,
        unavailable_by_event=unavailable_by_event)


census = census_livescore

__all__ = ["FAMILY", "GROUP", "ROLE", "NAMED_WEIGHT", "EFFECT",
           "LAWFUL_UNAVAILABLE", "census_livescore", "census",
           "census_line"]
