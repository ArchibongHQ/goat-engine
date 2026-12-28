"""Tests for the half/full pricing candidate (lane 4399).

Purpose: bind the lane 4379 slice 2 contract for half/full
before the module lands. Written before the module, so the
first state is an honest import failure.

Inputs: a hand-built correlated half tensor and offered
market rows with exact identity triples.
Outputs: pass only when the nine joint outcomes sum to one,
margins reconcile with the same tensor, combos price from
joint cells and never from independence multiplication,
banned directions are census only, and bad tensors or
unmapped spellings refuse by name.
Failure behaviour: any invented probability, silent
renormalisation or silent drop fails by name.
"""

import pytest

import half_full_pricing as hf

# Correlated tensor keyed by (h1, a1, h2, a2). Half and full
# results move together, so joint prices differ from margin
# products on purpose.
TENSOR = {
    (1, 0, 1, 0): 0.30,
    (1, 0, 0, 1): 0.10,
    (0, 0, 1, 0): 0.20,
    (0, 0, 0, 0): 0.15,
    (0, 1, 0, 1): 0.15,
    (0, 0, 0, 1): 0.10,
}

OFFERED = [
    {"market": "Halftime/Fulltime", "specifier": "",
     "outcomes": {"Home/Home": 3.10, "Home/Draw": 9.50,
                  "Home/Away": 41.0, "Draw/Home": 4.60,
                  "Draw/Draw": 5.20, "Draw/Away": 8.00,
                  "Away/Home": 34.0, "Away/Draw": 12.0,
                  "Away/Away": 6.10}},
]


def test_nine_joint_cells_sum_to_one():
    cells = hf.half_full_cells(TENSOR)
    assert len(cells) == 9
    assert sum(cells.values()) == pytest.approx(1.0)
    assert cells[("Home", "Home")] == pytest.approx(0.30)
    assert cells[("Draw", "Home")] == pytest.approx(0.20)
    assert cells[("Home", "Away")] == pytest.approx(0.0)


def test_margins_reconcile_with_same_tensor():
    cells = hf.half_full_cells(TENSOR)
    half, full = hf.margins(TENSOR)
    for token in ("Home", "Draw", "Away"):
        assert half[token] == pytest.approx(
            sum(p for (h, _f), p in cells.items() if h == token))
        assert full[token] == pytest.approx(
            sum(p for (_h, f), p in cells.items() if f == token))
    assert half == {"Home": pytest.approx(0.40),
                    "Draw": pytest.approx(0.45),
                    "Away": pytest.approx(0.15)}
    assert full == {"Home": pytest.approx(0.50),
                    "Draw": pytest.approx(0.25),
                    "Away": pytest.approx(0.25)}


def test_plain_nine_priced_exact_triples_no_odds_gate():
    rows = hf.price_half_full(TENSOR, OFFERED)
    assert len(rows) == 9
    assert all(r["priced"] and r["selectable"] for r in rows)
    assert sum(r["prob"] for r in rows) == pytest.approx(1.0)
    by_outcome = {r["outcome"]: r for r in rows}
    assert by_outcome["Home/Home"]["prob"] == pytest.approx(0.30)
    assert by_outcome["Home/Home"]["market"] == "Halftime/Fulltime"
    assert by_outcome["Home/Home"]["specifier"] == ""
    assert by_outcome["Home/Home"]["odds"] == 3.10
    cheap = hf.price_half_full(TENSOR, [
        {"market": "HT/FT", "specifier": "x=1",
         "outcomes": {"Away/Away": 1.01, "Draw/Draw": 50.0}}])
    assert all(r["priced"] and r["selectable"] for r in cheap)


def test_combo_prices_joint_not_independence():
    rows = hf.price_half_full(TENSOR, [
        {"market": "Halftime/Fulltime & Total", "specifier": "",
         "outcomes": {"Home/Home & Over 1.5": 3.40}}])
    assert rows[0]["priced"] and rows[0]["selectable"]
    # Joint sum is the single 2-0 cell. The independence
    # product 0.30 x 0.55 = 0.165 is the named defect.
    assert rows[0]["prob"] == pytest.approx(0.30)
    assert rows[0]["prob"] != pytest.approx(0.30 * 0.55)


def test_first_half_total_combo_uses_half_goals():
    rows = hf.price_half_full(TENSOR, [
        {"market": "HT/FT & 1st Half Total", "specifier": "",
         "outcomes": {"Home/Home & Over 0.5": 3.20,
                      "Draw/Home & Over 0.5": 9.00}}])
    by_outcome = {r["outcome"]: r for r in rows}
    assert by_outcome["Home/Home & Over 0.5"]["prob"] == \
        pytest.approx(0.30)
    assert by_outcome["Draw/Home & Over 0.5"]["prob"] == \
        pytest.approx(0.0)


def test_banned_directions_census_only_never_selectable():
    rows = hf.price_half_full(TENSOR, [
        {"market": "Halftime/Fulltime & Total", "specifier": "",
         "outcomes": {"Home/Home & Under 2.5": 2.90}},
        {"market": "Halftime/Fulltime & Both Teams Score",
         "specifier": "",
         "outcomes": {"Home/Home & No": 3.00,
                      "Draw/Draw & Yes": 7.50}}])
    by_outcome = {r["outcome"]: r for r in rows}
    under = by_outcome["Home/Home & Under 2.5"]
    assert under["priced"] and not under["selectable"]
    assert under["prob"] == pytest.approx(0.30)
    gg_no = by_outcome["Home/Home & No"]
    assert gg_no["priced"] and not gg_no["selectable"]
    gg_yes = by_outcome["Draw/Draw & Yes"]
    assert gg_yes["priced"] and gg_yes["selectable"]
    assert gg_yes["prob"] == pytest.approx(0.0)


def test_bad_tensor_refuses_by_name_never_renormalised():
    for bad, reason in [
            (None, "tensor_missing"),
            ({}, "tensor_missing"),
            ({(0, 0, 0, 0): 0.9}, "tensor_not_normalised"),
            ({(0, 0, 0, 0): 1.1, (1, 0, 0, 0): -0.1},
             "tensor_negative"),
            ({(True, 0, 0, 0): 1.0}, "tensor_malformed"),
            ({(0, 0, 0): 1.0}, "tensor_malformed")]:
        rows = hf.price_half_full(bad, OFFERED)
        assert len(rows) == 9
        assert all(not r["priced"] and not r["selectable"]
                   and r["prob"] is None
                   and r["reason"] == reason for r in rows)


def test_unmapped_spelling_and_outcome_named_no_drop():
    rows = hf.price_half_full(TENSOR, [
        {"market": "Half Time Result", "specifier": "",
         "outcomes": {"Home": 2.10}},
        {"market": "Halftime/Fulltime", "specifier": "",
         "outcomes": {"Home/Win": 3.00, "1/1": 3.10}}])
    assert len(rows) == 3
    assert rows[0]["reason"] == "market_spelling_unmapped"
    assert rows[1]["reason"] == "outcome_unparseable"
    assert all(not r["priced"] for r in rows[:2])
    # Numeric 1/X/2 tokens are the same nine outcomes.
    assert rows[2]["priced"]
    assert rows[2]["prob"] == pytest.approx(0.30)
