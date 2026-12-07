#!/usr/bin/env python3
"""Convert evaluated_families from list form to the dict-of-canonical-keys
shape the run checklist (and the 1 Dec verdicts.json) uses.

The analysis builder wrote a LIST of {family, selected, reason}; the
assembled 1 Dec verdicts.json carries a DICT {canonical_key: {selected,
reason}}. This converts both early_analysis.json and early_verdicts.json
in place, changing nothing else (picks, odds, scores, bookAs untouched).
The board hash changes, so BOTH gate passes must re-run after this.

NE13: the early driver now emits the dict shape directly (with
combined_score), so this script passes dicts through unchanged and only
converts legacy lists. RUN honours GOAT_RUN_DIR like the drivers.
"""
import json, os

RUN = os.environ.get("GOAT_RUN_DIR", "/home/hatch/workspace/daily-runs/2026-12-02")
# FIX 5 Dec 2026 (§6 steps 2–3, D-b/B2, Amendments A2/A3): 16
# whitelist keys. Cut: asian_totals, cards_shots_fouls_offsides only.
# 7 Dec 2026 (closeout/market-unlock, F-228): asian_totals is RECORDED
# evaluated-not-selected (D6 label) -- the 17th key. The cards cut key
# is optional (batch 6 records it since Total Shots pricing, commit 5;
# narrow drivers once F-226 lands) -- see the assertion below.
CANONICAL = ["1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way",
             "totals", "team_totals", "btts", "both_halves", "halves",
             "result_and_totals", "goal_bounds", "to_qualify", "corners",
             "second_half_goals", "excluded_number_of_goals", "asian_totals",
             "draw_or_btts", "player_goalscorer"]

def convert(path):
    d = json.load(open(path))
    vs = d["verdicts"]
    for v in vs:
        ef = v["evaluated_families"]
        if isinstance(ef, dict):
            # NE13: the early driver already emits the dict shape — pass
            # through unchanged (combined_score carried as-is). The old
            # assert-isinstance-list would crash on the new output.
            assert (sorted(ef) == sorted(CANONICAL)
                    or sorted(ef) == sorted(CANONICAL + ["cards_shots_fouls_offsides"])), \
                (path, v["eventId"])
            continue
        assert isinstance(ef, list), (path, v["eventId"])
        keys = [f["family"] for f in ef]
        assert (sorted(keys) == sorted(CANONICAL)
                or sorted(keys) == sorted(CANONICAL + ["cards_shots_fouls_offsides"])), \
            (v["eventId"], keys)
        assert len(set(keys)) in (19, 20)
        v["evaluated_families"] = {
            # NE13: carry combined_score through when present (pre-NE13
            # lists have none; the field is added by the driver now).
            f["family"]: {"selected": f["selected"], "reason": f["reason"],
                          **({"combined_score": f["combined_score"]}
                             if "combined_score" in f else {})}
            for f in ef
        }
    with open(path, "w") as f:
        json.dump(d, f, indent=2)
    print(f"converted {len(vs)} verdicts in {os.path.basename(path)}")

convert(os.path.join(RUN, "early_analysis.json"))
convert(os.path.join(RUN, "early_verdicts.json"))
