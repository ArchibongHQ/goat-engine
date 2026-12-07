#!/usr/bin/env python3
"""Targeted tests: 5 Dec 2026 value fix, slice 3 (slip builder + booking).

Covers FIX_PLAN §5 as approved (D-a A2 tolerance floor, D-b B2
market-level whitelist, D-d Dd1 story flag-only) plus the slips.json
leg-shape fix (defect 2, Phase 4 fix applied in the builder/booker):
- eligibility(): calibrated-edge floor >= -5 (edge floor, not odds)
- eligibility(): cut families + H1 Over 0.5 excluded (Amendment A2:
  only asian_totals + cards_shots_fouls_offsides are cut; 2nd Half
  Over 0.5 is kept as Second Half Goals Over)
- eligibility(): story_disagrees blocks booking until a re-pick is recorded
- lottery books short rather than padding with a below-floor leg
- book_main_slips.pre_e3_recheck(): floor + whitelist re-check before E3,
  zero-kept slip is NOT posted (mocked E3)
- slips.json leg shape: full leg objects on every slip; the booker
  refuses a slips.json that still carries a bare eventId string

Run from the pipeline files dir:
    python3 -m unittest tests.test_value_floor_slips -v
Stdlib only; synthetic verdicts throughout — no live files, no booking.
"""
import copy
import glob
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = "/home/hatch/workspace/daily-runs/2026-12-02"
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402
# The staging TOP-LEVEL booker, loaded by explicit file path: importing
# slip_builder pulls in tier1_ratings, which puts the LIVE files dir
# first on sys.path, so a plain `import book_main_slips` would resolve
# to the live (unedited) copy. The run-folder copy is a stale 2 Dec
# script and is not this slice's file either.
import importlib.util as _ilu  # noqa: E402
_spec = _ilu.spec_from_file_location(
    "book_main_slips_staging",
    os.path.join(STAGE, "book_main_slips.py"))
booker = _ilu.module_from_spec(_spec)  # noqa: E402
_spec.loader.exec_module(booker)  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")
REGEN_TIME = "2026-12-02 08:47:00+01:00"


def make_verdict(i, market="Over/Under", outcome="Over 1.5", odds=1.30,
                 raw_prob=70.0, combined=60.0, edge=5.0, thin=False,
                 early=False, action="KEEP", audit="SUPPORTED",
                 family="totals", story_disagrees=None,
                 story_resolution=None, kickoff="12:00", market_id="5",
                 specifier=""):
    """One synthetic verdict. Top-level fields are the FINAL selection.
    ``edge`` is the recorded calibrated edge (value_edge)."""
    gv = {
        "action": action,
        "agreement": {"agree": True, "distance_pts": 1.0,
                      "evidence": "synthetic", "story_pick": None},
        "evidence_audit": {"verdict": audit, "delta_pts": 0.5,
                           "evidence": "synthetic", "flags": [],
                           "recomputed_prob": raw_prob},
        "reason": "synthetic",
    }
    v = {
        "eventId": f"sr:match:900000{i:02d}",
        "home": f"Home {i}", "away": f"Away {i}",
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": f"2026-12-02 {kickoff}:00+01:00",
        "verdict": "SELECTION", "market": market,
        "market_id": market_id, "specifier": specifier,
        "market_family": family,
        "outcome": outcome, "odds": odds,
        "raw_prob": raw_prob, "combined_score": combined,
        "confidence": 65, "implied_prob": 100.0 / odds,
        "score_breakdown": {"edge": edge, "confidence": 65, "data": 70,
                            "lowvar": 85, "news": 70, "total": combined},
        "value_edge": edge, "thin_data": thin, "early_pass_done": early,
        "pivoted": False, "goal_verifier": gv,
    }
    if story_disagrees is not None:
        v["story_disagrees"] = story_disagrees
    if story_resolution is not None:
        v["story_resolution"] = story_resolution
    return v


class TestValueFloor(unittest.TestCase):
    def test_boundary_minus_5_is_eligible(self):
        ok, reason = slip_builder.eligibility(make_verdict(1, edge=-5.0), {})
        self.assertTrue(ok)
        self.assertEqual(reason, "eligible")

    def test_below_minus_5_is_ineligible(self):
        ok, reason = slip_builder.eligibility(make_verdict(1, edge=-5.1), {})
        self.assertFalse(ok)
        self.assertEqual(reason, "value_floor:-5.1<-5.0")

    def test_deeply_negative_dc_leg_is_ineligible(self):
        # The 1.01 DC legs the fix targets: calibrated edge -17 to -23.
        ok, reason = slip_builder.eligibility(
            make_verdict(1, market="Double Chance", outcome="1X",
                         odds=1.01, edge=-17.0, family="double_chance"), {})
        self.assertFalse(ok)
        self.assertTrue(reason.startswith("value_floor:"))

    def test_positive_edge_is_eligible(self):
        ok, _ = slip_builder.eligibility(make_verdict(1, edge=3.0), {})
        self.assertTrue(ok)

    def test_raw_edge_is_never_the_gate(self):
        # A leg with terrible raw edge but a calibrated edge above the
        # floor is eligible: the old F7 raw-edge gate is NOT restored.
        v = make_verdict(1, edge=-4.0)
        v["raw_edge"] = -40.0
        ok, reason = slip_builder.eligibility(v, {})
        self.assertTrue(ok)
        self.assertEqual(reason, "eligible")

    def test_missing_edge_falls_back_to_recorded_fields(self):
        # No value_edge, but confidence/implied recompute to -4.9.
        v = make_verdict(1, edge=5.0)
        del v["value_edge"]
        v["confidence"] = 72.0
        v["implied_prob"] = 76.9
        ok, _ = slip_builder.eligibility(v, {})
        self.assertTrue(ok)
        # Same fields recomputing to -6.9: ineligible.
        v["confidence"] = 70.0
        ok, reason = slip_builder.eligibility(v, {})
        self.assertFalse(ok)
        self.assertTrue(reason.startswith("value_floor:"))

    def test_missing_edge_with_no_fields_fails_closed(self):
        v = make_verdict(1, edge=5.0)
        del v["value_edge"]
        del v["confidence"]
        del v["implied_prob"]
        ok, reason = slip_builder.eligibility(v, {})
        self.assertFalse(ok)
        self.assertEqual(reason, "no_calibrated_edge")

    def test_floor_is_config_overridable(self):
        cfg = {"global": {"eligibility": {"value_floor": 0.0}}}
        ok, _ = slip_builder.eligibility(make_verdict(1, edge=-1.0), cfg)
        self.assertFalse(ok)
        ok, _ = slip_builder.eligibility(make_verdict(1, edge=0.0), cfg)
        self.assertTrue(ok)

    def test_audit_failure_keeps_its_own_reason(self):
        # A leg failing Q2/Q1 keeps its audit reason; the floor does
        # not mask it.
        ok, reason = slip_builder.eligibility(
            make_verdict(1, edge=-20.0, audit="NOT_SUPPORTED"), {})
        self.assertFalse(ok)
        self.assertEqual(reason, "audit_NOT_SUPPORTED")
        ok, reason = slip_builder.eligibility(
            make_verdict(1, edge=-20.0, action="KEEP_LABELLED"), {})
        self.assertFalse(ok)
        self.assertTrue(reason.startswith("keep_labelled:"))


class TestWhitelist(unittest.TestCase):
    # Amendment A2 (5 Dec 2026): only these two keys are cut.
    CUT = ["asian_totals", "cards_shots_fouls_offsides"]

    def test_each_cut_family_is_ineligible(self):
        for fam in self.CUT:
            with self.subTest(family=fam):
                ok, reason = slip_builder.eligibility(
                    make_verdict(1, family=fam, edge=5.0), {})
                self.assertFalse(ok)
                self.assertEqual(reason, "cut_family:%s" % fam)

    def test_whitelisted_families_are_eligible(self):
        kept = ["1x2", "double_chance", "draw_no_bet", "totals",
                "asian_handicap", "result_and_totals", "both_halves",
                "to_qualify", "goal_bounds", "corners", "halves",
                "team_totals", "btts", "handicap_3way",
                "second_half_goals", "excluded_number_of_goals"]
        for fam in kept:
            with self.subTest(family=fam):
                ok, reason = slip_builder.eligibility(
                    make_verdict(1, family=fam, edge=5.0), {})
                self.assertTrue(ok, (fam, reason))

    def test_h1_over_0_5_is_cut(self):
        # Amendment A2: only the 1st-half MATCH-TOTAL Over 0.5 leg is
        # cut. Review F9 (5 Dec 2026): the first-half TEAM-total Over
        # 0.5 leg ("1st Half - Home O/U") is KEPT — the builder used
        # to cut any "1st Half" market with outcome Over 0.5.
        ok, reason = slip_builder.eligibility(
            make_verdict(1, market="1st Half - Over/Under",
                         outcome="Over 0.5", family="halves", edge=5.0),
            {})
        self.assertFalse(ok)
        self.assertEqual(reason, "cut_halves_over_0_5")

    def test_h1_team_total_over_0_5_is_kept(self):
        # Review F9 (5 Dec 2026): first-half team-total Over 0.5 is
        # kept (family team_totals), agreeing with goat_merge.
        ok, reason = slip_builder.eligibility(
            make_verdict(1, market="1st Half - Home O/U",
                         outcome="Over 0.5", family="halves", edge=5.0),
            {})
        self.assertTrue(ok, reason)
        self.assertEqual(reason, "eligible")

    def test_h2_over_0_5_is_kept(self):
        # Amendment A2: 2nd Half Over 0.5 is kept (Second Half Goals
        # Over, key second_half_goals) — eligible even with a halves
        # family label, because the cut reads the market, not the label.
        cases = [
            ("2nd Half - Total", "Over 0.5"),
            ("2nd Half - Away Team Total", "Over 0.5"),
        ]
        for market, outcome in cases:
            with self.subTest(market=market):
                ok, reason = slip_builder.eligibility(
                    make_verdict(1, market=market, outcome=outcome,
                                 family="halves", edge=5.0), {})
                self.assertTrue(ok, (market, reason))

    def test_h1_cut_needs_no_family_label(self):
        # A null-family 1st-half total leg is still cut: the rule reads
        # market + outcome, not the family field.
        v = make_verdict(1, market="1st Half - Over/Under",
                         outcome="Over 0.5", family="halves", edge=5.0)
        v["market_family"] = None
        ok, reason = slip_builder.eligibility(v, {})
        self.assertFalse(ok)
        self.assertEqual(reason, "cut_halves_over_0_5")

    def test_win_either_half_and_2nd_half_dc_survive(self):
        ok, _ = slip_builder.eligibility(
            make_verdict(1, market="Home To Win Either Half",
                         outcome="Yes", family="halves", edge=5.0), {})
        self.assertTrue(ok)
        ok, _ = slip_builder.eligibility(
            make_verdict(1, market="2nd Half - Double Chance",
                         outcome="1X", family="halves", edge=5.0), {})
        self.assertTrue(ok)

    def test_missing_family_is_not_a_cut_family(self):
        # The null-family defect belongs to the merge/validator; a
        # missing label is not itself a cut family.
        v = make_verdict(1, family="totals", edge=5.0)
        del v["market_family"]
        ok, reason = slip_builder.eligibility(v, {})
        self.assertTrue(ok, reason)

    def test_pool_filter_drops_cut_legs_defence_in_depth(self):
        cfg = slip_builder.load_config(CONFIG)
        cat = {"build": {"pool": "eligible", "family": "goals"}}
        good = make_verdict(1, edge=5.0)
        cut = make_verdict(2, market="Asian Total", outcome="Over 2.5",
                           family="asian_totals", edge=5.0)
        pool = slip_builder._filtered_pool(cat, [good, cut], cfg)
        self.assertEqual([v["eventId"] for v in pool],
                         [good["eventId"]])


class TestStoryBlock(unittest.TestCase):
    def test_unresolved_disagreement_blocks_booking(self):
        ok, reason = slip_builder.eligibility(
            make_verdict(1, story_disagrees=True), {})
        self.assertFalse(ok)
        self.assertEqual(reason, "story_disagrees_unresolved")

    def test_engine_stands_releases_the_block(self):
        ok, reason = slip_builder.eligibility(
            make_verdict(1, story_disagrees=True,
                         story_resolution="engine_stands: story pick "
                         "is a stale 1.38x price"), {})
        self.assertTrue(ok, reason)
        self.assertEqual(reason, "eligible")

    def test_moved_to_story_releases_the_block(self):
        ok, reason = slip_builder.eligibility(
            make_verdict(1, story_disagrees=True,
                         story_resolution="moved_to_story"), {})
        self.assertTrue(ok, reason)

    def test_unrecognised_resolution_fails_closed(self):
        ok, reason = slip_builder.eligibility(
            make_verdict(1, story_disagrees=True,
                         story_resolution="pending"), {})
        self.assertFalse(ok)
        self.assertEqual(reason, "story_resolution_unrecognised:pending")

    def test_no_flag_means_no_block(self):
        ok, _ = slip_builder.eligibility(
            make_verdict(1, story_disagrees=False), {})
        self.assertTrue(ok)
        ok, _ = slip_builder.eligibility(make_verdict(1), {})
        self.assertTrue(ok)


class TestLotteryBooksShort(unittest.TestCase):
    def test_lottery_excludes_below_floor_legs_and_books_short(self):
        cfg = slip_builder.load_config(CONFIG)
        verdicts = []
        for i in range(1, 36):
            # 35 eligible goals legs, ranked by combined score.
            verdicts.append(make_verdict(i, combined=100.0 - i, edge=5.0))
        for i in range(36, 46):
            # 10 goals legs below the floor: never padding, even
            # though the lottery quota is 40.
            verdicts.append(make_verdict(i, combined=100.0 - i, edge=-12.0))
        built = slip_builder.build_slips(verdicts, None, cfg)
        lottery = built["lottery_ticket"]
        self.assertEqual(len(lottery["legs"]), 35)
        self.assertTrue(all((v.get("value_edge") or 0) >= -5
                            for v in lottery["legs"]))
        self.assertIn("books short", lottery["shortfall"])
        self.assertIn("35 of 40", lottery["shortfall"])


class TestLegShape(unittest.TestCase):
    def test_projection_matches_phase4_fix(self):
        # The builder's leg_object must be the Phase 4 defect-2
        # projection, never drifted: same fields, same values.
        import build_report  # noqa: E402  (staging copy, fixed)
        self.assertEqual(slip_builder.LEG_FIELDS,
                         build_report._LEG_FIELDS)
        v = make_verdict(1, edge=5.0)
        self.assertEqual(slip_builder.leg_object(v),
                         build_report._leg_object(v))

    def test_slips_document_carries_full_objects_on_every_slip(self):
        cfg = slip_builder.load_config(CONFIG)
        verdicts = [make_verdict(i, combined=100.0 - i, edge=5.0)
                    for i in range(1, 13)]
        # Two early-pass legs so Overnight is present too.
        verdicts += [make_verdict(20 + i, combined=90.0 - i, edge=5.0,
                                  early=True) for i in range(1, 3)]
        built = slip_builder.build_slips(verdicts, None, cfg)
        doc = slip_builder.slips_document(
            built, display=slip_builder.display_map(cfg))
        self.assertEqual(len(doc["slips"]), 11)
        for slip in doc["slips"]:
            for leg in slip["legs"]:
                self.assertIsInstance(leg, dict, slip["name"])
                self.assertIn("eventId", leg)
                self.assertIn("market", leg)
                self.assertIn("odds", leg)


class TestPreE3Recheck(unittest.TestCase):
    def _by_key(self, verdicts):
        return {booker._leg_key(v): v for v in verdicts}

    def test_drops_below_floor_and_cut_family_keeps_good(self):
        cfg = {}
        good = make_verdict(1, edge=5.0)
        bad_edge = make_verdict(2, edge=-12.0)
        bad_fam = make_verdict(3, family="asian_totals", edge=5.0)
        legs = [good, bad_edge, bad_fam]
        kept, dropped, skipped = booker.pre_e3_recheck(
            legs, self._by_key(legs), cfg)
        self.assertEqual([v["eventId"] for v in kept],
                         [good["eventId"]])
        self.assertEqual(
            sorted(d["reason"] for d in dropped),
            sorted(["value_floor:-12.0<-5.0", "cut_family:asian_totals"]))
        self.assertEqual(skipped, [])

    def test_synthetic_tier1_leg_is_skipped_not_dropped(self):
        cfg = {}
        synth = make_verdict(1, edge=5.0)
        synth["sourced_from"] = "tier1_calibrated_pool"
        synth["market"] = "Over/Under"
        synth["market_id"] = "18"
        synth["specifier"] = "total=1.5"
        # No journaled verdict carries the synthetic line's key.
        kept, dropped, skipped = booker.pre_e3_recheck(
            [synth], {}, cfg)
        self.assertEqual(kept, [synth])
        self.assertEqual(dropped, [])
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0]["reason"], "synthetic_tier1_skipped")

    def test_non_synthetic_leg_with_no_journaled_verdict_is_dropped(self):
        cfg = {}
        leg = make_verdict(1, edge=5.0)
        kept, dropped, skipped = booker.pre_e3_recheck([leg], {}, cfg)
        self.assertEqual(kept, [])
        self.assertEqual([d["reason"] for d in dropped],
                         ["no_journaled_verdict"])
        self.assertEqual(skipped, [])

    def test_identity_keying_not_event_id_only(self):
        # Same fixture, two markets: the re-check must judge the leg's
        # own journaled verdict, not the fixture's other market.
        cfg = {}
        pick = make_verdict(1, market="1X2", outcome="Home", odds=2.00,
                            market_id="5", specifier="", edge=5.0)
        line = make_verdict(1, market="Over/Under", outcome="Over 1.5",
                            odds=1.30, market_id="18",
                            specifier="total=1.5", edge=-12.0)
        # Only the 1X2 pick is journaled; the Over 1.5 line is not.
        kept, dropped, _ = booker.pre_e3_recheck(
            [pick, line], self._by_key([pick]), cfg)
        self.assertEqual([v["market"] for v in kept], ["1X2"])
        self.assertEqual(len(dropped), 1)
        self.assertEqual(dropped[0]["market"], "Over/Under")


class TestVerifyRefusesBareStrings(unittest.TestCase):
    def test_bare_string_leg_fails_verification(self):
        cfg = slip_builder.load_config(CONFIG)
        display = slip_builder.display_map(cfg)
        leg = make_verdict(1, edge=5.0)
        cats = {"defensible_10": [leg]}
        doc = {"slips": [{"name": "Defensible 10",
                          "legs": [leg["eventId"]]}]}
        ok, lines = booker.verify_against_slips(
            cats, doc, display, never_rebook=set())
        self.assertFalse(ok)
        self.assertTrue(any("bare" in line for line in lines))

    def test_full_object_legs_pass_verification(self):
        cfg = slip_builder.load_config(CONFIG)
        display = slip_builder.display_map(cfg)
        leg = make_verdict(1, edge=5.0)
        cats = {"defensible_10": [leg]}
        doc = {"slips": [{"name": "Defensible 10",
                          "legs": [slip_builder.leg_object(leg)]}]}
        ok, lines = booker.verify_against_slips(
            cats, doc, display, never_rebook=set())
        self.assertTrue(ok, lines)


def fake_selection(x, _cache=None):
    return {
        "eventId": x["eventId"], "gameId": "1", "marketId": "5",
        "specifier": x.get("specifier") or "", "outcomeId": "1",
        "odds": float(x["odds"]), "_match": f"{x['home']} v {x['away']}",
        "_market": x["market"], "_outcome": x["outcome"],
        "_analysed_odds": x["odds"],
    }, None


def fake_create_code(selections):
    return {"code": "FAKE01", "loadUrl": "https://example.invalid/FAKE01",
            "ticket_legs": len(selections)}, {"bizCode": 10000}


class TestZeroKeptSlipIsNotPosted(unittest.TestCase):
    """End-to-end (mocked E3): when the pre-E3 re-check drops every leg
    of every slip, no E3 POST is made for any slip. The drop is forced
    by wrapping the real pre_e3_recheck — the builder already excludes
    below-floor legs, so a natural drift cannot be staged through the
    rebuild (verify_against_slips would fail first); the wrapper
    simulates the drift the re-check guards against."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="slice3-book-")
        verdicts = [make_verdict(i, combined=100.0 - i, edge=5.0)
                    for i in range(1, 4)]
        with open(os.path.join(self.tmp, "verdicts.json"), "w") as f:
            json.dump({"verdicts": verdicts}, f)
        shutil.copy(os.path.join(RUN, "early_codes.json"),
                    os.path.join(self.tmp, "early_codes.json"))
        # slips.json built in the booker's own pinned context, so the
        # rebuild reproduces it leg-for-leg.
        self._honesty_orig = slip_builder._HONESTY_AVAILABLE
        self._ranker_orig = slip_builder.RANKERS.get("edge_winsorized")
        slip_builder._HONESTY_AVAILABLE = False
        slip_builder.RANKERS["edge_winsorized"] = slip_builder._rank_edge
        try:
            cfg = slip_builder.load_config(CONFIG)
            built = slip_builder.build_slips(verdicts, None, cfg)
            doc = slip_builder.slips_document(
                built, display=slip_builder.display_map(cfg))
            with open(os.path.join(self.tmp, "slips.json"), "w") as f:
                json.dump(doc, f)
            with open(os.path.join(self.tmp, "slips.json"), "rb") as f:
                import hashlib
                self.md5 = hashlib.md5(f.read()).hexdigest()
        finally:
            slip_builder._HONESTY_AVAILABLE = self._honesty_orig
            slip_builder.RANKERS["edge_winsorized"] = self._ranker_orig
        self.journal = os.path.join(self.tmp, "journal.json")
        self.out_dir = os.path.join(self.tmp, "out")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_no_e3_call_when_every_leg_is_dropped(self):
        argv = ["book_main_slips.py", "--book", "--run-dir", self.tmp,
                "--config", CONFIG,
                "--journal", self.journal, "--out-dir", self.out_dir]
        real_recheck = booker.pre_e3_recheck

        def drop_all(legs, verdicts_by_key, cfg):
            kept, dropped, skipped = real_recheck(
                legs, verdicts_by_key, cfg)
            forced = [{"eventId": x.get("eventId"),
                       "match": f"{x.get('home')} v {x.get('away')}",
                       "market": x.get("market"),
                       "outcome": x.get("outcome"),
                       "reason": "test-forced-drop"} for x in kept]
            return [], dropped + forced, skipped

        # main() forces the same pinned context on the builder; save
        # and restore it so later tests see the normal ranking.
        honesty_orig = slip_builder._HONESTY_AVAILABLE
        ranker_orig = slip_builder.RANKERS.get("edge_winsorized")
        try:
            with mock.patch.object(booker, "SLIPS_JSON_MD5", self.md5), \
                 mock.patch.object(booker, "pre_e3_recheck",
                                   side_effect=drop_all), \
                 mock.patch.object(booker, "bind_live",
                                   side_effect=fake_selection), \
                 mock.patch.object(booker, "create_code",
                                   side_effect=fake_create_code) as created, \
                 mock.patch.object(sys, "argv", argv), \
                 mock.patch("time.sleep"):
                rc = booker.main()
        finally:
            slip_builder._HONESTY_AVAILABLE = honesty_orig
            slip_builder.RANKERS["edge_winsorized"] = ranker_orig
        self.assertEqual(rc, 0)
        # No E3 POST for any slip (or single): zero kept everywhere.
        created.assert_not_called()
        logs = glob.glob(os.path.join(self.out_dir, "booking_*.json"))
        self.assertEqual(len(logs), 1)
        log = json.load(open(logs[0]))
        for name, entry in log["slips"].items():
            if name == "overnight":
                continue
            self.assertIsNone(entry["code"], name)
            if entry["requested"] > 0:
                # A non-empty slip emptied by the re-check: not posted.
                self.assertIn("no legs after pre-E3", entry["error"], name)
            else:
                # An already-empty slip takes the pre-existing path.
                self.assertIn("no picks could be mapped",
                              entry["error"], name)
        # No journal file at all: the journal is only written when a
        # code is minted, and none was.
        self.assertFalse(os.path.exists(self.journal))


if __name__ == "__main__":
    unittest.main()
