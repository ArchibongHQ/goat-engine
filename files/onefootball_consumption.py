#!/usr/bin/env python3
"""OneFootball family consumption census, lane 4368.

Family 7 of 13 in lane 4368 order. Context only at weight zero, never a fixture source and
never a price. The census follows the shared
endpoint_family_census contract: every eligible fixture is
consumed with the effect named or lawfully unavailable with
a code from the closed list below.
"""
from endpoint_family_census import census_family, census_line

FAMILY = "onefootball_fixture_discovery"
GROUP = "fixture_discovery"
ROLE = "context"
NAMED_WEIGHT = 0.0
EFFECT = (
    "context only at weight zero: OneFootball identity and news cross-check read into selector features under restored_endpoint_context; no exact public feed is proven so news rows stay missing until one is proven; no leg probability or selection movement claimed")
LAWFUL_UNAVAILABLE = {
    "onefootball_public_feed_unproven": (
        "no exact public OneFootball feed is proven, so news rows stay missing until one is proven"),
    "no_lawful_record_acquired": (
        "no lawful record acquired for this fixture yet"),
}


def census_onefootball(events, verdicts_by_event_id=None,
                   ablation_by_event_id=None,
                    unavailable_by_event=None):
    return census_family(
        FAMILY, GROUP, ROLE, NAMED_WEIGHT, EFFECT,
        LAWFUL_UNAVAILABLE, events,
        verdicts_by_event_id=verdicts_by_event_id,
        ablation_by_event_id=ablation_by_event_id,
        unavailable_by_event=unavailable_by_event)


census = census_onefootball

__all__ = ["FAMILY", "GROUP", "ROLE", "NAMED_WEIGHT", "EFFECT",
           "LAWFUL_UNAVAILABLE", "census_onefootball", "census",
           "census_line"]
