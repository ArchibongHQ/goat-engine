"""Basket link contract, Peter 1 Jan 2027 all slips emit gate.

Purpose: prove basket subentries, links, alias judging, dropped
records and denominators at source. Inputs are injected seams.
Outputs are plain dicts. Failure names the row and cause.
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import basket_contract
import booking_links
import json
import create_whatsapp_jobs
import featured12_builder as fb
import scoring
from slip_contract import expand_singles_basket


def leg(i, odds=1.8):
    now = datetime.now(timezone.utc)
    kickoff = now + timedelta(minutes=20)
    return {"event_id": "e%d" % i, "fixture": "A%d v B%d" % (i, i),
            "market": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over", "bookie_odds": odds, "model_prob": .65,
            "kickoff_iso": kickoff.isoformat(),
            "sharp_record": {
                "event_id": "e%d" % i, "provider": "oddspapi",
                "bookmaker": "pinnacle", "captured_at": now.isoformat(),
                "kickoff": kickoff.isoformat(), "market": "Over/Under",
                "specifier": "total=2.5", "active": True,
                "outcomes": {"Over": 1.7, "Under": 2.1},
                "declared_partition": ["Over", "Under"],
                "target_outcome": "Over"}}


class BasketContractTest(unittest.TestCase):
    def test_caps_and_denominators(self):
        self.assertEqual(
            basket_contract.denominators(8, 10, 13, 3, featured_aliases=1, adopted_aliases=2),
            {"row_denominator": 63, "expanded_denominator": 79,
             "link_eligible_denominator": 16,
             "featured_subentries": 8, "adopted_subentries": 10,
             "scoring_denominator_featured": 7,
             "scoring_denominator_adopted": 8})
        with self.assertRaisesRegex(ValueError, "featured.*cap.*8"):
            basket_contract.subentries("featured12_singles_basket",
                                       [leg(i) for i in range(9)], 8)
        with self.assertRaisesRegex(ValueError, "adopted.*cap.*10"):
            basket_contract.subentries("singles_basket",
                                       [leg(i) for i in range(11)], 10)

    def test_subentry_identity_state(self):
        rows = basket_contract.subentries(
            "featured12_singles_basket", [leg(1), leg(2)], 8)
        self.assertEqual([r["subentry_id"] for r in rows],
                         ["featured12_singles_basket:01",
                          "featured12_singles_basket:02"])
        self.assertTrue(all(r["state"] == "bookable" for r in rows))
        self.assertTrue(all(r["code"] is None and r["sportybet_link"] is None
                            for r in rows))

    def test_expand_refuses_cap_and_inherited_code(self):
        with self.assertRaisesRegex(ValueError, "cap"):
            expand_singles_basket([{"category": "singles_basket",
                                    "legs": [leg(i) for i in range(11)]}])
        with self.assertRaisesRegex(ValueError, "inherited"):
            expand_singles_basket([{"category": "singles_basket",
                                    "legs": [leg(1)], "code": "ABC123"}])

    def test_leg_identity_selection_alias_and_scoring_malformed(self):
        one = leg(1)
        two = {**leg(1), "outcome": None, "selection": "Over"}
        self.assertEqual(basket_contract.leg_identity(one),
                         basket_contract.leg_identity(two))
        with self.assertRaisesRegex(ValueError, "duplicate leg"):
            basket_contract.subentries("singles_basket", [one, two], 10)
        booked = [{"eventId": "e1", "bound_market": "Over/Under",
                   "bound_specifier": "total=2.5", "bound_outcome": "Over",
                   "bound_odds": 1.8}]
        for entry in (
                {"code": ["ABC123"], "booked_legs": booked},
                {"code": {"x": 1}, "booked_legs": booked},
                {"code": 123456, "booked_legs": booked},
                {"code": "ABC123", "alias_of": [], "booked_legs": booked},
                {"code": "ABC123", "alias_of": False,
                 "booked_legs": booked},
                {"code": "ABC123", "alias_target": 0,
                 "booked_legs": booked}):
            self.assertEqual(
                scoring.score_booked_slips({"slips": {"x": entry}}, {}), {})

    def test_expand_allowlist_and_malformed_shapes(self):
        out = expand_singles_basket([{
            "category": "singles_basket", "legs": [leg(1)],
            "status": "BOOKED", "evil": {"code": "ABC123"}}])
        self.assertEqual(len(out), 1)
        for field in ("status", "evil"):
            self.assertNotIn(field, out[0])
        for slip in (
                {"category": "singles_basket", "legs": "bad"},
                {"category": "singles_basket", "legs": {"x": leg(1)}},
                {"category": "singles_basket", "subentries": "bad"},
                {"category": "singles_basket", "subentries": {"x": {}}},
                {"category": "singles_basket",
                 "subentries": [{"legs": "bad"}]},
                {"category": "singles_basket",
                 "subentries": [{"legs": [leg(1), leg(2)]}]}):
            with self.assertRaises(ValueError):
                expand_singles_basket([slip])

    def test_review_round_two_shapes(self):
        booked = [{"eventId": "e1", "bound_market": "M",
                   "bound_specifier": "s", "bound_outcome": "Over",
                   "bound_odds": 1.8}]
        self.assertEqual(scoring.score_booked_slips(
            {"slips": {"x": {"code": "TEST01", "state": ["alias"],
                             "booked_legs": booked}}}, {}), {})
        self.assertEqual(
            basket_contract.scoring_denominator([{"code": "ABC12É"}]), 0)
        with self.assertRaises(ValueError):
            expand_singles_basket([{"category": "singles_basket",
                                    "legs": [{}]}])
        with self.assertRaises(ValueError):
            expand_singles_basket([{"category": "singles_basket", "legs": [
                {**leg(1), "bookingCode": "TEST01"}]}])
        out = expand_singles_basket([{
            "category": "singles_basket", "legs": [leg(1)],
            "requested_legs": -1, "shortfall": "TEST01",
            "label_class": "lottery", "step_up_only": True}])
        self.assertNotIn("requested_legs", out[0])
        self.assertNotIn("shortfall", out[0])
        self.assertEqual(out[0]["label_class"], "clean")
        self.assertFalse(out[0]["step_up_only"])

    def test_excepted_parent_and_nested_code_refused(self):
        for slip in (
                {"category": "singles_basket", "status": "unavailable",
                 "legs": [leg(1)]},
                {"category": "singles_basket", "state": "named_exception",
                 "legs": [leg(1)]},
                {"category": "singles_basket",
                 "legs": [{**leg(1), "Code": "TEST01"}]},
                {"category": "singles_basket",
                 "legs": [{**leg(1), "meta": {"codes": ["TEST01"]}}]}):
            with self.assertRaises(ValueError):
                expand_singles_basket([slip])

    def test_featured_below_minimum_discarded_named(self):
        spec = fb.SPEC["singles_basket"]
        out = fb._compile(spec, [], {}, [])
        self.assertEqual(out["discarded_count"], 0)
        self.assertIn("subentries", out)
        self.assertIn("discarded_legs", out)

    def test_featured_booking_one_link_per_subentry_partial(self):
        slip = {"key": "singles_basket", "name": "Singles Basket",
                "row_id": "featured12_singles_basket",
                "source_key": "singles_basket", "section": "featured12",
                "type": "individual_codes", "status": "BOOKED",
                "booking_eligible": True,
                "legs": [{**leg(i), "data_tier": 1, "league": "L%d" % i,
                          "family": "f%d" % i} for i in (1, 2, 3)],
                "legs_count": 3, "target_legs": 6,
                "sportybet_link": "https://stale.example/old"}
        board = {"slips": [slip]}
        codes = iter(["AAA111", None, "CCC333"])
        out = fb.book_featured12(
            board, lambda l: {"odds": 1.8}, lambda chunk: next(codes),
            link_builder=lambda c: "https://www.sportybet.com/ng/?shareCode=" + c,
            reload_code=lambda c: [("e1", "Over/Under", "total=2.5", "Over")]
            if c == "AAA111" else [("e3", "Over/Under", "total=2.5", "Over")])
        got = out["slips"][0]
        self.assertEqual(len(got["subentries"]), 3)
        self.assertEqual([s["state"] for s in got["subentries"]],
                         ["bookable", "named_exception", "bookable"])
        self.assertEqual([s["sportybet_link"] for s in got["subentries"]],
                         ["https://www.sportybet.com/ng/?shareCode=AAA111",
                          None,
                          "https://www.sportybet.com/ng/?shareCode=CCC333"])
        self.assertNotIn("stale", str(got.get("sportybet_link")))

    def test_featured_rebind_dropped_named_stale_cleared(self):
        slip = {"key": "singles_basket", "status": "BOOKED",
                "booking_eligible": True, "legs": [leg(1), leg(2), leg(3)],
                "sportybet_link": "https://stale.example/old",
                "booking_code": "OLD123", "booking_codes": ["OLD123"]}
        live = {"e1": {"odds": 1.8}, "e2": {"suspended": True},
                "e3": {"odds": 1.8}}
        # sharp revalidation may drop all in unit seam; dropped must name.
        out = fb.rebind_featured(slip, live)
        self.assertIn("dropped_legs", out)
        self.assertEqual(out["dropped_count"], len(out["dropped_legs"]))
        self.assertIsNone(out.get("sportybet_link"))
        self.assertIsNone(out.get("booking_code"))


    def test_canonical_link_fixture(self):
        path = os.path.join(os.path.dirname(__file__), "..", "fixtures",
                            "canonical_link_cases.json")
        with open(path) as handle:
            cases = json.load(handle)["cases"]
        for case in cases:
            self.assertEqual(
                booking_links.link_status(case["code"], case["recorded"]),
                case["status"], case)
            if case["url"]:
                self.assertEqual(
                    booking_links.load_url(case["code"], case["recorded"]),
                    case["url"], case)



class LegIdentityCanonicalTest(unittest.TestCase):
    def test_whitespace_and_specifier_format_one_identity(self):
        self.assertEqual(
            basket_contract.leg_identity(
                {"event_id": "e1", "market": "m",
                 "outcome": "over  2.5"}),
            basket_contract.leg_identity(
                {"event_id": "e1", "market": "m",
                 "outcome": "over 2.5"}))
        self.assertEqual(
            basket_contract.leg_identity(
                {"event_id": "e1", "market": "m",
                 "specifier": "total=2.50", "outcome": "over"}),
            basket_contract.leg_identity(
                {"event_id": "e1", "market": "m",
                 "specifier": 2.5, "outcome": "over"}))
    def test_specifier_underscore_and_exponent_stay_distinct(self):
        base = {"event_id": "e1", "market": "m", "outcome": "over"}
        self.assertNotEqual(
            basket_contract.leg_identity({**base, "specifier": "2_5"}),
            basket_contract.leg_identity({**base, "specifier": "25"}))
        self.assertNotEqual(
            basket_contract.leg_identity({**base, "specifier": "1e999"}),
            basket_contract.leg_identity({**base, "specifier": "10e998"}))
        self.assertNotEqual(
            basket_contract.canonical_identity_tuple([None, "m", "", "o"]),
            basket_contract.canonical_identity_tuple(["none", "m", "", "o"]))
    def test_whatsapp_duplicate_specifier_spellings_gate(self):
        import tempfile
        def sub(i, code, spec):
            return {"subentry_id": "singles_basket:%02d" % i,
                    "subentry_index": i, "state": "bookable",
                    "code": code,
                    "legs": [{"event_id": "e1", "market": "Total",
                              "specifier": spec, "outcome": "Over"}]}
        doc = {"codes": {}, "slips": [{
            "category": "singles_basket", "status": "booked",
            "state": "bookable",
            "subentries": [sub(1, "ABC123", "total=1.50"),
                           sub(2, "DEF456", "1.5")]}]}
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "codes.json"), "w") as f:
                json.dump(doc, f)
            lines = create_whatsapp_jobs.slip_lines(d, "2027-01-01")
        self.assertFalse(any("ABC123" in x or "DEF456" in x
                             for x in lines), lines)


if __name__ == "__main__":
    unittest.main()
