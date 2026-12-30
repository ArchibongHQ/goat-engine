"""Lane 201 regression tests, 25 December 2026 book9 closeout.

Three failure classes from the withheld board, replayed with the
named shapes and values:

1. Arbiter final odds refresh repriced edge fields after gate
   labels were stamped, so five finals shipped unlabelled edge
   violations and validator R27 failed. Labelled violations are
   penalty ranked warnings under Peter standing treatment. The
   refresh must restamp the four edge labels from current values,
   add what now violates, remove what no longer violates, and
   preserve Arbiter and audit labels. No selection changes.
2. Halves 10 (3 of 6), Singles Basket (4 of 10) and Lottery
   ticket (5 of 21) carried the below former clean floor label
   bound to the base reader name while the slip face carried a
   suffix, so validator R31 parity failed. Every row shape must
   carry exactly one exact label bound to the shipped reader
   name, with counts recomputed from the final legs.
3. The all-fixtures rebuild rendered all 59 fixtures, yet verify
   check 1 failed: six retained kicked off No bet rows printed
   the reason in full words, as the reader wording pass writes
   it, while the verifier demanded the raw code string. The
   verifier must accept the printed plain form bound in the
   No bet label, for every code, and the checklist rebuild note
   must state the manifest count after the rebuild.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))

import arbiter_slips
import board_gate
import leg_parity
import merge_early
import oracle_views
import refresh_selection_odds
import run_checklist
import slip_builder
import slip_contract
import verify_fixtures_file


def _verdict(value_edge, raw_edge, ev_value, labels, **kw):
    row = {
        "eventId": "sr:match:201", "verdict": "SELECTION",
        "home": "Home", "away": "Away",
        "market": "Double Chance", "outcome": "Draw or Away",
        "odds": 1.61, "confidence": 60.0,
        "value_edge": value_edge, "raw_edge": raw_edge,
        "claimed_raw_edge_pts": raw_edge, "ev_value": ev_value,
        "gate_labels": list(labels),
        "combined_score": 50.0, "ranking_penalty_pts": 25.0,
        "combined_score_labelled": 25.0,
    }
    row.update(kw)
    return row


class EdgeLabelRestamp(unittest.TestCase):
    def test_five_named_finals_gain_exact_edge_labels(self):
        cases = [
            # USM Annaba v MSP Batna, edge minus 3.5858.
            (_verdict(-3.5858, -3.5858, -13.865,
                      ["verifier_labelled",
                       "audit_weakly_supported"]),
             {"negative_value_edge", "raw_edge_nonpositive",
              "negative_ev"}),
            # USM Blida v El Bayadh, edge minus 0.8371.
            (_verdict(-0.8371, -0.8371, -9.0,
                      ["arbiter_chosen_leg_regate", "negative_ev",
                       "story_unaligned"]),
             {"negative_value_edge", "raw_edge_nonpositive",
              "negative_ev"}),
            # Al Ittifaq BHR v Aali, raw edge 12.19.
            (_verdict(12.2, 12.19, 17.7,
                      ["audit_weakly_supported"],
                      market="Handicap", outcome="Home (0)"),
             {"raw_edge_quarantine"}),
            # Kawkab v FUS Rabat, raw edge 10.96.
            (_verdict(11.0, 10.96, 6.1, ["audit_unverifiable"],
                      market="Draw Or Any Clean Sheet",
                      outcome="Yes"),
             {"raw_edge_quarantine"}),
            # Baish v Al Safa, value edge minus 5.7, raw minus 0.65.
            (_verdict(-5.7, -0.65, -14.7,
                      ["arbiter_chosen_leg_regate",
                       "story_against_without_reason", "data_thin",
                       "negative_ev", "story_unaligned",
                       "audit_unverifiable"],
                      market="Away Team Win To Nil", outcome="No"),
             {"negative_value_edge", "raw_edge_nonpositive",
              "negative_ev"}),
        ]
        for row, expected in cases:
            before = list(row["gate_labels"])
            board_gate.restamp_edge_gate_labels([row])
            labels = row["gate_labels"]
            self.assertTrue(expected.issubset(set(labels)),
                            (row["market"], labels))
            for kept in before:
                self.assertIn(kept, labels)
            self.assertEqual(len(labels), len(set(labels)), labels)
            # No selection change: market, outcome, odds stand.
            self.assertEqual(row["verdict"], "SELECTION")

    def test_stale_edge_labels_removed_when_values_recover(self):
        row = _verdict(2.0, 2.0, 5.0,
                       ["negative_value_edge",
                        "raw_edge_nonpositive", "negative_ev",
                        "raw_edge_quarantine", "audit_unverifiable",
                        "arbiter_chosen_leg_regate"])
        board_gate.restamp_edge_gate_labels([row])
        for stale in ("negative_value_edge", "raw_edge_nonpositive",
                      "negative_ev", "raw_edge_quarantine"):
            self.assertNotIn(stale, row["gate_labels"])
        self.assertIn("audit_unverifiable", row["gate_labels"])
        self.assertIn("arbiter_chosen_leg_regate",
                      row["gate_labels"])

    def test_arbiter_final_double_chance_refresh_restamps(self):
        # Annaba shape: built at 1.87 with positive edge, the
        # exact refresh reprices Draw or Away at 1.61 and the
        # edge crosses below zero. The final stands, labelled.
        row = _verdict(
            4.4, 4.4, 0.0,
            ["verifier_labelled", "audit_weakly_supported"],
            arbiter_final=True, odds=1.87, confidence=54.4,
            c_hat=54.4, raw_prob=54.4, implied_prob=50.0,
            market_family="double_chance", specifier="",
            bookAs={"market_id": "10", "specifier": "",
                    "selection_desc": "Draw or Away",
                    "market_name": "Double Chance"})
        payload = {"bizCode": 10000, "data": {"markets": [{
            "id": "10", "name": "Double Chance", "specifier": "",
            "outcomes": [
                {"desc": "Home or Draw", "odds": "1.35"},
                {"desc": "Home or Away", "odds": "1.28"},
                {"desc": "Draw or Away", "odds": "1.61"}]}]}}
        outcome = refresh_selection_odds._apply_payload_mode(
            row, payload, "2026-12-25T12:00:00+01:00",
            "book_fresh", lambda: "2026-12-25T12:00:00+01:00",
            arbiter_final=True)
        self.assertEqual(outcome, "ok")
        self.assertEqual(row["market"], "Double Chance")
        self.assertEqual(row["outcome"], "Draw or Away")
        self.assertLess(row["value_edge"], 0)
        for label in ("negative_value_edge",
                      "raw_edge_nonpositive", "negative_ev",
                      "verifier_labelled",
                      "audit_weakly_supported"):
            self.assertIn(label, row["gate_labels"])

    def test_ordinary_refresh_restamps_and_dc_sweep_restamps(self):
        row = _verdict(
            5.0, 4.0, 5.0, ["audit_unverifiable"],
            market="Over/Under", outcome="Over 1.5", odds=1.80,
            confidence=50.0, c_hat=50.0, raw_prob=50.0,
            implied_prob=55.0, market_family="totals",
            specifier="total=1.5", market_id="18",
            bookAs={"market_id": 18, "specifier": "total=1.5",
                    "selection_desc": "Over",
                    "market_name": "Over/Under"})
        payload = {"bizCode": 10000, "data": {"markets": [{
            "id": "18", "name": "Over/Under",
            "specifier": "total=1.5",
            "outcomes": [{"desc": "Over", "odds": "1.50"},
                         {"desc": "Under", "odds": "1.85"}]}]}}
        outcome = refresh_selection_odds._apply_payload(
            row, payload, "2026-12-25T12:00:00+01:00",
            "book_fresh", lambda: "2026-12-25T12:00:00+01:00")
        self.assertEqual(outcome, "ok")
        for label in ("negative_value_edge",
                      "raw_edge_nonpositive", "negative_ev",
                      "audit_unverifiable"):
            self.assertIn(label, row["gate_labels"])
        # The final pricing sweep reprices every selection again;
        # it must restamp all four edge labels, not negative
        # expected value alone.
        swept = _verdict(-5.7, -0.65, -14.7,
                         ["arbiter_chosen_leg_regate"],
                         market="Away Team Win To Nil",
                         outcome="No", odds=1.09, confidence=80.0,
                         c_hat=80.0, raw_prob=80.0,
                         implied_prob=85.7)
        refresh_selection_odds._repair_dc_selections([swept])
        self.assertIn("negative_value_edge", swept["gate_labels"])
        self.assertIn("raw_edge_nonpositive", swept["gate_labels"])


def _legs(below, total):
    legs = []
    for i in range(total):
        legs.append({
            "eventId": "sr:match:%d" % (3000 + i),
            "home": "Home %d" % i, "away": "Away %d" % i,
            "market": "Over/Under", "outcome": "Over 1.5",
            "odds": 1.50, "confidence": 60.0,
            "lb_ev": -0.30 if i < below else -0.10,
            "below_clean_floor": i < below,
        })
    return legs


class BelowFloorLabelBinding(unittest.TestCase):
    def test_three_named_suffix_shapes_bind_shipped_name(self):
        cases = [
            ("halves_10", "Halves 10 (6 legs)", 3, 6),
            ("singles_basket", "Singles Basket (separate codes)",
             4, 10),
            ("lottery_ticket", "Lottery ticket (21 legs)", 5, 21),
        ]
        for category, name, below, total in cases:
            legs = _legs(below, total)
            label = leg_parity.lottery_label(
                category, legs, display_name=name)
            self.assertTrue(label.startswith(name + ": "), label)
            self.assertTrue(
                leg_parity.exact_floor_label_present(
                    [label], category, name, legs), label)

    def test_restamp_note_replaces_old_and_duplicate_labels(self):
        legs = _legs(3, 6)
        old = leg_parity.lottery_label("halves_10", legs)
        note = ("Strategy note; shipped short, never padded. "
                + old + "; " + old)
        fixed = leg_parity.restamp_below_floor_note(
            note, "halves_10", "Halves 10 (6 legs)", legs)
        self.assertEqual(
            fixed.count("below the former clean floor"), 1, fixed)
        self.assertIn("Strategy note", fixed)
        self.assertTrue(
            leg_parity.exact_floor_label_present(
                fixed, "halves_10", "Halves 10 (6 legs)", legs),
            fixed)
        # No below floor legs: a stale label is removed, not kept.
        clean = leg_parity.restamp_below_floor_note(
            note, "halves_10", "Halves 10 (6 legs)", _legs(0, 6))
        self.assertNotIn("below the former clean floor", clean)
        self.assertIn("Strategy note", clean)

    def test_slips_document_binds_shipped_name(self):
        legs = _legs(5, 21)
        built = {"lottery_ticket": {
            "legs": legs, "display_name": "Lottery ticket (21 legs)",
            "notes": [leg_parity.lottery_label(
                "lottery_ticket", legs)],
            "combined_odds": 100.0, "empty_reason": None,
            "pool_counts": {}, "qualified": 21,
            "shortfall": None, "honesty": {}, "joint_rates": {},
            "joint_honesty": {}, "overlap": {},
            "concentration": {}, "speculative": False,
            "slip_metrics": {}, "metrics_line": "",
            "label_class": "lottery", "exclusions": [],
            "step_up_only": False, "singles": [],
            "fixture_coverage": {}, "tier1_pool_proof": None,
        }}
        doc = slip_builder.slips_document(built)
        slip = doc["slips"][0]
        self.assertEqual(slip["name"], "Lottery ticket (21 legs)")
        self.assertTrue(
            leg_parity.exact_floor_label_present(
                slip["note"], "lottery_ticket", slip["name"],
                slip["legs"]), slip["note"])

    def test_expanded_singles_bind_numbered_name(self):
        legs = _legs(1, 2)
        slips = [{"category": "singles_basket",
                  "name": "Singles Basket (separate codes)",
                  "legs": legs, "notes": []}]
        expanded = slip_contract.expand_singles_basket(slips)
        first = expanded[0]
        self.assertEqual(
            first["name"], "Singles Basket (separate codes) 01")
        self.assertTrue(
            leg_parity.exact_floor_label_present(
                first["notes"], "singles_basket", first["name"],
                first["legs"]), first["notes"])

    def test_arbiter_and_oracle_shapes_count_unstamped_below(self):
        # Test-change-reason: lb_ev identity carry landed
        # 30 Dec 2026, so lower_bound_ev 0.0 now reads clean
        # in both shapes. A leg below the floor under the
        # other field name, unstamped, must still print the
        # label once in both shapes.
        leg = {"event_id": "sr:match:9", "market": "Over/Under",
               "outcome": "Over 1.5", "odds": 1.50,
               "lower_bound_ev": -0.30, "below_clean_floor": False}
        label = arbiter_slips._below_floor_label(
            "halves_10", [leg], "Halves 10")
        self.assertIsNotNone(label)
        self.assertTrue(
            leg_parity.exact_floor_label_present(
                [label], "halves_10", "Halves 10", [leg]), label)
        entry = oracle_views._entry(
            "oracle_top20", [dict(leg, eventId="sr:match:9")])
        self.assertTrue(
            leg_parity.exact_floor_label_present(
                entry["notes"], "oracle_top20", entry["name"],
                entry["legs"]), entry["notes"])

    def test_early_slip_doc_binds_display_name(self):
        legs = []
        for leg in _legs(1, 2):
            legs.append(dict(leg, combined_score=50.0,
                             raw_prob=60.0))
        doc = merge_early.slip_doc(
            "Overnight", "Overnight (2 legs)", legs)
        self.assertTrue(
            leg_parity.exact_floor_label_present(
                doc.get("notes") or [], "overnight",
                doc["display_name"], doc["legs"]), doc)


class AllFixturesPresence(unittest.TestCase):
    def _replay(self):
        verdicts, blocks = [], []
        for i in range(25):
            eid = "sr:match:%d" % (5000 + i)
            verdicts.append({
                "eventId": eid, "verdict": "SELECTION",
                "market": "Over/Under", "outcome": "Over 1.5"})
            blocks.append((eid, "<span class='badge pick'>"
                                "Selection</span> Over/Under"))
        # Thirty four retained excluded rows: six kicked off,
        # twenty eight inside the buffer, as on 25 December.
        for i in range(34):
            eid = "sr:match:%d" % (6000 + i)
            code = "kicked_off" if i < 6 else "buffer"
            plain = code.replace("_", " ")
            verdicts.append({
                "eventId": eid, "verdict": "NO_BET",
                "no_bet_reason_code": code})
            blocks.append((eid, "<span class='badge nobet'>"
                                "No bet</span> No bet (%s): "
                                "excluded by name" % plain))
        return verdicts, blocks

    def test_fifty_nine_verdicts_thirty_four_retained_pass(self):
        verdicts, blocks = self._replay()
        self.assertEqual(len(verdicts), 59)
        problems = verify_fixtures_file.verdict_mismatches(
            blocks, verdicts)
        self.assertEqual(problems, [])

    def test_plain_forms_for_every_code_and_binding(self):
        for code, plain in (
                ("no_markets", "no markets"),
                ("srl", "simulated reality league"),
                ("data_honesty_gate", "data honesty gate")):
            verdicts = [{"eventId": "sr:match:7",
                         "verdict": "NO_BET",
                         "no_bet_reason_code": code}]
            blocks = [("sr:match:7",
                       "No bet (%s): named reason" % plain)]
            self.assertEqual(
                verify_fixtures_file.verdict_mismatches(
                    blocks, verdicts), [], code)
        # Plain words elsewhere in the block do not count: the
        # code must print inside the No bet label itself.
        verdicts = [{"eventId": "sr:match:8", "verdict": "NO_BET",
                     "no_bet_reason_code": "kicked_off"}]
        blocks = [("sr:match:8",
                   "No bet: this fixture kicked off earlier")]
        problems = verify_fixtures_file.verdict_mismatches(
            blocks, verdicts)
        self.assertTrue(
            any("kicked_off" in p for p in problems), problems)

    def test_rebuild_note_states_manifest_count_after_rebuild(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = os.path.join(
                td, "all_fixtures_2026-12-25.manifest.json")
            with open(manifest, "w") as fh:
                json.dump({"fixtures": 58}, fh)
            builder = os.path.join(td, "fake_builder.py")
            with open(builder, "w") as fh:
                fh.write(
                    "import json, os, sys\n"
                    "run = sys.argv[sys.argv.index('--run-dir') + 1]\n"
                    "with open(os.path.join(run,\n"
                    "    'all_fixtures_2026-12-25.manifest.json'),\n"
                    "        'w') as f:\n"
                    "    json.dump({'fixtures': 59}, f)\n")
            rebuilt, note = run_checklist.rebuild_stale_all_fixtures(
                td, "2026-12-25", 59, builder_path=builder)
            self.assertTrue(rebuilt, note)
            self.assertIn("manifest counted 58", note)
            self.assertIn("manifest now counts 59", note)


if __name__ == "__main__":
    unittest.main()
