import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
import board_gate, story_gate, slip_eligibility
def v(**kw):
 x={"eventId":"sr:match:1","home":"A","away":"B","league":"L","level":"Senior","verdict":"SELECTION","market":"Handicap","outcome":"Away (+1.0)","market_family":"handicap_3way","odds":1.9,"confidence":55.0,"raw_prob":55.0,"implied_prob":50.0,"raw_edge":5.0,"value_edge":5.0,"ev_value":4.5,"data_score_published":65.0,"story_data_100":65.0,"thin_data":False,"story_pick":{"market":"Handicap","outcome":"Away (+1.0)","family":"handicap_3way"},"story_disagrees":False,"rationale":"lambda H 1.4 / A 1.1","bookAs":{}}
 x.update(kw); return x
class F348(unittest.TestCase):
 def test_negative_ev_labelled_not_no_bet(self):
  x=v(odds=1.7,confidence=55.0,ev_value=-6.5)
  board_gate.apply_board_gate([x],{})
  self.assertEqual(x["verdict"],"SELECTION"); self.assertFalse(x["slip_eligible"])
  self.assertIn("negative_ev",x["gate_labels"])
  ok,reason=slip_eligibility.eligibility_v2(x,{})
  self.assertFalse(ok)
 def test_clean_slip_eligible(self):
  x=v(); board_gate.apply_board_gate([x],{})
  self.assertTrue(x["slip_eligible"]); self.assertEqual(x["gate_labels"],[])
 def test_thin_labelled_selection(self):
  x=v(data_score_published=35.0,story_data_100=35.0,thin_data=True)
  board_gate.apply_board_gate([x],{})
  self.assertEqual(x["verdict"],"SELECTION"); self.assertFalse(x["slip_eligible"])
 def test_no_data_no_bet(self):
  x=v(data_score_published=None,story_data_100=None,verdict_data_score=None,score_breakdown={})
  board_gate.apply_board_gate([x],{})
  self.assertEqual(x["verdict"],"NO_BET")
 def test_srl_no_bet(self):
  x=v(league="SRL League",ev_value=-5.0,odds=1.7)
  board_gate.apply_board_gate([x],{})
  self.assertEqual(x["verdict"],"NO_BET")
 def test_story_gate_labelled_passes(self):
  x=v(market="1X2",outcome="Home",market_family="1x2",story_disagrees=True,slip_eligible=False,gate_labels=["story_against_without_reason"])
  self.assertNotIn("story_unaligned",story_gate.violations(x))
if __name__=="__main__": unittest.main()
