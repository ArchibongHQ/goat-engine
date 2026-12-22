"""Slice 4 presentation: one full-data file, no split, DATA only.

Plan sections 6, 8 and 9 step 5 for the all-fixtures file, with the
no-split rule: the builder writes one complete file at any size,
never part files, never truncated markets. The renderer is
exhaustive and escaped, odds render once per outcome, no booking
codes or stakes enter the file, and rebuilds are byte identical.
The Mexico catalogue label is informational only, because booking
is against Nigeria and no fixture is dropped on that flag.
"""
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
import build_fixtures_file as bff  # noqa: E402
import build_report as br  # noqa: E402

DATE = "2026-12-20"
SECRET_CODE = "SECRETCODE123"
LONG_TAIL = "rationale tail marker " + ("x" * 4000) + " ENDTAIL"


def markets(n=80):
    return [{
        "name": "Mkt%d <x>" % i,
        "group": "Group <g>",
        "specifier": "1.5",
        "outcomes": [
            {"desc": "Yes%d <y>" % i, "odds": 1.80},
            {"desc": "No%d" % i, "odds": 2.10},
            {"desc": "Draw%d" % i, "odds": 3.40},
        ],
    } for i in range(n)]


def fixture(eid, ko, home="Home FC", away="Away FC"):
    return {"eventId": eid, "home": home, "away": away,
            "league": "League <L>", "ko": ko}


def event(eid, ko, home="Home FC", away="Away FC"):
    return {"eventId": eid, "home": home, "away": away,
            "league": "League <L>", "kickoff_wat": ko,
            "stats": {}, "external": {},
            "odds": {"markets": markets()}}


def write_run(run):
    fixtures = [
        fixture("e3", "2026-12-20T20:00:00+01:00"),
        fixture("e1", "2026-12-20T09:00:00+01:00",
                home="<b>Home</b>", away="Away & Co"),
        fixture("e2", "2026-12-20T15:00:00+01:00"),
    ]
    events = [event(f["eventId"], f["ko"], f["home"], f["away"])
              for f in fixtures]
    verdicts = {"verdicts": [
        {"eventId": "e1", "verdict": "SELECTION", "level": "Senior",
         "market": "Mkt0 <x>", "outcome": "Yes0 <y>", "specifier": "1.5",
         "odds": 1.80, "confidence": 60.0, "value_edge": 2.0,
         "rationale": LONG_TAIL,
         "booking_code": SECRET_CODE, "stake": 999,
         "goal_verifier": {"action": "KEEP"}},
        {"eventId": "e2", "verdict": "NO_BET", "level": "Senior",
         "market": None, "outcome": None, "odds": None,
         "confidence": None, "no_bet_reason_code": "no_data",
         "no_bet_reason": "thin data <script>alert(1)</script>"},
        {"eventId": "e3", "verdict": "SELECTION", "level": "Senior",
         "market": "Mkt1 <x>", "outcome": "No1", "specifier": "1.5",
         "odds": 2.10, "confidence": 55.0, "value_edge": 1.0,
         "rationale": "plain reason",
         "goal_verifier": {"action": "KEEP"}},
    ]}
    files = {
        "fixtures.json": fixtures,
        "events.json": events,
        "enrichment_v2.json": {},
        "verdicts.json": verdicts,
        "msport_comparison.json": {
            "e1": {"msport_1x2": {"Home": 2.0, "Draw": 3.2,
                                  "Away": 3.6},
                   "note": "note <b>bold</b>"}},
        "football_data.json": {"blocks": {"e1": {
            "covered": True, "division": "E0",
            "division_label": "Div <D>", "data_through": "2026-12-19",
            "xg": {"home_season_xg_for": 1.5,
                   "home_season_xg_against": 1.1,
                   "away_season_xg_for": 1.2,
                   "away_season_xg_against": 1.4,
                   "league_avg_home_xg": 1.45,
                   "league_avg_away_xg": 1.15},
            "teams": {"home": {"season_rates": {
                           "matches_home": 8, "matches": 16}},
                      "away": {"season_rates": {
                           "matches_away": 8, "matches": 16}}}}}},
        os.path.join("football_data", "derived.json"): {},
        "consensus_%s.json" % DATE: {},
        # Booking files sit in the run folder and must never be read.
        "codes.json": {"codes": {"3 odds": SECRET_CODE}},
        "slips.json": {"slips": [{"code": SECRET_CODE, "stake": 999}]},
    }
    for rel, data in files.items():
        path = os.path.join(run, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)


def build(run, out):
    return bff.main(["--run-dir", run, "--out", out, "--date", DATE,
                     "--split-mb", "0.000001",
                     "--generated-at", "2026-12-20 06:00 WAT"])


class NoSplitFullDataTest(unittest.TestCase):
    def test_one_full_file_even_over_old_split_threshold(self):
        with tempfile.TemporaryDirectory() as run:
            write_run(run)
            out = os.path.join(run, "all_fixtures_%s.html" % DATE)
            self.assertEqual(build(run, out), 0)
            self.assertTrue(os.path.isfile(out))
            self.assertFalse(os.path.exists(
                os.path.join(run, "all_fixtures_%s_part1.html" % DATE)))
            self.assertFalse(os.path.exists(
                os.path.join(run, "all_fixtures_%s_part2.html" % DATE)))
            with open(out, encoding="utf-8") as f:
                html = f.read()
            for eid in ("e1", "e2", "e3"):
                self.assertEqual(html.count("id='%s'" % eid), 1, eid)
            # Full data: every market of every fixture, no truncation.
            self.assertEqual(html.count("Mkt79 &lt;x&gt;"), 3)
            self.assertIn("ENDTAIL", html)
            with open(os.path.join(
                    run, "all_fixtures_%s.manifest.json" % DATE),
                    encoding="utf-8") as f:
                manifest = json.load(f)
            self.assertEqual(list(manifest["outputs"]),
                             ["all_fixtures_%s.html" % DATE])

    def test_deterministic_and_data_only_no_codes_no_stakes(self):
        with tempfile.TemporaryDirectory() as run:
            write_run(run)
            out1 = os.path.join(run, "one.html")
            out2 = os.path.join(run, "two.html")
            self.assertEqual(build(run, out1), 0)
            self.assertEqual(build(run, out2), 0)
            with open(out1, "rb") as f:
                html1 = f.read()
            with open(out2, "rb") as f:
                html2 = f.read()
            self.assertEqual(html1, html2)
            text = html1.decode("utf-8")
            self.assertNotIn(SECRET_CODE, text)
            self.assertNotIn("slip code", text.lower())
            self.assertIsNone(re.search(r"\bstake\b", text, re.I))
            rels = [rel for rel, _ in bff.required_inputs(run, DATE)]
            self.assertNotIn("codes.json", rels)
            self.assertNotIn("slips.json", rels)


class RendererTest(unittest.TestCase):
    def block(self):
        fx = fixture("e1", "2026-12-20T09:00:00+01:00",
                     home="<b>Home</b>", away="Away & Co")
        ev = event("e1", fx["ko"], fx["home"], fx["away"])
        verdict = {"eventId": "e1", "verdict": "SELECTION",
                   "level": "Senior", "market": "Mkt0 <x>",
                   "outcome": "Yes0 <y>", "specifier": "1.5",
                   "odds": 1.80, "confidence": 60.0, "value_edge": 2.0,
                   "rationale": LONG_TAIL,
                   "goal_verifier": {"action": "KEEP"}}
        fd = {"covered": True, "division": "E0",
              "division_label": "Div <D>", "data_through": "2026-12-19",
              "xg": {"home_season_xg_for": 1.5,
                     "home_season_xg_against": 1.1,
                     "away_season_xg_for": 1.2,
                     "away_season_xg_against": 1.4,
                     "league_avg_home_xg": 1.45,
                     "league_avg_away_xg": 1.15},
              "teams": {"home": {"season_rates": {
                             "matches_home": 8, "matches": 16}},
                        "away": {"season_rates": {
                             "matches_away": 8, "matches": 16}}}}
        out, n_markets, n_outcomes = bff.fixture_block(
            br, 1, fx, ev, verdict, None,
            {"msport_1x2": {"Home": 2.0, "Draw": 3.2, "Away": 3.6}},
            fd, {}, None, 0)
        return out, n_markets, n_outcomes

    def test_exhaustive_escaped_no_truncation(self):
        out, n_markets, n_outcomes = self.block()
        self.assertEqual((n_markets, n_outcomes), (80, 240))
        for i in range(80):
            self.assertIn("Mkt%d &lt;x&gt;" % i, out)
            self.assertIn("Yes%d &lt;y&gt;" % i, out)
        # Test-change-reason: the full-data block labels its field
        # rows with a bold field name, so a bold Home label is
        # legitimate markup. The team name itself must still be
        # escaped everywhere it is printed as a value.
        self.assertIn("<summary><b>Home</b>", out)
        self.assertNotIn("1. <b>Home</b> v", out)
        self.assertIn("&lt;b&gt;Home&lt;/b&gt;", out)
        self.assertNotIn("Div <D>", out)
        self.assertIn("ENDTAIL", out)

    def test_odds_render_once_per_outcome(self):
        out, _, _ = self.block()
        markets_section = out.split("(d) All markets", 1)[1]
        for i in range(80):
            self.assertEqual(
                markets_section.count("Yes%d &lt;y&gt; @ " % i), 1, i)
            self.assertEqual(
                markets_section.count("No%d @ " % i), 1, i)
        odds_section = out.split("(b) Odds comparison", 1)[1] \
            .split("(c) xG", 1)[0]
        for label in ("Home @ ", "Draw @ ", "Away @ "):
            self.assertEqual(odds_section.count(label), 1, label)


class MexicoLabelTest(unittest.TestCase):
    def test_mexico_label_is_informational_only(self):
        path = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "acquire.py")
        with open(path, encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("Bookable on Bookie Mexico:", src)
        self.assertIn("informational only", src.lower())
        self.assertIn("booking is against Nigeria", src)
        self.assertIn("no fixture dropped", src)


if __name__ == "__main__":
    unittest.main()
