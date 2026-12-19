"""A3 closeout: headline fallback must use the slip-eligible pool.

Delivered board 18 Dec 2026: pool lists absent, Telegram Strongest 5
fell back to ranking every selection, so a thin pick and a
NOT_SUPPORTED pick headlined with no speculative label. The report
pool also missed NOT_SUPPORTED labels stored outside goal_verifier.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


br = _load("build_report")
bcm = _load("build_telegram_codes_message")


def pick(home, score, **kw):
    v = {"eventId": "sr:match:" + home, "home": home, "away": "Away",
         "league": "League", "kickoff_wat": "2026-12-18 20:00",
         "verdict": "SELECTION", "market": "Over/Under",
         "outcome": "Over 1.5", "specifier": "total=1.5",
         "odds": 1.5, "confidence": 80.0, "combined_score": score,
         "value_edge": 3.0, "ev_value": 10.0, "lb_ev": -0.1,
         "slip_eligible": True, "thin_data": False,
         "goal_verifier": {"evidence_audit": {"verdict": "SUPPORTED"}}}
    v.update(kw)
    return v


BOARD = [
    pick("ThinTop", 99.0, thin_data=True),
    pick("NotSupportedDirect", 98.0, evidence_verdict="NOT_SUPPORTED"),
    pick("NotSupportedSelfcheck", 97.0,
         engine_selfcheck={"evidence_audit": {"verdict": "NOT_SUPPORTED"}}),
    pick("Ineligible", 96.0, slip_eligible=False),
    pick("CleanA", 90.0),
    pick("CleanB", 85.0),
]


class TestHeadlinePoolFallback(unittest.TestCase):
    def test_report_pool_excludes_all_not_supported_locations(self):
        homes = [v["home"] for v in br.headline_pool(BOARD)]
        self.assertEqual(homes, ["CleanA", "CleanB"])

    def test_telegram_fallback_ranks_pool_only(self):
        chosen = bcm.strongest_five({}, BOARD)
        self.assertEqual([v["home"] for v in chosen],
                         ["CleanA", "CleanB"])

    def test_telegram_stored_list_filtered_to_pool(self):
        data = {"strongest_5": [v["eventId"] for v in BOARD]}
        chosen = bcm.strongest_five(data, BOARD)
        self.assertEqual([v["home"] for v in chosen],
                         ["CleanA", "CleanB"])

    def test_pool_summary_printed(self):
        line = bcm.headline_pool_line(BOARD)
        self.assertIn("headline pool: 2 of 6 selections", line)
        self.assertIn("1 thin", line)
        self.assertIn("2 audit NOT_SUPPORTED", line)
        self.assertIn("1 slip-ineligible", line)
        self.assertIn("CleanA", line)
        self.assertIn("CleanB", line)

    def test_pool_line_bounded_for_telegram_limit(self):
        board = [pick("Team%02d" % i, 90.0 - i) for i in range(60)]
        line = bcm.headline_pool_line(board)
        self.assertLess(len(line), 400)
        self.assertIn("headline pool: 60 of 60 selections", line)
        self.assertIn("and 57 more", line)


if __name__ == "__main__":
    unittest.main()
