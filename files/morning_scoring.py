#!/usr/bin/env python3
"""Morning scoring loop for GOAT AI (Idea: "Each morning, I can score your
GOAT AI board").

Runs on its own each morning, AFTER the previous day's fixtures have
finished. It is the FINAL word on yesterday's board: the 23:59 nightly
scorecard grades "so far" and leaves legs pending; this run settles them.

For a date D (default: yesterday, Africa/Lagos):
  1. Guard: D's run folder must have verdicts.json (or early_verdicts.json
     only, which is scored and labelled as the early pass). Otherwise exit 2
     ("nothing to score") -- an honest guard, not a failure.
  2. Fetch final results: results_fetch.py --run-dir <run> --date D
     (gismo + BetExplorer second source, matched by sr:match: id only).
     The fetch input is events.json + early_events.json merged by eventId
     (F-238): the 01:00 sweep drops already-kicked-off fixtures from
     events.json, so without the merge their legs stay no_result forever.
     Re-running --date for a prior day late-settles that day the same way.
     If the fetch fails but results.json already exists, the loop scores
     from the existing file and flags the fetch failure in the day record
     and the strip. If it fails and no results.json exists, exit 1:
     nothing is scored and nothing is written.
  3. Score: scoring.py --run-dir <run> --write (+ the sharp flags from
     pipeline step 5 when <run>/sharp_closing.json exists -- same command,
     same maths). Grades every selection W/V/P/U/L at flat 1 unit, computes
     CLV + Brier, writes scores.json (+ outcome_rows.json + ledger.json).
  4. Build the day record and upsert it into
     hidden_files/calibration_tracker.json. The upsert MERGES: fields the
     morning scoring owns (picks, hit rate, profit, Brier, bands, families,
     CLV, results, slips won, not-gradeable breakdown) are overwritten;
     fields owned by other tools (triptych health check, health gates,
     verifier comparison, learning rows, slips note) are preserved.
     Re-running a day replaces its row, never duplicates it. A backup
     (calibration_tracker.json.bak-<date>) is written first.
  5. Write the post-mortem strip: <run>/postmortem_<D>.json +
     postmortem_<D>.html (wins/losses/pushes, hit rate vs claimed
     confidence, best/worst misses, CLV, unscored counts with reasons).
  6. Rebuild the user-visible tracker: files/calibration_tracker.html
     (accumulated per-band claimed vs hit rate, day-by-day table, progress
     toward 30 scored days, latest strip).
  7. Print a plain-English summary to stdout (the cron pastes it into chat).

It never picks, never books, never changes the morning board or its
delivery. It never invents a result: fixtures with no final result stay
unscored with the reason from results.json. Confidence is agent judgement
until 30 scored days exist (the tracker says so on every page).

Usage:
  python3 morning_scoring.py [--date YYYY-MM-DD] [--run-dir PATH]
      [--no-fetch] [--dry-run] [--tracker PATH] [--tracker-doc PATH]
      [--skip-tracker-doc]
Exit codes: 0 scored; 2 nothing to score (guard); 1 failure.
"""

import argparse
import html
import json
import math
import os
import statistics
import subprocess
import sys
import unicodedata
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

WAT = ZoneInfo("Africa/Lagos")
HOME = os.path.expanduser("~")
GOAL = os.path.join(HOME, "workspace/goals/daily-oracle-report-pipeline")
FILES = os.path.join(GOAL, "files")
RUNS = os.path.join(HOME, "workspace/daily-runs")
TRACKER_JSON = os.path.join(GOAL, "hidden_files/calibration_tracker.json")
TRACKER_DOC = os.path.join(FILES, "calibration_tracker.html")
TARGET_DAYS = 30

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safety_gates  # noqa: E402 delivered board proof guard
import claimed_probability as _claimed_probability

try:
    import calibration_sample as _cs
except Exception:  # pragma: no cover - module ships beside this file
    _cs = None

# Same design family as build_scorecard.py (same CSS, fonts, cards, badges)
# so the tracker and the strip look like the boards they belong to.
CSS = """
:root{--bg:#f7f7f5;--card:#fff;--text:#1a1a1a;--muted:#5c5c5c;--border:#ddd;
--agree:#1d7a3d;--agree-bg:#e2f3e8;--modify:#8a6100;--modify-bg:#fdf3d7;
--reject:#a12020;--reject-bg:#fbe4e4;--accent:#0b5cad;--accent-bg:#e3eefb}
@media(prefers-color-scheme:dark){:root{--bg:#141414;--card:#1e1e1e;--text:#ececec;
--muted:#a8a8a8;--border:#3a3a3a;--agree:#5fd08a;--agree-bg:#173a24;--modify:#e8b93e;
--modify-bg:#3d2f08;--reject:#f08a8a;--reject-bg:#3d1a1a;--accent:#7ab8f5;--accent-bg:#16283d}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
main{max-width:1000px;margin:0 auto;padding:0 14px 40px}
h1{font-size:26px;line-height:1.25;margin:18px 0 4px}
h2{font-size:20px;margin:28px 0 10px;border-bottom:2px solid var(--border);padding-bottom:4px}
h3{font-size:17px;margin:22px 0 8px}
.sub{color:var(--muted);font-size:14px}
.card{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px 16px;margin:12px 0}
.badge{display:inline-block;padding:2px 10px;border-radius:20px;font-weight:700;font-size:13px}
.badge.pick{background:var(--agree-bg);color:var(--agree)}
.badge.nobet{background:var(--reject-bg);color:var(--reject)}
.badge.flag{background:var(--accent-bg);color:var(--accent)}
.statgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:12px 0}
.stat{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:10px;text-align:center}
.stat b{font-size:24px;display:block}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:6px 8px;border-bottom:1px solid var(--border);text-align:left;vertical-align:top}
th{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.03em;white-space:nowrap}
tr.sel td{background:var(--agree-bg);font-weight:600}
.num{font-variant-numeric:tabular-nums;text-align:right}
.scroll{overflow-x:auto}
.pos{color:var(--agree);font-weight:700}.neg{color:var(--reject);font-weight:700}
.note{background:var(--modify-bg);border:1px solid var(--border);border-radius:8px;padding:10px 12px;margin:10px 0;font-size:14px}
.warn{background:var(--reject-bg);border:1px solid var(--border);border-radius:8px;padding:10px 12px;margin:10px 0;font-size:14px}
.meta{color:var(--muted);font-size:13px}
footer{color:var(--muted);font-size:13px;margin-top:30px}
@media print{body{background:#fff;color:#000}.card{border:1px solid #999;break-inside:avoid}}
"""

GRADE_WORDS = {"W": "WIN", "L": "LOSS", "P": "PUSH",
               "V": "HALF-WIN", "U": "HALF-LOSS",
               "no_result": "NO RESULT", "not_gradeable": "NOT GRADED"}
DECISIVE = ("W", "L", "V", "U")


def esc(value):
    return html.escape("" if value is None else str(value))


def fmt_pct(frac, digits=1):
    if frac is None:
        return "—"
    return f"{100 * frac:.{digits}f}%"


def fmt_units(units):
    if units is None:
        return "—"
    sign = "−" if units < 0 else ("+" if units > 0 else "")
    return f"{sign}{abs(units):.2f}"


def fmt_roi(roi):
    if roi is None:
        return "—"
    sign = "−" if roi < 0 else ("+" if roi > 0 else "")
    return f"{sign}{abs(100 * roi):.2f}%"


def fmt_odds(odds):
    if odds is None:
        return "—"
    return f"{odds:.2f}"


def load_json(path):
    if not path or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def atomic_write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def atomic_write_text(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def run_cmd(argv, cwd, timeout, label):
    """Run a step, return (rc, stdout_tail). Raises on timeout."""
    proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                          timeout=timeout)
    tail = (proc.stdout or "")[-2000:]
    if proc.returncode != 0:
        print(f"[{label}] exit {proc.returncode}\n{tail}\n{(proc.stderr or '')[-2000:]}",
              file=sys.stderr)
    return proc.returncode, tail


def yesterday_wat(today=None):
    today = today or datetime.now(WAT).date()
    return today - timedelta(days=1)


def is_labelled(pick):
    # F-349: gate-labelled board-only selections are scored
    # separately, never in the headline / tracker denominator.
    return bool(isinstance(pick, dict) and (pick.get("labelled") is True
                or pick.get("slip_eligible") is False
                or pick.get("gate_labels")))


def headline_picks(picks):
    picks=list(picks or [])
    if any(p.get("in_slip") is not None for p in picks if isinstance(p,dict)):
        return [p for p in picks if p.get("in_slip")]
    return [p for p in picks if not is_labelled(p)]


def labelled_picks(picks):
    picks=list(picks or [])
    if any(p.get("in_slip") is not None for p in picks if isinstance(p,dict)):
        return [p for p in picks if is_labelled(p) and not p.get("in_slip")]
    return [p for p in picks if is_labelled(p)]


def grade_outcome(pick):
    return ((pick or {}).get("grade") or {}).get("outcome")


def grade_word(pick):
    outcome = grade_outcome(pick)
    return GRADE_WORDS.get(outcome, (outcome or "NOT GRADED").upper())


def pick_profit(pick):
    v = ((pick or {}).get("grade") or {}).get("profit_units")
    return v if isinstance(v, (int, float)) else None


# ---------------------------------------------------------------- day record
def grade_counts(picks):
    """The tracker's picks block, from the scored picks."""
    counts = {"selections": len(picks), "graded": 0, "win": 0, "loss": 0,
              "push": 0, "half": 0, "no_result": 0, "not_gradeable": 0}
    for pick in picks:
        outcome = grade_outcome(pick)
        if outcome in ("W", "V"):
            counts["graded"] += 1
            counts["win"] += 1
            if outcome == "V":
                counts["half"] += 1
        elif outcome in ("L", "U"):
            counts["graded"] += 1
            counts["loss"] += 1
            if outcome == "U":
                counts["half"] += 1
        elif outcome == "P":
            counts["graded"] += 1
            counts["push"] += 1
        elif outcome == "no_result":
            counts["no_result"] += 1
        elif outcome == "not_gradeable":
            counts["not_gradeable"] += 1
        else:
            counts["not_gradeable"] += 1
    return counts


def roi_t_stat(picks):
    """t-statistic of the day's ROI: mean per-leg profit over its standard
    error. |t| < 2 is noise, not evidence of skill (the weekly review's
    rule). None when fewer than 2 settled legs carry a profit."""
    profits = [p for p in (pick_profit(p) for p in picks) if p is not None]
    if len(profits) < 2:
        return None
    mean = sum(profits) / len(profits)
    sd = statistics.pstdev(profits) if len(profits) > 1 else 0.0
    if sd == 0:
        return None
    return mean / (sd / math.sqrt(len(profits)))


_STATUS_RANK = {"complete": 0, "partial": 1,
                "not_applicable": 2, "stopped": 3}


def _canonical_status(value):
    """One status word against the closed producer vocabulary.

    Absent stays absent. A present word canonicalises case and
    surrounding space only; a word outside the vocabulary, or a
    non-string status, reads partial, fail closed, so a corrupt
    spelling can never print a complete headline.
    """
    if value is None:
        return None
    if isinstance(value, str):
        word = value.strip().lower()
        if word in _STATUS_RANK:
            return word
    return "partial"


_DIAGNOSTIC_LABELS = frozenset((
    "market odds incomplete subset diagnostic only "
    "not headline",
    "present subset diagnostic only not headline",
    "partial subset diagnostic only not headline",
    "stopped claimed state subset diagnostic only "
    "not headline",
    "stopped duplicate identity no subset mean",
    "empty denominator no subset mean",
))


def _canonical_label(value):
    """One subset label in canonical word form.

    Format characters carry no words, so they drop out.
    Every run of whitespace or punctuation, non-breaking
    space and hyphen included, reads as one separator.
    The result compares by words, never by spelling.
    """
    words = []
    current = []
    for char in value.casefold():
        if unicodedata.category(char) == "Cf" \
                or char == "\u034f":
            continue
        if char.isalnum():
            current.append(char)
        elif current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return " ".join(words)


def _label_has_prefix(canonical, prefix):
    return canonical == prefix \
        or canonical.startswith(prefix + " ")


def _stronger_status(*values):
    """The stronger truth among canonical status words."""
    present = [v for v in values if v is not None]
    if not present:
        return None
    return max(present, key=_STATUS_RANK.__getitem__)


def brier_block(calibration):
    """The tracker brier block, claimed status beside the value.

    Partial or stopped claimed state prints headline model null
    with denominator, present, missing, invalid, excluded, and
    conflict counts, and so does a partial or stopped market
    denominator beside a complete claim, or beside no claimed
    record at all: a stated partial or stopped market never
    prints headline values on any path, and the log-loss note
    line prints only beside a complete log status. Outer and
    nested statuses resolve by stronger
    truth, stopped over not_applicable over partial over
    complete. A present subset mean never reads as the
    headline, and a complete denominator names itself complete
    with no subset mean. Legacy calibration without claimed
    provenance and without market fields keeps the old shape.
    The note mirrors existing tracker rows so the loader
    log-loss parser keeps working. A numeric subclass whose
    comparison raises is outside the JSON shapes this block
    reads and stays a named limit, not a handled path.
    """
    if not isinstance(calibration, dict) or not calibration:
        return None
    claimed_raw = calibration.get("claimed")
    claimed = claimed_raw if isinstance(claimed_raw, dict) else {}
    corrupt_claimed = claimed_raw is not None \
        and not isinstance(claimed_raw, dict)
    market_status = _canonical_status(
        calibration.get("market_status"))
    model = calibration.get("brier_oracle")
    market = calibration.get("brier_market")
    skill = calibration.get("brier_skill")
    log_m = calibration.get("logloss_oracle")
    log_k = calibration.get("logloss_market")
    n = calibration.get("n")
    outer_status = _canonical_status(
        calibration.get("brier_status"))
    outer_log_status = _canonical_status(
        calibration.get("log_loss_status"))
    if claimed or corrupt_claimed \
            or market_status in ("partial", "not_applicable",
                                 "stopped") \
            or outer_status in ("partial", "not_applicable",
                                "stopped") \
            or outer_log_status in ("partial", "not_applicable",
                                    "stopped"):
        # The outer calibration status is the headline truth: it
        # is partial when the market denominator is partial even
        # beside a complete claim. The nested claimed status is
        # claimed-only. Neither may outvote the stronger truth:
        # nested stopped beside outer complete is stopped, and
        # outer partial beside claimed complete is partial. A
        # stated complete market or outer status alone, with no
        # claimed record, stays on the legacy path below.
        status = _stronger_status(
            outer_status,
            _canonical_status(claimed.get("brier_status")))
        log_status = _stronger_status(
            outer_log_status,
            _canonical_status(claimed.get("log_loss_status")))
        if corrupt_claimed:
            # A present claimed record of the wrong shape is a
            # stopped state, never a crash and never a headline.
            status = _stronger_status(status, "stopped")
            log_status = _stronger_status(log_status, "stopped")
        if market_status in ("partial", "not_applicable",
                             "stopped"):
            # A partial or stopped market denominator can never
            # print a complete headline, whatever the claimed
            # or outer status says, and neither can an empty
            # one beside stated values: stopped ranks stronger
            # than partial, so it forces at least partial like
            # every other non-complete market word. The
            # production block already carries partial outer
            # statuses here; this forces
            # the same truth on an inconsistent, legacy-shaped,
            # or claimed-absent block. Stopped and not_applicable
            # claimed states are stronger and stay themselves,
            # with values re-nulled below either way.
            status = _stronger_status(status, "partial")
            log_status = _stronger_status(log_status, "partial")
        if log_status is None:
            log_status = status
        note = ("claimed calibration %s (present %s of "
                "denominator %s, missing %s, invalid %s, "
                "excluded %s, conflicts %s)"
                % (status, claimed.get("present"),
                   claimed.get("denominator"),
                   claimed.get("missing"), claimed.get("invalid"),
                   claimed.get("excluded"),
                   claimed.get("conflict_count")))
        if market_status == "partial":
            note += ("; market odds valid %s of present %s, "
                     "missing %s, invalid %s"
                     % (calibration.get("market_valid"),
                        calibration.get("market_denominator",
                                        claimed.get("present")),
                        calibration.get("market_missing"),
                        calibration.get("market_invalid")))
        if status == "complete" \
                and log_status in (None, "complete") \
                and log_m is not None and log_k is not None:
            # The log-loss line is gated on the log status, not
            # the brier status alone: a stopped or partial log
            # denominator never prints its values in the note
            # beside a complete brier headline.
            note += f"; log-loss {log_m} vs market {log_k}"
        if status != "complete":
            # Never trust that every caller nulled the headline.
            model = market = skill = None
        # Subset fields read with the resolved status, never
        # against it: complete carries no subset, and a
        # complete-labelled subset under a forced partial takes
        # the market valid count with the diagnostic label.
        subset_n = calibration.get("present_subset_n")
        subset_label = calibration.get("present_subset_label")
        if status == "complete":
            subset_n = 0
            subset_label = "complete denominator, no subset mean"
        elif not isinstance(subset_label, str) \
                or _label_has_prefix(
                    _canonical_label(subset_label),
                    "complete denominator"):
            if market_status == "partial":
                subset_n = calibration.get("market_valid")
                subset_label = ("market odds incomplete, subset "
                                "diagnostic only, not headline")
            else:
                if subset_n is None:
                    subset_n = claimed.get("present")
                subset_label = ("present subset diagnostic only, "
                                "not headline")
        elif _canonical_label(subset_label) \
                not in _DIAGNOSTIC_LABELS:
            # A non-complete status carries exact canonical
            # diagnostic labels only. Any other stated label,
            # including a diagnostic prefix with a suffix, in
            # whatever spelling, reads against the resolved
            # status, so it takes the diagnostic label here.
            # A stated subset count stands; only an absent or
            # zero count takes the market valid count.
            if market_status == "partial":
                if not subset_n:
                    subset_n = calibration.get("market_valid")
                subset_label = ("market odds incomplete, subset "
                                "diagnostic only, not headline")
            else:
                if subset_n is None:
                    subset_n = claimed.get("present")
                subset_label = ("present subset diagnostic only, "
                                "not headline")
        elif subset_n is None:
            subset_n = claimed.get("present")
        return {"model": model, "market": market, "skill": skill,
                "note": note, "tracker_version": 2,
                "brier_status": status,
                "log_loss_status": log_status,
                "denominator": claimed.get("denominator"),
                "present": claimed.get("present"),
                "missing": claimed.get("missing"),
                "invalid": claimed.get("invalid"),
                "excluded": claimed.get("excluded"),
                "conflict_count": claimed.get("conflict_count"),
                "scale": claimed.get("scale"),
                "basis": "unconditional_win_probability"
                if claimed.get("present") else None,
                "source": "claimed_probability_v1",
                "market_denominator": calibration.get(
                    "market_denominator"),
                "market_valid": calibration.get("market_valid"),
                "market_missing": calibration.get("market_missing"),
                "market_invalid": calibration.get("market_invalid"),
                "market_status": market_status,
                "market_reason": calibration.get("market_reason"),
                "brier_present_subset_mean": calibration.get(
                    "brier_present_subset_mean"),
                "present_subset_n": subset_n,
                "present_subset_label": subset_label}
    if model is None or market is None:
        return None
    if skill is not None and skill > 0:
        verdict = "GOAT AI beat the de-vigged market"
    elif skill is not None and skill < 0:
        verdict = "the market beat GOAT AI"
    else:
        verdict = "level with the de-vigged market"
    note = f"{verdict} (n={n} decisive)"
    if log_m is not None and log_k is not None:
        note += f"; log-loss {log_m} vs market {log_k}"
    return {"model": model, "market": market, "skill": skill,
            "note": note}


def family_block(summary_families):
    """The tracker's by_market_family block: {family: {n_graded, win, loss,
    push, hit_rate, roi}}. Accepts the scorer's shape and maps it."""
    out = {}
    for name, stats in (summary_families or {}).items():
        stats = stats or {}
        n_graded = stats.get("n_graded")
        if n_graded is None:
            n_graded = (stats.get("n_win") or 0) + (stats.get("n_loss") or 0) \
                + (stats.get("n_push") or 0)
        row = {"n_graded": n_graded,
               "win": stats.get("n_win", stats.get("win")),
               "loss": stats.get("n_loss", stats.get("loss")),
               "hit_rate": stats.get("hit_rate"),
               "roi": stats.get("roi")}
        if stats.get("n_push") is not None:
            row["push"] = stats.get("n_push")
        out[name] = row
    return out


def band_block(summary_bands):
    """The tracker's by_odds_band block, same mapping as families."""
    return family_block(summary_bands)


def _claimed_summary_for_picks(picks):
    rows = []
    for pick in picks or []:
        letter = grade_outcome(pick)
        result = {"W": "won", "L": "lost"}.get(letter, "pending")
        obj = pick.get("claimed_probability")
        if _claimed_probability.stale_reason_label(
                pick.get("claimed_probability_stale_reason")) \
                is not None:
            # Stale wins over top and stamp claims alike, falsy
            # corrupt shapes included; the pick counts missing.
            obj = None
        elif not isinstance(obj, dict):
            stamp = pick.get("arbiter")
            if isinstance(stamp, dict):
                obj = stamp.get("claimed_probability")
        engine = pick.get("chosen_engine")
        if engine is None and isinstance(pick.get("arbiter"), dict):
            engine = pick["arbiter"].get("chosen_engine")
        row = {
            "event_id": pick.get("eventId") or pick.get("event_id")
            or "",
            "market": pick.get("market"),
            "outcome": pick.get("outcome"),
            "chosen_engine": engine,
            "result": result,
            "verdict_confidence_pct": pick.get(
                "goat_coherence_confidence_pct",
                pick.get("verdict_confidence_pct")),
        }
        if "specifier" in pick:
            row["specifier"] = pick.get("specifier")
        if isinstance(obj, dict):
            row["claimed_probability"] = obj
        rows.append(row)
    try:
        return _claimed_probability.summarise_claimed(rows)
    except ValueError as exc:
        denominator = present = missing = invalid = conflicts = 0
        for r in rows:
            if r["result"] not in ("won", "lost"):
                continue
            denominator += 1
            obj = r.get("claimed_probability")
            status, _reason = (
                _claimed_probability.validate_claimed_probability(
                    obj if isinstance(obj, dict) else None, r,
                    r.get("chosen_engine")))
            if status == "present":
                present += 1
                verdict_pct = r.get("verdict_confidence_pct")
                if isinstance(verdict_pct, (int, float)) and \
                        _claimed_probability.conflict_disclosure(
                            obj["confidence_pct"], verdict_pct)["conflict"]:
                    conflicts += 1
            elif status == "missing":
                missing += 1
            else:
                invalid += 1
        return {"denominator": denominator, "present": present,
                "missing": missing, "invalid": invalid,
                "excluded": len(rows) - denominator,
                "conflict_count": conflicts,
                "scale": "fraction_0_to_1" if present else None,
                "substitutes_refused": [],
                "mean_claimed_fraction": None,
                "mean_claimed_present_subset_fraction": None,
                "mean_claimed_present_subset_n": 0,
                "mean_claimed_present_subset_label":
                    "stopped duplicate identity, no subset mean",
                "gap": None,
                "brier": None, "brier_status": "stopped",
                "log_loss": None, "log_loss_status": "stopped",
                "stopped_reason": str(exc)}


def claimed_numerator_block(picks):
    """Calibration window numerator over the decisive set.

    Denominator is exactly W, L, V, U. Push and every other
    outcome are excluded by name. Present means the landed
    claimed object validates as an engine claim for the exact
    identity; substitutes, corrupt shapes, booleans and
    percent-shaped fractions count missing or invalid with the
    validator reason named, never repaired. The share is null
    at zero denominator and always sits beside both counts.
    Reconciliation disagreement raises, so the tracker row
    write stops instead of recording counts that do not sum.
    Legacy rows carry no numerator and are never backfilled;
    this block is written only for newly scored days.
    """
    picks = list(picks or [])
    present = missing = invalid = 0
    missing_reasons = {}
    invalid_reasons = {}
    excluded_by_outcome = {}
    seen = set()

    def bump(table, name):
        table[name] = table.get(name, 0) + 1

    for pick in picks:
        outcome = grade_outcome(pick)
        if outcome not in DECISIVE:
            bump(excluded_by_outcome,
                 outcome if isinstance(outcome, str) and outcome
                 else "not_gradeable")
            continue
        stale = _claimed_probability.stale_reason_label(
            pick.get("claimed_probability_stale_reason"))
        if stale is not None:
            missing += 1
            bump(missing_reasons, stale)
            continue
        obj = pick.get("claimed_probability")
        if not isinstance(obj, dict):
            stamp = pick.get("arbiter")
            if isinstance(stamp, dict) and isinstance(
                    stamp.get("claimed_probability"), dict):
                obj = stamp.get("claimed_probability")
        engine = pick.get("chosen_engine")
        if engine is None and isinstance(pick.get("arbiter"), dict):
            engine = pick["arbiter"].get("chosen_engine")
        identity = {
            "event_id": pick.get("eventId") or pick.get("event_id")
            or "",
            "market": pick.get("market"),
            "outcome": pick.get("outcome")}
        if "specifier" in pick:
            identity["specifier"] = pick.get("specifier")
        key = (identity["event_id"], identity["market"],
               identity.get("specifier"), identity["outcome"])
        if key in seen:
            invalid += 1
            bump(invalid_reasons,
                 "claimed_probability_duplicate_identity")
            continue
        seen.add(key)
        status, reason = (
            _claimed_probability.validate_claimed_probability(
                obj, identity, engine))
        if status == "present":
            present += 1
        elif status == "missing":
            missing += 1
            bump(missing_reasons, reason)
        else:
            invalid += 1
            bump(invalid_reasons, reason)
    denominator = present + missing + invalid
    excluded = sum(excluded_by_outcome.values())
    if denominator + excluded != len(picks):
        raise ValueError("claimed_numerator_reconciliation_failed")
    return {
        "decisive_denominator": denominator,
        "present": present,
        "missing": missing,
        "invalid": invalid,
        "present_share": (present / denominator
                          if denominator else None),
        "missing_reasons": missing_reasons,
        "invalid_reasons": invalid_reasons,
        "excluded_by_outcome": excluded_by_outcome,
        "reconciled": True,
    }


def claimed_block(picks, hit_rate):
    """Tracker version 2 claimed block from signed provenance.

    Mean claimed percent comes from present signed fractions
    only. Pick confidence, raw probability, band midpoint, and
    every substitute never fill a missing claim. Gap prints
    only where scale and basis allow a complete set. Partial
    state prints Brier and log loss null beside the counts.
    Legacy rows are not read here and never pooled.
    """
    picks = list(picks or [])
    summary = _claimed_summary_for_picks(picks)
    mean_fraction = summary.get("mean_claimed_fraction")
    mean_graded = (round(mean_fraction * 100.0, 4)
                   if mean_fraction is not None else None)
    # Present signed claims across every pick, graded or not.
    all_fractions = []
    _all_identities = set()
    _all_duplicate = False
    for pick in picks:
        obj = pick.get("claimed_probability")
        if _claimed_probability.stale_reason_label(
                pick.get("claimed_probability_stale_reason")) \
                is not None:
            obj = None
        elif not isinstance(obj, dict):
            stamp = pick.get("arbiter")
            if isinstance(stamp, dict):
                obj = stamp.get("claimed_probability")
        if not isinstance(obj, dict):
            continue
        identity = {
            "event_id": pick.get("eventId") or pick.get("event_id"),
            "market": pick.get("market"),
            "outcome": pick.get("outcome")}
        if "specifier" in pick:
            identity["specifier"] = pick.get("specifier")
        engine = pick.get("chosen_engine")
        if engine is None and isinstance(pick.get("arbiter"), dict):
            engine = pick["arbiter"].get("chosen_engine")
        status, _reason = (
            _claimed_probability.validate_claimed_probability(
                obj, identity, engine))
        if status == "present":
            _key = (identity["event_id"], identity["market"],
                    identity.get("specifier"), identity["outcome"])
            if _key in _all_identities:
                _all_duplicate = True
            _all_identities.add(_key)
            all_fractions.append(float(obj["probability_fraction"]))
    if _all_duplicate or summary.get("stopped_reason") == \
            "claimed_probability_duplicate_identity":
        all_fractions = []
        mean_all = None
    else:
        mean_all = (round(sum(all_fractions) / len(all_fractions)
                          * 100.0, 4) if all_fractions else None)
    graded = [p for p in picks
              if grade_outcome(p) in DECISIVE + ("P",)]
    raw_graded = [p.get("raw_prob") for p in graded
                  if isinstance(p.get("raw_prob"), (int, float))]
    mean_raw = (sum(raw_graded) / len(raw_graded)
                if raw_graded else None)
    gap = summary.get("gap")
    if summary["brier_status"] == "complete" and gap is not None:
        if gap < 0:
            note = ("hit rate sits ABOVE mean signed claimed "
                    "confidence on this day - the board under-claimed")
        elif gap > 0:
            note = ("hit rate sits BELOW mean signed claimed "
                    "confidence on this day - the board over-claimed")
        else:
            note = ("hit rate matches mean signed claimed "
                    "confidence on this day")
    elif summary["denominator"] == 0:
        note = ("no won or lost denominator picks. Claimed "
                "calibration is not applicable, never zero.")
    else:
        note = ("claimed calibration %s: present %s of "
                "denominator %s, missing %s, invalid %s, "
                "excluded %s. Gap, Brier, and log loss headline "
                "values are null. No substitute filled a claim."
                % (summary["brier_status"], summary["present"],
                   summary["denominator"], summary["missing"],
                   summary["invalid"], summary["excluded"]))
    return {
        "tracker_version": 2,
        "mean_claimed_confidence_graded": mean_graded,
        "mean_claimed_confidence_graded_n":
            summary.get("mean_claimed_present_subset_n",
                        summary.get("present")),
        "mean_claimed_confidence_graded_label":
            summary.get("mean_claimed_present_subset_label") or (
                "present subset diagnostic only, not headline"
                if summary.get("present") != summary.get("denominator")
                else "complete denominator"),
        "mean_claimed_confidence_all": mean_all,
        "mean_claimed_confidence_all_n": len(all_fractions),
        "mean_claimed_confidence_all_label": (
            "stopped duplicate identity, no subset mean"
            if mean_all is None and summary.get("stopped_reason")
            == "claimed_probability_duplicate_identity" else
            "present subset diagnostic only, not headline"
            if len(all_fractions) != len(picks)
            else "all picks present"),
        "mean_raw_prob_graded": round(mean_raw, 1)
        if mean_raw is not None else None,
        "mean_raw_prob_note": "audit only, never the signed claim",
        "hit_rate_graded": hit_rate,
        "note": note,
        "source": "claimed_probability_v1",
        "source_field": "final_picks.claimed_probability."
                        "probability_fraction",
        "scale": summary.get("scale"),
        "basis": "unconditional_win_probability"
        if summary.get("present") else None,
        "denominator": summary["denominator"],
        "present": summary["present"],
        "missing": summary["missing"],
        "invalid": summary["invalid"],
        "excluded": summary["excluded"],
        "conflict_count": summary["conflict_count"],
        "mean_claimed_fraction": mean_fraction,
        "gap_fraction": gap,
        "gap_percentage_points": (round(gap * 100.0, 4)
                                  if gap is not None else None),
        "brier": summary.get("brier"),
        "brier_status": summary["brier_status"],
        "log_loss": summary.get("log_loss"),
        "log_loss_status": summary["log_loss_status"],
        "substitutes_refused": summary.get("substitutes_refused"),
        # Calibration window input over the decisive set. Its
        # denominator differs from the won and lost denominator
        # above by design; the two never read as one count.
        "claimed_numerator": claimed_numerator_block(picks),
    }


def results_block(results_doc):
    """The tracker's results block, from results.json."""
    if not results_doc:
        return {"with_result": None, "missing": None, "note": "Not publicly available - no results.json for this day"}
    counts = results_doc.get("counts") or {}
    delta = results_doc.get("second_source_delta") or {}
    missing = results_doc.get("missing") or []
    disputed = [m for m in missing if (m.get("reason") or "").startswith("DISPUTED")]
    unplayed = [m for m in missing if not (m.get("reason") or "").startswith("DISPUTED")]
    note_parts = []
    if disputed:
        names = "; ".join(f"{m.get('home')} v {m.get('away')}" for m in disputed[:5])
        note_parts.append(f"missing = unplayed/postponed + DISPUTED (held ungraded): {names}")
    elif missing:
        note_parts.append(f"missing = {len(missing)} fixtures with no played result (unplayed/postponed)")
    return {"with_result": results_doc.get("fixtures_with_result"),
            "missing": results_doc.get("missing_count", len(missing)),
            "confirmed": delta.get("confirmed"),
            "filled_by_second_source": delta.get("filled"),
            "disputed": len(disputed) if disputed else delta.get("disputed"),
            "unplayed": counts.get("unplayed", len(unplayed)),
            "note": " ".join(note_parts) if note_parts else "all fixtures with a played result were fetched"}


def slips_won_list(scores):
    """Slip names that WON (every leg settled, none lost), from scores.json."""
    won = []
    for name, entry in (scores.get("slips") or {}).items():
        stats = (entry or {}).get("stats") or {}
        verdict = stats.get("slip_verdict")
        n_loss = stats.get("n_loss") or 0
        n_unsettled = stats.get("n_unsettled") or 0
        n = stats.get("n") or 0
        n_graded = stats.get("n_graded") or 0
        if verdict == "W" or (n and n_graded == n and n_loss == 0):
            won.append(name)
        elif verdict == "L" or n_loss > 0:
            pass
        elif n_unsettled:
            pass
    return won


def not_gradeable_text(picks):
    """Human-readable breakdown of the not-gradeable picks, by reason."""
    from collections import Counter
    reasons = Counter()
    for pick in picks:
        if grade_outcome(pick) == "not_gradeable":
            reason = ((pick.get("grade") or {}).get("reason") or "no reason recorded")
            reasons[reason] += 1
    total = sum(reasons.values())
    if total == 0:
        return "0"
    parts = [f"{n} {r}" for r, n in reasons.most_common()]
    return f"{total} - " + "; ".join(parts)


def build_day_record(date_iso, run_dir, scores, results_doc, fetch_note,
                     prev_entry, verdicts_source):
    """The calibration_tracker.json day entry for this scored day. Fields
    the morning scoring owns are computed fresh; fields owned by other
    tools are carried over from the previous entry when one exists."""
    picks = list(scores.get("picks") or [])
    head = headline_picks(picks)
    lab = labelled_picks(picks)
    summary = scores.get("summary") or {}
    overall = summary.get("overall") or {}
    calibration = summary.get("calibration") or {}
    counts = grade_counts(head)
    hit_rate = overall.get("hit_rate")
    profit = overall.get("profit_units")
    roi = overall.get("roi")
    t_stat = roi_t_stat(head)
    if t_stat is None:
        roi_note = "t-statistic could not be computed (too few settled legs)."
    elif abs(t_stat) < 2:
        roi_note = "NOISE, not evidence of skill (|t| < 2). Do not move weights on this day alone."
    else:
        roi_note = f"EVIDENCE (|t| = {abs(t_stat):.2f} >= 2). Worth a look at the weekly review, not a weight move on its own."

    board_note = (prev_entry or {}).get("board") or ""
    scored_note = f"scored by the morning loop (final word on the board)"
    if fetch_note:
        scored_note += f"; results fetch note: {fetch_note}"
    if board_note:
        board = board_note if "morning loop" in board_note else board_note + f"; {scored_note}"
    else:
        board = f"delivered (verdicts from {verdicts_source}); {scored_note}"

    claimed = claimed_block(head, hit_rate)
    clv = summary.get("clv") or {}
    sharp = summary.get("sharp_clv") or {}
    record = {
        "date": date_iso,
        "board": board,
        "fixtures": len(picks) + sum(
            1 for _ in (results_doc.get("missing") or [])) if results_doc else len(picks),
        "picks": counts,
        "labelled_separate": grade_counts(lab),
        "hit_rate": hit_rate,
        "profit_units": profit,
        "roi": roi,
        "roi_t_stat": t_stat,
        "roi_note": roi_note,
        "brier_primary": brier_block(calibration),
        "by_market_family": family_block(summary.get("by_market_family")),
        "by_odds_band": band_block(summary.get("by_odds_band")),
        "claimed_confidence_vs_hit_rate": claimed,
        "claimed_probability_v2": {
            "tracker_version": 2,
            "source": claimed["source"],
            "source_field": claimed["source_field"],
            "scale": claimed["scale"],
            "basis": claimed["basis"],
            "denominator": claimed["denominator"],
            "present": claimed["present"],
            "missing": claimed["missing"],
            "invalid": claimed["invalid"],
            "excluded": claimed["excluded"],
            "conflict_count": claimed["conflict_count"],
            "mean_claimed_fraction":
                claimed["mean_claimed_fraction"],
            "gap_fraction": claimed["gap_fraction"],
            "brier": claimed["brier"],
            "brier_status": claimed["brier_status"],
            "log_loss": claimed["log_loss"],
            "log_loss_status": claimed["log_loss_status"],
            "input_artefact_hashes": scores.get(
                "input_artefact_hashes"),
            "scored_record_hash": scores.get("scored_record_hash"),
            "legacy_claimed_scale": None,
            "legacy_claimed_source": None,
            "legacy_claimed_scale_reason":
                "legacy_tracker_no_scale_or_source_field",
            "legacy_mirror_reason":
                "legacy mirrors unbound, null never converted",
        },
        "clv": {"mean_log": clv.get("mean_clv_log"),
                "n_with_closing": clv.get("n_with_closing_price"),
                "coverage": clv.get("closing_price_coverage"),
                "note": (f"mean log CLV {clv.get('mean_clv_log')} over "
                         f"{clv.get('n_with_closing_price')}/{len(head)} headline picks with a usable close"
                         ) if clv.get("n_with_closing_price") is not None else "Not publicly available - no closing prices for this day"},
        "sharp_clv_pinnacle": {"mean_pct": sharp.get("mean_sharp_clv_pct"),
                               "n_with_sharp": sharp.get("n_with_sharp_price"),
                               "coverage": sharp.get("sharp_price_coverage"),
                               "note": sharp.get("note") or "Not publicly available - no sharp closing prices for this day"},
        "results": results_block(results_doc),
        "slips_won": slips_won_list(scores),
        "not_gradeable_picks": not_gradeable_text(picks),
    }
    # Carry over blocks owned by other tools (never invent them, never drop them).
    for key in ("brier_triptych_health_check", "health_check_exit",
                "health_gates", "learning_rows", "verifier_comparison",
                "slips_note", "files"):
        if prev_entry is not None and prev_entry.get(key) is not None:
            record[key] = prev_entry[key]
    if "files" not in record:
        record["files"] = ["results.json", "scores.json", "outcome_rows.json",
                           "ledger.json", "postmortem_%s.json" % date_iso,
                           "postmortem_%s.html" % date_iso]
    else:
        # The post-mortem strip is this run's own artifact: always list it,
        # even when the rest of the files list came from the previous entry.
        for name in ("postmortem_%s.json" % date_iso,
                     "postmortem_%s.html" % date_iso):
            if name not in record["files"]:
                record["files"].append(name)
    if _cs is not None:
        record = _cs.annotate_day(record)
        # CLV here is SportyBet-close only until a sharp close returns;
        # never present it as sharp CLV (Batch F2).
        record["clv"]["basis"] = "SportyBet-close only"
        if record["clv"].get("note"):
            record["clv"]["note"] += " (SportyBet-close only; no sharp close)"
    return record


def upsert_tracker_day(tracker_path, day_record):
    """Insert or replace one day in calibration_tracker.json (sorted by
    date). Returns (n_days, is_new). Writes a backup first."""
    tracker = load_json(tracker_path) or {"description": "", "days": []}
    if not tracker.get("description"):
        tracker["description"] = (
            "Rolling 30-day calibration tracker for the GOAT AI daily board. "
            "One row per scored board date. After 30 scored days this replaces "
            "the interim implied-probability band map.")
    days = list(tracker.get("days") or [])
    is_new = True
    for i, day in enumerate(days):
        if day.get("date") == day_record["date"]:
            days[i] = day_record
            is_new = False
            break
    else:
        days.append(day_record)
    days.sort(key=lambda d: d.get("date") or "")
    if _cs is not None:
        days = [_cs.annotate_day(d) for d in days]
    tracker["days"] = days
    backup = tracker_path + ".bak-" + day_record["date"]
    if os.path.exists(tracker_path):
        with open(tracker_path, "rb") as src, open(backup, "wb") as dst:
            dst.write(src.read())
    atomic_write_json(tracker_path, tracker)
    return len(days), is_new


# ---------------------------------------------------------------- post-mortem
def best_worst(picks, limit=3):
    """Top won legs and top lost legs by taken odds (the biggest wins and
    the worst misses -- the high-odds legs that lost are the surprises)."""
    won = [p for p in picks if grade_word(p) in ("WIN", "HALF-WIN")
           and isinstance(p.get("odds"), (int, float))]
    lost = [p for p in picks if grade_word(p) in ("LOSS", "HALF-LOSS")
            and isinstance(p.get("odds"), (int, float))]
    won.sort(key=lambda p: -p["odds"])
    lost.sort(key=lambda p: -p["odds"])
    return won[:limit], lost[:limit]


def leg_line(pick):
    # F-240 correction (9 Dec 2026): the strip consumes only scores.json
    # graded legs (build_postmortem filters on grade outcome), and leg_line
    # now carries eventId so two same-name fixtures are distinguishable
    # at a glance. The 8 Dec strip's Bayern-Slavia corners LOSS is the
    # SENIOR leg (sr:match:74166062, gismo counts, BE-confirmed); the youth
    # leg (sr:match:74560736) is correctly held no_result and never
    # surfaces here.
    return {"fixture": f"{pick.get('home')} v {pick.get('away')}",
            "league": pick.get("league"),
            "eventId": pick.get("eventId"),
            "market": pick.get("market"),
            "outcome": pick.get("outcome"),
            "specifier": pick.get("specifier"),
            "odds": pick.get("odds"),
            "result": pick.get("result"),
            "grade": grade_word(pick),
            "confidence": pick.get("confidence")}


def build_postmortem(date_iso, run_dir, scores, results_doc, day_record):
    """The post-mortem strip: JSON + standalone HTML in the run folder."""
    picks = list(scores.get("picks") or [])
    head = headline_picks(picks)
    summary = scores.get("summary") or {}
    overall = summary.get("overall") or {}
    counts = day_record["picks"]
    claimed = day_record["claimed_confidence_vs_hit_rate"]
    best, worst = best_worst(head)
    bands = []
    for row in scores.get("by_confidence_band") or []:
        bands.append({"band": row.get("band"), "n": row.get("n"),
                      "n_graded": row.get("n_graded"),
                      "band_midpoint_fraction": row.get(
                          "band_midpoint_fraction", row.get("claimed")),
                      "band_midpoint_label":
                          "band midpoint diagnostic only, not signed "
                          "claimed probability",
                      "hit_rate": row.get("hit_rate"),
                      "band_midpoint_gap": row.get(
                          "band_midpoint_gap", row.get("gap"))})
    clv = summary.get("clv") or {}
    missing = (results_doc or {}).get("missing") or []
    no_result_picks = [p for p in head if grade_outcome(p) == "no_result"]
    strip = {
        "date": date_iso,
        "scored_at_wat": datetime.now(WAT).strftime("%Y-%m-%d %H:%M WAT"),
        "headline": {
            "selections": counts["selections"],
            "settled": counts["graded"],
            "win": counts["win"], "loss": counts["loss"], "push": counts["push"],
            "hit_rate": overall.get("hit_rate"),
            "mean_claimed_confidence": claimed.get("mean_claimed_confidence_graded"),
            "profit_units": overall.get("profit_units"),
            "roi": overall.get("roi"),
        },
        "labelled_separate": day_record.get("labelled_separate")
            or grade_counts(labelled_picks(picks)),
        "bands": bands,
        "best_wins": [leg_line(p) for p in best],
        "worst_misses": [leg_line(p) for p in worst],
        "clv": {"mean_pct": clv.get("mean_clv_pct"),
                "n_with_closing": clv.get("n_with_closing_price"),
                "coverage": clv.get("closing_price_coverage")},
        "unscored": {
            "no_result": len(no_result_picks),
            "no_result_fixtures": [{"fixture": f"{p.get('home')} v {p.get('away')}",
                                    "reason": "no final result fetched"} for p in no_result_picks[:10]],
            "not_gradeable": counts["not_gradeable"],
            "not_gradeable_breakdown": day_record["not_gradeable_picks"],
            "results_missing": len(missing),
        },
        "slips_won": day_record["slips_won"],
        "note": ("Headline counts clean selections only; gate-labelled "
                 "board-only selections are scored separately "
                 "(labelled_separate) and never enter the headline. "
                 "Confidence is agent judgement until 30 scored days exist. "
                 "Profit is notional: 1 unit per leg, for measuring only. "
                 "Fixtures with no final result stay unscored, never guessed."),
    }
    return strip


def strip_html(date_iso, strip, weekday):
    """Standalone HTML page for the post-mortem strip (same design family)."""
    h = strip["headline"]
    rows = []
    rows.append(f"<div class=\"statgrid\">")
    rows.append(f"<div class=\"stat\"><b>{h['settled']} of {h['selections']}</b>Legs settled</div>")
    rows.append(f"<div class=\"stat\"><b>{h['win']}</b>Won</div>")
    rows.append(f"<div class=\"stat\"><b>{h['loss']}</b>Lost</div>")
    rows.append(f"<div class=\"stat\"><b>{h['push']}</b>Pushes</div>")
    rows.append(f"<div class=\"stat\"><b>{fmt_pct(h['hit_rate'])}</b>Hit rate</div>")
    rows.append(f"<div class=\"stat\"><b>{fmt_units(h['profit_units'])} units</b>Profit ({fmt_roi(h['roi'])})</div>")
    rows.append("</div>")
    claim = h.get("mean_claimed_confidence")
    if claim is not None and h.get("hit_rate") is not None:
        if h["hit_rate"] > claim / 100:
            verdict = "the board under-claimed"
        elif h["hit_rate"] < claim / 100:
            verdict = "the board over-claimed"
        else:
            verdict = "claimed confidence matched the hit rate"
        rows.append(f"<p>Hit rate {fmt_pct(h['hit_rate'])} against {claim:.1f}% mean "
                    f"claimed confidence — {verdict}.</p>")
    if strip["bands"]:
        rows.append("<h2>By confidence band</h2><div class=\"scroll\"><table>"
                    "<tr><th>Band</th><th>Band midpoint diagnostic</th><th>Hit rate</th><th>Gap</th><th>Legs</th></tr>")
        for b in strip["bands"]:
            gap = b.get("band_midpoint_gap", b.get("gap"))
            gap_txt = f"{gap:+.1%}" if isinstance(gap, (int, float)) else "—"
            cls = "neg" if isinstance(gap, (int, float)) and gap <= -0.10 else (
                "pos" if isinstance(gap, (int, float)) and gap >= 0.10 else "")
            rows.append(f"<tr><td>{esc(b.get('band'))}</td><td class=\"num\">{fmt_pct(b.get('band_midpoint_fraction', b.get('claimed')))}</td>"
                        f"<td class=\"num\">{fmt_pct(b.get('hit_rate'))}</td>"
                        f"<td class=\"num {cls}\">{gap_txt}</td>"
                        f"<td class=\"num\">{b.get('n_graded') or '—'}</td></tr>")
        rows.append("</table></div>")
        rows.append("<p class=\"meta\">Gap is hit rate minus band midpoint diagnostic, never signed claimed probability. "
                    "A band 10 points or more below its claim is over-confident; "
                    "10 points or more above it under-claimed.</p>")
    for title, legs in (("Best wins", strip["best_wins"]),
                        ("Worst misses", strip["worst_misses"])):
        if not legs:
            continue
        rows.append(f"<h2>{title}</h2><div class=\"scroll\"><table>"
                    "<tr><th>Fixture</th><th>Market</th><th>Odds</th><th>Score</th></tr>")
        for leg in legs:
            meta = esc(leg.get('league'))
            if leg.get('eventId'):
                meta += f" · {esc(leg.get('eventId'))}"
            rows.append(f"<tr><td>{esc(leg['fixture'])}<br><span class=\"meta\">{meta}</span></td>"
                        f"<td>{esc(leg.get('market') or '')} — {esc(leg.get('outcome') or '')}</td>"
                        f"<td class=\"num\">{fmt_odds(leg.get('odds'))}</td>"
                        f"<td class=\"num\">{esc(leg.get('result') or '—')}</td></tr>")
        rows.append("</table></div>")
    clv = strip["clv"]
    if clv.get("n_with_closing"):
        mean_pct = clv.get("mean_pct")
        mean_txt = f"{mean_pct:+.2f}%" if isinstance(mean_pct, (int, float)) else "—"
        rows.append(f"<p>Closing line value: {mean_txt} "
                    f"over {clv['n_with_closing']} legs with a closing price "
                    f"({fmt_pct(clv.get('coverage'))} coverage).</p>")
    else:
        rows.append("<p>Closing line value: Not publicly available — no closing prices for this day.</p>")
    u = strip["unscored"]
    rows.append(f"<p>{u['no_result']} legs still have no result and "
                f"{u['not_gradeable']} finished but could not be graded "
                f"({esc(u['not_gradeable_breakdown'])}). They stay unscored, never guessed.</p>")
    if strip["slips_won"]:
        rows.append(f"<p>Slips won: {esc(', '.join(strip['slips_won']))}.</p>")
    rows.append(f"<p class=\"meta\">{esc(strip['note'])}</p>")
    body = "\n".join(rows)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Post-mortem — {esc(date_iso)}</title><style>{CSS}</style></head>
<body><main>
<h1>Post-mortem — {esc(weekday)} {esc(date_iso)}</h1>
<p class="sub">The morning scoring's final word on yesterday's board. Scored {esc(strip['scored_at_wat'])}.</p>
{body}
<footer>Confidence is agent judgement until 30 scored days exist. Profit is notional: 1 unit per leg, for measuring only — no money was staked.</footer>
</main></body></html>
"""


# ---------------------------------------------------------------- tracker doc
def derive_bands_from_picks(picks):
    """The scorer's by_confidence_band rows, derived from the picks when the
    scores file predates that table (1-4 Dec scores.json has none). Same
    bucketing: 10-point band of the printed confidence, band midpoint diagnostic,
    hit rate = wins over decisive legs."""
    buckets = {}
    for pick in picks:
        conf = pick.get("confidence")
        if not isinstance(conf, (int, float)):
            continue
        lo = int(conf // 10) * 10
        band = f"{lo}-{lo + 10}%"
        b = buckets.setdefault(band, {"n": 0, "n_graded": 0, "n_win": 0,
                                      "n_loss": 0, "n_push": 0,
                                      "band_midpoint_fraction": (lo + 5) / 100.0})
        b["n"] += 1
        outcome = grade_outcome(pick)
        if outcome in ("W", "V"):
            b["n_graded"] += 1
            b["n_win"] += 1
        elif outcome in ("L", "U"):
            b["n_graded"] += 1
            b["n_loss"] += 1
        elif outcome == "P":
            b["n_graded"] += 1
            b["n_push"] += 1
    rows = []
    for band, b in sorted(buckets.items()):
        decisive = b["n_win"] + b["n_loss"]
        rows.append({"band": band, "n": b["n"], "n_graded": b["n_graded"],
                     "n_win": b["n_win"], "n_loss": b["n_loss"],
                     "n_push": b["n_push"],
                     "hit_rate": (b["n_win"] / decisive) if decisive else None,
                     "band_midpoint_fraction": b["band_midpoint_fraction"],
                     "band_midpoint_label":
                         "band midpoint diagnostic only, not signed "
                         "claimed probability",
                     "band_midpoint_gap": ((b["n_win"] / decisive)
                                           - b["band_midpoint_fraction"])
                     if decisive else None})
    return rows


def aggregate_bands(runs_root, days):
    """Accumulated per-confidence-band claimed vs hit rate, from each scored
    day's scores.json by_confidence_band. Returns (rows, missing_days)."""
    agg = {}
    missing = []
    for day in days:
        if _cs is not None and not _cs.annotate_day(day)["calibration_eligible"]:
            continue  # non-comparable rows never enter the sample (F1)
        date_iso = day.get("date")
        scores = load_json(os.path.join(runs_root, date_iso, "scores.json"))
        if scores is None:
            missing.append(date_iso)
            continue
        rows = scores.get("by_confidence_band") or []
        if not rows:
            rows = derive_bands_from_picks(scores.get("picks") or [])
        for row in rows:
            band = row.get("band")
            if band is None:
                continue
            a = agg.setdefault(band, {"n": 0, "n_graded": 0, "n_win": 0,
                                      "n_loss": 0, "claimed_w": 0.0,
                                      "days": 0})
            a["n"] += row.get("n") or 0
            a["n_graded"] += row.get("n_graded") or 0
            a["n_win"] += row.get("n_win") or 0
            a["n_loss"] += row.get("n_loss") or 0
            midpoint = row.get("band_midpoint_fraction",
                               row.get("claimed"))
            if isinstance(midpoint, (int, float)) and row.get("n_graded"):
                a["claimed_w"] += midpoint * row["n_graded"]
            a["days"] += 1
    out = []
    for band, a in sorted(agg.items()):
        decisive = a["n_win"] + a["n_loss"]
        claimed = (a["claimed_w"] / a["n_graded"]) if a["n_graded"] else None
        hit = (a["n_win"] / decisive) if decisive else None
        gap = (hit - claimed) if (hit is not None and claimed is not None) else None
        out.append({"band": band, "n": a["n"], "n_graded": a["n_graded"],
                    "n_win": a["n_win"], "n_loss": a["n_loss"],
                    "band_midpoint_fraction": claimed,
                    "band_midpoint_label":
                        "band midpoint diagnostic only, not signed "
                        "claimed probability",
                    "hit_rate": hit, "band_midpoint_gap": gap,
                    "days": a["days"]})
    return out, missing


def aggregate_families(runs_root, days):
    """Accumulated per-family hit rate + ROI, with mean board confidence
    computed from the picks themselves. Historical pick confidence was
    not validated as the signed claimed probability, so the mean is a
    diagnostic only and feeds no headline, tracker, Brier, or learning
    field."""
    agg = {}
    missing = []
    for day in days:
        if _cs is not None and not _cs.annotate_day(day)["calibration_eligible"]:
            continue
        date_iso = day.get("date")
        scores = load_json(os.path.join(runs_root, date_iso, "scores.json"))
        if scores is None:
            missing.append(date_iso)
            continue
        for pick in headline_picks(scores.get("picks")):  # F-349
            fam = pick.get("market_family") or "unknown"
            a = agg.setdefault(fam, {"n": 0, "n_graded": 0, "n_win": 0,
                                     "n_loss": 0, "n_push": 0,
                                     "profit": 0.0, "claimed_w": 0.0})
            a["n"] += 1
            outcome = grade_outcome(pick)
            conf = pick.get("confidence")
            if outcome in ("W", "V"):
                a["n_graded"] += 1
                a["n_win"] += 1
                if isinstance(conf, (int, float)):
                    a["claimed_w"] += conf
            elif outcome in ("L", "U"):
                a["n_graded"] += 1
                a["n_loss"] += 1
                if isinstance(conf, (int, float)):
                    a["claimed_w"] += conf
            elif outcome == "P":
                a["n_graded"] += 1
                a["n_push"] += 1
                if isinstance(conf, (int, float)):
                    a["claimed_w"] += conf
            profit = pick_profit(pick)
            if isinstance(profit, (int, float)):
                a["profit"] += profit
    out = []
    for fam, a in sorted(agg.items(), key=lambda kv: -kv[1]["n_graded"]):
        if a["n_graded"] == 0:
            continue  # a family with no settled leg has nothing to say yet
        decisive = a["n_win"] + a["n_loss"]
        hit = (a["n_win"] / decisive) if decisive else None
        mean_board = (a["claimed_w"] / a["n_graded"]) / 100 if a["n_graded"] and a["claimed_w"] else None
        gap = (hit - mean_board) if (hit is not None and mean_board is not None) else None
        out.append({"family": fam, "n": a["n"], "n_graded": a["n_graded"],
                    "n_win": a["n_win"], "n_loss": a["n_loss"],
                    "n_push": a["n_push"], "hit_rate": hit,
                    "mean_board_confidence_fraction": mean_board,
                    "mean_board_confidence_label":
                        "mean board confidence diagnostic only, not "
                        "signed claimed probability",
                    "gap": gap,
                    "profit_units": a["profit"],
                    "roi": (a["profit"] / a["n_graded"]) if a["n_graded"] else None})
    return out, missing


def tracker_doc_html(tracker, runs_root, latest_strip, generated_at):
    """The user-visible 30-day calibration tracker document."""
    all_days = list(tracker.get("days") or [])
    if _cs is not None:
        counts = _cs.sample_counts(all_days)
        brier_skill = _cs.brier_skill_vs_market(all_days)
        days = _cs.eligible_days(all_days)
    else:
        counts, brier_skill, days = None, {}, all_days
    n_days = len(days)
    tot_sel = sum((d.get("picks") or {}).get("selections") or 0 for d in days)
    tot_graded = sum((d.get("picks") or {}).get("graded") or 0 for d in days)
    tot_win = sum((d.get("picks") or {}).get("win") or 0 for d in days)
    tot_loss = sum((d.get("picks") or {}).get("loss") or 0 for d in days)
    tot_push = sum((d.get("picks") or {}).get("push") or 0 for d in days)
    tot_profit = sum(d.get("profit_units") or 0 for d in days)
    decisive = tot_win + tot_loss
    hit = (tot_win / decisive) if decisive else None
    roi = (tot_profit / tot_graded) if tot_graded else None
    # Brier, weighted by decisive legs per day.
    brier_m = brier_k = brier_w = 0.0
    for d in days:
        bp = d.get("brier_primary") or {}
        n = ((d.get("picks") or {}).get("win") or 0) + ((d.get("picks") or {}).get("loss") or 0)
        if bp.get("model") is not None and bp.get("market") is not None and n:
            brier_m += bp["model"] * n
            brier_k += bp["market"] * n
            brier_w += n
    brier_model = (brier_m / brier_w) if brier_w else None
    brier_market = (brier_k / brier_w) if brier_w else None

    bands, band_missing = aggregate_bands(runs_root, days)
    families, _fam_missing = aggregate_families(runs_root, days)

    out = [f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>GOAT AI Calibration Tracker — 30-day record</title><style>{CSS}</style></head>
<body><main>
<h1>GOAT AI Calibration Tracker</h1>
<p class="sub">A running record of claimed confidence against what actually landed.
Updated each morning by the morning scoring loop. Generated {esc(generated_at)}.</p>
<div class="card"><p><b>{n_days} of {TARGET_DAYS} scored days.</b> After 30 scored days
this record replaces the interim implied-probability band map with a calibration
fitted on our own results. Until then, confidence is <b>agent judgement</b>, not a
fitted model, and no weight moves on a single day alone.</p></div>
<h2>Overall so far</h2>
<div class="statgrid">
<div class="stat"><b>{tot_graded} of {tot_sel}</b>Legs settled</div>
<div class="stat"><b>{tot_win}</b>Won</div>
<div class="stat"><b>{tot_loss}</b>Lost</div>
<div class="stat"><b>{tot_push}</b>Pushes</div>
<div class="stat"><b>{fmt_pct(hit)}</b>Hit rate</div>
<div class="stat"><b>{fmt_units(tot_profit)} units</b>Profit ({fmt_roi(roi)})</div>
<div class="stat"><b>{fmt_pct(brier_model, 3) if brier_model is not None else '—'}</b>Brier, ours</div>
<div class="stat"><b>{fmt_pct(brier_market, 3) if brier_market is not None else '—'}</b>Brier, market</div>
</div>
<p>Brier is the mean squared error of the stated chance against the outcome —
lower is better. Ours is below the market's when the model is ahead.
Brier skill vs market: <b>{brier_skill.get('brier_skill_vs_market') if brier_skill.get('brier_skill_vs_market') is None else round(brier_skill['brier_skill_vs_market'], 4)}</b>
(1 - ours/market over {brier_skill.get('n_decisive', 0)} decisive legs on comparable
delivered boards; positive beats the de-vigged market). CLV below is
<b>SportyBet-close only</b> until a sharp close returns.</p>
<p>Calibration sample: {counts['before']['days'] if counts else n_days} tracker days /
{counts['before']['graded'] if counts else tot_graded} graded before cleanup;
{counts['after']['days'] if counts else n_days} comparable delivered-board days /
{counts['after']['graded'] if counts else tot_graded} graded after. Excluded as
non-comparable: {esc(', '.join(counts['excluded_dates'])) if counts and counts['excluded_dates'] else 'none'}.
Fitted calibration uses only comparable delivered-board rows, judged on held-out days.</p>
"""]
    out.append("<h2>Band midpoint diagnostic vs settled hit rate, by band</h2>")
    out.append("<p>Accumulated across comparable delivered boards only. The band "
               "midpoint is a diagnostic only, not signed claimed probability. Gap is "
               "hit rate minus band midpoint; overconfidence gap is band midpoint minus "
               "hit rate (positive = midpoint above what landed). A band 10 points or "
               "more below its midpoint is over-confident.</p>")
    out.append("<div class=\"scroll\"><table><tr><th>Band</th>"
               "<th>Band midpoint (diagnostic)</th><th>Hit rate</th>"
               "<th>Gap</th><th>Overconfidence gap</th><th>Legs settled</th><th>Days</th></tr>")
    for b in bands:
        gap = b.get("band_midpoint_gap", b.get("gap"))
        gap_txt = f"{gap:+.1%}" if isinstance(gap, (int, float)) else "—"
        cls = "neg" if isinstance(gap, (int, float)) and gap <= -0.10 else (
            "pos" if isinstance(gap, (int, float)) and gap >= 0.10 else "")
        flag = " — over-confident" if cls == "neg" else (" — under-confident" if cls == "pos" else "")
        out.append(f"<tr><td>{esc(b['band'])}</td><td class=\"num\">{fmt_pct(b.get('band_midpoint_fraction', b.get('claimed')))}</td>"
                   f"<td class=\"num\">{fmt_pct(b.get('hit_rate'))}</td>"
                   f"<td class=\"num {cls}\">{gap_txt}{flag}</td>"
                   f"<td class=\"num {cls}\">{f'{-gap:+.1%}' if isinstance(gap, (int, float)) else '—'}</td>"
                   f"<td class=\"num\">{b['n_graded']}</td><td class=\"num\">{b['days']}</td></tr>")
    out.append("</table></div>")
    if band_missing:
        out.append(f"<p class=\"warn\">Band history is missing for {esc(', '.join(band_missing))} "
                   f"— those days' scores files were not found, so their legs are not in this table.</p>")
    out.append("<h2>By market family</h2>")
    out.append("<p>Same accumulation, split by market family. Mean board confidence "
               "is the mean confidence printed on the board for that family's graded "
               "legs, a diagnostic only, not signed claimed probability.</p>")
    out.append("<div class=\"scroll\"><table><tr><th>Family</th>"
               "<th>Mean board confidence (diagnostic)</th><th>Hit rate</th>"
               "<th>Gap</th><th>Legs settled</th><th>Profit</th><th>Return</th></tr>")
    for f in families:
        gap = f.get("gap")
        gap_txt = f"{gap:+.1%}" if isinstance(gap, (int, float)) else "—"
        cls = "neg" if isinstance(gap, (int, float)) and gap <= -0.10 else (
            "pos" if isinstance(gap, (int, float)) and gap >= 0.10 else "")
        flag = " — over-confident" if cls == "neg" else (" — under-confident" if cls == "pos" else "")
        out.append(f"<tr><td>{esc(f['family'])}</td><td class=\"num\">{fmt_pct(f.get('mean_board_confidence_fraction'))}</td>"
                   f"<td class=\"num\">{fmt_pct(f.get('hit_rate'))}</td>"
                   f"<td class=\"num {cls}\">{gap_txt}{flag}</td>"
                   f"<td class=\"num\">{f['n_graded']}</td>"
                   f"<td class=\"num\">{fmt_units(f.get('profit_units'))}</td>"
                   f"<td class=\"num\">{fmt_roi(f.get('roi'))}</td></tr>")
    out.append("</table></div>")
    out.append("<h2>Day by day</h2>")
    out.append("<div class=\"scroll\"><table><tr><th>Date</th><th>Legs</th><th>Settled</th>"
               "<th>Won</th><th>Lost</th><th>Push</th><th>Hit rate</th><th>Profit</th>"
               "<th>Return</th><th>Brier ours / market</th><th>CLV (SportyBet-close only)</th></tr>")
    for d in all_days:
        p = d.get("picks") or {}
        bp = d.get("brier_primary") or {}
        clv = d.get("clv") or {}
        brier_txt = (f"{bp['model']:.3f} / {bp['market']:.3f}"
                     if bp.get("model") is not None and bp.get("market") is not None else "—")
        clv_txt = (f"{clv.get('mean_log'):+.4f} ({clv.get('n_with_closing')} legs)"
                   if clv.get("mean_log") is not None else "—")
        label = "" if (_cs is None or _cs.annotate_day(d)["comparable"]) else " (non-comparable, excluded)"
        out.append(f"<tr><td>{esc(d.get('date'))}{esc(label)}</td>"
                   f"<td class=\"num\">{p.get('selections') or '—'}</td>"
                   f"<td class=\"num\">{p.get('graded') or '—'}</td>"
                   f"<td class=\"num\">{p.get('win') or '—'}</td>"
                   f"<td class=\"num\">{p.get('loss') or '—'}</td>"
                   f"<td class=\"num\">{p.get('push') or '—'}</td>"
                   f"<td class=\"num\">{fmt_pct(d.get('hit_rate'))}</td>"
                   f"<td class=\"num\">{fmt_units(d.get('profit_units'))}</td>"
                   f"<td class=\"num\">{fmt_roi(d.get('roi'))}</td>"
                   f"<td class=\"num\">{brier_txt}</td><td class=\"num\">{clv_txt}</td></tr>")
    out.append("</table></div>")
    if latest_strip:
        out.append("<h2>Latest post-mortem</h2>")
        h = latest_strip["headline"]
        out.append(f"<div class=\"card\"><p><b>{esc(latest_strip['date'])}:</b> "
                   f"{h['win']} won, {h['loss']} lost, {h['push']} pushed — "
                   f"{h['settled']} settled of {h['selections']} picked. "
                   f"Hit rate {fmt_pct(h['hit_rate'])} against "
                   f"{h.get('mean_claimed_confidence')}% mean claimed confidence. "
                   f"Profit {fmt_units(h['profit_units'])} ({fmt_roi(h['roi'])}).</p>")
        best = latest_strip["best_wins"][:3]
        worst = latest_strip["worst_misses"][:3]
        if best:
            out.append("<p><b>Best wins:</b> " + "; ".join(
                f"{esc(b['fixture'])} {esc(b.get('market') or '')} @{fmt_odds(b.get('odds'))}"
                for b in best) + ".</p>")
        if worst:
            out.append("<p><b>Worst misses:</b> " + "; ".join(
                f"{esc(w['fixture'])} {esc(w.get('market') or '')} @{fmt_odds(w.get('odds'))}"
                for w in worst) + ".</p>")
        out.append("</div>")
    out.append("""<p class="meta">Unavailable data is recorded as "Not publicly available", never estimated.
Fixtures with no final result stay unscored, never guessed. Profit is notional: 1 unit per
leg, for measuring only — no money was staked. Source: the scored boards in the daily run
folders and hidden_files/calibration_tracker.json.</p>
<footer>GOAT AI — Game Outcome AI Technologies. Confidence is agent judgement until
30 scored days exist.</footer>
</main></body></html>""")
    return "\n".join(out)


def plain_summary(date_iso, weekday, strip, n_days, is_new, fetch_note):
    """The plain-English summary the cron pastes into chat."""
    h = strip["headline"]
    claim = h.get("mean_claimed_confidence")
    lines = [f"MORNING SCORING — {weekday} {date_iso} (final)"]
    lines.append(f"{h['selections']} selections, {h['settled']} settled: "
                 f"{h['win']} won, {h['loss']} lost, {h['push']} pushed.")
    if claim is not None and h.get("hit_rate") is not None:
        direction = ("under-claimed" if h["hit_rate"] > claim / 100
                     else "over-claimed" if h["hit_rate"] < claim / 100
                     else "right on the claim")
        lines.append(f"Hit rate {fmt_pct(h['hit_rate'])} against {claim:.1f}% mean "
                     f"claimed confidence — the board {direction}.")
    lines.append(f"Profit {fmt_units(h['profit_units'])} units ({fmt_roi(h['roi'])} return).")
    if strip["best_wins"]:
        b = strip["best_wins"][0]
        lines.append(f"Best win: {b['fixture']} {b.get('market') or ''} "
                     f"@{fmt_odds(b.get('odds'))} ({b.get('result')}).")
    if strip["worst_misses"]:
        w = strip["worst_misses"][0]
        lines.append(f"Worst miss: {w['fixture']} {w.get('market') or ''} "
                     f"@{fmt_odds(w.get('odds'))} ({w.get('result')}).")
    clv = strip["clv"]
    if clv.get("n_with_closing"):
        mean_pct = clv.get("mean_pct")
        mean_txt = f"{mean_pct:+.2f}%" if isinstance(mean_pct, (int, float)) else "—"
        lines.append(f"Closing line value {mean_txt} over "
                     f"{clv['n_with_closing']} legs with a closing price "
                     f"({fmt_pct(clv.get('coverage'))} coverage).")
    u = strip["unscored"]
    if u["no_result"] or u["not_gradeable"]:
        lines.append(f"{u['no_result']} legs still have no result; "
                     f"{u['not_gradeable']} finished but could not be graded.")
    if fetch_note:
        lines.append(f"Note: {fetch_note}")
    lines.append(f"Calibration tracker: {n_days} of {TARGET_DAYS} scored days"
                 + (" (new day added)." if is_new else " (day re-scored)."))
    return "\n".join(lines)


def results_fetch_argv(run_dir, date_iso):
    """argv for the morning results fetch (F-238 late settlement).

    The fetch input is the run's events.json PLUS its early_events.json
    when one exists: the 01:00 sweep drops already-kicked-off fixtures
    from events.json as "early-pass owned", so events.json alone never
    contains them and their legs stayed no_result forever (7 Dec 2026:
    9 of the 10 no-result legs). Merging them here is the standing
    late-settlement pass — every future morning fetch covers the
    delivered board, and re-running morning_scoring.py --date <a prior
    day> late-settles that day too.
    """
    argv = [sys.executable, os.path.join(FILES, "results_fetch.py"),
            "--run-dir", run_dir, "--date", date_iso]
    early_path = os.path.join(run_dir, "early_events.json")
    if os.path.exists(early_path):
        argv += ["--include-events", early_path]
    return argv


def publish_promotion_measurement(run_dir, date_iso):
    """Write promotion and story measurement beside the scored board.

    This is the live caller for the shadow feed, promotion report and
    story promotion record. It recommends only. It flips no flag,
    changes no pick and books nothing. Missing settled rows produce
    an explicit empty report instead of silence.
    """
    import glob as _glob
    import learning as _learning
    import promotion_report as _promotion
    import shadow as _shadow
    import shadow_feed as _feed
    import story_shadow as _story

    learning_rows = _learning.load_outcomes(
        os.path.join(run_dir, "outcomes.jsonl"))
    promotion_rows, skipped = _feed.to_promotion_rows(learning_rows)
    story_rows = []
    for path in sorted(_glob.glob(
            os.path.join(run_dir, "story_shadow_rows_*.json"))):
        doc = load_json(path) or []
        rows = doc.get("rows") if isinstance(doc, dict) else doc
        if isinstance(rows, list):
            story_rows.extend(rows)
    flags = _shadow.load_flags(os.path.join(run_dir, "flags.json"))
    report = _promotion.build_report(
        promotion_rows, flags=flags, report_date=date_iso,
        learning_rows=learning_rows, story_rows=story_rows)
    atomic_write_json(
        os.path.join(run_dir, "promotion_report.json"), report)
    atomic_write_text(
        os.path.join(run_dir, "promotion_report.md"),
        _promotion.render_markdown(report))
    story_report = report["live_measurement"]["story_report"]
    per_story = {}
    for entry in story_report.get("stories") or []:
        per_story[entry.get("story")] = {
            "kill_switch": entry.get("kill_switch") == "kill",
            "promotion": entry.get("promotion"),
            "suspension": entry.get("suspension"),
            "n_decided": entry.get("n_decided"),
        }
    atomic_write_json(
        os.path.join(run_dir, "story_shadow_scores.json"),
        {"date": date_iso, "per_story": per_story,
         "story_report": story_report})
    return {"learning_rows": len(learning_rows),
            "promotion_rows": len(promotion_rows),
            "skipped": skipped,
            "story_rows": len(story_rows)}


# ---------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description="GOAT AI morning scoring loop")
    ap.add_argument("--date", default=None, help="YYYY-MM-DD (default: yesterday, WAT)")
    ap.add_argument("--run-dir", default=None)
    ap.add_argument("--no-fetch", action="store_true",
                    help="skip results_fetch, use the existing results.json")
    ap.add_argument("--dry-run", action="store_true",
                    help="compute and print, write nothing")
    ap.add_argument("--tracker", default=TRACKER_JSON)
    ap.add_argument("--tracker-doc", default=TRACKER_DOC)
    ap.add_argument("--skip-tracker-doc", action="store_true")
    args = ap.parse_args(argv)

    if args.date:
        y, m, d = (int(x) for x in args.date.split("-"))
        day = date(y, m, d)
    else:
        day = yesterday_wat()
    date_iso = day.isoformat()
    weekday = day.strftime("%A")
    run_dir = args.run_dir or os.path.join(RUNS, date_iso)

    verdicts_file = None
    verdicts_source = None
    for name in ("verdicts.json", "verdicts.json.gz", "early_verdicts.json"):
        if os.path.exists(os.path.join(run_dir, name)):
            verdicts_file = name
            verdicts_source = name
            break
    if verdicts_file is None:
        print(f"Nothing to score for {date_iso} — no board was built "
              f"(no verdicts.json in {run_dir}).")
        return 2

    # Delivered board stop, in this program and not only in the
    # scoring caller wrapper: a withheld, superseded or codeless
    # board never enters headline scoring or the calibration
    # tracker, whatever a stale gate pass recorded. Dry runs
    # write nothing and stay ungated.
    if not args.dry_run:
        block = safety_gates.delivered_board_block(
            run_dir, date_iso, require_reports=False)
        if block:
            print(f"Refusing to score {date_iso}: {block}",
                  file=sys.stderr)
            return 2

    fetch_note = None
    results_path = os.path.join(run_dir, "results.json")
    scores_path = os.path.join(run_dir, "scores.json")
    if args.dry_run:
        # A dry run never fetches and never re-scores: it reads the files
        # already on disk and prints what it would write.
        if not os.path.exists(scores_path):
            print(f"dry run: no scores.json exists for {date_iso} — "
                  f"a dry run does not score. Run without --dry-run first.",
                  file=sys.stderr)
            return 1
        if not os.path.exists(results_path):
            print(f"dry run: no results.json exists for {date_iso}.",
                  file=sys.stderr)
            return 1
    elif not args.no_fetch:
        rc, _tail = run_cmd(
            results_fetch_argv(run_dir, date_iso),
            cwd=FILES, timeout=1200, label="results_fetch")
        if rc != 0:
            if os.path.exists(results_path):
                fetch_note = ("the results fetch failed this morning, so the "
                              "board was scored from the results already on file")
                print(f"warning: results_fetch failed for {date_iso}; "
                      f"scoring from the existing results.json", file=sys.stderr)
            else:
                print(f"results_fetch failed for {date_iso} and no results.json "
                      f"exists — nothing scored.", file=sys.stderr)
                return 1
    elif not os.path.exists(results_path):
        print(f"--no-fetch given but no results.json exists for {date_iso} — "
              f"nothing scored.", file=sys.stderr)
        return 1

    if not args.dry_run:
        score_cmd = [sys.executable, os.path.join(FILES, "scoring.py"),
                     "--run-dir", run_dir, "--write"]
        sharp_path = os.path.join(run_dir, "sharp_closing.json")
        if os.path.exists(sharp_path):
            score_cmd += ["--sharp-provider", "oddspapi", "--pinnacle-confirmed",
                          "--sharp-history", sharp_path]
        if verdicts_file != "verdicts.json":
            score_cmd += ["--verdicts", os.path.join(run_dir, verdicts_file)]
        rc, _tail = run_cmd(score_cmd, cwd=FILES, timeout=900, label="scoring")
        if rc != 0:
            print(f"scoring failed for {date_iso} — nothing written to the tracker.",
                  file=sys.stderr)
            return 1

    scores = load_json(scores_path)
    results_doc = load_json(results_path)
    if scores is None:
        print(f"scoring finished but no scores.json exists for {date_iso}.",
              file=sys.stderr)
        return 1

    tracker = load_json(args.tracker) or {"description": "", "days": []}
    prev_entry = None
    for entry in tracker.get("days") or []:
        if entry.get("date") == date_iso:
            prev_entry = entry
            break
    day_record = build_day_record(date_iso, run_dir, scores, results_doc,
                                  fetch_note, prev_entry, verdicts_source)
    strip = build_postmortem(date_iso, run_dir, scores, results_doc, day_record)

    if args.dry_run:
        print(plain_summary(date_iso, weekday, strip,
                            len(tracker.get("days") or []), prev_entry is None,
                            fetch_note))
        print("\n[dry run — nothing written]")
        return 0

    n_days, is_new = upsert_tracker_day(args.tracker, day_record)
    atomic_write_json(os.path.join(run_dir, f"postmortem_{date_iso}.json"), strip)
    atomic_write_text(os.path.join(run_dir, f"postmortem_{date_iso}.html"),
                      strip_html(date_iso, strip, weekday))
    if not args.skip_tracker_doc:
        tracker = load_json(args.tracker)
        doc = tracker_doc_html(tracker, RUNS, strip,
                               datetime.now(WAT).strftime("%Y-%m-%d %H:%M WAT"))
        atomic_write_text(args.tracker_doc, doc)

    # P0-2 (live, 14 Dec 2026): regenerate the incremental-information
    # test over every scored day and publish it into this run folder
    # and today's board folder, so build_report.py prints the panel
    # and the per-tier claims narrowing on the board.  Failure here
    # never blocks scoring or delivery: it prints a warning and the
    # board panel says "not yet published".
    try:
        import information_test as _it
        _rows, _audit = _it.load_rows(RUNS)
        _report = _it.build_report(_rows, _audit, resamples=500)
        _md = _it.render_markdown(_report)
        _targets = {run_dir}
        _today = os.path.join(
            RUNS, datetime.now(WAT).strftime("%Y-%m-%d"))
        if os.path.isdir(_today):
            _targets.add(_today)
        for _t in _targets:
            atomic_write_json(os.path.join(_t, "information_test.json"),
                              _report)
            atomic_write_text(os.path.join(_t, "information_test.md"),
                              _md)
        print("Information test (P0-2): n=%s over %s days, w-hat=%s "
              "-> %s" % (_report["n_primary"], _report["days_primary"],
                         _report["overall"].get("w_hat"),
                         ", ".join(sorted(_targets))))
    except Exception as _exc:  # noqa: BLE001 - publish step, not a gate
        print("warning: information test publish failed: %r" % (_exc,),
              file=sys.stderr)

    # P0-6 harm + shadow settlement (14 Dec 2026): settle the
    # goals-rich paired with/without feed and the shadow books from
    # today's scores, write the cumulative paired file + harm report
    # + shadow evaluation into the run folder. Record-only; the harm
    # monitor recommends, never flips the kill switch (human-only).
    # Kill switch GOAT_PAIRED_SETTLEMENT=0. Failure never blocks
    # scoring or delivery: warn and continue.
    try:
        import paired_settlement as _paired
        _summary = _paired.settle_run(run_dir, date_iso)
        if _summary.get("enabled"):
            print("Paired/shadow settlement: settled %d paired row(s) "
                  "(%d still pending, cumulative %d live + %d "
                  "reconstructed), harm %s, shadow slips %s, "
                  "shadow %s" % (
                      _summary["settled_today"],
                      _summary["still_pending"],
                      _summary["cumulative_paired"],
                      _summary.get("n_reconstructed_paired_units", 0),
                      _summary["harm_status"],
                      _summary.get("shadow_slips"),
                      _summary["shadow"]))
            if _summary["harm_status"] == "HARM":
                # Same-day flag: surface loudly in scoring output;
                # the kill switch flip stays a human decision.
                print("HARM FLAG (same day): goals-rich paired "
                      "profit below -0.02u/unit with always-valid "
                      "confidence; flag record %s; recommendation "
                      "in %s. Kill switch NOT flipped (human-only)."
                      % (_summary.get("harm_flag_path"),
                         _summary.get("harm_path")))
    except Exception as _exc:  # noqa: BLE001 - record-only, not a gate
        print("warning: paired/shadow settlement failed: %r" % (_exc,),
              file=sys.stderr)


    # Promotion measurement: feed, family report and story report run
    # on settled rows every morning. Recommendations only; no flag
    # flips itself and no pick changes.
    try:
        _promo = publish_promotion_measurement(run_dir, date_iso)
        print("Promotion measurement: %s" % (_promo,))
    except Exception as _exc:  # noqa: BLE001 - named, never silent
        print("warning: promotion measurement failed: %r" % (_exc,),
              file=sys.stderr)

    # P2 day-effect nightly refit (14 Dec 2026): after the final
    # morning scores land, refit rho/day_sd from every settled
    # scores.json into files/p2_day_effect.json, which build_report
    # reads for the joint-honesty labels. The 23:59 scorecard is
    # partial, so this is the refit point. Fail-open: a refit
    # failure (or an insufficient fit, which keeps the previous
    # measured one) never blocks scoring or the board.
    # Kill switch GOAT_P2_JOINT_HONESTY=0.
    try:
        import p2_joint_xg as _p2
        _refit = _p2.refit_day_effect(
            RUNS, os.path.join(FILES, "p2_day_effect.json"))
        print("P2 day-effect refit: %s" % (_refit,))
    except Exception as _exc:  # noqa: BLE001 - record-only, not a gate
        print("warning: P2 day-effect refit failed: %r" % (_exc,),
              file=sys.stderr)

    # Confidence-honesty website feed: regenerate from scored records.
    try:
        import calibration_website_feed as _cal
        _feed = _cal.write(RUNS, os.path.join(FILES, "calibration_website.json"),
                           os.path.expanduser("~/workspace/goat-engine/app/web-home/calibration.json"))
        print("Calibration website feed: %s" % (_feed,))
    except Exception as _exc:
        print("warning: calibration feed failed: %r" % (_exc,), file=sys.stderr)

    # Daily public record artifact (B48, Q09): build the dated record
    # from the same scored records, gate stamped on it. Building is
    # not publishing; nothing here writes a public surface.
    try:
        import public_record_artifact as _record
        _art, _paths = _record.write(RUNS, os.path.join(FILES, "public-record"))
        print("Public record artifact: publishable=%s scored_days=%s "
              "gate_reasons=%s paths=%s" % (
                  _art["publishable"], _art["scored_days"],
                  _art["gate"]["reasons"], _paths))
    except Exception as _exc:
        print("warning: public record artifact failed: %r" % (_exc,),
              file=sys.stderr)

    # B25/A58/Q10 score-against-fingerprint record: bind today's
    # scores.json to the pre-kickoff bundle commitment and write
    # fingerprint_score.json. Loud on failure, never blocks scoring;
    # an unsigned record says so and is not public proof.
    if not args.dry_run:
        try:
            import daily_bundle_ledger as _ledger
            _score_record = _ledger.score_against_fingerprint(
                run_dir, date_iso)
            print("Fingerprint score record: proof_status=%s "
                  "commitment=%s" % (
                      _score_record["proof_status"],
                      _score_record["commitment_entry_hash"][:12]))
        except Exception as _exc:
            print("warning: fingerprint score record failed: %r"
                  % (_exc,), file=sys.stderr)

    # Learning integrity report (Claude recommendations fourteen
    # through twenty-five, 20 December 2026): publish the measurement
    # report beside the scores on every scoring run, so the learning
    # measurements are live rather than recorded only. Loud on
    # failure, never blocks scoring, and it changes no pick or slip.
    if not args.dry_run:
        try:
            import learning_integrity as _learning
            _report, _paths = _learning.write_report(run_dir)
            print("Learning integrity report written beside the "
                  "scores: %s" % (", ".join(_paths),))
        except Exception as _exc:
            print("warning: learning integrity report failed: %r"
                  % (_exc,), file=sys.stderr)

    print(plain_summary(date_iso, weekday, strip, n_days, is_new, fetch_note))
    print(f"\nTracker: {args.tracker} ({n_days} days). "
          f"Strip: {run_dir}/postmortem_{date_iso}.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
