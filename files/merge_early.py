#!/usr/bin/env python3
"""Merge the 3 Dec 2026 early-pass analysis slices and build the Overnight slip.

Modes:
  merge   read early_verdicts_slice_{A,B,C}.json, concatenate, sort by
          kickoff, write early_verdicts.json (envelope) + early_slips.json
          with ONE slip, "Overnight" (all selections, ranked by combined
          score). This is the pre-verifier board the Goal Verifier audits.
  rebuild read the POST-verifier early_verdicts.json (promoted swapped
          board, verdicts carry goal_verifier blocks) and rebuild the
          Overnight slip keeping ONLY supported legs under the
          slip-eligibility contract (slip_builder.eligibility):
            KEEP + evidence_audit SUPPORTED -> eligible
            SWAP + swap_target_audit SUPPORTED -> eligible (swapped fields)
            KEEP_LABELLED -> never eligible
          Legs are never removed from the board — only the slip is
          supported-only. Writes early_slips.json (same shape) + a
          rebuild report (early_slip_rebuild.json) listing eligible /
          ineligible legs with reasons. Re-run validate_board.py on the
          rebuilt board before booking.
"""
import json, math, os, sys
from datetime import datetime, timezone

RUN = "/home/hatch/workspace/daily-runs/2026-12-06"
DATE = "2026-12-06"

def ts():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def atomic_write(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)

# Canonical 16 (5 Dec value fix / goat_merge WHITELIST_FAMILIES): asian_totals
# and cards_shots_fouls_offsides are CUT; second_half_goals and
# excluded_number_of_goals are live. Order matches build_early_analysis.
# (Live-port: the live file already has this; the repo template still
# carried the old 17-family list and failed the family assertion on
# current early verdicts. Ported verbatim from live.)
FAMILIES = ["1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way",
            "totals", "team_totals", "btts", "both_halves", "halves",
            "result_and_totals", "goal_bounds", "to_qualify", "corners",
            "second_half_goals", "excluded_number_of_goals"]

def leg_family(v):
    """The selected family of a verdict (from evaluated_families)."""
    ef = v.get("evaluated_families") or {}
    if isinstance(ef, dict):
        for k in FAMILIES:
            f = ef.get(k) or {}
            if f.get("selected"):
                return k
    return "unknown"

def leg(v):
    return {
        "eventId": v["eventId"],
        "home": v["home"],
        "away": v["away"],
        "league": v["league"],
        "kickoff_wat": v["kickoff_wat"],
        "market": v["bookAs"]["market_name"],
        "market_family": leg_family(v),
        "market_id": v["bookAs"].get("market_id") or v.get("market_id"),
        "specifier": v["bookAs"]["specifier"],
        "outcome": v["bookAs"]["selection_desc"],
        "odds": v["odds"],
        "confidence": v["confidence"],
        "raw_prob": v["raw_prob"],
        "raw_edge": v.get("raw_edge"),
        "combined_score": v["combined_score"],
        "pivoted": bool(v.get("pivoted")),
        "thin_data": bool(v.get("thin_data")),
    }

def slip_doc(name, display_name, legs, hit_rate_note=None):
    odds = 1.0
    for lg in legs:
        odds *= lg["odds"]
    hit = 1.0
    by_id = {l["eventId"]: l for l in legs}
    for lg in legs:
        # p_win for DNB legs (raw_prob there is the not-lose probability);
        # raw_prob/100 otherwise (for DC it IS the outcome probability).
        v = VERDICTS_BY_ID.get(lg["eventId"], {})
        if lg["market"] == "Draw No Bet" and v.get("p_win") is not None:
            hit *= float(v["p_win"])
        else:
            hit *= lg["raw_prob"] / 100.0
    return {
        "name": name,
        "display_name": display_name,
        "legs": legs,
        "combined_odds": round(odds, 2),
        "estimated_hit_rate": round(hit, 4),
        "mean_combined_score": round(sum(l["combined_score"] for l in legs) / len(legs), 2) if legs else 0,
        **({"hit_rate_note": hit_rate_note} if hit_rate_note else {}),
    }

VERDICTS_BY_ID = {}

def eligible(v):
    """Slip-eligibility contract (mirrors slip_builder.eligibility)."""
    if v.get("verdict") != "SELECTION":
        return False, f"not_selection:{v.get('verdict')}"
    gv = v.get("goal_verifier")
    if not isinstance(gv, dict):
        return False, "no_goal_verifier"
    action = gv.get("action")
    if action == "KEEP":
        audit = (gv.get("evidence_audit") or {}).get("verdict")
        if audit == "SUPPORTED":
            return True, "eligible"
        return False, f"audit_{audit}"
    if action == "KEEP_LABELLED":
        trig = (gv.get("trigger") or (gv.get("reason") or "").split(":")[0].strip())
        return False, f"keep_labelled:{trig}"
    if action == "SWAP":
        target = gv.get("swap_target_audit")
        if not isinstance(target, dict):
            return False, "swap_no_target_audit"
        tv = target.get("verdict")
        if tv == "SUPPORTED":
            return True, "eligible"
        return False, f"swap_target_{tv}"
    return False, f"unknown_action:{action}"

def main():
    global VERDICTS_BY_ID
    mode = sys.argv[1] if len(sys.argv) > 1 else "merge"
    if mode == "merge":
        verdicts = []
        for s in ("A", "B", "C"):
            doc = load(os.path.join(RUN, f"early_verdicts_slice_{s}.json"))
            vs = doc["verdicts"] if isinstance(doc, dict) else doc
            print(f"slice {s}: {len(vs)} verdicts")
            verdicts.extend(vs)
        ids = [v["eventId"] for v in verdicts]
        assert len(ids) == len(set(ids)), "duplicate eventIds across slices"
        assert len(verdicts) == 26, f"expected 26 verdicts, got {len(verdicts)}"
        for v in verdicts:
            assert v.get("verdict") == "SELECTION", v["eventId"]
            keys = list((v.get("evaluated_families") or {}).keys())
            assert keys == FAMILIES, f"{v['eventId']}: family keys {keys}"
            for k in FAMILIES:
                assert (v["evaluated_families"][k].get("combined_score") is not None), \
                    f"{v['eventId']}: family {k} has no combined_score"
            assert v.get("specifier") is not None, v["eventId"]
            assert v.get("bookAs", {}).get("specifier") is not None, v["eventId"]
        verdicts.sort(key=lambda v: v["kickoff_wat"])
        VERDICTS_BY_ID = {v["eventId"]: v for v in verdicts}
        atomic_write(os.path.join(RUN, "early_verdicts.json"),
                     {"date": DATE, "run": "early_pass", "generated_at_utc": ts(),
                      "verdicts": verdicts})
        legs = [leg(v) for v in sorted(verdicts, key=lambda v: v["combined_score"], reverse=True)]
        s = slip_doc("Overnight", "Overnight", legs,
                     hit_rate_note="All early selections as one slip (pre-verifier board); "
                                   "the post-verifier rebuild keeps supported legs only.")
        atomic_write(os.path.join(RUN, "early_slips.json"),
                     {"date": DATE, "run": "early_pass", "generated_at_utc": ts(),
                      "hit_rate_method": "product of leg win probabilities (raw_prob/100; p_win for DNB legs, whose raw_prob is the not-lose probability)",
                      "slips": [s]})
        print(f"merged {len(verdicts)} verdicts; Overnight: {len(legs)} legs, "
              f"combined odds {s['combined_odds']}, est hit rate {s['estimated_hit_rate']:.2%}, "
              f"mean score {s['mean_combined_score']}")
        print("Wrote early_verdicts.json and early_slips.json")
        return 0
    if mode == "rebuild":
        doc = load(os.path.join(RUN, "early_verdicts.json"))
        verdicts = doc["verdicts"]
        VERDICTS_BY_ID = {v["eventId"]: v for v in verdicts}
        elig, inelig = [], []
        for v in verdicts:
            ok, reason = eligible(v)
            (elig if ok else inelig).append((v, reason))
        legs = [leg(v) for v, _ in sorted(elig, key=lambda t: t[0]["combined_score"], reverse=True)]
        s = slip_doc("Overnight", "Overnight", legs,
                     hit_rate_note="Post-verifier rebuild: supported legs only "
                                   "(KEEP+SUPPORTED or SWAP+SUPPORTED-target). "
                                   "Ineligible legs stay on the board, off the slip.")
        atomic_write(os.path.join(RUN, "early_slips.json"),
                     {"date": DATE, "run": "early_pass", "generated_at_utc": ts(),
                      "hit_rate_method": "product of leg win probabilities (raw_prob/100; p_win for DNB legs, whose raw_prob is the not-lose probability)",
                      "slips": [s]})
        report = {"date": DATE, "run": "early_pass", "generated_at_utc": ts(),
                  "eligible": [{"eventId": v["eventId"], "match": f"{v['home']} v {v['away']}",
                                "market": (v.get("bookAs") or {}).get("market_name") or v.get("market"),
                                "outcome": (v.get("bookAs") or {}).get("selection_desc") or v.get("outcome"),
                                "odds": v["odds"], "combined_score": v["combined_score"],
                                "reason": r} for v, r in elig],
                  "ineligible": [{"eventId": v["eventId"], "match": f"{v['home']} v {v['away']}",
                                  "market": (v.get("bookAs") or {}).get("market_name") or v.get("market"),
                                  "outcome": (v.get("bookAs") or {}).get("selection_desc") or v.get("outcome"),
                                  "odds": v["odds"], "combined_score": v["combined_score"],
                                  "reason": r} for v, r in inelig]}
        atomic_write(os.path.join(RUN, "early_slip_rebuild.json"), report)
        print(f"rebuild: {len(elig)} eligible, {len(inelig)} ineligible")
        for v, r in inelig:
            print(f"  INELIGIBLE {v['home']} v {v['away']} — {(v.get('bookAs') or {}).get('market_name') or v.get('market')} "
                  f"{(v.get('bookAs') or {}).get('selection_desc') or v.get('outcome')} @{v['odds']}: {r}")
        print(f"Overnight (supported only): {len(legs)} legs, combined odds "
              f"{s['combined_odds']}, est hit rate {s['estimated_hit_rate']:.2%}, "
              f"mean score {s['mean_combined_score']}")
        print("Wrote early_slips.json and early_slip_rebuild.json")
        return 0
    print("usage: merge_early.py [merge|rebuild]")
    return 2

if __name__ == "__main__":
    sys.exit(main())
