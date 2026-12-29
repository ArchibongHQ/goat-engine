#!/usr/bin/env python3
"""Synthetic tests for the per-family consumption census (lane 6075d).

Arrival is not consumption. A family counts as consumed for a
fixture field only when a reader stamp names the same family, the
same Sportradar event identifier and the same field, and names the
reader that read it. Every payload here is synthetic. No network
call is made and no consumption is fabricated.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import family_consumption_census as fcc

E1 = "sr:match:111"
E2 = "sr:match:222"


def arrival(family, event_id=E1, field="identity"):
    return {"family": family, "eventId": event_id, "field": field}


def stamp(family, event_id=E1, field="identity", reader="reader.py",
          **kw):
    row = {"family": family, "eventId": event_id, "field": field,
           "reader": reader}
    row.update(kw)
    return row


class ArrivalIsNotConsumption(unittest.TestCase):
    def test_arrival_without_stamp_is_not_consumed(self):
        census = fcc.family_consumption_census(
            [arrival("espn_fixture_discovery")], [])
        fam = census["families"]["espn_fixture_discovery"]
        self.assertEqual(fam["arrived"], 1)
        self.assertEqual(fam["consumed"], 0)
        self.assertEqual(fam["arrival_only"], 1)
        self.assertFalse(census["launch_proven"])

    def test_matching_reader_stamp_consumes(self):
        census = fcc.family_consumption_census(
            [arrival("espn_fixture_discovery")],
            [stamp("espn_fixture_discovery")])
        fam = census["families"]["espn_fixture_discovery"]
        self.assertEqual(fam["consumed"], 1)
        self.assertEqual(fam["arrival_only"], 0)
        self.assertEqual(fam["consumed_unsigned"], 1)
        # An unsigned stamp proves a read happened. It does not
        # prove the stamp was not forged, so launch stays unproven
        # until the HMAC gate Peter owns is settled.
        self.assertFalse(census["launch_proven"])
        self.assertIn("hmac_signing", census["blocking_gates"])

    def test_stamp_for_another_family_does_not_consume(self):
        census = fcc.family_consumption_census(
            [arrival("espn_fixture_discovery")],
            [stamp("bbc_sport_fixture_discovery")])
        fam = census["families"]["espn_fixture_discovery"]
        self.assertEqual(fam["consumed"], 0)
        self.assertEqual(fam["arrival_only"], 1)
        other = census["families"]["bbc_sport_fixture_discovery"]
        self.assertEqual(other["stamp_without_arrival"], 1)
        self.assertEqual(other["consumed"], 0)

    def test_stamp_for_another_fixture_or_field_does_not_consume(self):
        census = fcc.family_consumption_census(
            [arrival("espn_fixture_discovery")],
            [stamp("espn_fixture_discovery", event_id=E2),
             stamp("espn_fixture_discovery", field="lineups")])
        fam = census["families"]["espn_fixture_discovery"]
        self.assertEqual(fam["consumed"], 0)
        self.assertEqual(fam["stamp_without_arrival"], 2)

    def test_stamp_without_a_named_reader_is_refused(self):
        census = fcc.family_consumption_census(
            [arrival("espn_fixture_discovery")],
            [stamp("espn_fixture_discovery", reader=""),
             {"family": "espn_fixture_discovery", "eventId": E1,
              "field": "identity"}])
        fam = census["families"]["espn_fixture_discovery"]
        self.assertEqual(fam["consumed"], 0)
        self.assertEqual(fam["refused_stamps"], 2)

    def test_duplicate_arrivals_and_stamps_count_once(self):
        census = fcc.family_consumption_census(
            [arrival("espn_fixture_discovery")] * 3,
            [stamp("espn_fixture_discovery")] * 2)
        fam = census["families"]["espn_fixture_discovery"]
        self.assertEqual((fam["arrived"], fam["consumed"]), (1, 1))

    def test_every_registry_family_is_reported_even_when_empty(self):
        census = fcc.family_consumption_census([], [])
        self.assertEqual(len(census["families"]), 13)
        for fam in census["families"].values():
            self.assertEqual(fam["arrived"], 0)
            self.assertEqual(fam["consumed"], 0)
        # Nothing arrived and nothing consumed is not proof.
        self.assertFalse(census["launch_proven"])

    def test_unknown_family_rows_are_refused_not_invented(self):
        census = fcc.family_consumption_census(
            [arrival("made_up_family")], [stamp("made_up_family")])
        self.assertNotIn("made_up_family", census["families"])
        self.assertEqual(census["refused_unknown_family"], 2)

    def test_family_named_twice_counts_once(self):
        census = fcc.family_consumption_census(
            [arrival("espn_fixture_discovery")],
            [stamp("espn_fixture_discovery")],
            families=["espn_fixture_discovery"] * 2)
        self.assertEqual(list(census["families"]),
                         ["espn_fixture_discovery"])
        self.assertEqual(
            census["families"]["espn_fixture_discovery"]["arrived"],
            1)

    def test_extra_family_must_be_named_explicitly(self):
        census = fcc.family_consumption_census(
            [arrival("weather_met_norway", field="wind")],
            [stamp("weather_met_norway", field="wind")],
            extra_families=["weather_met_norway"])
        fam = census["families"]["weather_met_norway"]
        self.assertEqual(fam["consumed"], 1)
        self.assertIn("geonames_credentials",
                      fam["applicable_peter_gates"])


class SignatureProof(unittest.TestCase):
    def test_self_asserted_signature_is_not_trusted(self):
        census = fcc.family_consumption_census(
            [arrival("espn_fixture_discovery")],
            [stamp("espn_fixture_discovery", signature="deadbeef")])
        fam = census["families"]["espn_fixture_discovery"]
        self.assertEqual(fam["consumed"], 1)
        self.assertEqual(fam["consumed_signed_verified"], 0)
        self.assertEqual(fam["consumed_unsigned"], 1)
        self.assertFalse(census["launch_proven"])

    def test_verified_signature_can_prove_launch(self):
        seen = []

        def verifier(row):
            seen.append(row["family"])
            return row.get("signature") == "good"

        census = fcc.family_consumption_census(
            [arrival("espn_fixture_discovery")],
            [stamp("espn_fixture_discovery", signature="good")],
            families=["espn_fixture_discovery"],
            signature_verifier=verifier)
        fam = census["families"]["espn_fixture_discovery"]
        self.assertEqual(fam["consumed_signed_verified"], 1)
        self.assertEqual(seen, ["espn_fixture_discovery"])
        self.assertTrue(census["launch_proven"])
        self.assertEqual(census["blocking_gates"], [])

    def test_verifier_rejection_and_error_fail_closed(self):
        for verifier in (lambda row: False,
                         lambda row: 1 / 0):
            census = fcc.family_consumption_census(
                [arrival("espn_fixture_discovery")],
                [stamp("espn_fixture_discovery", signature="x")],
                families=["espn_fixture_discovery"],
                signature_verifier=verifier)
            fam = census["families"]["espn_fixture_discovery"]
            self.assertEqual(fam["consumed_signed_verified"], 0)
            self.assertFalse(census["launch_proven"])


class PeterGates(unittest.TestCase):
    def test_gates_are_named_with_peter_as_owner(self):
        gates = {g["gate"]: g for g in fcc.PETER_GATES}
        self.assertEqual(
            set(gates),
            {"hmac_signing", "geonames_credentials",
             "vendor_credentials"})
        for gate in gates.values():
            self.assertEqual(gate["owner"], "Peter")
            self.assertEqual(gate["status"],
                             "pending_peter_decision")
            self.assertTrue(gate["effect"])

    def test_census_line_names_arrival_and_consumption_apart(self):
        census = fcc.family_consumption_census(
            [arrival("espn_fixture_discovery"),
             arrival("espn_fixture_discovery", event_id=E2)],
            [stamp("espn_fixture_discovery")])
        line = fcc.census_line(census, "espn_fixture_discovery")
        self.assertIn("arrived 2", line)
        self.assertIn("consumed 1", line)
        self.assertIn("arrival only 1", line)


if __name__ == "__main__":
    unittest.main()
