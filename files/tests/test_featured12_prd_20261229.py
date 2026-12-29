import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
import featured12_builder as f
NOW="2026-12-29T12:00:00+01:00"
def leg(i,prob=.72,odds=1.50,**kw):
 d={"event_id":f"sr:match:{i}","fixture":f"A{i} v B{i}","league":f"L{i%7}",
 "kickoff_iso":"2026-12-29T20:00:00+01:00","family":"totals over 1.5",
 "market":"Over/Under","outcome":"Over 1.5","bookie_odds":odds,"model_prob":prob,
 "sharp_odds":1.45,"sharp_market_odds":[1.45,2.80],"sharp_source":"named",
 "data_tier":1,"is_senior":True,"thin_data":False,"audit_status":"SUPPORTED",
 "is_signed_arbiter":True,"league_over15_rate":.8,"combined_xg":3.0,
 "xg_sample_matches":8,"xg_source":"fotmob","engine_exact_match":True,
 "oracle_prob":prob,"goat_prob":prob}
 d.update(kw); return d
class T(unittest.TestCase):
 def test_devig_power_and_fail_closed(self):
  p,valid,m=f.devig(2.0,[2.0,3.4,3.8]); self.assertTrue(valid);self.assertEqual(m,"power");self.assertTrue(0<p<1)
  self.assertFalse(f.devig(2.0,[])[1]); self.assertFalse(f.devig(2.0,[2.5,2.5])[1])
 def test_negative_pool_empty(self):
  r=f.build_featured12([leg(i,.5,1.5) for i in range(30)],NOW)
  self.assertTrue(all(s["status"]=="EMPTY" and not s["booking_code"] for s in r["slips"]))
 def test_3odds_exact_and_league_gate(self):
  r=f.build_featured12([leg(i) for i in range(10)],NOW); s=r["slips"][2]
  self.assertEqual(s["key"],"3_odds");self.assertEqual(s["legs_count"],3)
  self.assertTrue(2.85<=s["combined_odds"]<=3.65)
  r=f.build_featured12([leg(i,league_over15_rate=.6) for i in range(10)],NOW)
  self.assertEqual(r["slips"][2]["status"],"EMPTY")
 def test_coherence_and_overlap(self):
  bad=leg(1,.95,1.5); r=f.build_featured12([bad],NOW)
  self.assertIn("COHERENCE_QUARANTINE",[x["rejection_code"] for x in r["rejected_audit_log"]])
  r=f.build_featured12([leg(i) for i in range(40)],NOW)
  self.assertTrue(all(v<=2 for v in r["overlap_usage"].values()))
 def test_lottery_diversification(self):
  legs=[leg(i,.72,1.45,league=f"L{i%10}",family=["totals over 1.5","double chance","btts yes"][i%3]) for i in range(40)]
  r=f.build_featured12(legs,NOW); s=[x for x in r["slips"] if x["key"]=="lottery_ticket"][0]
  if s["legs"]:
   from collections import Counter
   self.assertLessEqual(max(Counter(l["league"] for l in s["legs"]).values()),3)
   self.assertLessEqual(max(Counter(l["family"] for l in s["legs"]).values()),8)
 def test_arbiter_and_tier_preference(self):
  a=f.arbiter_choose({"no_bet":True},{"model_prob":.7,"audit_status":"SUPPORTED"})
  self.assertEqual(a["winner"],"GOAT")
  self.assertGreater(f.goat_tier_preference(.72,1.45),0)
 def test_drift_rebind(self):
  r=f.build_featured12([leg(i) for i in range(10)],NOW); s=r["slips"][2]
  live={l["event_id"]:{'odds':1.2} for l in s["legs"]}
  self.assertEqual(f.rebind_featured(s,live,NOW)["status"],"EMPTY")
if __name__=="__main__": unittest.main()

class Wiring(unittest.TestCase):
 def test_arbiter_nested_and_booking_presentation(self):
  legs=[]
  for i in range(10):
   x=leg(i); x["fixture"]="<script>x</script> A v B"
   x["oracle_pick"]=dict(x,model_prob=.70,data_completeness=1,audit_status="SUPPORTED",story_strength=1,exact_identity=True)
   x["goat_pick"]=dict(x,model_prob=.69,data_completeness=0,audit_status="WEAK")
   legs.append(x)
  r=f.build_featured12(legs,NOW)
  self.assertIn("Featured 12",r["presentation_html"]); self.assertNotIn("<script>",r["presentation_html"])
  booked=f.book_featured12(r,lambda l:{"odds":l["bookie_odds"]},lambda chunk:"CODE%d"%len(chunk),now=NOW,link_builder=lambda c:"https://sportybet.example/"+c)
  self.assertTrue(booked["booking_codes"])
  self.assertTrue(any(s.get("sportybet_link") for s in booked["slips"]))
 def test_hardening(self):
  self.assertEqual(f.normalize({"model_prob":150,"data_tier":"x"})["model_prob"],None)
  self.assertEqual(f.normalize({"data_tier":"x"})["data_tier"],2)
  self.assertEqual(f.arbiter_choose({"no_bet":True},{"no_bet":True})["winner"],None)
