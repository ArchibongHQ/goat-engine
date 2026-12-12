import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fixture_stream, slip_builder, board_gate

class TestGateEvents(unittest.TestCase):
    def test_slim_rows_keep_gate_fields_drop_outcomes(self):
        rows=[{"eventId":"sr:match:1","home":"A","away":"B","league":"L",
               "odds":{"markets":[{"name":"1X2","outcomes":{"Home":2.0}}]},
               "statscoverage":{"odds":True},
               "stats":{"stats_season_goals":True,
                        "h2h":[{"data":{"matches":[1,2,3]}}]}}]
        with tempfile.NamedTemporaryFile("w",suffix=".json",delete=False) as f:
            json.dump(rows,f); path=f.name
        out=fixture_stream.load_gate_events(path)
        self.assertEqual(out[0]["odds"]["markets"],[{"name":"1X2"}])
        self.assertEqual(out[0]["statscoverage"],{"odds":True})
        self.assertEqual(len(out[0]["stats"]["h2h"][0]["data"]["matches"]),3)

class TestHaircut(unittest.TestCase):
    def test_raw_prob_untouched(self):
        v={"market_family":"halves","value_edge":10.0,"raw_prob":80.0,"raw_edge":5.0}
        c=slip_builder.haircut_copy(v)
        self.assertEqual(c["raw_prob"],80.0)
        self.assertEqual(c["value_edge"],10.0)
        self.assertLess(c["ranking_edge"],10.0)

class TestFallthroughBasis(unittest.TestCase):
    def test_rescue_ranked_on_ev_vs_actual_price(self):
        # F-339 basis unification is ranking, not a hard filter
        # (coherence gate owns EV veto; D-63 C1 short-odds swap
        # candidates are value_edge-judged). Higher value_edge but
        # negative EV vs obtainable price ranks below positive EV.
        v={"market":"1X2","outcome":"Home","story_pick":{"market":"Over/Under","outcome":"Over"}}
        cand={"cands":[
            {"market":"Over/Under","outcome":"Over","family":"totals",
             "odds":1.30,"confidence":76.0,"value_edge":9.0,
             "raw_edge":2.0,"story_aligned":True},
            {"market":"Over/Under","outcome":"Over 2.5","family":"totals",
             "odds":2.00,"confidence":60.0,"value_edge":2.0,
             "raw_edge":2.0,"story_aligned":True}]}
        got=board_gate.fallthrough_candidate(v,cand)
        self.assertEqual(got["outcome"],"Over 2.5")
        self.assertGreater(got["ev_value"],0)

if __name__=="__main__":
    unittest.main()
