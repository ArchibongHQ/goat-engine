import os,sys,unittest,datetime
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
import board_gate
class T(unittest.TestCase):
 def test_swap_recomputes_coherence_basis(self):
  v={'eventId':'x','verdict':'SELECTION','home':'Fulham','away':'Brentford','market':'2nd Half - Double Chance','outcome':'Home or Away','market_family':'halves','odds':1.2,'confidence':22.3,'raw_prob':22.3,'c_hat':22.3,'ev_value':-49.5,'value_edge':-40,'raw_edge':-40,'implied_prob':62,'data_score_published':75,'verdict_data_score':75,'story_data_100':85,'story_pick':{'market':'Handicap','outcome':'Home (4:0)'}}
  cand={'cands':[{'market':'Handicap','outcome':'Home (0)','family':'asian_handicap','odds':2.3,'confidence':44.0,'value_edge':0.9,'edge':0.34,'implied_prob':43.1,'market_id':'16','specifier':'hcp=0','story_aligned':True,'p_push':25.0,'odds_check':{'checked':True,'market':'Handicap','outcome':'Home (0)','book_odds':2.3,'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}}]}
  board_gate.apply_board_gate([v],{'x':cand} if False else {v.get('eventId'):cand})
  self.assertEqual(v['verdict'],'SELECTION');self.assertEqual(v['market'],'Handicap')
  self.assertGreater(v['ev_value'],0);self.assertAlmostEqual(v['raw_prob'],43.4,places=1)
if __name__=='__main__':unittest.main()
