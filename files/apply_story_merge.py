#!/usr/bin/env python3
"""Apply the story at merge time (Option A) to a verdicts file.

Thin CLI over goat_merge.apply_story_at_merge — the same function
merge_main.py calls. Two uses:

  1. Staging proof: run against a COPY of a delivered board to prove
     the wiring produces story_applied True > 0 before the fix lands
     in the live merge.
  2. Late-added fixtures (midday refresh): after the late story
     re-run, apply the story to the late-added verdicts before the
     engine self-check + booking (see the landing record for the
     prepared cron step).

Reads a verdicts file (a bare list, or {"verdicts": [...]}) plus
story_verdicts.json and analysis_results/batch_N_candidates.json
from a run folder, and writes the story-applied verdicts (default:
<verdicts>.story-applied.json; --in-place overwrites the input).
Prints the gate-counts report as JSON. Exit 0 on a completed
application — including a missing story file (status recorded in
the report, fail-open no-op); exit 1 only when the inputs are
unusable (verdicts file missing/unparseable).
"""
import argparse
import json
import os
import sys

sys.path.insert(0, "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from goat_merge import (apply_story_at_merge, events_by_id,  # noqa: E402
                        load_batch_candidates, load_json,
                        load_story_verdicts)
import goat_scoring as gs  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", default=None,
                    help="run folder (verdicts.json, story_verdicts.json, "
                         "events.json, analysis_results/ live here)")
    ap.add_argument("--verdicts", default=None,
                    help="verdicts file (default: <run-dir>/verdicts.json)")
    ap.add_argument("--story-verdicts", default=None,
                    help="story file (default: <run-dir>/story_verdicts.json)")
    ap.add_argument("--candidates-dir", default=None,
                    help="candidates dir (default: <run-dir>/analysis_results)")
    ap.add_argument("--events", default=None,
                    help="events file (default: <run-dir>/events.json)")
    ap.add_argument("--out", default=None,
                    help="output file (default: <verdicts>.story-applied.json)")
    ap.add_argument("--in-place", action="store_true",
                    help="overwrite the input verdicts file")
    args = ap.parse_args()
    if args.run_dir is None and args.verdicts is None:
        ap.error("--run-dir or --verdicts is required")
    verdicts_path = args.verdicts or os.path.join(args.run_dir, "verdicts.json")
    story_path = args.story_verdicts or (
        os.path.join(args.run_dir, "story_verdicts.json")
        if args.run_dir else None)
    cands_dir = args.candidates_dir or (
        os.path.join(args.run_dir, "analysis_results")
        if args.run_dir else None)
    events_path = args.events or (
        os.path.join(args.run_dir, "events.json") if args.run_dir else None)
    if not os.path.exists(verdicts_path):
        print("verdicts file missing: %s" % verdicts_path, file=sys.stderr)
        return 1
    try:
        doc = load_json(verdicts_path)
    except Exception as e:  # noqa: BLE001
        print("verdicts file unparseable: %s (%s)" % (verdicts_path, e),
              file=sys.stderr)
        return 1
    verdicts = doc["verdicts"] if isinstance(doc, dict) else doc
    if not isinstance(verdicts, list):
        print("verdicts file has no verdict list: %s" % verdicts_path,
              file=sys.stderr)
        return 1
    story_by_eid, story_status = ({}, "no_story_file")
    if story_path:
        story_by_eid, story_status = load_story_verdicts(story_path)
    candidates_by_batch = {}
    cand_status = {}
    for n in range(1, 7):
        cands, status = load_batch_candidates(cands_dir, n) \
            if cands_dir else ({}, "missing")
        candidates_by_batch[n] = cands
        cand_status[n] = status
    events = {}
    if events_path and os.path.exists(events_path):
        try:
            events = events_by_id(load_json(events_path))
        except Exception:  # noqa: BLE001
            events = {}
    report = apply_story_at_merge(
        verdicts, story_by_eid, candidates_by_batch,
        events_by_id=events, decide_pick=gs.decide_pick,
        final_story_flags=gs.final_story_flags, story_status=story_status)
    report["candidates_status"] = cand_status
    out_path = verdicts_path if args.in_place else (
        args.out or (verdicts_path + ".story-applied.json"))
    # Preserve every top-level key of the input doc (date,
    # generated_at_utc, run, any slip keys): start from a copy and
    # replace only the verdicts. An earlier version rebuilt the doc
    # from scratch and silently dropped generated_at_utc and overwrote
    # run with "story-applied" — destructive on --in-place, the
    # midday-hook path. The story application itself is recorded on
    # the verdicts (story_applied / decision_reason) and in the
    # printed report; the doc's own provenance stays untouched.
    out_doc = dict(doc) if isinstance(doc, dict) else {}
    out_doc["verdicts"] = verdicts
    with open(out_path, "w") as f:
        json.dump(out_doc, f, indent=2)
    report["out"] = out_path
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
