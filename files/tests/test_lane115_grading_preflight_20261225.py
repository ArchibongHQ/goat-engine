"""Lane 115 grading preflight before booking or delivery.

Every selected pick and every slip leg must resolve through the
grading adapter before a board can book. An unmapped shape is a hard
incident that blocks booking without dropping or changing the signed
pick. A known shape that cannot be graded from the result feed stays
selected and carries a printed missing-basis label.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)

import grading_preflight as gp  # noqa: E402


def selection(**over):
    row = {
        "eventId": "sr:match:77867122",
        "home": "Home Team",
        "away": "Away Team",
        "verdict": "SELECTION",
        "arbiter_final": True,
        "market": "Multiscores",
        "market_family": "correct_score",
        "outcome": "0:1, 0:2 or 0:3",
        "specifier": None,
        "odds": 4.50,
    }
    row.update(over)
    return row


class TestGradingPreflight(unittest.TestCase):
    def test_multiscores_incident_shape_is_gradeable(self):
        report = gp.assess_board(verdicts=[selection()])
        self.assertEqual(report["counts"]["selected_picks"], 1)
        self.assertEqual(report["counts"]["gradeable"], 1)
        self.assertEqual(report["counts"]["unmapped_hard_incidents"], 0)
        self.assertTrue(report["booking_allowed_by_grading"])
        row = report["rows"][0]
        self.assertEqual(row["status"], "gradeable")
        self.assertEqual(row["grade_key"], "correct_score:multiscores")
        # The synthetic resolution probe must never publish a result.
        self.assertNotIn("probe_outcome", row)
        self.assertNotIn("outcome_word", row)

    def test_known_not_gradeable_stays_selected_with_label(self):
        pick = selection(
            eventId="sr:match:2", market="Player Shots",
            market_family="player_props", outcome="Some Player",
            specifier="total=1.5")
        report = gp.assess_board(verdicts=[pick])
        self.assertEqual(report["counts"]["known_not_gradeable"], 1)
        self.assertEqual(report["counts"]["unmapped_hard_incidents"], 0)
        self.assertTrue(report["booking_allowed_by_grading"])
        row = report["rows"][0]
        self.assertEqual(row["status"], "known_not_gradeable")
        self.assertTrue(row["missing_basis"])
        self.assertIn("stays selected", row["label"])
        self.assertIn("missing basis", row["label"])
        lines = gp.format_lines(report)
        self.assertTrue(any("known not gradeable" in line
                            for line in lines))

    def test_unmapped_shape_is_hard_incident_and_blocks(self):
        pick = selection(
            eventId="sr:match:3", market="Invented Market Zebra",
            market_family="unmapped", outcome="Yes")
        report = gp.assess_board(verdicts=[pick])
        self.assertEqual(report["counts"]["unmapped_hard_incidents"], 1)
        self.assertFalse(report["booking_allowed_by_grading"])
        row = report["rows"][0]
        self.assertEqual(row["status"], "unmapped_hard_incident")
        self.assertIn("Invented Market Zebra", row["label"])
        self.assertIn("sr:match:3", row["label"])
        self.assertIn("must not be dropped", row["label"])
        self.assertIn("hard incident", row["label"])

    def test_new_shape_inside_known_family_blocks(self):
        pick = selection(
            eventId="sr:match:4", market="1st Half - Zebra Variant",
            market_family="halves", outcome="Home")
        report = gp.assess_board(verdicts=[pick])
        self.assertEqual(report["counts"]["unmapped_hard_incidents"], 1)
        self.assertFalse(report["booking_allowed_by_grading"])

    def test_no_bet_skipped_and_slip_instances_counted(self):
        verdicts = [
            selection(),
            selection(eventId="sr:match:9", verdict="NO_BET",
                      market=None, outcome=None),
        ]
        leg = {key: selection()[key] for key in (
            "eventId", "home", "away", "market", "market_family",
            "outcome", "specifier", "odds")}
        slips = {"slips": [
            {"name": "Lottery ticket", "legs": [leg]},
            {"name": "Bold 10", "legs": [dict(leg)]},
        ]}
        report = gp.assess_board(verdicts=verdicts, slips=slips)
        counts = report["counts"]
        self.assertEqual(counts["selected_picks"], 1)
        self.assertEqual(counts["slip_leg_instances"], 2)
        self.assertEqual(counts["assessed_instances"], 3)
        self.assertEqual(counts["unique_picks"], 1)
        self.assertEqual(counts["gradeable_instances"], 3)
        self.assertEqual(counts["skipped_no_bet"], 1)
        self.assertEqual(report["rows"][0]["occurrences"], 3)
        self.assertEqual(
            report["rows"][0]["sources"],
            ["selection", "slip:Lottery ticket", "slip:Bold 10"])

    def test_malformed_slip_leg_blocks_by_name(self):
        slips = {"slips": [{"name": "Bold 10",
                             "legs": ["sr:match:bare"]}]}
        report = gp.assess_board(verdicts=[], slips=slips)
        self.assertEqual(report["counts"]["malformed_hard_incidents"], 1)
        self.assertFalse(report["booking_allowed_by_grading"])
        self.assertIn("Bold 10", report["rows"][0]["label"])

    def test_metadata_list_skipped_and_bare_leg_resolves(self):
        slips = {
            "top_10": {"legs": ["sr:match:77867122"]},
            "corrections_applied": ["recomputed edges", "dropped one"],
            "date": "2026-12-25",
        }
        report = gp.assess_board(verdicts=[selection()], slips=slips)
        self.assertEqual(report["counts"]["slip_leg_instances"], 1)
        self.assertEqual(report["counts"]["assessed_instances"], 2)
        self.assertEqual(report["counts"]["gradeable_instances"], 2)
        self.assertTrue(report["booking_allowed_by_grading"])

    def test_validator_names_unmapped_and_labels_known(self):
        verdicts = {"verdicts": [
            selection(eventId="sr:match:3",
                      market="Invented Market Zebra",
                      market_family="unmapped", outcome="Yes"),
            selection(eventId="sr:match:2", market="Player Shots",
                      market_family="player_props",
                      outcome="Some Player", specifier="total=1.5"),
        ]}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "verdicts.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(verdicts, handle)
            proc = subprocess.run(
                [sys.executable, os.path.join(FILES, "validate_board.py"),
                 path],
                capture_output=True, text=True, timeout=120)
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 1)
        self.assertIn("R34", output)
        self.assertIn("hard incident", output)
        self.assertIn("known not gradeable", output)
        self.assertIn("Grading preflight counted", output)

    def test_half_count_basis_not_invented_by_probe(self):
        picks = [
            selection(eventId="sr:match:11", market="Total Corners",
                      market_family="corners", outcome="Over 8.5",
                      specifier="total=8.5"),
            selection(eventId="sr:match:12",
                      market="1st Half - Total Corners",
                      market_family="corners", outcome="Over 3.5",
                      specifier="total=3.5"),
            selection(eventId="sr:match:13",
                      market="2nd Half - Total Corners",
                      market_family="corners", outcome="Over 3.5",
                      specifier="total=3.5"),
            selection(eventId="sr:match:14", market="Total Cards",
                      market_family="cards_shots_fouls_offsides",
                      outcome="Over 3.5", specifier="total=3.5"),
            selection(eventId="sr:match:15",
                      market="1st Half - Total Cards",
                      market_family="cards_shots_fouls_offsides",
                      outcome="Over 1.5", specifier="total=1.5"),
            selection(eventId="sr:match:16",
                      market="2nd Half - Total Cards",
                      market_family="cards_shots_fouls_offsides",
                      outcome="Over 1.5", specifier="total=1.5"),
        ]
        report = gp.assess_board(verdicts=picks)
        by_event = {row["pick"]["eventId"]: row["status"]
                    for row in report["rows"]}
        self.assertEqual(by_event["sr:match:11"], "gradeable")
        self.assertEqual(by_event["sr:match:14"], "gradeable")
        for event in ("sr:match:12", "sr:match:13",
                      "sr:match:15", "sr:match:16"):
            self.assertEqual(by_event[event], "known_not_gradeable",
                             event)
        self.assertTrue(report["booking_allowed_by_grading"])

    def test_malformed_record_refusals_block_booking(self):
        picks = [
            selection(eventId="sr:match:21", market="Over/Under",
                      market_family="totals", outcome="Over 2.5",
                      specifier=None),
            selection(eventId="sr:match:22", market="1X2",
                      market_family="1x2", outcome="Zebra"),
            selection(eventId="sr:match:23", market="Asian Handicap",
                      market_family="asian_handicap", outcome="Home",
                      specifier=None),
        ]
        report = gp.assess_board(verdicts=picks)
        self.assertEqual(report["counts"]["known_not_gradeable"], 0)
        self.assertEqual(report["counts"]["malformed_hard_incidents"], 3)
        self.assertFalse(report["booking_allowed_by_grading"])
        for row in report["rows"]:
            self.assertIn("record", row["label"])
            self.assertIn("must not be dropped", row["label"])

    def test_combo_shape_is_known_missing_basis_not_malformed(self):
        row = selection(market="Over/Under & GG/NG",
                        market_family="btts",
                        outcome="Over 2.5 & Yes",
                        specifier="total=2.5")
        report = gp.assess_board(verdicts=[row])
        self.assertEqual(report["rows"][0]["status"],
                         "known_not_gradeable")
        self.assertTrue(report["booking_allowed_by_grading"])
        self.assertIn("semantics not proven",
                      report["rows"][0]["missing_basis"])

    def test_nested_arbiter_final_is_signed_identity(self):
        row = selection()
        row["arbiter"] = {"mode": "live", "final_pick": {
            "market": "Invented Market Zebra",
            "market_family": "unmapped", "outcome": "Yes",
            "specifier": None, "odds": 2.0}}
        report = gp.assess_board(verdicts=[row])
        self.assertEqual(report["counts"]["unmapped_hard_incidents"], 1)
        self.assertFalse(report["booking_allowed_by_grading"])
        self.assertIn("Invented Market Zebra",
                      report["rows"][0]["label"])
        self.assertIn("diverge", report["rows"][0]["label"])

    def test_malformed_containers_fail_closed(self):
        for verdicts, slips in (
                ("not a list", None),
                ([selection(), "not a record"], None),
                ([], {"slips": "not a list"}),
                ({"verdicts": "not a list"}, None)):
            report = gp.assess_board(verdicts=verdicts, slips=slips)
            self.assertFalse(report["booking_allowed_by_grading"],
                             (verdicts, slips))
            self.assertGreaterEqual(
                report["counts"]["malformed_hard_incidents"], 1)
        report = gp.assess_board(
            verdicts=[selection(), "not a record",
                      selection(eventId="sr:match:9",
                                verdict="NO_BET", market=None,
                                outcome=None)])
        counts = report["counts"]
        self.assertEqual(counts["input_verdict_records"], 3)
        self.assertEqual(
            counts["selected_picks"] + counts["skipped_no_bet"]
            + counts["malformed_verdict_records"], 3)

    def test_distinct_malformed_legs_stay_distinct(self):
        slips = {"slips": [{"name": "Bold 10", "legs": [
            "sr:match:bare-one", "sr:match:bare-two"]}]}
        report = gp.assess_board(verdicts=[], slips=slips)
        self.assertEqual(report["counts"]["unique_picks"], 2)
        self.assertEqual(report["counts"]["malformed_hard_incidents"], 2)
        labels = " ".join(row["label"] for row in report["rows"])
        self.assertIn("bare-one", labels)
        self.assertIn("bare-two", labels)

    def test_fifty_nine_selections_with_slip_repetition(self):
        verdicts = [selection(eventId="sr:match:%d" % number)
                    for number in range(59)]
        legs = [{key: row[key] for key in (
            "eventId", "home", "away", "market", "market_family",
            "outcome", "specifier", "odds")} for row in verdicts]
        slips = {"slips": [
            {"name": "Lottery ticket", "legs": legs[:40]},
            {"name": "Bold 10", "legs": legs[:10]},
        ]}
        report = gp.assess_board(verdicts=verdicts, slips=slips)
        counts = report["counts"]
        self.assertEqual(counts["selected_picks"], 59)
        self.assertEqual(counts["slip_leg_instances"], 50)
        self.assertEqual(counts["assessed_instances"], 109)
        self.assertEqual(counts["unique_picks"], 59)
        self.assertEqual(counts["gradeable_instances"], 109)

    def test_huge_market_echo_bounded_with_full_length_named(self):
        huge = "Z" * 100000
        pick = selection(eventId="sr:match:31", market=huge,
                         market_family="unmapped", outcome="Yes")
        report = gp.assess_board(verdicts=[pick])
        row = report["rows"][0]
        self.assertEqual(row["status"], "unmapped_hard_incident")
        self.assertIn("100000", row["label"])
        self.assertNotIn("Z" * 1000, row["label"])
        self.assertLess(len(row["label"]), 3000)
        self.assertLess(len(json.dumps(report)), 10000)
        lines = gp.format_lines(report)
        self.assertLess(max(len(line) for line in lines), 3000)

    def test_huge_label_fields_bounded_and_lawful_unchanged(self):
        lawful = gp.assess_board(verdicts=[selection(
            eventId="sr:match:3", market="Invented Market Zebra",
            market_family="unmapped", outcome="Yes")])["rows"][0]
        self.assertIn("market 'Invented Market Zebra'", lawful["label"])
        self.assertNotIn("echo bounded", lawful["label"])
        huge = "Y" * 5000
        pick = selection(eventId=huge, home=huge, away=huge,
                         market="Invented Market Zebra",
                         market_family="unmapped", outcome=huge,
                         specifier=huge)
        row = gp.assess_board(verdicts=[pick])["rows"][0]
        self.assertIn("5000", row["label"])
        self.assertNotIn("Y" * 1000, row["label"])
        self.assertLess(len(row["label"]), 3000)

    def test_huge_non_record_leg_echo_bounded(self):
        report = gp.assess_board(verdicts=["X" * 100000])
        row = report["rows"][0]
        self.assertEqual(row["status"], "malformed_hard_incident")
        self.assertIn("100000", row["label"])
        self.assertNotIn("X" * 1000, row["label"])
        self.assertLess(len(json.dumps(report)), 10000)

    def test_huge_integer_shapes_named_not_crashing(self):
        huge = 10 ** 5000
        leg = {key: selection()[key] for key in (
            "eventId", "home", "away", "market", "market_family",
            "outcome", "specifier", "odds")}
        diverged = selection(market=huge)
        diverged["arbiter"] = {"mode": "live", "final_pick": {
            "market": "Invented Market Zebra",
            "market_family": "unmapped", "outcome": "Yes",
            "specifier": None, "odds": 2.0}}
        cases = (
            ("odds", [selection(odds=-huge)], None),
            ("market", [selection(market=huge)], None),
            ("home", [selection(home=huge)], None),
            ("away outcome specifier",
             [selection(away=huge, outcome=huge, specifier=huge)],
             None),
            ("event", [selection(eventId=huge)], None),
            ("market id", [selection(market_id=huge)], None),
            ("container market", [selection(market=[huge])], None),
            ("divergence", [diverged], None),
            ("verdict", [selection(verdict=huge)], None),
            ("non-record leg", [huge], None),
            ("slip name", [],
             {"slips": [{"name": huge, "legs": [leg]}]}),
            ("slip key", [], {huge: {"legs": [leg]}}),
        )
        for name, verdicts, slips in cases:
            with self.subTest(shape=name):
                report = gp.assess_board(
                    verdicts=verdicts, slips=slips)
                self.assertLess(len(json.dumps(report)), 10000)
                for row in report["rows"]:
                    self.assertLess(len(row["label"]), 3000)
                    for source in row["sources"]:
                        self.assertLess(len(source), 300)
                if name in ("odds", "market",
                            "away outcome specifier",
                            "container market", "divergence",
                            "non-record leg"):
                    self.assertFalse(
                        report["booking_allowed_by_grading"])
                if name == "verdict":
                    self.assertEqual(
                        report["counts"]["skipped_no_bet"], 1)
                elif name not in ("slip name", "slip key"):
                    self.assertIn(
                        "echo bounded",
                        json.dumps(report))

    def test_huge_bytes_bounded_in_report_pick(self):
        pick = selection(market=b"Z" * 50000,
                         market_family="unmapped")
        report = gp.assess_board(verdicts=[pick])
        row = report["rows"][0]
        self.assertIn(row["status"], ("malformed_hard_incident",
                                      "unmapped_hard_incident"))
        self.assertIsInstance(row["pick"]["market"], str)
        self.assertLess(len(row["pick"]["market"]), 300)
        self.assertEqual(
            row["pick_echo_lengths"]["market"], 50000)
        self.assertLess(len(json.dumps(report)), 10000)
        small = gp.assess_board(verdicts=[selection(
            market=b"Invented", market_family="unmapped")])
        self.assertLess(len(json.dumps(small)), 10000)

    def test_distinct_huge_non_record_legs_stay_distinct(self):
        huge = 10 ** 5000
        report = gp.assess_board(verdicts=[huge, huge + 1])
        self.assertEqual(report["counts"]["unique_picks"], 2)
        self.assertEqual(
            report["counts"]["malformed_hard_incidents"], 2)
        self.assertLess(len(json.dumps(report)), 10000)

    def test_non_text_grade_key_bounded_in_report(self):
        for grade_key in (b"G" * 50000, 10 ** 5000):
            with self.subTest(kind=type(grade_key).__name__):
                with unittest.mock.patch.object(
                        gp.grading, "market_grade_key",
                        return_value=grade_key), \
                        unittest.mock.patch.object(
                            gp.grading, "grade_goat_pick",
                            return_value={"outcome": "gradeable"}):
                    report = gp.assess_board(
                        verdicts=[selection()])
                row = report["rows"][0]
                self.assertIsInstance(row["grade_key"], str)
                self.assertLess(len(row["grade_key"]), 300)
                self.assertIn("grade_key_echo_length", row)
                self.assertLess(len(row["label"]), 3000)
                self.assertLess(len(json.dumps(report)), 10000)

    def test_small_integer_and_boolean_echo_unchanged(self):
        row = gp.assess_board(
            verdicts=[selection(odds=0)])["rows"][0]
        self.assertIn("odds 0", row["label"])
        self.assertNotIn("echo bounded", row["label"])
        row = gp.assess_board(
            verdicts=[selection(odds=True)])["rows"][0]
        self.assertIn("odds True", row["label"])
        leg = {key: selection()[key] for key in (
            "eventId", "home", "away", "market", "market_family",
            "outcome", "specifier", "odds")}
        report = gp.assess_board(
            verdicts=[],
            slips={"slips": [{"name": 7, "legs": [leg]}]})
        self.assertEqual(report["rows"][0]["sources"], ["slip:7"])

    def test_odds_none_and_empty_and_verdict_zero_unchanged(self):
        report = gp.assess_board(verdicts=[
            selection(odds=None), selection(odds="")])
        self.assertEqual(report["counts"]["unique_picks"], 2)
        self.assertEqual(report["counts"]["gradeable"], 1)
        self.assertEqual(
            report["counts"]["malformed_hard_incidents"], 1)
        report = gp.assess_board(verdicts=[selection(verdict=0)])
        self.assertEqual(report["counts"]["selected_picks"], 1)
        self.assertEqual(report["counts"]["skipped_no_bet"], 0)

    def test_row_count_bound_blocks_instead_of_unbounded(self):
        rows = [selection(eventId="sr:match:%d" % i) for i in range(5)]
        with unittest.mock.patch.object(
                gp, "MAX_ASSESSED_INSTANCES", 3):
            report = gp.assess_board(verdicts=rows)
        self.assertFalse(report["booking_allowed_by_grading"])
        self.assertEqual(report["counts"]["row_limit_exceeded"], 1)
        self.assertEqual(report["counts"]["row_limit"], 3)
        self.assertLessEqual(report["counts"]["assessed_instances"], 4)
        self.assertLessEqual(len(report["rows"]), 4)
        self.assertTrue(any(
            "row limit" in (row.get("reason") or "")
            for row in report["rows"]))
        leg = {key: selection()[key] for key in (
            "eventId", "home", "away", "market", "market_family",
            "outcome", "specifier", "odds")}
        with unittest.mock.patch.object(
                gp, "MAX_ASSESSED_INSTANCES", 2):
            report = gp.assess_board(
                verdicts=[],
                slips={"slips": [{"name": "x", "legs": [leg] * 5}]})
        self.assertFalse(report["booking_allowed_by_grading"])
        self.assertEqual(report["counts"]["row_limit_exceeded"], 1)
        self.assertLessEqual(report["counts"]["assessed_instances"], 3)

    def test_slip_entry_scan_bound_blocks_empty_entries(self):
        # Empty slips yield no legs, so the assessed row bound in
        # assess_board never sees them. The entry scan itself must
        # stop at the bound and block instead of scanning forever.
        empty = [{"name": "x", "legs": []} for _ in range(10)]
        with unittest.mock.patch.object(
                gp, "MAX_ASSESSED_INSTANCES", 3):
            report = gp.assess_board(
                verdicts=[], slips={"slips": empty})
        self.assertFalse(report["booking_allowed_by_grading"])
        self.assertEqual(report["counts"]["row_limit_exceeded"], 1)
        self.assertTrue(any(
            "row limit" in (row.get("reason") or "")
            for row in report["rows"]))
        # The bare list shape and the category mapping shape with a
        # huge metadata list are bounded the same way.
        with unittest.mock.patch.object(
                gp, "MAX_ASSESSED_INSTANCES", 3):
            report = gp.assess_board(verdicts=[], slips=empty)
        self.assertFalse(report["booking_allowed_by_grading"])
        self.assertEqual(report["counts"]["row_limit_exceeded"], 1)
        with unittest.mock.patch.object(
                gp, "MAX_ASSESSED_INSTANCES", 3):
            report = gp.assess_board(
                verdicts=[], slips={"note": ["free text"] * 10})
        self.assertFalse(report["booking_allowed_by_grading"])
        self.assertEqual(report["counts"]["row_limit_exceeded"], 1)
        # Empty slips at or under the bound stay lawful and clean.
        with unittest.mock.patch.object(
                gp, "MAX_ASSESSED_INSTANCES", 3):
            report = gp.assess_board(
                verdicts=[], slips={"slips": empty[:3]})
        self.assertTrue(report["booking_allowed_by_grading"])
        self.assertEqual(report["counts"]["row_limit_exceeded"], 0)

    def test_manifest_carries_preflight_module(self):
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as handle:
            manifest = json.load(handle)
        listed = (manifest.get("modules") or []) + (
            manifest.get("import_closure") or [])
        self.assertIn("grading_preflight.py", listed)
        self.assertEqual(listed.count("grading_preflight.py"), 1)


if __name__ == "__main__":
    unittest.main()
