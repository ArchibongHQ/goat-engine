"""A1/D1-D3: all-fixtures sections must equal verdicts; NO_BET first-class."""
import html
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build_fixtures_file as bff  # noqa: E402
import verify_fixtures_file as vff  # noqa: E402
from no_bet_codes import NO_BET_CODES  # noqa: E402


class StubBR:
    CSS = ""
    esc = staticmethod(html.escape)
    fmt_odds = staticmethod(lambda v: "-" if v is None else str(v))
    fmt_edge = staticmethod(lambda v: "-" if v is None else str(v))
    time_block = staticmethod(lambda h: ("", "Early" if h < 6 else ""))
    render_two_picks = staticmethod(lambda v: "<p>TWO_PICKS</p>")


def fx(eid, home="A U21", away="B U21"):
    return {"eventId": eid, "home": home, "away": away,
            "league": "U21 League", "ko": "2026-12-18 20:00:00+01:00"}


def block(verdict, fixture=None):
    fixture = fixture or fx(verdict["eventId"])
    out, _, _ = bff.fixture_block(StubBR, 1, fixture, None, verdict,
                                  None, None, None, None, None, 0)
    return out


NO_BET = {"eventId": "sr:match:1", "verdict": "NO_BET", "level": "U21",
          "market": None, "outcome": None, "odds": None, "confidence": None,
          "no_bet_reason_code": "nonsenior_thin",
          "no_bet_reason": "development fixture with thin data",
          "goal_verifier": {"action": "KEEP"},
          "rationale": "old pick text"}
KICKED = dict(NO_BET, eventId="sr:match:2", level="Women's",
              no_bet_reason_code="kicked_off",
              no_bet_reason="kickoff had passed when gates ran")
PICK = {"eventId": "sr:match:3", "verdict": "SELECTION", "level": "Senior",
        "market": "1X2", "outcome": "Home", "odds": 1.8, "confidence": 60.0,
        "value_edge": 2.0, "goal_verifier": {"action": "KEEP"}}


class BuilderTests(unittest.TestCase):
    def test_no_bet_is_first_class_with_specific_code(self):
        out = block(NO_BET)
        self.assertIn("No bet", out)
        self.assertIn("nonsenior_thin", out)
        self.assertIn("development fixture with thin data", out)
        self.assertNotIn("Selection: ?", out)
        self.assertNotIn("badge pick'>Selection", out)
        self.assertNotIn("Engine self-check: KEEP", out)
        self.assertNotIn("TWO_PICKS", out)

    def test_kicked_off_badge_shows_code(self):
        out = block(KICKED, fx("sr:match:2", "Sporting FC", "LD Alajuelense"))
        self.assertIn("kicked_off", out)
        self.assertIn("No bet", out)
        self.assertNotIn("Selection: ?", out)

    def test_selection_still_renders(self):
        out = block(PICK, fx("sr:match:3", "Home FC", "Away FC"))
        self.assertIn("Selection: 1X2 Home", out)
        self.assertIn("badge pick'>Selection", out)

    def test_unknown_no_bet_code_is_not_invented(self):
        bad = dict(NO_BET, no_bet_reason_code="made_up_code")
        self.assertNotIn("made_up_code", NO_BET_CODES)
        out = block(bad)
        self.assertIn("No bet", out)
        self.assertNotIn("Selection: ?", out)

    def test_fixture_list_comes_from_verdicts_only(self):
        fixtures = [fx("sr:match:1"), fx("sr:match:3"), fx("sr:match:99")]
        verdicts = {"sr:match:1": NO_BET, "sr:match:3": PICK}
        kept, dropped = bff.verdict_fixtures(fixtures, verdicts)
        self.assertEqual([f["eventId"] for f in kept],
                         ["sr:match:1", "sr:match:3"])
        self.assertEqual(dropped, ["sr:match:99"])

    def test_verdict_without_fixture_row_is_synthesised(self):
        kept, dropped = bff.verdict_fixtures(
            [], {"sr:match:3": dict(PICK, home="H", away="A",
                                    league="L",
                                    kickoff_wat="2026-12-18 20:00:00+01:00")})
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["home"], "H")
        self.assertEqual(dropped, [])


class VerifierTests(unittest.TestCase):
    def test_mismatch_extra_section_fails(self):
        blocks = [("sr:match:1", block(NO_BET)),
                  ("sr:match:99", "<section>extra</section>")]
        problems = vff.verdict_mismatches(blocks, [NO_BET])
        self.assertTrue(problems)

    def test_mismatch_no_bet_rendered_as_selection_fails(self):
        bad = ("<span class='badge pick'>Selection</span>"
               "<p>Selection: ? @ - confidence ?%</p>"
               "<div>Engine self-check: KEEP</div>")
        problems = vff.verdict_mismatches([("sr:match:1", bad)], [NO_BET])
        self.assertTrue(problems)

    def test_matching_sections_pass(self):
        blocks = [("sr:match:1", block(NO_BET)),
                  ("sr:match:3", block(PICK, fx("sr:match:3")))]
        self.assertEqual(vff.verdict_mismatches(blocks, [NO_BET, PICK]), [])


if __name__ == "__main__":
    unittest.main()
