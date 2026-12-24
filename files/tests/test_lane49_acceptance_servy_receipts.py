import copy
import json
import os
import sys
import tempfile
from unittest import mock
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import board_acceptance_gate as gate
import delivery_receipts as receipts
import book_main_slips
import book_slips_api
import build_report
import build_telegram_codes_message as telegram_codes
import run_checklist
import slip_builder
import worker_sequencer as servy
from test_board_acceptance_gate_20261224 import booked_leg, good_board


class Lane49Tests(unittest.TestCase):
    def assess(self, board):
        return gate.assess_final_board(**copy.deepcopy(board))

    def test_suite_repo_head_binds_exact_head(self):
        board = good_board()
        head = "a" * 40
        board["suite"] = {"status": "PASS", "exit_code": 0,
                          "repo_head": head}
        board["expected_head"] = head
        result = self.assess(board)
        self.assertTrue(result["passed"], result)
        board["expected_head"] = "b" * 40
        result = self.assess(board)
        self.assertTrue(any("suite head" in x and "does not equal" in x
                            for x in result["failures"]), result)

    def _exact_leg(self, event, home, away, market, specifier,
                   outcome, odds):
        return {
            "eventId": event, "home": home, "away": away,
            "bound_market": market, "bound_specifier": specifier,
            "bound_outcome": outcome, "bound_odds": odds,
        }

    def _add_booking(self, board, category, display, code, legs,
                     requested):
        total = 1.0
        for leg in legs:
            total *= leg["bound_odds"]
        board["booking"]["slips"][category] = {
            "category": category, "display_name": display,
            "code": code, "verified": True,
            "requested_count": requested,
            "booked_count": len(legs),
            "totalOdds": round(total, 2),
            "booked_legs": copy.deepcopy(legs),
        }
        if code not in board["report_html"]:
            board["report_html"] += " " + code
        return board["booking"]["slips"][category]

    def test_exact_24dec_duplicate_claims_fail_and_alias_shape_passes(self):
        board = good_board()
        l5_legs = [
            self._exact_leg(
                "dinamo-tirana", "FC Dinamo City", "KF Tirana",
                "1st Half Over/Under", "total=0.5", "Over 0.5", 1.51),
            self._exact_leg(
                "dodoma-young-africans", "Dodoma FC",
                "Young Africans SC", "Draw Or Any Clean Sheet", "",
                "Yes", 1.34),
            self._exact_leg(
                "ceramica-ahly", "Ceramica Cleopatra", "AL Ahly SC",
                "1X2", "", "Home", 4.00),
        ]
        self.assertEqual(round(1.51 * 1.34 * 4.00, 2), 8.09)
        self._add_booking(board, "bold_10", "Bold 10", "L5TVY8",
                          l5_legs, requested=7)
        self._add_booking(board, "banker_treble", "Banker Treble",
                          "L5TVY8", l5_legs, requested=3)
        gq_legs = [
            self._exact_leg(
                "ceramica-ahly", "Ceramica Cleopatra", "AL Ahly SC",
                "Handicap", "handicap=2.5", "Home +2.5", 1.09),
            self._exact_leg(
                "suez-modern", "Suez Petrojet", "Modern Sport FC",
                "Over/Under", "total=1.5", "Over 1.5", 1.43),
            self._exact_leg(
                "dodoma-young-africans", "Dodoma FC",
                "Young Africans SC", "Double Chance", "",
                "Home or Draw", 3.33),
            self._exact_leg(
                "tru-juice-montego", "Tru-Juice FC",
                "Montego Bay United", "2nd Half Home To Win To Nil",
                "", "Yes", 3.70),
        ]
        self._add_booking(board, "value_picks", "Value Picks",
                          "GQBNX4", gq_legs, requested=5)
        self._add_booking(board, "ev_plus_six", "EV+ Six", "GQBNX4",
                          gq_legs, requested=4)

        result = self.assess(board)
        text = "\n".join(result["failures"])
        self.assertFalse(result["passed"], result)
        self.assertIn("duplicate code L5TVY8 spans banker_treble and "
                      "bold_10 with identical leg sets", text)
        self.assertIn("duplicate code GQBNX4 spans value_picks and "
                      "ev_plus_six with identical leg sets", text)
        self.assertIn("never two category claims on one code", text)
        self.assertEqual(
            {row["code"] for row in
             result["metrics"]["duplicate_code_claims"]},
            {"L5TVY8", "GQBNX4"})

        entries = [(name, board["booking"]["slips"][name]) for name in (
            "bold_10", "banker_treble", "value_picks", "ev_plus_six")]
        aliases = slip_builder.canonicalise_identical_code_claims(
            entries,
            leg_key=lambda leg: (
                leg.get("eventId"), leg.get("bound_market"),
                leg.get("bound_specifier"), leg.get("bound_outcome")))
        self.assertEqual(
            {(row["code"], row["canonical_category"],
              row["alias_category"]) for row in aliases},
            {("L5TVY8", "banker_treble", "bold_10"),
             ("GQBNX4", "ev_plus_six", "value_picks")})
        result = self.assess(board)
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["metrics"]["alias_categories"],
                         ["bold_10", "value_picks"])
        self.assertEqual(
            {row["code"] for row in
             result["metrics"]["canonical_alias_codes"]},
            {"L5TVY8", "GQBNX4"})
        board["codes"] = {"codes": {
            "Bold 10": "L5TVY8", "Banker Treble": "L5TVY8",
            "Value Picks": "GQBNX4", "EV+ Six": "GQBNX4"},
            "drops": []}
        result = self.assess(board)
        text = "\n".join(result["failures"])
        self.assertIn("duplicate code L5TVY8 spans banker_treble and "
                      "bold_10 in the codes map", text)
        self.assertIn("duplicate code GQBNX4 spans ev_plus_six and "
                      "value_picks in the codes map", text)

    def test_distinct_lawful_set_passes_and_different_sets_one_code_fail(self):
        board = good_board()
        board["booking"]["slips"]["steady_2"]["booked_legs"] = [
            booked_leg("e3"), booked_leg("e4")]
        result = self.assess(board)
        self.assertTrue(result["passed"], result)
        board["booking"]["slips"]["steady_2"]["code"] = "CODE00"
        result = self.assess(board)
        self.assertTrue(any("duplicate code CODE00" in x
                            and "different leg sets" in x
                            for x in result["failures"]), result)

    def test_generation_mismatch_and_stale_withheld_artefacts_are_named(self):
        board = good_board()
        board["arbiter"]["generation_id"] = "gen-old"
        board["slips"]["generation_id"] = "gen-new"
        board["arbiter"]["withheld"] = True
        board["arbiter"]["booking_allowed"] = False
        board["arbiter"]["summary"]["withheld"] = False
        board["release_gate"] = {"passed": False, "withheld": True,
                                 "generation_id": "gen-old"}
        board["file_times"] = {
            "verdicts": 90, "arbiter": 100, "slips": 110,
            "booking": 120, "codes": 121, "release": 105,
            "checklist": 130, "report": 131, "delivery": 140}
        result = self.assess(board)
        text = "\n".join(result["failures"])
        self.assertIn("generation identity mismatch", text)
        self.assertIn("stale withheld Arbiter record", text)
        self.assertIn("Arbiter withheld state is inconsistent", text)
        self.assertIn("stale failed release gate", text)

    def test_multi_correction_receipts_one_file_and_legacy_sibling_merge(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "delivery_receipts.json")
            receipts.declare_correction(
                path, correction_id="corr-1",
                prior_withheld_message_id=205,
                cancelled_codes=["OLD01"])
            for channel, message in (("telegram", "206"),
                                     ("whatsapp", "wa-1"),
                                     ("main", "main-1")):
                receipts.record_receipt(
                    path, channel=channel, kind="correction",
                    correction_id="corr-1", message_id=message,
                    supersedes_message_id=205 if channel == "telegram" else None,
                    text="Correction supersedes withheld message 205. "
                         "OLD01 do not use.",
                    sent_at="2026-12-24T18:13:00+01:00")
            receipts.declare_correction(
                path, correction_id="corr-2",
                prior_withheld_message_id=206, cancelled_codes=[])
            for channel, message in (("telegram", "210"),
                                     ("whatsapp", "wa-2"),
                                     ("main", "main-2")):
                receipts.record_receipt(
                    path, channel=channel, kind="correction",
                    correction_id="corr-2", message_id=message,
                    supersedes_message_id=206 if channel == "telegram" else None,
                    text="Second correction supersedes message 206.",
                    sent_at="2026-12-24T19:04:00+01:00")
            receipts.record_receipt(
                path, channel="whatsapp", kind="feeling_lucky",
                correction_id="corr-2", message_id="lucky-1",
                text="private code text",
                sent_at="2026-12-24T19:08:00+01:00")
            doc = receipts.load_delivery_receipts(path)
            self.assertEqual([x["correction_id"] for x in doc["corrections"]],
                             ["corr-1", "corr-2"])
            self.assertEqual(doc["correction_id"], "corr-2")
            self.assertEqual(doc["cancelled_codes"], ["OLD01"])
            self.assertEqual(len(doc["receipts"]), 7)
            self.assertNotIn("private code text", json.dumps(doc))

            board = good_board()
            board["delivery"] = doc
            board["report_html"] += " OLD01 do not use"
            result = gate.assess_final_board(
                stage="delivered", **copy.deepcopy(board))
            self.assertFalse(any("no sent main receipt" in x
                                 for x in result["failures"]), result)
            self.assertFalse(any("duplicate sent receipt" in x
                                 for x in result["failures"]), result)

            legacy = os.path.join(folder, "delivery_receipts_correction2.json")
            with open(path, encoding="utf-8") as fh:
                first = json.load(fh)
            first["correction_id"] = "corr-1"
            first["prior_withheld_message_id"] = 205
            first.pop("corrections", None)
            first["receipts"] = first["receipts"][:3]
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(first, fh)
            second = copy.deepcopy(doc)
            second["correction_id"] = "corr-2"
            second["prior_withheld_message_id"] = 206
            second["cancelled_codes"] = []
            second.pop("corrections", None)
            second["receipts"] = second["receipts"][3:]
            for index, receipt in enumerate(second["receipts"], 1):
                receipt["sequence"] = index
            with open(legacy, "w", encoding="utf-8") as fh:
                json.dump(second, fh)
            merged = receipts.load_delivery_receipts_set(folder)
            self.assertEqual([x["correction_id"] for x in merged["corrections"]],
                             ["corr-1", "corr-2"])
            self.assertEqual(len(merged["receipts"]), 7)
            self.assertEqual([x["sequence"] for x in merged["receipts"]],
                             list(range(1, 8)))
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(second, fh)
            with open(legacy, "w", encoding="utf-8") as fh:
                json.dump(first, fh)
            reversed_merged = receipts.load_delivery_receipts_set(folder)
            self.assertEqual(reversed_merged["correction_id"], "corr-2")
            self.assertEqual(
                [x["correction_id"] for x in
                 reversed_merged["corrections"]],
                ["corr-1", "corr-2"])

    def _singles_board(self, basket_canonical=False):
        board = good_board()
        leg = self._exact_leg(
            "tvh-event", "Home", "Away", "Over/Under", "total=1.5",
            "Over 1.5", 1.80)
        single = self._add_booking(
            board, "single_pick", "Single Pick", "TVH4BV", [leg],
            requested=1)
        basket_name = "Singles Basket (separate codes) 01"
        basket = self._add_booking(
            board, basket_name, basket_name, "TVH4BV", [leg],
            requested=1)
        basket["category"] = "singles_basket"
        basket["singles_index"] = 1
        entries = [("single_pick", single), (basket_name, basket)]
        if basket_canonical:
            entries.reverse()
        aliases = slip_builder.canonicalise_identical_code_claims(
            entries, leg_key=slip_builder.booked_leg_key)
        return board, single, basket, aliases

    def test_singles_basket_full_display_alias_all_surfaces(self):
        board, single, basket, aliases = self._singles_board()
        self.assertEqual(aliases[0]["canonical_category"], "single_pick")
        self.assertEqual(aliases[0]["alias_category"],
                         "singles_basket_01")
        self.assertEqual(single["alias_categories"],
                         ["singles_basket_01"])
        self.assertEqual(basket["alias_of"], "single_pick")
        board["codes"] = {
            "codes": {"Single Pick": "TVH4BV"},
            "slips": [
                {"category": "single_pick", "display_name": "Single Pick",
                 "code": "TVH4BV", "status": "booked",
                 "canonical_category": "single_pick",
                 "alias_categories": ["singles_basket_01"],
                 "code_claim": True},
                {"category": "singles_basket_01",
                 "display_name": "Singles Basket (separate codes) 01",
                 "code": "TVH4BV", "status": "alias",
                 "alias_of": "single_pick",
                 "canonical_category": "single_pick",
                 "code_claim": False,
                 "alias_disclosure": basket["alias_disclosure"]}],
            "drops": []}
        result = self.assess(board)
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["metrics"]["alias_categories"],
                         ["singles_basket_01"])

        # Both bookers validate the real full display name shape.
        for module in (book_main_slips, book_slips_api):
            log = {"slips": {
                "single_pick": copy.deepcopy(single),
                "Singles Basket (separate codes) 01":
                    copy.deepcopy(basket)}}
            display = {"single_pick": "Single Pick",
                       "singles_basket":
                           "Singles Basket (separate codes)"}
            module._validate_merged_codes(
                log,
                ["single_pick", "Singles Basket (separate codes) 01"],
                display, {"Single Pick": "TVH4BV"})

        # Checklist booking verification reads the same identity.
        with tempfile.TemporaryDirectory() as folder:
            date = "2026-12-24"
            slip_leg = {"eventId": "tvh-event", "home": "Home",
                        "away": "Away", "market": "Over/Under",
                        "specifier": "total=1.5", "outcome": "Over 1.5",
                        "odds": 1.8, "confidence": 80,
                        "combined_score": 70}
            slips_doc = {"slips": [
                {"name": "Single Pick", "category": "single_pick",
                 "legs": [slip_leg], "combined_odds": 1.8},
                {"name": "Singles Basket (separate codes)",
                 "category": "singles_basket", "legs": [slip_leg],
                 "combined_odds": 1.8}]}
            booked = dict(single["booked_legs"][0],
                          bound_market_id="18")
            booking_doc = {"date": date, "slips": {
                "single_pick": dict(
                    single, booked=1, requested=1, ticket_legs=1,
                    booked_legs=[booked], unmatched=[], error=None),
                "Singles Basket (separate codes) 01": dict(
                    basket, booked=1, requested=1, ticket_legs=1,
                    booked_legs=[booked], unmatched=[], error=None)}}
            for name, doc in (("slips.json", slips_doc),
                              ("codes.json", board["codes"]),
                              ("booking_%s.json" % date, booking_doc),
                              ("verdicts.json", {"verdicts": []})):
                with open(os.path.join(folder, name), "w",
                          encoding="utf-8") as fh:
                    json.dump(doc, fh)
            argv = ["run_checklist.py", folder, "--booking",
                    "booking_%s.json" % date]
            with mock.patch.object(sys, "argv", argv):
                run_checklist.main()
            with open(os.path.join(folder, "checklist.json"),
                      encoding="utf-8") as fh:
                checklist = json.load(fh)
            item = {row["id"]: row for row in checklist["items"]}[
                "book-verify"]
            self.assertEqual(item["status"], "PASS", item)
            text = telegram_codes.build(folder, date)
            self.assertEqual(text.count("SportyBet code: TVH4BV"), 1)
            self.assertIn("not a separate category claim", text)

        slip = {"name": "Single Pick", "category": "single_pick",
                "legs": [{"eventId": "tvh-event"}],
                "leg_summaries": ["leg"], "combined_odds": 1.8,
                "hit_rate": 0.6, "note": ""}
        basket_slip = dict(
            slip, name="Singles Basket (separate codes)",
            category="singles_basket")
        html = build_report.slip_table(
            [slip, basket_slip], {"Single Pick": "TVH4BV"},
            {"single_pick": "Single Pick",
             "singles_basket": "Singles Basket (separate codes)"},
            booked_entries=[single, basket])
        self.assertEqual(html.count("data-copy='TVH4BV'"), 1)
        self.assertIn("not a separate category claim", html)

    def test_singles_basket_canonical_single_pick_alias(self):
        board, single, basket, aliases = self._singles_board(
            basket_canonical=True)
        self.assertEqual(aliases[0]["canonical_category"],
                         "singles_basket_01")
        self.assertEqual(aliases[0]["alias_category"], "single_pick")
        self.assertEqual(single["alias_of"], "singles_basket_01")
        board["codes"] = {
            "codes": {"Singles Basket (separate codes) 01": "TVH4BV"},
            "slips": [
                {"category": "singles_basket_01",
                 "display_name": "Singles Basket (separate codes) 01",
                 "code": "TVH4BV", "status": "booked",
                 "canonical_category": "singles_basket_01",
                 "alias_categories": ["single_pick"],
                 "code_claim": True},
                {"category": "single_pick", "display_name": "Single Pick",
                 "code": "TVH4BV", "status": "alias",
                 "alias_of": "singles_basket_01",
                 "canonical_category": "singles_basket_01",
                 "code_claim": False,
                 "alias_disclosure": single["alias_disclosure"]}],
            "drops": []}
        result = self.assess(board)
        self.assertTrue(result["passed"], result)

    def test_codes_slips_list_duplicate_claim_fails_clean_map(self):
        board, _single, basket, _aliases = self._singles_board()
        board["codes"] = {
            "codes": {"Single Pick": "TVH4BV"},
            "slips": [
                {"category": "single_pick", "display_name": "Single Pick",
                 "code": "TVH4BV", "status": "booked",
                 "code_claim": True},
                {"category": "singles_basket_01",
                 "display_name": "Singles Basket (separate codes) 01",
                 "code": "TVH4BV", "status": "booked",
                 "code_claim": True}],
            "drops": []}
        result = self.assess(board)
        self.assertTrue(any(
            "duplicate code TVH4BV" in failure
            and "codes slips list" in failure
            for failure in result["failures"]), result)
        self.assertTrue(any(
            row.get("surface") == "codes_slips"
            for row in result["metrics"]["duplicate_code_claims"]),
            result)
        self.assertEqual(basket["code_claim"], False)

    def test_latest_declared_unsent_correction_fails_delivery(self):
        board = good_board()
        sent = []
        for sequence, channel in enumerate(
                ("telegram", "whatsapp", "main"), 1):
            sent.append({
                "sequence": sequence, "channel": channel,
                "kind": "correction", "correction_id": "corr-1",
                "message_id": channel + "-1", "status": "sent",
                "sent_at": "2026-12-24T18:0%d:00+01:00" % sequence,
                "supersedes_message_id": 205 if channel == "telegram" else None,
                "text": "Correction supersedes withheld message 205."})
        sent.append({
            "sequence": 4, "channel": "whatsapp",
            "kind": "feeling_lucky", "correction_id": "corr-1",
            "message_id": "lucky-1", "status": "sent",
            "sent_at": "2026-12-24T18:10:00+01:00", "text": ""})
        board["delivery"] = {
            "correction_id": "corr-2",
            "prior_withheld_message_id": 206,
            "cancelled_codes": [],
            "corrections": [
                {"correction_id": "corr-1",
                 "prior_withheld_message_id": 205,
                 "cancelled_codes": []},
                {"correction_id": "corr-2",
                 "prior_withheld_message_id": 206,
                 "cancelled_codes": []}],
            "receipts": sent}
        result = gate.assess_final_board(
            stage="delivered", **copy.deepcopy(board))
        text = "\n".join(result["failures"])
        self.assertIn("no sent telegram receipt for latest correction corr-2", text)
        self.assertIn("no sent whatsapp receipt for latest correction corr-2", text)
        self.assertIn("no sent main receipt for latest correction corr-2", text)
        self.assertIn("Feeling Lucky receipt does not belong to the latest declared correction corr-2", text)

    def test_canonical_multi_file_beside_legacy_sibling_union(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "delivery_receipts.json")
            receipts.declare_correction(
                path, correction_id="corr-1",
                prior_withheld_message_id=205,
                cancelled_codes=["OLD01"])
            for channel in ("telegram", "whatsapp", "main"):
                receipts.record_receipt(
                    path, channel=channel, kind="correction",
                    correction_id="corr-1", message_id=channel + "-1",
                    supersedes_message_id=205 if channel == "telegram" else None,
                    text="Correction supersedes withheld message 205. OLD01 do not use.",
                    sent_at="2026-12-24T18:13:00+01:00")
            receipts.declare_correction(
                path, correction_id="corr-2",
                prior_withheld_message_id=206, cancelled_codes=[])
            for channel in ("telegram", "whatsapp", "main"):
                receipts.record_receipt(
                    path, channel=channel, kind="correction",
                    correction_id="corr-2", message_id=channel + "-2",
                    supersedes_message_id=206 if channel == "telegram" else None,
                    text="Second correction supersedes message 206.",
                    sent_at="2026-12-24T19:04:00+01:00")
            canonical = receipts.load_delivery_receipts(path)
            legacy_doc = {
                "schema": receipts.SCHEMA,
                "correction_id": "corr-2",
                "prior_withheld_message_id": 206,
                "cancelled_codes": ["OLD01"],
                "receipts": [dict(row, sequence=index)
                             for index, row in enumerate(
                                 canonical["receipts"][3:], 1)]}
            legacy = os.path.join(
                folder, "delivery_receipts_correction2.json")
            with open(legacy, "w", encoding="utf-8") as fh:
                json.dump(legacy_doc, fh)
            merged = receipts.load_delivery_receipts_set(folder)
            self.assertEqual(merged["cancelled_codes"], ["OLD01"])
            self.assertEqual(
                merged["corrections"][1]["cancelled_codes"], [])
            self.assertEqual(len(merged["receipts"]), 6)

    def test_suite_expected_head_required_and_copied_stale_time(self):
        board = good_board()
        board["expected_head"] = None
        result = self.assess(board)
        self.assertTrue(any("expected executing head is absent" in x
                            for x in result["failures"]), result)
        board = good_board()
        board["suite"] = {"status": "PASS", "exit_code": 0,
                          "head": "a" * 40}
        result = self.assess(board)
        self.assertTrue(any("carries no repo_head" in x
                            for x in result["failures"]), result)
        board = good_board()
        board["arbiter"]["withheld"] = True
        board["arbiter"]["booking_allowed"] = False
        board["arbiter"]["summary"]["withheld"] = True
        board["arbiter"]["generated_at"] = "2026-12-24T17:03:00+01:00"
        board["file_times"] = {
            "arbiter": 2000000000, "booking": 1798130000,
            "codes": 1798130060, "checklist": 1798130120,
            "report": 1798130180, "delivery": 1798130240}
        result = self.assess(board)
        self.assertTrue(any("stale withheld Arbiter record" in x
                            for x in result["failures"]), result)
        self.assertFalse(result["metrics"]["generation_identity_proven"])

    def test_specifier_alone_makes_booked_legs_distinct(self):
        first = {"eventId": "e1", "bound_market": "Over/Under",
                 "bound_specifier": "total=1.5",
                 "bound_outcome": "Over", "bound_odds": 1.5}
        second = dict(first, bound_specifier="total=2.5")
        self.assertNotEqual(book_main_slips._booked_leg_key(first),
                            book_main_slips._booked_leg_key(second))
        self.assertNotEqual(book_slips_api._booked_leg_key(first),
                            book_slips_api._booked_leg_key(second))
        entries = [
            ("bold_10", {"category": "bold_10", "code": "SAME01",
                         "requested_count": 1, "booked_count": 1,
                         "booked_legs": [first]}),
            ("banker_treble", {"category": "banker_treble",
                               "code": "SAME01", "requested_count": 1,
                               "booked_count": 1,
                               "booked_legs": [second]})]
        aliases = slip_builder.canonicalise_identical_code_claims(
            entries, leg_key=slip_builder.booked_leg_key)
        self.assertEqual(aliases, [])
        self.assertNotIn("code_claim", entries[0][1])
        self.assertNotIn("code_claim", entries[1][1])

    def test_main_booker_basket_canonical_merge_and_stale_joined(self):
        leg = self._exact_leg(
            "tvh-event", "Home", "Away", "Over/Under", "total=1.5",
            "Over 1.5", 1.80)
        display = {"single_pick": "Single Pick",
                   "singles_basket": "Singles Basket (separate codes)"}
        for basket_canonical, existing_joined, expected_joined in (
                (True, "TVH4BV", "TVH4BV"),
                (False, "OLD123", "")):
            board, single, basket, _aliases = self._singles_board(
                basket_canonical=basket_canonical)
            for entry in (single, basket):
                entry.update(requested=1, booked=1, loadUrl="load")
            single["requested_count"] = 2 if basket_canonical else 1
            basket["requested_count"] = 1 if basket_canonical else 2
            with tempfile.TemporaryDirectory() as folder:
                with open(os.path.join(folder, "codes.json"), "w",
                          encoding="utf-8") as fh:
                    json.dump({"codes": {
                        "Single Pick": "TVH4BV",
                        "Singles Basket (separate codes)":
                            existing_joined},
                        "slips": []}, fh)
                log = {"slips": {
                    "single_pick": copy.deepcopy(single),
                    "singles_basket_01": copy.deepcopy(basket)}}
                doc, _path, _had = book_main_slips.merge_codes_doc(
                    log, ["single_pick"], display, {}, "singles_basket",
                    [leg], "2026-12-24", folder, folder, [])
            self.assertEqual(
                doc["codes"]["Singles Basket (separate codes)"],
                expected_joined)
            if basket_canonical:
                self.assertNotIn("Single Pick", doc["codes"])
            else:
                self.assertEqual(doc["codes"]["Single Pick"], "TVH4BV")
            by_category = {row["category"]: row for row in doc["slips"]}
            self.assertIn("singles_basket_01", by_category)
            self.assertEqual(
                by_category["singles_basket_01"]["status"],
                "booked" if basket_canonical else "alias")
            self.assertEqual(
                by_category["single_pick"]["status"],
                "alias" if basket_canonical else "booked")

    def test_numbered_basket_products_and_status_alias_holes_fail(self):
        self.assertEqual(
            slip_builder.canonical_product_category(
                {"category": "singles_basket", "singles_index": "1"},
                "Singles Basket (separate codes) 01"),
            "singles_basket_01")
        self.assertEqual(
            slip_builder.canonical_product_category(
                {"category": "singles_basket_02"},
                "Singles Basket (separate codes) 01"),
            "singles_basket_02")
        self.assertEqual(
            run_checklist.slip_product_category(
                "singles_basket_01", {"category": "singles_basket"}),
            "singles_basket_01")
        self.assertEqual(
            run_checklist.slip_product_category(
                "Singles Basket (separate codes) 01",
                {"category": "Singles Basket (separate codes) 01"}),
            "singles_basket_01")

        board, single, basket, _aliases = self._singles_board()
        second = copy.deepcopy(basket)
        second.update(category="singles_basket", singles_index=2,
                      display_name="Singles Basket (separate codes) 02")
        for entry in (basket, second):
            for field in ("alias_of", "canonical_category",
                          "alias_categories", "alias_disclosure",
                          "code_claim", "shared_identical_leg_set"):
                entry.pop(field, None)
        board["booking"]["slips"][
            "Singles Basket (separate codes) 02"] = second
        board["codes"] = {"codes": {}, "slips": [
            {"category": "singles_basket_01", "code": "TVH4BV",
             "status": "booked", "code_claim": True},
            {"category": "singles_basket_02", "code": "TVH4BV",
             "status": "verified", "code_claim": True}], "drops": []}
        result = self.assess(board)
        text = "\n".join(result["failures"])
        self.assertIn("duplicate code TVH4BV spans singles_basket_01 "
                      "and singles_basket_02", text)
        self.assertIn("codes slips list", text)

        board, _single, _basket, _aliases = self._singles_board()
        board["codes"] = {
            "codes": {"Single Pick": "TVH4BV",
                      "Bold 10": {"code": "TVH4BV", "status": "alias",
                                  "code_claim": False}},
            "slips": [], "drops": []}
        result = self.assess(board)
        self.assertTrue(any(
            "codes map alias bold_10 for code TVH4BV" in failure
            for failure in result["failures"]), result)

    def test_receipt_text_hash_dedupe_and_lucky_latest_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "delivery_receipts.json")
            receipts.declare_correction(
                path, correction_id="corr-1",
                prior_withheld_message_id=205, cancelled_codes=[])
            for channel in ("telegram", "whatsapp", "main"):
                receipts.record_receipt(
                    path, channel=channel, kind="correction",
                    correction_id="corr-1", message_id=channel + "-1",
                    supersedes_message_id=205 if channel == "telegram" else None,
                    text="Correction supersedes withheld message 205.",
                    sent_at="2026-12-24T18:13:00+01:00")
            receipts.declare_correction(
                path, correction_id="corr-2",
                prior_withheld_message_id=206, cancelled_codes=[])
            with self.assertRaises(receipts.ReceiptError) as caught:
                receipts.record_receipt(
                    path, channel="whatsapp", kind="feeling_lucky",
                    correction_id="corr-1", message_id="lucky-old",
                    text="private", sent_at="2026-12-24T18:20:00+01:00")
            self.assertIn("latest declared correction corr-2",
                          str(caught.exception))
            for channel in ("telegram", "whatsapp", "main"):
                receipts.record_receipt(
                    path, channel=channel, kind="correction",
                    correction_id="corr-2", message_id=channel + "-2",
                    supersedes_message_id=206 if channel == "telegram" else None,
                    text="Second correction supersedes message 206.",
                    sent_at="2026-12-24T19:04:00+01:00")
            canonical = receipts.load_delivery_receipts(path)
            legacy_doc = {
                "schema": receipts.SCHEMA, "correction_id": "corr-2",
                "prior_withheld_message_id": 206,
                "cancelled_codes": [],
                "receipts": [dict(row, sequence=index, text=None)
                             for index, row in enumerate(
                                 canonical["receipts"][3:], 1)]}
            with open(os.path.join(
                    folder, "delivery_receipts_correction2.json"),
                    "w", encoding="utf-8") as fh:
                json.dump(legacy_doc, fh)
            merged = receipts.load_delivery_receipts_set(folder)
            self.assertEqual(len(merged["receipts"]), 6)
            self.assertTrue(all(row.get("text")
                                for row in merged["receipts"]))

    def test_servy_heartbeat_command_refuses_delivered_assertion(self):
        with tempfile.TemporaryDirectory() as folder:
            state = os.path.join(folder, "servy-state")
            code = servy.main([
                "heartbeat", "--state-dir", state,
                "--run-date", "2026-12-24", "--verdict", "delivered"])
            self.assertEqual(code, 2)
            self.assertFalse(os.path.exists(
                os.path.join(state, "heartbeat.json")))

    def test_dirty_executing_tree_suite_binding_fails(self):
        board = good_board()
        board["executing_dirty_diff_sha256"] = "a" * 64
        result = self.assess(board)
        self.assertTrue(any("executing tree is dirty" in failure
                            for failure in result["failures"]), result)
        board["suite"]["dirty_diff_sha256"] = "a" * 64
        result = self.assess(board)
        self.assertTrue(result["passed"], result)

    def test_sole_wrong_claim_and_case_folded_code_fail(self):
        board = good_board()
        board["codes"] = {"codes": {}, "slips": [
            {"category": "bold_10", "display_name": "Bold 10",
             "code": "CODE00", "status": "booked",
             "code_claim": True}], "drops": []}
        result = self.assess(board)
        self.assertTrue(any(
            "codes slips list claim for code CODE00 is bold_10, "
            "not the canonical booking category three_odds" in failure
            for failure in result["failures"]), result)

        board, single, basket, _aliases = self._singles_board()
        board["codes"] = {
            "codes": {"Singles Basket (separate codes) 01": "TVH4BV"},
            "slips": [], "drops": []}
        result = self.assess(board)
        self.assertTrue(any(
            "codes map claim for code TVH4BV is singles_basket_01, "
            "not the canonical booking category single_pick" in failure
            for failure in result["failures"]), result)

        for entry in (single, basket):
            for field in ("alias_of", "canonical_category",
                          "alias_categories", "alias_disclosure",
                          "code_claim", "shared_identical_leg_set"):
                entry.pop(field, None)
        basket["code"] = "tvh4bv"
        board["codes"] = {"codes": {}, "slips": [], "drops": []}
        board["report_html"] += " tvh4bv"
        result = self.assess(board)
        self.assertTrue(any(
            "duplicate code TVH4BV spans single_pick and "
            "singles_basket_01" in failure
            for failure in result["failures"]), result)
        aliases = slip_builder.canonicalise_identical_code_claims(
            [("single_pick", single),
             ("Singles Basket (separate codes) 01", basket)],
            leg_key=slip_builder.booked_leg_key)
        self.assertEqual(aliases[0]["alias_category"],
                         "singles_basket_01")
        self.assertEqual(
            slip_builder.canonical_product_category(
                {"category": "single_pick"},
                "Singles Basket (separate codes) 01"),
            "single_pick")
        self.assertEqual(
            gate._product_category(
                "Singles Basket (separate codes) 01",
                {"category": "single_pick"}),
            "single_pick")

    def test_cross_booker_basket_presentation_reconciles(self):
        board, single, basket, _aliases = self._singles_board(
            basket_canonical=True)
        single.update(requested=1, booked=1, requested_count=2,
                      loadUrl="load")
        basket.update(requested=1, booked=1, requested_count=1,
                      loadUrl="load")
        display = {"single_pick": "Single Pick",
                   "singles_basket": "Singles Basket (separate codes)"}
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "codes.json"), "w",
                      encoding="utf-8") as fh:
                json.dump({"codes": {
                    "Single Pick": "TVH4BV",
                    "Singles Basket (separate codes) 01": "TVH4BV",
                    "Singles Basket (separate codes)": "TVH4BV"},
                    "slips": []}, fh)
            log = {"slips": {
                "single_pick": copy.deepcopy(single),
                "singles_basket_01": copy.deepcopy(basket)}}
            doc, _path, _had = book_main_slips.merge_codes_doc(
                log, ["single_pick"], display, {}, "singles_basket",
                [basket["booked_legs"][0]], "2026-12-24",
                folder, folder, [])
        self.assertNotIn(
            "Singles Basket (separate codes) 01", doc["codes"])
        self.assertEqual(
            doc["codes"]["Singles Basket (separate codes)"], "TVH4BV")
        board["codes"] = dict(doc, drops=[])
        result = self.assess(board)
        self.assertTrue(result["passed"], result)
        with self.assertRaises(ValueError):
            book_slips_api._validate_merged_codes(
                {"slips": {
                    "Singles Basket (separate codes) 01":
                        copy.deepcopy(basket)}},
                ["Singles Basket (separate codes) 01"], display,
                {"Singles Basket (separate codes)": "TVH4BV, ABC123",
                 "Singles Basket (separate codes) 01": "TVH4BV"})

    def _checklist_book_verify(self, codes_doc):
        _board, single, basket, _aliases = self._singles_board()
        with tempfile.TemporaryDirectory() as folder:
            date = "2026-12-24"
            slip_leg = {"eventId": "tvh-event", "home": "Home",
                        "away": "Away", "market": "Over/Under",
                        "specifier": "total=1.5", "outcome": "Over 1.5",
                        "odds": 1.8, "confidence": 80,
                        "combined_score": 70}
            slips_doc = {"slips": [
                {"name": "Single Pick", "category": "single_pick",
                 "legs": [slip_leg], "combined_odds": 1.8},
                {"name": "Singles Basket (separate codes)",
                 "category": "singles_basket", "legs": [slip_leg],
                 "combined_odds": 1.8}]}
            booked = dict(single["booked_legs"][0],
                          bound_market_id="18")
            booking_doc = {"date": date, "slips": {
                "single_pick": dict(
                    single, booked=1, requested=1, ticket_legs=1,
                    booked_legs=[booked], unmatched=[], error=None),
                "Singles Basket (separate codes) 01": dict(
                    basket, booked=1, requested=1, ticket_legs=1,
                    booked_legs=[booked], unmatched=[], error=None)}}
            for name, doc in (("slips.json", slips_doc),
                              ("codes.json", codes_doc),
                              ("booking_%s.json" % date, booking_doc),
                              ("verdicts.json", {"verdicts": []})):
                with open(os.path.join(folder, name), "w",
                          encoding="utf-8") as fh:
                    json.dump(doc, fh)
            argv = ["run_checklist.py", folder, "--booking",
                    "booking_%s.json" % date]
            with mock.patch.object(sys, "argv", argv):
                run_checklist.main()
            with open(os.path.join(folder, "checklist.json"),
                      encoding="utf-8") as fh:
                checklist = json.load(fh)
            return {row["id"]: row for row in checklist["items"]}[
                "book-verify"]

    def test_checklist_map_alias_dict_and_stale_claims(self):
        _board, _single, basket, _aliases = self._singles_board()
        alias_entry = {
            "category": "singles_basket_01",
            "display_name": "Singles Basket (separate codes) 01",
            "code": "TVH4BV", "status": "alias",
            "alias_of": "single_pick",
            "canonical_category": "single_pick", "code_claim": False,
            "alias_disclosure": basket["alias_disclosure"]}
        canonical_entry = {
            "category": "single_pick", "display_name": "Single Pick",
            "code": "TVH4BV", "status": "booked", "code_claim": True,
            "alias_categories": ["singles_basket_01"]}
        item = self._checklist_book_verify({
            "codes": {"Single Pick": "TVH4BV",
                      "Bold 10": {"code": "TVH4BV", "status": "alias",
                                  "code_claim": False}},
            "slips": [canonical_entry, alias_entry]})
        self.assertEqual(item["status"], "FAIL", item)
        self.assertIn("codes map alias bold_10", item["evidence"])
        item = self._checklist_book_verify({
            "codes": {"Single Pick": "TVH4BV",
                      "Singles Basket (separate codes)": "TVH4BV"},
            "slips": [canonical_entry, alias_entry]})
        self.assertEqual(item["status"], "FAIL", item)
        self.assertIn("codes map claim singles_basket", item["evidence"])
        item = self._checklist_book_verify({
            "codes": {"Single Pick": "TVH4BV",
                      "Singles Basket (separate codes) 01": "TVH4BV"},
            "slips": [canonical_entry, alias_entry]})
        self.assertEqual(item["status"], "FAIL", item)
        self.assertIn("codes map claim singles_basket_01",
                      item["evidence"])

    def test_receipt_text_hash_conflicts_and_servy_contradiction(self):
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "delivery_receipts.json")
            doc = {
                "schema": receipts.SCHEMA, "correction_id": "corr-1",
                "prior_withheld_message_id": 205,
                "cancelled_codes": [],
                "receipts": [{
                    "sequence": 1, "channel": "telegram",
                    "kind": "correction", "correction_id": "corr-1",
                    "message_id": "206", "status": "sent",
                    "supersedes_message_id": 205, "text": "text B",
                    "text_sha256": hashlib.sha256(
                        b"text A").hexdigest(),
                    "sent_at": "2026-12-24T18:13:00+01:00"}]}
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            with self.assertRaises(receipts.ReceiptError):
                receipts.load_delivery_receipts(path)
            doc["receipts"][0]["text"] = None
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            legacy = copy.deepcopy(doc)
            legacy["receipts"][0]["text"] = "text B"
            legacy["receipts"][0]["text_sha256"] = None
            with open(os.path.join(
                    folder, "delivery_receipts_correction2.json"),
                    "w", encoding="utf-8") as fh:
                json.dump(legacy, fh)
            with self.assertRaises(receipts.ReceiptError):
                receipts.load_delivery_receipts_set(folder)

            state = os.path.join(folder, "servy-state")
            qc = os.path.join(folder, "qc.json")
            with open(qc, "w", encoding="utf-8") as fh:
                json.dump({"status": "PASS", "passed": False,
                           "withheld": True, "exit_code": 1}, fh)
            code, record = servy.gate_before_booking(
                state, "2026-12-24", qc)
            self.assertEqual(code, servy.EXIT_WITHHELD, record)
            self.assertFalse(os.path.exists(
                os.path.join(state, "gate-receipt.json")))

    def test_booker_validator_numbered_key_outside_order(self):
        _board, _single, basket, _aliases = self._singles_board(
            basket_canonical=True)
        display = {"single_pick": "Single Pick",
                   "singles_basket": "Singles Basket (separate codes)"}
        merged = {
            "Singles Basket (separate codes)": "ABC123",
            "Singles Basket (separate codes) 01": "TVH4BV",
            "Singles Basket (separate codes) 02": "ABC123"}
        log = {"slips": {
            "Singles Basket (separate codes) 01":
                copy.deepcopy(basket)}}
        for module in (book_main_slips, book_slips_api):
            with self.assertRaises(ValueError) as caught:
                module._validate_merged_codes(
                    log, ["Singles Basket (separate codes) 01"],
                    display, dict(merged))
            self.assertIn("ABC123", str(caught.exception))
        # Explicit numbered category triggers API aggregate removal
        # in the merge path through the same canonical derivation.
        entry = dict(basket, category="singles_basket_01")
        self.assertTrue(
            slip_builder.canonical_product_category(
                entry, "Singles Basket (separate codes) 01")
            .startswith("singles_basket"))

    def test_checklist_duplicate_slips_entry_and_alias_joined_code(self):
        _board, _single, basket, _aliases = self._singles_board()
        alias_entry = {
            "category": "singles_basket_01",
            "display_name": "Singles Basket (separate codes) 01",
            "code": "TVH4BV", "status": "alias",
            "alias_of": "single_pick",
            "canonical_category": "single_pick", "code_claim": False,
            "alias_disclosure": basket["alias_disclosure"]}
        canonical_entry = {
            "category": "single_pick", "display_name": "Single Pick",
            "code": "TVH4BV", "status": "booked", "code_claim": True,
            "alias_categories": ["singles_basket_01"]}
        second_claim = dict(alias_entry, status="booked",
                            code_claim=True)
        item = self._checklist_book_verify({
            "codes": {"Single Pick": "TVH4BV"},
            "slips": [canonical_entry, alias_entry, second_claim]})
        self.assertEqual(item["status"], "FAIL", item)
        self.assertIn("codes slips claim singles_basket_01",
                      item["evidence"])
        item = self._checklist_book_verify({
            "codes": {"Single Pick": "TVH4BV",
                      "Bold 10": {"code": "TVH4BV, ABC123",
                                  "status": "alias",
                                  "code_claim": False}},
            "slips": [canonical_entry, alias_entry]})
        self.assertEqual(item["status"], "FAIL", item)
        self.assertIn("codes map alias bold_10", item["evidence"])

    def test_servy_contradictory_qc_shapes_all_withhold(self):
        shapes = (
            {"status": "PASS", "verdict": "withheld"},
            {"status": "PASS", "result": "fail"},
            {"status": "PASS", "failures": ["one failure"]},
            {"status": "PASS", "passed": 0},
            {"status": "PASS", "passed": "false"},
            {"status": "PASS", "exit_code": "1"},
            {"status": "PASS", "exit_code": True},
            {"status": "PASS", "verdict": "pending"},
        )
        with tempfile.TemporaryDirectory() as folder:
            qc = os.path.join(folder, "qc.json")
            for index, shape in enumerate(shapes):
                state = os.path.join(folder, "state-%d" % index)
                with open(qc, "w", encoding="utf-8") as fh:
                    json.dump(shape, fh)
                code, record = servy.gate_before_booking(
                    state, "2026-12-24", qc)
                self.assertEqual(code, servy.EXIT_WITHHELD,
                                 (shape, record))
                self.assertFalse(os.path.exists(
                    os.path.join(state, "gate-receipt.json")), shape)

    def test_booked_category_wrong_code_fails_both_surfaces(self):
        board, _single, basket, _aliases = self._singles_board()
        canonical_entry = {
            "category": "single_pick", "display_name": "Single Pick",
            "code": "TVH4BV", "status": "booked", "code_claim": True,
            "alias_categories": ["singles_basket_01"]}
        alias_entry = {
            "category": "singles_basket_01",
            "display_name": "Singles Basket (separate codes) 01",
            "code": "TVH4BV", "status": "alias",
            "alias_of": "single_pick",
            "canonical_category": "single_pick", "code_claim": False,
            "alias_disclosure": basket["alias_disclosure"]}
        for codes_doc in (
                {"codes": {"Single Pick": "ABC123"},
                 "slips": [canonical_entry, alias_entry], "drops": []},
                {"codes": {"Single Pick": "TVH4BV, ABC123"},
                 "slips": [canonical_entry, alias_entry], "drops": []},
                {"codes": {"Single Pick": "TVH4BV"},
                 "slips": [canonical_entry, alias_entry,
                           dict(canonical_entry, code="ABC123")],
                 "drops": []}):
            board["codes"] = copy.deepcopy(codes_doc)
            result = self.assess(board)
            self.assertTrue(any(
                "not its booked code TVH4BV" in failure
                for failure in result["failures"]), result)
            item = self._checklist_book_verify(codes_doc)
            self.assertEqual(item["status"], "FAIL", item)
            self.assertIn("not its booked code TVH4BV",
                          item["evidence"])
        # Early pass code for an unbooked category stands.
        board["codes"] = {
            "codes": {"Single Pick": "TVH4BV",
                      "Strongest early": "EARLY1"},
            "slips": [canonical_entry, alias_entry], "drops": []}
        result = self.assess(board)
        self.assertTrue(result["passed"], result)
        item = self._checklist_book_verify(board["codes"])
        self.assertEqual(item["status"], "PASS", item)
        # Checklist splits a joined second slips claim.
        item = self._checklist_book_verify({
            "codes": {"Single Pick": "TVH4BV"},
            "slips": [canonical_entry, alias_entry,
                      dict(alias_entry, status="booked",
                           code_claim=True,
                           code="TVH4BV, ABC123")]})
        self.assertEqual(item["status"], "FAIL", item)
        self.assertIn("not its booked code TVH4BV", item["evidence"])

    def test_list_dictionary_code_shapes_both_surfaces(self):
        board, single, basket, _aliases = self._singles_board()
        canonical_entry = {
            "category": "single_pick", "display_name": "Single Pick",
            "code": "TVH4BV", "status": "booked", "code_claim": True,
            "alias_categories": ["singles_basket_01"]}
        alias_entry = {
            "category": "singles_basket_01",
            "display_name": "Singles Basket (separate codes) 01",
            "code": "TVH4BV", "status": "alias",
            "alias_of": "single_pick",
            "canonical_category": "single_pick", "code_claim": False,
            "alias_disclosure": basket["alias_disclosure"]}
        for bold_value in ([{"code": "TVH4BV"}], ["TVH4BV"]):
            codes_doc = {
                "codes": {"Single Pick": "TVH4BV",
                          "Bold 10": bold_value},
                "slips": [canonical_entry, alias_entry], "drops": []}
            board["codes"] = copy.deepcopy(codes_doc)
            result = self.assess(board)
            self.assertFalse(result["passed"], result)
            item = self._checklist_book_verify(codes_doc)
            self.assertEqual(item["status"], "FAIL", item)
        codes_doc = {
            "codes": {"Single Pick": ["TVH4BV"]},
            "slips": [canonical_entry, alias_entry], "drops": []}
        board["codes"] = copy.deepcopy(codes_doc)
        result = self.assess(board)
        self.assertTrue(result["passed"], result)
        item = self._checklist_book_verify(codes_doc)
        self.assertEqual(item["status"], "PASS", item)
        # Slips alias contradictory claim flag fails acceptance.
        board["codes"] = {
            "codes": {"Single Pick": "TVH4BV"},
            "slips": [canonical_entry,
                      dict(alias_entry, code_claim=True)], "drops": []}
        result = self.assess(board)
        self.assertTrue(any(
            "codes slips alias singles_basket_01 carries code_claim true"
            in failure for failure in result["failures"]), result)
        # Booker alias dictionary must name canonical category.
        display = {"single_pick": "Single Pick",
                   "singles_basket": "Singles Basket (separate codes)"}
        log = {"slips": {
            "single_pick": copy.deepcopy(single),
            "Singles Basket (separate codes) 01":
                copy.deepcopy(basket)}}
        for module in (book_main_slips, book_slips_api):
            with self.assertRaises(ValueError):
                module._validate_merged_codes(
                    copy.deepcopy(log),
                    ["single_pick",
                     "Singles Basket (separate codes) 01"],
                    display,
                    {"Single Pick": "TVH4BV",
                     "Singles Basket (separate codes) 01": {
                         "code": "TVH4BV", "status": "alias",
                         "code_claim": False,
                         "alias_of": "bold_10",
                         "alias_disclosure":
                             basket["alias_disclosure"]}})

    def test_booker_list_alias_shapes_and_checklist_second_alias(self):
        _board, single, basket, _aliases = self._singles_board()
        display = {"single_pick": "Single Pick",
                   "singles_basket": "Singles Basket (separate codes)"}
        log = {"slips": {
            "single_pick": copy.deepcopy(single),
            "Singles Basket (separate codes) 01":
                copy.deepcopy(basket)}}
        order = ["single_pick", "Singles Basket (separate codes) 01"]
        for module in (book_main_slips, book_slips_api):
            merged = {"Single Pick": "TVH4BV",
                      "Singles Basket (separate codes) 01": ["TVH4BV"]}
            module._validate_merged_codes(
                copy.deepcopy(log), order, display, merged)
            self.assertNotIn(
                "Singles Basket (separate codes) 01", merged)
            for alias_value in (
                    [{"code": "TVH4BV", "status": "alias",
                      "code_claim": False, "alias_of": "bold_10",
                      "alias_disclosure": basket["alias_disclosure"]}],
                    [{"code": "TVH4BV", "status": "alias",
                      "code_claim": False,
                      "alias_disclosure": basket["alias_disclosure"]}],
                    {"code": "TVH4BV", "status": "booked",
                     "code_claim": True}):
                with self.assertRaises(ValueError):
                    module._validate_merged_codes(
                        copy.deepcopy(log), order, display,
                        {"Single Pick": "TVH4BV",
                         "Singles Basket (separate codes) 01":
                             copy.deepcopy(alias_value)})
        canonical_entry = {
            "category": "single_pick", "display_name": "Single Pick",
            "code": "TVH4BV", "status": "booked", "code_claim": True,
            "alias_categories": ["singles_basket_01"]}
        alias_entry = {
            "category": "singles_basket_01",
            "display_name": "Singles Basket (separate codes) 01",
            "code": "TVH4BV", "status": "alias",
            "alias_of": "single_pick",
            "canonical_category": "single_pick", "code_claim": False,
            "alias_disclosure": basket["alias_disclosure"]}
        for second in (dict(alias_entry, alias_of="bold_10",
                            canonical_category="bold_10"),
                       dict(alias_entry, alias_disclosure="")):
            item = self._checklist_book_verify({
                "codes": {"Single Pick": "TVH4BV"},
                "slips": [canonical_entry, alias_entry, second]})
            self.assertEqual(item["status"], "FAIL", item)
            self.assertIn("does not match a proven booking alias",
                          item["evidence"])

    def test_contradictory_canonical_field_and_alias_key_variants(self):
        board, single, basket, _aliases = self._singles_board()
        canonical_entry = {
            "category": "single_pick", "display_name": "Single Pick",
            "code": "TVH4BV", "status": "booked", "code_claim": True,
            "alias_categories": ["singles_basket_01"]}
        alias_entry = {
            "category": "singles_basket_01",
            "display_name": "Singles Basket (separate codes) 01",
            "code": "TVH4BV", "status": "alias",
            "alias_of": "single_pick",
            "canonical_category": "bold_10", "code_claim": False,
            "alias_disclosure": basket["alias_disclosure"]}
        good_alias = dict(alias_entry, canonical_category="single_pick")
        for codes_doc in (
                {"codes": {"Single Pick": "TVH4BV"},
                 "slips": [canonical_entry, alias_entry], "drops": []},
                {"codes": {"Single Pick": "TVH4BV"},
                 "slips": [canonical_entry, good_alias, alias_entry],
                 "drops": []},
                {"codes": {"Single Pick": "TVH4BV",
                           "Singles Basket (separate codes) 01":
                               dict(alias_entry)},
                 "slips": [canonical_entry, good_alias], "drops": []},
                {"codes": {"Single Pick": "TVH4BV",
                           "Singles Basket (separate codes) 01":
                               [dict(alias_entry)]},
                 "slips": [canonical_entry, good_alias], "drops": []}):
            board["codes"] = copy.deepcopy(codes_doc)
            result = self.assess(board)
            self.assertFalse(result["passed"], result)
            item = self._checklist_book_verify(codes_doc)
            self.assertEqual(item["status"], "FAIL", item)
        display = {"single_pick": "Single Pick",
                   "singles_basket": "Singles Basket (separate codes)"}
        log = {"slips": {
            "single_pick": copy.deepcopy(single),
            "Singles Basket (separate codes) 01":
                copy.deepcopy(basket)}}
        order = ["single_pick", "Singles Basket (separate codes) 01"]
        for module in (book_main_slips, book_slips_api):
            for alias_value in (dict(alias_entry), [dict(alias_entry)]):
                with self.assertRaises(ValueError):
                    module._validate_merged_codes(
                        copy.deepcopy(log), order, display,
                        {"Single Pick": "TVH4BV",
                         "Singles Basket (separate codes) 01":
                             copy.deepcopy(alias_value)})
            retained = (
                ("singles_basket_01", ["TVH4BV"]),
                ("singles_basket_01", "TVH4BV"),
                ("singles_basket_1", "TVH4BV"),
                ("Singles Basket 01", ["TVH4BV"]),
                ("singles basket (separate codes) 01", "TVH4BV"),
                ("SINGLES_BASKET_01", ["TVH4BV"]),
                ("Singles Basket (separate codes) 01",
                 ["TVH4BV", "TVH4BV"]),
                ("Singles Basket (separate codes) 01",
                 "TVH4BV, TVH4BV"),
                ("Singles Basket (separate codes) 01", [["TVH4BV"]]),
                ("Singles Basket (separate codes) 01",
                 [{"code": "TVH4BV"}]),
                ("Singles Basket (separate codes) 01",
                 {"code": "TVH4BV"}),
            )
            for key, value in retained:
                merged = {"Single Pick": "TVH4BV", key: copy.deepcopy(value)}
                module._validate_merged_codes(
                    copy.deepcopy(log), order, display, merged)
                self.assertNotIn(key, merged, (module, key, value))

    def test_nested_alias_and_malformed_code_claim_bookers(self):
        _board, single, basket, _aliases = self._singles_board()
        display = {"single_pick": "Single Pick",
                   "singles_basket": "Singles Basket (separate codes)"}
        log = {"slips": {
            "single_pick": copy.deepcopy(single),
            "Singles Basket (separate codes) 01":
                copy.deepcopy(basket)}}
        order = ["single_pick", "Singles Basket (separate codes) 01"]
        alias_entry = {
            "category": "singles_basket_01", "code": "TVH4BV",
            "status": "alias", "alias_of": "single_pick",
            "canonical_category": "bold_10", "code_claim": False,
            "alias_disclosure": basket["alias_disclosure"]}
        key = "Singles Basket (separate codes) 01"
        for module in (book_main_slips, book_slips_api):
            with self.assertRaises(ValueError):
                module._validate_merged_codes(
                    copy.deepcopy(log), order, display,
                    {"Single Pick": "TVH4BV",
                     key: [[copy.deepcopy(alias_entry)]]})
            for bad in (None, 0, "false", ""):
                for value in ({"code": "TVH4BV", "code_claim": bad},
                              [{"code": "TVH4BV", "code_claim": bad}],
                              [[{"code": "TVH4BV",
                                  "code_claim": bad}]]):
                    merged = {"Single Pick": "TVH4BV",
                              key: copy.deepcopy(value)}
                    module._validate_merged_codes(
                        copy.deepcopy(log), order, display, merged)
                    self.assertNotIn(key, merged, (module, bad, value))
            for bad_field in (["bold_10"], {"name": "bold_10"}):
                entry = dict(alias_entry, canonical_category=bad_field)
                with self.assertRaises(ValueError):
                    module._validate_merged_codes(
                        copy.deepcopy(log), order, display,
                        {"Single Pick": "TVH4BV", key: entry})
            for good_field in ("Single Pick", "SINGLE_PICK",
                               " single_pick "):
                entry = dict(alias_entry, canonical_category=good_field)
                merged = {"Single Pick": "TVH4BV", key: entry}
                module._validate_merged_codes(
                    copy.deepcopy(log), order, display, merged)
            punct_key = key + "."
            merged = {"Single Pick": "TVH4BV", punct_key: "TVH4BV"}
            module._validate_merged_codes(
                copy.deepcopy(log), order, display, merged)
            self.assertNotIn(punct_key, merged)

    def test_strict_alias_fields_and_nested_correct_alias(self):
        board, single, basket, _aliases = self._singles_board()
        key = "Singles Basket (separate codes) 01"
        good = {
            "category": "singles_basket_01", "display_name": key,
            "code": "TVH4BV", "status": "alias",
            "alias_of": "single_pick",
            "canonical_category": "single_pick", "code_claim": False,
            "alias_disclosure": basket["alias_disclosure"]}
        canonical_entry = {
            "category": "single_pick", "display_name": "Single Pick",
            "code": "TVH4BV", "status": "booked", "code_claim": True,
            "alias_categories": ["singles_basket_01"]}
        nested = {"codes": {"Single Pick": "TVH4BV",
                            key: [[copy.deepcopy(good)]]},
                  "slips": [canonical_entry, copy.deepcopy(good)],
                  "drops": []}
        board["codes"] = copy.deepcopy(nested)
        self.assertTrue(self.assess(board)["passed"], self.assess(board))
        self.assertEqual(
            self._checklist_book_verify(nested)["status"], "PASS")
        display = {"single_pick": "Single Pick",
                   "singles_basket": "Singles Basket (separate codes)"}
        log = {"slips": {"single_pick": copy.deepcopy(single),
                         key: copy.deepcopy(basket)}}
        order = ["single_pick", key]
        bad_variants = []
        for bad in ("false", None, 0, ""):
            bad_variants.append(dict(good, code_claim=bad))
        for bad_status in ("booked", ["alias"], {"s": "alias"}, 1):
            bad_variants.append(dict(good, status=bad_status))
        for bad_disclosure in ([basket["alias_disclosure"]],
                               {"text": basket["alias_disclosure"]}):
            bad_variants.append(
                dict(good, alias_disclosure=bad_disclosure))
        for bad in bad_variants:
            for codes_doc in (
                    {"codes": {"Single Pick": "TVH4BV", key: bad},
                     "slips": [canonical_entry, copy.deepcopy(good)],
                     "drops": []},
                    {"codes": {"Single Pick": "TVH4BV",
                               key: [[copy.deepcopy(bad)]]},
                     "slips": [canonical_entry, copy.deepcopy(good)],
                     "drops": []},
                    {"codes": {"Single Pick": "TVH4BV"},
                     "slips": [canonical_entry, copy.deepcopy(bad)],
                     "drops": []}):
                board["codes"] = copy.deepcopy(codes_doc)
                self.assertFalse(
                    self.assess(board)["passed"], (bad, codes_doc))
                self.assertEqual(
                    self._checklist_book_verify(codes_doc)["status"],
                    "FAIL", (bad, codes_doc))
            for module in (book_main_slips, book_slips_api):
                with self.assertRaises(ValueError):
                    module._validate_merged_codes(
                        copy.deepcopy(log), order, display,
                        {"Single Pick": "TVH4BV",
                         key: [[copy.deepcopy(bad)]]})

    def test_mixed_plain_leaf_beside_alias_dictionary(self):
        board, single, basket, _aliases = self._singles_board()
        key = "Singles Basket (separate codes) 01"
        good = {
            "category": "singles_basket_01", "display_name": key,
            "code": "TVH4BV", "status": "alias",
            "alias_of": "single_pick",
            "canonical_category": "single_pick", "code_claim": False,
            "alias_disclosure": basket["alias_disclosure"]}
        canonical_entry = {
            "category": "single_pick", "display_name": "Single Pick",
            "code": "TVH4BV", "status": "booked", "code_claim": True,
            "alias_categories": ["singles_basket_01"]}
        display = {"single_pick": "Single Pick",
                   "singles_basket": "Singles Basket (separate codes)"}
        log = {"slips": {"single_pick": copy.deepcopy(single),
                         key: copy.deepcopy(basket)}}
        order = ["single_pick", key]
        mixed_values = (
            [copy.deepcopy(good), "TVH4BV"],
            [copy.deepcopy(good), {"code": "TVH4BV"}],
            [copy.deepcopy(good), ["TVH4BV"]],
            [copy.deepcopy(good), "tvh4bv"],
            ["TVH4BV", copy.deepcopy(good)],
            [[copy.deepcopy(good)], "TVH4BV"],
        )
        for value in mixed_values:
            codes_doc = {
                "codes": {"Single Pick": "TVH4BV",
                          key: copy.deepcopy(value)},
                "slips": [canonical_entry, copy.deepcopy(good)],
                "drops": []}
            board["codes"] = copy.deepcopy(codes_doc)
            self.assertFalse(self.assess(board)["passed"], value)
            self.assertEqual(
                self._checklist_book_verify(codes_doc)["status"],
                "FAIL", value)
            for module in (book_main_slips, book_slips_api):
                with self.assertRaises(ValueError):
                    module._validate_merged_codes(
                        copy.deepcopy(log), order, display,
                        {"Single Pick": "TVH4BV",
                         key: copy.deepcopy(value)})

    def test_servy_refresh_rebinds_changed_qc_and_writes_delivered_heartbeat(self):
        with tempfile.TemporaryDirectory() as folder:
            state = os.path.join(folder, "servy-state")
            qc = os.path.join(folder, "suite_result.json")
            with open(qc, "w", encoding="utf-8") as fh:
                json.dump({"status": "PASS", "repo_head": "a" * 40}, fh)
            code, first = servy.gate_before_booking(
                state, "2026-12-24", qc)
            self.assertEqual(code, 0, first)
            with open(qc, "w", encoding="utf-8") as fh:
                json.dump({"status": "PASS", "repo_head": "b" * 40}, fh)
            code, refused = servy.require_gate_receipt(state, "2026-12-24")
            self.assertEqual(code, servy.EXIT_WITHHELD, refused)
            code, refused_delivery = servy.refresh_gate_and_heartbeat(
                state, "2026-12-24", qc, verdict="delivered",
                stage="delivery")
            self.assertEqual(code, servy.EXIT_WITHHELD,
                             refused_delivery)
            with open(os.path.join(state, "heartbeat.json"),
                      encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["verdict"], "missing")
            code, refreshed = servy.refresh_gate_and_heartbeat(
                state, "2026-12-24", qc, verdict="delivered",
                stage="delivery", ledger_receipt_hash="board-hash",
                board_hash="board-hash")
            self.assertEqual(code, 0, refreshed)
            self.assertNotEqual(first["qc_sha256"], refreshed["qc_sha256"])
            code, required = servy.require_gate_receipt(state, "2026-12-24")
            self.assertEqual(code, 0, required)
            with open(os.path.join(state, "heartbeat.json"),
                      encoding="utf-8") as fh:
                heartbeat = json.load(fh)
            self.assertEqual(heartbeat["verdict"], "delivered")
            self.assertEqual(heartbeat["stage"], "delivery")
            self.assertEqual(heartbeat["gate_qc_sha256"],
                             refreshed["qc_sha256"])

    def test_servy_refresh_failed_qc_never_writes_delivered(self):
        with tempfile.TemporaryDirectory() as folder:
            state = os.path.join(folder, "servy-state")
            qc = os.path.join(folder, "release_gate.json")
            with open(qc, "w", encoding="utf-8") as fh:
                json.dump({"passed": False, "withheld": True}, fh)
            code, record = servy.refresh_gate_and_heartbeat(
                state, "2026-12-24", qc, verdict="delivered",
                stage="delivery")
            self.assertEqual(code, servy.EXIT_WITHHELD, record)
            with open(os.path.join(state, "heartbeat.json"),
                      encoding="utf-8") as fh:
                heartbeat = json.load(fh)
            self.assertEqual(heartbeat["verdict"], "withheld")
            self.assertFalse(os.path.exists(
                os.path.join(state, "gate-receipt.json")))
            with open(qc, "w", encoding="utf-8") as fh:
                json.dump({"passed": True, "withheld": False}, fh)
            code, _record = servy.refresh_gate_and_heartbeat(
                state, "2026-12-24", qc, verdict="missing",
                stage="gate-refresh")
            self.assertEqual(code, 0)
            self.assertTrue(os.path.exists(
                os.path.join(state, "gate-receipt.json")))
            with open(qc, "w", encoding="utf-8") as fh:
                json.dump({"passed": False, "withheld": True}, fh)
            code, _record = servy.refresh_gate_and_heartbeat(
                state, "2026-12-24", qc, verdict="delivered",
                stage="delivery")
            self.assertEqual(code, servy.EXIT_WITHHELD)
            self.assertFalse(os.path.exists(
                os.path.join(state, "gate-receipt.json")))
            code, _record = servy.require_gate_receipt(
                state, "2026-12-24")
            self.assertEqual(code, servy.EXIT_WITHHELD)


if __name__ == "__main__":
    unittest.main()
