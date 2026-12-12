"""F-347: rescue iteration, runner-up alignment, family preservation."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate, data_honesty

def verdict(**kw):
    v = {"eventId": "sr:match:1", "home": "A", "away": "B",
         "level": "Senior", "verdict": "SELECTION",
         "market": "2nd Half - Double Chance", "outcome": "Home or Draw",
         "market_family": "halves", "odds": 1.26, "confidence": 82.7,
         "raw_prob": 82.7, "implied_prob": 74.4, "raw_edge": 8.3,
         "value_edge": 8.3, "data_score_published": 65.0,
         "story_data_100": 65.0, "verdict_data_score": 35.0,
         "thin_data": False, "story_thin_data": False,
         "story_pick": {"market": "Handicap", "outcome": "Away (+1.0)",
                        "family": "handicap_3way", "story": "RESULT_HANDICAP"},
         "story_runner_up": {"market": "AH", "outcome": "Away (+0.5)",
                             "family": "asian_handicap", "story": "RESULT_HANDICAP"},
         "story_disagrees": True, "story_aligned_fallthrough": False,
         "rationale": "lambda H 1.40 / A 1.10", "bookAs": {}}
    v.update(kw); return v

def cand(market, outcome, family, odds, conf, imp, raw_edge):
    return {"market": market, "outcome": outcome, "family": family,
            "odds": odds, "confidence": conf, "implied_prob": imp,
            "raw_edge": raw_edge, "value_edge": round(conf - imp, 1),
            "raw_prob": conf, "specifier": "", "market_id": "1"}

class F347(unittest.TestCase):
    def test_family_preserved_through_reconcile(self):
        v = verdict()
        data_honesty.reconcile(v)
        self.assertEqual(v["story_pick"]["family"], "handicap_3way")
        self.assertEqual(v["story_runner_up"]["family"], "asian_handicap")

    def test_runner_up_market_aligned(self):
        v = verdict()
        c = board_gate._cand_fields(cand("AH", "Away (+0.5)", "asian_handicap", 1.9, 60.0, 50.0, 10.0))
        self.assertTrue(board_gate._aligned(c, v))

    def test_rescue_iterates_past_failing_candidate(self):
        # Top aligned candidate: preview-lean side mismatch keeps
        # story_against; second aligned candidate must be tried.
        v = verdict(preview_majority="away")
        pool = {"cands": [
            cand("Handicap", "Home (+1.0)", "handicap_3way", 2.2, 70.0, 42.0, 28.0),
            cand("AH", "Away (+0.5)", "asian_handicap", 1.9, 60.0, 50.0, 10.0)]}
        # raw_edge 28 quarantines candidate 1 at pool stage; use 20
        pool["cands"][0]["raw_edge"] = 20.0
        rep = board_gate.apply_board_gate([v], {"sr:match:1": pool})
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertEqual(v["market"], "AH")

    def test_negative_ev_candidate_ranked_in_pool(self):
        # F-351 C-plus: negative EV on the gate basis never rejects
        # a story-aligned candidate; it is recorded on the
        # candidate and labels/penalty-ranks if assigned.
        v = verdict()
        bad = cand("AH", "Away (+0.5)", "asian_handicap", 1.30, 80.0, 70.0, 2.0)
        bad["raw_prob"] = 72.0  # coherence EV: 72*1.30-100 < 0
        ok = board_gate.fallthrough_candidates(v, {"cands": [bad]})
        self.assertEqual(len(ok), 1)
        self.assertLess(ok[0]["ev_value"], 0)
        self.assertEqual(v["fallthrough_rejections"], [])

    def test_no_candidate_restores_gated_pick(self):
        v = verdict()
        rep = board_gate.apply_board_gate([v], {"sr:match:1": {"cands": []}})
        # F-351 C-plus: labelled selection keeps its market,
        # penalty-ranked and slip-eligible, never No bet.
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertTrue(v["slip_eligible"])
        self.assertIn("story_unaligned", v["gate_labels"])
        self.assertGreater(v["ranking_penalty_pts"], 0)
        self.assertEqual(rep["counts"]["labelled_selections"], 1)

if __name__ == "__main__":
    unittest.main()
