#!/usr/bin/env python3
"""Score a board against fetched results (ORACLE import item 5a).

Adapted from ORACLE `tools/settle_daily.py` (verbatim copy in
oracle_settle_daily.py): first-hit source order is upstream in
results_fetch.py (this module never fetches and never re-checks scores);
CLV is computed BEFORE the result is consulted (a postponed fixture still
yields CLV); ledger rows UPSERT on (date, eventId, marketType); a
`supported` bucket (graded rows) is kept SEPARATE from `unsettleable`
rows, which never mix into money totals / CLV / hit rate; dry-run is the
default (prints, writes nothing) and --write opts in.

Reads a verdicts file (list, or {"verdicts": [...]}) + results.json
(written by results_fetch.py) and an optional slips file, grades every
selection with grading.grade_goat_pick (ORACLE grading, letters W/V/P/U/L),
and writes scores.json (+ outcome_rows.json + ledger.json with --write).

Per pick: W / V (half-win) / P (push = stake returned, 0 profit, counts as
neither win nor loss in hit rate but IS recorded) / U (half-loss) / L,
profit in units at flat 1 stake, plus the CLV row from clv.py (log form).

Splits (plan SS6 rule 26): hit rate + ROI by odds band, market family,
direction, data-richness tier (thin_data), pivot vs non-pivot, and
per-slip ROI for every slip in the slips file.

Outcome rows (anti-selection-bias rule, item 8's day-30 fit; adapted from
ORACLE learning.build_rows): outcome_rows.json records a row for EVERY
candidate, picked or not -- one row per verdict's selected market, one row
per no-bet fixture (result only, no market), plus candidate rows for the
outcomes derivable from the scoreline alone (1X2 home/draw/away,
Over/Under 2.5, BTTS Yes/No) for every fixture with a result. A candidate
row has picked=false and odds=null. learning.py adds first-write-wins
upsert into outcomes.jsonl.

Not gradeable from the available data (recorded, never guessed): To
Qualify (needs the tie outcome), unparseable combos, and any market whose
counts are absent (corners/cards/shots when match_details never supplied
them). Those picks get outcome "not_gradeable" with the reason; they are
excluded from hit rate and ROI but counted in coverage.

Usage:
  python3 scoring.py --run-dir <run folder> [--verdicts verdicts.json]
      [--results results.json] [--slips slips.json]
      [--closing closing_prices.json] [--football-data-dir ...]
      [--out scores.json] [--write]
  Without --write this is a DRY RUN: it prints the summary and writes
  nothing. With --write it writes scores.json, outcome_rows.json and
  ledger.json (upserted) into the run folder (or next to --out).
"""

import argparse
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import closing_odds as co_mod
import clv as clv_mod
import grading
import panel as panel_mod
import price_collapse_alert as alert_mod
import sharp_closing as sharp_mod

LETTER_TO_WORD = {"W": "win", "V": "half-win", "P": "push", "U": "half-loss", "L": "loss"}
DECIDED = ("W", "L", "V", "U")
SETTLED = ("W", "L", "P", "V", "U")

# Weekly-review fix 10 (6 Dec 2026): first-pass scoring coverage floor.
# A day's score is reportable only once >= 80% of selections have an
# outcome (graded). Below the floor the score is partial and must be
# re-run the next morning — the 5 Dec partial (53.3%, +0.16% ROI) was
# reported before the complete score (-3.0% ROI) existed.
SCORE_COVERAGE_FLOOR = 0.80


def scoring_status(summary, *, run_date=None, floor=SCORE_COVERAGE_FLOOR):
    """Coverage verdict for one scoring run (pure function).

    summary: the score_board summary (needs summary["coverage"]
    ["outcomes_coverage"]). run_date: ISO date of the scored day, for
    the re-run due date (next morning, 06:00 WAT).
    Returns {"complete", "outcomes_coverage", "floor",
    "rerun_required", "rerun_due", "reason"}. A missing coverage
    figure is incomplete (fail-closed): it is treated as 0.
    """
    cov = None
    try:
        cov = (summary or {}).get("coverage", {}).get("outcomes_coverage")
    except AttributeError:
        cov = None
    if not isinstance(cov, (int, float)) or isinstance(cov, bool):
        cov = 0.0
    complete = cov >= floor
    due = None
    if not complete and run_date:
        try:
            from datetime import date as _date, timedelta as _td
            nxt = _date.fromisoformat(str(run_date)) + _td(days=1)
            due = "%s 06:00 WAT" % nxt.isoformat()
        except ValueError:
            due = None
    return {
        "complete": complete,
        "outcomes_coverage": round(cov, 4),
        "floor": floor,
        "rerun_required": not complete,
        "rerun_due": due,
        "reason": ("coverage %.1f%% >= %.0f%% floor — score complete"
                   % (cov * 100, floor * 100)) if complete else
                  ("coverage %.1f%% < %.0f%% floor — PARTIAL score, "
                   "re-run required next morning"
                   % (cov * 100, floor * 100)),
    }


def write_rerun_marker(out_dir, date_iso, status):
    """Write (or clear) the scoring re-run marker for a --write run.

    Marker present + rerun_required -> the next-morning guard fires.
    Marker absent / removed -> the guard reads scores.json instead.
    Returns the marker path when written, else None.
    """
    marker = os.path.join(out_dir, "scoring_rerun_needed.json")
    if not status["rerun_required"]:
        try:
            os.remove(marker)
        except OSError:
            pass
        return None
    with open(marker, "w", encoding="utf-8") as f:
        json.dump({"date": date_iso,
                   "outcomes_coverage": status["outcomes_coverage"],
                   "floor": status["floor"],
                   "rerun_due": status["rerun_due"],
                   "reason": status["reason"]}, f, indent=1)
    return marker



# ---------------------------------------------------------------- helpers
def load_verdicts(path):
    with open(path) as f:
        doc = json.load(f)
    if isinstance(doc, dict):
        return doc.get("verdicts") or doc.get("selections") or []
    return doc


def load_results(path):
    with open(path) as f:
        doc = json.load(f)
    by_id = {}
    for fx in doc.get("fixtures", []):
        by_id[fx["eventId"]] = fx
    return doc, by_id


def odds_band(odds):
    if odds is None:
        return "unknown"
    if odds < 1.30:
        return "<1.30"
    if odds < 1.50:
        return "1.30-1.50"
    if odds < 2.00:
        return "1.50-2.00"
    return "2.00+"


def direction_of(pick):
    """Direction split for rule 26: Over / Under / home / away / draw / other."""
    outcome = str(pick.get("outcome") or "")
    market = str(pick.get("market") or "")
    if outcome.startswith("Over"):
        return "Over"
    if outcome.startswith("Under"):
        return "Under"
    if "or Draw" in outcome or "or Away" in outcome or "or Home" in outcome:
        return "double_chance"
    if outcome in ("Home", "Draw", "Away"):
        return outcome.lower()
    if outcome in ("Yes", "No"):
        return market.lower().replace(" ", "_")
    return "other"


def grade_pick(pick, result):
    """Grade one selection. Thin wrapper over grading.grade_goat_pick."""
    return grading.grade_goat_pick(pick, result)


def _split_stats(rows):
    """Hit rate + ROI for a list of graded rows.

    Decided = W/L/V/U (half outcomes count as decided: V is a win, U a
    loss). Pushes are excluded from the hit-rate denominator but included
    in stake. Returns dict.
    """
    decided = [r for r in rows if r["grade"]["outcome"] in DECIDED]
    graded = [r for r in rows if r["grade"]["outcome"] in SETTLED]
    wins = sum(1 for r in decided if r["grade"]["outcome"] in ("W", "V"))
    n_stake = len(graded)
    profit = sum(r["grade"]["profit_units"] for r in graded
                 if r["grade"]["profit_units"] is not None)
    return {
        "n": len(rows),
        "n_graded": n_stake,
        "n_win": wins,
        "n_loss": sum(1 for r in decided if r["grade"]["outcome"] in ("L", "U")),
        "n_push": sum(1 for r in graded if r["grade"]["outcome"] == "P"),
        "n_half": sum(1 for r in graded if r["grade"]["outcome"] in ("V", "U")),
        "hit_rate": round(wins / len(decided), 4) if decided else None,
        "profit_units": round(profit, 2),
        "roi": round(profit / n_stake, 4) if n_stake else None,
    }


def _split(rows, key_fn):
    out = {}
    groups = {}
    for r in rows:
        groups.setdefault(key_fn(r), []).append(r)
    for key in sorted(str(k) for k in groups):
        out[key] = _split_stats(groups[key])
    return out


# ---------------------------------------------------------------------------
# Nightly Scorecard splits (5 Dec 2026). Three new splits over the graded
# pick rows, each reusing _split_stats so hit rate / profit / ROI match the
# existing splits exactly. They are computed in build_scorecard_splits()
# and added as top-level keys in scores.json by main().
# ---------------------------------------------------------------------------
AGE_GROUPS = ("Senior", "Youth/Reserve", "Women")
_MIN_LEGS_TO_RANK = 3

# Age-group classification. There is no age tag on scores.json picks, and
# the verdicts file's `level` tag cannot produce the three rows: on 4 Dec
# it tagged U19 leagues and "Primera LPF, Reserves" as Senior and missed
# "Int. Friendly Games W" (Senior, though the trailing W is the women's
# marker). So the rule below derives the group from the league name
# first, then the team names -- the same competition-first approach as
# story_selector.classify_fixture, whose marker sets are reused here.
# Women markers are checked in the league and team names; the standalone
# "W" token and "WSL" are league-only (a lone "W" in a team name is not
# a reliable signal).
# Precedence is Women first, then Youth/Reserve, then Senior: a women's
# youth competition (e.g. "U19 European Championship, Women") counts as
# Women, matching both the verdicts `level` tag and story_selector.
_WOMEN_LEAGUE_MARKERS = ("women", "women's", "female", "ladies")
_YOUTH_MARKERS = ("u17", "u18", "u19", "u20", "u21", "u23", "reserve",
                  "reserves", "youth", "academy", "junior", "development",
                  "premier league 2", "efl trophy")
# Reserve "II" / "III" sides, matched as whole words only ("II" as a
# substring would false-positive on ordinary words).
_RESERVE_SIDE_RE = re.compile(r"\b(ii|iii)\b")


def classify_age_group(pick):
    """Senior / Youth/Reserve / Women for one graded pick row.

    Uses league, home and away names (the fields scores.json picks
    carry). Women first (league markers, a standalone "W" token in the
    league name such as "Int. Friendly Games W", or the verdicts
    `level` tag when the row carries one); then youth/reserve markers
    in the league or team names; Senior otherwise. Never guesses
    beyond the markers: a league with no marker (e.g. "Premier League
    Cup", a youth competition whose name carries no marker) stays
    Senior and that limit is recorded in the slice report.
    """
    league = str(pick.get("league") or "")
    low_league = league.lower()
    text = " ".join([low_league, str(pick.get("home") or "").lower(),
                     str(pick.get("away") or "").lower()])
    if (pick.get("level") in ("Women's", "Women")
            or any(m in text for m in _WOMEN_LEAGUE_MARKERS)
            or "wsl" in low_league
            or re.search(r"\bw\b", low_league)):
        return "Women"
    if any(m in text for m in _YOUTH_MARKERS) or _RESERVE_SIDE_RE.search(text):
        return "Youth/Reserve"
    return "Senior"


def _sort_split_rows(rows):
    """Ranked rows first, each group by hit_rate desc, then n desc.

    A None hit_rate (no decided legs) sorts below any real rate.
    """
    def key(r):
        hr = r["hit_rate"] if r["hit_rate"] is not None else -1.0
        return (-hr, -r["n"])
    ranked = sorted([r for r in rows if r["ranked"]], key=key)
    unranked = sorted([r for r in rows if not r["ranked"]], key=key)
    return ranked + unranked


def _row_with_stats(label_key, label, stats, ranked):
    return {
        label_key: label,
        "n": stats["n"],
        "n_graded": stats["n_graded"],
        "n_win": stats["n_win"],
        "n_loss": stats["n_loss"],
        "n_push": stats["n_push"],
        "hit_rate": stats["hit_rate"],
        "profit_units": stats["profit_units"],
        "roi": stats["roi"],
        "ranked": ranked,
    }


def by_league_split(rows):
    """One row per league. Ranked only when n_graded >= 3; smaller
    leagues get ranked=false (the board groups them as too few legs
    to judge). Ranked rows sort by hit_rate desc, then n desc."""
    groups = {}
    for r in rows:
        groups.setdefault(r.get("league") or "unknown", []).append(r)
    out = []
    for league, g in groups.items():
        stats = _split_stats(g)
        out.append(_row_with_stats("league", league, stats,
                                   ranked=stats["n_graded"] >= _MIN_LEGS_TO_RANK))
    return _sort_split_rows(out)


def by_age_group_split(rows):
    """Exactly three rows -- Senior, Youth/Reserve, Women -- in that
    order, even when a group has no legs (n 0, hit_rate None)."""
    groups = {g: [] for g in AGE_GROUPS}
    for r in rows:
        groups[classify_age_group(r)].append(r)
    out = []
    for group in AGE_GROUPS:
        stats = _split_stats(groups[group])
        out.append(_row_with_stats("group", group, stats,
                                   ranked=stats["n_graded"] >= _MIN_LEGS_TO_RANK))
    return out


def _confidence_scale_is_fraction(rows):
    """True when every stated confidence is on a 0-1 scale.

    Picks carry confidence on a 0-100 scale (4 Dec: 41.2-82). The
    scale is detected once for the whole set, never per pick: a lone
    0.9 on a 0-100 day is a 0.9% confidence, not 90%.
    """
    confs = [r.get("confidence") for r in rows if r.get("confidence") is not None]
    return bool(confs) and max(float(c) for c in confs) <= 1.0


def confidence_band(confidence, fraction_scale=False):
    """10-point band label for one confidence value, or "unknown".

    0-100 scale: 40.0 -> "40-50%", 80.0 -> "80-90%", 100 -> "90-100%".
    With fraction_scale, a 0-1 value is scaled to 0-100 first.
    """
    if confidence is None:
        return "unknown"
    try:
        c = float(confidence)
    except (TypeError, ValueError):
        return "unknown"
    if fraction_scale:
        c *= 100.0
    if c < 0:
        return "unknown"
    lo = min(int(c // 10) * 10, 90)
    return "%d-%d%%" % (lo, lo + 10)


def _band_midpoint(band):
    """Claimed confidence for a band label, as a 0-1 fraction (the
    same scale as hit_rate, so gap = hit_rate - claimed)."""
    if band == "unknown":
        return None
    lo = int(band.split("-")[0])
    return round((lo + 5) / 100.0, 4)


def by_confidence_band_split(rows):
    """One row per 10-point confidence band that has picks (bands are
    the interim calibration map's bands; the discounts are not used
    here). Rows carry claimed (band midpoint), hit_rate and gap."""
    fraction_scale = _confidence_scale_is_fraction(rows)
    groups = {}
    for r in rows:
        groups.setdefault(confidence_band(r.get("confidence"), fraction_scale),
                          []).append(r)
    out = []
    for band, g in groups.items():
        stats = _split_stats(g)
        claimed = _band_midpoint(band)
        hit_rate = stats["hit_rate"]
        row = _row_with_stats("band", band, stats, ranked=True)
        row["claimed"] = claimed
        row["gap"] = (round(hit_rate - claimed, 4)
                      if hit_rate is not None and claimed is not None else None)
        out.append(row)
    out.sort(key=lambda r: (r["band"] == "unknown",
                            int(r["band"].split("-")[0]) if r["band"] != "unknown" else 0))
    return out


def build_scorecard_splits(rows):
    """The three Nightly Scorecard splits for a list of graded pick
    rows. Returns {"by_league": [...], "by_age_group": [...],
    "by_confidence_band": [...]}."""
    return {
        "by_league": by_league_split(rows),
        "by_age_group": by_age_group_split(rows),
        "by_confidence_band": by_confidence_band_split(rows),
    }


def load_closing_rows(run_dir, date):
    """Closing-capture jsonl rows (<run-dir>/closing_odds/<date>.jsonl)."""
    path = os.path.join(run_dir, "closing_odds", f"{date}.jsonl")
    rows = []
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        continue
    return rows


def load_snapshot_books(run_dir):
    """Fixture-level snapshot books (<run-dir>/closing_snapshots/*.json).

    Written by t30m_snapshot_driver.py --fixtures (one file per tick,
    {"snapshots": [{eventId, retrieved_at, kickoff_utc, book, ...}]}).
    A corrupt file or entry degrades to "no book" (never a crash, never
    a guessed price): a missing book only loses a fallback source.
    Returns a list of snapshot dicts.
    """
    snap_dir = os.path.join(run_dir, "closing_snapshots")
    books = []
    if not os.path.isdir(snap_dir):
        return books
    for fn in sorted(os.listdir(snap_dir)):
        if not (fn.startswith("snapshot_") and fn.endswith(".json")):
            continue
        try:
            with open(os.path.join(snap_dir, fn)) as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        for snap in doc.get("snapshots") or []:
            if isinstance(snap, dict) and isinstance(snap.get("book"), list):
                books.append(snap)
    return books


def _event_book_rows(closing_prices, closing_rows, event_id, kickoff):
    """Latest pre-kickoff price per (market, specifier, outcome) for one
    event, pooled across closing_prices.json entries and jsonl rows.

    The 2-5 Dec artifacts were stamped by the PRE-slice-C corroboration
    code, so a pick whose stored entry says unusable may in fact be
    corroborated under the current rules -- but only a book can prove
    it, and the pick-only captures stored no book. This pools whatever
    book rows exist (full-book ticks carry them); where no book exists
    the caller falls through to the next source instead of guessing.
    Returns a list of {market, market_id, spec, outcome, odds, seen_at}
    (undated and at/after-kickoff rows dropped, never assumed).
    """
    by_key = {}

    def _add(market, market_id, spec, outcome, odds, seen_at):
        seen = clv_mod.parse_utc(seen_at)
        if seen is None or kickoff is None or seen >= kickoff:
            return
        if odds is None:
            return
        try:
            odds = float(odds)
        except (TypeError, ValueError):
            return
        if odds <= 1.0:
            return
        key = (str(market or ("id:" + str(market_id))) if (market or market_id is not None) else "",
               str(spec or ""), str(outcome or "").strip())
        prev = by_key.get(key)
        if prev is None or seen > prev["_seen_dt"]:
            by_key[key] = {"market": market, "market_id": market_id,
                           "spec": str(spec or ""),
                           "outcome": str(outcome or "").strip(),
                           "odds": odds, "seen_at": seen_at, "_seen_dt": seen}

    for entry in (closing_prices or {}).get(event_id) or []:
        if isinstance(entry, dict):
            _add(entry.get("market"), entry.get("market_id"),
                 entry.get("specifier"), entry.get("outcome"),
                 entry.get("odds"),
                 entry.get("retrieved_at") or entry.get("seen_at"))
    for row in closing_rows or []:
        if isinstance(row, dict) and row.get("eventId") == event_id:
            _add(row.get("market"), row.get("market_id"),
                 row.get("specifier"), row.get("outcome"),
                 row.get("odds_closing"), row.get("seen_at"))
    return [{k: v for k, v in r.items() if k != "_seen_dt"}
            for r in by_key.values()]


def _rederive_usable(pick, book_rows):
    """Re-run the CURRENT corroboration rules over a reconstructed book.

    Returns a closing-entry dict with usable=True, or None when the
    book cannot corroborate the pick (or there is no book). The odds
    come from the book itself, never from the pick; AH picks are
    corroborated on their line pair (Decision 1, 6 Dec 2026 -- see
    closing_odds.py), so an AH pick IS rescued here when its line
    pair is complete at the same tick. Fix-round M9: only rows stamped at the same tick
    (seen_at) as the pick's own row are used — pair legs must have
    coexisted at those prices. The entry carries retrieved_at from the matched
    book row (the latest pre-kickoff price of that outcome).
    """
    if not book_rows:
        return None
    def _own(row):
        if pick.get("market") and row.get("market") == pick.get("market"):
            return 0
        if (pick.get("market_id") is not None
                and str(row.get("market_id") or "") == str(pick.get("market_id"))):
            return 0
        return 1

    # Fix-round M9: pair legs must share a tick. _event_book_rows pools
    # latest-per-key prices across ticks, so a partner leg could come
    # from a different tick than the pick's own price and the two prices
    # may never have coexisted. Corroborate only over rows stamped at
    # the same tick (seen_at) as the pick's own row (own market first);
    # without an own row at a known tick there is nothing to
    # corroborate against.
    own_tick = None
    for row in sorted(book_rows, key=_own):
        if (str(row.get("spec") or "") == str(pick.get("specifier") or "")
                and str(row.get("outcome") or "").strip()
                == str(pick.get("outcome") or "").strip()):
            own_tick = clv_mod.parse_utc(row.get("seen_at"))
            if own_tick is not None:
                break
    if own_tick is None:
        return None
    book_rows = [row for row in book_rows
                 if clv_mod.parse_utc(row.get("seen_at")) == own_tick]

    prices = {}
    for row in sorted(book_rows, key=_own):
        key = (str(row.get("market") or ("id:" + str(row.get("market_id")))),
               str(row.get("spec") or ""))
        prices.setdefault(key, {})[row["outcome"]] = row["odds"]
    odds, usable, why = co_mod.closing_quote_for(pick, prices)
    if odds is None or not usable:
        return None
    seen_at = None
    for row in book_rows:
        if (str(row.get("spec") or "") == str(pick.get("specifier") or "")
                and str(row.get("outcome") or "").strip() == str(pick.get("outcome") or "").strip()
                and float(row["odds"]) == float(odds)):
            if seen_at is None or (row.get("seen_at") or "") > seen_at:
                seen_at = row.get("seen_at")
    return {"odds": odds, "reference": "bookie_close",
            "source": "bookie:close", "retrieved_at": seen_at,
            "usable": True, "usable_why": "re-derived at scoring time: " + why}


def _snapshot_entry_for_pick(pick, snapshot_books):
    """Closing entry for one pick from fixture-level snapshot books.

    The snapshot book is the full normalized book (t30m driver), so the
    pick is resolved against its OWN market only, with the audited
    corroboration. A snapshot stamped at/after the pick's kickoff is
    never used. Returns an entry dict (usable or not) or None.
    """
    kickoff = clv_mod.parse_utc(pick.get("kickoff_wat") or pick.get("kickoff_utc"))
    if kickoff is None:
        return None
    best = None
    best_seen = None
    for snap in snapshot_books or []:
        if snap.get("eventId") != pick.get("eventId"):
            continue
        seen = clv_mod.parse_utc(snap.get("retrieved_at"))
        snap_ko = clv_mod.parse_utc(snap.get("kickoff_utc"))
        if seen is None or snap_ko is None or seen >= min(kickoff, snap_ko):
            continue
        book = snap.get("book") or []
        prices = {}
        for m in book:
            if not isinstance(m, dict):
                continue
            outs = m.get("outcomes") or {}
            if not isinstance(outs, dict) or not outs:
                continue
            nm = m.get("name") or m.get("desc")
            if not nm:
                continue
            prices[(str(nm), str(m.get("specifier") or ""))] = dict(outs)
        odds, usable, why = co_mod.closing_quote_for(pick, prices)
        if odds is None:
            continue
        if best_seen is None or seen > best_seen:
            best_seen = seen
            best = {"odds": odds, "reference": "bookie_close",
                    "source": "bookie:close",
                    "retrieved_at": snap.get("retrieved_at"),
                    "usable": usable, "usable_why": why}
    return best


def closing_entry_for_pick(pick, closing_prices, closing_rows, snapshot_books=None):
    """Closing entry for one pick.

    Precedence (weekly-review fix item 8): the FIRST USABLE Bookie
    close wins -- closing_prices.json, then the jsonl, then the
    fixture-level snapshot books. A stored entry that says unusable
    (stamped by pre-slice-C code) is re-derived against the
    reconstructed book before it is believed; when no usable close
    exists anywhere, the first unusable entry is returned (the caller
    then tries the football-data consensus, and only falls back to the
    unusable price for the audit trail when the consensus also fails).
    The old behaviour -- an unusable closing_prices.json entry blocking
    both the jsonl and the consensus -- is the bug this fixes: on
    5 Dec it stranded 150 picks that HAD a price.
    Returns (entry, kind) where kind is 'bookie_close' or None.
    """
    entry = clv_mod.match_closing_price(closing_prices, pick)
    unusable = None
    if entry is not None:
        entry = dict(entry)
        entry.setdefault("reference", "bookie_close")
        entry.setdefault("usable", True)
        if entry.get("usable"):
            return entry, "bookie_close"
        unusable = entry
    kickoff = clv_mod.parse_utc(pick.get("kickoff_wat") or pick.get("kickoff_utc"))
    book_rows = _event_book_rows(closing_prices, closing_rows,
                                 pick.get("eventId"), kickoff)
    if unusable is not None:
        red = _rederive_usable(pick, book_rows)
        if red is not None:
            return red, "bookie_close"
    row = co_mod.latest_closing(closing_rows, pick.get("eventId"),
                                market_id=pick.get("market_id"),
                                specifier=pick.get("specifier"),
                                outcome=pick.get("outcome"))
    if row is not None:
        jl_entry = {"odds": row["odds_closing"], "reference": "bookie_close",
                    "source": "bookie:close",
                    "retrieved_at": row.get("seen_at"),
                    "usable": bool(row.get("usable", True)),
                    "usable_why": row.get("usable_why")}
        if jl_entry["usable"]:
            return jl_entry, "bookie_close"
        if unusable is None:
            unusable = jl_entry
        red = _rederive_usable(pick, book_rows)
        if red is not None:
            return red, "bookie_close"
    if snapshot_books:
        snap = _snapshot_entry_for_pick(pick, snapshot_books)
        if snap is not None:
            if snap.get("usable"):
                return snap, "bookie_close"
            if unusable is None:
                unusable = snap
    if unusable is not None:
        return unusable, "bookie_close"
    return None, None


def score_board(verdicts, results_by_id, closing_prices, closing_rows=None, fd=None,
                sharp_config=None, sharp_fetch=None, sharp_history=None,
                snapshot_books=None, collect_alerts=None):
    """Score every SELECTION verdict. Returns (pick_rows, summary).

    CLV is computed BEFORE the result is consulted (ORACLE settle_leg):
    a postponed fixture still yields CLV.
    fd: optional tuple (fd_index, fd_meta, fd_blocks, date_iso) from
    clv.load_fd_* -- tried only when no USABLE Bookie closing price
    matches (weekly-review fix item 8: an unusable Bookie price no
    longer blocks the consensus -- it only survives as the audit trail
    when the consensus also fails). snapshot_books: fixture-level
    snapshot books from load_snapshot_books() (the t30m fixture path);
    tried after closing_prices.json and the jsonl, before fd.
    sharp_config: load_sharp_config() output ({} = tier inert). When
    active, each 1X2 pick also gets a separate `sharp_clv` row (Pinnacle
    -- never replacing the Bookie-own CLV). sharp_history: an optional
    dict {eventId: sharp_close} from the OddsPapi HISTORY pull after
    settlement (priority 2, primary sharp path); live sampling via
    sharp_config is priority 3. sharp_fetch is the injectable HTTP
    callable; None means no live sharp fetch is attempted (keys are not
    in this env).
    """
    closing_rows = closing_rows or []
    rows = []
    for v in verdicts:
        if v.get("verdict") != "SELECTION":
            continue
        # CLV first, independent of the result.
        closing, _kind = closing_entry_for_pick(v, closing_prices, closing_rows,
                                                snapshot_books=snapshot_books)
        if closing is not None and closing.get("usable", True):
            clv_row = clv_mod.clv_for_pick(v, closing)
        elif fd is not None:
            fd_index, fd_meta, fd_blocks, date_iso = fd
            fd_entry, fd_reason = clv_mod.closing_price_from_football_data(
                v, fd_index, fd_meta, fd_blocks.get(v.get("eventId")), date_iso)
            if fd_entry is not None:
                clv_row = clv_mod.clv_for_pick(v, fd_entry)
            elif closing is not None:
                # No usable close anywhere and no consensus: keep the
                # unusable Bookie price as the audit trail (it is
                # counted in n_available_but_unusable, never in the mean).
                clv_row = clv_mod.clv_for_pick(v, closing)
            else:
                clv_row = {"clv": clv_mod.NOT_AVAILABLE, "reason": fd_reason}
        elif closing is not None:
            clv_row = clv_mod.clv_for_pick(v, closing)
        else:
            clv_row = clv_mod.clv_for_pick(v, None)
        # Sharp CLV (separate field, Pinnacle only, 1X2 only). Inert
        # without a configured + confirmed provider. History close
        # (priority 2) wins over live sampling (priority 3).
        sharp_row = {"sharp_clv": clv_mod.NOT_AVAILABLE,
                     "reason": "sharp tier inactive (no provider configured/confirmed)"}
        sharp_close = (sharp_history or {}).get(v.get("eventId"))
        if sharp_close is None and sharp_config:
            sharp_close = sharp_mod.fetch_sharp_close(sharp_config, v, fetch=sharp_fetch)
        if sharp_close is not None:
            sharp_row = clv_mod.sharp_clv_for_pick(v, sharp_close)
        # Price-collapse alert (weekly-review fix item 9): flag the pick
        # when its close moved >15% against it. The alert is a flag for
        # review, never a grade/CLV/slip change; the caller collects it
        # (collect_alerts=) and main() writes the JSONL on --write.
        if collect_alerts is not None and closing is not None:
            alert = alert_mod.collapse_alert(v, closing)
            if alert is not None:
                # Fix-round M7: flag a suspected suspended-market
                # placeholder close (close >= 3x the median of earlier
                # ticks for the same pick). A flag, never a drop.
                alert_mod.flag_suspect_placeholder(
                    alert, v, closing, closing_rows)
                collect_alerts.append(alert)
        # Then the grade (result-dependent).
        result = results_by_id.get(v.get("eventId"))
        grade = grade_pick(v, result)
        row = {
            "eventId": v.get("eventId"),
            "home": v.get("home"), "away": v.get("away"),
            "league": v.get("league"),
            "kickoff_wat": v.get("kickoff_wat"),
            "market": v.get("market"), "market_family": v.get("market_family"),
            "specifier": v.get("specifier"), "outcome": v.get("outcome"),
            "odds": v.get("odds"),
            "confidence": v.get("confidence"), "raw_prob": v.get("raw_prob"),
            "raw_edge": v.get("raw_edge"), "combined_score": v.get("combined_score"),
            "pivoted": bool(v.get("pivoted")),
            "thin_data": bool(v.get("thin_data")),
            "result": (f"{result['home_score']}-{result['away_score']}"
                       if result else None),
            "ht_result": (f"{result['ht_home']}-{result['ht_away']}"
                          if result and result.get("ht_home") is not None else None),
            "grade": grade,
            "clv": clv_row,
            "sharp_clv": sharp_row,
        }
        rows.append(row)
    supported = [r for r in rows if r["grade"]["outcome"] in SETTLED]
    unsettleable = [r for r in rows if r["grade"]["outcome"] not in SETTLED]
    overall = _split_stats(rows)
    summary = {
        "overall": overall,
        "supported": _split_stats(supported),
        "unsettleable": {"n": len(unsettleable),
                         "n_no_result": sum(1 for r in unsettleable if r["grade"]["outcome"] == "no_result"),
                         "n_not_gradeable": sum(1 for r in unsettleable if r["grade"]["outcome"] == "not_gradeable")},
        "by_odds_band": _split(rows, lambda r: odds_band(r["odds"])),
        "by_market_family": _split(rows, lambda r: r["market_family"] or "unknown"),
        "by_direction": _split(rows, lambda r: direction_of(r)),
        "by_data_tier": _split(rows, lambda r: "thin_data" if r["thin_data"] else "data_rich"),
        "by_pivot": _split(rows, lambda r: "pivoted" if r["pivoted"] else "non_pivot"),
        "clv": clv_mod.mean_clv([r["clv"] for r in rows]),
        "sharp_clv": clv_mod.mean_sharp_clv([r["sharp_clv"] for r in rows]),
        "calibration": panel_mod.calibration_block_for_picks(rows),
        "coverage": {
            "n_selections": len(rows),
            "n_graded": overall["n_graded"],
            "n_no_result": sum(1 for r in rows if r["grade"]["outcome"] == "no_result"),
            "n_not_gradeable": sum(1 for r in rows if r["grade"]["outcome"] == "not_gradeable"),
            "outcomes_coverage": round(overall["n_graded"] / len(rows), 4) if rows else 0.0,
        },
    }
    return rows, summary


def _slips_iter(slips_doc):
    """Yield (name, slip) from any slips.json shape.

    Real file shape (1 Dec): {"date", ..., "slips": [{"name", "legs",
    ...}, ...]} with legs as bare eventId strings. Also accepts the
    older/test shapes: a bare {name: slip} dict, or a bare list of slips.
    """
    doc = slips_doc
    if isinstance(doc, dict) and isinstance(doc.get("slips"), (list, dict)):
        doc = doc["slips"]
    if isinstance(doc, dict):
        yield from doc.items()
    elif isinstance(doc, list):
        for slip in doc:
            if isinstance(slip, dict):
                yield slip.get("name") or "unnamed", slip


def score_slips(slips_doc, results_by_id, verdicts_by_id=None):
    """Per-slip ROI. Legs are graded the same way as board picks.

    Slip verdict = product of per-leg stake fractions; voids (P) drop out
    of the product (ORACLE settle_daily slips). The profit/roi reported
    here are singles-equivalent (sum of leg profits at flat 1 unit); the
    acca payout is NOT recomputed from leg odds -- see booking file.

    Legs may be full leg dicts (eventId/market/outcome/odds) or bare
    eventId strings -- the real slips.json carries strings, resolved
    against verdicts_by_id (one selection per fixture). A string leg
    with no matching SELECTION verdict is recorded unresolvable and
    skipped, never guessed.

    A slip with an undecided leg is "pending", never "W": an acca cannot
    have won while a leg is still no_result / not_gradeable. A slip with
    no settled leg at all is likewise "pending", never "L" (an unplayed
    slip is not a loss). A settled losing leg still kills the slip ("L")
    even when other legs are pending. "pending" is not a letter grade;
    it is the honest state of an unsettled slip.
    """
    out = {}
    verdicts_by_id = verdicts_by_id or {}
    for name, slip in _slips_iter(slips_doc):
        if not isinstance(slip, dict) or "legs" not in slip:
            continue
        legs = []
        unresolvable = []
        for leg in slip["legs"]:
            if isinstance(leg, str):
                v = verdicts_by_id.get(leg)
                if v is None or v.get("verdict") != "SELECTION":
                    unresolvable.append(leg)
                    continue
                leg = v
            result = results_by_id.get(leg.get("eventId"))
            grade = grade_pick(leg, result)
            legs.append({"eventId": leg.get("eventId"), "market": leg.get("market"),
                         "market_family": leg.get("market_family"),
                         "outcome": leg.get("outcome"), "odds": leg.get("odds"),
                         "grade": grade})
        stats = _split_stats(legs)
        letters = [leg["grade"]["outcome"] for leg in legs if leg["grade"]["outcome"] in SETTLED]
        n_unsettled = len(legs) - len(letters)
        stats["n_unsettled"] = n_unsettled
        if not legs:
            verdict = "pending"
        elif any(x in ("L", "U") for x in letters):
            verdict = "L"
        elif n_unsettled:
            verdict = "pending"
        elif all(x == "P" for x in letters):
            verdict = "P"
        elif any(x == "V" for x in letters):
            verdict = "V"
        else:
            verdict = "W"
        stats["slip_verdict"] = verdict
        stats["note"] = ("profit/roi here are singles-equivalent (sum of leg "
                         "profits at flat 1 unit); the acca payout is NOT "
                         "recomputed from leg odds -- see booking file.")
        stats["unresolvable_legs"] = unresolvable
        out[name] = {"n_legs": len(legs), "legs": legs, "stats": stats}
    return out


def build_outcome_rows(verdicts, results_by_id):
    """Anti-selection-bias outcome rows for the day-30 fit.

    One row per verdict's selected market (picked=true, odds recorded),
    one row per no-bet fixture (result only), plus candidate rows for
    the scoreline-derivable outcomes (1X2, Over/Under 2.5, BTTS) for
    every fixture with a result (picked=false, odds=null).
    """
    rows = []
    candidates_done = set()
    for v in verdicts:
        event_id = v.get("eventId")
        result = results_by_id.get(event_id)
        if result is None:
            rows.append({"eventId": event_id, "home": v.get("home"), "away": v.get("away"),
                         "candidate": "selected_market" if v.get("verdict") == "SELECTION" else "no_bet",
                         "picked": v.get("verdict") == "SELECTION",
                         "market_family": v.get("market_family"), "market": v.get("market"),
                         "outcome": v.get("outcome"), "odds": v.get("odds"),
                         "result": None, "grade": "no_result"})
            continue
        hg, ag = result["home_score"], result["away_score"]
        score = f"{hg}-{ag}"
        if v.get("verdict") == "SELECTION":
            grade = grade_pick(v, result)
            rows.append({"eventId": event_id, "home": v.get("home"), "away": v.get("away"),
                         "candidate": "selected_market", "picked": True,
                         "market_family": v.get("market_family"), "market": v.get("market"),
                         "outcome": v.get("outcome"), "odds": v.get("odds"),
                         "result": score, "grade": grade["outcome"],
                         "profit_units": grade["profit_units"]})
        else:
            rows.append({"eventId": event_id, "home": v.get("home"), "away": v.get("away"),
                         "candidate": "no_bet", "picked": False,
                         "market_family": None, "market": None,
                         "outcome": None, "odds": None,
                         "result": score, "grade": "no_bet"})
        # Unpicked candidates derivable from the scoreline alone.
        # Once per fixture, not once per verdict.
        if event_id in candidates_done:
            continue
        candidates_done.add(event_id)
        actual_1x2 = "home" if hg > ag else ("away" if ag > hg else "draw")
        for cand, won in (("1x2_home", actual_1x2 == "home"),
                          ("1x2_draw", actual_1x2 == "draw"),
                          ("1x2_away", actual_1x2 == "away"),
                          ("over_2.5", hg + ag > 2.5),
                          ("under_2.5", hg + ag < 2.5),
                          ("btts_yes", hg > 0 and ag > 0),
                          ("btts_no", not (hg > 0 and ag > 0))):
            rows.append({"eventId": event_id, "home": v.get("home"), "away": v.get("away"),
                         "candidate": cand, "picked": False,
                         "market_family": "candidate", "market": cand,
                         "outcome": cand, "odds": None,
                         "result": score, "grade": "W" if won else "L",
                         "profit_units": None})
    return rows


def to_ledger_rows(date, picks, slips_out):
    """Ledger rows (ORACLE C1 contract, adapted to G.O.A.T. fields).

    Upsert key: (date, eventId, marketType). marketType is the canonical
    family + outcome (e.g. totals_over25, dc_1x).
    """
    rows = []
    for p in picks:
        g = p["grade"]
        rows.append({
            "date": date,
            "eventId": p["eventId"],
            "fixture": f"{p.get('home')} v {p.get('away')}",
            "league": p.get("league"),
            "kickoffUtc": p.get("kickoff_wat"),
            "market": p.get("market"),
            "marketType": f"{p.get('market_family')}_{str(p.get('outcome') or '').lower().replace(' ', '_')}",
            "family": p.get("market_family"),
            "odds": p.get("odds"),
            "closing_odds": p["clv"].get("closing_odds") if p["clv"].get("clv") == "available" else None,
            "clv_log": p["clv"].get("clv_log"),
            "clv": p["clv"].get("clv_linear"),
            "clv_reference": p["clv"].get("reference"),
            "result": g["outcome"],
            "pnl": g["profit_units"],
            "p_ship": p.get("raw_prob") / 100.0 if p.get("raw_prob") is not None else None,
            "q": (100.0 / p["odds"] / 100.0) if p.get("odds") else None,
            "pivoted": p.get("pivoted"),
            "thin_data": p.get("thin_data"),
            "combined_score": p.get("combined_score"),
            "source": "gismo-lastx+betexplorer",
            "unsettleable_reason": g.get("reason"),
        })
    return rows


def upsert_ledger(path, new_rows):
    """Upsert ledger rows on (date, eventId, marketType). Returns full list."""
    existing = []
    if os.path.exists(path):
        try:
            with open(path) as f:
                existing = json.load(f)
        except (OSError, ValueError):
            existing = []
    if not isinstance(existing, list):
        raise ValueError(f"ledger {path} is not a list -- refusing to write (ORACLE rule)")
    index = {(r.get("date"), r.get("eventId"), r.get("marketType")): i
             for i, r in enumerate(existing)}
    for row in new_rows:
        key = (row["date"], row["eventId"], row["marketType"])
        if key in index:
            existing[index[key]] = row
        else:
            index[key] = len(existing)
            existing.append(row)
    with open(path, "w") as f:
        json.dump(existing, f, indent=1)
    return existing


# ---------------------------------------------------------------------------
# NE9 (GOAT Neural Engine): verifier comparison step for the 06:30 review.
# ---------------------------------------------------------------------------
def add_verifier_comparison(run_dir, date_iso, verdicts, results_by_id,
                            run_log_path=None):
    """Build the verifier-comparison section for a scores dict.

    Called from main() after the scores dict is built. Compares hit
    rates at level stakes — engine selections vs verifier-swapped legs
    vs verifier-kept legs — via verifier_comparison.compare().

    run_log_path: neural_run_log_<date>.json (default
        <run_dir>/neural_run_log_<date>.json). When the log is absent
        (a day the verifier did not run) the section is
        {"status": "not_available", ...} and the review continues.
        Any comparison failure is recorded as {"status": "error", ...}
        — this function never raises, so a broken comparison cannot
        break the 06:30 review. The comparison itself is advisory
        only and never auto-applies anything.

    Returns the section dict (the full verifier_comparison report with
    a "status": "ok" key added, or a not_available/error section).
    """
    default_path = os.path.join(
        run_dir, "neural_run_log_%s.json" % date_iso)
    path = run_log_path or default_path
    if not os.path.exists(path):
        return {
            "status": "not_available",
            "reason": ("no neural run log at %s — the verifier did not "
                       "run (or the log was not written) for %s; the "
                       "comparison needs per-leg verifier actions"
                       % (path, date_iso)),
            "run_log": path,
        }
    try:
        import verifier_comparison as vc_mod
        from neural_run_log import load_run_log
    except ImportError as e:
        return {
            "status": "not_available",
            "reason": ("verifier_comparison / neural_run_log module not "
                       "importable beside scoring.py: %s" % e),
            "run_log": path,
        }
    try:
        run_log = load_run_log(path)
        scored, problems = vc_mod.build_scored_legs(
            run_log, verdicts, results_by_id)
        report = vc_mod.compare(
            scored, date_iso,
            inputs={"run_log": path,
                    "n_scored_legs": len(scored),
                    "join_problems": problems})
        report["status"] = "ok"
        return report
    except Exception as e:  # never break the review on a comparison failure
        return {
            "status": "error",
            "reason": "verifier comparison failed: %s: %s"
                      % (type(e).__name__, e),
            "run_log": path,
        }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Score a board against results.json (dry-run by default).")
    ap.add_argument("--run-dir", default="/home/hatch/workspace/daily-runs/2026-12-01")
    ap.add_argument("--verdicts", default=None)
    ap.add_argument("--results", default=None)
    ap.add_argument("--slips", default=None)
    ap.add_argument("--closing", default=None, help="closing_prices.json (optional)")
    ap.add_argument("--football-data-dir", default=None,
                    help="football_data dir (default <run-dir>/football_data)")
    ap.add_argument("--sharp-provider", default=None, choices=["oddspapi", "odds_api"],
                    help="sharp-closing provider (priority 2 OddsPapi, 3 The Odds API); "
                         "keys come from env only, never from this flag")
    ap.add_argument("--pinnacle-confirmed", action="store_true",
                    help="confirm Pinnacle coverage for OddsPapi (priority 2 gate); "
                         "without it the OddsPapi tier stays inert")
    ap.add_argument("--sharp-history", default=None,
                    help="sharp_closing.json from the OddsPapi history pull after "
                         "settlement ({eventId: sharp_close}); priority 2 sharp path")
    ap.add_argument("--out", default=None, help="scores.json path (default <run-dir>/scores.json)")
    ap.add_argument("--runs-root", default=None,
                    help="daily-runs root for the rolling reader "
                         "(default: parent of --run-dir)")
    ap.add_argument("--run-log", default=None,
                    help="neural run log path (default "
                         "<run-dir>/neural_run_log_<date>.json); NE9")
    ap.add_argument("--write", action="store_true",
                    help="actually write scores.json / outcome_rows.json / ledger.json (default is dry-run)")
    args = ap.parse_args(argv)

    verdicts_path = args.verdicts or os.path.join(args.run_dir, "verdicts.json")
    results_path = args.results or os.path.join(args.run_dir, "results.json")
    out_path = args.out or os.path.join(args.run_dir, "scores.json")
    out_dir = os.path.dirname(os.path.abspath(out_path))
    date_iso = os.path.basename(os.path.normpath(args.run_dir))

    verdicts = load_verdicts(verdicts_path)
    _, results_by_id = load_results(results_path)
    closing_prices = {}
    if args.closing and os.path.exists(args.closing):
        with open(args.closing) as f:
            closing_prices = (json.load(f).get("prices") or {})
    elif os.path.exists(os.path.join(args.run_dir, "closing_prices.json")):
        closing_prices = clv_mod.load_closing_prices(args.run_dir)
    closing_rows = load_closing_rows(args.run_dir, date_iso)

    fd = None
    fd_dir = args.football_data_dir or os.path.join(args.run_dir, "football_data")
    if os.path.isdir(fd_dir):
        fd_blocks = clv_mod.load_fd_dryrun(fd_dir, date_iso)
        fd_index, fd_meta = clv_mod.load_fd_consensus_index(
            os.path.join(fd_dir, "parsed.json"))
        fd = (fd_index, fd_meta, fd_blocks, date_iso)

    # Sharp tier (build review H3, 1 Dec 2026): live runs never have a key
    # VALUE in the environment -- the OddsPapi key is vaulted and resolved
    # by the helper CLI at call time. So when --sharp-provider oddspapi and
    # --pinnacle-confirmed are given and no ODDSPAPI_KEY env is set, use
    # the helper-mode config (key_source "oddspapi_helper"); the explicit
    # key path (env or config) still wins when one is actually present.
    if args.sharp_provider == "oddspapi" and args.pinnacle_confirmed \
            and not os.environ.get(sharp_mod.ENV_ODDSPAPI_KEY):
        sharp_cfg = sharp_mod.production_sharp_config()
    elif args.sharp_provider:
        sharp_cfg = sharp_mod.load_sharp_config(
            {"sharp_provider": args.sharp_provider,
             "pinnacle_confirmed": args.pinnacle_confirmed})
    else:
        sharp_cfg = None

    # Price-collapse alerts (weekly-review fix item 9): collected by
    # score_board, written as JSONL + digest on --write below. No send
    # is wired here (Decision 3, the channel, is pending Peter).
    alerts = []
    rows, summary = score_board(verdicts, results_by_id, closing_prices,
                                closing_rows=closing_rows, fd=fd,
                                sharp_config=sharp_cfg,
                                sharp_history=(json.load(open(args.sharp_history))
                                               if args.sharp_history and os.path.exists(args.sharp_history)
                                               else None),
                                snapshot_books=load_snapshot_books(args.run_dir),
                                collect_alerts=alerts)
    slips_out = {}
    verdicts_by_id = {v.get("eventId"): v for v in verdicts
                      if isinstance(v, dict) and v.get("eventId")}
    if args.slips and os.path.exists(args.slips):
        with open(args.slips) as f:
            slips_out = score_slips(json.load(f), results_by_id,
                                    verdicts_by_id=verdicts_by_id)
    elif os.path.exists(os.path.join(args.run_dir, "slips.json")):
        with open(os.path.join(args.run_dir, "slips.json")) as f:
            slips_out = score_slips(json.load(f), results_by_id,
                                    verdicts_by_id=verdicts_by_id)

    scores = {
        "date": date_iso,
        "verdicts_file": os.path.basename(verdicts_path),
        "results_file": os.path.basename(results_path),
        "football_data_clv": {
            "loaded": fd is not None,
            "divisions": 21,
            "honest_limit": clv_mod.FD_HONEST_LIMIT,
            "note": "Closing consensus (AvgC/MaxC/BFEC) only -- no Pinnacle "
                    "columns exist in the 2026/27 files. A fixture's closing "
                    "row appears only after the next daily refresh; until "
                    "then its CLV is not_available, never guessed.",
            "closing_rows_indexed": fd[1].get("n_closing_rows") if fd else 0,
            "parsed_generated_at": fd[1].get("generated_at") if fd else None,
        },
        "summary": summary,
        "slips": {k: {"n_legs": v["n_legs"], "stats": v["stats"]} for k, v in slips_out.items()},
        "picks": rows,
        "slip_legs": slips_out,
    }
    # --- NE9 (GOAT Neural Engine): verifier comparison step. ---
    # Insertion point: after the scores dict is built, before the
    # outcome rows / ledger are written, so the comparison section is
    # present in scores.json in both dry-run (in-memory) and --write
    # runs. The 06:30 review reads scores["verifier_comparison"].
    # Never crashes the review: a missing run log (e.g. a day the
    # verifier did not run) yields a not_available section, and any
    # comparison error is recorded in the section, not raised.
    scores["verifier_comparison"] = add_verifier_comparison(
        args.run_dir, date_iso, verdicts, results_by_id,
        run_log_path=args.run_log)
    # --- Nightly Scorecard (5 Dec 2026): the three new splits and the
    # rolling 7/30-day reader, as top-level keys. A failure here never
    # breaks scoring: it is recorded in the file, not raised.
    try:
        scores.update(build_scorecard_splits(rows))
    except Exception as e:  # noqa: BLE001 (splits must never break scoring)
        scores["scorecard_splits_error"] = "%s: %s" % (type(e).__name__, e)
    try:
        import rolling as rolling_mod
        runs_root = args.runs_root or os.path.dirname(
            os.path.normpath(args.run_dir))
        scores["rolling"] = rolling_mod.rolling_for_date(date_iso, runs_root)
    except Exception as e:  # noqa: BLE001 (rolling must never break scoring)
        scores["rolling"] = {
            "last_7": None, "last_30": None, "days": [],
            "days_missing": [], "status": "error",
            "reason": "%s: %s" % (type(e).__name__, e),
        }
    outcome_rows = build_outcome_rows(verdicts, results_by_id)
    ledger_rows = to_ledger_rows(date_iso, rows, slips_out)

    s = summary["overall"]
    print(f"scored {s['n']} selections: {s['n_win']}W {s['n_loss']}L {s['n_push']}P "
          f"{s['n_half']} half, hit_rate={s['hit_rate']}, profit={s['profit_units']}u, "
          f"roi={s['roi']}, coverage={summary['coverage']['outcomes_coverage']}")
    print(f"CLV (log): mean {summary['clv']['mean_clv_pct']}% "
          f"over {summary['clv']['n_with_closing_price']}/{summary['clv']['n_picks']} picks; "
          f"sharp CLV (Pinnacle) mean {summary['sharp_clv']['mean_sharp_clv_pct']}% "
          f"over {summary['sharp_clv']['n_with_sharp_price']}/{summary['sharp_clv']['n_picks']} picks; "
          f"Brier {summary['calibration'].get('brier_oracle')} vs market "
          f"{summary['calibration'].get('brier_market')} "
          f"(skill {summary['calibration'].get('brier_skill')})")
    vc = scores.get("verifier_comparison") or {}
    if vc.get("status") == "ok":
        print("verifier comparison: "
              + vc["comparison"]["recommendation"])
    else:
        print("verifier comparison: %s (%s)"
              % (vc.get("status", "not_available"),
                 vc.get("reason", "no run log found")))
    print(f"price-collapse alerts: {len(alerts)} picks moved >15% against "
          f"(see price_collapse_alerts_{date_iso}.jsonl on --write)")
    # Weekly-review fix 10 (merged from slice C): coverage verdict travels
    # in scores.json, so the next-morning guard (scoring_rerun_guard.py)
    # can act on it without re-reading results.
    scores["scoring_status"] = scoring_status(summary, run_date=date_iso)
    print("scoring coverage: " + scores["scoring_status"]["reason"])
    if not args.write:
        print("DRY RUN -- nothing written (pass --write to write scores.json, "
              "outcome_rows.json, ledger.json)")
        if scores["scoring_status"]["rerun_required"]:
            print("DRY RUN -- a --write run at this coverage would write "
                  "scoring_rerun_needed.json (re-run due %s)"
                  % scores["scoring_status"]["rerun_due"])
        return 0
    with open(out_path, "w") as f:
        json.dump(scores, f, indent=1)
    outcome_path = os.path.join(out_dir, "outcome_rows.json")
    with open(outcome_path, "w") as f:
        json.dump({"date": scores["date"], "rows": outcome_rows,
                   "n_rows": len(outcome_rows),
                   "n_fixtures": len(verdicts)}, f, indent=1)
    ledger_path = os.path.join(out_dir, "ledger.json")
    upsert_ledger(ledger_path, ledger_rows)
    print(f"-> {out_path} + {outcome_path} ({len(outcome_rows)} outcome rows) + {ledger_path} "
          f"({len(ledger_rows)} rows upserted)")
    # Price-collapse alerts (item 9 + fix-round M7): the one-file-per-day
    # JSONL + digest are the delivery, written on every --write even
    # with 0 alerts, so the day always has a digest file. No send is
    # wired here (Decision 3, the channel, is pending Peter).
    alerts_path = os.path.join(out_dir, f"price_collapse_alerts_{date_iso}.jsonl")
    with open(alerts_path, "w") as f:
        for a in alerts:
            f.write(json.dumps(a) + "\n")
    print(f"-> {alerts_path} ({len(alerts)} alerts)")
    digest_path = os.path.join(out_dir, f"price_collapse_digest_{date_iso}.md")
    alert_mod.write_digest(alerts, digest_path, date_iso)
    print(f"-> {digest_path} (price-collapse digest, {len(alerts)} alerts)")
    marker = write_rerun_marker(out_dir, date_iso,
                                scores["scoring_status"])
    if marker:
        print("SCORING PARTIAL — marker written: %s (re-run due %s)"
              % (marker, scores["scoring_status"]["rerun_due"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
