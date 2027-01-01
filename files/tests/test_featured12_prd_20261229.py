# Test-change-reason: unknown-market sharp records must declare their partition exactly (30 Dec 2026 BLOCK fix); fixtures declare it, assertions unchanged.
import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
import featured12_builder as f
NOW="2026-12-29T12:00:00+01:00"
ALL_KEYS=["single_pick","singles_basket","3_odds","double_pick","steady_5",
 "consensus_8","value_six","goal_rush","xg_edge_6","halves_tempo_6",
 "lottery_ticket","signed_final_4"]
FAMS=[("totals over 1.5","Over/Under","Over 1.5"),
 ("double chance","Double Chance","Home or Draw"),
 ("draw no bet","Draw No Bet","Home")]
def leg(i,prob=.72,odds=1.50,**kw):
 d={"event_id":f"sr:match:{i}","fixture":f"A{i} v B{i}","league":f"L{i%7}",
 "kickoff_iso":"2026-12-29T20:00:00+01:00","family":"totals over 1.5",
 "market":"Over/Under","outcome":"Over 1.5","bookie_odds":odds,"model_prob":prob,
 "sharp_record":{"event_id":f"sr:match:{i}","provider":"oddspapi","bookmaker":"pinnacle","captured_at":"2026-12-29T19:45:00+01:00","kickoff":"2026-12-29T20:00:00+01:00","market":"Over/Under","specifier":"","active":True,"outcomes":{"Over 1.5":1.45,"Under 1.5":2.80},"declared_partition":["Over 1.5","Under 1.5"],"target_outcome":"Over 1.5"},
 "data_tier":1,"is_senior":True,"thin_data":False,"audit_status":"SUPPORTED",
 "is_signed_arbiter":True,"is_main_run":True,"league_over15_rate":.8,"combined_xg":3.0,
 "xg_sample_matches":8,"xg_source":"fotmob","engine_exact_match":True,
 "oracle_prob":prob,"goat_prob":prob}
 d.update(kw); return d
def leg3(i,prob=.72,odds=1.50,**kw):
 fam,market,outcome=FAMS[i%3]
 rec={"event_id":f"sr:match:{i}","provider":"oddspapi","bookmaker":"pinnacle","captured_at":"2026-12-29T19:45:00+01:00","kickoff":"2026-12-29T20:00:00+01:00","market":market,"specifier":"","active":True,"outcomes":{outcome:1.45,"Other":2.80},"declared_partition":[outcome,"Other"],"target_outcome":outcome}
 return leg(i,prob,odds,family=fam,market=market,outcome=outcome,sharp_record=kw.pop("sharp_record",rec),**kw)
class T(unittest.TestCase):
 def test_devig_power_and_fail_closed(self):
  p,valid,m=f.devig(2.0,[2.0,3.4,3.8]); self.assertTrue(valid);self.assertEqual(m,"power");self.assertTrue(0<p<1)
  p2,valid2,m2=f.devig(1.45,[1.45,2.80]); self.assertTrue(valid2);self.assertEqual(m2,"multiplicative")
  self.assertFalse(f.devig(2.0,[])[1]); self.assertFalse(f.devig(2.0,[2.5,2.5])[1])
 def test_negative_pool_empty(self):
  r=f.build_featured12([leg(i,.5,1.5) for i in range(30)],NOW)
  self.assertTrue(all(s["status"] in ("EMPTY","NAMED_EXCEPTION") and not s["booking_code"] for s in r["slips"]))
 def test_3odds_exact_and_league_gate(self):
  r=f.build_featured12([leg3(i) for i in range(10)],NOW); s=r["slips"][2]
  self.assertEqual(s["key"],"3_odds");self.assertEqual(s["legs_count"],3)
  self.assertTrue(2.85<=s["combined_odds"]<=3.65)
  self.assertEqual(len({l["league"] for l in s["legs"]}),3)
  r=f.build_featured12([leg(i,league_over15_rate=.6) for i in range(10)],NOW)
  self.assertEqual(r["slips"][2]["status"],"EMPTY")
 def test_coherence_and_overlap(self):
  bad=leg(1,.95,1.5); r=f.build_featured12([bad],NOW)
  self.assertIn("COHERENCE_QUARANTINE",[x["rejection_code"] for x in r["rejected_audit_log"]])
  legs=[leg3(i,league=f"L{i}") for i in range(40)]
  r=f.build_featured12(legs,NOW)
  self.assertTrue(all(v<=2 for v in r["overlap_usage"].values()))
 def test_lottery_diversification(self):
  legs=[leg3(i,.72,1.45,league=f"L{i%20}") for i in range(40)]
  r=f.build_featured12(legs,NOW); s=[x for x in r["slips"] if x["key"]=="lottery_ticket"][0]
  self.assertIn(s["status"],("BOOKED","SHORT_SHIPPED"))
  from collections import Counter
  self.assertLessEqual(max(Counter(l["league"] for l in s["legs"]).values()),3)
  self.assertLessEqual(max(Counter(l["family"] for l in s["legs"]).values()),8)
 def test_arbiter_and_tier_preference(self):
  a=f.arbiter_choose({"no_bet":True},{"model_prob":.7,"audit_status":"SUPPORTED"})
  self.assertEqual(a["winner"],"GOAT")
  self.assertGreater(f.goat_tier_preference(.72,1.45),0)
  self.assertLess(f.goat_tier_preference(.5,1.4),0)
 def test_drift_rebind(self):
  r=f.build_featured12([leg3(i) for i in range(10)],NOW); s=r["slips"][2]
  self.assertEqual(s["status"],"BOOKED")
  live={l["event_id"]:{'odds':1.2} for l in s["legs"]}
  self.assertEqual(f.rebind_featured(s,live,NOW)["status"],"EMPTY")
 def test_thin_not_supported_no_signed_bypass(self):
  r=f.build_featured12([leg3(i,thin_data=True,is_signed_arbiter=True) for i in range(10)],NOW)
  self.assertTrue(all(s["status"] in ("EMPTY","NAMED_EXCEPTION") for s in r["slips"]))
  self.assertIn("THIN_DATA",[x["rejection_code"] for x in r["rejected_audit_log"]])
  r=f.build_featured12([leg3(i,audit_status="NOT_SUPPORTED",is_signed_arbiter=True) for i in range(10)],NOW)
  self.assertTrue(all(s["status"] in ("EMPTY","NAMED_EXCEPTION") for s in r["slips"]))
  self.assertIn("NOT_SUPPORTED",[x["rejection_code"] for x in r["rejected_audit_log"]])
 def test_nested_not_supported_wins_and_missing_sharp(self):
  x=leg3(1,audit_status="SUPPORTED",
   goal_verifier={"evidence_audit":{"verdict":"NOT_SUPPORTED"}})
  self.assertEqual(f.normalize(x)["audit_status"],"NOT_SUPPORTED")
  r=f.build_featured12([leg3(i,sharp_record=None) for i in range(10)],NOW)
  self.assertTrue(all(s["status"] in ("EMPTY","NAMED_EXCEPTION") for s in r["slips"]))
  self.assertIn("SHARP_RECORD_MISSING",[x["rejection_code"] for x in r["rejected_audit_log"]])
 def test_banned_markets_and_under(self):
  cases=[dict(market="Correct Score",outcome="1-0",family="correct score"),
   dict(market="Over/Under",outcome="Under 2.5",family="totals under 2.5"),
   dict(market="Both Teams to Score",outcome="No",family="btts no")]
  for i,c in enumerate(cases):
   r=f.build_featured12([leg(i,**c)],NOW)
   codes=[x["rejection_code"] for x in r["rejected_audit_log"]]
   self.assertTrue("BANNED_MARKET" in codes or "BANNED_UNDER" in codes,codes)
   self.assertTrue(all(s["status"]=="EMPTY" for s in r["slips"]))
 def test_kickoff_buffers_no_feeling_exception(self):
  # Feeling Lucky is WhatsApp only, never a board row: slot 12 is
  # Signed Final 4 under the same 30 minute buffer as every row.
  legs=[leg3(i,.72,1.70,league=f"L{i}",kickoff_iso="2026-12-29T12:20:00+01:00") for i in range(10)]
  for x in legs: x["sharp_record"]=dict(x["sharp_record"],captured_at="2026-12-29T12:05:00+01:00",kickoff="2026-12-29T12:20:00+01:00")
  r=f.build_featured12(legs,NOW)
  self.assertNotIn("feeling_lucky_whatsapp",[s["key"] for s in r["slips"]])
  slot12=r["slips"][11]
  self.assertEqual(slot12["row_id"],"featured12_signed_final_4")
  self.assertEqual(slot12["status"],"EMPTY")
  self.assertEqual(slot12["legs_count"],0)
  self.assertIn("KICKOFF_BUFFER",[x["rejection_code"] for x in r["rejected_audit_log"]])
  legs=[leg3(i,.72,1.70,league=f"L{i}",kickoff_iso="2026-12-29T12:05:00+01:00") for i in range(10)]
  for x in legs: x["sharp_record"]=dict(x["sharp_record"],captured_at="2026-12-29T11:50:00+01:00",kickoff="2026-12-29T12:05:00+01:00")
  r=f.build_featured12(legs,NOW)
  self.assertTrue(all(s["status"] in ("EMPTY","NAMED_EXCEPTION") for s in r["slips"]))
 def test_field_sort_and_refill(self):
  pool=[leg3(1,.75,1.55,league="L1"),leg3(2,.74,1.55,league="L1"),leg3(5,.70,1.55,league="L2")]
  pool[0].update(family="double chance"); pool[1].update(family="draw no bet"); pool[2].update(family="draw no bet")
  pool[2]["event_id"]="sr:match:3"; pool[2]["sharp_record"]=dict(pool[2]["sharp_record"],event_id="sr:match:3")
  r=f.build_featured12(pool,NOW); s=[x for x in r["slips"] if x["key"]=="double_pick"][0]
  self.assertEqual([l["event_id"] for l in s["legs"]],["sr:match:1","sr:match:3"])
  a=f.normalize(leg(1,.72,1.45)); b=f.normalize(leg(2,.68,1.72))
  self.assertEqual(f._rank([b,a],f.SPEC["steady_5"])[0]["event_id"],"sr:match:1")
  self.assertEqual(f._rank([a,b],f.SPEC["value_six"])[0]["event_id"],"sr:match:2")
 def test_category_table_and_presentation_order(self):
  r=f.build_featured12([],NOW)
  self.assertEqual([s["key"] for s in r["slips"]],ALL_KEYS)
  self.assertEqual(r["presentation_order"],
                   ["featured12_"+k for k in ALL_KEYS])
  self.assertEqual([s["slot"] for s in r["slips"]],list(range(1,13)))
  self.assertTrue(all(s["section"]=="featured12" for s in r["slips"]))
  self.assertEqual(len(f.CATS),12)
  self.assertEqual(f.SPEC["3_odds"][3:12],(3,3,3,1.38,1.56,2.85,3.65,.02,.68))
  self.assertEqual(f.SPEC["lottery_ticket"][3:12],(12,18,20,1.28,1.75,100.0,1000.0,.015,.60))
  self.assertEqual(f.SPEC["signed_final_4"][3:12],(3,4,4,1.45,1.85,3.00,11.50,.03,.60))
  self.assertNotIn("feeling_lucky_whatsapp",f.SPEC)
  self.assertNotIn("slot12_pending_category",f.SPEC)
 def test_registry_single_table_and_feeling_lucky_fold(self):
  # CATS is the single table; REGISTRY and IDENTITY derive from it
  # once, with no parallel SLOT or row_identity system beside them.
  self.assertEqual([r["source_key"] for r in f.REGISTRY],
                   [c[0] for c in f.CATS])
  self.assertEqual(f.IDENTITY["signed_final_4"]["slot"],12)
  self.assertFalse(hasattr(f,"SLOT"))
  self.assertFalse(hasattr(f,"row_identity"))
  # Feeling Lucky identity claims refuse; honest free text survives.
  row={"key":"signed_final_4","row_id":"featured12_signed_final_4",
       "section":"featured12","slot":12,"source_key":"signed_final_4",
       "name":"Signed Final 4","type":"accumulator","status":"EMPTY",
       "generation_id":"feeling lucky",
       "shortfall_reason":"whatsapp only league, slot 12"}
  identity,refusal=f._slip_identity(row)
  self.assertIsNone(refusal); self.assertEqual(identity["slot"],12)
  identity,refusal=f._slip_identity(dict(row,key="feeling-lucky"))
  self.assertEqual(refusal,"FEELING_LUCKY_BOARD_REFUSED")
  identity,refusal=f._slip_identity(dict(row,shareCode="TEST99",
                                         booking_code="TEST09"))
  self.assertEqual(refusal,"ROW_IDENTITY_MISMATCH_REFUSED")
  # A forged placeholder claim with a code mints nothing at all.
  calls=[]
  board={"slips":[dict(row,status="BOOKED",booking_eligible=True),
          {"category":"slot12_pending_category",
           "status":"NAMED_EXCEPTION","shareCode":"TEST99"}]}
  out=f.book_featured12(board,lambda l:{"odds":1.7},
      lambda chunk:calls.append(chunk) or "XYZ789",now=NOW)
  self.assertEqual(calls,[])
  self.assertNotIn("TEST99",out["presentation_html"])
 def test_arbiter_choose_single_signed_never_invents(self):
  o=leg(1,.70,1.7); o["audit_status"]="SUPPORTED"; o["data_completeness"]=1
  g=leg(2,.69,1.7); g["audit_status"]="WEAK"; g["data_completeness"]=0
  self.assertEqual(f.arbiter_choose(o,{"no_bet":True})["pick"]["event_id"],o["event_id"])
  self.assertEqual(f.arbiter_choose({"no_bet":True},g)["pick"]["event_id"],g["event_id"])
  a=f.arbiter_choose(o,g); self.assertEqual(a["winner"],"Oracle"); self.assertEqual(a["pick"]["event_id"],o["event_id"])
  self.assertEqual(f.arbiter_choose({"no_bet":True},{"no_bet":True})["pick"],None)
 def test_data_tier_fail_closed(self):
  self.assertEqual(f.normalize({"event_id":"x","is_senior":True})["data_tier"],2)
class Wiring(unittest.TestCase):
 def test_arbiter_nested_and_booking_presentation(self):
  legs=[]
  for i in range(10):
   x=leg3(i); x["fixture"]="<script>x</script> A v B"
   x["oracle_pick"]=dict(x,model_prob=.70,data_completeness=1,audit_status="SUPPORTED",story_strength=1,exact_identity=True)
   x["goat_pick"]=dict(x,model_prob=.69,data_completeness=0,audit_status="WEAK")
   legs.append(x)
  r=f.build_featured12(legs,NOW)
  self.assertIn("Featured 12",r["presentation_html"]); self.assertNotIn("<script>",r["presentation_html"])
  booked=f.book_featured12(r,lambda l:{"odds":l["bookie_odds"]},lambda chunk:"C%05d"%(abs(hash(tuple(l["event_id"] for l in chunk)))%100000),now=NOW,link_builder=lambda c:"https://www.sportybet.com/ng/?shareCode="+c)
  self.assertTrue(booked["booking_codes"])
  self.assertTrue(any(s.get("sportybet_link") for s in booked["slips"]))
 def test_hardening(self):
  self.assertEqual(f.normalize({"model_prob":150,"data_tier":"x"})["model_prob"],None)
  self.assertEqual(f.normalize({"data_tier":"x"})["data_tier"],2)
  self.assertEqual(f.arbiter_choose({"no_bet":True},{"no_bet":True})["winner"],None)
 def test_existing_builder_board_keeps_adopted_slips_and_featured(self):
  import slip_builder as sb
  board=sb.build_board([], regen_time=NOW)
  self.assertIn("featured12",board)
  self.assertTrue(board["slips"])
  self.assertEqual(len(board["featured12"]["slips"]),12)
  self.assertGreaterEqual(len(board["slips"]),26)



class LiteralFramework(unittest.TestCase):
 def test_literal_tier_exact_bounds(self):
  self.assertEqual(f.literal_tier(.60,1.67),"A")
  self.assertIsNone(f.literal_tier(.60,1.66))
  self.assertEqual(f.literal_tier(.65,1.54),"B")
  self.assertIsNone(f.literal_tier(.65,1.55))
  self.assertIsNone(f.literal_tier(.80,1.25))  # ev exactly zero, not positive
  self.assertEqual(f.literal_tier(.80,1.26),"B")
  self.assertIsNone(f.literal_tier(.62,1.80))  # between tiers
  self.assertIsNone(f.literal_tier(.55,1.70))  # negative ev
 def test_single_pick_hard_gate_and_priced_in(self):
  # Option B leg can be single pick
  r=f.build_featured12([leg3(i,.72,1.45,league=f"L{i}") for i in range(10)],NOW)
  sp=[x for x in r["slips"] if x["key"]=="single_pick"][0]
  self.assertEqual(sp["legs_count"],1)
  self.assertIn(sp["legs"][0]["literal_tier"],("A","B"))
  # Between tiers: prob .62 odds 1.80 ev positive but no literal tier
  r=f.build_featured12([leg3(i,.62,1.80,league=f"L{i}") for i in range(10)],NOW)
  sp=[x for x in r["slips"] if x["key"]=="single_pick"][0]
  self.assertEqual(sp["status"],"EMPTY")
  self.assertIn("LITERAL_TIER_A_B_REQUIRED",[x["rejection_code"] for x in r["rejected_audit_log"]])
  # Priced-in streak rejected in Featured
  r=f.build_featured12([leg3(i,.72,1.45,league=f"L{i}",streak_priced_in=True) for i in range(10)],NOW)
  self.assertTrue(all(x["status"] in ("EMPTY","NAMED_EXCEPTION") for x in r["slips"]))
  self.assertIn("STREAK_PRICED_IN",[x["rejection_code"] for x in r["rejected_audit_log"]])
 def test_motivation_named_unavailable(self):
  n=f.normalize(leg(1))
  self.assertEqual(n["motivation_signal"],"Not publicly available")
  n=f.normalize(leg(1,motivation_signal="title race",historical_repetition_frequency=.8))
  self.assertEqual(n["motivation_signal"],"title race")
  self.assertEqual(n["historical_repetition_frequency"],.8)

if __name__=="__main__": unittest.main()
