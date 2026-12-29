"""Regression tests for build_report.py's checklist section (D2, D3, D5):
the stale-fingerprint check, the corrupt-checklist fallback, the escaped
rendering and the unknown-status colour fallback; main()'s no-bet
tolerance; and the --use-existing-slips mode (7 Dec 2026).

The checklist_section() logic is exercised through the real module loaded
from the repo copy (files/build_report.py, resolved from this file's
location -- never a run-folder copy), with synthetic verdicts/slips/
checklist files.

Run: python3 -m unittest discover -s tests -v
(or: python3 tests/run_tests.py)
"""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest

REPO_FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_FILES not in sys.path:
    # build_report.py does `import slip_builder` at module level.
    sys.path.insert(0, REPO_FILES)
spec = importlib.util.spec_from_file_location(
    "build_report", os.path.join(REPO_FILES, "build_report.py"))
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)


def _gate_clean(market, specifier, outcome, odds, conf=None):
    """Agreeing confidence, edge and EV plus a SUPPORTED
    exact-leg audit and odds age (Q4/Q17, PR855 pattern), so
    the release gate judges the report mechanism, not a stale
    synthetic claim."""
    if conf is None:
        conf = round(100.0 / odds + 10.0, 2)
    return {"confidence": conf, "c_hat": conf,
            "implied_prob": round(conf - 8.0, 2),
            "value_edge": round(conf - 100.0 / odds, 2),
            "raw_edge": round(conf - 100.0 / odds, 2),
            "ev_value": round(conf * odds - 100.0, 1),
            "lb_ev": 0.05, "odds_age_hours": 1.0,
            # Test-change-reason: 24 Dec 2026 release identity
            # invariant compares each selection with its signed
            # Arbiter final, so the gate-clean stamp carries the
            # final_pick shape the producer writes.
            "arbiter": {"mode": "live", "source": "arbiter_final",
                        "final_pick": {"market": market,
                                       "specifier": specifier,
                                       "outcome": outcome}},
            "goal_verifier": {"action": "KEEP",
                "evidence_audit": {"verdict": "SUPPORTED",
                    "audited_market": market,
                    "audited_specifier": specifier,
                    "audited_outcome": outcome,
                    "audited_odds": odds}}}


def verdict():
    return {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
            "verdict": "SELECTION", "market": "Over/Under",
            "outcome": "Over 1.5", "odds": 1.30}


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_hard_gate_ready(folder):
    """Ready hard AI Mode enrichment gate record for fixtures.

    Test-change-reason lane 6009: board entry refuses without
    enrichment for all acquired fixtures, so report fixtures
    carry a named zero-fixture empty-pack provenance
    census and matching owner job identity. The gate
    itself is proven in the enrichment owner tests.
    """
    provenance = {
        "basis": "empty_pack_provenance_zero_acquired_fixtures",
        "proven_empty": True, "board_date": "2026-12-01",
        "generation_id": "gen1", "fixture_count": 0,
        "total_queries": 0, "task_count": 0}
    census = {"board_date": "2026-12-01", "generation_id": "gen1",
              "queried": 0, "answered": 0, "accepted": 0,
              "joined": 0, "consumed": 0, "rejected": 0,
              "pending": 0, "unavailable": 0, "expired": 0,
              "stop_reason": None, "structured_present": [],
              "acquired_fixture_count": 0,
              "acquired_fixture_coverage": dict(provenance),
              "empty_pack_provenance": dict(provenance)}
    with open(os.path.join(
            folder, "aimode_enrichment_census.json"), "w") as f:
        json.dump(census, f)
    with open(os.path.join(folder, "aimode_owner_job.json"),
              "w") as f:
        json.dump({"board_date": "2026-12-01",
                   "generation_id": "gen1", "tasks": []}, f)
    with open(os.path.join(folder, "aimode_owner_answers.json"),
              "w") as f:
        json.dump({}, f)


class TestParseRunDate(unittest.TestCase):
    def test_fresh_suffix_parses_calendar_date(self):
        self.assertEqual(
            br.parse_run_date("2026-12-23-fresh").strftime("%Y-%m-%d"),
            "2026-12-23")


class ChecklistSectionCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._orig_base = br.BASE
        br.BASE = self.dir  # checklist_section() reads the module-level BASE
        self.vs = {"verdicts": [verdict()]}
        self.sl = {"top_10": {"legs": [verdict()]}}
        self.items = [{"id": "acq-count", "rule": "All fixtures acquired",
                       "status": "PASS", "evidence": "180 events, 180 in inventory"}]
        self.checklist = {"items": self.items,
                          "badge_colours": {"PASS": "#2e7d32", "FAIL": "#c62828",
                                            "WARN": "#e65100", "PENDING": "#1565c0",
                                            "N/A": "#757575"}}
        self.write_all()

    def tearDown(self):
        br.BASE = self._orig_base

    def write_all(self):
        with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
            json.dump(self.vs, f)
        with open(os.path.join(self.dir, "slips.json"), "w") as f:
            json.dump(self.sl, f)
        # The fingerprint is the hash of the file bytes, as run_checklist.py
        # records it — recompute it here so the "matching" case is exact.
        self.checklist["board_fingerprint"] = {
            "verdicts": {"file": "verdicts.json",
                         "sha256": sha_file(os.path.join(self.dir, "verdicts.json"))},
            "slips": {"file": "slips.json",
                      "sha256": sha_file(os.path.join(self.dir, "slips.json"))},
            "verdicts_count": len(self.vs.get("verdicts", [])),
            "slips_count": 1}
        with open(os.path.join(self.dir, "checklist.json"), "w") as f:
            json.dump(self.checklist, f)

    def section(self):
        return br.checklist_section()


class TestFingerprint(ChecklistSectionCase):
    def test_matching_fingerprint_renders_the_table(self):
        html = self.section()
        # The id is not rendered; the rule and evidence are.
        self.assertIn("All fixtures acquired", html)
        self.assertIn("180 events, 180 in inventory", html)

    def test_changed_verdicts_renders_stale_notice(self):
        # Change verdicts.json WITHOUT re-running the checklist: the
        # fingerprint must then be stale. (write_all() recomputes the
        # fingerprint, so it cannot be used for this test.)
        self.vs["verdicts"].append(verdict())
        with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
            json.dump(self.vs, f)
        html = self.section()
        self.assertNotIn("All fixtures acquired", html)
        self.assertIn("stale", html.lower())

    def test_missing_fingerprint_renders_with_note(self):
        with open(os.path.join(self.dir, "checklist.json")) as f:
            data = json.load(f)
        del data["board_fingerprint"]
        with open(os.path.join(self.dir, "checklist.json"), "w") as f:
            json.dump(data, f)
        html = self.section()
        # Slice 7 delivery truth: no fingerprint means the checklist
        # cannot be shown as describing this board; table withheld.
        self.assertNotIn("All fixtures acquired", html)
        self.assertIn("no board fingerprint", html)

    def test_missing_checklist_file_renders_notice(self):
        os.remove(os.path.join(self.dir, "checklist.json"))
        html = self.section()
        self.assertIn("No checklist", html)

    def test_corrupt_checklist_renders_notice_not_crash(self):
        with open(os.path.join(self.dir, "checklist.json"), "w") as f:
            f.write('{"items": [{"id": "x", "status": "PA')
        html = self.section()
        self.assertIn("No checklist", html)


class TestEscapingAndColours(ChecklistSectionCase):
    def test_evidence_html_is_escaped(self):
        self.items[0]["evidence"] = "<script>alert(1)</script> & <b>bold</b>"
        self.write_all()
        html = self.section()
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&amp;", html)

    def test_title_and_rule_are_escaped(self):
        self.items[0]["rule"] = "Rule <img src=x onerror=alert(1)>"
        self.write_all()
        html = self.section()
        self.assertNotIn("<img", html)
        self.assertIn("&lt;img", html)

    def test_unknown_status_uses_fallback_colour(self):
        self.items[0]["status"] = "MYSTERY"
        self.write_all()
        html = self.section()
        self.assertIn("MYSTERY", html)
        # An unknown status falls back to the hardcoded default colour.
        self.assertIn("#57606a", html)

    def test_missing_fields_do_not_raise(self):
        self.items[0] = {"id": "acq-count"}
        self.write_all()
        html = self.section()
        # The row renders with an empty title, "?" status and "—" evidence.
        self.assertIn("<td>1</td>", html)
        self.assertIn("—", html)


class TestMainNoBetNone(unittest.TestCase):
    """main() must not crash on a no-bet verdict whose confidence, odds,
    value_edge, implied_prob, market and outcome are all None (finding 10:
    the v6_corrected board's single no-bet, Morocco v Venezuela Women,
    sr:match:76915646). The dashboard mean confidence is over selections
    only, and the no-bet card says plainly that nothing could be priced."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._orig_base = br.BASE
        br.BASE = self.dir  # main() reads the module-level BASE
        _write_hard_gate_ready(self.dir)

    def tearDown(self):
        br.BASE = self._orig_base

    def _write_board(self, selections=1):
        sel = {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
               "league": "Premier League", "level": "Senior",
               "kickoff_wat": "2099-12-01 18:00:00+01:00",
               "verdict": "SELECTION", "market": "Over/Under",
               "market_family": "totals", "market_id": "5", "specifier": "",
               "outcome": "Over 1.5", "odds": 1.30, "raw_prob": 86.92,
               "combined_score": 70.0, "thin_data": False,
               "story_pick": {"market": "Over/Under",
                              "outcome": "Over 1.5"},
               "story_disagrees": False,
               **_gate_clean("Over/Under", "", "Over 1.5", 1.30),
               "rationale": "Test selection."}
        nobet = {"eventId": "sr:match:200", "home": "Morocco",
                 "away": "Venezuela", "league": "Women's International",
                 "level": "Women's",
                 # Far-future kickoff: the DS19 no-bet reason is
                 # state-derived, so a past kickoff would flip the
                 # printed code to kicked_off as real time passes.
                 "kickoff_wat": "2099-12-01 19:00:00+01:00",
                 "verdict": "NO_BET", "market": None, "market_family": None,
                 "market_id": None, "specifier": None, "outcome": None,
                 "odds": None, "raw_prob": None, "raw_edge": None,
                 "confidence": None, "implied_prob": None, "value_edge": None,
                 "combined_score": None,
                 "arbiter": {"mode": "live",
                             "source": "arbiter_final"},
                 "rationale": "Data void: nothing here can be priced, so no bet.",
                 "no_bet_reason": "Data void."}
        verdicts = [sel] * selections + [nobet]
        with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
            json.dump({"date": "2026-12-01", "verdicts": verdicts,
                       "arbiter_promoted": True,
                       "strongest_5": ["sr:match:100"], "notes": []}, f)
        with open(os.path.join(self.dir, "events.json"), "w") as f:
            json.dump([{"eventId": "sr:match:100", "home": "Home FC",
                        "away": "Away FC", "odds": {"markets": []}},
                       {"eventId": "sr:match:200", "home": "Morocco",
                        "away": "Venezuela", "odds": {"markets": []}}], f)
        with open(os.path.join(self.dir, "coverage.json"), "w") as f:
            json.dump({}, f)

    def test_main_completes_with_none_no_bet(self):
        self._write_board()
        br.main([])  # explicit argv: None would parse the test runner's sys.argv
        report = open(os.path.join(self.dir, "report.html")).read()
        self.assertIn(
            # Test-change-reason (lane 114): the reason code
            # prints as separate full words, never underscores.
            "No bet (no odds): no odds were available to price "
            "a market.", report)
        self.assertNotIn("None%", report)
        # Test-change-reason: the gate-clean selection carries
        # confidence 86.92 at odds 1.30 (Q4/Q17), so the mean
        # over selections only shows 86.9, not half of it (the
        # old mean-over-all-verdicts with `or 0` value).
        self.assertIn("86.9%", report)
        # The no-bet is counted and its rationale is rendered.
        self.assertIn("Data void: nothing here can be priced", report)

    def test_main_completes_with_no_selections_at_all(self):
        # Degenerate board: only the None-field no-bet. The dashboard must
        # render "no selections" for best value instead of crashing on
        # max() of an empty sequence or float(None).
        self._write_board(selections=0)
        br.main([])  # explicit argv: None would parse the test runner's sys.argv
        report = open(os.path.join(self.dir, "report.html")).read()
        # Audit 18 Dec 2026: the dashboard honesty line replaced
        # the old best-value line; zero selections render this.
        self.assertIn("Best value pick:</b> none qualified.", report)
        self.assertNotIn("None%", report)


class TestUseExistingSlips(unittest.TestCase):
    """--use-existing-slips (7 Dec 2026 board fix): the report renders
    from the gated slips.json on disk -- the builder never runs, the
    gated file is never rewritten, and a missing / corrupt / misshapen
    gated file stops the build before any output is written."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._orig_base = br.BASE
        br.BASE = self.dir  # main() reads the module-level BASE
        _write_hard_gate_ready(self.dir)

    def tearDown(self):
        br.BASE = self._orig_base

    def _selection(self):
        return {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
                "league": "Premier League", "level": "Senior",
                "kickoff_wat": "2099-12-01 18:00:00+01:00",
                "verdict": "SELECTION", "market": "Over/Under",
                "market_family": "totals", "market_id": "5", "specifier": "",
                "outcome": "Over 1.5", "odds": 1.30, "raw_prob": 86.92,
                "combined_score": 70.0, "thin_data": False,
                "story_pick": {"market": "Over/Under",
                               "outcome": "Over 1.5"},
                "story_disagrees": False,
                **_gate_clean("Over/Under", "", "Over 1.5", 1.30),
                "rationale": "Test selection."}

    def _no_bet(self):
        # The gated Overnight leg below is for this fixture even though
        # its verdict is NO_BET -- the builder could never emit it, so
        # its presence in the report proves the render came from the
        # gated file, not from a rebuild.
        # The card carries the priced leg the gated Overnight
        # slip holds, so release gate reconciliation matches leg
        # to card; the verdict stays NO_BET, so the builder
        # still cannot emit it and the render proof stands.
        return {"eventId": "sr:match:200", "home": "Morocco",
                "away": "Venezuela", "league": "Women's International",
                "level": "Women's",
                "kickoff_wat": "2099-12-01 00:30:00+01:00",
                "verdict": "NO_BET", "market": "Over/Under",
                "market_family": "totals",
                "market_id": "5", "specifier": "", "outcome": "Over 1.5",
                "odds": 1.62, "raw_prob": 67, "combined_score": 67.24,
                "thin_data": False,
                "story_pick": {"market": "Over/Under",
                               "outcome": "Over 1.5"},
                "story_disagrees": False,
                **_gate_clean("Over/Under", "", "Over 1.5", 1.62,
                              conf=67),
                # Test-change-reason: an Arbiter no bet carries no
                # signed final. The priced fields above exist only
                # so release reconciliation can match the gated
                # Overnight leg to this card.
                "arbiter": {"mode": "live", "source": "arbiter_final",
                            "final_pick": None},
                "rationale": "Data void: nothing here can be priced, so no bet.",
                "no_bet_reason": "Data void."}

    def _gated_slips(self):
        leg = {"eventId": "sr:match:200", "home": "Morocco",
               "away": "Venezuela", "league": "Women's International",
               "kickoff_wat": "2099-12-01 00:30:00+01:00",
               "market": "Over/Under", "market_family": "totals",
               "market_id": "5", "specifier": "", "outcome": "Over 1.5",
               "odds": 1.62, "combined_score": 67.24,
               "thin_data": False,
               "story_pick": {"market": "Over/Under",
                              "outcome": "Over 1.5"},
               "story_disagrees": False,
               **_gate_clean("Over/Under", "", "Over 1.5", 1.62,
                             conf=67)}
        return {"date": "2026-12-01", "generated_at": "2026-12-01",
                "slips": [{"name": "Overnight", "note": "Early-pass legs.",
                           "legs": [leg], "combined_odds": 1.62,
                           "hit_rate": 0.67}]}

    def _write_board(self, slips_doc=None, codes=None):
        with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
            json.dump({"date": "2026-12-01",
                       "verdicts": [self._selection(), self._no_bet()],
                       "arbiter_promoted": True,
                       "strongest_5": ["sr:match:100"], "notes": []}, f)
        with open(os.path.join(self.dir, "events.json"), "w") as f:
            json.dump([{"eventId": "sr:match:100", "home": "Home FC",
                        "away": "Away FC", "odds": {"markets": []}},
                       {"eventId": "sr:match:200", "home": "Morocco",
                        "away": "Venezuela", "odds": {"markets": []}}], f)
        with open(os.path.join(self.dir, "coverage.json"), "w") as f:
            json.dump({}, f)
        if slips_doc is not None:
            with open(os.path.join(self.dir, "slips.json"), "w") as f:
                json.dump(slips_doc, f)
        if codes is not None:
            with open(os.path.join(self.dir, "codes.json"), "w") as f:
                json.dump(codes, f)

    def _report(self):
        with open(os.path.join(self.dir, "report.html")) as f:
            return f.read()

    def test_renders_gated_slip_and_leaves_file_untouched(self):
        self._write_board(slips_doc=self._gated_slips(),
                          codes={"Overnight": "TEST01"})
        before = sha_file(os.path.join(self.dir, "slips.json"))
        br.main(["--use-existing-slips"])
        report = self._report()
        # The gated leg's summary (builder's format) is in the slip table.
        self.assertIn("Morocco v Venezuela - Over/Under Over 1.5 @ 1.62 (67%)",
                      report)
        self.assertIn("TEST01", report)
        # The gated file is byte-identical: the build never rewrote it.
        self.assertEqual(before, sha_file(os.path.join(self.dir, "slips.json")))

    def test_default_mode_rebuilds_slips_file(self):
        # Same gated file, default mode: the builder runs, so the file
        # is rewritten and the NO_BET leg drops out of the slip table.
        self._write_board(slips_doc=self._gated_slips())
        before = sha_file(os.path.join(self.dir, "slips.json"))
        br.main([])  # explicit argv: None would parse the test runner's sys.argv
        self.assertNotEqual(before, sha_file(os.path.join(self.dir, "slips.json")))
        self.assertNotIn("Morocco v Venezuela - Over/Under Over 1.5 @ 1.62 (67%)",
                         self._report())

    def test_missing_gated_file_fails_closed(self):
        self._write_board(slips_doc=None)
        with self.assertRaises(ValueError):
            br.main(["--use-existing-slips"])
        self.assertFalse(os.path.exists(os.path.join(self.dir, "report.html")))

    def test_corrupt_gated_file_fails_closed(self):
        self._write_board(slips_doc=None)
        with open(os.path.join(self.dir, "slips.json"), "w") as f:
            f.write('{"slips": [{"name": "Overnight", "legs": [broken')
        with self.assertRaises(ValueError):
            br.main(["--use-existing-slips"])
        self.assertFalse(os.path.exists(os.path.join(self.dir, "report.html")))

    def test_misshapen_gated_file_fails_closed(self):
        bad_docs = [
            {"no_slips_key": []},
            {"slips": []},
            {"slips": [{"legs": []}]},  # slip with no name
            {"slips": [{"name": "Overnight"}]},  # slip with no legs list
            {"slips": [{"name": "Overnight", "legs": [
                {"home": "Morocco"}]}]},  # leg missing summary fields
            {"slips": [{"name": "Overnight", "legs": [],
                        "combined_odds": "high"}]},  # non-numeric odds
        ]
        for doc in bad_docs:
            with self.subTest(doc=doc):
                self._write_board(slips_doc=doc)
                with self.assertRaises(ValueError):
                    br.main(["--use-existing-slips"])
                self.assertFalse(
                    os.path.exists(os.path.join(self.dir, "report.html")))

    def test_use_existing_slips_and_slips_only_conflict(self):
        # Rebuilding slips.json and rendering from the existing file are
        # opposite operations: argparse rejects the combination (exit 2).
        self._write_board(slips_doc=self._gated_slips())
        with self.assertRaises(SystemExit) as cm:
            br.main(["--use-existing-slips", "--slips-only"])
        self.assertEqual(cm.exception.code, 2)


class TestSrlBadge(unittest.TestCase):
    def test_srl_badge_uses_colon_not_em_dash(self):
        v = verdict()
        v.update({"home": "Home Srl", "verdict": "NO_BET", "market": None,
                  "outcome": None, "odds": None, "confidence": None,
                  "league": "Test League",
                  "kickoff_wat": "2026-12-02 13:00:00+01:00",
                  "rationale": "Simulated fixture."})
        html = br.fixture_card(
            1, v, {"home": v["home"], "away": v["away"]}, None)
        # Plain reader wording, colon separator, no em dash.
        self.assertIn("Simulated fixture: no bet", html)
        self.assertNotIn("Simulated fixture (SRL) \u2014 no bet", html)


if __name__ == "__main__":
    unittest.main()
