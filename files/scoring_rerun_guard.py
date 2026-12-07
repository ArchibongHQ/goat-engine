#!/usr/bin/env python3
"""Scoring re-run guard (weekly-review fix item 10, 6 Dec 2026) — the
cron-side half of the coverage rule.

The rule: when first-pass scoring coverage is <80%, scoring must be
re-run the next morning — automatically, not as a manual step. The 5 Dec
partial score (408/720 resolved, coverage 53.3%) showed +0.16% ROI and
was reported before the complete score (-3.0% ROI, coverage 88.8%)
existed; the partial flattered the day.

scoring.py (fixed copy) writes the verdict into scores.json
("scoring_status") and, when a re-run is due, a marker file
scoring_rerun_needed.json in the run folder. This guard is what the
next-morning cron calls:

    python3 scoring_rerun_guard.py <run-dir>   # yesterday's run folder
    # exit 0 -> re-run scoring now (prints the command)
    # exit 2 -> no re-run needed (coverage already >= 80%)
    # exit 1 -> cannot tell (scores.json missing/corrupt) — alert, do not
    #           silently skip

EXIT 2 MEANS "COMPLETE" — a cron MUST treat exit 2 as success, not
failure. A naive cron (`guard || alert`) false-alerts on every
complete day. The correct cron shape is: run the guard; on exit 0
re-fetch results and re-score; on exit 2 do nothing; on exit 1 alert.
(The exit code itself is unchanged — the cron must treat 2 as success.)

Precedence (fix-round M8): a fresh scores.json wins over a stale
marker. The marker is the scorer's own verdict at write time, but a
re-score done with old code can leave a stale marker behind while
scores.json is already complete — reading the marker first made the
guard demand perpetual re-runs. So the guard reads scores.json first
when it exists and is readable; the marker is consulted only when
scores.json is missing or unreadable.
"""
# Weekly-review fix 10 (6 Dec 2026).
import argparse
import json
import os
import sys

COVERAGE_FLOOR = 0.80


def coverage_of(scores):
    """outcomes_coverage from a scores.json dict, or None."""
    try:
        cov = scores["summary"]["coverage"]["outcomes_coverage"]
    except (KeyError, TypeError):
        return None
    return cov if isinstance(cov, (int, float)) and not isinstance(cov, bool) else None


def rerun_due(run_dir):
    """(due: bool, reason: str). Fail-closed on unreadable scores.

    Fix-round M8: a fresh, readable scores.json wins over a stale
    marker — a complete scores.json means complete, even if an old
    marker file is still sitting in the folder. The marker is only
    consulted when scores.json is missing or unreadable.
    """
    path = os.path.join(run_dir, "scores.json")
    scores = None
    scores_error = None
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                scores = json.load(f)
        except (ValueError, OSError) as exc:
            scores_error = exc
    if isinstance(scores, dict):
        status = scores.get("scoring_status")
        if isinstance(status, dict) and "rerun_required" in status:
            if status["rerun_required"]:
                return True, ("scores.json scoring_status: coverage %s < %.0f%% "
                              "floor, re-run due %s"
                              % (status.get("outcomes_coverage"),
                                 COVERAGE_FLOOR * 100, status.get("rerun_due")))
            return False, ("scores.json scoring_status: coverage %s >= %.0f%% "
                           "floor — complete, no re-run"
                           % (status.get("outcomes_coverage"),
                              COVERAGE_FLOOR * 100))
        cov = coverage_of(scores)
        if cov is not None:
            if cov < COVERAGE_FLOOR:
                return True, ("coverage %.1f%% < %.0f%% floor"
                              % (cov * 100, COVERAGE_FLOOR * 100))
            return False, ("coverage %.1f%% >= %.0f%% floor — complete, no re-run"
                           % (cov * 100, COVERAGE_FLOOR * 100))
    marker = os.path.join(run_dir, "scoring_rerun_needed.json")
    if os.path.exists(marker):
        try:
            with open(marker, encoding="utf-8") as f:
                m = json.load(f)
            return True, ("marker scoring_rerun_needed.json present "
                          "(coverage %s, due %s)"
                          % (m.get("outcomes_coverage"), m.get("rerun_due")))
        except (ValueError, OSError) as exc:
            return True, ("marker present but unreadable (%s) — re-run "
                          "rather than trust it" % exc)
    if scores is None and scores_error is None:
        return None, "no scores.json in %s — scoring never ran" % run_dir
    if scores is None:
        return None, "scores.json unreadable (%s)" % scores_error
    return None, "scores.json has no coverage figure"


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Next-morning scoring re-run guard (fix 10).")
    ap.add_argument("run_dir")
    args = ap.parse_args(argv)
    due, reason = rerun_due(args.run_dir)
    if due is True:
        print("SCORING RE-RUN DUE: " + reason)
        # Fix-round M8: the re-run must re-fetch results FIRST — running
        # scoring alone re-scores the same stale results.json and
        # reproduces the same partial score.
        print("Run (in this order — the fetch first, then the score):")
        print("  python3 results_fetch.py --run-dir %s"
              % os.path.abspath(args.run_dir))
        print("  python3 scoring.py --run-dir %s --write"
              % os.path.abspath(args.run_dir))
        return 0
    if due is False:
        # Exit 2 means "complete": the cron MUST treat 2 as success.
        print("SCORING COMPLETE: " + reason)
        print("(exit 2 = complete — cron: treat exit 2 as success, "
              "not failure)")
        return 2
    print("SCORING GUARD ERROR: " + reason + " — alert, do not skip silently",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
