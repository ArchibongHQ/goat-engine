"""Snapshot wiring prep: payloads bind the price map, or refuse."""

import copy
import os
import sys
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), ".."))

from snapshot_wiring import (  # noqa: E402
    SnapshotWiringError, reprice_from_payloads,
    snapshot_inputs_from_payloads)

NOW = "2026-12-29T06:30:00Z"
SNAPSHOT_ID = "snap-2026-12-29-0600"
SOURCE = "sportybet_nigeria"


def verdict(event_id="sr:match:1", **overrides):
    """A selection in the recorded verdict shape."""
    row = {
        "verdict": "SELECTION",
        "eventId": event_id,
        "market": "Total Goals",
        "specifier": "2.5",
        "outcome": "Over",
        "odds": 1.80,
        "raw_prob": 60.0,
        "implied_prob": 55.6,
        "c_hat": 60.0,
        "ev_value": 8.0,
        "value_edge": 4.4,
        "raw_edge": 4.4,
        "needs_odds_refresh": True,
        "bookAs": {"market_id": "18", "market_name": "Total Goals",
                   "selection_desc": "Over", "specifier": "2.5"},
        "arbiter": {"final_pick": {"odds": 1.80}},
    }
    row.update(overrides)
    return row


def payload(over_odds=1.95, under_odds=1.85, specifier="2.5",
            **overrides):
    """One fresh event payload in the SportyBet shape."""
    doc = {
        "bizCode": 10000,
        "data": {"markets": [{
            "id": "18", "name": "Total Goals",
            "specifier": specifier,
            "outcomes": [
                {"desc": "Over", "odds": over_odds},
                {"desc": "Under", "odds": under_odds},
            ],
        }]},
    }
    doc.update(overrides)
    return doc


def collected(event_id="sr:match:1",
              retrieved_at="2026-12-29T06:00:00Z", **kwargs):
    """Payloads map in the shape the refresh path collects."""
    return {event_id: (payload(**kwargs), retrieved_at)}


class SnapshotWiringTest(unittest.TestCase):
    def inputs(self, verdicts, payloads, **kwargs):
        return snapshot_inputs_from_payloads(
            verdicts, payloads,
            kwargs.get("snapshot_id", SNAPSHOT_ID),
            kwargs.get("source", SOURCE),
            kwargs.get("now", NOW))

    def test_payloads_bind_snapshot_and_exact_prices(self):
        verdicts = [verdict(), verdict("sr:match:2"),
                    {"verdict": "NO_BET", "eventId": "sr:match:3"}]
        payloads = collected()
        payloads["sr:match:2"] = (
            payload(over_odds=2.10),
            "2026-12-29T06:10:00Z")
        payloads["sr:match:unused"] = (
            payload(), "2026-12-29T05:00:00Z")
        snapshot, prices, report = self.inputs(verdicts, payloads)
        self.assertEqual(snapshot, {
            "snapshot_id": SNAPSHOT_ID,
            "captured_at": "2026-12-29T06:00:00Z",
            "source": SOURCE})
        first = prices[("sr:match:1", "Total Goals", "2.5", "Over")]
        self.assertEqual(first["odds"], 1.95)
        # Margin removed across the exact partition market.
        self.assertAlmostEqual(
            first["implied_prob"],
            round(100.0 * (1 / 1.95) / (1 / 1.95 + 1 / 1.85), 2))
        self.assertEqual(
            first["devig_method"], "proportional_refresh")
        self.assertEqual(report["span_seconds"], 600.0)
        self.assertEqual(report["selections"], 2)
        self.assertEqual(report["fixtures"], 2)
        self.assertEqual(report["prices"], 2)
        self.assertEqual(report["implied_supplied"], 2)
        self.assertEqual(report["unused_payload_fixtures"], 1)
        self.assertEqual(
            report["latest_retrieved_at"], "2026-12-29T06:10:00Z")

    def test_reprice_from_payloads_stamps_one_snapshot(self):
        rows, report = reprice_from_payloads(
            [verdict()], collected(), SNAPSHOT_ID, SOURCE, NOW)
        row = rows[0]
        self.assertEqual(row["odds"], 1.95)
        self.assertEqual(row["odds_snapshot_id"], SNAPSHOT_ID)
        self.assertEqual(
            row["arbiter"]["final_pick"]["odds_snapshot_id"],
            SNAPSHOT_ID)
        self.assertNotIn("needs_odds_refresh", row)
        self.assertEqual(report["selections_repriced"], 1)
        self.assertEqual(report["wiring"]["fixtures"], 1)

    def test_missing_payload_refuses_and_mutates_nothing(self):
        verdicts = [verdict(), verdict("sr:match:2")]
        before = copy.deepcopy(verdicts)
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs(verdicts, collected())
        self.assertIn("payload_missing_for_1_fixture",
                      str(caught.exception))
        self.assertIn("sr:match:2", str(caught.exception))
        self.assertEqual(verdicts, before)

    def test_stale_span_and_future_payloads_refuse(self):
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs(
                [verdict()],
                collected(retrieved_at="2026-12-29T05:29:59Z"))
        self.assertIn("oldest_payload_outside_window",
                      str(caught.exception))
        payloads = collected(
            retrieved_at="2026-12-29T05:45:00Z")
        payloads["sr:match:2"] = (
            payload(), "2026-12-29T06:46:00Z")
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs(
                [verdict(), verdict("sr:match:2")], payloads,
                now="2026-12-29T06:50:00Z")
        self.assertIn("span_outside_window", str(caught.exception))
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs(
                [verdict()],
                collected(retrieved_at="2026-12-29T06:31:00Z"))
        self.assertIn("retrieved_in_future", str(caught.exception))

    def test_unusable_empty_and_foreign_payloads_refuse(self):
        cases = [
            ({"bizCode": 19411, "data": {"markets": []}},
             "payload_unusable"),
            ({"bizCode": 10000, "data": {"markets": []}},
             "payload_empty_markets"),
            (payload(snapshot_id="snap-other"),
             "payload_foreign_snapshot"),
            (None, "payload_unusable"),
        ]
        for doc, reason in cases:
            with self.subTest(reason=reason):
                payloads = {"sr:match:1": (
                    doc, "2026-12-29T06:00:00Z")}
                with self.assertRaises(
                        SnapshotWiringError) as caught:
                    self.inputs([verdict()], payloads)
                self.assertIn(reason, str(caught.exception))

    def test_gone_exact_market_refuses_by_name(self):
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs(
                [verdict()], collected(specifier="3.5"))
        self.assertIn("exact_market_gone_for_1_selection",
                      str(caught.exception))

    def dc_verdict(self, **overrides):
        row = verdict(
            market="Double Chance", specifier="",
            outcome="Home or Draw",
            market_family="double_chance",
            bookAs={"market_id": "10",
                    "market_name": "Double Chance",
                    "selection_desc": "Home or Draw",
                    "specifier": ""})
        row.update(overrides)
        return row

    def dc_payload(self, partition=True, dc_outcomes=None,
                   partition_outcomes=None):
        markets = [{
            "id": "10", "name": "Double Chance", "specifier": "",
            "outcomes": dc_outcomes if dc_outcomes is not None else [
                {"desc": "Home or Draw", "odds": 1.30},
                {"desc": "Home or Away", "odds": 1.22},
                {"desc": "Draw or Away", "odds": 1.66},
            ],
        }]
        if partition:
            markets.append({
                "id": "1", "name": "1X2", "specifier": "",
                "outcomes": partition_outcomes or [
                    {"desc": "Home", "odds": 2.12},
                    {"desc": "Draw", "odds": 3.81},
                    {"desc": "Away", "odds": 3.17},
                ],
            })
        doc = {"bizCode": 10000, "data": {"markets": markets}}
        return {"sr:match:1": (doc, "2026-12-29T06:00:00Z")}

    def test_double_chance_complete_triple_cross_checked(self):
        # Option E: triple margin-removed on fair sum 2, and
        # the complete partition derives the same claim inside
        # 2 percentage points, so the label says cross-checked.
        _snapshot, prices, report = self.inputs(
            [self.dc_verdict()], self.dc_payload())
        entry = prices[("sr:match:1", "Double Chance", "",
                        "Home or Draw")]
        raw = [1 / 1.30, 1 / 1.22, 1 / 1.66]
        expected = round(100.0 * raw[0] / (sum(raw) / 2.0), 2)
        self.assertEqual(entry["odds"], 1.30)
        self.assertEqual(entry["implied_prob"], expected)
        self.assertEqual(
            entry["devig_method"],
            "proportional_refresh_double_chance_triple_"
            "cross_checked")
        self.assertEqual(report["double_chance_priced"], 1)
        self.assertEqual(report["double_chance_cross_checked"], 1)
        self.assertEqual(report["double_chance_no_cross_check"], 0)

    def test_double_chance_disagreeing_partition_refuses(self):
        payloads = self.dc_payload(partition_outcomes=[
            {"desc": "Home", "odds": 1.50},
            {"desc": "Draw", "odds": 4.00},
            {"desc": "Away", "odds": 6.00},
        ])
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs([self.dc_verdict()], payloads)
        self.assertIn("double_chance_cross_check_disagreement",
                      str(caught.exception))

    def test_double_chance_without_partition_labelled(self):
        _snapshot, prices, report = self.inputs(
            [self.dc_verdict()], self.dc_payload(partition=False))
        entry = prices[("sr:match:1", "Double Chance", "",
                        "Home or Draw")]
        self.assertEqual(
            entry["devig_method"],
            "proportional_refresh_double_chance_triple_"
            "no_cross_check")
        self.assertEqual(report["double_chance_no_cross_check"], 1)

    def test_double_chance_incomplete_triple_refuses(self):
        # Either field naming Double Chance routes to Option E,
        # whatever label the other field carries, and an
        # incomplete triple refuses by name in every shape.
        rows = [
            verdict(market="Double Chance", specifier="",
                    outcome="Home or Draw",
                    market_family="double_chance"),
            verdict(market="Double Chance", specifier="",
                    outcome="Home or Draw",
                    market_family="engine_label"),
            verdict(market="1X2", specifier="",
                    outcome="Home or Draw",
                    market_family="double_chance"),
            # Separator variants name the same market family.
            # They must not bypass the pending pricing decision.
            verdict(market="Double-Chance", specifier="",
                    outcome="Home or Draw",
                    market_family="engine_label"),
            verdict(market="Double_Chance", specifier="",
                    outcome="Home or Draw",
                    market_family="engine_label"),
            verdict(market="Double/Chance", specifier="",
                    outcome="Home or Draw",
                    market_family="engine_label"),
            verdict(market="DoubleChance", specifier="",
                    outcome="Home or Draw",
                    market_family="engine_label"),
            verdict(market="1X2", specifier="",
                    outcome="Home or Draw",
                    market_family="engine-double-chance"),
            verdict(market="1X2", specifier="",
                    outcome="Home or Draw",
                    market_family="engine/double chance/label"),
            verdict(market="1X2", specifier="",
                    outcome="Home or Draw",
                    market_family="doublechance"),
            self.dc_verdict(),
            self.dc_verdict(market_family="engine_label"),
            self.dc_verdict(
                market="1X2",
                bookAs={"market_id": "10", "market_name": "1X2",
                        "selection_desc": "Home or Draw",
                        "specifier": ""}),
        ]
        payloads = self.dc_payload(dc_outcomes=[
            {"desc": "Home or Draw", "odds": 1.30},
            {"desc": "Home or Away", "odds": 1.22},
        ])
        # The 1X2-named row prices from a market of that name.
        payloads["sr:match:1"][0]["data"]["markets"].append({
            "id": "10", "name": "1X2", "specifier": "",
            "outcomes": [
                {"desc": "Home or Draw", "odds": 1.30},
                {"desc": "Home or Away", "odds": 1.22},
            ]})
        for row in rows:
            with self.subTest(market=row["market"],
                              family=row.get("market_family")):
                with self.assertRaises(
                        SnapshotWiringError) as caught:
                    self.inputs([row], payloads)
                self.assertIn("double_chance_triple_incomplete",
                              str(caught.exception))

    def test_double_chance_1up_refuses_as_unruled(self):
        row = self.dc_verdict(
            market="Double Chance - 1UP",
            bookAs={"market_id": "10",
                    "market_name": "Double Chance - 1UP",
                    "selection_desc": "Home or Draw",
                    "specifier": ""})
        # The payload carries no 1UP market, so the exact
        # market is also gone; the unruled variant must refuse
        # first, never as an exact-market-gone exception.
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs([row], self.dc_payload())
        self.assertIn("double_chance_variant_unruled",
                      str(caught.exception))
        self.assertNotIn("exact_market_gone",
                         str(caught.exception))

    def test_duplicate_outcome_description_refuses_by_name(self):
        # Two prices for one outcome identity is ambiguous;
        # last-match must never price the triple silently.
        payloads = self.dc_payload(dc_outcomes=[
            {"desc": "Home or Draw", "odds": 1.30},
            {"desc": "Home or Draw", "odds": 1.45},
            {"desc": "Home or Away", "odds": 1.22},
            {"desc": "Draw or Away", "odds": 1.66},
        ])
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs([self.dc_verdict()], payloads)
        self.assertIn("duplicate_outcome_description",
                      str(caught.exception))
        self.assertIn("Home or Draw", str(caught.exception))
        # The partition market refuses the same way.
        payloads = self.dc_payload(partition_outcomes=[
            {"desc": "Home", "odds": 2.12},
            {"desc": "Home", "odds": 2.40},
            {"desc": "Draw", "odds": 3.81},
            {"desc": "Away", "odds": 3.17},
        ])
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs([self.dc_verdict()], payloads)
        self.assertIn("duplicate_outcome_description",
                      str(caught.exception))

    def test_bucket_id_no_selections_and_no_book_identity(self):
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs([verdict()], collected(),
                        snapshot_id="bucket:abc")
        self.assertIn("bucket_provenance", str(caught.exception))
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs([{"verdict": "NO_BET"}], collected())
        self.assertIn("no_selections", str(caught.exception))
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs([verdict(bookAs=None)], collected())
        self.assertIn("book_identity_missing",
                      str(caught.exception))

    def test_book_identity_other_selection_refuses(self):
        # A booking identity naming another market, line or
        # outcome must refuse, never price that selection and
        # stamp it onto the verdict identity.
        books = [
            ({"market_id": "18", "market_name": "Both Teams Score",
              "selection_desc": "Over", "specifier": "2.5"},
             "market"),
            ({"market_id": "18", "market_name": "Total Goals",
              "selection_desc": "Over", "specifier": "3.5"},
             "specifier"),
            ({"market_id": "18", "market_name": "Total Goals",
              "selection_desc": "Under", "specifier": "2.5"},
             "outcome"),
        ]
        for book, field in books:
            with self.subTest(field=field):
                with self.assertRaises(
                        SnapshotWiringError) as caught:
                    self.inputs(
                        [verdict(bookAs=book)], collected())
                self.assertIn("book_identity_mismatch",
                              str(caught.exception))
                self.assertIn(field, str(caught.exception))

    def test_book_specifier_dialect_normalisation_allowed(self):
        # The refresh reader folds hcp=1:0 to the hcp=1 line;
        # that recorded dialect is the same identity, not a
        # different line.
        row = verdict(
            market="Handicap", specifier="hcp=1:0",
            bookAs={"market_id": "18", "market_name": "Handicap",
                    "selection_desc": "Over",
                    "specifier": "hcp=1"})
        doc = payload(specifier="hcp=1")
        doc["data"]["markets"][0]["name"] = "Handicap"
        payloads = {"sr:match:1": (
            doc, "2026-12-29T06:00:00Z")}
        _snapshot, prices, _report = self.inputs([row], payloads)
        self.assertEqual(len(prices), 1)

    def test_non_partition_market_supplies_price_only(self):
        doc = payload()
        doc["data"]["markets"][0]["outcomes"] = [
            {"desc": "Over", "odds": 1.50},
            {"desc": "Under", "odds": 1.50},
            {"desc": "Exactly", "odds": 1.50},
        ]
        payloads = {"sr:match:1": (
            doc, "2026-12-29T06:00:00Z")}
        _snapshot, prices, report = self.inputs(
            [verdict()], payloads)
        self.assertEqual(
            prices[("sr:match:1", "Total Goals", "2.5", "Over")],
            1.50)
        self.assertEqual(report["implied_supplied"], 0)

    def test_final_pick_other_identity_refuses(self):
        row = verdict(arbiter={"final_pick": {
            "market": "Total Goals", "specifier": "3.5",
            "outcome": "Over", "odds": 2.40}})
        with self.assertRaises(SnapshotWiringError) as caught:
            self.inputs([row], collected())
        self.assertIn("final_identity_mismatch",
                      str(caught.exception))

    def test_dict_entry_shape_is_the_same_record_named(self):
        payloads = {"sr:match:1": {
            "payload": payload(),
            "retrieved_at": "2026-12-29T06:00:00Z"}}
        _snapshot, prices, _report = self.inputs(
            [verdict()], payloads)
        self.assertEqual(len(prices), 1)


if __name__ == "__main__":
    unittest.main()
