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
import gzip
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safety_gates  # noqa: E402 delivered board proof guard

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import closing_odds as co_mod
import clv as clv_mod
import grading
import oracle_clv as oclv_mod
import panel as panel_mod
import claimed_probability as _claimed_probability
import copy as _copy
import sharp_closing as sharp_mod
from call_counter import CallCounter

LETTER_TO_WORD = {"W": "win", "V": "half-win", "P": "push", "U": "half-loss", "L": "loss"}
DECIDED = ("W", "L", "V", "U")
SETTLED = ("W", "L", "P", "V", "U")


def is_labelled(row):
    """F-348/F-349 (Peter, 12 Dec 2026, option A): a gate-labelled
    board-only selection. Every analysed fixture carries a market;
    gate failures are labels and slip eligibility is separate.
    Labelled selections are graded and reported SEPARATELY and never
    enter the headline denominator (overall / splits / CLV /
    calibration). Legacy rows carrying neither field are headline,
    so history is not rewritten."""
    if not isinstance(row, dict):
        return False
    if row.get("labelled") is True:
        return True
    if row.get("slip_eligible") is False:
        return True
    labels = row.get("gate_labels")
    return isinstance(labels, (list, tuple)) and len(labels) > 0


def headline_rows(rows):
    """C-plus: headline = slip legs as shipped (clean+labelled split
    printed). Legacy rows with no in_slip stamp keep F-349 basis."""
    rows=list(rows or [])
    if any(r.get("in_slip") is not None for r in rows if isinstance(r,dict)):
        return [r for r in rows if r.get("in_slip")]
    return [r for r in rows if not is_labelled(r)]


def labelled_rows(rows):
    """Board-only labelled selections, scored separately."""
    rows=list(rows or [])
    if any(r.get("in_slip") is not None for r in rows if isinstance(r,dict)):
        return [r for r in rows if is_labelled(r) and not r.get("in_slip")]
    return [r for r in rows if is_labelled(r)]


# ---------------------------------------------------------------- helpers
def load_verdicts(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt") as f:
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
_YOUTH_MARKERS = ("u15", "u16", "u17", "u18", "u19", "u20", "u21",
                  "u23", "reserve", "reserves", "youth", "academy",
                  "junior", "juvenil", "development",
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
    """Band midpoint diagnostic for a band label, as a 0-1 fraction.
    It is never the signed claimed probability."""
    if band == "unknown":
        return None
    lo = int(band.split("-")[0])
    return round((lo + 5) / 100.0, 4)


def by_confidence_band_split(rows):
    """One row per 10-point confidence band that has picks (bands are
    the interim calibration map's bands; the discounts are not used
    here). Rows carry band_midpoint_fraction as a labelled
    diagnostic only, never claimed, plus hit_rate and
    band_midpoint_gap."""
    fraction_scale = _confidence_scale_is_fraction(rows)
    groups = {}
    for r in rows:
        groups.setdefault(confidence_band(r.get("confidence"), fraction_scale),
                          []).append(r)
    out = []
    for band, g in groups.items():
        stats = _split_stats(g)
        midpoint = _band_midpoint(band)
        hit_rate = stats["hit_rate"]
        row = _row_with_stats("band", band, stats, ranked=True)
        row["band_midpoint_fraction"] = midpoint
        row["band_midpoint_label"] = (
            "band midpoint diagnostic only, not signed claimed "
            "probability")
        row["band_midpoint_gap"] = (
            round(hit_rate - midpoint, 4)
            if hit_rate is not None and midpoint is not None else None)
        out.append(row)
    out.sort(key=lambda r: (r["band"] == "unknown",
                            int(r["band"].split("-")[0]) if r["band"] != "unknown" else 0))
    return out


def build_scorecard_splits(rows):
    """The three Nightly Scorecard splits for a list of graded pick
    rows. Returns {"by_league": [...], "by_age_group": [...],
    "by_confidence_band": [...]}. Headline only: gate-labelled
    board-only rows are excluded (scored separately, F-349)."""
    rows = headline_rows(rows)
    return {
        "by_league": by_league_split(rows),
        "by_age_group": by_age_group_split(rows),
        "by_confidence_band": by_confidence_band_split(rows),
    }


def load_closing_rows(run_dir, date):
    """Closing-capture jsonl rows (<run-dir>/closing_odds/<date>.jsonl)."""
    rows = []
    # 23 Dec 2026: daily compression leaves .jsonl.gz behind, and a
    # scorer that reads only the plain name loses every closing row
    # it captured. Read both spellings, plain first.
    for suffix, opener in ((".jsonl", open), (".jsonl.gz", gzip.open)):
        path = os.path.join(run_dir, "closing_odds", date + suffix)
        if not os.path.exists(path):
            continue
        with opener(path, "rt", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        continue
    return rows


def closing_entry_for_pick(pick, closing_prices, closing_rows):
    """Closing entry for one pick. Precedence: Bookie re-read
    (closing_prices.json) first, then the closing-capture jsonl, then
    (in score_board) the football-data consensus. Returns (entry, kind)
    where kind is 'bookie_close' or None."""
    entry = clv_mod.match_closing_price(closing_prices, pick)
    if entry is not None:
        entry = dict(entry)
        entry.setdefault("reference", "bookie_close")
        entry.setdefault("usable", True)
        return entry, "bookie_close"
    row = co_mod.latest_closing(closing_rows, pick.get("eventId"),
                                market_id=pick.get("market_id"),
                                specifier=pick.get("specifier"),
                                outcome=pick.get("outcome"))
    if row is not None:
        return {"odds": row["odds_closing"], "reference": "bookie_close",
                "source": "bookie:close",
                "retrieved_at": row.get("seen_at"),
                "usable": bool(row.get("usable", True)),
                "usable_why": row.get("usable_why")}, "bookie_close"
    return None, None


def score_board(verdicts, results_by_id, closing_prices, closing_rows=None, fd=None, shipped_ids=None,
                sharp_config=None, sharp_fetch=None, sharp_history=None,
                sharp_quota=None, sharp_counter=None, sharp_date_iso=None):
    """Score every SELECTION verdict. Returns (pick_rows, summary).

    CLV is computed BEFORE the result is consulted (ORACLE settle_leg):
    a postponed fixture still yields CLV.
    fd: optional tuple (fd_index, fd_meta, fd_blocks, date_iso) from
    clv.load_fd_* -- tried only when no Bookie closing price matches.
    sharp_config: load_sharp_config() output ({} = tier inert). When
    active, each 1X2 pick also gets a separate `sharp_clv` row (Pinnacle
    -- never replacing the Bookie-own CLV). sharp_history: an optional
    dict {eventId: sharp_close} from the OddsPapi HISTORY pull after
    settlement (priority 2, primary sharp path); live sampling via
    sharp_config is priority 3. sharp_fetch is the injectable HTTP
    callable; None means the helper-mode default fetch is used (in
    helper mode a live fetch IS attempted — the old docstring claim
    that None means "no live fetch" was wrong in helper mode and is
    corrected here). sharp_quota (SharpQuotaTracker) and sharp_counter
    (CallCounter) are REQUIRED for any live sampling: the quota tracker
    enforces the 7/day live budget and the counter records every
    discovery + live-board call. Live sampling is attempted ONLY for
    picks whose kickoff is still in the future (F5a): scoring runs
    after settlement, so a settled fixture must never be live-sampled
    — its sharp close comes from history only. Unbudgeted live
    sampling of settled fixtures burned ~232 quota calls in December
    2026 and exhausted the 250/month cap (see the F5a landing record).
    """
    closing_rows = closing_rows or []
    rows = []
    for v in verdicts:
        if v.get("verdict") != "SELECTION":
            continue
        # CLV first, independent of the result.
        closing, _kind = closing_entry_for_pick(v, closing_prices, closing_rows)
        # Per-pick consensus reference (14 Dec 2026): computed whenever
        # the football-data feed is loaded, whether or not a SportyBet
        # close exists, and recorded as its own consensus_clv field
        # beside the headline CLV (like sharp_clv). Headline precedence
        # is unchanged: bookie close first, consensus fallback second.
        # Reference-only -- never a pick/ranking/pricing input.
        if fd is not None:
            fd_index, fd_meta, fd_blocks, date_iso = fd
            fd_entry, fd_reason = clv_mod.closing_price_from_football_data(
                v, fd_index, fd_meta, fd_blocks.get(v.get("eventId")), date_iso)
            consensus_row = clv_mod.consensus_clv_for_pick(
                v, fd_entry, fd_reason)
        else:
            fd_entry, fd_reason = None, None
            consensus_row = clv_mod.consensus_clv_for_pick(
                v, None, "football-data feed not loaded for this scoring "
                         "run (no football_data dir / parsed feed); "
                         "consensus reference not recorded")
        if closing is not None:
            clv_row = clv_mod.clv_for_pick(v, closing)
        elif fd is not None:
            if fd_entry is not None:
                clv_row = clv_mod.clv_for_pick(v, fd_entry)
            else:
                # 23 Dec 2026: the reason named only football-data, so
                # a missing bookmaker closing capture read as a
                # football-data gap and learning health failed with
                # the root producer hidden. Name the primary producer
                # first, then the secondary consensus reason.
                clv_row = {"clv": clv_mod.NOT_AVAILABLE, "reason": (
                    "bookmaker closing capture produced no closing "
                    "price for this pick (closing_prices.json and "
                    "closing_odds rows missing or unmatched); "
                    "football-data consensus also unavailable: %s"
                    % (fd_reason or "no reason recorded"))}
        else:
            clv_row = clv_mod.clv_for_pick(v, None)
        # Sharp CLV (separate field, Pinnacle only, 1X2 only). Inert
        # without a configured + confirmed provider. History close
        # (priority 2) wins over live sampling (priority 3).
        sharp_row = {"sharp_clv": clv_mod.NOT_AVAILABLE,
                     "reason": "sharp tier inactive (no provider configured/confirmed)"}
        sharp_close = (sharp_history or {}).get(v.get("eventId"))
        if sharp_close is None and sharp_config:
            # F5a: live sampling is PRE-KICKOFF ONLY. Scoring runs after
            # settlement; sampling a settled fixture's /v4/odds board
            # can never yield a close (finished fixtures carry no live
            # board) and costs 2 quota calls per pick (discovery +
            # board) with no value. Before F-287 those calls were also
            # unrecorded (live sampling passed no counter) — that is
            # what exhausted the December 2026 quota. The transports
            # now count every call (F-287), but the pre-kickoff-only
            # rule still stands: a pick whose kickoff has passed (or
            # is unparseable) is never live-sampled.
            ko = oclv_mod.parse_utc(v.get("kickoff_wat"))
            if ko is not None and ko > datetime.now(timezone.utc):
                sharp_close = sharp_mod.fetch_sharp_close(
                    sharp_config, v, fetch=sharp_fetch, quota=sharp_quota,
                    date_iso=sharp_date_iso, counter=sharp_counter)
                if sharp_close is None:
                    sharp_row = {
                        "sharp_clv": clv_mod.NOT_AVAILABLE,
                        "reason": "live sampling attempted, no Pinnacle "
                                  "price returned for this pick"}
            else:
                sharp_row = {
                    "sharp_clv": clv_mod.NOT_AVAILABLE,
                    "reason": "live sampling skipped — fixture settled "
                              "(kickoff passed); sharp close comes from "
                              "history only"}
        if sharp_close is not None:
            sharp_row = clv_mod.sharp_clv_for_pick(v, sharp_close)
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
            "decision_sources": ((v.get("selection") or {}).get(
                "decision_sources") if isinstance(
                    v.get("selection"), dict) else None)
            or v.get("decision_sources"),
            "decision_source_contributions": v.get(
                "decision_source_contributions"),
            "pivoted": bool(v.get("pivoted")),
            "thin_data": bool(v.get("thin_data")),
            "gate_labels": list(v.get("gate_labels") or []),
            "slip_eligible": v.get("slip_eligible"),
            "labelled": is_labelled(v),
            "in_slip": (v.get("eventId") in shipped_ids) if shipped_ids is not None else v.get("in_slip"),
            "result": (f"{result['home_score']}-{result['away_score']}"
                       if result else None),
            "ht_result": (f"{result['ht_home']}-{result['ht_away']}"
                          if result and result.get("ht_home") is not None else None),
            "grade": grade,
            "clv": clv_row,
            "consensus_clv": consensus_row,
            "sharp_clv": sharp_row,
            **_claimed_fields_for_pick(v),
        }
        rows.append(row)
    # F-349: headline = clean (slip-eligible / unlabelled) selections
    # only. Gate-labelled board-only selections keep their market and
    # grade, scored separately under labelled_separate, and never
    # enter overall, any split, CLV or calibration denominators.
    head = headline_rows(rows)
    lab = labelled_rows(rows)
    supported = [r for r in head if r["grade"]["outcome"] in SETTLED]
    unsettleable = [r for r in head if r["grade"]["outcome"] not in SETTLED]
    overall = _split_stats(head)
    summary = {
        "overall": overall,
        "headline_basis": ("slip legs as shipped, clean/labelled split "
                           "printed; board-only labelled separate (C-plus)"),
        "headline_split": {
            "clean": _split_stats([r for r in head if not is_labelled(r)]),
            "labelled": _split_stats([r for r in head if is_labelled(r)]),
        },
        "labelled_separate": {
            **_split_stats(lab),
            "clv": clv_mod.mean_clv([r["clv"] for r in lab]),
            "consensus_clv": clv_mod.mean_consensus_clv(
                [r["consensus_clv"] for r in lab]),
            "sharp_clv": clv_mod.mean_sharp_clv(
                [r["sharp_clv"] for r in lab]),
            "calibration": panel_mod.calibration_block_for_picks(lab),
            "gate_label_counts": {
                c: sum(1 for r in lab if c in (r.get("gate_labels") or []))
                for c in sorted({c for r in lab
                                 for c in (r.get("gate_labels") or [])})},
        },
        "all_selections": _split_stats(rows),
        "supported": _split_stats(supported),
        "unsettleable": {"n": len(unsettleable),
                         "n_no_result": sum(1 for r in unsettleable if r["grade"]["outcome"] == "no_result"),
                         "n_not_gradeable": sum(1 for r in unsettleable if r["grade"]["outcome"] == "not_gradeable")},
        "by_odds_band": _split(head, lambda r: odds_band(r["odds"])),
        "by_market_family": _split(head, lambda r: r["market_family"] or "unknown"),
        "by_direction": _split(head, lambda r: direction_of(r)),
        "by_data_tier": _split(head, lambda r: "thin_data" if r["thin_data"] else "data_rich"),
        "by_pivot": _split(head, lambda r: "pivoted" if r["pivoted"] else "non_pivot"),
        "clv": clv_mod.mean_clv([r["clv"] for r in head]),
        "consensus_clv": clv_mod.mean_consensus_clv(
            [r["consensus_clv"] for r in head]),
        "sharp_clv": clv_mod.mean_sharp_clv([r["sharp_clv"] for r in head]),
        "calibration": panel_mod.calibration_block_for_picks(head),
        "coverage": {
            "n_selections": len(rows),
            "n_headline": len(head),
            "n_labelled": len(lab),
            "n_graded": overall["n_graded"],
            "n_labelled_graded": sum(1 for r in lab if r["grade"]["outcome"] in SETTLED),
            "n_no_result": sum(1 for r in head if r["grade"]["outcome"] == "no_result"),
            "n_not_gradeable": sum(1 for r in head if r["grade"]["outcome"] == "not_gradeable"),
            "outcomes_coverage": round(overall["n_graded"] / len(head), 4) if head else 0.0,
        },
    }
    # F5a named WARN (same code as the pull): the sharp tier is active
    # and the day has 1X2 SELECTION picks, but none has a sharp price.
    # Carried in scores.json so the morning run can see it without
    # re-running the pull. A day with no 1X2 picks at all is not a warn.
    n_1x2 = sum(1 for r in rows
                if (co_mod.family_for_pick(r) or "").lower() == "1x2")
    if (sharp_config and n_1x2 > 0
            and summary["sharp_clv"]["n_with_sharp_price"] == 0):
        summary["sharp_clv"]["warn"] = {
            "code": "F5a-SHARP-EMPTY",
            "message": ("no Pinnacle close for any of the %d 1X2 SELECTION "
                        "picks on this board (history pull empty or "
                        "missing); sharp CLV is not_available for the day"
                        % n_1x2)}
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


SERIES_LABELS = {
    "pre_booking_slip_legs": "pre-booking slip legs (slips.json, "
    "before booking drops and backfill)",
    "booked_ticket_legs": "booked ticket legs (booking file "
    "booked_legs at bound market/outcome/odds, per code)",
}


def score_booked_slips(booking_doc, results_by_id, verdicts_by_id=None):
    """Grade booked ticket legs per code (issue 455).

    The pre-booking series (score_slips over slips.json) grades legs
    nobody could bet when booking drops and backfills: 15 Dec
    Defensible 10 pre-booking graded 8W 0L 2 pending while the booked
    ticket N15K8L was 9W 0L 1 pending. This series grades exactly the
    booked_legs set at bound odds. Slips with no code or no booked
    legs are absent, never invented. Historical scores.json files
    are not rewritten; the series starts with the first board scored
    after this change and the break is labelled in scores.json.
    """
    slips = booking_doc.get("slips") \
        if isinstance(booking_doc, dict) else None
    if not isinstance(slips, dict):
        slips = {}
    converted = {}
    meta = {}
    seen_codes = set()
    for name, entry in slips.items():
        if not isinstance(entry, dict):
            continue
        # Alias entries share the earliest claim code and add zero
        # to scoring numerator, denominator and profit. A repeated
        # code is the same shipped single, never a second score.
        state = entry.get("state")
        status = entry.get("status")
        if (state is not None and (not isinstance(state, str)
                or state.strip().lower() != "bookable")) \
                or (status is not None and (not isinstance(status, str)
                or status.strip().lower() not in
                ("booked", "short", "short_shipped"))) \
                or any(entry.get(field) is not None for field in
                       ("alias_target", "alias_of", "aliasTarget",
                        "aliasOf")):
            continue
        code = entry.get("code")
        if not isinstance(code, str) \
                or not re.fullmatch(r"[A-Z0-9]{6}", code) \
                or code in seen_codes:
            continue
        booked = entry.get("booked_legs")
        if not isinstance(booked, list) or not booked:
            continue
        legs = []
        for leg in booked:
            if not isinstance(leg, dict):
                continue
            family = leg.get("market_family")
            if not family:
                # Booking files before the family stamp: take the
                # verdict family only when the bound triple is the
                # verdict pick; else the known name map. Never guess
                # a family for a different product.
                event_id = leg.get("eventId")
                v = (verdicts_by_id or {}).get(event_id) \
                    if isinstance(verdicts_by_id, dict) \
                    and isinstance(event_id, (str, int)) \
                    and not isinstance(event_id, bool) else {}
                if not isinstance(v, dict):
                    v = {}
                if (str(v.get("market") or "") ==
                        str(leg.get("bound_market") or "")
                        and str(v.get("specifier") or "") ==
                        str(leg.get("bound_specifier") or "")
                        and str(v.get("outcome") or "") ==
                        str(leg.get("bound_outcome") or "")):
                    family = v.get("market_family")
                if not family and leg.get("bound_market") == "Handicap":
                    # Name alone is ambiguous: id 16 is the two-way
                    # Asian product, id 14 the three-way. The bound
                    # id here only selects the grading family; the
                    # product identity stays the exact triple.
                    family = {"16": "asian_handicap",
                              "14": "handicap_3way"}.get(
                                  str(leg.get("bound_market_id")))
            legs.append({
                "eventId": leg.get("eventId"),
                "market": leg.get("bound_market") or leg.get("market"),
                "market_family": family,
                "market_id": leg.get("bound_market_id"),
                "specifier": leg.get("bound_specifier"),
                "outcome": leg.get("bound_outcome") or leg.get("outcome"),
                "odds": leg.get("bound_odds") or leg.get("odds"),
            })
        if legs:
            seen_codes.add(code)
            converted[name] = {"legs": legs}
            meta[name] = {"code": entry.get("code"),
                          "category": entry.get("category")}
    out = score_slips(converted, results_by_id)
    for name, slip in out.items():
        slip["series"] = "booked_ticket_legs"
        slip.update(meta.get(name) or {})
    return out


def build_outcome_rows(verdicts, results_by_id, shipped_ids=None):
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
                         "labelled": is_labelled(v),
            "in_slip": (v.get("eventId") in shipped_ids) if shipped_ids is not None else v.get("in_slip"),
                         "gate_labels": list(v.get("gate_labels") or []),
                         "slip_eligible": v.get("slip_eligible"),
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
                         "labelled": is_labelled(v),
            "in_slip": (v.get("eventId") in shipped_ids) if shipped_ids is not None else v.get("in_slip"),
                         "gate_labels": list(v.get("gate_labels") or []),
                         "slip_eligible": v.get("slip_eligible"),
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


def _pick_claimed_state(pick):
    identity = {
        "event_id": pick.get("eventId") or pick.get("event_id"),
        "market": pick.get("market"),
        "outcome": pick.get("outcome"),
    }
    if "specifier" in pick:
        identity["specifier"] = pick.get("specifier")
    engine = pick.get("chosen_engine")
    if engine is None and isinstance(pick.get("arbiter"), dict):
        engine = pick["arbiter"].get("chosen_engine")
    label = _claimed_probability.stale_reason_label(
        pick.get("claimed_probability_stale_reason"))
    if label is not None:
        # Stale wins over top and stamp claims alike, falsy corrupt
        # shapes included. No claim object travels, so p and
        # p_ship print null and no claim metadata echoes.
        return None, identity, engine, "missing", label
    obj = pick.get("claimed_probability")
    if not isinstance(obj, dict):
        stamp = pick.get("arbiter")
        if isinstance(stamp, dict):
            obj = stamp.get("claimed_probability")
    status, reason = _claimed_probability.validate_claimed_probability(
        obj if isinstance(obj, dict) else None, identity, engine)
    return obj, identity, engine, status, reason


def _claimed_fields_for_pick(pick):
    """Scored-row claimed provenance, exact identity copy only."""
    obj, identity, engine, status, reason = _pick_claimed_state(pick)
    copied = None
    if isinstance(obj, dict):
        copied, copy_reason = (
            _claimed_probability.copy_claimed_for_identity(
                obj, identity, engine))
        if copied is None:
            status, reason = "missing", copy_reason
    return {
        "claimed_probability": copied,
        "claimed_probability_status": status,
        "claimed_probability_reason": reason,
        "claimed_probability_scale": obj.get("scale")
        if isinstance(obj, dict) else None,
        "claimed_probability_basis": obj.get("basis")
        if isinstance(obj, dict) else None,
        "claimed_probability_source": obj.get("probability_source")
        if isinstance(obj, dict) else None,
        "chosen_engine": engine,
        "verdict_confidence_pct": pick.get(
            "goat_coherence_confidence_pct",
            pick.get("verdict_confidence_pct")),
    }


def to_ledger_rows(date, picks, slips_out):
    """Ledger rows (ORACLE C1 contract, adapted to GOAT AI fields).

    Upsert key: (date, eventId, marketType). marketType is the canonical
    family + outcome (e.g. totals_over25, dc_1x).

    p_ship is the signed claimed fraction where present and valid
    on exact identity, otherwise null with status and reason.
    Raw probability never fills it. q is raw implied probability
    of the price taken, labelled not de-vigged. Denominator
    counts are pre-counted over won and lost picks and stamped
    on every row, so a partial set cannot read as complete.
    """
    picks = list(picks or [])
    _seen_identities = set()
    for _pick in picks:
        if (_pick.get("grade") or {}).get("outcome") not in ("W", "L"):
            continue
        _key = (_pick.get("eventId") or _pick.get("event_id"),
                _pick.get("market"),
                _pick.get("specifier") if "specifier" in _pick
                else "<specifier-missing>",
                _pick.get("outcome"))
        if _key in _seen_identities:
            raise ValueError("claimed_probability_duplicate_identity")
        _seen_identities.add(_key)
    states = [_pick_claimed_state(p) for p in picks]
    denominator = present = missing = invalid = excluded = 0
    for pick, (_obj, _id, _engine, status, _reason) in zip(
            picks, states):
        letter = (pick.get("grade") or {}).get("outcome")
        if letter not in ("W", "L"):
            excluded += 1
            continue
        denominator += 1
        if status == "present":
            present += 1
        elif status == "missing":
            missing += 1
        else:
            invalid += 1
    rows = []
    for p, (obj, identity, engine, status, reason) in zip(
            picks, states):
        g = p["grade"]
        rows.append({
            "date": date,
            "eventId": p["eventId"],
            "fixture": f"{p.get('home')} v {p.get('away')}",
            "league": p.get("league"),
            "kickoffUtc": p.get("kickoff_wat"),
            "market": p.get("market"),
            "specifier": p.get("specifier"),
            "outcome": p.get("outcome"),
            "marketType": f"{p.get('market_family')}_{str(p.get('outcome') or '').lower().replace(' ', '_')}",
            "family": p.get("market_family"),
            "odds": p.get("odds"),
            "closing_odds": p["clv"].get("closing_odds") if p["clv"].get("clv") == "available" else None,
            "clv_log": p["clv"].get("clv_log"),
            "clv": p["clv"].get("clv_linear"),
            "clv_reference": p["clv"].get("reference"),
            "result": g["outcome"],
            "pnl": g["profit_units"],
            "p_ship": float(obj["probability_fraction"])
            if status == "present" else None,
            "claimed_probability": _copy.deepcopy(obj)
            if isinstance(obj, dict) else None,
            "event_id": p.get("eventId") or p.get("event_id"),
            "claimed_probability_fraction": float(
                obj["probability_fraction"])
            if status == "present" else None,
            "claimed_probability_status": status,
            "claimed_probability_reason": reason,
            "claimed_probability_scale": obj.get("scale")
            if isinstance(obj, dict) else None,
            "claimed_probability_basis": obj.get("basis")
            if isinstance(obj, dict) else None,
            "claimed_probability_source": obj.get(
                "probability_source")
            if isinstance(obj, dict) else None,
            "claimed_probability_sha256": obj.get(
                "claimed_probability_sha256")
            if isinstance(obj, dict) else None,
            "chosen_engine": engine,
            "claimed_row_version": 1,
            "claimed_denominator": denominator,
            "claimed_present": present,
            "claimed_missing": missing,
            "claimed_invalid": invalid,
            "claimed_excluded": excluded,
            "claimed_denominator_included": g["outcome"] in ("W", "L"),
            "q": (100.0 / p["odds"] / 100.0) if p.get("odds") else None,
            "q_definition": "raw_implied_not_devigged",
            "pivoted": p.get("pivoted"),
            "thin_data": p.get("thin_data"),
            "labelled": is_labelled(p),
            "gate_labels": list(p.get("gate_labels") or []),
            "slip_eligible": p.get("slip_eligible"),
            "combined_score": p.get("combined_score"),
            "source": "gismo-lastx+betexplorer",
            "unsettleable_reason": g.get("reason"),
        })
    return rows


def claimed_ledger_summary(rows):
    """Claimed summary over versioned ledger rows only, recomputed.

    Status, scale, basis, source, hash, fraction, and p_ship labels
    are never trusted. Present requires the carried signed object
    to validate on the row identity and engine, with p_ship and
    the fraction and hash labels equal to the object. A label-only
    or forged row is invalid. Duplicate denominator identity stops
    the summary with counts saying what was seen and no mean.
    Legacy rows without claimed_row_version are excluded by count,
    scale null with the named reason, never pooled and never
    converted by magnitude.
    """
    denominator = present = missing = invalid = excluded = 0
    legacy_excluded = 0
    fractions = []
    outcomes = []
    seen = set()
    duplicate = False
    for row in rows or []:
        if row.get("claimed_row_version") != 1:
            legacy_excluded += 1
            continue
        if row.get("result") not in ("W", "L"):
            excluded += 1
            continue
        denominator += 1
        key = (row.get("eventId") or row.get("event_id"),
               row.get("market"),
               row.get("specifier") if "specifier" in row
               else "<specifier-missing>",
               row.get("outcome"))
        if key in seen:
            duplicate = True
        seen.add(key)
        obj = row.get("claimed_probability")
        identity = {"event_id": key[0], "market": key[1],
                    "outcome": key[3]}
        if "specifier" in row:
            identity["specifier"] = row.get("specifier")
        status, _reason = (
            _claimed_probability.validate_claimed_probability(
                obj if isinstance(obj, dict) else None, identity,
                row.get("chosen_engine")))
        p_ship = row.get("p_ship")
        labels_match = (
            status == "present"
            and isinstance(p_ship, (int, float))
            and not isinstance(p_ship, bool)
            and abs(float(p_ship)
                    - float(obj["probability_fraction"])) <= 1e-12
            and isinstance(row.get("claimed_probability_fraction"),
                           (int, float))
            and abs(float(row["claimed_probability_fraction"])
                    - float(obj["probability_fraction"])) <= 1e-12
            and row.get("claimed_probability_sha256")
            == obj.get("claimed_probability_sha256")
            and row.get("claimed_probability_scale") == obj.get("scale")
            and row.get("claimed_probability_basis") == obj.get("basis")
            and row.get("claimed_probability_source")
            == obj.get("probability_source")
            and row.get("claimed_probability_status") == "present")
        if labels_match:
            present += 1
            fractions.append(float(obj["probability_fraction"]))
            outcomes.append(1.0 if row["result"] == "W" else 0.0)
        elif obj is None and row.get(
                "claimed_probability_status") == "missing" \
                and p_ship is None:
            missing += 1
        else:
            invalid += 1
    complete = (not duplicate and denominator > 0
                and present == denominator)
    legacy = _claimed_probability.legacy_tracker_row(
        None, legacy_excluded)
    return {
        "denominator": denominator,
        "present": present,
        "missing": missing,
        "invalid": invalid,
        "excluded": excluded,
        "legacy_excluded": legacy_excluded,
        "legacy": legacy,
        "legacy_claimed_scale": None,
        "legacy_claimed_source": None,
        "legacy_claimed_scale_reason":
            "legacy_tracker_no_scale_or_source_field",
        "scale": "fraction_0_to_1" if present else None,
        "basis": "unconditional_win_probability" if present else None,
        "mean_claimed_fraction": (
            sum(fractions) / len(fractions))
        if fractions and not duplicate else None,
        "mean_claimed_present_subset_fraction": (
            sum(fractions) / len(fractions))
        if fractions and not duplicate else None,
        "mean_claimed_present_subset_n":
            len(fractions) if not duplicate else 0,
        "mean_claimed_present_subset_label": (
            "stopped duplicate identity, no subset mean" if duplicate
            else "present subset diagnostic only, not headline"
            if present != denominator else "complete denominator"),
        "brier": (sum((f - o) ** 2 for f, o in zip(
            fractions, outcomes)) / denominator) if complete else None,
        "brier_status": ("stopped" if duplicate else
                         "complete" if complete else
                         "not_applicable" if denominator == 0
                         else "partial"),
        "stopped_reason": ("claimed_probability_duplicate_identity"
                           if duplicate else None),
    }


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


def newest_fd_parsed(fd_dir, runs_root=None):
    """Newest acquired football-data parsed feed (parsed.json[.gz]).

    A fixture's closing row is published only in the refresh AFTER it
    is played, and that refresh lands in a LATER run folder -- the
    scored run's own football_data/parsed.json is the pre-match copy
    and can never contain its own closing rows (the time-gate that
    read consensus coverage as zero). So scoring reads the newest
    acquired parsed feed across the run folders; the fixture->division
    mapping (dryrun blocks) still comes from the scored run itself.
    Returns the path or None. Never invents a price: if no acquired
    feed contains the closing row, the pick records not_available
    with the staleness reason."""
    candidates = []
    dirs = [fd_dir]
    if runs_root and os.path.isdir(runs_root):
        for name in sorted(os.listdir(runs_root)):
            cand = os.path.join(runs_root, name, "football_data")
            if os.path.isdir(cand) and cand != fd_dir:
                dirs.append(cand)
    for d in dirs:
        for fname in ("parsed.json", "parsed.json.gz"):
            path = os.path.join(d, fname)
            if os.path.isfile(path):
                candidates.append(path)
    if not candidates:
        return None
    return max(candidates, key=os.path.getmtime)

def load_booked_series(booking_path, results_by_id, verdicts_by_id=None):
    """Grade the booked series from a booking file.

    Returns (booked_out, error). A corrupt or ungradeable booking file
    returns ({}, named error) and prints to stderr: the booked series
    must never silently empty while its label claims it exists.
    """
    try:
        with open(booking_path) as f:
            return score_booked_slips(
                json.load(f), results_by_id,
                verdicts_by_id=verdicts_by_id), None
    except Exception as exc:
        err = "booked series failed from %s: %s: %s" % (
            os.path.basename(booking_path), type(exc).__name__, exc)
        print(err, file=sys.stderr)
        return {}, err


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
    if not os.path.isabs(verdicts_path):
        verdicts_path = os.path.join(args.run_dir, verdicts_path)
    results_path = args.results or os.path.join(args.run_dir, "results.json")
    out_path = args.out or os.path.join(args.run_dir, "scores.json")
    out_dir = os.path.dirname(os.path.abspath(out_path))
    date_iso = os.path.basename(os.path.normpath(args.run_dir))
    # Delivered board stop on the writing path: running this
    # program directly with the write flag must not score a
    # withheld, superseded or codeless board. The dry run print
    # path writes nothing and stays ungated. The board date is
    # the calendar date prefix of the run folder name, so a
    # suffixed correction folder reads the right withheld event.
    if args.write:
        block = safety_gates.delivered_board_block(
            args.run_dir, date_iso[:10], require_reports=False)
        if block:
            print("Refusing to score %s: %s" % (date_iso[:10], block),
                  file=sys.stderr)
            return 2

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
        # Explicit --football-data-dir is respected as-is; otherwise the
        # closing rows live in the newest acquired refresh (see
        # newest_fd_parsed), not the scored run's pre-match copy.
        if args.football_data_dir:
            parsed_path = os.path.join(fd_dir, "parsed.json")
        else:
            runs_root = args.runs_root or os.path.dirname(
                os.path.normpath(args.run_dir))
            parsed_path = newest_fd_parsed(fd_dir, runs_root) or \
                os.path.join(fd_dir, "parsed.json")
        fd_index, fd_meta = clv_mod.load_fd_consensus_index(parsed_path)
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

    # F5a: live sampling is budgeted and recorded. The counter merges
    # into the run's existing call_log_<date>.json (the pull's records
    # are preserved — write_call_log merges, never overwrites), and the
    # tracker enforces the 7/day live budget in <run-dir>/sharp_quota.json
    # (shared by every run against this run folder). Counting must never
    # fail scoring: the log write is best-effort, guarded below.
    sharp_counter = None
    sharp_quota = None
    if sharp_cfg:
        try:
            sharp_counter = CallCounter(date_iso, run_dir=args.run_dir)
        except Exception as exc:
            print("scoring: could not create call counter (%s: %s)"
                  % (type(exc).__name__, exc), file=sys.stderr)
        try:
            sharp_quota = sharp_mod.SharpQuotaTracker(
                os.path.join(args.run_dir, "sharp_quota.json"))
        except Exception as exc:
            print("scoring: could not create sharp quota tracker (%s: %s)"
                  % (type(exc).__name__, exc), file=sys.stderr)
    _shipped_ids=None
    _slips_path=args.slips if (args.slips and os.path.exists(args.slips)) else os.path.join(args.run_dir,"slips.json")
    if os.path.exists(_slips_path):
        try:
            _doc=json.load(open(_slips_path)); _shipped_ids=set()
            for _name,_slip in _slips_iter(_doc):
                for _leg in (_slip.get("legs") or []):
                    _shipped_ids.add(_leg.get("eventId") if isinstance(_leg,dict) else _leg)
        except Exception:
            _shipped_ids=None
    rows, summary = score_board(verdicts, results_by_id, closing_prices, shipped_ids=_shipped_ids,
                                closing_rows=closing_rows, fd=fd,
                                sharp_config=sharp_cfg,
                                sharp_history=(json.load(open(args.sharp_history))
                                               if args.sharp_history and os.path.exists(args.sharp_history)
                                               else None),
                                sharp_quota=sharp_quota,
                                sharp_counter=sharp_counter,
                                sharp_date_iso=date_iso)
    if sharp_counter is not None:
        try:
            sharp_counter.write_call_log()
        except Exception as exc:
            # Counting must never fail scoring: the scores are written
            # regardless; the missing log entries are a quota-audit gap,
            # not a scoring failure.
            print("scoring: could not write call log (%s: %s)"
                  % (type(exc).__name__, exc), file=sys.stderr)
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

    booked_out = {}
    booked_series_error = None
    _booking_path = os.path.join(
        args.run_dir, "booking_%s.json" % date_iso)
    if os.path.exists(_booking_path):
        booked_out, booked_series_error = load_booked_series(
            _booking_path, results_by_id, verdicts_by_id=verdicts_by_id)
    scores = {
        "date": date_iso,
        "series": {
            "slip_legs": SERIES_LABELS["pre_booking_slip_legs"],
            "booked_slip_legs": SERIES_LABELS["booked_ticket_legs"],
            "headline": "summary/picks grade verdict selections; "
            "slip series are named above and never mixed",
            "booked_series_break": "booked series starts with the "
            "first board scored after issue 455; historical "
            "scores.json files are not rewritten",
        },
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
            "parsed_path": fd[1].get("parsed_json") if fd else None,
            "latest_date_by_division": (fd[1].get("latest_date_by_division")
                                        if fd else None),
        },
        "summary": summary,
        "slips": {k: {"n_legs": v["n_legs"], "stats": v["stats"]} for k, v in slips_out.items()},
        "picks": rows,
        "slip_legs": slips_out,
        "booked_slips": {k: {"code": v.get("code"),
                             "n_legs": v["n_legs"],
                             "stats": v["stats"]}
                         for k, v in booked_out.items()},
        "booked_slip_legs": booked_out,
        "booked_series_error": booked_series_error,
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
    outcome_rows = build_outcome_rows(verdicts, results_by_id,
                                      shipped_ids=_shipped_ids)
    ledger_rows = to_ledger_rows(date_iso, rows, slips_out)
    scores["claimed_ledger_summary"] = claimed_ledger_summary(
        ledger_rows)

    s = summary["overall"]
    _lab = summary.get("labelled_separate") or {}
    print(f"labelled board-only (separate, never headline): "
          f"{_lab.get('n', 0)} selections, {_lab.get('n_graded', 0)} graded, "
          f"hit_rate={_lab.get('hit_rate')}")
    print(f"scored {s['n']} headline selections: {s['n_win']}W {s['n_loss']}L {s['n_push']}P "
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
    if not args.write:
        print("DRY RUN -- nothing written (pass --write to write scores.json, "
              "outcome_rows.json, ledger.json)")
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
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except grading.NoGradingRuleError as exc:
        # D-12: a market with no grading rule fails the run loudly (exit
        # 2) instead of writing a board with silently ungradeable legs.
        # Nothing is written: main() only writes after scoring succeeds.
        print("SCORING FAILED: %s" % (exc,), file=sys.stderr)
        print("A market on this board has no grading rule (D-12). "
              "Add the rule for that market, then re-run scoring.",
              file=sys.stderr)
        sys.exit(2)
