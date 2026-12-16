import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import run_checklist as rc
import refresh_selection_odds as rso

class TestFinal1710(unittest.TestCase):
    def test_drop_reasons(self):
        self.assertTrue(rc.drop_reason_allowed("negative_lb_ev_bound"))
        self.assertTrue(rc.drop_reason_allowed("parity_fail"))
    def test_market_alias(self):
        self.assertTrue(rc.bound_triple_matches(
            {"bound_market_id":"16","bound_specifier":"hcp=-2","bound_market":"Handicap","bound_outcome":"Away (+2.0)"},
            {"market_id":"20","specifier":"hcp=-2","market":"Handicap","outcome":"Away (+2.0)"}))
        self.assertFalse(rc.bound_triple_matches(
            {"bound_market_id":"16","bound_specifier":"hcp=-1","bound_market":"Handicap","bound_outcome":"Away (+1.0)"},
            {"market_id":"20","specifier":"hcp=-2","market":"Handicap","outcome":"Away (+2.0)"}))
    def test_manifest_has_slip_league_audit(self):
        import json
        m=json.load(open(os.path.join(os.path.dirname(__file__),"..","gate_modules_manifest.json")))
        self.assertIn("slip_league_audit.py", m["import_closure"]+m["modules"])
    def test_refresh_regates_by_default(self):
        a=rso.build_parser().parse_args(["--run-dir","/tmp/x"])
        self.assertTrue(a.regate)
if __name__=="__main__": unittest.main()
