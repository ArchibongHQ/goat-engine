"""Peter rule 31 Dec 2026: deterministic Arbiter alone can book.

Degraded label and decided count print honestly, no judge claim.
Absent, malformed or forged census still denies. Validator envelope,
R33 scope and rationale null fixes ride along.
"""
import os, sys, unittest
HERE=os.path.dirname(os.path.abspath(__file__)); FILES=os.path.dirname(HERE)
sys.path.insert(0,FILES); sys.path.insert(0,HERE)
import arbiter_core, arbiter_judge as judge, judge_ledger, validate_board, grading_preflight, coherence_gate
from test_all_issues_e3_judge_gate import degraded_record, result_with, production_checker

class DeterministicRule(unittest.TestCase):
    def degraded_result(self):
        records=[degraded_record("sr:match:%d"%i) for i in range(3)]
        census=arbiter_core.present_class_census(records)
        return result_with(census, fixtures=[{"record":r,"event_id":r["event_id"]} for r in records]), records
    def test_degraded_books_labelled_no_judge_claim(self):
        result,_=self.degraded_result()
        decision=judge.judge_gate_decision(result)
        self.assertTrue(decision["ok"], decision)
        self.assertEqual(decision["reasons"],[])
        self.assertIn("minimum_three_distinct_decided",decision["warnings"])
        self.assertTrue(decision["degraded"])
        self.assertEqual(decision["distinct_decided_fixtures"],0)
        self.assertFalse(decision["judge_claim_allowed"])
        self.assertFalse(judge.enforce_booking_authority(result,production_checker()))
        self.assertTrue(result["booking_allowed"])
        self.assertIn("degraded",result["judge_booking_authority"]["reason"])
        self.assertIn("0",result["judge_booking_authority"]["reason"])
    def test_absent_malformed_forged_still_deny(self):
        result,_=self.degraded_result(); result["summary"]={}; result["judge_contract"]={}
        self.assertFalse(judge.judge_gate_decision(result)["ok"])
        result,_=self.degraded_result(); result["summary"]["judge_present_class_census"]["distinct_decided_fixtures"]=9
        result["judge_contract"]["judge_present_class_census"]=result["summary"]["judge_present_class_census"]
        self.assertFalse(judge.judge_gate_decision(result)["ok"])
    def test_ledger_warning_not_block(self):
        result,_=self.degraded_result(); result["judge_gate"]=judge.judge_gate_decision(result)
        doc=judge_ledger.build_ledger(result)
        self.assertNotIn("minimum_three_distinct_decided",doc["booking_blocked_reasons"])
        self.assertIn("minimum_three_distinct_decided",doc["booking_warnings"])
        self.assertTrue(doc["summary"]["degraded_label"])
        self.assertTrue(judge_ledger.recount_ledger(doc)["ok"],judge_ledger.recount_ledger(doc))
class ValidatorFixes(unittest.TestCase):
    def test_envelope_categories_and_event_id(self):
        slips={"source":"arbiter","categories":{"A":{"legs":[{"event_id":"sr:match:1","market":"1X2","outcome":"1"}]},"B":{"legs":[]}}}
        self.assertEqual(validate_board.slip_categories(slips),[("A",slips["categories"]["A"]["legs"]),("B",[])])
        self.assertEqual(validate_board.leg_event_id({"event_id":"sr:match:1"}),"sr:match:1")
        rows=list(grading_preflight._slip_leg_rows(slips)); self.assertEqual(rows[0][0],"slip:A")
    def test_envelope_malformed_named(self):
        cats=validate_board.slip_categories({"categories":{"A":{},"B":{"legs":[]}}})
        self.assertIn(("<malformed:A>",None),cats)
        cats=validate_board.slip_categories({"categories":[]})
        self.assertEqual(cats,[("<malformed:categories>",None)])
    def test_r33_handicap_placeholder_not_block_but_1x2_blocks(self):
        base={"verdict":"SELECTION","home":"A","away":"B","odds":1.25,"c_hat":80,"p_push_pct":0,"ev_value":0,"slip_eligible":True,"evaluated_families":{"1x2":{"reason":"implied H 34% / D 34% / A 34%"}}}
        reports=[]
        validate_board._check_pricing_ev(dict(base,market="Handicap",market_family="asian_handicap",outcome="Away"),"x",True,lambda m,b:reports.append(m))
        self.assertFalse(any("uniform implied" in r for r in reports),reports)
        reports=[]
        validate_board._check_pricing_ev(dict(base,market="1X2",market_family="1x2",outcome="1"),"x",True,lambda m,b:reports.append(m))
        self.assertTrue(any("uniform implied" in r for r in reports),reports)
    def test_rationale_null_previews(self):
        text=coherence_gate.gaps_and_sources({"previews_found":None})
        self.assertIn("previews found: Not publicly available",text)
        self.assertEqual(validate_board.evidence_floor_failures([{"verdict":"NO_BET","home":"A","away":"B","previews_found":None,"rationale":text}]),[])
if __name__=="__main__": unittest.main()
