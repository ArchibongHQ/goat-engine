import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
import board_gate,data_honesty,refresh_selection_odds as r

def sel(**kw):
 v=dict(eventId='sr:match:1',home='A',away='B',verdict='SELECTION',market='Over/Under',outcome='Over 2.5',market_family='totals',odds=2.0,confidence=60,raw_prob=60,implied_prob=50,value_edge=10,raw_edge=10,ev_value=20,story_data_100=65,story_thin_data=False,verdict_data_score=35,thin_data=True,odds_age_hours=10,odds_check={'book_odds':2.0},bookAs={'market_id':'1','market_name':'Over/Under','selection_desc':'Over 2.5','specifier':''})
 v.update(kw);return v
class T(unittest.TestCase):
 def test_story_rubric_authoritative_277_audit(self):
  v=sel();data_honesty.reconcile(v)
  self.assertEqual(v['data_score_published'],65);self.assertFalse(v['thin_data']);self.assertEqual(v['verdict_data_score'],35)
 def test_story_thin_still_blocks(self):
  v=sel(story_data_100=39,story_thin_data=True);data_honesty.reconcile(v);self.assertTrue(v['thin_data'])
 def test_stale_odds_no_longer_gated_f346(self):
  # Peter 12 Dec: analysis uses acquired day odds; booking verifies.
  v=sel();rep=board_gate.apply_board_gate([v],{},{})
  self.assertEqual(v['verdict'],'SELECTION');self.assertNotIn('needs_odds_refresh',v)
  self.assertFalse(board_gate.remaining_violations([v]))
 def test_regate_without_refresh_ships_f346(self):
  v=sel();board_gate.apply_board_gate([v],{},{},defer_odds_refresh=False);self.assertEqual(v['verdict'],'SELECTION')
 def test_refresh_consumer_clears_and_recomputes(self):
  v=sel(needs_odds_refresh=True)
  payload={'bizCode':10000,'data':{'markets':[{'id':'1','name':'Over/Under','specifier':'','outcomes':[{'desc':'Over 2.5','odds':1.8},{'desc':'Under 2.5','odds':2.0}]}]}}
  st=r.refresh([v],lambda eid:payload,pace=0)
  self.assertEqual(st['pending_needs'],0);self.assertNotIn('needs_odds_refresh',v);self.assertAlmostEqual(v['implied_prob'],52.63,places=2);self.assertEqual(v['odds_age_hours'],0)
 def test_candidate_pace_and_gone_not_marked(self):
  cand=sel(eventId='sr:match:2',verdict='NO_BET',needs_odds_refresh=True)
  sleeps=[];payload={'bizCode':10000,'data':{'markets':[{'id':'9','specifier':'','outcomes':[]}]}}
  st=r.refresh([cand],lambda eid:payload,pace=0.4,include_candidates=True,sleep_fn=sleeps.append)
  self.assertEqual(st['candidate_gone'],1);self.assertEqual(cand['verdict'],'NO_BET');self.assertIsNotNone(cand['market'])
 def test_candidate_pace_floor(self):
  a=sel(eventId='sr:match:2',verdict='NO_BET');b=sel(eventId='sr:match:3',verdict='NO_BET');sleeps=[]
  payload={'bizCode':10000,'data':{'markets':[{'id':'1','name':'Over/Under','specifier':'','outcomes':[{'desc':'Over 2.5','odds':2.0},{'desc':'Under 2.5','odds':2.0}]}]}}
  r.refresh([a,b],lambda eid:payload,pace=0.4,include_candidates=True,sleep_fn=sleeps.append)
  self.assertEqual(sleeps,[1.0])
if __name__=='__main__':unittest.main()
