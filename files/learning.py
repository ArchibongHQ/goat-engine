#!/usr/bin/env python3
"""All-candidate outcome dataset for the learning loop (ORACLE import 5b).

Adapted from ORACLE `tools/learning.py` (verbatim copy in
oracle_learning.py, HEAD 184ce80d). `settle_daily.py` settles the
DELIVERED picks; the fitters need the opposite population: EVERY scored
candidate of EVERY analysed fixture, picked or not, otherwise the fit
sees only the selection-biased winners. This module turns a verdicts
file + results.json into one row per candidate and upserts them into
outcomes.jsonl.

ROW SCHEMA (one JSON object per line; key = (date, eventId, type_key))
---------------------------------------------------------------------
    date, eventId, home, away, league, kickoff_wat
    type_key, market_type (GOAT AI canonical family + outcome), is_pick,
    tier (None -- GOAT AI has no ORACLE tiers; the slip membership is
    recorded in slip_kinds instead)
    p_raw            raw_prob / 100 (the board's stated chance, BEFORE the
                     band discount -- the fit input; the band-discounted
                     confidence is carried separately as p_cal)
    p_cal            band-discounted confidence / 100 (the ranking
                     probability; null when the verdict has no confidence)
    fair             1/odds (raw implied probability of the price taken)
                     TODAY -- fair_is_raw_implied is always True. The
                     docstring used to promise a de-vigged fair "where
                     derivable"; the code never derived one, and panel.py
                     already documents the same raw-implied definition.
                     Deriving the de-vigged fair from the 1X2 ladder is
                     a proposed follow-up (findings entry), not built here.
    ev               raw_edge in points (the value-edge component)
    odds             price taken (null for unpicked candidates)
    odds_open        the opening price of this candidate: the STAMPED
                     odds_open on the verdict itself first (odds_open.py
                     first-write-wins store, stamped post-analysis; the
                     canonical open), falling back to the events.json
                     first-scrape lookup. NEVER the current board price
                     (against the same close it would make movement a
                     function of CLV).
    closing_odds, closing_seen_at, closing_source ("capture" |
                     "football_data_consensus" | "sharp_pinnacle")
    clv              odds / closing_odds - 1 (ratio form, ORACLE
                     settle_daily publication; the log form lives in
                     clv_log)
    clv_log          log(odds / closing_odds) (primary CLV form)
    movement         (odds_open - close) / odds_open, the market's own
                     line movement; null without an odds_open
    outcome          1 win | 0 loss | "push" | "half_win" | "half_loss" |
                     null (ungradable)
    score, result_source, unsettleable_reason
    combined_score   GOAT AI reporting-only score (Edge 40 / Confidence 20 /
                     Data 15 / LowVar 0 / News 10) — a number on the
                     verdict, never a ranking input (Phase 7)
    pivoted, thin_data, slip_kinds (slips this pick was a leg of)

Only candidates of fixtures with a result are written (a fixture with no
score yet is retried on the next run, so the dataset never holds a guess).
Pushes and half results are kept but the fitters use outcome in {1, 0}
only. First-write-wins for probabilities, price and engine_run (a later
upsert only updates closing, outcome, score and settlement fields).
Readers should call dedupe_cross_date.

Usage:
  python3 learning.py --run-dir <run folder> [--verdicts verdicts.json]
      [--results results.json] [--events events.json]
      [--closing closing_prices.json] [--out outcomes.jsonl]
      [--slips slips.json]
  Writes (upserts) into <run-dir>/outcomes.jsonl by default.
"""

import argparse
import json
import math
import os
import stat
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import closing_odds as co_mod
import clv as clv_mod
import grading
import scoring

_OUTCOME_OF_LETTER = {"W": 1, "L": 0, "P": "push", "V": "half_win", "U": "half_loss"}
DEFAULT_RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-01"


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _type_key(pick):
    """(date, eventId, type_key) key: family + outcome + specifier."""
    fam = pick.get("market_family") or "unknown"
    outcome = str(pick.get("outcome") or "").strip().lower().replace(" ", "_")
    spec = str(pick.get("specifier") or "").replace("=", "_")
    return f"{fam}_{outcome}_{spec}" if spec else f"{fam}_{outcome}"


def _opening_odds(events_by_id, pick):
    """The first-scrape price of this candidate from events.json
    (the 06:00 WAT acquisition sidecar). Never the board price."""
    ev = events_by_id.get(pick.get("eventId"))
    if not ev:
        return None
    odds = (ev.get("odds") or {}).get("markets") or []
    for m in odds:
        if not isinstance(m, dict):
            continue
        if str(m.get("id")) != str(pick.get("market_id") or ""):
            continue
        outs = m.get("outcomes") or {}
        v = _num(outs.get(str(pick.get("outcome") or "").strip()))
        if v is not None:
            return v
    return None


def build_rows(verdicts, results_by_id, date, *, closing_prices=None,
               closing_rows=None, events_by_id=None, slips=None, fd=None):
    """(rows, summary) for every candidate of every fixture with a result.

    Candidates = the selected market of every SELECTION verdict, plus
    one row per NO_BET fixture (result only, outcome graded from the
    scoreline-derivable candidates is not a pick). Unpicked
    scoreline-derivable candidates (1X2 / Over-Under 2.5 / BTTS) are
    added by scoring.build_outcome_rows and merged here with
    picked=false, odds=null -- the anti-selection-bias dataset.
    """
    closing_prices = closing_prices or {}
    closing_rows = closing_rows or []
    events_by_id = events_by_id or {}
    slip_kinds = {}
    if isinstance(slips, dict):
        for name, slip in slips.items():
            if isinstance(slip, dict):
                for leg in slip.get("legs") or []:
                    slip_kinds.setdefault(leg.get("eventId"), []).append(name)
    # Score the board once (grades + CLV, CLV before result).
    pick_rows, _summary = scoring.score_board(
        verdicts, results_by_id, closing_prices,
        closing_rows=closing_rows, fd=fd)
    by_event = {}
    for r in pick_rows:
        by_event.setdefault(r["eventId"], []).append(r)

    rows = []
    n_cand = n_no_result = 0
    for v in verdicts:
        event_id = v.get("eventId")
        result = results_by_id.get(event_id)
        if result is None:
            n_no_result += 1
            continue
        score = f"{result['home_score']}-{result['away_score']}"
        if v.get("verdict") != "SELECTION":
            n_cand += 1
            rows.append({
                "date": date, "eventId": event_id,
                "home": v.get("home"), "away": v.get("away"),
                "league": v.get("league"), "kickoff_wat": v.get("kickoff_wat"),
                "type_key": "no_bet", "market_type": "no_bet",
                "is_pick": False, "tier": None,
                "p_raw": None, "p_cal": None, "fair": None,
                "fair_is_raw_implied": None,
                "ev": None, "odds": None, "odds_open": None,
                "closing_odds": None, "closing_seen_at": None,
                "closing_source": None, "clv": None, "clv_log": None,
                "movement": None, "outcome": None, "score": score,
                "result_source": result.get("source"),
                "unsettleable_reason": v.get("no_bet_reason"),
                "combined_score": None, "pivoted": False,
                "thin_data": bool(v.get("thin_data")),
                "slip_kinds": [],
            })
            continue
        for r in by_event.get(event_id, []):
            n_cand += 1
            grade = r["grade"]
            clv_row = r["clv"]
            close = clv_row.get("closing_odds") if clv_row.get("clv") == "available" else None
            # Prefer the stamped odds_open on the verdict itself
            # (odds_open.py first-write-wins store, post-analysis step);
            # fall back to the events.json first-scrape lookup. When
            # odds_open.py runs after this module in the pipeline, the
            # verdict carries no stamp yet and the fallback covers it;
            # the next run (re-score) finds the stamp, and _merge keeps
            # the first-seen odds_open across upserts.
            odds_open = _num(v.get("odds_open"))
            if odds_open is None:
                odds_open = _opening_odds(events_by_id, v)
            rows.append({
                "date": date, "eventId": event_id,
                "home": v.get("home"), "away": v.get("away"),
                "league": v.get("league"), "kickoff_wat": v.get("kickoff_wat"),
                "type_key": _type_key(v),
                "market_type": f"{v.get('market_family')}_{str(v.get('outcome') or '').lower().replace(' ', '_')}",
                "family": v.get("market_family"),
                "market": v.get("market"),
                "specifier": (v.get("specifier")
                              if isinstance(v.get("specifier"), str)
                              else None),
                "outcome_name": v.get("outcome"),
                "track": v.get("track"),
                "is_pick": True, "tier": None,
                "p_raw": (_num(v.get("raw_prob")) / 100.0) if v.get("raw_prob") is not None else None,
                "p_cal": (_num(v.get("confidence")) / 100.0) if v.get("confidence") is not None else None,
                "fair": (1.0 / float(v["odds"])) if v.get("odds") else None,
                "fair_is_raw_implied": True,
                "ev": _num(v.get("raw_edge")),
                "odds": _num(v.get("odds")),
                "odds_open": odds_open,
                "closing_odds": close,
                "closing_seen_at": clv_row.get("closing_retrieved_at"),
                "closing_source": clv_row.get("reference"),
                "clv": clv_row.get("clv_linear") if clv_row.get("clv") == "available" else None,
                "clv_log": clv_row.get("clv_log") if clv_row.get("clv") == "available" else None,
                "movement": co_mod.movement(odds_open, close),
                "outcome": _OUTCOME_OF_LETTER.get(grade["outcome"]),
                "score": score,
                "result_source": result.get("source"),
                "unsettleable_reason": grade.get("reason"),
                "combined_score": _num(v.get("combined_score")),
                "pivoted": bool(v.get("pivoted")),
                "thin_data": bool(v.get("thin_data")),
                "slip_kinds": slip_kinds.get(event_id, []),
            })
    # Unpicked scoreline-derivable candidates (anti-selection-bias).
    for oc in scoring.build_outcome_rows(verdicts, results_by_id):
        if oc.get("picked") or oc.get("candidate") in ("selected_market", "no_bet"):
            continue
        rows.append({
            "date": date, "eventId": oc["eventId"],
            "home": oc.get("home"), "away": oc.get("away"),
            "league": None, "kickoff_wat": None,
            "type_key": f"candidate_{oc['candidate']}",
            "market_type": f"candidate_{oc['candidate']}",
            "is_pick": False, "tier": None,
            "p_raw": None, "p_cal": None, "fair": None,
            "fair_is_raw_implied": None,
            "ev": None, "odds": None, "odds_open": None,
            "closing_odds": None, "closing_seen_at": None,
            "closing_source": None, "clv": None, "clv_log": None,
            "movement": None,
            "outcome": 1 if oc["grade"] == "W" else (0 if oc["grade"] == "L" else None),
            "score": oc.get("result"), "result_source": None,
            "unsettleable_reason": None,
            "combined_score": None, "pivoted": False, "thin_data": None,
            "slip_kinds": [],
        })
    summary = {
        "date": date, "fixtures": len(verdicts), "candidates": n_cand,
        "rows": len(rows), "skipped_no_result": n_no_result,
        "graded": sum(1 for r in rows if r["outcome"] in (1, 0)),
        "closing": sum(1 for r in rows if r["closing_odds"] is not None),
        "clv": sum(1 for r in rows if r["clv"] is not None),
    }
    return rows, summary


def _ident(r):
    return (r.get("date"), r.get("eventId"), r.get("type_key"))


# Fields frozen at first sight: a later run for a past date must never
# rewrite them. Everything else (closing, clv, movement, outcome, score,
# result_source, unsettleable_reason) is settlement data and is updated.
FROZEN_FIELDS = (
    "league", "kickoff_wat", "market_type", "is_pick", "tier",
    "p_raw", "p_cal", "fair", "fair_is_raw_implied", "ev", "odds",
    "combined_score", "pivoted", "thin_data", "slip_kinds",
)
_PROB_COMPARE = ("p_raw", "p_cal", "fair", "odds", "ev")


def _same(a, b):
    fa, fb = _num(a), _num(b)
    if fa is None or fb is None:
        return fa is None and fb is None
    return abs(fa - fb) <= 1e-9


def _prob_differs(old, new):
    return any(k in old and not _same(old.get(k), new.get(k)) for k in _PROB_COMPARE)


def _merge(old, new):
    """Settlement fields come from `new`; probabilities, price and
    engine_run stay as first seen (`old`). A rerun without a closing
    price or an outcome must not erase what an earlier run had."""
    out = dict(new)
    for k in FROZEN_FIELDS:
        if k in old:
            out[k] = old[k]
        else:
            out.pop(k, None)
    for k in ("closing_odds", "closing_seen_at", "closing_source", "clv",
              "clv_log", "movement", "outcome", "score", "result_source"):
        if out.get(k) is None and old.get(k) is not None:
            out[k] = old[k]
    if out.get("odds_open") is None and old.get("odds_open") is not None:
        out["odds_open"] = old["odds_open"]
    if out.get("outcome") is not None:
        out["unsettleable_reason"] = None
    if out.get("closing_odds") is not None:
        out["clv"] = clv_mod.clv_linear(out.get("odds"), out["closing_odds"])
        out["clv_log"] = clv_mod.clv_log(out.get("odds"), out["closing_odds"])
        out["movement"] = co_mod.movement(out.get("odds_open"), out["closing_odds"])
    return out


def dedupe_cross_date(rows):
    """Reader-side de-duplication by (eventId, type_key): the same match
    can sit under two dates. Keep the row whose `date` equals the
    fixture's kickoff date (kickoff_wat[:10]) when present, else the
    later date. Pure; the store file is never rewritten."""
    best, order = {}, []
    for r in rows:
        k = (r.get("eventId"), r.get("type_key"))
        if k not in best:
            best[k] = r
            order.append(k)
            continue

        def rank(x):
            ko = str(x.get("kickoff_wat") or "")[:10]
            return (1 if ko and x.get("date") == ko else 0, str(x.get("date") or ""))
        if rank(r) > rank(best[k]):
            best[k] = r
    return [best[k] for k in order]


def _write_outcomes_atomic(path, data):
    """Write outcomes bytes to path through an exclusive temp inode.

    Inputs: target path and the exact bytes to store. Outputs: none.
    Failure behaviour: the temp is an exclusive mkstemp inode in the
    target folder, so a planted link at the old fixed temp name or
    at the target is never written through. Existing permission
    bits are preserved with special bits masked, a new file gets
    0o644, and a failed write removes only its own temp, keeps the
    old target, and re-raises. No folder is created.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".learning-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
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


def upsert_rows(new_rows, path):
    """Idempotent upsert by (date, eventId, type_key) -> (inserted, replaced).

    The file is rewritten atomically (temp file + os.replace); line order
    is kept for existing rows and new rows are appended. Returns
    (inserted, replaced, prob_differs)."""
    path = os.path.abspath(path)
    fresh = {_ident(r): r for r in new_rows}
    kept, replaced, prob_differs, seen = [], 0, 0, set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                try:
                    d = json.loads(s)
                except ValueError:
                    continue
                k = _ident(d)
                if k in fresh:
                    replaced += 1
                    seen.add(k)
                    if _prob_differs(d, fresh[k]):
                        prob_differs += 1
                    kept.append(json.dumps(_merge(d, fresh[k]), ensure_ascii=False))
                else:
                    kept.append(s)
    inserted = 0
    for k, r in fresh.items():
        if k not in seen:
            kept.append(json.dumps(r, ensure_ascii=False))
            inserted += 1
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    data = ("\n".join(kept) + ("\n" if kept else "")).encode("utf-8")
    _write_outcomes_atomic(path, data)
    return inserted, replaced, prob_differs


def load_outcomes(path):
    rows = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        continue
    return rows


def panel_rows(rows):
    """Outcome rows in the ledger vocabulary panel.py reads."""
    letter = {1: "W", 0: "L", "push": "P", "half_win": "V", "half_loss": "U"}
    out = []
    for r in rows:
        o = r.get("outcome")
        out.append({"date": r.get("date"),
                    "result": None if isinstance(o, bool) else letter.get(o),
                    "p": r.get("p_raw"), "fair": r.get("fair"),
                    "odds": r.get("odds"), "closing_odds": r.get("closing_odds"),
                    "clv": r.get("clv")})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the all-candidate outcome dataset (learning loop).")
    ap.add_argument("--run-dir", default=DEFAULT_RUN_DIR)
    ap.add_argument("--verdicts", default=None)
    ap.add_argument("--results", default=None)
    ap.add_argument("--events", default=None)
    ap.add_argument("--closing", default=None)
    ap.add_argument("--slips", default=None)
    ap.add_argument("--football-data-dir", default=None)
    ap.add_argument("--out", default=None, help="outcomes.jsonl path (default <run-dir>/outcomes.jsonl)")
    args = ap.parse_args(argv)

    verdicts_path = args.verdicts or os.path.join(args.run_dir, "verdicts.json")
    results_path = args.results or os.path.join(args.run_dir, "results.json")
    out_path = args.out or os.path.join(args.run_dir, "outcomes.jsonl")
    date_iso = os.path.basename(os.path.normpath(args.run_dir))

    verdicts = scoring.load_verdicts(verdicts_path)
    _, results_by_id = scoring.load_results(results_path)
    closing_prices = {}
    if args.closing and os.path.exists(args.closing):
        with open(args.closing) as f:
            closing_prices = (json.load(f).get("prices") or {})
    closing_rows = scoring.load_closing_rows(args.run_dir, date_iso)
    events_by_id = {}
    events_path = args.events or os.path.join(args.run_dir, "events.json")
    if os.path.exists(events_path):
        with open(events_path) as f:
            ev = json.load(f)
        events_by_id = {e.get("eventId"): e for e in (ev if isinstance(ev, list) else [])}
    slips = None
    slips_path = args.slips or os.path.join(args.run_dir, "slips.json")
    if os.path.exists(slips_path):
        with open(slips_path) as f:
            slips = json.load(f)
    fd = None
    fd_dir = args.football_data_dir or os.path.join(args.run_dir, "football_data")
    if os.path.isdir(fd_dir):
        fd_blocks = clv_mod.load_fd_dryrun(fd_dir, date_iso)
        fd_index, fd_meta = clv_mod.load_fd_consensus_index(os.path.join(fd_dir, "parsed.json"))
        fd = (fd_index, fd_meta, fd_blocks, date_iso)

    rows, summary = build_rows(verdicts, results_by_id, date_iso,
                               closing_prices=closing_prices,
                               closing_rows=closing_rows,
                               events_by_id=events_by_id, slips=slips, fd=fd)
    inserted, replaced, prob_differs = upsert_rows(rows, out_path)
    print(f"learning rows: {summary['rows']} candidates ({summary['graded']} graded, "
          f"{summary['skipped_no_result']} skipped no-result) -> {out_path} "
          f"(+{inserted} inserted, {replaced} replaced, {prob_differs} prob-differing)")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# ── D15 gate-metric summary + D21 rolling windows (Phase 1, 3 Dec 2026) ──
# D15 (Q1, Wheatcroft 2019, arXiv:1908.08980): LOG-LOSS is the primary
# gate metric — it decides model-vs-market, calibration-map shipping and
# weight changes. Brier is the co-required secondary for map shipping
# (calibration_gate.dual_score_gate); RPS is a reporting secondary that
# decides nothing, and no RPS target is deleted until
# panel.discrimination_backtest runs at n >= 300 (only 1 scored day
# exists, so it cannot run yet — see panel.py / PATCHES.md).
# D21 (Q12, Maimone & Yasseri 2019, arXiv:1908.08991): the market keeps
# getting sharper, so calibration maps and pool weights fitted on old
# data DECAY. The fitted map is re-fit on a ROLLING window (NE30 §4.3:
# weekly re-fit on the rolling scored population), never on the
# ever-accumulating history. The machinery below — trailing windows,
# per-window summaries, and the predictability trend in panel.py — is
# that discipline. Nothing here fits or ships a map (NE29, gated); it
# only windows the scored rows a fitter will consume.

PRIMARY_GATE_METRIC = "log_loss"
SECONDARY_GATE_METRIC = "brier"
REPORTING_METRIC = "rps"
ROLLING_WINDOW_DAYS_DEFAULT = 30  # the 30-day gate population, trailing
ROLLING_WINDOW_STEP_DAYS_DEFAULT = 7  # weekly re-fit cadence (NE30 §4.3)
ROLLING_WINDOW_MIN_N = 300  # same bar as the gates; below it, measure only


def _clip_prob(p, eps=1e-12):
    return min(max(float(p), eps), 1.0 - eps)


def gate_metric_summary(rows):
    """D15 headline scores over outcome rows, log-loss first.

    ``rows``: learning outcome rows (``p_raw``, ``fair``, ``outcome``).
    Decisive rows only (outcome in (1, 0)); pushes/halves are counted,
    never scored. Returns {"n", "n_excluded_push_or_half",
    "n_no_probability", "primary_metric": "log_loss", "logloss_ours",
    "logloss_market", "logloss_skill", "brier_ours", "brier_market",
    "brier_skill"}. Display/measurement only — nothing here changes a
    weight, a gate or a threshold.
    """
    n_excl = n_noprob = 0
    ours_ll = mkt_ll = ours_b = mkt_b = 0.0
    n = 0
    for r in rows or []:
        o = (r or {}).get("outcome")
        if o in ("push", "half_win", "half_loss"):
            n_excl += 1
            continue
        if o not in (1, 0):
            continue
        p = _num((r or {}).get("p_raw"))
        q = _num((r or {}).get("fair"))
        if p is None or q is None:
            n_noprob += 1
            continue
        if not (0.0 < p < 1.0) or not (0.0 < q < 1.0):
            n_noprob += 1
            continue
        y = float(o)
        ours_ll += -math.log(_clip_prob(p) if y == 1 else 1.0 - _clip_prob(p))
        mkt_ll += -math.log(_clip_prob(q) if y == 1 else 1.0 - _clip_prob(q))
        ours_b += (p - y) ** 2
        mkt_b += (q - y) ** 2
        n += 1
    def _mean(total):
        return round(total / n, 6) if n else None
    ll_o, ll_m = _mean(ours_ll), _mean(mkt_ll)
    b_o, b_m = _mean(ours_b), _mean(mkt_b)
    return {
        "n": n,
        "n_excluded_push_or_half": n_excl,
        "n_no_probability": n_noprob,
        "primary_metric": PRIMARY_GATE_METRIC,
        "primary_metric_name": "log-loss (ignorance score)",
        "secondary_metric": SECONDARY_GATE_METRIC,
        "reporting_metric": REPORTING_METRIC,
        "logloss_ours": ll_o, "logloss_market": ll_m,
        "logloss_skill": (round(1.0 - ll_o / ll_m, 4)
                          if (ll_o is not None and ll_m) else None),
        "brier_ours": b_o, "brier_market": b_m,
        "brier_skill": (round(1.0 - b_o / b_m, 4)
                        if (b_o is not None and b_m) else None),
    }


def rolling_windows(dates, window_days=ROLLING_WINDOW_DAYS_DEFAULT,
                    step_days=ROLLING_WINDOW_STEP_DAYS_DEFAULT):
    """D21 trailing re-fit windows over a list of date strings (ISO).

    Returns [{"window_start", "window_end", "window_days", "label"}]
    with window_end stepping backwards from the latest date by
    ``step_days`` and each window covering the ``window_days`` ending on
    window_end (inclusive). Windows are TRAILING, never cumulative: a
    window ending 2026-12-03 with window_days=30 covers 2026-11-04 ..
    2026-12-03 only — older rows are out, because old-data maps decay
    (Q12). The latest window is labelled "current"; earlier ones
    "trailing-N". Empty input returns [].
    """
    from datetime import date as _date, timedelta as _td
    clean = sorted({str(d) for d in (dates or []) if str(d).strip()})
    if not clean:
        return []
    try:
        latest = _date.fromisoformat(clean[-1][:10])
        earliest = _date.fromisoformat(clean[0][:10])
    except ValueError:
        return []
    windows = []
    end = latest
    i = 0
    while end >= earliest:
        start = end - _td(days=window_days - 1)
        windows.append({
            "window_start": start.isoformat(),
            "window_end": end.isoformat(),
            "window_days": window_days,
            "label": "current" if i == 0 else "trailing-%d" % i,
        })
        end -= _td(days=step_days)
        i += 1
    return windows


def rows_in_window(rows, window_start, window_end):
    """D21: outcome rows whose ``date`` falls in [start, end] (ISO)."""
    return [r for r in (rows or [])
            if window_start <= str((r or {}).get("date") or "")[:10] <= window_end]


def rolling_window_summaries(rows, window_days=ROLLING_WINDOW_DAYS_DEFAULT,
                             step_days=ROLLING_WINDOW_STEP_DAYS_DEFAULT,
                             min_n=ROLLING_WINDOW_MIN_N):
    """D21: per-window D15 measurement over the scored population.

    Windows come from ``rolling_windows`` over the rows' dates; each
    window gets the ``gate_metric_summary`` of its rows plus "status":
    "ok" (n >= min_n — fittable) or "measurement_only" (n < min_n —
    the window is reported, never fitted on). A fitter consuming this
    must use the CURRENT window only for the live map (NE30 §4.3) and
    must never fit on a measurement_only window. Returns
    {"windows": [...], "window_days", "step_days", "min_n",
    "note": ...}.
    """
    dates = [str((r or {}).get("date") or "")[:10] for r in (rows or [])
             if (r or {}).get("date")]
    windows = rolling_windows(dates, window_days=window_days,
                              step_days=step_days)
    out = []
    for w in windows:
        wrows = rows_in_window(rows, w["window_start"], w["window_end"])
        summary = gate_metric_summary(wrows)
        summary.update(w)
        summary["status"] = ("ok" if summary["n"] >= min_n
                             else "measurement_only")
        out.append(summary)
    return {
        "windows": out,
        "window_days": window_days,
        "step_days": step_days,
        "min_n": min_n,
        "note": ("Trailing windows (D21/Q12): old-data maps decay, so the "
                 "fitted map is re-fit on the CURRENT window only, never "
                 "on accumulating history. Windows below min_n are "
                 "measurement only — never fitted on."),
    }
