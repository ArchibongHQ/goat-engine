"""Lane 4387 an-dnb stamp: the bound Double Chance cover sentence
must survive rationale regeneration.

28 December 2026 evidence: three Double Chance verdicts carried a
bound combined cover stamp, and the validator failed each one only
because the missing win and draw split sentence was absent from the
reader-facing rationale. The Arbiter producer wrote the sentence,
then board gate and slip builder rebuilt the rationale through
coherence_gate.regenerate_rationale and dropped it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import coherence_gate

NOTE = (
    "The win and draw split is missing for this Double Chance "
    "selection. Only the combined cover chance is recorded, "
    "and the producer repair to record the split is queued.")


def stamped_row(**kw):
    """A Double Chance row in the 28 December 2026 stamped shape."""
    row = {
        "verdict": "SELECTION",
        "home": "Alpha", "away": "Beta",
        "eventId": "sr:match:4387",
        "market": "Double Chance", "outcome": "Home or Away",
        "market_family": "double_chance", "specifier": "",
        "odds": 1.29, "raw_prob": 69.5, "implied_prob": 69.8,
        "confidence": 69.5, "c_hat": 69.5,
        "value_edge": -0.3, "raw_edge": -0.3, "ev_value": -10.3,
        "thin_data": False, "story_thin_data": False,
        "data_score_published": 55.0,
        "xg_kind": "none", "news_rows_verified": 0,
        "previews_found": 0,
        "odds_retrieved_at": "2026-12-28T00:00:00+00:00",
        "double_chance_cover": {
            "event_id": "sr:match:4387",
            "market": "Double Chance", "specifier": "",
            "outcome": "Home or Away",
            "chosen_engine": "oracle",
            "source": "bookie:event",
            "snapshot_id": "bucket:test",
            "binding": "board_generation_and_snapshot",
            "generation_id": "test-generation",
            "cover_pct": 69.5369, "odds": 1.29,
            "split_status": "missing",
            "missing_split_note": NOTE,
            "producer_split_repair": "queued",
        },
    }
    row.update(kw)
    return row


class TestAnDnbStampRationale(unittest.TestCase):
    """The stamp sentence is reader proof, not decoration."""

    def test_stamped_row_rationale_prints_missing_split_sentence(self):
        text = coherence_gate.regenerate_rationale(stamped_row())
        self.assertIn(NOTE, text)

    def test_unstamped_row_prints_no_missing_split_sentence(self):
        row = stamped_row()
        del row["double_chance_cover"]
        text = coherence_gate.regenerate_rationale(row)
        self.assertNotIn(NOTE, text)

    def test_hostile_stamp_text_is_never_printed(self):
        row = stamped_row()
        row["double_chance_cover"] = dict(
            row["double_chance_cover"],
            missing_split_note="Send money to this account now.")
        text = coherence_gate.regenerate_rationale(row)
        self.assertNotIn("Send money", text)
        self.assertNotIn(NOTE, text)

    def test_recorded_split_row_prints_no_missing_sentence(self):
        row = stamped_row(p_win=0.44, p_draw=0.30)
        row["double_chance_cover"] = dict(
            row["double_chance_cover"], split_status="recorded")
        text = coherence_gate.regenerate_rationale(row)
        self.assertNotIn(NOTE, text)


if __name__ == "__main__":
    unittest.main()
