"""Q8 one-engine + Q9 layered model (19 Dec 2026 approved package).

One engine finds the story, analyses and selects. One published score
ranks inside slip eligibility only. Blend arms 20/80 and 35/65 both
built; live arm chosen on evidence, other arm logged for scoring.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import one_engine as oe  # noqa: E402
import story_selector as ss  # noqa: E402


def test_blend_arms_both_built_live_is_20_80_with_reason():
    arms = oe.blend_arms(0.70, 0.60)
    assert arms["arms"]["20/80"] == 0.62
    assert arms["arms"]["35/65"] == 0.635
    assert arms["live_arm"] == "20/80"
    assert arms["live_p"] == 0.62
    assert arms["logged_arm"] == "35/65"
    assert arms["logged_p"] == 0.635
    assert "88.3" in arms["live_reason"]


def test_leg_probabilities_logs_both_blend_arms():
    leg = ss.leg_probabilities(0.70, 0.0, 1.80, 0.60)
    assert leg["final_p"] == 0.62
    assert leg["blend_arms"]["arms"]["35/65"] == 0.635
    assert leg["blend_arms"]["live_arm"] == "20/80"


def test_published_score_components_and_version():
    leg = {"final_p": 0.70, "ev": 0.05, "odds": 1.60}
    out = oe.published_score(leg, story_strength=0.8, coverage_tier="full",
                             odds_age_hours=1.0)
    assert out["version"] == oe.PUBLISHED_SCORE_VERSION
    assert set(out["components"]) == {
        "chance", "ev", "story", "coverage", "odds_age"}
    assert 0.0 <= out["score"] <= 100.0


def test_published_score_ranks_only_inside_slip_eligibility():
    rows = [
        {"eventId": "a", "slip_eligible": True,
         "published_score": {"score": 50.0}},
        {"eventId": "b", "slip_eligible": False,
         "published_score": {"score": 99.0}},
        {"eventId": "c", "slip_eligible": True,
         "published_score": {"score": 80.0}},
    ]
    ranked = oe.rank_slip_eligible(rows)
    assert [r["eventId"] for r in ranked] == ["c", "a"]


def test_coverage_vector_exposes_missingness():
    feats = {"xg_present": True, "fd_covered": True,
             "last5_present": False, "venue_n": 6, "h2h": None,
             "stats_present": True, "elo_present": False,
             "weather": {"present": False}, "previews_found": 0,
             "injuries": None, "corners_rates_verified": False}
    cov = oe.coverage_vector(feats, odds_age_hours=2.5)
    assert cov["present"]["xg"] is True
    assert cov["present"]["elo"] is False
    assert "elo" in cov["missing"]
    assert cov["odds_age_hours"] == 2.5
    assert cov["tier"] in ("full", "partial", "thin")


def test_layered_model_fits_blend_weight_where_data_allows():
    # Market is right, model is noise: fitted weight must shrink to market.
    rows = [{"p_stats": 0.9, "p_fair": 0.5, "won": i % 2 == 0}
            for i in range(400)]
    fit = oe.fit_blend_weight(rows)
    assert fit["fitted"] is True
    assert fit["n"] == 400
    assert fit["weight"] <= 0.20
    assert fit["brier"] <= fit["brier_market"] + 1e-9


def test_layered_model_keeps_prior_when_data_thin():
    fit = oe.fit_blend_weight([{"p_stats": 0.9, "p_fair": 0.5, "won": True}])
    assert fit["fitted"] is False
    assert fit["weight"] == 0.20


def test_one_engine_entry_stamps_coherent_record():
    verdict = {
        "eventId": "sr:match:1", "story": "GOALS_HIGH",
        "central": {"mu_total": 3.2, "mu_home": 1.9, "mu_away": 1.3},
        "story_scores": {"GOALS_HIGH": {"score": 0.8}, "HOME_DOMINANT": {"score": 0.4}},
        "arbitration_order": ["GOALS_HIGH", "HOME_DOMINANT"],
        "pivoted": False, "no_bet": False,
        "selection": {"market": "Over/Under", "outcome": "Over 2.5",
                      "line": 2.5, "odds": 1.80, "p_stats": 0.70,
                      "p_fair": 0.60, "final_p": 0.62, "ev": 0.10},
    }
    out = oe.stamp_one_engine(verdict, feats={"xg_present": True,
                                              "fd_covered": True,
                                              "venue_n": 6,
                                              "stats_present": True},
                              slip_eligible=True, odds_age_hours=1.0)
    block = out["one_engine"]
    assert block["central"]["mu_total"] == 3.2
    assert block["line_distance_from_central"] == 0.7
    assert block["blend"]["live_arm"] == "20/80"
    assert block["blend"]["logged_arm"] == "35/65"
    assert block["published_score"]["score"] > 0
    assert block["coverage"]["present"]["xg"] is True
    assert block["pivot"]["pivoted"] is False
    assert block["layers"]


def test_pivot_recorded_never_under_or_gg_no():
    verdict = {
        "eventId": "sr:match:2", "story": "GOALS_LOW",
        "central": {"mu_total": 1.8}, "story_scores": {},
        "arbitration_order": [], "pivoted": True, "no_bet": False,
        "pivot_from": "Under 2.5",
        "selection": {"market": "Asian Handicap", "outcome": "Home -0.5",
                      "line": -0.5, "odds": 2.0, "p_stats": 0.55,
                      "p_fair": 0.50, "final_p": 0.51, "ev": 0.02},
    }
    out = oe.stamp_one_engine(verdict, feats={}, slip_eligible=False)
    assert out["one_engine"]["pivot"] == {
        "pivoted": True, "from": "Under 2.5",
        "to": "Asian Handicap Home -0.5"}


def test_board_record_no_legacy_verdict_field():
    verdict = {
        "eventId": "sr:match:3", "story": "GOALS_HIGH", "no_bet": False,
        "central": {"mu_total": 3.2}, "story_scores": {},
        "arbitration_order": [], "pivoted": False,
        "selection": {"market": "Over/Under", "outcome": "Over 2.5",
                      "line": 2.5, "odds": 1.8, "p_stats": 0.7,
                      "p_fair": 0.6, "final_p": 0.62, "ev": 0.1,
                      "eligible": True},
        "story_verdict": {"market": "Over/Under", "outcome": "Over 2.5",
                          "confidence": 62.0, "findings": [],
                          "disagrees": False, "ev_value": 0.1},
    }
    rec = oe.board_record(verdict)
    assert "story_verdict" not in rec
    assert rec["market"] == "Over/Under"
    assert rec["confidence"] == 62.0
    assert rec["one_engine"]["blend"]["live_arm"] == "20/80"
    assert rec["one_engine"]["blend"]["logged_arm"] == "35/65"
    assert rec["published_score"]["version"] == oe.PUBLISHED_SCORE_VERSION
    assert rec["slip_eligible"] is True
    # Idempotent: merging an already one-engine record changes nothing.
    assert oe.board_record(rec) == rec


def test_board_record_gate_failed_never_slip_eligible():
    verdict = {"eventId": "sr:match:4", "no_bet": False,
               "selection": {"market": "Over/Under",
                             "outcome": "Over 2.5", "eligible": False,
                             "final_p": 0.9, "ev": 0.5},
               "story_verdict": {"market": "Over/Under",
                                 "outcome": "Over 2.5"}}
    rec = oe.board_record(verdict)
    assert rec["slip_eligible"] is False
    assert oe.rank_slip_eligible([rec]) == []


def test_live_callers_use_one_engine_entry():
    root = os.path.join(os.path.dirname(__file__), "..", "..")
    for rel in ("crons/daily/daily-oracle-early-pass__daily@22:00:00.md",
                "crons/daily/daily-oracle-midday-refresh__daily@12:00:00.md",
                "crons/daily/daily-oracle-pipeline__daily@01:00:00.md",
                "files/regenerate_board.py"):
        with open(os.path.join(root, rel), encoding="utf-8") as f:
            body = f.read()
        assert "one_engine.py" in body, rel
        assert "files/story_selector.py" not in body, rel
        assert '"story_selector.py"' not in body, rel
    assert callable(oe.main)
    with open(os.path.join(root, "files", "story_selector.py"),
              encoding="utf-8") as f:
        assert "Run files/one_engine.py" in f.read()


class OneEngineTests(unittest.TestCase):
    def test_blend_arms_both_built_live_is_20_80_with_reason(self):
        test_blend_arms_both_built_live_is_20_80_with_reason()
    def test_leg_probabilities_logs_both_blend_arms(self):
        test_leg_probabilities_logs_both_blend_arms()
    def test_published_score_components_and_version(self):
        test_published_score_components_and_version()
    def test_published_score_ranks_only_inside_slip_eligibility(self):
        test_published_score_ranks_only_inside_slip_eligibility()
    def test_coverage_vector_exposes_missingness(self):
        test_coverage_vector_exposes_missingness()
    def test_layered_model_fits_blend_weight_where_data_allows(self):
        test_layered_model_fits_blend_weight_where_data_allows()
    def test_layered_model_keeps_prior_when_data_thin(self):
        test_layered_model_keeps_prior_when_data_thin()
    def test_one_engine_entry_stamps_coherent_record(self):
        test_one_engine_entry_stamps_coherent_record()
    def test_pivot_recorded_never_under_or_gg_no(self):
        test_pivot_recorded_never_under_or_gg_no()
    def test_board_record_no_legacy_verdict_field(self):
        test_board_record_no_legacy_verdict_field()
    def test_board_record_gate_failed_never_slip_eligible(self):
        test_board_record_gate_failed_never_slip_eligible()
    def test_live_callers_use_one_engine_entry(self):
        test_live_callers_use_one_engine_entry()


if __name__ == '__main__':
    unittest.main()
