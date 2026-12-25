#!/usr/bin/env python3
"""Early-pass checklist artifacts stage (17 Dec 2026).

The early checklist reads three artifacts the early chain never
produced, because each producer only knew main-board input names
and only the main pipeline ran it:

  acq-xg-fresh     xg_join_<date>.json (xg_join.py, step 6a)
  an-scored-share  scored_share.json (build_report.py header census)
  rep-fixtures     all_fixtures_<date>.html (step 9B builder)

All three FAILed on the 17 Dec early board as "missing", which
says nothing about the board itself. This stage runs the same
producers against the early_* inputs, deterministically, from
merge_early (merge and rebuild modes) before booking:

1. xG join into early_verdicts.json. A refused or stale prep
   still writes the failed report and the board ships goals-only;
   the failure is disclosed, never hidden and never stale-joined.
2. Scored-share census from early_verdicts + early_events + the
   priced early candidates (market/outcome mapped through
   early_label_map for dumps written before candidates carried
   them). Same census math and floor as the main board.
3. All-fixtures file built with build_fixtures_file.py --early
   and verified with verify_fixtures_file.py --early (same 9
   checks). On any failure the stale HTML is removed and
   all_fixtures_withheld_<date>.txt names the failing step, so a
   previous board's file can never read as this board's.

None of the three blocks booking (all are non-blocking checklist
items by design); every outcome is returned and printed so the
checklist and the delivery message can name it honestly.
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reader_wording


def _priced_lines(run_dir):
    """(eventId, market, outcome) lines the early driver priced."""
    path = os.path.join(run_dir, "early_candidates.json")
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    from early_label_map import LABEL_MAP
    lines = set()
    items = doc.items() if isinstance(doc, dict) else []
    for eid, rec in items:
        if not isinstance(rec, dict):
            continue
        for cand in rec.get("candidates") or []:
            if not isinstance(cand, dict):
                continue
            market = cand.get("market")
            outcome = cand.get("outcome")
            if not (market and outcome):
                mapped = LABEL_MAP.get(cand.get("label"))
                if mapped:
                    market, outcome = mapped
            if market and outcome:
                lines.add((eid, market, outcome))
    if not lines:
        raise ValueError(
            "early_candidates.json holds no priced candidate lines")
    return lines


def _xg_join(run_dir, date):
    import xg_join
    code, report = xg_join.run(run_dir, date,
                               verdicts_name="early_verdicts.json")
    return {"status": report.get("status"), "exit": code,
            "evidence": "; ".join(
                (report.get("freshness") or {}).get("failures") or [])
            or "joined into early_verdicts.json"}


def _scored_share(run_dir, date):
    import scored_share
    census = scored_share.compute_scored_share(
        run_dir, verdicts_name="early_verdicts.json",
        events_name="early_events.json",
        scored_lines=_priced_lines(run_dir))
    scored_share.write_scored_share(run_dir, census)
    return {"status": "unavailable" if census.get("unavailable")
            else "ok",
            "evidence": census.get("unavailable") or
            "%d of %d markets scored" % (census["markets_scored"],
                                         census["markets_offered"])}


def _all_fixtures(run_dir, date):
    here = os.path.dirname(os.path.abspath(__file__))
    html_name = "all_fixtures_%s.html" % date
    html_path = os.path.join(run_dir, html_name)
    withheld_path = os.path.join(
        run_dir, "all_fixtures_withheld_%s.txt" % date)

    def _withhold(reason):
        # Never leave a stale file to read as this board's.
        for stale in (html_path,
                      os.path.join(run_dir,
                                   "all_fixtures_%s.manifest.json"
                                   % date)):
            try:
                os.unlink(stale)
            except OSError:
                pass
        # Lane 119: this notice reaches Telegram and WhatsApp
        # channel text, so the recorded reason cleans and
        # scans whole here. A wording failure falls back to
        # a generic notice, never suppressing the withholding.
        notice_text = ("All fixtures file withheld for %s: %s"
                       % (date, reason))
        try:
            notice_text = reader_wording.clean_and_scan_channel(
                notice_text, "channel")
        except reader_wording.ReaderWordingError:
            notice_text = reader_wording.clean_and_scan_channel(
                "All fixtures file withheld for %s. The "
                "recorded reason could not be printed in full "
                "words, so it is not repeated here." % date,
                "channel")
        with open(withheld_path, "w", encoding="utf-8") as f:
            f.write(notice_text + "\n")
        return {"status": "withheld", "evidence": reason}

    build = subprocess.run(
        [sys.executable, os.path.join(here, "build_fixtures_file.py"),
         "--run-dir", run_dir, "--date", date, "--early"],
        capture_output=True, text=True, timeout=600)
    if build.returncode != 0 or not os.path.isfile(html_path):
        return _withhold("builder exit %d: %s" % (
            build.returncode,
            (build.stderr or build.stdout or "").strip()[-300:]))
    verify = subprocess.run(
        [sys.executable, os.path.join(here, "verify_fixtures_file.py"),
         "--run-dir", run_dir, "--html", html_path, "--early"],
        capture_output=True, text=True, timeout=600)
    summary = [ln for ln in verify.stdout.splitlines()
               if ln.startswith(("SUMMARY:", "FAILED:"))]
    if verify.returncode != 0:
        return _withhold("verify_fixtures_file.py exit %d: %s" % (
            verify.returncode, "; ".join(summary) or
            (verify.stderr or "").strip()[-300:]))
    try:
        os.unlink(withheld_path)
    except OSError:
        pass
    return {"status": "ok",
            "evidence": "; ".join(summary).replace(
                "SUMMARY: ", "") or "9/9 checks passed"}


def run_early_artifacts(run_dir, date):
    """Run the three producers; return per-artifact status dicts.

    Each step is independent: one failure never skips the others,
    and the failure is named in the result (and, for xG and the
    census, in the artifact file itself)."""
    run_dir = os.path.abspath(run_dir)
    result = {}
    for key, step in (("xg_join", _xg_join),
                      ("scored_share", _scored_share),
                      ("all_fixtures", _all_fixtures)):
        try:
            result[key] = step(run_dir, date)
        except Exception as exc:  # named, never silent
            result[key] = {"status": "error",
                           "evidence": "%s: %s"
                           % (type(exc).__name__, exc)}
        print("early_artifacts %s: %s (%s)"
              % (key, result[key]["status"], result[key]["evidence"]))
    return result


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", required=True)
    args = ap.parse_args(argv)
    result = run_early_artifacts(args.run_dir, args.date)
    # Non-blocking by design: the checklist records the statuses.
    return 0 if result else 1


if __name__ == "__main__":
    sys.exit(main())
