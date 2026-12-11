#!/usr/bin/env python3
"""neural_run_log.py — per-leg provenance log for a GOAT Neural Engine run.

NE9 (GOAT Neural Engine build, Peter approved 2 Dec 2026 ~07:39 WAT).
Staged under builds/neural-engine/ne9-run-logging/ — NOT landed.

Every engine run writes one structured log,
``neural_run_log_<YYYY-MM-DD>.json``, into the run folder. One record
per board leg, carrying the full provenance chain the daily hit-rate
comparison (verifier_comparison.py) and the 06:30 review need:

  engine pick -> verifier action -> final board pick

Verifier actions (the only repair actions the verifier has — C1 §6,
goat_verifier_swap.py):
  KEEP           — the engine pick ships unchanged.
  SWAP           — the verifier replaced the market (swap record: the
                   difference log's swap entry, with trigger, swapped
                   pick and delta). The board pick is the swapped pick.
  KEEP_LABELLED  — the market ships unchanged but the verifier attached
                   a label (weak evidence, thin data, ...). The board
                   pick is the engine pick; the label is recorded.

A numbers correction (same market, corrected odds/confidence/probability
— the difference log's "correction" kind) maps to KEEP with a
``correction`` block: the market is kept, so KEEP is the honest action,
and nothing is lost — the corrected fields and the original values are
both recorded. This keeps the action enum exactly KEEP / SWAP /
KEEP_LABELLED, as specified, while the correction detail survives.

Also recorded per leg: the evidence-audit verdict (the engine self-check's
second job — does the pick's own cited data support it; vocabulary from
the 2 Dec adjudication) and the agreement result (the verifier's first
job — second-engine agreement: AGREE / MISMATCH / UNVERIFIABLE, from
verify_board).

run_manifest.py already covers run records (manifest.json: per-fixture
status, totals, cost, calibration, idempotency keys) — it is NOT
changed. The run log is a companion artifact: when the manifest is
built, pass the run-log path in ``source_files`` so the manifest
records its sha256 (see README.md). The log itself records the
manifest sha256 when one is supplied, closing the loop both ways.

Schema version 1. Stdlib only. No live calls. Missing values are null /
"not_available", never fabricated.
"""

import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone, timedelta

SCHEMA_VERSION = 1

# Africa/Lagos (WAT) is UTC+1 all year; no daylight saving.
WAT = timezone(timedelta(hours=1))

VERIFIER_ACTIONS = ("KEEP", "SWAP", "KEEP_LABELLED")

# Evidence-audit verdicts (engine self-check job 2). Vocabulary from the
# 2 Dec 2026 adjudication; "unverifiable" when the audit could not be
# run on the leg; "not_audited" when no audit was attempted.
EVIDENCE_VERDICTS = (
    "strongly_supported", "supported", "weakly_supported",
    "not_supported", "unverifiable", "not_audited",
)

# Agreement results (engine self-check job 1 — story agreement).
# Vocabulary from verify_board: AGREE / MISMATCH, plus the
# unverifiable list; "not_checked" when the leg was out of scope.
AGREEMENT_RESULTS = ("agree", "mismatch", "unverifiable", "not_checked")

# Difference-log kinds (goat_verifier_swap.py §7.1) and the run-log
# action each maps to. A correction is a KEEP with a correction block
# (see module docstring); a label is KEEP_LABELLED; a swap is SWAP.
DIFFERENCE_KIND_TO_ACTION = {
    "swap": "SWAP",
    "correction": "KEEP",
    "label": "KEEP_LABELLED",
}

PICK_FIELDS = ("market", "market_family", "market_id", "specifier",
               "outcome", "odds", "confidence", "raw_prob", "value_edge",
               "combined_score")


def run_log_filename(run_date):
    """neural_run_log_<YYYY-MM-DD>.json"""
    return "neural_run_log_%s.json" % run_date


def _pick(pick):
    """Normalise a pick dict to the recorded pick shape. Unknown fields
    are dropped; missing fields are null — never invented."""
    if not isinstance(pick, dict):
        return None
    return {f: pick.get(f) for f in PICK_FIELDS}


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def build_leg_record(event_id, engine_pick, verifier_action,
                     board_pick=None, swap=None, correction=None,
                     label=None, evidence_audit=None, agreement=None,
                     slip=None):
    """Build one per-leg provenance record. Does not write anything.

    event_id: "sr:match:..." (required).
    engine_pick: the engine's selection {market, market_family,
        specifier, outcome, odds, ...} (required).
    verifier_action: "KEEP" | "SWAP" | "KEEP_LABELLED" (required).
    board_pick: the final board pick. Defaults to the engine pick for
        KEEP / KEEP_LABELLED; REQUIRED for SWAP (the swapped pick).
    swap: the difference-log swap entry for a SWAP leg: {swap_id,
        trigger, delta, ...} — the swapped pick itself lives in
        board_pick. Required for SWAP.
    correction: the difference-log correction entry for a KEEP leg whose
        numbers were corrected: {swap_id, trigger, fields_corrected,
        original_values, ...}.
    label: the verifier label for a KEEP_LABELLED leg (string, or the
        difference-log label entry).
    evidence_audit: {verdict, detail?, ...} — verdict must be in
        EVIDENCE_VERDICTS. Defaults to {"verdict": "not_audited"}.
    agreement: {result, detail?, ...} — result must be in
        AGREEMENT_RESULTS. Defaults to {"result": "not_checked"}.
    slip: slip category name(s) the leg was booked under, if known.
    """
    if not event_id or not isinstance(event_id, str):
        raise ValueError("leg record requires an eventId string")
    if verifier_action not in VERIFIER_ACTIONS:
        raise ValueError(
            "verifier_action must be one of %s, got %r"
            % (VERIFIER_ACTIONS, verifier_action))
    engine = _pick(engine_pick)
    if engine is None or engine.get("market") is None:
        raise ValueError("leg record requires an engine pick with a market")
    if verifier_action == "SWAP":
        board = _pick(board_pick)
        if board is None or board.get("market") is None:
            raise ValueError("a SWAP leg requires board_pick (the swapped pick)")
        if not isinstance(swap, dict) or not swap.get("swap_id"):
            raise ValueError("a SWAP leg requires swap details with swap_id")
    else:
        board = _pick(board_pick) if board_pick is not None else dict(engine)
    if verifier_action == "KEEP_LABELLED" and label is None:
        raise ValueError("a KEEP_LABELLED leg requires a label")
    if verifier_action == "KEEP" and correction is not None \
            and not isinstance(correction, dict):
        raise ValueError("correction must be a dict (difference-log entry)")

    audit = evidence_audit if isinstance(evidence_audit, dict) else {}
    audit_verdict = audit.get("verdict", "not_audited")
    if audit_verdict not in EVIDENCE_VERDICTS:
        raise ValueError(
            "evidence_audit verdict must be one of %s, got %r"
            % (EVIDENCE_VERDICTS, audit_verdict))
    agree = agreement if isinstance(agreement, dict) else {}
    agree_result = agree.get("result", "not_checked")
    if agree_result not in AGREEMENT_RESULTS:
        raise ValueError(
            "agreement result must be one of %s, got %r"
            % (AGREEMENT_RESULTS, agree_result))

    return {
        "eventId": event_id,
        "engine_pick": engine,
        "verifier_action": verifier_action,
        "swap": dict(swap) if isinstance(swap, dict) else None,
        "correction": dict(correction) if isinstance(correction, dict) else None,
        "label": label,
        "evidence_audit": {
            "verdict": audit_verdict,
            "detail": audit.get("detail"),
        },
        "agreement": {
            "result": agree_result,
            "detail": agree.get("detail"),
        },
        "board_pick": board,
        "slip": slip,
    }


def build_leg_from_difference_record(event_id, engine_pick, record,
                                     evidence_audit=None, agreement=None,
                                     slip=None):
    """Build a leg record from one difference-log entry
    (goat_verifier_swap.py §7.1: kind swap / correction / label), or
    from None for a leg the verifier left alone (KEEP, no entry).

    The difference log is the verifier's own record; this function is
    the single mapping from its kinds to run-log actions, so the two
    can never drift apart silently.
    """
    if record is None:
        return build_leg_record(event_id, engine_pick, "KEEP",
                                evidence_audit=evidence_audit,
                                agreement=agreement, slip=slip)
    kind = record.get("kind")
    if kind not in DIFFERENCE_KIND_TO_ACTION:
        raise ValueError(
            "difference-log kind must be one of %s, got %r"
            % (sorted(DIFFERENCE_KIND_TO_ACTION), kind))
    action = DIFFERENCE_KIND_TO_ACTION[kind]
    if kind == "swap":
        return build_leg_record(
            event_id, engine_pick, "SWAP",
            board_pick=record.get("swapped"), swap=record,
            evidence_audit=evidence_audit, agreement=agreement, slip=slip)
    if kind == "correction":
        return build_leg_record(
            event_id, engine_pick, "KEEP",
            board_pick=record.get("corrected"), correction=record,
            evidence_audit=evidence_audit, agreement=agreement, slip=slip)
    # label
    return build_leg_record(
        event_id, engine_pick, "KEEP_LABELLED", label=record.get("label"),
        evidence_audit=evidence_audit, agreement=agreement, slip=slip)


def build_run_log(run_date, legs, engine_version=None, verifier_version=None,
                  manifest_sha256=None, source_files=None):
    """Build the run-log dict for one run date. Does not write anything.

    legs: list of leg records (build_leg_record output) or of raw leg
        dicts in the same shape (validated here). One record per board
        leg; duplicate eventIds are rejected — a leg has exactly one
        provenance chain.
    """
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", run_date or ""):
        raise ValueError("run_date must be YYYY-MM-DD, got %r" % (run_date,))
    if not isinstance(legs, list):
        raise ValueError("legs must be a list of leg records")
    seen = set()
    for leg in legs:
        eid = leg.get("eventId") if isinstance(leg, dict) else None
        if eid in seen:
            raise ValueError("duplicate eventId in run log: %r" % (eid,))
        seen.add(eid)
    problems = validate_legs(legs)
    if problems:
        raise ValueError("invalid leg records: " + "; ".join(problems[:5]))
    now_utc = datetime.now(timezone.utc)
    by_action = {}
    for leg in legs:
        by_action[leg["verifier_action"]] = \
            by_action.get(leg["verifier_action"], 0) + 1
    log = {
        "schema_version": SCHEMA_VERSION,
        "run_date": run_date,
        "generated_at_utc": now_utc.isoformat(),
        "generated_at_wat": now_utc.astimezone(WAT).isoformat(),
        "engine_version": engine_version,
        "verifier_version": verifier_version,
        "manifest_sha256": manifest_sha256,
        "source_files": list(source_files or []),
        "totals": {
            "legs": len(legs),
            "by_verifier_action": {
                a: by_action.get(a, 0) for a in VERIFIER_ACTIONS},
            "swapped": by_action.get("SWAP", 0),
            "kept": by_action.get("KEEP", 0) + by_action.get("KEEP_LABELLED", 0),
            "labelled": by_action.get("KEEP_LABELLED", 0),
        },
        "legs": legs,
    }
    return log


def validate_legs(legs):
    """Return a list of problems with a legs list (empty = valid)."""
    problems = []
    for i, leg in enumerate(legs):
        if not isinstance(leg, dict):
            problems.append("leg %d: not an object" % i)
            continue
        eid = leg.get("eventId")
        if not eid or not isinstance(eid, str):
            problems.append("leg %d: missing eventId" % i)
        action = leg.get("verifier_action")
        if action not in VERIFIER_ACTIONS:
            problems.append("leg %d (%s): bad verifier_action %r"
                            % (i, eid, action))
        engine = leg.get("engine_pick") or {}
        if not isinstance(engine, dict) or not engine.get("market"):
            problems.append("leg %d (%s): engine_pick has no market"
                            % (i, eid))
        board = leg.get("board_pick") or {}
        if not isinstance(board, dict) or not board.get("market"):
            problems.append("leg %d (%s): board_pick has no market"
                            % (i, eid))
        if action == "SWAP":
            swap = leg.get("swap")
            if not isinstance(swap, dict) or not swap.get("swap_id"):
                problems.append("leg %d (%s): SWAP leg without swap details"
                                % (i, eid))
            if (board.get("market"), board.get("outcome")) == \
                    (engine.get("market"), engine.get("outcome")):
                problems.append("leg %d (%s): SWAP leg whose board pick is "
                                "identical to its engine pick"
                                % (i, eid))
        if action == "KEEP_LABELLED" and leg.get("label") is None:
            problems.append("leg %d (%s): KEEP_LABELLED leg without a label"
                            % (i, eid))
        audit = leg.get("evidence_audit") or {}
        if audit.get("verdict") not in EVIDENCE_VERDICTS:
            problems.append("leg %d (%s): bad evidence_audit verdict %r"
                            % (i, eid, audit.get("verdict")))
        agree = leg.get("agreement") or {}
        if agree.get("result") not in AGREEMENT_RESULTS:
            problems.append("leg %d (%s): bad agreement result %r"
                            % (i, eid, agree.get("result")))
    return problems


def validate_run_log(log):
    """Return a list of problems with a run-log dict (empty = valid)."""
    problems = []
    if not isinstance(log, dict):
        return ["run log is not an object"]
    if log.get("schema_version") != SCHEMA_VERSION:
        problems.append("bad schema_version: %r, expected %s"
                        % (log.get("schema_version"), SCHEMA_VERSION))
    run_date = log.get("run_date")
    if not isinstance(run_date, str) \
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", run_date):
        problems.append("run_date is not YYYY-MM-DD: %r" % (run_date,))
    legs = log.get("legs")
    if not isinstance(legs, list):
        problems.append("legs is not a list")
        return problems
    problems.extend(validate_legs(legs))
    totals = log.get("totals") or {}
    if totals.get("legs") != len(legs):
        problems.append("totals.legs (%s) != len(legs) (%d)"
                        % (totals.get("legs"), len(legs)))
    by_action = totals.get("by_verifier_action") or {}
    for action in VERIFIER_ACTIONS:
        actual = sum(1 for l in legs if l.get("verifier_action") == action)
        if by_action.get(action) != actual:
            problems.append("totals.by_verifier_action[%s] (%s) != actual (%d)"
                            % (action, by_action.get(action), actual))
    return problems


def write_run_log_atomic(path, log):
    """Write the run log atomically (temp file + os.replace), the same
    pattern run_manifest.py uses, so a crash cannot leave a
    half-written log. Raises ValueError on an invalid log."""
    problems = validate_run_log(log)
    if problems:
        raise ValueError("refusing to write an invalid run log: "
                         + "; ".join(problems))
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)),
                               prefix=".neural-run-log-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(log, f, indent=1)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def load_run_log(path):
    """Load and validate a run log. Raises ValueError on an invalid log."""
    with open(path, encoding="utf-8") as f:
        log = json.load(f)
    problems = validate_run_log(log)
    if problems:
        raise ValueError("invalid run log %s: %s" % (path, "; ".join(problems)))
    return log


def legs_by_action(log):
    """{action: [leg, ...]} for a run-log dict (validated callers use
    load_run_log; unvalidated input is grouped defensively)."""
    out = {a: [] for a in VERIFIER_ACTIONS}
    for leg in (log or {}).get("legs") or []:
        if leg.get("verifier_action") in out:
            out[leg["verifier_action"]].append(leg)
    return out


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    # Minimal CLI: validate an existing log, or report its totals.
    # The pipeline writes logs via build_run_log/write_run_log_atomic,
    # not via this CLI.
    path = args[0]
    try:
        log = load_run_log(path)
    except (OSError, ValueError) as e:
        print("neural_run_log: %s" % e)
        return 1
    t = log["totals"]
    print("run log %s (%s): %d legs — %d KEEP, %d SWAP, %d KEEP_LABELLED"
          % (log["run_date"], path, t["legs"], t["by_verifier_action"]["KEEP"],
             t["by_verifier_action"]["SWAP"],
             t["by_verifier_action"]["KEEP_LABELLED"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
