"""Lane 269: lane 249 review probes must fail closed.

Halt held. Nothing here books, sends or generates a shippable
board. The held native artefact is printed, never booked, until
Peter rulings are recorded as ruling input.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import oracle_native_slips as native
import release_gate_composition as comp
import run_manifest
import withheld_page


def verdict(i, **kw):
    v = {"verdict": "SELECTION", "arbiter_final": True,
         "eventId": "sr:match:%d" % i, "home": "H%d" % i,
         "away": "A%d" % i, "league": "Ligue 2", "level": "Senior",
         "family": "double_chance", "market_family": "double_chance",
         "market_id": "11", "odds": 1.50,
         "confidence_calibrated": 72.0,
         "kickoff_wat": "2026-12-25 %02d:00" % (13 + i % 6),
         "thin_data": False, "played_min": 10, "data_tier": 1,
         "story_strength": 0.7,
         "bookAs": {"market_name": "Draw No Bet", "specifier": "",
                    "selection_desc": "Home"}}
    v.update(kw)
    return v


def ruling(**kw):
    r = {"live_stories": list(native.STORIES),
         "nonsenior_booked": False,
         "source": "recorded test ruling input"}
    r.update(kw)
    return r


class BannedDirectionTest(unittest.TestCase):
    def test_every_probed_banned_form(self):
        forms = [
            ("GG/NG", "NG", ""), ("GG/NG", "No", ""),
            ("Both Teams To Score", "No", "total=0.5"),
            ("Both Teams To Score", "NG", ""),
            ("Total Goals", "No goal", ""),
            ("Correct Score", "0:0", ""),
            ("Correct Score", "0-0", ""),
            ("Win Either Half", "Home No", ""),
            ("Win Either Half", "No", ""),
            ("Over/Under", "Under 2.5", "total=2.5"),
            ("Both Halves Under 1.5", "Yes", ""),
        ]
        for market, outcome, spec in forms:
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(
                    native.banned_direction(market, outcome, spec))

    def test_lawful_forms_stay_lawful(self):
        forms = [
            ("Both Halves Under 1.5", "No", ""),
            ("GG/NG", "GG", ""),
            ("Both Teams To Score", "Yes", ""),
            ("Over/Under", "Over 1.5", "total=1.5"),
            ("Correct Score", "1:0", ""),
            ("Win Either Half", "Home Yes", ""),
            ("Draw No Bet", "Home", ""),
        ]
        for market, outcome, spec in forms:
            with self.subTest(market=market, outcome=outcome):
                self.assertFalse(
                    native.banned_direction(market, outcome, spec))


class MappingHonestyTest(unittest.TestCase):
    def test_missing_event_and_confidence_units_named(self):
        bad = verdict(1)
        del bad["eventId"]
        chosen, excluded = native.chosen_from_arbiter_finals([bad])
        self.assertEqual(chosen, [])
        self.assertIn("eventId", excluded[0]["reason"])
        chosen, excluded = native.chosen_from_arbiter_finals(
            [verdict(2, confidence_calibrated=0.72)])
        self.assertEqual(chosen, [])
        self.assertIn("confidence units", excluded[0]["reason"])
        chosen, excluded = native.chosen_from_arbiter_finals(
            [verdict(3, confidence_calibrated=0.72,
                     confidence_unit="fraction")])
        self.assertEqual(len(chosen), 1)
        self.assertAlmostEqual(chosen[0]["p_stats"], 0.72)

    def test_missing_level_never_assumed_senior(self):
        v = verdict(1)
        del v["level"]
        chosen, excluded = native.chosen_from_arbiter_finals([v])
        self.assertEqual(chosen, [])
        self.assertIn("level unproven", excluded[0]["reason"])

    def test_unknown_tier_and_strength_not_best(self):
        v = verdict(1)
        del v["data_tier"], v["story_strength"], v["played_min"]
        chosen, _ = native.chosen_from_arbiter_finals([v])
        self.assertEqual(chosen[0]["data_tier"], 2)
        self.assertIn("unknown", chosen[0]["data_tier_provenance"])
        self.assertIsNone(chosen[0]["story_strength"])
        self.assertIsNone(chosen[0]["played_min"])


class DefaultsFailClosedTest(unittest.TestCase):
    def entries(self, verdicts, **kw):
        chosen, excluded = native.chosen_from_arbiter_finals(verdicts)
        return native.build_native_categories(chosen, **kw), excluded

    def test_no_ruling_no_booked_native_surface(self):
        # Contract change lane 361: print population is separate
        # from booking permission. No ruling still populates
        # Stats Best for print, stamped not a booking ruling,
        # and nothing books.
        entries, _ = self.entries([verdict(i) for i in range(1, 8)])
        by = {e["category"]: e for e in entries}
        self.assertEqual(len(by["STATS_BEST"]["legs"]), 7)
        self.assertFalse(by["STATS_BEST"]["booked_surface"])
        self.assertIn("not a booking ruling",
                      by["STATS_BEST"]["print_population_reason"])
        self.assertTrue(by["STATS_RESULT_HANDICAP"]["legs"])
        self.assertFalse(
            by["STATS_RESULT_HANDICAP"]["booked_surface"])
        self.assertFalse(any(e["booked_surface"] for e in entries))

    def test_band_min_played_and_thin_exclude_named(self):
        # Test-change-reason: Peter Stats Best decision
        # 1 Jan 2027, no 5.00 ceiling, so the 6.5 leg ships.
        # Thin and min-played exclusions stay named.
        vs = [verdict(1, odds=6.5), verdict(2, thin_data=True),
              verdict(3, played_min=2), verdict(4, played_min=None),
              verdict(5)]
        entries, _ = self.entries(vs, ruling=ruling())
        best = {e["category"]: e for e in entries}["STATS_BEST"]
        self.assertEqual(
            sorted(l["eventId"] for l in best["legs"]),
            ["sr:match:1", "sr:match:5"])
        named = " ".join(best.get("pool_exclusions") or [])
        for token in ("thin", "played_min"):
            self.assertIn(token, named)

    def test_nonsenior_books_after_peter_ruling_artefact_held(self):
        # Test-change-reason: Peter ruled 1 Jan 2027 nonsenior
        # books with exact reload, superseding A5. This artefact
        # itself still grants no booking surface.
        vs = [verdict(1), verdict(2, level="Youth")]
        entries, _ = self.entries(vs, ruling=ruling())
        ns = {e["category"]: e for e in entries}["NONSENIOR"]
        self.assertEqual(len(ns["legs"]), 1)
        self.assertFalse(ns["booked_surface"])
        self.assertNotIn("print_only_reason", ns)
        # A caller passing nonsenior_booked still cannot grant
        # booking from shape alone in this module.
        entries, _ = self.entries(
            vs, ruling=ruling(nonsenior_booked=True))
        ns = {e["category"]: e for e in entries}["NONSENIOR"]
        self.assertEqual(len(ns["legs"]), 1)
        self.assertFalse(ns["booked_surface"])
        self.assertNotIn("print_only_reason", ns)

    def test_rung_identical_suppressed_and_sliced_stamp(self):
        entries, _ = self.entries(
            [verdict(i) for i in range(1, 4)], ruling=ruling())
        by = {e["category"]: e for e in entries}
        self.assertEqual(len(by["STATS_BEST"]["legs"]), 3)
        for kind in ("STATS_BEST_TOP5", "STATS_BEST_TOP10"):
            self.assertEqual(len(by[kind]["legs"]), 3, kind)
            self.assertEqual(by[kind]["primary_state"], "alias", kind)
            self.assertIn("identical leg set",
                          by[kind]["empty_reason"])
            self.assertIn("sliced", by[kind]["population"])
            self.assertIn("repeat across native categories",
                          by[kind]["repetition_warning"])

    def test_ladder_requires_analysed_population(self):
        entries, _ = self.entries([verdict(1)], ruling=ruling())
        for e in entries:
            if e["category"].startswith("LADDER_"):
                self.assertEqual(e["legs"], [])
                self.assertIn("analysed-leg population not supplied",
                              e["empty_reason"])

    def test_held_artefact_coverage_names_every_final(self):
        vs = [verdict(1), verdict(2, level="Youth"),
              verdict(3, thin_data=True)]
        held = native.build_held_artefact(vs, generation_id="gen-1")
        self.assertEqual(held["generation_id"], "gen-1")
        self.assertFalse(held["booked_surface"])
        self.assertIn("Issue 1 remains open", held["status"])
        uncovered = {u["fixture"]: u["reason"]
                     for u in held["uncovered_finals"]}
        # Contract change lane 361: the youth final now reaches
        # the print-only Nonsenior category in production
        # shape, so it is covered for print and not uncovered.
        # The thin final stays uncovered and named.
        self.assertNotIn("H2 v A2", uncovered)
        ns = {e["category"]: e
              for e in held["categories"]}["NONSENIOR"]
        self.assertEqual(len(ns["legs"]), 1)
        self.assertIn("H3 v A3", uncovered)
        self.assertTrue(held["coverage_reconciles"])
        self.assertTrue(all(
            not e["booked_surface"] for e in held["categories"]))


def slips_doc(legs=None):
    legs = legs if legs is not None else [
        {"eventId": "sr:match:1", "odds": 1.50,
         "market": "Draw No Bet", "specifier": "",
         "outcome": "Home"}]
    return {"generation_id": "gen-1", "slips": [
        {"category": "three_odds", "name": "3 odds",
         "legs": legs, "combined_odds": 1.5}]}


class ManifestBindingTest(unittest.TestCase):
    def test_binding_is_serialised_object_not_disk_file(self):
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "slips.json"), "w") as f:
                json.dump(slips_doc([dict(
                    slips_doc()["slips"][0]["legs"][0],
                    eventId="sr:match:99")]), f)
            manifest = run_manifest.build_manifest(
                run, [], slips_doc(), None)
            problems = run_manifest.check_manifest_against_run(
                manifest, run)
            self.assertTrue(any("identity" in p or "binding" in p
                                for p in problems), problems)

    def test_same_odds_leg_swap_and_booked_legacy_stale(self):
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "slips.json"), "w") as f:
                json.dump(slips_doc(), f)
            manifest = run_manifest.build_manifest(
                run, [], slips_doc(),
                {"slips": {"3 odds": {"code": "ABC123",
                                      "totalOdds": 1.5}}})
            self.assertEqual(
                run_manifest.check_manifest_against_run(manifest, run),
                [])
            swapped = slips_doc([dict(
                slips_doc()["slips"][0]["legs"][0],
                eventId="sr:match:2")])
            with open(os.path.join(run, "slips.json"), "w") as f:
                json.dump(swapped, f)
            problems = run_manifest.check_manifest_against_run(
                manifest, run)
            self.assertTrue(any("identity" in p for p in problems),
                            problems)
            legacy = {"totals": {"slips": 1, "slip_legs_total": 1,
                                 "codes": 1,
                                 "combined_odds_by_slip":
                                     {"3 odds": 1.5}},
                      "codes": {"3 odds": "ABC123"}}
            problems = run_manifest.check_manifest_against_run(
                legacy, run)
            self.assertTrue(any("binding" in p for p in problems),
                            problems)

    def test_write_refuses_stale_beside_slips(self):
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "slips.json"), "w") as f:
                json.dump(slips_doc(), f)
            manifest = run_manifest.build_manifest(
                run, [], slips_doc([dict(
                    slips_doc()["slips"][0]["legs"][0],
                    eventId="sr:match:7")]), None)
            with self.assertRaises(ValueError):
                run_manifest.write_manifest_atomic(
                    os.path.join(run, "manifest.json"), manifest)


class ProductionGateCallerTest(unittest.TestCase):
    def test_composition_requires_fresh_manifest(self):
        self.assertIn("manifest.json", comp.REQUIRED_RECORDS)

    def test_delivery_decision_refuses_stale_manifest(self):
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "slips.json"), "w") as f:
                json.dump(slips_doc(), f)
            manifest = run_manifest.build_manifest(
                run, [], slips_doc(), None)
            manifest["totals"]["combined_odds_by_slip"]["3 odds"] = None
            with open(os.path.join(run, "manifest.json"), "w") as f:
                json.dump(manifest, f)
            decision = withheld_page.delivery_decision(
                [], checklist={"board_fingerprint": {}},
                run_dir=run)
            self.assertTrue(decision["withhold"])
            self.assertTrue(any(
                i["id"] == "manifest-stale"
                for i in decision["blocking"]), decision)

    def test_rewrite_after_manifest_refuses_until_rerun(self):
        # Synthetic real path: fresh manifest delivers, a later
        # slips rewrite (the booking rewrite shape) stales it
        # and delivery refuses, and only a manifest rerun on
        # the current slips clears the refusal.
        with tempfile.TemporaryDirectory() as tmp:
            run = os.path.join(tmp, "2026-12-25")
            os.makedirs(run)
            with open(os.path.join(run, "slips.json"), "w") as f:
                json.dump(slips_doc(), f)
            manifest = run_manifest.build_manifest(
                run, [], slips_doc(), None)
            run_manifest.write_manifest_atomic(
                os.path.join(run, "manifest.json"), manifest)
            fresh = withheld_page.delivery_decision(
                [], checklist={"board_fingerprint": {}},
                run_dir=run)
            self.assertFalse(any(
                i["id"] == "manifest-stale"
                for i in fresh["blocking"]), fresh)
            rewritten = slips_doc([dict(
                slips_doc()["slips"][0]["legs"][0],
                eventId="sr:match:2")])
            with open(os.path.join(run, "slips.json"), "w") as f:
                json.dump(rewritten, f)
            stale = withheld_page.delivery_decision(
                [], checklist={"board_fingerprint": {}},
                run_dir=run)
            self.assertTrue(stale["withhold"])
            self.assertTrue(any(
                i["id"] == "manifest-stale"
                for i in stale["blocking"]), stale)
            gate = comp.assess_release_composition(run)
            self.assertFalse(gate["booking_allowed"])
            self.assertTrue(any(
                "manifest.json stale" in failure
                for failure in gate["failures"]), gate)
            rerun = run_manifest.build_manifest(
                run, [], rewritten, None)
            run_manifest.write_manifest_atomic(
                os.path.join(run, "manifest.json"), rerun)
            cleared = withheld_page.delivery_decision(
                [], checklist={"board_fingerprint": {}},
                run_dir=run)
            self.assertFalse(any(
                i["id"] == "manifest-stale"
                for i in cleared["blocking"]), cleared)

    def test_early_governing_set_has_no_manifest_producer(self):
        # Named limit, lane 329: the early pass has no manifest
        # producer, so no early manifest record governs. Early
        # slips bind through the early board fingerprint on the
        # checklist and Arbiter records instead. A stray main
        # manifest.json is judged at the main gate, never as an
        # early record.
        self.assertNotIn("manifest.json",
                         comp.EARLY_REQUIRED_RECORDS)
        self.assertIn("manifest.json", comp.REQUIRED_RECORDS)
        import board_generation
        self.assertEqual(
            board_generation.BOARD_FILES[True],
            ("early_verdicts.json", "early_slips.json"))

    def test_explicit_overrides_stamped_never_silent(self):
        held = native.build_held_artefact(
            [verdict(1)], generation_id="gen-1",
            ruling=ruling(),
            cfg={"min_played": 3, "band": {"lo": 1.10}})
        # Held output never echoes the raw ruling object.
        self.assertNotIn("ruling_input", held)
        self.assertTrue(held["ruling_status"]["supplied"])
        self.assertFalse(held["ruling_status"]["grants_booking"])
        self.assertFalse(held["booking_eligible"])
        self.assertNotIn("recorded test ruling input",
                         json.dumps(held))
        self.assertEqual(held["cfg_override_keys"],
                         ["band", "min_played"])
        self.assertTrue(all(
            e["ruling_source"].startswith("redacted:")
            and e["cfg_override_keys"] == ["band", "min_played"]
            for e in held["categories"]))
        self.assertTrue(all(
            not e["booked_surface"] for e in held["categories"]))
        default = native.build_held_artefact(
            [verdict(1)], generation_id="gen-1")
        self.assertNotIn("ruling_input", default)
        self.assertFalse(default["ruling_status"]["supplied"])
        self.assertEqual(default["cfg_override_keys"], [])
        self.assertTrue(all(
            e["ruling_source"] is None
            and e["cfg_override_keys"] == []
            for e in default["categories"]))

    def test_native_module_in_gate_manifest_and_caller(self):
        with open(os.path.join(FILES, "gate_modules_manifest.json")) as f:
            gate = json.load(f)
        names = gate["modules"] + gate["import_closure"]
        self.assertIn("oracle_native_slips.py", names)
        self.assertEqual(len(names), len(set(names)))
        with open(os.path.join(FILES, "build_report.py")) as f:
            source = f.read()
        self.assertIn("build_held_artefact", source)
        self.assertIn("oracle_native_categories.json", source)


if __name__ == "__main__":
    unittest.main()
