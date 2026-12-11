import copy, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slip_builder as sb
import llm_advisor as la

CFG = {"global": {"combined_odds_cap": {"cap": 1000.0,
        "exempt": ["lottery_ticket", "twenty_thousand_odds"]}}}

class Cap(unittest.TestCase):
    def test_match_capped(self):
        legs=[{"odds":10.0}]*10; notes=[]
        out=sb._apply_combined_odds_cap({"name":"match_result_10","build":{"kind":"top_n"}},legs,CFG,notes)
        self.assertLessEqual(sb.combined_odds(out),1000); self.assertTrue(notes)
    def test_lottery_exempt(self):
        legs=[{"odds":10.0}]*10
        out=sb._apply_combined_odds_cap({"name":"lottery_ticket","build":{"kind":"top_n","quota":True}},legs,CFG,[])
        self.assertEqual(len(out),10)
    def test_config_cap_present(self):
        cfg=sb.load_config(); spec=cfg["global"]["combined_odds_cap"]
        self.assertEqual(spec["cap"],1000.0); self.assertIn("lottery_ticket",spec["exempt"])

class Shadow(unittest.TestCase):
    def test_record_only_no_mutation(self):
        verdicts=[{"eventId":"sr:match:1","verdict":"SELECTION","market":"1X2","outcome":"Home","odds":2.0,"confidence":60,"value_edge":5}]
        orig=copy.deepcopy(verdicts)
        with tempfile.TemporaryDirectory() as d:
            out=os.path.join(d,"phase6_shadow.jsonl")
            r=la.run_shadow(verdicts, None, {}, out, run_date="2026-12-11")
            self.assertEqual(verdicts,orig); self.assertTrue(r["record_only"])
    def test_shadow_env(self):
        self.assertTrue(la.shadow_enabled({"GOAT_PHASE6_SHADOW":"1"}))
        self.assertFalse(la.shadow_enabled({}))

class Alias(unittest.TestCase):
    def test_legacy_alias(self):
        import telegram_agent as ta
        self.assertEqual(ta.canonical_action("escalated_to_"+"jarvis"),"escalated_to_agent")
        self.assertEqual(ta.canonical_action("other"),"other")

if __name__=="__main__": unittest.main()
