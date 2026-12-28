#!/usr/bin/env python3
"""acceptance.py — reviewer-runnable acceptance script for one GOAT AI run folder.

DELTA vs the 152-test regression suite (one sentence, per import-proposal review finding L1): the suite tests code behaviour; the acceptance script proves a whole RUN's artifacts are present, consistent and reproducible, AND it proves the gate can go red — it builds a deliberately broken copy of the board (one mutated DNB verdict using the banned not-lose edge, one Under-direction selection) and requires the validator to FAIL it (exit 1); if the validator passes the mutant, the acceptance script FAILS.

Usage:
  python3 acceptance.py <run_dir> [--gate-dir DIR] [--verdicts F] [--slips F]
      [--booking F] [--codes F] [--register PATH]

  <run_dir>   the run folder under review (never modified: the checklist and
              the mutant board both run against copies in a temp dir).
  --gate-dir  directory holding validate_board.py, run_checklist.py and
              tests/run_tests.py (default:
              ~/workspace/goals/daily-oracle-report-pipeline/files).
  --verdicts/--slips/--booking/--codes
              file names inside the run folder (defaults: verdicts.json,
              slips.json, booking.json, codes.json).
  --register  path to findings_register.md; when given, the register is
              parsed and every entry must carry evidence (a claim without
              evidence is not a finding).

Exact printed sequence (each step prints PASS / FAIL / SKIP with its evidence):
  1. presence        — required run artifacts exist (verdicts, slips,
                       events.json); optional ones reported.
  2. suite           — regression suite result, REUSED from the recorded
                       result keyed by board+code hash when it matches
                       (Batch I2, 11 Dec 2026: re-running the whole suite
                       inside acceptance duplicated the signal and timed
                       out at its cap, recorded as a timeout, not a
                       verdict); otherwise the suite runs once and its
                       result is recorded under that hash. A timeout is
                       a real FAIL with a named cause, never a neutral
                       record. The 1500s cap covers execution only;
                       time queued behind the suite lock has its own
                       cap and cause (17 Dec 2026). --force-suite
                       re-runs.
  3. validator-real — validate_board.py on the run's own verdicts + slips +
                       events; PASS iff exit 0 (a shippable board).
  4. mutant-red      — the prove-it-can-go-red step (ORACLE F-04): a mutant
                       copy of the board is built in a temp dir (one DNB
                       verdict re-edged by the banned not-lose method, one
                       selection turned Under-direction) and the validator
                       must FAIL it (exit 1, RESULT: FAIL, with both an R25
                       and an R17 finding). If the validator passes the
                       mutant, this step FAILS. Ratification (A3-3): two
                       restriction mutants run opportunistically on top —
                       R11 duplicate eventId and R21 uncoded no-bet — each
                       reported KILLED or UNCOVERED (no fixture shape on
                       this board); an applicable mutant that survives
                       FAILs the step.
  5. checklist-final — run_checklist.py --final on a temp copy of the run
                       folder; PASS iff exit 0. The temp copy lives in a
                       directory named with the run date (patch A3-5):
                       run_checklist.py derives run_date from the folder
                       basename and refuses to write a manifest for a
                       non-date basename, which used to make rep-calib WARN
                       on every acceptance run.
  6. ledger/manifest — advisory only (SKIP, never FAIL): delivery ledger
                       (import item 1, built 1 Dec 2026), RunManifest
                       (item 2, built 1 Dec 2026), results.json (first
                       scored morning). The step reports presence so a
                       missing artifact stays visible; it never FAILs a run
                       for an artifact that legitimately does not exist yet
                       (no send has happened, or no morning has been
                       scored).
  7. register        — only when --register is given: every register entry
                       parses and carries an Evidence field with a
                       re-runnable anchor (patch A3-2: file reference,
                       probe-output citation, evidence doc, or command).

A pre-flight temp-space check (patch A3-4) runs before steps 4-5: the
mutant and checklist steps copy large run artifacts into one resolved
temp root, and /tmp here is a 512 MB tmpfs. The free space demanded
covers the whole run folder copy plus headroom, with a 400 MB floor:
on 23 Dec 2026 the folder was about 940 MB, the flat 400 MB check
passed on a 491 MB temp, and the checklist copy died ENOSPC. If the
system temp is short, both steps fall back to a scratch folder beside
the run folder; if neither has room, both fail closed instead of
dying mid-write.

Overall: "ACCEPTANCE: PASS" and exit 0 iff every non-advisory step passes.
Stdlib only. No live calls. Mutant boards are synthetic test fixtures,
labelled as such in MUTANT_README.txt inside the temp dir, and are never
written into the run folder.
"""
import argparse
import datetime
import hashlib
import json
import os
import queue
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time

DEFAULT_GATE_DIR = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files")

# A3 ratification patch A3-1: the suite timeout. It was 300s when the suite
# was 152 tests (~10s), then 900s. Measured 23 Dec 2026: 7772 tests took
# 764s in one run and 1017s contended, and live acceptance timed out at
# 900s, so the cap no longer covered the suite it guards. 1500s covers
# the measured suite with headroom and stays fail-closed; queueing for
# a quiet box and for the suite lock is charged to the queue cap.
SUITE_TIMEOUT_S = 1500
# Queue wait is not execution (17 Dec 2026): since the suite lock landed,
# a suite step could burn its whole cap queued behind another suite and
# fail before it started, with the cause recorded as a plain timeout.
# The cap now starts at the runner's "suite started" marker. Queue
# wait has its own cap and its own named cause. Both still fail closed.
SUITE_QUEUE_TIMEOUT_S = 1800
# Validator and checklist caps, measured under box contention
# 23 Dec 2026: checklist counts all passed but the step timed out
# at 300s with load over 12. Caps cover contended runs, fail closed.
VALIDATOR_TIMEOUT_S = 600
CHECKLIST_TIMEOUT_S = 900
SUITE_STARTED_MARKERS = ("suite started:", "suite workers started:",
                         "suite lock acquired")
# A3 ratification patch A3-4: temp-space pre-flight. The mutant step and
# the checklist step copy large run artifacts (events.json alone is
# ~170 MB) into tempfile.gettempdir() (/tmp is a 512 MB tmpfs here). A run
# needs at least this much free or it dies mid-write with ENOSPC. The
# floor alone is not enough (23 Dec 2026): the checklist copies the
# whole run folder, so the demand is the folder size plus headroom.
MIN_TEMP_FREE_MB = 400
TEMP_HEADROOM_MB = 100

REQUIRED_FIELDS = ("Date", "Severity", "Claim", "Evidence", "Status")
SEVERITIES = {"CRITICAL", "HIGH", "MEDIUM", "LOW", "LOW/MEDIUM"}
STATUSES = {"open", "fixed", "verified"}
ENTRY_RE = re.compile(r"^###\s+(F-\d+)(?:\s+\(part\))?\s*(?:—|:)\s+(.+?)\s*$")
HEADING_RE = re.compile(r"^###\s+F-\d+")
FIELD_RE = re.compile(r"^-\s+([A-Za-z]+):\s*(.*)$")

# A3 ratification patch A3-2: evidence anchoring (plan §A3 delta, L1). An
# Evidence value counts as anchored iff it carries at least one
# re-runnable citation: a file reference (line optional), a probe-output
# citation, a per-topic evidence doc, or a runnable command. Bare prose
# ("confirmed during review") is not evidence. Audit 1 Dec 2026: all 70
# live entries pass this rule (41 with file:line, 29 file-only); tightening
# to file:line would fail 29 live entries and is follow-up work (F-079),
# not imposed here.
EVIDENCE_ANCHOR_RE = re.compile(
    r"[\w./-]+\.(py|md|json|ts|html|csv|log|txt)\b"  # file reference, :line optional
    r"|probe output"                          # probe-output citation
    r"|evidence_"                             # per-topic evidence doc
    r"|python3\s|run_tests",                  # runnable command
    re.IGNORECASE)


FINAL_ARTEFACT_NAMES = ("codes.json", "report.html")


def final_board_required(*, claim_proper_board=False, final_board=False,
                         artefact_names=()):
    """True when the final-artefact gate must run, never opt-in only.

    A proper-board claim always requires it. So does a run folder
    that already carries final artefacts (a booking file, codes or
    the report), because judging those artefacts is the whole point
    of the gate. Early acceptance before booking, with no claim,
    may still skip it and must say no proper board is proven."""
    if claim_proper_board or final_board:
        return True
    names = {str(n) for n in artefact_names or ()}
    if names & set(FINAL_ARTEFACT_NAMES):
        return True
    return any(n.startswith("booking_") and n.endswith(".json")
               or n == "booking.json" for n in names)



def evidence_has_anchor(evidence):
    """True iff an Evidence value carries a re-runnable anchor."""
    return bool(evidence and EVIDENCE_ANCHOR_RE.search(evidence))


def _free_mb(path):
    try:
        return shutil.disk_usage(path).free // (1024 * 1024)
    except Exception:
        return 0


def temp_needed_mb(run_dir):
    """Free MB steps 4-5 need: the whole run folder copy plus headroom.

    The checklist step copies the entire run folder, so a flat floor
    under-demands on a big folder and the copy dies mid-write
    (23 Dec 2026: about 940 MB folder, 491 MB temp, flat 400 MB check
    passed, ENOSPC). Vanished files during the walk count as zero;
    the copy itself skips them too.
    """
    total = 0
    for base, _dirs, names in os.walk(run_dir):
        for name in names:
            try:
                total += os.path.getsize(os.path.join(base, name))
            except OSError:
                continue
    return max(MIN_TEMP_FREE_MB,
               total // (1024 * 1024) + TEMP_HEADROOM_MB)


def check_temp_space(needed_mb=MIN_TEMP_FREE_MB):
    """Pre-flight for steps 4-5 (patch A3-4). Returns (ok, free_mb, dir)."""
    tmpdir = tempfile.gettempdir()
    free_mb = _free_mb(tmpdir)
    return free_mb >= needed_mb, free_mb, tmpdir


def resolve_temp_root(run_dir):
    """One temp root shared by steps 4-5. Returns (ok, free_mb, root, fell_back).

    17 Dec 2026: mutant-red failed on a short /tmp (44 MB free) and
    checklist-final then copied into the same short /tmp and died
    ENOSPC. Now a short system temp falls back to a scratch folder
    beside the run folder (same large filesystem, run folder itself
    untouched). Short means short for the actual copy, not for a flat
    floor (23 Dec 2026). If neither has room, ok is False and both
    steps fail closed without copying anything.
    """
    needed_mb = temp_needed_mb(run_dir)
    ok, free_mb, tmpdir = check_temp_space(needed_mb)
    if ok:
        return True, free_mb, tmpdir, False
    fallback = os.path.join(os.path.dirname(os.path.abspath(run_dir)),
                            ".acceptance-tmp")
    try:
        os.makedirs(fallback, exist_ok=True)
    except Exception:
        return False, free_mb, tmpdir, False
    fb_free = _free_mb(fallback)
    if fb_free >= needed_mb:
        return True, fb_free, fallback, True
    return False, max(free_mb, fb_free), tmpdir, False


def copy_run_folder(src, dst):
    """Copy a live run folder for the checklist step. Returns skipped paths.

    Two live-folder facts shape this copy (23 Dec 2026). Files are
    renamed away while acceptance runs, so a vanished source is
    skipped and named, never a step failure. Copied files keep their
    times, because the checklist binds WhatsApp jobs to the codes
    file time and a fresh copy time makes real jobs look stale.
    Reflink on btrfs keeps the copy instant and copy-on-write safe.
    """
    skipped = []
    for base, dirs, names in os.walk(src):
        rel = os.path.relpath(base, src)
        target_dir = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(target_dir, exist_ok=True)
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in names:
            s = os.path.join(base, name)
            d = os.path.join(target_dir, name)
            try:
                r = subprocess.run(["cp", "--reflink=always", s, d],
                                   capture_output=True)
                if r.returncode != 0:
                    shutil.copyfile(s, d)
                shutil.copystat(s, d)
            except OSError:
                skipped.append(s)
                try:
                    os.unlink(d)
                except OSError:
                    pass
    return skipped


def checklist_extra_args(run_dir, run_date):
    """Extra run_checklist flags mirroring the real final invocation.

    Live proof 23 Dec 2026: the temp checklist failed an-verifier
    because acceptance never passed --verifier, while the real folder
    checklist passed with it, and rep-deliver sat PENDING without the
    delivered evidence the real checklist already carried. Pass the
    verifier result file when the run folder has one, and the
    recorded delivery evidence when rep-deliver already passed.
    """
    args = []
    for name in (f"engine_selfcheck_result_{run_date}.json",
                 f"verifier_result_{run_date}.json"):
        if os.path.exists(os.path.join(run_dir, name)):
            args += ["--verifier", name]
            break
    try:
        with open(os.path.join(run_dir, "checklist.json"),
                  encoding="utf-8") as f:
            data = json.load(f)
        items = data if isinstance(data, list) else data.get("items", [])
        for item in items:
            if isinstance(item, dict) and item.get("id") == "rep-deliver" \
                    and item.get("status") == "PASS" \
                    and item.get("evidence"):
                args += ["--delivered", str(item["evidence"])[:500]]
                break
    except Exception:
        pass
    return args


def checklist_problem_lines(items):
    """Name every FAIL and PENDING checklist item with its evidence.

    Counts alone hid the one failing item in the 23 Dec 2026 temp
    copy. A step that fails must say which item failed and why.
    """
    lines = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        if item.get("status") in ("FAIL", "PENDING"):
            evidence = str(item.get("evidence")
                           or item.get("detail") or "")[:300]
            lines.append(f"{item.get('status')} {item.get('id')}: "
                         f"{evidence}")
    return lines


# ---------------------------------------------------------------- register
def parse_register(path):
    """Parse a findings register. Returns (entries, errors).

    entries: [{id, title, fields: {name: value}}]. errors: [strings].
    An entry without Evidence (or without any other required field, or with
    an unknown severity/status, or a duplicate id) is an error — a claim
    without evidence is not a finding.
    """
    entries, errors = [], []
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except Exception as e:
        return [], [f"register: cannot read {path}: {e}"]
    cur = None
    seen = set()

    def flush():
        nonlocal cur
        if cur is None:
            return
        for field in REQUIRED_FIELDS:
            if not cur["fields"].get(field):
                errors.append(f"{cur['id']}: missing {field}")
        # Patch A3-2: Evidence must be anchored, not merely present.
        ev = cur["fields"].get("Evidence", "")
        if ev and not evidence_has_anchor(ev):
            errors.append(
                f"{cur['id']}: Evidence has no anchor (file, probe output, "
                "evidence doc, or command)")
        sev = cur["fields"].get("Severity", "")
        if sev and sev not in SEVERITIES:
            errors.append(f"{cur['id']}: unknown severity {sev!r}")
        st = cur["fields"].get("Status", "")
        if st and st not in STATUSES:
            errors.append(f"{cur['id']}: unknown status {st!r}")
        if not cur.get("part"):
            entries.append(cur)
        cur = None

    last_field = None
    for ln in lines:
        m = ENTRY_RE.match(ln)
        if HEADING_RE.match(ln) and not m:
            flush()
            errors.append(f"unparsed register heading: {ln.strip()}")
            cur = {"id": "F-?", "title": ln.strip(), "fields": {}}
            last_field = None
            continue
        if m:
            flush()
            fid = m.group(1)
            if "(part)" in ln:
                pass  # part block: isolated, id repeats by design
            elif fid in seen:
                errors.append(f"{fid}: duplicate entry id")
            else:
                seen.add(fid)
            cur = {"id": fid, "title": m.group(2), "fields": {},
                   "part": "(part)" in ln}
            last_field = None
            continue
        if cur is None:
            continue
        fm = FIELD_RE.match(ln)
        if fm:
            last_field = fm.group(1)
            cur["fields"][last_field] = fm.group(2).strip()
        elif ln.strip() and last_field:
            # Continuation line of the previous field's value.
            cur["fields"][last_field] += " " + ln.strip()
    flush()
    return entries, errors


# ---------------------------------------------------------------- helpers
def run_cmd(cmd, timeout):
    """Run cmd; return (exit_code, stdout, stderr). Timeout -> exit 124."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        return 124, out, f"TIMEOUT after {timeout}s"


def _kill_process_group(proc):
    """Stop proc and its workers. Killing only the runner parent left
    suite workers orphaned, stacking against the next suite."""
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            proc.kill()
        proc.wait()


def run_suite_cmd(cmd, exec_timeout=SUITE_TIMEOUT_S,
                  queue_timeout=SUITE_QUEUE_TIMEOUT_S):
    """Run the regression suite; return (exit, stdout, stderr, kind).

    kind is None, "queue" or "execution". The execution clock starts
    when the runner prints its started marker, so time queued behind
    the suite lock is charged to queue_timeout, never to the execution
    execution cap. A timeout of either kind is exit 124 and kills the
    whole process group, workers included.
    """
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True,
                            start_new_session=True)
    lines = queue.Queue()

    def _reader():
        try:
            for line in proc.stdout:
                lines.put(line)
        except Exception:
            pass
        finally:
            lines.put(None)

    threading.Thread(target=_reader, daemon=True).start()
    out_lines = []
    started_at = None
    queue_deadline = time.monotonic() + queue_timeout
    exec_deadline = None
    kind = None
    while True:
        now = time.monotonic()
        deadline = exec_deadline if started_at is not None else queue_deadline
        wait = max(0.0, min(0.2, deadline - now))
        try:
            line = lines.get(timeout=wait)
        except queue.Empty:
            line = ""
        if line is None:
            break
        if line:
            out_lines.append(line)
            if started_at is None and line.startswith(
                    SUITE_STARTED_MARKERS):
                started_at = time.monotonic()
                exec_deadline = started_at + exec_timeout
        # No early break on proc.poll(): the reader may not have queued
        # the final lines yet. The None sentinel at pipe EOF ends it.
        now = time.monotonic()
        if started_at is None and now >= queue_deadline:
            kind = "queue"
            break
        if started_at is not None and now >= exec_deadline:
            kind = "execution"
            break
    if kind is not None:
        _kill_process_group(proc)
        # Collect any final output the reader captured before the kill.
        try:
            while True:
                rest = lines.get(timeout=0.2)
                if rest is None:
                    break
                out_lines.append(rest)
        except queue.Empty:
            pass
        cap = queue_timeout if kind == "queue" else exec_timeout
        proc.stdout.close()
        return 124, "".join(out_lines), f"TIMEOUT ({kind}) after {cap}s", kind
    proc.wait()
    proc.stdout.close()
    return proc.returncode, "".join(out_lines), "", None


def wait_for_load(max_load=8.0, timeout_s=SUITE_QUEUE_TIMEOUT_S,
                  read_load=None, sleep=None, now=None):
    """Wait until the box load is at or under max_load. Returns (ok, load).

    The suite execution cap is 1500s. Starting the suite while other
    lanes saturate the box burns that cap on contention, not on tests
    (23 Dec 2026: recorded timeout at the old cap, then a contended full suite
    took 1017s). Queueing for a quiet box is queue time, with its own
    cap, never execution time. Fail closed if the box stays busy.
    """
    read_load = read_load or (lambda: os.getloadavg()[0])
    sleep = sleep or time.sleep
    now = now or time.time
    started = now()
    while True:
        load = read_load()
        if load <= max_load:
            return True, load
        if now() - started >= timeout_s:
            return False, load
        sleep(min(30, max(1, timeout_s - (now() - started))))


def load_verdicts(path):
    with open(path, encoding="utf-8") as f:
        v = json.load(f)
    if isinstance(v, list):
        return v
    if isinstance(v, dict) and isinstance(v.get("verdicts"), list):
        return v["verdicts"]
    raise ValueError("verdicts file is not a list and has no 'verdicts' list")


def rebaseline_c1_weights(path):
    """Recompute every SELECTION verdict's combined_score in a verdicts
    file from its own score_breakdown using the D-c/C1 weights
    (0.40 Edge / 0.20 Confidence / 0.15 Data / LowVar / 0.10 News —
    LowVar 0.15 with the Phase 7 flag OFF, 0.00 with it ON),
    exactly the formula validate_board.py R22 uses (F-212, 5 Dec 2026;
    Phase 7, 10 Dec 2026). The weights come from the single home
    (goat_scoring.combined_weights) when it imports; without it the
    pre-Phase-7 weights apply, so a stale layout still re-baselines
    to the flag-OFF formula.

    The frozen 1 Dec corrected board was built with the old Rule 22
    weights (0.30/0.30), so under the C1 validator it fails R22 on
    ~115 verdicts — noise that drowns out the rules the mutant tests
    actually pin (R11, R21, R25). Re-baselining the TEST COPIES (never
    the frozen file itself) restores a clean C1 board so those rules
    are tested in isolation. Returns the number of verdicts updated.
    """
    try:
        import goat_scoring as _gs
        _w = getattr(_gs, "combined_weights", None)
        if _w is not None:
            w_e, w_c, w_d, w_l, w_n = _w()
        else:  # pre-Phase-7 goat_scoring: pre-Phase-7 weights.
            w_e, w_c, w_d, w_l, w_n = 0.40, 0.20, 0.15, 0.15, 0.10
    except ImportError:
        w_e, w_c, w_d, w_l, w_n = 0.40, 0.20, 0.15, 0.15, 0.10
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and isinstance(data.get("verdicts"), list):
        vs = data["verdicts"]
    elif isinstance(data, list):
        vs = data
    else:
        raise ValueError("verdicts file is not a list and has no 'verdicts' list")
    n = 0
    for x in vs:
        if not isinstance(x, dict) or x.get("verdict") != "SELECTION":
            continue
        bd = x.get("score_breakdown")
        if not isinstance(bd, dict):
            continue
        x["combined_score"] = round(
            w_e * bd.get("edge", 0) + w_c * bd.get("confidence", 0)
            + w_d * bd.get("data", 0) + w_l * bd.get("lowvar", 0)
            + w_n * bd.get("news", 0), 2)
        n += 1
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    return n


def slip_ids(slips_path):
    """All eventIds appearing in a slips file, any of the known shapes."""
    with open(slips_path, encoding="utf-8") as f:
        sl = json.load(f)
    ids = set()
    cats = []
    if isinstance(sl, dict):
        if isinstance(sl.get("slips"), list):
            cats = sl["slips"]
        else:
            cats = [v for v in sl.values() if isinstance(v, dict)]
    elif isinstance(sl, list):
        cats = sl
    for cat in cats:
        legs = cat.get("legs", []) if isinstance(cat, dict) else []
        for leg in legs:
            if isinstance(leg, dict) and leg.get("eventId"):
                ids.add(leg["eventId"])
            elif isinstance(leg, str):
                ids.add(leg)
    return ids


def _mutant_slips_with_leg(slips_path, event_id):
    """Slips copy data with event_id present as a leg.

    The validator only FAILs an in-slip R25 edge error; out of slip it
    WARNs. When no Draw No Bet selection sits in a slip (23 Dec 2026),
    the mutant leg joins the mutant slips copy so the rule can bite.
    """
    with open(slips_path, encoding="utf-8") as f:
        data = json.load(f)
    leg = {"eventId": event_id, "mutant": True}
    if isinstance(data, dict) and isinstance(data.get("slips"), list):
        if data["slips"] and isinstance(data["slips"][0], dict):
            data["slips"][0].setdefault("legs", []).append(leg)
        else:
            data["slips"].append({"name": "mutant", "legs": [leg]})
    elif isinstance(data, list):
        if data and isinstance(data[0], dict):
            data[0].setdefault("legs", []).append(leg)
        else:
            data.append({"name": "mutant", "legs": [leg]})
    elif isinstance(data, dict):
        data["mutant"] = {"legs": [leg]}
    else:
        data = {"slips": [{"name": "mutant", "legs": [leg]}]}
    return data


def build_mutant_board(verdicts_path, slips_path, out_dir):
    """Build the mutant board: copies of verdicts + slips with two deliberate
    breaks. Returns {"dnb": {...}, "under": {...}} describing the mutations.

    DNB mutant: a Draw No Bet SELECTION has its edge fields replaced by
    the banned not-lose edge ((p_win + p_draw) * odds - 1, in points),
    while p_win/p_draw stay as recorded. Both raw_edge and ev_value are
    mutated: ev_value is the field the validator checks since the basis
    change, and mutating raw_edge alone let the mutant survive. An
    in-slip selection is preferred; when none sits in a slip, the best
    board selection is used and its leg joins the mutant slips copy,
    because the validator only FAILs R25 in slip. When the not-lose
    edge sits too close to the true EV edge to trip the tolerance, the
    mutant edge is offset past it instead, so construction never fails
    on a board that has any Draw No Bet selection.
    Under mutant: a SELECTION with an Over outcome is turned into an
    Over/Under totals selection with outcome "Under 2.5" (R17, a hard
    fail on any selection). In-slip is preferred, board-wide is fine.
    """
    vs = load_verdicts(verdicts_path)
    ids = slip_ids(slips_path)
    selections = [x for x in vs if isinstance(x, dict)
                  and x.get("verdict") == "SELECTION"]

    dnb_candidates = []
    for x in selections:
        if not (x.get("market_family") == "draw_no_bet"
                or "draw no bet" in (x.get("market") or "").lower()):
            continue
        pw, pd, odds = x.get("p_win"), x.get("p_draw"), x.get("odds")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                   for v in (pw, pd, odds)) or not pw:
            continue
        fair = (1 - pd) / pw
        ev = pw * (odds - fair) * 100
        not_lose = ((pw + pd) * odds - 1) * 100
        dnb_candidates.append((x.get("eventId") in ids,
                               abs(not_lose - ev), x, ev, not_lose))
    if not dnb_candidates:
        raise ValueError("mutant: no Draw No Bet SELECTION on the board")
    dnb_candidates.sort(key=lambda c: (c[0], c[1]), reverse=True)
    in_slip, gap, dnb_x, ev, not_lose = dnb_candidates[0]
    mutant_edge = not_lose if gap > 5 else ev + 25.0
    info_dnb = {
        "eventId": dnb_x["eventId"],
        "fixture": f"{dnb_x.get('home')} v {dnb_x.get('away')}",
        "p_win": dnb_x.get("p_win"), "p_draw": dnb_x.get("p_draw"),
        "odds": dnb_x.get("odds"), "ev_edge": round(ev, 1),
        "old_raw_edge": dnb_x.get("raw_edge"),
        "mutant_raw_edge": round(mutant_edge, 1),
        "in_slip": in_slip,
    }
    dnb_x["raw_edge"] = round(mutant_edge, 1)
    dnb_x["ev_value"] = round(mutant_edge, 1)

    under_x = None
    for pool in ([x for x in selections if x.get("eventId") in ids],
                 selections):
        for x in pool:
            if x is not dnb_x and "Over" in str(x.get("outcome") or ""):
                under_x = x
                break
        if under_x is not None:
            break
    if under_x is None:
        for x in selections:
            if x is not dnb_x:
                under_x = x
                break
    if under_x is None:
        raise ValueError("mutant: no second SELECTION for the Under mutant")
    info_under = {
        "eventId": under_x["eventId"],
        "fixture": f"{under_x.get('home')} v {under_x.get('away')}",
        "old_market": under_x.get("market"),
        "old_outcome": under_x.get("outcome"),
        "mutant_market": "Over/Under",
        "mutant_outcome": "Under 2.5",
    }
    under_x["market"] = "Over/Under"
    under_x["market_family"] = "totals"
    under_x["outcome"] = "Under 2.5"
    info = {"dnb": info_dnb, "under": info_under}

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "verdicts_mutant.json"), "w",
              encoding="utf-8") as f:
        json.dump(vs, f, indent=1)
    if in_slip:
        shutil.copyfile(slips_path,
                        os.path.join(out_dir, "slips_mutant.json"))
    else:
        with open(os.path.join(out_dir, "slips_mutant.json"), "w",
                  encoding="utf-8") as f:
            json.dump(_mutant_slips_with_leg(slips_path,
                                             dnb_x["eventId"]), f, indent=1)
    with open(os.path.join(out_dir, "MUTANT_README.txt"), "w",
              encoding="utf-8") as f:
        f.write("SYNTHETIC TEST FIXTURE \u2014 NOT A REAL BOARD\n"
                "This directory holds a deliberately broken copy of a real board, "
                "built by acceptance.py step 4 (mutant-red) to prove the validator "
                "can go red. It must never be booked, delivered, or presented as "
                "analysis.\n"
                f"DNB mutant: {info['dnb']['fixture']} ({info['dnb']['eventId']}): "
                f"raw_edge {info['dnb']['old_raw_edge']} -> "
                f"{info['dnb']['mutant_raw_edge']} (banned not-lose edge; "
                f"EV edge is {info['dnb']['ev_edge']}; "
                f"in slip: {info['dnb']['in_slip']}).\n"
                f"Under mutant: {info['under']['fixture']} "
                f"({info['under']['eventId']}): "
                f"{info['under']['old_market']} {info['under']['old_outcome']} -> "
                "Over/Under Under 2.5.\n")
    return info


# ---------------------------------------------------------------- mutant-red v2
# A3 ratification patch A3-3 (research: Kahani & Bagherzadeh 2026, arXiv
# 2611.09895v1 — restriction-removal is the least detected fault class,
# 0.19-0.28; arXiv 2610.02928 — register covered/uncovered dimensions
# instead of silently skipping). Two restriction mutants, opportunistic:
# each runs only when the board supplies the fixture shape; an
# inapplicable operator is reported UNCOVERED, never failed and never
# silently skipped. Both verified killed live on the 1 Dec board
# (R11: 2 -> 3 FAILs; R21 sel->nobet: 2 -> 5 FAILs).
def build_r11_mutant(verdicts_path, out_dir):
    """Duplicate-eventId mutant (R11): append a copy of the first verdict.

    Always applicable on a non-empty verdicts file. Returns info dict.
    """
    vs = load_verdicts(verdicts_path)
    if not vs:
        raise ValueError("mutant R11: empty verdicts file")
    dup = dict(vs[0]) if isinstance(vs[0], dict) else vs[0]
    vs.append(dup)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "verdicts_mutant_r11.json"), "w",
              encoding="utf-8") as f:
        json.dump(vs, f, indent=1)
    return {"eventId": dup.get("eventId") if isinstance(dup, dict) else None,
            "rule": "R11"}


def build_r21_mutant(verdicts_path, slips_path, out_dir):
    """R21 mutant (uncoded no-bet). Two variants, first applicable wins:

    - "strip": a NO_BET verdict that carries a no_bet_reason_code loses
      the code (the restriction itself is removed).
    - "sel->nobet": if no coded NO_BET exists (the 1 Dec board has exactly
      one NO_BET, Morocco, which already lacks a code — the strip variant
      is UNCOVERED there), the first in-slip SELECTION becomes an uncoded
      NO_BET instead.

    Returns (info, mode) with mode "strip" or "sel->nobet", or (None, None)
    if neither shape exists on the board.
    """
    vs = load_verdicts(verdicts_path)
    ids = slip_ids(slips_path)
    os.makedirs(out_dir, exist_ok=True)
    for x in vs:
        if isinstance(x, dict) and x.get("verdict") == "NO_BET" \
                and x.get("no_bet_reason_code"):
            info = {"eventId": x["eventId"],
                    "fixture": f"{x.get('home')} v {x.get('away')}",
                    "stripped_code": x.pop("no_bet_reason_code"),
                    "rule": "R21"}
            with open(os.path.join(out_dir, "verdicts_mutant_r21.json"),
                      "w", encoding="utf-8") as f:
                json.dump(vs, f, indent=1)
            return info, "strip"
    for x in vs:
        if isinstance(x, dict) and x.get("verdict") == "SELECTION" \
                and x.get("eventId") in ids:
            info = {"eventId": x["eventId"],
                    "fixture": f"{x.get('home')} v {x.get('away')}",
                    "rule": "R21"}
            x["verdict"] = "NO_BET"
            x.pop("no_bet_reason_code", None)
            with open(os.path.join(out_dir, "verdicts_mutant_r21.json"),
                      "w", encoding="utf-8") as f:
                json.dump(vs, f, indent=1)
            return info, "sel->nobet"
    return None, None


def run_validator(validator, verdicts, slips=None, events=None,
                  timeout=VALIDATOR_TIMEOUT_S):
    """Run validate_board.py; return (exit_code, stdout)."""
    cmd = [sys.executable, validator, verdicts]
    if slips:
        cmd += ["--slips", slips]
    if events:
        cmd += ["--events", events]
    rc, out, _err = run_cmd(cmd, timeout=timeout)
    return rc, out


def parse_suite_result(combined):
    """Parse unittest output for the suite step (patch A3-6).

    Returns (ran_line, result_line). unittest's TextTestRunner writes
    "Ran N tests in Xs" and then "OK", "OK (skipped=2)", or
    "FAILED (...)". The original parser matched only the exact line
    "OK", so a passing run with skips printed "result line: (none)" —
    the evidence line was empty on a PASS. Exit code still decides
    PASS/FAIL; this only fixes the displayed evidence.
    """
    ran = [ln for ln in combined.splitlines()
           if ln.startswith("Ran ") and "tests in" in ln]
    res = [ln for ln in combined.splitlines()
           if ln == "OK" or ln.startswith("OK ") or ln.startswith("OK(")
           or ln.startswith("FAILED")]
    return (ran[0] if ran else None), (res[0] if res else None)



# ------------------------------------------------- recorded suite result
# Batch I2 (11 Dec 2026): acceptance reuses the recorded suite result
# keyed by board+code hash instead of re-running the suite. The hash
# covers the board artifacts and the gate code + tests, so any change
# to either invalidates the record and the suite runs again.
def suite_gate_dir(gate_dir):
    """Where the regression suite runs: the repo checkout when present.

    The live files dir holds synced gate modules plus stale
    non-manifest code, so a suite run there fails on drift, not on
    the board (23 Dec 2026: 328 Python files live against 362 in the
    repo, 37 failures and 69 errors). The repo is the source of
    truth. GOAT_REPO_FILES_DIR names the checkout files dir; the
    default is the standard checkout. Without a checkout suite, the
    gate dir itself is used, as before.
    """
    repo = os.environ.get("GOAT_REPO_FILES_DIR") or os.path.expanduser(
        "~/workspace/goat-engine/files")
    repo = os.path.abspath(repo)
    if repo != os.path.abspath(gate_dir) and os.path.exists(
            os.path.join(repo, "tests", "run_tests.py")):
        return repo
    return gate_dir


def board_code_hash(run_dir, gate_dir, board_files):
    """SHA-256 over board artifacts + gate code/tests (names + bytes)."""
    h = hashlib.sha256()
    paths = [os.path.join(run_dir, name) for name in board_files]
    for root, dirs, files in os.walk(gate_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        # Only code: the gate dir also holds data/fixtures that do not
        # change suite behaviour and would churn the hash daily.
        rel_root = os.path.relpath(root, gate_dir)
        if rel_root not in (".", "tests"):
            dirs[:] = []
            continue
        for name in sorted(files):
            if name.endswith(".py"):
                paths.append(os.path.join(root, name))
    for path in sorted(set(paths)):
        if not os.path.exists(path):
            continue
        h.update(os.path.basename(path).encode("utf-8"))
        h.update(b"\0")
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        h.update(b"\0")
    return h.hexdigest()


def load_recorded_suite_result(path, expected_hash):
    """Recorded suite result for this exact board+code hash, or None.

    A missing, corrupt, or hash-mismatched record is not evidence:
    None means the suite must run. Never raises.
    """
    try:
        with open(path, encoding="utf-8") as f:
            rec = json.load(f)
    except Exception:
        return None
    if not isinstance(rec, dict) or rec.get("board_code_hash") != expected_hash:
        return None
    if rec.get("status") not in ("PASS", "FAIL"):
        return None
    return rec


def record_suite_result(path, board_hash, status, exit_code, cause=None,
                        ran_line=None, result_line=None):
    """Atomically record a suite result under its board+code hash.

    Inputs: target path, board+code hash, status, exit code, and
    optional cause and suite lines. Outputs: the record dict, also
    written as indent 2 sorted JSON with a trailing newline.
    Failure behaviour: the temp is an exclusive mkstemp inode in
    the target folder, so a planted link at a fixed temp name or
    at the target is never written through. Existing permission
    bits are preserved with special bits masked, a new file gets
    0o644, and a failed write removes only its own temp, keeps
    the old target, and re-raises.
    """
    rec = {"board_code_hash": board_hash, "status": status,
           "exit_code": exit_code, "cause": cause,
           "ran_line": ran_line, "result_line": result_line,
           "recorded_at_utc": datetime.datetime.now(
               datetime.timezone.utc).isoformat()}
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".suite-result-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(rec, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return rec

# ---------------------------------------------------------------- steps
def step(name, status, evidence_lines):
    print(f"\nSTEP {name}: {status}")
    for ln in evidence_lines:
        print(f"  {ln}")
    return status


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir")
    ap.add_argument("--gate-dir", default=DEFAULT_GATE_DIR)
    ap.add_argument("--verdicts", default="verdicts.json")
    ap.add_argument("--slips", default="slips.json")
    ap.add_argument("--booking", default="booking.json")
    ap.add_argument("--codes", default="codes.json")
    ap.add_argument("--register", default=None)
    ap.add_argument("--suite-result", default=None,
                    help="recorded suite result file, keyed by "
                         "board+code hash (default: "
                         "<gate-dir>/suite_result.json)")
    ap.add_argument("--force-suite", action="store_true",
                    help="re-run the suite even when a recorded result "
                         "matches the board+code hash")
    ap.add_argument("--final-board", action="store_true",
                    help="also judge final artefacts: Arbiter lock, "
                         "booking reload, postbooking, report codes, "
                         "support composition and exact-head suite. "
                         "Runs anyway when final artefacts exist")
    ap.add_argument("--claim-proper-board", action="store_true",
                    help="the caller claims a proper board, so the "
                         "final-artefact gate is mandatory and a "
                         "skip is a failure")
    ap.add_argument("--final-stage", default="pre_delivery",
                    choices=("pre_delivery", "delivered", "scored"))
    ap.add_argument("--expected-head", default=None)
    ap.add_argument("--delivery", default=None)
    ap.add_argument("--scoring", default=None)
    args = ap.parse_args()

    run = os.path.abspath(args.run_dir)
    gate = os.path.abspath(args.gate_dir)
    verdicts_p = os.path.join(run, args.verdicts)
    slips_p = os.path.join(run, args.slips)
    booking_p = os.path.join(run, args.booking)
    codes_p = os.path.join(run, args.codes)
    events_p = os.path.join(run, "events.json")
    validator = os.path.join(gate, "validate_board.py")
    checklist = os.path.join(gate, "run_checklist.py")
    suite_gate = suite_gate_dir(gate)
    suite = os.path.join(suite_gate, "tests", "run_tests.py")

    print(f"acceptance.py — run folder: {run}")
    print(f"gate dir: {gate}")
    results = {}

    # 1. presence
    ev, ok = [], True
    for label, p, required in (
            ("verdicts", verdicts_p, True), ("slips", slips_p, True),
            ("events", events_p, True), ("booking", booking_p, False),
            ("codes", codes_p, False),
            ("report", os.path.join(run, "report.html"), False),
            ("checklist", os.path.join(run, "checklist.json"), False)):
        present = os.path.exists(p)
        ev.append(f"{label}: {'present' if present else 'MISSING'} — {p}")
        if required and not present:
            ok = False
    results["presence"] = step("1/7 presence", "PASS" if ok else "FAIL", ev)

    # 2. regression suite -- recorded result reused by board+code hash
    # (Batch I2); a timeout is a real FAIL with a named cause.
    suite_result_path = args.suite_result or os.path.join(
        gate, "suite_result.json")
    board_hash = board_code_hash(
        run, suite_gate,
        [args.verdicts, args.slips, args.booking, args.codes])
    recorded = None if args.force_suite else load_recorded_suite_result(
        suite_result_path, board_hash)
    if recorded is not None:
        ev = [f"reused recorded suite result: {suite_result_path}",
              f"board+code hash: {board_hash}",
              f"recorded at: {recorded.get('recorded_at_utc')}",
              f"exit: {recorded.get('exit_code')}",
              f"observed: {recorded.get('ran_line') or '(no Ran line)'}",
              f"result line: {recorded.get('result_line') or '(none)'}"]
        if recorded.get("cause"):
            ev.append(f"cause: {recorded['cause']}")
        results["suite"] = step("2/7 suite", recorded["status"], ev)
    elif os.path.exists(suite):
        load_ok, load_now = wait_for_load()
        if not load_ok:
            results["suite"] = step(
                "2/7 suite", "FAIL",
                [f"box load {load_now:.1f} stayed over 8 for "
                 f"{SUITE_QUEUE_TIMEOUT_S}s; the suite was not started, "
                 "so its execution cap was not burned on "
                 "contention (re-run once the box is free)"])
        else:
            rc, out, err, timeout_kind = run_suite_cmd(
                [sys.executable, suite])
            combined = out + "\n" + err
            ran_line, res_line = parse_suite_result(combined)
            cause = None
            if rc == 124 and timeout_kind == "queue":
                cause = (f"suite queue timeout after "
                         f"{SUITE_QUEUE_TIMEOUT_S}s -- the suite never "
                         "started because another suite held the lock; "
                         "this is a failure, not a neutral record "
                         "(re-run with --force-suite once the box is free)")
            elif rc == 124:
                cause = (f"suite timeout after {SUITE_TIMEOUT_S}s of "
                         "execution -- the suite started and did not "
                         "finish; this is a failure, not a neutral record "
                         "(re-run with --force-suite once the cause is "
                         "fixed)")
            status = "PASS" if rc == 0 else "FAIL"
            try:
                record_suite_result(suite_result_path, board_hash, status, rc,
                                    cause=cause, ran_line=ran_line,
                                    result_line=res_line)
                recorded_note = f"result recorded: {suite_result_path}"
            except Exception as e:
                recorded_note = f"could not record suite result: {e}"
            ev = [f"command: {sys.executable} {suite}",
                  f"board+code hash: {board_hash}",
                  recorded_note,
                  f"exit: {rc}",
                  f"expected: exit 0 and an OK result line",
                  f"observed: {(ran_line if ran_line else '(no Ran line)')}",
                  f"result line: {(res_line if res_line else '(none)')}",]
            if cause:
                ev.append(f"cause: {cause}")
            results["suite"] = step("2/7 suite", status, ev)
    else:
        results["suite"] = step("2/7 suite", "FAIL",
                                [f"suite not found: {suite}"])

    # 3. validator on the real board
    if os.path.exists(validator) and os.path.exists(verdicts_p):
        cmd = [sys.executable, validator, verdicts_p]
        if os.path.exists(slips_p):
            cmd += ["--slips", slips_p]
        if os.path.exists(events_p):
            cmd += ["--events", events_p]
        rc, out, err = run_cmd(cmd, timeout=VALIDATOR_TIMEOUT_S)
        summary = [ln for ln in out.splitlines()
                   if ln.startswith("validate_board:")]
        result_ln = [ln for ln in out.splitlines()
                     if ln.startswith("RESULT:")]
        ev = [f"command: {' '.join(cmd)}",
              f"exit: {rc} (expected 0 for a shippable board)",
              f"observed: {(summary[0] if summary else '(no summary line)')}",
              f"result: {(result_ln[0] if result_ln else '(no RESULT line)')}"]
        results["validator-real"] = step(
            "3/7 validator-real", "PASS" if rc == 0 else "FAIL", ev)
    else:
        results["validator-real"] = step(
            "3/7 validator-real", "FAIL",
            [f"validator or verdicts file missing: {validator}, {verdicts_p}"])

    # 4. mutant-red (prove the gate can go red)
    # Patch A3-4: pre-flight temp-space check — the mutant + checklist
    # steps copy ~170 MB of run artifacts into the temp dir.
    _tmp_ok, _tmp_free, _tmp_root, _tmp_fell_back = resolve_temp_root(run)
    if not _tmp_ok:
        results["mutant-red"] = step(
            "4/7 mutant-red", "FAIL",
            [f"no temp root has room: best {_tmp_free} MB free "
             f"(need >= {temp_needed_mb(run)} MB for the whole "
             "run folder copy); system temp and the "
             "fallback beside the run folder are both short",
             "remedy: free space, or re-run with TMPDIR pointed at a "
             "large filesystem"])
    else:
        try:
            with tempfile.TemporaryDirectory(prefix="acceptance_mutant_", dir=_tmp_root) as td:
                info = build_mutant_board(verdicts_p, slips_p, td)
                m_verdicts = os.path.join(td, "verdicts_mutant.json")
                m_slips = os.path.join(td, "slips_mutant.json")
                cmd = [sys.executable, validator, m_verdicts,
                       "--slips", m_slips]
                if os.path.exists(events_p):
                    cmd += ["--events", events_p]
                rc, out, err = run_cmd(cmd, timeout=VALIDATOR_TIMEOUT_S)
                summary = [ln for ln in out.splitlines()
                           if ln.startswith("validate_board:")]
                result_ln = [ln for ln in out.splitlines()
                             if ln.startswith("RESULT:")]
                has_r25 = "R25" in out
                has_r17 = "R17" in out
                ev = ["mutant board built in a temp dir (synthetic fixture; "
                      "run folder untouched)",
                      f"DNB mutant: {info['dnb']['fixture']} — raw_edge "
                      f"{info['dnb']['old_raw_edge']} -> "
                      f"{info['dnb']['mutant_raw_edge']} (banned not-lose edge; "
                      f"EV edge {info['dnb']['ev_edge']})",
                      f"Under mutant: {info['under']['fixture']} — "
                      f"{info['under']['old_market']} "
                      f"{info['under']['old_outcome']} -> Over/Under Under 2.5",
                      f"validator exit: {rc} (required: 1)",
                      f"observed: {(summary[0] if summary else '(no summary line)')}",
                      f"result: {(result_ln[0] if result_ln else '(no RESULT line)')} "
                      "(required: RESULT: FAIL)",
                      f"R25 finding present: {has_r25} (required: True)",
                      f"R17 finding present: {has_r17} (required: True)"]
                # Patch A3-3: restriction mutants, opportunistic.
                _events = events_p if os.path.exists(events_p) else None
                extra_ok = True
                try:
                    r11 = build_r11_mutant(verdicts_p, td)
                    rc11, out11 = run_validator(
                        validator,
                        os.path.join(td, "verdicts_mutant_r11.json"),
                        slips_p, _events)
                    killed11 = rc11 == 1 and "R11" in out11
                    ev.append(f"R11 mutant: duplicate eventId "
                              f"{r11['eventId']} — "
                              f"{'KILLED' if killed11 else 'SURVIVED'} "
                              f"(validator exit {rc11})")
                    extra_ok = extra_ok and killed11
                except Exception as e:
                    ev.append(f"R11 mutant: construction failed: {e}")
                    extra_ok = False
                try:
                    r21, mode = build_r21_mutant(verdicts_p, slips_p, td)
                    if r21 is None:
                        ev.append("R21 mutant: UNCOVERED — no coded NO_BET "
                                  "and no in-slip SELECTION on this board")
                    else:
                        rc21, out21 = run_validator(
                            validator,
                            os.path.join(td, "verdicts_mutant_r21.json"),
                            slips_p, _events)
                        killed21 = rc21 == 1 and "R21" in out21
                        ev.append(f"R21 mutant ({mode}): "
                                  f"{r21['fixture']} — "
                                  f"{'KILLED' if killed21 else 'SURVIVED'} "
                                  f"(validator exit {rc21})")
                        extra_ok = extra_ok and killed21
                except Exception as e:
                    ev.append(f"R21 mutant: construction failed: {e}")
                    extra_ok = False
                ok = rc == 1 and result_ln and "FAIL" in result_ln[0] \
                    and has_r25 and has_r17 and extra_ok
                results["mutant-red"] = step(
                    "4/7 mutant-red", "PASS" if ok else "FAIL", ev)
        except Exception as e:
            results["mutant-red"] = step(
                "4/7 mutant-red", "FAIL", [f"mutant construction failed: {e}"])

    # 5. checklist --final on a temp copy of the run folder
    if not _tmp_ok:
        results["checklist-final"] = step(
            "5/7 checklist-final", "FAIL",
            [f"no temp root has room: best {_tmp_free} MB free "
             f"(need >= {temp_needed_mb(run)} MB for the whole "
             "run folder copy); not copying run "
             "artifacts into a short temp dir"])
    elif os.path.exists(checklist):
        try:
            with tempfile.TemporaryDirectory(prefix="acceptance_checklist_", dir=_tmp_root) as td:
                # Patch A3-5: run_checklist.py derives run_date from the
                # folder basename (run_checklist.py:840) and refuses to
                # write a manifest for a non-date basename, which made
                # rep-calib WARN on every acceptance run. The temp copy
                # therefore lives in a subdir named with the run date
                # (from the run folder basename when it is a date, else
                # today). The run folder itself is never written to.
                run_date = os.path.basename(run)
                try:
                    datetime.datetime.strptime(run_date, "%Y-%m-%d")
                except ValueError:
                    run_date = datetime.date.today().isoformat()
                cdir = os.path.join(td, run_date)
                os.makedirs(cdir)
                # Copy the whole run folder: run_checklist reads far
                # more than the board files (preview search, stage
                # results, delivery records), so an 8-file copy fails
                # checks the real folder passes. The copy skips files
                # renamed away mid-copy and keeps file times, so
                # delivery jobs bound to the codes time stay fresh.
                skipped = copy_run_folder(run, cdir)
                cmd = [sys.executable, checklist, cdir,
                       "--verdicts", args.verdicts,
                       "--slips", args.slips, "--final"]
                if os.path.exists(os.path.join(cdir, args.booking)):
                    cmd += ["--booking", args.booking]
                if os.path.exists(os.path.join(cdir, args.codes)):
                    cmd += ["--codes", args.codes]
                cmd += checklist_extra_args(cdir, run_date)
                rc, out, err = run_cmd(cmd, timeout=CHECKLIST_TIMEOUT_S)
                counts = None
                problems = []
                cpath = os.path.join(cdir, "checklist.json")
                if os.path.exists(cpath):
                    try:
                        cdata = json.load(open(cpath, encoding="utf-8"))
                        items = cdata if isinstance(cdata, list) else \
                            cdata.get("items", [])
                        from collections import Counter
                        counts = dict(Counter(
                            i.get("status") for i in items
                            if isinstance(i, dict)))
                        problems = checklist_problem_lines(items)
                    except Exception as e:
                        counts = f"unparseable: {e}"
                ev = [f"command: {' '.join(cmd)}",
                      "note: run against a temp copy; the run folder is untouched",
                      f"exit: {rc} (expected 0)",
                      f"checklist.json counts: {counts}"]
                if skipped:
                    ev.append(f"copy skipped {len(skipped)} vanished "
                              f"file(s): {skipped[:5]}")
                ev += problems
                if rc != 0 and not problems:
                    tail = [ln for ln in (out + err).splitlines()
                            if ln.strip()][-5:]
                    ev += [f"checklist output: {ln}" for ln in tail]
                results["checklist-final"] = step(
                    "5/7 checklist-final", "PASS" if rc == 0 else "FAIL", ev)
        except Exception as e:
            results["checklist-final"] = step(
                "5/7 checklist-final", "FAIL", [f"checklist run failed: {e}"])
    else:
        results["checklist-final"] = step(
            "5/7 checklist-final", "FAIL", [f"checklist not found: {checklist}"])

    # 6. ledger / manifest — advisory only, never FAILs
    # Build review M1 (1 Dec 2026): the old paths were wrong — the ledger
    # lives at the hidden_files default (delivery_ledger.DEFAULT_LEDGER_PATH),
    # not in the run folder, and the manifest is <run>/manifest.json (written
    # by run_checklist.py), not <run>/run_manifest.json. The old check always
    # reported both as MISSING even though both modules were built and live.
    ev = []
    ledger_default = os.path.expanduser(
        "~/workspace/goals/daily-oracle-report-pipeline/"
        "hidden_files/delivery_ledger.json")
    for label, p in (
            ("delivery ledger (import item 1)", ledger_default),
            ("run manifest (import item 2)",
             os.path.join(run, "manifest.json")),
            ("results.json (scored results, from day 2)",
             os.path.join(run, "results.json"))):
        present = os.path.exists(p)
        ev.append(f"{label}: {'present' if present else 'not present at ' + p + '; advisory only'}")
    results["ledger-manifest"] = step("6/7 ledger/manifest", "SKIP", ev)
    try:
        import importlib.util as _ilu
        _spec = _ilu.spec_from_file_location(
            "gate_consumption_ledger",
            os.path.join(gate, "consumption_ledger.py"))
        if _spec is None or _spec.loader is None:
            raise ImportError("consumption_ledger.py missing in gate dir")
        _cl = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_cl)
        _payload, _problems = _cl.write_broad_ledger(
            gate, out_path=os.path.join(run, "consumption_ledger.json"))
        _ev = [_cl.broad_summary_line(_payload, _problems)]
        _ev += [str(x) for x in _problems[:10]]
        results["consumption-ledger"] = step(
            "6b/7 consumption ledger",
            "PASS" if not _problems else "FAIL", _ev)
    except Exception as exc:
        results["consumption-ledger"] = step(
            "6b/7 consumption ledger", "FAIL",
            [f"consumption ledger failed: {exc}"])

    # 7. register (only when --register is given)
    if args.register:
        entries, errors = parse_register(args.register)
        ev = [f"register: {args.register}",
              f"entries parsed: {len(entries)}",
              f"errors: {len(errors)}"]
        ev += [f"  {e}" for e in errors[:10]]
        if len(errors) > 10:
            ev.append(f"  ... and {len(errors) - 10} more")
        results["register"] = step(
            "7/7 register", "PASS" if not errors else "FAIL", ev)
    else:
        results["register"] = step("7/7 register", "SKIP",
                                   ["--register not given; register not checked"])

    # 8. final artefacts. Early acceptance before booking may skip
    # with no proper-board claim. Final artefacts on disk, an
    # explicit flag, or a proper-board claim all require the gate,
    # so the invocation path cannot be forgotten by the caller.
    _artefacts = set(os.listdir(run)) if os.path.isdir(run) else set()
    if final_board_required(
            claim_proper_board=args.claim_proper_board,
            final_board=args.final_board,
            artefact_names=_artefacts):
        try:
            import importlib.util as _ilu
            _spec = _ilu.spec_from_file_location(
                "board_acceptance_gate",
                os.path.join(gate, "board_acceptance_gate.py"))
            if _spec is None or _spec.loader is None:
                raise ImportError("board_acceptance_gate.py missing")
            _gate = _ilu.module_from_spec(_spec)
            _spec.loader.exec_module(_gate)
            _result = _gate.assess_run_dir(
                run, stage=args.final_stage,
                expected_head=args.expected_head,
                delivery_path=args.delivery, scoring_path=args.scoring)
            _ev = ["matrix: %s" % _result["matrix"],
                   "metrics: %s" % _result["metrics"]]
            _ev += _result["failures"]
            _ev += ["warning: %s" % x for x in _result["warnings"]]
            results["final-board"] = step(
                "8/8 final-board",
                "PASS" if _result["passed"] else "FAIL", _ev)
        except Exception as exc:
            results["final-board"] = step(
                "8/8 final-board", "FAIL",
                ["final-board gate failed to run: %s" % exc])
    else:
        results["final-board"] = step(
            "8/8 final-board", "SKIP",
            ["no final artefacts and no proper-board claim; "
             "no proper board is proven"])

    blocking = ("presence", "suite", "validator-real", "mutant-red",
                "checklist-final", "consumption-ledger", "register",
                "final-board")
    print("\n--- summary ---")
    for k, v in results.items():
        print(f"  {k}: {v}")
    failed = [k for k in blocking
              if k in results and results[k] == "FAIL"]
    if failed:
        print(f"\nACCEPTANCE: FAIL — failing steps: {', '.join(failed)}")
        return 1
    print("\nACCEPTANCE: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
