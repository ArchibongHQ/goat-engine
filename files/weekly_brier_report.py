#!/usr/bin/env python3
"""Weekly Brier decomposition report for the Sunday weekly review.

This module exists because the combined reports direction requires a
delivered weekly decomposition report, and it requires test results to
be published only when the sample is large enough to judge. The daily
learning health check already prints the calibration triptych for one
day. This module aggregates the scored picks of the last seven days,
computes the same Murphy decomposition of the mean Brier score for the
week as a whole and for each market family, and withholds every number
whose sample is too small to judge. Withheld numbers are named with
their counts, so a small sample can never be quoted as a result.

The decomposition splits the mean Brier score into three parts. The
miscalibration part is what the raw claimed chances lose to their own
recalibration. The discrimination part is what the recalibrated
chances earn over the base rate. The uncertainty part is the base
rate score itself. The three parts obey one identity, which is that
the Brier score equals miscalibration minus discrimination plus
uncertainty. The identity is checked in the tests.

The population rules are the same rules the daily triptych uses.
Only decisive picks count, which means a win grades as one and a loss
grades as zero. Pushes and half results are excluded and counted.
The forecast chance is the raw probability recorded on the board,
falling back to the published confidence. The market reference is
one divided by the odds taken, which is the raw implied chance and
is not margin removed. That limit is named wherever the reference
number is printed.

This report is measurement only. It changes no pick, no rank, no
slip, and no code. It never places a stake and it never books a
code. The Sunday weekly review runs it and prints its text.
"""

import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calibration_diagnostics as calib_diag

# The headline weekly decomposition is published only when at least
# one hundred decisive picks were scored in the window. Below that
# count the report prints the counts and withholds the numbers,
# because a decomposition from a smaller sample is noise.
MIN_PUBLISH_DECISIVE = 100

# A market family decomposition is published only when at least
# thirty decisive picks were scored for that family in the window.
# Thirty is the same count the daily triptych stops calling thin.
MIN_FAMILY_DECISIVE = 30

# A published headline from fewer than three hundred decisive picks
# is labelled thin, so the reader knows it is indicative only.
THIN_HEADLINE_DECISIVE = 300

WINDOW_DAYS_DEFAULT = 7


def _guarded(rep, minimum, label):
    """Return the triptych row with its numbers withheld when small.

    The counts always stay. The numbers are replaced with empty
    values and the status names the reason, so no caller can quote
    a decomposition that the sample cannot support.
    """
    out = dict(rep)
    if rep.get("n_decisive", 0) < minimum:
        out["status"] = "withheld_small_sample"
        out["status_note"] = (
            "The %s sample holds %d decisive picks, which is below "
            "the publishing minimum of %d decisive picks, so the "
            "decomposition numbers are withheld and only the counts "
            "are published." % (label, rep.get("n_decisive", 0),
                                minimum))
        for key in ("brier", "brier_market", "smooth_ece", "mcb",
                    "dsc", "unc", "roc_auc", "identity_residual"):
            if key in out:
                out[key] = None
        out["reliability_bins"] = []
        out["murphy"] = []
    return out


def weekly_report(picks_by_date, end_date, days=WINDOW_DAYS_DEFAULT):
    """Build the weekly decomposition report from scored pick rows.

    The picks_by_date argument maps one calendar date string in
    year month day form to the scored pick rows of that date. The
    end_date argument is a datetime.date for the last day of the
    window. The days argument is the window length in days, and
    the window ends on the end date and starts days minus one days
    before it. Dates inside the window with no scored picks are
    named as missing days rather than silently skipped.
    """
    if days < 1:
        raise ValueError("The window length must be at least one day.")
    start_date = end_date - datetime.timedelta(days=days - 1)
    window_dates = [start_date + datetime.timedelta(days=offset)
                    for offset in range(days)]
    picks = []
    missing_days = []
    per_day_counts = {}
    for day in window_dates:
        key = day.isoformat()
        rows = (picks_by_date or {}).get(key) or []
        per_day_counts[key] = len(rows)
        if rows:
            picks.extend(rows)
        else:
            missing_days.append(key)
    triptych = calib_diag.triptych_for_picks(picks)
    headline = _guarded(triptych["ALL"], MIN_PUBLISH_DECISIVE,
                        "headline weekly")
    if (headline.get("status") == "ok"
            and headline.get("n_decisive", 0)
            < THIN_HEADLINE_DECISIVE):
        headline["status"] = "thin"
        headline["status_note"] = (
            "The headline weekly sample holds %d decisive picks, "
            "which is below the thin threshold of %d decisive "
            "picks, so the decomposition is indicative only."
            % (headline.get("n_decisive", 0),
               THIN_HEADLINE_DECISIVE))
    families = {}
    for name, rep in sorted(triptych["families"].items()):
        families[name] = _guarded(
            rep, MIN_FAMILY_DECISIVE, "market family %s" % name)
    return {
        "window_start": start_date.isoformat(),
        "window_end": end_date.isoformat(),
        "window_days": days,
        "missing_days": missing_days,
        "per_day_pick_counts": per_day_counts,
        "n_picks": len(picks),
        "headline": headline,
        "families": families,
        "publishing_minimum_decisive": MIN_PUBLISH_DECISIVE,
        "family_minimum_decisive": MIN_FAMILY_DECISIVE,
        "thin_headline_decisive": THIN_HEADLINE_DECISIVE,
        "market_reference_note": (
            "The market reference chance is one divided by the odds "
            "taken. It is the raw implied chance and it is not "
            "margin removed."),
    }


def _row_text(name, rep):
    """Render one guarded decomposition row in plain sentences."""
    n = rep.get("n_decisive", 0)
    if rep.get("status") == "withheld_small_sample":
        return ("The %s row holds %d decisive picks. %s"
                % (name, n, rep.get("status_note", "")))
    if n == 0 or rep.get("brier") is None:
        return ("The %s row holds %d decisive picks, so no "
                "decomposition is published for it." % (name, n))
    thin = (" This sample is thin, so the numbers are indicative "
            "only." if rep.get("status") == "thin" else "")
    market = rep.get("brier_market")
    market_text = (
        " The market reference Brier score is %.4f, where the "
        "reference chance is one divided by the odds taken and is "
        "not margin removed." % market
        if market is not None else
        " No market reference Brier score is published, because "
        "the scored rows carry no usable odds.")
    return (
        "The %s row holds %d decisive picks.%s The mean Brier "
        "score is %.4f.%s The miscalibration part is %.4f, which "
        "is what the raw claimed chances lose to their own "
        "recalibration. The discrimination part is %.4f, which is "
        "what the recalibrated chances earn over the base rate. "
        "The uncertainty part is %.4f, which is the base rate "
        "score itself. The identity holds, because miscalibration "
        "minus discrimination plus uncertainty equals the Brier "
        "score."
        % (name, n, thin, rep["brier"], market_text, rep["mcb"],
           rep["dsc"], rep["unc"]))


def render_text(report):
    """Render the weekly report as plain full sentences."""
    lines = []
    lines.append(
        "Weekly Brier decomposition report for the seven day "
        "window from %s to %s. The window holds %d scored picks "
        "in total."
        % (report["window_start"], report["window_end"],
           report["n_picks"]))
    if report["missing_days"]:
        lines.append(
            "These window dates carried no scored picks and are "
            "named rather than skipped silently: %s."
            % ", ".join(report["missing_days"]))
    lines.append(
        "The publishing rule is that the headline decomposition "
        "needs at least %d decisive picks and each market family "
        "decomposition needs at least %d decisive picks. A "
        "smaller sample publishes its counts only."
        % (report["publishing_minimum_decisive"],
           report["family_minimum_decisive"]))
    lines.append(_row_text("headline weekly", report["headline"]))
    for name in sorted(report["families"]):
        lines.append(_row_text("market family %s" % name,
                               report["families"][name]))
    lines.append(
        "This report is measurement only. It changes no pick, no "
        "rank, no slip, and no code.")
    return "\n".join(lines)


def load_scores(daily_runs_dir, end_date, days=WINDOW_DAYS_DEFAULT):
    """Load scored pick rows from the daily run folders.

    Each run folder is named by its calendar date and holds a
    scores file whose picks list carries the graded rows. A date
    with no folder or no scores file contributes no rows, and the
    weekly report names that date as a missing day.
    """
    picks_by_date = {}
    start_date = end_date - datetime.timedelta(days=days - 1)
    for offset in range(days):
        day = start_date + datetime.timedelta(days=offset)
        key = day.isoformat()
        path = os.path.join(daily_runs_dir, key, "scores.json")
        if not os.path.isfile(path):
            continue
        with open(path) as handle:
            doc = json.load(handle)
        rows = doc.get("picks") or []
        if rows:
            picks_by_date[key] = rows
    return picks_by_date


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=("Print the weekly Brier decomposition report "
                     "for the Sunday weekly review."))
    parser.add_argument(
        "--daily-runs", required=True,
        help="The folder that holds one run folder per date.")
    parser.add_argument(
        "--end", default=None,
        help=("The last window date in year month day form. The "
              "default is today in the local timezone of the "
              "machine that runs the review."))
    parser.add_argument(
        "--days", type=int, default=WINDOW_DAYS_DEFAULT,
        help="The window length in days. The default is seven.")
    parser.add_argument(
        "--json-out", default=None,
        help=("An optional file path for the machine readable "
              "report. The printed text is always produced."))
    args = parser.parse_args(argv)
    if args.end:
        end_date = datetime.date.fromisoformat(args.end)
    else:
        end_date = datetime.date.today()
    picks_by_date = load_scores(args.daily_runs, end_date, args.days)
    report = weekly_report(picks_by_date, end_date, args.days)
    print(render_text(report))
    if args.json_out:
        with open(args.json_out, "w") as handle:
            json.dump(report, handle, indent=2, sort_keys=True)
            handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
