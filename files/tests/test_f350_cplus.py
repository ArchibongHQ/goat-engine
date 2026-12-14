import os,sys,unittest
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import goat_scoring, slip_builder, board_gate, scoring

class Cplus(unittest.TestCase):
    def test_story_binds_negative_edge_ineligible(self):
        c=[{"market":"Handicap","outcome":"Away (0:3)","edge":-20,"raw_prob":20,"eligible":False},
           {"market":"Handicap","outcome":"Home (0)","edge":15,"raw_prob":60,"eligible":True}]
        d=goat_scoring.decide_pick(c,{"market":"Handicap","outcome":"Away (0:3)","story":"RESULT_HANDICAP"})
        self.assertEqual(d["pick"]["outcome"],"Away (0:3)")
    def test_labelled_eligible_and_slip(self):
        v={"verdict":"SELECTION","eventId":"sr:match:1","market":"1X2","outcome":"Home","ev_value":-5,"value_edge":-2,"confidence":30,"gate_labels":["negative_ev"],"slip_eligible":False,"combined_score":10}
        board_gate._label_selection(v,["negative_ev"])
        self.assertTrue(v["slip_eligible"]); self.assertLess(v["ranking_edge"],10)
        # Slice 2 P0 (a0949f1): conf<40 + edge<=0/neg EV is board-only
        # quarantine — assigned and labelled, never on a slip.
        ok,reason=slip_builder.eligibility(v, slip_builder.load_config())
        self.assertFalse(ok); self.assertIn("board_only_quarantine",reason)
    def test_m1_penalty_not_block(self):
        v={"verdict":"SELECTION","market":"1X2","outcome":"Home","goal_verifier":{"hard_codes":["M1"]},"gate_labels":["m1_hard_trigger"]}
        self.assertTrue(slip_builder.eligibility(v, slip_builder.load_config())[0])
        self.assertGreater(slip_builder.penalty_pts(v),0)
    def test_scoring_headline_shipped_split(self):
        rows=[{"in_slip":True,"gate_labels":[],"grade":{"outcome":"WIN"},"odds":2},
              {"in_slip":True,"gate_labels":["negative_ev"],"grade":{"outcome":"LOSS"},"odds":2},
              {"in_slip":False,"gate_labels":["negative_ev"],"grade":{"outcome":"WIN"},"odds":2}]
        self.assertEqual(len(scoring.headline_rows(rows)),2)
        self.assertEqual(len(scoring.labelled_rows(rows)),1)
if __name__=="__main__": unittest.main()
