#!/usr/bin/env python3
"""F-320: WhatsApp/main-chat ledger coverage + channel completeness."""
import importlib.util, json, os, shutil, sys, tempfile, unittest
HERE=os.path.dirname(os.path.abspath(__file__)); FILES=os.path.dirname(HERE)
sys.path.insert(0,FILES)
spec=importlib.util.spec_from_file_location("delivery_ledger",os.path.join(FILES,"delivery_ledger.py"))
dl=importlib.util.module_from_spec(spec); sys.modules["delivery_ledger"]=dl; spec.loader.exec_module(dl)
WA="whatsapp:63900d8c-9e95-41f7-9cae-791f1141a763"
MAIN="main:333a271d-42c3-4857-966f-3b789842441b"

class T(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.path=os.path.join(self.tmp,"ledger.json")
        dl.init_ledger(self.path)
    def test_record_requires_evidence_and_prefix(self):
        with self.assertRaises(ValueError):
            dl.record_channel_delivery(self.path,"2026-12-11",WA,"whatsapp_board","")
        with self.assertRaises(ValueError):
            dl.record_channel_delivery(self.path,"2026-12-11","111","codes_text","ev")
    def test_whatsapp_partial_names_missing(self):
        dl.record_channel_delivery(self.path,"2026-12-11",WA,"whatsapp_board","cron run abc succeeded")
        r=dl.delivery_completeness(self.path,"2026-12-11")
        self.assertFalse(r["ok"])
        self.assertEqual({m["family"] for m in r["missing"]},{"all_fixtures","feeling_lucky"})
    def test_whatsapp_and_main_complete_and_dedupe(self):
        for art in ("whatsapp_board","all_fixtures","feeling_lucky"):
            out=dl.record_channel_delivery(self.path,"2026-12-11",WA,art,f"cron run {art} succeeded")
            self.assertFalse(out["deduplicated"])
        again=dl.record_channel_delivery(self.path,"2026-12-11",WA,"feeling_lucky","cron run feeling_lucky succeeded")
        self.assertTrue(again["deduplicated"])
        for art in ("codes_text","GOAT AI Punter Report - Friday - 11-12-2026.html","all_fixtures_2026-12-11.html"):
            dl.record_channel_delivery(self.path,"2026-12-11",MAIN,art,"presented in main chat 13:15 WAT [presentation_id: p1]")
        self.assertTrue(dl.delivery_completeness(self.path,"2026-12-11")["ok"])
        self.assertTrue(dl.ledger_integrity_check(self.path)["ok"])
    def test_corrected_board_new_attempt_history_kept(self):
        dl.record_channel_delivery(self.path,"2026-12-11",WA,"whatsapp_board","cron run a succeeded",content=dl.proof_for_text("board a"))
        out=dl.record_channel_delivery(self.path,"2026-12-11",WA,"whatsapp_board","cron run b succeeded",content=dl.proof_for_text("board b"))
        self.assertIn("attempt-2",out["key"])
        led=dl.load_ledger(self.path); self.assertEqual(len(led["entries"]),2)
    def test_telegram_expectations_unchanged(self):
        led={"version":1,"notices":[],"entries":{}}
        for art in ("codes_text","report.html"):
            k=dl.make_key("2026-12-12",art,"111")
            led["entries"][k]={"run_date":"2026-12-12","artifact":art,"status":"SENT","attempts":[]}
        r=dl.delivery_completeness(led,"2026-12-12")
        self.assertEqual([m["family"] for m in r["missing"]],["all_fixtures"])

if __name__=="__main__":
    unittest.main()
