#!/usr/bin/env python3
"""Fair price arm logging and nightly Brier scoring.

GOAT v2 Phase 1 slice 2, decision D15A. The arm is a
live scored arm. It logs live, model, blend and fair price
probabilities beside the settled outcome, then prints Brier
and log loss per arm with the sample dates. It changes no
live pick and makes no claim about the numbers. Promotion
is a later phase with its own bar and owner approval.
"""
import argparse
import copy
import json
import math
import os
import stat
import sys
import tempfile
from datetime import datetime, timedelta, timezone

WAT = timezone(timedelta(hours=1))
ARMS = ("live", "model", "blend", "fair_price")
_PROB_KEYS = {"live": "live_prob", "model": "model_prob",
              "blend": "blend_prob"}


class FairPriceFault(RuntimeError):
    """Named fault. Callers stop and report, never guess."""


def _identity(row):
    parts = []
    for key in ("date", "market", "specifier", "outcome_name"):
        value = row.get(key)
        if value is None and key == "outcome_name":
            value = row.get("outcome_label")
        if value is None:
            raise FairPriceFault(
                "arm row missing %s: %r" % (key, row))
        parts.append(str(value))
    return tuple(parts)


def _prob(value, name, row):
    try:
        prob = float(value)
    except (TypeError, ValueError):
        raise FairPriceFault("%s not a number: %r" % (name, row))
    if not 0.0 < prob < 1.0:
        raise FairPriceFault(
            "%s must sit between 0 and 1: %r" % (name, row))
    return prob


def arm_probabilities(row):
    """Probabilities for every arm. Fair price from fair odds."""
    probs = {arm: _prob(row.get(key), key, row)
             for arm, key in _PROB_KEYS.items()}
    try:
        fair_odds = float(row.get("fair_odds"))
    except (TypeError, ValueError):
        raise FairPriceFault("fair_odds not a number: %r" % (row,))
    if fair_odds <= 1.0:
        raise FairPriceFault("fair_odds must sit above 1: %r" % (row,))
    probs["fair_price"] = _prob(1.0 / fair_odds, "fair_price", row)
    return probs


def _settled_outcome(row):
    outcome = row.get("outcome")
    if outcome is None:
        return None
    if outcome not in (0, 1):
        raise FairPriceFault(
            "outcome must be 0, 1 or null: %r" % (row,))
    return int(outcome)


def log_arm_rows(rows):
    """Live log rows. Input rows are never mutated."""
    logged = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise FairPriceFault("arm row is not an object: %r" % (row,))
        # Outcome field holds 0 or 1 here, so identity uses the
        # pick label fields carried beside it.
        ident_row = dict(row)
        ident_row.setdefault("outcome_name", row.get("pick_outcome"))
        if ident_row.get("outcome_name") is None:
            # Rows from the board carry outcome as the label and
            # settled as 0 or 1. Support that shape too.
            if isinstance(row.get("outcome"), str):
                ident_row["outcome_name"] = row["outcome"]
                ident_row["outcome"] = row.get("settled")
        ident = _identity(ident_row)
        if ident in seen:
            raise FairPriceFault("duplicate arm row: %r" % (ident,))
        seen.add(ident)
        entry = copy.deepcopy(ident_row)
        entry["probabilities"] = arm_probabilities(row)
        entry["settled"] = _settled_outcome(ident_row)
        entry["live"] = True
        entry["mode"] = "live_scored_arm"
        entry["publish"] = "nightly"
        logged.append(entry)
    return logged


def nightly_report(rows):
    """Brier and log loss per arm, sample dates printed."""
    logged = log_arm_rows(rows)
    settled = [r for r in logged if r["settled"] is not None]
    pending = len(logged) - len(settled)
    arms = {}
    for arm in ARMS:
        if settled:
            brier = sum((r["probabilities"][arm] - r["settled"]) ** 2
                        for r in settled) / len(settled)
            log_loss = -sum(
                r["settled"] * math.log(r["probabilities"][arm])
                + (1 - r["settled"])
                * math.log(1.0 - r["probabilities"][arm])
                for r in settled) / len(settled)
        else:
            brier = None
            log_loss = None
        arms[arm] = {"n": len(settled), "brier": brier,
                     "log_loss": log_loss}
    dates = sorted(r["date"] for r in settled)
    return {
        "kind": "fair_price_arm_nightly",
        "mode": "live_scored_arm",
        "live": True,
        "arms": arms,
        "pending": pending,
        "sample_dates": [dates[0], dates[-1]] if dates else [],
        "written_at_wat": datetime.now(WAT).isoformat(),
    }


def _write_report_atomic(path, text):
    """Write report text to path through an exclusive temp inode.

    Inputs: target path and the exact text to store. Outputs: none.
    Failure behaviour: the temp is an exclusive mkstemp inode in the
    target folder, so a planted link at the old fixed temp name or
    at the target is never written through. Existing permission
    bits are preserved with special bits masked, a new file gets
    0o644, and a failed write removes only its own temp, keeps the
    old target, and re-raises. No folder is created, so a missing
    target folder raises as the old fixed name open did.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".fair-price-arm-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Fair price arm nightly Brier report")
    ap.add_argument("--rows", required=True,
                    help="JSON list of arm rows")
    ap.add_argument("--out", default=None,
                    help="write report JSON here, atomic")
    args = ap.parse_args(argv)
    try:
        with open(args.rows, encoding="utf-8") as fh:
            rows = json.load(fh)
        if isinstance(rows, dict):
            rows = rows.get("rows")
        report = nightly_report(rows)
    except (OSError, ValueError, FairPriceFault) as exc:
        print("fair_price_arm: %s" % exc, file=sys.stderr)
        return 1
    text = json.dumps(report, indent=2, sort_keys=True)
    if args.out:
        _write_report_atomic(args.out, text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
