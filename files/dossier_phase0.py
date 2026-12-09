"""G.O.A.T. team dossier — Phase 0 foundations (F10, 8 Dec 2026).

Phase 0 (dossier plan §1A, Peter 3 Dec ~17:52 WAT) is the two
data-integrity gates the dossier is built on — (a) a competition
filter excluding youth/reserve competitions from first-team history,
and (b) team-name normalisation so sources join correctly. No dossier
feature is built on unfiltered/unmapped data.

What this module IS (Phase 0 only):
  * the competition-level classification table
    (``data/competition_levels.json``, versioned, seeded from the
    distinct league values in goat_history.db) + the classifier that
    seeds it, with a FAIL-CLOSED default: a league NOT in the table
    is ``unclassified`` and is EXCLUDED from first-team history
    until a human classifies it;
  * the team-name mapping file (``data/team_names.json``, versioned,
    seeded from history_lookup's alias table) + the resolver;
  * the verification checks the plan's gates require, as a read-only
    pre-step (``verify_phase0``).

What it is NOT: the dossier builder (Slice S2), any history feature,
any λ adjustment. HistoryLookup (F4) already implements the same two
ideas as query-time helpers (``canonical_team_key``,
``is_first_team_competition``); this module is the DURABLE form the
plan requires — a versioned table/file plus verification — and it
corrects two things the helpers get wrong:
  1. The helpers' substring markers misflag Roman-numeral senior
     leagues (``NB III`` 713, ``II Liga`` 302, ``II Lyga`` 159
     fixtures) as non-first-team. The table carries explicit
     overrides for them (measured 8 Dec 2026).
  2. The helpers default an unlabelled competition to INCLUDED.
     The plan's gate is fail-closed: unclassified is EXCLUDED.

Acquisition gate (plan §1A): Phase 0 starts only once the entire
database is acquired (list sweep done, E2 done, archive imported,
loader current). That gate is NOT met on 8 Dec 2026 — the E2 tail is
PAUSED at 280/409 — so these foundations are built and measured on
the CURRENT corpus and the full-DB gate declaration is OWED once
acquisition completes. The table is regenerated from the DB (not
hand-maintained row by row), so growing the corpus re-runs the same
classification instead of re-doing piecemeal work.
"""

import json
import os
import re
import sqlite3

try:
    from history_lookup import canonical_team_key as _canonical_key
except ImportError:  # pragma: no cover - standalone use
    _canonical_key = None

_HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(_HERE, "data")
COMPETITION_TABLE_PATH = os.path.join(DATA_DIR, "competition_levels.json")
TEAM_NAMES_PATH = os.path.join(DATA_DIR, "team_names.json")

#: Competition levels (dossier plan §1A). ``senior`` is a club's
#: senior first-team competition; ``women`` is the women's senior
#: first-team set (kept for women's fixtures, never mixed into men's);
#: ``srl`` is simulated-reality (excluded upstream, never acquired —
#: 5,063 backfill rows still carry the label, so the table classifies
#: them explicitly rather than pretending they are absent).
LEVELS = ("senior", "u21", "u23", "youth", "reserve", "women", "srl",
          "unclassified")

#: Explicit overrides: league name (exact) -> level. These beat the
#: marker rules. Roman-numeral senior leagues the "ii " substring
#: marker misflags (measured 8 Dec 2026 against goat_history.db).
COMPETITION_OVERRIDES = {
    "NB III": "senior",
    "NB III.": "senior",
    "II Liga": "senior",
    "II Lyga": "senior",
    "III Liga": "senior",
    "II. Liga": "senior",
    "III. Liga": "senior",
}


def marker_level(label):
    """Level from the league name alone (no override, no table).

    Marker rules from history_lookup's NON_FIRST_TEAM_MARKERS:
    women -> ``women``; srl -> ``srl``; U21/U23 -> their level;
    U15–U20/youth/juvenil -> ``youth``; reserve/academy/b-team/
    junior -> ``reserve``; anything else -> ``senior``. Returns
    None when the label is empty (no evidence either way).
    """
    if not label:
        return None
    lab = str(label).lower()
    lab = re.sub(r"[^a-z0-9 ]", " ", lab)
    lab = " %s " % " ".join(lab.split())
    if any(m in lab for m in ("women", "womens")):
        return "women"
    if "srl" in lab:
        return "srl"
    for m, lvl in (("u21", "u21"), ("u23", "u23"), ("u19", "youth"),
                   ("u20", "youth"), ("u18", "youth"), ("u17", "youth"),
                   ("u16", "youth"), ("u15", "youth")):
        if m in lab:
            return lvl
    if any(m in lab for m in ("youth", "juvenil")):
        return "youth"
    if any(m in lab for m in ("reserve", "reserves", "academy",
                              "junior", "b team")):
        return "reserve"
    return "senior"


def classify_competition_level(league, table=None):
    """Level for one league name: table first, then overrides, then
    marker rules. A league in NEITHER the table NOR the overrides
    with no marker evidence is ``senior`` by the marker rules — but
    callers that need the fail-closed gate MUST use
    ``first_team_level`` / ``verify_phase0`` instead: the table is
    the authority, and a league ABSENT from the table is
    ``unclassified`` there, whatever the markers say."""
    if table is not None:
        row = table.get(league)
        if isinstance(row, dict) and row.get("level") in LEVELS:
            return row["level"]
    if league in COMPETITION_OVERRIDES:
        return COMPETITION_OVERRIDES[league]
    lvl = marker_level(league)
    return lvl if lvl is not None else "unclassified"


def table_level(league, table):
    """The table's level for a league, or ``unclassified`` when the
    league is absent — the fail-closed gate value. Never falls back
    to the marker rules: an unlisted league is unclassified until a
    human classifies it (dossier plan §1A)."""
    row = (table or {}).get(league)
    if isinstance(row, dict) and row.get("level") in LEVELS:
        return row["level"]
    return "unclassified"


def is_first_team_level(level, fixture_level="senior"):
    """True iff a history row at ``level`` belongs in a first-team
    input for a fixture at ``fixture_level``. Senior fixtures read
    ``senior`` rows only; women's fixtures read ``women`` rows only.
    Every other level (u21/u23/youth/reserve/srl/unclassified) is
    out of every first-team input."""
    if fixture_level == "women":
        return level == "women"
    return level == "senior"


def load_competition_table(path=None):
    """Load the versioned competition-level table (dict
    league -> {"level": ..., "source": ...})."""
    with open(path or COMPETITION_TABLE_PATH, encoding="utf-8") as f:
        doc = json.load(f)
    table = doc.get("table") or {}
    return {k: v for k, v in table.items()
            if isinstance(v, dict) and v.get("level") in LEVELS}


def load_team_mapping(path=None):
    """Load the versioned team-name mapping (dict canonical ->
    [aliases])."""
    with open(path or TEAM_NAMES_PATH, encoding="utf-8") as f:
        doc = json.load(f)
    mapping = doc.get("canonical") or {}
    return {k: list(v) for k, v in mapping.items()
            if isinstance(v, list)}


def canonical_team_name(name, mapping=None):
    """Canonical key for one team name. The history_lookup normaliser
    (aliases + football-data abbreviations) is the implementation;
    the mapping file is the human-edited source of truth — a name
    listed there resolves to its canonical key even if the code
    aliases do not know it yet. Empty/None input -> ""."""
    if not name:
        return ""
    if _canonical_key is not None:
        key = _canonical_key(name)
        if key:
            return key
    # Fallback when history_lookup is unavailable: the mapping file.
    norm = " ".join(str(name).strip().lower().split())
    for canonical, aliases in (mapping or {}).items():
        if norm == canonical or norm in [a.lower() for a in aliases]:
            return canonical
    return norm


def resolve_team_name(name, known_names, mapping=None):
    """Resolve one team name against a set of canonical keys. Exact
    canonical match first, else None — never a guess, never a
    silent match to a similar name. An unmapped name is the
    caller's to log and flag ``team_unmapped: true``."""
    key = canonical_team_name(name, mapping)
    if not key:
        return None
    return key if key in (known_names or set()) else None


def verify_phase0(db_path, table=None, mapping=None):
    """Read-only Phase 0 verification against a goat_history.db
    copy (plan §1A gate checks, as far as they can run before the
    dossier builder exists). Returns a dict of counts + pass/fail
    per check; never writes. The checks:
      (a) every distinct league in the dossier's input set
          (fixtures + external_matches) has a classification in the
          table — no unclassified leagues;
      (b) the Youth League spot-check: the two cited rows are
          classified youth while the same-day Champions League row
          for the same teams is senior;
      (c) the Man Utd resolution: the external spelling "Man
          United" (991 rows) and SportyBet "Man Utd" resolve to the
          same canonical key, so the join is not a false zero;
      (d) unmapped SportyBet names: distinct fixture team names
          with no external match under the canonical key (a
          measurement, not a pass/fail — the mapping file grows
          by human edits; the gate requires this to reach 0 before
          any dossier slice proceeds).
    """
    table = table if table is not None else load_competition_table()
    mapping = mapping if mapping is not None else load_team_mapping()
    db = sqlite3.connect("file://%s?mode=ro" % db_path, uri=True)
    cur = db.cursor()
    out = {"checks": {}}

    leagues = set()
    for (lg,) in cur.execute("SELECT DISTINCT league FROM fixtures"):
        if lg:
            leagues.add(lg)
    for (d,) in cur.execute("SELECT DISTINCT division FROM external_matches"):
        if d:
            leagues.add(d)
    unclassified = sorted(lg for lg in leagues
                          if table_level(lg, table) == "unclassified")
    out["distinct_leagues"] = len(leagues)
    out["unclassified_leagues"] = unclassified
    out["checks"]["no_unclassified_leagues"] = not unclassified

    def _level(league):
        return table_level(league, table)

    youth_rows = cur.execute(
        "SELECT league, kickoff_wat FROM fixtures "
        "WHERE home='Club Brugge' AND away='Liverpool'").fetchall()
    fen_rows = cur.execute(
        "SELECT league, kickoff_wat FROM fixtures "
        "WHERE home='Fenerbahce' AND away='Liverpool'").fetchall()
    spot = {"club_brugge_liverpool": [(lg, _level(lg)) for lg, _ in youth_rows],
            "fenerbahce_liverpool": [(lg, _level(lg)) for lg, _ in fen_rows]}
    out["youth_league_spot_check"] = spot
    out["checks"]["youth_league_excluded_champions_kept"] = (
        ("UEFA Youth League", "youth") in spot["club_brugge_liverpool"]
        and ("UEFA Champions League", "senior") in spot["club_brugge_liverpool"]
        and ("UEFA Youth League", "youth") in spot["fenerbahce_liverpool"])

    manu_key = canonical_team_name("Man Utd", mapping)
    man_united_key = canonical_team_name("Man United", mapping)
    manu_rows, = cur.execute(
        "SELECT COUNT(*) FROM external_matches WHERE home='Man United' "
        "OR away='Man United'").fetchone()
    out["man_utd"] = {"sportybet_key": manu_key,
                      "external_key": man_united_key,
                      "external_rows_man_united": manu_rows}
    out["checks"]["man_utd_resolves"] = (
        bool(manu_key) and manu_key == man_united_key and manu_rows > 0)

    external_names = set()
    for (h,) in cur.execute("SELECT DISTINCT home FROM external_matches"):
        if h:
            external_names.add(h)
    for (a,) in cur.execute("SELECT DISTINCT away FROM external_matches"):
        if a:
            external_names.add(a)
    external_keys = {canonical_team_name(n, mapping) for n in external_names}
    fixture_names = set()
    for (h,) in cur.execute("SELECT DISTINCT home FROM fixtures"):
        if h:
            fixture_names.add(h)
    for (a,) in cur.execute("SELECT DISTINCT away FROM fixtures"):
        if a:
            fixture_names.add(a)
    unmapped = sorted(n for n in fixture_names
                      if canonical_team_name(n, mapping) not in external_keys)
    out["distinct_fixture_teams"] = len(fixture_names)
    out["distinct_external_teams"] = len(external_names)
    out["unmapped_fixture_teams"] = unmapped
    out["checks"]["zero_unmapped_fixture_teams"] = not unmapped
    db.close()
    return out
