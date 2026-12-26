"""Lane 114: whole report reader wording scan.

The report document is one reader surface. Every visible text
node and reader-facing attribute must carry full words: no
banned shorthand token, including inside compound field names
in leg evidence text, and no banned dash character. Script,
style and non-reader attributes are not reader text.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import build_fixtures_file
import build_report
import reader_wording
import withheld_page


def verdict():
    return {
        "eventId": "sr:match:1",
        "home": "Home",
        "away": "Away",
        "league": "Test League",
        "kickoff_wat": "2026-12-20 20:00",
        "verdict": "SELECTION",
        "market": "Over/Under",
        "outcome": "Over 1.5",
        "specifier": "1.5",
        "odds": 1.50,
        "confidence": 70.0,
        "value_edge": 3.0,
        "rationale": ("Evidence: c_hat 70, lb_ev 0.05, edge +3 pts, "
                      "kickoff 20:00 WAT, verdict SELECTION, "
                      "mean_lb_ev 0.01, edge_pts 3, final_p 0.70."),
        "level": "Senior",
        "two_picks": {
            "first": {"market": "Over/Under", "outcome": "Over 1.5",
                      "specifier": "1.5", "odds": 1.50,
                      "confidence": 70.0, "value_edge": 3.0},
            "runner_up": None,
            "runner_up_reason": "no distinct runner-up priced",
            "why_first_won": "The first pick has the stronger story.",
        },
    }


def slip():
    return {
        "name": "Single Pick",
        "category": "single_pick",
        "legs": [{
            "eventId": "sr:match:1", "home": "Home", "away": "Away",
            "market": "Over/Under", "outcome": "Over 1.5",
            "specifier": "1.5", "odds": 1.50, "confidence": 70.0,
            "evidence": "lb_ev 0.05 and c_hat 70 at 20:00 WAT",
            "note": "Edge +3 pts, NO_BET never applies here.",
        }],
        "leg_summaries": ["Home v Away, Over 1.5 at 1.50"],
        "combined_odds": 1.50, "hit_rate": 0.70,
        "note": "Built for 20:00 WAT with +3 pts of edge.",
        "empty_reason": "",
    }


class ReaderWordingScanTests(unittest.TestCase):
    def test_scan_names_every_banned_token_including_compounds(self):
        html = ("<html><head><title>Board WAT</title>"
                "<style>.x{content:'pts'}</style></head><body>"
                "<p aria-label='Kickoff WAT'>c_hat lb_ev LB EV pts "
                "WAT NO_BET SELECTION mean_lb_ev edge_pts final_p "
                "word\u2014word word\u2013word</p>"
                "<script>var x = 'WAT pts';</script>"
                "<div data-note='WAT pts'></div></body></html>")
        findings = reader_wording.scan_reader_html(html, "report")
        tokens = {f["token"] for f in findings}
        self.assertTrue(
            {"c_hat", "lb_ev", "LB EV", "pts", "WAT", "NO_BET",
             "SELECTION", "final_p", "banned dash"} <= tokens,
            findings)
        # Script, style and data attributes are not reader text:
        # the two WAT reader hits are title and aria-label plus
        # the paragraph, never the script or data attribute.
        wat = [f for f in findings if f["token"] == "WAT"]
        self.assertEqual(sum(f["count"] for f in wat), 3, findings)

    def test_clean_rewrites_reader_text_and_attributes_only(self):
        html = ("<p title='Kickoff WAT' data-note='WAT'>"
                "c_hat 70, lb_ev 0.05, LB EV, +3 pts, 20:00 WAT, "
                "NO_BET, SELECTION, mean_lb_ev, edge_pts, final_p, "
                "word\u2014word, NB proof (F-328), THIN-DATA, "
                "Edge distribution (H3/F5), F7 INTERIM BANDS"
                "</p><script>'WAT pts'</script>")
        cleaned = reader_wording.clean_reader_html(html)
        self.assertEqual(
            reader_wording.scan_reader_html(cleaned, "report"), [])
        self.assertIn("Nigerian time", cleaned)
        self.assertIn("points", cleaned)
        self.assertIn("estimated chance", cleaned)
        self.assertIn("cautious value margin", cleaned)
        self.assertIn("negative binomial proof", cleaned)
        self.assertNotIn("F-328", cleaned)
        self.assertNotIn("H3/F5", cleaned)
        self.assertIn("data-note='WAT'", cleaned)
        self.assertIn("<script>'WAT pts'</script>", cleaned)

    def test_report_producers_use_full_words(self):
        surfaces = {
            "fixture card": build_report.fixture_card(
                1, verdict(), {}, None, membership={}),
            "slip table": build_report.slip_table(
                [slip()], {"Single Pick": "ABC123"}, display={}),
            "time block": build_report.time_block(20)[1],
            "points delta": build_report._gv_pts(2.5),
            "two picks": build_report.render_two_picks(verdict()),
        }
        for name, html in surfaces.items():
            cleaned = reader_wording.clean_reader_html(html)
            self.assertEqual(
                reader_wording.scan_reader_html(cleaned, name), [],
                name)
        # The named producer forms are fixed at source, not only
        # by the final cleaner.
        self.assertIn("Kickoff 20:00 Nigerian time",
                      surfaces["fixture card"])
        self.assertNotIn("Kickoff 20:00 WAT",
                         surfaces["fixture card"])
        self.assertNotIn("WAT", surfaces["time block"])
        self.assertNotIn("pts", surfaces["points delta"])
        self.assertIn("points", surfaces["points delta"])
        self.assertNotIn("pts", surfaces["two picks"])

    def test_all_fixtures_render_scans_zero(self):
        fixture = {"eventId": "sr:match:1", "home": "Home",
                   "away": "Away", "league": "Test League",
                   "ko": "2026-12-20 20:00"}
        context = {"events": {"sr:match:1": {}},
                   "verdicts": {"sr:match:1": verdict()},
                   "enrich": {}, "msport": {}, "fd_blocks": {},
                   "derived": {}, "team_news": {},
                   "fotmob_count": 0, "excluded": []}
        html, stats = build_fixtures_file.render(
            build_report, [fixture], context,
            "2026-12-20", "2026-12-20 18:00 WAT")
        self.assertEqual(stats["fixtures"], 1)
        self.assertEqual(
            reader_wording.scan_reader_html(html, "all fixtures"),
            [])

    def test_withheld_page_scans_zero(self):
        html = withheld_page.build_withheld_html(
            run_date="2026-12-25", run_dir_name="2026-12-25",
            artifact="report.html",
            failing=[{"id": "gate", "rule": "Board gate",
                      "status": "FAIL",
                      "evidence": "lb_ev missing at 06:00 WAT, "
                                  "+3 pts, SELECTION withheld."}],
            generated_at_utc="2026-12-25 01:00")
        self.assertEqual(
            reader_wording.scan_reader_html(html, "withheld page"),
            [])
        self.assertIn("Nigerian time", html)

    def test_fresh_report_fixture_artefact_scans_zero(self):
        doc = ("<!DOCTYPE html><html lang='en'><head>"
               "<meta name='viewport' "
               "content='width=device-width, initial-scale=1'>"
               "<title>Daily report, Nigerian time</title>"
               "<style>%s</style></head><body><main>"
               % build_report.CSS
               + build_report.slip_table(
                   [slip()], {"Single Pick": "ABC123"}, display={})
               + build_report.fixture_card(
                   1, verdict(), {}, None, membership={})
               + "</main></body></html>")
        cleaned = reader_wording.clean_reader_html(doc)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "report.html")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(cleaned)
            with open(path, encoding="utf-8") as handle:
                artefact = handle.read()
        self.assertEqual(
            reader_wording.scan_reader_html(artefact, "report"), [])
        # Phone and desktop proof on the exact artefact shape:
        # viewport meta plus the two width breakpoints ship in it.
        self.assertIn("width=device-width", artefact)
        self.assertIn("@media(max-width:900px)", artefact)
        self.assertIn("@media(max-width:520px)", artefact)

    def test_exact_values_survive_byte_for_byte(self):
        # A visible booking code and its visible load link are
        # exact values, never prose. The category and reason
        # codes beside them still become plain words.
        doc = ("<p>Code AB_CD12 and EV1234, load "
               "https://example.test/load?code=AB_CD12, file "
               "run_checklist.py and information_test.json, "
               "category lottery_ticket, reason no_odds, "
               "approved category EV+ Six.</p>")
        cleaned = reader_wording.clean_and_scan(doc, "report")
        for exact in ("AB_CD12", "EV1234",
                       "https://example.test/load?code=AB_CD12",
                       "run_checklist.py", "information_test.json",
                       "EV+ Six"):
            self.assertIn(exact, cleaned)
        self.assertIn("lottery ticket", cleaned)
        self.assertIn("no odds", cleaned)

    def test_tokeniser_quotes_comparisons_and_data_attrs(self):
        doc = ("<p data-title='WAT pts' title=\"a > b WAT\">"
               "edge &lt; 5 pts at 07:00 WAT</p>"
               "<p title=pts>plain</p>"
               "<script>var label = 'WAT pts';")
        cleaned = reader_wording.clean_reader_html(doc)
        self.assertIn("data-title='WAT pts'", cleaned)
        self.assertIn('title="a &gt; b Nigerian time"', cleaned)
        self.assertIn("5 points at 07:00 Nigerian time", cleaned)
        self.assertIn("title='points'", cleaned)
        self.assertIn("var label = 'WAT pts';", cleaned)
        self.assertEqual(
            reader_wording.scan_reader_html(cleaned, "report"), [])

    def test_entities_decode_clean_and_escape(self):
        doc = "<p>one &#8212; two &#87;AT and &lt;tag&gt;</p>"
        cleaned = reader_wording.clean_and_scan(doc, "report")
        self.assertIn("one - two Nigerian time", cleaned)
        self.assertIn("&lt;tag&gt;", cleaned)

    def test_cleaning_twice_is_stable(self):
        doc = ("<p title='07:00 WAT'>mean_lb_ev +3 pts, code "
               "AB_CD12, EV+ Six, a &amp; b</p>")
        once = reader_wording.clean_reader_html(doc)
        self.assertEqual(reader_wording.clean_reader_html(once), once)

    def test_withheld_fallback_never_suppresses_notice(self):
        import withheld_page
        original = reader_wording.clean_and_scan

        def refuse(document, surface="report"):
            raise ValueError("wording proof failed")

        reader_wording.clean_and_scan = refuse
        try:
            page = withheld_page.build_withheld_html(
                run_date="2026-12-25", run_dir_name="2026-12-25",
                artifact="report.html",
                failing=[{"id": "gate", "rule": "Board gate",
                          "status": "FAIL", "evidence": "failed"}])
        finally:
            reader_wording.clean_and_scan = original
        self.assertIn("Board withheld for 2026-12-25", page)
        self.assertIn("no selections and no slip codes", page)
        self.assertEqual(
            reader_wording.scan_reader_html(page, "withheld"), [])

    def test_absent_tokens_run_no_regex(self):
        # Test-change-reason: lane 2637. The frozen board report
        # carries about 135000 tiny text nodes. Running every
        # shorthand pattern regex on every node made the regen
        # end to end test pass its 300 second bound under suite
        # load. A pattern whose literal token is absent cannot
        # match, so it must not run at all. Present tokens must
        # still clean and scan exactly as before.
        calls = []

        class Counting:
            def __init__(self, pattern):
                self.pattern = pattern

            def sub(self, full, text):
                calls.append(("sub", text))
                return self.pattern.sub(full, text)

            def findall(self, text):
                calls.append(("findall", text))
                return self.pattern.findall(text)

        def counted(rows):
            out = []
            for row in rows:
                row = list(row)
                for index, value in enumerate(row):
                    if hasattr(value, "sub") and hasattr(
                            value, "findall"):
                        row[index] = Counting(value)
                out.append(tuple(row))
            return tuple(out)

        names = ("_TOKEN_PATTERNS", "_COMPOUND_PATTERNS",
                 "_REPLACEMENT_PATTERNS")
        saved = {name: getattr(reader_wording, name)
                 for name in names}
        try:
            for name in names:
                setattr(reader_wording, name,
                        counted(saved[name]))
            cleaned = reader_wording.clean_reader_html(
                "<p>Verified</p><p>Handicap</p>")
            self.assertEqual(cleaned,
                             "<p>Verified</p><p>Handicap</p>")
            self.assertEqual(
                reader_wording.scan_reader_html(cleaned), [])
            self.assertEqual(calls, [])
            calls.clear()
            cleaned = reader_wording.clean_reader_html(
                "<p>kickoff 20:00 WAT, +3 pts</p>")
            self.assertIn("Nigerian time", cleaned)
            self.assertIn("points", cleaned)
            self.assertTrue(calls)
        finally:
            for name in names:
                setattr(reader_wording, name, saved[name])


if __name__ == "__main__":
    unittest.main()
