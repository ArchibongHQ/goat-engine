#!/usr/bin/env python3
"""Stuck -> research -> propose driver for the Karpathy Loop (Slice 4, #6).

Runs the research-trigger path on a schedule (via cron) instead of by
hand, using ONLY the landed library modules -- no edits to them:

  experiment log  -> stuck_detector.detect_stuck_components
                  -> research_trigger.run_research (canned backend, below)
                  -> research_trigger.synthesize_candidate
                  -> h7_bridge.propose_from_research
                  -> proposals/H7-RTnn.json (STAGED_FOR_REVIEW, never landed)

Usage:
  python3 run_trigger.py [--check-only] [--db PATH] [--log PATH]
                         [--refutations PATH] [--proposals-dir DIR]
                         [--pin PATH] [--window-id ID]
                         [--candidate FILE]

  --check-only     Run stuck detection only. Stage nothing, write nothing.
  --db PATH        Optional read-only cross-check: open the Loop DB with a
                   read-only SQLite connection and report its pick_grades
                   row count. Informational ONLY -- detection reads the
                   experiment log, never the DB (stuck_detector.py takes
                   log + refutations only, by design). A missing or
                   unreadable DB warns and the run continues.
  --log PATH       Experiment log (JSONL). Default: experiment_log.jsonl
                   next to this driver.
  --refutations PATH  refutations.json. Default: fixtures/refutations.json
                   next to this driver. A missing file means no T3.
  --proposals-dir DIR  Where staged proposals are written.
                   Default: proposals/ next to this driver.
  --pin PATH       evaluator_pin.json, read for the REAL evaluator version
                   and gate minN (never hardcoded as a claim about the
                   live evaluator). Default: evaluator_pin.json next to
                   this driver.
  --window-id ID   window_id stamped on staged proposals. Default:
                   trigger-run-YYYY-MM-DD (WAT date).
  --candidate FILE Agent-supplied research candidate (JSON) for a stuck
                   family with no worked candidate (see below). The file
                   must be a full candidate dict (all fields in
                   research_trigger.REQUIRED_CANDIDATE_FIELDS); it is
                   re-validated here and emitted through h7_bridge only.
                   Without it, such families are reported, not staged.

What this driver NEVER does (program.md SS1.5.1 / SS1.12)
---------------------------------------------------------
* It never scores, keeps, discards, or grades anything, and never writes
  to the experiment log, the DB, the evaluator, program.md, or any live
  engine file. Its only write is a new proposals/H7-RTnn.json with
  status STAGED_FOR_REVIEW. A staged proposal is a queue entry for the
  weekly review -- it is never landed by this driver or by the Loop.
* It never invents research. research_trigger.synthesize_candidate does
  NOT invent the kind / transform / expectation / falsifier -- the caller
  supplies them -- and run_research needs an injected search backend
  (the module itself has no network code). This driver therefore stages
  a full proposal ONLY for the two families with a worked candidate
  carried over verbatim from the 4 Dec demo (demo.py): temperature
  (conditional_temperature) and band_temperature (drop). Their findings
  are the demo's canned findings -- real calibration literature, no
  invented papers -- and the candidate text is the demo's worked text.
  For any OTHER stuck family the driver prints the research brief's
  questions and reports "needs researcher judgement": the cron agent
  does the live web research, writes the candidate JSON, and re-runs
  this driver with --candidate to stage it. Inventing a candidate for
  an unworked family would be the autonomous proposer (#7), not this
  driver, and must not be smuggled in here.
* It never stages the same trigger twice. Before writing, it scans
  proposals/ for an existing proposal with the same
  research_candidate_id + trigger condition; if one exists (e.g.
  H7-RT01 for temperature/T1) the trigger is reported as already
  staged and skipped, with a NOTE if the parent list has grown since
  the proposal was staged (parents grow as the log grows; they are
  not part of the dedup key, or the merged log would duplicate
  H7-RT01).

Exit codes: 0 = success, including "not stuck, nothing to do",
already-staged, and needs-researcher. 1 = usage error. 2 = real error
(unreadable log/pin, invalid candidate, H7 rejection of a --candidate).

Idempotency: re-running a full run on an unchanged log stages nothing
new (every firing trigger is either already staged or needs a
researcher), so a weekly cron cannot spam duplicate proposals.
"""
import argparse
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import h7_bridge
import research_trigger as rt
import stuck_detector as sd
import transforms

DEFAULT_EVALUATOR_VERSION = "evaluator-v1.0.5-2026-12-06"
DEFAULT_GATE_MIN_N = 300
WAT = timezone(timedelta(hours=1))  # Africa/Lagos, UTC+1, no DST


def _today_wat() -> str:
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("Africa/Lagos")).date().isoformat()
    except Exception:
        return datetime.now(WAT).date().isoformat()


# --- Canned research backend (verbatim from the 4 Dec demo, demo.py) -----
# Real calibration literature only; no invented papers, no invented ids.
# Used ONLY for the two worked-candidate families below. The module
# under test (research_trigger.py) never sees the difference between
# this backend and a live web search, because the backend is injected.
MOCK_FINDINGS = {
    "temperature": [
        {
            "title": "On Calibration of Modern Neural Networks",
            "source": "Guo et al. 2017, temperature scaling",
            "claim": "A single global temperature T applied to logits "
                     "is often enough to calibrate a model, but the "
                     "paper's reliability diagrams show miscalibration "
                     "varies by confidence -- a single T is a compromise "
                     "across regimes, not a per-regime optimum.",
            "applies_why": "The Loop's global T helps on 2 Dec and hurts "
                           "on 3 Dec, which is exactly the signature of a "
                           "single T being a compromise across two "
                           "different calibration regimes (overconfident "
                           "one day, under-claiming the next).",
            "identifier": "Guo et al. 2017",
        },
        {
            "title": "Probabilistic Outputs for Support Vector Machines",
            "source": "Platt 1999, Platt scaling",
            "claim": "A fitted sigmoid map (two parameters) recalibrates "
                     "a classifier's scores; the map is fitted on held-out "
                     "data, never on the data being scored.",
            "applies_why": "A two-parameter map is the simplest step past "
                           "a single temperature, and its fitting discipline "
                           "(fit on scored days, apply to the next day) is "
                           "the discipline the conditional-temperature "
                           "candidate must follow.",
            "identifier": "Platt 1999",
        },
        {
            "title": "Transforming Classifier Scores into Accurate "
                     "Multiclass Probability Estimates",
            "source": "Zadrozny & Elkan 2002, isotonic regression",
            "claim": "A non-parametric, monotone map fitted on calibration "
                     "data can capture calibration shapes a single "
                     "temperature cannot (e.g. overconfident in one region, "
                     "under-confident in another).",
            "applies_why": "If the miscalibration changes sign across "
                           "days, a monotone map fitted on the trailing "
                           "scored days is the shape that can express it; "
                           "a single T cannot.",
            "identifier": "Zadrozny & Elkan 2002",
        },
    ],
    "band_temperature": [
        {
            "title": "On Calibration of Modern Neural Networks",
            "source": "Guo et al. 2017, reliability diagrams",
            "claim": "Calibration is assessed by binning predictions by "
                     "CLAIMED CONFIDENCE, not by an external feature such "
                     "as the odds. A binning by odds is a different "
                     "partition and need not track the calibration error.",
            "applies_why": "The Loop's band is an odds band, not a "
                           "confidence bin. The H7-P03 refutation -- the "
                           "miscalibration is spread across bands -- is "
                           "what this predicts: binning by odds does not "
                           "isolate the miscalibration.",
            "identifier": "Guo et al. 2017",
        },
        {
            "title": "Karpathy Loop Phase 2 Window 1 report (the Loop's own record)",
            "source": "Window 1 report, H7-P03 refuted as stated",
            "claim": "Banded softening (H7-P03) is refuted as stated: "
                     "overconfidence is spread across odds bands, not "
                     "concentrated under 1.30; do not re-run without a "
                     "new diagnosis.",
            "applies_why": "This is the Loop's own evidence that the band "
                           "family has no mechanism -- the research step's "
                           "job is to confirm it from the literature "
                           "(Guo's reliability diagrams) and turn it into "
                           "a drop, not to re-propose a band variant.",
            "identifier": "WINDOW1_REPORT.md, 3 Dec 2026",
        },
    ],
}


def _canned_search_backend(question: str) -> list[dict]:
    q = question.lower()
    if "band" in q:
        return list(MOCK_FINDINGS["band_temperature"])
    if "temperature" in q or "calibration" in q:
        return list(MOCK_FINDINGS["temperature"])
    return []


# --- Worked candidates (verbatim from the 4 Dec demo, demo.py) ------------
# The researcher's judgement, shaped and validated by the module -- the
# module does not invent these. Only these two families have one.
WORKED_CANDIDATES = {
    "temperature": {
        "kind": "transform",
        "transform": {
            "name": "conditional_temperature",
            "params": {"k": 1.0, "trailing_days": 2},
            "definition": (
                "Compute the trailing calibration gap g = (mean claimed "
                "confidence - realised hit rate) over the trailing 2 "
                "scored days; apply temperature T = 1 + k*g to the model "
                "probability (soften when g > 0, i.e. overconfident; "
                "sharpen when g < 0, i.e. under-claiming). The gap is a "
                "train-side statistic computed by the maker from scored "
                "days, never from the held-out outcome being scored."
            ),
            "allow_listed": False,
        },
        "expectation": (
            "Log-loss falls versus the global T=1.5 soften on the "
            "cumulative held-out set, because the temperature now matches "
            "the day's calibration regime instead of fighting it; "
            "specifically it should not repeat the 3 Dec harm (+0.0441) "
            "while keeping most of the 2 Dec benefit (-0.0246). Roughly: "
            "delta at least -0.010 on the cumulative set."
        ),
        "falsifier": (
            "If the conditional temperature does not beat the global "
            "T=1.5 on the cumulative set (delta_logloss >= -0.005, or "
            "its CI includes zero at n>=300 while the global soften's "
            "does not), discard it -- the regime effect is not "
            "exploitable this way."
        ),
    },
    "band_temperature": {
        "kind": "drop",
        "transform": {
            "name": "drop_band_temperature",
            "params": {},
            "definition": (
                "Remove the band_temperature family from future "
                "calibration sweeps; redirect its window budget to the "
                "shrink family (which improves log-loss on both scored "
                "days). No new transform is proposed — the finding is "
                "that the family has no mechanism. No allow-list change "
                "is needed (a drop removes a sweep direction, it does "
                "not add a transform)."
            ),
            # Review fix (6 Dec 2026, red-team INFORMATIONAL): this was
            # True for 'drop_band_temperature', a name that is no transform
            # — unverified metadata a reviewer could misread as a safety
            # verdict. A drop names no transform, so allow_listed is False.
            "allow_listed": False,
        },
        "expectation": (
            "Window budget stops being spent on a refuted family: no "
            "further noise discards from band variants; the shrink "
            "family (the only family that improves on both days) gets "
            "the budget instead. This is a negative result — its value "
            "is measured in budget saved, not in log-loss moved."
        ),
        "falsifier": (
            "If a new diagnosis gives a positive reason to re-test a "
            "band variant — e.g. a within-day band split showing a band "
            "effect on a single scored day — re-open the family."
        ),
    },
}


def read_pin(pin_path: Path) -> tuple[str, int]:
    """Read evaluator version + gate minN from evaluator_pin.json.

    Review fix (6 Dec 2026, red-team MEDIUM): a missing pin used to fall
    back silently to a hardcoded (and stale) version with only a stderr
    warning, and staged proposals were then stamped with the superseded
    version. A missing pin is now a loud failure (main() returns exit 2):
    the pin should exist, and stamping proposals with a fallback version
    is worse than not running. A pin present but missing individual keys
    still falls back per-key, with a warning.
    """
    if not pin_path.exists():
        raise FileNotFoundError(
            f"pin file not found: {pin_path} — the trigger needs the live "
            f"pin; refusing to stamp proposals with a fallback version")
    with open(pin_path, encoding="utf-8") as fh:
        pin = json.load(fh)
    if "evaluator_version" not in pin:
        print(f"warning: pin {pin_path} has no evaluator_version — using "
              f"{DEFAULT_EVALUATOR_VERSION} as fallback",
              file=sys.stderr)
    version = pin.get("evaluator_version", DEFAULT_EVALUATOR_VERSION)
    gate = pin.get("gate", {}).get("min_n_decisive", DEFAULT_GATE_MIN_N)
    return version, int(gate)


def db_cross_check(db_path: str) -> str:
    """Read-only DB cross-check. Informational only; never drives a decision.

    Opens the DB with a read-only SQLite URI (mode=ro) and counts
    pick_grades rows. Any failure is a warning, never fatal: detection
    is log-only by design and does not need the DB.
    """
    p = Path(db_path)
    if not p.exists():
        return f"DB cross-check: {db_path} not found (skipped; detection is log-only)"
    try:
        uri = f"file:{p}?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=10)
        try:
            n = con.execute("SELECT COUNT(*) FROM pick_grades").fetchone()[0]
        finally:
            con.close()
        return f"DB cross-check: {p} opened read-only, pick_grades={n} rows (informational only)"
    except Exception as exc:  # noqa: BLE001 -- report, never fail the run
        return f"DB cross-check: {db_path} unreadable ({exc}); skipped, detection is log-only"


def _existing_proposal_ids(proposals_dir: Path) -> list[int]:
    ids = []
    if not proposals_dir.exists():
        return ids
    for f in proposals_dir.glob("H7-RT*.json"):
        m = re.fullmatch(r"H7-RT(\d+)\.json", f.name)
        if m:
            ids.append(int(m.group(1)))
    return ids


def already_staged(proposals_dir: Path, candidate_id: str, trigger: dict) -> str | None:
    """Return the id of an existing proposal for this candidate+condition, or None.

    Same trigger = same research_candidate_id + same condition. The
    parent list is deliberately NOT part of the key: parents grow as
    the log grows (on the merged 36-entry log the temperature/T1
    parents are P2-202 + six Phase-1 experiments, while H7-RT01 was
    staged with parents P2-202/P2-102 alone), so keying on parents
    would stage a duplicate of the same candidate. A re-fire with
    different parents is the SAME candidate re-confirmed, not a new
    proposal -- the caller prints a NOTE with the new parents so the
    review sees the fresh evidence. A genuinely different candidate
    (different candidate_id) for the same family still stages.
    """
    if not proposals_dir.exists():
        return None
    for f in sorted(proposals_dir.glob("H7-RT*.json")):
        try:
            prop = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            # Review fix (6 Dec 2026, red-team MEDIUM): an unreadable
            # proposal used to be silently skipped, so the dedup key missed
            # and the next run staged a DUPLICATE under a new id — the dedup
            # defeated by the corruption it is supposed to survive. An
            # unreadable file is now a loud dedup-blocker: the run stops
            # (main() returns exit 2) until an operator repairs or removes
            # the file. Never stage a possible duplicate.
            print(f"error: unreadable proposal {f} ({exc}) — dedup blocked; "
                  f"repair or remove the file before the trigger runs",
                  file=sys.stderr)
            raise ValueError(f"unreadable proposal blocks dedup: {f}") from exc
        if prop.get("research_candidate_id") != candidate_id:
            continue
        ev = prop.get("evidence", {})
        if ev.get("trigger_condition") != trigger.get("condition"):
            continue
        return prop.get("id")
    return None


def _proposal_parents(proposals_dir: Path, proposal_id: str) -> list:
    try:
        prop = json.loads((proposals_dir / f"{proposal_id}.json").read_text(encoding="utf-8"))
        return list(prop.get("parent_experiment_ids", []))
    except (ValueError, OSError):
        return []


def next_proposal_id(proposals_dir: Path) -> str:
    ids = _existing_proposal_ids(proposals_dir)
    return f"H7-RT{max(ids) + 1:02d}" if ids else "H7-RT01"


def _note_parent_drift(proposals_dir: Path, proposal_id: str, trigger: dict) -> None:
    """Print a NOTE when a re-fired trigger has new parents vs the staged proposal."""
    old_parents = sorted(_proposal_parents(proposals_dir, proposal_id))
    new_parents = sorted(trigger.get("parent_experiment_ids", []))
    if old_parents != new_parents:
        print(f"    NOTE: {proposal_id} was staged with parents {old_parents}; "
              f"this run's trigger has parents {new_parents} -- same "
              f"candidate re-confirmed on a larger log, no new proposal.")


def stage_candidate(candidate: dict, trigger: dict, proposals_dir: Path,
                    window_id: str, evaluator_version: str,
                    gate_min_n: int) -> tuple[str | None, dict | None]:
    """Validate + bridge + write one proposal. Returns (path, rejection)."""
    proposal_id = next_proposal_id(proposals_dir)
    # Review fix (6 Dec 2026, red-team INFORMATIONAL): an allow_listed True
    # claim must name a transform that is actually allow-listed. This check
    # lives here (the driver) because research_trigger and h7_bridge are
    # H4-audited to stdlib-only / sibling-only imports and cannot import
    # transforms themselves. A drop/defer claiming True is already rejected
    # by validate_candidate; this catches a transform-kind candidate
    # claiming True for a name that is not listed.
    t = candidate.get("transform") or {}
    if t.get("allow_listed") is True and t.get("name") not in transforms.ALLOWED_TRANSFORMS:
        return None, {"id": proposal_id, "reason": "validation_failed",
                      "detail": (f"candidate claims allow_listed True for "
                                 f"transform {t.get('name')!r}, which is not "
                                 f"in ALLOWED_TRANSFORMS"),
                      "candidate_id": candidate.get("id")}
    proposal, rejection = h7_bridge.propose_from_research(
        candidate, proposal_id, window_id, evaluator_version, gate_min_n)
    if rejection is not None:
        return None, rejection
    proposals_dir.mkdir(parents=True, exist_ok=True)
    target = proposals_dir / f"{proposal['id']}.json"
    # Review fix (6 Dec 2026, red-team MEDIUM): the write used to be a
    # direct write_text after an exists() check — two overlapping runs could
    # claim the same H7-RTnn id (loser overwrote the winner), and a kill
    # mid-write left a truncated proposal. The id is now claimed atomically:
    # write a temp file, fsync, then hard-link it into place — os.link
    # fails with FileExistsError when the target already exists, so the
    # claim is exclusive and the publish is atomic.
    tmp = proposals_dir / f".{proposal['id']}.tmp-{os.getpid()}"
    tmp.write_text(json.dumps(proposal, indent=2) + "\n", encoding="utf-8")
    try:
        os.link(tmp, target)
    except FileExistsError:
        tmp.unlink(missing_ok=True)
        return None, {"id": proposal_id, "reason": "id_collision",
                      "detail": f"{target} already exists",
                      "candidate_id": candidate.get("id")}
    tmp.unlink(missing_ok=True)
    return str(target), None


def summarise(triggers, staged, skipped, needs_researcher, n_entries,
              n_current, gate_met, db_note, check_only=False) -> str:
    """One plain-English paragraph: stuck? which trigger? proposal or none?

    In check-only mode nothing was staged by design, so the paragraph
    reports the triggers only and never claims a family "has no worked
    candidate" or "was already staged" -- staging was not attempted.
    """
    if check_only:
        if not triggers:
            base = (f"Check-only run: the Loop is not stuck -- no T1, T2 "
                    f"or T3 trigger in {n_entries} experiment-log entries "
                    f"(current held-out n={n_current}, gate "
                    f"{'met' if gate_met else 'not met'}); nothing was "
                    f"staged because this was a detection-only run.")
        else:
            bits = [f"{t['family']} ({t['condition']})"
                    for t in triggers]
            base = (f"Check-only run: the Loop is stuck on "
                    + "; ".join(bits) +
                    f" in {n_entries} experiment-log entries "
                    f"(current held-out n={n_current}, gate "
                    f"{'met' if gate_met else 'not met'}); nothing was "
                    f"staged because this was a detection-only run.")
        if db_note:
            base += f" {db_note}."
        return base
    if not triggers:
        base = (f"The Loop is not stuck: the stuck detector found no "
                f"T1, T2 or T3 trigger in {n_entries} experiment-log entries "
                f"(current held-out n={n_current}, gate "
                f"{'met' if gate_met else 'not met'}), so there was nothing "
                f"to research and nothing was staged.")
    else:
        bits = []
        for t in triggers:
            fam, cond = t["family"], t["condition"]
            if fam in staged:
                bits.append(f"{fam} ({cond}) is stuck and its proposal "
                            f"{staged[fam]} is now staged for review")
            elif fam in skipped:
                bits.append(f"{fam} ({cond}) is stuck but its proposal "
                            f"{skipped[fam]} was already staged, so no "
                            f"duplicate was written")
            else:
                bits.append(f"{fam} ({cond}) is stuck but has no worked "
                            f"candidate yet, so nothing was staged for it "
                            f"and it needs researcher judgement")
        base = ("The Loop is stuck: " + "; ".join(bits) + ".")
    if db_note:
        base += f" {db_note}."
    return base


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Karpathy Loop research-trigger driver: stuck detection "
                    "-> research -> staged proposal (never landed).")
    ap.add_argument("--check-only", action="store_true",
                    help="Run stuck detection only; stage nothing.")
    ap.add_argument("--db", default=None,
                    help="Optional Loop DB path (read-only cross-check only).")
    ap.add_argument("--log", default=str(HERE / "experiment_log.jsonl"))
    ap.add_argument("--refutations",
                    default=str(HERE / "fixtures" / "refutations.json"))
    ap.add_argument("--proposals-dir", default=str(HERE / "proposals"))
    ap.add_argument("--pin", default=str(HERE / "evaluator_pin.json"))
    ap.add_argument("--window-id", default=None)
    ap.add_argument("--candidate", default=None,
                    help="Agent-supplied research-candidate JSON to stage "
                         "for a stuck family with no worked candidate.")
    args = ap.parse_args(argv)

    log_path = Path(args.log)
    ref_path = Path(args.refutations)
    proposals_dir = Path(args.proposals_dir)
    window_id = args.window_id or f"trigger-run-{_today_wat()}"

    try:
        entries = sd.load_experiment_log(log_path)
    except (OSError, ValueError) as exc:
        print(f"error: cannot load experiment log {log_path}: {exc}",
              file=sys.stderr)
        return 2
    try:
        refutations = sd.load_refutations(ref_path)
    except (OSError, ValueError) as exc:
        print(f"error: cannot load refutations {ref_path}: {exc}",
              file=sys.stderr)
        return 2
    try:
        evaluator_version, gate_min_n = read_pin(Path(args.pin))
    except (OSError, ValueError) as exc:
        print(f"error: cannot read pin {args.pin}: {exc}", file=sys.stderr)
        return 2

    db_note = db_cross_check(args.db) if args.db else ""
    if db_note:
        print(db_note)

    triggers = sd.detect_stuck_components(entries, refutations)
    n_current = max(
        (e.get("n_decisive") for e in entries
         if isinstance(e.get("n_decisive"), int)), default=0)
    gate_met = n_current >= gate_min_n
    print(f"log: {len(entries)} entries, refutations: {list(refutations)}")
    print(f"evaluator: {evaluator_version}, gate minN={gate_min_n}, "
          f"n_current={n_current}, gate_met={gate_met}")
    print(f"triggers fired: {len(triggers)}")
    for t in triggers:
        print(f"  {t['family']} [{t['condition']}] "
              f"parents={t['parent_experiment_ids']} "
              f"n_current={t['n_current']} gate_met={t['gate_met']} "
              f"method_blocked={t['method_blocked']}")

    staged: dict[str, str] = {}
    skipped: dict[str, str] = {}
    needs_researcher: list[str] = []

    if args.check_only:
        print("check-only: detection done, nothing staged, nothing written.")
        print("SUMMARY: " + summarise(
            triggers, staged, skipped, needs_researcher,
            len(entries), n_current, gate_met, db_note, check_only=True))
        return 0

    # --candidate: agent-supplied candidate for one stuck family.
    supplied = None
    if args.candidate:
        try:
            supplied = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"error: cannot load candidate {args.candidate}: {exc}",
                  file=sys.stderr)
            return 2
        fam = supplied.get("family")
        trig = next((t for t in triggers if t["family"] == fam), None)
        if trig is None:
            print(f"error: candidate family {fam!r} has no firing trigger "
                  f"on this log -- refusing to stage a proposal for a "
                  f"component that is not stuck", file=sys.stderr)
            return 2
        if fam in WORKED_CANDIDATES:
            print(f"note: family {fam!r} has a worked candidate; the "
                  f"supplied candidate takes precedence for this run")
        try:
            dup = already_staged(proposals_dir, supplied.get("id", ""), trig)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if dup:
            _note_parent_drift(proposals_dir, dup, trig)
            print(f"supplied candidate already staged as {dup}; skipping.")
            skipped[fam] = dup
        else:
            try:
                rt.validate_candidate(supplied)
            except ValueError as exc:
                print(f"error: supplied candidate failed validation: {exc}",
                      file=sys.stderr)
                return 2
            path, rejection = stage_candidate(
                supplied, trig, proposals_dir, window_id,
                evaluator_version, gate_min_n)
            if rejection is not None:
                print(f"error: H7 rejected the supplied candidate: "
                      f"{rejection}", file=sys.stderr)
                return 2
            staged[fam] = Path(path).name.replace(".json", "")
            print(f"  proposal {staged[fam]} [{fam}] -> {path}")
        triggers = [t for t in triggers if t["family"] != fam]

    for trigger in triggers:
        family = trigger["family"]
        candidate_id = f"RT-{family}-01"
        try:
            dup = already_staged(proposals_dir, candidate_id, trigger)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if dup:
            print(f"  [{family}] already staged as {dup} -- skipping, "
                  f"no duplicate written.")
            _note_parent_drift(proposals_dir, dup, trigger)
            skipped[family] = dup
            continue
        worked = WORKED_CANDIDATES.get(family)
        if worked is None:
            brief = rt.build_research_brief(family, trigger, entries)
            print(f"  [{family}] no worked candidate -- needs researcher "
                  f"judgement; not staged. Research brief questions:")
            for q in brief["research_questions"]:
                print(f"    - {q}")
            print(f"    (re-run with --candidate <candidate.json> after "
                  f"live web research to stage it.)")
            needs_researcher.append(family)
            continue
        result = rt.run_research(trigger, entries, _canned_search_backend,
                                 evaluator_version, gate_min_n)
        if not result["findings"]:
            print(f"  [{family}] research backend returned no findings -- "
                  f"not staged (a candidate with no sources is not emitted).")
            needs_researcher.append(family)
            continue
        try:
            candidate = rt.synthesize_candidate(
                result["brief"], result["findings"],
                candidate_id=candidate_id,
                kind=worked["kind"],
                transform=worked["transform"],
                expectation=worked["expectation"],
                falsifier=worked["falsifier"],
                evaluator_version=evaluator_version,
                gate_min_n=gate_min_n,
            )
        except ValueError as exc:
            print(f"error: candidate synthesis failed for {family}: {exc}",
                  file=sys.stderr)
            return 2
        path, rejection = stage_candidate(
            candidate, trigger, proposals_dir, window_id,
            evaluator_version, gate_min_n)
        if rejection is not None:
            print(f"error: H7 rejected the candidate for {family}: "
                  f"{rejection}", file=sys.stderr)
            return 2
        staged[family] = Path(path).name.replace(".json", "")
        print(f"  candidate {candidate['id']} [{candidate['kind']}] "
              f"validated: transform={candidate['transform']['name']}, "
              f"sources={len(candidate['sources'])}")
        print(f"  proposal {staged[family]} [{family}] -> {path}")

    print(f"proposals staged this run: {len(staged)} "
          f"({', '.join(staged.values()) if staged else 'none'}); "
          f"already staged: {len(skipped)}; needs researcher: "
          f"{len(needs_researcher)}")
    print("SUMMARY: " + summarise(
        triggers if not args.candidate else
        sd.detect_stuck_components(entries, refutations),
        staged, skipped, needs_researcher,
        len(entries), n_current, gate_met, db_note))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
