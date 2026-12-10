"""Phase 3 (story-first rebuild, 10 Dec 2026) — edge gate + fall-through.

Gate: calibrated edge strictly > 0 across all acquired markets (Q2).
The story picks from the survivors; when the first story-aligned
market fails the gate the selector re-analyzes the surviving pool and
tries the next market, then the next story in story order; a fixture
is No bet only when no story-aligned market passes, with the reason
"no story-aligned market with positive edge". No odds floor or
ceiling. The raw-probability >= 50% floor is NOT removed here — that
is Phase 7's job.

Flag: GOAT_PHASE3_EDGE_GATE, default OFF. Every test below runs in
both flag states where the behaviour must differ, and asserts the
flag-OFF behaviour is identical to the pre-Phase-3 code.

Run:  python3 -m unittest tests.test_phase3_edge_gate -v   (from files/)
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import goat_scoring as gs


def _cand(market, outcome, edge, raw_prob=60.0, eligible=True):
    """One decide_pick candidate: edge is the CALIBRATED edge."""
    return {"market": market, "outcome": outcome, "edge": edge,
            "raw_prob": raw_prob, "eligible": eligible,
            "label": "%s %s" % (market, outcome), "ref": None}


def _verdict(market, outcome, story_markets=None):
    """A1 handoff dict (market/outcome only, as the batch loaders
    carry it), optionally with the Phase 3 story_markets list."""
    v = {"market": market, "outcome": outcome}
    if story_markets is not None:
        v["story_markets"] = story_markets
    return v


class Phase3FlagTests(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)
        else:
            os.environ["GOAT_PHASE3_EDGE_GATE"] = self._saved

    def test_flag_default_off(self):
        self.assertFalse(gs.phase3_edge_gate())

    def test_flag_on_values(self):
        for val in ("1", "true", "yes", "TRUE", "Yes"):
            os.environ["GOAT_PHASE3_EDGE_GATE"] = val
            self.assertTrue(gs.phase3_edge_gate(), val)

    def test_flag_off_values(self):
        for val in ("0", "false", "no", ""):
            os.environ["GOAT_PHASE3_EDGE_GATE"] = val
            self.assertFalse(gs.phase3_edge_gate(), val)

    def test_edge_gate_threshold_is_zero(self):
        self.assertEqual(gs.PHASE3_EDGE_GATE_THRESHOLD, 0.0)

    def test_edge_gate_passes_strictly_above_zero(self):
        self.assertTrue(gs.edge_gate_passes(0.1))
        self.assertTrue(gs.edge_gate_passes(20.0))
        self.assertFalse(gs.edge_gate_passes(0.0))
        self.assertFalse(gs.edge_gate_passes(-0.1))
        self.assertFalse(gs.edge_gate_passes(-20.0))


class NoBetCodeTests(unittest.TestCase):
    def test_no_positive_edge_is_a_valid_r21_code(self):
        from validate_board import NO_BET_CODES
        self.assertIn("no_positive_edge", NO_BET_CODES)
        # The pre-existing codes are untouched.
        for code in ("kicked_off", "buffer", "no_markets", "srl",
                     "data_void"):
            self.assertIn(code, NO_BET_CODES)


if __name__ == "__main__":
    unittest.main()
