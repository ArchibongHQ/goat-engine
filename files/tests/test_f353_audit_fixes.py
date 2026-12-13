"""F-353 audit fixes 1-3: specifier identity, inactive outcomes,
injuries decision shape."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import inventory_widening as iw
import ne2_packet_adapter as adapter


def raw_market(spec, outcomes, mid="18", name="Over/Under"):
    return {"id": mid, "name": name, "desc": name, "group": "Main",
            "status": 0, "specifier": spec, "outcomes": outcomes,
            "lastOddsChangeTime": 123}


def oc(desc, odds, active=1, prob="0.5"):
    return {"desc": desc, "odds": str(odds), "isActive": active,
            "probability": prob, "id": desc}


def test_flatten_keeps_specifier():
    flat = iw.flatten_markets([raw_market("total=2.5", [oc("Over 2.5", 1.9)])])
    assert flat[0]["specifier"] == "total=2.5"


def test_merge_keeps_distinct_specifier_lines():
    existing = iw.flatten_markets([
        raw_market("total=1.5", [oc("Over 1.5", 1.3)]),
        raw_market("total=2.5", [oc("Over 2.5", 1.9)]),
        raw_market("total=3.5", [oc("Over 3.5", 3.1)]),
    ])
    fetched = iw.flatten_markets([
        raw_market("total=2.5", [oc("Over 2.5", 2.0)]),
    ])
    merged, added = iw.merge_markets(existing, fetched)
    assert len(merged) == 3, merged
    assert added == 0
    by_spec = {m["specifier"]: m for m in merged}
    assert by_spec["total=2.5"]["outcomes"]["Over 2.5"] == 2.0


def test_merge_legacy_rows_without_specifier_not_collapsed():
    # Rows stored before F-353 have no specifier key; distinct desc
    # lines must survive, and a fetched specifier row must not
    # destroy a legacy row.
    legacy = [{"id": "18", "name": "Over/Under", "desc": "Over/Under",
               "outcomes": {"Over 1.5": 1.3}},
              {"id": "18", "name": "Over/Under", "desc": "Over/Under",
               "outcomes": {"Over 2.5": 1.9}}]
    fetched = iw.flatten_markets([raw_market("total=2.5", [oc("Over 2.5", 2.0)])])
    merged, _ = iw.merge_markets(legacy, fetched)
    assert len(merged) >= 2


def test_inactive_outcomes_not_stored_as_live():
    flat = iw.flatten_markets([raw_market("total=2.5", [
        oc("Over 2.5", 1.9, active=1),
        oc("Under 2.5", 1.9, active=0),
    ])])
    m = flat[0]
    assert m["outcomes"] == {"Over 2.5": 1.9}
    assert "Under 2.5" not in m["outcomes_probability"]
    assert m["outcomes_inactive"] == ["Under 2.5"]


def test_inactive_bool_and_string_forms():
    flat = iw.flatten_markets([raw_market("", [
        oc("1", 2.0, active=True), oc("X", 3.0, active=False),
        oc("2", 4.0, active="0")])])
    assert flat[0]["outcomes"] == {"1": 2.0}
    assert sorted(flat[0]["outcomes_inactive"]) == ["2", "X"]


def _enr(home_inj, away_inj, leaders=None):
    def blk(vals):
        return {"confirmed_injuries_gismo": {"value": vals},
                "confirmed_injuries_fotmob": {"value": None}}
    return {"enrichment": {
        "squad_availability": {"home": blk(home_inj), "away": blk(away_inj)},
        "season_leaders": {"top_scorers": {"value": leaders or []}}}}


def test_injuries_decision_shape_counts_confirmed_missing():
    home = [{"player": "A One", "missing": 1, "doubtful": 0},
            {"player": "B Two", "missing": 1, "doubtful": 0},
            {"player": "C Three", "missing": 0, "doubtful": 1}]
    out = adapter.enrichment_for(_enr(home, []))
    inj = out["injuries"]
    assert isinstance(inj, dict)
    assert inj["home"]["missing_usual_starters"] == 2
    assert inj["away"]["missing_usual_starters"] == 0
    assert inj["home"]["top_scorer_out"] is False


def test_injuries_top_scorer_out_matches_season_leader():
    home = [{"player": "Segal, Gabe", "missing": 1, "doubtful": 0}]
    leaders = [{"name": "Segal, Gabriel North", "goals": 12}]
    out = adapter.enrichment_for(_enr(home, [], leaders))
    assert out["injuries"]["home"]["top_scorer_out"] is True


def test_injuries_empty_is_neutral_shape():
    out = adapter.enrichment_for(_enr([], []))
    assert out["injuries"]["home"]["missing_usual_starters"] == 0
    assert out["injuries"]["home"]["top_scorer_out"] is False

def test_suspended_market_outcomes_not_priced():
    flat = iw.flatten_markets([{"id": 1, "name": "1X2", "desc": "", "status": 1,
                             "outcomes": [{"desc": "Home", "odds": 2.0, "isActive": 1}]}])
    assert flat[0]["outcomes"] == {}
    assert flat[0]["outcomes_inactive"] == ["Home"]

def test_coverage_families_include_referees_topcards():
    import coverage_honesty
    assert "stats_season_referees" in coverage_honesty.FAMILIES
    assert "stats_season_topcards" in coverage_honesty.FAMILIES
