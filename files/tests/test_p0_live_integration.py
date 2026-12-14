"""P0 LIVE integration tests (constrained argmax, rule 17 preserved)."""
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import p0_live  # noqa: E402


def _verdict():
    return {"eventId": "sr:match:1", "verdict": "SELECTION",
            "home": "A", "away": "B", "market": "1X2", "outcome": "Home",
            "market_id": "1", "specifier": "", "odds": 2.0,
            "confidence": 50.0, "implied_prob": 47.0, "raw_prob": 52.0,
            "value_edge": 1.0, "raw_edge": 5.0, "combined_score": 40.0,
            "market_family": "1x2", "rationale": "old",
            "story_pick": {"market": "1X2", "outcome": "Home"},
            "evaluated_families": {}}


def _cands():
    # batch-5 shape: percents, combined_score; Under candidate is argmax
    return {"sr:match:1": {"model": {"ph": .5, "pd": .25, "pa": .25},
            "cands": [
                {"market_name": "1X2", "outcome": "Home", "family": "1x2",
                 "specifier": "", "odds": 2.0, "raw_pct": 52.0,
                 "imp_pct": 47.0, "value_edge": 1.0, "raw_edge": 5.0,
                 "conf": 50.0, "combined_score": 40.0, "market_id": "1"},
                {"market_name": "Over/Under", "outcome": "Over 1.5",
                 "family": "totals", "specifier": "total=1.5", "odds": 1.35,
                 "raw_pct": 78.0, "imp_pct": 72.0, "value_edge": 4.0,
                 "raw_edge": 6.0, "conf": 74.0, "combined_score": 55.0,
                 "market_id": "18", "direction": "over"},
                {"market_name": "Over/Under", "outcome": "Under 2.5",
                 "family": "totals", "specifier": "total=2.5", "odds": 1.9,
                 "raw_pct": 60.0, "imp_pct": 50.0, "value_edge": 6.0,
                 "raw_edge": 10.0, "conf": 58.0, "combined_score": 61.0,
                 "market_id": "18", "direction": "under"},
            ]}}


def _events():
    return {"sr:match:1": {"eventId": "sr:match:1", "markets": [
        {"id": "18", "specifier": "total=1.5", "outcomes": [
            {"desc": "Over 1.5", "odds": 1.9},
            {"desc": "Under 1.5", "odds": 1.9}]}]}}


def test_global_argmax_under_pivots_to_best_non_under():
    # Doctrine (14 Dec audit): story-first governs. Story pick is
    # 1X2 Home, so argmax runs only inside the story-aligned set:
    # the higher-scored non-aligned Over 1.5 (55.0) does NOT displace
    # it, and the Under argmax (61.0) pivots to the aligned landing.
    # Rule 17 preserved, 0 Under shipped, pivot recorded.
    v = [_verdict()]
    rep, shadow, devig = p0_live.apply_global_argmax(
        v, _cands(), _events(), "2026-12-14", env={})
    assert rep["live"] and rep["under_live"] == 0
    assert rep["under_argmax"] == 1 and rep["pivoted"] == 1
    assert rep["story_first_aligned"] == 1
    assert v[0]["market"] == "1X2" and v[0]["outcome"] == "Home"
    assert v[0]["p0_live"]["selector"] == "story_first_argmax_aligned"
    assert v[0]["p0_live"]["under_direction"] is False
    assert v[0]["pivoted"] is True
    assert "Under 2.5" in v[0]["original_under_market"]
    assert shadow  # paired record still written


def test_doctrine_kill_switch_reverts_to_global_argmax():
    # GOAT_DOCTRINE_STORY_FIRST=0: plain constrained global argmax --
    # Under argmax pivots to best non-Under overall (Over 1.5, 55.0).
    v = [_verdict()]
    rep, shadow, devig = p0_live.apply_global_argmax(
        v, _cands(), _events(), "2026-12-14",
        env={"GOAT_DOCTRINE_STORY_FIRST": "0"})
    assert rep["live"] and rep["swapped"] == 1 and rep["under_live"] == 0
    assert rep["under_argmax"] == 1 and rep["pivoted"] == 1
    assert v[0]["market"] == "Over/Under" and v[0]["outcome"] == "Over 1.5"
    assert v[0]["p0_live"]["selector"] == \
        "global_argmax_constrained_non_under"
    assert rep["devig_repriced"] == 1 and devig[0]["decides"] is True
    assert abs(v[0]["implied_prob"] - 50.0) < 0.2


def test_kill_switch_reverts_to_story_pick():
    v = [_verdict()]
    rep, _, _ = p0_live.apply_global_argmax(
        v, _cands(), _events(), "2026-12-14", env={"GOAT_P0_LIVE": "0"})
    assert not rep["live"] and rep["swapped"] == 0
    assert v[0]["market"] == "1X2"


def test_devig_live_shin_3way_power_2way():
    import goat_pricing
    assert goat_pricing.devig_live([2.0, 3.4, 3.8])["method"] == "shin"
    assert goat_pricing.devig_live([1.9, 1.9])["method"] == "power"
    assert goat_pricing.devig_live([2.0, 3.4, 3.8])["decides"] is True


def test_claims_table_honest_insufficiency():
    table = p0_live.claims_table()
    assert table and all(not r["publishable"] for r in table)


def test_harm_monitor_reports_without_flipping(tmp_path):
    rep = p0_live.harm_report(str(tmp_path))
    assert rep["paired_rows_found"] == 0
    assert "human" in rep["kill_switch"]


import pathlib  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402


class TestP0Live(unittest.TestCase):
    def test_argmax(self):
        test_global_argmax_under_pivots_to_best_non_under()

    def test_doctrine_kill(self):
        test_doctrine_kill_switch_reverts_to_global_argmax()

    def test_kill(self):
        test_kill_switch_reverts_to_story_pick()

    def test_devig(self):
        test_devig_live_shin_3way_power_2way()

    def test_claims(self):
        test_claims_table_honest_insufficiency()

    def test_harm(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        test_harm_monitor_reports_without_flipping(
            pathlib.Path(tmp))


if __name__ == "__main__":
    unittest.main()
