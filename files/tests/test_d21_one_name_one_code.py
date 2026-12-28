#!/usr/bin/env python3
"""D-21 — one name, one definition, one code per product (decided 10 Dec 2026).

Peter chose "Adopt". A slip's name, definition and code are one-to-one;
an odds-target slip that falls short is renamed to what it actually
achieved (a 100-odds slip that lands at 63 odds is named for 63, not
100).

Evidence (ORACLE-AUDIT.md section 6 item 15, A6 item 14, and the
D-21 verification on disk, 10 Dec 2026):
- 30 Nov board: one code (TBH3MK) served two different products
  (Top 20 and "1000 odds", both 19 legs at 835.00); three different
  products were all called "Top 40"; the two board files disagreed
  on basic counts (76 vs 75 selections, 46 vs 47 no-bets).
- 5 Dec board (GOAT AI itself): twenty_thousand_odds and
  defensible_10 held the same 10 legs and were booked twice under
  shared code YZ36X0; hundred_odds / lottery_ticket shared Y1W4XM.
- 9 Dec delivered Telegram message sold "20,000 odds — WR8NCW —
  12 legs @99.59": the slip kept its target name while achieving
  99.59. The 20,000-odds slip achieved 20.81 / 22.48 / 28.96 /
  96.00 / 684.32 / 108.39 / 448.18 / 99.59 on 2-9 Dec and only
  reached its target on 10 Dec.
- 10 Dec: the 100-odds slip was in-band at analysis (88.77) but
  fell to 56.99 after booking (legs dropped at booking) — so the
  rename must be re-evaluated from the BOOKED odds, not the
  analysis odds.

Run from files/tests: python3 -m unittest test_d21_one_name_one_code -v
Self-contained: uses the repo's own slips_config.json and synthetic
boards only — no run-folder fixtures.
"""
import json
import math
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402
import book_main_slips as booker  # noqa: E402
import build_report  # noqa: E402
import build_telegram_codes_message as tg  # noqa: E402
import run_checklist  # noqa: E402

CFG_PATH = os.path.join(STAGE, "slips_config.json")


def _cfg():
    return slip_builder.load_config(CFG_PATH)


def _leg(eid, odds=1.90, confidence=80.0, market="Over/Under",
         outcome="Over 2.5", specifier="total=2.5", market_id="18",
         home="Home", away="Away"):
    return {"eventId": eid, "home": home, "away": away, "market": market,
            "outcome": outcome, "specifier": specifier,
            "market_id": market_id, "odds": odds,
            "confidence": confidence, "combined_score": 70.0,
            "raw_prob": 80.0,
            "kickoff_wat": "2026-12-02 16:00:00+01:00"}


def _built_entry(legs, display_name, category_name):
    # The "category" value is the config category dict (as _record
    # stores it): its "display" is the CONFIG display name, while
    # "display_name" is the possibly-renamed achieved name.
    config_display = slip_builder.display_map(_cfg())[category_name]
    return {
        "legs": list(legs),
        "qualified": len(legs),
        "category": {"build": {"joint_input": None},
                     "display": config_display,
                     "mark_ladder": False},
        "combined_odds": (round(math.prod(float(v["odds"]) for v in legs), 4)
                          if legs else None),
        "display_name": display_name,
        "renamed": False,
        "shortfall": None, "notes": [], "honesty": {},
        "joint_rates": {}}


class TestAchievedDisplayName(unittest.TestCase):
    """The rename table — every odds-target slip in the config,
    at and around its band, plus the two real delivered cases."""

    def test_nine_dec_twenty_thousand_case(self):
        # The delivered 9 Dec case: 12 legs at 99.59 sold as "20,000 odds".
        disp, renamed, note = slip_builder.achieved_display_name(
            "twenty_thousand_odds", 99.59, _cfg())
        self.assertEqual(disp, "99.59 odds")
        self.assertTrue(renamed)
        self.assertIn("20,000 odds", note)

    def test_ten_dec_hundred_odds_booked_case(self):
        # Leading-digit band [100,200) (Peter 11 Dec): 88.77 is
        # below the floor and renames; 56.99 after booking
        # (legs dropped at booking) — the BOOKED slip is renamed,
        # because the delivered product is the booked slip. This is
        # why the rename is re-evaluated from the booked odds.
        disp, renamed, _ = slip_builder.achieved_display_name(
            "hundred_odds", 88.77, _cfg())
        self.assertEqual(disp, "88.77 odds")
        self.assertTrue(renamed)
        disp, renamed, _ = slip_builder.achieved_display_name(
            "hundred_odds", 113.49, _cfg())
        self.assertEqual(disp, "100 odds")
        self.assertFalse(renamed)
        disp, renamed, _ = slip_builder.achieved_display_name(
            "hundred_odds", 56.99, _cfg())
        self.assertEqual(disp, "56.99 odds")
        self.assertTrue(renamed)

    def test_band_edges_keep_the_target_name(self):
        cfg = _cfg()
        cases = [
            ("hundred_odds", 100.00, "100 odds"),
            ("hundred_odds", 199.99, "100 odds"),
            ("thousand_odds", 1000.00, "1000 odds"),
            ("thousand_odds", 1999.99, "1000 odds"),
            ("three_odds", 3.00, "3 odds"),
            ("three_odds", 3.95, "3 odds"),
            ("twenty_thousand_odds", 20000.00, "20,000 odds"),
        ]
        for internal, odds, want in cases:
            disp, renamed, _ = slip_builder.achieved_display_name(
                internal, odds, cfg)
            self.assertEqual(disp, want, (internal, odds))
            self.assertFalse(renamed, (internal, odds))

    def test_overshoot_keeps_the_target_name(self):
        # More than the label promises is not the deception the
        # audit targets; the overshoot is already in the shortfall text.
        cfg = _cfg()
        for internal, odds, want in [
                ("hundred_odds", 163.79, "100 odds"),
                ("thousand_odds", 1326.75, "1000 odds"),
                ("three_odds", 3.93, "3 odds"),
                # 10 Dec: the 20,000-odds slip finally reached its
                # target (22,068.78) and kept its name.
                ("twenty_thousand_odds", 22068.78, "20,000 odds")]:
            disp, renamed, _ = slip_builder.achieved_display_name(
                internal, odds, cfg)
            self.assertEqual(disp, want, (internal, odds))
            self.assertFalse(renamed, (internal, odds))

    def test_shortfall_renames_to_the_achieved_figure(self):
        cfg = _cfg()
        cases = [
            ("hundred_odds", 11.25, "11.25 odds"),
            ("hundred_odds", 63.00, "63.00 odds"),
            ("thousand_odds", 341.15, "341.15 odds"),
            ("thousand_odds", 257.15, "257.15 odds"),
            ("thousand_odds", 724.75, "724.75 odds"),
            ("three_odds", 1.23, "1.23 odds"),
            ("twenty_thousand_odds", 20.81, "20.81 odds"),
            ("twenty_thousand_odds", 684.32, "684.32 odds"),
        ]
        for internal, odds, want in cases:
            disp, renamed, _ = slip_builder.achieved_display_name(
                internal, odds, cfg)
            self.assertEqual(disp, want, (internal, odds))
            self.assertTrue(renamed, (internal, odds))

    def test_thousands_separator_above_1000(self):
        disp, renamed, _ = slip_builder.achieved_display_name(
            "thousand_odds", 1326.75 - 600, _cfg())
        self.assertEqual(disp, "726.75 odds")
        disp, renamed, _ = slip_builder.achieved_display_name(
            "twenty_thousand_odds", 22068.78 - 22068.78 + 14510.38, _cfg())
        self.assertEqual(disp, "14,510.38 odds")
        self.assertTrue(renamed)

    def test_non_target_slips_never_rename(self):
        cfg = _cfg()
        for internal, odds, want in [
                ("defensible_10", 58.98, "Defensible 10"),
                ("defensible_10", 38.22, "Defensible 10"),
                ("lottery_ticket", 84752.94, "Lottery ticket"),
                ("lottery_ticket", 51245.71, "Lottery ticket"),
                ("overnight", 1.89, "Overnight"),
                ("match_result_10", 12.34, "Match result 10"),
                ("xg_10", 9.99, "xG 10")]:
            disp, renamed, _ = slip_builder.achieved_display_name(
                internal, odds, cfg)
            self.assertEqual(disp, want, (internal, odds))
            self.assertFalse(renamed, (internal, odds))

    def test_empty_slip_has_no_achieved_name(self):
        disp, renamed, _ = slip_builder.achieved_display_name(
            "hundred_odds", None, _cfg())
        self.assertEqual(disp, "100 odds")
        self.assertFalse(renamed)


class TestOddsTargetBand(unittest.TestCase):

    def test_bands_come_from_the_config(self):
        cfg = _cfg()
        cats = {c["name"]: c
                for c in slip_builder.all_categories(cfg)}
        # Strategy bands (17 Dec 2026); retired bands still resolve.
        self.assertEqual(slip_builder.odds_target_band(
            cats["steady_2"]), (2.0, 3.0))
        self.assertEqual(slip_builder.odds_target_band(
            cats["long_100"]), (100.0, None))
        self.assertEqual(slip_builder.odds_target_band(
            cats["hundred_odds"]), (100.0, 200.0))
        self.assertIsNone(slip_builder.odds_target_band(
            cats["value_picks"]))
        self.assertIsNone(slip_builder.odds_target_band(
            cats["lottery_ticket"]))
        self.assertIsNone(slip_builder.odds_target_band(
            cats["overnight"]))
        self.assertIsNone(slip_builder.odds_target_band(None))


class TestValidateProductIdentity(unittest.TestCase):
    """The one-to-one rule itself: name, definition and code."""

    def _product(self, cat, name, code, legs=None):
        return {"category": cat, "name": name, "code": code, "legs": legs}

    def test_clean_board_passes(self):
        products = [
            self._product("hundred_odds", "99.59 odds", "AAA111",
                          [_leg("sr:match:1")]),
            self._product("thousand_odds", "1000 odds", "BBB222",
                          [_leg("sr:match:2")]),
            self._product("defensible_10", "Defensible 10", "CCC333",
                          [_leg("sr:match:3")]),
        ]
        self.assertEqual(slip_builder.validate_product_identity(products), [])

    def test_one_code_two_products_is_the_yz36x0_shape(self):
        # 5 Dec: twenty_thousand_odds and defensible_10 held the same
        # 10 legs and were booked twice under shared code YZ36X0.
        legs = [_leg("sr:match:%d" % i) for i in range(1, 11)]
        products = [
            self._product("twenty_thousand_odds", "20,000 odds",
                          "YZ36X0", legs),
            self._product("defensible_10", "Defensible 10",
                          "YZ36X0", legs),
        ]
        problems = slip_builder.validate_product_identity(products)
        self.assertEqual(len(problems), 1)
        self.assertIn("YZ36X0", problems[0])
        self.assertIn("never two category claims", problems[0])

    def test_shared_flag_alone_never_allows_two_category_claims(self):
        legs = [_leg("sr:match:%d" % i) for i in range(1, 10)]
        products = [
            dict(self._product("hundred_odds", "100 odds", "S4182N", legs),
                 shared_identical_leg_set=True),
            dict(self._product("lottery_ticket", "Lottery ticket",
                               "S4182N", legs),
                 shared_identical_leg_set=True),
        ]
        problems = slip_builder.validate_product_identity(products)
        self.assertTrue(any("never two category claims" in problem
                            for problem in problems), problems)

    def test_canonical_category_plus_alias_disclosure_passes(self):
        legs = [_leg("sr:match:%d" % i) for i in range(1, 10)]
        products = [
            dict(self._product("banker_treble", "Banker Treble",
                               "L5TVY8", legs),
                 canonical_category="banker_treble",
                 alias_categories=["bold_10"], code_claim=True),
            dict(self._product("bold_10", "Bold 10", "L5TVY8", legs),
                 alias_of="banker_treble",
                 canonical_category="banker_treble",
                 code_claim=False,
                 alias_disclosure=(
                     "Alias of Banker Treble: identical leg set and "
                     "same code L5TVY8. This is not a separate "
                     "category claim.")),
        ]
        self.assertEqual(
            slip_builder.validate_product_identity(products), [])

    def test_same_code_different_leg_sets_is_two_products(self):
        products = [
            self._product("hundred_odds", "100 odds", "TBH3MK",
                          [_leg("sr:match:1")]),
            self._product("thousand_odds", "1000 odds", "TBH3MK",
                          [_leg("sr:match:2")]),
        ]
        problems = slip_builder.validate_product_identity(products)
        self.assertTrue(any("TBH3MK" in p and "two products" in p
                            for p in problems))

    def test_two_products_sharing_a_display_name(self):
        products = [
            self._product("hundred_odds", "Top 40", "AAA111"),
            self._product("thousand_odds", "Top 40", "BBB222"),
        ]
        problems = slip_builder.validate_product_identity(products)
        self.assertTrue(any("Top 40" in p and "two products" in p
                            for p in problems))

    def test_one_product_with_two_codes(self):
        products = [
            self._product("hundred_odds", "100 odds", "AAA111"),
            self._product("hundred_odds", "100 odds", "BBB222"),
        ]
        problems = slip_builder.validate_product_identity(products)
        self.assertTrue(any("two codes" in p for p in problems))

    def test_empty_codes_are_not_a_shared_product(self):
        # "" means "no code for this slip", not a product — two
        # code-less slips do not collide.
        products = [
            self._product("hundred_odds", "100 odds", ""),
            self._product("thousand_odds", "1000 odds", ""),
            self._product("three_odds", "3 odds", None),
        ]
        self.assertEqual(slip_builder.validate_product_identity(products), [])

    def test_same_product_repeated_with_the_same_code_is_fine(self):
        # A merge that lists the same product twice (morning log +
        # codes map) is a duplicate row, not a violation.
        legs = [_leg("sr:match:1"), _leg("sr:match:2")]
        products = [
            self._product("hundred_odds", "99.59 odds", "AAA111", legs),
            self._product("hundred_odds", "99.59 odds", "AAA111", None),
        ]
        self.assertEqual(slip_builder.validate_product_identity(products), [])


class TestEnsureUniqueDisplayNames(unittest.TestCase):

    def test_rename_collision_is_disambiguated(self):
        built = {
            "hundred_odds": _built_entry(
                [_leg("sr:match:1")], "99.59 odds", "hundred_odds"),
            "twenty_thousand_odds": _built_entry(
                [_leg("sr:match:2")], "99.59 odds",
                "twenty_thousand_odds"),
        }
        made = slip_builder.ensure_unique_display_names(built)
        self.assertEqual(len(made), 1)
        self.assertEqual(
            built["twenty_thousand_odds"]["display_name"],
            "99.59 odds (target 20,000 odds)")
        self.assertTrue(built["twenty_thousand_odds"]["renamed"])
        # The first slip in board order keeps the plain achieved name.
        self.assertEqual(built["hundred_odds"]["display_name"],
                         "99.59 odds")

    def test_unique_board_is_untouched(self):
        built = {
            "hundred_odds": _built_entry(
                [_leg("sr:match:1")], "99.59 odds", "hundred_odds"),
            "thousand_odds": _built_entry(
                [_leg("sr:match:2")], "1000 odds", "thousand_odds"),
        }
        self.assertEqual(slip_builder.ensure_unique_display_names(built), [])
        self.assertEqual(built["hundred_odds"]["display_name"], "99.59 odds")


class TestSlipsDocument(unittest.TestCase):
    """slips.json carries BOTH names: "name" is the display
    (achieved) name, "category" is the stable internal name."""

    def test_renamed_slip_document(self):
        built = {
            "hundred_odds": _built_entry(
                [_leg("sr:match:1", odds=9.5),
                 _leg("sr:match:2", odds=10.48)],
                "99.59 odds", "hundred_odds"),
            "defensible_10": _built_entry(
                [_leg("sr:match:3")], "Defensible 10", "defensible_10"),
        }
        built["hundred_odds"]["renamed"] = True
        doc = slip_builder.slips_document(built, slip_builder.display_map(_cfg()))
        by_cat = {s["category"]: s for s in doc["slips"]}
        self.assertEqual(by_cat["hundred_odds"]["name"], "99.59 odds")
        self.assertEqual(by_cat["defensible_10"]["name"], "Defensible 10")
        self.assertEqual(by_cat["hundred_odds"]["combined_odds"],
                         round(9.5 * 10.48, 4))

    def test_legacy_built_dict_without_display_name_falls_back(self):
        # A built dict from before D-21 has no display_name: the
        # config display map is the fallback, so old callers keep
        # working.
        built = {"hundred_odds": {
            "legs": [_leg("sr:match:1")], "qualified": 1,
            "category": {"build": {"joint_input": None}},
            "combined_odds": 1.9, "shortfall": None, "notes": [],
            "honesty": {}, "joint_rates": {}}}
        doc = slip_builder.slips_document(built, slip_builder.display_map(_cfg()))
        self.assertEqual(doc["slips"][0]["name"], "100 odds")
        self.assertEqual(doc["slips"][0]["category"], "hundred_odds")


class TestBookerMergeCodes(unittest.TestCase):
    """merge_codes_doc: keys by the BOOKED display name, slips[]
    entries carry the internal name, and a duplicate code raises
    instead of silently mapping two products to one code."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="d21-booker-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.cfg = _cfg()
        self.display = slip_builder.display_map(self.cfg)

    def _log(self, entries):
        return {"slips": entries}

    def _entry(self, code, disp, legs, total):
        return {"code": code, "loadUrl": "https://example.invalid/" + (code or ""),
                "requested": len(legs), "booked": len(legs),
                "totalOdds": total, "display_name": disp,
                "booked_legs": [
                    {"eventId": l["eventId"], "bound_market": "Over/Under",
                     "bound_outcome": "Over 2.5", "bound_odds": l["odds"]}
                    for l in legs],
                "unmatched": [], "error": None}

    def test_merged_codes_keyed_by_achieved_name(self):
        legs100 = [_leg("sr:match:1", odds=9.5), _leg("sr:match:2", odds=10.48)]
        legs1000 = [_leg("sr:match:3", odds=31.6)]
        log = self._log({
            "hundred_odds": self._entry("ABC123", "99.59 odds", legs100, 99.59),
            "thousand_odds": self._entry("DEF456", "1000 odds", legs1000, 1000.0),
        })
        order = ["hundred_odds", "thousand_odds"]
        doc, _path, had = booker.merge_codes_doc(
            log, order, self.display, {}, None, [], "2026-12-02",
            self.tmp, self.tmp, [])
        self.assertFalse(had)
        self.assertEqual(doc["codes"], {"99.59 odds": "ABC123",
                                        "1000 odds": "DEF456"})
        by_cat = {s["category"]: s for s in doc["slips"]}
        self.assertEqual(by_cat["hundred_odds"]["display_name"], "99.59 odds")
        self.assertEqual(by_cat["hundred_odds"]["code"], "ABC123")
        self.assertEqual(by_cat["thousand_odds"]["display_name"], "1000 odds")

    def test_identical_duplicate_code_becomes_canonical_plus_alias(self):
        legs = [_leg("sr:match:1")]
        log = self._log({
            "hundred_odds": self._entry("SAME01", "100 odds", legs, 100.0),
            "thousand_odds": self._entry("SAME01", "1000 odds", legs, 1000.0),
        })
        doc, _path, _had = booker.merge_codes_doc(
            log, ["hundred_odds", "thousand_odds"], self.display,
            {}, None, [], "2026-12-02", self.tmp, self.tmp, [])
        self.assertEqual(doc["codes"], {"100 odds": "SAME01"})
        by_cat = {row["category"]: row for row in doc["slips"]}
        self.assertTrue(by_cat["hundred_odds"]["code_claim"])
        self.assertEqual(by_cat["hundred_odds"]["alias_categories"],
                         ["thousand_odds"])
        alias = by_cat["thousand_odds"]
        self.assertEqual(alias["status"], "alias")
        self.assertEqual(alias["alias_of"], "hundred_odds")
        self.assertFalse(alias["code_claim"])
        self.assertIn("not a separate category claim",
                      alias["alias_disclosure"])

    def test_duplicate_code_different_leg_sets_raises(self):
        log = self._log({
            "hundred_odds": self._entry(
                "SAME01", "100 odds", [_leg("sr:match:1")], 100.0),
            "thousand_odds": self._entry(
                "SAME01", "1000 odds", [_leg("sr:match:2")], 1000.0),
        })
        with self.assertRaises(ValueError) as ctx:
            booker.merge_codes_doc(
                log, ["hundred_odds", "thousand_odds"], self.display,
                {}, None, [], "2026-12-02", self.tmp, self.tmp, [])
        self.assertIn("SAME01", str(ctx.exception))
        self.assertIn("different or unproven leg sets",
                      str(ctx.exception))

    def test_legacy_overnight_entry_stands_verbatim(self):
        # Pre-D-21 codes.json: the Overnight slips[] entry carries
        # the display name as "category". The merge keeps it verbatim
        # and does not mint a second Overnight entry.
        existing = {
            "date": "2026-12-02",
            "codes": {"Overnight": "ZU18G8"},
            "slips": [{"category": "Overnight", "code": "ZU18G8",
                       "status": "booked", "loadUrl": "https://example.invalid/ZU18G8",
                       "legs": 4, "combined_odds": 1.89}]}
        with open(os.path.join(self.tmp, "codes.json"), "w",
                  encoding="utf-8") as f:
            json.dump(existing, f)
        log = self._log({
            "overnight": self._entry("ZU18G8", "Overnight", [], None),
            "hundred_odds": self._entry(
                "ABC123", "100 odds", [_leg("sr:match:1")], 100.0),
        })
        doc, _path, had = booker.merge_codes_doc(
            log, ["overnight", "hundred_odds"], self.display, {},
            None, [], "2026-12-02", self.tmp, self.tmp, ["overnight"])
        self.assertTrue(had)
        self.assertEqual(doc["codes"]["Overnight"], "ZU18G8")
        overnight = [s for s in doc["slips"]
                     if s.get("code") == "ZU18G8"]
        self.assertEqual(len(overnight), 1)
        # The preserved entry is verbatim (legacy display-name category).
        self.assertEqual(overnight[0]["category"], "Overnight")


class TestVerifyAgainstSlips(unittest.TestCase):
    """The booker's rebuild check resolves by slips.json "category"
    and reads the display name off the file — a renamed slip must
    MATCH, not read as "NO entry in slips.json"."""

    def test_renamed_slip_matches_by_category(self):
        legs = [_leg("sr:match:1"), _leg("sr:match:2")]
        cats = {"hundred_odds": legs, "defensible_10": [_leg("sr:match:3")]}
        slips_doc = {"slips": [
            {"name": "99.59 odds", "category": "hundred_odds",
             "legs": legs, "combined_odds": 99.59},
            {"name": "Defensible 10", "category": "defensible_10",
             "legs": [_leg("sr:match:3")], "combined_odds": 1.9}]}
        ok, lines = booker.verify_against_slips(
            cats, slips_doc, slip_builder.display_map(_cfg()), [])
        self.assertTrue(ok, lines)

    def test_legacy_slips_json_without_category_still_verifies(self):
        legs = [_leg("sr:match:1")]
        cats = {"hundred_odds": legs}
        slips_doc = {"slips": [
            {"name": "100 odds", "legs": legs, "combined_odds": 1.9}]}
        ok, lines = booker.verify_against_slips(
            cats, slips_doc, slip_builder.display_map(_cfg()), [])
        self.assertTrue(ok, lines)

    def test_leg_mismatch_still_fails(self):
        cats = {"hundred_odds": [_leg("sr:match:1"), _leg("sr:match:2")]}
        slips_doc = {"slips": [
            {"name": "99.59 odds", "category": "hundred_odds",
             "legs": [_leg("sr:match:1")], "combined_odds": 1.9}]}
        ok, lines = booker.verify_against_slips(
            cats, slips_doc, slip_builder.display_map(_cfg()), [])
        self.assertFalse(ok)
        self.assertTrue(any("MISMATCH" in ln for ln in lines))


class TestReportBuildSlips(unittest.TestCase):
    """build_report shows the achieved name and carries the
    internal name — the builder is mocked so the test pins the
    report's own wiring, not the eligibility pipeline."""

    def test_renamed_name_and_category_flow_through(self):
        cfg = _cfg()
        built = {}
        for cat in cfg["categories"]:
            name = cat["name"]
            if name == "long_100":
                legs = [_leg("sr:match:1", odds=9.5),
                        _leg("sr:match:2", odds=10.48)]
                entry = _built_entry(
                    legs, "Long 100+ (achieved 99.59 odds)", name)
                entry["renamed"] = True
            elif name == "value_picks":
                legs = [_leg("sr:match:3")]
                entry = _built_entry(legs, "Value Picks", name)
            else:
                entry = _built_entry([], cat["display"], name)
            built[name] = entry
        with tempfile.TemporaryDirectory(prefix="d21-report-") as tmp:
            # Audit 18 Dec 2026: mock the v2 entry point, whose
            # eligibility agreement assert would refuse these
            # fabricated legs against the empty verdict list.
            with mock.patch.object(
                    build_report.slip_eligibility, "build_slips_v2",
                    return_value=(built, {"summary_lines": []})):
                slips = build_report.build_slips(
                    [], {"verdicts": [], "date": "2026-12-02"},
                    run_dir=tmp)
        by_cat = {s["category"]: s for s in slips}
        self.assertEqual(by_cat["long_100"]["name"],
                         "Long 100+ (achieved 99.59 odds)")
        self.assertEqual(by_cat["value_picks"]["name"], "Value Picks")
        self.assertNotIn("Long 100+", {s["name"] for s in slips})


class TestSlipTableCodeResolution(unittest.TestCase):
    """build_report resolves a slip's code across the three
    codes-map keyings (D-21): the achieved name (post-D-21 booker),
    the config display name (pre-D-21 / regen codes), and the
    internal name (book_slips_api). The NE27 case: a renamed slip
    ("4.83 odds") whose code sits under "100 odds" must still show
    its code, never a placeholder."""

    def _slip(self, name, category):
        return {"name": name, "category": category,
                "legs": [_leg("sr:match:1")], "leg_summaries": ["leg"],
                "combined_odds": 4.83, "hit_rate": 0.64, "note": ""}

    def test_config_display_key_resolves_a_renamed_slip(self):
        slip = self._slip("4.83 odds", "hundred_odds")
        html = build_report.slip_table(
            [slip], {"100 odds": "XYSRAG"},
            slip_builder.display_map(_cfg()))
        self.assertIn("XYSRAG", html)
        self.assertNotIn("Code not yet booked", html)

    def test_achieved_key_wins_over_config_display_key(self):
        slip = self._slip("4.83 odds", "hundred_odds")
        html = build_report.slip_table(
            [slip], {"4.83 odds": "ACH123", "100 odds": "XYSRAG"},
            slip_builder.display_map(_cfg()))
        self.assertIn("ACH123", html)
        self.assertNotIn("XYSRAG", html)

    def test_internal_key_resolves(self):
        slip = self._slip("4.83 odds", "hundred_odds")
        html = build_report.slip_table(
            [slip], {"hundred_odds": "INT123"},
            slip_builder.display_map(_cfg()))
        self.assertIn("INT123", html)

    def test_alias_disclosure_has_no_second_code_claim(self):
        canonical = self._slip("Banker Treble", "banker_treble")
        alias = self._slip("Bold 10", "bold_10")
        disclosure = (
            "Alias of Banker Treble: identical leg set and same "
            "code L5TVY8. This is not a separate category claim.")
        html = build_report.slip_table(
            [canonical, alias], {"Banker Treble": "L5TVY8"},
            {"banker_treble": "Banker Treble", "bold_10": "Bold 10"},
            booked_entries=[
                {"category": "banker_treble",
                 "display_name": "Banker Treble", "code": "L5TVY8",
                 "code_claim": True,
                 "alias_categories": ["bold_10"]},
                {"category": "bold_10", "display_name": "Bold 10",
                 "code": "L5TVY8", "status": "alias",
                 "alias_of": "banker_treble",
                 "canonical_category": "banker_treble",
                 "code_claim": False,
                 "alias_disclosure": disclosure}])
        self.assertIn("Alias disclosure: Bold 10", html)
        self.assertIn(disclosure, html)
        self.assertEqual(html.count("data-copy='L5TVY8'"), 1)
        # Test-change-reason: Peter, 28 Dec 2026, identical leg
        # set alias card carries the canonical code and load
        # link, still clickable from the alias card. One code
        # claim stands above; the load link prints on both the
        # canonical card and the alias disclosure card.
        self.assertEqual(html.count("Load: https://www.sportybet.com/ng/?shareCode=L5TVY8"), 2)

    def test_no_code_is_never_invented(self):
        slip = self._slip("4.83 odds", "hundred_odds")
        html = build_report.slip_table(
            [slip], {"1000 odds": "OTHER1"},
            slip_builder.display_map(_cfg()))
        self.assertIn("Code not yet booked", html)
        self.assertNotIn("OTHER1", html)


class TestTelegramCodesMessage(unittest.TestCase):
    """The delivered message names the achieved slip and prints the
    BOOKED odds — the booking-file lookup resolves through
    slips.json "category", not the display name."""

    def test_renamed_slip_line_uses_booked_odds(self):
        with tempfile.TemporaryDirectory(prefix="d21-tg-") as tmp:
            date = "2026-12-02"
            legs = [_leg("sr:match:1", odds=9.5, confidence=80),
                    _leg("sr:match:2", odds=10.48, confidence=80)]
            slips_doc = {"slips": [
                {"name": "99.59 odds", "category": "hundred_odds",
                 "legs": legs, "combined_odds": 99.59, "hit_rate": 0.64},
                {"name": "Defensible 10", "category": "defensible_10",
                 "legs": [_leg("sr:match:3")], "combined_odds": 1.9,
                 "hit_rate": 0.64}]}
            codes_doc = {"codes": {"99.59 odds": "ABC123",
                                   "Defensible 10": "DEF456"},
                         "slips": [
                             {"category": "hundred_odds", "code": "ABC123"},
                             {"category": "defensible_10", "code": "DEF456"}]}
            verdicts_doc = {"verdicts": [
                {"eventId": "sr:match:1", "home": "Home", "away": "Away",
                 "market": "Over/Under", "outcome": "Over 2.5",
                 "odds": 9.5, "confidence": 80, "verdict": "SELECTION",
                 "combined_score": 70.0},
                {"eventId": "sr:match:9", "home": "X", "away": "Y",
                 "market": "Over/Under", "outcome": "Over 2.5",
                 "odds": 1.9, "confidence": 80, "verdict": "NO BET",
                 "combined_score": 10.0}]}
            booking_doc = {"date": date, "slips": {
                "hundred_odds": {"code": "ABC123", "booked": 2,
                                 "totalOdds": 56.99},
                "defensible_10": {"code": "DEF456", "booked": 1,
                                  "totalOdds": 1.9}}}
            for name, doc in (("slips.json", slips_doc),
                              ("codes.json", codes_doc),
                              ("verdicts.json", verdicts_doc),
                              ("booking_%s.json" % date, booking_doc)):
                with open(os.path.join(tmp, name), "w",
                          encoding="utf-8") as f:
                    json.dump(doc, f)
            text = tg.build(tmp, date)
        # The achieved name, the code, and the BOOKED odds (56.99 —
        # not the analysis 99.59): the category resolution worked,
        # because the fallback _norm_key("99.59 odds") would have
        # missed the booking file and printed the analysis odds.
        # Test-change-reason: Telegram text cleans dashes to hyphens.
        # Test-change-reason: booked slips are now scannable blocks,
        # heading first and code with load link on the next line.
        self.assertIn("99.59 odds - 2 legs - 56.99 odds\nSportyBet code: ABC123 - Load: https://www.sportybet.com/ng/?shareCode=ABC123", text)
        self.assertIn("Defensible 10 - 1 leg - 1.90 odds\nSportyBet code: DEF456 - Load: https://www.sportybet.com/ng/?shareCode=DEF456", text)
        # The retired target name never appears as a product carrying
        # a code, and the strategy categories are named when empty.
        self.assertNotIn("100 odds - ABC123", text)
        self.assertNotIn("100 odds", text.split("No code today", 1)[1])
        self.assertIn("Long 100+", text.split("No code today", 1)[1])


    def test_alias_category_is_disclosure_not_second_code_line(self):
        with tempfile.TemporaryDirectory(prefix="d21-tg-alias-") as tmp:
            date = "2026-12-24"
            legs = [_leg("sr:match:%d" % i) for i in range(1, 4)]
            disclosure = (
                "Alias of Banker Treble: identical leg set and same "
                "code L5TVY8. This is not a separate category claim.")
            slips_doc = {"slips": [
                {"name": "Bold 10", "category": "bold_10",
                 "legs": legs, "combined_odds": 8.09,
                 "hit_rate": 0.64},
                {"name": "Banker Treble", "category": "banker_treble",
                 "legs": legs, "combined_odds": 8.09,
                 "hit_rate": 0.64}]}
            codes_doc = {"date": date,
                         "codes": {"Banker Treble": "L5TVY8"},
                         "slips": [
                             {"category": "banker_treble",
                              "display_name": "Banker Treble",
                              "code": "L5TVY8", "legs": 3,
                              "code_claim": True,
                              "alias_categories": ["bold_10"]},
                             {"category": "bold_10",
                              "display_name": "Bold 10",
                              "code": "L5TVY8", "legs": 3,
                              "status": "alias",
                              "alias_of": "banker_treble",
                              "canonical_category": "banker_treble",
                              "code_claim": False,
                              "alias_disclosure": disclosure}]}
            verdicts_doc = {"verdicts": []}
            booking_doc = {"date": date, "slips": {
                "banker_treble": {"code": "L5TVY8", "booked": 3,
                                  "totalOdds": 8.09},
                "bold_10": {"code": "L5TVY8", "booked": 3,
                            "totalOdds": 8.09,
                            "alias_of": "banker_treble",
                            "code_claim": False,
                            "alias_disclosure": disclosure}}}
            for name, doc in (("slips.json", slips_doc),
                              ("codes.json", codes_doc),
                              ("verdicts.json", verdicts_doc),
                              ("booking_%s.json" % date, booking_doc)):
                with open(os.path.join(tmp, name), "w",
                          encoding="utf-8") as f:
                    json.dump(doc, f)
            text = tg.build(tmp, date)
        self.assertEqual(text.count("SportyBet code: L5TVY8"), 1)
        self.assertIn("Banker Treble - 3 legs - 8.09 odds", text)
        self.assertIn("Alias disclosure: Bold 10", text)
        self.assertIn(disclosure, text)
        self.assertNotIn("Bold 10 - 3 legs", text)


class TestChecklistSlipLegsByName(unittest.TestCase):

    def test_category_is_the_key(self):
        sdata = {"slips": [
            {"name": "99.59 odds", "category": "hundred_odds",
             "legs": [_leg("sr:match:1")]},
            {"name": "Defensible 10", "category": "defensible_10",
             "legs": [_leg("sr:match:2")]}]}
        out = run_checklist.slip_legs_by_name(sdata)
        self.assertEqual(set(out), {"hundred_odds", "defensible_10"})

    def test_legacy_file_without_category_falls_back_to_name(self):
        sdata = {"slips": [
            {"name": "100 odds", "legs": [_leg("sr:match:1")]}]}
        out = run_checklist.slip_legs_by_name(sdata)
        self.assertEqual(set(out), {"100 odds"})


class TestChecklistBookVerify(unittest.TestCase):
    """End-to-end through run_checklist.main() on a synthetic run
    folder: one code serving two products FAILs book-verify, and
    the evidence names the code and both products."""

    def _run_folder(self, codes_map, codes_list, booking_codes):
        tmp = tempfile.mkdtemp(prefix="d21-checklist-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        date = "2026-12-02"
        legs100 = [_leg("sr:match:1"), _leg("sr:match:2")]
        legs1000 = [_leg("sr:match:3"), _leg("sr:match:4")]

        def booked_leg(l):
            # Test-change-reason: bound_market recorded, as real
            # booking files do; identity is the exact triple.
            return {"eventId": l["eventId"],
                    "bound_market": "Over/Under",
                    "bound_market_id": "18",
                    "bound_specifier": "total=2.5",
                    "bound_outcome": "Over 2.5",
                    "bound_odds": 1.9}

        slips_doc = {"slips": [
            {"name": "99.59 odds", "category": "hundred_odds",
             "legs": legs100, "combined_odds": 3.61, "hit_rate": 0.64},
            {"name": "1000 odds", "category": "thousand_odds",
             "legs": legs1000, "combined_odds": 3.61, "hit_rate": 0.64}]}
        booking_doc = {"date": date, "slips": {
            "hundred_odds": {"code": booking_codes[0], "booked": 2,
                             "requested": 2, "ticket_legs": 2,
                             "totalOdds": 3.61,
                             "booked_legs": [booked_leg(l) for l in legs100],
                             "unmatched": [], "error": None},
            "thousand_odds": {"code": booking_codes[1], "booked": 2,
                              "requested": 2, "ticket_legs": 2,
                              "totalOdds": 3.61,
                              "booked_legs": [booked_leg(l) for l in legs1000],
                              "unmatched": [], "error": None}}}
        codes_doc = {"date": date, "codes": codes_map, "slips": codes_list}
        for name, doc in (("slips.json", slips_doc),
                          ("codes.json", codes_doc),
                          ("booking_%s.json" % date, booking_doc)):
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        return tmp, date

    def _book_verify(self, tmp, date):
        argv = ["run_checklist.py", tmp, "--booking",
                "booking_%s.json" % date]
        with mock.patch.object(sys, "argv", argv):
            run_checklist.main()
        with open(os.path.join(tmp, "checklist.json"),
                  encoding="utf-8") as f:
            result = json.load(f)
        items = {i["id"]: i for i in result.get("items", [])}
        return items.get("book-verify", {})

    def test_duplicate_code_fails_book_verify(self):
        tmp, date = self._run_folder(
            {"99.59 odds": "SHARED1", "1000 odds": "SHARED1"},
            [{"category": "hundred_odds", "code": "SHARED1"},
             {"category": "thousand_odds", "code": "SHARED1"}],
            ["SHARED1", "SHARED1"])
        item = self._book_verify(tmp, date)
        self.assertEqual(item.get("status"), "FAIL")
        self.assertIn("SHARED1", item.get("evidence", ""))
        self.assertIn("two products", item.get("evidence", ""))

    def _make_identical_booking(self, tmp, date, alias=False):
        booking_path = os.path.join(tmp, "booking_%s.json" % date)
        with open(booking_path, encoding="utf-8") as f:
            booking = json.load(f)
        booking["slips"]["thousand_odds"]["booked_legs"] = (
            booking["slips"]["hundred_odds"]["booked_legs"])
        if alias:
            disclosure = (
                "Alias of hundred_odds: identical leg set and same "
                "code SHARED1. This is not a separate category claim.")
            booking["slips"]["hundred_odds"].update({
                "category": "hundred_odds",
                "canonical_category": "hundred_odds",
                "alias_categories": ["thousand_odds"],
                "code_claim": True})
            booking["slips"]["thousand_odds"].update({
                "category": "thousand_odds",
                "alias_of": "hundred_odds",
                "canonical_category": "hundred_odds",
                "code_claim": False,
                "alias_disclosure": disclosure})
        with open(booking_path, "w", encoding="utf-8") as f:
            json.dump(booking, f)
        if alias:
            codes_path = os.path.join(tmp, "codes.json")
            with open(codes_path, encoding="utf-8") as f:
                codes = json.load(f)
            codes["codes"] = {"99.59 odds": "SHARED1"}
            codes["slips"] = [
                {"category": "hundred_odds", "code": "SHARED1",
                 "canonical_category": "hundred_odds",
                 "alias_categories": ["thousand_odds"],
                 "code_claim": True},
                {"category": "thousand_odds", "code": "SHARED1",
                 "status": "alias", "alias_of": "hundred_odds",
                 "canonical_category": "hundred_odds",
                 "code_claim": False, "alias_disclosure": disclosure}]
            with open(codes_path, "w", encoding="utf-8") as f:
                json.dump(codes, f)

    def test_identical_leg_sets_two_claims_fail_book_verify(self):
        tmp, date = self._run_folder(
            {"99.59 odds": "SHARED1", "1000 odds": "SHARED1"},
            [{"category": "hundred_odds", "code": "SHARED1"},
             {"category": "thousand_odds", "code": "SHARED1"}],
            ["SHARED1", "SHARED1"])
        self._make_identical_booking(tmp, date)
        item = self._book_verify(tmp, date)
        self.assertEqual(item.get("status"), "FAIL")
        self.assertIn("never two category claims",
                      item.get("evidence", ""))

    def test_canonical_plus_alias_disclosure_passes_book_verify(self):
        tmp, date = self._run_folder(
            {"99.59 odds": "SHARED1", "1000 odds": "SHARED1"},
            [{"category": "hundred_odds", "code": "SHARED1"},
             {"category": "thousand_odds", "code": "SHARED1"}],
            ["SHARED1", "SHARED1"])
        self._make_identical_booking(tmp, date, alias=True)
        item = self._book_verify(tmp, date)
        self.assertEqual(item.get("status"), "PASS",
                         item.get("evidence"))
        self.assertNotIn("never two category claims",
                         item.get("evidence", ""))

    def test_distinct_codes_pass_book_verify(self):
        tmp, date = self._run_folder(
            {"99.59 odds": "AAA111", "1000 odds": "BBB222"},
            [{"category": "hundred_odds", "code": "AAA111"},
             {"category": "thousand_odds", "code": "BBB222"}],
            ["AAA111", "BBB222"])
        item = self._book_verify(tmp, date)
        self.assertEqual(item.get("status"), "PASS", item.get("evidence"))
        self.assertNotIn("two products", item.get("evidence", ""))

    def test_renamed_slip_resolves_to_its_booking(self):
        # The renamed codes key ("99.59 odds") must resolve to the
        # hundred_odds booking entry — without the slips.json
        # display -> category map it would false-mismatch as
        # "booked slip has no codes.json entry".
        tmp, date = self._run_folder(
            {"99.59 odds": "AAA111", "1000 odds": "BBB222"},
            [{"category": "hundred_odds", "code": "AAA111"},
             {"category": "thousand_odds", "code": "BBB222"}],
            ["AAA111", "BBB222"])
        item = self._book_verify(tmp, date)
        self.assertNotIn("no codes.json entry", item.get("evidence", ""))


if __name__ == "__main__":
    unittest.main()
