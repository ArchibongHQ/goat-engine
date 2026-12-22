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
    assert block["line_distance_basis"] == "mu_total"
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
        # Real shape from unified_pivot: pivot_record, never pivot_from.
        "pivot_record": {"original_story": "GOALS_LOW",
                         "original_market": "Under 2.5",
                         "dominant_team": "home", "expected_gd": 0.9,
                         "cushion_pass": True, "edge_pts": 4.0,
                         "cushion": 0.4, "line": -0.5},
        "selection": {"market": "Asian Handicap", "outcome": "Home -0.5",
                      "line": -0.5, "odds": 2.0, "p_stats": 0.55,
                      "p_fair": 0.50, "final_p": 0.51, "ev": 0.02},
    }
    out = oe.stamp_one_engine(verdict, feats={}, slip_eligible=False)
    pivot = out["one_engine"]["pivot"]
    assert pivot["pivoted"] is True
    assert pivot["from"] == "Under 2.5"
    assert pivot["to"] == "Asian Handicap Home -0.5"
    assert pivot["record"]["original_story"] == "GOALS_LOW"
    assert pivot["record"]["cushion_pass"] is True
    # M2: an AH line against expected total goals is not a distance.
    assert out["one_engine"]["line_distance_from_central"] is None
    assert out["one_engine"]["line_distance_basis"] == "not_applicable"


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
        # Clean manifest, as analyse_fixture stamps it. The absent
        # manifest case fails closed and is covered in
        # test_market_manifest.
        "market_manifest": {"eventId": "sr:match:3", "raw_markets": 1,
                            "raw_outcomes": 2, "counts": {},
                            "sha256": "0" * 64, "unmodeled": [],
                            "problems": []},
    }
    rec = oe.board_record(verdict)
    assert "story_verdict" not in rec
    assert rec["market"] == "Over/Under"
    assert rec["confidence"] == 62.0
    assert rec["one_engine"]["blend"]["live_arm"] == "20/80"
    assert rec["one_engine"]["blend"]["logged_arm"] == "35/65"
    assert rec["published_score"]["version"] == oe.PUBLISHED_SCORE_VERSION
    # H3: eligibility is unknown until the later gates decide. It
    # must never default True at stamp time, and unknown records do
    # not enter slip ranking.
    assert rec["slip_eligible"] is None
    assert rec["one_engine"]["slip_eligible"] is None
    assert rec["one_engine"]["slip_eligible_state"] == (
        "unknown_until_gates")
    assert oe.rank_slip_eligible([rec]) == []
    # M3: stamped without feats at merge time, coverage is missing,
    # not thin.
    assert rec["one_engine"]["coverage"]["tier"] == "missing"
    assert rec["one_engine"]["coverage"]["feats_present"] is False
    # The gate that decides updates both levels; only then ranking
    # admits the record.
    oe.set_slip_eligible(rec, True, basis="board_gate")
    assert rec["slip_eligible"] is True
    assert rec["one_engine"]["slip_eligible"] is True
    assert oe.rank_slip_eligible([rec]) == [rec]
    # Idempotent: merging an already one-engine record changes nothing.
    assert oe.board_record(rec) == rec


def test_handoff_promotion_keeps_story_event_and_odds_check():
    verdict = {"no_bet": False,
               "selection": {"market": "Over/Under",
                             "outcome": "Over 2.5", "eligible": True,
                             "final_p": 0.62, "ev": 0.1},
               "story_verdict": {
                   "market": "Over/Under", "outcome": "Over 2.5",
                   "story": "GOALS_HIGH", "eventId": "sr:match:9",
                   "odds_check": {"book_odds": 1.8}}}
    rec = oe.board_record(verdict)
    assert rec["story"] == "GOALS_HIGH"
    assert rec["eventId"] == "sr:match:9"
    assert rec["odds_check"] == {"book_odds": 1.8}


def test_seeded_wrong_tree_modules_are_never_used():
    # H1 proof in a fresh process: seed plain-name modules from a
    # wrong tree, then load both real modules by explicit path.
    # Blend arms must come from this tree, the seeded fakes must
    # stay untouched in sys.modules, and no plain name may be
    # registered or kept by setdefault.
    import subprocess
    files_dir = os.path.realpath(os.path.join(
        os.path.dirname(__file__), ".."))
    script = (
        "import importlib.util, os, sys, types\n"
        "files = %r\n"
        "sys.path.insert(0, files)\n"
        "for name in ('one_engine', 'story_selector'):\n"
        "    fake = types.ModuleType(name)\n"
        "    fake.__file__ = '/wrong/tree/' + name + '.py'\n"
        "    fake.blend_arms = lambda *a: {'live_arm': 'WRONG'}\n"
        "    sys.modules[name] = fake\n"
        "def load(stem):\n"
        "    path = os.path.join(files, stem + '.py')\n"
        "    spec = importlib.util.spec_from_file_location("
        "'seeded_' + stem, path)\n"
        "    mod = importlib.util.module_from_spec(spec)\n"
        "    sys.modules[spec.name] = mod\n"
        "    spec.loader.exec_module(mod)\n"
        "    return mod\n"
        "ss = load('story_selector')\n"
        "leg = ss.leg_probabilities(0.70, 0.0, 1.80, 0.60)\n"
        "assert leg['blend_arms']['live_arm'] == '20/80', leg\n"
        "assert leg['blend_arms']['logged_arm'] == '35/65', leg\n"
        "oe = load('one_engine')\n"
        "real_ss = oe._ss()\n"
        "assert os.path.realpath(real_ss.__file__) == os.path.join("
        "files, 'story_selector.py'), real_ss.__file__\n"
        "assert sys.modules['one_engine'].__file__.startswith("
        "'/wrong/tree/')\n"
        "assert sys.modules['story_selector'].__file__.startswith("
        "'/wrong/tree/')\n"
        "print('seeded-ok')\n" % files_dir)
    out = subprocess.run([sys.executable, "-c", script],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert "seeded-ok" in out.stdout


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
    def test_handoff_promotion_keeps_story_event_and_odds_check(self):
        test_handoff_promotion_keeps_story_event_and_odds_check()
    def test_seeded_wrong_tree_modules_are_never_used(self):
        test_seeded_wrong_tree_modules_are_never_used()
    def test_live_callers_use_one_engine_entry(self):
        test_live_callers_use_one_engine_entry()


if __name__ == '__main__':
    unittest.main()
