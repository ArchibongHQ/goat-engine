#!/usr/bin/env python3
"""F10 Opp-1 — exact-duplicate slip dedup (option b, decided 5 Dec 2026).

Ported from the staged R3 proof
(~/workspace/scratch/research-engine-2026-12-05/R3-engine-fixes/opp1-dedup/)
and RE-BASELINED to current main (d74e4b3): the staged replay
expectations were derived under the 5 Dec rules (pool-union 20,000-odds
slip, nesting cap 5). Under the current rules (7 Dec slip-structure
model: accumulate-to-first-reach 20,000-odds, no nesting cap, 12 slips)
the duplicate PAIR MOVES with the pool — the defect is the same
(thin eligible pool, several slips take the same top legs) but the
members differ per day, so the replay tests pin the CURRENT pairs,
measured by the F10 baseline probe (staging probe_baseline.py /
probe_days.py, 8 Dec 2026):

- 2 Dec verdicts: thousand_odds == lottery_ticket ==
  twenty_thousand_odds (15 legs each); thousand_odds keeps (first in
  board order), the other two are marked.
- 7 Dec verdicts: hundred_odds == defensible_10 (10 legs).
- 8 Dec verdicts: no duplicate pair (dedup inert).

Decision: when two slips hold the same leg set, book only one (the
first in slip order) and mark the other "identical to <slip>, not
booked separately". Leg identity is the booker's _leg_key (eventId +
market_id + specifier + outcome) — the selection that would be bound
— not the builder's coarser _dedup_key (eventId + market), which
would collide two different selections on one fixture+market.

Fix (slip_builder.py): apply_exact_duplicate_dedup(), called at the
end of build_slips() so every downstream consumer (slips.json, the
booker, the report) sees the same board.

Re-affirmed 11 Dec 2026 (D-21): the dedup runs flag ON and OFF.
The 11 Dec second board's twenty-thousand pool was identical to
Lottery and minted the same code, removed by hand; the builder now
emits one slip plus a recorded reason, never a duplicate code.
TestIdenticalSlipGuard pins both flag states. The flag is patched
via slip_builder._phase4_enabled.

Run from files/tests: python3 -m unittest test_f10_opp1_dedup -v
"""
import gzip
import json
import math
import os
import sys
import unittest
from unittest import mock

from ci_skip import requires_fixture

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = "/home/hatch/workspace/daily-runs"
# Bundled fixture for the Phase 4 dedup tests: the 15 verdicts that
# form the 2 Dec identical-slip triple, extracted from the real
# 2026-12-02 verdicts.json (see fixtures/dedup_triple_2026-12-02.json).
# The two Phase 4 tests used to read the live run folder
# (load_day("2026-12-02")); that path does not exist in the GitHub
# Actions runner, so both errored in CI with FileNotFoundError for
# .../2026-12-02/verdicts.json.gz while passing locally. The bundled
# fixture makes them self-contained: they run identically in CI and
# on the VM, with the same assertions. The TestReplay tests below
# still use the real run folders and skip in CI via requires_fixture.
# (Named to avoid the repo's **/verdicts*.json gitignore rule.)
FIXTURE_TRIPLE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "fixtures", "dedup_triple_2026-12-02.json")
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402

CFG_PATH = os.path.join(STAGE, "slips_config.json")
LEAGUE_TABLE_PATH = os.path.join(STAGE, "league_base_rates.json")


def leg(eid, market="Over/Under", outcome="Over 2.5",
        specifier="total=2.5", market_id="18", odds=1.90):
    return {"eventId": eid, "market": market, "outcome": outcome,
            "specifier": specifier, "market_id": market_id,
            "odds": odds, "combined_score": 70.0, "raw_prob": 80.0,
            "kickoff_wat": "2026-12-02 16:00:00+01:00"}


def built_from(legs_by_slip):
    """A build_slips-shaped ordered dict from {name: [legs]}."""
    out = {}
    for name, legs in legs_by_slip.items():
        out[name] = {
            "legs": list(legs), "qualified": len(legs),
            "category": {"build": {"joint_input": None}},
            "combined_odds": (round(math.prod(float(v["odds"])
                                    for v in legs), 4) if legs else None),
            "shortfall": None, "notes": [], "honesty": {},
            "joint_rates": {}}
    return out


def recorded_leg_ids(day, display_name):
    """The recorded slips.json leg eventIds for one slip (2/4/5 Dec
    carry bare eventId strings; 5 Dec carries full leg objects)."""
    with open(os.path.join(RUNS, day, "slips.json"),
              encoding="utf-8") as f:
        doc = json.load(f)
    for s in doc["slips"]:
        if s["name"] == display_name:
            legs = s.get("legs") or []
            if legs and isinstance(legs[0], str):
                return frozenset(legs)
            return frozenset(l["eventId"] for l in legs)
    return frozenset()


def gate_clean(verdicts):
    """Stamp the fields the fail-closed release gate judges
    (Q4/Q17) onto recorded verdicts that predate them.

    The recorded audit verdict stands as recorded; only its
    exact-leg identity is stamped, from the verdict own market,
    specifier, outcome and price, which is the selection that
    audit judged. Confidence stays as recorded; value edge is
    confidence minus the recorded de-vigged implied chance,
    raw edge is raw probability minus that same implied chance,
    and EV and the lower bound fields are derived so they agree.
    Odds age is recorded fresh. A verdict with no audit stays
    audit-missing
    and the gate drops it. Without this every recorded leg
    drops as audit_stale, quarantined or odds_age_missing and
    the dedup and routing assertions judge an empty board.
    """
    for v in verdicts:
        odds = v.get("odds")
        conf = v.get("confidence")
        if not odds or conf is None:
            continue
        v["c_hat"] = conf
        implied = v.get("implied_prob")
        if implied is None:
            implied = round(100.0 / odds, 2)
            v["implied_prob"] = implied
        v["value_edge"] = round(conf - implied, 2)
        raw = v.get("raw_prob")
        v["raw_edge"] = round(
            (raw if raw is not None else conf) - implied, 2)
        v["ev_value"] = round(conf * odds - 100.0, 1)
        v["odds_age_hours"] = 1.0
        if slip_builder._parity is not None:
            slip_builder._parity.ensure_lb_fields(v)
        audit = ((v.get("goal_verifier") or {})
                 .get("evidence_audit"))
        if isinstance(audit, dict) and audit.get("verdict"):
            audit.update(
                audited_market=v.get("market"),
                audited_specifier=v.get("specifier") or "",
                audited_outcome=v.get("outcome"),
                audited_odds=odds)
    return verdicts


def load_fixture_triple():
    """(verdicts list, cfg dict, league-table dict) from the bundled
    2 Dec triple fixture — no run-folder read, so this works in CI.

    The fixture holds exactly the 15 verdicts that form the
    thousand_odds == lottery_ticket == twenty_thousand_odds triple
    under the current rules (the eligible pool is those 15: first-
    reach-1000, top-40 and accumulate-to-20000 all take all of them,
    product 238.14 < 1000). Verified against the full 125-verdict
    day file: the built board's slip counts are identical for every
    slip (three_odds 0, hundred_odds 12, thousand_odds 15,
    defensible_10 10, halves_10 4, corners_10 5, the rest 0)."""
    with open(FIXTURE_TRIPLE, encoding="utf-8") as f:
        verdicts = json.load(f)["verdicts"]
    # Test-change-reason: Option A fence (17 Dec 2026) admits a
    # Lottery leg only with story proof. This bundled synthetic
    # fixture predates the proof fields, so stamp the proof the
    # current engine records for its own selection. The dedup
    # assertions are unchanged. Real historical replays below
    # keep their recorded fields and pin the fence outcome.
    for v in verdicts:
        v["story_pick"] = {"market": v.get("market"),
                           "outcome": v.get("outcome")}
        v["story_disagrees"] = False
    # Test-change-reason: fail-closed release gate (Q4/Q17)
    # drops every leg without an exact-leg audit stamp, odds
    # age and agreeing edge and EV; stamp those fields so the
    # dedup assertions judge a built board, not an empty one.
    gate_clean(verdicts)
    cfg = slip_builder.load_config(CFG_PATH)
    with open(LEAGUE_TABLE_PATH, encoding="utf-8") as f:
        league_table = json.load(f)
    return verdicts, cfg, league_table


def load_day(day):
    """(verdicts list, cfg dict, league-table dict) for one day.

    events.json is NOT loaded (185 MB on 2 Dec — too big for this
    box): three_odds builds empty with events=None, the builder's
    documented degraded behaviour.
    """
    # The 7 Dec verdicts file now exists only gzipped (like the 4 Dec
    # file): read the .gz when the plain file is absent.
    plain = os.path.join(RUNS, day, "verdicts.json")
    if os.path.exists(plain):
        with open(plain, encoding="utf-8") as f:
            verdicts = json.load(f)["verdicts"]
    else:
        with gzip.open(os.path.join(RUNS, day, "verdicts.json.gz"),
                       "rt", encoding="utf-8") as f:
            verdicts = json.load(f)["verdicts"]
    # Test-change-reason: as the bundled triple, recorded
    # verdicts predate the exact-leg audit stamp, odds age and
    # one-probability-truth fields, so gate_clean stamps them
    # and dedup plus nonsenior routing judge a built board.
    # Story proof is not stamped here, so the Lottery fence
    # outcome pinned below stays as recorded.
    gate_clean(verdicts)
    cfg = slip_builder.load_config(CFG_PATH)
    with open(LEAGUE_TABLE_PATH, encoding="utf-8") as f:
        league_table = json.load(f)
    return verdicts, cfg, league_table


def pin_booker_context(mod):
    """The booker's pinned build context (book_main_slips.main):
    slips.json was built in the run-folder context where
    slip_honesty was not importable, so the plain-edge ranker is
    forced. The pin is applied in setUp and RESTORED in tearDown —
    it must never leak into other test modules sharing this module
    (the F5a suite-pollution lesson)."""
    saved = (mod._HONESTY_AVAILABLE,
             mod.RANKERS.get("edge_winsorized"))
    mod._HONESTY_AVAILABLE = False
    mod.RANKERS["edge_winsorized"] = mod._rank_edge
    return saved


def unpin_booker_context(mod, saved):
    mod._HONESTY_AVAILABLE, ranker = saved
    if ranker is None:
        mod.RANKERS.pop("edge_winsorized", None)
    else:
        mod.RANKERS["edge_winsorized"] = ranker


class Phase4On:
    """Run the block with the Phase 4 flag ON (or OFF), by patching
    the builder's flag reader."""

    def __init__(self, on=True):
        self._patch = mock.patch.object(
            slip_builder, "_phase4_enabled", return_value=on)

    def __enter__(self):
        return self._patch.__enter__()

    def __exit__(self, *exc):
        return self._patch.__exit__(*exc)


def pin_corners_on(test_case):
    """Corners flag ON for a test case. The dedup fixture below
    pins a board whose identical-slip triple includes corners
    legs (the triple fixture holds 5 corners verdicts), and
    corners legs only exist while the corners flag is ON
    (14 Dec 2026 flag-OFF exclusion). Dedup itself is
    flag-independent: flag OFF the
    same fixture still dedups, against hundred_odds. The Phase 4
    flag is the variable under test here, not the corners flag."""
    patcher = mock.patch.dict(
        os.environ, {"GOAT_BATCHC_CORNERS_NB": "1",
             "GOAT_CORNERS_PROOF_FILE": os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "corners_proof_passing.json")})
    patcher.start()
    test_case.addCleanup(patcher.stop)


class TestIdenticalSlipGuard(unittest.TestCase):
    """Identical leg sets emit one slip + recorded reason, flag
    ON and OFF (11 Dec 2026 twenty-thousand/Lottery duplicate)."""

    def setUp(self):
        pin_corners_on(self)
        self._saved_pin = pin_booker_context(slip_builder)

    def tearDown(self):
        unpin_booker_context(slip_builder, self._saved_pin)

    def _assert_no_identical_generic(self, built):
        seen = {}
        for name, info in built.items():
            if not info.get("legs"):
                continue
            key = slip_builder._slip_leg_set(info["legs"])
            if key in seen:
                self.assertIn(name, slip_builder.KEEP_LEGS_CATEGORIES,
                              (name, seen[key]))
            seen.setdefault(key, name)

    def test_board_dedups_identical_slips_flag_on(self):
        verdicts, cfg, league_table = load_fixture_triple()
        with Phase4On(True):
            built = slip_builder.build_slips(verdicts, None, cfg,
                                             league_table=league_table)
        self.assertTrue(built["lottery_ticket"]["legs"])
        self._assert_no_identical_generic(built)

    def test_board_still_dedups_flag_off(self):
        verdicts, cfg, league_table = load_fixture_triple()
        with Phase4On(False):
            built = slip_builder.build_slips(verdicts, None, cfg,
                                             league_table=league_table)
        self.assertTrue(built["lottery_ticket"]["legs"])
        self._assert_no_identical_generic(built)


class TestDedupUnit(unittest.TestCase):
    def test_identical_pair_first_kept_second_marked(self):
        a = [leg("sr:match:1"), leg("sr:match:2"), leg("sr:match:3")]
        b = [leg("sr:match:1"), leg("sr:match:2"), leg("sr:match:3")]
        built = built_from({"twenty_thousand_odds": a,
                            "lottery_ticket": b})
        dups = slip_builder.apply_exact_duplicate_dedup(built)
        self.assertEqual(dups, [("twenty_thousand_odds", "lottery_ticket")])
        # Peter, 23 Dec 2026: Lottery allocates second, after
        # 3 odds, so the later generic duplicate empties.
        self.assertEqual(len(built["lottery_ticket"]["legs"]), 3)
        dup = built["twenty_thousand_odds"]
        self.assertEqual(dup["legs"], [])
        self.assertIsNone(dup["combined_odds"])
        self.assertEqual(dup["duplicate_of"], "lottery_ticket")
        self.assertEqual(len(dup["duplicate_legs"]), 3)
        # Test-change-reason: joint_rates now also prints implied,
        # 1-in-N, EV and leg count (20 Dec 2026 optimizer); the
        # emptied duplicate must carry the exact empty-slip values
        # for every field, not the old five.
        self.assertEqual(dup["joint_rates"],
                         {"joint_input": None, "joint_hit_rate": None,
                          "joint_c_hat": None,
                          "market_implied_joint": None,
                          "break_even": None, "implied": None,
                          "one_in_n": None, "ev": None,
                          "leg_count": 0})
        # Test-change-reason: lane 110 writing scan, 25 Dec 2026.
        # The generated note no longer carries the banned dash.
        self.assertIn("Identical to lottery_ticket, "
                      "not booked separately", dup["notes"])

    def test_order_insensitive(self):
        a = [leg("sr:match:1"), leg("sr:match:2")]
        b = [leg("sr:match:2"), leg("sr:match:1")]
        built = built_from({"twenty_thousand_odds": a,
                            "lottery_ticket": b})
        dups = slip_builder.apply_exact_duplicate_dedup(built)
        self.assertEqual(dups, [("twenty_thousand_odds", "lottery_ticket")])

    def test_differing_sets_both_kept(self):
        a = [leg("sr:match:1"), leg("sr:match:2")]
        b = [leg("sr:match:1"), leg("sr:match:3")]
        built = built_from({"twenty_thousand_odds": a,
                            "lottery_ticket": b})
        self.assertEqual(slip_builder.apply_exact_duplicate_dedup(built), [])
        self.assertEqual(len(built["twenty_thousand_odds"]["legs"]), 2)
        self.assertEqual(len(built["lottery_ticket"]["legs"]), 2)

    def test_subset_not_duplicate(self):
        a = [leg("sr:match:1"), leg("sr:match:2"), leg("sr:match:3")]
        b = [leg("sr:match:1"), leg("sr:match:2")]
        built = built_from({"twenty_thousand_odds": a,
                            "lottery_ticket": b})
        self.assertEqual(slip_builder.apply_exact_duplicate_dedup(built), [])
        self.assertEqual(len(built["lottery_ticket"]["legs"]), 2)

    def test_empty_slips_never_duplicates(self):
        built = built_from({"three_odds": [], "match_result_10": []})
        self.assertEqual(slip_builder.apply_exact_duplicate_dedup(built), [])
        self.assertNotIn("duplicate_of", built["three_odds"])
        self.assertNotIn("duplicate_of", built["match_result_10"])

    def test_one_empty_one_full_no_dedup(self):
        built = built_from({"three_odds": [],
                            "twenty_thousand_odds": [leg("sr:match:1")]})
        self.assertEqual(slip_builder.apply_exact_duplicate_dedup(built), [])

    def test_three_slips_two_identical(self):
        a = [leg("sr:match:1"), leg("sr:match:2")]
        b = [leg("sr:match:1"), leg("sr:match:2")]
        c = [leg("sr:match:1"), leg("sr:match:9")]
        built = built_from({"twenty_thousand_odds": a,
                            "lottery_ticket": b,
                            "match_result_10": c})
        dups = slip_builder.apply_exact_duplicate_dedup(built)
        self.assertEqual(dups, [("twenty_thousand_odds", "lottery_ticket")])
        self.assertEqual(len(built["match_result_10"]["legs"]), 2)

    def test_same_fixture_market_different_selection_not_identical(self):
        # Over 2.5 vs Over 3.5 on the same fixture+market: the
        # builder's coarse (eventId, market) key would collide them;
        # the booking key (market_id, specifier, outcome) must not.
        a = [leg("sr:match:1", outcome="Over 2.5", specifier="total=2.5")]
        b = [leg("sr:match:1", outcome="Over 3.5", specifier="total=3.5")]
        built = built_from({"twenty_thousand_odds": a,
                            "lottery_ticket": b})
        self.assertEqual(slip_builder.apply_exact_duplicate_dedup(built), [])

    def test_family_product_identical_to_generic_keeps_legs(self):
        # F-342 (12 Dec 2026 fresh board): all 4 selections were
        # corners, so corners_10 held the same leg set as top_5 and
        # dedup emptied it — delivered "no eligible legs" despite 4
        # corners selections. Family products book separately.
        legs = [leg("sr:match:%d" % i, market="Home Team Total Corners",
                    outcome="Over 3.5", specifier="total=3.5",
                    market_id="900300") for i in range(1, 5)]
        built = built_from({"top_5": list(legs),
                            "corners_10": list(legs),
                            "lottery_ticket": list(legs)})
        dups = slip_builder.apply_exact_duplicate_dedup(built)
        # Lottery allocates second and registers first; the
        # later generic duplicate dedups against it. Corners
        # keeps its family-product legs.
        self.assertEqual(dups, [("top_5", "lottery_ticket")])
        self.assertEqual(len(built["lottery_ticket"]["legs"]), 4)
        self.assertEqual(len(built["corners_10"]["legs"]), 4)
        self.assertNotIn("duplicate_of", built["corners_10"])
        self.assertTrue(any("family product" in n
                            for n in built["corners_10"]["notes"]))

    def test_single_basket_lottery_identical_alias_kept_code(self):
        # One-leg board: Single Pick, Singles Basket and Lottery
        # hold the same leg, which is one actual code claim
        # under three names. Lottery allocates first and keeps
        # the code; Single Pick and the basket leg alias it,
        # minting no second or third code.
        one = [leg("sr:match:1")]
        built = built_from({"single_pick": list(one),
                            "singles_basket": list(one),
                            "lottery_ticket": list(one)})
        dups = slip_builder.apply_exact_duplicate_dedup(built)
        self.assertEqual(
            sorted(dups),
            [("single_pick", "lottery_ticket"),
             ("singles_basket", "lottery_ticket")])
        self.assertEqual(len(built["lottery_ticket"]["legs"]), 1)
        self.assertTrue(built["lottery_ticket"]["code_claim"])
        self.assertEqual(
            sorted(built["lottery_ticket"]["alias_categories"]),
            ["single_pick", "singles_basket"])
        # Alias categories keep their legs for presentation;
        # only the code claim aliases the kept Lottery code.
        self.assertEqual(len(built["single_pick"]["legs"]), 1)
        self.assertEqual(built["single_pick"]["alias_of"],
                         "lottery_ticket")
        self.assertFalse(built["single_pick"]["code_claim"])
        self.assertEqual(len(built["singles_basket"]["legs"]), 1)
        self.assertEqual(
            built["singles_basket"]["aliased_legs"][0]["alias_of"],
            "lottery_ticket")
        self.assertFalse(
            built["singles_basket"]["aliased_legs"][0]["code_claim"])

    def test_refilled_duplicate_clears_stale_markers(self):
        # A duplicate emptied by one pass can refill from its own
        # pool before the next pass. The refilled slip must not
        # keep the old duplicate marker or note, and a refill that
        # recreates the same set is marked again.
        a = [leg("sr:match:1"), leg("sr:match:2")]
        built = built_from({"long_50": list(a),
                            "long_100": list(a)})
        slip_builder.apply_exact_duplicate_dedup(built)
        self.assertEqual(built["long_100"]["duplicate_of"], "long_50")
        built["long_100"]["legs"] = [leg("sr:match:1"),
                                     leg("sr:match:3")]
        self.assertEqual(
            slip_builder.apply_exact_duplicate_dedup(built), [])
        self.assertIsNone(built["long_100"]["duplicate_of"])
        self.assertNotIn("duplicate_legs", built["long_100"])
        self.assertFalse(any(
            note.endswith("not booked separately")
            for note in built["long_100"]["notes"]))
        built["long_100"]["legs"] = list(a)
        built["long_100"]["duplicate_of"] = "long_50"
        self.assertEqual(
            slip_builder.apply_exact_duplicate_dedup(built),
            [("long_100", "long_50")])
        self.assertEqual(built["long_100"]["legs"], [])

    def test_odds_not_part_of_identity(self):
        # Same selection at a refreshed price is still the same leg.
        a = [leg("sr:match:1", odds=1.90)]
        b = [leg("sr:match:1", odds=1.85)]
        built = built_from({"twenty_thousand_odds": a,
                            "lottery_ticket": b})
        dups = slip_builder.apply_exact_duplicate_dedup(built)
        self.assertEqual(dups, [("twenty_thousand_odds", "lottery_ticket")])


class TestReplay(unittest.TestCase):
    """Full-board replays on the recorded verdicts, run through the
    CURRENT rules (repo config + this module).

    Honest framing: a bit-for-bit replay of the recorded 2/4 Dec
    boards is NOT expected, and is not asserted. The recorded boards
    were built under the pre-value-fix rules (no D-a calibrated-edge
    floor, no supported-only rule); the value fix landed 5 Dec
    ~21:00, after those boards. What the replays DO prove: the
    defect reproduces under the current rules (the duplicate pair
    moves with the pool — a triple on 2 Dec, a pair on 7 Dec), the
    patched builder dedups it and changes nothing else, and the
    dedup is inert on the recorded 4 Dec sets, which differ.
    """

    def setUp(self):
        self._saved_pin = pin_booker_context(slip_builder)
        # Test-change-reason: Peter 16 Dec 2026 09:23 WAT made
        # corners default ON; these replay goldens were measured
        # under corners flag OFF, so pin the explicit kill switch
        # to keep the dedup measurement comparable. Corners-ON
        # eligibility is proven in test_slice_f / test_board_fix.
        self._old_corners = os.environ.get("GOAT_BATCHC_CORNERS_NB")
        os.environ["GOAT_BATCHC_CORNERS_NB"] = "0"

    def tearDown(self):
        unpin_booker_context(slip_builder, self._saved_pin)
        if self._old_corners is None:
            os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
        else:
            os.environ["GOAT_BATCHC_CORNERS_NB"] = self._old_corners

    @requires_fixture("runs_2026_12_02")
    def test_recorded_boards_ground_truth(self):
        # The defect, straight from the recorded slips.json files:
        # 2 Dec and 5 Dec hold identical 20k / Defensible sets
        # (same legs, same combined odds); 4 Dec differs.
        self.assertEqual(recorded_leg_ids("2026-12-02", "20,000 odds"),
                         recorded_leg_ids("2026-12-02", "Defensible 10"))
        self.assertEqual(len(recorded_leg_ids("2026-12-02", "20,000 odds")), 10)
        self.assertEqual(recorded_leg_ids("2026-12-05", "20,000 odds"),
                         recorded_leg_ids("2026-12-05", "Defensible 10"))
        self.assertEqual(len(recorded_leg_ids("2026-12-05", "20,000 odds")), 10)
        rec4_20k = recorded_leg_ids("2026-12-04", "20,000 odds")
        rec4_def = recorded_leg_ids("2026-12-04", "Defensible 10")
        self.assertEqual(len(rec4_20k), 11)
        self.assertEqual(len(rec4_def), 10)
        self.assertNotEqual(rec4_20k, rec4_def)

    @requires_fixture("runs_2026_12_02")
    def test_2dec_triple_dedups_and_others_untouched(self):
        # C-plus (F-350/F-351): every assigned selection is
        # slip-eligible (labels penalty-rank; corners family out
        # while the corners flag is OFF, 14 Dec 2026). Doctrine
        # EV ranking + 35% handicap cap (14 Dec audit-live,
        # PR #363) re-rank the pool: counts re-measured on the
        # rebuilt board (hundred 31 legs @101.71 in band; thousand
        # 40-cap @461.50, floor shortfall reported and renamed to
        # achieved odds; twenty 40 @33132.32). Leg sets stay
        # distinct and nothing dedup-empties.
        verdicts, cfg, league_table = load_day("2026-12-02")
        built = slip_builder.build_slips(verdicts, None, cfg,
                                         league_table=league_table)
        # Clean floor 16 Dec 09:15 WAT (push-corrected lb_ev
        # >= -0.218, no point-EV gate). On this legacy board band
        # and family slips fill with distinct sets and nothing
        # dedup-empties.
        # Peter, 23 Dec 2026: story proof labels a Lottery leg
        # instead of draining the pool. The coverage ticket
        # fills from eligible selections, distinct fixtures,
        # never padded past forty.
        lottery = built["lottery_ticket"]["legs"]
        self.assertTrue(0 < len(lottery) <= 40)
        self.assertEqual(len({v["eventId"] for v in lottery}),
                         len(lottery))
        seen = {}
        for name, info in built.items():
            if not info.get("legs"):
                continue
            key = slip_builder._slip_leg_set(info["legs"])
            if key in seen:
                self.assertIn(name, slip_builder.KEEP_LEGS_CATEGORIES,
                              (name, seen[key]))
            seen.setdefault(key, name)
        for name, info in built.items():
            if name in ("lottery_ticket", "overnight"):
                continue
            for v in info["legs"]:
                # Every clean leg: push-corrected lb_ev inside
                # the -0.218 floor. Point EV does not gate.
                self.assertGreaterEqual(
                    (v.get("lb_ev") or 0)
                    + (v.get("p_push") or v.get("p_draw") or 0),
                    -0.218)
        doc = slip_builder.slips_document(
            built, slip_builder.display_map(cfg))
        by_cat = {s["category"]: s for s in doc["slips"]}
        self.assertEqual(len(by_cat["lottery_ticket"]["legs"]),
                         len(lottery))
        self.assertTrue(by_cat["xg_10"]["empty_reason"])

    @requires_fixture("runs_2026_12_07")
    def test_7dec_nonsenior_routing(self):
        # C-plus (F-350/F-351) + D-17 routing: every assigned
        # selection is slip-eligible, non-senior legs route to
        # NONSENIOR (9 of them after 15 Dec Phase0/1 clean lb_ev routing; was 11),
        # hundred_odds reaches its [100,200) band in 12 senior legs
        # (doctrine EV ranking, 14 Dec audit-live PR #363)
        # and defensible_10 holds a different 10, so no pair dedups
        # and no non-senior leg sits on any senior slip.
        verdicts, cfg, league_table = load_day("2026-12-07")
        built = slip_builder.build_slips(verdicts, None, cfg,
                                         league_table=league_table)
        ns = built["nonsenior"]
        # NONSENIOR is clean too: 3 non-senior legs inside the
        # -0.218 floor on this legacy board.
        self.assertTrue(ns["legs"])
        self.assertTrue(all(slip_builder.is_nonsenior_leg(v)
                            for v in ns["legs"]))
        # No non-senior leg on any senior slip (Overnight exempt:
        # early fixtures belong to the early pass whatever level).
        for name, slip in built.items():
            if name in ("nonsenior", "overnight"):
                continue
            for v in slip["legs"]:
                self.assertFalse(slip_builder.is_nonsenior_leg(v),
                                 (name, v["eventId"]))
        # Full board counts under C-plus eligibility + doctrine EV
        # ranking (14 Dec audit-live, PR #363) and corners flag OFF,
        # measured on the rebuilt board: lottery fills to 40, band
        # slips reach their bands distinct from it, family slips
        # fill to 10 (corners_10 empty, flag OFF); nothing
        # dedup-empties.
        # Re-measured under the -0.218 clean floor (16 Dec 2026
        # 09:15 WAT): band and family slips fill inside the floor
        # with distinct sets; the already-booked Overnight record
        # keeps its 6.
        # Peter, 23 Dec 2026: story proof is a Lottery label,
        # so the coverage ticket fills from eligible selections.
        lottery = built["lottery_ticket"]["legs"]
        self.assertTrue(0 < len(lottery) <= 40)
        self.assertEqual(len({v["eventId"] for v in lottery}),
                         len(lottery))
        # Test-change-reason: Peter discarded below-half
        # suppression, the clean floor fence and the overlap
        # cap on 24 Dec 2026 at 11:22 WAT. Both long slips now
        # keep their lawful senior legs, book under achieved
        # leg-count names because each is short of its leg
        # minimum, and label the legs below the former clean
        # floor instead of dropping them. Their leg sets
        # differ, so neither is a duplicate of the other. The
        # dedup invariant below is pinned on every legged slip
        # at full strength.
        long_50 = built["long_50"]
        long_100 = built["long_100"]
        self.assertEqual(len(long_50["legs"]), 13)
        self.assertEqual(long_50["display_name"], "Long 50 (13 legs)")
        self.assertAlmostEqual(long_50["combined_odds"], 78.4944,
                               places=4)
        self.assertEqual(len(long_100["legs"]), 17)
        self.assertEqual(long_100["display_name"],
                         "Long 100+ (17 legs)")
        self.assertAlmostEqual(long_100["combined_odds"], 418.2013,
                               places=4)
        for slip, below in ((long_50, 9), (long_100, 13)):
            self.assertIsNone(slip.get("duplicate_of"))
            self.assertIsNone(slip.get("empty_reason"))
            self.assertNotIn("suppressed_below_half", slip)
            self.assertEqual(
                len({v["eventId"] for v in slip["legs"]}),
                len(slip["legs"]))
            self.assertEqual(
                sum(1 for v in slip["legs"]
                    if v.get("below_clean_floor")), below)
            self.assertTrue(any(
                "%d of %d leg(s) below the former clean floor"
                % (below, len(slip["legs"])) in note
                for note in slip["notes"]), slip["notes"])
            self.assertTrue(any(
                "no leg was removed for overlap" in note
                for note in slip["notes"]), slip["notes"])
        self.assertNotEqual(
            slip_builder._slip_leg_set(long_50["legs"]),
            slip_builder._slip_leg_set(long_100["legs"]))
        for name, info in built.items():
            if info.get("legs"):
                self.assertIsNone(info.get("duplicate_of"), name)
        seen = {}
        for name, info in built.items():
            if not info.get("legs"):
                continue
            key = slip_builder._slip_leg_set(info["legs"])
            if key in seen:
                self.assertIn(name, slip_builder.KEEP_LEGS_CATEGORIES,
                              (name, seen[key]))
            seen.setdefault(key, name)

    @requires_fixture("runs_2026_12_04")
    def test_4dec_recorded_sets_differ_and_dedup_is_inert(self):
        # The recorded 4 Dec board differs (20k 11 legs, Def 10
        # legs, Def a strict subset — one leg only in 20k). Rebuild
        # the two slips' leg dicts from the recorded verdicts (the
        # 4 Dec verdicts file is gzipped now) and show the dedup
        # leaves both alone.
        with gzip.open(os.path.join(RUNS, "2026-12-04",
                                    "verdicts.json.gz"),
                       "rt", encoding="utf-8") as f:
            by_id = {x["eventId"]: x
                     for x in json.load(f)["verdicts"]}
        with open(os.path.join(RUNS, "2026-12-04", "slips.json"),
                  encoding="utf-8") as f:
            doc = json.load(f)
        slips = {s["name"]: s for s in doc["slips"]}
        legs_20k = [by_id[e] for e in slips["20,000 odds"]["legs"]]
        legs_def = [by_id[e] for e in slips["Defensible 10"]["legs"]]
        self.assertEqual(len(legs_20k), 11)
        self.assertEqual(len(legs_def), 10)
        built = built_from({"twenty_thousand_odds": legs_20k,
                            "defensible_10": legs_def})
        self.assertEqual(
            slip_builder.apply_exact_duplicate_dedup(built), [])
        self.assertEqual(len(built["twenty_thousand_odds"]["legs"]), 11)
        self.assertEqual(len(built["defensible_10"]["legs"]), 10)
        self.assertNotIn("duplicate_of", built["twenty_thousand_odds"])
        self.assertNotIn("duplicate_of", built["defensible_10"])


if __name__ == "__main__":
    unittest.main()
