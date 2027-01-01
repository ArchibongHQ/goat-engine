"""Featured 12 rendered presentation path, addendum item 5, 29 Dec 2026.

Featured 12 renders first in the report codes section, before the
adopted 51 rows; all 51 rows stay present exactly once; an empty
Featured 12 still renders the full 51. The strict positive-EV view
is additive only and never deletes adopted 51 legs. Sharp odds are
never invented. Collects on Windows through the repo's existing
fcntl shim pattern; assertions are identical on both hosts.
"""
import copy
import os
import re
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

if sys.platform == "win32":
    _fcntl = types.ModuleType("fcntl")
    _fcntl.LOCK_EX = 2
    _fcntl.LOCK_NB = 4
    _fcntl.LOCK_UN = 8
    _fcntl.flock = lambda fd, op: None
    sys.modules.setdefault("fcntl", _fcntl)

import build_report  # noqa: E402

NOW = "2026-12-29T12:00:00+01:00"
CARD_RE = re.compile(r"<article class='slip reveal'.*?</article>", re.S)
FEATURED_CARD_RE = re.compile(
    r"<article class=\"featured-slip\" data-row-id=\"featured12_[a-z0-9_]+\">.*?</article>", re.S)
HEADING_RE = re.compile(r"<h3>(.*?)</h3>", re.S)


def f12_leg(i, prob=.72, odds=1.80, **kw):
    row = {
        "event_id": "sr:match:%d" % i,
        "fixture": "A%d v B%d" % (i, i),
        "league": "L%d" % (i % 7),
        "kickoff_iso": "2026-12-29T20:00:00+01:00",
        "family": "totals over 1.5",
        "market": "Over/Under",
        "outcome": "Over 1.5",
        "bookie_odds": odds,
        "model_prob": prob,
        "sharp_odds": 1.45,
        "sharp_market_odds": [1.45, 2.80],
        "sharp_source": "oddspapi:pinnacle",
        # Canonical sharp record (30 Dec 2026 binding): bare odds
        # lists refuse as SHARP_RECORD_MISSING, so a valid featured
        # leg carries the named record bound to its own identity,
        # captured 15 minutes before kickoff.
        "sharp_record": {
            "event_id": "sr:match:%d" % i,
            "provider": "oddspapi",
            "bookmaker": "pinnacle",
            "captured_at": "2026-12-29T19:45:00+01:00",
            "kickoff": "2026-12-29T20:00:00+01:00",
            "market": "Over/Under",
            "specifier": "",
            "active": True,
            "outcomes": {"Over 1.5": 1.45, "Under 1.5": 2.80},
            "declared_partition": ["Over 1.5", "Under 1.5"],
            "target_outcome": "Over 1.5",
        },
        "data_tier": 1,
        "is_senior": True,
        "thin_data": False,
        "audit_status": "SUPPORTED",
        "is_signed_arbiter": True,
        "is_main_run": True,
        "league_over15_rate": .8,
        "combined_xg": 3.0,
        "xg_sample_matches": 8,
        "xg_source": "fotmob",
        "engine_exact_match": True,
        "oracle_prob": prob,
        "goat_prob": prob,
    }
    row.update(kw)
    return row


def _featured_legs(n=10):
    return [f12_leg(i, family="totals over 1.5") for i in range(n)]


def _cards(html):
    return CARD_RE.findall(html)


def _headings(cards):
    return [h for card in cards
            for h in HEADING_RE.findall(card)]


class Featured12RenderedFirstTest(unittest.TestCase):
    def test_featured12_first_then_exactly_51_rows(self):
        verdicts = _featured_legs()
        out = build_report.codes_section_html(
            [], {}, display={}, verdicts=verdicts, regen_time=NOW)
        self.assertIn('class="featured12"', out)
        featured_at = out.index('class="featured12"')
        cards = _cards(out)
        self.assertEqual(len(cards), 51)
        first_row_at = out.index("<article class='slip reveal'")
        self.assertLess(featured_at, first_row_at)
        featured_html = out[:first_row_at]
        self.assertIn("Single Pick (Anchor)", featured_html)
        self.assertGreaterEqual(
            len(FEATURED_CARD_RE.findall(featured_html)), 1)
        headings = _headings(cards)
        self.assertEqual(len(headings), 51)
        self.assertEqual(len(set(headings)), 51)
        # Same 51 adopted headings as the 51-only table, once each.
        expected = _headings(_cards(build_report.slip_table(
            build_report.ensure_report51_slips([]), {}, display={})))
        self.assertEqual(sorted(headings), sorted(expected))

    def test_empty_featured12_still_renders_full_51(self):
        out = build_report.codes_section_html(
            [], {}, display={}, verdicts=[], regen_time=NOW)
        self.assertIn("Featured 12", out)
        cards = _cards(out)
        self.assertEqual(len(cards), 51)
        headings = _headings(cards)
        self.assertEqual(len(set(headings)), 51)
        featured_html = out[:out.index(
            "<article class='slip reveal'")]
        self.assertEqual(featured_html.count('class="featured-slip"'), 12)
        self.assertNotIn("<tbody><tr>", featured_html)
        self.assertNotIn(">Code ", featured_html)
        # Featured 12 with no source: all 12 slips EMPTY, no code.
        board = build_report._featured12_report_safe([], regen_time=NOW)
        self.assertEqual(len(board["slips"]), 12)
        self.assertTrue(all(s["status"] in ("EMPTY", "NAMED_EXCEPTION")
                            for s in board["slips"]))
        self.assertTrue(all(not s.get("booking_code")
                            for s in board["slips"]))
        self.assertEqual(board["pool_audit"]["total_evaluated"], 0)

    def test_missing_named_sharp_source_ships_empty_never_invented(self):
        no_sharp = [
            f12_leg(i, sharp_market_odds=[], sharp_odds=None,
                    sharp_source="", sharp_record=None)
            for i in range(10)]
        board = build_report._featured12_report_safe(
            no_sharp, regen_time=NOW)
        self.assertTrue(all(s["status"] in ("EMPTY", "NAMED_EXCEPTION")
                            for s in board["slips"]))
        codes = [r["rejection_code"]
                 for r in board["rejected_audit_log"]]
        self.assertTrue(
            "SHARP_SOURCE_MISSING" in codes
            or "SHARP_RECORD_MISSING" in codes
            or "DEVIG_INVALID" in codes, codes)
        out = build_report.codes_section_html(
            [], {}, display={}, verdicts=no_sharp, regen_time=NOW)
        self.assertEqual(len(_cards(out)), 51)

    def test_hard_fences_never_delete_adopted_51_legs(self):
        adopted = [{
            "category": "three_odds", "name": "3 odds",
            "legs": [{"eventId": "e%d" % i} for i in range(3)],
            "leg_summaries": ["Leg %d" % i for i in range(3)],
            "hit_rate": 0.3, "combined_odds": 3.2,
            "empty_reason": None, "note": "",
        }]
        snapshot = copy.deepcopy(adopted)
        # Mix valid featured legs with fenced ones: negative EV,
        # thin data, banned Under. Featured may ship empty or short;
        # adopted rows keep every leg untouched.
        verdicts = _featured_legs() + [
            f12_leg(20, prob=.40, odds=1.50),
            f12_leg(21, thin_data=True),
            f12_leg(22, outcome="Under 1.5",
                    family="totals under 1.5"),
        ]
        out = build_report.codes_section_html(
            adopted, {}, display={}, verdicts=verdicts, regen_time=NOW)
        self.assertEqual(adopted, snapshot)
        self.assertEqual(len(_cards(out)), 51)
        self.assertIn("3 odds", out)
        self.assertIn("Leg 0", out)
        self.assertIn("Leg 1", out)
        self.assertIn("Leg 2", out)

    def test_hostile_featured_fields_escaped(self):
        verdicts = [
            # Test-change-reason: literal Option B single pick (prob .72, odds 1.45) 30 Dec 2026; assertions unchanged.
            f12_leg(i, odds=1.45, fixture="<script>alert(1)</script> A v B")
            for i in range(10)]
        board = build_report._featured12_report_safe(
            verdicts, regen_time=NOW)
        self.assertEqual(
            [l["fixture"] for l in board["slips"][0]["legs"]],
            ["<script>alert(1)</script> A v B"])
        out = build_report.codes_section_html(
            [], {}, display={}, verdicts=verdicts, regen_time=NOW)
        self.assertNotIn("<script>alert(1)</script>", out)
        # No code on the row, so legs do not render at all.
        self.assertNotIn("alert(1)", out)
        self.assertEqual(len(_cards(out)), 51)

    def test_unavailable_featured_fails_closed_keeps_51(self):
        html = build_report.featured12_section(
            board={"slips": [], "status": "UNAVAILABLE",
                   "error": "featured12_import_failed"})
        self.assertIn("Featured 12", html)
        out = build_report.codes_section_html(
            [], {}, display={}, verdicts=[],
            featured12_board={"slips": [], "status": "UNAVAILABLE",
                              "error": "import"})
        self.assertEqual(len(_cards(out)), 51)

    def test_build_report_main_wires_codes_section_html(self):
        with open(os.path.join(FILES, "build_report.py"),
                  encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("def codes_section_html(", src)
        self.assertIn("{codes_section_html(slips, codes, display,", src)
        call = src.index("{codes_section_html(slips, codes, display,")
        fixtures = src.index('<section id="fixtures">')
        self.assertLess(call, fixtures)
        self.assertGreater(src.index("featured12_section(board="), 0)


if __name__ == "__main__":
    unittest.main()
