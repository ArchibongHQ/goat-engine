#!/usr/bin/env python3
"""Sky Sports fixture discovery family consumption census, lane 4368.

Family 2 of 13 in lane 4368 order. Context only at weight zero: the
public Sky Sports football news feed already wired in the news route
is an identity cross-check, never a fixture source and never a price.
The census follows the shared endpoint_family_census contract: every
eligible fixture is either consumed with the effect named or recorded
lawfully unavailable with a reason from the closed list below.
"""
from endpoint_family_census import census_family, census_line

FAMILY = "sky_sports_fixture_discovery"
GROUP = "fixture_discovery"
ROLE = "context"
NAMED_WEIGHT = 0.0
EFFECT = (
    "context only at weight zero: public Sky Sports football news "
    "feed identity cross-check read into selector features under "
    "restored_endpoint_context; no leg probability or selection "
    "movement claimed")
LAWFUL_UNAVAILABLE = {
    "public_feed_item_absent": (
        "no public Sky Sports football news feed item named both teams "
        "for this fixture on the run date"),
    "no_lawful_record_acquired": (
        "no lawful record acquired for this fixture yet; the route is "
        "identity cross-check only"),
}


def census_sky_sports(events, verdicts_by_event_id=None,
                      ablation_by_event_id=None,
                      unavailable_by_event=None):
    return census_family(
        FAMILY, GROUP, ROLE, NAMED_WEIGHT, EFFECT,
        LAWFUL_UNAVAILABLE, events,
        verdicts_by_event_id=verdicts_by_event_id,
        ablation_by_event_id=ablation_by_event_id,
        unavailable_by_event=unavailable_by_event)


census = census_sky_sports

__all__ = ["FAMILY", "GROUP", "ROLE", "NAMED_WEIGHT", "EFFECT",
           "LAWFUL_UNAVAILABLE", "census_sky_sports", "census",
           "census_line"]
