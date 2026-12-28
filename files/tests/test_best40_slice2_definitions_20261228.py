"""Best 40 slice 2 category definitions, Peter 28 Dec 2026.

Five new optional categories: Oracle only Best 40, GOAT only
Best 40, Oracle and GOAT Best 40, Oracle and GOAT Agreement 40,
Arbiter Best 40. Counts rebound 21 to 26 active, 13 core and
13 optional. Short or empty Best 40 rows print a named reason,
never withhold the board, and Oracle thin alone never blocks
through the core gate. Builder is slice 3: in this slice both
builders record Best 40 rows empty with the reason named and
never fill them from the wrong pool.
"""
import json
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import arbiter_slips  # noqa: E402
import board_presentation  # noqa: E402
import empty_majority_gate as gate  # noqa: E402
import slip_builder  # noqa: E402

BEST40 = {
    "oracle_best_40": "Oracle only Best 40",
    "goat_best_40": "GOAT only Best 40",
    "oracle_goat_best_40": "Oracle and GOAT Best 40",
    "agreement_best_40": "Oracle and GOAT Agreement 40",
    "arbiter_best_40": "Arbiter Best 40",
}
POOLS = {
    "oracle_best_40": "oracle",
    "goat_best_40": "goat",
    "oracle_goat_best_40": "oracle_goat",
    "agreement_best_40": "agreement",
    "arbiter_best_40": "arbiter_final",
}


def leg(i, odds=1.5):
    return {"eventId": "sr:match:%d" % i, "odds": odds,
            "market": "Over/Under", "outcome": "Over 1.5",
            "p_model_pct": 80.0, "confidence": 80.0}


def rows(filled=(), reasons=None):
    filled = set(filled)
    reasons = reasons or {}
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
            "empty_reason": (None if is_filled else reasons.get(
                name, "no lawful leg today")),
            "qualified": 0,
        })
    return out


def doc(filled=(), reasons=None, pool=None):
    return {
        "board_type": "main",
        "empty_majority_gate": {
            "board_type": "main",
            "config_version": gate.CONFIG_VERSION,
            "eligible_selection_count": 30,
            "lawful_clean_pool_size": 30,
            "lawful_pool": pool or {},
        },
        "slips": rows(filled, reasons),
    }


def feasible_pool():
    pool = {name: [leg(i) for i in range(1, 31)]
            for name in gate.CORE_CATEGORIES}
    pool["three_odds"] = [leg(i, 1.45) for i in range(1, 8)]
    return pool


class CensusTest(unittest.TestCase):
    def test_gate_lists_twenty_six_active_thirteen_thirteen(self):
        self.assertEqual(len(gate.CORE_CATEGORIES), 13)
        self.assertEqual(len(gate.OPTIONAL_CATEGORIES), 13)
        self.assertEqual(len(gate.ACTIVE_CATEGORIES), 26)
        for key in BEST40:
            self.assertIn(key, gate.OPTIONAL_CATEGORIES)
            self.assertNotIn(key, gate.CORE_CATEGORIES)
            self.assertNotIn(key, gate.RETIRED_CATEGORIES)
        self.assertEqual(len(gate.RETIRED_CATEGORIES), 6)

    def test_config_census_and_loads(self):
        cfg = slip_builder.load_config(
            os.path.join(STAGE, "slips_config.json"))
        self.assertEqual(len(cfg["approved_slips"]), 26)
        self.assertEqual(
            [c["name"] for c in cfg["categories"]],
            cfg["approved_slips"])
        by_name = {c["name"]: c for c in cfg["categories"]}
        for key, display in BEST40.items():
            cat = by_name[key]
            self.assertEqual(cat["display"], display)
            self.assertEqual(cat["gate_class"], "optional")
            self.assertEqual(cat["max_legs"], 40)
            self.assertEqual(cat["build"]["kind"], "best40")
            self.assertEqual(cat["build"]["engine_pool"],
                             POOLS[key])
            self.assertEqual(cat["build"]["n"], 40)
        spec = cfg["global"]["empty_majority_gate"]
        self.assertEqual(spec["version"], gate.CONFIG_VERSION)
        self.assertEqual(spec["core"], list(gate.CORE_CATEGORIES))
        self.assertEqual(spec["optional"],
                         list(gate.OPTIONAL_CATEGORIES))
        self.assertEqual(spec["retired"],
                         list(gate.RETIRED_CATEGORIES))
        exempt = set(cfg["global"]["overlap_cap"]["exempt"])
        self.assertEqual(exempt,
                         set(gate.OVERLAP_EXEMPT_CATEGORIES))

    def test_one_name_one_definition(self):
        cfg = slip_builder.load_config(
            os.path.join(STAGE, "slips_config.json"))
        config_names = [c["name"] for c in cfg["categories"]]
        self.assertEqual(len(config_names), len(set(config_names)))
        displays = [c["display"].lower()
                    for c in cfg["categories"]]
        self.assertEqual(len(displays), len(set(displays)))
        defs = arbiter_slips.definitions()
        keys = [d["key"] for d in defs]
        self.assertEqual(len(keys), len(set(keys)))
        active = [d for d in defs if d["group"] in ("core",
                                                    "optional")]
        self.assertEqual({d["key"] for d in active},
                         set(gate.ACTIVE_CATEGORIES))
        self.assertEqual(
            len([d for d in active if d["group"] == "core"]), 13)
        self.assertEqual(
            len([d for d in active if d["group"] == "optional"]),
            13)
        for key, display in BEST40.items():
            d = next(d for d in defs if d["key"] == key)
            self.assertEqual(d["display"], display)
            self.assertEqual(d["group"], "optional")
            self.assertEqual(d["gate_class"], "optional")
            self.assertEqual(d["max_legs"], 40)
            self.assertEqual(d["target"], 40)
            self.assertEqual(d["pool"], POOLS[key])
        special = [d for d in defs if d["group"] == "special"]
        self.assertEqual([d["key"] for d in special],
                         ["feeling_lucky"])

    def test_presentation_order_is_active_set(self):
        self.assertEqual(
            set(board_presentation.SLIP_PRESENTATION_ORDER),
            set(gate.ACTIVE_CATEGORIES))
        self.assertEqual(
            len(board_presentation.SLIP_PRESENTATION_ORDER), 26)

    def test_display_names_canonicalise(self):
        for key, display in BEST40.items():
            self.assertEqual(gate.canonical_category(display), key)
            self.assertEqual(gate.canonical_category(key), key)


class OptionalGateTest(unittest.TestCase):
    def test_all_five_empty_core_populated_ships(self):
        reasons = {key: "Best 40 builder slice pending, "
                        "definition only" for key in BEST40}
        result = gate.assess(
            doc(gate.CORE_CATEGORIES, reasons=reasons,
                pool=feasible_pool()),
            stage="prebooking")
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(list(result["core_categories"]),
                         list(gate.CORE_CATEGORIES))
        self.assertEqual(len(result["core_categories"]), 13)
        for key in BEST40:
            self.assertIn(key, result["optional_empty"])
            self.assertIn(key, result["optional_empty_reasons"])
        self.assertEqual(result["empty_core"], [])

    def test_oracle_thin_never_blocks(self):
        # Oracle gives 3 picks, No bet elsewhere. Arbiter signs
        # GOAT, core populated. Best 40 rows short or empty with
        # the Oracle pool count named. Board ships.
        reasons = {
            "oracle_best_40": "Oracle pool thin: 3 Oracle picks, "
                              "short, never padded",
            "agreement_best_40": "agreement count 0: Oracle pool "
                                 "thin, empty, never padded",
            "oracle_goat_best_40": "Oracle half short: 3 Oracle "
                                   "picks named",
        }
        filled = list(gate.CORE_CATEGORIES) + [
            "goat_best_40", "arbiter_best_40"]
        result = gate.assess(
            doc(filled, reasons=reasons, pool=feasible_pool()),
            stage="prebooking")
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["empty_core"], [])

    def test_oracle_zero_ships(self):
        reasons = {key: "Oracle pool zero: no Oracle picks, "
                        "Arbiter signs GOAT" for key in BEST40}
        result = gate.assess(
            doc(gate.CORE_CATEGORIES, reasons=reasons,
                pool=feasible_pool()),
            stage="prebooking")
        self.assertTrue(result["passed"], result["failures"])

    def test_denominator_is_exactly_thirteen_core(self):
        result = gate.assess(
            doc(gate.CORE_CATEGORIES, pool=feasible_pool()),
            stage="prebooking")
        self.assertEqual(list(result["core_categories"]),
                         list(gate.CORE_CATEGORIES))
        self.assertTrue(
            set(BEST40).isdisjoint(result["core_categories"]))
        self.assertTrue(
            set(BEST40) <= set(result["optional_categories"]))

    def test_silent_core_empty_still_fails(self):
        # Negative control: the gate was not weakened. Core rows
        # empty with no named reason still fail the board.
        board = doc(gate.CORE_CATEGORIES[:6],
                    pool=feasible_pool())
        for row in board["slips"]:
            if row["category"] in gate.CORE_CATEGORIES[6:]:
                row["empty_reason"] = ""
        result = gate.assess(board, stage="prebooking")
        self.assertFalse(result["passed"])
        self.assertTrue(any("no named reason" in f
                            for f in result["failures"]))

    def test_empty_best40_row_has_no_code_or_link(self):
        board = doc(gate.CORE_CATEGORIES,
                    pool=feasible_pool())
        for row in board["slips"]:
            if row["category"] in BEST40:
                self.assertFalse(row.get("code"))
                self.assertFalse(row.get("share_code"))
                self.assertFalse(row.get("sportybet_link"))
                self.assertFalse(row.get("booking_link"))


class BuilderGuardTest(unittest.TestCase):
    def test_arbiter_builder_never_fills_best40_from_finals(self):
        picks = [{
            "source": "arbiter_final", "event_id": "sr:match:%d" % i,
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.5,
            "probability": 0.8, "slip_score": 90 - i,
            "tags": [],
        } for i in range(1, 31)]
        slips = arbiter_slips.build_slips(picks)
        by_key = {s["key"]: s for s in slips}
        for key in BEST40:
            slip = by_key[key]
            self.assertEqual(slip["legs"], [], key)
            self.assertFalse(slip["bookable"], key)
            self.assertTrue(slip["ships_short"], key)
            self.assertTrue(
                any("Best 40" in n for n in slip["notes"]),
                (key, slip["notes"]))


if __name__ == "__main__":
    unittest.main()
