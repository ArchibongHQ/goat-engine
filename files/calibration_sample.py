#!/usr/bin/env python3
"""Calibration sample hygiene (Batch F1, approved 11 Dec 2026).

The 5-6 Dec 2026 tracker rows carry 615/612 selections against roughly
100-170 on a normal delivered board, with only 546/353 graded. They are
not comparable boards, so they must never enter a fitted calibration.
This module is the single place that decision lives:

- ``mark_tracker_rows`` annotates every tracker day with
  ``comparable`` / ``calibration_eligible`` and the reason, without
  touching the underlying counts (history stays visible, it just stops
  polluting the sample).
- ``sample_counts`` reports before/after counts so the cost of honesty
  (a smaller sample) is printed, never hidden.
- ``split_fit_heldout`` splits eligible delivered-board days
  chronologically into disjoint fit / held-out sets. A fitted map is
  judged only on held-out days it never saw; calibrating and judging on
  the same rows is leakage.
- ``settlement_backlog`` lists ungraded selections older than 48h from
  the tracker. It reports only; it never invents a grade. Re-settlement
  goes through the existing morning-scoring late-settlement path.
- ``band_overconfidence`` / ``brier_skill_vs_market`` are the two
  scorecard numbers: per-band claimed-minus-actual gap, and Brier skill
  against the de-vigged market (the bar), not against a base rate.

CLI (read-only unless --mark is passed):
  python3 calibration_sample.py --tracker PATH [--now ISO] [--mark]
"""
import argparse
import copy
import json
import os
import stat
import sys
import tempfile
from datetime import datetime, timedelta, timezone

# Dates whose tracker rows are not comparable delivered boards.
# Evidence (tracker, 11 Dec 2026): 2026-12-05 selections=615 graded=546;
# 2026-12-06 selections=612 graded=353; normal days are ~100-228.
NON_COMPARABLE_DATES = {
    "2026-12-05": ("615 selections / 546 graded against ~100-170 on a "
                   "normal delivered board; not a comparable board"),
    "2026-12-06": ("612 selections / 353 graded against ~100-170 on a "
                   "normal delivered board; not a comparable board"),
}

BACKLOG_AGE_HOURS = 48


def is_delivered(day):
    board = str((day or {}).get("board") or "")
    return board.startswith("delivered")


def annotate_day(day):
    """Return a copy of one tracker day with comparability fields."""
    out = copy.deepcopy(day or {})
    date_iso = out.get("date")
    reason = NON_COMPARABLE_DATES.get(date_iso)
    if reason is None and out.get("comparable") is False:
        reason = out.get("non_comparable_reason") or "marked non-comparable"
    comparable = reason is None
    out["comparable"] = comparable
    if comparable:
        out.pop("non_comparable_reason", None)
    else:
        out["non_comparable_reason"] = reason
    out["calibration_eligible"] = bool(comparable and is_delivered(out))
    return out


def mark_tracker_rows(tracker):
    """Annotate all days in a tracker dict. Returns (tracker, counts)."""
    tracker = copy.deepcopy(tracker or {})
    tracker["days"] = [annotate_day(d) for d in tracker.get("days") or []]
    return tracker, sample_counts(tracker["days"])


def _totals(days):
    # picks = headline (clean) counts only; labelled board-only
    # selections ride separately and never enter these denominators
    # (F-349). Legacy days without a labelled block count 0 there.
    picks = [(d.get("picks") or {}) for d in days]
    lab = [(d.get("labelled_separate") or {}) for d in days]
    return {
        "days": len(days),
        "selections": sum(p.get("selections") or 0 for p in picks),
        "graded": sum(p.get("graded") or 0 for p in picks),
        "decisive": sum((p.get("win") or 0) + (p.get("loss") or 0)
                        for p in picks),
        "labelled_selections": sum(p.get("selections") or 0 for p in lab),
        "labelled_graded": sum(p.get("graded") or 0 for p in lab),
    }


def sample_counts(days):
    """Before/after calibration sample counts.

    before = every tracker day; after = comparable delivered-board days
    only (the only rows a fitted calibration may use)."""
    days = [annotate_day(d) for d in days or []]
    eligible = [d for d in days if d["calibration_eligible"]]
    excluded = [d for d in days if not d["calibration_eligible"]]
    return {
        "before": _totals(days),
        "after": _totals(eligible),
        "excluded_dates": [d.get("date") for d in excluded],
        "eligible_dates": [d.get("date") for d in eligible],
    }


def eligible_days(days):
    return [d for d in (annotate_day(x) for x in days or [])
            if d["calibration_eligible"]]


def split_fit_heldout(days, heldout_fraction=1 / 3):
    """Chronological disjoint fit / held-out split of eligible days.

    The held-out tail is never used to fit; it only judges. With fewer
    than 3 eligible days everything is fit and held-out is empty, so a
    caller cannot claim a held-out verdict it does not have."""
    rows = sorted(eligible_days(days), key=lambda d: d.get("date") or "")
    if len(rows) < 3:
        return rows, []
    n_held = max(1, round(len(rows) * heldout_fraction))
    n_held = min(n_held, len(rows) - 1)
    return rows[:-n_held], rows[-n_held:]


def settlement_backlog(days, now=None, age_hours=BACKLOG_AGE_HOURS):
    """Ungraded selections on days older than ``age_hours``.

    Read-only report. A day counts from its board date at 00:00 WAT
    (UTC+1); ungraded = selections - graded. No grade is invented."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    rows = []
    for day in days or []:
        date_iso = day.get("date")
        try:
            board_day = datetime.fromisoformat(str(date_iso)).replace(
                tzinfo=timezone(timedelta(hours=1)))
        except ValueError:
            continue
        age_h = (now - board_day).total_seconds() / 3600.0
        picks = day.get("picks") or {}
        ungraded = (picks.get("selections") or 0) - (picks.get("graded") or 0)
        if age_h > age_hours and ungraded > 0:
            rows.append({
                "date": date_iso,
                "age_hours": round(age_h, 1),
                "selections": picks.get("selections"),
                "graded": picks.get("graded"),
                "ungraded": ungraded,
                "no_result": picks.get("no_result"),
                "not_gradeable": picks.get("not_gradeable"),
                "comparable": annotate_day(day)["comparable"],
            })
    rows.sort(key=lambda r: r["date"])
    return {"age_hours": age_hours, "rows": rows,
            "total_ungraded": sum(r["ungraded"] for r in rows)}


def band_overconfidence(bands):
    """Per-band overconfidence gap = band midpoint - actual hit rate.

    Band midpoint is diagnostic only, never signed claimed probability.
    Positive means the midpoint sat above what landed. Accepts the
    scorer's by_confidence_band rows (band midpoint diagnostic, hit_rate, gap)."""
    out = []
    for row in bands or []:
        claimed, hit = row.get("band_midpoint_fraction", row.get("claimed")), row.get("hit_rate")
        gap = None
        if isinstance(claimed, (int, float)) and isinstance(hit, (int, float)):
            gap = claimed - hit
        elif isinstance(row.get("band_midpoint_gap", row.get("gap")),
                        (int, float)):
            gap = -row.get("band_midpoint_gap", row.get("gap"))
        out.append({"band": row.get("band"),
                    "band_midpoint_fraction": claimed,
                    "band_midpoint_label":
                        "band midpoint diagnostic only, not signed "
                        "claimed probability",
                    "hit_rate": hit, "overconfidence_gap": gap,
                    "n_graded": row.get("n_graded")})
    return out


def brier_skill_vs_market(days):
    """Decisive-weighted Brier skill vs the de-vigged market.

    Skill = 1 - Brier_model / Brier_market over eligible days only.
    Positive beats the market; negative means the market was better."""
    model = market = weight = 0.0
    used = []
    for day in eligible_days(days):
        bp = day.get("brier_primary") or {}
        picks = day.get("picks") or {}
        n = (picks.get("win") or 0) + (picks.get("loss") or 0)
        if bp.get("model") is None or bp.get("market") is None or not n:
            continue
        model += bp["model"] * n
        market += bp["market"] * n
        weight += n
        used.append(day.get("date"))
    if not weight or not market:
        return {"brier_model": None, "brier_market": None,
                "brier_skill_vs_market": None, "n_decisive": 0,
                "days": []}
    brier_model, brier_market = model / weight, market / weight
    return {"brier_model": brier_model, "brier_market": brier_market,
            "brier_skill_vs_market": 1.0 - brier_model / brier_market,
            "n_decisive": int(weight), "days": used}


def report(tracker, now=None):
    marked, counts = mark_tracker_rows(tracker)
    fit, held = split_fit_heldout(marked["days"])
    return {
        "sample_counts": counts,
        "fit_dates": [d.get("date") for d in fit],
        "heldout_dates": [d.get("date") for d in held],
        "settlement_backlog": settlement_backlog(marked["days"], now=now),
        "brier": brier_skill_vs_market(marked["days"]),
    }


def _atomic_write_json(path, doc):
    """Atomic JSON write: readers never see a half written file.

    Inputs: target path and the document, written with indent 1
    exactly as the tracker write did before. Outputs: none.
    Failure behaviour: the temp is an exclusive mkstemp inode in
    the target folder, so a planted link at the fixed temp name
    or at the target is never written through. Existing
    permission bits are preserved with special bits masked, a
    new file gets 0o644, and a failed write removes only its own
    temp, keeps the old target, and re-raises.
    """
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".calibration-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1)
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
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tracker", required=True)
    ap.add_argument("--now", default=None, help="ISO timestamp (default: now UTC)")
    ap.add_argument("--mark", action="store_true",
                    help="write comparability marks back to the tracker "
                         "(backup first); default is read-only")
    args = ap.parse_args(argv)
    with open(args.tracker) as f:
        tracker = json.load(f)
    now = datetime.fromisoformat(args.now) if args.now else None
    print(json.dumps(report(tracker, now=now), indent=1))
    if args.mark:
        marked, _ = mark_tracker_rows(tracker)
        backup = args.tracker + ".bak-batch-f"
        if not os.path.exists(backup):
            with open(args.tracker, "rb") as src, open(backup, "wb") as dst:
                dst.write(src.read())
        _atomic_write_json(args.tracker, marked)
        print("marked tracker rows written; backup at %s" % backup,
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
