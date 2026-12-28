#!/usr/bin/env python3
"""football-data wiring module for GOAT AI (ORACLE import item 4).

Runs football_data/refresh.py for a run date (subprocess, with a timeout),
loads the dry-run blocks + derived tables + parsed rows, and returns the
per-fixture football-data block for each fixture's analysis packet:
``{eventId: football_data_block}`` plus a coverage summary.

COVERAGE HONESTY (read before trusting a block): on 1 Dec 2026 the
corpus covered 26/180 fixtures (14.4%) — E2 12, E3 11, SC1 2, E0 1.
Cups, U21/U23, women's and international fixtures are NEVER covered:
football-data.co.uk carries 21 European league divisions only
(E0 E1 E2 E3 SC0 SC1 SC2 SC3 D1 D2 SP1 SP2 I1 I2 F1 F2 N1 B1 P1 T1 G1 —
there is no 22nd division). A Saturday is several times higher than a
Tuesday because the covered divisions play weekly, usually Saturday.
Football-data is ENRICHMENT ONLY for covered leagues, never a
replacement for Bookie / Sportradar / FotMob, and never a source of
fixtures. Cost zero, no key, ~5 min/day of pipeline time (21 CSV
downloads + derive + dry-run).

WHAT THE PACKET BLOCK CONTAINS — the four uses (built 1 Dec 2026,
first live use the 2 Dec run)
---------------------------------------------------------------
The raw refresh.py dry-run block is reorganised (never thinned) into a
canonical packet block with explicit sections, so analysis code consumes
named tables instead of refresh.py internals:

Use 1 — REAL BASE RATES for calibration (entries 8 + 4).
  ``base_rates``: true league base rates over thousands of matches from
  derived.json — home/draw/away, Over 1.5/2.5, Under 2.5, BTTS, Both
  Halves, average goals/corners/cards/shots/shots-on-target/fouls,
  average home/away xG — with the matches basis. This is the long-run
  anchor for the calibration loop: small-sample team rates shrink toward
  these numbers, not toward a coin flip.
Use 2 — MEASURED BOTH HALVES rates (entry 6 halves cross-check).
  ``measured_both_halves``: Both Halves Under 1.5 rates computed from
  ACTUAL half-time scores (HTHG/HTAG) in parsed.json — league rate plus
  a PER-TEAM rate for each side (a team's own matches where first-half
  total <= 1 AND second-half total <= 1), each with its matches basis.
  This replaces inferred rates (the old 50/50 halves split) and feeds
  the Win Either Half / Both Halves cross-checks.
Use 3 — PROPER SHRINKAGE TARGETS.
  ``shrinkage_targets``: the small-sample rule's "league mean" for
  corners, cards, shots, shots on target AND fouls — the true
  season-long league means from derived.json, plus the league Over 2.5 /
  BTTS / Both Halves rates. The raw dry-run block omits fouls and
  shots-on-target from its shrinkage targets; the loader fills them
  from derived.json. A rate with no league mean behind it is not shrunk.
Use 4 — xG WHERE LACKING.
  ``xg``: HxG/AxG season rates (home/away, for/against) for every
  covered division, plus the league average home/away xG and the
  xg_populated count. Without it, GOAT AI's xG coverage is 26.7%;
  football-data xG fills the gap where FotMob has none (flagged per
  fixture by ``fotmob_xg_already_present``).

STALENESS (3-day threshold, from refresh.py/coverage.json): a division
file is fresh if its latest Date is within 3 days of the run date.
Stale divisions are flagged on every block (``stale: true``,
``data_through``, ``stale_warning``) and are NEVER treated as fresh —
the analysis must down-weight or flag thin-data on stale-division
fixtures. On 1 Dec: SC1/SC2/SC3 (10 days) and F2 (8 days) were stale.

TEAM-NAME MAPPING: football-data names are heavily abbreviated
("Peterboro", "Sheffield Weds"); the mapping in team_mapping.json is
deterministic (normalisation + curated alias table). Anything that does
not match exactly is logged as unmapped and NEVER guessed — an unmapped
team gets team rates ``None`` with ``mapped: false``, not a neighbour's
rates. (21 divisions, not 22 — the "22 divisions" string that appears
in refresh.py's own output is a pre-existing upstream wording error;
this loader normalises it to 21 in packet blocks.)

DESIGN RULE: this module NEVER fails the run. Any failure (refresh.py
missing, download failure, timeout, malformed output, missing dry-run
file) is caught and returned as ``football_data: not_available`` with a
reason; the caller logs it and continues with the v1/v2 enrichment
outputs standing. A fixture with no football-data block is simply
"not covered" — never guessed, never back-filled from another source.

The module itself lives beside acquire.py in each run folder (same
convention as enrich_v2.py). The refresh script that runs is
football_data_refresh.py BESIDE this loader (live-synced with the
engine); <run_dir>/football_data/refresh.py is only a fallback.
14 Dec 2026 lesson: the run-folder refresh.py was chain-copied from
the 1 Dec corpus and never updated, so merged refresh fixes
(division-aware team mapping, out-of-season divisions,
--force-download) never ran live while repo/live copies looked
current — 105 of 251 covered picks (1-13 Dec) carried no
football_data_name. Preferring the beside-loader copy closes that
drift path; outputs still land in <run_dir>/football_data/.

Stdlib only.
"""

import json
import os
import stat
import subprocess
import sys
import tempfile
from datetime import date, datetime

REFRESH_TIMEOUT_SECONDS = 900  # refresh.py downloads 21 CSVs; 15 min cap
NOT_AVAILABLE = "not_available"
STALENESS_DAYS = 3  # a division file is fresh if <= 3 days old
DIVISION_COUNT = 21  # E0 E1 E2 E3 SC0 SC1 SC2 SC3 D1 D2 SP1 SP2 I1 I2 F1 F2 N1 B1 P1 T1 G1


def resolve_events_path(run_dir, events_path=None):
    """Slim fixtures.json wins over enriched events.json.

    The refresh reads only eventId, home, away, league and
    category_name. Whole-loading the enriched events file (775 MB
    on 19 Dec 2026) got the refresh killed (exit -9) and the
    HxG/AxG join joined 0 fixtures. An explicit path still wins
    unless it is the huge enriched file and a slim sibling exists.
    """
    slim = os.path.join(run_dir, "fixtures.json")
    if events_path:
        try:
            huge = os.path.getsize(events_path) > 50 * 1024 * 1024
        except OSError:
            huge = False
        if huge and os.path.exists(slim):
            return slim
        return events_path
    if os.path.exists(slim):
        return slim
    return os.path.join(run_dir, "events.json")


def _load_json_quiet(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None


def _not_available(reason, **extra):
    out = {"status": NOT_AVAILABLE,
           "reason": reason,
           "blocks": {},
           "coverage": None,
           "run_date": extra.pop("run_date", None)}
    out.update(extra)
    return out


def _parse_date(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None


def compute_team_both_halves(parsed, division, team_fd_name):
    """Measured per-team Both Halves Under 1.5 rate from parsed rows.

    A team's match counts as BHU15 when first-half total goals <= 1 AND
    second-half total goals <= 1, from the actual HTHG/HTAG/FTAG/FTHG
    columns. Returns {"under_1_5_pct", "under_1_5_no_pct", "matches"}
    or None when the team has no scored half-time rows (never guessed).
    """
    if not parsed or not team_fd_name:
        return None
    div = (parsed.get("divisions") or {}).get(division)
    if not div:
        return None
    n = 0
    hits = 0
    for r in div.get("rows", []):
        if r.get("HomeTeam") != team_fd_name and r.get("AwayTeam") != team_fd_name:
            continue
        hthg, htag = r.get("HTHG"), r.get("HTAG")
        fthg, ftag = r.get("FTHG"), r.get("FTAG")
        if None in (hthg, htag, fthg, ftag):
            continue
        n += 1
        first_half = hthg + htag
        second_half = (fthg - hthg) + (ftag - htag)
        if first_half <= 1 and second_half <= 1:
            hits += 1
    if n == 0:
        return None
    return {"under_1_5_pct": hits / n,
            "under_1_5_no_pct": 1.0 - hits / n,
            "matches": n}


def _normalise_reason(reason):
    """Fix the pre-existing upstream '22 divisions' wording to 21."""
    if not reason:
        return reason
    return reason.replace("22 divisions", "21 divisions").replace(
        "the 22 divisions", "the 21 divisions")


def build_packet_block(raw_block, derived=None, parsed=None, run_date=None):
    """Reorganise one raw dry-run block into the canonical packet block.

    ``raw_block``: one entry of dryrun_<date>.json ["blocks"].
    ``derived``: derived.json (league/team tables) — fills the Use 3
    shrinkage targets (fouls, shots on target) the raw block omits and
    backs the Use 1 base rates. ``parsed``: parsed.json — drives the
    per-team measured Both Halves rates (Use 2). ``run_date``:
    "YYYY-MM-DD", for the staleness day-count.

    Uncovered fixtures get {"covered": False, "reason": ...} — the
    reason is preserved (normalised to 21 divisions) and no rates are
    invented. Returns the packet block (never raises on a malformed
    block: missing sections become None with a note).
    """
    base = {"source": "football-data.co.uk",
            "covered": bool(raw_block.get("covered")),
            "division": raw_block.get("division"),
            "division_label": raw_block.get("division_label"),
            "stale": raw_block.get("stale"),
            "data_through": raw_block.get("data_through")}
    if not raw_block.get("covered"):
        base["reason"] = _normalise_reason(
            raw_block.get("reason") or "not covered by football-data")
        base["note"] = (
            "Football-data covers 21 European league divisions only "
            "(26/180 fixtures, 14.4%, on 1 Dec 2026). Cups, U21/U23, "
            "women's and internationals are never covered; the fixture "
            "is analysed from Bookie/Sportradar/FotMob alone.")
        return base

    div = raw_block.get("division")
    league_table = ((derived or {}).get("leagues") or {}).get(div) or {}
    raw_rates = raw_block.get("league_base_rates") or {}

    def pick(*names, default=None):
        for src in (league_table, raw_rates):
            for name in names:
                if src.get(name) is not None:
                    return src[name]
        return default

    # --- Use 1: real base rates (long-run calibration anchor) ---
    base["base_rates"] = {
        "matches": pick("matches"),
        "home_win_pct": pick("home_win_pct"),
        "draw_pct": pick("draw_pct"),
        "away_win_pct": pick("away_win_pct"),
        "over_1_5_pct": pick("over_1_5_pct"),
        "over_2_5_pct": pick("over_2_5_pct"),
        "under_2_5_pct": pick("under_2_5_pct"),
        "btts_pct": pick("btts_pct"),
        "both_halves_under_1_5_pct": pick("both_halves_under_1_5_pct"),
        "both_halves_under_1_5_no_pct": pick("both_halves_under_1_5_no_pct"),
        "avg_goals_per_match": pick("avg_goals_per_match"),
        "avg_corners_per_match": pick("avg_corners_per_match"),
        "avg_cards_per_match": pick("avg_cards_per_match"),
        "avg_shots_per_match": pick("avg_shots_per_match"),
        "avg_shots_on_target_per_match": pick("avg_shots_on_target_per_match"),
        "avg_fouls_per_match": pick("avg_fouls_per_match"),
        "avg_home_xg": pick("avg_home_xg"),
        "avg_away_xg": pick("avg_away_xg"),
        "xg_populated": pick("xg_populated"),
        "referee_populated": pick("referee_populated"),
    }

    # --- Use 2: measured Both Halves (league + per-team, from HTHG/HTAG) ---
    raw_bh = raw_block.get("both_halves") or {}
    home_fd = ((raw_block.get("home_team") or {}).get("football_data_name"))
    away_fd = ((raw_block.get("away_team") or {}).get("football_data_name"))
    base["measured_both_halves"] = {
        "league_under_1_5_pct": raw_bh.get("league_under_1_5_pct"),
        "league_under_1_5_no_pct": raw_bh.get("league_under_1_5_no_pct"),
        "matches_basis": raw_bh.get("matches_basis"),
        "measured_from": ("half-time goals (HTHG/HTAG) in this division — "
                          "measured, never inferred"),
        "home_team": compute_team_both_halves(parsed, div, home_fd),
        "away_team": compute_team_both_halves(parsed, div, away_fd),
    }

    # --- Use 3: proper shrinkage targets (true season-long league means) ---
    raw_shrink = raw_block.get("shrinkage_targets") or {}
    base["shrinkage_targets"] = {
        "league_avg_goals_per_match": pick("avg_goals_per_match"),
        "league_avg_corners_per_match": pick("avg_corners_per_match"),
        "league_avg_cards_per_match": pick("avg_cards_per_match"),
        "league_avg_shots_per_match": pick("avg_shots_per_match"),
        "league_avg_shots_on_target_per_match":
            pick("avg_shots_on_target_per_match"),
        "league_avg_fouls_per_match": pick("avg_fouls_per_match"),
        "league_over_2_5_pct": pick("over_2_5_pct"),
        "league_btts_pct": pick("btts_pct"),
        "league_both_halves_under_1_5_pct":
            pick("both_halves_under_1_5_pct"),
        "note": ("True season-long league means from derived.json "
                 "(Use 3). The raw dry-run block omits fouls and "
                 "shots-on-target; they are filled here from the "
                 "derived league table. A rate with no league mean "
                 "behind it is not shrunk."),
        "raw_block_values": raw_shrink,
    }

    # --- Use 4: xG where lacking ---
    raw_xg = raw_block.get("xg") or {}
    _xg_vals = [raw_xg.get(k) for k in (
        "home_season_xg_for", "away_season_xg_for")]
    _xg_both = all(v is not None for v in _xg_vals)
    _xg_any = any(v is not None for v in _xg_vals)
    base["xg"] = {
        "home_season_xg_for": raw_xg.get("home_season_xg_for"),
        "home_season_xg_against": raw_xg.get("home_season_xg_against"),
        "away_season_xg_for": raw_xg.get("away_season_xg_for"),
        "away_season_xg_against": raw_xg.get("away_season_xg_against"),
        "league_avg_home_xg": pick("avg_home_xg"),
        "league_avg_away_xg": pick("avg_away_xg"),
        "xg_populated": pick("xg_populated"),
        "fotmob_xg_already_present": raw_xg.get("fotmob_xg_already_present"),
        # D-26: provenance for the Use-4 xG. The HxG/AxG columns are
        # football-data's published (measured) xG — kind "real",
        # weight 1.0 — so a consumer can weigh them without guessing
        # where they came from. The weight itself is derived from the
        # kind by xg_provenance, never stored (it depends on the mode).
        # Truthful stamp: real only when both sides carry a value.
        # A covered division with no HxG/AxG columns (SC1/SC2/SC3/EC)
        # is kind none, share 0, never real-labelled empty xG.
        "xg_src": ("football-data" if _xg_both else "none"),
        "xg_kind": ("real" if _xg_both else "none"),
        "xg_share": (1.0 if _xg_both else
                     0.5 if _xg_any else 0.0),
        "note": raw_xg.get("note") or
                "football-data xG fills the gap where FotMob has none",
    }

    base["teams"] = {
        "home": raw_block.get("home_team"),
        "away": raw_block.get("away_team"),
    }
    base["closing_consensus"] = raw_block.get("closing_consensus")
    base["referee"] = raw_block.get("referee")

    # --- Staleness: flagged, never treated as fresh ---
    days_old = None
    if run_date and base.get("data_through"):
        rd = _parse_date(run_date)
        dt = _parse_date(base["data_through"])
        if rd and dt:
            days_old = (rd - dt).days
    base["days_old"] = days_old
    if base.get("stale"):
        base["stale_warning"] = (
            f"Division data is {days_old} days old (>{STALENESS_DAYS}-day "
            "threshold) — rates are NOT fresh. Down-weight or flag "
            "thin-data on this fixture; do not treat these rates as "
            "current form.")
    return base


def resolve_refresh_py(fd_dir, refresh_py=None, beside_dir=None):
    """Which refresh script to run.

    Explicit ``refresh_py`` wins (tests / callers pinning a script).
    Otherwise football_data_refresh.py beside this loader — the
    live-synced engine copy — beats <fd_dir>/refresh.py, which was
    chain-copied between run folders and went stale (14 Dec 2026:
    it predated division-aware mapping, so covered picks shipped
    unmapped while the repo copy was fixed). Falls back to
    <fd_dir>/refresh.py when no beside-loader copy exists.
    Returns the path (which may not exist; caller reports it)."""
    if refresh_py:
        return refresh_py
    beside = os.path.join(
        beside_dir or os.path.dirname(os.path.abspath(__file__)),
        "football_data_refresh.py")
    if os.path.exists(beside):
        return beside
    return os.path.join(fd_dir, "refresh.py")


def run_refresh(run_date, run_dir, fd_dir=None, timeout=REFRESH_TIMEOUT_SECONDS,
                events_path=None, force_download=True, refresh_py=None):
    """Run refresh.py for ``run_date`` and load its outputs.

    ``run_date``: "YYYY-MM-DD". ``run_dir``: the dated run folder
    (holds events.json). ``fd_dir``: the football-data module dir;
    defaults to <run_dir>/football_data. ``force_download``
    (default True — the pipeline must actually refresh: with the old
    False default, run folders copied forward day to day reported
    every CSV "cached" and the feed froze at 29 Nov-9 Dec 2026):
    pass --force-download to refresh.py — every division file is
    re-downloaded, and a failed or older replacement never overwrites
    the file it would replace (the refresh guarantees it and reports
    force_failed_downloads in coverage.json). Pass False only for a
    deliberate offline/cache-only run. Returns a dict with keys:
    status ("ok" | "not_available"), reason (on failure), blocks
    ({eventId: canonical PACKET block — see ``build_packet_block``}),
    coverage (summary dict), refresh_stdout_tail / refresh_stderr_tail
    (diagnostics).

    Never raises on a refresh failure — that is the whole point.
    """
    fd_dir = fd_dir or os.path.join(run_dir, "football_data")
    refresh_py = resolve_refresh_py(fd_dir, refresh_py=refresh_py)
    events_path = resolve_events_path(run_dir, events_path)
    if not os.path.exists(refresh_py):
        return _not_available(
            f"refresh script not found ({refresh_py}) — football-data "
            "module not present beside the loader or in this run "
            "folder; run continues without it.",
            run_date=run_date)
    cmd = [sys.executable, refresh_py, "--date", run_date,
           "--events", events_path, "--out", fd_dir]
    if force_download:
        cmd.append("--force-download")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        return _not_available(
            f"refresh.py timed out after {timeout}s — run continues "
            "without football-data.", run_date=run_date)
    except Exception as exc:  # noqa: BLE001 — never fail the run
        return _not_available(f"refresh.py could not run: {exc}",
                              run_date=run_date)
    stdout_tail = (proc.stdout or "")[-1500:]
    stderr_tail = (proc.stderr or "")[-1500:]
    if proc.returncode != 0:
        return _not_available(
            f"refresh.py exited {proc.returncode}: {stderr_tail or stdout_tail}",
            run_date=run_date, refresh_stdout_tail=stdout_tail,
            refresh_stderr_tail=stderr_tail)
    dryrun_path = os.path.join(fd_dir, f"dryrun_{run_date}.json")
    dry = _load_json_quiet(dryrun_path)
    if dry is None:
        return _not_available(
            f"refresh.py exited 0 but {dryrun_path} is missing or "
            "unreadable — run continues without football-data.",
            run_date=run_date, refresh_stdout_tail=stdout_tail)
    coverage = _load_json_quiet(os.path.join(fd_dir, "coverage.json"))
    derived = _load_json_quiet(os.path.join(fd_dir, "derived.json"))
    parsed = _load_json_quiet(os.path.join(fd_dir, "parsed.json"))
    blocks = {}
    for raw_block in dry.get("blocks", []):
        event_id = raw_block.get("eventId")
        if event_id:
            blocks[event_id] = build_packet_block(
                raw_block, derived=derived, parsed=parsed, run_date=run_date)
    cov_summary = None
    if coverage:
        cov_summary = {
            "fixtures": coverage.get("fixtures"),
            "covered": coverage.get("covered"),
            "coverage_pct": coverage.get("coverage_pct"),
            "by_division": coverage.get("by_division"),
            "stale_divisions": coverage.get("stale_divisions"),
            "failed_downloads": coverage.get("failed_downloads"),
            "force_download": coverage.get("force_download"),
            "force_failed_downloads":
                coverage.get("force_failed_downloads"),
            "divisions": DIVISION_COUNT,
        }
    return {"status": "ok",
            "reason": None,
            "blocks": blocks,
            "coverage": cov_summary,
            "run_date": run_date,
            "refresh_stdout_tail": stdout_tail}


def load_football_data(run_date, run_dir, fd_dir=None,
                       timeout=REFRESH_TIMEOUT_SECONDS,
                       force_download=True, refresh_py=None):
    """Entry point the pipeline calls. Same contract as ``run_refresh``
    (force-download on by default, so the daily run re-downloads the
    CSVs instead of reusing the copied-forward cache), with the
    guarantee that it never raises: any unexpected error becomes a
    not_available result."""
    try:
        return run_refresh(run_date, run_dir, fd_dir=fd_dir, timeout=timeout,
                           force_download=force_download,
                           refresh_py=refresh_py)
    except Exception as exc:  # noqa: BLE001 — never fail the run
        return _not_available(f"football-data loader failed: {exc}",
                              run_date=run_date)


def write_football_data_json(run_dir, result):
    """Write football_data.json into the run folder and return its path.

    Shape: {"generated_at", "run_date", "status", "reason", "coverage",
    "blocks": {eventId: packet block}}. Returns None (without raising)
    if the write fails; the caller logs and continues.
    """
    path = os.path.join(run_dir, "football_data.json")
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "run_date": result.get("run_date"),
        "status": result.get("status"),
        "reason": result.get("reason"),
        "coverage": result.get("coverage"),
        "blocks": result.get("blocks", {}),
    }
    try:
        with open(path, "w") as f:
            json.dump(payload, f)
        return path
    except Exception:
        return None


def _write_events_atomic(path, text):
    """Write events text to path through an exclusive temp inode.

    Inputs: target path and the exact text to store. Outputs: none.
    Failure behaviour: the temp is an exclusive mkstemp inode in the
    target folder, so a planted link at the old fixed temp name or
    at the target is never written through. Existing permission
    bits are preserved with special bits masked, a new file gets
    0o644, and a failed write removes only its own temp, keeps the
    old target, and re-raises. No folder is created, so a missing
    target folder raises as the old fixed name open did.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".football-data-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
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


def attach_to_events(run_dir, result):
    """Attach each fixture's packet block to its event in events.json.

    This is what puts the football-data block INTO the analysis packet:
    the analysis step reads events.json, so a block attached here is
    present wherever the packet goes. Uncovered fixtures get
    {"covered": False, "reason": ...} — never guessed. Writes events.json
    back atomically (temp file + os.replace). Returns
    (attached, covered) counts, or (0, 0) without raising if events.json
    is missing/unwritable — the standalone football_data.json still
    stands.
    """
    events_path = os.path.join(run_dir, "events.json")
    try:
        if os.path.getsize(events_path) > 50 * 1024 * 1024:
            # Whole-loading the enriched file risks the same kill
            # that zeroed the join. Blocks stand in
            # football_data.json, which the selector reads; the
            # in-event copy is skipped and said out loud.
            print("football_data_loader: attach_to_events: %s is "
                  "too large to whole-load; blocks stand in "
                  "football_data.json, in-event attach skipped"
                  % events_path, file=sys.stderr)
            return (0, 0)
    except OSError:
        pass
    events = _load_json_quiet(events_path)
    if not isinstance(events, list):
        # Build review H1/L8 (1 Dec 2026): the old silent (0, 0) hid a
        # full-/tmp write failure and failed the suite with no diagnostic.
        print("football_data_loader: attach_to_events: %s is missing or "
              "not a list; attached 0 blocks" % events_path,
              file=sys.stderr)
        return (0, 0)
    blocks = result.get("blocks", {}) if result.get("status") == "ok" else {}
    attached = 0
    covered = 0
    for ev in events:
        block = blocks.get(ev.get("eventId"))
        if block is None:
            block = {"source": "football-data.co.uk",
                     "covered": False,
                     "reason": ("no football-data block for this fixture "
                                "(loader status: "
                                f"{result.get('status')})")}
        ev["football_data"] = block
        attached += 1
        if block.get("covered"):
            covered += 1
    try:
        _write_events_atomic(events_path, json.dumps(events))
    except Exception as exc:
        print("football_data_loader: attach_to_events: could not write %s "
              "(%s: %s); attached 0 blocks — check disk space"
              % (events_path, type(exc).__name__, exc), file=sys.stderr)
        return (0, 0)
    return (attached, covered)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="Run the football-data refresh and write football_data.json.")
    ap.add_argument("--date", required=True)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--fd-dir", default=None)
    ap.add_argument("--timeout", type=int, default=REFRESH_TIMEOUT_SECONDS)
    ap.add_argument("--attach", action="store_true",
                    help="also attach blocks into events.json")
    ap.add_argument("--no-force-download", action="store_true",
                    help="cache-only run: do not re-download the CSVs "
                         "(default is to force-download)")
    args = ap.parse_args(argv)
    result = load_football_data(args.date, args.run_dir,
                                fd_dir=args.fd_dir, timeout=args.timeout,
                                force_download=not args.no_force_download)
    path = write_football_data_json(args.run_dir, result)
    attached = covered = None
    if args.attach:
        attached, covered = attach_to_events(args.run_dir, result)
    print(json.dumps({"status": result["status"],
                      "reason": result.get("reason"),
                      "blocks": len(result.get("blocks", {})),
                      "coverage": result.get("coverage"),
                      "written": path,
                      "attached_to_events": attached,
                      "covered_in_events": covered}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
