"""Tests for the fouls pricing candidate (lane 4389).

Purpose: bind the lane 4367 slice 4 and lane 4378 contract for
fouls before the module lands. Written before the module, so
the first state is an honest import failure.

Inputs: synthetic last-5 fouls rates and offered market rows.
Outputs: pass only when every offered fouls outcome is priced
or named, Under is never selectable, thin or corrupt data
refuses by name, and identity triples survive untouched.
Failure behaviour: any invented rate, copied corners constant
or silent drop fails by name.
"""

import fouls_pricing as fp

RATES = {
    "home": {"for": 13.0, "against": 10.0, "n": 5},
    "away": {"for": 12.0, "against": 11.0, "n": 5},
}

OFFERED = [
    {"market": "Fouls Over/Under", "specifier": "total=23.5",
     "outcomes": {"Over 23.5": 1.90, "Under 23.5": 1.90}},
    {"market": "Home Team Total Fouls", "specifier": "total=12.5",
     "outcomes": {"Over 12.5": 2.00}},
    {"market": "Away Team Total Fouls", "specifier": "total=11.5",
     "outcomes": {"Over 11.5": 1.85}},
]


def test_fouls_total_home_away_lines_all_priced():
    rows = fp.price_fouls(RATES, OFFERED)
    assert len(rows) == 4
    assert all(r["priced"] for r in rows)
    assert {r["market"] for r in rows} == {
        "Fouls Over/Under", "Home Team Total Fouls",
        "Away Team Total Fouls"}
    for r in rows:
        assert 0.0 < r["prob"] < 1.0
        assert r["specifier"] and r["outcome"]


def test_fouls_under_priced_census_never_selectable():
    rows = fp.price_fouls(RATES, OFFERED)
    under = [r for r in rows if r["outcome"].startswith("Under")]
    assert len(under) == 1
    assert under[0]["priced"] is True
    assert under[0]["selectable"] is False
    assert fp.is_selectable_outcome("Over 23.5") is True
    assert fp.is_selectable_outcome("Under 23.5") is False


def test_fouls_spellings_classify_once():
    assert fp.classify("Fouls Over/Under") == "fouls"
    assert fp.classify("Total Fouls") == "fouls"
    assert fp.classify("Total Bookings") != "fouls"
    assert fp.classify("Total Cards") != "fouls"
    assert fp.classify("Offsides Over/Under") != "fouls"
    assert fp.classify("Throw-ins Over/Under") != "fouls"
    assert fp.classify(None) is None


def test_fouls_variance_ratio_starting_value_not_corners():
    # Corners 1.35 is measured for corners. Fouls carries the
    # selector_grid starting value 1.20, labelled unmeasured
    # until the held-out refit runs. Never claim measured.
    assert fp.VARIANCE_RATIO == 1.20
    assert fp.VARIANCE_RATIO != 1.35
    assert fp.VARIANCE_RATIO_MEASURED is False
    assert fp.VARIANCE_RATIO_SOURCE == "selector_grid_starting_value"
    assert fp.LEAGUE_MEAN_PER_TEAM == 11.5


def test_fouls_thin_sample_quarantined_no_invented_rate():
    thin = {"home": {"for": 13.0, "against": 10.0, "n": 2},
            "away": {"for": 12.0, "against": 11.0, "n": 5}}
    rows = fp.price_fouls(thin, OFFERED)
    assert len(rows) == 4
    assert all(not r["priced"] for r in rows)
    assert {r["reason"] for r in rows} == {"thin_sample_quarantine"}


def test_fouls_missing_data_named_not_invented():
    rows = fp.price_fouls(None, OFFERED)
    assert len(rows) == 4
    assert {r["reason"] for r in rows} == {"not_publicly_available"}
    corrupt = {"home": {"for": 99.0, "against": 10.0, "n": 5},
               "away": {"for": 12.0, "against": 11.0, "n": 5}}
    rows = fp.price_fouls(corrupt, OFFERED)
    assert {r["reason"] for r in rows} == {"rate_above_plausibility_cap"}


def test_fouls_referee_unresolved_named_not_averaged():
    rows = fp.price_fouls(RATES, OFFERED,
                          referee={"resolved": False})
    assert all(r["referee_reason"] == fp.REFEREE_UNRESOLVED_REASON
               for r in rows)
    plain = fp.price_fouls(RATES, OFFERED)
    # Unresolved referee changes no probability. No average is
    # invented and no factor is applied.
    assert [r["prob"] for r in rows] == [r["prob"] for r in plain]


def test_fouls_unmapped_spelling_and_exact_outcome_named():
    offered = [
        {"market": "Fouls - 1st Half", "specifier": "",
         "outcomes": {"Over 11.5": 1.90}},
        {"market": "Total Fouls", "specifier": "",
         "outcomes": {"23": 8.00}},
        {"market": "Total Cards", "specifier": "",
         "outcomes": {"Over 3.5": 1.90}},
    ]
    rows = fp.price_fouls(RATES, offered)
    assert [r["reason"] for r in rows] == [
        "market_spelling_unmapped", "outcome_not_a_line",
        "not_fouls_family"]
    assert all(not r["selectable"] for r in rows)


def test_fouls_expectation_shrinks_to_league_mean():
    exp = fp.team_expectations(RATES)
    assert exp is not None
    # Raw home 13*11/11.5 = 12.43, shrunk toward 11.5.
    assert 11.5 < exp["home"] < 12.43
    assert exp["total"] == exp["home"] + exp["away"]
    assert fp.team_expectations(None) is None


def test_fouls_nb_over_prob_monotone_and_push_whole_line():
    p_low, _ = fp.nb_over_prob(23.0, 20.5)
    p_high, _ = fp.nb_over_prob(23.0, 26.5)
    assert p_low > 0.5 > p_high
    _, push = fp.nb_over_prob(23.0, 23.0)
    assert push > 0.0
    _, push_half = fp.nb_over_prob(23.0, 23.5)
    assert push_half == 0.0
