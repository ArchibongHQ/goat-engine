"""Family pools, Steady pair, Goal Rush reserve, funnel census.

24 Dec 2026 defects: family pools read only the final selection
plus the in-set best line, and collapsed each fixture to one
option before the fences ran, so a fenced top option emptied the
fixture although another priced evaluated leg passed. EV+ and
Lottery read final selections only. Steady 2 accumulated the
shortest legs first and shipped 1.13 against its target of 2.
Goal Rush reserved only three of its eight legs and starved
under the overlap cap. No funnel census alarmed when clean
survival, defining fields or a family category collapsed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
import slip_builder as sb

CFG = sb.load_config(os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "slips_config.json"))
CATS = {c["name"]: c for c in CFG["categories"]}


def line(market, outcome, odds, conf, specifier="", market_id="900"):
    implied = round(100.0 / odds - 2.0, 1)
    return {"market": market, "outcome": outcome,
            "specifier": specifier, "market_id": market_id,
            "odds": odds, "raw_prob": conf, "confidence": conf,
            "implied_prob": implied,
            "value_edge": round(conf - implied - 4.0, 1),
            "raw_edge": round(conf - implied, 1),
            "combined_score": 55.0,
            "ev_value": round(conf * odds - 100.0, 1)}


def verdict(eid=1, audit="SUPPORTED", odds=1.8, conf=65.0,
            market="Over/Under", outcome="Over 1.5",
            family="totals", specifier="total=1.5"):
    implied = round(100.0 / odds - 2.0, 1)
    return {"eventId": eid, "home": "H%s" % eid, "away": "A%s" % eid,
            "league": "L", "level": "senior",
            "kickoff_wat": "2026-12-24 20:00",
            "verdict": "SELECTION", "market": market,
            "outcome": outcome, "specifier": specifier,
            "market_id": "18", "market_family": family,
            "odds": odds, "raw_prob": conf, "confidence": conf,
            "c_hat": conf, "value_edge": round(conf - implied - 4, 1),
            "ev_value": round(conf * odds - 100.0, 1),
            "implied_prob": implied, "combined_score": 60.0,
            "thin_data": False, "story_disagrees": False,
            "story_pick": {"market": market, "outcome": outcome,
                           "specifier": specifier},
            "goal_verifier": {"action": "KEEP", "trigger": "NONE",
                              "evidence_audit": {"verdict": audit},
                              "agreement": {"agree": True}},
            "evaluated_families": {}}


def pool(name, verdicts):
    eligible, _ = sb.eligible_legs(
        [dict(v) for v in verdicts], CFG)
    return sb.category_pool(CATS[name], eligible, verdicts, CFG)


def test_priced_evaluated_leg_not_best_line_enters_halves_pool():
    v = verdict()
    priced = line("2nd Half - Total", "Over 0.5", 1.25, 85.0,
                  specifier="total=0.5", market_id="901")
    banned = line("2nd Half - Total", "Under 0.5", 3.4, 32.0,
                  specifier="total=0.5", market_id="901")
    v["evaluated_families"] = {"halves": {
        "best_line": banned, "lines": [banned, priced],
        "reason": "priced"}}
    legs = pool("halves_10", [v])
    assert [(l["market"], l["outcome"]) for l in legs] == [
        ("2nd Half - Total", "Over 0.5")]
    assert legs[0]["sourced_from"] == "family_priced_line:halves"


def test_banned_evaluated_legs_never_enter_family_pool():
    v = verdict()
    v["evaluated_families"] = {
        "halves": {"best_line": line(
            "2nd Half - Total", "Under 1.5", 1.9, 58.0,
            specifier="total=1.5", market_id="901"),
            "lines": [line("GG/NG", "No", 1.9, 58.0,
                           market_id="902")]},
        "btts": {"best_line": line("GG/NG", "No", 1.9, 58.0,
                                   market_id="902")}}
    assert pool("halves_10", [v]) == []
    assert all(not sb.is_under_direction(l)
               for l in pool("goal_rush", [v]))


def test_fenced_best_line_falls_back_to_next_priced_leg():
    # Best line is a long shot under the clean floor. The same
    # fixture carries a shorter priced halves leg that passes.
    # Collapsing to the best line before the fences lost both.
    v = verdict()
    v["evaluated_families"] = {"halves": {
        "best_line": line("1st Half - Over/Under", "Over 1.5",
                          3.5, 30.0, specifier="total=1.5",
                          market_id="903"),
        "lines": [line("2nd Half - Total", "Over 0.5", 1.25, 85.0,
                       specifier="total=0.5", market_id="901")]}}
    legs = pool("halves_10", [v])
    assert [l["outcome"] for l in legs] == ["Over 0.5"]


def test_clean_sheet_weakly_supported_is_not_fenced():
    # Supported-only nowhere: a weakly supported clean sheet leg
    # ranks with its label. NOT_SUPPORTED still fences.
    v = verdict(audit="WEAKLY_SUPPORTED")
    v["evaluated_families"] = {"clean_sheet": {"best_line": line(
        "Clean Sheet - Home", "Yes", 1.6, 68.0, market_id="904")}}
    legs = pool("clean_sheet", [v])
    assert [l["market"] for l in legs] == ["Clean Sheet - Home"]
    bad = verdict(audit="NOT_SUPPORTED")
    bad["evaluated_families"] = v["evaluated_families"]
    assert pool("clean_sheet", [bad]) == []


def test_ev_plus_draws_priced_evaluated_legs():
    # Final selection has negative EV. A priced evaluated totals
    # leg on the same fixture is positive EV and must enter.
    v = verdict(odds=1.3, conf=70.0, market="Double Chance",
                outcome="Home or Draw", family="double_chance",
                specifier="")
    v["evaluated_families"] = {"totals": {"best_line": line(
        "Over/Under", "Over 1.5", 1.6, 70.0,
        specifier="total=1.5", market_id="18")}}
    legs = pool("ev_plus_six", [v])
    assert [(l["market"], l["outcome"]) for l in legs] == [
        ("Over/Under", "Over 1.5")]


def test_lottery_draws_priced_evaluated_legs():
    # Final selection is a long shot under the Lottery confidence
    # floor. A priced evaluated leg on the fixture passes the
    # Lottery fence, so the fixture reaches the ticket.
    v = verdict(odds=3.2, conf=34.0)
    v["evaluated_families"] = {"totals": {"best_line": line(
        "Over/Under", "Over 0.5", 1.3, 82.0,
        specifier="total=0.5", market_id="18")}}
    legs = pool("lottery_ticket", [v])
    assert [l["outcome"] for l in legs] == ["Over 0.5"]


def test_steady_two_fills_toward_target_by_joint_probability():
    # Today shape: shortest legs first ship about 1.13. The pool
    # holds pairs reaching 2.0; the best joint probability pair
    # that reaches the target inside the ceiling must ship.
    vs = [verdict(eid=i, odds=o, conf=c) for i, (o, c) in
          enumerate([(1.06, 95.0), (1.07, 94.0), (1.45, 66.0),
                     (1.42, 68.0), (1.38, 70.0)],
                    start=1)]
    legs, qualified, shortfall, _notes = sb._build_accumulate(
        CATS["steady_2"], vs, CFG, verdicts=vs)
    assert len(legs) == 2
    assert sb.combined_odds(legs) >= 2.0
    assert sb.combined_odds(legs) < 3.0
    # 1.45 x 1.38 = 2.001 at 66/70 percent has the best joint
    # probability of any reaching pair. Accumulating in rank
    # order took the two shortest legs and shipped about 1.13.
    assert {l["eventId"] for l in legs} == {3, 5}


def test_steady_two_ships_short_honestly_when_target_unreachable():
    vs = [verdict(eid=1, odds=1.10, conf=92.0),
          verdict(eid=2, odds=1.12, conf=90.0),
          verdict(eid=3, odds=1.15, conf=88.0)]
    legs, _q, shortfall, _n = sb._build_accumulate(
        CATS["steady_2"], vs, CFG, verdicts=vs)
    assert len(legs) == 2
    assert sb.combined_odds(legs) < 2.0
    assert shortfall and "target not reached" in shortfall


def test_goal_rush_reserves_before_generic_slips_consume_cap():
    # Eight Goal Rush fixtures are also the generic pool.
    # Generic large slips must not spend all three appearances
    # before Goal Rush reserves its eight legs. Today it
    # reserved three and shipped 6 of 8 after the cap removed
    # four legs and refill found two.
    vs = []
    for i in range(1, 13):
        v = verdict(eid=i, odds=1.5, conf=72.0)
        v["odds_age_hours"] = 0.5
        v["evaluated_families"] = {"totals": {"best_line": line(
            "Over/Under", "Over 1.5", 1.5, 72.0,
            specifier="total=1.5", market_id="18")}}
        vs.append(v)
    eligible, _ = sb.eligible_legs([dict(v) for v in vs], CFG)
    built = {
        name: {"legs": [dict(v) for v in vs[:n]],
               "combined_odds": 1.5 ** n, "notes": []}
        for name, n in (("goal_rush", 8), ("steady_5", 5),
                        ("bold_10", 12), ("long_50", 12),
                        ("long_100", 12))}
    sb.apply_overlap_cap(built, CFG, eligible=eligible,
                         verdicts=vs)
    assert len(built["goal_rush"]["legs"]) == 8
    # Test-change-reason: Peter 24 Dec 2026 discard
    # authorisation. Overlap is report only, so Goal Rush
    # keeps all eight legs and appearances above three are
    # counted in the report, never removed.
    counts = {}
    for info in built.values():
        for leg in info["legs"]:
            counts[leg["eventId"]] = counts.get(
                leg["eventId"], 0) + 1
    assert max(counts.values()) > 3
    assert built["goal_rush"]["overlap_report"]["removals"] == 0


def test_funnel_census_alarms_on_today_shape():
    # Smaller golden shape of 24 Dec: clean survival under half,
    # xG and corner markets dead, an empty family category while
    # positive priced family legs exist. The alarm names each
    # one and withholds nothing by itself.
    vs = []
    for i in range(1, 13):
        v = verdict(eid=i, odds=3.2, conf=34.0)
        v["xg_kind"] = "none"
        v["xg_source"] = "none"
        v["xg_w_home"] = 0.0
        v["xg_w_away"] = 0.0
        v["evaluated_families"] = {
            "clean_sheet": {"best_line": line(
                "Clean Sheet - Home", "Yes", 2.4, 46.0,
                market_id="904")},
            "corners": {"best_line": None,
                        "reason": "No corner lines priced."}}
        vs.append(v)
    eligible, _ = sb.eligible_legs([dict(v) for v in vs], CFG)
    built = {"clean_sheet": {"legs": [], "qualified": 0,
                             "combined_odds": None,
                             "empty_reason": "no leg passed"},
             "corners_10": {"legs": [], "qualified": 0,
                            "combined_odds": None,
                            "empty_reason": "no corner markets"},
             "lottery_ticket": {"legs": [], "qualified": 0,
                                "combined_odds": None,
                                "empty_reason": "none"}}
    census = sb.funnel_census(vs, eligible, built, CFG)
    assert census["fixtures"] == 12
    assert census["selections"] == 12
    assert census["eligible"] == len(eligible)
    alarms = " ".join(census["alarms"])
    assert "clean survival" in alarms
    assert "xg" in alarms
    assert "corner" in alarms
    assert "clean_sheet" in alarms
    assert census["per_category"]["clean_sheet"][
        "positive_priced_family_legs"] > 0
    assert census["withholds"] is False


import unittest as _unittest
class _PlainFunctionTests(_unittest.TestCase):
    pass
def _register_plain_tests():
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            setattr(_PlainFunctionTests, name,
                    lambda self, f=fn: f())
_register_plain_tests()
del _register_plain_tests
