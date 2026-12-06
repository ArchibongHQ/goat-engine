"""NE18 B15 repro: build a SHOTS-heavy synthetic packet mirroring the real
sr:match:72221446 inventory (Total Shots = pooled total-shots + shots-on-target
ladders) and show the selector's pick + V-L1 result. Run against the staged
story_selector/story_validator (patched or not) to demonstrate before/after.
"""
import importlib.util
import json
import os
import sys

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # live: helper lives in tests/, modules one level up
sys.path.insert(0, STAGE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ss = _load("story_selector", os.path.join(STAGE, "story_selector.py"))
sv = _load("story_validator", os.path.join(STAGE, "story_validator.py"))

# Real Total Shots inventory for sr:match:72221446 (Hull v Forest):
# "Shots Over/Under" (total shots) rungs 22.5-30.5 and
# "Shots on Target Over/Under" rungs 4.5-12.5, pooled by _count_lines
# into one "Total Shots" ladder. Team shots markets included too.
SHOTS_MARKETS = [
    ("Shots Over/Under", {"Over 22.5": 1.25, "Under 22.5": 3.5}),
    ("Shots Over/Under", {"Over 23.5": 1.35, "Under 23.5": 2.85}),
    ("Shots Over/Under", {"Over 24.5": 1.50, "Under 24.5": 2.36}),
    ("Shots Over/Under", {"Over 25.5": 1.70, "Under 25.5": 1.99}),
    ("Shots Over/Under", {"Over 26.5": 1.89, "Under 26.5": 1.78}),
    ("Shots Over/Under", {"Over 27.5": 2.27, "Under 27.5": 1.54}),
    ("Shots Over/Under", {"Over 28.5": 2.70, "Under 28.5": 1.39}),
    ("Shots Over/Under", {"Over 29.5": 3.30, "Under 29.5": 1.27}),
    ("Shots Over/Under", {"Over 30.5": 4.00, "Under 30.5": 1.19}),
    ("Shots on Target Over/Under", {"Over 4.5": 1.04, "Under 4.5": 7.6}),
    ("Shots on Target Over/Under", {"Over 5.5": 1.13, "Under 5.5": 4.9}),
    ("Shots on Target Over/Under", {"Over 6.5": 1.27, "Under 6.5": 3.3}),
    ("Shots on Target Over/Under", {"Over 7.5": 1.52, "Under 7.5": 2.31}),
    ("Shots on Target Over/Under", {"Over 8.5": 1.96, "Under 8.5": 1.73}),
    ("Shots on Target Over/Under", {"Over 9.5": 2.50, "Under 9.5": 1.44}),
    ("Shots on Target Over/Under", {"Over 10.5": 3.50, "Under 10.5": 1.25}),
    ("Shots on Target Over/Under", {"Over 11.5": 4.90, "Under 11.5": 1.13}),
    ("Shots on Target Over/Under", {"Over 12.5": 6.80, "Under 12.5": 1.06}),
    ("Home Team Shots Over/Under", {"Over 8.5": 1.22, "Under 8.5": 3.7}),
    ("Home Team Shots Over/Under", {"Over 9.5": 1.40, "Under 9.5": 2.65}),
    ("Home Team Shots Over/Under", {"Over 10.5": 1.78, "Under 10.5": 1.89}),
    ("Home Team Shots Over/Under", {"Over 11.5": 2.08, "Under 11.5": 1.64}),
    ("Home Team Shots Over/Under", {"Over 12.5": 2.65, "Under 12.5": 1.4}),
    ("Away Team Shots Over/Under", {"Over 12.5": 1.28, "Under 12.5": 3.25}),
    ("Away Team Shots Over/Under", {"Over 13.5": 1.45, "Under 13.5": 2.5}),
    ("Away Team Shots Over/Under", {"Over 14.5": 1.70, "Under 14.5": 1.99}),
    ("Away Team Shots Over/Under", {"Over 15.5": 2.03, "Under 15.5": 1.67}),
    ("Away Team Shots Over/Under", {"Over 16.5": 2.50, "Under 16.5": 1.44}),
    ("Away Team Shots Over/Under", {"Over 17.5": 3.20, "Under 17.5": 1.29}),
]


def build_packet():
    # Start from the test file's full enriched packet builder.
    sys.path.insert(0, os.path.join(STAGE, "tests"))
    import test_story_selector as tst
    event, fd_row, last5, enr = tst.full_enriched_packet()
    # Replace the single Total Shots market with the real multi-rung ladder.
    markets = [m for m in event["odds"]["markets"]
               if m.get("name") != "Total Shots"]
    for i, (name, outcomes) in enumerate(SHOTS_MARKETS):
        markets.append({"id": "30", "name": name, "status": 0,
                        "outcomes": outcomes})
    event["odds"]["markets"] = markets
    # Shots rates 12.5/12.5 (league-mean fallback in the dry run) so the
    # SHOTS model mean is 25.0, as in the real fixture.
    last5["home"]["shots"] = 12.5
    last5["away"]["shots"] = 12.5
    return event, fd_row, last5, enr


def main():
    event, fd_row, last5, enr = build_packet()
    v = ss.select_fixture(event, fd_row=fd_row, last5=last5, enrichment=enr)
    sel = v.get("selection") or {}
    print("story:", v.get("story"))
    print("selection:", sel.get("market"), sel.get("line"),
          "ld:", sel.get("line_distance"), "ls:", sel.get("line_selected"),
          "odds:", sel.get("odds"),
          "score:", (sel.get("score") or {}).get("combined"))
    print("step_down_reason:", sel.get("step_down_reason"))
    print("thin_data:", v.get("thin_data"), "data_100:", v.get("data_100"))
    fails, warns = sv.check_story_rules([v])
    print("validator fails:", fails)
    print("validator warns:", warns)
    return v


if __name__ == "__main__":
    main()
