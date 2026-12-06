"""NE18 B15: simulate the FIXED selection (Step 8 + V-L1 guard + distance-leg-only
step-down) on the 5 real dry-run SHOTS verdicts, and validate the result.
Read-only: loads ~/workspace/daily-runs/2026-12-02/story_verdicts.json.
"""
import copy
import importlib.util
import json
import os
import sys

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # live: helper lives in tests/, modules one level up
RUN = "/home/hatch/workspace/daily-runs/2026-12-02"
sys.path.insert(0, STAGE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ss = _load("story_selector", os.path.join(STAGE, "story_selector.py"))
sv = _load("story_validator", os.path.join(STAGE, "story_validator.py"))

IDS = ["sr:match:72221442", "sr:match:72221446", "sr:match:72221448",
       "sr:match:72221450", "sr:match:72221432"]
TIE_WITHIN = ss.TIE_WITHIN


def fixed_legs(legs):
    """Legs list as the FIXED engine would emit it: stepped copies survive
    only when stepped down from the distance leg (stepped_down_from.line
    == line_distance); every other stepped copy is dropped and its plain
    leg (same line/odds/score) stands instead. Non-distance legs lose
    their step_down_reason/lean (never read for a non-selection)."""
    out = []
    for leg in legs:
        if leg.get("step_down_reason") and leg.get("stepped_down_from"):
            src = leg["stepped_down_from"].get("line")
            if src != leg.get("line_distance"):
                # Drop the stepped copy; keep the plain leg at this line.
                plain = {k: v for k, v in leg.items()
                         if k not in ("step_down_reason", "stepped_down_from",
                                      "lean")}
                plain["step_down_reason"] = None
                plain.pop("lean", None)
                out.append(plain)
                continue
        if (leg.get("step_down_reason") and not leg.get("stepped_down_from")
                and leg.get("line") != leg.get("line_distance")):
            # Lean-kept non-distance leg: reason/lean would not be set.
            plain = dict(leg)
            plain["step_down_reason"] = None
            plain.pop("lean", None)
            out.append(plain)
            continue
        out.append(leg)
    return out


def fixed_selection(v):
    """Re-run Step 8 exactly (sort + C9 tie-break) on the V-L1-filtered
    eligible legs, mirroring _select_fixture_inner. Stage 1 (5 Dec 2026):
    CARDS / SHOTS / FOULS / OFFSIDES are retired -- the Stage 1 engine
    never emits them, so the simulated fixed selection excludes them too,
    filtered against the validator's own adapted list (sv.SELECTABLE_STORIES)
    so the sim stays in sync with V-S1 by construction."""
    legs = fixed_legs(v["legs"])
    eligible = [l for l in legs if l.get("eligible", True)]
    eligible = [l for l in eligible if ss._line_rules_selectable(l, legs)]
    eligible = [l for l in eligible
                if l.get("story") in sv.SELECTABLE_STORIES]
    order = v.get("arbitration_order") or []
    order_rank = {s: i for i, s in enumerate(order)}
    eligible.sort(key=lambda l: (-l["score"]["combined"],
                                 order_rank.get(l["story"], 99)))
    if not eligible:
        return None, None, legs
    best = eligible[0]
    runner = None
    for cand in eligible[1:]:
        if cand["score"]["combined"] >= best["score"]["combined"] - TIE_WITHIN:
            if order_rank.get(cand["story"], 99) < order_rank.get(best["story"], 99):
                runner, best = best, cand
                break
        runner = cand
        break
    return best, runner, legs


def main():
    sv_doc = json.load(open(os.path.join(RUN, "story_verdicts.json")))
    verdicts = {v["eventId"]: v for v in sv_doc["verdicts"]}
    new_verdicts = []
    for eid in IDS:
        v = copy.deepcopy(verdicts[eid])
        old = v["selection"]
        best, runner, legs = fixed_selection(v)
        v["legs"] = legs
        v["selection"] = best
        v["story"] = best["story"] if best else None
        v["runner_up"] = runner
        new_verdicts.append(v)
        print("%s %s v %s" % (eid, v["home"], v["away"]))
        print("  OLD: %s %s ld=%s ls=%s @%s score=%s" % (
            old["story"], old["market"], old.get("line_distance"),
            old.get("line_selected"), old.get("odds"),
            (old.get("score") or {}).get("combined")))
        print("  NEW: %s %s %s ld=%s ls=%s @%s score=%s%s" % (
            best["story"], best["market"], best.get("line"),
            best.get("line_distance"), best.get("line_selected"),
            best.get("odds"), (best.get("score") or {}).get("combined"),
            " (stepped down one rung from distance line)"
            if best.get("step_down_reason") else ""))
    fails, warns = sv.check_story_rules(new_verdicts)
    print("validator fails on the 5 fixed verdicts:", fails)
    print("validator warns:", warns)
    assert not [f for f in fails if f.startswith("V-L1")], "V-L1 still failing!"
    print("OK: no V-L1 failures on the 5 fixed picks")


if __name__ == "__main__":
    main()
