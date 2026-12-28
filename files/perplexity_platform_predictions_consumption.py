#!/usr/bin/env python3
"""Perplexity Platform Predictions family consumption census, lane 4368.

Family 10 of 13 in lane 4368 order. Decision family (decision_maker) at its named family
weight. The census follows the shared endpoint_family_census
contract: consumption is proven by decision_source_contributions
carrying this family, matching provenance, lawful probability,
and a finite weight; affected requires a moved leg or a
different same-fixture ablation verdict. Every eligible fixture
is consumed with the effect named or lawfully unavailable with
a code from the closed list below.
"""
from endpoint_family_census import census_family, census_line

FAMILY = "perplexity_platform_predictions"
GROUP = "consensus_prediction"
ROLE = "decision_maker"
NAMED_WEIGHT = 0.06
EFFECT = (
    "decision input: labelled unverified prediction lean context contributes at its named family weight to matching leg chances before selection and scoring; moved legs are named in decision_source_contributions")
LAWFUL_UNAVAILABLE = {
    "unverified_preview_absent": (
        "no lawful labelled preview or prediction lean record named this fixture"),
    "no_lawful_record_acquired": (
        "no lawful record acquired for this fixture yet"),
}


def census_perplexity_platform_predictions(events, verdicts_by_event_id=None,
                                       ablation_by_event_id=None,
                                        unavailable_by_event=None):
    return census_family(
        FAMILY, GROUP, ROLE, NAMED_WEIGHT, EFFECT,
        LAWFUL_UNAVAILABLE, events,
        verdicts_by_event_id=verdicts_by_event_id,
        ablation_by_event_id=ablation_by_event_id,
        unavailable_by_event=unavailable_by_event)


census = census_perplexity_platform_predictions

__all__ = ["FAMILY", "GROUP", "ROLE", "NAMED_WEIGHT", "EFFECT",
           "LAWFUL_UNAVAILABLE", "census_perplexity_platform_predictions", "census",
           "census_line"]
