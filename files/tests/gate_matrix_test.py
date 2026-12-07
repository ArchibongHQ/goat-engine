#!/usr/bin/env python3
"""Gate matrix test (fix-plan amendment section G, slice 3).

Builds small synthetic run folders in staging (never the 79 MB live file)
and proves gate_enrichment_v2.py, via subprocess, exits non-zero on each
of:
  (a) missing enrichment_v2.json
  (b) truncated / unparseable enrichment_v2.json
  (c) fixture-count mismatch vs events.json
  (d) coverage below threshold (timelines, and stats as a bonus case)
  (e) stale but complete yesterday file in today's folder
  (h1) repair finishing after 01:00 WAT: coverage date is the run
      date but generated_at_utc is 2026-12-07T00:30:00Z (01:30 WAT
      next day) -- must PASS (the old UTC-date check rejected this
      fresh file, and re-running enrich could never fix it). The gate
      clock is simulated via GOAT_GATE_NOW (test-only override in the
      gate) so the file is 30 min old at gate time.
  (h2) generated yesterday (2026-12-05T10:00:00Z) with coverage date
      claiming today -- must FAIL on staleness (WAT date + age bound
      catch it even when the date field does not).
  (i) season attack absent slate-wide (F-230): a file complete in
      every other respect but with no goals_scored_per_match on any
      fixture -- must FAIL on season_attack_coverage.
and exits 0 on:
  (f) a complete file matching the 6 Dec live coverage shape

Each case also asserts the marker file GATE-BLOCKED-V2 exists on failure
(and that the odds gate's GATE-BLOCKED is NEVER created), and is absent
on pass. Run: python3 gate_matrix_test.py  (writes gate_matrix_log.txt).
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(os.path.dirname(HERE), "gate_enrichment_v2.py")
MATRIX_DIR = os.path.join(HERE, "gate_matrix")
LOG_PATH = os.path.join(HERE, "gate_matrix_log.txt")
RUN_DATE = "2026-12-06"
N_EVENTS = 10
# Fixed in-window timestamps (live 6 Dec shape): the gate clock is
# simulated at FIXED_NOW and every generated/retrieved timestamp is
# FIXED_TS, so the matrix passes on any calendar day -- the staged
# copy used "now", which fell outside the 6 Dec run window the day
# after and failed staleness in cases d, d2 and f. FIXED_TS is
# 2026-12-06T05:47:07Z (06:47 WAT); FIXED_NOW is 2026-12-06T07:00:00Z
# (08:00 WAT), so the file is ~1.2 h old at gate time.
FIXED_TS = "2026-12-06T05:47:07Z"
FIXED_NOW = "2026-12-06T07:00:00Z"


def make_events(n=N_EVENTS):
    return [{
        "eventId": "sr:match:%d" % (10000001 + i),
        "home": "Home%d" % i,
        "away": "Away%d" % i,
        "league": "Test League",
        "kickoff_wat": "%s 15:00:00+01:00" % RUN_DATE,
    } for i in range(n)]


def make_record(event_id, retrieved_at, with_season_attack=True):
    # with_season_attack=False builds a record with no
    # goals_scored_per_match anywhere (matrix case i, F-230): a file
    # complete in every other respect must still be blocked.
    attack = {}
    for side in ("home", "away"):
        if with_season_attack:
            attack[side] = {"goals_scored_per_match": {
                "value": 1.5, "source": "sportradar gismo "
                "stats_season_uniqueteamstats", "status": "Verified"}}
        else:
            attack[side] = {"xg": {"value": None, "status":
                                   "Not publicly available"}}
    return {
        "eventId": event_id,
        "home": "Home",
        "away": "Away",
        "league": "Test League",
        "kickoff_wat": "%s 15:00:00+01:00" % RUN_DATE,
        "retrieved_at": retrieved_at,
        "enrichment": {"attacking": attack},
        "non_goal_rates": {
            "home": {"matches_with_data": 5, "matches_considered": 5},
            "away": {"matches_with_data": 5, "matches_considered": 5},
        },
        "goal_timing": {
            "home": {"matches_with_data": 10, "matches_considered": 10},
            "away": {"matches_with_data": 10, "matches_considered": 10},
        },
    }


def make_enrichment(events, retrieved_at, drop=(), with_season_attack=True):
    return {e["eventId"]: make_record(e["eventId"], retrieved_at,
                                       with_season_attack)
            for e in events if e["eventId"] not in drop}


def make_coverage(date, generated_at_utc, stats_have=20, stats_needed=20,
                  tl_have=20, tl_needed=20, events_total=N_EVENTS):
    # Same field names as the live 6 Dec coverage_v2.json (18,325 bytes).
    return {
        "date": date,
        "generated_at_utc": generated_at_utc,
        "events_total": events_total,
        "target_fixtures_non_goal_market": events_total,
        "match_statistics_calls": {"fetched": 20, "cache_hit": 0,
                                   "failed": 0, "exception_doc": 0},
        "match_statistics_unique_ids_needed": stats_needed,
        "match_statistics_unique_ids_with_data": stats_have,
        "timeline_calls": {"fetched": 20, "cache_hit": 0,
                           "failed": 0, "exception_doc": 0},
        "timeline_unique_ids_needed": tl_needed,
        "timeline_unique_ids_with_data": tl_have,
    }


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1)


def build_case(case_id, setup):
    run_dir = os.path.join(MATRIX_DIR, "case_%s" % case_id)
    os.makedirs(run_dir, exist_ok=True)
    for name in os.listdir(run_dir):
        os.remove(os.path.join(run_dir, name))
    setup(run_dir)
    return run_dir


def run_gate(run_dir, gate_now=None):
    """Run the gate via subprocess. gate_now (ISO UTC) sets the
    test-only GOAT_GATE_NOW override, simulating a gate run at that
    time -- needed for the post-midnight cases (h1/h2), whose
    generated timestamps are not "now" on the day the test runs."""
    env = dict(os.environ)
    if gate_now is None:
        env.pop("GOAT_GATE_NOW", None)
    else:
        env["GOAT_GATE_NOW"] = gate_now
    proc = subprocess.run(
        [sys.executable, GATE, "--run-dir", run_dir, "--date", RUN_DATE],
        capture_output=True, text=True, timeout=120, env=env)
    return proc


# Optional per-case gate clock (GOAT_GATE_NOW value); None = real time.
CASE_NOW = {}


CASES = []


def case(case_id, expect_exit, expect_marker, expect_check=None,
         gate_now=None):
    def deco(setup):
        CASES.append((case_id, setup, expect_exit, expect_marker,
                      expect_check))
        if gate_now is not None:
            CASE_NOW[case_id] = gate_now
        return setup
    return deco


@case("a_missing_enrichment", 1, True, "enrichment_present",
      gate_now=FIXED_NOW)
def _(run_dir):
    events = make_events()
    write_json(os.path.join(run_dir, "events.json"), events)
    write_json(os.path.join(run_dir, "coverage_v2.json"),
               make_coverage(RUN_DATE, FIXED_TS))
    # No enrichment_v2.json at all.


@case("b_truncated_enrichment", 1, True, "enrichment_present",
      gate_now=FIXED_NOW)
def _(run_dir):
    events = make_events()
    write_json(os.path.join(run_dir, "events.json"), events)
    write_json(os.path.join(run_dir, "coverage_v2.json"),
               make_coverage(RUN_DATE, FIXED_TS))
    with open(os.path.join(run_dir, "enrichment_v2.json"), "w") as fh:
        fh.write('{"sr:match:10000001": {"eventId": "sr:match:10000001", '
                 '"non_goal_rates": {"home": {"matches_wi')


@case("c_fixture_count_mismatch", 1, True, "enrichment_fixture_match",
      gate_now=FIXED_NOW)
def _(run_dir):
    events = make_events()
    write_json(os.path.join(run_dir, "events.json"), events)
    write_json(os.path.join(run_dir, "coverage_v2.json"),
               make_coverage(RUN_DATE, FIXED_TS))
    # 9 records for 10 events (one fixture missing from enrichment).
    write_json(os.path.join(run_dir, "enrichment_v2.json"),
               make_enrichment(events, FIXED_TS,
                               drop=("sr:match:10000010",)))


@case("d_coverage_below_threshold_timelines", 1, True,
      "completeness_timelines", gate_now=FIXED_NOW)
def _(run_dir):
    events = make_events()
    write_json(os.path.join(run_dir, "events.json"), events)
    # Timelines 18/20 = 90.0% < 99.5%; stats 20/20 = 100%.
    write_json(os.path.join(run_dir, "coverage_v2.json"),
               make_coverage(RUN_DATE, FIXED_TS, tl_have=18))
    write_json(os.path.join(run_dir, "enrichment_v2.json"),
               make_enrichment(events, FIXED_TS))


@case("d2_coverage_below_threshold_stats", 1, True, "completeness_stats",
      gate_now=FIXED_NOW)
def _(run_dir):
    events = make_events()
    write_json(os.path.join(run_dir, "events.json"), events)
    # Stats 19/20 = 95.0% < 99.9%; timelines 20/20 = 100%.
    write_json(os.path.join(run_dir, "coverage_v2.json"),
               make_coverage(RUN_DATE, FIXED_TS, stats_have=19))
    write_json(os.path.join(run_dir, "enrichment_v2.json"),
               make_enrichment(events, FIXED_TS))


@case("e_stale_but_complete", 1, True, "staleness")
def _(run_dir):
    events = make_events()
    write_json(os.path.join(run_dir, "events.json"), events)
    # Complete counts, but yesterday's date + yesterday's timestamp,
    # sitting in today's (2026-12-06) run folder.
    write_json(os.path.join(run_dir, "coverage_v2.json"),
               make_coverage("2026-12-05", "2026-12-05T05:47:07Z"))
    write_json(os.path.join(run_dir, "enrichment_v2.json"),
               make_enrichment(events, "2026-12-05T05:47:07Z"))


@case("f_pass_live_shape", 0, False, None, gate_now=FIXED_NOW)
def _(run_dir):
    events = make_events()
    write_json(os.path.join(run_dir, "events.json"), events)
    # Live 6 Dec shape: stats 100%, timelines 100% here (live was
    # 99.98% -- 9,017/9,019); same field names, date + fresh timestamp.
    write_json(os.path.join(run_dir, "coverage_v2.json"),
               make_coverage(RUN_DATE, FIXED_TS))
    write_json(os.path.join(run_dir, "enrichment_v2.json"),
               make_enrichment(events, FIXED_TS))


@case("h1_repair_after_midnight_utc", 0, False, None,
      gate_now="2026-12-07T01:00:00Z")
def _(run_dir):
    events = make_events()
    write_json(os.path.join(run_dir, "events.json"), events)
    # Repair re-run finishing 01:30 WAT on 2026-12-07: coverage date
    # is the run date (enrich_v2.py writes it from the run date), but
    # generated_at_utc is 2026-12-07T00:30:00Z -- next-day UTC date.
    # The old gate rejected this fresh file on the UTC-date check and
    # no re-run could fix it (finding 3a). Gate clock simulated at
    # 2026-12-07T01:00:00Z, so the file is 30 min old: must PASS.
    # retrieved_at is the same post-midnight timestamp, so check 7
    # exercises the WAT rule too.
    write_json(os.path.join(run_dir, "coverage_v2.json"),
               make_coverage(RUN_DATE, "2026-12-07T00:30:00Z"))
    write_json(os.path.join(run_dir, "enrichment_v2.json"),
               make_enrichment(events, "2026-12-07T00:30:00Z"))


@case("h2_generated_yesterday", 1, True, "staleness",
      gate_now="2026-12-06T07:00:00Z")
def _(run_dir):
    events = make_events()
    write_json(os.path.join(run_dir, "events.json"), events)
    # Generated 2026-12-05T10:00:00Z (11:00 WAT yesterday), 21 h
    # before the simulated gate run -- outside the WAT run window and
    # outside the 12 h age bound. Coverage date claims today, so the
    # failure must come from the generated-timestamp checks, not the
    # date field (case e already covers the date-field mismatch).
    write_json(os.path.join(run_dir, "coverage_v2.json"),
               make_coverage(RUN_DATE, "2026-12-05T10:00:00Z"))
    write_json(os.path.join(run_dir, "enrichment_v2.json"),
               make_enrichment(events, "2026-12-05T10:00:00Z"))


@case("i_season_attack_absent", 1, True, "season_attack_coverage",
      gate_now=FIXED_NOW)
def _(run_dir):
    events = make_events()
    write_json(os.path.join(run_dir, "events.json"), events)
    # F-230 shape: counts complete, file fresh, fixture floor met --
    # but no goals_scored_per_match on any fixture. The gate must
    # block on the season-attack check, not pass a board whose season
    # lambdas would all be None.
    write_json(os.path.join(run_dir, "coverage_v2.json"),
               make_coverage(RUN_DATE, FIXED_TS))
    write_json(os.path.join(run_dir, "enrichment_v2.json"),
               make_enrichment(events, FIXED_TS,
                               with_season_attack=False))


def main():
    lines = []
    lines.append("gate matrix test -- %s (run date %s)"
                 % (datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    RUN_DATE))
    lines.append("gate: %s" % GATE)
    all_ok = True
    passed_count = 0
    for case_id, setup, expect_exit, expect_marker, expect_check in CASES:
        run_dir = build_case(case_id, setup)
        proc = run_gate(run_dir, gate_now=CASE_NOW.get(case_id))
        marker = os.path.join(run_dir, "GATE-BLOCKED-V2")
        odds_marker = os.path.join(run_dir, "GATE-BLOCKED")
        record = os.path.join(run_dir,
                              "gate_enrichment_v2_%s.json" % RUN_DATE)
        problems = []
        if proc.returncode != expect_exit:
            problems.append("exit %d, want %d"
                            % (proc.returncode, expect_exit))
        if os.path.exists(marker) != expect_marker:
            problems.append("GATE-BLOCKED-V2 present=%s, want %s"
                            % (os.path.exists(marker), expect_marker))
        if os.path.exists(odds_marker):
            problems.append("odds gate marker GATE-BLOCKED was created "
                            "(must stay distinct)")
        if not os.path.exists(record):
            problems.append("JSON record gate_enrichment_v2_%s.json missing"
                            % RUN_DATE)
        if expect_check:
            alert = (proc.stdout + proc.stderr).strip().splitlines()
            if not any(expect_check in line for line in alert):
                problems.append("alert does not name failing check %r "
                                "(output: %r)" % (expect_check, alert[:1]))
        else:
            if "GATE-PASS-V2" not in proc.stdout:
                problems.append("pass case did not print GATE-PASS-V2")
        status = "PASS" if not problems else "FAIL"
        if problems:
            all_ok = False
        else:
            passed_count += 1
        lines.append("case %s: %s (exit=%d, marker=%s) %s"
                     % (case_id, status, proc.returncode,
                        os.path.exists(marker),
                        "; ".join(problems) if problems else ""))
        first = (proc.stdout.strip().splitlines() or ["<no output>"])[0]
        lines.append("    alert: %s" % first[:220])
    lines.append("MATRIX RESULT: %s (%d/%d cases)"
                 % ("ALL PASS" if all_ok else "FAILURES PRESENT",
                    passed_count, len(CASES)))
    text = "\n".join(lines) + "\n"
    with open(LOG_PATH, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text, end="")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
