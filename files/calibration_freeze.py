#!/usr/bin/env python3
"""Calibration freeze (D-19, 10 Dec 2026) — fit on settled history only,
frozen before the price scrape.

The rule (ORACLE-AUDIT.md §6 item 9 / A6 item 12, from the 30 Nov audit
Issue 11): the model was tuned to the market, then compared with the
market — circular. The fix: fit the calibration on a rolling window of
past boards with known results, FREEZE it before the day's price scrape,
and publish the sample size and Brier score on the board. Changing
today's prices must not change any model chance.

What this module does — and does NOT do:
- It FREEZES the calibration map in force (the band table from
  goat_scoring.py) into the run folder as
  ``calibration_frozen_<date>.json`` BEFORE the day's first price read
  (the 01:00 sweep, or the 22:00 early pass for that date). The freeze
  is once per date: a file that already exists is NEVER overwritten, so
  a mid-day re-run or a late re-fit cannot move the board.
- It VERIFIES that the map the board was scored with is the frozen one:
  the frozen table must equal the in-code table row for row. If the
  code table changed after the freeze, verification fails loudly —
  the board is blocked, not silently re-scored on a new map.
- It PUBLISHES the fit provenance (sample size, Brier score, freeze
  time, table hash) for the board header.
- It NEVER fits a map. The Karpathy Loop owns calibration: it judges
  candidate maps on held-out scored days and hands keeps to a human.
  This module only snapshots the map the Loop has already approved
  and records where it came from. It takes NO price or odds input —
  by construction its output cannot depend on today's prices.

The map in force today is the F7 backtest-fitted map (flipped on
9 Dec 2026, PR #81). Its fit provenance is recorded below from
week3/f7-interim/LANDING-RECORD-F7-INTERIM.md (8 Dec 2026):
walk-forward, point-in-time discipline, fitted on train, judged on
held-out — settled history only, never today's prices.

Stdlib only. No booking, no staking, no Under-direction anything.
"""

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    _WAT = ZoneInfo("Africa/Lagos")
except Exception:  # pragma: no cover - tzdata missing; WAT has no DST
    _WAT = timezone(timedelta(hours=1))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import goat_scoring as gs

FROZEN_PREFIX = "calibration_frozen_"
FROZEN_SUFFIX = ".json"
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Fit provenance of the F7 backtest-fitted map (LANDING-RECORD-F7-INTERIM.md,
# 8 Dec 2026; flipped live 9 Dec 2026, PR #81). All-data fit n = 38,642
# settled picks (38,642 matches, seasons 2122-2627); held-out proof
# pooled n = 31,327 across 5 walk-forward splits. Dual-score gate
# ACCEPT: Brier fitted 0.2348 vs band 0.2511 (+0.0164, 95% CI
# [+0.0150, +0.0177]); log-loss fitted 0.6613 vs band 0.6980 (+0.0367,
# 95% CI [+0.0336, +0.0395]). Mean stated 49.86 vs hit rate 50.84.
F7_FIT_PROVENANCE = {
    "map": "F7_INTERIM_BANDS",
    "fit_date": "2026-12-08",
    "fit_method": "backtest walk-forward, point-in-time; fitted on train, judged on held-out",
    "fit_corpus": "38,642 settled picks (38,642 matches, seasons 2122-2627)",
    "fit_n": 38642,
    "held_out_n": 31327,
    "brier_fitted": 0.2348,
    "brier_band": 0.2511,
    "brier_improvement": 0.0164,
    "brier_ci95": [0.0150, 0.0177],
    "logloss_fitted": 0.6613,
    "logloss_band": 0.6980,
    "logloss_improvement": 0.0367,
    "logloss_ci95": [0.0336, 0.0395],
    "mean_stated": 49.86,
    "hit_rate": 50.84,
    "source": "week3/f7-interim/LANDING-RECORD-F7-INTERIM.md",
    "flipped_live": "2026-12-09 (PR #81)",
    "revert_rule": ("if after >=7 scored days (~1,000 picks) the cumulative "
                    "fitted-vs-band log-loss improvement is <= 0 or its 95% CI "
                    "includes zero in the wrong direction, revert "
                    "F7_INTERIM_ENABLED to False"),
}

# Provenance of the interim band map (PLAN_BANDS), in force only if the
# F7 flag is ever reverted under its revert rule. It was fitted to the
# mechanical Poisson model, NOT to the engine's settled results — the
# landing record's own words — so it carries no settled-history fit
# numbers. Recorded honestly rather than left blank.
PLAN_BANDS_PROVENANCE = {
    "map": "PLAN_BANDS",
    "fit_date": None,
    "fit_method": "interim band map fitted to the mechanical Poisson model, not to settled engine results",
    "fit_corpus": None,
    "fit_n": None,
    "held_out_n": None,
    "brier_fitted": None,
    "brier_band": None,
    "brier_improvement": None,
    "brier_ci95": None,
    "logloss_fitted": None,
    "logloss_band": None,
    "logloss_improvement": None,
    "logloss_ci95": None,
    "mean_stated": None,
    "hit_rate": None,
    "source": "goat_scoring.py PLAN_BANDS (interim map, 1 Dec 2026)",
    "flipped_live": None,
    "revert_rule": None,
}


def active_table():
    """The calibration map in force right now: (name, table).

    The table is the one goat_scoring.band_gap() reads — F7 fitted
    bands when F7_INTERIM_ENABLED is True, else the interim PLAN_BANDS.
    One seam: every caller moves together through band_gap().
    """
    if gs.F7_INTERIM_ENABLED:
        return "F7_INTERIM_BANDS", gs.F7_INTERIM_BANDS
    return "PLAN_BANDS", gs.PLAN_BANDS


def _normalise_table(table):
    """A band table as plain JSON values: [[low, high, label, discount]]."""
    return [[float(low), float(high), str(label), float(discount)]
            for low, high, label, discount in table]


def table_sha(table):
    """SHA-256 of the canonical JSON of a band table (the freeze identity)."""
    canon = json.dumps(_normalise_table(table), sort_keys=True,
                       separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def frozen_filename(date):
    return "%s%s%s" % (FROZEN_PREFIX, date, FROZEN_SUFFIX)


def frozen_path(run_dir, date):
    return os.path.join(run_dir, frozen_filename(date))


def find_frozen_files(run_dir):
    """Every frozen calibration file in a run folder, sorted by name."""
    try:
        names = os.listdir(run_dir)
    except OSError:
        return []
    return sorted(os.path.join(run_dir, n) for n in names
                  if n.startswith(FROZEN_PREFIX) and n.endswith(FROZEN_SUFFIX))


def freeze_calibration(run_dir, date):
    """Freeze the calibration map in force for ``date`` into ``run_dir``.

    Writes ``calibration_frozen_<date>.json`` with the active band
    table, its SHA-256, the fit provenance and the freeze timestamps
    (UTC + WAT). The freeze is once per date: if the file already
    exists it is returned UNCHANGED (created=False) — a later call,
    a re-run, or a mid-day map change can never move it.

    Takes NO price or odds input: the snapshot depends only on the
    code table, the fit provenance and the date, so today's prices
    cannot change it. Returns (snapshot, created).
    """
    if not _DATE_RE.match(date or ""):
        raise ValueError("freeze_calibration: date must be YYYY-MM-DD, got %r"
                         % (date,))
    os.makedirs(run_dir, exist_ok=True)
    path = frozen_path(run_dir, date)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f), False
    name, table = active_table()
    norm = _normalise_table(table)
    now_utc = datetime.now(timezone.utc)
    provenance = (F7_FIT_PROVENANCE if name == "F7_INTERIM_BANDS"
                  else PLAN_BANDS_PROVENANCE)
    snapshot = {
        "decision": "D-19 (10 Dec 2026)",
        "rule": ("calibration fitted on settled history only, frozen before "
                 "the day's price scrape; changing today's prices must not "
                 "change any model chance"),
        "date": date,
        "frozen_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "frozen_at_wat": now_utc.astimezone(_WAT).strftime("%Y-%m-%d %H:%M:%S WAT"),
        "map": name,
        "bands": norm,
        "table_sha256": table_sha(table),
        "fit": provenance,
    }
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)
    return snapshot, True


def load_frozen(run_dir):
    """Load the run folder's frozen calibration.

    Returns (snapshot, error): exactly one frozen file must exist.
    ``error`` is a plain-English reason when it does not, and the
    snapshot is None then. A corrupt file is an error, never a silent
    fallback to the live table.
    """
    found = find_frozen_files(run_dir)
    if not found:
        return None, ("no calibration_frozen_<date>.json in %s — the "
                      "calibration was never frozen before the price scrape"
                      % (run_dir,))
    if len(found) > 1:
        return None, ("ambiguous calibration freeze in %s: %d frozen files "
                      "(%s) — exactly one per date is allowed"
                      % (run_dir, len(found),
                         ", ".join(os.path.basename(p) for p in found)))
    try:
        with open(found[0], encoding="utf-8") as f:
            snap = json.load(f)
    except (OSError, ValueError) as e:
        return None, ("frozen calibration %s is unreadable (%s: %s) — "
                      "treat as not frozen, never fall back silently"
                      % (found[0], type(e).__name__, e))
    if not isinstance(snap, dict) or "bands" not in snap or "map" not in snap:
        return None, ("frozen calibration %s has no bands/map — corrupt, "
                      "treat as not frozen" % (found[0],))
    return snap, None


def verify_frozen(run_dir):
    """Check the board's calibration is the frozen one.

    Returns (ok, reason): ok is True only when exactly one frozen file
    exists AND its table equals the in-code table in force row for row
    (SHA match). Any other state — missing, ambiguous, corrupt, or a
    code table that moved after the freeze — fails with a plain reason.
    The Karpathy Loop owns calibration; this check only proves the map
    used is the map that was frozen, it never re-fits anything.
    """
    snap, err = load_frozen(run_dir)
    if err is not None:
        return False, err
    name, table = active_table()
    if snap.get("map") != name:
        return False, ("frozen map is %s but the code now has %s in force — "
                       "the calibration moved after the freeze; re-freezing "
                       "mid-day is not allowed" % (snap.get("map"), name))
    frozen_sha = snap.get("table_sha256")
    live_sha = table_sha(table)
    if frozen_sha != live_sha:
        return False, ("frozen table SHA %s != live table SHA %s — the "
                       "calibration map changed after the freeze"
                       % (str(frozen_sha)[:12], live_sha[:12]))
    if _normalise_table(snap["bands"]) != _normalise_table(table):
        return False, ("frozen bands differ from the live table row for row "
                       "despite matching SHA — corrupt freeze file")
    return True, ("frozen %s (SHA %s, frozen %s)"
                  % (snap.get("date"), live_sha[:12],
                     snap.get("frozen_at_wat")))


def publication(run_dir):
    """The calibration facts the board header publishes.

    Always returns a dict; when nothing is frozen the board prints
    the NOT FROZEN line visibly instead of inventing numbers.
    """
    name, _table = active_table()
    snap, err = load_frozen(run_dir)
    if err is not None or snap is None:
        return {"frozen": False, "map": name, "fit_n": None,
                "held_out_n": None, "brier_fitted": None,
                "frozen_at_wat": None, "table_sha12": None,
                "reason": err}
    fit = snap.get("fit") or {}
    return {"frozen": True, "map": snap.get("map", name),
            "fit_n": fit.get("fit_n"),
            "held_out_n": fit.get("held_out_n"),
            "brier_fitted": fit.get("brier_fitted"),
            "frozen_at_wat": snap.get("frozen_at_wat"),
            "table_sha12": (snap.get("table_sha256") or "")[:12],
            "reason": None}


def calibration_line(run_dir):
    """One plain-English line for the board header (D-19 publication).

    Fitted map: sample size and Brier score, freeze time and table
    hash. Unfrozen: says so plainly — never a silent gap.
    """
    pub = publication(run_dir)
    if not pub["frozen"]:
        return ("Calibration: NOT FROZEN — no calibration_frozen file in the "
                "run folder, so this board cannot prove its calibration map "
                "was frozen before the price scrape. Map in force: %s."
                % (pub["map"],))
    fit_n = pub["fit_n"]
    n_txt = ("n=%s settled picks" % (format(fit_n, ","),) if fit_n
             else "fit sample size not recorded")
    brier = pub["brier_fitted"]
    brier_txt = ("Brier %.4f" % (brier,) if brier is not None
                 else "Brier not recorded")
    held = pub["held_out_n"]
    held_txt = (" (held-out n=%s)" % (format(held, ","),) if held else "")
    return ("Calibration: %s, fitted on settled history only, frozen %s "
            "(table %s). Fit: %s%s, %s. Today's prices cannot change the "
            "model chances — the map was frozen before the price scrape."
            % (pub["map"], pub["frozen_at_wat"], pub["table_sha12"],
               n_txt, held_txt, brier_txt))


def main(argv=None):
    """CLI: freeze the calibration, or verify a run folder's freeze.

    python3 calibration_freeze.py --run-dir <dir> --date YYYY-MM-DD
        Freeze (once per date; an existing file is kept, never overwritten).
    python3 calibration_freeze.py --run-dir <dir> --verify
        Verify the frozen map matches the code table. Exit 0 = frozen
        and matching; exit 1 = missing/ambiguous/corrupt/moved.
    """
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", required=True,
                    help="run folder holding (or to hold) the frozen file")
    ap.add_argument("--date", default=None,
                    help="board date YYYY-MM-DD (required to freeze)")
    ap.add_argument("--verify", action="store_true",
                    help="verify only; do not write a freeze file")
    args = ap.parse_args(argv)
    if args.verify:
        ok, reason = verify_frozen(args.run_dir)
        print("calibration_freeze: %s — %s"
              % ("FROZEN OK" if ok else "NOT FROZEN", reason))
        return 0 if ok else 1
    if not args.date:
        print("calibration_freeze: --date YYYY-MM-DD is required to freeze",
              file=sys.stderr)
        return 2
    try:
        snap, created = freeze_calibration(args.run_dir, args.date)
    except ValueError as e:
        print("calibration_freeze: %s" % (e,), file=sys.stderr)
        return 2
    print("calibration_freeze: %s %s (%s, SHA %s, frozen %s)"
          % ("froze" if created else "already frozen, kept",
             frozen_filename(args.date), snap["map"],
             snap["table_sha256"][:12], snap["frozen_at_wat"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
