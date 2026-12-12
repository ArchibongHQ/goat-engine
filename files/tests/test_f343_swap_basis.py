import os,sys,unittest,datetime
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
import board_gate
class T(unittest.TestCase):
 def test_swap_recomputes_coherence_basis(self):
  # F-351 C-plus: the unaligned 2H DC pick does not stand merely
  # for naming the story side; the story-aligned Handicap candidate
  # is assigned and its whole basis recomputed. On the F-351
  # unconditional basis raw_prob 43.4 = P(win) + 0.5*P(push 25),
  # so confidence (true win) is 30.9 and EV is -3.9: labelled
  # negative_ev / below floor, penalty-ranked, never No bet.
  v={'eventId':'x','verdict':'SELECTION','home':'Fulham','away':'Brentford','market':'2nd Half - Double Chance','outcome':'Home or Away','market_family':'halves','odds':1.2,'confidence':22.3,'raw_prob':22.3,'c_hat':22.3,'ev_value':-49.5,'value_edge':-40,'raw_edge':-40,'implied_prob':62,'data_score_published':75,'verdict_data_score':75,'story_data_100':85,'story_pick':{'market':'Handicap','outcome':'Home (4:0)'}}
  cand={'cands':[{'market':'Handicap','outcome':'Home (0)','family':'asian_handicap','odds':2.3,'confidence':44.0,'value_edge':0.9,'edge':0.34,'implied_prob':43.1,'market_id':'16','specifier':'hcp=0','story_aligned':True,'p_push':25.0,'odds_check':{'checked':True,'market':'Handicap','outcome':'Home (0)','book_odds':2.3,'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}}]}
  board_gate.apply_board_gate([v],{v.get('eventId'):cand})
  self.assertEqual(v['verdict'],'SELECTION');self.assertEqual(v['market'],'Handicap')
  self.assertAlmostEqual(v['raw_prob'],43.4,places=1)
  self.assertAlmostEqual(v['confidence'],30.9,places=1)
  self.assertAlmostEqual(v['ev_value'],-3.9,places=1)
  self.assertIn('negative_ev',v['gate_labels'])
  self.assertGreater(v['ranking_penalty_pts'],0)
  self.assertTrue(v['slip_eligible'])
if __name__=='__main__':unittest.main()
