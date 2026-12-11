"""NE3 acceptance tests: P8 Kaunitz screen (S6) LIVE. NE31 (2 Dec 2026):
the F-191 1.25 odds floor on BOTH verifier swap routes (score and
p_mm) is REMOVED ENTIRELY — there is no minimum odds on a swap target
any more, on any route.

Peter approved F-191 and ordered S6 live on 2 Dec 2026 ~07:39 WAT (GOAT
Neural Engine build); Peter removed the floor on 2 Dec 2026 ~16:24 WAT
("No cap or gating anything"). These tests pin the NE31 behaviour
against the STAGED modules in this directory (staged verifier_params.json
ships s6.mode "live"):

  * a swap target at 1.20 or 1.23 is ADMITTED on BOTH routes (no floor);
    at 1.25 it is accepted on BOTH routes as before;
  * a below-1.25 target that clears an improvement margin enters the
    pool and swaps when the screen flags it as an outlier;
  * a 1.20 target that is NOT an outlier still does not swap — the
    screen, not a floor, is the gate;
  * a bad s6_mode fails closed to shadow (no swaps);
  * a configured min_odds is IGNORED (a problem is recorded, never
    honoured) — it cannot govern any route;
  * the verdict file's s6 block carries no floor-blocked counts and no
    min_odds key.

Fixtures reuse test_p8's builders (same shapes, same numbers): the
floor fixture's DC 1X @1.23 clears the score margin (+5.4 pts) and the
p_mm margin (+17.2 pp); the fire fixture's DNB @1.20 clears p_mm only
(+17.9 pp, score -4.6). The p_mm-acceptance fixture below is built the
same way: its DC 1X @1.25 is a consensus outlier (+11.2%) that clears
p_mm (+25.5 pp) but NOT score (-3.9), so only the p_mm route can admit
it — a swap there proves the p_mm route accepts at exactly 1.25.
"""

import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ci_skip import requires_fixture  # noqa: E402

import goat_scoring as _goat_scoring  # noqa: E402  (F7 flag for pre-flip pins)
from engine import goat_verifier
from engine.goat_verifier_p8 import _s6_params, evaluate_s6
from engine.goat_verifier_swap import (
    decide_swap, evaluate_candidates, validate_log,
)
from test_p8 import (
    DATE, FIXED_TS, PARAMS, STAGING, clean_fixture, consensus_for,
    fire_fixture, floor_fixture, halves_record, leg_from_verdict,
    make_enrichment, make_event, make_verdict, rederive, decide,
)


def floor_variant(dc_odds):
    """floor_fixture with the DC 'Home or Draw' price replaced."""
    ev, v, consensus = floor_fixture()
    for market in ev["odds"]["markets"]:
        if market["name"] == "Double Chance":
            market["outcomes"]["Home or Draw"] = dc_odds
    return ev, v, consensus


def fire_variant(dnb_odds):
    """fire_fixture with the DNB 'Home' price replaced."""
    ev, v, consensus = fire_fixture()
    for market in ev["odds"]["markets"]:
        if market["name"] == "Draw No Bet":
            market["outcomes"]["Home"] = dnb_odds
    return ev, v, consensus


def score_route_fixture(over_odds, h1=1.50, h2=1.60):
    """Score-route floor case (M3, review 2 Dec 2026): the Over 2.5
    candidate clears the SCORE margin (+7.3/+7.4 pts at 1.20/1.23) but
    NOT p_mm (p_mm is None for totals), so only the score route can
    admit it. With require_improvement=False (the Goal Verifier's call)
    the old code floored only margin-clearing candidates through the
    combined check — a below-floor candidate clearing NEITHER margin
    fell through to the pool. The h1/h2 halves rates select the shape:
    (1.50, 1.60) clears the score margin; (0.90, 1.00) clears neither
    (score_gain -3.2 at 1.20). Numbers verified against the staged
    verifier: Over@1.20 blocked (score +7.3, route "score"), @1.23
    blocked (+7.4, "score"), @1.25 admitted (score +7.5)."""
    ev = make_event("sr:match:2998", "Alpha FC", "Beta FC", "Test League", [
        {"id": "1", "name": "1X2", "specifier": "",
         "outcomes": {"Home": 1.30, "Draw": 5.00, "Away": 11.00}},
        {"id": "18", "name": "Over/Under", "specifier": "2.5",
         "outcomes": {"Over": over_odds, "Under": 4.50}},
    ])
    v = make_verdict("sr:match:2998", "Alpha FC", "Beta FC", "Test League",
                     "1X2", "1", "", "Away", 11.00, 8.0, -12.0,
                     p_win=0.72, p_draw=0.19)
    enrichment = {"sr:match:2998": {
        "league": "Test League",
        "goal_timing_halves": {
            "home": halves_record(h1, 0.50, h2, 0.55),
            "away": halves_record(0.45, 0.55, 0.50, 0.65)},
    }}
    return ev, v, enrichment


def pmm_accept_fixture():
    """Pure p_mm-route acceptance at exactly 1.25 (numbers verified
    against the staged verifier): DC 'Home or Draw' @1.25 is a
    consensus outlier (+11.2% vs fair 1.1236) that clears p_mm
    (+25.5 pp) but NOT score (-3.9 pts); DNB Home @1.20 is below the
    floor; the original 1X2 Home @1.90 is not an outlier (+4.5%).
    The leg is MISMATCH only on D10, so it reaches S6 cleanly."""
    ev = make_event("sr:match:2005", "Alpha FC", "Beta FC", "Test League", [
        {"id": "1", "name": "1X2", "specifier": "",
         "outcomes": {"Home": 1.90, "Draw": 3.90, "Away": 4.50}},
        {"id": "10", "name": "Draw No Bet", "specifier": "",
         "outcomes": {"Home": 1.20, "Away": 2.30}},
        {"id": "11", "name": "Double Chance", "specifier": "",
         "outcomes": {"Home or Draw": 1.25, "Home or Away": 1.35,
                      "Draw or Away": 2.20}},
        {"id": "18", "name": "Over/Under", "specifier": "2.5",
         "outcomes": {"Over": 2.10, "Under": 1.75}},
    ])
    v = make_verdict("sr:match:2005", "Alpha FC", "Beta FC", "Test League",
                     "1X2", "1", "", "Home", 1.90, 55.0, 4.5,
                     p_win=0.55, p_draw=0.255)
    consensus = consensus_for("sr:match:2005",
                              {"Home": 0.55, "Draw": 0.34, "Away": 0.11})
    return ev, v, consensus


class TestFloorBothRoutes(unittest.TestCase):
    # These scenarios pin band-map values (written before the F7 flip:
    # score_gain / p_mm margins move with the fitted map). Force the
    # flag off so the scenario is exact; the fitted map is covered by
    # test_f7_interim_calibration.py. Never delete a pin.
    def setUp(self):
        self._saved = _goat_scoring.F7_INTERIM_ENABLED
        _goat_scoring.F7_INTERIM_ENABLED = False

    def tearDown(self):
        _goat_scoring.F7_INTERIM_ENABLED = self._saved

    def test_floor_admits_1_20_and_1_23_now(self):
        # NE31: the F-191 floor is removed. Under the v4 combined score
        # the floor fixture's DC 1X clears ONLY the p_mm margin (+17.2
        # pp; score_gain -2.8 / -2.1 pts) — and it now ENTERS the pool
        # at 1.20 and 1.23 with those same gains, and decide() swaps
        # via S6 (the candidate is a consensus outlier).
        for odds, gain in ((1.20, -2.8), (1.23, -2.1)):
            ev, v, consensus = floor_variant(odds)
            enrichment = make_enrichment(ev["eventId"])
            red, ctx = rederive(ev, v, enrichment, consensus)
            cands = evaluate_candidates(
                v, leg_from_verdict(v), ev, enrichment[ev["eventId"]],
                ctx, PARAMS, red)
            dc = [c for c in cands if c["market"] == "Double Chance"
                  and c["outcome"] == "Home or Draw"]
            self.assertEqual(len(dc), 1, "odds=%r" % (odds,))
            self.assertEqual(dc[0]["odds"], odds)
            self.assertAlmostEqual(dc[0]["score_gain"], gain, places=1)
            self.assertGreaterEqual(dc[0]["pmm_gain_pp"], 4.0)
            action, rec = decide(ev, v, enrichment, consensus, red)
            if odds == 1.23:
                # A consensus outlier (+10.7% vs fair 1.111): S6 swaps.
                self.assertEqual(action, "swap", "odds=%r" % (odds,))
                self.assertEqual(rec.get("trigger"), "S6", "odds=%r" % (odds,))
            else:
                # @1.20 the edge is only +8.0% vs fair 1.111 — below
                # the 10% screen threshold, so it is NOT an outlier and
                # S6 refuses it. The screen, not a floor, is the gate.
                self.assertEqual(action, "label", "odds=%r" % (odds,))
                self.assertNotEqual(rec.get("trigger"), "S6", "odds=%r" % (odds,))

    def test_score_route_admits_below_1_25_now(self):
        # NE31: the floor is removed. With require_improvement=False
        # (the Goal Verifier's call) a below-1.25 candidate that clears
        # the SCORE margin (+7.3/+7.4 pts) ENTERS the pool at 1.20/1.23
        # with those same gains — and a below-1.25 candidate that
        # clears NEITHER margin enters it too (score -3.2): with
        # require_improvement=False the margin filter is skipped, so
        # the pool admits it (the screen, not a floor, decides).
        for odds, gain in ((1.20, 7.3), (1.23, 7.4)):
            ev, v, enrichment = score_route_fixture(odds)
            red, ctx = rederive(ev, v, enrichment, None)
            cands = evaluate_candidates(
                v, leg_from_verdict(v), ev, enrichment[ev["eventId"]],
                ctx, PARAMS, red, require_improvement=False)
            over = [c for c in cands if c["market"] == "Over/Under"
                    and c["outcome"] == "Over"]
            self.assertEqual(len(over), 1, "odds=%r" % (odds,))
            self.assertEqual(over[0]["odds"], odds)
            self.assertAlmostEqual(over[0]["score_gain"], gain, places=1)
            self.assertGreaterEqual(over[0]["score_gain"], 2.0)
        ev, v, enrichment = score_route_fixture(1.25)
        red, ctx = rederive(ev, v, enrichment, None)
        cands = evaluate_candidates(
            v, leg_from_verdict(v), ev, enrichment[ev["eventId"]],
            ctx, PARAMS, red, require_improvement=False)
        over = [c for c in cands if c["market"] == "Over/Under"
                and c["outcome"] == "Over"]
        self.assertEqual(len(over), 1)
        self.assertAlmostEqual(over[0]["score_gain"], 7.5, places=1)
        # Neither-margin shape: clears neither margin (score -3.2) and
        # still enters the pool at 1.20 — require_improvement=False
        # skips the margin filter, and there is no floor any more.
        ev, v, enrichment = score_route_fixture(1.20, h1=0.90, h2=1.00)
        red, ctx = rederive(ev, v, enrichment, None)
        cands = evaluate_candidates(
            v, leg_from_verdict(v), ev, enrichment[ev["eventId"]],
            ctx, PARAMS, red, require_improvement=False)
        over = [c for c in cands if c["market"] == "Over/Under"
                and c["outcome"] == "Over"]
        self.assertEqual(len(over), 1)
        self.assertEqual(over[0]["odds"], 1.20)
        self.assertAlmostEqual(over[0]["score_gain"], -3.2, places=1)
        self.assertLess(over[0]["score_gain"], 2.0)
        self.assertTrue(over[0]["pmm_gain_pp"] is None
                        or over[0]["pmm_gain_pp"] < 4.0)

    def test_pmm_route_admits_1_20_but_s6_refuses_non_outlier(self):
        # NE31: the floor is removed. The fire fixture's DNB @1.20
        # clears ONLY the p_mm margin (+17.9 pp; score -5.4) and now
        # ENTERS the pool — but it is NOT a consensus outlier (-15.5%
        # vs fair 1.48), so S6 still refuses it and the leg labels.
        # The screen, not a floor, is the gate.
        ev, v, consensus = fire_variant(1.20)
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, v, enrichment, consensus)
        cands = evaluate_candidates(
            v, leg_from_verdict(v), ev, enrichment[ev["eventId"]],
            ctx, PARAMS, red)
        dnb = [c for c in cands if c["market"] == "Draw No Bet"
               and c["outcome"] == "Home"]
        self.assertEqual(len(dnb), 1)
        self.assertEqual(dnb[0]["odds"], 1.20)
        self.assertLess(dnb[0]["score_gain"], 2.0)
        self.assertGreaterEqual(dnb[0]["pmm_gain_pp"], 4.0)
        action, rec = decide(ev, v, enrichment, consensus, red)
        self.assertEqual(action, "label")
        self.assertNotEqual(rec.get("trigger"), "S6")

    def test_score_route_accepts_exactly_1_25(self):
        # Boundary inclusive: the floor fixture's DC 1X @1.25 is a
        # consensus outlier and swaps via S6 at exactly the floor.
        # INTEGRATION (v4 re-pin, NE1): under the v4 combined score
        # the candidate clears the p_mm margin (+18.4 pp) but NOT the
        # score margin (score_gain -2.3 pts), so it is admitted via
        # the p_mm route; the floor boundary (admit at exactly 1.25)
        # is unchanged.
        ev, v, consensus = floor_variant(1.25)
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, v, enrichment, consensus)
        cands = evaluate_candidates(
            v, leg_from_verdict(v), ev, enrichment[ev["eventId"]],
            ctx, PARAMS, red)
        dc = [c for c in cands if c["market"] == "Double Chance"
              and c["outcome"] == "Home or Draw"]
        self.assertEqual(len(dc), 1)
        self.assertLess(dc[0]["score_gain"], 2.0)
        self.assertGreaterEqual(dc[0]["pmm_gain_pp"], 4.0)
        action, rec = decide(ev, v, enrichment, consensus, red)
        self.assertEqual(action, "swap")
        self.assertEqual(rec["trigger"], "S6")
        self.assertEqual(rec["swapped"]["market"], "Double Chance")
        self.assertEqual(rec["swapped"]["outcome"], "Home or Draw")
        self.assertEqual(rec["swapped"]["odds"], 1.25)

    def test_pmm_route_accepts_exactly_1_25(self):
        # Boundary inclusive, pure p_mm route: the DC 1X @1.25 clears
        # p_mm (+25.5 pp) but NOT score (-3.9 pts) — only the p_mm
        # route can admit it — and it swaps via S6 at exactly 1.25.
        ev, v, consensus = pmm_accept_fixture()
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, v, enrichment, consensus)
        cands = evaluate_candidates(
            v, leg_from_verdict(v), ev, enrichment[ev["eventId"]],
            ctx, PARAMS, red)
        dc = [c for c in cands if c["market"] == "Double Chance"
              and c["outcome"] == "Home or Draw"]
        self.assertEqual(len(dc), 1)
        self.assertLess(dc[0]["score_gain"], 2.0)
        self.assertGreaterEqual(dc[0]["pmm_gain_pp"], 4.0)
        action, rec = decide(ev, v, enrichment, consensus, red)
        self.assertEqual(action, "swap")
        self.assertEqual(rec["trigger"], "S6")
        self.assertEqual(rec["swapped"]["market"], "Double Chance")
        self.assertEqual(rec["swapped"]["outcome"], "Home or Draw")
        self.assertEqual(rec["swapped"]["odds"], 1.25)

    def test_1_25_target_that_is_not_an_outlier_does_not_swap(self):
        # Control: the floor is not the only gate. The fire fixture's
        # DNB @1.25 is pool-eligible (p_mm +17.9 pp) and clears the
        # floor, but it is NOT a consensus outlier (-15.5% vs fair
        # 1.48), so S6 still refuses it and the leg labels.
        ev, v, consensus = fire_variant(1.25)
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, v, enrichment, consensus)
        cands = evaluate_candidates(
            v, leg_from_verdict(v), ev, enrichment[ev["eventId"]],
            ctx, PARAMS, red)
        dnb = [c for c in cands if c["market"] == "Draw No Bet"
               and c["outcome"] == "Home"]
        self.assertEqual(len(dnb), 1)
        self.assertEqual(dnb[0]["odds"], 1.25)
        action, rec = decide(ev, v, enrichment, consensus, red)
        self.assertEqual(action, "label")
        self.assertNotEqual(rec.get("trigger"), "S6")


class TestMinOddsIgnored(unittest.TestCase):
    # NE31: swap_min_odds() is deleted and min_odds is removed from
    # the params entirely. A configured min_odds (any value, either
    # key) is ignored — _s6_params records one problem for a stale
    # s6.min_odds and none for anything else — and no route is
    # governed by it: the floor fixture swaps via S6 whatever the
    # configured value.
    def test_stricter_s6_min_odds_is_ignored(self):
        params = copy.deepcopy(PARAMS)
        params["s6"] = dict(params["s6"], min_odds=1.40)
        cfg = _s6_params(params)
        self.assertNotIn("min_odds", cfg)
        self.assertEqual(len(cfg["problems"]), 1)
        ev, v, consensus = floor_variant(1.30)
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, v, enrichment, consensus, params)
        cands = evaluate_candidates(
            v, leg_from_verdict(v), ev, enrichment[ev["eventId"]],
            ctx, params, red)
        dc = [c for c in cands if c["market"] == "Double Chance"
              and c["outcome"] == "Home or Draw"]
        self.assertEqual(len(dc), 1)
        self.assertEqual(dc[0]["odds"], 1.30)
        action, rec = decide(ev, v, enrichment, consensus, red, params)
        self.assertEqual(action, "swap")
        self.assertEqual(rec.get("trigger"), "S6")
        self.assertEqual(rec["swapped"]["odds"], 1.30)

    def test_legacy_alias_is_ignored(self):
        # The swap_min_pmm_odds legacy alias is gone too: setting it
        # changes nothing — the floor fixture still swaps via S6.
        params = copy.deepcopy(PARAMS)
        params["swap_min_pmm_odds"] = 1.01
        ev, v, consensus = floor_fixture()
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, v, enrichment, consensus, params)
        action, rec = decide(ev, v, enrichment, consensus, red, params)
        self.assertEqual(action, "swap")
        self.assertEqual(rec.get("trigger"), "S6")

    def test_validator_records_stale_min_odds_and_nothing_else(self):
        # _s6_params never returns a min_odds key. It records exactly
        # one problem iff a min_odds key is present in the s6 block
        # (any value); a top-level swap_min_pmm_odds is not its
        # business and records nothing.
        configs = [
            {},
            {"s6": {"min_odds": 1.25}},
            {"s6": {"min_odds": 1.01}},
            {"s6": {"min_odds": 1.20}},
            {"s6": {"min_odds": 1.40}},
            {"s6": {"min_odds": "low"}},
            {"s6": {}},
            {"swap_min_pmm_odds": 1.01},
            {"swap_min_pmm_odds": 1.40},
            {"s6": {"min_odds": "low"}, "swap_min_pmm_odds": 1.40},
        ]
        for cfg in configs:
            params = copy.deepcopy(PARAMS)
            params.update(cfg)
            out = _s6_params(params)
            self.assertNotIn("min_odds", out, "config=%r" % (cfg,))
            want = 1 if isinstance(cfg.get("s6"), dict) and "min_odds" in cfg["s6"] else 0
            self.assertEqual(len(out["problems"]), want,
                             "config=%r" % (cfg,))


class TestNoTargetKeepsOriginalLabelled(unittest.TestCase):
    def test_floor_fixture_swaps_via_s6_now(self):
        # NE31: the floor is removed, so the floor fixture's DC 1X
        # @1.23 (a consensus outlier) now swaps via S6 — the original
        # is replaced, not labelled. The swap is a valid difference-log
        # record.
        ev, v, consensus = floor_fixture()
        enrichment = make_enrichment(ev["eventId"])
        red, _ctx = rederive(ev, v, enrichment, consensus)
        action, rec = decide(ev, v, enrichment, consensus, red)
        self.assertEqual(action, "swap")
        self.assertEqual(rec["kind"], "swap")
        self.assertEqual(rec.get("trigger"), "S6")
        self.assertEqual(validate_log([rec]), [])
        original = rec["original"]
        self.assertEqual(original["market"], "1X2")
        self.assertEqual(original["outcome"], "Home")
        self.assertEqual(original["odds"], 1.30)
        swapped = rec["swapped"]
        self.assertEqual(swapped["market"], "Double Chance")
        self.assertEqual(swapped["outcome"], "Home or Draw")
        self.assertEqual(swapped["odds"], 1.23)
        # The S6 evaluation attached to the leg records the swap.
        ev6 = red.get("s6_evaluation") or {}
        self.assertEqual(ev6.get("status"), "found")


class TestFailClosed(unittest.TestCase):
    def test_bad_s6_mode_fails_closed_to_shadow(self):
        # An unknown mode never behaves as live: S6 evaluates but
        # never swaps, and the shadow label is recorded.
        cfg = _s6_params({"s6": {"mode": "bogus"}})
        self.assertEqual(cfg["mode"], "shadow")
        self.assertEqual(len(cfg["problems"]), 1)
        params = copy.deepcopy(PARAMS)
        params["s6"] = dict(params["s6"], mode="bogus")
        ev, v, consensus = fire_fixture()
        enrichment = make_enrichment(ev["eventId"])
        red, _ctx = rederive(ev, v, enrichment, consensus, params)
        action, rec = decide(ev, v, enrichment, consensus, red, params)
        self.assertEqual(action, "label")
        self.assertEqual(rec.get("trigger"), "S6")
        self.assertEqual(rec.get("label"), "S6_SHADOW")
        self.assertIn("s6_would_swap", rec)
        self.assertEqual(red["s6_evaluation"]["mode"], "shadow")

    def test_configured_min_odds_is_ignored_and_floor_fixture_swaps(self):
        # NE31: a configured min_odds (any value) is ignored — one
        # problem recorded, no min_odds key in the resolved config —
        # and the floor fixture's DC 1X @1.23 (a consensus outlier)
        # swaps via S6 whatever the configured value.
        for low in (1.01, 1.10, 1.20, 1.24):
            params = copy.deepcopy(PARAMS)
            params["s6"] = dict(params["s6"], min_odds=low)
            cfg = _s6_params(params)
            self.assertNotIn("min_odds", cfg, "min_odds=%r" % (low,))
            self.assertEqual(len(cfg["problems"]), 1, "min_odds=%r" % (low,))
            self.assertIn("removed (NE31)", cfg["problems"][0])
            ev, v, consensus = floor_fixture()
            enrichment = make_enrichment(ev["eventId"])
            red, _ctx = rederive(ev, v, enrichment, consensus, params)
            action, rec = decide(ev, v, enrichment, consensus, red, params)
            self.assertEqual(action, "swap", "min_odds=%r" % (low,))
            self.assertEqual(rec.get("trigger"), "S6", "min_odds=%r" % (low,))


class TestS6LiveDefault(unittest.TestCase):
    def test_s6_mode_default_is_live(self):
        # _s6_params defaults a missing mode to live (unchanged), and
        # the STAGED params file ships live per Peter's order. NE31:
        # the staged file carries no min_odds (the floor is removed),
        # and _s6_params on it records no problems.
        self.assertEqual(_s6_params({})["mode"], "live")
        self.assertEqual(_s6_params({"s6": {}})["mode"], "live")
        with open(os.path.join(STAGING, "verifier_params.json")) as fh:
            staged = json.load(fh)
        self.assertEqual(staged["s6"]["mode"], "live")
        self.assertNotIn("min_odds", staged["s6"])
        self.assertEqual(_s6_params(staged)["mode"], "live")
        self.assertEqual(_s6_params(staged)["problems"], [])


@requires_fixture("live_files")
class TestFloorCountsInVerdictBlock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.validator_path = os.path.join(
            os.path.expanduser("~"), "workspace", "goals",
            "daily-oracle-report-pipeline", "files", "validate_board.py")

    def tearDown(self):
        self.tmp.cleanup()

    def test_gate_counts_s6_swap_for_floor_fixture(self):
        # NE31: the floor is removed, so a board with the floor fixture
        # (DC 1X @1.23, a consensus outlier) and a clean leg, run
        # through the staged gate in live mode: the s6 block reports
        # one S6 swap (no floor-blocked counts, no min_odds key) and
        # the difference log carries the floor leg's swap with the
        # swapped market recorded.
        floor_ev, floor_v, consensus = floor_fixture()
        clean_ev, clean_v = clean_fixture()
        enrichment = {}
        enrichment.update(make_enrichment(floor_ev["eventId"]))
        enrichment.update(make_enrichment(clean_ev["eventId"]))
        for name, data in (
                ("events.json", [floor_ev, clean_ev]),
                ("enrichment_v2.json", enrichment),
                ("verdicts.json", [floor_v, clean_v]),
                ("slips.json", [{"name": "40 best", "legs": [
                    floor_v["eventId"], clean_v["eventId"]]}])):
            with open(os.path.join(self.dir, name), "w") as fh:
                json.dump(data, fh)
        consensus_path = os.path.join(self.dir, "consensus.json")
        with open(consensus_path, "w") as fh:
            json.dump(consensus, fh)
        params_path = os.path.join(self.dir, "verifier_params.json")
        with open(params_path, "w") as fh:
            json.dump(PARAMS, fh)
        out = os.path.join(self.dir, "out")
        argv = ["--date", DATE, "--run-dir", self.dir,
                "--verdicts", os.path.join(self.dir, "verdicts.json"),
                "--slips", os.path.join(self.dir, "slips.json"),
                "--events", os.path.join(self.dir, "events.json"),
                "--enrichment", os.path.join(self.dir, "enrichment_v2.json"),
                "--scope", "slice1", "--out-dir", out,
                "--verifier-params", params_path,
                "--validator", self.validator_path,
                "--consensus", consensus_path,
                "--fixed-timestamp", FIXED_TS]
        code = goat_verifier.main(argv)
        with open(os.path.join(out, "verifier_result_%s.json" % DATE)) as fh:
            result = json.load(fh)
        self.assertEqual(code, 0)
        s6 = result["s6"]
        self.assertEqual(s6["mode"], "live")
        self.assertEqual(s6["swaps"], 1)
        self.assertEqual(s6["legs_evaluated"], 1)
        # NE31: no floor-blocked counts and no min_odds key.
        self.assertNotIn("floor_blocked_legs", s6)
        self.assertNotIn("floor_blocked_candidates", s6)
        self.assertNotIn("min_odds", s6)
        # NE21: D7 is frozen at FIXED_TS (04:00 WAT, pre-kickoff — the
        # shared noon kickoff in test_p8.make_event), so the clean leg
        # sr:match:2002 agrees on D7 and is not S6-evaluated; a post-noon
        # wall clock would flip it to MISMATCH and legs_evaluated to 2.
        clean_leg = [l for l in result["legs"]
                     if l["eventId"] == clean_v["eventId"]][0]
        self.assertEqual(clean_leg["checks"]["D7"]["status"], "AGREE")
        with open(result["swap_log"]) as fh:
            records = json.load(fh)["records"]
        floor_recs = [r for r in records
                      if r.get("event_id") == floor_v["eventId"]]
        self.assertEqual(len(floor_recs), 1)
        self.assertEqual(floor_recs[0]["kind"], "swap")
        self.assertEqual(floor_recs[0]["trigger"], "S6")
        self.assertEqual(floor_recs[0]["swapped"]["market"], "Double Chance")
        self.assertEqual(floor_recs[0]["swapped"]["outcome"], "Home or Draw")
        self.assertEqual(floor_recs[0]["swapped"]["odds"], 1.23)
        self.assertEqual(floor_recs[0]["original"]["market"], "1X2")
        self.assertEqual(floor_recs[0]["original"]["odds"], 1.30)
        self.assertEqual(validate_log(records), [])


if __name__ == "__main__":
    unittest.main()
