"""Oracle native chosen population producer, 29 Dec 2026.

Plumbing only: imported analyse_fixture chosen leg and analysed
legs carried unchanged, identity stamped, banned and simulated
named out, no booking, chance never mapped from Arbiter.
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import oracle_native_chosen as producer  # noqa: E402
import oracle_native_slips as native  # noqa: E402


def leg(**kw):
    base = {"eventId": "sr:match:1", "key": "k1", "odds": 1.8,
            "mid": "18", "story": "GOALS", "p_stats": 0.71,
            "p_stats_win": 0.71, "p_stats_push": 0.0,
            "p_fair": 0.55, "delta_p": 0.16, "data_tier": 0,
            "played_min": 9,
            "book_as": {"market_name": "Over/Under",
                        "specifier": "total=2.5",
                        "selection_desc": "Over 2.5"}}
    base.update(kw)
    return base


def fixture(**kw):
    base = {"event_id": "sr:match:1", "home": "Hull City",
            "away": "Leeds United", "league": "Championship",
            "kickoff_wat": "2026-12-29 20:30"}
    base.update(kw)
    return base


def result(**kw):
    base = {"status": "pick", "chosen": leg(), "legs": [leg()],
            "fixture_class": "senior", "live_stories": ["GOALS"]}
    base.update(kw)
    return base


class ProducerTest(unittest.TestCase):
    def run_pop(self, fixtures, results):
        return producer.produce(
            fixtures, 0, runner=lambda f, now: results)

    def test_native_chosen_carried_unchanged_identity_stamped(self):
        pop = self.run_pop([fixture()], [result()])
        self.assertEqual(pop["census"]["chosen"], 1)
        chosen = pop["chosen"][0]
        self.assertEqual(chosen["p_stats"], 0.71)
        self.assertEqual(chosen["fixture"], "Hull City v Leeds United")
        self.assertEqual(chosen["ko"], "2026-12-29 20:30")
        self.assertTrue(chosen["senior"])
        self.assertIn("native stats story", chosen["chance_provenance"])
        self.assertEqual(pop["legs_all"][0]["p_stats"], 0.71)
        self.assertEqual(pop["live_stories"], ["GOALS"])

    def test_population_feeds_native_categories_and_ladder(self):
        pop = self.run_pop([fixture()], [result()])
        entries = native.build_native_categories(
            pop["chosen"], legs_all=pop["legs_all"],
            nonsenior_chosen=pop["nonsenior_chosen"])
        kinds = {e["category"] for e in entries}
        self.assertIn("STATS_BEST", kinds)
        self.assertIn("LADDER_OVER25", kinds)
        ladder = next(e for e in entries
                      if e["category"] == "LADDER_OVER25")
        self.assertNotIn("not supplied", ladder["empty_reason"] or "")

    def test_no_pick_named_with_oracle_reason(self):
        pop = self.run_pop([fixture()], [result(
            chosen=None, legs=[], no_bet_reason="insufficient stats")])
        self.assertEqual(pop["census"]["chosen"], 0)
        self.assertEqual(pop["no_pick"][0]["reason"],
                         "insufficient stats")

    def test_banned_direction_and_missing_chance_excluded(self):
        banned = leg(book_as={"market_name": "Over/Under",
                              "specifier": "total=2.5",
                              "selection_desc": "Under 2.5"})
        pop = self.run_pop([fixture()], [result(chosen=banned)])
        self.assertEqual(pop["census"]["chosen"], 0)
        self.assertIn("banned direction", pop["excluded"][0]["reason"])
        pop = self.run_pop([fixture()],
                           [result(chosen=leg(p_stats=None))])
        self.assertIn("no p_stats", pop["excluded"][0]["reason"])

    def test_duplicate_and_missing_identity_refused(self):
        pop = self.run_pop([fixture(), fixture()],
                           [result(), result()])
        self.assertEqual(pop["census"]["chosen"], 1)
        self.assertIn("duplicate", pop["excluded"][0]["reason"])
        pop = self.run_pop([fixture(event_id="")], [result()])
        self.assertIn("missing eventId", pop["excluded"][0]["reason"])

    def test_nonsenior_split(self):
        pop = self.run_pop([fixture()],
                           [result(fixture_class="development")])
        self.assertEqual(pop["census"]["nonsenior_chosen"], 1)
        self.assertEqual(pop["census"]["senior_chosen"], 0)

    def test_artefact_generation_stamp_and_native_provenance(self):
        pop = self.run_pop([fixture()], [result()])
        art = producer.build_artefact(pop, generation_id="gen-29")
        self.assertEqual(art["generation_id"], "gen-29")
        self.assertIn("native stats story",
                      art["population_provenance"])
        self.assertFalse(art["booking_eligible"])
        self.assertEqual(art["census"]["chosen"], 1)
        self.assertTrue(art["categories"])
        for entry in art["categories"]:
            # Families 1 and 2 emit built, Peter 1 Jan 2027:
            # only a bookable family row stays eligible.
            if entry.get("state") == "bookable":
                self.assertTrue(entry["booked_surface"])
                self.assertTrue(entry["booking_eligible"])
            else:
                self.assertFalse(entry["booked_surface"])
                self.assertFalse(entry["booking_eligible"])
            self.assertIn("native stats story",
                          entry["chance_provenance"])
            self.assertNotIn("mapped Arbiter finals",
                             entry["print_population_reason"])
        missing = producer.build_artefact(pop)
        self.assertIsNone(missing["generation_id"])

    def test_mapped_population_refused_by_artefact_builder(self):
        pop = self.run_pop([fixture()], [result()])
        mapped = copy.deepcopy(pop)
        mapped["schema"] = "mapped-arbiter-population"
        mapped["provenance"] = (
            "arbiter_final_confidence_mapped, not native stats "
            "story chance")
        for leg_row in mapped["chosen"] + mapped["legs_all"]:
            leg_row["chance_provenance"] = mapped["provenance"]
        with self.assertRaises(ValueError):
            producer.build_artefact(mapped, generation_id="gen-29")
        # Exact schema and population stamps cannot launder a
        # mapped leg chance either.
        laundered = copy.deepcopy(pop)
        laundered["chosen"][0]["chance_provenance"] = (
            "arbiter_final_confidence_mapped")
        with self.assertRaises(ValueError):
            producer.build_artefact(laundered, generation_id="gen-29")

    def test_native_categories_exact_provenance_only(self):
        pop = self.run_pop([fixture()], [result()])
        mapped = copy.deepcopy(pop["chosen"])
        for leg_row in mapped:
            leg_row["chance_provenance"] = (
                "arbiter_final_confidence_mapped, not native "
                "stats story chance")
        for provenance in ("anything truthy", producer.PROVENANCE):
            entries = native.build_native_categories(
                mapped, legs_all=mapped,
                population_provenance=provenance)
            for entry in entries:
                self.assertNotEqual(
                    entry.get("chance_provenance"),
                    producer.PROVENANCE)
                self.assertIn("mapped Arbiter finals",
                              entry["print_population_reason"])

    def test_producer_exception_text_never_enters_artefact(self):
        import arbiter_producers
        import build_report
        secret = "secret-shaped-value-must-not-ship"
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(build_report, "BASE", tmp), \
                    mock.patch.object(
                        arbiter_producers, "build_bucket",
                        side_effect=RuntimeError(secret)):
                path = build_report._write_oracle_native_held_artefact(
                    [], generation_id="gen-29",
                    events=[fixture()], now_ts=0)
            with open(path) as handle:
                artefact = json.load(handle)
        self.assertNotIn(secret, json.dumps(artefact))
        self.assertEqual(
            artefact["native_producer_error"],
            "RuntimeError: native producer failed; detail in "
            "local logs only")

    def test_board_generation_wiring_named(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "build_report.py")
        with open(path) as handle:
            src = handle.read()
        self.assertIn("oracle_native_chosen.produce", src)
        self.assertIn("oracle_native_chosen.build_artefact", src)
        self.assertIn("events=events", src)
        self.assertIn("native_producer_error", src)

    def test_adapter_runner_returns_legs(self):
        with open(os.path.join(os.path.dirname(__file__), "..",
                               "oracle_adapter.py")) as handle:
            src = handle.read()
        self.assertIn('"legs": _jsonable(analysis.get("legs")', src)
        self.assertIn('"live_stories": list(live)', src)


if __name__ == "__main__":
    unittest.main()
