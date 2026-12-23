"""Booking regen time supplied as text, 23 December 2026.

The booking command line passes the regen time through as a
string. Fixture coverage completion added a timedelta to that
raw string, so the four regen wiring tests in the booking
driver failed with a type error, and the same failure sat on
the main booking path whenever the regen time was given as
text and the coverage fallback reached a dated verdict.

These tests drive the real coverage completion path with the
command line shape. Forty selected fixtures with an empty
Lottery ticket reach the booking safety fallback, which is
where the buffer arithmetic lives. Thirty nine fixtures kick
off in the evening and one kicks off thirteen minutes after
the regen time, inside the thirty minute buffer, so a correct
parse covers thirty nine and names the last one uncovered.
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slip_builder  # noqa: E402

WAT = timezone(timedelta(hours=1), "WAT")


def _verdict(event_id, kickoff_wat):
    return {
        "eventId": str(event_id), "verdict": "SELECTION",
        "level": "Senior", "market": "Over/Under",
        "outcome": "Over 1.5", "odds": 1.5,
        "confidence": 60.0, "implied_prob": 55.0,
        "kickoff_wat": kickoff_wat,
        "home": "Home", "away": "Away", "league": "League",
    }


def _run_coverage(regen_time):
    verdicts = [
        _verdict(i, "2026-12-02 20:00:00+01:00") for i in range(39)
    ] + [_verdict(99, "2026-12-02 09:00:00+01:00")]
    built = {"lottery_ticket": {"legs": [], "notes": []}}
    slip_builder._complete_fixture_coverage(
        built, verdicts, [], [], slip_builder.load_config(),
        regen_time=regen_time)
    return built["lottery_ticket"]


class BookingRegenTimeTest(unittest.TestCase):
    def test_string_with_offset_from_command_line(self):
        lottery = _run_coverage("2026-12-02 08:47:00+01:00")
        covered = {leg["eventId"] for leg in lottery["legs"]}
        self.assertEqual(len(covered), 39)
        self.assertNotIn("99", covered)
        uncovered = lottery["fixture_coverage"]["uncovered"]
        self.assertEqual([row["eventId"] for row in uncovered],
                         ["99"])

    def test_naive_string_reads_as_nigerian_time(self):
        # A regen time written without an offset is Nigerian
        # time, matching the slip contract parser. It must
        # give the same coverage as the offset form above,
        # not crash comparing a naive time with an aware
        # kickoff and not shift by an hour.
        lottery = _run_coverage("2026-12-02 08:47:00")
        covered = {leg["eventId"] for leg in lottery["legs"]}
        self.assertEqual(len(covered), 39)
        self.assertNotIn("99", covered)

    def test_datetime_object_unchanged(self):
        regen = datetime(2026, 12, 2, 8, 47, tzinfo=WAT)
        lottery = _run_coverage(regen)
        covered = {leg["eventId"] for leg in lottery["legs"]}
        self.assertEqual(len(covered), 39)
        self.assertNotIn("99", covered)
        self.assertIs(slip_builder._parse_time(regen), regen)

    def test_none_disables_the_buffer(self):
        lottery = _run_coverage(None)
        covered = {leg["eventId"] for leg in lottery["legs"]}
        self.assertEqual(len(covered), 40)

    def test_invalid_string_fails_closed_with_named_error(self):
        with self.assertRaisesRegex(ValueError,
                                    "invalid regen_time"):
            _run_coverage("not a time")


if __name__ == "__main__":
    unittest.main()
