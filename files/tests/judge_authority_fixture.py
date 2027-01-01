"""Shared exact-recompute fixtures for judge census and fresh census tests.

One coherent judge row shape recomputes to a passing present-class
census with exactly three distinct decided fixtures. Every passing
gate census in tests must travel with the fixture records it was
recomputed from so a forged record without records cannot pass.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import arbiter_core
import arbiter_census_recount


def judge_row(event_id, triggers=("disagreement",), verdict="A_stands"):
    return {
        "event_id": event_id,
        "decision_cohort": "judge",
        "judge_route": "gemini_testing",
        "judge_route_attempted": "gemini_testing",
        "judge_provider": "gemini_testing",
        "judge_model": "gemini-3.5-flash",
        "judge_degraded": False,
        "judge_error_kind": None,
        "judge_fallback_cause": None,
        "judge_triggers": list(triggers),
        "model_fact_check_ran": True,
        "judge_model_attempted": True,
        "judge_model_response_received": True,
        "judge_model_decided": True,
        "judge_verdict": verdict,
    }


def passing_records(count=3):
    return [judge_row("sr:judge:%d" % index)
            for index in range(count)]


def passing_judge_census(records=None):
    records = passing_records() if records is None else records
    return arbiter_core.present_class_census(records)


def census_final(event_id="sr:match:1"):
    return {"event_id": event_id, "market": "Over/Under",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": 1.40, "probability": 0.72,
            "lower_bound_ev": 0.01, "chosen_engine": "goat"}


def census_slips(event_ids=("sr:match:1",)):
    return {"categories": {"steady_5": {"legs": [{
        "eventId": event_id, "event_id": event_id,
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5"} for event_id in event_ids]}}}


def passing_fixtures(records=None):
    records = passing_records() if records is None else records
    fixtures = [{"record": record} for record in records]
    if fixtures:
        # The census final rides on a judge fixture, as in the
        # real record where every fixture carries both.
        fixtures[0]["event_id"] = "sr:match:1"
        fixtures[0]["final_pick"] = census_final()
    return fixtures


def passing_authority_fields(generation_id="fixture-board-gen-20261225-1"):
    """Census, contract, exact fixture records and fresh census fields."""
    census = passing_judge_census()
    return {
        "generation_id": generation_id,
        "summary": {"judge_present_class_census": census},
        "judge_contract": {"judge_present_class_census": census},
        "fixtures": passing_fixtures(),
        "repository_slips": census_slips(),
        "applied_verdicts": [],
        "arbiter_fresh_census": fresh_census_doc(generation_id=generation_id),
    }


def fresh_census_doc(event_ids=("sr:match:1",),
                     generation_id="fixture-board-gen-20261225-1",
                     hashes=None):
    rows = [{
        "event_id": event_id,
        "market": "Over/Under",
        "specifier": "total=1.5",
        "outcome": "Over 1.5",
        "claiming_categories": ["steady_5"],
        "exact_claim_count": 1,
        "variant_identities": [],
        "covered": True,
        "exact_covered": True,
        "unstamped": False,
        "mismatched": False,
        "synthetic_only": False,
        "no_lawful_home": False,
    } for event_id in event_ids]
    if hashes is None:
        hashes = {
            "verdicts": arbiter_census_recount.artefact_hash([]),
            "slips": arbiter_census_recount.slips_artefact_hash(
                census_slips(event_ids)),
            "signed_finals": arbiter_census_recount.artefact_hash(
                [census_final(event_id) for event_id in event_ids]),
        }
    return arbiter_census_recount.fresh_census(
        rows, generation_id, hashes, booking_allowed=True,
        canonical_promoted=True)
