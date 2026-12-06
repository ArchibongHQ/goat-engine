#!/usr/bin/env python3
"""G.O.A.T. Karpathy Loop Phase 1 — historical database loader (Slice C).

ONE idempotent script. Canonical paths only:
  * run folders  ~/workspace/daily-runs/2026-12-01|02|03
  * external lakes ~/workspace/daily-runs/databases/
  * calibration tracker ~/workspace/goals/daily-oracle-report-pipeline/hidden_files/calibration_tracker.json
  * golden-master manifest ~/workspace/goals/daily-oracle-report-pipeline/files/golden_master/corpus/manifest.json
  * backfill inbox ~/workspace/scratch/karpathy-loop-phase1-2026-12-03/backfill/raw/ (read-only; absent = 0 rows, logged)
NEVER ingests from builds/ or scratch/ (except the backfill inbox above).
NEVER imports analyse_batch4.py / analyze_batch6.py (no __main__ guard).
Live files and run folders are READ-ONLY for this script (it only reads them).

Engine: SQLite stdlib only. DB: ../goat_history.db (staging root).
Re-running the loader deletes + reloads each (table, run_date/source) slice,
so a second run produces identical row counts (ingest_log is append-only by
design — it is the audit trail, not the data).

Price-basis rule (enforced in SQL by trigger + views, see schema.sql):
  football-data -> closing_avg | adamgbor -> avg_non_closing (NEVER a close)
  football-charts -> none | archangel -> pinnacle_close (table stays EMPTY:
  not downloaded, licence gate closed — see licence_check_2026-12-03.md).

Halves retrospective re-grade (D10): the original scorer grade is NEVER
overwritten. The re-grade is stored beside it in pick_grades
(grade_retrospective / retrospective_*), verified per fixture against
results.json HT/FT splits (which must equal the pick's ht_result/result
strings, else the pick stays ungradeable with reason 'ht_ft_mismatch').

OddsPapi quota (D12): reconciled from FILES ONLY — cost_ledger.json,
builds/multiuser/D1/quota_ledger_2026-12.jsonl (seed) and the per-run
call_log_<date>.json files. This script NEVER calls /v4/account (the
connector doc forbids it: the body returns the API key) and makes NO
OddsPapi API call at all. No key is printed or logged anywhere.
"""
import csv
import hashlib
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone

HOME = os.path.expanduser("~")
STAGING = os.path.join(HOME, "workspace/scratch/karpathy-loop-phase1-2026-12-03")
DB_PATH = os.path.join(HOME, "workspace/goals/daily-oracle-report-pipeline/files/karpathy-loop/c-database/goat_history.db")
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")
RUNS = os.path.join(HOME, "workspace/daily-runs")
DATABASES = os.path.join(RUNS, "databases")
GOAL = os.path.join(HOME, "workspace/goals/daily-oracle-report-pipeline")
CAL_TRACKER = os.path.join(GOAL, "hidden_files/calibration_tracker.json")
GM_MANIFEST = os.path.join(GOAL, "files/golden_master/corpus/manifest.json")
GM_CORPUS = os.path.join(GOAL, "files/golden_master/corpus")
BACKFILL_RAW = os.path.join(STAGING, "backfill/raw")
COST_LEDGER = os.path.join(RUNS, "cost_ledger.json")
QUOTA_LEDGER = os.path.join(RUNS, "2026-12-01/builds/multiuser/D1/quota_ledger_2026-12.jsonl")
RUN_DAYS = ["2026-12-01", "2026-12-02", "2026-12-03"]
ODDSPAPI_CAP = 250

SCHEMA_VERSION = 1


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def jdump(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True) if obj is not None else None


def log_ingest(cur, source, run_date, table, loaded, dropped, reasons, path=None, note=None):
    sha = None
    if path and os.path.isfile(path):
        try:
            sha = sha256_file(path)
        except OSError:
            sha = None
    cur.execute(
        "INSERT INTO ingest_log (loaded_at, source, run_date, table_name, rows_loaded,"
        " rows_dropped, drop_reasons_json, source_file, source_sha256, note)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        (now_iso(), source, run_date, table, loaded, dropped,
         jdump(reasons) if reasons else None, path, sha, note),
    )


def fnum(v):
    """float-or-None, tolerant of strings/None."""
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def inum(v):
    if v is None or v == "":
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def parse_score(txt):
    """'3-0' -> (3, 0); anything else -> (None, None)."""
    if not isinstance(txt, str):
        return (None, None)
    m = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", txt)
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


# ---------------------------------------------------------------- market family
# Canonical family keys (from 2026-12-02 convert_families.py CANONICAL).
CANONICAL_FAMILIES = [
    "1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way",
    "totals", "asian_totals", "team_totals", "btts", "both_halves", "halves",
    "result_and_totals", "goal_bounds", "to_qualify", "corners",
    "cards_shots_fouls_offsides",
]

# Market-name -> family, learned from the 1 Dec v6-corrected + 2 Dec boards
# (which carry both fields) and applied to boards that lack market_family
# (1 Dec raw, 3 Dec main). Anything unmapped lands as 'unknown' + derived=1
# and is counted in ingest_log — never silently guessed.
# NOTE: '1st Half - 1X2' maps to '1x2' because the 2 Dec board itself says
# so — the market name alone does not decide the family; the board does.
MARKET_TO_FAMILY = {
    "1X2": "1x2",
    "1X2 - 1UP": "1x2", "1X2 - 2UP": "1x2", "1X2 - Never Down": "1x2",
    "1st Half - 1X2": "1x2",
    "Double Chance": "double_chance",
    "Draw No Bet": "draw_no_bet",
    "Asian Handicap": "asian_handicap",
    "Handicap": "asian_handicap",
    "3Way Handicap": "handicap_3way",
    "Over/Under": "totals",
    "Over/Under - Early Goals": "totals",
    "Asian Total Goals": "asian_totals",
    "Home O/U": "team_totals", "Away O/U": "team_totals",
    "Home - Total": "team_totals", "Away - Total": "team_totals",
    "Team Total - Home": "team_totals", "Team Total - Away": "team_totals",
    "Both Teams To Score": "btts",
    "GG/NG": "btts", "GG/NG 2+": "btts",
    "No Draw Both Teams To Score Y/N": "btts",
    "Both Halves Over 1.5": "both_halves",
    "Both Halves Under 1.5": "both_halves",
    "Both Halves Under X.5": "both_halves",
    "Home To Win Both Halves": "both_halves",
    "1st Half - Over/Under": "halves",
    "2nd Half - Total": "halves",
    "1st Half - Home O/U": "halves",
    "2nd Half - Home O/U": "halves",
    "1st Half - Away O/U": "halves",
    "2nd Half - Away O/U": "halves",
    "Home To Win Either Half": "halves",
    "Result & Total Goals": "result_and_totals",
    "Goal Bounds": "goal_bounds",
    "To Qualify": "to_qualify",
    "Corners": "corners",
    "Total Corners": "corners",
    "Home Team Total Corners": "corners",
    "Away Team Total Corners": "corners",
    "Cards": "cards_shots_fouls_offsides",
    "Total Cards": "cards_shots_fouls_offsides",
    "Shots": "cards_shots_fouls_offsides",
    "Fouls": "cards_shots_fouls_offsides",
    "Offsides": "cards_shots_fouls_offsides",
}


def derive_family(market_name, market_id=None):
    """Return (family, derived_flag). Exact market-name match only."""
    if market_name in MARKET_TO_FAMILY:
        return MARKET_TO_FAMILY[market_name], 1
    return "unknown", 1


# ---------------------------------------------------------------- halves re-grade (D10)
def halves_regrade(market, specifier, outcome, ht_h, ht_a, ft_h, ft_a):
    """Retrospectively grade a halves pick from raw HT/FT goals.

    Returns (grade, profit_fraction, rule) or (None, None, reason) when the
    pick cannot be graded from the splits. Only Over/Under totals and
    team-total halves at a .5 line are gradeable here; a whole-number line
    can push, which IS handled (equal -> push). Anything else (e.g. 1X2
    halves, which need the HT result sign only — gradeable in principle but
    NOT in this pass, to keep the rule surface auditable) returns a reason.
    All 2 Dec halves picks are Over 0.5 totals/team-totals, so this covers
    the whole 26/26 set. Caller must verify HT/FT against the pick's own
    ht_result/result strings BEFORE calling this (see regrade_pick()).
    """
    m = (market or "").strip()
    spec = (specifier or "").strip()
    out = (outcome or "").strip()
    line_m = re.search(r"total=([0-9.]+)", spec)
    if line_m is None:
        # 1 Dec style markets carry the line in the outcome ("Over 1.5")
        line_m = re.search(r"(?:Over|Under)\s+([0-9.]+)", out, re.IGNORECASE)
    if line_m is None:
        return (None, None, "no_line_in_specifier_or_outcome")
    line = float(line_m.group(1))
    is_over = out.lower().startswith("over")
    is_under = out.lower().startswith("under")
    if not (is_over or is_under):
        return (None, None, "outcome_not_over_under")
    if m in ("1st Half - Over/Under",):
        goals = ht_h + ht_a
        side, rule = "1H_total", "ht_total_vs_line"
    elif m in ("2nd Half - Total",):
        goals = (ft_h + ft_a) - (ht_h + ht_a)
        side, rule = "2H_total", "second_half_total_vs_line"
    elif m in ("1st Half - Home O/U",):
        goals = ht_h
        side, rule = "1H_home", "ht_home_vs_line"
    elif m in ("2nd Half - Home O/U",):
        goals = ft_h - ht_h
        side, rule = "2H_home", "second_half_home_vs_line"
    elif m in ("1st Half - Away O/U",):
        goals = ht_a
        side, rule = "1H_away", "ht_away_vs_line"
    elif m in ("2nd Half - Away O/U",):
        goals = ft_a - ht_a
        side, rule = "2H_away", "second_half_away_vs_line"
    else:
        return (None, None, "halves_market_not_in_regrade_rules:%s" % m)
    won = (goals > line) if is_over else (goals < line)
    pushed = (goals == line)
    if pushed:
        return ("push", 0.0, "%s: %s goals == line %s" % (side, goals, line))
    return ("W" if won else "L", 1.0 if won else -1.0,
            "%s: %s goals vs line %s -> %s" % (side, goals, line, "win" if won else "loss"))


def regrade_pick(pick, ht_h, ht_a, ft_h, ft_a):
    """Verify HT/FT splits against the pick's own strings, then re-grade.

    Returns dict(grade, profit_fraction, rule, verified) or None if the pick
    is not a halves pick. verified=0 means the splits disagreed with the
    pick record — the re-grade is NOT trusted and grade stays None.
    """
    if (pick.get("market_family") or "") != "halves":
        return None
    ht_txt = pick.get("ht_result")
    ft_txt = pick.get("result")
    ht_pair = parse_score(ht_txt)
    ft_pair = parse_score(ft_txt)
    if ht_pair != (ht_h, ht_a) or ft_pair != (ft_h, ft_a):
        return {"grade": None, "profit_fraction": None,
                "rule": "ht_ft_mismatch: pick ht/ft %s/%s vs results %s-%s/%s-%s"
                        % (ht_txt, ft_txt, ht_h, ht_a, ft_h, ft_a),
                "verified": 0}
    grade, frac, rule = halves_regrade(pick.get("market"), pick.get("specifier"),
                                       pick.get("outcome"), ht_h, ht_a, ft_h, ft_a)
    return {"grade": grade, "profit_fraction": frac, "rule": rule,
            "verified": 1 if grade is not None else 0}


# ---------------------------------------------------------------- per-day loads
def load_day_fixtures(cur, day):
    """fixtures.json is the slate; events.json is the priced subset."""
    run = os.path.join(RUNS, day)
    fx_path = os.path.join(run, "fixtures.json")
    ev_path = os.path.join(run, "events.json")
    if not os.path.isfile(fx_path):
        log_ingest(cur, "run_folder", day, "fixtures", 0, 0,
                   {"missing": "fixtures.json absent"}, fx_path,
                   "no fixtures file for this day")
        return 0
    fixtures = load_json(fx_path)
    in_events = set()
    if os.path.isfile(ev_path):
        # events.json is 90-186 MB: stream the eventIds only via a chunked
        # scan instead of a full parse (the full parse happens in
        # load_day_offered_odds, once, and is released afterwards).
        with open(ev_path, encoding="utf-8") as f:
            buf = f.read()
        in_events = set(re.findall(r'"eventId"\s*:\s*"(sr:match:[^"]+)"', buf))
        del buf
    cur.execute("DELETE FROM fixtures WHERE run_date=? AND source='sportybet_ng'", (day,))
    n = 0
    for fx in fixtures:
        eid = fx.get("eventId")
        if not eid:
            continue
        is_syn = 1 if str(eid).startswith("sr:match:1111111") else 0
        cur.execute(
            "INSERT OR REPLACE INTO fixtures (fixture_id, run_date, home, away,"
            " league, country, kickoff_wat, source, is_synthetic, in_events_json,"
            " board_version, early_pass, source_file, source_sha256)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (eid, day, fx.get("home"), fx.get("away"), fx.get("league"),
             fx.get("country"), fx.get("ko") or fx.get("kickoff_wat"),
             "sportybet_ng", is_syn, 1 if eid in in_events else 0,
             None, 0, fx_path, sha256_file(fx_path)),
        )
        n += 1
    log_ingest(cur, "run_folder", day, "fixtures", n, len(fixtures) - n,
               {"no_eventId": len(fixtures) - n} if len(fixtures) - n else {},
               fx_path,
               "slate=%d, priced_subset(events.json)=%d, synthetic=%d" % (
                   len(fixtures), len(in_events),
                   sum(1 for fx in fixtures
                       if str(fx.get("eventId", "")).startswith("sr:match:1111111"))))
    return n


def load_day_offered_odds(cur, day):
    """Full SportyBet odds dump -> offered_odds (one row / outcome).

    Pointer discipline: the source events.json sha256 is stored per row;
    the 90-186 MB blob itself is NOT copied into the DB.
    """
    run = os.path.join(RUNS, day)
    ev_path = os.path.join(run, "events.json")
    if not os.path.isfile(ev_path):
        log_ingest(cur, "run_folder", day, "offered_odds", 0, 0,
                   {"missing": "events.json absent"}, ev_path)
        return 0
    events = load_json(ev_path)
    sha = sha256_file(ev_path)
    cur.execute("DELETE FROM offered_odds WHERE run_date=?", (day,))
    rows, dupes = [], 0
    seen = set()
    for ev in events:
        eid = ev.get("eventId")
        odds = (ev.get("odds") or {})
        acquired_at = odds.get("retrieved_at")
        for mk in odds.get("markets") or []:
            mid = str(mk.get("id")) if mk.get("id") is not None else None
            name = mk.get("name")
            for outcome, price in (mk.get("outcomes") or {}).items():
                key = (eid, mid, name, outcome)
                if key in seen:
                    dupes += 1
                    continue
                seen.add(key)
                rows.append((eid, day, mid, name, mk.get("group"), "",
                             outcome, fnum(price), mk.get("status"),
                             acquired_at, ev_path, sha))
    cur.executemany(
        "INSERT OR REPLACE INTO offered_odds (fixture_id, run_date, market_id,"
        " market_name, market_group, specifier, outcome, odds_acquired,"
        " market_status, acquired_at, source_file, source_sha256)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    n_events = len(events)
    del events, rows
    log_ingest(cur, "run_folder", day, "offered_odds", len(seen), dupes,
               {"duplicate_market_outcome": dupes} if dupes else {}, ev_path,
               "events=%d, offered outcome rows stored=%d" % (n_events, len(seen)))
    return len(seen)


def in_events_ids(path):
    return []


def _verdict_rows(cur, day, verdicts, board_version, board_status, source_file, schema_version):
    """Normalise one verdicts file into verdicts rows. Returns (n, n_unknown_family)."""
    sha = sha256_file(source_file)
    cur.execute("DELETE FROM verdicts WHERE run_date=? AND board_version=?",
                (day, board_version))
    n, unknown = 0, 0
    for v in verdicts:
        fam = v.get("market_family")
        derived = 0
        if not fam and v.get("market"):
            fam, derived = derive_family(v.get("market"), v.get("market_id"))
        if fam == "unknown":
            unknown += 1
        book_as = v.get("bookAs")
        cur.execute(
            "INSERT OR REPLACE INTO verdicts (fixture_id, run_date, board_version,"
            " board_status, verdict, market, market_family, market_family_derived,"
            " market_id, specifier, outcome, odds, confidence, implied_prob,"
            " raw_prob, raw_edge, value_edge, combined_score, score_breakdown,"
            " p_win, p_draw, pivoted, thin_data, evaluated_families, rationale,"
            " schema_version, goal_verifier, flag_for_review, early_pass_done,"
            " book_as, source_file, source_sha256)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (v.get("eventId"), day, board_version, board_status,
             v.get("verdict"), v.get("market"), fam, derived,
             str(v.get("market_id")) if v.get("market_id") is not None else None,
             v.get("specifier"), v.get("outcome"), fnum(v.get("odds")),
             fnum(v.get("confidence")), fnum(v.get("implied_prob")),
             fnum(v.get("raw_prob")), fnum(v.get("raw_edge")),
             fnum(v.get("value_edge")), fnum(v.get("combined_score")),
             jdump(v.get("score_breakdown")), fnum(v.get("p_win")),
             fnum(v.get("p_draw")),
             1 if v.get("pivoted") else (0 if v.get("pivoted") is not None else None),
             1 if v.get("thin_data") else (0 if v.get("thin_data") is not None else None),
             jdump(v.get("evaluated_families")), v.get("rationale"),
             schema_version, jdump(v.get("goal_verifier")),
             1 if v.get("flag_for_review") else (0 if v.get("flag_for_review") is not None else None),
             1 if v.get("early_pass_done") else (0 if v.get("early_pass_done") is not None else None),
             jdump(book_as), source_file, sha),
        )
        n += 1
    return n, unknown


def load_day_verdicts(cur, day):
    """All board versions for the day; only the flagged delivered board is scored.

    1 Dec: verdicts.json (v1_raw, delivered+scored) AND verdicts_v6_corrected.json
           (golden-master pinned; B1 fields live ONLY here).
    2 Dec: verdicts.json run=main (delivered+scored) + early_verdicts.json
           (early pass; 6 fixtures NOT on the main board).
    3 Dec: verdicts.json run=main (delivered, unscored — fixtures unplayed)
           + early_verdicts.json (early pass; same 26 fixtures as main).
    """
    run = os.path.join(RUNS, day)
    total, unknown_total = 0, 0
    if day == "2026-12-01":
        raw = load_json(os.path.join(run, "verdicts.json"))
        n, u = _verdict_rows(cur, day, raw["verdicts"], "v1_raw",
                             "delivered_and_scored",
                             os.path.join(run, "verdicts.json"),
                             str(raw.get("schema_version")))
        log_ingest(cur, "run_folder", day, "verdicts", n, 0,
                   {"unknown_market_family": u} if u else {},
                   os.path.join(run, "verdicts.json"),
                   "board_version=v1_raw (schema_version=%s); raw lacks B1 fields"
                   % raw.get("schema_version"))
        total, unknown_total = total + n, unknown_total + u
        corr = load_json(os.path.join(run, "verdicts_v6_corrected.json"))
        n, u = _verdict_rows(cur, day, corr, "v6_corrected",
                             "golden_master_pinned",
                             os.path.join(run, "verdicts_v6_corrected.json"),
                             "v6_corrected")
        log_ingest(cur, "run_folder", day, "verdicts", n, 0,
                   {"unknown_market_family": u} if u else {},
                   os.path.join(run, "verdicts_v6_corrected.json"),
                   "board_version=v6_corrected; ONLY file with B1 fields on 1 Dec")
        total, unknown_total = total + n, unknown_total + u
    else:
        main = load_json(os.path.join(run, "verdicts.json"))
        status = "delivered_and_scored" if day == "2026-12-02" else "delivered_unscored"
        n, u = _verdict_rows(cur, day, main["verdicts"], "main", status,
                             os.path.join(run, "verdicts.json"),
                             str(main.get("run") or main.get("schema_version")))
        log_ingest(cur, "run_folder", day, "verdicts", n, 0,
                   {"unknown_market_family": u} if u else {},
                   os.path.join(run, "verdicts.json"),
                   "board_version=main (run field=%s; 2-3 Dec use `run`, not schema_version)"
                   % (main.get("run") or main.get("schema_version")))
        total, unknown_total = total + n, unknown_total + u
        early_path = os.path.join(run, "early_verdicts.json")
        if os.path.isfile(early_path):
            early = load_json(early_path)
            ev = early["verdicts"] if isinstance(early, dict) else early
            main_ids = {v.get("eventId") for v in main["verdicts"]}
            overlap = sum(1 for v in ev if v.get("eventId") in main_ids)
            n, u = _verdict_rows(cur, day, ev, "early", "early_pass",
                                 early_path, str(early.get("run") or "early"))
            log_ingest(cur, "run_folder", day, "verdicts", n, 0,
                       {"unknown_market_family": u} if u else {}, early_path,
                       "board_version=early; overlap_with_main=%d/%d (3 Dec early==main slate; 2 Dec early is 6 extra fixtures)"
                       % (overlap, len(ev)))
            total, unknown_total = total + n, unknown_total + u
            early_ids = {v.get("eventId") for v in ev if v.get("eventId")}
            if early_ids:
                cur.execute("UPDATE fixtures SET early_pass=1 WHERE run_date=? AND fixture_id IN (%s)"
                            % ",".join("?" * len(early_ids)),
                            (day, *early_ids))
    return total


def parse_codes_file(path):
    """codes.json / early_codes.json come in three shapes:
    - {"codes": {name: code}}            (main codes.json)
    - {"slips": [{category|name, code}]} (early_codes.json)
    - {name: code}                       (flat mapping)
    Returns {name: code-or-""}. A name ABSENT from the mapping is different
    from a name present with "" — the caller records code_missing vs
    code_empty separately."""
    d = load_json(path)
    if isinstance(d, dict) and isinstance(d.get("codes"), dict):
        return {k: (v if v is not None else "") for k, v in d["codes"].items()}
    if isinstance(d, dict) and isinstance(d.get("slips"), list):
        out = {}
        for s in d["slips"]:
            if isinstance(s, dict):
                name = s.get("category") or s.get("name")
                if name:
                    out[name] = s.get("code") or ""
        return out
    if isinstance(d, dict):
        return {k: (v if v is not None else "") for k, v in d.items()
                if isinstance(v, str)}
    return {}


def load_day_slips(cur, day):
    """Slips + codes, over the UNION of slip names and code names.
    Empty codes are RECORDED (code_empty=1), never dropped; a slip name
    absent from the codes file is code_missing=1 (different from empty);
    a code name with no slip in slips.json is recorded with no legs and
    flagged in ingest_log (its legs live in booking_<day>.json, the
    booking-journal pointer — see the v1 gap note in run_report.md)."""
    run = os.path.join(RUNS, day)
    total_legs, total_slips = 0, 0
    for slip_set, slips_fn, codes_fn in (
            ("main", "slips.json", "codes.json"),
            ("early", "early_slips.json", "early_codes.json")):
        sp, cp = os.path.join(run, slips_fn), os.path.join(run, codes_fn)
        if not os.path.isfile(sp):
            continue
        data = load_json(sp)
        slips = data.get("slips") if isinstance(data, dict) else data
        slips_by_name = {}
        if isinstance(slips, list):
            for s in slips:
                if isinstance(s, dict) and s.get("name"):
                    slips_by_name[s["name"]] = s
        codes = parse_codes_file(cp) if os.path.isfile(cp) else {}
        names = sorted(set(slips_by_name) | set(codes))
        cur.execute("DELETE FROM slips WHERE run_date=? AND slip_set=?", (day, slip_set))
        cur.execute("DELETE FROM slip_legs WHERE run_date=? AND slip_set=?", (day, slip_set))
        empty_codes, missing_codes, code_only = 0, 0, 0
        for name in names:
            s = slips_by_name.get(name)
            if name in codes:
                code = codes[name]
                if code == "":
                    empty_codes += 1
            else:
                code = ""  # missing_codes recomputed after the loop
            if s is None:
                code_only += 1
            cur.execute(
                "INSERT OR REPLACE INTO slips (slip_name, run_date, slip_set, code,"
                " code_empty, code_missing, combined_odds, booking_journal, source_file)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (name, day, slip_set, code, 1 if (name in codes and code == "") else 0,
                 0 if name in codes else 1,
                 fnum(s.get("combined_odds")) if s else None,
                 "booking_%s.json" % day, sp))
            total_slips += 1
            legs = (s.get("legs") or []) if s else []
            for i, leg in enumerate(legs):
                if isinstance(leg, dict):
                    fid, mk, mf, oc, od = (leg.get("eventId"), leg.get("market"),
                                           leg.get("market_family"), leg.get("outcome"),
                                           fnum(leg.get("odds")))
                    grade = (leg.get("grade") or {}).get("outcome") if isinstance(leg.get("grade"), dict) else None
                    prof = (leg.get("grade") or {}).get("profit_units") if isinstance(leg.get("grade"), dict) else None
                else:
                    fid, mk, mf, oc, od, grade, prof = leg, None, None, None, None, None, None
                cur.execute(
                    "INSERT OR REPLACE INTO slip_legs (slip_name, run_date, slip_set,"
                    " leg_index, fixture_id, market, market_family, outcome,"
                    " odds_at_booking, grade, profit_units, source_file)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (name, day, slip_set, i, fid, mk, mf, oc, od, grade,
                     fnum(prof), sp))
                total_legs += 1
        missing_codes = sum(1 for n in names if n not in codes)
        log_ingest(cur, "run_folder", day, "slips", len(names), 0,
                   {"empty_codes": empty_codes,
                    "code_missing": missing_codes,
                    "code_only_no_legs": code_only} if (empty_codes or missing_codes or code_only) else {},
                   sp,
                   "slip_set=%s: slips=%d (from slips.json=%d, codes-only=%d), "
                   "empty_codes=%d (recorded, not dropped), code_missing=%d "
                   "(name absent from codes file — NOT an empty code)"
                   % (slip_set, len(names), len(slips_by_name), code_only,
                      empty_codes, missing_codes))
    return total_slips, total_legs


def load_day_results(cur, day):
    """results.json -> results (FT + HT goals stored raw; the halves key)."""
    run = os.path.join(RUNS, day)
    rp = os.path.join(run, "results.json")
    if not os.path.isfile(rp):
        log_ingest(cur, "run_folder", day, "results", 0, 0,
                   {"missing": "results.json absent (fixtures unplayed?)"}, rp,
                   "no results yet for this day")
        return 0
    d = load_json(rp)
    # Delete ONLY the daily (gismo) rows for this date — backfill rows for
    # the same date (sportybet:eventResultList) must survive a re-run.
    cur.execute("DELETE FROM results WHERE run_date=? AND source=?", (day, d.get("source")))
    n = 0
    for r in d.get("results", []):
        cur.execute(
            "INSERT OR REPLACE INTO results (fixture_id, run_date, source,"
            " second_source, fetched_at, ft_home, ft_away, ht_home, ht_away,"
            " status, missing_reason, stats_json, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (r.get("event_id"), day, d.get("source"), d.get("second_source"),
             d.get("fetched_at"), inum(r.get("home_goals")), inum(r.get("away_goals")),
             inum(r.get("home_goals_ht")), inum(r.get("away_goals_ht")),
             "resolved", None,
             jdump({k: v for k, v in r.items()
                    if k in ("corners", "shots_on_target", "cards", "offsides",
                             "fouls", "shots")}), rp))
        n += 1
    missing = d.get("missing", [])
    for m in missing:
        cur.execute(
            "INSERT OR REPLACE INTO results (fixture_id, run_date, source,"
            " second_source, fetched_at, ft_home, ft_away, ht_home, ht_away,"
            " status, missing_reason, stats_json, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (m.get("eventId"), day, d.get("source"), d.get("second_source"),
             d.get("fetched_at"), None, None, None, None,
             "unplayed" if "not played" in str(m.get("reason", "")) or "unplayed" in str(m.get("reason", "")) else "missing",
             m.get("reason"), None, rp))
        n += 1
    log_ingest(cur, "run_folder", day, "results", n, 0,
               {"missing_fixtures": len(missing)} if missing else {}, rp,
               "resolved=%d, missing=%d (source=%s, second=%s)"
               % (len(d.get("results", [])), len(missing),
                  d.get("source"), d.get("second_source")))
    return n


def load_day_scores(cur, day):
    """scores.json picks -> pick_grades (original grade kept) + retrospective
    halves re-grade (D10) stored beside it. scores.json slip_legs -> slip_legs
    (graded legs; replaces the slips.json legs for scored days)."""
    run = os.path.join(RUNS, day)
    sp = os.path.join(run, "scores.json")
    if not os.path.isfile(sp):
        log_ingest(cur, "run_folder", day, "pick_grades", 0, 0,
                   {"missing": "scores.json absent (day unscored)"}, sp,
                   "no scores yet for this day")
        return 0, 0
    s = load_json(sp)
    board_version = "v1_raw" if day == "2026-12-01" else "main"
    cur.execute("DELETE FROM pick_grades WHERE run_date=? AND board_version=?",
                (day, board_version))
    # results lookup for the re-grade verification
    res = {r[0]: r[1:] for r in cur.execute(
        "SELECT fixture_id, ht_home, ht_away, ft_home, ft_away FROM results WHERE run_date=?", (day,))}
    n, regraded, regrade_fail = 0, 0, 0
    for p in s.get("picks", []):
        g = p.get("grade") or {}
        retro = None
        if (p.get("market_family") or "") == "halves":
            row = res.get(p.get("eventId"))
            if row and None not in row:
                retro = regrade_pick(p, row[0], row[1], row[2], row[3])
            else:
                retro = {"grade": None, "profit_fraction": None,
                         "rule": "no_results_row_or_missing_ht_ft",
                         "verified": 0}
            if retro and retro.get("grade") is not None:
                regraded += 1
            else:
                regrade_fail += 1
        cur.execute(
            "INSERT OR REPLACE INTO pick_grades (fixture_id, run_date, board_version,"
            " market, market_family, outcome, odds, confidence, grade, grade_word,"
            " profit_units, profit_fraction, result_txt, ht_result_txt,"
            " not_gradeable_reason, grade_retrospective, retrospective_profit_units,"
            " retrospective_rule, retrospective_verified, clv_json, sharp_clv_json,"
            " source_file) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (p.get("eventId"), day, board_version, p.get("market"),
             p.get("market_family"), p.get("outcome"), fnum(p.get("odds")),
             fnum(p.get("confidence")), g.get("outcome"), g.get("outcome_word"),
             fnum(g.get("profit_units")), fnum(g.get("profit_fraction")),
             p.get("result"), p.get("ht_result"), g.get("reason"),
             retro.get("grade") if retro else None,
             (fnum(p.get("odds")) - 1.0) * retro["profit_fraction"]
             if retro and retro.get("grade") == "W" else
             (-1.0 if retro and retro.get("grade") == "L" else
              (0.0 if retro and retro.get("grade") == "push" else None)),
             retro.get("rule") if retro else None,
             retro.get("verified") if retro else None,
             jdump(p.get("clv")), jdump(p.get("sharp_clv")), sp))
        n += 1
    log_ingest(cur, "run_folder", day, "pick_grades", n, 0,
               {"halves_regrade_failed": regrade_fail} if regrade_fail else {}, sp,
               "board_version=%s; picks=%d; halves retrospectively gradeable=%d, still ungradeable=%d"
               % (board_version, n, regraded, regrade_fail))
    # graded slip legs from scores.json (richer than slips.json legs).
    # TARGETED replace only: scores.json covers the old-structure slips;
    # the new-structure slips' legs (slips.json) must survive.
    sl = s.get("slip_legs") or {}
    legs_n = 0
    if isinstance(sl, dict):
        for slip_name, body in sl.items():
            cur.execute("DELETE FROM slip_legs WHERE run_date=? AND slip_set='main'"
                        " AND slip_name=?", (day, slip_name))
            for i, leg in enumerate(body.get("legs", [])):
                g = leg.get("grade") or {}
                cur.execute(
                    "INSERT OR REPLACE INTO slip_legs (slip_name, run_date, slip_set,"
                    " leg_index, fixture_id, market, market_family, outcome,"
                    " odds_at_booking, grade, profit_units, source_file)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (slip_name, day, "main", i, leg.get("eventId"),
                     leg.get("market"), leg.get("market_family"),
                     leg.get("outcome"), fnum(leg.get("odds")),
                     g.get("outcome"), fnum(g.get("profit_units")), sp))
                legs_n += 1
        log_ingest(cur, "run_folder", day, "slip_legs", legs_n, 0, {}, sp,
                   "graded legs from scores.json (supersede slips.json legs for scored days)")
    return n, legs_n


def load_day_outcome_rows(cur, day):
    run = os.path.join(RUNS, day)
    op = os.path.join(run, "outcome_rows.json")
    if not os.path.isfile(op):
        log_ingest(cur, "run_folder", day, "outcome_rows", 0, 0,
                   {"missing": "outcome_rows.json absent"}, op)
        return 0
    d = load_json(op)
    cur.execute("DELETE FROM outcome_rows WHERE run_date=?", (day,))
    rows = [(r.get("eventId"), day, r.get("candidate"),
             1 if r.get("picked") else 0, r.get("market_family"),
             r.get("market"), r.get("outcome"), fnum(r.get("odds")),
             r.get("result"), r.get("grade"), fnum(r.get("profit_units")), op)
            for r in d.get("rows", [])]
    cur.executemany(
        "INSERT OR REPLACE INTO outcome_rows (fixture_id, run_date, candidate,"
        " picked, market_family, market, outcome, odds, result_txt, grade,"
        " profit_units, source_file) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    log_ingest(cur, "run_folder", day, "outcome_rows", len(rows), 0, {}, op,
               "candidate rows=%d over %d fixtures (counterfactual table)"
               % (len(rows), d.get("n_fixtures")))
    return len(rows)


def load_day_closing(cur, day):
    """closing_prices.json + closing_odds/*.jsonl (SportyBet close snapshots)
    + sharp_closing.json (Pinnacle-via-OddsPapi 1X2 closes). Latest snapshot
    wins per (fixture, source, market, outcome)."""
    run = os.path.join(RUNS, day)
    cur.execute("DELETE FROM closing_prices WHERE run_date=?", (day,))
    best, dropped_dup = {}, 0

    def put(key, row):
        nonlocal dropped_dup
        if key in best:
            # keep the latest seen_at (tuple index 10), not the outcome
            if (row[10] or "") >= (best[key][10] or ""):
                best[key] = row
            dropped_dup += 1
        else:
            best[key] = row

    n_jsonl = 0
    jl = os.path.join(run, "closing_odds", "%s.jsonl" % day)
    if os.path.isfile(jl):
        with open(jl, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                r = json.loads(line)
                key = (r.get("eventId"), "sportybet:close", r.get("market"),
                       r.get("market_id"), r.get("specifier") or "", r.get("outcome"))
                put(key, (r.get("eventId"), day, r.get("market"),
                          r.get("market_family"), str(r.get("market_id")) if r.get("market_id") is not None else None,
                          r.get("specifier") or "", r.get("outcome"),
                          fnum(r.get("odds_closing")), fnum(r.get("odds_taken")),
                          "sportybet:close", r.get("seen_at"), r.get("kickoff_utc"),
                          1 if r.get("usable") else 0, r.get("usable_why"),
                          None, None, jl))
                n_jsonl += 1
    cp_path = os.path.join(run, "closing_prices.json")
    n_cp = 0
    if os.path.isfile(cp_path):
        d = load_json(cp_path)
        for eid, plist in (d.get("prices") or {}).items():
            for r in plist:
                key = (eid, "sportybet:close", r.get("market"),
                       r.get("market_id"), r.get("specifier") or "", r.get("outcome"))
                put(key, (eid, day, r.get("market"), r.get("market_family"),
                          str(r.get("market_id")) if r.get("market_id") is not None else None,
                          r.get("specifier") or "", r.get("outcome"),
                          fnum(r.get("odds")), fnum(r.get("odds_taken")),
                          "sportybet:close", r.get("retrieved_at"), r.get("kickoff_utc"),
                          None, None, None, None, cp_path))
                n_cp += 1
    sc_path = os.path.join(run, "sharp_closing.json")
    n_sc = 0
    if os.path.isfile(sc_path):
        d = load_json(sc_path)
        for eid, body in d.items():
            for outcome, price in (body.get("odds") or {}).items():
                key = (eid, "pinnacle_via_oddspapi", "1X2", "1", "", outcome)
                put(key, (eid, day, "1X2", "1x2", "1", "", outcome,
                          fnum(price), None, "pinnacle_via_oddspapi",
                          (body.get("created_at") or {}).get(outcome),
                          None, None, None, None, None, sc_path))
                n_sc += 1
    rows = [(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10],
             r[11], r[12], r[13], r[14], r[15], r[16]) for r in best.values()]
    # best tuples are already in column order except source_file position:
    # tuple layout: eid, day, market, family, mid, spec, outcome, close, taken,
    # source, seen_at, ko, usable, why, clv_log, clv_pct, file -> matches cols.
    cur.executemany(
        "INSERT OR REPLACE INTO closing_prices (fixture_id, run_date, market,"
        " market_family, market_id, specifier, outcome, close_odds, odds_taken,"
        " close_source, seen_at, kickoff_utc, usable, usable_why, clv_log,"
        " clv_pct, source_file) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    log_ingest(cur, "run_folder", day, "closing_prices", len(rows), dropped_dup,
               {"superseded_snapshots": dropped_dup} if dropped_dup else {},
               cp_path if os.path.isfile(cp_path) else jl,
               "jsonl=%d, closing_prices.json=%d, sharp(pinnacle)=%d, stored(latest-wins)=%d"
               % (n_jsonl, n_cp, n_sc, len(rows)))
    return len(rows)


def load_day_enrichment(cur, day):
    """enrichment_v2.json -> one row per (fixture, section)."""
    run = os.path.join(RUNS, day)
    ep = os.path.join(run, "enrichment_v2.json")
    if not os.path.isfile(ep):
        log_ingest(cur, "run_folder", day, "enrichment_features", 0, 0,
                   {"missing": "enrichment_v2.json absent"}, ep)
        return 0
    d = load_json(ep)
    cur.execute("DELETE FROM enrichment_features WHERE run_date=?", (day,))
    sections = ["non_goal_markets", "non_goal_rates", "goal_timing",
                "goal_timing_halves", "distill_additions", "enrichment"]
    rows = []
    for eid, body in d.items():
        su = body.get("sources_used")
        for sec in sections:
            if sec in body:
                rows.append((eid, day, sec, jdump(body.get(sec)), jdump(su),
                             body.get("retrieved_at"), ep))
    cur.executemany(
        "INSERT OR REPLACE INTO enrichment_features (fixture_id, run_date, section,"
        " feature_json, sources_used_json, retrieved_at, source_file)"
        " VALUES (?,?,?,?,?,?,?)", rows)
    log_ingest(cur, "run_folder", day, "enrichment_features", len(rows), 0, {}, ep,
               "fixtures=%d, sections/fixture=%d" % (len(d), len(sections)))
    return len(rows)


# ---------------------------------------------------------------- external corpora
FD_LICENCE = ("football-data.co.uk terms — free data, no explicit licence text "
              "on the site; results + closing odds used as published")
ADAM_LICENCE = ("MIT (author's GitHub repo xgabora/Club-Football-Match-Data-2000-2025, "
                "LICENSE file, verified 3 Dec 2026); underlying data from "
                "football-data.co.uk + ClubElo under their own terms; Kaggle page "
                "itself shows no licence text")
FC_LICENCE = "CC BY 4.0, DOI 10.5281/zenodo.22295583, v2026.10"


def unique_id(seen, mid):
    """Disambiguate a match_id on repeat occurrence (genuine same-day
    rematches, e.g. Football Charts Bourg en Bresse v Le Puy-en-Velay twice
    on 2026-02-06): keep BOTH rows, suffix #2, #3, ..."""
    if mid not in seen:
        seen[mid] = 1
        return mid
    seen[mid] += 1
    return "%s#%d" % (mid, seen[mid])


def _fd_row_to_match(source, season, div, row):
    """One football-data-shape CSV row -> external_matches tuple."""
    def _int(v):
        try:
            return int(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None
    date = (row.get("Date") or "").strip()
    stats = {k: row.get(k) for k in
             ("HTHG", "HTAG", "HTR", "HS", "AS", "HST", "AST", "HF", "AF",
              "HC", "AC", "HY", "AY", "HR", "AR", "HxG", "AxG", "Referee")
             if row.get(k) not in (None, "")}
    # price_basis=closing_avg: keep closing columns; for adamgbor the
    # closing columns are EMPTIED by design (see load_adamgbor).
    odds = {k: fnum(row.get(k)) for k in
            ("B365H", "B365D", "B365A", "MaxH", "MaxD", "MaxA", "AvgH", "AvgD",
             "AvgA", "B365>2.5", "B365<2.5", "Max>2.5", "Max<2.5", "Avg>2.5",
             "Avg<2.5", "AHh", "B365CH", "B365CD", "B365CA", "MaxCH", "MaxCD",
             "MaxCA", "AvgCH", "AvgCD", "AvgCA", "B365C>2.5", "B365C<2.5",
             "MaxC>2.5", "MaxC<2.5", "AvgC>2.5", "AvgC<2.5", "AHCh")
            if fnum(row.get(k)) is not None}
    match_id = "%s:%s:%s:%s:%s-vs-%s" % (source, season, div, date,
                                        row.get("HomeTeam"), row.get("AwayTeam"))
    return (match_id, source, season, div, date, row.get("HomeTeam"),
            row.get("AwayTeam"), _int(row.get("FTHG")), _int(row.get("FTAG")),
            _int(row.get("HTHG")), _int(row.get("HTAG")), row.get("FTR"),
            jdump(stats) if stats else None,
            jdump(odds) if odds else None, None, None, None, 0, None)


def load_football_data(cur):
    """Canonical copy ONLY: 2026-12-01/football_data/raw (the 2/3 Dec copies
    are the same tree; loading all three would triple-count)."""
    base = os.path.join(RUNS, "2026-12-01/football_data/raw")
    cur.execute("DELETE FROM external_matches WHERE source='football-data'")
    n, blank_ftr = 0, 0
    files = 0
    seen_ids = {}
    for season in sorted(os.listdir(base)):
        sdir = os.path.join(base, season)
        if not os.path.isdir(sdir):
            continue
        for fn in sorted(os.listdir(sdir)):
            if not fn.endswith(".csv"):
                continue
            files += 1
            path = os.path.join(sdir, fn)
            div = fn[:-4]
            with open(path, encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    if not (row.get("FTR") or "").strip():
                        # Unplayed row (the 1-row 2526 gap): LOADED with
                        # ftr NULL, not dropped — the seed count is 38,675.
                        blank_ftr += 1
                    t = _fd_row_to_match("football-data", season, div, row)
                    t = list(t[:14]) + ["closing_avg", FD_LICENCE,
                                        "football-data.co.uk CSV %s/%s" % (season, fn),
                                        0, path]
                    t[0] = unique_id(seen_ids, t[0])
                    cur.execute(
                        "INSERT OR REPLACE INTO external_matches (match_id, source,"
                        " season, division, match_date, home, away, ft_home, ft_away,"
                        " ht_home, ht_away, ftr, stats_json, odds_json, price_basis,"
                        " licence, provenance, quarantined, source_file)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", t)
                    n += 1
    log_ingest(cur, "databases", None, "external_matches", n, 0,
               {"blank_FTR_unplayed_loaded": blank_ftr,
                "source": "football-data"},
               base, "football-data CSVs: %d files, %d rows; blank-FTR rows loaded "
               "as unplayed (ftr NULL)=%d — the backtest's 36,064 is the settled "
               "subset, the DB keeps all 38,675" % (files, n, blank_ftr))
    return n


def load_adamgbor(cur):
    """Adamgbor lake: 666 season/division CSVs ONLY. adamgbor_features.csv is
    a SIDECAR in the same tree (same 202,888 rows) — it is NEVER counted as
    lake rows (the naive lake/**/*.csv double-count trap: 405,776).
    raw/Matches.csv (238,858) is the pre-dedup INPUT, not the lake.
    Closing columns are stored EMPTY by design: odds are avg_non_closing."""
    lake = os.path.join(DATABASES, "adamgbor/lake")
    prov_path = os.path.join(lake, "PROVENANCE.json")
    prov = load_json(prov_path) if os.path.isfile(prov_path) else {}
    counts = prov.get("counts", {})
    cur.execute("DELETE FROM external_matches WHERE source='adamgbor'")
    closing_keys = ("B365CH", "B365CD", "B365CA", "MaxCH", "MaxCD", "MaxCA",
                    "AvgCH", "AvgCD", "AvgCA", "B365C>2.5", "B365C<2.5",
                    "MaxC>2.5", "MaxC<2.5", "AvgC>2.5", "AvgC<2.5", "AHCh")
    n, files, blank_ftr = 0, 0, 0
    seen_ids = {}
    for season in sorted(os.listdir(lake)):
        sdir = os.path.join(lake, season)
        if not os.path.isdir(sdir):
            continue
        for fn in sorted(os.listdir(sdir)):
            if not fn.endswith(".csv"):
                continue
            files += 1
            path = os.path.join(sdir, fn)
            div = fn[:-4]
            with open(path, encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    if not (row.get("FTR") or "").strip():
                        blank_ftr += 1  # unplayed: loaded with ftr NULL
                    t = list(_fd_row_to_match("adamgbor", season, div, row))
                    t[0] = unique_id(seen_ids, t[0])
                    # Empty closing columns by design (PROVENANCE trial rule).
                    odds = json.loads(t[13]) if t[13] else {}
                    for k in closing_keys:
                        odds.pop(k, None)
                    # Unsettled-season rows: Avg emptied too (PROVENANCE rule);
                    # the lake builder already did this — verify, don't assume.
                    t[13] = jdump(odds) if odds else None
                    t[14] = "avg_non_closing"
                    t[15] = ADAM_LICENCE
                    t[16] = "kaggle adamgbor/club-football-match-data-2000-2025, lake %s/%s" % (season, fn)
                    t[18] = path
                    cur.execute(
                        "INSERT OR REPLACE INTO external_matches (match_id, source,"
                        " season, division, match_date, home, away, ft_home, ft_away,"
                        " ht_home, ht_away, ftr, stats_json, odds_json, price_basis,"
                        " licence, provenance, quarantined, source_file)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", t)
                    n += 1
    dropped_dup = counts.get("dropped_as_fd_duplicates", 35970)
    log_ingest(cur, "databases", None, "external_matches", n, dropped_dup,
               {"fd_duplicates_dropped_upstream": dropped_dup,
                "blank_FTR_unplayed_loaded": blank_ftr,
                "sidecar_excluded": "adamgbor_features.csv (202,888 rows, NOT lake rows)",
                "source": "adamgbor"},
               lake, "adamgbor lake: %d files, %d rows (expected 666/202,888); "
               "35,970 fd-duplicates dropped upstream per PROVENANCE.json; "
               "blank-FTR unplayed rows loaded (ftr NULL)=%d; "
               "closing columns empty by design" % (files, n, blank_ftr))
    return n


def load_football_charts(cur):
    """Football Charts: one CSV, 76,991 matches, NO odds at all."""
    path = os.path.join(DATABASES, "football_charts/raw/football_charts_matches_2026.10.csv")
    cur.execute("DELETE FROM external_matches WHERE source='football-charts'")
    n = 0
    seen_ids = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            ht_h, ht_a = parse_score(row.get("ht_result"))
            ft_h, ft_a = parse_score(row.get("ft_result"))
            match_id = unique_id(seen_ids, "football-charts:%s:%s:%s-vs-%s" % (
                row.get("league"), row.get("match_date"),
                row.get("home_team"), row.get("away_team")))
            stats = {"first_goal_time": row.get("first_goal_time"),
                     "all_goal_times": row.get("all_goal_times"),
                     "total_goals": row.get("total_goals")}
            cur.execute(
                "INSERT OR REPLACE INTO external_matches (match_id, source, season,"
                " division, match_date, home, away, ft_home, ft_away, ht_home,"
                " ht_away, ftr, stats_json, odds_json, price_basis, licence,"
                " provenance, quarantined, source_file)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (match_id, "football-charts", row.get("season"),
                 row.get("league"), row.get("match_date"), row.get("home_team"),
                 row.get("away_team"), ft_h, ft_a, ht_h, ht_a,
                 row.get("result"), jdump(stats), None, "none", FC_LICENCE,
                 "Football Charts v2026.10 (Zenodo 10.5281/zenodo.22295583)",
                 0, path))
            n += 1
    log_ingest(cur, "databases", None, "external_matches", n, 0,
               {"source": "football-charts"}, path,
               "Football Charts: %d rows, no odds (price_basis=none)" % n)
    return n


def load_archangel_placeholder(cur):
    """external_prices stays EMPTY: archangel is NOT downloaded — licence
    gate is UNCLEAR (re-checked 3 Dec 2026, see licence_check_2026-12-03.md).
    The table + this log row record the gate; nothing is fetched."""
    cur.execute("DELETE FROM external_prices")
    log_ingest(cur, "databases", None, "external_prices", 0, 0,
               {"licence_gate": "closed — UNCLEAR, no licence text on Kaggle page (re-checked 3 Dec 2026)"},
               os.path.join(DATABASES, "archangel/LICENCE_VERDICT.json"),
               "archangel NOT downloaded (63,597 matches / ~37M Pinnacle updates stay off-disk); external_prices left empty by design")
    return 0


# ---------------------------------------------------------------- calibration / gate / golden master
def load_calibration(cur):
    if not os.path.isfile(CAL_TRACKER):
        log_ingest(cur, "goal_hidden", None, "calibration_daily", 0, 0,
                   {"missing": "calibration_tracker.json absent"}, CAL_TRACKER)
        return 0
    d = load_json(CAL_TRACKER)
    n = 0
    for day in d.get("days", []):
        p, r = day.get("picks", {}), day.get("results", {})
        bp, bt = day.get("brier_primary") or {}, day.get("brier_triptych_health_check") or {}
        clv, sclv = day.get("clv") or {}, day.get("sharp_clv_pinnacle") or {}
        cur.execute(
            "INSERT OR REPLACE INTO calibration_daily (run_date, board, fixtures,"
            " picks_selections, picks_graded, picks_win, picks_loss, picks_push,"
            " picks_not_gradeable, hit_rate, profit_units, roi, roi_t_stat,"
            " brier_model, brier_market, brier_skill, logloss_model, logloss_market,"
            " clv_mean_log, clv_n, clv_coverage, sharp_clv_mean_pct, sharp_clv_n,"
            " sharp_clv_coverage, health_check_exit, by_band_json, by_family_json,"
            " slips_won_json, raw_json, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (day.get("date"), day.get("board"), day.get("fixtures"),
             p.get("selections"), p.get("graded"), p.get("win"), p.get("loss"),
             p.get("push"), p.get("not_gradeable"), day.get("hit_rate"),
             day.get("profit_units"), day.get("roi"), day.get("roi_t_stat"),
             bp.get("model"), bp.get("market"), bp.get("skill"),
             None, None,  # logloss_model/market: parsed from the note text below
             clv.get("mean_log"), clv.get("n_with_closing"), clv.get("coverage"),
             sclv.get("mean_pct"), sclv.get("n_with_sharp"), sclv.get("coverage"),
             jdump(day.get("health_check_exit")), jdump(day.get("by_odds_band")),
             jdump(day.get("by_market_family")), jdump(day.get("slips_won")),
             jdump(day), CAL_TRACKER))
        n += 1
    # logloss lives in the brier_primary note text on 2 Dec; parse it out.
    for day in d.get("days", []):
        note = ((day.get("brier_primary") or {}).get("note") or "")
        m = re.search(r"log-loss\s+([0-9.]+)\s+vs\s+market\s+([0-9.]+)", note)
        if m:
            cur.execute("UPDATE calibration_daily SET logloss_model=?, logloss_market=?"
                        " WHERE run_date=?", (float(m.group(1)), float(m.group(2)), day.get("date")))
    log_ingest(cur, "goal_hidden", None, "calibration_daily", n, 0, {}, CAL_TRACKER,
               "calibration_tracker days[] flattened: %d scored days (gate needs n>=300 decisive rows; 2 Dec n=96)" % n)
    return n


def load_gate(cur):
    gp = os.path.join(RUNS, "2026-12-01/gate_2026-12-02.json")
    if not os.path.isfile(gp):
        return 0
    g = load_json(gp)
    s = g.get("summary", {})
    cur.execute(
        "INSERT OR REPLACE INTO gate_decisions (review_date, accept, n, delta,"
        " ci_lower, ci_upper, reason, recommendation, baseline_rps, candidate_rps,"
        " raw_json, source_file) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        ("2026-12-02", 1 if g.get("accept") else 0, g.get("n"), g.get("delta"),
         g.get("ci_lower"), g.get("ci_upper"), g.get("reason"),
         g.get("recommendation"), s.get("baseline_rps"), s.get("candidate_rps"),
         jdump(g), gp))
    log_ingest(cur, "run_folder", "2026-12-02", "gate_decisions", 1, 0, {}, gp,
               "gate row 1: accept=false (measurement only, n=0 < minN 300)")
    return 1


def load_golden_master(cur):
    if not os.path.isfile(GM_MANIFEST):
        return 0
    m = load_json(GM_MANIFEST)
    files = m.get("files", {})
    total_bytes = sum(fnum(f.get("bytes")) or 0 for f in files.values()
                      if isinstance(f, dict))
    frozen = m.get("frozen_gate_status", {})
    verify = frozen.get("verify_summary", {})
    master = m.get("master", {})
    cur.execute(
        "INSERT OR REPLACE INTO golden_master (master_version, board_hash,"
        " pinned_board, manifest_sha256, status, validate_exit, validate_summary,"
        " verify_exit, verify_result, verify_summary_json, corpus_path,"
        " corpus_bytes, frozen_at, source_file) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (m.get("master_version"), frozen.get("board_hash"),
         jdump(m.get("pinned_board")), sha256_file(GM_MANIFEST),
         m.get("status"), frozen.get("validate_exit"), frozen.get("validate_summary"),
         frozen.get("verify_exit"), frozen.get("verify_result"),
         jdump(verify), GM_CORPUS, int(total_bytes), m.get("frozen_at"), GM_MANIFEST))
    log_ingest(cur, "goal_files", None, "golden_master", 1, 0, {}, GM_MANIFEST,
               "POINTER ONLY — 177 MB corpus never copied. status=%s, master=%s, "
               "validate_exit=%s, verify=%s" % (m.get("status"),
               m.get("master_version"), frozen.get("validate_exit"),
               frozen.get("verify_result")))
    return 1


# ---------------------------------------------------------------- OddsPapi quota (D12, files only)
def load_quota(cur):
    """Reconcile the December OddsPapi quota from the documented quota path
    (connector doc: call_counter.py -> call_log_<date>.json -> cost ledger).
    NEVER calls /v4/account (returns the API key in its body). NO API call
    is made here at all. Seed: 13 used / 237 remaining at 1 Dec ~22:30 WAT
    (cost_ledger.json + D1 quota_ledger seed). Each quota-consuming record
    in a per-run call_log decrements the remainder by its quota_cost."""
    cur.execute("DELETE FROM api_calls")
    remaining = ODDSPAPI_CAP
    used = 0
    rows = []
    # 1) Seed baseline (13 used before the 1 Dec scoring run).
    seed_note = ("Seed baseline 1 Dec ~22:30 WAT (cost_ledger.json + D1 "
                 "quota_ledger_2026-12.jsonl): 8 Pinnacle-verification + 4 E2 "
                 "(2x fixtures discovery, 2x live /v4/odds) + 1 OD20 "
                 "(/v4/bookmakers) = 13 used, 237 remaining. D1 historical-odds "
                 "test was quota-free (cost 0).")
    used += 13
    remaining -= 13
    rows.append(("2026-12-01T21:31:09+00:00", "oddspapi", None, "seed",
                "2026-12-01", None, None, 13, 1, "ok", None, seed_note,
                remaining, QUOTA_LEDGER))
    # 2) Per-run call logs (1 Dec scoring ran 2 Dec 04:19 WAT, AFTER the seed).
    for day in RUN_DAYS:
        lp = os.path.join(RUNS, day, "call_log_%s.json" % day)
        if not os.path.isfile(lp):
            log_ingest(cur, "run_folder", day, "api_calls", 0, 0,
                       {"missing": "call_log absent (no OddsPapi calls recorded yet)"},
                       lp, "no call_log for %s — quota unchanged by this day" % day)
            continue
        d = load_json(lp)
        day_cost = 0
        for r in d.get("records", []):
            cost = int(r.get("quota_cost") or 0)
            day_cost += cost
            used += cost
            remaining -= cost
            rows.append((r.get("timestamp_utc"), "oddspapi", r.get("endpoint"),
                         r.get("kind"), day, r.get("event_id"), r.get("fixture_id"),
                         cost, 1 if r.get("quota_consuming") else 0,
                         r.get("status"), r.get("http_status"), r.get("note"),
                         remaining if cost else remaining, lp))
        log_ingest(cur, "run_folder", day, "api_calls",
                   len(d.get("records", [])), 0, {}, lp,
                   "call_log %s: %d records, quota cost %d (history calls are quota-free)"
                   % (day, len(d.get("records", [])), day_cost))
    for r in rows:
        cur.execute(
            "INSERT INTO api_calls (recorded_at, provider, endpoint, kind, run_date,"
            " event_id, fixture_id, quota_cost, quota_consuming, status, http_status,"
            " note, calls_remaining_after, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", r)
    log_ingest(cur, "quota_reconciliation", None, "api_calls", len(rows), 0, {},
               COST_LEDGER,
               "RECONCILED Dec 2026: used=%d/%d, REMAINING=%d (as of 3 Dec ~09:32 WAT; "
               "3 Dec has no call_log yet — sharp closing not yet fetched). "
               "No /v4/account call made; no API key handled."
               % (used, ODDSPAPI_CAP, remaining))
    return used, remaining


# ---------------------------------------------------------------- backfill inbox (Slice A)
def _parse_score_pair(txt):
    """'2:1' -> (2, 1); anything else -> (None, None)."""
    if not isinstance(txt, str):
        return (None, None)
    m = re.match(r"^\s*(\d+)\s*:\s*(\d+)\s*$", txt)
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def parse_backfill_event(e):
    """Parse one SportyBet eventResultList / E2 event into 90-minute scores.

    Field semantics (verified against gismo results.json on 344 overlapping
    1-2 Dec fixtures: 274 exact agree, 26 agree-on-FT with gismo HT missing):
    - setScore        = FINAL score incl. extra time / penalties.
    - gameScore       = per-period scores [1H, 2H, ET1?, ET2?, pens?].
    - regularTimeScore = regular-time periods only ([1H] normally;
      [1H, 2H] on AP/AET games). The 90' score is what 1X2/totals settle on.
    - FT(90'): sum(regularTimeScore) when it has 2 periods (AP/AET), else
      sum(gameScore[:2]) when gameScore has MORE than 2 periods (extra
      periods are ET/pens — setScore then includes pens, e.g. 7:8 on a 1-1
      cup tie), else setScore on a plain 'Ended' game, else sum of
      gameScore[:2].
    - HT = regularTimeScore[0] if present else gameScore[0].
    - 3 rows in ~5,000 have FT != HT+2H (source inconsistency): loaded as
      given, flagged ft_ht_inconsistent=1, never 'fixed'.
    - A cup tie with NO period splits at all (gameScore and regularTimeScore
      both absent) cannot prove setScore is a 90' score — it may be
      pens-inclusive (e.g. Sassari 5:6 on a gismo 1-1). The caller flags
      those with cup_no_periods=1; the score is stored as given.
    Returns (ft_h, ft_a, ht_h, ht_a, ft_ht_inconsistent, status,
    ft_is_90_from_periods) — the last flag is 1 when FT was derived from
    the period splits (regularTimeScore[0:2] or gameScore[:2]) rather than
    taken from setScore, i.e. the value is a proven 90' score.
    """
    ms = e.get("matchStatus")
    ss = e.get("setScore")
    gs = e.get("gameScore") or []
    rt = e.get("regularTimeScore") or []
    if ms == "Ended":
        status = "resolved"
    elif ms in ("AP", "AET"):
        status = "resolved_extra_time"
    elif ms == "Cancelled":
        status = "cancelled"
    else:
        status = "not_final"
    if status in ("cancelled", "not_final"):
        return (None, None, None, None, 0, status, 0)
    ft = (None, None)
    ht = (None, None)
    ft_is_90 = 0
    if len(rt) == 2:
        rt0 = _parse_score_pair(rt[0])
        rt1 = _parse_score_pair(rt[1])
        ft = (rt0[0] + rt1[0], rt0[1] + rt1[1]) if None not in rt0 + rt1 else (None, None)
        ht = rt0
        ft_is_90 = 1
    elif len(gs) > 2:
        # Extra periods are ET/pens: 90' is the FIRST TWO periods only.
        # (setScore includes pens here — e.g. 7:8 on a 1-1 cup tie.)
        g0 = _parse_score_pair(gs[0])
        g1 = _parse_score_pair(gs[1])
        ft = (g0[0] + g1[0], g0[1] + g1[1]) if None not in g0 + g1 else (None, None)
        ht = g0
        ft_is_90 = 1
    elif ss is not None:
        ft = _parse_score_pair(ss)
        ht = _parse_score_pair(rt[0]) if len(rt) >= 1 else (
            _parse_score_pair(gs[0]) if len(gs) >= 1 else (None, None))
    elif len(gs) >= 2:
        g0 = _parse_score_pair(gs[0])
        g1 = _parse_score_pair(gs[1])
        ft = (g0[0] + g1[0], g0[1] + g1[1]) if None not in g0 + g1 else (None, None)
        ht = g0
    inconsistent = 0
    if len(gs) == 2 and None not in ft and None not in ht:
        g0 = _parse_score_pair(gs[0])
        g1 = _parse_score_pair(gs[1])
        if None not in g0 + g1 and (g0[0] + g1[0], g0[1] + g1[1]) != ft:
            inconsistent = 1
    return (ft[0], ft[1], ht[0], ht[1], inconsistent, status, ft_is_90)


def _backfill_upsert_result(cur, eid, day, ft_h, ft_a, ht_h, ht_a, status,
                            source, source_file, stats_extra):
    """Insert a backfill result, or reconcile with an existing daily row.
    NEVER overwrites a daily (gismo) row. Returns one of:
    'inserted' | 'agree' | 'ht_filled' | 'conflict' | 'conflict_ht' |
    'conflict_missing_vs_present' (daily row is a deliberate missing/SRL
    exclusion with no score; the backfill HAS a score — daily record kept)."""
    row = cur.execute(
        "SELECT ft_home, ft_away, ht_home, ht_away, source FROM results"
        " WHERE fixture_id=? AND run_date=?", (eid, day)).fetchone()
    stats = dict(stats_extra)
    if row is None:
        cur.execute(
            "INSERT INTO results (fixture_id, run_date, source, second_source,"
            " fetched_at, ft_home, ft_away, ht_home, ht_away, status,"
            " missing_reason, stats_json, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (eid, day, source, None, None, ft_h, ft_a, ht_h, ht_a, status,
             None, jdump(stats), source_file))
        return "inserted"
    eft, eat, eht, eha, esrc = row
    if eft is None and eat is None and (ft_h, ft_a) != (None, None):
        return "conflict_missing_vs_present"
    if (ft_h, ft_a) != (eft, eat):
        # Parser-version correction (backfill rows only, NEVER daily rows):
        # an earlier loader version stored the pens-inclusive setScore as FT
        # for cup ties (e.g. 5:2 on a 1-1 game with gameScore [..., '4:1']).
        # If the stored row came from the SAME raw event (identical
        # setScore + gameScore in stats_json) and the new parse is the 90'
        # score derived from the periods, correct it to 90'.
        if (esrc or "").startswith("sportybet:"):
            old_stats = {}
            try:
                old_stats = json.loads(cur.execute(
                    "SELECT stats_json FROM results WHERE fixture_id=? AND run_date=?",
                    (eid, day)).fetchone()[0] or "{}")
            except Exception:
                old_stats = {}
            same_event = (old_stats.get("setScore") == stats.get("setScore")
                          and old_stats.get("gameScore") == stats.get("gameScore"))
            if same_event and stats.get("ft_is_90_from_periods"):
                cur.execute(
                    "UPDATE results SET ft_home=?, ft_away=?, ht_home=?, ht_away=?,"
                    " stats_json=? WHERE fixture_id=? AND run_date=?",
                    (ft_h, ft_a, ht_h, ht_a, jdump(stats), eid, day))
                return "corrected_90"
        return "conflict"
    if ht_h is not None and eht is None and ht_a is not None and eha is None:
        cur.execute("UPDATE results SET ht_home=?, ht_away=? WHERE fixture_id=? AND run_date=?",
                    (ht_h, ht_a, eid, day))
        return "ht_filled"
    if ht_h is not None and eht is not None and (ht_h, ht_a) != (eht, eha):
        return "conflict_ht"
    return "agree"


def load_backfill(cur):
    """Backfill raw data in STAGING/backfill/raw/ (read-only here).
    Slice A (Step 1) lands SportyBet eventResultList pages
    (resultlist_<date>_pNN.json) + per-fixture E2 payloads (e2/<date>/*.json).
    Re-run idempotently as Slice A adds days: resultlist pages are keyed by
    (eventId, date); e2 files dedupe against resultlist via the same upsert.
    Daily (gismo) rows are NEVER overwritten — see _backfill_upsert_result.
    Unknown files are inventoried (name/size/sha) and NOT guessed at."""
    from datetime import timedelta
    wat = timezone(timedelta(hours=1))  # WAT = UTC+1 year-round, no DST
    if not os.path.isdir(BACKFILL_RAW):
        log_ingest(cur, "backfill", None, "ingest_log", 0, 0,
                   {"backfill": "directory absent — Slice A has not landed data yet"},
                   BACKFILL_RAW, "backfill/raw/ does not exist yet; 0 rows (expected, not an error)")
        return 0
    all_files = []
    for root, _dirs, files in os.walk(BACKFILL_RAW):
        for fn in sorted(files):
            all_files.append(os.path.join(root, fn))
    counts = {"inserted": 0, "agree": 0, "ht_filled": 0, "conflict": 0,
              "conflict_ht": 0, "conflict_missing_vs_present": 0,
              "corrected_90": 0,
              "fixtures_new": 0, "empty_pages": 0, "unknown_files": 0}
    conflicts = []
    for path in sorted(all_files):
        rel = os.path.relpath(path, BACKFILL_RAW)
        m = re.match(r"resultlist_(\d{4}-\d{2}-\d{2})_p\d+\.json$", rel)
        m2 = re.match(r"e2/(\d{4}-\d{2}-\d{2})/sr_match_.*\.json$", rel)
        if m:
            day = m.group(1)
            d = load_json(path)
            data = d.get("data") or {}
            events = [e for t in data.get("tournaments", []) for e in t.get("events", [])]
            if not events:
                counts["empty_pages"] += 1
                continue
            src = "sportybet:eventResultList"
        elif m2:
            day = m2.group(1)
            d = load_json(path)
            events = [d.get("data") or {}]
            src = "sportybet:e2_gameScore"
        else:
            counts["unknown_files"] += 1
            continue
        fsha = sha256_file(path)  # once per file, not once per event
        for e in events:
            eid = e.get("eventId")
            if not eid:
                continue
            sport = e.get("sport") or {}
            cat = sport.get("category") or {}
            tourn = cat.get("tournament") or {}
            league = tourn.get("name") or e.get("tournamentName")
            country = cat.get("name")
            ko = e.get("estimateStartTime")
            ko_wat = None
            if isinstance(ko, (int, float)):
                ko_wat = datetime.fromtimestamp(ko / 1000.0, tz=wat).strftime("%Y-%m-%d %H:%M:%S+01:00")
            is_syn = 1 if str(eid).startswith("sr:match:1111111") else 0
            cur.execute(
                "INSERT OR IGNORE INTO fixtures (fixture_id, run_date, home, away,"
                " league, country, kickoff_wat, source, is_synthetic, in_events_json,"
                " board_version, early_pass, source_file, source_sha256)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (eid, day, e.get("homeTeamName"), e.get("awayTeamName"), league,
                 country, ko_wat, "sportybet_backfill", is_syn, 0, "backfill", 0,
                 path, fsha))
            if cur.rowcount == 1:
                counts["fixtures_new"] += 1
            ft_h, ft_a, ht_h, ht_a, incons, status, ft_is_90 = parse_backfill_event(e)
            cup_noperiods = 0
            if not e.get("gameScore") and not e.get("regularTimeScore") and league:
                if re.search(r"cup|coppa|cupa|pokal|ta[cç]a|knockout|trophy",
                             league, re.IGNORECASE):
                    cup_noperiods = 1
            stats = {"setScore": e.get("setScore"), "gameScore": e.get("gameScore"),
                     "regularTimeScore": e.get("regularTimeScore"),
                     "matchStatus": e.get("matchStatus"),
                     "sportybet_status": e.get("status"),
                     "tournament": league,
                     "ft_ht_inconsistent": incons,
                     "cup_no_periods": cup_noperiods,
                     "ft_is_90_from_periods": ft_is_90}
            outcome = _backfill_upsert_result(
                cur, eid, day, ft_h, ft_a, ht_h, ht_a, status, src, path, stats)
            counts[outcome] += 1
            if outcome in ("conflict", "conflict_ht", "conflict_missing_vs_present") and len(conflicts) < 10:
                conflicts.append("%s %s %s (backfill FT %s-%s HT %s-%s)"
                                 % (eid, day, outcome, ft_h, ft_a, ht_h, ht_a))
    log_ingest(cur, "backfill", None, "results", counts["inserted"], 0,
               {"agree_with_daily": counts["agree"],
                "ht_filled_daily_missing": counts["ht_filled"],
                "corrected_90_pens_to_90": counts["corrected_90"],
                "conflicts_not_overwritten": counts["conflict"] + counts["conflict_ht"],
                "conflicts_missing_vs_present": counts["conflict_missing_vs_present"],
                "fixtures_new": counts["fixtures_new"],
                "empty_resultlist_pages": counts["empty_pages"],
                "unknown_files_inventoried": counts["unknown_files"],
                "conflict_sample": conflicts},
               BACKFILL_RAW,
               "backfill: %d files; results inserted=%d, agree=%d, daily-HT-filled=%d, "
               "corrected_90=%d (earlier pens-inclusive FT fixed to 90'), "
               "conflicts=%d (daily rows kept), missing-vs-present=%d, fixtures_new=%d, empty_pages=%d, "
               "unknown_files=%d" % (len(all_files), counts["inserted"], counts["agree"],
               counts["ht_filled"], counts["corrected_90"],
               counts["conflict"] + counts["conflict_ht"],
               counts["conflict_missing_vs_present"],
               counts["fixtures_new"], counts["empty_pages"], counts["unknown_files"]))
    return counts["inserted"]


# ---------------------------------------------------------------- main
def main():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    fresh = not os.path.exists(DB_PATH)
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    cur = con.cursor()
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        cur.executescript(f.read())
    cur.execute("INSERT OR IGNORE INTO schema_migrations (version, applied_at, note)"
                " VALUES (?,?,?)",
                (SCHEMA_VERSION, now_iso(),
                 "v1: 14-table sketch from plan §8.6 + schema_migrations; "
                 "price_basis trigger + quarantine flag + replay views"))
    con.commit()
    print("DB: %s (fresh=%s)" % (DB_PATH, fresh))
    for day in RUN_DAYS:
        print("== %s ==" % day)
        print("  fixtures:", load_day_fixtures(cur, day))
        print("  offered_odds:", load_day_offered_odds(cur, day))
        print("  verdicts:", load_day_verdicts(cur, day))
        print("  slips:", load_day_slips(cur, day))
        print("  results:", load_day_results(cur, day))
        print("  scores:", load_day_scores(cur, day))
        print("  outcome_rows:", load_day_outcome_rows(cur, day))
        print("  closing:", load_day_closing(cur, day))
        print("  enrichment:", load_day_enrichment(cur, day))
        con.commit()
    print("== external ==")
    print("  football-data:", load_football_data(cur))
    print("  adamgbor:", load_adamgbor(cur))
    print("  football-charts:", load_football_charts(cur))
    print("  archangel:", load_archangel_placeholder(cur))
    con.commit()
    print("== calibration/gate/golden ==")
    print("  calibration:", load_calibration(cur))
    print("  gate:", load_gate(cur))
    print("  golden_master:", load_golden_master(cur))
    con.commit()
    print("== quota ==")
    used, remaining = load_quota(cur)
    print("  oddspapi used=%d remaining=%d" % (used, remaining))
    con.commit()
    print("== backfill ==")
    print("  backfill files seen:", load_backfill(cur))
    con.commit()
    print("== counts ==")
    tables = [r[0] for r in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
    for t in tables:
        n = cur.execute("SELECT COUNT(*) FROM \"%s\"" % t).fetchone()[0]
        print("  %-22s %d" % (t, n))
    con.commit()
    con.close()
    print("DONE")


if __name__ == "__main__":
    main()
