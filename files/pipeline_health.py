#!/usr/bin/env python3
"""Pipeline stage-result recording + health check (E1, 11 Dec 2026).

Why: the main pipeline job failed 8 consecutive runs while boards
still shipped by hand, so "run failed" no longer distinguished "no
board" from "board shipped after fixes", and nobody was alerted on
the failure streak itself. This module splits a run into recorded
stages and alerts on absence of output, not on run presence (the
dead-man's-switch pattern: ping only after real work completes).

Main stages, in order: acquire -> analyse -> gates -> book ->
deliver. The night-before early pass records one extra stage named
early, which the early cron has named since 11 Dec 2026. The early
stage is recordable and reported on its own. It never moves the
main stopped_at marker and it never enters the main outcome or
consecutive-failure count, because the 01:00 pipeline owns that
count. The coordinator records each stage as it finishes:

    python3 pipeline_health.py record-stage --run-dir <run folder> \
        --stage acquire --status ok
    python3 pipeline_health.py record-outcome --runs-root <daily-runs> \
        --date 2026-12-12 --success        # or --failure
    python3 pipeline_health.py preflight-story --run-dir <run folder> \
        --events-story events_story.json   # exit 2 over 400 MB

A separate health tick (cron, e.g. 06:05 WAT and hourly) evaluates:

    python3 pipeline_health.py check --runs-root <daily-runs> \
        [--date YYYY-MM-DD] [--now ISO]

Alert condition (any):
  - 2 or more consecutive recorded pipeline failures, or
  - no board by 06:00 WAT on the run date (deliver stage not ok and
    no board artifact in the run folder) -- the dead-man's switch, or
  - delivery incomplete past 06:00 WAT (F-317): the delivery ledger
    shows a partial board for the date -- an expected artifact family
    (codes / report / all-fixtures) with no SENT entry on a channel
    that sent part of the board. The 8 Dec codes message was never
    attempted and nothing alerted that day; absence is now checked,
    not just failure.

Fail-open by design: recording never raises and never blocks board
delivery; a corrupt/missing state file reads as "no history", not as
an alert. The check itself only reports: it never retries booking or
delivery (those steps are not freely retryable), never restarts
anything, and never touches verdicts, slips, codes or the ledger.

Exit codes for `check`: 0 = healthy (or fail-open warning), 2 = alert.
`record-stage` / `record-outcome` always exit 0 (fail-open).
`preflight-story` exits 2 by name when the slim story file is missing
or over the 400 MB gate; it never falls back to the full events file.
"""

import argparse
import glob
import json
import os
import sys
from datetime import datetime, timedelta, timezone

WAT = timezone(timedelta(hours=1))  # Africa/Lagos, UTC+1 year-round

STAGES = ("acquire", "analyse", "gates", "book", "deliver")
EARLY_STAGE = "early"
RECORDABLE_STAGES = (EARLY_STAGE,) + STAGES
STATUSES = ("ok", "failed", "skipped")
STAGE_RESULTS_FILENAME = "stage_results.json"
STATE_FILENAME = "pipeline_health_state.json"
BOARD_DEADLINE_HHMM = (6, 0)          # no board by 06:00 WAT alerts
CONSECUTIVE_FAILURE_ALERT = 2
# Board artifact fallback: if stage recording was not wired for a run
# but a board plainly exists, the dead-man's switch stays quiet.
BOARD_GLOBS = ("*Punter Report*.html", "report.html", "codes.json")
# The one canonical delivery-ledger path (19 Dec 2026). Every
# reader and writer names this constant; a second spelling of the
# path is how a ledger goes "absent" while history sits elsewhere.
# delivery_ledger.DEFAULT_LEDGER_PATH must equal this value (a
# test pins the pair). DEFAULT_LEDGER_PATH stays as the old name.
CANONICAL_LEDGER_PATH = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/hidden_files/"
    "delivery_ledger.json")
DEFAULT_LEDGER_PATH = CANONICAL_LEDGER_PATH
# 20 Dec 2026: the story stage OOM-killed (rc 137) loading the full
# events.json. The story selector reads events_story.json written by
# slim_events.py; this gate names an oversized slim file before the
# kernel kills the process with no message.
EVENTS_STORY_FILENAME = "events_story.json"
EVENTS_STORY_MAX_BYTES = 400_000_000


def _now_wat(now=None):
    if now is None:
        return datetime.now(WAT)
    if now.tzinfo is None:
        now = now.replace(tzinfo=WAT)
    return now.astimezone(WAT)


def _atomic_write_json(path, doc):
    tmp = path + ".tmp-%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


# ------------------------------------------------------------ stage results
def load_stage_results(run_dir):
    """Stage-result doc for a run folder, or an empty skeleton.

    Missing/corrupt reads as no stages recorded (fail-open)."""
    doc = _load_json(os.path.join(run_dir, STAGE_RESULTS_FILENAME))
    if doc is None or not isinstance(doc.get("stages"), dict):
        return {"stages": {}}
    return doc


DEFAULT_CRONS_DIR = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/crons/runonce")
WHATSAPP_GRACE = timedelta(minutes=30)
WHATSAPP_JOB_PREFIXES = {
    "board": ("goat-board-whatsapp-{date}__runonce@",
              "goat-whatsapp-board-{date}__runonce@"),
    "all_fixtures": ("goat-all-fixtures-whatsapp-{date}__runonce@",
                     "goat-whatsapp-all-fixtures-{date}__runonce@"),
    "feeling_lucky": ("goat-feeling-lucky-whatsapp-{date}__runonce@",
                      "goat-whatsapp-feeling-lucky-{date}__runonce@"),
}
MAIN_PACKAGE_NAMES = ("main_chat_board_delivery.txt",
                      "main_chat_fresh_board_delivery.txt",
                      "main_chat_second_board_delivery.txt")


def _whatsapp_schedule(crons_dir, date):
    """{family: latest parseable fire time} from runonce job files.

    A matching file with an unparseable stamp is not scheduled
    (F-362): it must never suppress an alert forever. Latest fire
    wins so a revised job supersedes the morning one. A job file is
    still not registration proof (F-354); the after-grace alert is
    the safety net."""
    try:
        names = os.listdir(crons_dir)
    except OSError:
        return {}
    schedule = {}
    for family, templates in WHATSAPP_JOB_PREFIXES.items():
        prefixes = tuple(t.format(date=date) for t in templates)
        for name in names:
            if not name.startswith(prefixes):
                continue
            stamp = name.split("__runonce@", 1)[1].removesuffix(".md")
            try:
                fire = datetime.fromisoformat(stamp)
            except ValueError:
                continue
            if fire.tzinfo is None:
                fire = fire.replace(tzinfo=WAT)
            fire = fire.astimezone(WAT)
            if fire.date().isoformat() != date:
                # A stray other-day job must never suppress today.
                continue
            if family not in schedule or fire > schedule[family]:
                schedule[family] = fire
    return schedule


def _main_package(run_dir):
    for name in MAIN_PACKAGE_NAMES:
        if os.path.exists(os.path.join(run_dir, name)):
            return name
    return None


def _telegram_codes_fingerprint(run_dir, raw_sha):
    """F-365: expected Telegram codes hash is the exact sent text
    when a send-time snapshot binds it to the current source file.

    The sender may prepend a cosmetic disclosure, so the ledger
    hash is over disclosure + raw codes, not the raw file alone.
    Trust the manifest sent sha only when every binding holds:
    manifest names telegram_codes_message.txt, its source sha
    matches the current source (raw bytes, or LF-normalised for a
    CRLF source the sender read in text mode), the snapshot on
    disk hashes to the manifest sent sha, and the snapshot body
    is exactly disclosure prefix + current source, or the source
    alone with no disclosure. A snapshot and manifest changed
    together therefore still fall back to the raw sha and alert,
    as do a regenerated source and a malformed manifest."""
    if not raw_sha:
        return raw_sha
    import hashlib
    manifest = _load_json(os.path.join(
        run_dir, "telegram_sent_manifest.json"))
    entry = (manifest or {}).get("codes_text")
    if not isinstance(entry, dict):
        return raw_sha
    if entry.get("source_file") != "telegram_codes_message.txt":
        return raw_sha
    sent_sha = entry.get("sent_sha256")
    if entry.get("sent_file") != "telegram_codes_sent.txt" \
            or not isinstance(sent_sha, str):
        return raw_sha
    disclosure = entry.get("disclosure")
    if disclosure is not None and not isinstance(disclosure, str):
        return raw_sha
    try:
        with open(os.path.join(run_dir, "telegram_codes_message.txt"),
                  "rb") as fh:
            raw = fh.read()
        with open(os.path.join(run_dir, "telegram_codes_sent.txt"),
                  "rb") as fh:
            data = fh.read()
        prefix = ((disclosure + "\n\n").encode("utf-8")
                  if disclosure else b"")
    except (OSError, UnicodeEncodeError):
        return raw_sha
    normalised = raw.replace(b"\r\n", b"\n")
    if entry.get("source_sha256") not in (
            hashlib.sha256(raw).hexdigest(),
            hashlib.sha256(normalised).hexdigest()):
        return raw_sha
    if hashlib.sha256(data).hexdigest() != sent_sha:
        return raw_sha
    if data not in (prefix + raw, prefix + normalised):
        return raw_sha
    return sent_sha

def _expected_fingerprints(run_dir, date):
    """Slice 7: current artefact hashes completeness must match.

    Keyed (channel_kind, family) because the same family is a
    different file per channel (Telegram codes text, main package,
    WhatsApp board attachment). Slice G (16 Dec 2026): every family
    is named, with None when its current file is missing, so an
    older SENT cannot pass against a missing artefact. Candidate
    files bind the first present only, the same file the sender
    or presentation recorder would pick now; accepting every
    candidate present would let a stale package satisfy a fresh
    board."""
    import hashlib
    def sha(*names):
        for name in names:
            path = os.path.join(run_dir, name)
            if os.path.isfile(path) and os.path.getsize(path):
                with open(path, "rb") as fh:
                    return hashlib.sha256(fh.read()).hexdigest()
        return None
    report = sha("report.html")
    # When the size withheld notice exists it is the delivery on
    # Telegram and WhatsApp: the WhatsApp sender auto-detects it
    # (create_whatsapp_jobs) and the full file stays dashboard
    # only. Expecting the full file hash there read a correct
    # notice send as FINGERPRINT_MISMATCH (23 Dec 2026). Main
    # chat binds the full file first, matching the presentation
    # recorder in delivery_ledger.
    fixtures_channel = sha("all_fixtures_withheld_%s.txt" % date,
                           "all_fixtures_%s.html" % date)
    fixtures_main = sha("all_fixtures_%s.html" % date,
                        "all_fixtures_withheld_%s.txt" % date)
    return {
        ("telegram", "codes"): _telegram_codes_fingerprint(
            run_dir, sha("telegram_codes_message.txt")),
        ("telegram", "report"): report,
        ("telegram", "all_fixtures"): fixtures_channel,
        ("whatsapp", "board"): report,
        ("whatsapp", "all_fixtures"): fixtures_channel,
        ("whatsapp", "feeling_lucky"): sha("feeling_lucky_message.txt"),
        ("main", "codes"): sha("main_chat_fresh_board_delivery.txt",
                               "main_chat_second_board_delivery.txt",
                               "main_chat_board_delivery.txt"),
        ("main", "report"): report,
        ("main", "all_fixtures"): fixtures_main,
        ("dashboard", "codes"): sha("codes.json"),
        ("dashboard", "report"): report,
        ("dashboard", "all_fixtures"): fixtures_main,
    }


def validate_delivery_plan(run_dir, ledger_path=None, crons_dir=None,
                           date=None, now=None):
    """F-336 deliver-stage completeness validation, run BEFORE the
    deliver stage may record ok -- not discovered at 06:05.

    At deliver time WhatsApp jobs have not fired and main-chat
    presentation has not happened, so completeness means: every
    expected family is SENT already (Telegram codes/report/
    all-fixtures-or-withheld), or covered by a scheduled self-
    recording WhatsApp job, or present as the main-chat package.
    Anything else is a named gap. Read-only; never sends."""
    date = date or os.path.basename(os.path.normpath(run_dir))
    crons_dir = crons_dir or DEFAULT_CRONS_DIR
    gaps, covered = [], {}
    # Telegram: ledger SENT families (withheld variant counts).
    sent, dashboard_sent, wa_by_label, wa_attempted = {}, {}, {}, {}
    ledger_path = ledger_path or CANONICAL_LEDGER_PATH
    try:
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "delivery_ledger.py")
        spec = importlib.util.spec_from_file_location(
            "_goat_delivery_ledger", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        report = mod.delivery_completeness(
            ledger_path, date,
            expected_channel_kinds=["dashboard", "telegram", "whatsapp"],
            expected_fingerprints=_expected_fingerprints(
                run_dir, date))
        wa_attempted = {}
        for miss in report.get("missing") or []:
            if miss.get("status") in mod.ATTEMPTED_STATUSES or \
                    str(miss.get("status") or "").startswith(
                        "FINGERPRINT_"):
                gaps.append(
                    f"{mod.channel_kind(miss.get('channel'))}/"
                    f"{miss.get('family')}: {miss.get('status')} on "
                    f"{miss.get('channel')}")
        for chan, det in (report.get("channels") or {}).items():
            if mod.channel_kind(chan) == "dashboard":
                dashboard_sent[chan] = set(det.get("sent") or [])
            elif mod.channel_kind(chan) == "telegram":
                sent[chan] = set(det.get("sent") or [])
            elif mod.channel_kind(chan) == "whatsapp":
                wa_by_label[chan] = set(det.get("sent") or [])
                for fam, statuses in (det.get("statuses")
                                      or {}).items():
                    bad = [x for x in mod.ATTEMPTED_STATUSES
                           if x in statuses]
                    if bad and fam not in wa_by_label.get(chan, set()):
                        wa_attempted[fam] = bad[0]
    except Exception as exc:  # noqa: BLE001 - named gap, not silence
        gaps.append(f"telegram: ledger unverifiable ({exc!r})")
    # One named surface per kind must carry every family. Unioning
    # split labels would pass a dashboard no reader can open whole.
    for kind, by_label in (("dashboard", dashboard_sent),
                           ("telegram", sent)):
        whole = any({"codes", "report", "all_fixtures"}.issubset(fams)
                    for fams in by_label.values())
        for family in ("codes", "report", "all_fixtures"):
            if whole:
                covered[f"{kind}/{family}"] = "SENT"
            else:
                gaps.append(f"{kind}/{family}: not SENT on one "
                            f"{kind} surface")
    # WhatsApp: scheduled self-recording jobs cover their families
    # only until fire + grace (F-354/F-362).
    schedule = _whatsapp_schedule(crons_dir, date)
    now_wat = _now_wat(now)
    wa_whole = any(
        {"board", "all_fixtures"}.issubset(fams)
        for fams in wa_by_label.values())
    for family in WHATSAPP_JOB_PREFIXES:
        fire = schedule.get(family)
        if wa_whole and family != "feeling_lucky":
            covered[f"whatsapp/{family}"] = "SENT (ledger)"
        elif family == "feeling_lucky" and any(
                "feeling_lucky" in fams
                for fams in wa_by_label.values()):
            covered[f"whatsapp/{family}"] = "SENT (ledger)"
        elif family in wa_attempted:
            gaps.append(
                f"whatsapp/{family}: attempted, status "
                f"{wa_attempted[family]}, no SENT; scheduled cover "
                f"does not apply")
        elif fire is not None and now_wat <= fire + WHATSAPP_GRACE:
            covered[f"whatsapp/{family}"] = (
                f"SCHEDULED fire {fire:%H:%M} WAT, grace until "
                f"{fire + WHATSAPP_GRACE:%H:%M} WAT (self-records)")
        elif fire is not None:
            gaps.append(
                f"whatsapp/{family}: job file exists but no ledger "
                f"SENT 30m after fire time {fire:%H:%M} WAT "
                f"(unregistered or never fired)")
        elif family == "feeling_lucky" and not os.path.exists(
                os.path.join(run_dir, "feeling_lucky_message.txt")):
            covered[f"whatsapp/{family}"] = "no feeling-lucky message"
        else:
            gaps.append(f"whatsapp/{family}: no job scheduled")
    # Main: package present is plan coverage only, never delivery
    # proof. Ledger SENT after presentation is the one truth the
    # health check judges (F-362).
    package = _main_package(run_dir)
    if package:
        covered["main/package"] = (
            f"{package} present (not yet presented/recorded)")
    else:
        gaps.append("main/package: no main_chat_*_delivery.txt")
    return {"ok": not gaps, "date": date, "covered": covered,
            "gaps": gaps}


def record_stage(run_dir, stage, status, detail="", now=None,
                 validate_delivery=False, ledger_path=None,
                 crons_dir=None, reconcile_evidence=None):
    """Record one stage outcome in <run-dir>/stage_results.json.

    Returns True on write, False on any problem. Never raises:
    recording must never block the board (fail-open)."""
    try:
        if stage not in RECORDABLE_STAGES or status not in STATUSES:
            print(f"pipeline_health: unknown stage/status "
                  f"{stage!r}/{status!r}, not recorded", file=sys.stderr)
            return False
        if not os.path.isdir(run_dir):
            print(f"pipeline_health: run dir missing {run_dir}, "
                  f"stage {stage} not recorded", file=sys.stderr)
            return False
        if validate_delivery and stage == "deliver" and status == "ok":
            plan = validate_delivery_plan(
                run_dir, ledger_path=ledger_path, crons_dir=crons_dir,
                now=now)
            if not plan["ok"]:
                status = "failed"
                detail = (detail + " " if detail else "") + \
                    "delivery plan incomplete: " + "; ".join(plan["gaps"])
                print(f"pipeline_health: deliver NOT ok -- "
                      f"{detail}", file=sys.stderr)
        doc = load_stage_results(run_dir)
        doc.setdefault("date", os.path.basename(os.path.normpath(run_dir)))
        if reconcile_evidence:
            # F-361 append-only reconciliation: the superseded record
            # is kept verbatim with the reconciled-at time + evidence
            # source; history is never rewritten or backdated.
            doc.setdefault("corrections", []).append({
                "stage": stage,
                "previous": doc["stages"].get(stage),
                "new_status": status,
                "reconciled_at_wat":
                    _now_wat(now).isoformat(timespec="seconds"),
                "evidence": reconcile_evidence,
            })
        doc["stages"][stage] = {
            "status": status,
            "detail": detail or "",
            "recorded_at_wat": _now_wat(now).isoformat(timespec="seconds"),
        }
        doc["stopped_at"] = stopped_at(doc)
        _atomic_write_json(os.path.join(run_dir, STAGE_RESULTS_FILENAME), doc)
        # Strict recorder when present (slice 2): both records written.
        try:
            _strict = globals().get("record_health_event")
            if _strict is not None:
                _strict(run_dir, code, detail or "")
        except Exception:
            pass
        return True
    except Exception as exc:  # noqa: BLE001 - fail-open is the contract
        print(f"pipeline_health: stage record failed ({exc!r}); "
              f"continuing", file=sys.stderr)
        return False


def record_health_event(run_dir, name, status, detail="",
                        record=None, now=None):
    """Record a named health event beside the pipeline stages.

    For loud data failures that are not a pipeline stage, such as
    xg_enrichment_failed on a board that still ships goals only.
    Health events never move stopped_at and never block delivery.
    Returns True on write, False on any problem. Never raises.
    """
    try:
        if not name or status not in STATUSES:
            print(f"pipeline_health: unknown health event "
                  f"{name!r}/{status!r}, not recorded",
                  file=sys.stderr)
            return False
        if not os.path.isdir(run_dir):
            print(f"pipeline_health: run dir missing {run_dir}, "
                  f"health event {name} not recorded",
                  file=sys.stderr)
            return False
        doc = load_stage_results(run_dir)
        doc.setdefault("date",
                       os.path.basename(os.path.normpath(run_dir)))
        doc.setdefault("health_events", {})[name] = {
            "status": status,
            "detail": detail or "",
            "record": record,
            "recorded_at_wat":
                _now_wat(now).isoformat(timespec="seconds"),
        }
        doc["stopped_at"] = stopped_at(doc)
        _atomic_write_json(
            os.path.join(run_dir, STAGE_RESULTS_FILENAME), doc)
        return True
    except Exception as exc:  # noqa: BLE001 - fail-open contract
        print(f"pipeline_health: health event failed ({exc!r}); "
              f"continuing", file=sys.stderr)
        return False


def record_problem(run_dir, code, detail="", now=None):
    """Append a named run-level problem (e.g. xg_enrichment_failed) to
    <run-dir>/stage_results.json under "problems". Never raises and never
    alters recorded stage outcomes (fail-open: recording must not block
    the board). Returns True on write, False on any problem."""
    try:
        if not os.path.isdir(run_dir):
            return False
        doc = load_stage_results(run_dir)
        doc.setdefault("date", os.path.basename(os.path.normpath(run_dir)))
        doc.setdefault("problems", []).append({
            "code": code,
            "detail": detail or "",
            "recorded_at_wat": _now_wat(now).isoformat(timespec="seconds"),
        })
        _atomic_write_json(os.path.join(run_dir, STAGE_RESULTS_FILENAME), doc)
        # Strict recorder when present (slice 2): both records written.
        try:
            _strict = globals().get("record_health_event")
            if _strict is not None:
                _strict(run_dir, code, detail or "")
        except Exception:
            pass
        return True
    except Exception as exc:  # noqa: BLE001 - fail-open is the contract
        print(f"pipeline_health: problem record failed ({exc!r}); "
              f"continuing", file=sys.stderr)
        return False


def preflight_story_events(run_dir=".", filename=EVENTS_STORY_FILENAME,
                           max_bytes=EVENTS_STORY_MAX_BYTES):
    """Preflight gate for the story stage's slim events file.

    Returns a pure-read dict: {"ok": bool, "path", "size_bytes",
    "limit_bytes", "code", "message"}. A missing file fails named
    events_story_missing (run slim_events.py first); a file above the
    400 MB gate fails named events_story_too_large before the kernel
    OOM-kills the stage with rc 137 and no message. Never raises."""
    path = (filename if os.path.isabs(filename)
            else os.path.join(run_dir, filename))
    result = {"ok": True, "path": path, "size_bytes": None,
              "limit_bytes": max_bytes, "code": None, "message": ""}
    try:
        size = os.path.getsize(path)
    except OSError:
        result.update(ok=False, code="events_story_missing",
                      message=("events_story_missing: %s not found; run "
                               "slim_events.py <run>/events.json %s first"
                               % (path, path)))
        return result
    result["size_bytes"] = size
    if max_bytes is not None and size > max_bytes:
        result.update(
            ok=False, code="events_story_too_large",
            message=("events_story_too_large: %s is %.1f MB (gate %.1f MB); "
                     "split into shards before the story stage"
                     % (path, size / 1e6, max_bytes / 1e6)))
    return result


def check_events_story_size(path, max_bytes=EVENTS_STORY_MAX_BYTES):
    """Compatibility wrapper for callers that pass a direct file path."""
    result = preflight_story_events(
        os.path.dirname(os.path.abspath(path)),
        os.path.basename(path), max_bytes=max_bytes)
    return {"ok": result["ok"], "name": result["code"],
            "path": result["path"], "size": result["size_bytes"],
            "limit": result["limit_bytes"], "message": result["message"]}


def _ledger_module():
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "delivery_ledger.py")
    spec = importlib.util.spec_from_file_location(
        "_goat_delivery_ledger", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def reconcile_deliver_stage(run_dir, ledger_path=None, date=None,
                            now=None):
    """Append-only deliver-stage reconciliation from ledger proof.

    When the ledger proves Telegram codes/report/all-fixtures and
    WhatsApp board/all-fixtures SENT for the run date, a deliver
    stage that is not ok is corrected to ok: the superseded record
    is kept verbatim in ``corrections`` with the reconciled-at
    time and the ledger evidence, in the same write. History is
    never rewritten or backdated, an already-ok stage appends
    nothing (retries are idempotent), and unproven delivery
    changes nothing. Returns True only when a correction was
    written. Never raises: bookkeeping must not block delivery.
    """
    try:
        if not run_dir or not os.path.isdir(run_dir):
            return False
        date = date or os.path.basename(os.path.normpath(run_dir))
        ledger_path = ledger_path or CANONICAL_LEDGER_PATH
        mod = _ledger_module()
        report = mod.delivery_completeness(
            ledger_path, date,
            expected_channel_kinds=["dashboard", "telegram", "whatsapp"],
            expected_fingerprints=_expected_fingerprints(run_dir, date))
        if any(miss.get("status") in mod.ATTEMPTED_STATUSES
               or str(miss.get("status") or "").startswith(
                   "FINGERPRINT_")
               for miss in report.get("missing") or []):
            return False
        sent = {}
        for chan, det in (report.get("channels") or {}).items():
            sent.setdefault(mod.channel_kind(chan), []).append(
                set(det.get("sent") or []))
        dashboard = {"codes", "report", "all_fixtures"}
        telegram = {"codes", "report", "all_fixtures"}
        whatsapp = {"board", "all_fixtures"}
        if not any(dashboard.issubset(fams)
                   for fams in sent.get("dashboard", [])) \
                or not any(telegram.issubset(fams)
                           for fams in sent.get("telegram", [])) \
                or not any(whatsapp.issubset(fams)
                           for fams in sent.get("whatsapp", [])):
            return False
        doc = load_stage_results(run_dir)
        doc.setdefault("date", date)
        previous = (doc.get("stages") or {}).get("deliver")
        if previous and previous.get("status") == "ok":
            return False
        evidence = (
            "delivery ledger %s proves dashboard and Telegram codes/report/"
            "all-fixtures and WhatsApp board/all-fixtures SENT "
            "for %s" % (ledger_path, date))
        doc.setdefault("corrections", []).append({
            "stage": "deliver",
            "previous": previous,
            "new_status": "ok",
            "reconciled_at_wat":
                _now_wat(now).isoformat(timespec="seconds"),
            "evidence": evidence,
        })
        doc["stages"]["deliver"] = {
            "status": "ok",
            "detail": "reconciled from delivery ledger proof",
            "recorded_at_wat":
                _now_wat(now).isoformat(timespec="seconds"),
        }
        doc["stopped_at"] = stopped_at(doc)
        _atomic_write_json(
            os.path.join(run_dir, STAGE_RESULTS_FILENAME), doc)
        return True
    except Exception as exc:  # noqa: BLE001 - fail-open bookkeeping
        print(f"pipeline_health: deliver reconcile failed "
              f"({exc!r}); continuing", file=sys.stderr)
        return False


def stopped_at(doc):
    """First main stage (in pipeline order) not recorded ok/skipped,
    or None when every main stage completed. This is where the main
    run stopped. The early stage is deliberately not read here, so
    an early failure can never move the main marker."""
    stages = (doc or {}).get("stages") or {}
    for stage in STAGES:
        entry = stages.get(stage)
        if not entry or entry.get("status") not in ("ok", "skipped"):
            return stage
    return None


def board_present(run_dir):
    """True when the deliver stage recorded ok OR a board artifact
    exists in the run folder (absence of output is the signal)."""
    doc = load_stage_results(run_dir)
    deliver = (doc.get("stages") or {}).get("deliver") or {}
    if deliver.get("status") == "ok":
        return True
    for pattern in BOARD_GLOBS:
        if glob.glob(os.path.join(run_dir, pattern)):
            return True
    return False


def _board_generated_at(run_dir):
    """codes.json generated_at_utc — the current board's birth time.
    Sends recorded before it belong to a superseded board (F-333)."""
    doc = _load_json(os.path.join(run_dir, "codes.json"))
    if isinstance(doc, dict):
        return doc.get("generated_at_utc")
    return None


def _delivery_completeness(ledger_path, date, run_dir=None):
    """F-317 guard via delivery_ledger (sibling module). Returns the
    completeness doc, or None when the ledger cannot be read -- the
    caller alerts on unverifiable rather than staying silent."""
    try:
        if not os.path.exists(ledger_path):
            return None
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "delivery_ledger.py")
        spec = importlib.util.spec_from_file_location(
            "_goat_delivery_ledger", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.delivery_completeness(
            ledger_path, date,
            expected_fingerprints=(
                _expected_fingerprints(run_dir, date)
                if run_dir else None),
            board_generated_at=(_board_generated_at(run_dir)
                                if run_dir else None),
            expected_channel_kinds=(
                ["dashboard", "telegram", "whatsapp", "main"]
                if run_dir and (board_present(run_dir)
                                or _main_package(run_dir))
                else None))
    except Exception:  # noqa: BLE001 - caller turns this into an alert
        return None


# ------------------------------------------------------- outcome history
def _load_state(runs_root):
    doc = _load_json(os.path.join(runs_root, STATE_FILENAME))
    if doc is None or not isinstance(doc.get("outcomes"), dict):
        return {"outcomes": {}}
    return doc


def record_outcome(runs_root, date, success, now=None,
                   reconcile_evidence=None):
    """Record one pipeline run outcome for a date. Idempotent per date:
    re-recording the same date replaces it, never double-counts.
    Returns the consecutive-failure count, or None on write failure
    (fail-open, never raises)."""
    try:
        if not os.path.isdir(runs_root):
            print(f"pipeline_health: runs root missing {runs_root}, "
                  f"outcome not recorded", file=sys.stderr)
            return None
        state = _load_state(runs_root)
        if reconcile_evidence:
            state.setdefault("corrections", []).append({
                "date": date,
                "previous": state["outcomes"].get(date),
                "new_success": bool(success),
                "reconciled_at_wat":
                    _now_wat(now).isoformat(timespec="seconds"),
                "evidence": reconcile_evidence,
            })
        state["outcomes"][date] = {
            "success": bool(success),
            "recorded_at_wat": _now_wat(now).isoformat(timespec="seconds"),
        }
        state["consecutive_failures"] = _consecutive_failures(state)
        _atomic_write_json(os.path.join(runs_root, STATE_FILENAME), state)
        return state["consecutive_failures"]
    except Exception as exc:  # noqa: BLE001 - fail-open
        print(f"pipeline_health: outcome record failed ({exc!r}); "
              f"continuing", file=sys.stderr)
        return None


def _consecutive_failures(state):
    """Trailing recorded failures, most recent date first. A success
    resets the counter to zero."""
    count = 0
    for date in sorted((state.get("outcomes") or {}), reverse=True):
        if (state["outcomes"][date] or {}).get("success"):
            break
        count += 1
    return count


# ------------------------------------------------------------ health check
def evaluate_health(runs_root, date, now=None, ledger_path=None,
                    crons_dir=None):
    """Evaluate the alert condition for one run date. Pure read: no
    retries, no restarts, no writes. Fail-open on missing/corrupt
    state (reads as no history)."""
    now_wat = _now_wat(now)
    run_dir = os.path.join(runs_root, date)
    state = _load_state(runs_root)
    consecutive = _consecutive_failures(state)
    doc = load_stage_results(run_dir)
    present = board_present(run_dir)
    reasons = []
    if consecutive >= CONSECUTIVE_FAILURE_ALERT:
        reasons.append(
            f"{consecutive} consecutive pipeline failures recorded "
            f"(alert at {CONSECUTIVE_FAILURE_ALERT})")
    try:
        run_date = datetime.strptime(date, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        run_date = None
    if run_date is not None and not present:
        deadline = datetime(run_date.year, run_date.month, run_date.day,
                            BOARD_DEADLINE_HHMM[0], BOARD_DEADLINE_HHMM[1],
                            tzinfo=WAT)
        if now_wat >= deadline:
            reasons.append(
                f"no board by 06:00 WAT on {date} "
                f"(stopped at: {stopped_at(doc) or 'unknown'})")
    completeness = None
    if ledger_path and run_date is not None:
        deadline = datetime(run_date.year, run_date.month, run_date.day,
                            BOARD_DEADLINE_HHMM[0], BOARD_DEADLINE_HHMM[1],
                            tzinfo=WAT)
        if now_wat >= deadline:
            completeness = _delivery_completeness(ledger_path, date,
                                                  run_dir=run_dir)
            if completeness is None:
                reasons.append(
                    f"delivery completeness unverifiable for {date}: "
                    f"ledger unreadable at {ledger_path}")
            else:
                # F-362: a WhatsApp family whose job has not fired
                # (or is inside grace) is SCHEDULED, not missing.
                # Reclassify in the completeness doc itself, not
                # only in reasons, so no consumer reads
                # NEVER_ATTEMPTED for a healthy scheduled job.
                # Attempted-but-unresolved statuses still alert.
                schedule = _whatsapp_schedule(
                    crons_dir or DEFAULT_CRONS_DIR, date)
                missing, scheduled = [], []
                for gap in completeness["missing"]:
                    fire = schedule.get(gap["family"])
                    if (fire is not None
                            and now_wat <= fire + WHATSAPP_GRACE
                            and gap["status"] in (
                                "NEVER_ATTEMPTED", "STALE_BEFORE_BOARD")
                            and (gap["channel"] == "whatsapp" or
                                 str(gap["channel"]).startswith(
                                     "whatsapp:"))):
                        scheduled.append({
                            "channel": gap["channel"],
                            "family": gap["family"],
                            "status": "SCHEDULED",
                            "fire_at_wat": fire.isoformat(
                                timespec="seconds"),
                            "grace_until_wat": (
                                fire + WHATSAPP_GRACE).isoformat(
                                    timespec="seconds"),
                        })
                    else:
                        missing.append(gap)
                completeness["missing"] = missing
                completeness["scheduled"] = scheduled
                completeness["ok"] = not missing
                for gap in missing:
                    reasons.append(
                        f"delivery incomplete {date}: {gap['family']} "
                        f"not SENT on channel {gap['channel']} "
                        f"(status {gap['status']})")
    return {
        "delivery_completeness": completeness,
        "date": date,
        "alert": bool(reasons),
        "reasons": reasons,
        "consecutive_failures": consecutive,
        "board_present": present,
        "stopped_at": stopped_at(doc),
        "stages": {s: ((doc.get("stages") or {}).get(s) or {}).get("status")
                   for s in STAGES},
        "early_stage": ((doc.get("stages") or {}).get(EARLY_STAGE)
                        or {}).get("status"),
        "checked_at_wat": now_wat.isoformat(timespec="seconds"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Pipeline stage-result recording + health check (E1).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("record-stage", help="record one stage outcome")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--stage", required=True,
                   choices=RECORDABLE_STAGES)
    p.add_argument("--status", required=True, choices=STATUSES)
    p.add_argument("--detail", default="")
    p.add_argument("--validate-delivery", action="store_true",
                   help="deliver stage only: validate delivery "
                        "completeness plan before recording ok (F-336); "
                        "gaps record the stage failed, naming them")
    p.add_argument("--ledger", default=None)
    p.add_argument("--crons-dir", default=None)
    p.add_argument("--reconcile-evidence", default=None,
                   help="append-only correction: keep the superseded "
                        "stage record with reconciled-at time + this "
                        "evidence source (F-361)")

    p = sub.add_parser("validate-delivery",
                       help="validate the delivery completeness plan "
                            "(F-336); exit 2 naming gaps")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--ledger", default=None)
    p.add_argument("--crons-dir", default=None)

    p = sub.add_parser("record-outcome", help="record a run outcome")
    p.add_argument("--runs-root", required=True)
    p.add_argument("--date", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--success", action="store_true")
    g.add_argument("--failure", action="store_true")
    p.add_argument("--reconcile-evidence", default=None,
                   help="append-only correction record (F-361)")

    p = sub.add_parser("preflight-story",
                       help="fail by name if events_story.json is "
                            "missing or over the 400 MB OOM gate")
    p.add_argument("--run-dir", default=".")
    p.add_argument("--events-story", default=EVENTS_STORY_FILENAME)
    p.add_argument("--path", default=None,
                   help="direct slim-file path (overrides --run-dir and "
                        "--events-story)")
    p.add_argument("--max-bytes", type=int,
                   default=EVENTS_STORY_MAX_BYTES)

    p = sub.add_parser("check", help="evaluate the alert condition")
    p.add_argument("--runs-root", required=True)
    p.add_argument("--date", default=None,
                   help="run date YYYY-MM-DD (default: today WAT)")
    p.add_argument("--now", default=None, help="ISO now (default: real now)")
    p.add_argument("--ledger", default=None,
                   help="delivery ledger for the F-317 completeness "
                        "guard (default: live ledger if present)")
    p.add_argument("--crons-dir", default=None,
                   help="runonce job dir for scheduled-WhatsApp "
                        "coverage before fire+grace (F-361)")
    p.add_argument("--alert-file", default=None,
                   help="also write the health doc here on alert")

    args = ap.parse_args(argv)
    if args.cmd == "preflight-story":
        if args.path:
            result = preflight_story_events(
                os.path.dirname(os.path.abspath(args.path)),
                os.path.basename(args.path), max_bytes=args.max_bytes)
        else:
            result = preflight_story_events(
                args.run_dir, args.events_story,
                max_bytes=args.max_bytes)
        if not result["ok"]:
            print(json.dumps(result, sort_keys=True))
            print(f"pipeline_health: {result['message']}",
                  file=sys.stderr)
            return 2
        print(f"pipeline_health: story preflight ok "
              f"path={result['path']} size={result['size_bytes']} "
              f"limit={result['limit_bytes']}")
        return 0
    if args.cmd == "record-stage":
        ok = record_stage(args.run_dir, args.stage, args.status,
                          detail=args.detail,
                          validate_delivery=args.validate_delivery,
                          ledger_path=args.ledger,
                          crons_dir=args.crons_dir,
                          reconcile_evidence=args.reconcile_evidence)
        print(f"pipeline_health: stage {args.stage}={args.status} "
              f"{'recorded' if ok else 'NOT recorded (fail-open)'}")
        return 0
    if args.cmd == "validate-delivery":
        plan = validate_delivery_plan(args.run_dir,
                                      ledger_path=args.ledger,
                                      crons_dir=args.crons_dir)
        print(json.dumps(plan, indent=1, sort_keys=True))
        return 0 if plan["ok"] else 2
    if args.cmd == "record-outcome":
        n = record_outcome(args.runs_root, args.date, success=args.success,
                           reconcile_evidence=args.reconcile_evidence)
        print(f"pipeline_health: outcome {args.date} "
              f"{'success' if args.success else 'failure'}; "
              f"consecutive_failures={n}")
        return 0
    # check
    now = None
    if args.now:
        now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
    date = args.date or _now_wat(now).strftime("%Y-%m-%d")
    try:
        # F-362: a missing default ledger alerts as unverifiable
        # after 06:00, never silence.
        ledger = args.ledger or CANONICAL_LEDGER_PATH
        result = evaluate_health(args.runs_root, date, now=now,
                                 ledger_path=ledger,
                                 crons_dir=args.crons_dir)
    except Exception as exc:  # noqa: BLE001 - fail-open, never block
        print(f"pipeline_health: WARNING check failed ({exc!r}); "
              f"fail-open, no alert raised")
        return 0
    if result["alert"]:
        print("ALERT pipeline_health " + json.dumps(result, sort_keys=True))
        for reason in result["reasons"]:
            print(f"ALERT: {reason}")
        if args.alert_file:
            try:
                _atomic_write_json(args.alert_file, result)
            except OSError as exc:
                print(f"pipeline_health: alert file not written ({exc!r})",
                      file=sys.stderr)
        return 2
    print(f"pipeline_health: ok {date} "
          f"consecutive_failures={result['consecutive_failures']} "
          f"board_present={result['board_present']} "
          f"stopped_at={result['stopped_at']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
