#!/usr/bin/env python3
"""League display name to football-data division code mapping.

Purpose: the fitted per-division rho table (files/data/f6_tables.json)
keys its 38 values by division code such as E0 and F2, while board
fixtures carry league display names such as Premier League. Without
this mapping the per-division arm reads pooled fallback on almost
every fixture (lane 4453 census, 28 December 2026).

Country is required input. League name alone is ambiguous and is
refused, never guessed: on the 28 December 2026 board, Premier League
was Nigeria, Egypt, Jamaica, Uganda, Ethiopia and Rwanda, and never
England, while Ligue 1 was Mali and Ivory Coast, not France. A wrong
code silently changes rho, so every failure is a named refusal and
the caller reads pooled fallback honestly.

Provenance: the 22 active divisions carry the same country and league
keys as COUNTRY_LEAGUE_TO_DIV in football_data_refresh.py, and a test
asserts agreement so the two tables cannot drift silently until a
later slot makes this module the single owner. The 16 out-of-season
calendar divisions are built from DIVISION_LABELS in the same module.
Display-name variants beyond those sources are not invented here;
an unseen spelling refuses by name and joins the table only with
board evidence.
"""
import re
import unicodedata
from collections import Counter

# (country, normalised league) -> division code. Normalisation is
# lowercase, accents stripped, punctuation collapsed to one space.
COUNTRY_LEAGUE_TO_DIVISION = {
    # Active divisions, same keys as football_data_refresh.py.
    ("england", "premier league"): "E0",
    ("england", "championship"): "E1",
    ("england", "league one"): "E2",
    ("england", "league two"): "E3",
    ("england", "national league"): "EC",
    ("scotland", "premiership"): "SC0",
    ("scotland", "championship"): "SC1",
    ("scotland", "league one"): "SC2",
    ("scotland", "league two"): "SC3",
    ("scotland", "league 1"): "SC2",
    ("scotland", "league 2"): "SC3",
    ("germany", "bundesliga"): "D1",
    ("germany", "2 bundesliga"): "D2",
    ("spain", "la liga"): "SP1",
    ("spain", "laliga"): "SP1",
    ("spain", "segunda division"): "SP2",
    ("spain", "laliga 2"): "SP2",
    ("italy", "serie a"): "I1",
    ("italy", "serie b"): "I2",
    ("france", "ligue 1"): "F1",
    ("france", "ligue 2"): "F2",
    ("netherlands", "eredivisie"): "N1",
    ("belgium", "pro league"): "B1",
    ("belgium", "jupiler pro league"): "B1",
    ("portugal", "primeira liga"): "P1",
    ("portugal", "liga portugal"): "P1",
    ("turkey", "super lig"): "T1",
    ("turkiye", "super lig"): "T1",
    ("greece", "super league"): "G1",
    # Out-of-season calendar divisions, from DIVISION_LABELS.
    ("argentina", "primera division"): "ARG",
    ("argentina", "argentine primera"): "ARG",
    ("argentina", "liga profesional"): "ARG",
    ("austria", "bundesliga"): "AUT",
    ("austria", "austrian bundesliga"): "AUT",
    ("brazil", "brasileirao"): "BRA",
    ("brazil", "brasileirao serie a"): "BRA",
    ("brazil", "serie a"): "BRA",
    ("china", "super league"): "CHN",
    ("china", "chinese super league"): "CHN",
    ("denmark", "superliga"): "DEN",
    ("denmark", "danish superliga"): "DEN",
    ("finland", "veikkausliiga"): "FIN",
    ("ireland", "premier division"): "IRL",
    ("ireland", "league of ireland premier"): "IRL",
    ("japan", "j1 league"): "JAP",
    ("mexico", "liga mx"): "MEX",
    ("norway", "eliteserien"): "NOR",
    ("poland", "ekstraklasa"): "POL",
    ("romania", "liga i"): "ROM",
    ("russia", "premier league"): "RUS",
    ("russia", "russian premier league"): "RUS",
    ("switzerland", "super league"): "SUI",
    ("switzerland", "swiss super league"): "SUI",
    ("sweden", "allsvenskan"): "SWE",
    ("usa", "mls"): "USA",
    ("united states", "mls"): "USA",
    ("usa", "major league soccer"): "USA",
    ("united states", "major league soccer"): "USA",
}

PROVENANCE = "country_league_table_lane4464"

_NOT_SENIOR = re.compile(
    r"\b(women|woman|u1[5-9]|u2[0-3]|youth|reserve|reserves)\b"
    r"|premier league 2$")


def _normalise(text):
    """Lowercase, strip accents, collapse punctuation to one space."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def division_codes():
    """Set of division codes this table can return."""
    return set(COUNTRY_LEAGUE_TO_DIVISION.values())


def division_for(country, league):
    """Map one fixture to a division code, or refuse by name.

    Inputs: country display name (category_name on events rows) and
    league display name. Output dict: division code or None, reason
    None on success or a named refusal, provenance on success.
    Failure behaviour: never raises on bad input, never guesses.
    """
    league_norm = _normalise(league)
    if not league_norm:
        return {"division": None, "reason": "league_missing",
                "provenance": None}
    if _NOT_SENIOR.search(league_norm):
        return {"division": None,
                "reason": "women_youth_or_reserve_not_senior_division",
                "provenance": None}
    country_norm = _normalise(country)
    if not country_norm:
        return {"division": None,
                "reason": "ambiguous_league_name_without_country",
                "provenance": None}
    code = COUNTRY_LEAGUE_TO_DIVISION.get((country_norm, league_norm))
    if code is None:
        return {"division": None,
                "reason": "league_not_in_division_table",
                "provenance": None}
    return {"division": code, "reason": None, "provenance": PROVENANCE}


def census(rows):
    """Count mapped and refused fixtures, so a replay prints its
    denominator. Rows are dicts carrying category_name or country,
    plus league. Verdict rows carry no country and refuse ambiguous,
    which is the honest count lane 4453 asked for.
    """
    refused = Counter()
    by_division = Counter()
    for row in rows or []:
        country = row.get("category_name") or row.get("country") \
            or row.get("country_name")
        result = division_for(country, row.get("league"))
        if result["division"]:
            by_division[result["division"]] += 1
        else:
            refused[result["reason"]] += 1
    return {"total": sum(by_division.values()) + sum(refused.values()),
            "mapped": sum(by_division.values()),
            "by_division": dict(by_division),
            "refused": dict(refused)}
