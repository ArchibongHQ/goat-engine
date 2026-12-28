#!/usr/bin/env python3
"""Goals-rich paired feed + counterfactual settlement wiring (14 Dec 2026).

The P0-6 harm monitor (goals_rich_harm_monitor) reads paired
with/without rows, and shadow_books.settle_rows/evaluate settle the
shadow books -- but nothing wrote the paired rows and nothing called
the settlement. This module is that wiring, record-only throughout:

  * record_pending(): at slip build, for the promoted goals-rich
    categories (three_odds, goal_rush) the shipped (with goals-rich)
    legs are paired slot-by-slot against the counterfactual
    (without: pre-bonus ranking, same pool/gates/accumulate) legs and
    written to <run>/goals_rich_paired_pending.jsonl. Idempotent per
    (date, category): a rebuild replaces that day's rows, never
    duplicates them. Unpaired tail legs are counted in the return,
    never paired against nothing.
  * settle_run(): at morning scoring, pending paired legs and
    shadow_books.jsonl rows are settled from the day's scores.json /
    outcome_rows.json (grade lookup by eventId+market+outcome, with a
    final-score fallback for Over/Under X.5 totals legs -- the paired
    legs are always FT Over 1.5, and a without-leg fixture's pick is
    often a different market, so the lookup alone would leave it
    unsettled forever). Writes, in the run folder:
      goals_rich_paired.jsonl      cumulative settled paired rows
                                   (prior days carried forward, dedup
                                   by date+category+slot) -- the harm
                                   monitor's input;
      goals_rich_harm_<date>.json  the harm monitor report;
      shadow_books_settled.jsonl   shadow rows after settle_rows;
      shadow_books_evaluation.json shadow_books.evaluate report.
    A leg with no grade stays pending/unsettled and is counted --
    never invented. Half-win/half-loss grades (V/U) settle at half
    profit; the harm monitor consumes profit_with/profit_without.

Completion (14 Dec 2026, issue #277): record_shadow_slip() also
auto-builds the goals-rich OFF counterfactual slip beside each live
three_odds/goal_rush slip (goals_rich_counterfactual_slips.jsonl,
measurement only, bookable=False, booking_code=None, never booked,
no code). The goals-rich ranking itself is live on Goal Rush; this
counterfactual only feeds the harm monitor. settle_run settles
live+counterfactual legs leg-by-leg, writes a
same-day HARM flag record on HARM (goals_rich_harm_flag_<date>.json,
kill switch never flipped -- human-only), and reconstruct_pairs()
backfills labelled source="reconstructed" pairs from slips.json
goals-rich notes into a separate file the monitor summarises apart
from the live verdict. Pairing is identity-first: shared legs pair
with themselves (diff 0), differing legs pair slot-by-slot.

Flag / kill switch: GOAT_PAIRED_SETTLEMENT defaults ON (record-only,
zero live risk -- it never picks, books, or flips the goals-rich kill
switch, which stays human-only); set it to 0/off/false/no to kill
both recording and settlement. Settlement failure must never block
scoring: callers wrap settle_run and warn.
"""
import json
import os
import re
import stat
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FLAG_ENV = "GOAT_PAIRED_SETTLEMENT"
PENDING_NAME = "goals_rich_paired_pending.jsonl"
PAIRED_NAME = "goals_rich_paired.jsonl"
COUNTERFACTUAL_SLIPS_NAME = "goals_rich_counterfactual_slips.jsonl"
COUNTERFACTUAL_SETTLED_NAME = (
    "goals_rich_counterfactual_slips_settled.jsonl")
# Legacy names, read for rows recorded before the 20 Dec 2026
# rename so no history is lost and no migration step is needed.
LEGACY_SHADOW_SLIPS_NAME = "goals_rich_shadow_slips.jsonl"
LEGACY_SHADOW_SETTLED_NAME = "goals_rich_shadow_slips_settled.jsonl"
SHADOW_SLIPS_NAME = COUNTERFACTUAL_SLIPS_NAME
SHADOW_SETTLED_NAME = COUNTERFACTUAL_SETTLED_NAME
RECONSTRUCTED_NAME = "goals_rich_paired_reconstructed.jsonl"
DAILY_COUNT_NAME = "goals_rich_paired_daily_count.json"
TARGET_PAIRED_UNITS = 30
CATEGORIES = ("three_odds", "goal_rush")

_GRADE_RESULT = {"W": "win", "V": "win", "L": "lose", "U": "lose",
                 "P": "push"}
_SCORE_RE = re.compile(r"^(\d+)\s*[-:]\s*(\d+)$")
_TOTALS_RE = re.compile(r"^(Over|Under)\s+(\d+(?:\.\d+)?)$")


def _read_counterfactual_slips(run_dir):
    """Counterfactual slip rows, legacy file merged under the new
    name. New file wins on a duplicate (date, category)."""
    by_key = {}
    for name in (LEGACY_SHADOW_SLIPS_NAME, COUNTERFACTUAL_SLIPS_NAME):
        for rec in _read_jsonl(os.path.join(run_dir, name)):
            by_key[(rec.get("date"), rec.get("category"))] = rec
    return list(by_key.values())


def enabled(env=None):
    val = (os.environ if env is None else env).get(FLAG_ENV)
    if val is None:
        return True
    return str(val).strip().lower() not in ("0", "off", "false", "no", "")


def _is_synthetic_leg(leg):
    try:
        import goals_rich_harm_monitor as _harm
        return _harm.is_synthetic_event_id(
            (leg or {}).get("eventId")) or bool(
                isinstance(leg, dict) and leg.get("synthetic"))
    except Exception:
        return False


def leg_record(leg):
    """One paired leg in feed shape, or None if unusable.

    Synthetic/test event ids are unusable in the live feed: they
    are quarantined by the caller count, never written as live."""
    if not isinstance(leg, dict) or not leg.get("eventId"):
        return None
    if _is_synthetic_leg(leg):
        return None
    odds = leg.get("odds")
    if not isinstance(odds, (int, float)):
        odds = leg.get("ft_over15_odds")
    if not isinstance(odds, (int, float)) or odds <= 1.0:
        return None
    outcome = leg.get("outcome") or "Over 1.5"
    specifier = leg.get("specifier")
    if specifier is None:
        specifier = "total=1.5" if outcome == "Over 1.5" else ""
    return {
        "eventId": str(leg["eventId"]),
        "market": leg.get("market") or "Over/Under",
        "outcome": outcome,
        "specifier": specifier,
        "odds": float(odds),
    }


def _pair_recs(with_recs, without_recs):
    """Identity-first pairing: a leg present on both sides pairs with
    itself (diff exactly 0 -- goals-rich changed nothing for it);
    only the differing legs pair slot-by-slot. Same mean diff as
    naive slot pairing, lower variance, no manufactured noise from
    pairing a shared leg against a different fixture."""
    without_by_id = {}
    for rec in without_recs:
        without_by_id.setdefault(rec["eventId"], []).append(rec)
    pairs, with_rest, used = [], [], set()
    for rec in with_recs:
        bucket = without_by_id.get(rec["eventId"])
        if bucket:
            match = bucket.pop(0)
            used.add(id(match))
            pairs.append((rec, match))
        else:
            with_rest.append(rec)
    without_rest = [rec for rec in without_recs if id(rec) not in used]
    pairs.extend(zip(with_rest, without_rest))
    n_tail = min(len(with_rest), len(without_rest))
    return pairs, len(with_rest) - n_tail, len(without_rest) - n_tail


def paired_rows(date, category, with_legs, without_legs,
                source="live"):
    """Paired pending rows + unpaired tail counts."""
    with_recs = [r for r in (leg_record(l) for l in with_legs or [])
                 if r]
    without_recs = [r for r in
                    (leg_record(l) for l in without_legs or []) if r]
    pairs, unpaired_with, unpaired_without = _pair_recs(
        with_recs, without_recs)
    rows = []
    for slot, (w, wo) in enumerate(pairs):
        # Identical with/without legs: diff 0 by construction, no
        # information about goals-rich. Recorded for audit, marked
        # informative=False so the harm monitor never counts it
        # toward the 30-unit gate (15 Dec audit slice E).
        informative = not (
            w["eventId"] == wo["eventId"]
            and w["market"] == wo["market"]
            and w["outcome"] == wo["outcome"]
            and w["specifier"] == wo["specifier"])
        rows.append({"date": str(date), "category": category,
                     "slot": slot, "status": "pending",
                     "source": source, "informative": informative,
                     "with": w, "without": wo})
    return rows, unpaired_with, unpaired_without


def _read_jsonl(path):
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _write_jsonl(path, rows):
    """Write rows as JSON lines to path, one sorted-keys row per line.

    Atomic write through an exclusive mkstemp inode in the target
    folder, so a planted link at the old fixed temp name or at the
    target is never written through. Existing permission bits are
    preserved with special bits masked, a new file gets 0o644, and
    a failed write removes only its own temp, keeps the old target,
    and re-raises. The parent folder is not created.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".paired-settlement-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, sort_keys=True) + "\n")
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


def _is_repo_files_dir(run_dir):
    return bool(run_dir) and os.path.basename(
        os.path.normpath(run_dir)) == "files" and os.path.exists(
            os.path.join(run_dir, "slip_builder.py"))


def record_pending(run_dir, date, category, with_legs, without_legs,
                   env=None):
    """Write/replace this (date, category)'s pending paired rows."""
    if (not enabled(env) or category not in CATEGORIES or not run_dir
            or _is_repo_files_dir(run_dir)):
        return None
    rows, unpaired_with, unpaired_without = paired_rows(
        date, category, with_legs, without_legs)
    quarantined = sum(
        1 for leg in list(with_legs or []) + list(without_legs or [])
        if _is_synthetic_leg(leg))
    # One synthetic pair is one quarantined unit, not two legs.
    quarantined = (quarantined + 1) // 2 if quarantined else 0
    path = os.path.join(run_dir, PENDING_NAME)
    kept = []
    for r in _read_jsonl(path):
        if r.get("date") == str(date) and r.get("category") == category:
            continue
        try:
            import goals_rich_harm_monitor as _harm
            if _harm.is_synthetic_row(r):
                quarantined += 1
                continue  # removed from the live feed, quarantined
        except Exception:
            pass
        kept.append(r)
    _write_jsonl(path, kept + rows)
    try:
        write_daily_count(run_dir, date)
    except Exception:  # noqa: BLE001 count never blocks recording
        pass
    return {"category": category, "paired": len(rows),
            "informative": sum(1 for r in rows if r["informative"]),
            "quarantined_synthetic": quarantined,
            "unpaired_with": unpaired_with,
            "unpaired_without": unpaired_without, "path": path}


def _grade_lookup(run_dir):
    """(eventId, market, outcome) -> {grade, profit_units, closing},
    plus eventId -> final score string, from scores/outcome rows."""
    lookup, scores_by_id = {}, {}

    def add(eid, market, outcome, grade, profit, closing=None):
        if eid and market and outcome and grade in _GRADE_RESULT:
            lookup.setdefault((str(eid), market, outcome), {
                "grade": grade, "profit_units": profit,
                "closing_odds": closing})

    scores_path = os.path.join(run_dir, "scores.json")
    if os.path.exists(scores_path):
        with open(scores_path, encoding="utf-8") as f:
            scores = json.load(f)
        for pick in scores.get("picks") or []:
            grade = (pick.get("grade") or {}).get("outcome")
            closing = (pick.get("clv") or {}).get("closing_odds")
            add(pick.get("eventId"), pick.get("market"),
                pick.get("outcome"), grade,
                (pick.get("grade") or {}).get("profit_units"),
                closing if isinstance(closing, (int, float)) else None)
            if pick.get("result"):
                scores_by_id[str(pick["eventId"])] = pick["result"]
    outcome_path = os.path.join(run_dir, "outcome_rows.json")
    if os.path.exists(outcome_path):
        with open(outcome_path, encoding="utf-8") as f:
            doc = json.load(f)
        for row in doc.get("rows") or []:
            add(row.get("eventId"), row.get("market"),
                row.get("outcome"), row.get("grade"),
                row.get("profit_units"))
            if row.get("result"):
                scores_by_id.setdefault(str(row["eventId"]),
                                        row["result"])
    return lookup, scores_by_id


def _leg_profit(leg, lookup, scores_by_id):
    """(result, profit per unit) for one leg, or (None, None)."""
    hit = lookup.get((leg["eventId"], leg["market"], leg["outcome"]))
    if hit:
        grade = hit["grade"]
        profit = hit.get("profit_units")
        if not isinstance(profit, (int, float)):
            profit = {"W": leg["odds"] - 1.0, "V": (leg["odds"] - 1.0) / 2,
                      "L": -1.0, "U": -0.5, "P": 0.0}[grade]
        return _GRADE_RESULT[grade], float(profit)
    # Final-score fallback: totals legs, plus GG/NG (strategy Goal
    # Rush ships GG-Yes beside Over legs; both settle exactly from
    # the final score when no grade row exists for the leg).
    score = _SCORE_RE.match(str(scores_by_id.get(leg["eventId"]) or ""))
    if score and str(leg.get("market") or "") in (
            "GG/NG", "BTTS", "Both Teams To Score"):
        both = int(score.group(1)) > 0 and int(score.group(2)) > 0
        outcome = str(leg.get("outcome") or "")
        if outcome in ("Yes", "No"):
            won = both if outcome == "Yes" else not both
            return ("win", leg["odds"] - 1.0) if won else ("lose", -1.0)
    m = _TOTALS_RE.match(str(leg.get("outcome") or ""))
    if m and score:
        total = int(score.group(1)) + int(score.group(2))
        line = float(m.group(2))
        if total == line:
            return "push", 0.0
        won = total > line if m.group(1) == "Over" else total < line
        return ("win", leg["odds"] - 1.0) if won else ("lose", -1.0)
    return None, None


def settle_paired_rows(pending, lookup, scores_by_id):
    """Settled harm-monitor rows + still-pending count. Pure."""
    settled, still_pending = [], 0
    for row in pending or []:
        try:
            import goals_rich_harm_monitor as _harm
            if _harm.is_synthetic_row(row):
                continue  # quarantined: never settles as live
        except Exception:
            pass
        w_res, w_profit = _leg_profit(row["with"], lookup, scores_by_id)
        wo_res, wo_profit = _leg_profit(row["without"], lookup,
                                         scores_by_id)
        if w_res is None or wo_res is None:
            still_pending += 1
            continue
        settled.append({
            "date": row["date"], "category": row["category"],
            "slot": row["slot"], "status": "settled",
            "source": row.get("source") or "live",
            "informative": row.get("informative", True),
            "with": dict(row["with"], result=w_res),
            "without": dict(row["without"], result=wo_res),
            "profit_with": round(w_profit, 6),
            "profit_without": round(wo_profit, 6),
        })
    return settled, still_pending


def _shadow_results(lookup):
    """shadow_books.settle_rows results map from the grade lookup.
    Closing odds only when a real close was recorded -- never the
    taken odds dressed as a close (that would fake CLV 0)."""
    results = {}
    for (eid, market, outcome), hit in lookup.items():
        entry = {"result": _GRADE_RESULT[hit["grade"]]}
        if isinstance(hit.get("closing_odds"), (int, float)):
            entry["closing_odds"] = hit["closing_odds"]
        results[(eid, market, outcome)] = entry
    return results


def _combined_odds(recs):
    prod = 1.0
    for rec in recs:
        prod *= rec["odds"]
    return round(prod, 6) if recs else None


def shadow_slip_record(date, category, live_legs, without_legs):
    """Goals-rich OFF counterfactual slip beside the live slip.
    Measurement only:
    bookable is False and booking_code is None by construction --
    nothing downstream may book it or mint a code for it."""
    live = [r for r in (leg_record(l) for l in live_legs or []) if r]
    shadow = [r for r in (leg_record(l) for l in without_legs or [])
              if r]
    return {
        "date": str(date), "category": category,
        "kind": "goals_rich_off_shadow_slip",
        "source": "live", "record_only": True, "bookable": False,
        "booking_code": None,
        "live_legs": live, "shadow_legs": shadow,
        "live_combined_odds": _combined_odds(live),
        "shadow_combined_odds": _combined_odds(shadow),
        "same_legs": [r["eventId"] for r in live]
        == [r["eventId"] for r in shadow],
    }


def record_shadow_slip(run_dir, date, category, live_legs,
                       without_legs, env=None):
    """Write/replace this (date, category) OFF counterfactual slip."""
    if (not enabled(env) or category not in CATEGORIES or not run_dir
            or _is_repo_files_dir(run_dir)):
        return None
    record = shadow_slip_record(date, category, live_legs,
                                without_legs)
    path = os.path.join(run_dir, COUNTERFACTUAL_SLIPS_NAME)
    kept = [r for r in _read_counterfactual_slips(run_dir)
            if not (r.get("date") == str(date)
                    and r.get("category") == category)]
    _write_jsonl(path, kept + [record])
    return {"category": category,
            "live_legs": len(record["live_legs"]),
            "shadow_legs": len(record["shadow_legs"]),
            "same_legs": record["same_legs"], "path": path}


def write_daily_count(run_dir, date):
    """Daily paired-sample count against the 30-unit harm gate.

    Reads the pending feed, the cumulative settled feed and the
    harm report in this run folder and writes DAILY_COUNT_NAME.
    Settled informative units are counted by the harm monitor
    itself (identical and duplicate pairs excluded there), so the
    daily count can never disagree with the verdict count. No
    pairs are created here; this only counts what was recorded.
    """
    pending = [r for r in _read_jsonl(os.path.join(run_dir,
                                                    PENDING_NAME))
               if r.get("date") == str(date)]
    cumulative = _read_jsonl(os.path.join(run_dir, PAIRED_NAME))
    if not cumulative:
        # Today's folder before tonight's settlement: carry the
        # latest earlier sibling cumulative feed, same rule
        # settle_run uses, so the morning count is not a false 0.
        parent = os.path.dirname(os.path.abspath(run_dir))
        if os.path.isdir(parent):
            for name in sorted(os.listdir(parent), reverse=True):
                if name >= str(date):
                    continue
                cumulative = _read_jsonl(
                    os.path.join(parent, name, PAIRED_NAME))
                if cumulative:
                    break
    settled_live = settled_by_cat = None
    status = None
    try:
        import goals_rich_harm_monitor as harm
        report = harm.monitor(cumulative)
        settled_live = report["n_live_paired_units"]
        settled_by_cat = {c: report["by_category"][c]["n"]
                          for c in CATEGORIES}
        status = report["status"]
    except Exception as exc:  # noqa: BLE001 count stays honest
        status = "count_error: %r" % (exc,)
        settled_live = sum(
            1 for r in cumulative
            if str(r.get("source") or "live") == "live"
            and r.get("informative") is not False)
        settled_by_cat = {
            c: sum(1 for r in cumulative
                   if r.get("category") == c
                   and str(r.get("source") or "live") == "live"
                   and r.get("informative") is not False)
            for c in CATEGORIES}
    by_category = {}
    for cat in CATEGORIES:
        rows = [r for r in pending if r.get("category") == cat]
        by_category[cat] = {
            "pending_paired": len(rows),
            "pending_informative": sum(
                1 for r in rows if r.get("informative")),
            "pending_identical_excluded": sum(
                1 for r in rows if not r.get("informative")),
            "settled_informative_live": settled_by_cat.get(cat, 0),
        }
    count = {
        "date": str(date), "decides": False,
        "target_paired_units": TARGET_PAIRED_UNITS,
        "pending_paired": len(pending),
        "pending_informative": sum(
            1 for r in pending if r.get("informative")),
        "pending_identical_excluded": sum(
            1 for r in pending if not r.get("informative")),
        "settled_cumulative_rows": len(cumulative),
        "settled_informative_live": settled_live,
        "remaining_to_target": max(
            0, TARGET_PAIRED_UNITS - settled_live),
        "harm_status": status,
        "by_category": by_category,
        "note": "informative pairs only count toward the gate; "
                "identical with/without legs and reconstructed "
                "rows never count; no pair is invented to reach "
                "the target",
    }
    path = os.path.join(run_dir, DAILY_COUNT_NAME)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(count, f, indent=2, sort_keys=True)
    count["path"] = path
    return count


def _leg_key(rec):
    return (rec["eventId"], rec["market"], rec["outcome"],
            rec["specifier"])


def record_from_shipped_board(run_dir, date, env=None):
    """Fill a missing pending feed from the shipped board + shadow.

    For each promoted category with shipped legs in slips.json and
    no pending rows for this date, pair the shipped legs against
    the recorded OFF shadow slip for the same date/category, but
    only when the shipped legs are a subset of the shadow record's
    live legs. That subset check is the correspondence proof: a
    shadow recorded for a different slip is not a counterfactual
    for these legs and is skipped, counted, never paired. Missing
    shadow likewise records nothing. Existing pending rows are
    preserved untouched. Record-only; never invents a pair.
    """
    out = {"recorded_categories": [], "missing_shadow": [],
           "mismatched_shadow": [], "already_recorded": [],
           "no_shipped_legs": []}
    if not enabled(env) or not run_dir:
        out["enabled"] = False
        return out
    slips_path = os.path.join(run_dir, "slips.json")
    if not os.path.exists(slips_path):
        out["reason"] = "no slips.json"
        return out
    with open(slips_path, encoding="utf-8") as f:
        doc = json.load(f)
    shipped = {}
    for slip in doc.get("slips") or []:
        if slip.get("category") in CATEGORIES:
            shipped[slip["category"]] = slip.get("legs") or []
    shadows = {}
    for rec in _read_counterfactual_slips(run_dir):
        if rec.get("date") == str(date) and \
                rec.get("category") in CATEGORIES:
            shadows[rec["category"]] = rec
    pending_cats = {r.get("category") for r in _read_jsonl(
        os.path.join(run_dir, PENDING_NAME))
        if r.get("date") == str(date)}
    for cat in CATEGORIES:
        legs = shipped.get(cat)
        if not legs:
            if cat in shipped:
                out["no_shipped_legs"].append(cat)
            continue
        if cat in pending_cats:
            out["already_recorded"].append(cat)
            continue
        shadow = shadows.get(cat)
        if shadow is None:
            out["missing_shadow"].append(cat)
            continue
        shipped_recs = [r for r in (leg_record(l) for l in legs) if r]
        live_keys = {_leg_key(r) for r in shadow.get("live_legs")
                     or []}
        if not shipped_recs or not all(
                _leg_key(r) in live_keys for r in shipped_recs):
            out["mismatched_shadow"].append(cat)
            continue
        record_pending(run_dir, date, cat, legs,
                       shadow.get("shadow_legs") or [], env=env)
        out["recorded_categories"].append(cat)
    try:
        out["daily_count"] = write_daily_count(run_dir, date)
    except Exception as exc:  # noqa: BLE001 record-only
        out["daily_count_error"] = repr(exc)
    return out


def settle_shadow_slips(run_dir, lookup=None, scores_by_id=None):
    """Settle live + OFF shadow legs leg-by-leg (flat 1u per leg).
    Unsettled legs stay pending and are counted, never invented.
    Writes COUNTERFACTUAL_SETTLED_NAME; returns a summary dict."""
    records = _read_counterfactual_slips(run_dir)
    if not records:
        return {"slips": 0, "legs_settled": 0, "legs_pending": 0}
    if lookup is None:
        lookup, scores_by_id = _grade_lookup(run_dir)
    out, settled_legs, pending_legs = [], 0, 0
    for record in records:
        settled = dict(record)
        for side in ("live_legs", "shadow_legs"):
            legs, profit, complete = [], 0.0, True
            for leg in record.get(side) or []:
                result, leg_profit = _leg_profit(
                    leg, lookup, scores_by_id)
                entry = dict(leg, result=result,
                             profit_units=(round(leg_profit, 6)
                                           if leg_profit is not None
                                           else None))
                legs.append(entry)
                if leg_profit is None:
                    complete = False
                    pending_legs += 1
                else:
                    profit += leg_profit
                    settled_legs += 1
            settled[side] = legs
            settled[side.replace("_legs", "_profit_units")] = (
                round(profit, 6) if complete else None)
        settled["status"] = ("settled" if settled.get(
            "live_profit_units") is not None and settled.get(
            "shadow_profit_units") is not None else "pending")
        out.append(settled)
    _write_jsonl(os.path.join(run_dir,
                              COUNTERFACTUAL_SETTLED_NAME), out)
    return {"slips": len(out), "legs_settled": settled_legs,
            "legs_pending": pending_legs,
            "slips_settled": sum(1 for r in out
                                 if r["status"] == "settled")}


def write_harm_flag(run_dir, date, report):
    """Same-day HARM flag record. Only on HARM; the flag recommends,
    it never flips the goals-rich kill switch (human-only). Returns
    the flag path or None."""
    if not report or report.get("status") != "HARM":
        return None
    primary = report.get("primary_pooled") or {}
    flag = {
        "date": str(date), "status": "HARM",
        "flagged_same_day": True,
        "n_live_paired_units": primary.get("n"),
        "mean_diff_per_unit": primary.get("mean_diff_per_unit"),
        "cs_lo": primary.get("cs_lo"), "cs_hi": primary.get("cs_hi"),
        "delta_harm_per_unit": report.get("delta_harm_per_unit"),
        "recommendation": report.get("recommendation"),
        "kill_switch_flipped": False, "kill_switch_human_only": True,
        "decides": False,
    }
    path = os.path.join(run_dir, "goals_rich_harm_flag_%s.json" % date)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(flag, f, indent=2, sort_keys=True)
    log_path = os.path.join(run_dir, "goals_rich_harm_flags.jsonl")
    kept = [r for r in _read_jsonl(log_path)
            if r.get("date") != str(date)]
    _write_jsonl(log_path, kept + [flag])
    return path


_NOTE_RE = re.compile(
    r"goals-rich (shadow|promoted) \(F-352\): pool (\d+), "
    r"bonused (\d+); would-be (\w+) legs \[([^\]]*)\]")


def reconstruct_pairs(run_dir, date):
    """Honest backfill from slips.json goals-rich notes.

    Only what the note proves is reconstructed, labelled
    source="reconstructed", written to RECONSTRUCTED_NAME -- never
    into the live cumulative feed:
      * shadow mode: live shipped legs are the WITHOUT side, the
        note's would-be legs are the WITH side;
      * promoted with bonused=0: the bonus changed no ranking, so
        WITHOUT == WITH (same legs, diff 0 by construction);
      * promoted with bonused>0: the without side was not recorded
        -- NOT reconstructable, counted and skipped.
    Legs whose odds were not recorded keep odds=None; they settle
    only when the final score makes profit exact without odds
    (a losing Over 1.5 leg is -1u at any odds). Settlement uses the
    run's own scores/outcome rows; unsettled stays pending.
    """
    slips_path = os.path.join(run_dir, "slips.json")
    if not os.path.exists(slips_path):
        return {"reconstructed": 0, "settled": 0, "pending": 0,
                "not_reconstructable": 0, "reason": "no slips.json"}
    with open(slips_path, encoding="utf-8") as f:
        doc = json.load(f)
    lookup, scores_by_id = _grade_lookup(run_dir)
    rows, not_recon, notes = [], 0, []
    for slip in doc.get("slips") or []:
        cat = slip.get("category")
        if cat not in CATEGORIES:
            continue
        match = _NOTE_RE.search(str(slip.get("note") or ""))
        if not match:
            not_recon += 1
            notes.append("%s: no goals-rich note" % cat)
            continue
        mode, bonused = match.group(1), int(match.group(3))
        would_be_ids = re.findall(r"sr:match:\d+", match.group(5))
        live_legs = slip.get("legs") or []
        live_by_id = {str(l.get("eventId")): l for l in live_legs}
        if mode == "promoted" and bonused > 0:
            not_recon += 1
            notes.append("%s: promoted bonused=%d, without side not "
                         "recorded" % (cat, bonused))
            continue
        if mode == "shadow":
            with_ids, without_legs = would_be_ids, live_legs
            with_legs = [live_by_id.get(eid) or
                         {"eventId": eid, "market": "Over/Under",
                          "outcome": "Over 1.5",
                          "specifier": "total=1.5", "odds": None}
                         for eid in with_ids]
        else:  # promoted, bonused=0: without == with
            with_legs = without_legs = live_legs
        pairs = _pair_recs(
            [leg_record(l) or {"eventId": str(l["eventId"]),
                               "market": "Over/Under",
                               "outcome": "Over 1.5",
                               "specifier": "total=1.5",
                               "odds": None}
             for l in with_legs],
            [leg_record(l) or {"eventId": str(l["eventId"]),
                               "market": "Over/Under",
                               "outcome": "Over 1.5",
                               "specifier": "total=1.5",
                               "odds": None}
             for l in without_legs])[0]
        for slot, (w, wo) in enumerate(pairs):
            row = {"date": str(date), "category": cat, "slot": slot,
                   "status": "pending", "source": "reconstructed",
                   "reconstruction": "%s mode, bonused=%d, from "
                   "slips.json goals-rich note" % (mode, bonused),
                   "with": w, "without": wo}
            profits = []
            for leg in (w, wo):
                if leg.get("odds"):
                    _, profit = _leg_profit(leg, lookup, scores_by_id)
                else:
                    # odds unrecorded: only a decisive losing totals
                    # leg has exact profit (-1u) without odds.
                    profit = None
                    m = _TOTALS_RE.match(str(leg.get("outcome") or ""))
                    score = _SCORE_RE.match(
                        str(scores_by_id.get(leg["eventId"]) or ""))
                    if m and score:
                        total = int(score.group(1)) + int(score.group(2))
                        won = (total > float(m.group(2))
                               if m.group(1) == "Over"
                               else total < float(m.group(2)))
                        if not won and total != float(m.group(2)):
                            profit = -1.0
                            leg["odds_unrecovered_result_decisive"] = True
                profits.append(profit)
            if profits[0] is not None and profits[1] is not None:
                row["status"] = "settled"
                row["profit_with"] = round(profits[0], 6)
                row["profit_without"] = round(profits[1], 6)
            rows.append(row)
    _write_jsonl(os.path.join(run_dir, RECONSTRUCTED_NAME), rows)
    return {"reconstructed": len(rows),
            "settled": sum(1 for r in rows
                           if r["status"] == "settled"),
            "pending": sum(1 for r in rows
                           if r["status"] == "pending"),
            "not_reconstructable": not_recon, "notes": notes,
            "path": os.path.join(run_dir, RECONSTRUCTED_NAME)}



def _kill_switch_current(run_dir, config_path=None):
    """Current global.goals_rich.kill_switch, read-only (never written).

    Search: explicit config_path, else <run>/slips_config.json, else
    the config beside this module. Unreadable/missing -> None (the
    harm report then states null honestly, never a guessed False).
    """
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = ([config_path] if config_path else
                  [os.path.join(run_dir, "slips_config.json"),
                   os.path.join(here, "slips_config.json")])
    for path in candidates:
        try:
            with open(path, encoding="utf-8") as f:
                cfg = json.load(f)
            val = ((cfg.get("global") or {}).get("goals_rich") or {}
                   ).get("kill_switch")
            if isinstance(val, bool):
                return val
        except (OSError, ValueError, AttributeError):
            continue
    return None


def _today_lagos():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Africa/Lagos")).strftime("%Y-%m-%d")


def settle_run(run_dir, date, env=None, config_path=None,
               today=None):
    """Settle paired + shadow rows for one run folder. Record-only.

    Idempotent: a partial nightly settle followed by the
    final morning settle replaces today's rows by
    (date, category, slot), never duplicates. Existing
    reconstructed pending rows are re-derived from
    slips.json + current scores so they settle as
    results land -- labelled source="reconstructed",
    excluded from the live cumulative feed and the
    harm verdict/min-n, exactly as before. The harm
    report states the current kill_switch (read-only;
    flipping it stays human-only) and is copied into
    today's sibling run folder when that exists and
    differs, so today's board panel can show it.
    """
    if not enabled(env):
        return {"enabled": False}
    # Scored-board recovery: a shipped board whose pending feed was
    # never written (strategy Goal Rush, 17-18 Dec 2026) pairs its
    # shipped legs against its recorded shadow before settling.
    # Mismatched or missing shadows record nothing.
    try:
        shipped_recording = record_from_shipped_board(
            run_dir, date, env=env)
    except Exception as exc:  # noqa: BLE001 record-only
        shipped_recording = {"error": repr(exc)}
    lookup, scores_by_id = _grade_lookup(run_dir)
    pending = _read_jsonl(os.path.join(run_dir, PENDING_NAME))
    settled, still_pending = settle_paired_rows(
        pending, lookup, scores_by_id)

    # Cumulative paired feed: carry prior days' settled rows forward
    # (sibling run folders, latest earlier date wins per key), dedup
    # by (date, category, slot); today's settlement replaces its own.
    by_key = {}
    parent = os.path.dirname(os.path.abspath(run_dir))
    if os.path.isdir(parent):
        for name in sorted(os.listdir(parent)):
            if name >= str(date):
                continue
            for row in _read_jsonl(os.path.join(parent, name,
                                                PAIRED_NAME)):
                by_key[(row.get("date"), row.get("category"),
                        row.get("slot"))] = row
    for row in settled:
        by_key[(row["date"], row["category"], row["slot"])] = row
    cumulative = [by_key[k] for k in sorted(
        by_key, key=lambda k: (str(k[0]), str(k[1]), k[2] or 0))]
    _write_jsonl(os.path.join(run_dir, PAIRED_NAME), cumulative)

    # Reconstructed backfill rows ride along for the monitor's
    # separate summary only; they never enter the live cumulative
    # feed above or the primary verdict. Existing reconstructed rows
    # are re-derived (slips.json + current scores) so pending ones
    # settle as results land instead of staying pending forever
    # (14 Dec 2026: 27 pending, settle_run never reconstructed).
    # Fail-open, and never wipe existing rows: if re-derivation
    # yields nothing (e.g. slips note no longer reconstructable),
    # the prior file is restored untouched. No file -> no
    # spontaneous reconstruction here; backfill stays an explicit
    # --reconstruct act, never a silent side effect of settling.
    recon_path = os.path.join(run_dir, RECONSTRUCTED_NAME)
    recon_summary = None
    if os.path.exists(recon_path) and os.path.exists(
            os.path.join(run_dir, "slips.json")):
        try:
            with open(recon_path, encoding="utf-8") as f:
                prior_recon = f.read()
            recon_summary = reconstruct_pairs(run_dir, date)
            if not recon_summary.get("reconstructed") and \
                    prior_recon.strip():
                with open(recon_path, "w", encoding="utf-8") as f:
                    f.write(prior_recon)
                recon_summary = dict(recon_summary,
                                     restored_prior=True)
        except Exception as _exc:  # noqa: BLE001 record-only
            recon_summary = {"error": repr(_exc)}
    recon_rows = [r for r in _read_jsonl(recon_path)
                  if r.get("status") == "settled"]
    import goals_rich_harm_monitor as harm
    report = harm.monitor(
        cumulative + recon_rows,
        kill_switch=_kill_switch_current(run_dir, config_path))
    harm_path = os.path.join(run_dir, "goals_rich_harm_%s.json" % date)
    with open(harm_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, sort_keys=True)
    # Copy the harm report (not the feed) into today's run folder so
    # today's board panel shows the latest verdict instead of
    # "not yet run" (morning scoring settles yesterday's folder).
    harm_today_copy = None
    try:
        today_name = today or _today_lagos()
        today_dir = os.path.join(parent, str(today_name))
        if (str(today_name) != str(date)
                and os.path.isdir(today_dir)):
            harm_today_copy = os.path.join(
                today_dir, os.path.basename(harm_path))
            with open(harm_today_copy, "w", encoding="utf-8") as f:
                json.dump(report, f, indent=2, sort_keys=True)
    except Exception:  # noqa: BLE001 record-only copy
        harm_today_copy = None
    harm_flag_path = write_harm_flag(run_dir, date, report)
    shadow_slips = settle_shadow_slips(run_dir, lookup, scores_by_id)

    shadow_summary = {"rows": 0, "settled_paired": 0}
    shadow_rows = _read_jsonl(os.path.join(run_dir, "shadow_books.jsonl"))
    if shadow_rows:
        import shadow_books
        settled_shadow = shadow_books.settle_rows(
            shadow_rows, _shadow_results(lookup))
        _write_jsonl(os.path.join(run_dir, "shadow_books_settled.jsonl"),
                     settled_shadow)
        evaluation = shadow_books.evaluate(settled_shadow)
        with open(os.path.join(run_dir, "shadow_books_evaluation.json"),
                  "w", encoding="utf-8") as f:
            json.dump(evaluation, f, indent=2, sort_keys=True)
        shadow_summary = {
            "rows": len(settled_shadow),
            "settled_paired": sum(
                1 for r in settled_shadow
                if r.get("status") == "settled_paired"),
            "settled_unpaired": sum(
                1 for r in settled_shadow
                if r.get("status") == "settled_unpaired"),
        }
    try:
        daily_count = write_daily_count(run_dir, date)
    except Exception as exc:  # noqa: BLE001 record-only
        daily_count = {"error": repr(exc)}
    return {"enabled": True, "date": str(date),
            "shipped_board_recording": shipped_recording,
            "daily_count": daily_count,
            "pending_found": len(pending),
            "settled_today": len(settled),
            "still_pending": still_pending,
            "cumulative_paired": len(cumulative),
            "harm_status": report["status"],
            "harm_path": harm_path,
            "harm_today_copy": harm_today_copy,
            "reconstructed": recon_summary,
            "harm_flag_path": harm_flag_path,
            "n_live_paired_units": report["n_live_paired_units"],
            "n_reconstructed_paired_units":
                report["n_reconstructed_paired_units"],
            "shadow_slips": shadow_slips,
            "shadow": shadow_summary}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--record-shipped-board", action="store_true",
                    help="pair shipped slips.json legs against the "
                         "recorded OFF shadow where the pending "
                         "feed is missing (no invented pairs)")
    ap.add_argument("--daily-count", action="store_true",
                    help="write and print the daily paired count "
                         "against the 30-unit gate")
    ap.add_argument("--reconstruct", action="store_true",
                    help="backfill reconstructed pairs from slips.json "
                         "goals-rich notes (labelled, separate file)")
    args = ap.parse_args(argv)
    if args.record_shipped_board:
        print(json.dumps(record_from_shipped_board(
            args.run_dir, args.date), indent=2, sort_keys=True))
        return 0
    if args.daily_count:
        print(json.dumps(write_daily_count(args.run_dir, args.date),
                         indent=2, sort_keys=True))
        return 0
    if args.reconstruct:
        print(json.dumps(reconstruct_pairs(args.run_dir, args.date),
                         indent=2, sort_keys=True))
        return 0
    print(json.dumps(settle_run(args.run_dir, args.date),
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())


# Live names; shadow names stay as compatibility aliases.
counterfactual_slip_record = shadow_slip_record
record_counterfactual_slip = record_shadow_slip
settle_counterfactual_slips = settle_shadow_slips
