import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
import refresh_selection_odds as r
def sel(**kw):
 v=dict(eventId='sr:match:1',verdict='SELECTION',market='Over/Under',outcome='Over 2.5',odds=2.0,confidence=60,raw_prob=60,implied_prob=50,value_edge=10,raw_edge=10,odds_age_hours=10,kickoff_wat='2026-12-12 18:00:00+01:00',odds_check={'book_odds':2.0},bookAs={'market_id':'18','market_name':'Over/Under','selection_desc':'Over 2.5','specifier':'total=2.5'})
 v.update(kw);return v
PAY={'bizCode':10000,'data':{'markets':[{'id':'18','name':'Over/Under','specifier':'total=2.5','outcomes':[{'desc':'Over 2.5','odds':1.9},{'desc':'Under 2.5','odds':1.9}]}]}}
class T(unittest.TestCase):
 def test_batch_resolves_queue_one_sweep(self):
  vs=[sel(eventId='sr:match:%d'%i,needs_odds_refresh=True) for i in range(50)]
  def batch_fn(ids):
   self.assertEqual(list(ids),['1']+['18']*50)
   return {v['eventId']:(PAY,'2026-12-12T12:00:00Z') for v in vs},8
  st=r.batch_refresh(vs,batch_fn=batch_fn,now_fn=lambda:'2026-12-12T12:30:00Z')
  self.assertEqual((st['batch_ok'],st['batch_requests'],st['batch_unresolved']),(50,8,0))
  self.assertTrue(all('needs_odds_refresh' not in v for v in vs))
  self.assertEqual(vs[0]['odds_age_hours'],0.5)  # truthful, not 0
  self.assertEqual(vs[0]['odds_check']['checked_at'],'2026-12-12T12:00:00Z')
 def test_gated_candidate_bookas_recovered(self):
  v=sel(verdict='NO_BET',bookAs=None,gated_original_pick={'bookAs':sel()['bookAs']})
  st=r.refresh([v],lambda eid:PAY,pace=0,include_candidates=True)
  self.assertEqual((st['ok'],st['candidate_gone']),(1,0))
 def test_fresh_selection_repriced_in_snapshot(self):
  # Slice C item 6 supersedes the F-346 fresh-carry: a fresh-looking
  # checked_at no longer carries a selection into the new snapshot;
  # every selection is repriced and stamped by this snapshot. Only a
  # selection already stamped by this snapshot (batch tier) is not
  # fetched again, which keeps the capacity saving where it is safe.
  v=sel(odds_age_hours=0.5,odds_check={'checked_at':'2026-12-12T12:00:00Z'})
  calls=[];st=r.refresh([v],lambda eid:calls.append(eid) or PAY,pace=0,
                     now_fn=lambda:'2026-12-12T12:30:00Z')
  self.assertEqual(calls,['sr:match:1'])
  self.assertEqual(v['odds_snapshot_id'],st['snapshot_id'])
  self.assertNotIn('odds_snapshot_carried',v)
  calls=[];r.refresh([v],lambda eid:calls.append(eid) or PAY,pace=0,
                     now_fn=lambda:'2026-12-12T12:30:00Z',
                     snapshot_id=st['snapshot_id'])
  self.assertEqual(calls,[])
 def test_needs_sorted_kickoff_first(self):
  late=sel(eventId='sr:match:9',needs_odds_refresh=True,kickoff_wat='2026-12-12 21:00:00+01:00',value_edge=20)
  early=sel(eventId='sr:match:8',needs_odds_refresh=True,kickoff_wat='2026-12-12 15:00:00+01:00',value_edge=1)
  st=r.refresh([late,early],lambda eid:PAY,pace=0)
  self.assertEqual(st['order'],['sr:match:8','sr:match:9'])
 def test_listing_chunk_and_19411_retry(self):
  pages=[]
  class Resp:
   def __init__(s,body):s.body=body
   def read(s):return s.body
   def __enter__(s):return s
   def __exit__(s,*a):pass
  import json
  calls=[0]
  def urlopen(req,timeout=0):
   calls[0]+=1
   if calls[0]==1:return Resp(json.dumps({'bizCode':19411}).encode())
   return Resp(json.dumps({'bizCode':10000,'data':{'totalNum':1,'tournaments':[{'events':[{'eventId':'sr:match:1','markets':PAY['data']['markets']}]}]}}).encode())
  sleeps=[]
  by,req=r.fetch_listing_batch(['18','85','59','20','90','68','14'],urlopen_fn=urlopen,sleep_fn=sleeps.append,pace=0)
  self.assertIn('sr:match:1',by);self.assertEqual(req,3)  # 1 retry + 2 chunks
  # Test-change-reason: GS listing retry policy now uses the file own
  # 10 second backoff base (10, 20, 40 capped), not 3/6/9.
  self.assertEqual(sleeps,[10.0])
 def test_cache_timestamp_truthful(self):
  import tempfile,time
  with tempfile.TemporaryDirectory() as d:
   r.atomic_write_json(os.path.join(d,'1.json'),PAY,indent=None)
   old=time.time()-5400;os.utime(os.path.join(d,'1.json'),(old,old))
   payload,ts=r.fetch_event('sr:match:1',d)
   self.assertEqual(payload['bizCode'],10000)
   self.assertAlmostEqual(r._age_hours(ts,r._now_iso()),1.5,delta=0.05)
if __name__=='__main__':unittest.main()
