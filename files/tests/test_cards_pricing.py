"""Tests for the cards and bookings pricing candidate.

Purpose: prove the lane 4378 slice 6 contract against the module
itself. Bookings points come from offered description text only,
referee average stays separate from identity, no corners constant
is copied, Under never selects, missing data is named.
"""

import os
import sys

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), ".."))

import cards_pricing as cp

RATES = {
    "home_yellow_for": 2.1, "away_yellow_against": 2.4,
    "away_yellow_for": 2.6, "home_yellow_against": 1.9,
    "home_sample": 5, "away_sample": 5,
    "home_red_for": 0.12, "away_red_for": 0.18,
}
MEASURED = {"variance_ratio": 1.2, "league_mean": 2.2,
            "shrinkage_k": 5.0}
OFFERED = [
    {"market_name": "Total Cards Over/Under", "specifier": "total=3.5",
     "outcome": "Over 3.5"},
    {"market_name": "Total Cards Over/Under", "specifier": "total=3.5",
     "outcome": "Under 3.5"},
    {"market_name": "Home Team Cards", "specifier": "",
     "outcome": "Over 1.5"},
    {"market_name": "Total Bookings", "specifier": "total=35.5",
     "outcome": "Over 35.5"},
]


def test_cards_offered_equals_considered():
    rows = cp.price_cards(OFFERED, RATES, **MEASURED)
    assert len(rows) == len(OFFERED)
    assert all(r["identity"] for r in rows)


def test_cards_under_direction_never_selected():
    rows = cp.price_cards(OFFERED, RATES, **MEASURED)
    under = [r for r in rows if r["outcome"] == "Under 3.5"][0]
    assert under["priced"] is True
    assert under["selectable"] is False
    assert cp.is_selectable_outcome("GG-No") is False
    assert cp.is_selectable_outcome("Over 3.5") is True


def test_cards_bookings_points_semantics_from_offered_desc():
    assert cp.bookings_points_from_description("") is None
    assert cp.bookings_points_from_description(
        "A yellow card is 10 points") is None
    points = cp.bookings_points_from_description(
        "Yellow card = 10 points, red card = 25 points")
    assert points == {"yellow": 10.0, "red": 25.0}
    rows = cp.price_cards(OFFERED, RATES, **MEASURED)
    bookings = [r for r in rows if r["family"] == "bookings"][0]
    assert bookings["priced"] is False
    assert "semantics" in bookings["reason"]
    rows = cp.price_cards(
        OFFERED, RATES, description="Yellow card = 10 points, "
        "red card = 25 points", **MEASURED)
    bookings = [r for r in rows if r["family"] == "bookings"][0]
    assert bookings["priced"] is True
    assert 0.0 < bookings["probability"] < 1.0


def test_cards_red_and_second_yellow_settlement_from_desc():
    silent = cp.settlement_from_description("Total bookings points")
    assert silent == {"second_yellow": None, "sending_off": None}
    stated = cp.settlement_from_description(
        "Second yellow counts as a sending off")
    assert stated["second_yellow"] == "stated_in_description"
    assert stated["sending_off"] == "stated_in_description"


def test_cards_referee_average_separate_from_identity():
    assert cp.REFEREE_IDENTITY_FIELD != cp.REFEREE_AVERAGE_FIELD
    mismatched = {cp.REFEREE_IDENTITY_FIELD: "Ref A",
                  cp.REFEREE_AVERAGE_FIELD: 5.0,
                  "referee_average_identity": "Ref B"}
    rows = cp.price_cards(OFFERED, RATES, referee=mismatched,
                          league_referee_mean=4.0, **MEASURED)
    assert rows[0]["referee_state"] == cp.REFEREE_UNRESOLVED_REASON
    plain = cp.price_cards(OFFERED, RATES, **MEASURED)
    assert rows[0]["probability"] == plain[0]["probability"]
    resolved = {cp.REFEREE_IDENTITY_FIELD: "Ref A",
                cp.REFEREE_AVERAGE_FIELD: 5.0,
                "referee_average_identity": "Ref A"}
    rows = cp.price_cards(OFFERED, RATES, referee=resolved,
                          league_referee_mean=4.0, **MEASURED)
    assert rows[0]["referee_state"] == "referee_resolved"
    assert rows[0]["expectation"] > plain[0]["expectation"]


def test_cards_variance_ratio_measured_not_corners_constant():
    # No measurement record exists yet, so the module must say so.
    # Claiming held out measured here would invent the record.
    assert cp.VARIANCE_RATIO_SOURCE == "unmeasured_owed"
    rows = cp.price_cards(OFFERED, RATES, variance_ratio=None,
                          league_mean=2.2, shrinkage_k=5.0)
    assert all(r["priced"] is False for r in rows)
    assert rows[0]["reason"] == "measured_inputs_owed"


def test_cards_missing_data_named_not_invented():
    assert cp.MISSING_DATA_REASON == "Not publicly available"
    rows = cp.price_cards(OFFERED, {}, **MEASURED)
    assert all(r["priced"] is False for r in rows)
    assert rows[0]["reason"] == "Not publicly available"
    thin = dict(RATES, home_sample=2)
    rows = cp.price_cards(OFFERED, thin, **MEASURED)
    assert rows[0]["reason"] == cp.THIN_SAMPLE_REASON


def test_cards_exact_triple_and_classify():
    assert cp.exact_identity("Total Cards Over/Under", "total=3.5",
                             "Over 3.5") == (
        "Total Cards Over/Under", "total=3.5", "Over 3.5")
    assert cp.exact_identity("", "", "Over 3.5") is None
    assert cp.classify("Total Bookings") == "bookings"
    assert cp.classify("Cards Over/Under") == "cards"
    assert cp.classify("Fouls Over/Under") == "other"


def test_cards_probability_monotonic_in_line():
    offered = [{"market_name": "Total Cards Over/Under",
                "specifier": "", "outcome": f"Over {line}"}
               for line in (2.5, 3.5, 4.5, 5.5)]
    rows = cp.price_cards(offered, RATES, **MEASURED)
    probs = [r["probability"] for r in rows]
    assert probs == sorted(probs, reverse=True)
    assert all(0.0 < p < 1.0 for p in probs)
