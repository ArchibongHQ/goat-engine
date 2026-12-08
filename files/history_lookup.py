#!/usr/bin/env python3
"""history_lookup.py — read-only history lookup for G.O.A.T. (F4a).

The daily analysis never queried the backfill database (verified 8 Dec
2026: zero hits in all 14 daily-path modules; only a comment at
``goat_scoring.py:122``). This module is the lookup it was missing:
given a fixture — (home team, away team, competition, kickoff) — it
returns per-fixture history features computed from ``goat_history.db``,
strictly point-in-time (history strictly before kickoff only).

Data-integrity gates (team-dossier Phase 0 design, §1A)
---------------------------------------------------------
(a) Competition filter: youth/reserve competitions are excluded from
    first-team history. Cup ties ARE first-team football (senior
    squads) and are kept; only youth/reserve/academy/women markers
    exclude. A fixture in an excluded competition gets no history
    features (``first_team_competition: False``) — it is never silently
    treated as having no history.
(b) Team-name normalisation: one canonical key per team. The base
    normaliser is reused from ``tier1_stakes`` (``normalize_team`` +
    ``expand_aliases`` + ``match_team``) — the fragments are NOT copied
    here a third time. The rss_news slug aliases are merged into the
    canonical alias table below (normalised-name space). An unmapped
    team is never silently matched to a similar name: ``match_team``
    returns None unless the match is exact or a unique token-subsequence
    (one-token matches must be distinctive, never a generic token).
    Unmapped teams are flagged ``team_unmapped: True`` in the output.

Competition join
----------------
The corpora do not share competition labels: ``external_matches``
carries football-data division codes (``E0``, ``SP1`` …) while daily
fixtures carry SportyBet league names (``Premier League`` …). There is
no label mapping table in the DB, so competition is resolved by TEAM
SET: a division is the fixture's competition when both teams' canonical
keys appear in that division's team set. Cup fixtures (teams from
different divisions) fall back to all-competitions history with
``competition_matched: False`` recorded — never silently claimed as
same-competition history.

Features returned (per fixture)
--------------------------------
* ``h2h`` — head-to-head in the 18-month window (AI Mode amendment,
  8 Dec 2026 — supersedes the 4-year half-life; anything older than 18
  months is discarded), meetings / W-D-L / goals for-against.
* ``form_home`` / ``form_away`` — venue-split form over the last 6
  matches (home team's home matches, away team's away matches):
  W-D-L, goals for-against, raw goal difference AND opponent-strength
  weighted goal difference. Opponent strength is the opponent's pi
  rating at the time (see ``pi``); the weight is linear, clipped to
  [0.5, 1.5], 1.0 at the league mean, 0.1 per pi point — a documented
  starting default, Loop-tunable, not a fitted value.
* ``rest`` — days since each team's last first-team match (any
  competition) before kickoff, and the difference. HIGH-weight context
  input per the AI Mode amendment.
* ``travel`` — NOT available: no venue/location data exists in any
  source table, so travel is returned as None with the reason recorded.
  Travel is never invented from team names or league labels.
* ``pi`` — pi-ratings block from ``pi_ratings`` (Constantinou &
  Fenton 2013), computed from corpus results strictly before kickoff,
  cached per kickoff date. ``pi_diff`` is the single most informative
  rating feature.
* ``elo`` — pass-through ONLY, from caller-supplied enrichment
  (``acquire.py`` fetches beyondelo at enrichment time; no Elo source
  lives in the DB). Exposed as a feature, never wired into λ here —
  wiring Elo/pi-ratings into λ is F6 (Weeks 3–4).
* ``xg`` — npxG for/against where available. The football-data corpus
  carries total xG (``HxG``/``AxG``) on 2,380/38,675 rows; penalties
  are NOT separable in that corpus, so the feature is labelled ``xg``
  with ``npxg_available: False`` and degrades gracefully to goals-only
  where xG is absent (matches without xG are excluded from the xG
  averages, counted, never imputed).

Double-counting guard (AI Mode amendment)
------------------------------------------
These features must not re-add what Elo and the market already price.
Each feature's incremental value is tested on held-out log-loss (see
``shadow_history.py`` in staging); a feature that adds nothing once
Elo/market are in is dropped, not kept. The module itself takes no
position on which features survive — it exposes them all, with the
provenance needed to test each one.

History adjusts λ ONLY — it never overrides the market. Feature weights
are Loop-tunable parameters, not hardcoded: ``DEFAULT_WEIGHTS`` are all
0.0 (shadow mode — features computed, never used) and
``lambda_adjustment()`` is the single scalar a tested weight set may
contribute to λ, hard-capped at ±0.25 goals. The Loop proposes/tests
weights as a new program.md hypothesis (editable surface item 2); it
does not decide the lookup design.

Read-only: the DB is opened with ``mode=ro`` and the module performs
SELECTs only. It never writes to the DB, a run folder, or the live
tree. Corpus load is one pass over ``external_matches`` (settled,
``quarantined=0``) plus ``fixtures`` ⋈ ``results`` (resolved daily
boards), deduplicated on (canonical home, canonical away, date).
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone

import pi_ratings
from tier1_stakes import expand_aliases, match_team, normalize_team

# ---------------------------------------------------------------------------
# Constants (Loop-tunable weights live in DEFAULT_WEIGHTS; the rest are
# design decisions recorded here, not fitted values).
# ---------------------------------------------------------------------------

#: H2H window, months (AI Mode amendment 8 Dec 2026 — supersedes the
#: 4-year half-life; anything older is discarded).
H2H_WINDOW_MONTHS = 18

#: Venue-split form window (matches).
FORM_N = 6

#: Hard cap on the λ adjustment any tested weight set may contribute
#: (goals). History adjusts λ only, and only a little.
LAMBDA_ADJUSTMENT_CAP = 0.25

#: Opponent-strength weight for form GD: linear in opponent pi rating,
#: 1.0 at the league mean, 0.1 per pi point, clipped to [0.5, 1.5].
OPP_WEIGHT_PER_PI = 0.1
OPP_WEIGHT_MIN = 0.5
OPP_WEIGHT_MAX = 1.5

#: Youth/reserve/academy markers — Phase 0(a). Cup markers are
#: deliberately NOT here: cup ties are first-team football.
NON_FIRST_TEAM_MARKERS = (
    "u19", "u21", "u23", "u18", "u20", "u17", "u16", "u15",
    "youth", "reserve", "reserves", "academy", "women", "womens",
    "juvenil", "junior", "b team", "ii ", " u21", " u19",
)

#: Canonical alias table, normalised-name space. Merges the rss_news
#: slug aliases (news matching) with the football-data abbreviations
#: tier1_stakes already expands. Entries only from observed
#: mismatches, never guessed; a key maps to the canonical normalised
#: name the corpora use. Whole-string match on the normalised name.
SLUG_ALIASES = {
    "man utd": "manchester united",
    "man united": "manchester united",
    "man city": "manchester city",
    "tottenham": "tottenham hotspur",
    "spurs": "tottenham hotspur",
    "newcastle": "newcastle united",
    "west ham": "west ham united",
    "wolves": "wolverhampton wanderers",
    "wolverhampton": "wolverhampton wanderers",
    "brighton": "brighton and hove albion",
    "nottm forest": "nottingham forest",
    "nottingham": "nottingham forest",
    "athletic bilbao": "athletic club",
    "inter milan": "inter",
    "internazionale": "inter",
    "psg": "paris saint germain",
    "paris sg": "paris saint germain",
    "dortmund": "borussia dortmund",
    "monchengladbach": "borussia monchengladbach",
    "gladbach": "borussia monchengladbach",
    "la real": "real sociedad",
    "sporting lisbon": "sporting cp",
    "sporting": "sporting cp",
    "benfica": "sl benfica",
    "ajax": "ajax",
    "psv eindhoven": "psv",
    "feyenoord": "feyenoord",
    "galatasaray": "galatasaray",
    "fenerbahce": "fenerbahce",
    "besiktas": "besiktas",
    "celtic": "celtic",
    "rangers": "rangers",
}

#: Feature keys the λ adjustment may use, with the fixed scales the
#: raw feature is divided by before weighting. Scales are documented
#: engineering choices (units: pi points, goals/match, days), NOT
#: fitted values — the Loop tunes the weights, not the scales.
FEATURE_SCALES = {
    "pi_diff": 2.0,            # pi points -> ~goals
    "h2h_gd_per_match": 1.0,   # goals per H2H meeting
    "form_gd_diff": 1.0,       # goals per form match (opp-weighted)
    "rest_diff": 7.0,          # days -> weeks
}

#: Default weights: all 0.0 — shadow mode. Features are computed, never
#: used, until the Loop tests a weight set on held-out log-loss and the
#: bootstrap CI excludes zero. The Loop proposes/tests weights (new
#: program.md hypothesis, editable surface item 2).
DEFAULT_WEIGHTS = {key: 0.0 for key in FEATURE_SCALES}


# ---------------------------------------------------------------------------
# Normalisation + competition filter (Phase 0 gates)
# ---------------------------------------------------------------------------

def canonical_team_key(name):
    """Canonical key for one team name: normalise -> expand football-data
    abbreviations -> expand slug aliases. Empty/None input -> \"\"."""
    if not name:
        return ""
    key = expand_aliases(normalize_team(str(name)))
    return SLUG_ALIASES.get(key, key)


def is_first_team_competition(division):
    """Phase 0(a): False when the competition label carries a
    youth/reserve/academy/women marker; True otherwise (including cup
    competitions — cup ties are first-team football)."""
    if not division:
        return True  # unlabelled: do not exclude on no evidence
    label = str(division).lower()
    label = re.sub(r"[^a-z0-9 ]", " ", label)
    label = " %s " % " ".join(label.split())
    return not any(m in label for m in NON_FIRST_TEAM_MARKERS)


def resolve_team(name, known_names):
    """Resolve one team name against a set of canonical keys. Exact
    canonical match first, else the tier1_stakes unique-subsequence
    match (never a guess — returns None when ambiguous or absent)."""
    key = canonical_team_key(name)
    if not key:
        return None
    if key in known_names:
        return key
    return match_team(name, known_names)


# ---------------------------------------------------------------------------
# Date parsing (corpora disagree on format: football-data + adamgbor use
# DD/MM/YYYY, football-charts uses YYYY-MM-DD, fixtures use ISO).
# ---------------------------------------------------------------------------

def parse_match_date(value):
    """Parse a corpus match date to a ``date``. Returns None when the
    value is missing or unparseable (the caller counts and skips it)."""
    if not value:
        return None
    s = str(value).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def parse_kickoff(value):
    """Parse a fixture kickoff (ISO date or datetime, optional tz) to a
    ``date``. Returns None when missing/unparseable."""
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    return parse_match_date(str(value).strip().split("T")[0]
                            if "T" in str(value) else str(value)) \
        or _parse_iso_datetime(value)


def _parse_iso_datetime(value):
    try:
        return datetime.fromisoformat(
            str(value).replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _months_ago(ref, months):
    """Date ``months`` calendar months before ``ref`` (clamped day)."""
    year = ref.year
    month = ref.month - months
    while month <= 0:
        month += 12
        year -= 1
    day = min(ref.day, [31, 29 if year % 4 == 0 and (year % 100 != 0
                  or year % 400 == 0) else 28, 31, 30, 31, 30,
                  31, 31, 30, 31, 30, 31][month - 1])
    return date(year, month, day)


# ---------------------------------------------------------------------------
# History lookup
# ---------------------------------------------------------------------------

class HistoryLookup:
    """Read-only history lookup over a ``goat_history.db`` copy.

    ``db_path`` is opened ``mode=ro``; the module performs SELECTs only.
    The corpus (settled external matches + resolved daily-board results)
    is loaded once, lazily, and indexed by canonical team key — per
    fixture lookups then run in memory. Pi-ratings are computed per
    kickoff date from corpus results strictly before that date and
    cached per date, so a week of fixtures replays the ratings at most
    once per day.
    """

    def __init__(self, db_path):
        self.db_path = str(db_path)
        self._corpus = None          # list of match dicts
        self._by_team = None         # canonical key -> [corpus idx]
        self._div_team_sets = None   # division label -> set(canonical keys)
        self._pi_ratings = {}        # incremental pi-ratings state
        self._pi_idx = 0             # next corpus row not yet rated
        self._pi_upto = date.min     # ratings cover dates < _pi_upto
        self.corpus_stats = {}

    # -- corpus ---------------------------------------------------------

    def load_corpus(self):
        """Load + index the settled corpus. Idempotent; returns the
        corpus stats (rows loaded/skipped, dedupe count)."""
        if self._corpus is not None:
            return self.corpus_stats
        conn = sqlite3.connect("file:%s?mode=ro" % self.db_path, uri=True)
        try:
            rows = []
            skipped_no_score = 0
            skipped_unparsed_date = 0
            skipped_self_match = 0
            skipped_quarantined = 0
            # (a) external matches: settled corpora, quarantined excluded.
            cur = conn.execute(
                "SELECT match_date, home, away, ft_home, ft_away,"
                " division, source, stats_json FROM external_matches"
                " WHERE quarantined = 0")
            for (mdate, home, away, fth, fta, div, src,
                 stats_json) in cur:
                d = parse_match_date(mdate)
                if d is None:
                    skipped_unparsed_date += 1
                    continue
                if fth is None or fta is None:
                    # football-charts rows carry goal times but no FT
                    # score (76,991/76,991) — unusable for H2H/form/pi.
                    skipped_no_score += 1
                    continue
                home_key = canonical_team_key(home)
                away_key = canonical_team_key(away)
                if home_key == away_key:
                    # Normalisation collision (e.g. "Rio Branco AC ES"
                    # vs "Rio Branco FC ES" — distinct clubs whose
                    # type tokens AC/FC are both dropped). A team
                    # cannot play itself; skip, count, never feed to
                    # ratings. Known normaliser limitation, recorded.
                    skipped_self_match += 1
                    continue
                rows.append({"date": d, "home": home_key,
                             "away": away_key,
                             "home_goals": int(fth), "away_goals": int(fta),
                             "division": div or "", "source": src or "",
                             "xg_home": _xg_from_stats(stats_json, "HxG"),
                             "xg_away": _xg_from_stats(stats_json, "AxG")})
            # (b) daily-board results: fixtures joined to resolved results.
            cur = conn.execute(
                "SELECT f.kickoff_wat, f.home, f.away, r.ft_home,"
                " r.ft_away, f.league FROM fixtures f JOIN results r"
                " ON r.fixture_id = f.fixture_id"
                " AND r.run_date = f.run_date"
                " WHERE r.status = 'resolved' AND r.ft_home IS NOT NULL"
                " AND r.ft_away IS NOT NULL")
            for (kickoff, home, away, fth, fta, league) in cur:
                d = parse_kickoff(kickoff)
                if d is None:
                    skipped_unparsed_date += 1
                    continue
                home_key = canonical_team_key(home)
                away_key = canonical_team_key(away)
                if home_key == away_key:
                    skipped_self_match += 1
                    continue
                rows.append({"date": d, "home": home_key,
                             "away": away_key,
                             "home_goals": int(fth), "away_goals": int(fta),
                             "division": league or "", "source": "fixtures",
                             "xg_home": None, "xg_away": None})
        finally:
            conn.close()
        # Dedupe on (home, away, date): the same fixture can sit in both
        # a corpus and the daily boards. Keep the first (corpus) row.
        seen = set()
        deduped = []
        n_dupes = 0
        for row in rows:
            key = (row["home"], row["away"], row["date"])
            if key in seen:
                n_dupes += 1
                continue
            seen.add(key)
            deduped.append(row)
        deduped.sort(key=lambda r: (r["date"], r["home"], r["away"]))
        self._corpus = deduped
        self._by_team = {}
        self._div_team_sets = {}
        for idx, row in enumerate(deduped):
            for team in (row["home"], row["away"]):
                self._by_team.setdefault(team, []).append(idx)
                self._div_team_sets.setdefault(row["division"],
                                               set()).add(team)
        self.corpus_stats = {
            "rows_loaded": len(deduped),
            "rows_skipped_no_score": skipped_no_score,
            "rows_skipped_unparsed_date": skipped_unparsed_date,
            "rows_skipped_self_match": skipped_self_match,
            "rows_skipped_quarantined": skipped_quarantined,
            "rows_deduped": n_dupes,
            "teams_indexed": len(self._by_team),
            "divisions_indexed": len(self._div_team_sets),
        }
        return self.corpus_stats

    def _rows_before(self, team_key, before):
        """Corpus rows involving ``team_key`` with date < ``before``,
        first-team divisions only (youth/reserve divisions excluded)."""
        self.load_corpus()
        out = []
        for idx in self._by_team.get(team_key, ()):
            row = self._corpus[idx]
            if row["date"] < before and is_first_team_competition(
                    row["division"]):
                out.append(row)
        return out

    def _ratings_as_of(self, as_of):
        """Pi-ratings from corpus results strictly before ``as_of``
        (a date). Computed INCREMENTALLY: the corpus is date-sorted,
        so the ratings advance one pass over the corpus as later
        dates are requested (a full replay per date would cost ~7x).
        The returned dict is a LIVE snapshot — valid for the requested
        as-of date at call time only; a later call for a later date
        advances it in place. Callers must consume the numbers
        immediately (``features_for_fixture`` does). An out-of-order
        request (earlier date than the current cursor) resets and
        replays from scratch."""
        self.load_corpus()
        if as_of < self._pi_upto:
            self._pi_ratings = {}
            self._pi_idx = 0
            self._pi_upto = date.min
        while (self._pi_idx < len(self._corpus)
               and self._corpus[self._pi_idx]["date"] < as_of):
            row = self._corpus[self._pi_idx]
            pi_ratings.update_ratings(
                self._pi_ratings, row["home"], row["away"],
                row["home_goals"], row["away_goals"])
            self._pi_idx += 1
        self._pi_upto = as_of
        return self._pi_ratings

    def _competition_divisions(self, home_key, away_key):
        """Divisions whose team set contains BOTH teams — the
        competition join (labels differ across sources, team sets do
        not). Empty set means: no shared division found (cup tie or
        unmapped teams)."""
        self.load_corpus()
        shared = set()
        for div, teams in self._div_team_sets.items():
            if home_key in teams and away_key in teams:
                shared.add(div)
        return shared

    # -- public API -----------------------------------------------------

    def features_for_fixture(self, home, away, competition=None,
                             kickoff=None, elo=None):
        """Per-fixture history features.

        ``home`` / ``away``: team names as the board carries them.
        ``competition``: the fixture's league label (may be None).
        ``kickoff``: ISO date/datetime string (point-in-time as-of);
        defaults to today (UTC) when omitted — shadow runs must pass it.
        ``elo``: optional enrichment dict ``{"home": .., "away": ..}``
        (beyondelo via acquire.py); passed through as a feature only.
        Returns a plain JSON-safe dict (see module docstring)."""
        as_of = parse_kickoff(kickoff) or datetime.now(timezone.utc).date()
        home_key = canonical_team_key(home)
        away_key = canonical_team_key(away)
        self.load_corpus()
        known = set(self._by_team)
        first_team = is_first_team_competition(competition)
        out = {
            "home": home, "away": away, "home_key": home_key,
            "away_key": away_key, "competition": competition,
            "as_of": as_of.isoformat(),
            "first_team_competition": first_team,
            "home_unmapped": home_key not in known,
            "away_unmapped": away_key not in known,
            "competition_matched": False,
            "competition_divisions": [],
        }
        if not first_team:
            # Phase 0(a): youth/reserve fixtures get no history features.
            out.update({"h2h": None, "form_home": None, "form_away": None,
                        "rest": None, "travel": _travel_block(),
                        "pi": None, "elo": _elo_block(elo), "xg": None})
            return out
        shared_divs = self._competition_divisions(home_key, away_key)
        out["competition_matched"] = bool(shared_divs)
        out["competition_divisions"] = sorted(shared_divs)
        window_start = _months_ago(as_of, H2H_WINDOW_MONTHS)
        out["h2h"] = self._h2h(home_key, away_key, shared_divs,
                                window_start, as_of)
        ratings = self._ratings_as_of(as_of)
        out["form_home"] = self._form(home_key, "home", shared_divs,
                                      as_of, ratings)
        out["form_away"] = self._form(away_key, "away", shared_divs,
                                      as_of, ratings)
        out["rest"] = self._rest(home_key, away_key, as_of)
        out["travel"] = _travel_block()
        out["pi"] = pi_ratings.pi_features_for_fixture(
            ratings, home_key, away_key, as_of=as_of.isoformat())
        out["elo"] = _elo_block(elo)
        out["xg"] = self._xg(home_key, away_key, as_of)
        return out

    # -- feature builders -----------------------------------------------

    def _h2h(self, home_key, away_key, shared_divs, window_start, as_of):
        """Head-to-head in the 18-month window, either venue (H2H is
        pair history, not venue history). Competition-matched when a
        shared division exists, else all first-team meetings."""
        n = w_home = draws = w_away = gf_home = ga_home = 0
        for idx in self._by_team.get(home_key, ()):
            row = self._corpus[idx]
            if row["date"] < window_start or row["date"] >= as_of:
                continue
            if not is_first_team_competition(row["division"]):
                continue
            if shared_divs and row["division"] not in shared_divs:
                continue
            if row["home"] == home_key and row["away"] == away_key:
                n += 1
                gf_home += row["home_goals"]
                ga_home += row["away_goals"]
                if row["home_goals"] > row["away_goals"]:
                    w_home += 1
                elif row["home_goals"] == row["away_goals"]:
                    draws += 1
                else:
                    w_away += 1
            elif row["home"] == away_key and row["away"] == home_key:
                n += 1
                gf_home += row["away_goals"]
                ga_home += row["home_goals"]
                if row["away_goals"] > row["home_goals"]:
                    w_home += 1
                elif row["away_goals"] == row["home_goals"]:
                    draws += 1
                else:
                    w_away += 1
        return {"n": n, "wins_home": w_home, "draws": draws,
                "wins_away": w_away, "gf_home": gf_home, "ga_home": ga_home,
                "gd_per_match": round((gf_home - ga_home) / n, 4) if n else 0.0,
                "window_months": H2H_WINDOW_MONTHS,
                "window_start": window_start.isoformat(),
                "window_end": as_of.isoformat(),
                "competition_matched": bool(shared_divs)}

    def _form(self, team_key, venue, shared_divs, as_of, ratings):
        """Venue-split form: the team's last FORM_N matches AT the given
        venue (home team's home matches, away team's away matches),
        most recent first. Competition-matched when a shared division
        exists, else all first-team matches at that venue. Returns raw
        GD plus opponent-strength-weighted GD (opponent pi at as-of)."""
        rows = [r for r in self._rows_before(team_key, as_of)
                if (r["home"] == team_key if venue == "home"
                    else r["away"] == team_key)]
        if shared_divs:
            rows = [r for r in rows if r["division"] in shared_divs]
        rows.sort(key=lambda r: r["date"], reverse=True)
        rows = rows[:FORM_N]
        w = d = l = gf = ga = 0
        weighted_gd_num = weighted_den = 0.0
        opp_pi_sum = 0.0
        for r in rows:
            is_home = r["home"] == team_key
            scored = r["home_goals"] if is_home else r["away_goals"]
            conceded = r["away_goals"] if is_home else r["home_goals"]
            opp_key = r["away"] if is_home else r["home"]
            gf += scored
            ga += conceded
            if scored > conceded:
                w += 1
            elif scored == conceded:
                d += 1
            else:
                l += 1
            opp = ratings.get(opp_key) or pi_ratings.new_team_rating()
            opp_pi = pi_ratings.shrink_rating(
                float(opp["home" if is_home else "away"]),
                int(opp["n_home" if is_home else "n_away"]))
            opp_pi_sum += opp_pi
            weight = min(OPP_WEIGHT_MAX, max(
                OPP_WEIGHT_MIN, 1.0 + OPP_WEIGHT_PER_PI * opp_pi))
            weighted_gd_num += weight * (scored - conceded)
            weighted_den += weight
        n = len(rows)
        return {"n": n, "venue": venue, "wins": w, "draws": d,
                "losses": l, "gf": gf, "ga": ga,
                "gd_per_match": round((gf - ga) / n, 4) if n else 0.0,
                "gd_opp_weighted": round(weighted_gd_num / weighted_den, 4)
                if weighted_den else 0.0,
                "opp_pi_mean": round(opp_pi_sum / n, 4) if n else 0.0,
                "window_matches": FORM_N,
                "competition_matched": bool(shared_divs)}

    def _rest(self, home_key, away_key, as_of):
        """Days since each team's last first-team match (any competition)
        before kickoff. None when the team has no prior match in the
        corpus — genuinely unknown, never defaulted to a number."""
        def _last(team_key):
            rows = self._rows_before(team_key, as_of)
            return max((r["date"] for r in rows), default=None)
        last_home = _last(home_key)
        last_away = _last(away_key)
        rest_home = (as_of - last_home).days if last_home else None
        rest_away = (as_of - last_away).days if last_away else None
        return {"home_rest_days": rest_home,
                "away_rest_days": rest_away,
                "rest_diff": (rest_home - rest_away)
                if rest_home is not None and rest_away is not None
                else None,
                "home_last_match": last_home.isoformat() if last_home else None,
                "away_last_match": last_away.isoformat() if last_away else None}

    def _xg(self, home_key, away_key, as_of):
        """npxG for/against where available. The football-data corpus
        carries TOTAL xG (HxG/AxG, penalties included) on a minority of
        rows; npxG is NOT separable there, so the feature is labelled
        ``xg`` with ``npxg_available: False``. Matches without xG are
        excluded from the averages and counted — never imputed. Where
        no match carries xG, the feature degrades to goals-only
        (``basis: \"goals-only\"``)."""
        def _team_xg(team_key, venue):
            rows = [r for r in self._rows_before(team_key, as_of)
                    if (r["home"] == team_key if venue == "home"
                        else r["away"] == team_key)]
            rows.sort(key=lambda r: r["date"], reverse=True)
            rows = rows[:FORM_N]
            xg_for, xg_against, n_xg = 0.0, 0.0, 0
            for r in rows:
                is_home = r["home"] == team_key
                xf = r["xg_home"] if is_home else r["xg_away"]
                xa = r["xg_away"] if is_home else r["xg_home"]
                if xf is None or xa is None:
                    continue
                xg_for += xf
                xg_against += xa
                n_xg += 1
            return {"n_matches": len(rows), "n_with_xg": n_xg,
                    "xg_for_per_match": round(xg_for / n_xg, 4) if n_xg else None,
                    "xg_against_per_match": round(xg_against / n_xg, 4) if n_xg else None}
        home_xg = _team_xg(home_key, "home")
        away_xg = _team_xg(away_key, "away")
        n_with = home_xg["n_with_xg"] + away_xg["n_with_xg"]
        return {"home": home_xg, "away": away_xg,
                "npxg_available": False,
                "basis": "xg" if n_with else "goals-only",
                "note": "football-data HxG/AxG is total xG (penalties"
                        " included); npxG is not separable in this corpus"}


# ---------------------------------------------------------------------------
# Small blocks + the λ adjustment
# ---------------------------------------------------------------------------

def _xg_from_stats(stats_json, key):
    """Parse one xG value out of an external_matches stats_json blob.
    Returns a float or None (absent/unparseable — never invented)."""
    if not stats_json:
        return None
    try:
        stats = json.loads(stats_json)
    except (ValueError, TypeError):
        return None
    try:
        value = float(stats.get(key))
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _travel_block():
    """Travel is not computable from any source table (no venue or
    location data) — returned as unavailable, never invented."""
    return {"travel_km": None,
            "reason": "no venue/location data in any source table"}


def _elo_block(elo):
    """Elo pass-through: the caller supplies enrichment Elo
    (``{"home": .., "away": ..}`` from acquire.py/beyondelo); the
    module surfaces it as a feature only. No Elo source lives in the
    DB, so without caller-supplied enrichment the block is None-valued
    with the reason recorded. Wiring Elo into λ is F6, not F4."""
    if not isinstance(elo, dict):
        return {"elo_home": None, "elo_away": None, "elo_diff": None,
                "available": False,
                "reason": "no enrichment Elo supplied (beyondelo via"
                          " acquire.py; no Elo source in the DB)"}
    home = elo.get("home")
    away = elo.get("away")
    try:
        home_f = float(home) if home is not None else None
        away_f = float(away) if away is not None else None
    except (TypeError, ValueError):
        return {"elo_home": None, "elo_away": None, "elo_diff": None,
                "available": False, "reason": "enrichment Elo unparseable"}
    return {"elo_home": home_f, "elo_away": away_f,
            "elo_diff": (home_f - away_f)
            if home_f is not None and away_f is not None else None,
            "available": home_f is not None or away_f is not None,
            "reason": None}


def lambda_adjustment(features, weights=None):
    """The single scalar a tested weight set may contribute to λ.

    ``features`` is a ``features_for_fixture`` dict; ``weights`` maps
    feature keys to weights (defaults: ``DEFAULT_WEIGHTS``, all 0.0 —
    shadow mode). Each feature is divided by its fixed scale in
    ``FEATURE_SCALES`` before weighting; the sum is hard-capped at
    ±``LAMBDA_ADJUSTMENT_CAP`` goals. History adjusts λ only — it
    never overrides the market, and with default weights it adjusts
    nothing at all. Weights come from the Loop's held-out log-loss
    tests (new program.md hypothesis, editable surface item 2)."""
    weights = dict(DEFAULT_WEIGHTS) if weights is None else dict(weights)
    feat = {
        "pi_diff": (features.get("pi") or {}).get("pi_diff") or 0.0,
        "h2h_gd_per_match": (features.get("h2h") or {}).get("gd_per_match") or 0.0,
        "form_gd_diff": (
            ((features.get("form_home") or {}).get("gd_opp_weighted") or 0.0)
            - ((features.get("form_away") or {}).get("gd_opp_weighted") or 0.0)),
        "rest_diff": ((features.get("rest") or {}).get("rest_diff") or 0),
    }
    total = 0.0
    for key, scale in FEATURE_SCALES.items():
        total += float(weights.get(key, 0.0)) * (float(feat[key]) / scale)
    capped = max(-LAMBDA_ADJUSTMENT_CAP,
                 min(LAMBDA_ADJUSTMENT_CAP, total))
    return {"adjustment_goals": round(capped, 4),
            "uncapped_goals": round(total, 4),
            "capped": abs(total) > LAMBDA_ADJUSTMENT_CAP,
            "weights": {k: weights.get(k, 0.0) for k in FEATURE_SCALES},
            "feature_values": {k: round(float(v), 4)
                               for k, v in feat.items()}}
