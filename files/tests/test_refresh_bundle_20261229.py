"""Refresh bundle contracts: collect, read, price, or refuse."""

import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), ".."))

from refresh_bundle import (  # noqa: E402
    RefreshBundleError, build_bundle,
    double_chance_claim_identity, price_identity, read_bundle,
    validate_bundle, validate_freshness, write_bundle)

SNAPSHOT_ID = "snap-2026-12-29-0600"
SOURCE = "sportybet_nigeria_refresh"
GENERATION = "gen-2026-12-29-1"
DECISION = "2026-12-29T06:30:00Z"


def collected(retrieved="2026-12-29T06:10:00Z", markets=None,
              **overrides):
    """One collected fixture entry in the bundle shape."""
    entry = {
        "retrieved_at_utc": retrieved,
        "kickoff_wat": "2026-12-29T15:00:00+01:00",
        "home": "Home FC",
        "away": "Away FC",
        "league": "Test League",
        "markets": markets if markets is not None else [{
            "name": "Total Goals",
            "specifier": "2.5",
            "status": 0,
            "outcomes": {"Over": 1.95, "Under": 1.85},
            "outcomes_inactive": [],
        }],
    }
    entry.update(overrides)
    return entry


def double_chance(name="Double Chance", family=None):
    """A complete exact Double Chance market, recorded in full."""
    market = {
        "name": name,
        "specifier": "",
        "status": 0,
        "outcomes": {"Home or Draw": 1.30, "Home or Away": 1.25,
                     "Draw or Away": 1.60},
        "outcomes_inactive": [],
    }
    if family is not None:
        market["family"] = family
    return market


def bundle(entries=None, requested=("sr:match:1",), **overrides):
    """A valid bundle over the requested universe."""
    if entries is None:
        entries = {event_id: collected()
                   for event_id in requested}
    kwargs = {
        "snapshot_id": SNAPSHOT_ID,
        "source": SOURCE,
        "board_date": "2026-12-29",
        "generation_id": GENERATION,
        "collector": {"name": "refresh_collector", "version": 1,
                      "head": "d8eced87"},
        "collection_started_at_utc": "2026-12-29T06:00:00Z",
        "collection_finished_at_utc": "2026-12-29T06:20:00Z",
    }
    kwargs.update(overrides)
    return build_bundle(list(requested), entries, **kwargs)


class CollectorContractTest(unittest.TestCase):
    """The collector records failures, never absent keys."""

    def test_valid_bundle_reconciles_and_hashes(self):
        doc = bundle(requested=("sr:match:1", "sr:match:2"))
        self.assertEqual(doc["bundle_counts"]["requested"], 2)
        self.assertEqual(doc["bundle_counts"]["collected"], 2)
        self.assertEqual(doc["bundle_counts"]["refused"], 0)
        self.assertTrue(doc["content_hash"])
        self.assertIs(validate_bundle(doc), doc)

    def test_refused_fixture_is_named_entry(self):
        entries = {
            "sr:match:1": collected(),
            "sr:match:2": {
                "attempted_at_utc": "2026-12-29T06:12:00Z",
                "refusal_reason": "transport_failed",
                "partial_markets": [{"name": "Total Goals"}],
            },
        }
        doc = bundle(entries, ("sr:match:1", "sr:match:2"))
        self.assertEqual(doc["bundle_counts"]["refused"], 1)
        self.assertNotIn(
            "markets", doc["fixtures"]["sr:match:2"])
        with self.assertRaisesRegex(
                RefreshBundleError, "fixture_refused"):
            price_identity(doc, "sr:match:2", "Total Goals",
                           "2.5", "Over", DECISION, expected_generation_id=GENERATION)

    def test_missing_and_unrequested_fixtures_refuse(self):
        with self.assertRaisesRegex(
                RefreshBundleError, "fixture_missing"):
            bundle({}, ("sr:match:1",))
        with self.assertRaisesRegex(
                RefreshBundleError, "fixture_unrequested"):
            bundle({"sr:match:1": collected(),
                    "sr:match:9": collected()}, ("sr:match:1",))
        with self.assertRaisesRegex(
                RefreshBundleError, "fixture_duplicate"):
            bundle(requested=("sr:match:1", "sr:match:1"))
        with self.assertRaisesRegex(
                RefreshBundleError, "requested_universe_missing"):
            bundle({}, ())

    def test_bucket_and_missing_snapshot_refuse(self):
        with self.assertRaisesRegex(
                RefreshBundleError, "snapshot_id_bucket"):
            bundle(snapshot_id="bucket:abc123")
        with self.assertRaisesRegex(
                RefreshBundleError, "snapshot_id_missing"):
            bundle(snapshot_id="  ")
        with self.assertRaisesRegex(
                RefreshBundleError, "source_missing"):
            bundle(source="")

    def test_foreign_stamp_and_mixed_source_refuse(self):
        with self.assertRaisesRegex(
                RefreshBundleError, "foreign_snapshot_stamp"):
            bundle({"sr:match:1": collected(
                snapshot_id="snap-other")})
        with self.assertRaisesRegex(
                RefreshBundleError, "source_mixed"):
            bundle({"sr:match:1": collected(source="other")})

    def test_duplicate_market_identity_refuses(self):
        market = collected()["markets"][0]
        with self.assertRaisesRegex(
                RefreshBundleError, "identity_conflicted"):
            bundle({"sr:match:1": collected(
                markets=[market, dict(market)])})

    def test_active_and_inactive_outcome_refuses(self):
        market = dict(collected()["markets"][0],
                      outcomes_inactive=["Over"])
        with self.assertRaisesRegex(
                RefreshBundleError, "identity_conflicted"):
            bundle({"sr:match:1": collected(markets=[market])})

    def test_retrieval_outside_collection_bounds_refuses(self):
        with self.assertRaisesRegex(
                RefreshBundleError, "outside collection bounds"):
            bundle({"sr:match:1": collected(
                retrieved="2026-12-29T05:59:00Z")})
        with self.assertRaisesRegex(
                RefreshBundleError, "retrieved_at_unparsable"):
            bundle({"sr:match:1": collected(
                retrieved="2026-12-29 06:10")})


class ReaderContractTest(unittest.TestCase):
    """The reader trusts the bundle and hash, not a summary."""

    def test_write_read_round_trip_and_reuse_refusal(self):
        doc = bundle()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(
                folder, "refresh_snapshot_2026-12-29_%s.json"
                % SNAPSHOT_ID)
            write_bundle(doc, path)
            self.assertEqual(read_bundle(path), doc)
            with self.assertRaisesRegex(
                    RefreshBundleError, "snapshot_id_reused"):
                write_bundle(doc, path)

    def test_missing_and_unreadable_bundle_refuse(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(
                    RefreshBundleError, "bundle_missing"):
                read_bundle(os.path.join(folder, "nope.json"))
            path = os.path.join(folder, "bad.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("{not json")
            with self.assertRaisesRegex(
                    RefreshBundleError, "bundle_unreadable"):
                read_bundle(path)

    def test_tampered_bundle_refuses_hash_mismatch(self):
        doc = bundle()
        tampered = copy.deepcopy(doc)
        tampered["fixtures"]["sr:match:1"]["markets"][0][
            "outcomes"]["Over"] = 9.99
        with self.assertRaisesRegex(
                RefreshBundleError, "bundle_hash_mismatch"):
            validate_bundle(tampered)

    def test_unknown_schema_refuses(self):
        doc = bundle()
        doc = dict(doc, schema_version=99)
        with self.assertRaisesRegex(
                RefreshBundleError, "bundle_schema_unknown"):
            validate_bundle(doc)

    def test_generation_unproven_and_mismatch_refuse(self):
        doc = bundle(generation_id=None)
        self.assertEqual(doc["generation_status"], "unproven")
        with self.assertRaisesRegex(
                RefreshBundleError, "generation_unproven"):
            validate_bundle(doc)
        with self.assertRaisesRegex(
                RefreshBundleError, "generation_mismatch"):
            validate_bundle(bundle(), "gen-other")
        validate_bundle(bundle(), GENERATION, SOURCE)


class PricingContractTest(unittest.TestCase):
    """Exact identity prices; every other shape refuses."""

    def test_exact_identity_prices(self):
        self.assertEqual(
            price_identity(bundle(), "sr:match:1", "Total Goals",
                           "2.5", "Over", DECISION, expected_generation_id=GENERATION), 1.95)

    def test_foreign_generation_source_board_date_refuse(self):
        doc = bundle()
        with self.assertRaisesRegex(
                RefreshBundleError, "generation_mismatch"):
            price_identity(doc, "sr:match:1", "Total Goals",
                           "2.5", "Over", DECISION,
                           expected_generation_id="gen-OTHER")
        with self.assertRaisesRegex(
                RefreshBundleError, "source_mixed"):
            price_identity(doc, "sr:match:1", "Total Goals",
                           "2.5", "Over", DECISION,
                           expected_generation_id=GENERATION,
                           expected_source="other_source")
        with self.assertRaisesRegex(
                RefreshBundleError, "board_date_mismatch"):
            price_identity(doc, "sr:match:1", "Total Goals",
                           "2.5", "Over", DECISION,
                           expected_generation_id=GENERATION,
                           expected_source=SOURCE,
                           expected_board_date="2026-12-30")
        # Matching expectations from the independent record price.
        self.assertEqual(
            price_identity(doc, "sr:match:1", "Total Goals",
                           "2.5", "Over", DECISION,
                           expected_generation_id=GENERATION,
                           expected_source=SOURCE,
                           expected_board_date="2026-12-29"), 1.95)
        # A bundle built for another generation refuses against
        # this board expectation, and vice versa.
        foreign = bundle(generation_id="gen-OTHER")
        with self.assertRaisesRegex(
                RefreshBundleError, "generation_mismatch"):
            price_identity(foreign, "sr:match:1", "Total Goals",
                           "2.5", "Over", DECISION,
                           expected_generation_id=GENERATION)

    def test_unproven_expected_generation_refuses(self):
        # An explicit None, blank or non-string expectation is an
        # unbound pricing call, not a matching one: a foreign
        # bundle must refuse by name instead of pricing.
        foreign = bundle(generation_id="gen-OTHER")
        for expected in (None, "", "   ", 123):
            with self.assertRaisesRegex(
                    RefreshBundleError,
                    "expected_generation_missing"):
                price_identity(foreign, "sr:match:1",
                               "Total Goals", "2.5", "Over",
                               DECISION,
                               expected_generation_id=expected)

    def test_specifier_mismatch_is_market_gone(self):
        with self.assertRaisesRegex(
                RefreshBundleError, "market_gone"):
            price_identity(bundle(), "sr:match:1", "Total Goals",
                           "3.5", "Over", DECISION, expected_generation_id=GENERATION)

    def test_inactive_and_unusable_outcomes_refuse(self):
        market = {
            "name": "Total Goals", "specifier": "2.5",
            "status": 0, "outcomes": {"Under": 1.85},
            "outcomes_inactive": ["Over"],
        }
        doc = bundle({"sr:match:1": collected(markets=[market])})
        with self.assertRaisesRegex(
                RefreshBundleError, "outcome_inactive"):
            price_identity(doc, "sr:match:1", "Total Goals",
                           "2.5", "Over", DECISION, expected_generation_id=GENERATION)
        market = dict(market, outcomes={"Over": 1.0, "Under": 1.85},
                      outcomes_inactive=[])
        doc = bundle({"sr:match:1": collected(markets=[market])})
        with self.assertRaisesRegex(
                RefreshBundleError, "outcome_unusable"):
            price_identity(doc, "sr:match:1", "Total Goals",
                           "2.5", "Over", DECISION, expected_generation_id=GENERATION)

    def test_suspended_market_refuses(self):
        market = dict(collected()["markets"][0], status=1)
        doc = bundle({"sr:match:1": collected(markets=[market])})
        with self.assertRaisesRegex(
                RefreshBundleError, "market_status_suspended"):
            price_identity(doc, "sr:match:1", "Total Goals",
                           "2.5", "Over", DECISION, expected_generation_id=GENERATION)

    def test_double_chance_option_e_prices_complete_triple(self):
        # Every separator spelling routes to Option E; a
        # complete triple with no partition prices and the
        # claim label says no-cross-check.
        for market in (double_chance(),
                       double_chance(family="engine_label"),
                       double_chance("1st Half - Double Chance"),
                       double_chance("Double-Chance"),
                       double_chance("Double_Chance"),
                       double_chance("Double/Chance"),
                       double_chance("DoubleChance"),
                       double_chance("Match Result",
                                     family="engine-double-chance"),
                       double_chance("Match Result",
                                     family="double-chance"),
                       double_chance("Match Result",
                                     family="doublechance")):
            doc = bundle({"sr:match:1": collected(
                markets=[market])})
            odds = price_identity(
                doc, "sr:match:1", market["name"], "",
                "Home or Draw", DECISION,
                expected_generation_id=GENERATION)
            self.assertEqual(odds, 1.30)
            claim = double_chance_claim_identity(
                doc, "sr:match:1", market["name"], "",
                "Home or Draw", DECISION,
                expected_generation_id=GENERATION)
            self.assertTrue(claim["devig_method"].endswith(
                "no_cross_check"))

    def test_double_chance_cross_check_and_refusals(self):
        partition = {
            "name": "1X2", "specifier": "", "status": 0,
            "outcomes": {"Home": 2.12, "Draw": 3.81,
                         "Away": 3.17},
            "outcomes_inactive": [],
        }
        market = double_chance()
        market["outcomes"] = {"Home or Draw": 1.30,
                              "Home or Away": 1.22,
                              "Draw or Away": 1.66}
        doc = bundle({"sr:match:1": collected(
            markets=[market, partition])})
        claim = double_chance_claim_identity(
            doc, "sr:match:1", "Double Chance", "",
            "Home or Draw", DECISION,
            expected_generation_id=GENERATION)
        self.assertTrue(claim["devig_method"].endswith(
            "cross_checked"))
        partition["outcomes"] = {"Home": 1.50, "Draw": 4.00,
                                 "Away": 6.00}
        doc = bundle({"sr:match:1": collected(
            markets=[market, partition])})
        with self.assertRaisesRegex(
                RefreshBundleError,
                "double_chance_cross_check_disagreement"):
            price_identity(doc, "sr:match:1", "Double Chance",
                           "", "Home or Draw", DECISION,
                           expected_generation_id=GENERATION)
        market["outcomes"] = {"Home or Draw": 1.30,
                              "Home or Away": 1.22}
        doc = bundle({"sr:match:1": collected(
            markets=[market])})
        with self.assertRaisesRegex(
                RefreshBundleError,
                "double_chance_triple_incomplete"):
            price_identity(doc, "sr:match:1", "Double Chance",
                           "", "Home or Draw", DECISION,
                           expected_generation_id=GENERATION)

    def test_double_chance_1up_refuses_as_unruled(self):
        market = double_chance("Double Chance - 1UP")
        market["outcomes"] = {"Home or Draw": 1.30,
                              "Draw or Away": 1.60}
        market["outcomes_inactive"] = ["Home or Away"]
        doc = bundle({"sr:match:1": collected(markets=[market])})
        with self.assertRaisesRegex(
                RefreshBundleError,
                "double_chance_variant_unruled"):
            price_identity(doc, "sr:match:1",
                           "Double Chance - 1UP", "",
                           "Home or Draw", DECISION, expected_generation_id=GENERATION)


    def test_double_chance_1up_separator_variant_unruled(self):
        for market in (double_chance("Double-Chance-1UP"),
                       double_chance("Double_Chance_1UP"),
                       double_chance("DoubleChance 1UP"),
                       double_chance("Match Result",
                                     family="double-chance-1up"),
                       double_chance("DoubleChance1UP"),
                       double_chance("Double Chance1UP"),
                       double_chance("Double-Chance1UP"),
                       double_chance("Match Result",
                                     family="doublechance1up")):
            doc = bundle({"sr:match:1": collected(
                markets=[market])})
            with self.assertRaisesRegex(
                    RefreshBundleError,
                    "double_chance_variant_unruled"):
                price_identity(doc, "sr:match:1", market["name"],
                               "", "Home or Draw", DECISION,
                               expected_generation_id=GENERATION)


class FreshnessContractTest(unittest.TestCase):
    """Freshness is judged from recorded retrieval times."""

    def test_future_retrieval_refuses(self):
        doc = bundle({"sr:match:1": collected(
            retrieved="2026-12-29T06:20:00Z")})
        with self.assertRaisesRegex(
                RefreshBundleError, "retrieved_at_future"):
            validate_freshness(
                doc, ["sr:match:1"], "2026-12-29T06:15:00Z")

    def test_span_over_window_refuses(self):
        entries = {
            "sr:match:1": collected("2026-12-29T06:01:00Z"),
            "sr:match:2": collected("2026-12-29T06:20:00Z"),
        }
        doc = bundle(entries, ("sr:match:1", "sr:match:2"))
        with self.assertRaisesRegex(
                RefreshBundleError, "span_over_window"):
            validate_freshness(
                doc, ["sr:match:1", "sr:match:2"], DECISION,
                window_seconds=900)

    def test_stale_oldest_price_refuses(self):
        doc = bundle()
        with self.assertRaisesRegex(
                RefreshBundleError, "stale_at_decision"):
            validate_freshness(
                doc, ["sr:match:1"], "2026-12-29T08:30:00Z")

    def test_freshness_report_names_oldest_price(self):
        report = validate_freshness(
            bundle(), ["sr:match:1"], DECISION)
        self.assertEqual(
            report["earliest_retrieved_at_utc"],
            "2026-12-29T06:10:00Z")
        self.assertEqual(report["oldest_age_seconds"], 1200)


if __name__ == "__main__":
    unittest.main()
