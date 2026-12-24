import copy, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import slip_builder as sb
import slip_eligibility as se
import exposure_cap as ec

CFG = sb.load_config(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "slips_config.json"))

def verdict(eid=1, audit="SUPPORTED", trigger="NONE", thin=False, market="Over/Under",
            outcome="Over 1.5", family="totals", story_disagrees=False, story_data=80):
    return {"eventId": eid, "home": "H%d" % eid, "away": "A%d" % eid, "league": "L",
            "level": "senior", "kickoff_wat": "2026-12-18 20:00", "verdict": "SELECTION",
            "market": market, "outcome": outcome, "specifier": "total=1.5", "market_id": "18",
            "market_family": family, "odds": 1.8, "raw_prob": 65.0, "confidence": 65.0,
            "value_edge": 5.0, "ev_value": 5.0, "lb_ev": 0.05, "implied_prob": 55.6, "c_hat": 65.0, "combined_score": 60.0, "thin_data": thin,
            "story_disagrees": story_disagrees, "story_data_100": story_data,
            "goal_verifier": {"action": "KEEP", "trigger": trigger,
                              "evidence_audit": {"verdict": audit},
                              "agreement": {"agree": not story_disagrees}},
            "evaluated_families": {}}

def test_not_supported_blocks_all_slips():
    v = verdict(audit="NOT_SUPPORTED")
    assert sb.eligibility(v, CFG)[0] is False
    for cat in ("banker_treble", "lottery_ticket", "corners_10", "overnight"):
        ok, reasons = sb.slip_admission(v, CFG, cat)
        assert not ok and "audit_not_supported" in reasons, (cat, reasons)

def test_swap_target_not_supported_blocks():
    v = verdict(audit="SUPPORTED")
    v["goal_verifier"] = {"action": "SWAP", "trigger": "GOAL_AUDIT",
                          "evidence_audit": {"verdict": "SUPPORTED"},
                          "swap_target_audit": {"verdict": "NOT_SUPPORTED"}}
    assert sb.eligibility(v, CFG)[0] is False

def test_m1_labels_and_penalty_ranks_clean_and_lottery():
    # Peter probe ruling, 24 Dec 2026: M1 prints and
    # penalty-ranks. It is not a clean-slip fence.
    v = verdict(trigger="M1")
    ok, reasons = sb.slip_admission(v, CFG, "banker_treble")
    assert ok and reasons == []
    ok, reasons = sb.slip_admission(v, CFG, "lottery_ticket")
    assert ok and reasons == []
    assert sb.speculative_labels(v, CFG) == ["m1_hard_trigger"]
    assert "m1_hard_trigger" in sb.slip_ranking_labels(
        v, CFG, "banker_treble")
    assert sb.penalty_pts(v) > sb.penalty_pts(verdict())

def test_thin_blocks_all_slips():
    v = verdict(thin=True)
    assert sb.eligibility(v, CFG) == (False, "thin_data")
    for cat in ("banker_treble", "lottery_ticket", "xg_10", "nonsenior", "overnight"):
        assert not sb.slip_admission(v, CFG, cat)[0], cat

def test_story_weak_unverifiable_labels_clean_penalty_up():
    weak = verdict(audit="UNVERIFIABLE", story_disagrees=True, story_data=30)
    ok, reasons = sb.slip_admission(weak, CFG, "banker_treble")
    assert ok and reasons == []
    labels = sb.slip_ranking_labels(weak, CFG, "banker_treble")
    assert "story_weak_disagreement" in labels
    assert "audit_unverifiable" in labels
    assert sb.slip_admission(weak, CFG, "lottery_ticket")[0]
    plain = verdict(audit="UNVERIFIABLE", story_disagrees=False)
    assert sb.penalty_pts(weak) >= sb.penalty_pts(plain) + 25
    # strong story disagreement alone does not block clean
    strong = verdict(audit="SUPPORTED", story_disagrees=True, story_data=90)
    assert sb.slip_admission(strong, CFG, "banker_treble")[0]

def corners_verdict(audit="SUPPORTED", with_lambda=True):
    v = verdict(audit=audit, market="Corners - Over/Under", outcome="Over 7.5", family="corners")
    reason = ("Corner lambdas H 5.8 / A 3.7 / total 9.5 (last-5, n=5, "
              "shrunk to league mean 4.75/team).") if with_lambda else "no lambda recorded"
    v["evaluated_families"] = {"corners": {"best_line": {
        "market": "Corners - Over/Under", "outcome": "Over 7.5", "specifier": "total=7.5",
        "market_id": "166", "odds": 1.9, "raw_prob": 60.0, "value_edge": 5.0,
        "confidence": 60.0, "combined_score": 55.0}, "reason": reason}}
    return v

def test_corners_audit_and_lambda_label_not_fence():
    # Test-change-reason (24 Dec 2026 corners funnel fix): the
    # supported-only corners fence was audit-staged and judged the
    # fixture pick in another market. Weak audit and an unsourced
    # lambda record now label and penalty-rank the exact leg
    # (C-plus); they do not block it. NOT_SUPPORTED still blocks.
    assert sb.slip_admission(corners_verdict(), CFG, "corners_10")[0]
    weak = corners_verdict(audit="WEAKLY_SUPPORTED")
    ok, r = sb.slip_admission(weak, CFG, "corners_10")
    assert ok and "corners_audit_not_supported" not in r
    assert "corners_audit_weakly_supported" in weak["gate_labels"]
    bare = corners_verdict(with_lambda=False)
    ok, r = sb.slip_admission(bare, CFG, "corners_10")
    assert ok and "corners_lambda_unsourced" in bare["gate_labels"]
    unver = corners_verdict(audit="UNVERIFIABLE")
    ok, r = sb.slip_admission(unver, CFG, "banker_treble")
    assert ok and "corners_audit_unverifiable" in unver["gate_labels"]
    ok, r = sb.slip_admission(
        corners_verdict(audit="NOT_SUPPORTED"), CFG, "corners_10")
    assert not ok and "audit_not_supported" in r

def test_corners_weak_audit_and_missing_lambda_label_not_fence():
    assert sb.slip_admission(corners_verdict(), CFG, "corners_10")[0]
    weak = corners_verdict(audit="WEAKLY_SUPPORTED")
    ok, r = sb.slip_admission(weak, CFG, "corners_10")
    assert ok and r == []
    assert "audit_weakly_supported" in sb.slip_ranking_labels(
        weak, CFG, "corners_10")
    no_lambda = corners_verdict(with_lambda=False)
    ok, r = sb.slip_admission(no_lambda, CFG, "corners_10")
    assert ok and r == []
    assert "corners_lambda_unsourced" in sb.slip_ranking_labels(
        no_lambda, CFG, "corners_10")
    unverifiable = corners_verdict(audit="UNVERIFIABLE")
    assert sb.slip_admission(unverifiable, CFG, "banker_treble")[0]
    assert "audit_unverifiable" in sb.slip_ranking_labels(
        unverifiable, CFG, "banker_treble")

def test_family_alt_fields_and_clean_sheet():
    v = verdict(audit="SUPPORTED")
    v["evaluated_families"] = {"clean_sheet": {"best_line": {
        "market": "Clean Sheet - Home", "outcome": "Yes", "specifier": "",
        "market_id": "99", "odds": 2.1, "raw_prob": 55.0, "value_edge": 5.0,
        "confidence": 55.0, "combined_score": 50.0}, "reason": "x"}}
    leg = sb._family_synthetic_leg(v, "clean_sheet", v["evaluated_families"]["clean_sheet"]["best_line"])
    assert leg["board_pick"]["market"] == "Over/Under"
    assert leg["slip_leg"]["market"] == "Clean Sheet - Home"
    assert leg["alt_reason"]
    assert sb.slip_admission(leg, CFG, "clean_sheet", verdict=v)[0]
    bare = dict(leg); bare.pop("board_pick"); bare.pop("slip_leg"); bare.pop("alt_reason")
    ok, r = sb.slip_admission(bare, CFG, "clean_sheet", verdict=v)
    assert not ok and "clean_sheet_alt_undisclosed" in r
    # Test-change-reason: supported-only nowhere (24 Dec 2026).
    # A weakly supported clean sheet leg ranks with its label;
    # NOT_SUPPORTED still fences every category.
    weak = verdict(audit="WEAKLY_SUPPORTED")
    ok, r = sb.slip_admission(leg, CFG, "clean_sheet", verdict=weak)
    assert ok and "clean_sheet_audit_not_supported" not in r
    bad = verdict(audit="NOT_SUPPORTED")
    ok, r = sb.slip_admission(leg, CFG, "clean_sheet", verdict=bad)
    assert not ok and "audit_not_supported" in r
    assert ok and r == []
    assert "audit_weakly_supported" in sb.slip_ranking_labels(
        leg, CFG, "clean_sheet", verdict=weak)

def test_overlap_counts_alt_and_appearances():
    def board(third):
        return {name: {"legs": [{"eventId": 7, "market": m,
                                 "outcome": "Yes", "specifier": "",
                                 "odds": 1.8,
                                 "sourced_from":
                                     "family_best_line:x"}]}
                for name, m in [("banker_treble", "A"),
                                ("steady_2", "B"),
                                (third, "C"), ("steady_5", "D")]}
    # Test-change-reason: Value Picks is optional and exempt
    # only from the overlap cap (Peter, 23 Dec 2026 18:22 WAT).
    # With Value Picks third, core appearances are exactly
    # three and nothing is removed. With core Bold 10 third,
    # the fourth core appearance is removed, proving
    # alternative markets on one fixture count together.
    exempt = board("value_picks")
    removals = sb.apply_overlap_cap(copy.deepcopy(exempt), CFG)
    assert sum(removals.values()) == 0
    built = board("bold_10")
    removals = sb.apply_overlap_cap(copy.deepcopy(built), CFG)
    assert sum(removals.values()) == 1  # 4th core appearance over cap 3
    apps = ec.fixture_appearances(built)
    assert apps["7"] == ["banker_treble", "steady_2", "bold_10", "steady_5"]

def test_eligibility_table_same_function_and_disagreement_fails():
    vs = [verdict(eid=i) for i in range(1, 8)] + [verdict(eid=99, audit="NOT_SUPPORTED"),
                                                  verdict(eid=98, trigger="M1")]
    report = se.eligibility_report(vs, CFG)
    # Seven clean legs plus the M1 leg, which now labels and
    # penalty-ranks. Only NOT_SUPPORTED is excluded.
    assert report["categories"]["banker_treble"]["eligible"] == 8
    built = {"banker_treble": {"legs": [vs[0]]}}
    se.assert_eligibility_agreement(built, vs, CFG)  # no raise
    bad = {"banker_treble": {"legs": [vs[-2]]}}  # NOT_SUPPORTED leg
    try:
        se.assert_eligibility_agreement(bad, vs, CFG)
        raise AssertionError("disagreement not raised")
    except ValueError:
        pass

def test_concentration_visible():
    legs = [dict(verdict(eid=i), market="1st Half - Over/Under", outcome="Over 0.5")
            for i in range(1, 5)]
    conc = sb.concentration_report("banker_treble", legs, CFG)
    assert conc["halves_share"] == 1.0 and conc["cap"] == 0.35 and conc["over_cap"]

def test_gate_validate_slip_blocking():
    import slip_gate as sg
    v = verdict(eid=5, trigger="M1")
    # M1 labels and penalty-ranks on clean slips. On Lottery it
    # must still carry the printed speculative label.
    assert sg.validate_slip_blocking("banker_treble", [v], {"5": v}, CFG) == []
    assert sg.validate_slip_blocking("lottery_ticket", [v], {"5": v}, CFG)
    leg = dict(v); leg["speculative"] = True
    assert sg.validate_slip_blocking("lottery_ticket", [leg], {"5": v}, CFG) == []

if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn(); print("PASS", fn.__name__)
    test_gate_validate_slip_blocking(); print("PASS test_gate_validate_slip_blocking")
    print("%d passed" % (len(fns) + 1))

import unittest as _unittest
class _PlainFunctionTests(_unittest.TestCase):
    pass
def _register_plain_tests():
    # Register inside a function: a module-level loop leaves its
    # last value bound in globals, and that value is this class
    # itself, so the unittest loader finds the same TestCase
    # under two names and runs every test twice (20 Dec 2026
    # nightly: today_board_recompute errored twice).
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            setattr(_PlainFunctionTests, name,
                    lambda self, f=fn: f())
_register_plain_tests()
del _register_plain_tests
