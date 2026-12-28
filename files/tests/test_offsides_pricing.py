"""Tests for the offsides pricing candidate (lane 4390).

Purpose: bind the lane 4367 slice 5 contract as failing-first tests.
Every offered offsides leg gets one priced or named-unpriced row,
lawful direction only is selectable, thin or missing data is named
and never invented, and no corners constant is copied.

Inputs: synthetic offered legs and last-5 rates only. No network, no
booking, no live state. Outputs: pass or fail per behaviour named in
the plan. Failure behaviour: a missing module or a broken contract
fails by test name.
"""

import math
import os
import sys

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import offsides_pricing as op  # noqa: E402


def _rates(**over):
    """Full-sample synthetic rates; tests override one field at a time."""
    base = dict(
        home_for=2.0, home_against=1.6,
        away_for=1.8, away_against=1.9,
        home_sample=5, away_sample=5,
        league_mean_per_team=1.75,
    )
    base.update(over)
    return base


def _leg(market="Offsides Over/Under", outcome="Over 3.5", odds=1.9):
    return {"market_name": market, "specifier": "total",
            "outcome": outcome, "odds": odds}


def test_offsides_low_count_law_calibration():
    # Poisson collapse at ratio 1: P(X > 2.5) for mu 2 is known.
    expected = 1.0 - math.exp(-2.0) * (1.0 + 2.0 + 2.0)
    assert abs(op.prob_over(2.0, 2.5) - expected) < 1e-12
    # The calibration state is printed honestly: unmeasured, refit owed.
    assert op.CALIBRATION_RECORD["status"] == "unmeasured"
    assert op.CALIBRATION_RECORD["promoted_label_allowed"] is False


def test_offsides_thin_sample_quarantined():
    assert op.MIN_SAMPLE >= 3
    rows = op.price_offsides([_leg()], **_rates(home_sample=2))
    assert len(rows) == 1
    assert rows[0]["priced"] is False
    assert rows[0]["selectable"] is False
    assert rows[0]["probability"] is None
    assert op.THIN_SAMPLE_REASON in rows[0]["reason"]


def test_offsides_variance_ratio_measured_not_corners_constant():
    # Corners ratio 1.35 is a corners measurement, never copied here,
    # and this candidate claims no held-out measurement it has not run.
    assert op.VARIANCE_RATIO != 1.35
    assert op.VARIANCE_RATIO_SOURCE != "held_out_measured"
    assert "unmeasured" in op.VARIANCE_RATIO_SOURCE
    # A wider measured ratio fattens the upper tail at the same mu.
    assert op.prob_over(2.0, 4.5, variance_ratio=1.6) > \
        op.prob_over(2.0, 4.5, variance_ratio=1.0)
    # Underdispersion needs its own law; refuse by name, never collapse.
    try:
        op.prob_over(2.0, 2.5, variance_ratio=0.8)
    except ValueError as exc:
        assert "underdispersed" in str(exc)
    else:
        raise AssertionError("variance ratio below 1 must refuse")


def test_offsides_exact_outcomes_lawful_direction_only():
    assert op.is_selectable_outcome("Over 2.5") is True
    assert op.is_selectable_outcome("3 or more") is True
    assert op.is_selectable_outcome("Under 2.5") is False
    assert op.is_selectable_outcome("GG-No") is False
    assert op.is_selectable_outcome("Exactly 3") is False
    rows = op.price_offsides(
        [_leg(outcome="Exactly 3"), _leg(outcome="Under 3.5")],
        **_rates())
    # Exact and Under outcomes price for census, never selectable.
    assert all(row["priced"] for row in rows)
    assert all(row["selectable"] is False for row in rows)
    total = sum(op.prob_exact(3.7, k) for k in range(0, 40))
    assert abs(total - 1.0) < 1e-9


def test_offsides_offered_equals_considered():
    offered = [
        _leg(),
        _leg(market="Home Offsides Over/Under", outcome="Over 1.5"),
        _leg(market="Away Offsides Over/Under", outcome="Over 1.5"),
        _leg(market="Throw-ins Over/Under", outcome="Over 30.5"),
        _leg(outcome="Banana"),
    ]
    rows = op.price_offsides(offered, **_rates())
    assert len(rows) == len(offered)
    assert rows[3]["priced"] is False and "unknown market" in rows[3]["reason"]
    assert rows[4]["priced"] is False and "unknown outcome" in rows[4]["reason"]
    assert all(row["priced"] for row in rows[:3])
    assert [row["scope"] for row in rows[:3]] == ["total", "home", "away"]


def test_offsides_missing_data_named_not_invented():
    assert op.MISSING_DATA_REASON == "Not publicly available"
    for over in (dict(home_for=None), dict(league_mean_per_team=None),
                 dict(away_sample=None), dict(home_for=float("nan")),
                 dict(away_for=True)):
        rows = op.price_offsides([_leg()], **_rates(**over))
        assert rows[0]["priced"] is False
        assert rows[0]["probability"] is None
        assert op.MISSING_DATA_REASON in rows[0]["reason"]


def test_offsides_exact_triple_identity():
    identity = op.exact_identity(
        "Offsides Over/Under", "total", "Over 3.5")
    assert identity == {"market_name": "Offsides Over/Under",
                        "specifier": "total", "outcome": "Over 3.5"}
    rows = op.price_offsides([_leg()], **_rates())
    assert rows[0]["identity"] == identity
    for bad in (("", "total", "Over 3.5"), ("Offsides Over/Under", "", "Over 3.5"),
                ("Offsides Over/Under", "total", None)):
        try:
            op.exact_identity(*bad)
        except ValueError:
            pass
        else:
            raise AssertionError("incomplete identity must refuse")


def test_offsides_multiplicative_expectation_with_shrinkage():
    mu_home, mu_away = op.team_expectations(**_rates())
    k = op.SHRINKAGE_K
    league = 1.75
    home_for = (5 * 2.0 + k * league) / (5 + k)
    away_against = (5 * 1.9 + k * league) / (5 + k)
    assert abs(mu_home - home_for * away_against / league) < 1e-12
    assert mu_home > 0 and mu_away > 0
    # A bigger sample shrinks less toward the league mean.
    big_home, _ = op.team_expectations(
        **_rates(home_sample=50, away_sample=50))
    assert abs(big_home - 2.0 * 1.9 / league) < abs(
        mu_home - 2.0 * 1.9 / league)


def test_offsides_no_odds_gate():
    cheap = op.price_offsides([_leg(odds=1.01)], **_rates())[0]
    long = op.price_offsides([_leg(odds=50.0)], **_rates())[0]
    assert cheap["probability"] == long["probability"]
    assert cheap["selectable"] is True and long["selectable"] is True


def test_offsides_classify_spellings_once():
    assert op.classify("Offsides Over/Under") == "offsides"
    assert op.classify("Home Offsides Over/Under") == "offsides"
    assert op.classify("Fouls Over/Under") is None
    assert op.classify("Total Bookings") is None
    assert op.classify(None) is None
