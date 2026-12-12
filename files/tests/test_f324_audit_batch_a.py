"""F-324 audit Batch A: kickoff re-check, Tier1 NO_BET, best-line
floor, written exclusion per selection. Research: TOCTOU re-validate
at point of use; closing price is last pre-kickoff price."""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import book_main_slips as bms
import book_slips_api as bsa
import slip_builder as sb
import slip_eligibility as se


def test_buffer_30_and_mint_recheck():
    assert bsa.KICKOFF_BUFFER_MIN == 30
    assert bms.KICKOFF_BUFFER_MIN == 30
    assert sb._TIER1_BOOKING_BUFFER_MIN == 30
    now = datetime(2026, 12, 11, 19, 15, 26, tzinfo=timezone.utc)
    # 11 Dec case: kickoff 20:15 WAT = 19:15 UTC, booked +26s
    leg = {"kickoff_wat": "2026-12-11 20:15:00+01:00"}
    assert bsa.kickoff_recheck(leg, now=now) == (False, "kickoff_too_close")
    soon = {"kickoff_wat": (now + timedelta(minutes=29)).isoformat()}
    assert bsa.kickoff_recheck(soon, now=now)[0] is False
    ok = {"kickoff_wat": (now + timedelta(minutes=31)).isoformat()}
    assert bsa.kickoff_recheck(ok, now=now)[0] is True
    assert bsa.kickoff_recheck({}, now=now)[0] is True  # bind checked live
    assert bms.kickoff_recheck({"_kickoff_wat": ok["kickoff_wat"]},
                               now=now) is True


def _line(conf):
    return {"market": "1X2", "outcome": "Away", "specifier": "",
            "market_id": "1", "odds": 2.5, "value_edge": 5.0,
            "confidence": conf, "raw_prob": 45.0,
            "combined_score": 50.0}


def test_best_line_confidence_floor():
    # C-plus (F-350/F-351): family best lines are never fenced by
    # confidence; low confidence is a ranking-penalty label. The
    # Tier-1 totals pool keeps its own 40 floor (_best_line_of).
    assert sb._valid_best_line(_line(33.4)) is not None   # Crotone
    assert sb._valid_best_line(_line(19.8)) is not None   # Club Aurora
    assert sb._valid_best_line(_line(None)) is not None
    assert sb._valid_best_line(_line(40.0)) is not None
    v = {"evaluated_families": {"totals": {"best_line": _line(26.0)}}}
    line, why = sb._best_line_of(v)
    assert line is None and "floor" in why


def test_tier1_excludes_no_bet():
    verdicts = [
        {"eventId": "sr:match:1", "verdict": "NO_BET",
         "home": "Academico", "away": "Arouca",
         "no_bet_reason": "No bet (story_value_conflict): x"},
        {"eventId": "sr:match:2", "verdict": "NO_BET",
         "home": "A", "away": "B",
         "no_bet_reason": "No bet (longshot_watch): x"},
    ]
    rated, ranked, reasons, notes, by_id = sb._tier1_rate_board(
        verdicts, [], {}, None, None, {})
    assert rated == [] and ranked == []
    assert reasons == {"no_bet_verdict": 1, "longshot_watch": 1}


def test_selection_exclusions_written():
    cfg = sb.load_config()
    verdicts = [
        {"eventId": "sr:match:1", "verdict": "SELECTION",
         "home": "H", "away": "A", "market": "1X2", "outcome": "Home",
         "confidence": 60.0, "value_edge": 5.0},
        {"eventId": "sr:match:2", "verdict": "NO_BET",
         "home": "H2", "away": "A2"},
    ]
    out = se.selection_exclusions({}, verdicts, cfg)
    assert len(out) == 1
    assert out[0]["eventId"] == "sr:match:1"
    assert out[0]["exclusion_reason"]
    lines = se.format_eligibility_report(
        {"selection_exclusions": out})
    assert any("Selection excluded" in l for l in lines)


import unittest


class TestF324(unittest.TestCase):
    def test_all(self):
        test_buffer_30_and_mint_recheck()
        test_best_line_confidence_floor()
        test_tier1_excludes_no_bet()
        test_selection_exclusions_written()


if __name__ == "__main__":
    unittest.main()
