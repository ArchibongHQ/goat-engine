"""23 Dec 2026: legs inside the buffer withheld the fresh board.

Selection must exclude them at rebuild time, before booking, so the
release gate is a backstop and never the first place they are caught.
The buffer is thirty minutes, matching the delivered board booker:
a ten minute rebuild shipped legs the booker dropped at bind.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slip_builder  # noqa: E402
import slip_eligibility  # noqa: E402

REGEN = "2026-12-23T12:04:00+01:00"


def leg(event_id, kickoff):
    return {"eventId": event_id, "kickoff_wat": kickoff,
            "verdict": "SELECTION"}


class CutoffBufferTest(unittest.TestCase):
    def test_split_excludes_inside_buffer_and_boundary(self):
        items = [
            leg("past", "2026-12-23 12:00:00+01:00"),
            leg("inside", "2026-12-23 12:24:00+01:00"),
            leg("boundary", "2026-12-23 12:34:00+01:00"),
            leg("outside", "2026-12-23 12:34:01+01:00"),
        ]
        included, excluded = slip_builder.split_by_kickoff(items, REGEN)
        self.assertEqual([x["eventId"] for x in included], ["outside"])
        self.assertEqual([x["eventId"] for x in excluded],
                         ["past", "inside", "boundary"])

    def test_eligible_legs_names_buffer_reason(self):
        cfg = slip_builder.load_config()
        verdicts = [
            leg("inside", "2026-12-23 12:24:00+01:00"),
            leg("past", "2026-12-23 12:00:00+01:00"),
        ]
        eligible, ineligible = slip_builder.eligible_legs(
            verdicts, cfg, regen_time=REGEN)
        self.assertEqual(eligible, [])
        self.assertEqual(
            {v["eventId"]: reason for v, reason in ineligible},
            {"inside": "kickoff_inside_buffer", "past": "kicked_off"})

    def test_eligibility_v2_same_buffer(self):
        cfg = slip_builder.load_config()
        verdicts = [leg("inside", "2026-12-23 12:24:00+01:00")]
        eligible, ineligible = slip_eligibility.eligible_legs_v2(
            verdicts, cfg, regen_time=REGEN)
        self.assertEqual(eligible, [])
        self.assertEqual(ineligible[0][1], "kickoff_inside_buffer")


if __name__ == "__main__":
    unittest.main()
