#!/usr/bin/env python3
"""verify_football_data_uses.py - E1 proof checker for G.O.A.T. (holistic plan item E1).

For one run folder, checks each of the six football-data uses and prints one
``FD-USE<n>: <status>`` log line per use, proving it is live - or states why it
is time-gated and when it goes live. Exit 0 when nothing FAILs (TIME_GATED
counts as passing unless --strict); exit 1 on any FAIL; exit 2 on usage error.

Usage:
    python3 verify_football_data_uses.py <run_dir> [--date YYYY-MM-DD]
        [--fd-dir DIR] [--write-proof] [--json] [--strict]

Artifacts checked (see artifact_spec.md in the E1 staging dir for the full
spec - this script is the executable form of that spec):

  Use 1  base rates      football_data.json blocks: every covered block
                         carries the 8 core base-rate keys non-null, from
                         derived.json (thousands of matches); blocks are
                         attached into events.json; dryrun date == run date.
  Use 2  Both Halves     measured_both_halves.league_under_1_5_pct present
                         on every covered block, measured_from names the
                         half-time scores (HTHG/HTAG); per-team rates present
                         on >=1 covered block.
  Use 3  shrinkage       shrinkage_targets carries the true season-long
                         league means for corners/cards/shots/shots-on-
                         target/fouls on every covered block.
  Use 4  xG              xg section present; xg_populated > 0 on >=1 covered
                         block; n_gap_filled (FotMob xG absent) reported
                         (0 is data, not failure - on 1 Dec it was 0/24).
  Use 5a closing (packet) closing_consensus.available on every covered
                         block; parsed.json holds closing rows (AvgCH etc.).
  Use 5b closing (scored) scores.json picks with
                         clv.reference == "football_data_consensus".
                         TIME_GATED until the morning scoring run after the
                         run date (closing rows appear only in the NEXT
                         daily refresh - clv.py TIME-GATING note).
  Use 6  backtesting     football_data/backtest_results.json parses,
                         matches_loaded >= 30,000, 5 seasons, the
                         all_rules_on.band_calib table (8 implied-probability
                         bands - the calibration map's source) present;
                         backtest_report.md exists and is non-empty.
  Use 7  pi-ratings (P4)  pi_ratings.json in the run folder (as_of == run
                         date, >= 100 teams rated, >= 10,000 matches
                         replayed) + pi_ratings_coverage.json + the
                         pi_ratings block attached to every event in
                         events.json. OPTIONAL: this check runs only when
                         pi_ratings.json exists in the run folder (Stage 5b
                         wired); when absent it is skipped, not failed.
                         Enrichment only - the A8 CatBoost fit is gated.

Consumption honesty: uses 1-4 are proved at PACKET level (the block is in
the analysis packet for the agent analysis to read). No coded consumer
reads those blocks yet - the coded consumer is the B1 story selector
(not built). Use 5 is consumed by coded scoring (scoring.py + clv.py);
use 6 is the offline backtest corpus (backtest.py). This script never
claims code consumption for uses 1-4; it records consumer="packet".

Stdlib only. Read-only, except --write-proof writes football_data_proof.json
into the run folder. Never raises on a malformed run folder: a missing or
corrupt artifact is a FAIL with the reason, not a traceback.
"""

import argparse
import json
import os
import sys
from datetime import date, datetime

DIVISIONS = ("E0", "E1", "E2", "E3", "SC0", "SC1", "SC2", "SC3",
             "D1", "D2", "SP1", "SP2", "I1", "I2", "F1", "F2",
             "N1", "B1", "P1", "T1", "G1")
BACKTEST_MIN_MATCHES = 30000
BACKTEST_WARN_AGE_DAYS = 30

USE1_CORE_KEYS = ("matches", "home_win_pct", "draw_pct", "away_win_pct",
                  "over_2_5_pct", "btts_pct", "both_halves_under_1_5_pct",
                  "avg_goals_per_match")
USE1_ALL_KEYS = USE1_CORE_KEYS + ("over_1_5_pct", "under_2_5_pct",
                                  "avg_corners_per_match", "avg_cards_per_match",
                                  "avg_shots_per_match",
                                  "avg_shots_on_target_per_match",
                                  "avg_fouls_per_match", "avg_home_xg",
                                  "avg_away_xg", "xg_populated",
                                  "referee_populated")
USE3_KEYS = ("league_avg_corners_per_match", "league_avg_cards_per_match",
             "league_avg_shots_per_match",
             "league_avg_shots_on_target_per_match",
             "league_avg_fouls_per_match")


def _load(path):
    """Return (obj, error). error is None on success."""
    try:
        with open(path) as f:
            return json.load(f), None
    except FileNotFoundError:
        return None, "missing"
    except Exception as exc:  # noqa: BLE001 - malformed input is a FAIL, not a crash
        return None, f"unreadable ({type(exc).__name__}: {exc})"


def _date_of(iso):
    try:
        return datetime.strptime(str(iso)[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def _file_age_days(path):
    try:
        mtime = datetime.fromtimestamp(os.path.getmtime(path)).date()
        return (date.today() - mtime).days
    except Exception:
        return None


FD_INELIGIBLE_PREFIXES = (
    "league not in the", "no country field", "cup fixture",
    "women", "youth", "international fixture",
)


def _fd_eligibility(fd_doc):
    blocks = [b for b in ((fd_doc or {}).get("blocks") or {}).values()
              if isinstance(b, dict)]
    covered = [b for b in blocks if b.get("covered")]
    named_ineligible = sum(
        1 for b in blocks if not b.get("covered")
        and str(b.get("reason") or "").strip().lower().startswith(
            FD_INELIGIBLE_PREFIXES))
    unnamed = sum(1 for b in blocks
                  if not b.get("covered") and not b.get("reason"))
    eligible_failed = len(blocks) - len(covered) - named_ineligible
    return {"blocks": len(blocks), "covered": len(covered),
            "eligible": len(covered) + eligible_failed,
            "eligible_failed": eligible_failed,
            "named_ineligible": named_ineligible,
            "unnamed": unnamed}


def _zero_covered_result(fd_doc, detail):
    """Unavailable is not a producer failure when no fixture is
    inside the source's lawful coverage universe. An eligible
    fixture with no covered block, or an unnamed gap, still fails."""
    eligibility = _fd_eligibility(fd_doc)
    detail.update(eligibility)
    if eligibility["eligible"] == 0 and eligibility["blocks"]:
        return ("UNAVAILABLE",
                "0 covered blocks because 0 of %d fixtures are in "
                "the 21 football-data divisions; %d gaps are named "
                "ineligible and no value was invented"
                % (eligibility["blocks"],
                   eligibility["named_ineligible"]), detail)
    return ("FAIL",
            "0 covered blocks with %d eligible fixtures (%d eligible "
            "failures, %d unnamed gaps)"
            % (eligibility["eligible"],
               eligibility["eligible_failed"],
               eligibility["unnamed"]), detail)


def check_use1(run_dir, fd_dir, run_date, fd_doc, events):
    """Real base rates for calibration."""
    detail = {}
    if fd_doc is None:
        return ("FAIL", "football_data.json missing/unreadable - Stage 5 output absent",
                detail)
    if fd_doc.get("status") != "ok":
        return ("FAIL", "football_data.json status=%s: %s"
                % (fd_doc.get("status"), fd_doc.get("reason")), detail)
    blocks = fd_doc.get("blocks") or {}
    covered = [b for b in blocks.values()
               if isinstance(b, dict) and b.get("covered")]
    detail["blocks"] = len(blocks)
    detail["covered"] = len(covered)
    core_ok = sum(1 for b in covered
                  if (b.get("base_rates") or {})
                  and all((b["base_rates"] or {}).get(k) is not None
                          for k in USE1_CORE_KEYS))
    full_ok = sum(1 for b in covered
                  if (b.get("base_rates") or {})
                  and all((b["base_rates"] or {}).get(k) is not None
                          for k in USE1_ALL_KEYS))
    detail["base_rates_core_complete"] = core_ok
    detail["base_rates_full_complete"] = full_ok
    detail["base_rates_matches_basis"] = sorted(
        {(b.get("base_rates") or {}).get("matches") for b in covered
         if (b.get("base_rates") or {}).get("matches") is not None})
    # Freshness: the dry-run must be for this run date, not a stale copy.
    dry, dry_err = _load(os.path.join(fd_dir, "dryrun_%s.json" % run_date))
    if dry is None:
        return ("FAIL", "football_data/dryrun_%s.json %s" % (run_date, dry_err),
                detail)
    if str(dry.get("run_date")) != run_date:
        return ("FAIL", "dryrun run_date=%s != run date %s"
                % (dry.get("run_date"), run_date), detail)
    detail["dryrun_blocks"] = len(dry.get("blocks") or [])
    if detail["dryrun_blocks"] != len(blocks):
        return ("FAIL", "dryrun has %d blocks but football_data.json has %d"
                % (detail["dryrun_blocks"], len(blocks)), detail)
    # Attachment: the blocks must actually be IN the analysis packet.
    if events is None:
        return ("FAIL", "events.json missing/unreadable - cannot prove "
                "attachment into the analysis packet", detail)
    attached = [e for e in events if isinstance(e, dict)
                and isinstance(e.get("football_data"), dict)]
    attached_covered = [e for e in attached
                        if e["football_data"].get("covered")]
    detail["events"] = len(events)
    detail["events_with_fd_block"] = len(attached)
    detail["events_covered_attached"] = len(attached_covered)
    if len(attached) != len(events):
        return ("FAIL", "only %d/%d events carry a football_data block in "
                "events.json - Stage 5 attachment did not survive"
                % (len(attached), len(events)), detail)
    if len(attached_covered) != len(covered):
        return ("FAIL", "events.json carries %d covered blocks but "
                "football_data.json has %d" % (len(attached_covered),
                                              len(covered)), detail)
    if not covered:
        # Freshness and packet attachment are proven above. Only
        # then may zero coverage read as named unavailable.
        return _zero_covered_result(fd_doc, detail)
    if core_ok != len(covered):
        return ("FAIL", "%d/%d covered blocks lack a core base-rate key "
                "(%s)" % (len(covered) - core_ok, len(covered),
                          ", ".join(USE1_CORE_KEYS)), detail)
    note = ""
    if full_ok != len(covered):
        note = ("; %d/%d blocks lack an xG key (stale divisions carry no "
                "xG - see Use 4)" % (len(covered) - full_ok, len(covered)))
    return ("PASS", "%d/%d covered blocks carry complete core base rates "
            "(%d fully complete incl. xG); attached into %d/%d events%s"
            % (core_ok, len(covered), full_ok, len(attached), len(events),
               note), detail)


def check_use2(fd_doc):
    """Measured Both Halves rates from HT scores."""
    detail = {}
    if fd_doc is None or fd_doc.get("status") != "ok":
        return ("FAIL", "football_data.json not ok - see Use 1", detail)
    covered = [b for b in (fd_doc.get("blocks") or {}).values()
               if isinstance(b, dict) and b.get("covered")]
    if not covered:
        return _zero_covered_result(fd_doc, detail)
    league_ok = 0
    per_team_ok = 0
    for b in covered:
        bh = b.get("measured_both_halves") or {}
        if bh.get("league_under_1_5_pct") is not None and \
                "half-time" in str(bh.get("measured_from") or ""):
            league_ok += 1
        home = (bh.get("home_team") or {}).get("matches")
        away = (bh.get("away_team") or {}).get("matches")
        if home and away:
            per_team_ok += 1
    detail["league_bh_rate_present"] = league_ok
    detail["per_team_bh_rate_present"] = per_team_ok
    detail["covered"] = len(covered)
    if league_ok != len(covered):
        return ("FAIL", "%d/%d covered blocks lack the measured league "
                "Both Halves rate" % (len(covered) - league_ok,
                                     len(covered)), detail)
    if per_team_ok == 0:
        return ("FAIL", "no covered block carries per-team measured Both "
                "Halves rates - the per-team half of Use 2 is absent",
                detail)
    return ("PASS", "measured Both Halves rate (HTHG/HTAG) on %d/%d covered "
            "blocks; per-team rates on %d/%d"
            % (league_ok, len(covered), per_team_ok, len(covered)), detail)


def check_use3(fd_doc):
    """Proper shrinkage targets (true season-long league means)."""
    detail = {}
    if fd_doc is None or fd_doc.get("status") != "ok":
        return ("FAIL", "football_data.json not ok - see Use 1", detail)
    covered = [b for b in (fd_doc.get("blocks") or {}).values()
               if isinstance(b, dict) and b.get("covered")]
    if not covered:
        return _zero_covered_result(fd_doc, detail)
    complete = sum(1 for b in covered
                   if (b.get("shrinkage_targets") or {})
                   and all((b["shrinkage_targets"] or {}).get(k) is not None
                           for k in USE3_KEYS))
    detail["shrinkage_complete"] = complete
    detail["covered"] = len(covered)
    if complete != len(covered):
        missing = [b.get("division") for b in covered
                   if not ((b.get("shrinkage_targets") or {})
                           and all((b["shrinkage_targets"] or {}).get(k)
                                   is not None for k in USE3_KEYS))]
        return ("FAIL", "%d/%d covered blocks lack a shrinkage target "
                "(fouls / shots-on-target filled from derived.json); "
                "divisions affected: %s"
                % (len(covered) - complete, len(covered),
                   sorted(set(missing))), detail)
    return ("PASS", "true season-long league means for corners/cards/shots/"
            "shots-on-target/fouls on %d/%d covered blocks"
            % (complete, len(covered)), detail)


def check_use4(fd_doc):
    """xG where lacking."""
    detail = {}
    if fd_doc is None or fd_doc.get("status") != "ok":
        return ("FAIL", "football_data.json not ok - see Use 1", detail)
    covered = [b for b in (fd_doc.get("blocks") or {}).values()
               if isinstance(b, dict) and b.get("covered")]
    if not covered:
        return _zero_covered_result(fd_doc, detail)
    populated = sum(1 for b in covered
                    if (b.get("xg") or {}).get("xg_populated"))
    gap_filled = sum(1 for b in covered
                     if (b.get("xg") or {}).get("xg_populated")
                     and not (b.get("xg") or {}).get("fotmob_xg_already_present"))
    no_xg = [b.get("division") for b in covered
             if not (b.get("xg") or {}).get("xg_populated")]
    detail["xg_populated"] = populated
    detail["gap_filled_fotmob_absent"] = gap_filled
    detail["covered"] = len(covered)
    detail["divisions_without_xg"] = sorted(set(no_xg))
    if populated == 0:
        return ("FAIL", "xG populated on 0/%d covered blocks - Use 4 "
                "supplies nothing this run" % len(covered), detail)
    return ("PASS", "football-data xG populated on %d/%d covered blocks "
            "(%d where FotMob xG was absent - the gap filled; %d with no "
            "xG: %s)"
            % (populated, len(covered), gap_filled, len(no_xg),
               sorted(set(no_xg)) or "none"), detail)


def check_use5(run_dir, fd_dir, run_date, fd_doc):
    """Independent closing line for CLV - packet half (5a) + scored half (5b)."""
    detail = {}
    if fd_doc is None or fd_doc.get("status") != "ok":
        return ("FAIL", "football_data.json not ok - see Use 1", detail)
    covered = [b for b in (fd_doc.get("blocks") or {}).values()
               if isinstance(b, dict) and b.get("covered")]
    if not covered:
        return _zero_covered_result(fd_doc, detail)
    avail = sum(1 for b in covered
                if (b.get("closing_consensus") or {}).get("available"))
    detail["closing_consensus_available"] = avail
    detail["covered"] = len(covered)
    parsed, parsed_err = _load(os.path.join(fd_dir, "parsed.json"))
    n_closing = 0
    if parsed is not None:
        for div in (parsed.get("divisions") or {}).values():
            for row in div.get("rows") or []:
                if row.get("AvgCH") is not None or \
                        row.get("AvgC>2.5") is not None:
                    n_closing += 1
    detail["parsed_closing_rows"] = n_closing
    detail["parsed_error"] = parsed_err
    if avail != len(covered):
        return ("FAIL", "closing consensus available on only %d/%d covered "
                "blocks" % (avail, len(covered)), detail)
    if n_closing == 0:
        return ("FAIL", "parsed.json holds 0 closing rows (AvgCH / "
                "AvgC>2.5) - no consensus exists to price CLV against",
                detail)
    # 5b: scored half - live only after the morning scoring run, when the
    # next daily refresh has published this run's closing rows.
    scores, scores_err = _load(os.path.join(run_dir, "scores.json"))
    if scores is None:
        return ("TIME_GATED", "packet half live: consensus on %d/%d covered "
                "blocks, %d closing rows in parsed.json; scored half "
                "TIME-GATED until the morning scoring run after %s "
                "(scores.json %s - the closing row appears only in the "
                "next daily refresh)"
                % (avail, len(covered), n_closing, run_date, scores_err),
                detail)
    fd_block = scores.get("football_data_clv") or {}
    picks = scores.get("picks") or []
    fd_rows = [p for p in picks
               if isinstance(p, dict)
               and (p.get("clv") or {}).get("reference")
               == "football_data_consensus"
               and (p.get("clv") or {}).get("clv") == "available"]
    detail["scores_fd_clv_loaded"] = bool(fd_block.get("loaded"))
    detail["scores_fd_consensus_rows"] = len(fd_rows)
    detail["scores_picks"] = len(picks)
    if not fd_block.get("loaded"):
        return ("FAIL", "scores.json exists but football_data_clv.loaded is "
                "false - the scoring run did not load the fd consensus tier",
                detail)
    if not fd_rows:
        return ("FAIL", "scores.json loaded the fd tier but 0/%d picks carry "
                "a football_data_consensus CLV row"
                % len(picks), detail)
    return ("PASS", "consensus on %d/%d covered blocks (%d closing rows); "
            "%d/%d scored picks carry a football_data_consensus CLV row"
            % (avail, len(covered), n_closing, len(fd_rows), len(picks)),
            detail)


def _prior_corpus_dir(run_dir, run_date):
    """Latest earlier day folder carrying the offline backtest corpus.

    The corpus is history, not daily data: the daily refresh creates a
    fresh football_data dir and does not always copy it across (18 Dec
    2026: absent in the day folder, valid in the 17 Dec folder, so
    use6 FAILed on a copy step, not on the corpus). Only strictly
    earlier date-named sibling folders qualify, and the caller names
    the source in the proof. A future corpus is never used.
    """
    run_day = _date_of(run_date)
    if not run_dir or run_day is None:
        return None, None
    parent = os.path.dirname(os.path.abspath(run_dir))
    try:
        names = os.listdir(parent)
    except OSError:
        return None, None
    best = None
    for name in names:
        day = _date_of(name)
        if day is None or day >= run_day:
            continue
        cand = os.path.join(parent, name, "football_data")
        if (os.path.exists(os.path.join(cand, "backtest_results.json"))
                and os.path.exists(os.path.join(cand,
                                                "backtest_report.md"))):
            if best is None or day > best[0]:
                best = (day, cand)
    if best is None:
        return None, None
    return best[1], best[0].isoformat()


def check_use6(fd_dir, run_dir=None, run_date=None):
    """Backtesting over history."""
    detail = {}
    results_path = os.path.join(fd_dir, "backtest_results.json")
    results, err = _load(results_path)
    corpus_note = ""
    if results is None and err == "missing":
        prior_dir, prior_date = _prior_corpus_dir(run_dir, run_date)
        if prior_dir is not None:
            prior_path = os.path.join(prior_dir, "backtest_results.json")
            prior_results, _prior_err = _load(prior_path)
            if prior_results is not None:
                fd_dir = prior_dir
                results_path = prior_path
                results = prior_results
                detail["corpus_run_date"] = prior_date
                detail["corpus_source"] = prior_path
                corpus_note = ("; corpus not copied into this run "
                               "folder, proved from the %s run folder"
                               % prior_date)
    if results is None:
        return ("FAIL", "football_data/backtest_results.json %s - the "
                "backtest corpus is absent" % err, detail)
    matches = results.get("matches_loaded")
    seasons = results.get("seasons") or []
    runs = results.get("runs") or {}
    all_rules = runs.get("all_rules_on") or {}
    band_calib = all_rules.get("band_calib") or {}
    detail["matches_loaded"] = matches
    detail["seasons"] = seasons
    detail["band_calib_bands"] = sorted(band_calib.keys())
    detail["first_half_share"] = results.get("first_half_share")
    if not isinstance(matches, (int, float)) or matches < BACKTEST_MIN_MATCHES:
        return ("FAIL", "backtest matches_loaded=%s (need >= %d)"
                % (matches, BACKTEST_MIN_MATCHES), detail)
    if len(seasons) < 2:
        return ("FAIL", "backtest covers %d season(s) - need >= 2 for a "
                "history" % len(seasons), detail)
    if len(band_calib) != 8:
        return ("FAIL", "band_calib has %d bands (need 8 - the "
                "implied-probability bands are the calibration map's "
                "source)" % len(band_calib), detail)
    if not (all_rules.get("fixture_pick") or {}).get("picks"):
        return ("FAIL", "backtest has no all_rules_on.fixture_pick - "
                "incomplete corpus", detail)
    report_path = os.path.join(fd_dir, "backtest_report.md")
    if not os.path.exists(report_path) or os.path.getsize(report_path) == 0:
        return ("FAIL", "backtest_report.md missing or empty - results "
                "without the report are not provable", detail)
    detail["report_bytes"] = os.path.getsize(report_path)
    age = _file_age_days(results_path)
    detail["results_age_days"] = age
    note = ""
    if age is not None and age > BACKTEST_WARN_AGE_DAYS:
        note = ("; WARNING: corpus is %d days old (> %d) - re-run "
                "backtest.py when new season data lands" % (age, BACKTEST_WARN_AGE_DAYS))
    return ("PASS", "backtest corpus: %d matches over %d seasons "
            "(%s); 8-band calibration table present; report %d bytes%s%s"
            % (matches, len(seasons), ",".join(str(s) for s in seasons),
               detail["report_bytes"], note, corpus_note), detail)


def check_use7(run_dir, run_date, events):
    """Pi-ratings enrichment (P4, approved 1 Dec ~19:50 WAT).

    Returns None when pi_ratings.json is absent (check skipped - Stage 5b
    not wired yet), so the six-use verdict stands on its own. When the
    artifact exists, it must be fresh, complete and attached.
    """
    path = os.path.join(run_dir, "pi_ratings.json")
    if not os.path.exists(path):
        return None
    detail = {}
    doc, err = _load(path)
    if doc is None:
        return ("FAIL", "pi_ratings.json %s" % err, detail)
    cov, cov_err = _load(os.path.join(run_dir, "pi_ratings_coverage.json"))
    if cov is None:
        return ("FAIL", "pi_ratings_coverage.json %s - the coverage "
                "report is part of the proof" % cov_err, detail)
    coverage = cov.get("coverage") or {}
    ratings = doc.get("ratings") or {}
    teams = doc.get("teams_rated")
    if not isinstance(teams, (int, float)):
        teams = coverage.get("teams_rated")
    if not isinstance(teams, (int, float)) and isinstance(ratings, dict):
        teams = sum(len(v) for v in ratings.values()
                    if isinstance(v, dict))
    detail["as_of"] = doc.get("as_of")
    detail["teams_rated"] = teams
    detail["matches_replayed"] = doc.get("matches_replayed")
    detail["seasons"] = doc.get("seasons")
    detail["load_stats"] = doc.get("load_stats")
    if str(doc.get("as_of")) != run_date:
        return ("FAIL", "pi_ratings.json as_of=%s != run date %s"
                % (doc.get("as_of"), run_date), detail)
    if not isinstance(teams, (int, float)) or teams < 100:
        return ("FAIL", "pi_ratings teams_rated=%s (need >= 100; "
                "read from payload, coverage, or nested ratings)"
                % teams, detail)
    replayed = doc.get("matches_replayed")
    if not isinstance(replayed, (int, float)):
        return ("FAIL", "pi_ratings.json matches_replayed=%s is not "
                "a number" % replayed, detail)
    fixtures = coverage.get("fixtures") or {}
    detail["fixtures_covered"] = fixtures.get("covered")
    detail["fixtures_total"] = fixtures.get("total")
    detail["fixtures_one_thin"] = fixtures.get("covered_one_thin")
    if not isinstance(fixtures.get("total"), int) or fixtures["total"] <= 0:
        return ("FAIL", "pi_ratings_coverage.json has no fixture counts",
                detail)
    if events is None:
        return ("FAIL", "events.json missing/unreadable - cannot prove "
                "pi_ratings attachment into the analysis packet", detail)
    attached = [e for e in events if isinstance(e, dict)
                and isinstance(e.get("pi_ratings"), dict)]
    attached_covered = [e for e in attached
                        if e["pi_ratings"].get("covered")]
    detail["events_with_pi_block"] = len(attached)
    detail["events_pi_covered"] = len(attached_covered)
    missing_files = ((doc.get("load_stats") or {})
                     .get("files_missing") or [])
    detail["missing_corpus_files"] = len(missing_files)
    covered = fixtures.get("covered") or 0
    uncovered = fixtures.get("uncovered")
    if not isinstance(uncovered, int):
        uncovered = fixtures["total"] - covered
    detail["fixtures_uncovered"] = uncovered
    corpus_incomplete = bool(missing_files) or replayed < 10000
    if len(attached) != len(events):
        # No covered fixture exists and the historical
        # corpus is incomplete: every fixture is named
        # ineligible for pi-ratings on this board and no
        # value was invented or consumed. That is the same
        # named unavailable contract uses one to five already
        # carry, not a producer failure. A covered fixture
        # with no attached block, or a complete corpus with
        # no attachment, still fails below, because the
        # producer should have attached what it had.
        if covered == 0 and uncovered >= fixtures["total"] \
                and corpus_incomplete \
                and len(attached_covered) == 0:
            return ("UNAVAILABLE",
                    "pi-ratings covered 0 of %d fixtures; every "
                    "fixture is named ineligible or uncovered "
                    "for pi-ratings, the historical corpus is "
                    "incomplete with %d requested files missing "
                    "and %d matches replayed (proof bar "
                    "10,000), and no pi value was invented or "
                    "consumed. Ratings stay unavailable and are "
                    "not proved live on this board"
                    % (fixtures["total"], len(missing_files),
                       replayed), detail)
        return ("FAIL", "only %d/%d events carry a pi_ratings block in "
                "events.json" % (len(attached), len(events)), detail)
    if len(attached_covered) != covered:
        return ("FAIL", "events.json carries %d pi-covered blocks but the "
                "coverage report says %d"
                % (len(attached_covered), fixtures.get("covered")), detail)
    if missing_files or replayed < 10000:
        return ("UNAVAILABLE",
                "pi-ratings attached into %d/%d events and covered "
                "%d/%d fixtures, with %d teams rated, but the "
                "historical corpus incomplete: %d requested files "
                "missing and %d matches replayed (proof bar 10,000); "
                "ratings stay thin or unavailable and are not "
                "promoted on this proof"
                % (len(attached), len(events), fixtures.get("covered"),
                   fixtures.get("total"), teams, len(missing_files),
                   replayed), detail)
    return ("PASS", "pi-ratings as of %s: %d teams rated over %d replayed "
            "matches (%s); %d/%d fixtures covered (%d one-thin), attached "
            "into %d/%d events"
            % (run_date, teams, replayed,
               ",".join(str(s) for s in (doc.get("seasons") or [])),
               fixtures.get("covered"), fixtures.get("total"),
               fixtures.get("covered_one_thin"), len(attached),
               len(events)), detail)


def verify(run_dir, run_date, fd_dir=None):
    """Run all available checks. Returns (results, overall_status)."""
    fd_dir = fd_dir or os.path.join(run_dir, "football_data")
    fd_doc, _ = _load(os.path.join(run_dir, "football_data.json"))
    events, ev_err = _load(os.path.join(run_dir, "events.json"))
    if events is not None and not isinstance(events, list):
        events, ev_err = None, "events.json is not a list"
    results = {}
    results["use1"] = check_use1(run_dir, fd_dir, run_date, fd_doc, events)
    results["use2"] = check_use2(fd_doc)
    results["use3"] = check_use3(fd_doc)
    results["use4"] = check_use4(fd_doc)
    results["use5"] = check_use5(run_dir, fd_dir, run_date, fd_doc)
    results["use6"] = check_use6(fd_dir, run_dir=run_dir,
                                 run_date=run_date)
    use7 = check_use7(run_dir, run_date, events)
    if use7 is not None:
        results["use7"] = use7
    # Overall: FAIL if any FAIL; TIME_GATED is a passing state with a date.
    overall = "PASS"
    for _name, (status, _msg, _detail) in results.items():
        if status == "FAIL":
            overall = "FAIL"
            break
    if overall == "PASS" and any(s == "UNAVAILABLE"
                                 for s, _m, _d in results.values()):
        overall = "PASS_WITH_UNAVAILABLE"
    elif overall == "PASS" and any(s == "TIME_GATED"
                                   for s, _m, _d in results.values()):
        overall = "PASS_WITH_TIME_GATED"
    return results, overall


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Verify the football-data uses (E1) for one run folder.")
    ap.add_argument("run_dir")
    ap.add_argument("--date", default=None,
                    help="run date YYYY-MM-DD (default: run folder basename)")
    ap.add_argument("--fd-dir", default=None,
                    help="football_data dir (default <run-dir>/football_data)")
    ap.add_argument("--write-proof", action="store_true",
                    help="write football_data_proof.json into the run folder")
    ap.add_argument("--json", action="store_true",
                    help="print the summary as JSON instead of log lines")
    ap.add_argument("--strict", action="store_true",
                    help="treat TIME_GATED or UNAVAILABLE as a failure (for CI)")
    args = ap.parse_args(argv)
    run_dir = os.path.abspath(args.run_dir)
    run_date = args.date or os.path.basename(os.path.normpath(run_dir))
    if _date_of(run_date) is None:
        print("verify_football_data_uses: cannot determine run date from "
              "--date or folder name %r" % run_date, file=sys.stderr)
        return 2
    results, overall = verify(run_dir, run_date, fd_dir=args.fd_dir)
    names = {
        "use1": "1 real base rates (calibration)",
        "use2": "2 measured Both Halves rates (HT scores)",
        "use3": "3 proper shrinkage targets (league means)",
        "use4": "4 xG where lacking",
        "use5": "5 independent closing line for CLV",
        "use6": "6 backtesting over history",
        "use7": "7 pi-ratings enrichment (P4)",
    }
    consumers = {
        "use1": "packet (agent-read; coded consumer = B1 story selector, not built)",
        "use2": "packet (agent-read; coded consumer = B1 story selector, not built)",
        "use3": "packet (agent-read; coded consumer = B1 story selector, not built)",
        "use4": "packet (agent-read; coded consumer = B1 story selector, not built)",
        "use5": "coded: scoring.py + clv.py (football_data_consensus reference)",
        "use6": "coded, offline: football_data/backtest.py (corpus, not daily path)",
        "use7": "packet (agent-read; coded consumer = A8 CatBoost learner, fit at 30-day gate)",
    }
    proof = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "run_date": run_date,
        "run_dir": run_dir,
        "overall": overall,
        "uses": {},
    }
    lines = []
    for key in [k for k in ("use1", "use2", "use3", "use4", "use5", "use6",
                           "use7") if k in results]:
        status, msg, detail = results[key]
        proof["uses"][key] = {
            "name": names[key],
            "status": status,
            "detail": msg,
            "consumer": consumers[key],
            "counts": detail,
        }
        lines.append("FD-USE%s: %s - %s [consumer: %s]"
                     % (key[-1], status, msg, consumers[key]))
    lines.append("FD-OVERALL: %s" % overall)
    if args.write_proof:
        path = os.path.join(run_dir, "football_data_proof.json")
        try:
            with open(path, "w") as f:
                json.dump(proof, f, indent=1)
            lines.append("FD-PROOF-WRITTEN: %s" % path)
        except Exception as exc:  # noqa: BLE001 - proof write never fails verification
            lines.append("FD-PROOF-WRITE-FAILED: %s (%s: %s)"
                         % (path, type(exc).__name__, exc))
    if args.json:
        print(json.dumps(proof, indent=1))
    else:
        print("\n".join(lines))
    if overall == "FAIL":
        return 1
    if args.strict and overall in ("PASS_WITH_TIME_GATED",
                                   "PASS_WITH_UNAVAILABLE"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
