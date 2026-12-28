"""Tests for extra time harvest. Failing first per lane 4415."""
import copy, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from extra_time_harvest import harvest_gismo_match, harvest_betexplorer_row, merge_harvest

def gismo(period="ot", periods=None, result=None, **kw):
    m={"_id":"123","periods":periods or {"ft":{"home":1,"away":1},"ot":{"home":2,"away":1}},
       "result":result or {"home":2,"away":1,"period":period}}
    m.update(kw); return m

class T(unittest.TestCase):
    def test_ot_recorded_input_unchanged(self):
        m=gismo(); before=copy.deepcopy(m)
        r=harvest_gismo_match(m, fetched_at="2026-12-28T04:00:00+01:00")
        self.assertEqual(m,before); self.assertEqual(r["extra_time_goals"],{"home":1,"away":0})
        self.assertEqual(r["regular_time_score"],{"home":1,"away":1}); self.assertFalse(r["graded_90min"])
    def test_ap_shootout_winner(self):
        m=gismo("ap",{"ft":{"home":1,"away":1},"ot":{"home":1,"away":1},"ap":{"home":4,"away":2}},
                {"home":1,"away":1,"period":"ap"})
        r=harvest_gismo_match(m); self.assertEqual(r["shootout_score"],{"home":4,"away":2})
        self.assertEqual(r["shootout_winner"],"home")
    def test_aet_afp_recorded_not_graded(self):
        for marker in ("AET","AfP"):
            r=harvest_betexplorer_row({"teams":"A - B","league":"Cup","date":"2026-12-28","result_text":f"2:1 {marker}"})
            self.assertEqual(r["marker"],marker); self.assertFalse(r["graded_90min"])
            self.assertIn("period_split_missing",r["missing"])
    def test_walkover_awarded_excluded(self):
        for kw in ({"walkover":True},{"status":"Awarded"}):
            r=harvest_gismo_match(gismo(**kw)); self.assertTrue(r["excluded"]); self.assertTrue(r["exclusion_reason"])
    def test_two_legged_aggregate_excluded(self):
        r=harvest_gismo_match(gismo(), two_legged_aggregate_no_extra_time=True)
        self.assertEqual(r["exclusion_reason"],"two_legged_aggregate_no_extra_time")
    def test_raw_preserved(self):
        m=gismo(); r=harvest_gismo_match(m)
        self.assertEqual(r["raw_period_fields"]["periods"],m["periods"])
        self.assertEqual(r["raw_period_fields"]["result"],m["result"])
    def test_duplicate_idempotent(self):
        r=harvest_gismo_match(gismo()); out=merge_harvest([r],[dict(r)])
        self.assertEqual(len(out),1)
    def test_missing_split_named_not_invented(self):
        m=gismo("ap",{"ft":{"home":0,"away":0}},{"home":0,"away":0,"period":"ap"})
        r=harvest_gismo_match(m); self.assertIsNone(r["shootout_winner"])
        self.assertIn("shootout_split_missing",r["missing"])
    def test_normal_time_no_record(self):
        m=gismo("nt",{"ft":{"home":2,"away":0}},{"home":2,"away":0,"period":"nt"})
        self.assertIsNone(harvest_gismo_match(m))
if __name__=="__main__": unittest.main()
