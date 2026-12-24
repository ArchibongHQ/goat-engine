"""Test ids use real-format Sportradar ids: short synthetic ids are quarantined from the live paired feed (15 Dec 2026 truth slice).

Harm paired-feed wiring gaps (14 Dec 2026): silent writer gate,
nightly settlement, reconstructed pending, kill-switch reporting.

Regression origin: the 14 Dec revised board built with GOAT_RUN_DIR
unset, so slip_builder silently skipped the paired feed -- no pending
file, no note, harm monitor starved, nothing caught it. These tests
pin: feed written when run_dir is passed (env unset), LOUD
NOT-recorded note when neither is set, env fallback still works,
settle_run idempotent partial->final, reconstructed pending settles
labelled and excluded, kill_switch_current reported (config never
modified), harm report copied to today's folder, nightly fail-open
hook, checklist WARN item. Record-only throughout: decides=false,
min 30, HARM only CS upper < -0.02, kill flip human-only.
"""
import hashlib
import inspect
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, FILES)

import nightly_settlement
import paired_settlement as ps
import run_checklist
import slip_builder


def _leg(eid, odds=1.30):
    return {"eventId": eid, "ft_over15_odds": odds}


def _write(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)


def _run(tmp, date="2026-12-14"):
    run = os.path.join(tmp, date)
    os.makedirs(run)
    return run


def _scores(run, rows):
    _write(os.path.join(run, "scores.json"), {"picks": rows})


def _pick(eid, result, grade, profit):
    return {"eventId": eid, "market": "Over/Under",
            "outcome": "Over 1.5", "result": result,
            "grade": {"outcome": grade, "profit_units": profit},
            "clv": {}}


class TestWriterLoudGate(unittest.TestCase):
    def test_feed_written_at_build_run_dir_param_env_unset(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            notes = []
            with mock.patch.dict(os.environ, {}, clear=True):
                slip_builder._record_goals_rich_paired(
                    "three_odds", [_leg("sr:match:76365921")],
                    lambda: [_leg("sr:match:76365922")], notes, run_dir=run)
            rows = ps._read_jsonl(os.path.join(run, ps.PENDING_NAME))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["source"], "live")
            self.assertTrue(os.path.exists(
                os.path.join(run, ps.SHADOW_SLIPS_NAME)))
            self.assertTrue(any("paired feed (P0-6): 1 paired" in n
                                and run in n and "2026-12-14" in n
                                for n in notes), notes)

    def test_loud_when_no_run_dir_and_env_unset(self):
        notes = []
        called = []
        # Hermetic cwd: the writer falls back to a date-named cwd
        # holding verdicts.json, so running the suite from a run
        # folder (16 Dec coordinator shell) recorded the feed there
        # instead of taking the loud path. Pin cwd to a plain temp
        # dir so only the no-run-dir/no-env condition is exercised.
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {}, clear=True):
            old_cwd = os.getcwd()
            os.chdir(tmp)
            try:
                slip_builder._record_goals_rich_paired(
                    "goal_rush", [_leg("sr:match:76365921")],
                    lambda: called.append(1)
                    or [_leg("sr:match:76365922")],
                    notes)
            finally:
                os.chdir(old_cwd)
        self.assertEqual(called, [])  # no counterfactual built
        self.assertTrue(any("paired feed NOT recorded" in n
                            and "GOAT_RUN_DIR unset" in n
                            for n in notes), notes)

    def test_env_fallback_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            notes = []
            with mock.patch.dict(os.environ,
                                 {"GOAT_RUN_DIR": run}, clear=True):
                slip_builder._record_goals_rich_paired(
                    "goal_rush", [_leg("sr:match:76365921")],
                    lambda: [_leg("sr:match:76365921")], notes)
            self.assertEqual(len(ps._read_jsonl(
                os.path.join(run, ps.PENDING_NAME))), 1)
            self.assertFalse(any("NOT recorded" in n for n in notes))

    def test_run_dir_threaded_through_builders(self):
        for fn in (slip_builder.build_slips, slip_builder.build_board,
                   slip_builder._build_tier1_calibrated_pool):
            self.assertIn("run_dir", inspect.signature(fn).parameters,
                          fn.__name__)


class TestSettleRunWiring(unittest.TestCase):
    def test_idempotent_partial_then_final(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            ps.record_pending(
                run, "2026-12-14", "three_odds",
                [_leg("sr:match:76365921"), _leg("sr:match:76365923")],
                [_leg("sr:match:76365922"), _leg("sr:match:76365924")])
            _scores(run, [_pick("sr:match:76365921", "2-1", "W", 0.3),
                          _pick("sr:match:76365922", "1-0", "L", -1.0)])
            first = ps.settle_run(run, "2026-12-14", today="2026-12-14")
            self.assertEqual((first["settled_today"],
                              first["still_pending"]), (1, 1))
            with open(os.path.join(run, ps.PAIRED_NAME), "rb") as f:
                partial_bytes = f.read()
            again = ps.settle_run(run, "2026-12-14", today="2026-12-14")
            with open(os.path.join(run, ps.PAIRED_NAME), "rb") as f:
                self.assertEqual(f.read(), partial_bytes)
            self.assertEqual(again["cumulative_paired"], 1)
            # late result lands (morning final pass): only row 2 adds
            _scores(run, [_pick("sr:match:76365921", "2-1", "W", 0.3),
                          _pick("sr:match:76365922", "1-0", "L", -1.0),
                          _pick("sr:match:76365923", "0-0", "L", -1.0),
                          _pick("sr:match:76365924", "3-1", "W", 0.5)])
            final = ps.settle_run(run, "2026-12-14", today="2026-12-14")
            self.assertEqual((final["settled_today"],
                              final["still_pending"],
                              final["cumulative_paired"]), (2, 0, 2))
            keys = [(r["date"], r["category"], r["slot"])
                    for r in ps._read_jsonl(
                        os.path.join(run, ps.PAIRED_NAME))]
            self.assertEqual(len(keys), len(set(keys)))

    def test_reconstructed_pending_settles_labelled_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            legs = [{"eventId": "sr:match:76365921", "market": "Over/Under",
                     "outcome": "Over 1.5", "odds": 1.20},
                    {"eventId": "sr:match:76365922", "market": "Over/Under",
                     "outcome": "Over 1.5", "odds": 1.25}]
            _write(os.path.join(run, "slips.json"),
                   {"date": "2026-12-14", "slips": [
                       {"category": "three_odds",
                        "note": "goals-rich promoted (F-352): pool 22, "
                                "bonused 0; would-be three_odds legs "
                                "['sr:match:76365921', 'sr:match:76365922']; "
                                "ranking-only",
                        "legs": legs}]})
            out = ps.reconstruct_pairs(run, "2026-12-14")
            self.assertEqual((out["reconstructed"], out["pending"]),
                             (2, 2))
            _scores(run, [_pick("sr:match:76365921", "2-0", "W", 0.2),
                          _pick("sr:match:76365922", "0-0", "L", -1.0)])
            summary = ps.settle_run(run, "2026-12-14",
                                    today="2026-12-14")
            rows = ps._read_jsonl(
                os.path.join(run, ps.RECONSTRUCTED_NAME))
            self.assertTrue(all(r["status"] == "settled"
                                and r["source"] == "reconstructed"
                                for r in rows))
            # never in the live feed, never in the verdict/min-n
            self.assertEqual(ps._read_jsonl(
                os.path.join(run, ps.PAIRED_NAME)), [])
            self.assertEqual(summary["n_live_paired_units"], 0)
            self.assertEqual(
                summary["n_reconstructed_paired_units"], 2)
            self.assertEqual(summary["harm_status"], "INSUFFICIENT")

    def test_kill_switch_reported_and_config_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            cfg_path = os.path.join(tmp, "slips_config.json")
            _write(cfg_path, {"global": {"goals_rich": {
                "enabled": True, "shadow": False,
                "kill_switch": False}}})
            with open(cfg_path, "rb") as f:
                before = hashlib.sha256(f.read()).hexdigest()
            summary = ps.settle_run(run, "2026-12-14",
                                    config_path=cfg_path,
                                    today="2026-12-14")
            with open(summary["harm_path"], encoding="utf-8") as f:
                harm = json.load(f)
            self.assertIs(harm["kill_switch_current"], False)
            self.assertFalse(harm["decides"])
            with open(cfg_path, "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(),
                                 before)
            # unreadable config -> null, no crash
            summary = ps.settle_run(
                run, "2026-12-14",
                config_path=os.path.join(tmp, "missing.json"),
                today="2026-12-14")
            with open(summary["harm_path"], encoding="utf-8") as f:
                self.assertIsNone(json.load(f)["kill_switch_current"])

    def test_harm_report_copied_to_today_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp, "2026-12-14")
            today = _run(tmp, "2026-12-15")
            summary = ps.settle_run(run, "2026-12-14",
                                    today="2026-12-15")
            copy_path = os.path.join(
                today, "goals_rich_harm_2026-12-14.json")
            self.assertEqual(summary["harm_today_copy"], copy_path)
            with open(summary["harm_path"], encoding="utf-8") as f:
                original = f.read()
            with open(copy_path, encoding="utf-8") as f:
                self.assertEqual(f.read(), original)
            # the feed itself is not copied
            self.assertFalse(os.path.exists(
                os.path.join(today, ps.PAIRED_NAME)))

    def test_goals_rich_config_block_unchanged(self):
        with open(os.path.join(FILES, "slips_config.json"),
                  encoding="utf-8") as f:
            gr = json.load(f)["global"]["goals_rich"]
        self.assertIs(gr["enabled"], True)
        self.assertIs(gr["shadow"], False)
        self.assertIs(gr["kill_switch"], False)
        # Test-change-reason: Peter 24 Dec 2026 correction; the named
        # goal-rich bonus applies in Three Odds, Enhanced and Goal Rush only.
        self.assertEqual(gr["promoted_categories"],
                         ["three_odds", "three_odds_enhanced", "goal_rush"])  # Peter 24 Dec: named-list bonus in these three slips only


class TestNightlyHook(unittest.TestCase):
    def test_nightly_settles_paired_fail_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            ps.record_pending(run, "2026-12-14", "three_odds",
                              [_leg("sr:match:76365921")],
                              [_leg("sr:match:76365922")])
            _scores(run, [_pick("sr:match:76365921", "2-1", "W", 0.3),
                          _pick("sr:match:76365922", "1-0", "L", -1.0)])
            summary = nightly_settlement.settle_paired_feed(
                run, "2026-12-14")
            self.assertEqual(summary["settled_today"], 1)
            self.assertTrue(os.path.exists(os.path.join(
                run, "goals_rich_harm_2026-12-14.json")))

    def test_nightly_hook_never_raises(self):
        with mock.patch.object(ps, "settle_run",
                               side_effect=RuntimeError("boom")):
            self.assertIsNone(nightly_settlement.settle_paired_feed(
                "/nonexistent", "2026-12-14"))


class TestChecklistWarn(unittest.TestCase):
    def _sdata(self, note):
        return {"slips": [{"category": "three_odds", "note": note,
                           "legs": []},
                          {"category": "goal_rush", "note": note,
                           "legs": []}]}

    def test_promoted_missing_pending_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, evidence = run_checklist.paired_feed_status(
                self._sdata("goals-rich promoted (F-352): pool 22, "
                            "bonused 0"), tmp)
            self.assertEqual(status, "WARN")
            self.assertIn("no live pairs", evidence)

    def test_not_recorded_note_warns_naming_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, evidence = run_checklist.paired_feed_status(
                self._sdata("goals-rich promoted (F-352): pool 22, "
                            "bonused 0; goals-rich paired feed NOT "
                            "recorded: GOAT_RUN_DIR unset"), tmp)
            self.assertEqual(status, "WARN")
            self.assertIn("NOT recorded", evidence)

    def test_pending_present_passes_shadow_day_na(self):
        with tempfile.TemporaryDirectory() as tmp:
            ps.record_pending(tmp, "2026-12-14", "three_odds",
                              [_leg("sr:match:76365921")],
                              [_leg("sr:match:76365922")])
            ps.record_pending(tmp, "2026-12-14", "goal_rush",
                              [_leg("sr:match:76365921")],
                              [_leg("sr:match:76365922")])
            status, _ = run_checklist.paired_feed_status(
                self._sdata("goals-rich promoted (F-352): pool 22, "
                            "bonused 0"), tmp)
            self.assertEqual(status, "PASS")
            status, _ = run_checklist.paired_feed_status(
                self._sdata("goals-rich shadow (F-352): pool 22, "
                            "bonused 0"), tmp)
            self.assertEqual(status, "N/A")

    def test_template_item_non_blocking(self):
        with open(os.path.join(FILES, "run_checklist.json"),
                  encoding="utf-8") as f:
            items = {i["id"]: i for i in json.load(f)["items"]}
        self.assertIn("paired-feed-recorded", items)
        self.assertFalse(items["paired-feed-recorded"]["blocking"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
