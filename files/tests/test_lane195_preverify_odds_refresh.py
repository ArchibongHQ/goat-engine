#!/usr/bin/env python3
"""Lane 195: pre-verify selection odds refresh in regeneration.

On 25 December 2026 two regeneration attempts aborted at the
engine self-check with a systemic hard integrity withhold.
The verdict selections still carried preliminary odds retrieved
the previous evening with no snapshot identity, while the
self-check compared them against a fresher events_fresh
snapshot written by the previous generation Arbiter final
refresh. Price integrity therefore failed on most selections
at once, not because the picks were wrong, but because the
driver never refreshed selection odds before verify and the
verifier command silently picked up the stale comparator.

The fix has two halves. The driver refreshes selection odds
in ordinary non-Arbiter mode after consensus and before
verify, then rebuilds slips, so verify, report, checklist
and booking read one coherent snapshot. The verifier command
also refuses a comparator whose snapshot identity does not
match the selections it would judge, so a stale events_fresh
from a previous generation can never be used silently again.
No gate is weakened: the self-check, its price integrity rule
and its systemic cap are untouched.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import regenerate_board as rb  # noqa: E402

DATE = "2026-12-25"


def write_json(path, doc):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def selection(event_id, snapshot_id, retrieved_at):
    return {
        "eventId": event_id,
        "verdict": "SELECTION",
        "market": "1X2",
        "specifier": "",
        "outcome": "1",
        "odds": 1.34,
        "odds_snapshot_id": snapshot_id,
        "odds_retrieved_at": retrieved_at,
    }


class TestPreverifyRefreshOrder(unittest.TestCase):
    def test_refresh_step_sits_between_consensus_and_verify(self):
        names = [name for name, _cmd in rb.STEPS]
        self.assertIn("preverify-odds-refresh", names)
        self.assertLess(names.index("analyse"),
                        names.index("preverify-odds-refresh"))
        self.assertLess(names.index("consensus"),
                        names.index("preverify-odds-refresh"))
        self.assertLess(names.index("preverify-odds-refresh"),
                        names.index("verify"))

    def test_refresh_runs_non_arbiter_then_rebuilds_slips(self):
        tmp = tempfile.mkdtemp(prefix="lane195-order-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        order = []

        def fake_run_step(name, cmd, run_dir, env_extra=None):
            order.append((name, list(cmd), dict(env_extra or {})))
            return mock.Mock()

        def fake_build_slips(run_dir, env_extra=None,
                             board_type="main"):
            order.append(("slips-rebuild", [], dict(env_extra or {})))

        env = rb.pipeline_env(
            tmp, os.path.join(tmp, "regen_manifest.json"),
            rb.parse_regen_time("2026-12-25 12:45:00+01:00"))
        with mock.patch.object(rb, "run_step",
                               side_effect=fake_run_step), \
                mock.patch.object(rb, "build_slips_file",
                                  side_effect=fake_build_slips):
            rb.apply_preverify_odds_refresh(
                tmp, env, "main", date=DATE)
        self.assertEqual([name for name, _cmd, _env in order],
                         ["odds refresh (pre-verify selections)",
                          "slips-rebuild"])
        cmd = order[0][1]
        self.assertIn("refresh_selection_odds.py", " ".join(cmd))
        self.assertEqual(cmd[cmd.index("--run-dir") + 1], tmp)
        self.assertEqual(cmd[cmd.index("--date") + 1], DATE)
        self.assertEqual(
            cmd[cmd.index("--buffer-minutes") + 1], "30")
        self.assertIn("--invalidate-priced-board", cmd)
        # Ordinary pre-Arbiter mode only. The Arbiter final
        # route belongs after promotion, regate stays on so a
        # repriced pick is judged again, and no pinned clock
        # stamps retrieval times the refresh did not observe.
        # The stated regeneration time travels in the driver
        # environment, where the refresh already reads it as
        # the exclusion cutoff beside the wall clock.
        self.assertNotIn("--arbiter-final", cmd)
        self.assertNotIn("--no-regate", cmd)
        self.assertNotIn("--now", cmd)
        self.assertEqual(order[0][2]["GOAT_REGEN_TIME_WAT"],
                         "2026-12-25T12:45:00+01:00")
        self.assertEqual(order[0][2]["GOAT_RUN_DIR"], tmp)


class TestVerifierComparatorCoherence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lane195-coherence-")
        self.addCleanup(shutil.rmtree, self.tmp,
                        ignore_errors=True)
        self.verdicts = os.path.join(self.tmp, "verdicts.json")
        self.slips = os.path.join(self.tmp, "slips.json")
        self.fresh = os.path.join(
            self.tmp, "events_fresh_%s.json" % DATE)

    def verifier_events(self):
        cmd = rb.default_verifier_cmd(
            self.tmp, self.verdicts, self.slips, DATE)
        return cmd[cmd.index("--events") + 1]

    def test_stale_verdicts_never_meet_previous_fresh_snapshot(self):
        # The exact 25 December shape: preliminary selections
        # with no snapshot identity, and a fresher comparator
        # snapshot left by the previous generation.
        write_json(self.verdicts, {"verdicts": [
            selection("sr:match:1", None,
                      "2026-12-24T21:04:00+00:00"),
            selection("sr:match:2", None,
                      "2026-12-24T21:09:00+00:00"),
        ]})
        write_json(self.fresh, [
            {"eventId": "sr:match:1",
             "snapshot_id": "snap-20261225T104654Z-adb9073a",
             "odds": {"snapshot_id":
                      "snap-20261225T104654Z-adb9073a",
                      "markets": []}},
        ])
        with self.assertRaises(rb.RegenError) as caught:
            self.verifier_events()
        message = str(caught.exception)
        self.assertIn("events_fresh", message)
        self.assertIn("snapshot", message)

    def test_mismatched_snapshot_identity_is_refused(self):
        write_json(self.verdicts, {"verdicts": [
            selection("sr:match:1", "snap-old",
                      "2026-12-25T09:00:00+00:00"),
        ]})
        write_json(self.fresh, [
            {"eventId": "sr:match:1",
             "snapshot_id": "snap-newer-generation",
             "odds": {"markets": []}},
        ])
        with self.assertRaises(rb.RegenError):
            self.verifier_events()

    def test_coherent_snapshot_is_the_comparator(self):
        write_json(self.verdicts, {"verdicts": [
            selection("sr:match:1", "snap-current",
                      "2026-12-25T11:50:00+00:00"),
            {"eventId": "sr:match:2", "verdict": "NO_BET"},
        ]})
        write_json(self.fresh, [
            {"eventId": "sr:match:1",
             "snapshot_id": "snap-current",
             "odds": {"snapshot_id": "snap-current",
                      "markets": []}},
            {"eventId": "sr:match:9", "odds": {"markets": []}},
        ])
        self.assertEqual(self.verifier_events(), self.fresh)

    def test_no_fresh_snapshot_falls_back_to_events(self):
        write_json(self.verdicts, {"verdicts": [
            selection("sr:match:1", None,
                      "2026-12-24T21:04:00+00:00"),
        ]})
        self.assertEqual(
            self.verifier_events(),
            os.path.join(self.tmp, "events.json"))


if __name__ == "__main__":
    unittest.main()
