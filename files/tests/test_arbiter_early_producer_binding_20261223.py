"""Early Arbiter producer binding, 23 Dec 2026.

Root cause of the 24 Dec early board: pull request 1077 named the
producer step in cron prose and gave the producer an early mode,
but the deterministic early chain never ran it and never checked
for it. merge_early merge and rebuild both wrote early_slips.json
from the pre-Arbiter pool, so skipping the prose step still
produced a complete looking early board with no arbiter_promoted
flag and no producer sidecars, and nothing downstream refused it.

The binding fix: merge mode runs the producer itself after writing
the pre-Arbiter early_verdicts.json and before any early slip is
written, then builds the Overnight and NONSENIOR slips from the
promoted Arbiter finals only. Rebuild mode refuses an unpromoted
board, a banned Under or GG-No final, and a verifier swap away
from the Arbiter final. Any producer failure withholds: nonzero
exit, no bookable early_slips.json left standing.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_producer as producer  # noqa: E402
import merge_early  # noqa: E402

WAT = timezone(timedelta(hours=1))

FAKE_PRODUCER = '''
import json, os, sys
run = sys.argv[sys.argv.index("--run-dir") + 1]
mode = os.environ.get("FAKE_PRODUCER_MODE", "ok")
if mode == "fail":
    print("producer exploded", file=sys.stderr)
    raise SystemExit(3)
path = os.path.join(run, "early_verdicts.json")
doc = json.load(open(path))
with open(os.path.join(run, "early_verdicts_pre_arbiter.json"), "w") as fh:
    json.dump(doc, fh)
for row in doc["verdicts"]:
    if row.get("verdict") != "SELECTION":
        continue
    market, outcome = row["market"], row["outcome"]
    if mode == "banned-under":
        market, outcome = "Over/Under", "Under 2.5"
    if mode == "banned-ggno":
        market, outcome = "BTTS", "No"
    if mode != "nofinal":
        row["arbiter"] = {"mode": "live", "chosen_engine": "goat",
                          "final_pick": {
                              "market": market,
                              "specifier": row.get("specifier") or "",
                              "outcome": outcome,
                              "odds": row["odds"],
                              "chosen_engine": "goat"}}
        row["market"], row["outcome"] = market, outcome
        row["bookAs"] = {"market_name": market,
                         "specifier": row.get("specifier") or "",
                         "selection_desc": outcome,
                         "market_id": "1"}
doc["arbiter_promoted"] = mode != "unpromoted"
doc["arbiter_promoted_at_wat"] = "2026-12-23T22:05:00+01:00"
doc["arbiter_source"] = "early_verdicts_pre_arbiter.json"
with open(path, "w") as fh:
    json.dump(doc, fh)
for name in ("early_arbiter_record.json",
             "early_verdicts_arbiter.json",
             "early_slips_arbiter.json"):
    with open(os.path.join(run, name), "w") as fh:
        json.dump({"verdicts": doc["verdicts"]}, fh)
with open(os.path.join(run, "early_slips.json"), "w") as fh:
    json.dump({"slips": [{"name": "producer-shape"}]}, fh)
print(json.dumps({"mode": "live", "producer_faults": 0,
                  "canonical_promoted": mode != "unpromoted"}))
raise SystemExit(0 if mode != "unpromoted" else 2)
'''


def selection_row():
    kickoff = datetime.now(WAT) + timedelta(hours=3)
    families = {name: {"combined_score": 50.0,
                       "selected": name == "totals"}
                for name in merge_early.FAMILIES}
    return {
        "eventId": "sr:early:1", "home": "Home FC",
        "away": "Away FC", "league": "Test League",
        "kickoff_wat": kickoff.isoformat(),
        "verdict": "SELECTION", "market": "Over/Under",
        "market_family": "totals", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
        "c_hat": 72.0, "confidence_calibrated": 72.0,
        "raw_prob": 68.0, "raw_edge": 2.0, "combined_score": 60.0,
        "combined_score_labelled": 60.0, "ranking_edge": 2.0,
        "ranking_penalty_pts": 0.0, "gate_labels": [],
        "thin_data": False, "implied_prob": 66.0,
        "ev_value": 0.8, "lb_ev": -5.0,
        "score_breakdown": {"edge": 50, "confidence": 60,
                            "data": 70, "lowvar": 50,
                            "news": 50, "total": 60},
        "bookAs": {"market_name": "Over/Under",
                   "specifier": "total=1.5",
                   "selection_desc": "Over 1.5", "market_id": "1"},
        "evaluated_families": families,
    }


class EarlyBindingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run = self.tmp.name
        with open(os.path.join(self.run, "arbiter_producer.py"),
                  "w") as fh:
            fh.write(FAKE_PRODUCER)
        patches = [
            mock.patch.object(merge_early, "RUN", self.run),
            mock.patch.object(merge_early, "DATE", "2026-12-24"),
            mock.patch.object(
                merge_early, "__file__",
                os.path.join(self.run, "merge_early.py")),
            mock.patch.object(
                merge_early, "_gate_early_or_die",
                lambda verdicts: {"counts": {},
                                  "longshot_watch": [],
                                  "quarantined": []}),
            mock.patch.object(
                merge_early, "_run_early_artifacts_or_report",
                lambda *a: {}),
            mock.patch.object(
                merge_early, "_run_early_integrity_or_report",
                lambda *a: {}),
            mock.patch.object(
                merge_early,
                "_run_early_story_measurement_or_report",
                lambda *a: {}),
            mock.patch.dict(os.environ,
                            {"FAKE_PRODUCER_MODE": "ok"}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def write_slices(self):
        for slice_name, rows in (("A", [selection_row()]),
                                 ("B", []), ("C", [])):
            with open(os.path.join(
                    self.run,
                    "early_verdicts_slice_%s.json" % slice_name),
                    "w") as fh:
                json.dump({"verdicts": rows}, fh)

    def read(self, name):
        with open(os.path.join(self.run, name)) as fh:
            return json.load(fh)

    def run_main(self, mode):
        with mock.patch.object(sys, "argv",
                               ["merge_early.py", mode]):
            return merge_early.main()

    def test_merge_runs_producer_and_promotes_flags(self):
        self.write_slices()
        self.assertEqual(self.run_main("merge"), 0)
        verdicts = self.read("early_verdicts.json")
        self.assertTrue(verdicts["arbiter_promoted"])
        self.assertEqual(verdicts["arbiter_source"],
                         "early_verdicts_pre_arbiter.json")
        self.assertEqual(
            verdicts["verdicts"][0]["arbiter"]["chosen_engine"],
            "goat")
        slips = self.read("early_slips.json")
        self.assertTrue(slips["arbiter_promoted"])
        self.assertEqual([s["name"] for s in slips["slips"]],
                         ["Overnight", "NONSENIOR"])
        overnight = slips["slips"][0]
        self.assertEqual(len(overnight["legs"]), 1)
        self.assertEqual(overnight["legs"][0]["outcome"],
                         "Over 1.5")
        for name in ("early_arbiter_record.json",
                     "early_verdicts_arbiter.json",
                     "early_slips_arbiter.json",
                     "early_verdicts_pre_arbiter.json"):
            self.assertTrue(
                os.path.exists(os.path.join(self.run, name)),
                name)

    def test_merge_rerun_is_idempotent(self):
        self.write_slices()
        self.assertEqual(self.run_main("merge"), 0)
        first_v = self.read("early_verdicts.json")
        first_s = self.read("early_slips.json")
        self.assertEqual(self.run_main("merge"), 0)
        second_v = self.read("early_verdicts.json")
        second_s = self.read("early_slips.json")
        self.assertEqual(first_v["verdicts"],
                         second_v["verdicts"])
        self.assertEqual(
            [(s["name"], s["legs"]) for s in first_s["slips"]],
            [(s["name"], s["legs"]) for s in second_s["slips"]])
        self.assertTrue(second_s["arbiter_promoted"])

    def test_producer_failure_withholds_and_quarantines_slips(self):
        self.write_slices()
        with open(os.path.join(self.run, "early_slips.json"),
                  "w") as fh:
            json.dump({"slips": [{"name": "stale"}]}, fh)
        with mock.patch.dict(os.environ,
                             {"FAKE_PRODUCER_MODE": "fail"}):
            with self.assertRaises(SystemExit) as ctx:
                self.run_main("merge")
        self.assertIn("WITHHELD", str(ctx.exception))
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "early_slips.json")))
        self.assertTrue(any(
            name.startswith("early_slips.unpromoted-")
            for name in os.listdir(self.run)))

    def test_unpromoted_producer_result_withholds(self):
        self.write_slices()
        with mock.patch.dict(
                os.environ, {"FAKE_PRODUCER_MODE": "unpromoted"}):
            with self.assertRaises(SystemExit) as ctx:
                self.run_main("merge")
        self.assertIn("WITHHELD", str(ctx.exception))
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "early_slips.json")))

    def test_selection_without_arbiter_final_withholds(self):
        self.write_slices()
        with mock.patch.dict(os.environ,
                             {"FAKE_PRODUCER_MODE": "nofinal"}):
            with self.assertRaises(SystemExit) as ctx:
                self.run_main("merge")
        self.assertIn("no Arbiter final", str(ctx.exception))
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "early_slips.json")))

    def test_banned_final_shapes_refused_in_merge(self):
        for mode in ("banned-under", "banned-ggno"):
            with self.subTest(mode=mode):
                self.write_slices()
                with mock.patch.dict(
                        os.environ, {"FAKE_PRODUCER_MODE": mode}):
                    with self.assertRaises(SystemExit) as ctx:
                        self.run_main("merge")
                self.assertIn("banned", str(ctx.exception).lower())
                self.assertFalse(os.path.exists(
                    os.path.join(self.run, "early_slips.json")))

    def test_banned_shape_table(self):
        for market, outcome in (
                ("Over/Under", "Under 2.5"),
                ("Home O/U", "Under 0.5"),
                ("BTTS", "No"),
                ("GG/NG", "NG"),
                ("Both Teams To Score", "No"),
                ("Home/Away To Win Either Half", "No")):
            self.assertTrue(
                merge_early._banned_final_leg(market, outcome),
                (market, outcome))
        for market, outcome in (
                ("Over/Under", "Over 2.5"),
                ("BTTS", "Yes"),
                ("GG/NG", "GG"),
                ("1st Half - 1X2", "Draw")):
            self.assertFalse(
                merge_early._banned_final_leg(market, outcome),
                (market, outcome))

    def write_board(self, promoted, action="KEEP"):
        row = selection_row()
        if promoted:
            row["arbiter"] = {
                "mode": "live", "chosen_engine": "goat",
                "final_pick": {"market": row["market"],
                               "specifier": row["specifier"],
                               "outcome": row["outcome"],
                               "odds": row["odds"],
                               "chosen_engine": "goat"}}
            for name in ("early_arbiter_record.json",
                         "early_verdicts_arbiter.json",
                         "early_slips_arbiter.json",
                         "early_verdicts_pre_arbiter.json"):
                with open(os.path.join(self.run, name), "w") as fh:
                    json.dump({}, fh)
        row["goal_verifier"] = {
            "action": action,
            "evidence_audit": {"verdict": "SUPPORTED"},
            "swap_target_audit": {"verdict": "SUPPORTED"}}
        doc = {"date": "2026-12-24", "run": "early_pass",
               "verdicts": [row]}
        if promoted:
            doc["arbiter_promoted"] = True
            doc["arbiter_source"] = (
                "early_verdicts_pre_arbiter.json")
        with open(os.path.join(self.run, "early_verdicts.json"),
                  "w") as fh:
            json.dump(doc, fh)
        with open(os.path.join(self.run, "early_slips.json"),
                  "w") as fh:
            json.dump({"slips": [{"name": "stale"}]}, fh)

    def test_rebuild_refuses_unpromoted_board(self):
        self.write_board(promoted=False)
        with self.assertRaises(SystemExit) as ctx:
            self.run_main("rebuild")
        self.assertIn("WITHHELD", str(ctx.exception))
        self.assertIn("unpromoted", str(ctx.exception))
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "early_slips.json")))

    def test_rebuild_refuses_verifier_swap_from_final(self):
        self.write_board(promoted=True, action="SWAP")
        with self.assertRaises(SystemExit) as ctx:
            self.run_main("rebuild")
        self.assertIn("swap", str(ctx.exception).lower())
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "early_slips.json")))

    def test_rebuild_promoted_board_stamps_slips(self):
        self.write_board(promoted=True, action="KEEP")
        self.assertEqual(self.run_main("rebuild"), 0)
        slips = self.read("early_slips.json")
        self.assertTrue(slips["arbiter_promoted"])
        self.assertEqual(len(slips["slips"][0]["legs"]), 1)


class ProducerBookAsTest(unittest.TestCase):
    def test_different_leg_restamps_book_as(self):
        row = selection_row()
        result = {"fixtures": [{
            "event_id": row["eventId"],
            "final_pick": {"market": "1X2", "specifier": "",
                           "outcome": "Home", "odds": 1.10,
                           "probability": 0.92,
                           "chosen_engine": "oracle",
                           "agreement": False,
                           "thin_data": False,
                           "data_tier": "full",
                           "lower_bound_ev": -5.0},
            "record": {"slip_eligible": True,
                       "path": "deterministic",
                       "reason": "chosen_b",
                       "gate_failures": {}},
            "goat_card": {"leg": {"market_name": "Over/Under"},
                          "decision": "pick", "core": {}},
            "oracle_card": {"leg": {"market_name": "1X2"},
                            "decision": "pick", "core": {}},
        }]}
        applied = producer.apply_to_verdicts(result, [row])
        self.assertEqual(applied[0]["market"], "1X2")
        self.assertEqual(applied[0]["bookAs"]["market_name"],
                         "1X2")
        self.assertEqual(applied[0]["bookAs"]["selection_desc"],
                         "Home")
        self.assertEqual(applied[0]["bookAs"]["specifier"], "")


if __name__ == "__main__":
    unittest.main()
