#!/usr/bin/env python3
"""Copied-folder fresh fetch prep for one historical scoring run.

The 24 Dec 2026 run has a chicken-and-egg order: the historical
guard (files/historical_scoring_guard.py) demands a validator
scored bundle naming 24 Dec as latest with scored_days 22 before
the real run, and the producer (files/scored_bundle_producer.py)
demands a real 24 Dec scores record, which only exists after
scoring. Scoring the live folder first would spend the once-only
run before the guard could pass.

The safe route scores a copy first:

1. prepare_copy: copy the dated run folder inputs to a fresh
   destination, excluding every stale scoring output (the 25 Dec
   results.json above all), after the guard pre-block passes with
   the exact authority reference and the tracker at 21 days.
   The tracker is read, hashed, and never written.
2. Fresh fetch into the copy with the recorded fetch argv
   (results_fetch.py, BetExplorer second source named by Peter
   30 Dec 2026, early events included).
3. verify_fresh_results: second source is betexplorer, delta
   disputed is zero, fetched_at is after the prep timestamp.
   A stale fetch refuses by name.
4. Score the copy, build the producer bundle from the copy scores
   plus tracker, adapt it for the consumer if the homepage needs
   it, and run the full historical guard on the copy evidence.
5. Only when every guard passes, run the one authorised real
   morning_scoring run; the tracker moves 21 to exactly 22.

This module does steps 1 and 3 only. It fetches nothing, scores
nothing, and writes nothing outside the destination copy.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import historical_scoring_guard as _guard  # noqa: E402

# Scoring outputs that must never ride into the copy: a stale
# results.json would let the fetch-failure fallback score old
# results, and a stale scores.json would fake the producer input.
STALE_OUTPUTS = ("results.json", "scores.json", "scores.json.gz",
                 "outcome_rows.json", "historical_prep.json")
STALE_PREFIXES = ("postmortem_",)
SECOND_SOURCE = "betexplorer"
# Only named fetch and scoring inputs ride into the copy. A live run
# folder also holds hundreds of megabytes of synced gate modules,
# reports and logs; copying those proves nothing and risks smuggling
# stale state. Anything not named here stays behind and is counted.
INPUT_NAMES = (
    "verdicts.json", "verdicts.json.gz", "early_verdicts.json",
    "events.json", "events.json.gz", "early_events.json",
    "sharp_closing.json", "closing_prices.json",
    "closing_prices.json.gz", "slips.json", "sharp_quota.json",
)
INPUT_TEMPLATES = ("booking_%s.json", "neural_run_log_%s.json")


class PrepRefusal(Exception):
    """A named refusal: nothing is copied, nothing is verified."""


def _is_stale(name):
    return (name in STALE_OUTPUTS
            or name.startswith(STALE_PREFIXES)
            or ".tmp" in name)


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_tracker_days(tracker_path):
    if not os.path.isfile(tracker_path):
        raise PrepRefusal(
            "missing calibration tracker at %s" % tracker_path)
    with open(tracker_path, "rb") as fh:
        raw = fh.read()
    try:
        tracker = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise PrepRefusal("tracker does not parse: %s" % exc)
    days = tracker.get("days")
    if not isinstance(days, list):
        raise PrepRefusal("tracker carries no days list")
    return days, hashlib.sha256(raw).hexdigest()


def prepare_copy(source_run_dir, dest_run_dir, date_iso, tracker_path,
                 authority_ref, today_iso, prepared_at_wat):
    """Copy run inputs to a fresh destination, or refuse by name.

    The guard pre-block runs first, so a wrong authority reference,
    a tracker not at 21 days, or a date already scored copies
    nothing. The destination must not exist: reusing a folder could
    smuggle a stale results.json past the exclusion list.
    Returns the prep manifest, also written into the copy as
    historical_prep.json.
    """
    source = os.path.realpath(source_run_dir)
    dest = os.path.realpath(dest_run_dir)
    if not os.path.isdir(source):
        raise PrepRefusal("source run folder missing: %s" % source)
    if dest == source or dest.startswith(source + os.sep) \
            or source.startswith(dest + os.sep):
        raise PrepRefusal(
            "destination %s overlaps source %s; the copy must be a "
            "separate folder" % (dest, source))
    if os.path.exists(dest):
        raise PrepRefusal(
            "destination %s already exists; refusing to reuse a "
            "folder that may hold stale scoring outputs" % dest)
    if not _guard.is_historical(date_iso, today_iso):
        raise PrepRefusal(
            "%s is not historical against %s; the normal morning "
            "path owns it, not this prep" % (date_iso, today_iso))
    tracker_days, tracker_sha = _load_tracker_days(tracker_path)
    block = _guard.historical_pre_block(
        date_iso, today_iso, tracker_days, authority_ref)
    if block:
        raise PrepRefusal(block)
    if not any(os.path.isfile(os.path.join(source, name))
               for name in ("verdicts.json", "verdicts.json.gz",
                            "early_verdicts.json")):
        raise PrepRefusal(
            "source run folder %s lacks verdicts; nothing to "
            "score from" % source)
    if not any(os.path.isfile(os.path.join(source, name))
               for name in ("events.json", "events.json.gz")):
        raise PrepRefusal(
            "source run folder %s lacks events; nothing to "
            "fetch from" % source)

    wanted = set(INPUT_NAMES) | {
        template % date_iso for template in INPUT_TEMPLATES}
    kept, excluded, not_copied = {}, [], 0
    for name in sorted(os.listdir(source)):
        path = os.path.join(source, name)
        if not os.path.isfile(path):
            continue
        if _is_stale(name):
            excluded.append(name)
            continue
        if name not in wanted:
            not_copied += 1
            continue
        if os.path.islink(path):
            raise PrepRefusal(
                "source file %s is a symlink; refusing to copy "
                "a record that resolves outside the run folder"
                % name)
        kept[name] = path
    closing_dir = os.path.join(source, "closing_odds")
    if os.path.isdir(closing_dir):
        for name in sorted(os.listdir(closing_dir)):
            if name.startswith(date_iso):
                kept[os.path.join("closing_odds", name)] = \
                    os.path.join(closing_dir, name)
    os.makedirs(dest)
    try:
        hashes = {}
        for rel, path in sorted(kept.items()):
            target = os.path.join(dest, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(path, target)
            hashes[rel] = _sha256_file(target)
        fetch_argv = [sys.executable,
                      os.path.join(os.path.dirname(
                          os.path.abspath(__file__)),
                          "results_fetch.py"),
                      "--run-dir", dest, "--date", date_iso]
        if "early_events.json" in kept:
            fetch_argv += ["--include-events",
                           os.path.join(dest, "early_events.json")]
        manifest = {
            "date": date_iso,
            "prepared_at_wat": prepared_at_wat,
            "source_run_dir": source,
            "dest_run_dir": dest,
            "tracker_path": os.path.abspath(tracker_path),
            "tracker_sha256_before": tracker_sha,
            "tracker_before": len(tracker_days),
            "tracker_after_expected": len(tracker_days) + 1,
            "second_source_expected": SECOND_SOURCE,
            "excluded_stale_outputs": sorted(excluded),
            "not_copied_other_files": not_copied,
            "copied_inputs_sha256": hashes,
            "fetch_argv": fetch_argv,
            "sequence": [
                "fresh fetch into the copy with fetch_argv; "
                "BetExplorer second source, never the stale "
                "results.json excluded above",
                "verify_fresh_results on the copy: second source "
                "betexplorer, delta disputed zero, fetched_at "
                "after prepared_at_wat",
                "score the copy only (scoring.py --run-dir copy "
                "--write); tracker untouched",
                "build producer bundle from tracker plus copy "
                "scores; latest must be %s, scored_days %d"
                % (date_iso, len(tracker_days) + 1),
                "full historical guard on copy evidence; any "
                "refusal stops here, tracker unchanged",
                "one authorised real morning_scoring run with "
                "the exact authority reference and bundle; "
                "tracker moves %d to exactly %d"
                % (len(tracker_days), len(tracker_days) + 1),
            ],
        }
        with open(os.path.join(dest, "historical_prep.json"),
                  "w") as fh:
            json.dump(manifest, fh, indent=2)
            fh.write("\n")
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    # Prep is read-only on the tracker, proven not assumed.
    _days_after, tracker_sha_after = _load_tracker_days(tracker_path)
    if tracker_sha_after != tracker_sha:
        raise PrepRefusal(
            "tracker changed during prep; refusing the copy")
    return manifest


def _parse_ts(value, what):
    text = str(value or "").strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise PrepRefusal("%s %r is not a readable timestamp"
                          % (what, value))
    if parsed.tzinfo is None:
        raise PrepRefusal("%s %r carries no timezone" % (what, value))
    return parsed.astimezone(timezone.utc)


def verify_fresh_results(dest_run_dir, date_iso, fresh_after_wat):
    """Verify the copy results.json is a fresh, undisputed fetch.

    Returns a small verdict dict. Raises PrepRefusal naming the
    failed condition: missing file, wrong date, second source not
    betexplorer, disputed fixtures, or a fetched_at at or before
    the prep timestamp (the stale 25 Dec fetch shape).
    """
    path = os.path.join(dest_run_dir, "results.json")
    if not os.path.isfile(path):
        raise PrepRefusal(
            "no results.json in copy %s; the fresh fetch has not "
            "run or did not write" % dest_run_dir)
    with open(path, "rb") as fh:
        try:
            doc = json.loads(fh.read().decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise PrepRefusal("copy results.json does not parse: %s"
                              % exc)
    if doc.get("date") != date_iso:
        raise PrepRefusal(
            "copy results.json names date %r, not %s"
            % (doc.get("date"), date_iso))
    if doc.get("second_source") != SECOND_SOURCE:
        raise PrepRefusal(
            "second source gate: copy results second_source is %r, "
            "not %r as named for this run"
            % (doc.get("second_source"), SECOND_SOURCE))
    delta = doc.get("second_source_delta")
    if not isinstance(delta, dict):
        raise PrepRefusal(
            "second source gate: copy results carry no delta")
    disputed = delta.get("disputed") or 0
    disputed += len((doc.get("header") or {}).get("disputed") or [])
    disputed += sum(
        1 for row in doc.get("missing") or []
        if str((row or {}).get("reason") or "").startswith("DISPUTED"))
    if disputed:
        raise PrepRefusal(
            "second source disputed %d fixture(s) for %s; "
            "historical scoring waits until the dispute clears"
            % (disputed, date_iso))
    fetched_at = _parse_ts(doc.get("fetched_at"), "fetched_at")
    fresh_after = _parse_ts(fresh_after_wat, "fresh_after_wat")
    if fetched_at <= fresh_after:
        raise PrepRefusal(
            "stale fetch: copy results fetched_at %s is not after "
            "prep time %s; a reused earlier fetch never proves "
            "this run" % (doc.get("fetched_at"), fresh_after_wat))
    return {"date": date_iso, "second_source": SECOND_SOURCE,
            "disputed": 0, "fetched_at": doc.get("fetched_at"),
            "delta": delta}


def main(argv=None):
    """Command line: prepare a copy, or verify its fresh results."""
    parser = argparse.ArgumentParser(
        description="Copied-folder fresh fetch prep for one "
                    "historical scoring run. Fetches and scores "
                    "nothing; tracker never written.")
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--source-run-dir", required=True)
    prep.add_argument("--dest-run-dir", required=True)
    prep.add_argument("--date", required=True)
    prep.add_argument("--tracker", required=True)
    prep.add_argument("--historical-authority", required=True)
    prep.add_argument("--today", required=True,
                      help="today, YYYY-MM-DD, Africa/Lagos")
    prep.add_argument("--prepared-at-wat", required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("--dest-run-dir", required=True)
    verify.add_argument("--date", required=True)
    verify.add_argument("--fresh-after-wat", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            manifest = prepare_copy(
                args.source_run_dir, args.dest_run_dir, args.date,
                args.tracker, authority_ref=args.historical_authority,
                today_iso=args.today,
                prepared_at_wat=args.prepared_at_wat)
            print("copy prepared: %s -> %s, tracker %d days "
                  "unchanged, stale excluded: %s"
                  % (manifest["source_run_dir"],
                     manifest["dest_run_dir"],
                     manifest["tracker_before"],
                     ", ".join(manifest["excluded_stale_outputs"])
                     or "none"))
            print("fetch argv: %s" % " ".join(manifest["fetch_argv"]))
        else:
            verdict = verify_fresh_results(
                args.dest_run_dir, args.date,
                fresh_after_wat=args.fresh_after_wat)
            print("fresh results verified: %s second_source %s "
                  "disputed %d fetched_at %s"
                  % (verdict["date"], verdict["second_source"],
                     verdict["disputed"], verdict["fetched_at"]))
    except PrepRefusal as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
