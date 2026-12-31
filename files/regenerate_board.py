#!/usr/bin/env python3
"""Regenerate the day's GOAT AI board after a slips-config replacement.

NE14 (staged): the regen uses the APPROVED 10-slip structure
(slips_config.json v2.0 next to this script) via the NE14 slip_builder,
and writes its OWN booking journal + outputs under a regen folder
(--regen-dir, default <run-dir>/regen_v2) — never the morning run's
journal (booking_2026-12-02_journal.json) or its booking/codes files.
After the engine self-check step passes, the four 20,000-odds pool lists
are written into the regen verdicts file so the report dashboard's
Strongest 5 table resolves. The Overnight slip is skipped when its
pool is empty (book_slips_api.py logs it; the delivered code stands).

NE15 (landing merge): the pipeline steps are rewired to the integrated
step-6 order (PIPELINE_WIRING.md §1): acquire -> enrich -> analyse
(merge of the analysed batches via merge_main.py — the batch drivers
are NOT run here; NE11's REGENERATION_PLAN.md §4 defines analyse as
the merge step, the batches being produced by the batch agents) ->
story (one_engine.py --live) -> consensus
(build_consensus.py, disabled-safe: a build failure never blocks) ->
slip-build (rebuild slips.json from the new builder on the regen
verdicts, M4 — the self-check must not consume the morning's 22-category
slips.json) -> selection odds refresh in ordinary non-Arbiter mode,
then slips rebuilt again on the refreshed snapshot (lane 195: the
self-check must never judge preliminary prices against a fresher
comparator snapshot left by a previous generation) -> engine
self-check (engine_selfcheck.py --promote, B1) -> build
report -> book -> place codes + re-render report + verify codes (NE27:
the booker writes codes.json to the regen folder, but build_report.py
reads the run root — the driver archives the morning board's codes.json,
places the regen codes at the run root, re-renders the report, and fails
loudly when a booked code is not shown in the rendered table) ->
checklist (run_checklist.py --verifier
engine_selfcheck_result_<date>.json, the FINAL gate after book; a checklist
failure aborts the regen as undelivered).

Pipeline (same order as the daily run): acquire -> enrich -> analyse ->
story -> consensus -> slip-build -> selection odds refresh and slip
rebuild -> engine self-check (--promote) -> build
report -> book -> place codes + re-render report + verify codes (NE27) ->
checklist.
Only fixtures kicking off more than thirty minutes after the
regeneration time (WAT) are re-acquired, re-analysed and re-booked;
fixtures already kicked off or inside that bookable buffer are
excluded, never re-analysed or re-booked. After the self-check swaps
are board-gated, the Arbiter producer promotes its finals into the
canonical verdicts. The exact Arbiter final odds refresh then
reprices those signed selections in one fresh snapshot, with no
rescue and no regate, before the final slip rebuild, report and
booking, so no regeneration ships a pre-Arbiter board or a board
priced from stale odds. Every subprocess receives GOAT_RUN_DIR and
the cron governing rollout flags from this driver, never from the
caller shell. The fresh suite record is the one exception and
strips every rollout flag.

Safety rules (all fail-closed):
- Dry-run is the default: --book must be passed explicitly to mint codes.
- The Goal Verifier step must complete (exit 0 + a verifier report file);
  if it did not, the driver refuses to build the report or book.
- The booking journal is loaded before any booking; a corrupt journal
  aborts the run (never treated as empty — it may hold live codes).
- On start, journaled slips are skipped unless --force.
- E3 share-code POSTs are retried ONLY on curl exit 6/7, max 3 attempts
  (enforced inside book_slips_api.py, unchanged here).
- Booking mode runs a fresh repository test suite and records it on
  the regenerated board generation immediately before booking. The
  suite directory is the --suite-dir argument when given, then the
  GOAT_SUITE_DIR environment variable, then this script directory,
  then the repository files directory under the user home folder.
  Every candidate must prove a repository checkout and the stale
  live tree never qualifies. --skip-suite-check skips only the
  early proof that a repository checkout exists; it never skips
  the fresh suite run or its record. Dry-run runs no suite.

Usage (staged; run from the run folder or pass --run-dir):
    python3 regenerate_board.py --run-dir ~/workspace/daily-runs/2026-12-02 \
        --config slips_config.json --regen-time "2026-12-02 07:40:00+01:00"
    python3 regenerate_board.py --run-dir ... --config ... --book   # live booking
    python3 regenerate_board.py --run-dir ... --config ... --book \
        --suite-dir ~/workspace/goat-engine/files   # explicit suite checkout

Each pipeline step is a command template in STEPS; {run_dir}, {config},
{manifest}, {date} are substituted. NOTE on the kickoff filter: the
Bookie listing sweep is day-wide by API design (it cannot take a
filtered event list), so the exclusion is enforced downstream of the
sweep, at the post-merge gate (verdicts inside the cutoff stay on
the board as named No bet rows and leave every board list), at the
verifier/report inputs, and at booking bind (live kickoff check).
The manifest records exactly which fixtures the regeneration may
touch and names every excluded fixture beside its board row;
nothing excluded ever reaches a slip or a booking. A future
acquire --events-file
flag would enforce the filter upstream; that is out of NE11 scope. The verifier command is configurable
(--verifier-cmd); the default runs the engine self-check (engine_selfcheck.py,
PIPELINE_WIRING.md §1c) against the merged verdicts + built slips, with
--consensus and --story-verdicts. The driver checks for the verifier
result file (--verifier-report, default engine_selfcheck_result_<date>.json in
the run folder) after the step and refuses to continue without it. The
checklist step is the final gate after book: it runs run_checklist.py
with --verifier engine_selfcheck_result_<date>.json (and --final in --book mode
only — in dry-run there is no booking file yet, so the book items are
PENDING by design and --final would abort the preview); a checklist
failure aborts the regen as undelivered.
"""
import argparse
import html
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime

# B5 (review, 2 Dec 2026): the driver must import from the run-folder
# layout, where its own dir (run-folder/) holds NO slip_builder.py —
# the integrated driver inserted only its own dir on sys.path and could
# not even be imported (ModuleNotFoundError). Mirror book_main_slips.py:
# own dir first, then the tree root (parent of run-folder/, which holds
# the staged pipeline modules), then the live files dir as fallback.
# LANDING NOTE: when this script lands in the run folder its parent dir
# holds no pipeline modules, so the fallback live-dir line is what finds
# slip_builder there — keep all three lines at landing.
sys.path.insert(0, os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import slip_builder
import board_generation
import booking_journal
try:
    import slip_eligibility
except ImportError:  # F-311 layer absent: base eligibility stands
    slip_eligibility = None

LIVE_FILES = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files")
DEFAULT_RUN = "/home/hatch/workspace/daily-runs/2026-12-02"

# Pipeline steps, in order. {run_dir} {config} {manifest} {date} are
# substituted. Steps run with cwd=run_dir (the scripts carry hardcoded
# run-folder paths, as in the daily run). The analyse step is the batch
# merge entry point for this staged driver: the analysis batches are
# produced by the batch agents and merged by merge_main.py; the driver
# invokes the merge, which is the step that turns analysed verdicts into
# the board. (The acquire/enrich/analyse batch scripts themselves are
# invoked exactly as the daily cron invokes them.)
STEPS = [
    ("acquire", [sys.executable, "acquire.py"]),
    ("enrich", [sys.executable, "enrich_v2.py"]),
    ("analyse", [sys.executable, "merge_main.py"]),  # merge analysed batches
    ("story", None),      # story engine run_board --live
    ("consensus", None),  # build_consensus.py (disabled-safe, never a block)
    # Lane 195: refresh selection odds before verify, then
    # rebuild slips, so the self-check judges one coherent
    # snapshot instead of preliminary prices against a
    # previous generation comparator.
    ("preverify-odds-refresh", None),
    ("verify", None),     # engine self-check — command from --verifier-cmd
    ("report", [sys.executable, "build_report.py"]),
    # Lane 112 producer order: release record written by the
    # report build, then the named pre-booking checklist pass,
    # then the suite result recorded on the final board, then
    # booking. The post-booking final checklist stays after book.
    ("prebooking-checklist", None),
    ("suite-record", None),
    ("book", None),       # book_slips_api.py --book / --dry-run (D-77)
    ("checklist", None),  # run_checklist.py --verifier (final gate)
]

# G2 one sequencing home: the lawful chain order is declared here and
# checked against this driver's source at start-up. Preflight stops a
# stale board before any judge spend, refresh reprices, the producer
# signs and promotes, slips rebuild from the one snapshot, and the
# gates run after report and book. A reordered edit fails closed in
# the driver instead of relying on operator memory.
SEQUENCING_HOME = (
    "preflight",
    "refresh",
    "producer",
    "slips",
    "gate",
)
_SEQUENCING_MARKERS = (
    ("refresh", "apply_preverify_odds_refresh("),
    ("gate", "board gate (post-self-check swaps)"),
    ("preflight", "odds_refresh_preflight"),
    ("producer", "arbiter (promote finals)"),
    ("refresh", "odds refresh (Arbiter finals)"),
    ("refresh", "apply_bound_audit_refresh(run_dir, env_extra)"),
    ("slips", "build_slips_file(run_dir, env_extra, board_type)"),
    ("gate", "checklist (pre-booking gate)"),
)


def sequencing_home_faults(source=None):
    """Return named faults when this driver drifts from the one order.

    Inputs: optional driver source text (read from this file when None).
    Outputs: list of fault strings, empty when every marker appears in
    the lawful preflight, refresh, producer, slips and gate order.
    Failures: unreadable source is a named fault, never a pass.
    """
    faults = []
    if source is None:
        try:
            with open(os.path.abspath(__file__), encoding="utf-8") as fh:
                source = fh.read()
        except OSError:
            return ["driver_source_unreadable"]
    positions = []
    for stage, marker in _SEQUENCING_MARKERS:
        position = source.find(marker)
        if position < 0:
            faults.append("missing_marker:%s:%s" % (stage, marker))
            continue
        positions.append((stage, marker, position))
    ordered = sorted(positions, key=lambda item: item[2])
    if ordered != positions:
        faults.append("sequencing_home_reordered")
    return faults



def _atomic_write_json(path, data, indent=None):
    """Write JSON to path through an exclusive temp inode plus replace.

    Why: a fixed temp name such as path + ".tmp" can be planted as a
    hardlink or symlink, and opening it for writing truncates the
    outside file it points at. mkstemp creates a fresh inode nobody
    else can pre-plant, and os.replace swaps it over the target name
    itself, so a planted link at either name is never written through.
    Existing target permission bits are preserved; a new file gets
    0o644. On failure the temp is unlinked and the error re-raised.
    """
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp_path = tempfile.mkstemp(dir=folder, prefix=".regen.",
                                    suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=indent)
        try:
            _st = os.lstat(path)
            mode = (_st.st_mode & 0o777
                    if stat.S_ISREG(_st.st_mode) else 0o644)
        except OSError:
            mode = 0o644
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise

class RegenError(RuntimeError):
    pass


ROLLOUT_FLAGS = (
    "GOAT_PHASE1_NEW_FAMILIES",
    "GOAT_PHASE2_STORY_FIRST",
    "GOAT_PHASE3_EDGE_GATE",
    "GOAT_PHASE4_PRICE_BLIND_RANKING",
    "GOAT_PHASE5_VERIFIER_FOLDIN",
    "GOAT_PHASE6_ADVISOR",
    "GOAT_D42_NON_SENIOR_EXCLUSION",
    "GOAT_PHASE7_OBJECTIVE",
    "GOAT_BATCHC_CORNERS_NB",
)

# The cron governing pipeline environment, owned by this driver.
# Lane 183 proved the failure class on 25 December 2026: a manual
# shell with GOAT_RUN_DIR unset sent enrichment to the stale
# 2026-12-06 default, and a second manual shell with the rollout
# flags unset withheld with CANNOT_DERIVE_CAP. Generation steps
# therefore receive this exact environment from the driver, never
# from the caller shell. A None value deletes the flag in
# run_step. Phase 3, Phase 6 and D42 stay off.
GOVERNING_ROLLOUT_FLAGS = {
    "GOAT_PHASE1_NEW_FAMILIES": "1",
    "GOAT_PHASE2_STORY_FIRST": "1",
    "GOAT_PHASE3_EDGE_GATE": None,
    "GOAT_PHASE4_PRICE_BLIND_RANKING": "1",
    "GOAT_PHASE5_VERIFIER_FOLDIN": "1",
    "GOAT_PHASE6_ADVISOR": None,
    "GOAT_D42_NON_SENIOR_EXCLUSION": None,
    "GOAT_PHASE7_OBJECTIVE": "1",
    "GOAT_BATCHC_CORNERS_NB": "1",
}


def pipeline_env(run_dir, manifest_path, regen_time):
    """Exact environment for every regeneration subprocess.

    GOAT_RUN_DIR always names this run folder, so no step can
    fall back to a stale dated default. The governing rollout
    flags are set or deleted exactly as the cron pipeline runs
    them. The fresh suite is the one exception: it strips every
    rollout flag in record_fresh_suite.
    """
    stamp = (regen_time.isoformat()
             if hasattr(regen_time, "isoformat")
             else str(regen_time))
    env = {
        "GOAT_RUN_DIR": os.path.abspath(os.path.expanduser(
            str(run_dir))),
        "GOAT_REGEN_MANIFEST": os.path.abspath(
            os.path.expanduser(str(manifest_path))),
        "GOAT_REGEN_TIME_WAT": stamp,
    }
    env.update(GOVERNING_ROLLOUT_FLAGS)
    # Lane 747: the judge dark-slot flag is deleted, never
    # inherited. Census lane739 found it set nowhere searched,
    # but run_step copies the full parent environment, so a
    # stray parent value, padded or exact, would reach the
    # producer and arm a dark Claude or Vercel judge route
    # beside route, connector, and model settings. Arming a
    # dark route requires deliberately placing the flag in the
    # immediate checker environment; no pipeline path forwards
    # it. Route, connector, and model names still forward.
    env["GOAT_JUDGE_DARK_SLOT"] = None
    return env


def resolve_suite_dir(suite_dir=None):
    """Repository files directory for a fresh suite, or None.

    Regeneration mints a new board generation, so the old
    suite record can never bind to it and the guarded rebind
    rightly refuses. Booking therefore needs a genuinely
    fresh suite run recorded on the regenerated generation.
    That run must happen in a repository checkout, never in
    the stale live tree and never in a run folder copy. A
    directory proves itself with the test runner, the gate
    manifest and a repository marker beside it.
    """
    candidates = []
    if suite_dir:
        candidates.append(suite_dir)
    if os.environ.get("GOAT_SUITE_DIR"):
        candidates.append(os.environ["GOAT_SUITE_DIR"])
    candidates.append(os.path.dirname(os.path.abspath(__file__)))
    # Staged layout: this module is copied into a run folder,
    # where its own directory cannot prove a repository
    # checkout. The known repository files directory under
    # the user home folder is the final candidate, judged by
    # the same proof checks and stale live tree refusal.
    candidates.append(os.path.expanduser(
        "~/workspace/goat-engine/files"))
    for candidate in candidates:
        path = os.path.abspath(os.path.expanduser(
            str(candidate)))
        if "goals/daily-oracle-report-pipeline" in \
                path.replace(os.sep, "/"):
            continue
        if os.path.isfile(os.path.join(
                path, "tests", "run_tests.py")) \
                and os.path.isfile(os.path.join(
                    path, "gate_modules_manifest.json")) \
                and os.path.exists(os.path.join(
                    os.path.dirname(path), ".git")):
            return path
    return None


def _run_fresh_suite(command, cwd, env, log_path):
    """Run the suite once, writing its whole log to log_path."""
    with open(log_path, "w", encoding="utf-8") as log:
        proc = subprocess.run(
            command, cwd=cwd, env=env,
            stdout=log, stderr=subprocess.STDOUT, text=True)
    return proc.returncode


def record_fresh_suite(run_dir, suite_dir=None, runner=None):
    """Run and record a fresh suite on the regenerated board.

    This is the only suite step before regeneration booking.
    It runs the repository suite with every rollout flag
    unset, writes regen_suite.log in the run folder, and
    records that fresh log through the suite gate recorder,
    which stamps the regenerated generation and the final
    board fingerprint. A missing repository checkout, a
    duplicate log recording, a red suite or a failed record
    raises RegenError before any code is minted. The runner
    argument exists only so tests can prove this wiring
    without running the heavy suite.
    """
    resolved = resolve_suite_dir(suite_dir)
    if resolved is None:
        raise RegenError(
            "no repository checkout can be proven for the "
            "fresh suite run; pass --suite-dir with the "
            "repository files directory or set GOAT_SUITE_DIR, "
            "because a suite recorded from the stale live "
            "tree or a run folder copy can never govern "
            "regeneration booking")
    os.makedirs(run_dir, exist_ok=True)
    log_path = os.path.join(run_dir, "regen_suite.log")
    command = [sys.executable,
               os.path.join(resolved, "tests", "run_tests.py")]
    env = {key: value for key, value in os.environ.items()
           if key not in ROLLOUT_FLAGS
           and key not in ("GOAT_RUN_DIR", "GOAT_REGEN_MANIFEST",
                           "GOAT_REGEN_TIME_WAT",
                           "GOAT_JUDGE_DARK_SLOT")}
    exit_code = (runner or _run_fresh_suite)(
        command, resolved, env, log_path)
    import suite_gate
    try:
        record = suite_gate.record_suite_result(
            run_dir, log_path, exit_code, resolved)
    except suite_gate.SuiteRecordRefused as exc:
        raise RegenError(
            "fresh suite log recording refused: %s" % exc)
    if exit_code != 0 or record.get("status") != "PASS":
        detail = (record.get("suite_log_freshness_error")
                  or record.get("result_line")
                  or "no result line")
        raise RegenError(
            "fresh suite run on the regenerated board did "
            "not pass cleanly (exit code %r, %s); booking "
            "stops until the repository suite runs green "
            "and records on this generation"
            % (exit_code, detail))
    return record


def wat_now():
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Africa/Lagos"))


def parse_regen_time(value):
    if value is None:
        return wat_now()
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        from zoneinfo import ZoneInfo
        dt = dt.replace(tzinfo=ZoneInfo("Africa/Lagos"))
    return dt


def iter_universe(run_dir):
    """Stream the day fixture universe one fixture at a time.

    The full events file is never loaded whole here, because that
    reintroduces the memory failure the slim story file exists to
    prevent. Each fixture is parsed, yielded and released, so peak
    memory holds one fixture. When neither source file exists, or
    the file cannot be streamed, this raises RegenError naming the
    cause, so the manifest step fails closed by name. There is no
    fallback that loads the full events file whole, here or for the
    story stage.
    """
    import slim_events
    events_path = os.path.join(run_dir, "events.json")
    verdicts_path = os.path.join(run_dir, "verdicts.json")
    fixtures_path = os.path.join(run_dir, "fixtures.json")
    # Lane 207, 25 Dec 2026: a universe refresh added three
    # confirmed fixtures to fixtures.json after the morning
    # freeze, while events.json still held the old fifty nine.
    # The manifest froze from events.json and silently left the
    # three new fixtures outside the regeneration. The fixture
    # list is the universe record, so its rows join the stream
    # first and win by event identifier, with the kickoff field
    # normalised to kickoff_wat. Events rows not in the fixture
    # list still stream, so nothing already known is dropped.
    seen = set()
    if os.path.exists(fixtures_path):
        try:
            with open(fixtures_path, encoding="utf-8") as fh:
                fixture_rows = json.load(fh)
        except Exception as exc:
            raise RegenError(
                "regeneration manifest cannot read the fixture "
                f"universe from {fixtures_path}: "
                f"{type(exc).__name__}: {exc}, so the manifest "
                "step fails closed") from exc
        for row in fixture_rows or []:
            if isinstance(row, dict) and row.get("eventId"):
                item = dict(row)
                if not item.get("kickoff_wat") and item.get("ko"):
                    item["kickoff_wat"] = str(item["ko"]).replace(
                        " ", "T")
                seen.add(item["eventId"])
                yield item
    if os.path.exists(events_path):
        path, key = events_path, "events"
    elif os.path.exists(verdicts_path):
        path, key = verdicts_path, "verdicts"
    elif seen:
        return
    else:
        raise RegenError(
            "regeneration manifest cannot stream the fixture "
            f"universe: neither {events_path} nor {verdicts_path} "
            "exists, so the manifest step fails closed")
    try:
        for item in slim_events.iter_json_items(path, key=key):
            if isinstance(item, dict) and item.get(
                    "eventId") in seen:
                continue
            yield item
    except RegenError:
        raise
    except Exception as exc:
        raise RegenError(
            "regeneration manifest cannot stream the fixture "
            f"universe from {path}: {type(exc).__name__}: {exc}, "
            "so the manifest step fails closed") from exc


def merge_missing_story_verdicts(run_dir):
    """Append story verdicts for fixtures absent from verdicts.

    Lane 207, 25 Dec 2026: a universe refresh confirmed three
    senior fixtures after the morning freeze. Acquisition and
    the story engine analysed all sixty two fixtures, while
    the analyse merge still carried the fifty nine morning
    batch verdicts, so the three new fixtures had analysis
    beside the board instead of on it and the checklist
    rightly failed the count. A story row for a fixture with
    no board verdict is appended whole, stamped as a universe
    refresh addition, and then passes the same consensus,
    slip, self-check, board gate and Arbiter steps as every
    other row. Nothing is invented and no existing verdict is
    touched. Returns the appended count.
    """
    verdicts_path = os.path.join(run_dir, "verdicts.json")
    story_path = os.path.join(run_dir, "story_verdicts.json")
    if not (os.path.exists(verdicts_path)
            and os.path.exists(story_path)):
        print("[regen] story verdict merge: a source file is "
              "absent, zero rows appended, named not hidden")
        return 0
    with open(verdicts_path, encoding="utf-8") as fh:
        verdicts = json.load(fh)
    rows = (verdicts.get("verdicts")
            if isinstance(verdicts, dict) else verdicts)
    known = {row.get("eventId") for row in rows or []
             if isinstance(row, dict)}
    with open(story_path, encoding="utf-8") as fh:
        story = json.load(fh)
    story_rows = (story.get("verdicts")
                  if isinstance(story, dict) else story)
    appended = []
    for row in story_rows or []:
        if not isinstance(row, dict):
            continue
        if row.get("eventId") and row["eventId"] not in known:
            addition = dict(row)
            addition["universe_refresh_addition"] = True
            # Board rows carry verdict SELECTION or NO_BET, a
            # plain selection field, specifier and implied
            # probability. Story rows carry the selection as a
            # dictionary and no verdict field, which crashed
            # the report tally. Normalise to board shape
            # without changing the pick: the story selection
            # dictionary is preserved whole beside it.
            if addition.get("selection") is not None:
                # The story validator reads the selection
                # dictionary on story rows, so it stays whole;
                # a copy is named beside it for board readers.
                addition["story_selection"] = addition["selection"]
            addition.setdefault(
                "verdict",
                "NO_BET" if addition.get("no_bet") else "SELECTION")
            addition.setdefault("specifier", "")
            if addition.get("implied_prob") is None and addition.get(
                    "odds"):
                addition["implied_prob"] = round(
                    1.0 / float(addition["odds"]), 6)
            appended.append(addition)
            known.add(row["eventId"])
    if appended:
        rows.extend(appended)
        _atomic_write_json(verdicts_path, verdicts)
    print("[regen] story verdict merge: %d universe refresh "
          "fixture verdicts appended to the board"
          % len(appended))
    return len(appended)


BACKFILL_JOIN_KEYS = (
    "xg", "referee", "injuries", "backfill_fields",
    "oracle_stats", "oracle_xg", "gapfill", "gapfill_trace",
    "lineups",
)


def join_backfill_into_events(run_dir):
    """Join validated backfill rows into events.json by eventId.

    Lane 207, 25 Dec 2026: the Google backfill stage writes
    events_backfilled.json, acquire rewrites events.json without
    the backfill keys, and the story stage slim-reads
    events.json. Acquired data therefore sat beside the
    analysis instead of inside it, and a regenerated board ran
    on structured core only. This join runs after acquire and
    enrich, before the slim story projection. It fills only
    keys missing or empty on the event, so structured data
    already present always wins. Identity is the Sportradar
    event identifier only. A backfill row with no matching
    event joins nothing and is counted unmatched. A missing
    backfill file is a named zero. Nothing is invented.
    Returns the join counts for the stage record.
    """
    events_path = os.path.join(run_dir, "events.json")
    backfill_path = os.path.join(run_dir, "events_backfilled.json")
    if not os.path.exists(events_path):
        print("[regen] backfill join: events.json absent, zero "
              "fixtures joined, named not hidden")
        return {"backfill_file": "absent", "fixtures_joined": 0,
                "keys_filled": 0, "backfill_rows_unmatched": 0,
                "footymetrics_quarantined": 0}
    counts = {"backfill_file": "absent", "fixtures_joined": 0,
              "keys_filled": 0, "backfill_rows_unmatched": 0,
              "footymetrics_quarantined": 0}
    if not os.path.exists(backfill_path):
        print("[regen] backfill join: events_backfilled.json "
              "absent, zero fixtures joined, named not hidden")
        by_id = {}
    else:
        with open(backfill_path, encoding="utf-8") as fh:
            backfill = json.load(fh)
        if isinstance(backfill, dict):
            backfill = backfill.get("events") or []
        by_id = {}
        for row in backfill or []:
            if isinstance(row, dict) and row.get("eventId"):
                by_id[row["eventId"]] = {
                    key: row[key] for key in BACKFILL_JOIN_KEYS
                    if row.get(key) not in (None, {}, [], "")}
        counts["backfill_file"] = "present"
    if False:
        pass
    with open(events_path, encoding="utf-8") as fh:
        events = json.load(fh)
    rows = events.get("events") if isinstance(events, dict) else events
    matched = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        fill = by_id.get(row.get("eventId"))
        if not fill:
            continue
        matched.add(row["eventId"])
        filled = 0
        for key, value in fill.items():
            if row.get(key) in (None, {}, [], ""):
                row[key] = value
                filled += 1
        if filled:
            counts["fixtures_joined"] += 1
            counts["keys_filled"] += filled
    # Lane 207 census: FootyMetrics league pages matched by
    # league name alone joined wrong-country pages to pool
    # fixtures (French Ligue 2 on Algerian Ligue 2). The block
    # carries no country proof field, so identity is unproven
    # and the block is quarantined before analysis and report.
    # Wrong identity is rejected, never consumed or displayed.
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        external = row.get("external")
        if isinstance(external, dict) and external.get(
                "footymetrics_league"):
            block = external["footymetrics_league"]
            country = (block.get("country")
                       if isinstance(block, dict) else None)
            if not country or str(country).lower() not in str(
                    row.get("country") or "").lower():
                external["footymetrics_league"] = None
                counts["footymetrics_quarantined"] += 1
    counts["backfill_rows_unmatched"] = len(
        [event_id for event_id in by_id if event_id not in matched])
    _atomic_write_json(events_path, events)
    print("[regen] backfill join: %d fixtures joined, %d keys "
          "filled, %d backfill rows unmatched, %d unproven "
          "FootyMetrics league pages quarantined"
          % (counts["fixtures_joined"], counts["keys_filled"],
             counts["backfill_rows_unmatched"],
             counts["footymetrics_quarantined"]))
    return counts


def _exclusion_code(kickoff, wall_now):
    """Kicked off only when actually kicked off at the wall clock."""
    return "kicked_off" if kickoff <= wall_now else "buffer"


def retain_excluded_as_no_bet(verdicts, regen_time, wall_now=None):
    """Keep excluded fixtures on the board as named No bet rows.

    The stated regeneration time sets the exclusion cutoff,
    kickoff at or before that time plus the thirty minute
    bookable buffer. The wall clock sets the label: kicked_off
    only when the kickoff has actually passed, buffer when it
    is still in the future but inside the cutoff. Deleting
    the row instead left fifty-nine listed fixtures and
    fifty-eight board rows on 25 Dec 2026, with the excluded
    fixture named nowhere the checklist or the all-fixtures
    report could count. The original pick is kept under
    gated_original_pick for audit and the shipped fields are
    nulled, so nothing excluded can reach a slip or a booking.
    Returns (rows, excluded_rows) with every input row kept
    exactly once, in order.
    """
    wall = wall_now or wat_now()
    if wall.tzinfo is None:
        from zoneinfo import ZoneInfo
        wall = wall.replace(tzinfo=ZoneInfo("Africa/Lagos"))
    _included, excluded = slip_builder.split_by_kickoff(
        list(verdicts or []), regen_time)
    excluded_ids = {id(row) for row in excluded}
    rows, excluded_rows = [], []
    for verdict in verdicts or []:
        if id(verdict) not in excluded_ids:
            rows.append(verdict)
            continue
        row = dict(verdict)
        kickoff = slip_builder.kickoff_dt(row)
        if kickoff.tzinfo is None:
            from zoneinfo import ZoneInfo
            kickoff = kickoff.replace(
                tzinfo=ZoneInfo("Africa/Lagos"))
        code = _exclusion_code(kickoff, wall)
        if row.get("verdict") == "SELECTION" or row.get("market"):
            row["gated_original_pick"] = {
                "market": row.get("market"),
                "specifier": row.get("specifier") or "",
                "outcome": row.get("outcome"),
                "odds": row.get("odds"),
                "bookAs": row.get("bookAs"),
            }
        row["verdict"] = "NO_BET"
        for field in ("market", "outcome", "odds", "confidence",
                      "c_hat", "ev_value", "raw_edge",
                      "value_edge"):
            row[field] = None
        row["specifier"] = ""
        row["arbiter_final"] = False
        row["slip_eligible"] = False
        row["slip_ineligible_reason"] = code
        row["no_bet_reason_code"] = code
        row["no_bet_bucket"] = "kicked_off"
        row["excluded_at_regen_time_wat"] = (
            regen_time.isoformat()
            if hasattr(regen_time, "isoformat")
            else str(regen_time))
        row["excluded_wall_time_wat"] = wall.isoformat()
        if code == "kicked_off":
            row["no_bet_reason"] = (
                "No bet (kicked_off): kickoff %s Nigerian time "
                "has passed at the wall clock %s Nigerian "
                "time, so this fixture is excluded from this "
                "board by name and cannot be booked."
                % (kickoff.isoformat(), wall.isoformat()))
        else:
            row["no_bet_reason"] = (
                "No bet (buffer): kickoff %s Nigerian time is "
                "inside the thirty minute bookable buffer "
                "after the stated regeneration time %s "
                "Nigerian time, so this fixture is excluded "
                "from this board by name and cannot be booked."
                % (kickoff.isoformat(),
                   row["excluded_at_regen_time_wat"]))
        row["rationale"] = row["no_bet_reason"]
        rows.append(row)
        excluded_rows.append(row)
    return rows, excluded_rows


def build_manifest(run_dir, regen_time, out_dir=None,
                   wall_now=None):
    """Split the universe by kickoff vs regen time; write regen_manifest.json.

    Included: kickoff more than thirty minutes after regen_time, the
    shared bookable buffer. Excluded: kicked off or inside the buffer.
    The manifest is the single record of what the regeneration may touch.
    NE14: the manifest lives under the regen folder (out_dir), never the
    morning run folder.
    """
    included_ids, excluded_ids = [], []
    excluded_fixtures = []
    wall = wall_now or wat_now()
    total = 0
    for item in iter_universe(run_dir):
        total += 1
        if not isinstance(item, dict) or not item.get("eventId"):
            raise RegenError(
                "regeneration manifest cannot name fixture number "
                f"{total} in the streamed universe because it has "
                "no event identifier, so the manifest step fails "
                "closed")
        try:
            included, _excluded = slip_builder.split_by_kickoff(
                [item], regen_time)
        except Exception as exc:
            raise RegenError(
                "regeneration manifest cannot read the kickoff of "
                f"fixture {item['eventId']}: "
                f"{type(exc).__name__}: {exc}, so the manifest "
                "step fails closed") from exc
        (included_ids if included else excluded_ids).append(
            item["eventId"])
        if not included:
            # Every excluded fixture is named in the manifest
            # with its kickoff in Nigerian time and the reason
            # judged on the wall clock, beside the No bet row
            # the board itself retains for it.
            kickoff = slip_builder.kickoff_dt(item)
            if kickoff.tzinfo is None:
                from zoneinfo import ZoneInfo
                kickoff = kickoff.replace(
                    tzinfo=ZoneInfo("Africa/Lagos"))
            excluded_fixtures.append({
                "eventId": item["eventId"],
                "home": item.get("home"),
                "away": item.get("away"),
                "kickoff_wat": kickoff.isoformat(),
                "reason_code": _exclusion_code(kickoff, wall),
                "regen_time_wat": regen_time.isoformat(),
                "wall_time_wat": wall.isoformat(),
            })
    manifest = {
        "regen_time_wat": regen_time.isoformat(),
        "wall_time_wat": wall.isoformat(),
        "date": regen_time.strftime("%Y-%m-%d"),
        "included_event_ids": included_ids,
        "excluded_event_ids": excluded_ids,
        "excluded_fixtures": excluded_fixtures,
        "included": len(included_ids),
        "excluded": len(excluded_ids),
        "total": total,
        "universe_source": "streamed one fixture at a time, full "
                           "events file never loaded whole",
    }
    path = os.path.join(out_dir or run_dir, "regen_manifest.json")
    _atomic_write_json(path, manifest, indent=2)
    return manifest, path


def load_journal_strict(journal_path):
    """Load the booking journal at an explicit path; corrupt aborts.

    NE14: the path is the regen journal (<regen-dir>/
    booking_<date>_regen_journal.json), never the morning run's journal.
    Returns the journal dict, or None when no journal file exists yet.
    Raises RegenError on any corruption.
    """
    path = journal_path
    if not os.path.exists(path):
        return None, path
    try:
        with open(path, encoding="utf-8") as f:
            journal = booking_journal.strict_json_load(f)
        if not isinstance(journal, dict) or not isinstance(
                journal.get("slips"), dict):
            raise ValueError("journal has wrong shape")
        return journal, path
    except Exception as e:
        raise RegenError(
            f"booking journal corrupt ({path}): {e} — aborting. The journal "
            "may already hold live codes; re-booking would mint duplicates. "
            "Fix or deliberately re-book with --force only.")


def place_regen_codes(run_dir, regen_dir, date):
    """Archive the run-root codes.json and place the regen codes where
    build_report.py reads them (NE27, 2 Dec 2026).

    build_report.py reads BASE/codes.json — BASE is the script's own
    directory, i.e. the run folder. The booker writes codes.json to the
    regen folder (--out-dir), so without this step the builder reads the
    MORNING board's codes.json and looks the regen slip names up in it:
    a shared name (e.g. "Defensible 10") leaks the morning code into the
    regen report, and regen-only names find nothing (placeholder codes).
    This function (book mode only):
      1. archives the existing run-root codes.json to
         codes_morning_<date>.json (codes_morning_<date>_2.json, ... when
         that name is taken) — never silently overwritten, never lost;
      2. copies the regen codes.json to the run root (atomic write),
         keeping the regen-folder copy untouched as the source.
    Idempotent: when the run-root codes.json already has the same content
    as the regen codes, nothing is archived or copied.
    Returns (archive_path or None, root_codes_path).
    Raises RegenError when the regen codes file is missing/unreadable.
    """
    regen_codes = os.path.join(regen_dir, "codes.json")
    if not os.path.exists(regen_codes):
        raise RegenError(f"regen codes missing: {regen_codes} — booking "
                         "did not write codes.json; refusing to place "
                         "codes for the report re-render")
    try:
        with open(regen_codes, encoding="utf-8") as f:
            regen_data = json.load(f)
    except Exception as e:
        raise RegenError(f"regen codes unreadable ({regen_codes}): {e}")
    try:
        generation_id = board_generation.resolve_generation(
            regen_data,
            board_generation.load_json_doc(
                os.path.join(regen_dir, "verdicts.json")),
            board_generation.load_json_doc(
                os.path.join(regen_dir, "slips.json")),
            board_generation.load_json_doc(
                os.path.join(run_dir, "verdicts.json")),
            board_generation.load_json_doc(
                os.path.join(run_dir, "slips.json")),
            run_dir=run_dir)
    except board_generation.GenerationConflict as e:
        raise RegenError(
            "regen codes generation identity conflict: %s" % e)
    if generation_id and isinstance(regen_data, dict):
        board_generation.stamp_document(regen_data, generation_id)
    root_codes = os.path.join(run_dir, "codes.json")
    archive = None
    if os.path.exists(root_codes):
        with open(root_codes, encoding="utf-8") as f:
            root_data = json.load(f)
        if root_data == regen_data:
            print("[regen] codes already placed at run root — nothing to do")
            return None, root_codes
        archive = os.path.join(run_dir, f"codes_morning_{date}.json")
        n = 2
        while os.path.exists(archive):
            archive = os.path.join(run_dir,
                                   f"codes_morning_{date}_{n}.json")
            n += 1
        os.replace(root_codes, archive)
        print(f"[regen] archived previous run-root codes.json -> {archive}")
    _atomic_write_json(root_codes, regen_data, indent=2)
    print(f"[regen] placed regen codes at run root: {root_codes}")
    return archive, root_codes


def verify_report_codes(run_dir, codes_path, report_path, cfg):
    """Fail-closed check that the rendered report shows every booked code
    (NE27, 2 Dec 2026).

    For every slip of the current board with a non-empty code in
    codes.json, the code must appear in that slip's own row of the
    slip-codes table, and the 'not yet booked' placeholder must not
    appear in that row. The stale 'updated before the 06:00 delivery'
    wording must appear nowhere in the report. Slips with no code (e.g.
    3 odds on 2 Dec: its only leg's market was not offered) are
    expected to show the placeholder and are not flagged.
    Only the current board's slips are checked: early-pass extras in
    codes.json ("Strongest early", "Early single N") are not report
    rows and are listed in the codes message, not the table.
    Returns (ok, problems): problems is a list of human-readable strings.
    """
    STALE_WORDING = "updated before the 06:00 delivery"
    NOT_BOOKED = "Code not yet booked"
    try:
        with open(codes_path, encoding="utf-8") as f:
            codes_raw = json.load(f)
    except Exception as e:
        return False, [f"codes file unreadable ({codes_path}): {e}"]
    codes = codes_raw.get("codes") if isinstance(codes_raw, dict) else None
    if not isinstance(codes, dict):
        return False, [f"codes file has no 'codes' map ({codes_path})"]
    if not os.path.exists(report_path):
        return False, [f"report missing: {report_path}"]
    with open(report_path, encoding="utf-8", errors="ignore") as f:
        html_text = f.read()
    problems = []
    if STALE_WORDING in html_text:
        problems.append("report still contains the stale placeholder "
                        f"wording {STALE_WORDING!r}")
    # F-333: the honesty/eligibility section must render on the regen
    # path too (11 Dec fresh board shipped without it — the regen
    # report bypassed the wiring the pipeline path had proven).
    if "Board honesty, eligibility and coverage" not in html_text:
        problems.append("report is missing the 'Board honesty, "
                        "eligibility and coverage' section")
    # Row lookup: the slip table's rows start with "<td>{n}. {display}"
    # (the display name is the text up to the next "<").
    rows = {}
    for m in re.finditer(r"<tr>(.*?)</tr>", html_text, re.S):
        body = m.group(1)
        dm = re.search(r"<td>\s*\d+\.\s*([^<]*)", body)
        if dm:
            rows[html.unescape(dm.group(1)).strip()] = body
    # F-333: iterate codes.json itself, not the config display names.
    # Band slips booked below band are honestly renamed at booking
    # ("100 odds" -> "9.59 odds"); the config-name lookup never saw
    # those codes, so the 11 Dec fresh report shipped missing three
    # renamed codes and this check still passed. Early-pass extras
    # stay exempt by name pattern.
    booked = [(d, c) for d, c in codes.items()
              if c and not str(d).startswith(("Strongest early",
                                              "Early single"))]
    if not booked:
        problems.append("codes.json books no slip of this board — refusing "
                        "to deliver a codeless report as the board")
    for display, code in booked:
        row = rows.get(display)
        if row is None:
            # Renamed slip: its row may carry the config name with the
            # achieved odds; the code itself must still be present.
            if code not in html_text:
                problems.append(f"slip {display!r} has code {code} but "
                                "no row in the report shows it")
            continue
        if code not in row:
            problems.append(f"slip {display!r} code {code} is not shown in "
                            "its report row")
        if NOT_BOOKED in row:
            problems.append(f"slip {display!r} has code {code} but its "
                            "report row still says it is not booked")
    return (not problems), problems


# Every regeneration step runs under a named time bound. The Arbiter
# producer step ran past seven minutes at high CPU with no output on
# 23 Dec 2026 because this call had no timeout at all, so a slow or
# hung step could hold the whole regeneration, and the board behind
# it, without ever naming itself. The default bound is thirty
# minutes for one step, which is generous next to the slowest step
# measured so far and still finite. An operator may set
# GOAT_REGEN_STEP_TIMEOUT_S to a positive number of seconds. A
# malformed or non-positive value fails closed by name before the
# step starts, because a silent fallback would restore the unbounded
# hang this bound exists to remove.
STEP_TIMEOUT_ENV = "GOAT_REGEN_STEP_TIMEOUT_S"
DEFAULT_STEP_TIMEOUT_S = 1800.0
STEP_KILL_GRACE_S = 5.0


def _step_timeout_s(timeout_s=None, env=None):
    source = "step timeout"
    if timeout_s is None:
        raw = (os.environ if env is None else env).get(
            STEP_TIMEOUT_ENV)
        if raw is None or str(raw).strip() == "":
            return DEFAULT_STEP_TIMEOUT_S
        timeout_s = raw
        source = STEP_TIMEOUT_ENV
    try:
        bound = float(timeout_s)
    except (TypeError, ValueError):
        raise RegenError(
            f"{source}={timeout_s!r} is not a number of seconds, "
            "so no regeneration step can run under a named bound; "
            "refusing to run unbounded")
    if not 0 < bound < float("inf"):
        raise RegenError(
            f"{source}={timeout_s!r} is not a positive finite "
            "number of seconds, so no regeneration step can run "
            "under a "
            "named bound; refusing to run unbounded")
    return bound


def _stop_process_group(proc):
    """Stop a timed out step and every worker it started.

    Killing only the direct child would leave a grandchild burning
    CPU against the next step, which is the orphan failure the
    acceptance runner already guards against. The step runs in its
    own session, so its process group holds the whole tree.
    Returns the captured output collected while stopping it.
    """
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        proc.terminate()
    try:
        return proc.communicate(timeout=STEP_KILL_GRACE_S)
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        proc.kill()
    return proc.communicate()


def run_step(name, cmd, run_dir, env_extra=None, timeout_s=None):
    env = dict(os.environ)
    for key, value in (env_extra or {}).items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = str(value)
    # Lane 747 defence in depth: even a caller that bypasses
    # pipeline_env, or an env_extra that tries to set it, cannot
    # pass the judge dark-slot flag to any regeneration step.
    env.pop("GOAT_JUDGE_DARK_SLOT", None)
    bound = _step_timeout_s(timeout_s, env)
    print(f"[regen] step {name}: {' '.join(cmd)} "
          f"(timeout {bound:g} seconds)")
    try:
        proc = subprocess.Popen(
            cmd, cwd=run_dir, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True,
            start_new_session=True)
    except OSError as exc:
        raise RegenError(
            f"step {name} could not start ({type(exc).__name__}: "
            f"{exc}); command: {' '.join(cmd)}; refusing to "
            "continue the regeneration without it") from exc
    try:
        stdout, stderr = proc.communicate(timeout=bound)
    except KeyboardInterrupt:
        _stop_process_group(proc)
        raise
    except subprocess.TimeoutExpired:
        stdout, stderr = _stop_process_group(proc)
        if stdout:
            print(stdout, end="")
        if stderr:
            print(stderr, end="", file=sys.stderr)
        tail = ((stdout or "") + (stderr or ""))[-2000:]
        raise RegenError(
            f"step {name} timed out after {bound:g} seconds and "
            "its process group was stopped; command: "
            f"{' '.join(cmd)}; refusing to continue the "
            "regeneration on a hung step. Last output: "
            f"{tail!r}")
    out = subprocess.CompletedProcess(cmd, proc.returncode,
                                      stdout, stderr)
    if out.stdout:
        print(out.stdout, end="")
    if out.stderr:
        print(out.stderr, end="", file=sys.stderr)
    if out.returncode != 0:
        raise RegenError(f"step {name} failed (exit {out.returncode})")
    return out


PASS_WORDS = ("PASS", "PASSED", "OK")


def verifier_completed(run_dir, report_name, min_mtime=None):
    """Fail-closed verifier check: a FRESH report file that says PASS.

    Freshness is enforced by mtime: the report must have been written
    during the verify step that just ran (min_mtime is the step's start
    time). A stale report from an earlier run — even a PASS — never
    counts: the 2 Dec board's own verify_board_report.json says
    METHOD_DISAGREEMENT, so a content-only check would be meaningless
    without freshness. A missing file, an unreadable file, a stale file,
    or any verdict other than an explicit pass refuses the run.
    """
    path = os.path.join(run_dir, report_name)
    if not os.path.exists(path):
        return False, f"verifier report missing: {path}"
    if min_mtime is not None:
        mtime = os.path.getmtime(path)
        if mtime <= min_mtime:
            return False, (f"verifier report {path} is stale (mtime "
                           f"{mtime} <= step start {min_mtime}) — the "
                           "verifier did not write a fresh report")
    try:
        with open(path, encoding="utf-8") as f:
            report = json.load(f)
    except Exception as e:
        return False, f"verifier report unreadable ({path}): {e}"
    if report.get("pass") is True or report.get("exit_code") == 0:
        return True, f"verifier PASS ({path})"
    verdict = (report.get("verdict") or report.get("result") or
               report.get("status") or "")
    if isinstance(verdict, str) and verdict.upper() in PASS_WORDS:
        return True, f"verifier PASS ({path})"
    return False, (f"verifier report {path} does not say PASS "
                   f"(verdict={verdict!r})")


def write_pool_lists(run_dir, cfg, regen_time):
    """Write the four 20,000-odds pool lists into the regen verdicts file.

    The report dashboard's Strongest 5 table reads the board key
    (config global.dashboard.strongest_table_board_key) from the
    verdicts data. Best-effort: when the verdicts carry no
    goal_verifier blocks yet (the verifier has not produced its final
    verdicts), nothing is written and the report's NE14 fail-safe
    applies. Returns the pool lists, or None when skipped.
    """
    verdicts_path = os.path.join(run_dir, "verdicts.json")
    with open(verdicts_path, encoding="utf-8") as f:
        data = json.load(f)
    verdicts = data.get("verdicts") or []
    if not any(isinstance(v.get("goal_verifier"), dict) for v in verdicts):
        print("[regen] pool lists skipped: verdicts carry no "
              "goal_verifier blocks yet")
        return None
    # F-311: scoped verifier flags — model-disagreement labels do
    # not exclude a leg from the pools; hard-integrity flags do.
    if slip_eligibility is not None:
        eligible, _ = slip_eligibility.eligible_legs_v2(
            verdicts, cfg, regen_time=regen_time)
    else:
        eligible, _ = slip_builder.eligible_legs(
            verdicts, cfg, regen_time=regen_time)
    pools = slip_builder.pool_lists(eligible, cfg)
    data.update(pools)
    _atomic_write_json(verdicts_path, data, indent=2)
    print("[regen] pool lists written into verdicts: " +
          ", ".join(f"{k}={len(v)}" for k, v in pools.items()))
    return pools


def build_slips_file(run_dir, env_extra=None, board_type="main"):
    """Rebuild slips.json from the new builder, on the regen verdicts (M4).

    The regen must not verify against the morning's 22-category
    slips.json: the verifier reads slips.json, and the morning file
    holds the retired structure (and fixtures that have since kicked
    off). So after the post-merge gate and BEFORE verify, slips.json is
    rebuilt from the new builder on the regen verdicts — one slips.json,
    built once, used by verify, report, book, and checklist alike.
    It runs build_report.py --slips-only with cwd=run_dir (the same
    code path the daily cron uses), which writes slips.json next to
    verdicts.json. NOTE the ordering consequence: at this point the
    verdicts carry no goal_verifier blocks yet, so the builder's
    eligibility fails closed (no_goal_verifier -> ineligible) and this
    slips.json is structurally correct but EMPTY. That is still the
    fix — verify tolerates empty slips (only empty verdicts WITHHOLD)
    and no longer consumes stale morning slips. The report step then
    rebuilds slips.json from the PROMOTED board (with blocks), and that
    is the file book and checklist consume. book_slips_api.py reads
    slips.json directly — it never rebuilds slips from verdicts — so
    the booker books exactly the verified board this rebuild produces.
    """
    # Board type is declared before building and frozen in the
    # board record. A remaining-fixtures regeneration passes
    # --board-type remaining-fixtures here; it is never inferred
    # after empty slips are known (Peter, 23 Dec 2026).
    run_step("slips (rebuild slips.json from the new builder)",
             [sys.executable, "build_report.py", "--slips-only",
              "--board-type", board_type],
             run_dir, env_extra)


def apply_preverify_odds_refresh(run_dir, env_extra=None,
                                 board_type="main", date=None):
    """Refresh selection odds before the engine self-check.

    Lane 195, 25 December 2026: two regeneration attempts
    withheld systemically at the self-check because the
    verdict selections still carried preliminary odds from
    the previous evening with no snapshot identity, while
    the comparator was the fresher events_fresh snapshot
    the previous generation Arbiter final refresh had
    written. Price integrity failed on most selections at
    once. The driver had an Arbiter final refresh after
    promotion but no refresh before verify, so stale prices
    met a fresher comparator by construction.

    This step runs the existing lawful refresh in ordinary
    non-Arbiter mode after analysis, the post-merge gate
    retention, story and consensus, and before verify. It
    reprices the exact market, specifier and outcome, pivots
    a gone market to a story aligned replacement, converts
    kicked off and inside buffer selections to named No bet
    rows, regates the repriced board, and writes the fresh
    snapshot atomically before the verdicts, so the snapshot
    the self-check reads is the exact payload the selections
    were priced from. Priced artefacts from the earlier slip
    rebuild are renamed aside by the refresh; slips are then
    rebuilt here, and the report and checklist steps rebuild
    theirs later, so verify, report, checklist and booking
    read one coherent snapshot. A refresh that cannot price
    every selection exits non-zero and run_step aborts the
    regeneration before verify. Nothing reaches the
    self-check half refreshed.

    The thirty minute buffer matches the bookable buffer the
    post-merge gate already applied. No pinned clock is
    passed: the refresh clock option exists for tests and
    replays, and pinning it here would stamp retrieval times
    the refresh did not observe. The stated regeneration
    time already travels in env_extra, where the refresh
    reads it as the exclusion cutoff beside the wall clock,
    which keeps the kicked off label truthful.
    """
    refresh_date = date or str(
        (env_extra or {}).get("GOAT_REGEN_TIME_WAT") or "")[:10]
    if not refresh_date:
        refresh_date = os.path.basename(
            os.path.abspath(run_dir))
    _refresh = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "refresh_selection_odds.py")
    if not os.path.isfile(_refresh):
        _refresh = os.path.join(
            LIVE_FILES, "refresh_selection_odds.py")
    run_step("odds refresh (pre-verify selections)",
             [sys.executable, _refresh,
              "--run-dir", run_dir,
              "--date", refresh_date,
              "--invalidate-priced-board",
              "--buffer-minutes", "30"],
             run_dir, env_extra)
    build_slips_file(run_dir, env_extra, board_type)


def apply_bound_audit_refresh(run_dir, env_extra=None):
    """Restamp bound audits after odds refresh, before slips.

    Commit 5 finality order: Arbiter promotion, exact odds
    refresh, bound audit refresh, final slip rebuild. Odds
    refresh alone never clears stale audit. This step binds
    each signed final audit to exact event, market, specifier,
    outcome and current odds, records stale faults by name,
    and prints any recorded ruling exception scope and expiry
    from the verdicts envelope. No ruling is invented here.
    A stale fault still standing after this step may be cured
    by the evidence re-audit inside the slip build; any exact
    final still uncovered after that withholds at the verifier
    hard gate. Nothing is forced into a category band.
    """
    import arbiter_producer
    path = os.path.join(run_dir, "verdicts.json")
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    if isinstance(doc, dict):
        rows = doc.get("verdicts") or []
        ruling = doc.get("audit_ruling_exception")
    else:
        rows = doc if isinstance(doc, list) else []
        ruling = None
    now = None
    stated = str((env_extra or {}).get(
        "GOAT_REGEN_TIME_WAT") or "").strip()
    if stated:
        try:
            now = datetime.fromisoformat(
                stated.replace("Z", "+00:00"))
        except ValueError:
            now = None
    refreshed, report = arbiter_producer.refresh_bound_audits(
        rows, now=now, ruling=ruling)
    if isinstance(doc, dict):
        doc["verdicts"] = refreshed
        doc["bound_audit_refresh"] = report
        out = doc
    else:
        out = refreshed
    _atomic_write_json(path, out, indent=2)
    print("[regen] bound audit refresh: %d bound, %d stale, "
          "%d ruled%s" % (
              len(report["bound"]), len(report["stale"]),
              len(report["ruled"]),
              ("; " + report["plain"]) if report["plain"]
              else ""))
    return report




def _judge_cli_args_from_env(environ=None):
    """Forward judge route configuration, never a credential value."""
    environ = os.environ if environ is None else environ
    args = []
    pairs = (
        ("GOAT_JUDGE_ROUTE", "--judge-route"),
        ("GOAT_JUDGE_GEMINI_CONNECTOR", "--judge-gemini-connector"),
        ("GOAT_JUDGE_GEMINI_FALLBACK_CONNECTOR",
         "--judge-gemini-fallback-connector"),
        ("GOAT_JUDGE_GEMINI_MODEL", "--judge-gemini-model"),
        ("GOAT_JUDGE_GEMINI_THINKING_LEVEL",
         "--judge-gemini-thinking-level"),
        ("GOAT_JUDGE_CLAUDE_CONNECTOR",
         "--judge-claude-connector"),
        ("GOAT_JUDGE_CLAUDE_MODEL", "--judge-claude-model"),
        ("GOAT_JUDGE_GATEWAY_CONNECTOR",
         "--judge-gateway-connector"),
        ("GOAT_JUDGE_GATEWAY_MODEL", "--judge-gateway-model"),
        ("GOAT_JUDGE_TIMEOUT_S", "--judge-timeout-seconds"),
    )
    for env_name, flag in pairs:
        value = str(environ.get(env_name) or "").strip()
        if value:
            args.append("%s=%s" % (flag, value))
    return args

def apply_post_verify_gate(run_dir, env_extra=None,
                           board_type="main", date=None):
    """Board-gate the promoted board before report/book (F-322).

    The merge-time gate runs in the analyse step; the self-check's
    swaps then promote picks that gate had cut (11 Dec 2026 fresh
    board: booked, validator R27 27 FAIL, gate re-applied by hand).
    engine_selfcheck --promote now gates on promotion, and this
    step gates again in the driver so a --verifier-cmd override
    that promoted without the self-check cannot bypass it. The
    gate is idempotent on an already-gated board. Fail-closed:
    any gate failure aborts the regen before slips/report/book;
    slips.json is then rebuilt from the gated board so the booker
    books exactly what was gated."""
    _gate = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "board_gate.py")
    if not os.path.isfile(_gate):
        _gate = os.path.join(LIVE_FILES, "board_gate.py")
    gate_cmd = [sys.executable, _gate,
                os.path.join(run_dir, "verdicts.json"),
                "--run-dir", run_dir,
                "--out", os.path.join(run_dir, "verdicts.json")]
    run_step("board gate (post-self-check swaps)", gate_cmd, run_dir,
             env_extra)
    # Arbiter promotion (23 Dec 2026): the release gate withholds
    # a canonical board that was never promoted, and this driver
    # had no producer step, so a clean regeneration could never
    # deliver. The producer runs after the self-check swaps are
    # board-gated, so the verified GOAT board is its input, and
    # before the final slip rebuild, report and booking, so every
    # consumer reads Arbiter finals. The stated regeneration time
    # travels in env_extra as GOAT_REGEN_TIME_WAT. A producer
    # failure or an unpromoted envelope aborts the regeneration;
    # there is no pre-Arbiter fallback board.
    _producer = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "arbiter_producer.py")
    if not os.path.isfile(_producer):
        _producer = os.path.join(LIVE_FILES, "arbiter_producer.py")
    # G2 preflight: the producer's odds_refresh_preflight stops a
    # stale board by name before any judge spend or signing; the exact
    # Arbiter final refresh below reprices signed finals, then slips
    # rebuild and the gates run. One home, checked at driver start.
    run_step("arbiter (promote finals)",
             [sys.executable, _producer, "--run-dir", run_dir,
              "--board-type", board_type]
             + _judge_cli_args_from_env(
                 {**os.environ, **(env_extra or {})}),
             run_dir, env_extra)
    with open(os.path.join(run_dir, "verdicts.json"),
              encoding="utf-8") as fh:
        _promoted = json.load(fh)
    if not (isinstance(_promoted, dict)
            and _promoted.get("arbiter_promoted")):
        raise RegenError(
            "Arbiter producer step finished without promoting the "
            "canonical verdicts, so slips, report and booking "
            "would read the pre-Arbiter board; refusing to "
            "regenerate")
    # Exact odds refresh of the signed finals, after promotion
    # and before the final slip rebuild. Lane 183 promoted
    # fifty-four finals on 25 December 2026 at odds retrieved
    # thirteen hours earlier. Every non-Lottery slip then
    # emptied as stale and all twenty-nine Lottery legs failed
    # freshness. Arbiter final mode reprices the exact fixture,
    # market, specifier and outcome only. It never rescues,
    # regates, swaps, watchlists or erases a signed final for
    # odds drift. A gone exact market or a kickoff inside the
    # thirty minute buffer becomes the named exception for
    # that leg only. Priced artefacts from before promotion are
    # renamed aside by the refresh, then slips rebuild from the
    # refreshed snapshot and the report step rebuilds the
    # report. That order keeps one snapshot across verdict
    # stamps, events_fresh, slips, report and booking.
    refresh_date = date or str(
        (env_extra or {}).get("GOAT_REGEN_TIME_WAT") or "")[:10]
    if not refresh_date:
        refresh_date = os.path.basename(
            os.path.abspath(run_dir))
    _refresh = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "refresh_selection_odds.py")
    if not os.path.isfile(_refresh):
        _refresh = os.path.join(
            LIVE_FILES, "refresh_selection_odds.py")
    run_step("odds refresh (Arbiter finals)",
             [sys.executable, _refresh,
              "--run-dir", run_dir,
              "--date", refresh_date,
              "--arbiter-final",
              "--no-regate",
              "--invalidate-priced-board",
              "--buffer-minutes", "30"],
             run_dir, env_extra)
    # Bound audit refresh after exact odds refresh and before
    # final slip rebuild, so category search reads audit truth
    # at current odds. Baish-like stale audit records its
    # fault here and is never forced into the Lottery band.
    apply_bound_audit_refresh(run_dir, env_extra)
    build_slips_file(run_dir, env_extra, board_type)


def default_verifier_cmd(run_dir, verdicts, slips, date):
    """Engine self-check driver (PIPELINE_WIRING.md §1c, Phase 5):
    engine_selfcheck.py with --consensus and --story-verdicts,
    writing engine_selfcheck_result_<date>.json into the run folder
    (--out-dir), and --promote (B1): after a PASSING run only, the
    swapped board is copied over verdicts.json / slips.json (backed
    up first), so the report and book steps see the swaps and the
    self-check blocks. A --verifier-cmd override must include
    --promote itself if the caller wants promotion."""
    # Snapshot coherence: a revised run's self-check reads the
    # exact fresh payload snapshot the refresh priced from, never
    # the stale morning events.json comparator. Lane 195: the
    # pre-verify refresh rewrites that snapshot before verify,
    # and this guard proves the pairing instead of trusting
    # file presence. A fresh snapshot whose identity does not
    # match the selections would judge one generation prices
    # against another generation payload, which withheld the
    # 25 December 2026 board systemically. That pairing is
    # refused by name here, before verify, rather than falling
    # back to the stale morning comparator and hiding the
    # price movement the self-check exists to catch. With no
    # fresh snapshot at all, the morning events file remains
    # the comparator, as before.
    fresh = os.path.join(run_dir, "events_fresh_%s.json" % date)
    events = os.path.join(run_dir, "events.json")
    if os.path.isfile(fresh):
        try:
            with open(verdicts, encoding="utf-8") as fh:
                verdict_doc = json.load(fh)
            with open(fresh, encoding="utf-8") as fh:
                fresh_doc = json.load(fh)
        except (OSError, ValueError) as exc:
            raise RegenError(
                "refusing to verify against %s because the "
                "verdicts or the fresh snapshot could not be "
                "read to prove they belong to one snapshot: %s"
                % (os.path.basename(fresh), exc))
        rows = (verdict_doc.get("verdicts")
                if isinstance(verdict_doc, dict) else verdict_doc)
        selections = [row for row in rows or []
                      if isinstance(row, dict)
                      and row.get("verdict") == "SELECTION"]
        if selections:
            selection_ids = {row.get("odds_snapshot_id")
                             for row in selections}
            fresh_rows = (fresh_doc.get("events")
                          if isinstance(fresh_doc, dict)
                          else fresh_doc)
            fresh_ids = set()
            for row in fresh_rows or []:
                if not isinstance(row, dict):
                    continue
                if row.get("snapshot_id"):
                    fresh_ids.add(row["snapshot_id"])
                odds = row.get("odds")
                if isinstance(odds, dict) \
                        and odds.get("snapshot_id"):
                    fresh_ids.add(odds["snapshot_id"])
            if len(selection_ids) != 1 \
                    or None in selection_ids \
                    or not selection_ids <= fresh_ids:
                raise RegenError(
                    "refusing to verify against %s because its "
                    "snapshot identity does not match the "
                    "selections: the selections carry snapshot "
                    "identities %s and the fresh snapshot "
                    "carries %s, so one generation prices would "
                    "be judged against another generation "
                    "payload; run the pre-verify odds refresh "
                    "so both come from one snapshot"
                    % (os.path.basename(fresh),
                       sorted(str(item)
                              for item in selection_ids),
                       sorted(str(item)
                              for item in fresh_ids)[:5]))
        events = fresh
    return [sys.executable, os.path.join(LIVE_FILES, "engine_selfcheck.py"),
            "--date", date, "--run-dir", run_dir,
            "--verdicts", verdicts, "--slips", slips,
            "--events", events,
            "--enrichment", os.path.join(run_dir, "enrichment_v2.json"),
            "--story-verdicts",
            os.path.join(run_dir, "story_verdicts.json"),
            "--consensus",
            os.path.join(run_dir, "consensus_%s.json" % date),
            "--out-dir", run_dir, "--promote"]


def main(argv=None):
    try:
        return _main(argv)
    except RegenError as e:
        print(f"[regen] ABORTED: {e}", file=sys.stderr)
        raise SystemExit(2)


def _main(argv=None):
    _home_faults = sequencing_home_faults()
    if _home_faults:
        raise RegenError(
            "driver sequencing home fault: %s" % ", ".join(_home_faults))
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", default=DEFAULT_RUN)
    ap.add_argument("--config", default=None,
                    help="slips config path (default: slips_config.json next "
                    "to this script, else the live-files location)")
    ap.add_argument("--regen-time", default=None,
                    help="WAT ISO time; fixtures kicked off or inside "
                    "the thirty minute bookable buffer after it are "
                    "excluded (default: now)")
    # NE14: the regen folder holds the regen manifest, the regen booking
    # journal and the regen booking/codes outputs — never the morning
    # run's journal or files.
    ap.add_argument("--regen-dir", default=None,
                    help="regen folder (default: <run-dir>/regen_v2)")
    ap.add_argument("--board-type", default="main",
                    choices=("main", "remaining-fixtures", "early"),
                    help="board type declared before building and "
                    "frozen in the board record; a remaining "
                    "fixtures regeneration must declare "
                    "remaining-fixtures, never inferred after "
                    "empty slips are known")
    ap.add_argument("--book", action="store_true",
                    help="actually book (default is dry-run: no codes minted)")
    ap.add_argument("--force", action="store_true",
                    help="re-book slips that already have a journaled code")
    ap.add_argument("--skip-suite-check", action="store_true",
                    help="skip the early repository checkout "
                         "check; booking mode still runs and "
                         "records a fresh suite on the "
                         "regenerated generation before booking")
    ap.add_argument("--suite-dir", default=None,
                    help="repository files directory the fresh "
                         "suite runs in before booking "
                         "(default: GOAT_SUITE_DIR, else this "
                         "script directory, else the repository "
                         "files directory under the user home "
                         "folder, each proving a repository "
                         "checkout)")
    ap.add_argument("--verifier-cmd", default=None,
                    help="verifier command template; {run_dir} {verdicts} "
                    "{slips} {date} are substituted")
    ap.add_argument("--verifier-report", default=None,
                    help="verifier report file expected in the run folder "
                    "(default: engine_selfcheck_result_<date>.json, the "
                    "engine self-check's result file)")
    args = ap.parse_args(argv)

    run_dir = args.run_dir
    regen_time = parse_regen_time(args.regen_time)
    date = regen_time.strftime("%Y-%m-%d")
    # NE15 (Phase 5): the engine self-check writes
    # engine_selfcheck_result_<date>.json; that is the report the
    # fail-closed check reads. --verifier-report overrides it (e.g. a
    # caller still reading the compat verifier_result_<date>.json copy).
    verifier_report = (args.verifier_report
                       or f"engine_selfcheck_result_{date}.json")
    regen_dir = args.regen_dir or os.path.join(run_dir, "regen_v2")
    os.makedirs(regen_dir, exist_ok=True)
    regen_journal = os.path.join(
        regen_dir, f"booking_{date}_regen_journal.json")

    cfg_path = args.config
    if cfg_path is None:
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "slips_config.json")
        live = os.path.join(LIVE_FILES, "slips_config.json")
        cfg_path = here if os.path.exists(here) else live
    cfg = slip_builder.load_config(cfg_path)
    print(f"[regen] slips config: {cfg_path} "
          f"({len(cfg['categories'])} categories)")
    print(f"[regen] regen time (WAT): {regen_time.isoformat()}")
    print(f"[regen] mode: {'BOOKING' if args.book else 'DRY-RUN (no booking)'}")

    # ---- pre-flight ------------------------------------------------------
    # The suite proof that governs booking is the fresh suite
    # recorded on the regenerated generation in the
    # suite-record step, immediately before booking. Running
    # the heavy suite here as well, in the stale live tree,
    # proved the wrong tree on the wrong generation. The
    # early check therefore only proves a repository checkout
    # exists for that later fresh run, so a booking
    # regeneration fails by name before the pipeline starts
    # instead of after the board is built. Skipping this
    # early check never skips the fresh suite record itself.
    if args.book and not args.skip_suite_check:
        if resolve_suite_dir(args.suite_dir) is None:
            raise RegenError(
                "no repository checkout can be proven for "
                "the fresh suite run before booking; pass "
                "--suite-dir with the repository files "
                "directory or set GOAT_SUITE_DIR, because a "
                "suite recorded from the stale live tree or "
                "a run folder copy can never govern "
                "regeneration booking")
        print("[regen] pre-flight: repository checkout "
              "proven; the fresh suite runs and records on "
              "the regenerated generation before booking")
    journal, journal_path = load_journal_strict(regen_journal)
    print(f"[regen] pre-flight: regen journal {journal_path} "
          f"({'present, ' + str(len(journal['slips'])) + ' slips' if journal else 'absent (fresh run)'})")
    if journal and not args.force:
        print("[regen] pre-flight: journaled slips will be skipped "
              "(use --force to re-book)")

    # ---- kickoff filter --------------------------------------------------
    manifest, manifest_path = build_manifest(run_dir, regen_time,
                                             out_dir=regen_dir)
    print(f"[regen] kickoff filter: {manifest['included']} included / "
          f"{manifest['excluded']} excluded (of {manifest['total']}) — "
          f"manifest {manifest_path}")
    if manifest["included"] == 0:
        raise RegenError("kickoff filter left zero fixtures — nothing to "
                         "regenerate; refusing to build an empty board")

    env_extra = pipeline_env(run_dir, manifest_path, regen_time)

    # ---- pipeline ---------------------------------------------------------
    verdicts_path = os.path.join(run_dir, "verdicts.json")
    slips_path = os.path.join(run_dir, "slips.json")
    for name, cmd in STEPS:
        if name == "story":
            # PIPELINE_WIRING.md §1a: the story engine in live mode is the
            # second engine; it writes story_picks_<date>.json and
            # story_verdicts.json into the run folder. A story failure
            # aborts the regen — a board without its second engine is not
            # regenerated silently (the verifier itself tolerates a
            # missing story_verdicts.json, but the driver does not).
            # B10 (regen, 2 Dec 2026): the pipeline never produces a
            # standalone last5.json (last-5 lives inside the gismo packet
            # / enrichment_v2.json), and the one-engine CLI crashes on a
            # missing --last5 file. Pass --last5 only when the file
            # exists; otherwise omit it (the story engine falls back to
            # football-data / FotMob / gismo-form sources, as the morning
            # shadow run and the NE2 live run did).
            # P0 (20 Dec 2026): the story stage was killed by the
            # kernel (rc 137) loading the full events.json. Slim it
            # to the keys the story code reads, fail by name if the
            # slim file is still over 400 MB, then run the stage on
            # the slim file. No fallback to events.json and no
            # sharding until that gate trips.
            # Lane 207: join validated backfill into events
            # before the slim projection, so acquired Google
            # data is inside the analysis the story stage reads.
            join_backfill_into_events(run_dir)
            run_step("slim (events_story.json)",
                     [sys.executable,
                      os.path.join(LIVE_FILES, "slim_events.py"),
                      "events.json", "events_story.json"],
                     run_dir, env_extra)
            run_step("preflight-story (400 MB gate)",
                     [sys.executable,
                      os.path.join(LIVE_FILES, "pipeline_health.py"),
                      "preflight-story", "--run-dir", run_dir,
                      "--events-story", "events_story.json"],
                     run_dir, env_extra)
            story_cmd = [sys.executable,
                         os.path.join(LIVE_FILES, "one_engine.py"),
                         "events_story.json",
                         "--football-data", "football_data.json"]
            if os.path.exists(os.path.join(run_dir, "last5.json")):
                story_cmd += ["--last5", "last5.json"]
            story_cmd += ["--enrichment", "enrichment_v2.json",
                          "--out", run_dir, "--date", date, "--live"]
            run_step("story (story engine --live)", story_cmd, run_dir,
                     env_extra)
            merge_missing_story_verdicts(run_dir)
            continue
        if name == "consensus":
            # PIPELINE_WIRING.md §1b: build_consensus.py is disabled-safe
            # — if it cannot build, S6 stays disabled and the fact is
            # logged; it never blocks the regen. A non-zero exit is
            # therefore caught here instead of aborting.
            consensus_cmd = [sys.executable,
                             os.path.join(LIVE_FILES, "build_consensus.py"),
                             "--run-dir", run_dir, "--date", date]
            try:
                run_step("consensus", consensus_cmd, run_dir, env_extra)
            except RegenError as e:
                print(f"[regen] consensus could not build ({e}) — S6 "
                      f"stays disabled-safe; continuing without it")
            continue
        if name == "preverify-odds-refresh":
            # Lane 195: refresh selection odds in ordinary
            # non-Arbiter mode and rebuild slips before the
            # self-check, so preliminary prices never meet a
            # fresher comparator snapshot from a previous
            # generation. See apply_preverify_odds_refresh.
            # This runs whatever verifier command follows, so
            # a verifier override cannot skip the refresh.
            apply_preverify_odds_refresh(
                run_dir, env_extra, args.board_type, date=date)
            continue
        if name == "verify":
            if args.verifier_cmd:
                vcmd = [t.format(run_dir=run_dir, verdicts=verdicts_path,
                                 slips=slips_path, date=date)
                        for t in args.verifier_cmd.split()]
            else:
                vcmd = default_verifier_cmd(run_dir, verdicts_path,
                                            slips_path, date)
            _step_start = time.time()
            run_step("verify (engine self-check)", vcmd, run_dir, env_extra)
            ok, msg = verifier_completed(run_dir, verifier_report,
                                         min_mtime=_step_start)
            if not ok:
                raise RegenError(f"Engine self-check did not complete: {msg} — "
                                 "refusing to build the report or book")
            print(f"[regen] {msg}")
            # B1: the verify command promotes the swapped board (the
            # --promote flag in default_verifier_cmd), so verdicts.json
            # / slips.json now carry the swaps and the goal_verifier
            # blocks. F-322: gate the promoted board and rebuild
            # slips before report/book — swaps must never reintroduce
            # a pick the merge-time gate cut. Fail-closed.
            apply_post_verify_gate(
                run_dir, env_extra, args.board_type, date=date)
            # NE14: pool lists for the report dashboard
            # (best-effort — skipped when the verdicts carry no
            # goal_verifier blocks), from the gated board.
            write_pool_lists(run_dir, cfg, regen_time)
            continue
        if name == "prebooking-checklist":
            # Named pre-booking checklist pass (lane 112): final
            # gate semantics before booking, only the six
            # booking, post-booking and delivery items pending.
            # It writes checklist.json on the current generation
            # with raw and content fingerprints, which release
            # gate composition judges at booking. The final
            # checklist after book still judges booking items.
            prebooking_cmd = [sys.executable,
                              os.path.join(LIVE_FILES,
                                           "run_checklist.py"),
                              run_dir,
                              "--verdicts", "verdicts.json",
                              "--slips", "slips.json",
                              "--booking",
                              os.path.join(regen_dir,
                                           f"booking_{date}.json"),
                              "--codes",
                              os.path.join(regen_dir, "codes.json"),
                              "--verifier", verifier_report,
                              "--pre-booking"]
            run_step("checklist (pre-booking gate)",
                     prebooking_cmd, run_dir, env_extra)
            continue
        if name == "suite-record":
            # Regeneration mints a new board generation, so
            # the old suite record belongs to another board
            # and must never be rebound onto this one. In
            # booking mode a fresh suite runs in the
            # repository checkout and records on the
            # regenerated generation and final board
            # fingerprint, immediately before booking, even
            # when the early checkout check was skipped. A
            # dry-run mints no codes and runs no heavy suite.
            if not args.book:
                print("[regen] suite-record skipped in dry-run; "
                      "no codes minted and no heavy suite run")
                continue
            _record = record_fresh_suite(
                run_dir, suite_dir=args.suite_dir)
            print("[regen] fresh suite recorded on final "
                  "board generation %s, suite log completed "
                  "%s"
                  % (_record.get("generation_id"),
                     _record.get("log_completed_at_utc")))
            continue
        if name == "checklist":
            # FINAL gate, after book (PIPELINE_WIRING.md §1g): the
            # checklist reads the Goal Verifier result and the regen
            # booking/codes outputs. --final only in --book mode: in
            # dry-run there is no booking file yet, so the book items
            # are PENDING by design and --final would abort the preview.
            # A checklist failure (run_step raises on non-zero exit)
            # aborts the regen as undelivered.
            checklist_cmd = [sys.executable,
                             os.path.join(LIVE_FILES, "run_checklist.py"),
                             run_dir,
                             "--verdicts", "verdicts.json",
                             "--slips", "slips.json",
                             "--booking",
                             os.path.join(regen_dir,
                                          f"booking_{date}.json"),
                             "--codes",
                             os.path.join(regen_dir, "codes.json"),
                             "--verifier", verifier_report]
            if args.book:
                checklist_cmd.append("--final")
            run_step("checklist (final gate)", checklist_cmd, run_dir,
                     env_extra)
            continue
        if name == "book":
            # D-77: the booker is book_slips_api.py, never the legacy
            # book_main_slips.py (9 Dec 2026 wrong-program run). No
            # --regen-time: the API booker reads slips.json directly,
            # and slips.json here is already the post-gate board (the
            # driver dropped pre-regen-time verdicts before the report
            # step rebuilt it); the booker's live kickoff check at bind
            # is the remaining guard.
            _here = os.path.dirname(os.path.abspath(__file__))
            _booker = os.path.join(_here, "book_slips_api.py")
            if not os.path.isfile(_booker):
                # Run-folder layout: driver staged under run-folder/,
                # booker lives in the parent files dir.
                _booker = os.path.join(os.path.dirname(_here),
                                       "book_slips_api.py")
            book_cmd = [sys.executable, _booker,
                        "--config", cfg_path, "--run-dir", run_dir,
                        "--journal", regen_journal,
                        "--out-dir", regen_dir]
            book_cmd.append("--book" if args.book else "--dry-run")
            if args.force:
                book_cmd.append("--force")
            run_step("book", book_cmd, run_dir, env_extra)
            if args.book:
                # NE27 (2 Dec 2026): the booker writes codes.json to the
                # regen folder, but build_report.py reads BASE/codes.json
                # (the run root). Place the regen codes at the run root
                # (archiving the morning board's codes first), re-render
                # the report with the codes, and verify the rendered table
                # shows every booked code — a missing code aborts the
                # regen as undelivered instead of shipping a placeholder
                # report (the 2 Dec incident: the report was built 67 s
                # before codes.json existed and never re-rendered).
                place_regen_codes(run_dir, regen_dir, date)
                run_step("report (re-render with codes)",
                         [sys.executable, "build_report.py",
                          "--board-type", args.board_type],
                         run_dir, env_extra)
                ok, problems = verify_report_codes(
                    run_dir, os.path.join(regen_dir, "codes.json"),
                    os.path.join(run_dir, "report.html"), cfg)
                if not ok:
                    raise RegenError(
                        "report-codes verification failed: " +
                        "; ".join(problems) +
                        " — refusing to deliver a report whose codes "
                        "are not shown")
                print("[regen] report-codes verification passed: every "
                      "booked code is shown in the report")
            else:
                print("[regen] dry-run: no codes minted — report re-render "
                      "skipped (placeholder codes are expected in a "
                      "dry-run preview)")
            continue
        if name == "report":
            # Runs the run folder's build_report.py (cwd=run_dir). Landing
            # precondition: that copy must be the merged NE15 one (the
            # coordinator's landing step copies the staged build_report.py
            # + slips_config.json into the run folder / live files first);
            # the merged copy resolves slips_config.json next to itself.
            run_step("report", [sys.executable, "build_report.py",
                                "--board-type", args.board_type],
                     run_dir, env_extra)
            continue
        run_step(name, cmd, run_dir, env_extra)
        if name == "analyse":
            # Post-merge gate: a verdict kicked off or inside
            # the thirty minute bookable buffer after the
            # stated regeneration time stays on the board as a
            # named No bet row. Deleting it left listed
            # fixtures unaccounted in the checklist count and
            # the all-fixtures report on 25 Dec 2026. The row
            # can never reach a slip or a booking, and board
            # lists still drop its event identifier below.
            data = json.load(open(verdicts_path, encoding="utf-8"))
            kept, dropped = retain_excluded_as_no_bet(
                data["verdicts"], regen_time)
            if dropped:
                print(f"[regen] post-merge gate: retaining "
                      f"{len(dropped)} excluded verdict(s) as "
                      f"named No bet rows, kicked off or inside "
                      f"the thirty minute bookable buffer: "
                      f"{[v['eventId'] for v in dropped]}")
                data["verdicts"] = kept
                # Board lists in the merge output reference eventIds; drop
                # any that point at excluded fixtures.
                dropped_ids = {v["eventId"] for v in dropped}
                # Board-list keys come from the config, not a hardcoded
                # list: every board_list category names its board_key.
                board_keys = [c.get("board_key") for c in cfg["categories"]
                            if c.get("board_key")]
                for key in board_keys:
                    if key in data:
                        data[key] = [e for e in data[key]
                                     if e not in dropped_ids]
                _atomic_write_json(verdicts_path, data, indent=2)
            # M4 (review, 2 Dec 2026): rebuild slips.json from the new
            # builder on the regen verdicts, BEFORE verify — see
            # build_slips_file. Runs whether or not the gate dropped
            # anything: the morning's slips.json is stale either way.
            build_slips_file(run_dir, env_extra, args.board_type)

    print(f"[regen] done: {manifest['included']} fixtures regenerated, "
          f"{manifest['excluded']} excluded as kicked off or inside "
          f"the thirty minute bookable buffer; "
          f"mode {'BOOKING' if args.book else 'DRY-RUN'}; regen folder "
          f"{regen_dir} (journal {regen_journal})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
