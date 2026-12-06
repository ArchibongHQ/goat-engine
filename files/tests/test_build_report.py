"""Regression tests for build_report.py's checklist section (D2, D3, D5):
the stale-fingerprint check, the corrupt-checklist fallback, the escaped
rendering and the unknown-status colour fallback.

The checklist_section() logic is exercised through the real module loaded
from the 1 Dec run folder, with synthetic verdicts/slips/checklist files.

Run: python3 -m unittest discover -s tests -v
(or: python3 tests/run_tests.py)
"""
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest

RUN = "/home/hatch/workspace/daily-runs/2026-12-01"
spec = importlib.util.spec_from_file_location(
    "build_report", os.path.join(RUN, "build_report.py"))
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)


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
        self.assertIn("All fixtures acquired", html)
        self.assertIn("fingerprint not recorded", html)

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

    def tearDown(self):
        br.BASE = self._orig_base

    def _write_board(self, selections=1):
        sel = {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
               "league": "Premier League", "level": "Senior",
               "kickoff_wat": "2026-12-01 18:00:00+01:00",
               "verdict": "SELECTION", "market": "Over/Under",
               "market_family": "totals", "market_id": "5", "specifier": "",
               "outcome": "Over 1.5", "odds": 1.30, "raw_prob": 80,
               "raw_edge": 5.0, "confidence": 70, "implied_prob": 76.9,
               "value_edge": 3.0, "combined_score": 70.0,
               "rationale": "Test selection."}
        nobet = {"eventId": "sr:match:200", "home": "Morocco",
                 "away": "Venezuela", "league": "Women's International",
                 "level": "Women's",
                 "kickoff_wat": "2026-12-01 19:00:00+01:00",
                 "verdict": "NO_BET", "market": None, "market_family": None,
                 "market_id": None, "specifier": None, "outcome": None,
                 "odds": None, "raw_prob": None, "raw_edge": None,
                 "confidence": None, "implied_prob": None, "value_edge": None,
                 "combined_score": None,
                 "rationale": "Data void: nothing here can be priced, so no bet.",
                 "no_bet_reason": "Data void."}
        verdicts = [sel] * selections + [nobet]
        with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
            json.dump({"date": "2026-12-01", "verdicts": verdicts,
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
        br.main()
        report = open(os.path.join(self.dir, "report.html")).read()
        self.assertIn("No bet — no market could be priced", report)
        self.assertNotIn("None%", report)
        # Mean confidence is over selections only: the single selection
        # carries 70, so the dashboard shows 70.0 — not 35.0 (the value
        # the old mean-over-all-verdicts with `or 0` would have produced).
        self.assertIn("70.0%", report)
        # The no-bet is counted and its rationale is rendered.
        self.assertIn("Data void: nothing here can be priced", report)

    def test_main_completes_with_no_selections_at_all(self):
        # Degenerate board: only the None-field no-bet. The dashboard must
        # render "no selections" for best value instead of crashing on
        # max() of an empty sequence or float(None).
        self._write_board(selections=0)
        br.main()
        report = open(os.path.join(self.dir, "report.html")).read()
        self.assertIn("no selections on this board", report)
        self.assertNotIn("None%", report)


if __name__ == "__main__":
    unittest.main()
