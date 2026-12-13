#!/usr/bin/env python3
"""H5 re-pin workflow (Decision 9, Peter approved 6 Dec 2026).

Replaces the hard H5 fail-loud assertion with a re-pin path. When a new
scored day lands, the Loop re-pins the evaluator (recomputes the baseline
from the current DB) and logs it LOUDLY, instead of failing. The weekly
review no longer has to re-pin by hand before the Loop can run.

What triggers a re-pin (GROWTH):
  * n_picks is UP vs the pin's expected_input, AND
  * heldout_date is LATER than the pin's expected heldout_date, AND
  * held-out decisive count is UP or equal, AND
  * every decisive held-out pick still carries p_raw and fair
    (no missing data — a new day's rows are complete).

What still FAILS LOUDLY (IncompleteInputError, no re-pin, no score):
  * n_picks DOWN, or heldout_date EARLIER (data lost or stale), or
  * held-out decisive count DOWN, or
  * any decisive held-out pick missing p_raw or fair (incomplete data).
  A partial view must never produce a confident verdict (H5, program.md).

The evaluator VERSION stays v1.0.5 on a re-pin: this is an expected-value
advance (the same class of change as the v1.0.4 -> v1.0.5 re-pin), not a
scoring-arithmetic, gate, bootstrap, or seed change. No code file is
touched by a re-pin — only evaluator_pin.json (expected_input,
heldout_content_digest, and a repin_YYYY-MM-DD record) and baseline.json
(the recomputed held-out baseline). Both files are backed up before they
are written (timestamped .bak copies next to the originals, following the
baseline.v1.0.4.json preservation pattern).

Loud log for every re-pin (three places, so it cannot be missed):
  1. stderr: "RE-PIN: ..." with old -> new counts and dates.
  2. repin_log.jsonl (next to this module): one JSON line per re-pin.
  3. evaluator_pin.json: a "repin_YYYY-MM-DD" record (same shape as the
     v1.0.5 re-pin record).

This module never touches the DB, the evaluator's scoring arithmetic,
the gate, or any engine file. It reads the DB only through
evaluator.load_picks (read-only). A re-pin is an expected-value advance,
not a landing — it never keeps, discards, or lands an experiment.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import evaluator  # noqa: E402  (frozen evaluator — read-only scoring)
from context_completeness import IncompleteInputError  # noqa: E402

WAT = timezone(timedelta(hours=1))  # Africa/Lagos, UTC+1, no DST

PIN_PATH = HERE / "evaluator_pin.json"
BASELINE_PATH = HERE / "baseline.json"
REPIN_LOG_PATH = HERE / "repin_log.jsonl"


def _now_wat_iso() -> str:
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("Africa/Lagos")).isoformat()
    except Exception:
        return datetime.now(WAT).isoformat()


def _today_wat() -> str:
    return _now_wat_iso()[:10]


def read_pin(pin_path: Path = PIN_PATH) -> dict:
    """evaluator_pin.json as a dict (empty dict when unreadable)."""
    try:
        with open(pin_path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def expected_input(pin: dict) -> dict | None:
    """The pin's expected input, or None when the pin carries none.

    expected_input = {"n_picks": int, "heldout_date": "YYYY-MM-DD",
    "heldout_decisive": int}. This is the source of truth for what the
    evaluator's input should look like; evaluator.py reads it instead of
    hard-coding the counts (Decision 9).
    """
    exp = pin.get("expected_input")
    if not isinstance(exp, dict):
        return None
    if "n_picks" not in exp or "heldout_date" not in exp:
        return None
    return exp


def observed_input(picks: list) -> dict:
    """What the loaded picks actually look like (counts + completeness)."""
    dates = sorted({p.get("date") for p in picks if p.get("date")})
    _, held = evaluator.heldout_split(picks)
    decisive = [p for p in held if p.get("outcome") in (1, 0)]
    missing = [p.get("eventId") for p in decisive
               if p.get("p_raw") is None or p.get("fair") is None]
    return {
        "n_picks": len(picks),
        "heldout_date": dates[-1] if dates else None,
        "heldout_decisive": sum(
            1 for p in decisive
            if p.get("p_raw") is not None and p.get("fair") is not None),
        "missing_event_ids": missing,
    }


def classify(observed: dict, expected: dict) -> str:
    """'match' | 'growth' | 'shrinkage_or_incomplete'.

    match: the input is exactly what the pin expects — no re-pin.
    growth: a new scored day landed (counts up, date later, data
      complete) — re-pin and proceed.
    shrinkage_or_incomplete: anything else — fail loudly, never re-pin.
    """
    if observed["missing_event_ids"]:
        return "shrinkage_or_incomplete"
    exp_n = expected["n_picks"]
    exp_date = expected["heldout_date"]
    exp_dec = expected.get("heldout_decisive")
    if (observed["n_picks"] == exp_n
            and observed["heldout_date"] == exp_date
            and (exp_dec is None or observed["heldout_decisive"] == exp_dec)):
        return "match"
    if (observed["n_picks"] > exp_n
            and observed["heldout_date"] is not None
            and observed["heldout_date"] > exp_date
            and (exp_dec is None
                 or observed["heldout_decisive"] >= exp_dec)):
        return "growth"
    return "shrinkage_or_incomplete"


def _per_day_score(picks: list, day: str) -> dict:
    """score_picks() over one day's held-out rows (for baseline per_day)."""
    day_picks = [p for p in picks if p.get("date") == day]
    s = evaluator.score_picks(day_picks)
    return {
        "n_decisive": s["n_decisive"],
        "win": s.get("n_win", 0),
        "loss": s.get("n_loss", 0),
        "logloss_model": s["logloss_model"],
        "logloss_market": s["logloss_market"],
        "brier_model": s["brier_model"],
        "brier_market": s["brier_market"],
        "hit_rate": s["hit_rate"],
    }


def _day_summary(picks: list, day: str) -> str:
    """Human-readable one-line summary for baseline overall_scored_days."""
    day_picks = [p for p in picks if p.get("date") == day]
    dec = [p for p in day_picks if p.get("outcome") in (1, 0)]
    w = sum(1 for p in dec if p["outcome"] == 1)
    l = sum(1 for p in dec if p["outcome"] == 0)
    push = sum(1 for p in day_picks if p.get("outcome") == "push")
    n = len(dec)
    hit = (w / n * 100) if n else 0.0
    profit = sum((p["odds"] - 1.0) if p["outcome"] == 1 else -1.0
                 for p in dec if p.get("odds"))
    roi = (profit / n * 100) if n else 0.0
    return (f"{w} W / {l} L / {push} push, hit rate {hit:.1f}%, "
            f"ROI {roi:+.1f}% (flat 1 unit, recomputed at re-pin)")


def repin(picks: list, source: str, pin_path: Path = PIN_PATH,
          baseline_path: Path = BASELINE_PATH) -> dict:
    """Perform the re-pin: recompute the baseline, update pin + baseline.

    Backs up both files first (timestamped .bak next to the originals),
    then writes the new expected_input + heldout_content_digest into the
    pin (plus a repin_YYYY-MM-DD record) and the recomputed baseline into
    baseline.json. Logs loudly (stderr + repin_log.jsonl). Returns the
    re-pin record. The evaluator version is NOT bumped (expected-value
    advance only).
    """
    pin = read_pin(pin_path)
    old_exp = expected_input(pin)
    obs = observed_input(picks)
    _, held = evaluator.heldout_split(picks)
    new_base = evaluator.score_picks(held)
    new_digest = evaluator.heldout_content_digest(picks)
    today = _today_wat()
    now = _now_wat_iso()

    # --- Backups (before any write) -------------------------------------
    stamp = now.replace(":", "").replace("+", "p").replace(".", "p")
    pin_bak = pin_path.with_name(pin_path.name + f".bak.{stamp}")
    base_bak = baseline_path.with_name(
        baseline_path.name + f".bak.{stamp}")
    if pin_path.exists():
        shutil.copy2(pin_path, pin_bak)
    if baseline_path.exists():
        shutil.copy2(baseline_path, base_bak)

    # --- Recompute the baseline -----------------------------------------
    new_day = obs["heldout_date"]
    old_baseline = {}
    try:
        with open(baseline_path, encoding="utf-8") as fh:
            old_baseline = json.load(fh)
    except (OSError, ValueError):
        old_baseline = {}
    dec = [p for p in held if p.get("outcome") in (1, 0)]
    w = sum(1 for p in dec if p["outcome"] == 1)
    l = sum(1 for p in dec if p["outcome"] == 0)
    push = sum(1 for p in held if p.get("outcome") == "push")
    not_gradeable = sum(1 for p in held
                        if p.get("outcome") is None
                        and p.get("grade_delivered") == "not_gradeable")
    no_result = sum(1 for p in held
                    if p.get("outcome") is None
                    and p.get("grade_delivered") != "not_gradeable")
    held_n = {
        "decisive_win_loss": new_base["n_decisive"],
        "win": w,
        "loss": l,
        "picks": len(held),
        "push_excluded": push,
        "ungraded_excluded": not_gradeable,
        "no_result_excluded": no_result,
        "note": (f"Cumulative held-out from 2 Dec 2026 (approved 4 Dec "
                 f"2026). Re-pinned {today} WAT (Decision 9 re-pin "
                 f"workflow): new scored day {new_day} landed; held-out "
                 f"now {new_base['n_decisive']} decisive "
                 f"({w} W / {l} L)."),
    }
    # Slice 6 (13 Dec 2026): recompute EVERY held-out day. The old code
    # refreshed only the new day, so corrected/reloaded earlier days went
    # stale in baseline.json (per_day summed to 1,827 decisive against a
    # 2,177 held-out total at the 12 Dec re-pin).
    per_day = {day: _per_day_score(picks, day)
               for day in sorted({p.get("date") for p in held if p.get("date")})}
    overall = dict(old_baseline.get("overall_scored_days", {}))
    overall[f"dec_{new_day[8:10]}"] = _day_summary(picks, new_day)
    overall["graded_picks_total"] = (
        sum(1 for p in picks if p.get("outcome") in (1, 0)))
    new_baseline = dict(old_baseline)
    new_baseline.update({
        "evaluator_version": evaluator.EVALUATOR_VERSION,
        "pinned": (f"{today} WAT by the Decision 9 re-pin workflow "
                   f"(new scored day {new_day} landed; evaluator "
                   f"v1.0.5, expected-value advance only — no scoring "
                   f"arithmetic, gate, bootstrap, or seed change)"),
        "held_out_n": held_n,
        "primary_gate_metric_log_loss": {
            "model": new_base["logloss_model"],
            "market_raw_implied_1_over_odds": new_base["logloss_market"],
            "skill_vs_market": (round(
                new_base["logloss_market"] - new_base["logloss_model"], 6)
                if new_base["logloss_model"] is not None
                and new_base["logloss_market"] is not None else None),
            "reproduced_from": ("evaluator.py score_picks() over "
                                "cumulative held-out p_raw vs "
                                "fair=1/odds; recomputed at re-pin"),
        },
        "brier": {
            "model": new_base["brier_model"],
            "market": new_base["brier_market"],
            "skill": new_base["brier_skill"],
            "note": ("Log-loss stays primary and Brier is co-reported, "
                     "as before."),
        },
        "per_day": per_day,
        "overall_scored_days": overall,
        "previous_baseline": {
            "held_out_n_decisive": old_baseline.get("held_out_n", {}).get(
                "decisive_win_loss"),
            "logloss_model": old_baseline.get(
                "primary_gate_metric_log_loss", {}).get("model"),
            "logloss_market": old_baseline.get(
                "primary_gate_metric_log_loss", {}).get(
                    "market_raw_implied_1_over_odds"),
            "pinned": old_baseline.get("pinned"),
        },
    })

    # --- Update the pin --------------------------------------------------
    new_pin = dict(pin)
    new_pin["expected_input"] = {
        "n_picks": obs["n_picks"],
        "heldout_date": obs["heldout_date"],
        "heldout_decisive": obs["heldout_decisive"],
        "updated": now,
        "note": ("Source of truth for what the evaluator's input should "
                 "look like (Decision 9). Advances on every re-pin."),
    }
    new_pin["heldout_content_digest"] = new_digest
    # The OLD decisive count comes from the pin's expected_input (the
    # source of truth for what the input should look like), falling back
    # to the old baseline's held_out_n when the pin carries none.
    old_decisive = (old_exp.get("heldout_decisive")
                    if old_exp and old_exp.get("heldout_decisive") is not None
                    else old_baseline.get("held_out_n", {}).get(
                        "decisive_win_loss"))
    repin_key = f"repin_{today}"
    record = {
        "when": now,
        "source": source,
        "old_expected_input": old_exp,
        "new_expected_input": new_pin["expected_input"],
        "old_heldout_decisive": old_decisive,
        "new_heldout_decisive": new_base["n_decisive"],
        "new_baseline_logloss": {
            "model": new_base["logloss_model"],
            "market": new_base["logloss_market"],
        },
        "new_baseline_brier": {
            "model": new_base["brier_model"],
            "market": new_base["brier_market"],
        },
        "new_baseline_hit_rate": new_base["hit_rate"],
        "evaluator_version": evaluator.EVALUATOR_VERSION,
        "version_note": ("Evaluator version UNCHANGED (v1.0.5): "
                         "expected-value advance only, not a code change."),
        "backups": {
            "evaluator_pin": str(pin_bak.name),
            "baseline": str(base_bak.name),
        },
        "what": (f"New scored day {new_day} landed: n_picks "
                 f"{old_exp['n_picks'] if old_exp else '?'} -> "
                 f"{obs['n_picks']}, heldout_date "
                 f"{old_exp['heldout_date'] if old_exp else '?'} -> "
                 f"{obs['heldout_date']}, held-out decisive "
                 f"{old_decisive} "
                 f"-> {new_base['n_decisive']}. Baseline recomputed; "
                 f"pin + baseline updated with backups."),
    }
    new_pin[repin_key] = record

    with open(baseline_path, "w", encoding="utf-8") as fh:
        json.dump(new_baseline, fh, indent=1)
        fh.write("\n")
    with open(pin_path, "w", encoding="utf-8") as fh:
        json.dump(new_pin, fh, indent=1)
        fh.write("\n")

    # --- Loud log ---------------------------------------------------------
    msg = (f"RE-PIN: new scored day {new_day} landed — n_picks "
           f"{old_exp['n_picks'] if old_exp else '?'} -> {obs['n_picks']}, "
           f"heldout_date "
           f"{old_exp['heldout_date'] if old_exp else '?'} -> "
           f"{obs['heldout_date']}, held-out decisive "
           f"{old_decisive} "
           f"-> {new_base['n_decisive']}, log-loss model "
           f"{new_base['logloss_model']} vs market "
           f"{new_base['logloss_market']}. Baseline recomputed; "
           f"evaluator_pin.json + baseline.json updated (backups: "
           f"{pin_bak.name}, {base_bak.name}). Evaluator version "
           f"unchanged ({evaluator.EVALUATOR_VERSION}).")
    print(msg, file=sys.stderr)
    with open(REPIN_LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"when": now, "record": record}) + "\n")
    return record


def repin_if_grown(picks: list, source: str,
                   pin_path: Path = PIN_PATH,
                   baseline_path: Path = BASELINE_PATH) -> dict | None:
    """Re-pin when the input grew (new scored day), else fail or pass.

    Returns None when the input matches the pin (no re-pin needed).
    Returns the re-pin record when it re-pinned. Raises
    IncompleteInputError on shrinkage/incompleteness (fail loudly — the
    caller must NOT score a partial view). Called by
    evaluator.load_picks() when its H5 assertion fails, and by the
    repin.py CLI.
    """
    pin = read_pin(pin_path)
    expected = expected_input(pin)
    if expected is None:
        raise IncompleteInputError(
            f"{source}: evaluator_pin.json carries no expected_input — "
            f"cannot tell growth from truncation; refusing to score an "
            f"unverifiable input (add expected_input to the pin)")
    obs = observed_input(picks)
    kind = classify(obs, expected)
    if kind == "match":
        return None
    if kind == "growth":
        return repin(picks, source, pin_path, baseline_path)
    # Shrinkage or incompleteness — fail loudly, never re-pin.
    detail = []
    if obs["n_picks"] < expected["n_picks"]:
        detail.append(f"n_picks {obs['n_picks']} < expected "
                      f"{expected['n_picks']} (data lost)")
    if (obs["heldout_date"] is not None
            and obs["heldout_date"] < expected["heldout_date"]):
        detail.append(f"heldout_date {obs['heldout_date']} < expected "
                      f"{expected['heldout_date']} (input is stale)")
    exp_dec = expected.get("heldout_decisive")
    if exp_dec is not None and obs["heldout_decisive"] < exp_dec:
        detail.append(f"held-out decisive {obs['heldout_decisive']} < "
                      f"expected {exp_dec} (held-out day incomplete)")
    if obs["missing_event_ids"]:
        detail.append(f"{len(obs['missing_event_ids'])} held-out pick(s) "
                      f"with a decisive outcome are missing a model "
                      f"probability or fair price "
                      f"(e.g. {obs['missing_event_ids'][:3]})")
    raise IncompleteInputError(
        f"{source}: input does not match the pin and is NOT growth — "
        f"refusing to score a partial view. " + "; ".join(detail))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="H5 re-pin workflow (Decision 9): re-pin the evaluator "
                    "when a new scored day lands, fail loudly otherwise.")
    ap.add_argument("--check-only", action="store_true",
                    help="Report match/growth/shrinkage; write nothing.")
    ap.add_argument("--pin", default=str(PIN_PATH))
    ap.add_argument("--baseline", default=str(BASELINE_PATH))
    args = ap.parse_args(argv)

    pin_path = Path(args.pin)
    baseline_path = Path(args.baseline)
    # Load WITHOUT the H5 assertion (check=False): this CLI is the tool
    # that decides whether a re-pin is due, so it must see the raw input
    # — calling the asserting load_picks() here would re-pin as a side
    # effect and make --check-only meaningless.
    try:
        picks, src = evaluator.load_picks(check=False)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    pin = read_pin(pin_path)
    expected = expected_input(pin)
    if expected is None:
        print("error: evaluator_pin.json carries no expected_input",
              file=sys.stderr)
        return 2
    obs = observed_input(picks)
    kind = classify(obs, expected)
    print(f"input: n_picks {obs['n_picks']} (expected "
          f"{expected['n_picks']}), heldout_date {obs['heldout_date']} "
          f"(expected {expected['heldout_date']}), held-out decisive "
          f"{obs['heldout_decisive']} (expected "
          f"{expected.get('heldout_decisive')}) — {kind}")
    if args.check_only:
        return 0
    if kind == "match":
        print("input matches the pin — no re-pin needed.")
        return 0
    if kind == "growth":
        repin(picks, src, pin_path, baseline_path)
        return 0
    print("error: input is shrinkage/incomplete — refusing to re-pin; "
          "see the message above for what is missing.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
