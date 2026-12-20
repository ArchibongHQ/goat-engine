#!/usr/bin/env python3
"""football-data.co.uk refresh module for GOAT AI

Downloads the 22 current-season division CSVs, checks staleness, parses and
normalises them, builds the Sportradar team-name mapping, derives the
base-rate / team-rate / referee tables, and produces the per-fixture
football_data block for a given run date (dry-run against events.json).

Usage:
    python3 refresh.py [--date YYYY-MM-DD] [--events PATH] [--out DIR]
    Defaults: date = today (Africa/Lagos), events =
    ~/workspace/daily-runs/<date>/events.json, out = this directory.

Outputs (all under the module directory unless --out is given):
    raw/2627/<DIV>.csv        raw downloads (1.4 MB total)
    parsed.json                normalised rows per division
    team_mapping.json          football-data name -> Sportradar name (+ unmapped log)
    derived.json               league base rates, team season rates, referee averages
    dryrun_<date>.json         football_data block per fixture of <date>
    coverage.json              staleness + coverage summary for the run date

Rules / assumptions (documented, not hidden):
  - No Pinnacle columns exist in the 2026/27 files. Closing-line consensus
    uses Avg / Max / Betfair Exchange odds only (columns AvgH/AvgD/AvgA,
    MaxH/MaxD/MaxA, AvgCH/AvgCD/AvgCA, AvgC>2.5/AvgC<2.5).
  - Staleness: a division file is fresh if its latest Date is within 3 days
    of the run date. (The plan's 48-hour rule was relaxed deliberately:
    lower divisions play weekly, usually Saturday, so on a Tuesday a file
    current through Saturday's round is legitimately 3 days old; a gap over
    3 days means a whole round was missed. Stale files are flagged and never
    treated as fresh; their derived rates are still computed, labelled with
    the data date.)
  - Out-of-season divisions: 16 calendar-year leagues (ARG, AUT, BRA,
    CHN, DEN, FIN, IRL, JAP, MEX, NOR, POL, ROM, RUS, SUI, SWE, USA)
    have no 2627 file published (404, verified 10 Dec 2026) and are
    listed in OUT_OF_SEASON — never downloaded, never counted stale
    or failed; coverage.json reports them separately as
    out_of_season_divisions.
  - Team-name mapping is deterministic: normalisation + a curated alias
    table. Anything that does not match exactly after normalisation is
    logged as unmapped and NEVER guessed. When one normalised name
    matches two Sportradar teams (same name, two clubs), the division
    breaks the tie: the candidate whose divisions include the
    football-data team's division wins; if no candidate (or more than
    one) is division-supported, the name stays ambiguous and unmapped.
    Division is ONLY a tie-breaker — a unique match is never refused
    for a division mismatch, because the day's events may not include
    the team's league division (cup fixtures).
  - Both Halves Under 1.5 is computed from half-time goals: a match counts
    if first-half total goals <= 1 AND second-half total goals <= 1.
  - Dates in the CSVs are DD/MM/YYYY.
"""

import argparse
import csv
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

DIVISIONS = ["E0", "E1", "E2", "E3", "SC0", "SC1", "SC2", "SC3",
             "D1", "D2", "SP1", "SP2", "I1", "I2", "F1", "F2",
             "N1", "B1", "P1", "T1", "G1", "EC"]

# Divisions football-data.co.uk does NOT publish for season 2627.
# All 16 return 404 under both the 2627 and 2526 season folders
# (verified 10 Dec 2026; E0/EC return 200 as controls). They are
# calendar-year leagues whose 2026 seasons have already ended
# (Brasileirao, MLS, J1 League, ...), so there is no 2627 file to
# download — they are out of season, not stale and not failed.
# They are NOT in DIVISIONS, so they never appear in the stale or
# failed-download lists; coverage.json reports them separately as
# out_of_season_divisions. Re-check when their 2027 seasons start
# (roughly February–April 2027 depending on the league) and move any
# division that publishes a 2627/2728 file back into DIVISIONS.
OUT_OF_SEASON = ["ARG", "AUT", "BRA", "CHN", "DEN", "FIN", "IRL",
                 "JAP", "MEX", "NOR", "POL", "ROM", "RUS", "SUI",
                 "SWE", "USA"]

DIVISION_LABELS = {
    "E0": "England Premier League", "E1": "England Championship",
    "E2": "England League One", "E3": "England League Two",
    "SC0": "Scotland Premiership", "SC1": "Scotland Championship",
    "SC2": "Scotland League One", "SC3": "Scotland League Two",
    "D1": "Germany Bundesliga", "D2": "Germany 2. Bundesliga",
    "SP1": "Spain La Liga", "SP2": "Spain Segunda Division",
    "I1": "Italy Serie A", "I2": "Italy Serie B",
    "F1": "France Ligue 1", "F2": "France Ligue 2",
    "N1": "Netherlands Eredivisie", "B1": "Belgium Pro League",
    "P1": "Portugal Primeira Liga", "T1": "Turkey Super Lig",
    "G1": "Greece Super League",
    "ARG": "Argentine Primera", "AUT": "Austrian Bundesliga",
    "BRA": "Brasileirão", "CHN": "Chinese Super League",
    "DEN": "Danish Superliga", "EC": "English National League",
    "FIN": "Veikkausliiga", "IRL": "League of Ireland Premier",
    "JAP": "J1 League", "MEX": "Liga MX", "NOR": "Eliteserien",
    "POL": "Ekstraklasa", "ROM": "Liga I",
    "RUS": "Russian Premier League", "SUI": "Swiss Super League",
    "SWE": "Allsvenskan", "USA": "MLS",
}

BASE_URL = "https://football-data.co.uk/mmz4281/{season}/{div}.csv"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

# (country, league) -> division. League names are matched after normalisation.
COUNTRY_LEAGUE_TO_DIV = {
    ("england", "premier league"): "E0",
    ("england", "championship"): "E1",
    ("england", "league one"): "E2",
    ("england", "league two"): "E3",
    ("scotland", "premiership"): "SC0",
    ("scotland", "championship"): "SC1",
    ("scotland", "league one"): "SC2",
    ("scotland", "league two"): "SC3",
    ("scotland", "league 1"): "SC2",
    ("scotland", "league 2"): "SC3",
    ("england", "national league"): "EC",
    ("germany", "bundesliga"): "D1",
    ("germany", "2 bundesliga"): "D2",
    ("spain", "la liga"): "SP1",
    ("spain", "laliga"): "SP1",
    ("spain", "segunda division"): "SP2",
    ("italy", "serie a"): "I1",
    ("italy", "serie b"): "I2",
    ("france", "ligue 1"): "F1",
    ("france", "ligue 2"): "F2",
    ("netherlands", "eredivisie"): "N1",
    ("belgium", "pro league"): "B1",
    ("belgium", "jupiler pro league"): "B1",
    ("portugal", "primeira liga"): "P1",
    ("portugal", "liga portugal"): "P1",  # 7 Dec 2026 run-folder fix: SB league name is "Liga Portugal"
    ("spain", "laliga 2"): "SP2",  # 7 Dec 2026 run-folder fix: SB league name is "LaLiga 2"
    ("turkey", "super lig"): "T1",
    ("turkiye", "super lig"): "T1",  # 7 Dec 2026 run-folder fix: gismo countrycode name is "Turkiye"
    ("turkey", "super lig"): "T1",
    ("greece", "super league"): "G1",
}

DROP_TOKENS = {"fc", "afc", "cf", "sc", "ac", "as", "ssc", "ud", "sd",
               "rc", "ca", "us", "real", "deportivo", "hellas", "olympique",
               "1", "2", "3"}

# Normalised name -> canonical normalised name. Applied to BOTH sides
# (football-data names and Sportradar names) so the alias is symmetric.
ALIASES = {
    "man city": "manchester city",
    "man utd": "manchester united",
    "man united": "manchester united",
    "nottm forest": "nottingham forest",
    "spurs": "tottenham hotspur",
    "wolves": "wolverhampton wanderers",
    "west brom": "west bromwich albion",
    "qpr": "queens park rangers",
    "sheff utd": "sheffield united",
    "sheff wed": "sheffield wednesday",
    "brighton": "brighton and hove albion",
    "leeds": "leeds united",
    "newcastle": "newcastle united",
    "west ham": "west ham united",
    "stoke": "stoke city",
    "hull": "hull city",
    "cardiff": "cardiff city",
    "swansea": "swansea city",
    "norwich": "norwich city",
    "blackburn": "blackburn rovers",
    "bolton": "bolton wanderers",
    "wigan": "wigan athletic",
    "preston": "preston north end",
    "derby": "derby county",
    "luton": "luton town",
    "plymouth": "plymouth argyle",
    "doncaster": "doncaster rovers",
    "peterborough": "peterborough united",
    "rotherham": "rotherham united",
    "oxford utd": "oxford united",
    "birmingham": "birmingham city",
    "coventry": "coventry city",
    "mk dons": "milton keynes dons",
    "hearts": "heart of midlothian",
    "hibs": "hibernian",
    "dundee utd": "dundee united",
    "morton": "greenock morton",
    "dunfermline": "dunfermline athletic",
    "ayr": "ayr united",
    "queens park": "queens park",
    "ath bilbao": "athletic club bilbao",
    "ath madrid": "atletico madrid",
    "atl madrid": "atletico madrid",
    "celta": "celta vigo",
    "alaves": "alaves",
    "villareal": "villarreal",
    "las palmas": "las palmas",
    "psg": "paris saint germain",
    "paris sg": "paris saint germain",
    "st etienne": "saint etienne",
    "le havre": "le havre",
    "az alkmaar": "az",
    "sparta rotterdam": "sparta",
    "standard": "standard liege",
    "antwerp": "royal antwerp",
    "leuven": "ohl leuven",
    "st truiden": "sint truiden",
    "union sg": "union saint gilloise",
    "guimaraes": "vitoria guimaraes",
    "vit guimaraes": "vitoria guimaraes",
    "estoril": "estoril praia",
    "basaksehir": "istanbul basaksehir",
    "rizespor": "caykur rizespor",
    "gaziantep": "gaziantep fk",
    "olympiakos": "olympiacos",
    "aek": "aek athens",
    "aris": "aris thessaloniki",
    "asteras": "asteras tripolis",
    "of": "ofi crete",
    "kallithea": "athens kallithea",
    "bayern": "bayern munich",
    "dortmund": "borussia dortmund",
    "leverkusen": "bayer leverkusen",
    "gladbach": "borussia monchengladbach",
    "koln": "koln",
    "frankfurt": "eintracht frankfurt",
    "stuttgart": "stuttgart",
    "werder": "werder bremen",
    "schalke": "schalke 04",
    "hamburg": "hamburger sv",
    "hertha": "hertha berlin",
    "nurnberg": "nurnberg",
    "dusseldorf": "fortuna dusseldorf",
    "kiel": "holstein kiel",
    "paderborn": "paderborn",
    "magdeburg": "magdeburg",
    "hannover": "hannover 96",
    "karlsruhe": "karlsruher sc",
    "furth": "greuther furth",
    "braunschweig": "eintracht braunschweig",
    "elversberg": "elversberg",
    "ulm": "ulm",
    "inter": "inter milan",
    "milan": "milan",
    "verona": "verona",
    "cagliari": "cagliari",
    "lecce": "lecce",
    "parma": "parma",
    "como": "como",
    "venezia": "venezia",
    "genoa": "genoa",
    "sampdoria": "sampdoria",
    "palermo": "palermo",
    "bari": "bari",
    "spezia": "spezia",
    "brescia": "brescia",
    "cremonese": "cremonese",
    "reggiana": "reggiana",
    "catanzaro": "catanzaro",
    "cesena": "cesena",
    "modena": "modena",
    "sudtirol": "sudtirol",
    "salernitana": "salernitana",
    "frosinone": "frosinone",
    "carrarese": "carrarese",
    "mantova": "mantova",
    "suez": "suez",
    "juve stabia": "juve stabia",
    "monaco": "monaco",
    "lens": "lens",
    "rennes": "rennes",
    "toulouse": "toulouse",
    "nantes": "nantes",
    "strasbourg": "strasbourg",
    "montpellier": "montpellier",
    "brest": "brest",
    "angers": "angers",
    "auxerre": "auxerre",
    "reims": "reims",
    "metz": "metz",
    "lorient": "lorient",
    "paris fc": "paris fc",
    "ajax": "ajax",
    "psv": "psv eindhoven",
    "feyenoord": "feyenoord",
    "twente": "twente",
    "utrecht": "utrecht",
    "heerenveen": "heerenveen",
    "go ahead eagles": "go ahead eagles",
    "nec": "nec nijmegen",
    "zwolle": "pec zwolle",
    "groningen": "groningen",
    "almere": "almere city",
    "heracles": "heracles almelo",
    "willem ii": "willem ii",
    "rkc": "rkc waalwijk",
    "fortuna sittard": "fortuna sittard",
    "benfica": "benfica",
    "porto": "porto",
    "sporting": "sporting cp",
    "braga": "braga",
    "boavista": "boavista",
    "famalicao": "famalicao",
    "gil vicente": "gil vicente",
    "rio ave": "rio ave",
    "moreirense": "moreirense",
    "nacional": "nacional",
    "farense": "farense",
    "avs": "avs",
    "casa pia": "casa pia",
    "santa clara": "santa clara",
    "arouca": "arouca",
    "galatasaray": "galatasaray",
    "fenerbahce": "fenerbahce",
    "besiktas": "besiktas",
    "trabzonspor": "trabzonspor",
    "samsunspor": "samsunspor",
    "goztepe": "goztepe",
    "konyaspor": "konyaspor",
    "antalyaspor": "antalyaspor",
    "sivasspor": "sivasspor",
    "alanyaspor": "alanyaspor",
    "kasimpasa": "kasimpasa",
    "hatayspor": "hatayspor",
    "bodrumspor": "bodrum",
    "eyupspor": "eyupspor",
    "celtic": "celtic",
    "rangers": "rangers",
    "aberdeen": "aberdeen",
    "dundee": "dundee",
    "st mirren": "st mirren",
    "kilmarnock": "kilmarnock",
    "ross county": "ross county",
    "st johnstone": "st johnstone",
    "motherwell": "motherwell",
    "livingston": "livingston",
    "falkirk": "falkirk",
    "partick": "partick thistle",
    "raith": "raith rovers",
    "airdrie": "airdrieonians",
    "club brugge": "club brugge",
    "anderlecht": "anderlecht",
    "gent": "gent",
    "genk": "genk",
    "charleroi": "charleroi",
    "mechelen": "mechelen",
    "kortrijk": "kortrijk",
    "cercle brugge": "cercle brugge",
    "westerlo": "westerlo",
    "dender": "dender",
    "beerschot": "beerschot",
    "paok": "paok",
    "panathinaikos": "panathinaikos",
    "atromitos": "atromitos",
    "panetolikos": "panetolikos",
    "levadiakos": "levadiakos",
    "volos": "volos",
    "lamia": "lamia",
    "panserraikos": "panserraikos",
    "sevilla": "sevilla",
    "valencia": "valencia",
    "getafe": "getafe",
    "osasuna": "osasuna",
    "mallorca": "mallorca",
    "espanyol": "espanyol",
    "valladolid": "valladolid",
    "leganes": "leganes",
    "girona": "girona",
    "rayo vallecano": "rayo vallecano",
    "betis": "betis",
    "sociedad": "sociedad",
    # football-data short forms -> full club names (applied to both sides)
    "peterboro": "peterborough united",
    "sheffield weds": "sheffield wednesday",
    "cambridge": "cambridge united",
    "bradford": "bradford city",
    "burton": "burton albion",
    "mansfield": "mansfield town",
    "stockport": "stockport county",
    "oxford": "oxford united",
    "wycombe": "wycombe wanderers",
    "accrington": "accrington stanley",
    "crewe": "crewe alexandra",
    "cheltenham": "cheltenham town",
    "exeter": "exeter city",
    "swindon": "swindon town",
    "grimsby": "grimsby town",
    "colchester": "colchester united",
    "northampton": "northampton town",
    "fleetwood": "fleetwood town",
    "oldham": "oldham athletic",
    "york": "york city",
    "shrewsbury": "shrewsbury town",
    "coventry": "coventry city",
    "ipswich": "ipswich town",
    "leyton orient london": "leyton orient",
    "inverness c": "inverness caledonian thistle",
    "airdrie united": "airdrieonians",
    "bristol rvs": "bristol rovers",
    # Covered-pick mapping gap (14 Dec 2026): 105 of 251 covered picks
    # (1-13 Dec scores.json x dryrun blocks) had no football_data_name.
    # Each pair below was observed in a covered fixture whose division
    # roster in the acquired football-data feed carries the counterpart
    # name in the same division (e.g. SR "Charlton Athletic" in an E1
    # fixture, FD "Charlton" in E1) -- exact/known-alias identity only,
    # never a guessed neighbour. Keys are post-normalisation forms.
    "kv waasland beveren": "beveren",
    "kvc westerlo": "westerlo",
    "rsc anderlecht": "anderlecht",
    "royal charleroi": "charleroi",
    "sv zulte waregem": "waregem",
    "st truidense vv": "sint truiden",
    "union gilloise": "union saint gilloise",
    "st gilloise": "union saint gilloise",
    "yellow red kv mechelen": "mechelen",
    "borussia m gladbach": "borussia monchengladbach",
    "m gladbach": "borussia monchengladbach",
    "cologne": "koln",
    "ein frankfurt": "eintracht frankfurt",
    "sv 07 elversberg": "elversberg",
    "nott m forest": "nottingham forest",
    "charlton": "charlton athletic",
    "lincoln": "lincoln city",
    "salford": "salford city",
    "tranmere": "tranmere rovers",
    "aj auxerre": "auxerre",
    "estac troyes": "troyes",
    "clermont foot": "clermont",
    "ea guingamp": "guingamp",
    "grenoble foot": "grenoble",
    "nancy lorraine": "nancy",
    "rodez aveyron football": "rodez",
    "sochaux montbeliard": "sochaux",
    "stade lavallois mfc": "laval",
    "usl dunkerque": "dunkerque",
    "ae kifisia": "kifisia",
    "apo levadiakos": "levadiakos",
    "levadeiakos": "levadiakos",
    "atromitos athinon": "atromitos",
    "pae ps kalamata": "kalamata",
    "pot iraklis": "iraklis",
    "panaitolikos agrinio": "panetolikos",
    "volos nps": "volos",
    "volos nfc": "volos",
    "como 1907": "como",
    "parma calcio": "parma",
    "ascoli calcio 1898": "ascoli",
    "benevento calcio": "benevento",
    "calcio padova": "padova",
    "carrarese calcio": "carrarese",
    "sudtirol bolzano": "sudtirol",
    "l r vicenza": "vicenza",
    "mantova 1911": "mantova",
    "ss arezzo": "arezzo",
    "sampdoria genoa": "sampdoria",
    "ado den haag": "den haag",
    "alkmaar": "az",
    "excelsior rotterdam": "excelsior",
    "twente enschede": "twente",
    "for sittard": "fortuna sittard",
    "nijmegen": "nec nijmegen",
    "willem ii tilburg": "willem ii",
    "alverca futebol": "alverca",
    "casa pia lisbon": "casa pia",
    "estrela amadora": "estrela",
    "gil vicente barcelos": "gil vicente",
    "nacional da madeira": "nacional",
    "sp lisbon": "sporting cp",
    "raith rvs": "raith rovers",
    "athletic bilbao": "athletic club bilbao",
    "espanol": "espanyol",
    "de a coruna": "deportivo la coruna",
    "la coruna": "deportivo la coruna",
    "santander": "racing santander",
    "vallecano": "rayo vallecano",
    "albacete balompie": "albacete",
    "cd castellon": "castellon",
    "celta fortuna": "celta b",
    "sp gijon": "sporting gijon",
    "tenerife cd": "tenerife",
    "fenerbahce istanbul": "fenerbahce",
    "genclerbirligi sk": "genclerbirligi",
    "goztepe izmir": "goztepe",
    "goztep": "goztepe",
    "istanbul bb": "istanbul basaksehir",
    "buyuksehyr": "istanbul basaksehir",
    "kasimpasa istanbul": "kasimpasa",
    # Same evidence rule, covered fixtures (not only picks) 1-14 Dec:
    # 13 of 340 covered fixtures still unmapped after the pick aliases.
    "kv kortrijk": "kortrijk",
    "academico de viseu": "academico viseu",
    "sp braga": "braga",
    "maritimo madeira": "maritimo",
    "santa clara azores": "santa clara",
    "ad ceuta": "ceuta",
    "ce sabadell": "sabadell",
    "club eldense": "eldense",
    "sociedad san sebastian b": "sociedad b",
    "amed sportif faaliyetler": "amedspor",
    "besiktas istanbul": "besiktas",
    "corum fk": "corum",
    "erzurumspor fk": "erzurumspor",
    "galatasaray istanbul": "galatasaray",
}

# Names that normalisation would collapse onto a DIFFERENT club.
# "Barcelona SC" is the Ecuadorian club; dropping the generic token
# "sc" made it a unique match for football-data "Barcelona" (SP1) on
# days the Spanish club had no fixture (observed 6 + 13 Dec 2026) --
# a false mapping, worse than unmapped. These return a distinct
# canonical form that matches no football-data name.
DISTINCT_NAMES = {
    "barcelona sc": "barcelona sc ecuador",
    "barcelona s c": "barcelona sc ecuador",
}

NUMERIC_COLS = ["FTHG", "FTAG", "HTHG", "HTAG", "HxG", "AxG", "HS", "AS",
                "HST", "AST", "HF", "AF", "HC", "AC", "HY", "AY", "HR", "AR"]


def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


def normalize_name(name):
    """Lowercase, de-accent, drop punctuation, drop generic tokens, apply alias."""
    if not name:
        return ""
    s = strip_accents(str(name)).lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    raw = " ".join(s.split())
    if raw in DISTINCT_NAMES:
        return DISTINCT_NAMES[raw]
    tokens = [t for t in s.split() if t not in DROP_TOKENS]
    s = " ".join(tokens)
    s = re.sub(r"\butd\b", "united", s)
    s = ALIASES.get(s, s)
    return s.strip()


def parse_date(s):
    try:
        return datetime.strptime(s.strip(), "%d/%m/%Y").date()
    except Exception:
        return None


def to_num(v):
    try:
        if v is None or str(v).strip() == "":
            return None
        return float(str(v).strip())
    except Exception:
        return None


def _latest_date_in_file(path):
    """Latest Date in a football-data CSV, or None if unreadable."""
    try:
        rows = parse_csv(path)
    except Exception:
        return None
    dates = [r["Date"] for r in rows if r.get("Date")]
    return max(dates) if dates else None


def download_division(season, div, raw_dir, force=False):
    """Download one division CSV. Returns (path, status).

    Status is "cached" (file already downloaded today and force is
    off), "downloaded", "failed: ..." — or, with force=True,
    "force_failed: ...". The cache expires daily: a CSV copied
    forward from a previous run folder is re-downloaded, never
    trusted forever (the Dec 2026 stall: every run reported
    "cached" and the latest dates froze at 29 Nov-9 Dec). The
    never-worse guarantee applies to every re-download, forced or
    not: if the download fails, the payload is bad, or the server
    serves data OLDER than the file it would replace, the old file
    is restored byte-for-byte and the failure is reported, so the
    run never silently proceeds on a stale file it thinks is fresh.
    """
    path = os.path.join(raw_dir, f"{div}.csv")
    if (os.path.exists(path) and not force
            and os.path.getsize(path) > 1000
            and datetime.fromtimestamp(os.path.getmtime(path)).date()
            == date.today()):
        return path, "cached"
    url = BASE_URL.format(season=season, div=div)
    old_bytes = old_latest = None
    if os.path.exists(path):
        with open(path, "rb") as f:
            old_bytes = f.read()
        old_latest = _latest_date_in_file(path)

    def _restore(reason):
        if old_bytes is not None:
            with open(path, "wb") as f:
                f.write(old_bytes)
            prefix = "force_failed" if force else "failed"
            return path, f"{prefix}: {reason}; old file kept"
        return path, f"failed: {reason}"

    # Truncated reads are common through the egress proxy (8 of 22
    # divisions IncompleteRead on the first forced refresh, 14 Dec
    # 2026): retry the fetch before giving up and keeping the old
    # file. A bad payload is retried too; older-than-old data is
    # not (deterministic, handled below).
    data = None
    last_error = None
    for attempt in range(3):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
        except Exception as e:  # noqa: BLE001 - retried, then reported
            last_error = str(e)
            data = None
        if data is not None and len(data) >= 1000 and \
                data.lstrip(b"\xef\xbb\xbf").startswith(b"Div,"):
            break
        if data is not None:
            last_error = f"bad payload ({len(data)} bytes)"
            data = None
        if attempt < 2:
            time.sleep(1 + attempt)
    if data is None:
        return _restore(last_error or "download failed")
    try:
        with open(path, "wb") as f:
            f.write(data)
        if old_latest is not None:
            new_latest = _latest_date_in_file(path)
            if new_latest is None or new_latest < old_latest:
                return _restore(
                    f"server served data through "
                    f"{new_latest or 'unparseable'}, older than the file "
                    f"it would replace ({old_latest})")
        return path, "downloaded"
    except Exception as e:
        return _restore(str(e))


def parse_csv(path):
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            d = parse_date(r.get("Date", ""))
            if d is None or not r.get("HomeTeam"):
                continue
            row = {"Div": r.get("Div", "").strip(), "Date": d.isoformat(),
                   "Time": (r.get("Time") or "").strip(),
                   "HomeTeam": (r.get("HomeTeam") or "").strip(),
                   "AwayTeam": (r.get("AwayTeam") or "").strip(),
                   "FTR": (r.get("FTR") or "").strip(),
                   "Referee": (r.get("Referee") or "").strip() or None}
            for col in NUMERIC_COLS:
                row[col] = to_num(r.get(col))
            # odds kept raw (strings -> float where present)
            for col in ["B365H", "B365D", "B365A", "MaxH", "MaxD", "MaxA",
                        "AvgH", "AvgD", "AvgA", "BFEH", "BFED", "BFEA",
                        "B365>2.5", "B365<2.5", "Max>2.5", "Max<2.5",
                        "Avg>2.5", "Avg<2.5", "BFE>2.5", "BFE<2.5",
                        "B365CH", "B365CD", "B365CA", "MaxCH", "MaxCD",
                        "MaxCA", "AvgCH", "AvgCD", "AvgCA", "BFECH", "BFECD",
                        "BFECA", "B365C>2.5", "B365C<2.5", "MaxC>2.5",
                        "MaxC<2.5", "AvgC>2.5", "AvgC<2.5", "BFEC>2.5",
                        "BFEC<2.5", "AHh", "AHCh",
                        "B365AHH", "B365AHA", "AvgAHH", "AvgAHA",
                        "B365CAHH", "B365CAHA", "AvgCAHH", "AvgCAHA"]:
                row[col] = to_num(r.get(col))
            rows.append(row)
    return rows


def derive_league(rows):
    n = len(rows)
    if n == 0:
        return {}
    def pct(fn):
        vals = [fn(r) for r in rows]
        vals = [v for v in vals if v is not None]
        return (sum(1 for v in vals if v) / len(vals)) if vals else None
    def avg(fn):
        vals = [fn(r) for r in rows if fn(r) is not None]
        return (sum(vals) / len(vals)) if vals else None
    hw = sum(1 for r in rows if r["FTR"] == "H")
    dr = sum(1 for r in rows if r["FTR"] == "D")
    aw = sum(1 for r in rows if r["FTR"] == "A")
    def both_halves_u15(r):
        if r["HTHG"] is None or r["HTAG"] is None or r["FTHG"] is None or r["FTAG"] is None:
            return None
        h1 = r["HTHG"] + r["HTAG"]
        h2 = (r["FTHG"] - r["HTHG"]) + (r["FTAG"] - r["HTAG"])
        return h1 <= 1 and h2 <= 1
    return {
        "matches": n,
        "home_win_pct": hw / n, "draw_pct": dr / n, "away_win_pct": aw / n,
        "over_2_5_pct": pct(lambda r: (r["FTHG"] + r["FTAG"]) > 2.5 if r["FTHG"] is not None and r["FTAG"] is not None else None),
        "over_1_5_pct": pct(lambda r: (r["FTHG"] + r["FTAG"]) > 1.5 if r["FTHG"] is not None and r["FTAG"] is not None else None),
        "under_2_5_pct": pct(lambda r: (r["FTHG"] + r["FTAG"]) < 2.5 if r["FTHG"] is not None and r["FTAG"] is not None else None),
        "btts_pct": pct(lambda r: (r["FTHG"] > 0 and r["FTAG"] > 0) if r["FTHG"] is not None and r["FTAG"] is not None else None),
        "both_halves_under_1_5_pct": pct(both_halves_u15),
        "both_halves_under_1_5_no_pct": (1 - pct(both_halves_u15)) if pct(both_halves_u15) is not None else None,
        "avg_goals_per_match": avg(lambda r: r["FTHG"] + r["FTAG"] if r["FTHG"] is not None and r["FTAG"] is not None else None),
        "avg_corners_per_match": avg(lambda r: r["HC"] + r["AC"] if r["HC"] is not None and r["AC"] is not None else None),
        "avg_cards_per_match": avg(lambda r: (r["HY"] or 0) + (r["AY"] or 0) + (r["HR"] or 0) + (r["AR"] or 0) if (r["HY"] is not None or r["AY"] is not None) else None),
        "avg_shots_per_match": avg(lambda r: r["HS"] + r["AS"] if r["HS"] is not None and r["AS"] is not None else None),
        "avg_shots_on_target_per_match": avg(lambda r: r["HST"] + r["AST"] if r["HST"] is not None and r["AST"] is not None else None),
        "avg_fouls_per_match": avg(lambda r: r["HF"] + r["AF"] if r["HF"] is not None and r["AF"] is not None else None),
        "avg_home_xg": avg(lambda r: r["HxG"]),
        "avg_away_xg": avg(lambda r: r["AxG"]),
        "xg_populated": sum(1 for r in rows if r["HxG"] is not None),
        "referee_populated": sum(1 for r in rows if r["Referee"]),
    }


def derive_teams(rows):
    teams = {}
    for r in rows:
        for side, team, gf, ga, xgf, xga, cf, ca, sh, sot, fo, cards in [
            ("home", r["HomeTeam"], r["FTHG"], r["FTAG"], r["HxG"], r["AxG"],
             r["HC"], r["AC"], r["HS"], r["HST"], r["HF"], (r["HY"] or 0) + (r["HR"] or 0)),
            ("away", r["AwayTeam"], r["FTAG"], r["FTHG"], r["AxG"], r["HxG"],
             r["AC"], r["HC"], r["AS"], r["AST"], r["AF"], (r["AY"] or 0) + (r["AR"] or 0)),
        ]:
            t = teams.setdefault(team, {"home": Counter(), "away": Counter(),
                                        "home_n": 0, "away_n": 0})
            t[side + "_n"] += 1
            c = t[side]
            if gf is not None:
                c["goals_for"] += gf; c["goals_against"] += ga
            if xgf is not None:
                c["xg_for"] += xgf; c["xg_against"] += xga; c["xg_n"] += 1
            if cf is not None:
                c["corners_for"] += cf; c["corners_against"] += ca; c["corners_n"] += 1
            if sh is not None:
                c["shots_for"] += sh; c["shots_n"] += 1
            if sot is not None:
                c["shots_on_target_for"] += sot
            if fo is not None:
                c["fouls_for"] += fo
            c["cards_for"] += cards
    out = {}
    for team, t in teams.items():
        def rate(counter, key, n):
            return (counter[key] / n) if n and key in counter else None
        hn, an = t["home_n"], t["away_n"]
        h, a = t["home"], t["away"]
        out[team] = {
            "matches_home": hn, "matches_away": an, "matches": hn + an,
            "goals_for_home": rate(h, "goals_for", hn),
            "goals_against_home": rate(h, "goals_against", hn),
            "goals_for_away": rate(a, "goals_for", an),
            "goals_against_away": rate(a, "goals_against", an),
            "xg_for_home": rate(h, "xg_for", h.get("xg_n", 0)) if h.get("xg_n") else None,
            "xg_against_home": rate(h, "xg_against", h.get("xg_n", 0)) if h.get("xg_n") else None,
            "xg_for_away": rate(a, "xg_for", a.get("xg_n", 0)) if a.get("xg_n") else None,
            "xg_against_away": rate(a, "xg_against", a.get("xg_n", 0)) if a.get("xg_n") else None,
            "corners_for_home": rate(h, "corners_for", h.get("corners_n", 0)) if h.get("corners_n") else None,
            "corners_against_home": rate(h, "corners_against", h.get("corners_n", 0)) if h.get("corners_n") else None,
            "corners_for_away": rate(a, "corners_for", a.get("corners_n", 0)) if a.get("corners_n") else None,
            "corners_against_away": rate(a, "corners_against", a.get("corners_n", 0)) if a.get("corners_n") else None,
            "shots_for_home": rate(h, "shots_for", h.get("shots_n", 0)) if h.get("shots_n") else None,
            "shots_for_away": rate(a, "shots_for", a.get("shots_n", 0)) if a.get("shots_n") else None,
            "shots_on_target_for_home": rate(h, "shots_on_target_for", h.get("shots_n", 0)) if h.get("shots_n") else None,
            "shots_on_target_for_away": rate(a, "shots_on_target_for", a.get("shots_n", 0)) if a.get("shots_n") else None,
            "fouls_for_home": rate(h, "fouls_for", hn),
            "fouls_for_away": rate(a, "fouls_for", an),
            "cards_for_home": rate(h, "cards_for", hn),
            "cards_for_away": rate(a, "cards_for", an),
        }
    return out


def derive_referees(rows):
    refs = {}
    for r in rows:
        if not r["Referee"]:
            continue
        d = refs.setdefault(r["Referee"], {"matches": 0, "yellows": 0, "reds": 0})
        d["matches"] += 1
        d["yellows"] += (r["HY"] or 0) + (r["AY"] or 0)
        d["reds"] += (r["HR"] or 0) + (r["AR"] or 0)
    return {k: {"matches": v["matches"],
                "yellows_per_game": v["yellows"] / v["matches"],
                "reds_per_game": v["reds"] / v["matches"],
                "cards_per_game": (v["yellows"] + v["reds"]) / v["matches"]}
            for k, v in refs.items()}


def build_mapping(fd_names, sr_names, fd_divisions=None,
                  sr_divisions=None):
    """fd_names: set of football-data team names; sr_names: set of Sportradar
    team names. fd_divisions: {fd_name: set of divisions the team appears
    in}; sr_divisions: {sr_name: set of divisions the team's events map
    to}. Both optional — without them the mapping is exactly the old
    behaviour. Returns (mapping, unmapped_fd, unmapped_sr, ambiguous,
    division_disambiguated).

    Division is ONLY a tie-breaker for a normalised name that matches
    two or more Sportradar teams (same name, two clubs, both in covered
    divisions, one playing): the candidate whose division set contains
    the football-data team's division wins; if no candidate — or more
    than one — is division-supported, the name stays ambiguous and is
    NEVER guessed. A unique match is never refused for a division
    mismatch (the day's events may not include the team's league
    division — cup fixtures)."""
    sr_by_norm = {}
    ambiguous_sr = defaultdict(set)
    for name in sr_names:
        n = normalize_name(name)
        ambiguous_sr[n].add(name)
    for n, names in ambiguous_sr.items():
        if len(names) == 1:
            sr_by_norm[n] = next(iter(names))
    mapping, unmapped_fd, ambiguous = {}, [], []
    division_disambiguated = []
    fd_divisions = fd_divisions or {}
    sr_divisions = sr_divisions or {}
    for fd in sorted(fd_names):
        n = normalize_name(fd)
        if n in ambiguous_sr and len(ambiguous_sr[n]) > 1:
            supported = []
            fd_divs = fd_divisions.get(fd) or set()
            if fd_divs:
                for cand in sorted(ambiguous_sr[n]):
                    if (sr_divisions.get(cand) or set()) & fd_divs:
                        supported.append(cand)
            if len(supported) == 1:
                mapping[fd] = supported[0]
                division_disambiguated.append({
                    "football_data": fd, "sportradar": supported[0],
                    "normalised": n,
                    "division": sorted(fd_divs),
                    "candidates": sorted(ambiguous_sr[n])})
                continue
            ambiguous.append({"football_data": fd, "normalised": n,
                              "candidates": sorted(ambiguous_sr[n]),
                              "division_supported": supported})
            continue
        if n in sr_by_norm:
            mapping[fd] = sr_by_norm[n]
        else:
            unmapped_fd.append(fd)
    unmapped_sr = sorted(n for n in sr_names if normalize_name(n) not in
                         {normalize_name(f) for f in fd_names})
    return mapping, unmapped_fd, unmapped_sr, ambiguous, \
        division_disambiguated


def country_of_event(ev):
    # Slim fixtures.json rows carry category_name and no stats block;
    # enriched events.json rows carry the gismo countrycode. Both are
    # the same identity field. Without the slim form every fixture
    # mapped to no division and the HxG/AxG join joined 0 fixtures
    # (19 and 20 Dec 2026) despite a 398-team cache.
    for key in ("category_name", "country", "country_name"):
        if ev.get(key):
            return ev[key]
    try:
        return ev["stats"]["match_info"][0]["data"]["match"]["teams"]["home"]["countrycode"]["name"]
    except Exception:
        return None


def division_for_event(ev):
    country = country_of_event(ev)
    league = (ev.get("league") or "").strip().lower()
    league = strip_accents(league)
    if not country:
        return None, "no country field (national team / international fixture)"
    key = (country.strip().lower(), league)
    div = COUNTRY_LEAGUE_TO_DIV.get(key)
    if div:
        return div, None
    return None, f"league not in the {len(DIVISIONS)} divisions ({country} {ev.get('league')})"


def fotmob_xg_present(ev):
    """True if the event already carries xG from FotMob (external block)."""
    ext = ev.get("external") or {}
    def scan(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k.lower() in ("xg", "expected_goals", "xgoals") and v not in (None, "", {}):
                    return True
                if scan(v):
                    return True
        elif isinstance(obj, list):
            for v in obj:
                if scan(v):
                    return True
        return False
    return scan(ext)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--events", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--force-download", action="store_true")
    args = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    out_dir = args.out or here
    run_date = (datetime.strptime(args.date, "%Y-%m-%d").date()
                if args.date else date.today())
    season = "2627"
    raw_dir = os.path.join(out_dir, "raw", season)
    os.makedirs(raw_dir, exist_ok=True)
    generated_at = datetime.now().isoformat(timespec="seconds")

    # 1. download
    dl_status = {}
    for div in DIVISIONS:
        _, status = download_division(season, div, raw_dir, force=args.force_download)
        dl_status[div] = status
        time.sleep(0.2)

    # 2. parse + staleness
    parsed, staleness = {}, {}
    for div in DIVISIONS:
        path = os.path.join(raw_dir, f"{div}.csv")
        rows = parse_csv(path) if os.path.exists(path) else []
        rows.sort(key=lambda r: (r["Date"], r["Time"] or ""))
        latest = rows[-1]["Date"] if rows else None
        days_old = ((run_date - datetime.strptime(latest, "%Y-%m-%d").date()).days
                    if latest else None)
        stale = days_old is None or days_old > 3
        staleness[div] = {"rows": len(rows), "latest_date": latest,
                          "earliest_date": rows[0]["Date"] if rows else None,
                          "days_old": days_old, "stale": stale,
                          "download_status": dl_status[div]}
        parsed[div] = {"division": div, "label": DIVISION_LABELS[div],
                       "row_count": len(rows), "latest_date": latest,
                       "earliest_date": rows[0]["Date"] if rows else None,
                       "referee_populated": sum(1 for r in rows if r["Referee"]),
                       "xg_populated": sum(1 for r in rows if r["HxG"] is not None),
                       "columns": list(rows[0].keys()) if rows else [],
                       "rows": rows}
    with open(os.path.join(out_dir, "parsed.json"), "w") as f:
        json.dump({"generated_at": generated_at, "run_date": run_date.isoformat(),
                   "source": "football-data.co.uk", "season": season,
                   "note": "No Pinnacle columns in 2026/27 files; closing consensus uses Avg/Max/Betfair Exchange only.",
                   "divisions": parsed}, f)

    # 3. team mapping (football-data names vs Sportradar names from events.json)
    events_path = args.events or os.path.join(
        os.path.expanduser("~"), "workspace", "daily-runs",
        run_date.isoformat(), "events.json")
    events = []
    # Never whole-load a huge enriched events.json (775 MB on 19 Dec
    # 2026; the refresh was killed, exit -9, and joined nothing).
    # The slim fixtures.json beside it carries every field this
    # module reads: eventId, home, away, league, category_name.
    if os.path.exists(events_path) and \
            os.path.getsize(events_path) > 50 * 1024 * 1024:
        slim = os.path.join(os.path.dirname(
            os.path.abspath(events_path)), "fixtures.json")
        if os.path.exists(slim):
            events_path = slim
    if os.path.exists(events_path):
        events = json.load(open(events_path))
        if isinstance(events, dict):
            events = events.get("fixtures", [])
    sr_names = set()
    sr_divisions = defaultdict(set)
    for ev in events:
        if ev.get("home"):
            sr_names.add(ev["home"])
        if ev.get("away"):
            sr_names.add(ev["away"])
        div, _reason = division_for_event(ev)
        if div:
            if ev.get("home"):
                sr_divisions[ev["home"]].add(div)
            if ev.get("away"):
                sr_divisions[ev["away"]].add(div)
    fd_names = set()
    fd_divisions = defaultdict(set)
    for div in DIVISIONS:
        for r in parsed[div]["rows"]:
            fd_names.add(r["HomeTeam"])
            fd_names.add(r["AwayTeam"])
            fd_divisions[r["HomeTeam"]].add(div)
            fd_divisions[r["AwayTeam"]].add(div)
    mapping, unmapped_fd, unmapped_sr, ambiguous, division_disambiguated = \
        build_mapping(fd_names, sr_names, fd_divisions, sr_divisions)
    # reverse index: Sportradar name -> football-data name
    sr_to_fd = {v: k for k, v in mapping.items()}
    with open(os.path.join(out_dir, "team_mapping.json"), "w") as f:
        json.dump({"generated_at": generated_at, "run_date": run_date.isoformat(),
                   "football_data_teams": len(fd_names),
                   "sportradar_teams_in_events": len(sr_names),
                   "mapped": len(mapping),
                   "mapping": mapping,
                   "unmapped_football_data_teams": unmapped_fd,
                   "unmapped_sportradar_teams": unmapped_sr,
                   "ambiguous": ambiguous,
                   "division_disambiguated": division_disambiguated,
                   "method": "normalisation (lowercase, de-accent, drop generic tokens FC/AFC/CF/SC/AC/AS/Real/Deportivo/Hellas/Olympique, Utd->United) + curated alias table; no guessed mappings. Division-aware: a normalised name matching two Sportradar teams is resolved by division, never guessed."}, f, indent=1)

    # 4. derive
    derived = {"generated_at": generated_at, "run_date": run_date.isoformat(),
               "source": "football-data.co.uk", "season": season,
               "closing_consensus_note": "No Pinnacle columns in 2026/27 files. Closing consensus uses Avg/Max/Betfair Exchange odds (AvgH/AvgD/AvgA, MaxH/MaxD/MaxA, AvgCH/AvgCD/AvgCA, AvgC>2.5/AvgC<2.5). Per-match closing rows live in parsed.json.",
               "staleness": staleness,
               "leagues": {}, "teams": {}, "referees": {}}
    for div in DIVISIONS:
        rows = parsed[div]["rows"]
        derived["leagues"][div] = derive_league(rows)
        derived["teams"][div] = derive_teams(rows)
        refs = derive_referees(rows)
        derived["referees"][div] = {
            "referee_data_carried": parsed[div]["referee_populated"] > 0,
            "referees_with_5_plus_games": {k: v for k, v in refs.items() if v["matches"] >= 5},
            "referee_count": len(refs)}
    with open(os.path.join(out_dir, "derived.json"), "w") as f:
        json.dump(derived, f)

    # 5. dry run over the day's fixtures
    dry = {"generated_at": generated_at, "run_date": run_date.isoformat(),
           "fixtures": len(events), "covered": 0, "blocks": []}
    for ev in events:
        div, reason = division_for_event(ev)
        if div is None:
            dry["blocks"].append({
                "eventId": ev.get("eventId"), "home": ev.get("home"),
                "away": ev.get("away"), "league": ev.get("league"),
                "covered": False, "reason": reason})
            continue
        dry["covered"] += 1
        lg = derived["leagues"][div]
        home_fd = sr_to_fd.get(ev.get("home"))
        away_fd = sr_to_fd.get(ev.get("away"))

        def team_rates(fd_name, assigned_div):
            """Rates for a team, searching other divisions if the team is not
            in the assigned division (the fixture's league label can be wrong
            in the source feed — e.g. Coventry v Ipswich labelled Premier
            League while both clubs are Championship). Returns
            (rates, division_found, mismatch_note)."""
            if not fd_name:
                return None, None, None
            if fd_name in derived["teams"].get(assigned_div, {}):
                return derived["teams"][assigned_div][fd_name], assigned_div, None
            for other_div, teams in derived["teams"].items():
                if fd_name in teams:
                    return teams[fd_name], other_div, (
                        f"team rates taken from {other_div} ({DIVISION_LABELS[other_div]}); "
                        f"fixture league label maps to {assigned_div} — label mismatch in source feed")
            return None, None, None

        home_rates, home_div, home_note = team_rates(home_fd, div)
        away_rates, away_div, away_note = team_rates(away_fd, div)
        refs = derived["referees"][div]
        # closing consensus availability for the division (past matches)
        past = parsed[div]["rows"]
        avg_rows = [r for r in past if r["AvgH"] is not None]
        overround = None
        if avg_rows:
            ors = [1 / r["AvgH"] + 1 / r["AvgD"] + 1 / r["AvgA"]
                   for r in avg_rows if r["AvgD"] and r["AvgA"]]
            overround = sum(ors) / len(ors) if ors else None
        dry["blocks"].append({
            "eventId": ev.get("eventId"), "home": ev.get("home"),
            "away": ev.get("away"), "league": ev.get("league"),
            "covered": True, "division": div,
            "division_label": DIVISION_LABELS[div],
            "stale": staleness[div]["stale"],
            "data_through": staleness[div]["latest_date"],
            "league_base_rates": lg,
            "shrinkage_targets": {
                "league_avg_goals_per_match": lg.get("avg_goals_per_match"),
                "league_avg_corners_per_match": lg.get("avg_corners_per_match"),
                "league_avg_cards_per_match": lg.get("avg_cards_per_match"),
                "league_avg_shots_per_match": lg.get("avg_shots_per_match"),
                "league_over_2_5_pct": lg.get("over_2_5_pct"),
                "league_btts_pct": lg.get("btts_pct"),
                "league_both_halves_under_1_5_pct": lg.get("both_halves_under_1_5_pct")},
            "home_team": {"sportradar_name": ev.get("home"),
                          "football_data_name": home_fd,
                          "mapped": home_fd is not None,
                          "rates_from_division": home_div,
                          "rates_note": home_note,
                          "season_rates": home_rates},
            "away_team": {"sportradar_name": ev.get("away"),
                          "football_data_name": away_fd,
                          "mapped": away_fd is not None,
                          "rates_from_division": away_div,
                          "rates_note": away_note,
                          "season_rates": away_rates},
            "both_halves": {
                "league_under_1_5_pct": lg.get("both_halves_under_1_5_pct"),
                "league_under_1_5_no_pct": lg.get("both_halves_under_1_5_no_pct"),
                "measured_from": "half-time goals (HTHG/HTAG) in this division",
                "matches_basis": lg.get("matches")},
            "xg": {
                "home_season_xg_for": (home_rates or {}).get("xg_for_home"),
                "home_season_xg_against": (home_rates or {}).get("xg_against_home"),
                "away_season_xg_for": (away_rates or {}).get("xg_for_away"),
                "away_season_xg_against": (away_rates or {}).get("xg_against_away"),
                "fotmob_xg_already_present": fotmob_xg_present(ev),
                "note": "football-data xG fills the gap where FotMob has none"},
            "closing_consensus": {
                "available": bool(avg_rows),
                "matches_with_avg_odds": len(avg_rows),
                "mean_avg_1x2_overround": overround,
                "note": "Avg/Max/Betfair Exchange closing odds; no Pinnacle in 2026/27 files"},
            "referee": {
                "division_carries_referee": refs["referee_data_carried"],
                "referees_tracked_5_plus_games": refs["referee_count"],
                "note": "fixture referee is not known pre-match; use division referee averages only"},
        })
    with open(os.path.join(out_dir, f"dryrun_{run_date.isoformat()}.json"), "w") as f:
        json.dump(dry, f)

    force_failed = [d for d, s in dl_status.items()
                    if s.startswith("force_failed")] \
        if args.force_download else []
    coverage = {"generated_at": generated_at, "run_date": run_date.isoformat(),
                "fixtures": len(events), "covered": dry["covered"],
                "coverage_pct": (100 * dry["covered"] / len(events)) if events else 0,
                "by_division": dict(Counter(b.get("division") for b in dry["blocks"] if b.get("covered"))),
                "mapped_teams": len(mapping), "football_data_teams": len(fd_names),
                "unmapped_football_data_teams": len(unmapped_fd),
                "unmapped_sportradar_teams": len(unmapped_sr),
                "ambiguous_mappings": len(ambiguous),
                "division_disambiguated": len(division_disambiguated),
                "stale_divisions": [d for d, s in staleness.items() if s["stale"]],
                "failed_downloads": [d for d, s in dl_status.items() if s != "downloaded" and s != "cached"],
                "force_download": args.force_download,
                "force_failed_downloads": force_failed,
                "out_of_season_divisions": OUT_OF_SEASON,
                "staleness": staleness}
    with open(os.path.join(out_dir, "coverage.json"), "w") as f:
        json.dump(coverage, f, indent=1)

    print(f"run date: {run_date.isoformat()}")
    print(f"fixtures: {len(events)}, covered: {dry['covered']} "
          f"({coverage['coverage_pct']:.1f}%)")
    print(f"by division: {coverage['by_division']}")
    print(f"team mapping: {len(mapping)}/{len(fd_names)} football-data teams mapped; "
          f"{len(unmapped_fd)} unmapped; {len(unmapped_sr)} Sportradar teams unmapped; "
          f"{len(ambiguous)} ambiguous")
    print(f"stale divisions: {coverage['stale_divisions'] or 'none'}")
    print(f"failed downloads: {coverage['failed_downloads'] or 'none'}")
    print(f"out-of-season divisions (not downloaded, not stale): "
          f"{OUT_OF_SEASON}")
    if args.force_download:
        print(f"force-download: "
              f"{len([d for d, s in dl_status.items() if s == 'downloaded'])} "
              f"refreshed; force-failed: {force_failed or 'none'} "
              f"(old files kept)")


if __name__ == "__main__":
    main()
