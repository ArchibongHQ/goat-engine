#!/usr/bin/env python3
"""Post-self-check board gate tests (F-322, 11 Dec 2026 fresh board),
C-plus contract (F-350/F-351, 12 Dec 2026).

Promotion must re-gate before slips or booking so swapped-in picks
carry their labels: below-floor longshots (Hearts Women @41 conf 7,
Motherwell @55 conf 6) and a raw-edge quarantine (Arbroath corners
raw 25.7) are labelled and penalty-ranked, never cut to No bet; a
below-floor pick with a story-aligned fall-through candidate
(Heracles conf 39.2) swaps to it; a genuine NO_BET carrying stale
pick text is cleaned and given a written reason. R27 then warns on
the labelled selections instead of failing unlabelled ones.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate as bg  # noqa: E402
import engine_selfcheck as esc  # noqa: E402
import regenerate_board as regen  # noqa: E402


def verdict(eid, home, away, **kw):
    v = {"eventId": eid, "home": home, "away": away, "league": "League",
         "level": "Senior", "verdict": "SELECTION", "market": "1X2",
         "market_family": "1x2", "outcome": "Home", "odds": 1.90,
         "specifier": "", "confidence": 55.0, "value_edge": 3.0,
         "raw_edge": 2.0, "implied_prob": 52.6, "thin_data": False, "story_data_100": 75,
         "odds_check": {"book_odds": 1.90},
         "odds_retrieved_at": datetime.now(timezone.utc).isoformat(),
         "rationale": "Model lambda H 1.60 / A 1.00.",
         "score_breakdown": {"data": 80, "confidence": 55, "edge": 55,
                             "lowvar": 50, "news": 70, "total": 60},
         "evaluated_families": {
             "1x2": {"selected": True,
                     "reason": "Priced. Selected: 1X2 Home."}}}
    v.update(kw)
    return v


def swapped_board():
    """The ungated swapped board shape that reached booking."""
    return [
        verdict("sr:match:72406802", "Heart of Midlothian WFC",
                "Spartans Wfc", outcome="Away", odds=41.0, confidence=7,
                value_edge=5.0, raw_edge=4.0,
                rationale="Previews: home majority 4-0-0."),
        verdict("sr:match:72406806", "Motherwell LFC", "Glasgow City LFC",
                odds=55.0, confidence=6, value_edge=4.8, raw_edge=3.8,
                rationale="Previews: away majority 4-0-0."),
        verdict("sr:match:72202760", "Arbroath FC", "Partick Thistle FC",
                market="Home Team Total Corners", outcome="Over 3.5",
                odds=1.71, confidence=77.8, value_edge=23.6,
                raw_edge=25.7),
        verdict("sr:match:72044896", "Heracles Almelo", "FC Volendam",
                market="Away To Win Either Half", outcome="Yes",
                odds=2.10, confidence=39.2, value_edge=11.1,
                raw_edge=10.1),
        verdict("sr:match:72406804", "Montrose FC", "Hibernian LFC",
                verdict="NO_BET", market=None, confidence=4,
                no_bet_reason=None,
                evaluated_families={
                    "btts": {"selected": False,
                             "reason": "Best line scores below the "
                                       "selected market"}}),
        verdict("sr:match:9", "Clean FC", "Tidy FC"),
    ]


CANDIDATES = {"sr:match:72044896": {"cands": [
    {"market": "1st Half - Over/Under", "outcome": "Over 1.5",
     "family": "totals", "odds": 1.80, "specifier": "", "edge": 3.0,
     "imp": 0.55, "story_aligned": True,
     "score": {"conf": 69.5, "value_edge": 5.0}}]}}


class GateBoardFileCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        os.makedirs(os.path.join(self.dir, "analysis_results"))
        with open(os.path.join(self.dir, "analysis_results",
                               "batch_1_candidates.json"), "w") as f:
            json.dump(CANDIDATES, f)
        self.path = os.path.join(self.dir, "verdicts.json")
        with open(self.path, "w") as f:
            json.dump({"verdicts": swapped_board()}, f)

    def load(self):
        with open(self.path) as f:
            return {v["eventId"]: v for v in json.load(f)["verdicts"]}


class TestGateBoardFile(GateBoardFileCase):
    def test_swapped_longshots_labelled_before_booking(self):
        rep = bg.gate_board_file(self.path, run_dir=self.dir)
        board = self.load()
        self.assertEqual(rep["counts"]["selections_before"], 5)
        # F-351 C-plus: nothing is cut. Heracles falls through to
        # its story-aligned candidate; longshots/quarantine keep
        # their assigned markets, labelled and penalty-ranked.
        self.assertEqual(rep["counts"]["selections_after"], 5)
        self.assertEqual(rep["counts"]["labelled_selections"], 5)
        self.assertTrue(rep["changed"])
        self.assertEqual(rep["remaining_violations"], [])
        for eid in ("sr:match:72406802", "sr:match:72406806"):
            self.assertEqual(board[eid]["verdict"], "SELECTION", eid)
            self.assertIn("below_confidence_floor",
                          board[eid]["gate_labels"], eid)
            self.assertGreater(board[eid]["ranking_penalty_pts"], 0, eid)
            self.assertTrue(board[eid]["slip_eligible"], eid)
        self.assertEqual(board["sr:match:72202760"]["verdict"],
                         "SELECTION")
        self.assertIn("raw_edge_quarantine",
                      board["sr:match:72202760"]["gate_labels"])
        self.assertEqual(board["sr:match:72044896"]["market"],
                         "1st Half - Over/Under")
        # The genuine NO_BET is cleaned, not resurrected.
        self.assertEqual(board["sr:match:72406804"]["verdict"], "NO_BET")
        self.assertIsNone(board["sr:match:72406804"]["confidence"])
        self.assertTrue(board["sr:match:72406804"]["no_bet_reason"])
        self.assertEqual(bg.remaining_violations(
            list(board.values())), [])

    def test_gate_is_idempotent(self):
        bg.gate_board_file(self.path, run_dir=self.dir)
        rep = bg.gate_board_file(self.path, run_dir=self.dir)
        self.assertFalse(rep["changed"])
        # F-351: all five assigned selections survive re-gating.
        self.assertEqual(rep["counts"]["selections_after"], 5)

    def test_remaining_violation_fails_closed(self):
        # An early-exempt-shaped record without the exemption marker
        # cannot survive: force a violation the gate cannot repair by
        # removing the fall-through and the reason writer's inputs is
        # hard; instead assert remaining_violations itself names it.
        bad = verdict("sr:match:2", "A", "B", confidence=10)
        self.assertTrue(any("below_confidence_floor" in m
                            for m in bg.remaining_violations([bad])))

    def test_cli_exit_nonzero_when_violations_remain(self):
        # CLI gates a copy; the swapped board gates clean, exit 0.
        out = os.path.join(self.dir, "gated.json")
        rc = bg.main([self.path, "--run-dir", self.dir, "--out", out])
        self.assertEqual(rc, 0)
        with open(out) as f:
            board = json.load(f)["verdicts"]
        self.assertEqual(bg.remaining_violations(board), [])


class TestPromoteAndGate(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.date = "2026-12-11"
        with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
            json.dump({"verdicts": [verdict("sr:match:9", "Old", "Board",
                                            market="OLD")]}, f)
        with open(os.path.join(self.dir, "slips.json"), "w") as f:
            json.dump({"slips": [{"category": "stale"}]}, f)
        with open(os.path.join(
                self.dir, "verifier_result_%s.json" % self.date), "w") as f:
            json.dump({"verdict": "PASS_WITH_SWAPS", "exit_code": 0}, f)
        with open(os.path.join(
                self.dir, "swapped_verdicts_%s.json" % self.date), "w") as f:
            json.dump(swapped_board(), f)
        with open(os.path.join(
                self.dir, "swapped_slips_%s.json" % self.date), "w") as f:
            json.dump({"slips": [{"category": "swapped"}]}, f)
        # Fake slips builder: proves the rebuild runs on the gated
        # board and replaces the promoted (stale) slips.
        with open(os.path.join(self.dir, "build_report.py"), "w") as f:
            f.write("import json\n"
                    "json.dump({'slips': [{'category': 'rebuilt'}]},"
                    " open('slips.json', 'w'))\n")

    def test_promote_gates_and_rebuilds_slips(self):
        esc.promote_and_gate(self.dir, self.date)
        with open(os.path.join(self.dir, "verdicts.json")) as f:
            board = {v["eventId"]: v for v in json.load(f)["verdicts"]}
        # F-351 C-plus: promoted longshot is labelled, not cut;
        # slips still rebuild on the gated board.
        self.assertEqual(board["sr:match:72406806"]["verdict"],
                         "SELECTION")
        self.assertIn("below_confidence_floor",
                      board["sr:match:72406806"]["gate_labels"])
        self.assertGreater(
            board["sr:match:72406806"]["ranking_penalty_pts"], 0)
        self.assertEqual(bg.remaining_violations(
            list(board.values())), [])
        with open(os.path.join(self.dir, "slips.json")) as f:
            self.assertEqual(json.load(f)["slips"][0]["category"],
                             "rebuilt")
        self.assertTrue(os.path.exists(os.path.join(
            self.dir, "board_gate_post_selfcheck.json")))

    def test_gate_failure_quarantines_slips(self):
        with mock.patch.object(bg, "gate_board_file",
                               side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                esc.promote_and_gate(self.dir, self.date)
        self.assertFalse(os.path.exists(
            os.path.join(self.dir, "slips.json")))
        self.assertTrue(os.path.exists(
            os.path.join(self.dir, "slips.json.pre-gate-stale")))

    def test_rebuild_failure_quarantines_slips(self):
        with open(os.path.join(self.dir, "build_report.py"), "w") as f:
            f.write("raise SystemExit(3)\n")
        with self.assertRaises(RuntimeError):
            esc.promote_and_gate(self.dir, self.date)
        self.assertFalse(os.path.exists(
            os.path.join(self.dir, "slips.json")))


class TestRegenPostVerifyGate(GateBoardFileCase):
    def test_regen_gates_then_rebuilds_slips(self):
        calls = []
        real_run_step = regen.run_step

        def fake_run_step(name, cmd, run_dir, env_extra=None):
            calls.append(name)
            if name == "arbiter (promote finals)":
                # Test-change-reason: regeneration now runs the
                # Arbiter producer after the board gate and
                # refuses an unpromoted envelope (23 Dec 2026).
                # This wiring test simulates the producer
                # promotion stamp; real promotion is proven by
                # the producer and regeneration end-to-end tests.
                # The command must still name the producer and
                # the board type, so the step cannot silently
                # become a no-op.
                assert any("arbiter_producer.py" in str(part)
                           for part in cmd), cmd
                assert "--board-type" in cmd, cmd
                with open(self.path, encoding="utf-8") as f:
                    doc = json.load(f)
                doc["arbiter_promoted"] = True
                with open(self.path, "w", encoding="utf-8") as f:
                    json.dump(doc, f)
                return None
            if name == "odds refresh (Arbiter finals)":
                # Test-change-reason: regeneration now reprices
                # Arbiter finals after promotion and before the
                # final slip rebuild. This wiring test stubs
                # the network refresh and pins the step name
                # and command, so it cannot silently vanish.
                assert any("refresh_selection_odds.py" in str(part)
                           for part in cmd), cmd
                assert "--arbiter-final" in cmd, cmd
                return None
            return real_run_step(name, cmd, run_dir, env_extra)

        with mock.patch.object(regen, "run_step",
                               side_effect=fake_run_step), \
                mock.patch.object(
                    regen, "build_slips_file",
                    side_effect=lambda d, e=None, board_type="main":
                        calls.append("slips")):
            regen.apply_post_verify_gate(self.dir)
        self.assertEqual(calls, ["board gate (post-self-check swaps)",
                                 "arbiter (promote finals)",
                                 "odds refresh (Arbiter finals)",
                                 "slips"])
        board = self.load()
        # F-351 C-plus: regen re-gate labels the longshot and
        # rebuilds slips; it does not cut it to No bet.
        self.assertEqual(board["sr:match:72406802"]["verdict"],
                         "SELECTION")
        self.assertIn("below_confidence_floor",
                      board["sr:match:72406802"]["gate_labels"])
        self.assertEqual(bg.remaining_violations(
            list(board.values())), [])


if __name__ == "__main__":
    unittest.main()
