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
    def test_negative_ev_vs_actual_price_rejected(self):
        v={"market":"1X2","outcome":"Home","story_pick":{"market":"Over/Under","outcome":"Over"}}
        cand={"cands":[{"market":"Over/Under","outcome":"Over","family":"totals",
                        "odds":1.30,"confidence":76.0,"value_edge":2.1,
                        "raw_edge":2.0,"story_aligned":True}]}
        self.assertIsNone(board_gate.fallthrough_candidate(v,cand))

if __name__=="__main__":
    unittest.main()
