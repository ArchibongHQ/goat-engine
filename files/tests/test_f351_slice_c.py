"""F-351 slice C: upstream gate removal, cron sync, xG recovery, sync debt."""
import json
import os
import py_compile
import re
import sys
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(FILES)
sys.path.insert(0, FILES)


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8", errors="replace") as f:
        return f.read()


class UpstreamGate(unittest.TestCase):
    def test_batches_1_to_3_have_no_phase3_gate(self):
        for n in (1, 2, 3):
            src = read(FILES, f"analyse_batch{n}.py")
            self.assertNotIn("phase3_edge_gate", src, f"batch{n}")
            self.assertNotIn("_gate_no_bet", src, f"batch{n}")
            self.assertNotIn("no_positive_edge", src, f"batch{n}")
            py_compile.compile(os.path.join(FILES, f"analyse_batch{n}.py"),
                               doraise=True)

    def test_no_gate_flag_exports_in_repo_crons(self):
        for base, _dirs, names in os.walk(os.path.join(ROOT, "crons")):
            for name in names:
                if "runonce" in base:
                    continue
                src = read(base, name)
                self.assertNotRegex(
                    src, r"GOAT_(PHASE3_EDGE_GATE|D42_NON_SENIOR_EXCLUSION)\s*=\s*1",
                    name)

    def test_cplus_text_in_decision_crons(self):
        for name in ("daily-oracle-pipeline__daily@01:00:00.md",
                     "daily-oracle-early-pass__daily@22:00:00.md",
                     "daily-oracle-midday-refresh__daily@12:00:00.md",
                     "daily-oracle-morning-scoring__daily@06:45:00.md",
                     "daily-oracle-nightly-scorecard__daily@23:59:00.md"):
            src = read(ROOT, "crons", "daily", name)
            self.assertIn("C-PLUS", src, name)
            # stale pre-C-plus fencing must not survive under the header
            self.assertNotIn("only slip-eligible", src.lower(), name)
            self.assertNotIn("board-only, in no slip", src.lower(), name)

    def test_cron_reconciliation_documented(self):
        doc = read(ROOT, "crons", "RECONCILIATION.md")
        for token in ("goat-calibration-dashboard-refresh",
                      "goat-feeling-lucky__daily@06:30",
                      "goat-30min-status-updates",
                      "goat-pipeline-watchdog",
                      "goat-dropbox-backup",
                      "goat-pipeline-health-check",
                      "goat-feeling-lucky__interval@30m"):
            self.assertIn(token, doc)


class XgRecovery(unittest.TestCase):
    def test_refusal_balance_parsed(self):
        import xg_prep
        err = "REFUSED: estimated cost 297 credits exceeds remaining balance 22; refusing to run."
        self.assertEqual(xg_prep.refusal_balance(err), 22)
        self.assertIsNone(xg_prep.refusal_balance("boom"))

    def test_shrink_plan_fits_balance(self):
        import xg_prep
        # per-team cold estimate ~11 credits: balance 22 fits at most 2
        self.assertEqual(xg_prep.shrunk_chunk_size(27, 297, 22), 2)
        self.assertEqual(xg_prep.shrunk_chunk_size(13, 143, 22), 2)
        self.assertEqual(xg_prep.shrunk_chunk_size(5, 500, 22), 0)

    def test_prep_retries_shrunk_after_refusal(self):
        """Fake CLI refuses chunks >2 teams (balance), accepts <=2."""
        import xg_prep
        with tempfile.TemporaryDirectory() as td:
            fixtures = [{"league": "Premier League", "home": f"H{i}",
                         "away": f"A{i}"} for i in range(4)]
            with open(os.path.join(td, "fixtures.json"), "w") as f:
                json.dump(fixtures, f)
            url_map = {f"h{i}": {"footystats_team_url":
                                 f"https://footystats.org/clubs/h{i}-{i}"}
                       for i in range(4)}
            url_map.update({f"a{i}": {"footystats_team_url":
                                      f"https://footystats.org/clubs/a{i}-{i}"}
                            for i in range(4)})
            map_path = os.path.join(td, "urls.json")
            with open(map_path, "w") as f:
                json.dump(url_map, f)
            cli = os.path.join(td, "fake_cli.py")
            with open(cli, "w") as f:
                f.write(
                    "import json,sys\n"
                    "args=sys.argv[1:]\n"
                    "teams=json.load(open(args[args.index('--teams')+1]))\n"
                    "out=args[args.index('--out')+1]\n"
                    "if len(teams)>2:\n"
                    "    sys.stderr.write('REFUSED: estimated cost %d credits "
                    "exceeds remaining balance 22; refusing to run.'"
                    " % (len(teams)*11))\n"
                    "    sys.exit(2)\n"
                    "rows=[{'team':t['name'],'xg_for':1.2,'xg_against':0.8,"
                    "'source':'footystats'} for t in teams]\n"
                    "json.dump({'rows':rows,'dropped':[],'merged':[],"
                    "'credit_before':22,'credit_after':22-len(teams)*11},"
                    "open(out,'w'))\n")
            code, manifest = xg_prep.run(
                td, "2026-12-13", team_urls_path=map_path,
                cache_dir=os.path.join(td, "cache"), discover=False,
                cli_path=cli)
            self.assertEqual(code, 0)
            self.assertIn(manifest["status"], ("ok", "partial"))
            self.assertGreater(manifest["rows"], 0)
            self.assertTrue(os.path.exists(
                os.path.join(td, "xg_rows_2026-12-13.json")))

    def test_has_xg_accepts_fotmob_field(self):
        import slip_builder
        # Test-change-reason: float xG now carries per-side
        # sample counts and must clear the three-match floor.
        self.assertTrue(slip_builder.has_xg(
            {"xg_fotmob": {"home": 1.4, "away": 0.9,
                           "source": "fotmob",
                           "home_n": 5, "away_n": 5}}))
        self.assertFalse(slip_builder.has_xg(
            {"xg_fotmob": {"home": 1.4, "away": None, "source": "fotmob"}}))
        self.assertFalse(slip_builder.has_xg(
            {"xg_fotmob": {"home": 1.4, "away": 0.9, "source": ""}}))

    def test_xg_coverage_threshold_gate(self):
        import slip_builder
        verdicts = [{"verdict": "SELECTION"}] * 20
        eligible = [{"xg": {"home": 1.0, "away": 1.0,
                            "source": "fotmob",
                            "home_n": 5, "away_n": 5}}] * 2
        ok, reason, counts = slip_builder.xg_coverage_gate(verdicts, eligible)
        self.assertFalse(ok)
        self.assertIn("threshold", reason)
        self.assertEqual(counts["eligible_with_xg"], 2)
        eligible = eligible * 3
        ok, reason, counts = slip_builder.xg_coverage_gate(verdicts, eligible)
        self.assertTrue(ok)


class SyncDebt(unittest.TestCase):
    def test_synced_files_present_and_scrubbed(self):
        for name in ("backup_to_dropbox.py", "send_document_telegram.py",
                     "xg_team_urls.json"):
            self.assertTrue(os.path.exists(os.path.join(FILES, name)), name)
        for name in ("backup_to_dropbox.py", "send_document_telegram.py"):
            src = read(FILES, name)
            self.assertNotRegex(src, r"[\w.]+@gmail\.com", name)
            self.assertNotRegex(src, r"--chat-id \d{6,}", name)
            self.assertNotIn("Jar" + "vis", src, name)
        with open(os.path.join(FILES, "xg_team_urls.json")) as f:
            self.assertIsInstance(json.load(f), dict)

    def test_f344_test_present(self):
        self.assertTrue(os.path.exists(
            os.path.join(FILES, "tests", "test_f344_fresh_board_audit.py")))


if __name__ == "__main__":
    unittest.main()
