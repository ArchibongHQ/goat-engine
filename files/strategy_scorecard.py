#!/usr/bin/env python3
"""Per-category strategy scorecard and weekly verdict record (B31).

Reads daily scores.json files under a daily-runs root and aggregates the
booked_slips series per strategy category. Booked slips are the ticket
that was shared, so this is the honest series for judging a category.
Profit is singles-equivalent: each leg at flat 1 unit, as the scorer
records it. It is not the acca payout.

Kill thresholds live in slips_config.json under each category trial
block. They are a draft. Every record this module writes carries
threshold_status draft-pending-owner-approval, and a verdict is a
recommendation for the weekly review, never an automatic kill. Peter
sets the bar and makes the call.

Special rules, from the category notes:
- Corners 10 (and the other pool slips): retire if the pool stays
  under 3 legs. Here that reads as most scored days booking under
  3 legs once the trial window is met.
- xG 10: retire if it keeps failing to book, or if its legs mostly
  duplicate legs already on other slips. Failing to book is counted
  against shipped days, meaning days where any category booked.
  Duplication is the share of xG legs whose fixture also sits on
  another category that day. Defensible 10 is retired, so the check
  runs against the live slips instead.

Usage:
  python3 strategy_scorecard.py [--runs-root DIR] [--config PATH]
      [--since YYYY-MM-DD] [--out weekly_verdict.json]
Prints a plain table. With --out, writes the weekly verdict record.
"""

import argparse
import json
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "slips_config.json")
DEFAULT_RUNS_ROOT = "/home/hatch/workspace/daily-runs"
DRAFT = "draft-pending-owner-approval"
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Renamed slips carry the achieved band or leg count in brackets.
RENAME_RE = re.compile(r"\s*\((?:achieved [^)]+|\d+ legs)\)\s*$")


def load_config(path=None):
    with open(path or DEFAULT_CONFIG, encoding="utf-8") as f:
        return json.load(f)


# Display names retired by a rename still resolve, so booked
# history under the old label keeps counting toward the same
# category trial. Steady 2 became Double Pick on 19 Dec 2026;
# the key steady_2 and the definition did not change.
LEGACY_DISPLAY_ALIASES = {"Steady 2": "steady_2",
                          # Corners 10 renamed Corners Rush 10
                          # on 23 Dec 2026; booked history under
                          # the old label still counts.
                          "Corners 10": "corners_10"}


def category_index(cfg):
    """name -> category dict, plus display name -> name for old files."""
    by_name = {}
    by_display = {}
    for cat in cfg.get("categories") or []:
        by_name[cat["name"]] = cat
        by_display[cat.get("display") or cat["name"]] = cat["name"]
    for label, name in LEGACY_DISPLAY_ALIASES.items():
        if name in by_name:
            by_display.setdefault(label, name)
    return by_name, by_display


def resolve_category(label, entry, by_name, by_display):
    """Booked entry to category name, or None for retired or unknown.

    New files stamp category on the entry. Older booked_slips only
    carry the display label, sometimes renamed with the achieved band.
    """
    name = (entry or {}).get("category")
    if name in by_name:
        return name
    label = RENAME_RE.sub("", str(label or "")).strip()
    if label in by_display:
        return by_display[label]
    if label in by_name:
        return label
    return None


def _num(value):
    return value if isinstance(value, (int, float)) else 0


def empty_row(cat):
    trial = cat.get("trial") or {}
    return {
        "name": cat["name"],
        "display": cat.get("display") or cat["name"],
        "shadow": bool(cat.get("shadow")),
        "scored_days": 0,
        "days_booked": 0,
        "legs": 0,
        "n_graded": 0,
        "n_win": 0,
        "n_loss": 0,
        "n_push": 0,
        "profit_units": 0.0,
        "slips_won": 0,
        "slips_lost": 0,
        "days_under_3_legs": 0,
        "trial_scored_days": trial.get("scored_days"),
        "kill_profit_units": trial.get("kill_profit_units"),
        "kill_if": trial.get("kill_if"),
        "threshold_status": trial.get("status") or DRAFT,
    }


def scorecard(runs_root, cfg, since=None):
    """Aggregate booked_slips per category over the run folders."""
    by_name, by_display = category_index(cfg)
    rows = {name: empty_row(cat) for name, cat in by_name.items()}
    shipped_days = []
    days_read = []
    days_skipped = []
    xg_legs = 0
    xg_duplicate_legs = 0

    if not os.path.isdir(runs_root):
        return _finish(rows, shipped_days, days_read, days_skipped,
                       xg_legs, xg_duplicate_legs)
    for day in sorted(os.listdir(runs_root)):
        if not DAY_RE.match(day):
            continue
        if since and day < since:
            continue
        path = os.path.join(runs_root, day, "scores.json")
        try:
            with open(path, encoding="utf-8") as f:
                scores = json.load(f)
        except (OSError, ValueError):
            days_skipped.append(day)
            continue
        booked = scores.get("booked_slips") or {}
        legs_by_cat = {}
        for label, entry in (scores.get("booked_slip_legs") or {}).items():
            name = resolve_category(label, entry, by_name, by_display)
            if name:
                legs_by_cat[name] = [
                    leg.get("eventId") for leg in entry.get("legs") or []
                    if isinstance(leg, dict) and leg.get("eventId")]
        seen_today = set()
        for label, entry in booked.items():
            if not isinstance(entry, dict):
                continue
            name = resolve_category(label, entry, by_name, by_display)
            if not name or name in seen_today:
                continue
            seen_today.add(name)
            stats = entry.get("stats") or {}
            row = rows[name]
            row["days_booked"] += 1
            n_legs = entry.get("n_legs")
            if not isinstance(n_legs, int):
                n_legs = int(_num(stats.get("n")))
            row["legs"] += n_legs
            if n_legs < 3:
                row["days_under_3_legs"] += 1
            if _num(stats.get("n_graded")) > 0:
                row["scored_days"] += 1
            row["n_graded"] += int(_num(stats.get("n_graded")))
            row["n_win"] += int(_num(stats.get("n_win")))
            row["n_loss"] += int(_num(stats.get("n_loss")))
            row["n_push"] += int(_num(stats.get("n_push")))
            row["profit_units"] += _num(stats.get("profit_units"))
            if stats.get("slip_verdict") == "W":
                row["slips_won"] += 1
            elif stats.get("slip_verdict") == "L":
                row["slips_lost"] += 1
        if seen_today:
            shipped_days.append(day)
            days_read.append(day)
            others = set()
            for name, ids in legs_by_cat.items():
                if name != "xg_10":
                    others.update(ids)
            for eid in legs_by_cat.get("xg_10") or []:
                xg_legs += 1
                if eid in others:
                    xg_duplicate_legs += 1
    return _finish(rows, shipped_days, days_read, days_skipped,
                   xg_legs, xg_duplicate_legs)


def _finish(rows, shipped_days, days_read, days_skipped,
            xg_legs, xg_duplicate_legs):
    shipped = len(shipped_days)
    for row in rows.values():
        graded = row["n_graded"]
        decided = row["n_win"] + row["n_loss"]
        row["profit_units"] = round(row["profit_units"], 4)
        row["hit_rate"] = round(row["n_win"] / decided, 4) if decided else None
        row["roi"] = round(row["profit_units"] / graded, 4) if graded else None
        row["avg_legs"] = (round(row["legs"] / row["days_booked"], 2)
                           if row["days_booked"] else None)
        row["fail_to_book_days"] = shipped - row["days_booked"]
        row["verdict"], row["verdict_reason"] = verdict(row, shipped)
    if "xg_10" in rows:
        rows["xg_10"]["duplicate_leg_share"] = (
            round(xg_duplicate_legs / xg_legs, 4) if xg_legs else None)
        # Re-run the xG verdict now the duplication share is known.
        rows["xg_10"]["verdict"], rows["xg_10"]["verdict_reason"] = verdict(
            rows["xg_10"], shipped)
    return {
        "shipped_days": shipped,
        "shipped_day_list": shipped_days,
        "days_read": days_read,
        "days_skipped": days_skipped,
        "categories": [rows[name] for name in rows],
    }


def verdict(row, shipped_days):
    """Recommendation only. Nothing here kills a category by itself."""
    window = row.get("trial_scored_days")
    if not window:
        return "no_trial", "No trial window set for this category."
    if row["scored_days"] < window:
        return ("insufficient_data",
                "%d of %d scored days in. Too early to judge."
                % (row["scored_days"], window))
    kill = row.get("kill_profit_units")
    if kill is not None and row["profit_units"] < kill:
        return ("kill_candidate",
                "Profit %.2f units is below the draft bar of %.2f units "
                "over %d scored days." % (row["profit_units"], kill,
                                          row["scored_days"]))
    if row["name"] in ("corners_10", "halves_10", "clean_sheet"):
        if row["days_booked"] and \
                row["days_under_3_legs"] * 2 > row["days_booked"]:
            return ("kill_candidate",
                    "Pool stayed under 3 legs on %d of %d booked days."
                    % (row["days_under_3_legs"], row["days_booked"]))
    if row["name"] == "xg_10":
        if shipped_days and row["fail_to_book_days"] * 2 > shipped_days:
            return ("kill_candidate",
                    "Failed to book on %d of %d shipped days."
                    % (row["fail_to_book_days"], shipped_days))
        share = row.get("duplicate_leg_share")
        if share is not None and share >= 0.8:
            return ("kill_candidate",
                    "%.0f percent of its legs duplicate legs on other slips."
                    % (100 * share))
    return ("keep_candidate",
            "Window met and no draft kill rule fired. Peter decides.")


def weekly_verdict_record(card, week_label=None):
    """One record for the weekly review. Thresholds stay draft."""
    return {
        "record": "strategy_weekly_verdict",
        "week": week_label or date.today().strftime("%G-W%V"),
        "threshold_status": DRAFT,
        "note": ("Kill thresholds are a draft pending Peter approval. "
                 "Verdicts are recommendations for the weekly review, "
                 "never an automatic kill."),
        "shipped_days": card["shipped_days"],
        "shipped_day_list": card["shipped_day_list"],
        "categories": card["categories"],
    }


def render_table(card):
    lines = [
        "Strategy scorecard from booked slips. Profit is singles-"
        "equivalent units, 1 unit per leg.",
        "Shipped days with booked slips: %d. Kill thresholds are a "
        "draft pending Peter approval." % card["shipped_days"],
        "",
        "%-16s %6s %6s %7s %7s %9s  %s" % (
            "Category", "Scored", "Booked", "Hit", "Profit", "Draft bar",
            "Verdict"),
    ]
    for row in card["categories"]:
        hit = ("%.1f%%" % (100 * row["hit_rate"])
               if row["hit_rate"] is not None else "n/a")
        bar = ("%.2f" % row["kill_profit_units"]
               if row["kill_profit_units"] is not None else "n/a")
        lines.append("%-16s %6d %6d %7s %+7.2f %9s  %s" % (
            row["display"], row["scored_days"], row["days_booked"], hit,
            row["profit_units"], bar, row["verdict"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Per-category strategy scorecard from booked_slips.")
    ap.add_argument("--runs-root", default=DEFAULT_RUNS_ROOT)
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    ap.add_argument("--since", default=None,
                    help="only count run days on or after YYYY-MM-DD")
    ap.add_argument("--out", default=None,
                    help="write the weekly verdict record JSON here")
    args = ap.parse_args(argv)
    card = scorecard(args.runs_root, load_config(args.config),
                     since=args.since)
    print(render_table(card))
    if args.out:
        record = weekly_verdict_record(card)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(record, f, indent=1)
            f.write("\n")
        print("Weekly verdict record written to %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
