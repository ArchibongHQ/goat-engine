"""Seeded tests: Arbiter slips, booking guard, Karpathy audit layer.

Live. No bookmaker in tests, no stakes.
"""
import os
import random
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import arbiter_booking as booking
import arbiter_slips as slips_mod
import karpathy_audit as karpathy

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
ALL_TAGS = ["singles", "over_1_5", "paired_scoring", "goals",
            "corners", "halves", "clean_sheet_yes",
            "value", "ev_plus", "lottery", "nonsenior", "overnight", "xg"]


def pick(i, **kw):
    leg = {"source": "arbiter_final", "event_id": "ev%d" % i,
           "market": "Over/Under", "specifier": "2.5", "outcome": "Over",
           "odds": 1.50, "probability": 0.70, "lower_bound_ev": -0.05,
           "slip_score": 100 - i, "tags": list(ALL_TAGS),
           "kickoff": (NOW + timedelta(hours=5)).isoformat()}
    leg.update(kw)
    return leg


def seeded_picks(n=60):
    rng = random.Random(20261219)
    return [pick(i, odds=round(rng.uniform(1.2, 2.2), 2),
                 probability=round(rng.uniform(0.5, 0.85), 3))
            for i in range(n)]


def board(**kw):
    base = {"board_id": "2026-12-20", "gate_passed": True,
            "withheld": False, "built_at": NOW.isoformat()}
    base.update(kw)
    return base


def live_from(picks, odds_scale=1.0):
    by_id = {slips_mod.leg_identity(p): p for p in picks}

    def lookup(identity):
        leg = by_id.get(identity)
        if leg is None:
            return None
        out = dict(leg)
        out["odds"] = round(float(leg["odds"]) * odds_scale, 4)
        return out
    return lookup


# Slip set

def test_final_set_one_name_one_definition():
    defs = slips_mod.definitions()
    keys = [d["key"] for d in defs]
    # Twenty-six active board categories plus Feeling Lucky
    # as a separate WhatsApp-only special, Peter 28 Dec 2026
    # Best 40 five included. Six categories retired on
    # 23 Dec 2026 never build.
    assert len(keys) == len(set(keys)) == 27
    assert "steady_2" in keys and "double_pick" not in keys
    assert "short_5" not in keys and "top_5" not in keys
    assert not set(keys) & {
        "top_3_slip_score", "top_5_slip_score",
        "top_8_slip_score", "non_under_three",
        "verified_three", "plus_line_away_five"}
    board = [d for d in defs if d["gate_class"] != "special"]
    assert len(board) == 26
    assert sum(d["gate_class"] == "core" for d in board) == 13
    assert sum(d["gate_class"] == "optional" for d in board) == 13
    assert all(d["slip_key"].startswith("arbiter-v2:") for d in defs)
    assert all(d["pool"] == "arbiter_final_only" for d in defs
               if not d["key"].endswith("best_40"))
    assert not set(keys) & set(slips_mod.PRESENTATION)


def test_retired_key_revival_refused():
    bad = [{"key": "verified_three", "display": "Verified Three"}]
    try:
        slips_mod.validate_definitions(bad)
        raise AssertionError("retired key accepted")
    except ValueError:
        pass


def test_engine_picks_printed_never_built():
    engine = [pick(1, source="goat"), pick(2, source="oracle")]
    printed = slips_mod.print_engine_picks(engine)
    assert all(p["booked"] is False for p in printed)
    built = slips_mod.build_slips(engine)
    assert all(not s["legs"] for s in built)


def test_exposure_cap_and_overlap_printed():
    # Test-change-reason: Peter 11:22 WAT 24 Dec 2026 discarded
    # the overlap cap as a fence. Exposure past the old cap of
    # three core appearances is retained, and the overlap count
    # prints in every slip metric instead of trimming legs.
    built = slips_mod.build_slips(seeded_picks(60))
    counts = {}
    for slip in built:
        # Optional, Lottery, Singles Basket and Feeling Lucky
        # do not spend core appearances.
        if slip["group"] != "core" or slip["key"] in (
                "lottery_ticket", "singles_basket"):
            continue
        for leg in slip["legs"]:
            ident = slips_mod.leg_identity(leg)
            counts[ident] = counts.get(ident, 0) + 1
    assert max(counts.values()) > 3
    assert all(s["metrics"]["overlap_count"] is not None
               for s in built)
    assert max(s["metrics"]["overlap_count"]
               for s in built) >= max(counts.values())


def test_metrics_and_thin_ships_short_never_padded():
    built = slips_mod.build_slips([pick(1), pick(2)])
    double = next(s for s in built if s["key"] == "steady_2")
    assert len(double["legs"]) == 2
    assert abs(double["metrics"]["joint_probability"] - 0.49) < 1e-9
    assert abs(double["metrics"]["one_in_n"] - 1 / 0.49) < 1e-6
    assert double["metrics"]["implied_probability"] is not None
    assert double["metrics"]["ev"] is not None
    short = next(s for s in built if s["key"] == "steady_5")
    assert len(short["legs"]) <= 2 and short["ships_short"] is True


def test_clean_floor_and_lottery_label():
    # Test-change-reason: Peter 11:22 WAT 24 Dec 2026 discarded
    # the clean floor as a fence. Below-floor legs are retained
    # on clean categories, singles and Lottery alike, stamped
    # below_clean_floor with a ranking penalty and labelled
    # with the literal words cautious value margin below. The Lottery label
    # itself stays.
    poor = [pick(i, lower_bound_ev=-0.30) for i in range(10)]
    built = slips_mod.build_slips(poor)
    for key in ("banker_treble", "single_pick", "singles_basket",
                "lottery_ticket"):
        slip = next(s for s in built if s["key"] == key)
        assert slip["legs"], key
        assert all(leg["below_clean_floor"] is True
                   for leg in slip["legs"]), key
        assert all(leg["clean_floor_penalty_pts"] > 0
                   for leg in slip["legs"]), key
        assert any("cautious value margin below" in note
                   for note in slip["notes"]), key
    lottery = next(s for s in built if s["key"] == "lottery_ticket")
    assert lottery["labelled_lottery"] is True


def test_under_and_gg_no_never_built():
    legs = [pick(1, outcome="Under"), pick(2, market="GG", outcome="GG No"),
            pick(3)]
    built = slips_mod.build_slips(legs)
    used = {l["event_id"] for s in built for l in s["legs"]}
    assert used == {"ev3"}


def test_trial_terms_and_kill_lines():
    built = slips_mod.build_slips(seeded_picks(20))
    trial = next(s for s in built if s["key"] == "single_pick")
    assert trial["trial"]["scored_days"] == 14
    assert trial["trial"]["kill_singles_equivalent_profit_units"] == -7.0
    verdict = slips_mod.trial_verdict(
        {"scored_days": 14, "full_days": 14,
         "singles_equivalent_profit_units": -7.5})
    assert verdict["verdict"] == "killed"
    assert slips_mod.trial_verdict(
        {"scored_days": 14, "full_days": 9,
         "singles_equivalent_profit_units": 1.0})["verdict"] == "kept_on_probation"


def test_split_at_fifty():
    chunks = slips_mod.split_for_booking([pick(i) for i in range(120)])
    assert [len(c) for c in chunks] == [50, 50, 20]


# Booking

def test_booking_final_only_and_idempotent_manifest():
    picks = seeded_picks(30)
    built = slips_mod.build_slips(picks)
    minted = []
    result = booking.book_final_slips(
        built, board(), live_from(picks),
        lambda legs: minted.append(legs) or "CODE%02d" % len(minted), now=NOW)
    assert result["status"] == "booked" and result["codes"]
    assert result["manifest"]["manifest_hash_kind"].endswith("not_signature")
    again = booking.book_final_slips(
        built, board(), live_from(picks),
        lambda legs: "NEW", now=NOW, existing_manifest=result["manifest"])
    assert again["status"] == "already_booked" and again["minted"] is False
    assert again["codes"] == result["codes"]


def test_withheld_and_stale_zero_codes():
    built = slips_mod.build_slips(seeded_picks(10))
    for bad_board in (board(withheld=True), board(gate_passed=False),
                      board(built_at=(NOW - timedelta(hours=9)).isoformat())):
        result = booking.book_final_slips(
            built, bad_board, live_from(seeded_picks(10)),
            lambda legs: "X", now=NOW)
        assert result["status"] == "refused" and result["codes"] == []


def test_adverse_drift_kept_flagged_never_substitutes_loser():
    # Peter 24 Dec 2026: drift flags, never drops.
    final = pick(1, odds=2.0)
    loser = pick(2, odds=2.0, source="oracle")
    slip = {"key": "single_pick", "slip_key": "arbiter-v2:single_pick",
            "display": "Single Pick", "bookable": True, "legs": [final]}

    def lookup(identity):
        if identity == slips_mod.leg_identity(final):
            out = dict(final)
            out["odds"] = 1.40
            return out
        return dict(loser)

    result = booking.book_final_slips([slip], board(), lookup,
                                      lambda legs: "CODE01", now=NOW)
    assert result["codes"][0]["bound_odds"] == [1.40]
    assert result["dropped"] == []


def test_exactly_25_percent_drift_passes_flagged():
    final = pick(1, odds=2.0)
    slip = {"key": "single_pick", "slip_key": "arbiter-v2:single_pick",
            "display": "Single Pick", "bookable": True, "legs": [final]}
    result = booking.book_final_slips(
        [slip], board(), live_from([final], odds_scale=0.75),
        lambda legs: "CODE01", now=NOW)
    assert result["codes"] and result["codes"][0]["bound_odds"] == [1.5]


def test_kickoff_buffer_and_stake_refused():
    soon = pick(1, kickoff=(NOW + timedelta(seconds=600)).isoformat())
    slip = {"key": "single_pick", "slip_key": "arbiter-v2:single_pick",
            "display": "Single Pick", "bookable": True, "legs": [soon]}
    result = booking.book_final_slips([slip], board(), live_from([soon]),
                                      lambda legs: "X", now=NOW)
    assert result["codes"] == []
    staked = dict(slip, legs=[dict(pick(1), stake=100)])
    result = booking.book_final_slips([staked], board(),
                                      live_from([pick(1)]),
                                      lambda legs: "X", now=NOW)
    assert result["status"] == "refused" and result["codes"] == []


def test_singles_basket_one_code_per_leg():
    picks = [pick(i) for i in range(4)]
    built = slips_mod.build_slips(picks)
    basket = [s for s in built if s["key"] == "singles_basket"]
    minted = []
    result = booking.book_final_slips(
        basket, board(), live_from(picks),
        lambda legs: minted.append(legs) or "CODE%02d" % len(minted), now=NOW)
    assert len(result["codes"]) == len(basket[0]["legs"])
    assert all(len(c["legs"]) == 1 for c in result["codes"])


# Karpathy

def seeded_rows(days=20, per_day=30):
    rng = random.Random(7)
    rows = []
    for day in range(days):
        for _ in range(per_day):
            outcome = 1 if rng.random() < 0.7 else 0
            rows.append({"date": "2026-12-%02d" % (day + 1),
                         "outcome": outcome, "baseline_p": 0.55,
                         "candidate_p": 0.70})
    return rows


def change(**kw):
    base = {"target": "arbiter.margin_points", "value": 5.0,
            "previous_value": 4.0, "proposer": "loop", "kind": "config"}
    base.update(kw)
    return base


def test_walk_forward_no_future_leak():
    result = karpathy.walk_forward(seeded_rows())
    for fold in result["folds"]:
        assert max(fold["train_days"]) < fold["test_day"]


def test_auto_keep_live_past_bars():
    verdict = karpathy.decide_cycle(
        change(), seeded_rows(), {"id": "reviewer", "tests_green": True},
        {"id": "scorer"})
    assert verdict["verdict"] == "auto_keep_live"
    assert verdict["promotion_requires_owner"] is False
    assert verdict["rollback"]["restore_value"] == 4.0


def test_one_change_and_separate_reviewer_scorer():
    rows = seeded_rows()
    assert karpathy.decide_cycle(
        [change(), change()], rows,
        {"id": "r", "tests_green": True}, {"id": "s"})["verdict"] == "refused"
    assert karpathy.decide_cycle(
        change(), rows, {"id": "loop", "tests_green": True},
        {"id": "s"})["reason"] == "reviewer_must_not_be_proposer"
    assert karpathy.decide_cycle(
        change(), rows, {"id": "r", "tests_green": True},
        {"id": "loop"})["reason"] == "loop_never_own_scorer"


def test_never_verifier_scorer_and_owner_gates():
    rows = seeded_rows()
    for target in ("verifier.tolerance", "scorer.weights"):
        verdict = karpathy.decide_cycle(
            change(target=target), rows,
            {"id": "r", "tests_green": True}, {"id": "s"})
        assert verdict["verdict"] == "owner_gate"
    for kind in ("spend", "promotion_to_live", "proof_bar_change",
                 "standing_rule_change", "gate_change"):
        verdict = karpathy.decide_cycle(
            change(kind=kind), rows,
            {"id": "r", "tests_green": True}, {"id": "s"})
        assert verdict["verdict"] == "owner_gate", kind
    verdict = karpathy.decide_cycle(
        change(value=99.0), rows, {"id": "r", "tests_green": True},
        {"id": "s"})
    assert verdict["verdict"] == "owner_gate"


def test_live_proof_and_kill_bars():
    ready = {"scored_days": 14, "fixtures": 1000, "disagreements": 300,
             "clv_coverage": 0.9, "no_worse_than_parents_and_fair": True,
             "chosen_beats_rejected_paired": True,
             "integrity_drills_zero_faults": True}
    assert karpathy.live_proof(ready)["verdict"] == \
        "live_proof_passed"
    short = dict(ready, fixtures=999)
    assert karpathy.live_proof(short)["verdict"] == "live_continue"
    killed = dict(ready, integrity_fault=True)
    result = karpathy.live_proof(killed)
    assert result["verdict"] == "kill_live_booking"
    assert result["booking_stops"] is True
    brier = dict(ready, decided=300,
                 brier_worse_than_both_parents_and_fair=True)
    assert karpathy.live_proof(brier)["booking_stops"] is True


def test_promoted_rollback_needs_owner():
    assert karpathy.rollback_record(change(), promoted=True)["verdict"] == \
        "owner_gate"
    assert karpathy.rollback_record(
        change(), promoted=True, owner_approved=True)["verdict"] == \
        "rollback_ready"


def load_tests(loader, tests, pattern):
    """Collect the plain seeded functions in the unittest suite.

    Without this hook the module imports cleanly and the full suite
    silently runs none of these 21 tests.
    """
    suite = unittest.TestSuite()
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            suite.addTest(unittest.FunctionTestCase(fn))
    return suite
