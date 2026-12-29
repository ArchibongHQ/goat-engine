#!/usr/bin/env python3
"""ESPN fixture discovery family consumption census, lane 4368.

Family 1 of 13 in lane 4368 order. Context only at weight zero: the
public ESPN football news feed already wired in the news route
is an identity cross-check, never a fixture source and never a price.
The census follows the shared endpoint_family_census contract: every
eligible fixture is either consumed with the effect named or recorded
lawfully unavailable with a reason from the closed list below.
"""
from endpoint_family_census import census_family, census_line

FAMILY = "espn_fixture_discovery"
GROUP = "fixture_discovery"
ROLE = "context"
NAMED_WEIGHT = 0.0
EFFECT = (
    "context only at weight zero: public ESPN football news "
    "feed identity cross-check read into selector features under "
    "restored_endpoint_context; no leg probability or selection "
    "movement claimed")
LAWFUL_UNAVAILABLE = {
    "public_feed_item_absent": (
        "no public ESPN football news feed item named both teams "
        "for this fixture on the run date"),
    "no_lawful_record_acquired": (
        "no lawful record acquired for this fixture yet; the route is "
        "identity cross-check only"),
}


def census_espn(events, verdicts_by_event_id=None,
                     ablation_by_event_id=None,
                     unavailable_by_event=None):
    return census_family(
        FAMILY, GROUP, ROLE, NAMED_WEIGHT, EFFECT,
        LAWFUL_UNAVAILABLE, events,
        verdicts_by_event_id=verdicts_by_event_id,
        ablation_by_event_id=ablation_by_event_id,
        unavailable_by_event=unavailable_by_event)


census = census_espn

__all__ = ["FAMILY", "GROUP", "ROLE", "NAMED_WEIGHT", "EFFECT",
           "LAWFUL_UNAVAILABLE", "census_espn", "census",
           "census_line"]
