"""Empty-majority core gate, Peter decision 23 Dec 2026 18:22 WAT.

Twenty-six active categories since Peter 28 Dec 2026 Best 40
five joined optional: thirteen core, thirteen optional and
overlap exempt, six retired. One empty slip must not withhold a
board. Optional slips must neither rescue nor sink the core.
Feasibility is recomputed from the frozen lawful pool, never from
builder reason text.
"""
import json
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import arbiter_slips  # noqa: E402
import board_presentation  # noqa: E402
import book_slips_api  # noqa: E402
import empty_majority_gate as gate  # noqa: E402
import exposure_cap  # noqa: E402
import run_checklist  # noqa: E402
import slip_builder  # noqa: E402
from postbooking_quality import assess_postbooking  # noqa: E402


def leg(i, odds=1.5):
    return {"eventId": "sr:match:%d" % i, "odds": odds,
            "market": "Over/Under", "outcome": "Over 1.5",
            "p_model_pct": 80.0, "confidence": 80.0}


def rows(filled=(), empty_reasons=None):
    filled = set(filled)
    reasons = empty_reasons or {}
    out = []
    for name in gate.CORE_CATEGORIES + gate.OPTIONAL_CATEGORIES:
        is_filled = name in filled
        out.append({
            "category": name, "name": name,
            "legs": [leg(1)] if is_filled else [],
            "combined_odds": (gate.TARGET_ODDS.get(name, 1.5)
                              if is_filled else None),
            "singles": ([{"legs": [leg(1)]}]
                        if name == "singles_basket" and is_filled
                        else []),
            "empty_reason": (None if is_filled else
                             reasons.get(name, "no lawful leg today")),
            "qualified": 0,
        })
    return out


def doc(filled=(), board_type="main", eligible=30, pool=None,
        extra_rows=(), empty_reasons=None):
    return {
        "board_type": board_type,
        "empty_majority_gate": {
            "board_type": board_type,
            "config_version": gate.CONFIG_VERSION,
            "eligible_selection_count": eligible,
            "lawful_clean_pool_size": eligible,
            "lawful_pool": pool or {},
        },
        "slips": rows(filled, empty_reasons) + list(extra_rows),
    }


def feasible_pool():
    pool = {}
    for name in gate.CORE_CATEGORIES:
        pool[name] = [leg(i, 1.5) for i in range(1, 31)]
    pool["three_odds"] = [leg(i, 1.45) for i in range(1, 8)]
    return pool


class ClassificationTest(unittest.TestCase):
    def test_config_has_twenty_six_active_and_six_retired(self):
        # Test-change-reason: Peter 28 Dec 2026 Best 40 five
        # joined the optional class, 21 active became 26.
        cfg = slip_builder.load_config(
            os.path.join(STAGE, "slips_config.json"))
        self.assertEqual(len(cfg["approved_slips"]), 26)
        self.assertEqual(
            {c["name"] for c in cfg["categories"]
             if c.get("gate_class") == "core"},
            set(gate.CORE_CATEGORIES))
        self.assertEqual(
            {c["name"] for c in cfg["categories"]
             if c.get("gate_class") == "optional"},
            set(gate.OPTIONAL_CATEGORIES))
        retired = {c["name"]: c for c in cfg["retired_categories"]}
        for name in gate.RETIRED_CATEGORIES:
            self.assertIn(name, retired)
            self.assertIn("23 Dec 2026", retired[name]["retired_reason"])
            self.assertNotIn(name, cfg["approved_slips"])
        spec = cfg["global"]["empty_majority_gate"]
        self.assertEqual(spec["version"], gate.CONFIG_VERSION)
        self.assertEqual(spec["core"], list(gate.CORE_CATEGORIES))
        self.assertEqual(spec["optional"],
                         list(gate.OPTIONAL_CATEGORIES))
        self.assertEqual(spec["retired"],
                         list(gate.RETIRED_CATEGORIES))
        corners = next(c for c in cfg["categories"]
                       if c["name"] == "corners_10")
        self.assertEqual(corners["display"], "Corners Rush 10")

    def test_presentation_order_has_only_active_categories(self):
        self.assertEqual(
            set(board_presentation.SLIP_PRESENTATION_ORDER),
            set(gate.CORE_CATEGORIES + gate.OPTIONAL_CATEGORIES))
        self.assertEqual(
            board_presentation.slip_display_name(
                "corners_10", "Corners 10"),
            "Corners Rush 10")


class GateRuleTest(unittest.TestCase):
    def test_one_empty_core_passes_with_all_optional_empty(self):
        filled = [n for n in gate.CORE_CATEGORIES
                  if n != "goal_rush"]
        result = gate.assess(
            doc(filled, pool=feasible_pool()), stage="prebooking")
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["empty_core"], ["goal_rush"])
        # Test-change-reason: thirteen optional since
        # Peter 28 Dec 2026 Best 40 five.
        self.assertEqual(len(result["optional_empty"]), 13)

    def test_optional_full_and_collapsed_core_is_information(self):
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Empty majority withholds nothing and
        # prints as a warning with counts.
        filled = list(gate.CORE_CATEGORIES[:6]) + \
            list(gate.OPTIONAL_CATEGORIES)
        result = gate.assess(
            doc(filled, pool=feasible_pool()), stage="prebooking")
        self.assertTrue(result["passed"], result["failures"])
        self.assertTrue(any("empty majority" in w
                            for w in result["warnings"]))

    def test_adding_optional_categories_changes_nothing(self):
        filled = list(gate.CORE_CATEGORIES)
        base = gate.assess(doc(filled, pool=feasible_pool()),
                           stage="prebooking")
        extra = [{"category": "extra_optional_%d" % i,
                  "name": "extra", "legs": [],
                  "empty_reason": "none"} for i in range(10)]
        cfg = {"global": {"empty_majority_gate": {
            "version": gate.CONFIG_VERSION,
            "core": list(gate.CORE_CATEGORIES),
            "optional": list(gate.OPTIONAL_CATEGORIES) + [
                r["category"] for r in extra],
            "retired": list(gate.RETIRED_CATEGORIES)}}}
        changed = gate.assess(
            doc(filled, pool=feasible_pool(), extra_rows=extra),
            stage="prebooking", config=cfg)
        self.assertEqual(base["passed"], changed["passed"])
        self.assertEqual(base["feasible_core"],
                         changed["feasible_core"])

    def test_missing_duplicate_unknown_and_retired_rows_fail(self):
        filled = list(gate.CORE_CATEGORIES)
        missing = doc(filled, pool=feasible_pool())
        missing["slips"] = [r for r in missing["slips"]
                            if r["category"] != "goal_rush"]
        result = gate.assess(missing, stage="prebooking")
        self.assertIn("goal_rush", result["empty_core"])
        for extra in (
                {"category": "goal_rush", "legs": [leg(2)]},
                {"category": "made_up", "legs": [leg(2)]},
                {"category": "top_3_slip_score", "legs": [leg(2)]}):
            result = gate.assess(
                doc(filled, pool=feasible_pool(), extra_rows=[extra]),
                stage="prebooking")
            self.assertFalse(result["passed"], extra)
            self.assertTrue(result["record_defects"], extra)

    def test_singles_basket_counts_once_and_filled(self):
        filled = list(gate.CORE_CATEGORIES)
        board = doc(filled, pool=feasible_pool())
        for row in board["slips"]:
            if row["category"] == "singles_basket":
                row["legs"] = []
                row["singles"] = [{"legs": [leg(9)]}]
        result = gate.assess(board, stage="prebooking")
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["coded_core"].count("singles_basket"), 1)

    def test_false_impossibility_is_rejected_by_recomputation(self):
        pool = feasible_pool()
        pool["bold_20"] = [leg(i, 1.5) for i in range(1, 11)]
        filled = [n for n in gate.CORE_CATEGORIES if n != "bold_20"]
        result = gate.assess(
            doc(filled, pool=pool,
                empty_reasons={"bold_20": "impossible, trust builder"}),
            stage="prebooking")
        self.assertIn("bold_20", result["feasible_core"])
        self.assertNotIn("bold_20", result["impossible_core"])

    def test_true_impossibility_and_plain_arithmetic(self):
        pool = feasible_pool()
        for name in ("bold_10", "bold_20", "long_50", "long_100"):
            pool[name] = [leg(1, 1.1)]
        pool["three_odds"] = [leg(i, 1.1) for i in range(1, 4)]
        filled = [n for n in gate.CORE_CATEGORIES
                  if n not in ("three_odds", "bold_10", "bold_20",
                               "long_50", "long_100", "banker_treble")]
        result = gate.assess(
            doc(filled, board_type="remaining-fixtures", eligible=18,
                pool=pool), stage="prebooking")
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(len(result["feasible_core"]), 8)
        self.assertEqual(result["empty_core"], ["banker_treble"])
        text = " ".join(result["evidence"])
        for phrase in ("remaining-fixtures board", "eligible selection",
                       "lawful clean pool", "feasible core",
                       "impossible core", "coded core", "empty core",
                       "optional empty", "retired categories are absent",
                       "gate result"):
            self.assertIn(phrase, text)

    def test_main_collapse_guard_and_remaining_exemption(self):
        pool = feasible_pool()
        impossible = list(gate.CORE_CATEGORIES[:7])
        for name in impossible:
            pool[name] = []
        filled = [n for n in gate.CORE_CATEGORIES
                  if n not in impossible]
        main = gate.assess(doc(filled, eligible=20, pool=pool),
                           stage="prebooking")
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Main board thinness is information
        # only and withholds nothing.
        self.assertTrue(main["passed"], main["failures"])
        self.assertTrue(any("main board thinness" in w
                            for w in main["warnings"]))
        remaining = gate.assess(
            doc(filled, board_type="remaining-fixtures",
                eligible=20, pool=pool), stage="prebooking")
        self.assertTrue(remaining["passed"], remaining["failures"])

    def test_board_type_change_after_freeze_fails(self):
        board = doc(list(gate.CORE_CATEGORIES), pool=feasible_pool())
        board["board_type"] = "remaining-fixtures"
        result = gate.assess(board, stage="prebooking")
        self.assertFalse(result["passed"])
        self.assertTrue(any("board type" in f
                            for f in result["failures"]))

    def test_absolute_floor_four_coded_core_after_booking(self):
        pool = {name: [] for name in gate.CORE_CATEGORIES}
        for name in gate.CORE_CATEGORIES[:3]:
            pool[name] = [leg(i, 1.5) for i in range(1, 31)]
        pool["three_odds"] = [leg(i, 1.45) for i in range(1, 8)]
        filled = list(gate.CORE_CATEGORIES[:3])
        booking = {"slips": {
            name: {"category": name, "code": "CODE",
                   "booked_legs": [leg(1)], "totalOdds": 3.0}
            for name in filled}}
        result = gate.assess(
            doc(filled, board_type="remaining-fixtures", pool=pool),
            stage="postbooking", booking_doc=booking)
        self.assertFalse(result["passed"])
        self.assertTrue(any("four coded core" in f
                            for f in result["failures"]))

    def test_booking_drops_and_below_half_use_same_denominator(self):
        filled = list(gate.CORE_CATEGORIES)
        board = doc(filled, pool=feasible_pool())
        booking = {"slips": {}}
        for name in filled:
            booking["slips"][name] = {
                "category": name, "code": "CODE",
                "booked_legs": [leg(1)], "totalOdds": 30.0}
        for name in ("bold_10", "bold_20", "long_50", "long_100",
                     "goal_rush", "corners_10", "banker_treble"):
            booking["slips"][name] = {
                "category": name, "code": None, "booked_legs": []}
        booking["slips"]["steady_5"]["totalOdds"] = 2.0
        result = gate.assess(board, stage="postbooking",
                             booking_doc=booking)
        self.assertEqual(len(result["feasible_core"]), 13)
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Steady 5 coded below half its target
        # counts as filled under its achieved name, so seven
        # core categories are empty, the empty majority prints
        # as a warning, and six coded core categories clear
        # the booking proof floor of four.
        self.assertEqual(len(result["empty_core"]), 7)
        self.assertTrue(result["passed"], result["failures"])
        self.assertTrue(any("empty majority" in w
                            for w in result["warnings"]))

    def test_silent_empty_core_and_optional_fail(self):
        filled = [n for n in gate.CORE_CATEGORIES
                  if n != "goal_rush"]
        result = gate.assess(
            doc(filled, pool=feasible_pool(),
                empty_reasons={"goal_rush": "", "halves_10": ""}),
            stage="prebooking")
        self.assertFalse(result["passed"])
        joined = " ".join(result["failures"])
        self.assertIn("goal_rush", joined)
        self.assertIn("halves_10", joined)

    def test_checklist_uses_shared_gate(self):
        filled = [n for n in gate.CORE_CATEGORIES
                  if n != "goal_rush"]
        status, evidence = run_checklist.empty_slip_check(
            doc(filled, pool=feasible_pool()))
        self.assertEqual(status, "PASS", evidence)
        self.assertIn("feasible core", evidence)


class OverlapExemptionTest(unittest.TestCase):
    def test_optional_exempt_and_overlap_report_only(self):
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. The core overlap cap binds nothing.
        cfg = {"global": {"overlap_cap": {"cap": 3}},
               "categories": [
                   {"name": name,
                    "build": {"kind": "top_n", "n": 3,
                              "min_legs": 3, "pool": "eligible"}}
                   for name in (
                       "steady_5", "bold_10", "goal_rush",
                       "corners_10", "halves_10", "value_picks",
                       "clean_sheet", "ev_plus_six")]}
        built = {name: {"legs": [leg(1), leg(2), leg(3)]}
                 for name in (
                     "steady_5", "bold_10", "goal_rush", "corners_10",
                     "halves_10", "value_picks", "clean_sheet",
                     "ev_plus_six")}
        slip_builder.apply_overlap_cap(built, cfg)
        for name in ("halves_10", "value_picks", "clean_sheet",
                     "ev_plus_six"):
            self.assertEqual(len(built[name]["legs"]), 3, name)
        counts = exposure_cap.appearance_counts(built)
        self.assertGreater(max(counts.values()), 3)
        self.assertEqual(
            built["steady_5"]["overlap_report"]["removals"], 0)
        self.assertEqual(
            exposure_cap.OVERLAP_EXEMPT,
            frozenset(gate.OPTIONAL_CATEGORIES) |
            {"lottery_ticket", "singles_basket"})

    def test_optional_cannot_starve_core_reserve(self):
        cfg = {"global": {"overlap_cap": {"cap": 3}},
               "categories": [
                   {"name": "banker_treble",
                    "build": {"kind": "top_n", "n": 3,
                              "min_legs": 3, "pool": "eligible"}},
                   {"name": "halves_10",
                    "build": {"kind": "top_n", "n": 10,
                              "min_legs": 10, "pool": "eligible"}}]}
        built = {
            "halves_10": {"legs": [leg(i) for i in range(1, 11)]},
            "banker_treble": {"legs": [leg(1), leg(2), leg(3)]},
        }
        slip_builder.apply_overlap_cap(built, cfg)
        self.assertEqual(len(built["banker_treble"]["legs"]), 3)
        self.assertEqual(len(built["halves_10"]["legs"]), 10)


class HistoricalReplayTest(unittest.TestCase):
    def _load(self, folder):
        path = os.path.expanduser(
            "~/workspace/daily-runs/%s/slips.json" % folder)
        if not os.path.exists(path):
            self.skipTest("historical slips file absent: " + path)
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def test_revised_replay_new_active_set(self):
        board = self._load("2026-12-23-revised")
        result = gate.assess(board, stage="prebooking",
                             historical=True,
                             board_type="remaining-fixtures",
                             eligible_count=18)
        self.assertEqual(result["historical_retired_rows"],
                         ["non_under_three", "plus_line_away_five",
                          "top_3_slip_score", "top_5_slip_score",
                          "top_8_slip_score", "verified_three"])
        self.assertNotIn("top_3_slip_score", result["feasible_core"])
        # No frozen lawful pool exists on the historical file, so
        # no impossibility is invented and every core stays in
        # the denominator. Six core rows were empty.
        self.assertEqual(len(result["feasible_core"]), 13)
        self.assertEqual(len(result["empty_core"]), 6)
        self.assertTrue(result["passed"], result["failures"])

    def test_fresh_replay_still_withholds_on_other_quality(self):
        board = self._load("2026-12-23-fresh")
        result = gate.assess(board, stage="prebooking",
                             historical=True, board_type="main",
                             eligible_count=47)
        self.assertEqual(len(result["feasible_core"]), 13)
        # Postbooking quality remains the fresh board failure:
        # booked coverage and below-half named slips, judged in
        # the existing postbooking suite. Empty majority alone
        # is not asked to carry every quality job.
        self.assertLessEqual(len(result["empty_core"]) * 2,
                             len(result["feasible_core"]))


class SurfaceRegressionTest(unittest.TestCase):
    def test_arbiter_builder_has_only_active_board_categories(self):
        definitions = arbiter_slips.definitions()
        board = [d for d in definitions if d["gate_class"] != "special"]
        # Test-change-reason: twenty-six active since
        # Peter 28 Dec 2026 Best 40 five.
        self.assertEqual(len(board), 26)
        self.assertEqual({d["key"] for d in board
                          if d["gate_class"] == "core"},
                         set(gate.CORE_CATEGORIES))
        self.assertEqual({d["key"] for d in board
                          if d["gate_class"] == "optional"},
                         set(gate.OPTIONAL_CATEGORIES))
        self.assertTrue(set(gate.RETIRED_CATEGORIES).isdisjoint(
            d["key"] for d in definitions))
        corners = next(d for d in board if d["key"] == "corners_10")
        self.assertEqual(corners["display"], "Corners Rush 10")

    def test_arbiter_optional_allocation_after_core_and_exempt(self):
        tags = ["singles", "over_1_5", "goals", "corners", "lottery",
                "paired_scoring", "halves", "clean_sheet_yes",
                "value", "ev_plus", "nonsenior", "overnight", "xg"]
        picks = [{
            "source": "arbiter_final", "event_id": "sr:match:%d" % i,
            "market": "Over/Under", "outcome": "Over 1.5",
            "specifier": "total=1.5", "odds": 1.45,
            "probability": 0.75, "lower_bound_ev": 0.0,
            "slip_score": 100 - i, "tags": tags,
        } for i in range(1, 16)]
        slips = {row["key"]: row
                 for row in arbiter_slips.build_slips(picks)}
        self.assertTrue(set(gate.RETIRED_CATEGORIES).isdisjoint(slips))
        self.assertTrue(slips["three_odds"]["legs"])
        self.assertTrue(slips["lottery_ticket"]["legs"])
        self.assertTrue(slips["halves_10"]["legs"])

    def test_exact_duplicate_optional_mints_no_duplicate(self):
        built = {
            "goal_rush": {"legs": [leg(1), leg(2)], "notes": []},
            "halves_10": {"legs": [leg(2), leg(1)], "notes": []},
        }
        pairs = slip_builder.apply_exact_duplicate_dedup(built)
        self.assertEqual(pairs, [("halves_10", "goal_rush")])
        self.assertEqual(built["halves_10"]["legs"], [])
        self.assertIn("identical leg set",
                      built["halves_10"]["empty_reason"])

    def test_booker_refuses_retired_and_unknown_on_new_board(self):
        cfg = slip_builder.load_config(
            os.path.join(STAGE, "slips_config.json"))
        board = doc(list(gate.CORE_CATEGORIES), pool=feasible_pool())
        for category in ("verified_three", "made_up_category"):
            with self.assertRaises(ValueError):
                book_slips_api.booking_order_slips(
                    [{"category": category, "legs": [leg(1)]}],
                    cfg, board)
        ordered = book_slips_api.booking_order_slips(
            [{"category": name, "legs": [leg(1)]}
             for name in reversed(
                 gate.CORE_CATEGORIES + gate.OPTIONAL_CATEGORIES)],
            cfg, board)
        self.assertEqual([row["category"] for row in ordered[:2]],
                         ["three_odds", "lottery_ticket"])
        # Test-change-reason: thirteen optional since
        # Peter 28 Dec 2026 Best 40 five.
        self.assertEqual(
            {row["category"] for row in ordered[-13:]},
            set(gate.OPTIONAL_CATEGORIES))

    def test_early_board_honest_empty_not_main(self):
        board = {
            "board_type": "early",
            "empty_majority_gate": {
                "board_type": "early",
                "config_version": gate.CONFIG_VERSION,
                "eligible_selection_count": 4,
                "lawful_clean_pool_size": 4,
                "lawful_pool": {},
            },
            "slips": [
                {"category": "overnight", "legs": [leg(1)]},
                {"category": "nonsenior", "legs": [],
                 "empty_reason": "no lawful non-senior leg",
                 "qualified": 0},
            ],
        }
        result = gate.assess(board, stage="prebooking")
        self.assertTrue(result["passed"], result["failures"])
        self.assertIn("early board", " ".join(result["warnings"]))

    def test_reclassification_cannot_apply_backwards(self):
        retired_row = {"category": "verified_three",
                       "legs": [leg(2)]}
        old = doc(list(gate.CORE_CATEGORIES), pool=feasible_pool(),
                  extra_rows=[retired_row])
        old["empty_majority_gate"]["config_version"] = "older-version"
        old_result = gate.assess(old, stage="prebooking")
        self.assertTrue(old_result["passed"], old_result["failures"])
        self.assertEqual(old_result["historical_retired_rows"],
                         ["verified_three"])
        current = doc(list(gate.CORE_CATEGORIES),
                      pool=feasible_pool(),
                      extra_rows=[retired_row])
        current_result = gate.assess(
            current, stage="prebooking", historical=True)
        self.assertFalse(current_result["passed"])
        self.assertTrue(current_result["record_defects"])

    def test_remaining_banner_names_impossible_and_no_trial_claim(self):
        import build_report
        pool = feasible_pool()
        pool["three_odds"] = [leg(i, 1.1) for i in range(1, 4)]
        pool["bold_20"] = [leg(1, 1.1)]
        filled = [name for name in gate.CORE_CATEGORIES
                  if name not in ("three_odds", "bold_20")]
        board = doc(filled, board_type="remaining-fixtures",
                    eligible=18, pool=pool)
        banner = build_report.remaining_fixtures_banner_html(
            board["slips"], board["empty_majority_gate"])
        self.assertIn("Remaining fixtures board", banner)
        self.assertIn("three_odds", banner)
        self.assertIn("bold_20", banner)
        self.assertIn("makes no Free Trial claim", banner)
        self.assertIn("reveal is not used", banner)


if __name__ == "__main__":
    unittest.main()
