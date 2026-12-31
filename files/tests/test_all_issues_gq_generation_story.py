"""Failing-first regressions for inventory C (appendix GQ).

Covers universe-fingerprint generation binding, story stash provenance
refusal and the promotion boolean plus blocked reasons contract.
"""
import json
import os
import tempfile
import unittest

import board_generation
import story_selector


def write_json(path, doc):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


class GenerationUniverseTest(unittest.TestCase):
    def test_universe_change_rotates_provisional_identity(self):
        with tempfile.TemporaryDirectory() as run:
            first = board_generation.begin_generation(
                run, run_date="2026-12-31", reason="main enrichment",
                rotate_if_promoted=True,
                universe_ids=["sr:match:%d" % n for n in range(37)])
            second = board_generation.begin_generation(
                run, run_date="2026-12-31", reason="main enrichment",
                rotate_if_promoted=True,
                universe_ids=["sr:match:%d" % n for n in range(35)])
            self.assertNotEqual(first, second)
            with open(os.path.join(run, "board_generation.json"),
                      encoding="utf-8") as fh:
                manifest = json.load(fh)
            self.assertEqual(manifest["state"], "provisional")
            self.assertEqual(manifest["previous_generation_id"], first)
            self.assertTrue(manifest.get("universe_fingerprint"))
            self.assertEqual(manifest.get("fixture_count"), 35)

    def test_legacy_manifest_not_adopted_for_fresh_universe(self):
        with tempfile.TemporaryDirectory() as run:
            write_json(os.path.join(run, "board_generation.json"), {
                "schema": "board-generation-v1",
                "generation_id": "2026-12-31-main-011202-07a04b22",
                "run_date": "2026-12-31", "pass": "main",
                "state": "provisional", "reason": "main enrichment",
                "updated_at_wat": "2026-12-31T01:12:02+01:00"})
            fresh = board_generation.begin_generation(
                run, run_date="2026-12-31", reason="main enrichment",
                rotate_if_promoted=True,
                universe_ids=["sr:match:%d" % n for n in range(35)])
            self.assertNotEqual(
                fresh, "2026-12-31-main-011202-07a04b22")

    def test_same_universe_retry_adopts_same_identity(self):
        with tempfile.TemporaryDirectory() as run:
            ids = ["sr:match:%d" % n for n in range(35)]
            first = board_generation.begin_generation(
                run, run_date="2026-12-31", universe_ids=ids)
            second = board_generation.begin_generation(
                run, run_date="2026-12-31", reason="main merge",
                rotate_if_promoted=True, universe_ids=list(reversed(ids)))
            self.assertEqual(first, second)

    def test_promoted_rerun_rotates(self):
        with tempfile.TemporaryDirectory() as run:
            ids = ["sr:match:%d" % n for n in range(35)]
            first = board_generation.begin_generation(
                run, run_date="2026-12-31", universe_ids=ids)
            board_generation.promote_generation(run, run_date="2026-12-31",
                                                source_doc={"generation_id": first})
            second = board_generation.begin_generation(
                run, run_date="2026-12-31", rotate_if_promoted=True,
                universe_ids=ids)
            self.assertNotEqual(first, second)


def story_doc(ids, pass_name, generation, **extra):
    doc = {
        "run_date": "2026-12-31", "mode": "live", "pass": pass_name,
        "generation_id": generation,
        "verdicts": [{"eventId": i, "market": "1X2", "odds": 2.0}
                     for i in ids],
        "summary": {}}
    doc.update(extra)
    return doc


class StoryStashProvenanceTest(unittest.TestCase):
    def test_withheld_main_stash_is_not_merged(self):
        fresh = ["sr:match:%d" % n for n in range(35)]
        withheld = fresh + ["sr:match:72897486", "sr:match:73928224"]
        with tempfile.TemporaryDirectory() as run:
            write_json(os.path.join(run, "story_verdicts.json"),
                       story_doc(fresh, "main", "fresh-generation"))
            stash = os.path.join(run, "stash.json")
            write_json(stash, story_doc(
                withheld, "main",
                "2026-12-31-main-011202-07a04b22"))
            report = story_selector._merge_stashed_early_story(
                run, "2026-12-31", stash)
            self.assertFalse(report and report.get("merged"))
            self.assertIn("main", str(report.get("reason", "")))
            with open(os.path.join(run, "story_verdicts.json"),
                      encoding="utf-8") as fh:
                merged = json.load(fh)
            self.assertEqual(len(merged["verdicts"]), 35)

    def test_lawful_early_stash_still_merges(self):
        fresh = ["sr:match:%d" % n for n in range(35)]
        early = fresh[:3] + ["sr:match:early-only"]
        with tempfile.TemporaryDirectory() as run:
            write_json(os.path.join(run, "story_verdicts.json"),
                       story_doc(fresh, "main", "fresh-generation"))
            write_json(os.path.join(
                run, "early_board_generation.json"), {
                "schema": "board-generation-v1",
                "generation_id": "early-generation",
                "run_date": "2026-12-31", "pass": "early",
                "state": "provisional"})
            stash = os.path.join(run, "stash.json")
            write_json(stash, story_doc(
                early, "early", "early-generation"))
            report = story_selector._merge_stashed_early_story(
                run, "2026-12-31", stash)
            self.assertTrue(report["merged"])
            self.assertEqual(report["added_ids"],
                             ["sr:match:early-only"])


class PromotionContractTest(unittest.TestCase):
    def test_blocked_promotion_is_boolean_with_named_reasons(self):
        import arbiter_producer
        contract = arbiter_producer.promotion_contract(
            {"booking_allowed": False, "withheld": True,
             "summary": {"producer_faults": 0}},
            slips_built=False)
        self.assertIs(contract["canonical_promoted"], False)
        self.assertTrue(contract["promotion_blocked_reasons"])
        self.assertIn("booking_allowed_false",
                      contract["promotion_blocked_reasons"])
        self.assertIn("withheld_true",
                      contract["promotion_blocked_reasons"])
        self.assertIn("slips_not_built",
                      contract["promotion_blocked_reasons"])

    def test_allowed_promotion_has_empty_reasons(self):
        import arbiter_producer
        census = {
            "schema": "arbiter-judge-present-class-census-v2",
            "present_classes": [], "distinct_decided_fixtures": 0,
            "model_decided": 0, "minimum_three_met": False,
            "degraded": 0, "uncovered_names": [],
            "gap_class": "no_present_classes", "ruling_coverable": False,
            "non_audit_present_class_proof_met": False}
        contract = arbiter_producer.promotion_contract(
            {"booking_allowed": True, "withheld": False,
             "summary": {"producer_faults": 0,
                         "judge_present_class_census": census}},
            slips_built=True)
        self.assertIs(contract["canonical_promoted"], True)
        self.assertEqual(contract["promotion_blocked_reasons"], [])


if __name__ == "__main__":
    unittest.main()
