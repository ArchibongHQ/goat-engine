import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
import board_gate, story_gate, slip_eligibility, slip_builder
def v(**kw):
 x={"eventId":"sr:match:1","home":"A","away":"B","league":"L","level":"Senior","verdict":"SELECTION","market":"Handicap","outcome":"Away (+1.0)","market_family":"handicap_3way","odds":1.9,"confidence":55.0,"raw_prob":55.0,"implied_prob":50.0,"raw_edge":5.0,"value_edge":5.0,"ev_value":4.5,"data_score_published":65.0,"story_data_100":65.0,"thin_data":False,"story_pick":{"market":"Handicap","outcome":"Away (+1.0)","family":"handicap_3way"},"story_disagrees":False,"rationale":"lambda H 1.4 / A 1.1","bookAs":{}}
 x.update(kw); return x
class F348(unittest.TestCase):
 def test_negative_ev_labelled_not_no_bet(self):
  x=v(odds=1.7,confidence=55.0,ev_value=-6.5)
  board_gate.apply_board_gate([x],{})
  self.assertEqual(x["verdict"],"SELECTION"); self.assertTrue(x["slip_eligible"])  # C-plus F-350
  self.assertIn("negative_ev",x["gate_labels"])
  ok,reason=slip_eligibility.eligibility_v2(x,{})
  self.assertTrue(ok)  # C-plus penalty only
 def test_clean_slip_eligible(self):
  x=v(); board_gate.apply_board_gate([x],{})
  self.assertTrue(x["slip_eligible"]); self.assertEqual(x["gate_labels"],[])
 def test_thin_labelled_selection(self):
  x=v(data_score_published=35.0,story_data_100=35.0,thin_data=True)
  board_gate.apply_board_gate([x],{})
  self.assertEqual(x["verdict"],"SELECTION"); self.assertTrue(x["slip_eligible"])  # C-plus F-350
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
  # F-351 strict aligned definition: 1X2 Home vs story Handicap
  # Away is unaligned and labelled (label ranks, never blocks).
  self.assertIn("story_unaligned",story_gate.violations(x))
 def test_tier1_pool_includes_gate_labelled(self):  # C-plus F-350
  # F-348 consolidation: Tier 1 calibrated pool is not a route
  # around slip eligibility. Labelled fixture is excluded with a
  # counted reason before rating; a clean fixture is not.
  lab=v(eventId="sr:match:lab",slip_eligible=False,gate_labels=["negative_ev"])
  clean=v(eventId="sr:match:clean",slip_eligible=True,gate_labels=[])
  rated,ranked,reasons,notes,_=slip_builder._tier1_rate_board(
   [lab,clean],[],{},{},None,{})
  self.assertIsNone(reasons.get("gate_labelled_board_only"))
  self.assertEqual(ranked,[])
  # 19 Dec 2026 residual wiring fix: labels still rank, but a
  # gate-set slip_eligible false wins in Tier 1 too (it reads
  # verdicts directly, bypassing ranked_eligible). The clean
  # fixture fell through to the next gate (no event packet).
  self.assertEqual(reasons.get("gate_false_slip_ineligible"),1)
  self.assertEqual(reasons.get("no_event_packet"),1)
 def test_tier1_synthetic_leg_carries_label_state(self):
  x=v(slip_eligible=True,gate_labels=[])
  r={"eventId":"sr:match:1","home":"A","away":"B","league":"L",
     "ft_over15_odds":1.25,"p_model_pct":82.0,"p_market_pct":78.0,
     "c_hat":70.0}
  leg=slip_builder._tier1_synthetic_leg(x,r)
  # Test-change-reason: the Tier 1 leg now stamps its claimed
  # raw edge, p_model 82 minus p_market 78 = +4.0, and coherence
  # judges that claim. raw_edge_nonpositive was false for this
  # leg: raw_edge carried the c_hat value edge (-10), not the
  # raw claim. One-probability truth: c_hat 70 at 1.25 is
  # EV -12.5, so negative_value_edge and negative_ev stay.
  self.assertEqual(leg["claimed_raw_edge_pts"],4.0)
  self.assertEqual(leg["gate_labels"],["negative_value_edge","negative_ev","story_unaligned"])
  self.assertTrue(leg["board_slip_eligible"])
if __name__=="__main__": unittest.main()
