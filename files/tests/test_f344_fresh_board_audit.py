import os,sys,unittest,json,tempfile
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
import story_selector,refresh_selection_odds,create_whatsapp_jobs,ne2_packet_adapter
class T(unittest.TestCase):
 def test_venue_shadow(self):
  enr={'enrichment':{'match_performance':{'home':{'played_home':{'value':6}},'away':{'played_away':{'value':7}}}}}
  f=story_selector.build_features({'eventId':'sr:match:1'},enrichment=enr)
  self.assertEqual(f['venue_n_shadow'],6);self.assertFalse(f['story_thin_shadow'])
 def test_refresh_candidates_priority_pace(self):
  vs=[{'eventId':'s','verdict':'SELECTION','bookAs':{'market_id':'1','selection_desc':'Home'},'odds_age_hours':9},
      {'eventId':'c1','verdict':'NO_BET','bookAs':{'market_id':'1','selection_desc':'Home'},'odds_age_hours':9,'value_edge':5,'confidence':60},
      {'eventId':'c2','verdict':'NO_BET','bookAs':{'market_id':'1','selection_desc':'Home'},'odds_age_hours':9,'value_edge':9,'confidence':50}]
  sleeps=[]
  st=refresh_selection_odds.refresh(vs,lambda e:{'bizCode':10000,'data':{'markets':[{'id':'1','outcomes':[{'desc':'Home','odds':2.0}]}]}},pace=.4,sleep_fn=sleeps.append,include_candidates=True)
  self.assertEqual(st['order'],['s','c2','c1']);self.assertTrue(vs[2]['odds_check']['candidate_fresh'])
 def test_whatsapp_empty_reason_verbatim(self):
  with tempfile.TemporaryDirectory() as d:
   json.dump({'codes':{},'slips':[{'category':'corners','legs':0}]},open(os.path.join(d,'codes.json'),'w'))
   json.dump({'slips':[{'category':'corners','empty_reason':'exact reason 123'}]},open(os.path.join(d,'slips.json'),'w'))
   self.assertIn('exact reason 123',create_whatsapp_jobs.slip_lines(d,'2026-12-12')[0])
 def test_corners_no_sot_source(self):
  src=open(os.path.join(os.path.dirname(__file__),'..','goat_merge.py')).read()
  self.assertIn('corners_lastxextended',src);self.assertIn('reconciled mu',src)
 def test_xg_bootstrap_source(self):
  src=open(os.path.join(os.path.dirname(__file__),'..','fotmob_xg_refresh.py')).read()
  self.assertIn('fotmob_bootstrap',src)
 def test_adapter_never_strips_enrichment(self):
  e=ne2_packet_adapter.enrichment_for({'enrichment':{'match_performance':{'home':{}}},'goal_timing_halves':{'home':{'matches':10}},'non_goal_rates':{'home':{}}})
  self.assertIn('match_performance',e['enrichment']);self.assertEqual(e['goal_timing_halves']['home']['matches'],10)
 def test_season_rate_unblocks_thin(self):
  enr={'goal_timing_halves':{'home':{'matches':10,'status':'Verified','avg_1h_goals_for':.7,'avg_2h_goals_for':.8,'avg_1h_goals_against':.5,'avg_2h_goals_against':.6},'away':{'matches':10,'status':'Verified','avg_1h_goals_for':.6,'avg_2h_goals_for':.7,'avg_1h_goals_against':.6,'avg_2h_goals_against':.7}},'enrichment':{'match_performance':{'home':{'over_pct_sample':{'value':{'matches':13}}},'away':{'over_pct_sample':{'value':{'matches':13}}}}}}
  f=story_selector.build_features({'eventId':'sr:match:1'},enrichment=enr)
  self.assertFalse(f['thin_data']);self.assertGreaterEqual(f['venue_n_effective'],10)
if __name__=='__main__':unittest.main()
