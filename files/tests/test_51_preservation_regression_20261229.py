"""Explicit 51-slip preservation regression, addendum item 3, 29 Dec 2026.

Seven behaviours pinned on both hosts:
1. adopted 51 preserved (25 native, 13 core, 8 optional, 5 Best 40),
   additive only, no quotas/padding, thin ships short, identical
   sets alias one code, Feeling Lucky separate;
2. clean floor boundary: at minus 21.8 percent stays clean; below
   the floor the leg routes to Lottery only, labelled and
   penalty-ranked there;
3. signed-final: Arbiter signs one engine pick, Oracle No bet plus
   a GOAT pick signs GOAT, downstream never watchlists, splits or
   erases it;
4. overlap is reported, never a cap that deletes legs;
5. every offered market is considered, including shots on target;
   selected legs book and reload exact or carry a named exception;
6. NONSENIOR drift: Senior over Junior same day holds, and odds
   drift alone never prevents booking an open selected market at
   the current price;
7. market rules: never Under or GG-No, GG-Yes only, Both Halves
   Under 1.5 No allowed and Yes banned with the line printed in
   the label, max 50 legs per slip, no odds ceiling/floor selection.

Clause 2 follows Peter's 29 Dec 2026 decision: clean slips admit
lower-bound expected value down to minus 21.8 percent inclusive;
below that routes to Lottery only, subject to the Lottery fence,
with the label and ranking penalty printing there. The
already-booked Overnight record keeps its label-only exception.
"""
import copy
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

if sys.platform == "win32":
    _fcntl = types.ModuleType("fcntl")
    _fcntl.LOCK_EX = 2
    _fcntl.LOCK_NB = 4
    _fcntl.LOCK_UN = 8
    _fcntl.flock = lambda fd, op: None
    sys.modules.setdefault("fcntl", _fcntl)

import arbiter_card  # noqa: E402
import arbiter_live  # noqa: E402
import arbiter_slips  # noqa: E402
import book_feeling_lucky  # noqa: E402
import booking_delivery_caller  # noqa: E402
import booking_journal  # noqa: E402
import build_report  # noqa: E402
import leg_parity  # noqa: E402
import market_register as mr  # noqa: E402
import oracle_native_caller as caller  # noqa: E402
import oracle_native_booking as native_booking  # noqa: E402
import slip_builder  # noqa: E402
import slip_gate  # noqa: E402

CONFIG = os.path.join(FILES, "slips_config.json")
NOW = 1797762000


# --------------------------------------------------------------- helpers

def parity_leg(event="e1", lb_ev=-0.30, odds=1.80, **over):
    row = {
        "eventId": event, "home": "Home", "away": "Away",
        "market": "Over/Under", "outcome": "Over 1.5",
        "specifier": "total=1.5", "market_id": "18",
        "odds": odds, "lb_ev": lb_ev, "lb_chance": 0.40,
        "lb_basis": leg_parity.LB_BASIS, "ev_value": -10.0,
        "confidence": 55.0, "c_hat": 55.0,
        "confidence_calibrated": 55.0, "implied_prob": 52.0,
        "thin_data": False, "kickoff_wat": "2026-12-24 20:00",
        "combined_score": 50.0, "value_edge": 3.0,
        "raw_prob": 55.0,
    }
    row.update(over)
    return row


def oracle_leg(i=1, market="Draw No Bet", spec="", outcome="Home",
               odds=1.50):
    return {
        "eventId": "sr:match:%d" % i,
        "fixture": "H%d v A%d" % (i, i),
        "home": "H%d" % i, "away": "A%d" % i,
        "key": "%s|%s|%s" % (market, spec, outcome),
        "odds": odds,
        "book_as": {"market_name": market, "specifier": spec,
                    "selection_desc": outcome},
        "booking_identity": {"market_name": market,
                             "specifier": spec,
                             "selection_desc": outcome},
    }


def oracle_entry(category, legs, name=None):
    # Genuine native entries always carry a state label.
    # A bookable entry carries booking_eligible true from
    # the builder; false beside bookable refuses since
    # 2 Jan 2027 review.
    return {"category": category, "name": name or category,
            "state": "bookable",
            "legs": list(legs), "combined_odds": None,
            "empty_reason": None, "booked_surface": False,
            "booking_eligible": True}


def reload_leg(item, odds=None, outcome=None, specifier=None):
    book = item["book_as"]
    return {"eventId": item["eventId"],
            "market": book["market_name"],
            "specifier": (book["specifier"] if specifier is None
                          else specifier),
            "outcome": outcome or book["selection_desc"],
            "odds": item["odds"] if odds is None else odds}


def share_read(legs):
    selections, outcomes = [], {}
    for index, item in enumerate(legs):
        eid = item["eventId"]
        mid = str(100 + index)
        oid = "1"
        spec = item["book_as"]["specifier"]
        selections.append({"eventId": eid, "marketId": mid,
                           "specifier": spec, "outcomeId": oid})
        ev = outcomes.setdefault(eid, {"eventId": eid, "markets": []})
        ev["markets"].append({
            "id": mid, "name": item["book_as"]["market_name"],
            "specifier": spec,
            "outcomes": [{"id": oid,
                          "desc": item["book_as"]["selection_desc"],
                          "odds": str(item["odds"])}]})
    return {"bizCode": 10000, "data": {
        "ticket": {"selections": selections},
        "outcomes": list(outcomes.values())}}


def pick(event_id, market="Over/Under", outcome="Over 1.5",
         odds=1.30, lower_bound_ev=-0.30, **extra):
    row = {
        "event_id": event_id, "eventId": event_id,
        "market": market, "specifier": "total=1.5",
        "outcome": outcome, "odds": odds,
        "probability": 0.72, "raw_probability": 0.72,
        "implied_prob": 0.65, "lower_bound_ev": lower_bound_ev,
        "confidence": 72.0, "lb_ev": lower_bound_ev,
        "thin_data": False, "source": "arbiter_final",
        "chosen_engine": "goat", "kickoff_wat": "2026-12-29 20:00",
        "market_family": "totals", "family": "totals",
    }
    row.update(extra)
    return row


def nonsenior_verdict(i, league="Premier League", home=None, away=None,
                      data=70, combined=60.0):
    return {
        "eventId": "sr:match:900000%02d" % i,
        "home": home or "Home %d" % i,
        "away": away or "Away %d" % i,
        "league": league, "level": "Senior",
        "kickoff_wat": "2026-12-29 20:00+01:00",
        "verdict": "SELECTION", "market": "Over/Under",
        "outcome": "Over 1.5", "odds": 1.30, "raw_prob": 70.0,
        "combined_score": combined, "confidence": 92, "c_hat": 92.0,
        "lb_ev": 0.05, "implied_prob": 100.0 / 1.30,
        "ev_value": round(92.0 * 1.30 - 100.0, 1),
        "score_breakdown": {"edge": 5.0, "confidence": 65,
                            "data": data, "lowvar": 85, "news": 70,
                            "total": combined},
        "value_edge": round(92.0 - 100.0 / 1.30, 2),
        "odds_age_hours": 1.0, "thin_data": False,
        "early_pass_done": False, "pivoted": False,
        "specifier": "total=1.5",
        "goal_verifier": {
            "action": "KEEP",
            "agreement": {"agree": True, "distance_pts": 1.0,
                          "evidence": "synthetic", "story_pick": None},
            "evidence_audit": {
                "verdict": "SUPPORTED", "delta_pts": 0.5,
                "evidence": "synthetic", "flags": [],
                "recomputed_prob": 70.0,
                "audited_market": "Over/Under",
                "audited_specifier": "total=1.5",
                "audited_outcome": "Over 1.5",
                "audited_odds": 1.30},
            "reason": "no strong disagreement", "swap": None,
        },
    }


def live_packet():
    return arbiter_card.make_bucket_packet([{
        "event_id": "sr:1", "kickoff": "2026-12-20T15:00:00+01:00",
        "home": "Home FC", "away": "Away FC",
        "evidence_ids": ["ev1", "ev2"],
        "raw_markets": [
            {"market_name": "Over/Under", "specifier": "total=2.5",
             "outcomes": [{"outcome": "Over", "odds": 2.10},
                          {"outcome": "Under", "odds": 1.70}]},
            {"market_name": "Both Teams To Score", "specifier": "",
             "outcomes": [{"outcome": "Yes", "odds": 1.85},
                          {"outcome": "No", "odds": 1.90}]},
        ]}], "2026-12-20T06:00:00+01:00")


def live_card(p, engine="goat", **over):
    out = {
        "engine": engine, "event_id": "sr:1",
        "bucket_hash": p["bucket_hash"], "decision": "pick",
        "leg": {"market_name": "Over/Under", "specifier": "total=2.5",
                "outcome": "Over"},
        "odds": 2.10, "probability": 0.55,
        "rationale": "Both teams score often and concede often.",
        "coverage": {"form": 0.9, "lineups": 0.5},
        "gates": {"identity": True, "fresh_audit": True},
        "market_manifest": [
            {"market_name": "Over/Under", "specifier": "total=2.5",
             "disposition": "priced_selectable", "reason": "aligned"},
            {"market_name": "Both Teams To Score", "specifier": "",
             "disposition": "priced_not_selected", "reason": "weaker"},
        ],
        "core": {
            "engine_version": "live-1", "odds_age_s": 60,
            "raw_probability": 0.56, "story_code": "goals",
            "story_alignment": 0.9, "coherence": 0.9,
            "honesty_prior": 0.9, "pick_stable": True,
            "evidence_ids": ["ev1"],
            "audit": {"status": "SUPPORTED", "ts": NOW - 60},
            "lower_bound_ev": 0.02, "slip_score": 80,
        },
    }
    out.update(over)
    return out


class Adopted51Preserved(unittest.TestCase):
    def test_contract_is_25_13_8_5_and_additive_only(self):
        contract = build_report.REPORT51_CONTRACT
        self.assertEqual(len(contract), 51)
        layers = [row[2] for row in contract]
        self.assertEqual(layers.count("oracle_native"), 25)
        self.assertEqual(layers.count("goat_core"), 13)
        self.assertEqual(layers.count("goat_optional"), 8)
        self.assertEqual(layers.count("best_40"), 5)
        self.assertEqual(len({row[0] for row in contract}), 51)
        self.assertNotIn("featured12", {row[0] for row in contract})
        self.assertNotIn("feeling_lucky", {row[0] for row in contract})
        self.assertNotIn("Feeling Lucky", {row[1] for row in contract})
        # Additive: supplied adopted legs are preserved in their row
        # and missing rows are filled empty, never padded or removed.
        supplied = {
            "category": "three_odds", "name": "3 odds",
            "legs": [{"eventId": "a"}, {"eventId": "b"},
                     {"eventId": "c"}],
            "leg_summaries": ["A", "B", "C"], "hit_rate": 0.3,
            "combined_odds": 3.2, "empty_reason": None, "note": ""}
        rows = build_report.ensure_report51_slips([supplied])
        self.assertEqual(len(rows), 51)
        three = next(r for r in rows if r.get("category") == "three_odds")
        self.assertEqual([l["eventId"] for l in three["legs"]],
                         ["a", "b", "c"])
        self.assertEqual(sum(1 for r in rows if r.get("legs")), 1)

    def test_no_quota_no_padding_thin_ships_short(self):
        built = arbiter_slips.build_slips([pick("ev1"), pick("ev2")])
        steady = next(s for s in built if s["key"] == "steady_5")
        self.assertEqual(len(steady["legs"]), 2)
        self.assertTrue(steady["ships_short"])
        empty = arbiter_slips.build_slips([])
        self.assertTrue(all(not s["legs"] for s in empty))
        self.assertTrue(all(s["ships_short"] or not s["legs"]
                            for s in empty))

    def test_identical_leg_sets_alias_one_code(self):
        specials = [
            oracle_leg(10, "Shots On Target", "total=0.5",
                       "Over 0.5", 2.00),
            oracle_leg(11, "Draw No Bet", "", "Home", 1.40),
        ]
        minted = []
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "journal.json")
            result = caller.book_native_entries(
                [oracle_entry("STATS_SHOTS", specials),
                 oracle_entry("STATS_BEST", specials)],
                path,
                mint=lambda legs, cat: minted.append(cat) or {
                    "code": "SPCL12", "loadUrl": None},
                reload=lambda code: share_read(list(reversed(specials))))
        self.assertEqual(minted, ["STATS_SHOTS"])
        by = {r["category"]: r for r in result["rows"]}
        self.assertEqual(by["STATS_SHOTS"]["decision"], "booked")
        self.assertEqual(by["STATS_BEST"]["decision"], "alias")
        self.assertEqual(by["STATS_BEST"]["alias_of"],
                         "STATS_SHOTS")
        self.assertEqual(by["STATS_BEST"]["code"], "SPCL12")

    def test_feeling_lucky_is_separate(self):
        self.assertEqual(book_feeling_lucky.SLIP_NAME, "feeling_lucky")
        self.assertNotIn("feeling_lucky",
                         {row[0] for row in build_report.REPORT51_CONTRACT})
        self.assertEqual(booking_journal.safe_category_label(
            "feeling_lucky"), "feeling_lucky")
        with open(os.path.join(FILES, "book_feeling_lucky.py"),
                  encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("feeling_lucky_journal.json", src)
        self.assertIn("feeling_lucky_code.json", src)


class CleanFloorBoundary(unittest.TestCase):
    def test_minus_21_8_stays_clean_below_routes_lottery_only(self):
        at = parity_leg(lb_ev=-0.218)
        self.assertFalse(leg_parity.below_clean_floor(at))
        self.assertEqual(leg_parity.clean_floor_penalty_pts(at), 0.0)
        self.assertIsNone(
            leg_parity.lottery_label("steady_5", [at]))
        self.assertTrue(leg_parity.clean_lb_ok("steady_5", at))
        self.assertTrue(leg_parity.slip_admission_ok("steady_5", at))
        self.assertNotIn(
            "below_clean_floor_lottery_only",
            leg_parity.admission_reasons("steady_5", at))

        below = parity_leg(lb_ev=-0.30)
        self.assertTrue(leg_parity.below_clean_floor(below))
        self.assertGreater(
            leg_parity.clean_floor_penalty_pts(below), 0.0)
        # Peter, 29 Dec 2026: below minus 21.8 percent is refused
        # on clean categories by name and admitted on Lottery
        # subject to its fence, labelled and penalty-ranked there.
        self.assertFalse(leg_parity.clean_lb_ok("steady_5", below))
        self.assertFalse(
            leg_parity.slip_admission_ok("steady_5", below))
        self.assertIn(
            "below_clean_floor_lottery_only",
            leg_parity.admission_reasons("steady_5", below))
        self.assertTrue(leg_parity.clean_lb_ok(
            "lottery_ticket", below))
        self.assertTrue(leg_parity.slip_admission_ok(
            "lottery_ticket", below))
        self.assertNotIn(
            "below_clean_floor_lottery_only",
            leg_parity.admission_reasons("lottery_ticket", below))
        # The Lottery fence still binds: below its own floor the
        # leg is refused there too, by the fence name.
        too_low = parity_leg(lb_ev=-0.40)
        self.assertFalse(leg_parity.slip_admission_ok(
            "lottery_ticket", too_low))
        self.assertIn(
            "lottery_lb_ev_below_floor",
            leg_parity.admission_reasons("lottery_ticket", too_low))
        # Already-booked Overnight keeps its label-only exception;
        # a fresh Overnight leg is a clean category.
        booked = parity_leg(lb_ev=-0.30, early_pass_done=True)
        self.assertTrue(leg_parity.clean_lb_ok("overnight", booked))
        self.assertTrue(
            leg_parity.slip_admission_ok("overnight", booked))
        self.assertFalse(
            leg_parity.slip_admission_ok("overnight", below))
        lottery = leg_parity.lottery_label("lottery_ticket", [below])
        self.assertIn("Lottery ticket", lottery)
        self.assertIn("cautious value margin below", lottery)
        pool = slip_builder._clean_pool(
            "steady_5", [below, parity_leg("e2", -0.10)])
        self.assertEqual(len(pool), 1)
        self.assertFalse(any(row.get("below_clean_floor")
                             for row in pool))


class SignedFinalIntact(unittest.TestCase):
    def test_oracle_no_bet_plus_goat_signs_goat_and_guard_holds(self):
        p = live_packet()
        oracle = live_card(
            p, "oracle", decision="no_bet", leg=None, odds=None,
            probability=None, no_bet_reason="thin_data")
        out = arbiter_live.run_live({
            "packet": p, "goat_cards": [live_card(p, "goat")],
            "oracle_cards": [oracle], "now_ts": NOW, "booking_ts": NOW,
            "board_id": "2026-12-20-live"})
        fixture = out["fixtures"][0]
        final = fixture["final_pick"]
        verdict = fixture["record"]
        self.assertEqual(final["source"], "arbiter_final")
        self.assertEqual(final["chosen_engine"], "goat")
        self.assertEqual(verdict["chosen_engine"], "goat")
        self.assertEqual(verdict["taxonomy"], "no_bet_vs_pick")
        self.assertTrue(any(
            leg.get("eventId") == final["event_id"]
            or leg.get("event_id") == final["event_id"]
            for s in out["slips"] for leg in s.get("legs") or []))
        exact = {"eventId": final["event_id"],
                 "market": final["market"],
                 "specifier": final["specifier"],
                 "outcome": final["outcome"], "odds": final["odds"]}
        signed_verdict = dict(final, arbiter_final=True)
        report = booking_delivery_caller.guard_signed_final(
            [exact], [signed_verdict])
        self.assertTrue(report["ok"])
        self.assertEqual(report["signed_finals"], 1)
        bad_variants = [
            ("watchlisted", [dict(exact, watchlisted=True)]),
            ("split", [exact, dict(exact)]),
            ("erased", []),
        ]
        for label, legs in bad_variants:
            with self.subTest(label=label):
                with self.assertRaises(
                        booking_delivery_caller.SignedFinalError):
                    booking_delivery_caller.guard_signed_final(
                        legs, [signed_verdict])


class OverlapReportOnly(unittest.TestCase):
    def test_overlap_reported_never_deletes_legs(self):
        built = {}
        for name in ("steady_5", "bold_10", "long_50", "long_100",
                     "banker_treble"):
            built[name] = {"legs": [parity_leg("shared")], "notes": []}
        removed = slip_builder.apply_overlap_cap(built, {})
        self.assertEqual(removed, {})
        for name, info in built.items():
            self.assertEqual(len(info["legs"]), 1, name)
            self.assertEqual(
                info["overlap_report"]["removals"], 0, name)
            self.assertEqual(
                info["overlap_report"]["max_appearances"], 5, name)
            self.assertTrue(any("overlap report" in note
                                for note in info["notes"]), name)
        slips = {"value_picks": [parity_leg("a"), parity_leg("b")],
                 "steady_5": [parity_leg("a"), parity_leg("b")]}
        kept, dropped = slip_gate.enforce_overlap(slips)
        self.assertEqual(len(kept), 2)
        self.assertEqual(dropped, [])
        self.assertEqual(slip_gate.validate_overlap(slips), [])
        report = slip_gate.overlap_report(slips)
        self.assertEqual(
            report["value_picks"]["shared_with"]["steady_5"], 2)


class EveryMarketConsidered(unittest.TestCase):
    def test_shots_on_target_books_and_reloads_exact(self):
        item = oracle_leg(10, "Shots On Target", "total=0.5",
                          "Over 0.5", 2.00)
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "journal.json")
            calls = []
            result = caller.book_native_entries(
                [oracle_entry("STATS_SHOTS", [item],
                              "Stats: Shots")],
                path,
                mint=lambda legs, cat: calls.append(cat) or {
                    "code": "SHOT12", "loadUrl": None},
                reload=lambda code: share_read([item]))
        row = result["rows"][0]
        self.assertEqual(calls, ["STATS_SHOTS"])
        self.assertEqual(row["decision"], "booked")
        self.assertEqual(row["code"], "SHOT12")
        self.assertTrue(row["reload_verified"])

    def test_unresolved_reload_kept_and_mismatch_is_named_exception(self):
        item = oracle_leg(1, "Shots on Target", "total=4.5",
                          "Over", 1.90)
        data = share_read([item])
        data["data"]["outcomes"][0]["markets"][0]["outcomes"][0][
            "desc"] = "Under"
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "journal.json")
            result = caller.book_native_entries(
                [oracle_entry("STATS_SHOTS", [item])], path,
                mint=lambda legs, cat: {"code": "FAIL12",
                                        "loadUrl": None},
                reload=lambda code: data)
        row = result["rows"][0]
        self.assertEqual(row["decision"], "reload_failed")
        self.assertIsNone(row["code"])
        self.assertTrue(row["reason"])
        # An unresolved raw selection is carried, never silently dropped.
        raw = share_read([item])
        raw["data"]["outcomes"] = []
        legs, err = caller.normalise_reload_legs(raw)
        self.assertIsNone(err)
        self.assertEqual(len(legs), 1)
        self.assertIsNone(legs[0]["odds"])


class NonseniorAndDrift(unittest.TestCase):
    def test_senior_over_junior_same_day_holds(self):
        cfg = slip_builder.load_config(CONFIG)
        senior = nonsenior_verdict(1, league="Premier League",
                                   combined=90.0)
        junior = nonsenior_verdict(2, league="Premier League U21",
                                   combined=89.0)
        self.assertEqual(senior["kickoff_wat"], junior["kickoff_wat"])
        out = slip_builder.build_slips([senior, junior], None, cfg)
        ns_ids = {v["eventId"] for v in out["nonsenior"]["legs"]}
        self.assertIn(junior["eventId"], ns_ids)
        self.assertNotIn(senior["eventId"], ns_ids)
        main_ids = set()
        for name, slip in out.items():
            if name == "nonsenior":
                continue
            main_ids |= {v["eventId"] for v in slip.get("legs") or []}
        self.assertIn(senior["eventId"], main_ids)
        self.assertNotIn(junior["eventId"], main_ids)

    def test_odds_drift_never_prevents_open_market_current_price(self):
        item = oracle_leg(1, "Draw No Bet", "", "Home", 1.50)
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "journal.json")
            result = caller.book_native_entries(
                [oracle_entry("STATS_GOALS", [item])], path,
                mint=lambda legs, cat: {"code": "DRIFT1",
                                        "loadUrl": None},
                reload=lambda code: {"legs": [
                    reload_leg(item, odds=1.80)]})
            doc = booking_journal.load_journal_file(path)
        row = result["rows"][0]
        self.assertEqual(row["decision"], "booked")
        self.assertEqual(row["code"], "DRIFT1")
        self.assertTrue(row["reload_verified"])
        self.assertEqual(len(row["reload_drift"]), 1)
        self.assertEqual(row["reload_drift"][0]["analysed_odds"], 1.50)
        self.assertEqual(row["reload_drift"][0]["reload_odds"], 1.80)
        self.assertTrue(doc["slips"]["STATS_GOALS"]["verified"])


class MarketRulesHold(unittest.TestCase):
    def test_under_and_gg_no_banned_gg_yes_allowed(self):
        banned = [
            {"market": "Over/Under", "outcome": "Under 2.5",
             "market_family": "totals"},
            {"market": "GG/NG", "outcome": "No", "market_family": "btts"},
            {"market": "Both Teams To Score", "outcome": "No",
             "market_family": "btts"},
        ]
        for leg in banned:
            with self.subTest(leg=leg):
                self.assertTrue(arbiter_card.is_banned_leg(leg))
                ok, reasons = slip_builder.slip_admission(
                    parity_leg(outcome=leg["outcome"],
                               market=leg["market"]),
                    None, "steady_5")
                self.assertFalse(ok)
                self.assertIn("under_direction", reasons)
        for leg in (
                {"market": "GG/NG", "outcome": "Yes",
                 "market_family": "btts"},
                {"market": "Over/Under", "outcome": "Over 2.5",
                 "market_family": "totals"}):
            with self.subTest(leg=leg):
                self.assertFalse(arbiter_card.is_banned_leg(leg))
                ok, _ = slip_builder.slip_admission(
                    parity_leg(outcome=leg["outcome"],
                               market=leg["market"]),
                    None, "steady_5")
                self.assertTrue(ok)

    def test_both_halves_under_1_5_no_allowed_yes_banned_labelled(self):
        no_leg = {"market": "Both Halves Under X.5",
                  "specifier": "total=1.5", "outcome": "No",
                  "market_family": "both_halves",
                  "family": "both_halves"}
        yes_leg = dict(no_leg, outcome="Yes")
        self.assertFalse(arbiter_card.is_banned_leg(no_leg))
        self.assertTrue(arbiter_card.is_banned_leg(yes_leg))
        self.assertFalse(mr.is_under_direction(
            "Both Halves Under X.5", "No", "both_halves"))
        self.assertTrue(mr.is_under_direction(
            "Both Halves Under X.5", "Yes", "both_halves"))
        label = mr.selection_display_label(
            "Both Halves Under X.5", "total=1.5", "No")
        self.assertEqual(label, "Both Halves Under 1.5 - No")
        self.assertNotIn("X.5", label)
        admitted_leg = parity_leg(
            market="Both Halves Under X.5", outcome="No",
            specifier="total=1.5")
        self.assertTrue(slip_builder.slip_admission(
            admitted_leg, None, "steady_5")[0])
        refused_leg = parity_leg(
            market="Both Halves Under X.5", outcome="Yes",
            specifier="total=1.5")
        self.assertFalse(slip_builder.slip_admission(
            refused_leg, None, "steady_5")[0])

    def test_max_50_legs_per_slip(self):
        chunks = arbiter_slips.split_for_booking(
            [pick("ev%d" % i) for i in range(120)])
        self.assertEqual([len(c) for c in chunks], [50, 50, 20])
        self.assertTrue(all(len(c) <= 50 for c in chunks))

    def test_no_odds_ceiling_or_floor_selection(self):
        for odds in (1.01, 500.0):
            with self.subTest(odds=odds):
                ok, reasons = slip_builder.slip_admission(
                    parity_leg(odds=odds), None, "steady_5")
                self.assertTrue(ok, reasons)
        rated = {
            "eventId": "e1", "over25_odds": 2.50,
            "market_band": "C", "xg_band": "ok",
            "league_status": "ok", "shape_pass": True,
            "ft_over15_odds": 1.80, "league": "Test League",
            "c_hat": 70.0, "kickoff_wat": "2026-12-24 20:00",
        }
        ok, reason = slip_builder._tier1_gates(
            dict(rated), {"band_cap": 2.10, "admit_band_c": True},
            False, False, None, None)
        self.assertTrue(ok, reason)


if __name__ == "__main__":
    unittest.main()
