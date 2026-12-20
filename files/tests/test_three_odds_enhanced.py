import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import three_odds_enhanced as sh


def leg(eid, odds, c_hat, pm, pmod=None, btts=None, fh=None):
    return {"eventId": eid, "home": eid, "away": "x",
            "ft_over15_odds": odds, "c_hat": c_hat, "p_market_pct": pm,
            "p_model_pct": pmod if pmod is not None else pm,
            "btts_implied": btts, "fh_over05_implied": fh,
            "kickoff_wat": "2026-12-19 20:00:00+01:00"}


class TestEnhanced(unittest.TestCase):
    def test_blend_ranking_market_weighted(self):
        pool = [leg("a", 1.25, 90, 70), leg("b", 1.15, 80, 85)]
        ranked = sh.rank_shadow(pool)
        self.assertEqual(ranked[0]["eventId"], "b")

    def test_boosts_and_demotion(self):
        pool = [leg("a", 1.2, 85, 80, pmod=92, btts=60, fh=70),
                leg("b", 1.2, 82, 80, btts=40, fh=60)]
        ranked = sh.rank_shadow(pool)
        self.assertTrue(ranked[-1]["demoted"])
        self.assertEqual(ranked[-1]["eventId"], "a")
        self.assertEqual(ranked[0]["boost"], 0.0)

    def test_swap_cap_top_half_ships_short(self):
        pool = [leg("a", 1.9, 80, 80), leg("b", 1.9, 79, 79),
                leg("c", 1.9, 78, 78), leg("d", 1.1, 60, 60)]
        ranked = sh.rank_shadow(pool)
        acc = sh.accumulate_shadow(ranked, {"cap": 5, "ceiling": 4.0,
                                            "target": 3.0})
        self.assertNotIn("d", [l["eventId"] for l in acc["legs"]])

    def test_record_and_proof_bar(self):
        pool = [leg("a", 1.2, 85, 83), leg("b", 1.25, 84, 80)]
        with tempfile.TemporaryDirectory() as td:
            rec = sh.record_shadow(td, "2026-12-19", pool, pool[:1])
            self.assertEqual(rec["shadow_legs"], 2)
            rows = [json.loads(x) for x in open(rec["path"])]
            self.assertTrue(all("weather" in r and "closing_odds" in r
                                for r in rows))
        settled = []
        for d in range(14):
            for i in range(5):
                settled.append({"date": f"2026-12-{d+1:02d}",
                                "in_live": True, "in_shadow": False,
                                "result": "W" if i < 3 else "L"})
                settled.append({"date": f"2026-12-{d+1:02d}",
                                "in_live": False, "in_shadow": True,
                                "result": "W" if i < 4 else "L"})
        rep = sh.paired_report(settled)
        self.assertEqual(rep["edge_pts"], 20.0)
        self.assertTrue(rep["proof_bar_met"])


if __name__ == "__main__":
    unittest.main()
