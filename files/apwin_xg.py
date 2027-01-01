#!/usr/bin/env python3
"""F-355 APWin season xG/xGA — SHADOW ONLY.

Peter approved 13 Dec 2026 09:53 WAT "Wire APWin xG in free, shadow first".
Probe: ~/workspace/scratch/firecrawl-xg-probe-2026-12-13/REPORT.md
(23/30 valid, senior 84.6%, method undocumented, differs from Football
Charts). Rules enforced here:
- separate fields apwin_xg/apwin_xga, NEVER blended into `xg`, never
  overwrites FotMob/Football Charts values;
- identity gate: alias map + seniority match (no senior page for
  youth/reserve, no II/B page for senior), exact slug only, no guessing;
  strict slug and title proof at acceptance and again at stamp time,
  wrong-team rows refuse by name (1 Jan 2027: a shared prefix such
  as Hapoel or Maccabi is never identity proof);
- freshness gate: current season only, matches played + as-of stored;
- shadow flag ON: fetch/store/log coverage + would-be lambda diffs;
  selections/probabilities/confidence unchanged. Kill switch in config.
- failure = disclosed unavailable, never blocks the board, never invents.
APWin ToS for paid-service reliance is a Peter/counsel call (shadow now).
"""
import argparse, concurrent.futures, datetime, html, json, math, os, re
import subprocess, sys, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = "APWin"
METHOD = "APWin season xG/xGA (method unknown, shadow)"

def load_config(path=None):
    p = path or os.path.join(HERE, "apwin_xg_config.json")
    try:
        return json.load(open(p))
    except Exception:
        return {"enabled": True, "shadow": True, "kill_switch": False,
                "cache_ttl_days": 3, "budget_seconds": 2700,
                "concurrency": 4, "pace_seconds": 0.5}

def load_aliases(path=None):
    p = path or os.path.join(HERE, "apwin_aliases.json")
    try:
        d = json.load(open(p))
        return {k: v for k, v in d.items() if not k.startswith("_")}
    except Exception:
        return {}

def norm(name):
    s = html.unescape(str(name or ""))
    for a, b in (("ı", "i"), ("ø", "o"), ("æ", "ae"), ("ß", "ss"),
                 ("đ", "d"), ("ł", "l"), ("þ", "th")):
        s = s.replace(a, b).replace(a.upper(), b)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    # Apostrophe names join, never split: Ra`anana and Ra'anana are
    # one token, matching the raanana slug token.
    s = re.sub(r"['`\u2019]", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()

def slugify(name):
    return norm(name).replace(" ", "-")

_YOUTH = re.compile(r"\b(u1[5-9]|u2[0-3]|under[- ]?\d+|youth|academy|juvenil|primavera)\b")
_RESERVE = re.compile(r"\b(ii|b|reserve|reserves|castilla|atletic|atletico b)\b$")
_WOMEN = re.compile(r"\b(women|ladies|femenino|feminin|frauen|dames)\b")

def seniority(name):
    n = norm(name)
    if _YOUTH.search(n):
        return "youth"
    if _WOMEN.search(n):
        return "women"
    if _RESERVE.search(n) or n.endswith(" ii"):
        return "reserve"
    return "senior"

def _slug_seniority(slug):
    s = slug.replace("-", " ")
    if _YOUTH.search(s):
        return "youth"
    if _WOMEN.search(s):
        return "women"
    if re.search(r"\b(ii|reserve|reserves)\b$", s):
        return "reserve"
    return "senior"

def identity_ok(team, slug, league=""):
    """Seniority of page must match seniority of fixture team."""
    want, got = seniority(team), _slug_seniority(slug)
    if want != got:
        return False, f"identity_seniority_mismatch team={want} page={got} slug={slug}"
    return True, "ok"

def resolve_slug(team, slug_index, aliases=None):
    aliases = load_aliases() if aliases is None else aliases
    cand = aliases.get(norm(team))
    if cand and cand in slug_index:
        return cand
    exact = slugify(team)
    # Deterministic affix variants (APWin slugs carry fc/cf/sc/fk/ss/as
    # affixes SportyBet names omit). Order fixed; seniority must match.
    variants = [exact, f"{exact}-fc", f"fc-{exact}", f"afc-{exact}",
                f"{exact}-cf", f"{exact}-sc", f"{exact}-fk", f"{exact}-sk",
                f"ss-{exact}", f"as-{exact}"]
    for v in variants:
        if v in slug_index and identity_ok(team, v)[0]:
            return v
    # Unique token-superset candidate with matching seniority; ambiguous
    # (e.g. Norwich City vs Norwich United) is rejected, never guessed.
    toks = set(exact.split("-")) - {"fc", "cf", "sc", "afc"}
    if toks:
        cands = [s for s in slug_index
                 if toks <= set(s.split("-")) and identity_ok(team, s)[0]
                 and not (set(s.split("-")) & {"women", "girls", "femenino"})]
        if len(cands) == 1:
            return cands[0]
    return None

def slug_token_index(slug_index):
    """Token to slugs inverted index. Candidate lookup over the full
    14k slug set per team otherwise dominates the shadow budget."""
    index = {}
    for slug in slug_index:
        for token in set(slug.split("-")):
            index.setdefault(token, []).append(slug)
    return index

def candidate_slugs(team, slug_index, aliases=None, limit=5, token_index=None):
    """Ranked identity candidates: alias/exact/affix first, then slugs
    containing every distinctive team token, then first-token matches.
    Caller MUST league-verify fetched pages before accepting."""
    aliases = load_aliases() if aliases is None else aliases
    out = []
    cand = aliases.get(norm(team))
    if cand and cand in slug_index:
        out.append(cand)
    exact = slugify(team)
    for v in [exact, f"{exact}-fc", f"fc-{exact}", f"afc-{exact}",
              f"{exact}-cf", f"{exact}-sc", f"{exact}-fk", f"{exact}-sk",
              f"ss-{exact}", f"as-{exact}"]:
        if v in slug_index and v not in out and identity_ok(team, v)[0]:
            out.append(v)
    toks = [t for t in exact.split("-") if t not in ("fc", "cf", "sc", "afc") and len(t) > 2]
    if toks:
        token_index = token_index or slug_token_index(slug_index)
        # Rank by distinctive-token overlap, then fewest extra slug
        # tokens. First-token order put casa-sport ahead of
        # casa-pia-ac for Casa Pia Lisbon and royal-antwerp ahead of
        # any Charleroi slug; overlap ranking fixes both. Identity,
        # title, league and freshness gates still decide acceptance:
        # a ranked candidate is a fetch order, never a guess.
        # Slugs containing every distinctive token first (the old
        # behaviour that found most hits), then overlap-ranked fill.
        pools = [set(token_index.get(t, [])) for t in toks]
        common = set.intersection(*pools) if pools else set()
        for slug in sorted(common, key=lambda x: (len(x.split("-")), x)):
            if slug not in out and identity_ok(team, slug)[0]:
                out.append(slug)
        pool = set()
        for t in toks:
            if len(t) >= 4:
                pool |= set(token_index.get(t, []))
        tok_set = set(toks)
        def _score(slug):
            st = set(slug.split("-"))
            return (-len(tok_set & st), len(st - tok_set),
                    len(st), slug)
        for slug in sorted(pool, key=_score):
            if slug not in out and identity_ok(team, slug)[0] and \
                    len(tok_set & set(slug.split("-"))) >= 1:
                out.append(slug)
            if len(out) >= limit:
                break
    return out[:limit]

_CUP = re.compile(r"\b(cup|coupe|copa|pokal|trophy|champions league|europa league|conference league|libertadores|sudamericana|caf |afc champions)\b")
_LEAGUE_ALIASES = [
    ({"liga leumit", "national league"}, {"israel"}),
    ({"super lig", "turkish super league", "turkiye super lig"},
     {"turkiye", "turkey"}),
    ({"liga 1", "super league", "romanian super league"},
     {"romania"}),
    ({"la liga", "laliga", "primera division"}, {"spain"}),
    ({"premier league", "english premier league", "epl"},
     {"england"}),
]
def _league_key(x):
    x = re.sub(r"20\d\d(/\d\d)?", "", str(x or ""))
    return norm(x.split(",")[0]).strip()
_GENERIC = {"fc","cf","sc","sk","fk","afc","ac","as","ss","us","cd",
            "sd","rc","ca","vv","bk","if","sv","tsv","vfl","vfb",
            "bsc","gnk","hnk","standings","matches","stats","results",
            "apwin","and","the","de","du","et","of","women"}
_DISTINCT_SUFFIX = {"rangers","united","city","rovers","wanderers",
                    "athletic","albion","hotspur","county","town"}
def _core_tokens(text):
    out = set()
    for t in norm(str(text or "").replace("-", " ")).split():
        if t in ("ii", "b", "reserve", "reserves"):
            t = "reserve"
        if t not in _GENERIC and not t.isdigit() and len(t) > 1:
            out.add(t)
    return out
def _subset_or_suffix(team_core, other_core):
    """Other core inside team core, or team core inside other core
    with only allowed suffix extras (City, United, Town...)."""
    if not other_core:
        return False
    if other_core <= team_core:
        return True
    return team_core <= other_core and \
        (other_core - team_core) <= _DISTINCT_SUFFIX

def _ordered_core(team):
    core = _core_tokens(team)
    return [t for t in norm(team).split() if t in core]

def _name_agrees(team, other_core):
    """Distinguishing agreement, not one shared word.

    Other core inside team core only when every missing word is
    a trailing place word. A missing distinguishing suffix
    (City in Manchester City, United in Manchester United)
    refuses, because the shared city word alone names two
    clubs. Team core inside other core only with allowed
    suffix extras (Norwich City for Norwich).
    """
    team_core = _core_tokens(team)
    if not other_core or not team_core:
        return False
    if team_core <= other_core:
        return (other_core - team_core) <= _DISTINCT_SUFFIX
    if not other_core <= team_core:
        return False
    missing = team_core - other_core
    if missing & _DISTINCT_SUFFIX:
        return False
    ordered = _ordered_core(team)
    trailing = set(ordered[len(ordered) - len(missing):]) \
        if missing else set()
    if not missing <= trailing:
        return False
    # Trailing distinguishing words are not place words: Paris
    # Saint Germain is not Paris FC, Sheffield Wednesday is not
    # Sheffield FC. A missing trailing word is allowed only as
    # a known place suffix, or when at least two distinctive
    # words remain shared (Casa Pia Lisbon, Leyton Orient London).
    # Only a known place suffix may be missing. Two shared words
    # never prove the other club: Los Angeles Galaxy is not
    # Los Angeles FC.
    return missing <= {"enschede", "lisbon", "london"}

_WEAK_TOKENS = {"hapoel", "maccabi", "beitar", "bnei", "ironi",
                "real", "united", "city", "athletic", "sporting",
                "olympic", "national", "royal", "club", "al",
                "town", "rovers", "wanderers", "albion", "county",
                "rangers", "hotspur"}

def _distinctive(shared):
    return any(len(t) >= 3 and t not in _WEAK_TOKENS for t in shared)

def identity_proof(team, slug, title, aliases=None):
    """Strict identity proof for one shadow side.

    Returns (ok, reason). The slug core and the page title core
    must each sit inside the team core, or carry the team core
    plus only allowed suffix extras. A shared prefix (Hapoel,
    Maccabi, Ironi) proves nothing: Hapoel Haifa is not Hapoel
    Afula. A verified alias map entry is proof for spelling
    variants, provided the title still shares a distinctive
    token. Missing title is missing proof and refuses.
    """
    if not slug:
        return False, "identity_wrong_team"
    if not title:
        return False, "identity_provenance_incomplete"
    if not identity_ok(team, slug)[0]:
        return False, "identity_wrong_team"
    team_core = _core_tokens(team)
    slug_core = _core_tokens(slug)
    title_core = _core_tokens(title)
    if not team_core or not slug_core or not title_core:
        return False, "identity_wrong_team"
    aliases = load_aliases() if aliases is None else aliases
    if aliases.get(norm(team)) == slug:
        # Alias is a reviewed identity assertion, never a bypass:
        # title must name the slug club and share a distinctive
        # token with the team. A shared prefix or city word alone
        # (Hapoel, Madrid) verifies nothing.
        if not (_subset_or_suffix(slug_core, title_core)
                or _subset_or_suffix(title_core, slug_core)):
            return False, "identity_wrong_team"
        if not _distinctive(title_core & team_core):
            return False, "identity_wrong_team"
        # The first identity word may never be missing (Real in
        # Real Madrid against Atletico Madrid). A trailing place
        # word may be missing (Lisbon in Casa Pia Lisbon).
        ordered = [t for t in norm(team).split()
                   if t in team_core and len(t) > 2]
        if ordered and ordered[0] not in title_core | slug_core:
            return False, "identity_wrong_team"
        # A distinguishing suffix the team does not carry
        # (United for Manchester City) names the other club.
        extra_suffix = ((slug_core | title_core) & _DISTINCT_SUFFIX) \
            - team_core
        if extra_suffix:
            return False, "identity_wrong_team"
        missing_suffix = (team_core & _DISTINCT_SUFFIX) \
            - (slug_core | title_core)
        if missing_suffix:
            return False, "identity_wrong_team"
        missing_words = {t for t in team_core
                         if len(t) >= 2
                         and t not in slug_core | title_core}
        if missing_words and not _name_agrees(
                team, (slug_core | title_core) & team_core):
            return False, "identity_wrong_team"
        return True, "verified_alias"
    if not _name_agrees(team, slug_core):
        return False, "identity_wrong_team"
    if not _name_agrees(team, title_core):
        return False, "identity_wrong_team"
    # A shared prefix alone is never proof: slug hapoel and title
    # Hapoel must not verify Hapoel Afula and Hapoel Haifa alike.
    if not _distinctive(slug_core & team_core):
        return False, "identity_wrong_team"
    if not _distinctive(title_core & team_core):
        return False, "identity_wrong_team"
    return True, "verified"

def title_ok(team, title, slug=None, aliases=None):
    """Page title must name this team under the strict proof.

    Short title forms pass (Twente for FC Twente Enschede, Norwich
    City for Norwich). Extra place tokens refuse as an honest
    miss until a verified alias exists. Missing title refuses:
    no title means no identity proof.
    """
    if slug:
        return identity_proof(team, slug, title, aliases=aliases)[0]
    if not title:
        return False
    team_core, title_core = _core_tokens(team), _core_tokens(title)
    return bool(team_core and title_core
                and _subset_or_suffix(team_core, title_core))

_LEAGUE_CATEGORY_ALIASES = {
    ("turkiye", "super lig"): {"turkish league"},
    ("turkey", "super lig"): {"turkish league"},
    ("nigeria", "premier league"): {"npfl"},
    ("romania", "superliga"): {"liga 1"},
    ("greece", "super league"): {"greek super league"},
    ("switzerland", "super league"): {"swiss super league"},
    ("spain", "laliga 2"): {"la liga 2"},
    ("scotland", "premiership"): {"scottish premiership", "premiership"},
    ("israel", "national league"): {"liga leumit"},
    ("israel", "premier league"): {"israeli premier league"},
}
_LEAGUE_GENERIC = {"league", "premier", "national", "division",
                   "cup", "pro", "football"}
def league_ok(performance, league, category=None):
    # Missing performance is missing identity evidence and refuses.
    # Generic words never count as overlap: Israeli Premier League
    # does not match National League on the word league alone.
    if not performance or not league:
        return False
    perf_key = _league_key(performance)
    cat = norm(category or "")
    # Category-aware aliases from miss-log evidence (20 Dec 2026:
    # Turkish league for Super Lig, NPFL for Nigerian Premier
    # League, Liga 1 for Romanian Superliga). NPFL under any other
    # category is a wrong-country page and rejects outright.
    if perf_key == "npfl" and cat != "nigeria":
        return False
    if perf_key in _LEAGUE_CATEGORY_ALIASES.get(
            (cat, _league_key(league)), set()):
        return True
    if _CUP.search(norm(league)):
        return True  # cup/continental: performance league is domestic league; title+seniority gate identity
    pk, lk = _league_key(performance), _league_key(league)
    # Division markers are identity: Serie B is not Serie A,
    # Ligue 2 is not Ligue 1, La Liga 2 is not La Liga.
    _markers = {"a", "b", "c", "d", "1", "2", "3"}
    if (set(pk.split()) & _markers) != (set(lk.split()) & _markers) \
            and (set(pk.split()) - _markers) & (set(lk.split()) - _markers):
        return False
    if pk == lk == "premier league" and cat and cat != "england":
        return False
    _country_prefix = {
        "english": {"england"}, "israeli": {"israel"},
        "scottish": {"scotland"}, "turkish": {"turkiye", "turkey"},
        "romanian": {"romania"}, "greek": {"greece"},
        "swiss": {"switzerland"}, "spanish": {"spain"},
        "nigerian": {"nigeria"}}
    first = pk.split()[0] if pk.split() else ""
    if first in _country_prefix and cat \
            and cat not in _country_prefix[first]:
        return False
    for group, cats in _LEAGUE_ALIASES:
        if pk in group and lk in group:
            # Alias groups bind category: Liga Leumit never
            # matches an English National League fixture.
            return not cat or cat in cats
    perf = re.sub(r"20\d\d(/\d\d)?", "", str(performance))
    at = {t for t in norm(perf).split()
          if t not in _LEAGUE_GENERIC and not t.isdigit()}
    bt = {t for t in norm(str(league).split(",")[0]).split()
          if t not in _LEAGUE_GENERIC and not t.isdigit()}
    if not at or not bt:
        # Both sides generic only (Premier League against Premier
        # League) already passed the alias groups above. Anything
        # else with no distinctive token is not identity evidence.
        return pk == lk
    return len(at & bt) * 2 >= len(bt)

def parse_team_page(md):
    md = md or ""
    xg = re.search(r"Expected goals \(xG\):(?:</strong>)?\**\s*([0-9.]+)", md)
    xga = re.search(r"Expected goals against \(xGA\):(?:</strong>)?\**\s*([0-9.]+)", md)
    mp = re.search(r"Matches played:(?:</strong>)?\**\s*(\d+)", md)
    perf = re.search(r"Performance in ([^<\n]{3,80}?)(?:</h\d>|\n|$)", md)
    seas = re.search(r"(20\d\d/\d\d|20\d\d) Season", md) or (re.search(r"Performance in [^<\n]*?\b(20\d\d/\d\d|20\d\d)\b", md))
    title = re.search(r"^# (.+)$", md, re.M) or re.search(r"<title>([^<]+)</title>", md)
    return {
        "apwin_xg": float(xg.group(1)) if xg else None,
        "apwin_xga": float(xga.group(1)) if xga else None,
        "matches_played": int(mp.group(1)) if mp else None,
        "performance": perf.group(1).strip() if perf else None,
        "season": seas.group(1) if seas else None,
        "page_title": title.group(1).strip() if title else None,
        "source": SOURCE, "method": METHOD,
    }

def freshness_ok(row, run_date):
    """Current season only. Split seasons 2026/27 from Aug 2026;
    calendar seasons carry the run year (or year-1 in Jan-Feb)."""
    season = row.get("season")
    if not season:
        return False, "stale_no_season"
    if not isinstance(season, str) or not re.fullmatch(
            r"20\d\d(/\d\d)?", season.strip()):
        return False, "stale_malformed_season"
    season = season.strip()
    try:
        d = datetime.date.fromisoformat(str(run_date)[:10])
    except Exception:
        d = datetime.date.today()
    if "/" in season:
        start = int(season[:4])
        if int(season[5:7]) != (start + 1) % 100:
            return False, "stale_malformed_season"
        cur_start = d.year if d.month >= 7 else d.year - 1
        if start != cur_start:
            return False, f"stale_season {season} expected {cur_start}/{str(cur_start+1)[2:]}"
    else:
        y = int(season)
        if y not in (d.year, d.year - 1 if d.month <= 2 else d.year):
            return False, f"stale_season {season} run {d.year}"
    mp = row.get("matches_played")
    if not isinstance(mp, int) or isinstance(mp, bool) \
            or mp <= 0 or mp > 100:
        return False, "stale_no_matches"
    return True, "ok"

def fetch_slug(slug, timeout=30):
    """Direct HTML via curl first (parser handles it, about 3s a page);
    Firecrawl Local markdown fallback. Public pages only."""
    url = f"https://www.apwin.com/team/{slug}/"
    env = dict(os.environ, FIRECRAWL_CLOUD="off")
    for k in ("http_proxy", "https_proxy", "all_proxy",
              "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        env.setdefault(k, "http://127.0.0.1:18080")
    try:
        p = subprocess.run(["curl", "-sL", "--max-time", str(timeout),
                            "-A", "Mozilla/5.0", url],
                           capture_output=True, text=True, timeout=timeout + 10, env=env)
        if p.returncode == 0 and len(p.stdout) > 1000:
            return p.stdout  # direct HTML, parser handles it; text conversion lost headings
    except Exception:
        pass
    fc = os.path.expanduser("~/.cargo/bin/firecrawl-local")
    if os.path.exists(fc):
        try:
            p = subprocess.run([fc, "scrape", url, "--markdown", "--browser", "never"],
                               capture_output=True, text=True, timeout=timeout, env=env)
            if p.returncode == 0 and len(p.stdout) > 1000:
                return p.stdout
        except Exception:
            pass
    return None

def _html_to_text(html):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", "\n", t)
    t = re.sub(r"Expected goals \(xG\)\s*:?\s*\n?\s*([0-9.]+)",
               r"Expected goals (xG):** \1", t)
    t = re.sub(r"Expected goals against \(xGA\)\s*:?\s*\n?\s*([0-9.]+)",
               r"Expected goals against (xGA):** \1", t)
    t = re.sub(r"Matches played\s*:?\s*\n?\s*(\d+)", r"Matches played: \1", t)
    t = re.sub(r"(20\d\d/\d\d|20\d\d) Season", r"\1 Season", t)
    return t

def load_slug_index(cache_path, fetch_text=None, ttl_days=7):
    """Team slug index from APWin sitemaps, cached. Empty set on failure
    (disclosed miss for every team, board never blocked)."""
    try:
        if os.path.exists(cache_path):
            age = time.time() - os.path.getmtime(cache_path)
            if age < ttl_days * 86400:
                return set(json.load(open(cache_path)))
    except Exception:
        pass
    slugs = set()
    fetch_text = fetch_text or (lambda u: _curl_text(u))
    for i in range(1, 7):
        txt = fetch_text(f"https://www.apwin.com/sitemap_teams_{i}.xml") or ""
        found = set(re.findall(r"apwin\.com/team/([a-z0-9-]+)", txt))
        if not found:
            break
        slugs |= found
    if slugs:
        try:
            json.dump(sorted(slugs), open(cache_path, "w"))
        except Exception:
            pass
    return slugs

def _curl_text(url, timeout=60):
    env = dict(os.environ)
    for k in ("http_proxy", "https_proxy", "all_proxy",
              "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        env.setdefault(k, "http://127.0.0.1:18080")
    try:
        p = subprocess.run(["curl", "-sL", "--max-time", str(timeout), url],
                           capture_output=True, text=True, timeout=timeout + 10, env=env)
        return p.stdout if p.returncode == 0 else ""
    except Exception:
        return ""

def run_shadow(fixtures, run_dir, run_date, config=None, slug_index=None,
               fetch=None, budget_s=None, aliases=None):
    cfg = config or load_config()
    os.makedirs(run_dir, exist_ok=True)
    out_path = os.path.join(run_dir, "apwin_xg_shadow.json")
    base = {"shadow": True, "affects_selections": False, "source": SOURCE,
            "method": METHOD, "run_date": str(run_date),
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    if cfg.get("kill_switch") or not cfg.get("enabled", True):
        out = dict(base, status="kill_switch", fixtures={}, coverage={})
        json.dump(out, open(out_path, "w"), indent=1)
        return out
    fetch = fetch or fetch_slug
    if slug_index is None:
        slug_index = load_slug_index(os.path.join(run_dir, "apwin_slug_index.json"))
    aliases = load_aliases() if aliases is None else aliases
    budget = budget_s if budget_s is not None else cfg.get("budget_seconds", 2700)
    deadline = time.time() + budget
    # unique teams with league + seniority
    teams = {}
    for f in fixtures:
        for side in ("home", "away"):
            name = f.get(side)
            if name and name not in teams:
                teams[name] = (f.get("league", ""),
                               f.get("category_name", ""))
    # cache
    cache_path = os.path.join(run_dir, "apwin_xg_cache.json")
    try:
        cache = json.load(open(cache_path))
    except Exception:
        cache = {}
    ttl = cfg.get("cache_ttl_days", 3) * 86400
    results, misses, rejects = {}, [], []
    todo = []
    token_index = slug_token_index(slug_index)
    for name, (league, category) in teams.items():
        cands = candidate_slugs(name, slug_index, aliases, token_index=token_index)
        if not cands:
            misses.append({"team": name, "league": league, "reason": "no_slug"})
            continue
        slug = cands[0]
        c = cache.get(slug)
        if c and time.time() - c.get("_fetched_epoch", 0) < ttl:
            row = dict(c)
            if freshness_ok(row, run_date)[0] and row.get("apwin_xg") is not None \
                    and identity_proof(name, slug, row.get("page_title"),
                                       aliases=aliases)[0] \
                    and league_ok(row.get("performance"), league,
                                  category=category):
                row["identity"] = "verified"
                results[name] = row
                continue
        todo.append((name, league, category, cands))
    def work(item):
        name, league, category, cands = item
        last_row, last_status, last_slug = None, "fetch_fail", cands[0]
        for slug in cands:
            if time.time() > deadline:
                return name, league, slug, last_row, "budget_exceeded"
            c = cache.get(slug)
            if c and time.time() - c.get("_fetched_epoch", 0) < ttl:
                row = dict(c)
            else:
                md = fetch(slug)
                if not md:
                    last_status, last_slug = "fetch_fail", slug
                    continue
                row = parse_team_page(md)
                row.update(slug=slug, url=f"https://www.apwin.com/team/{slug}/",
                           as_of=str(run_date), _fetched_epoch=time.time())
            last_row, last_slug = row, slug
            if row.get("apwin_xg") is None or row.get("apwin_xga") is None:
                last_status = "page_no_xg"
                continue
            proof_ok, proof_reason = identity_proof(
                name, slug, row.get("page_title"), aliases=aliases)
            if not proof_ok:
                last_status = proof_reason
                continue
            if not league_ok(row.get("performance"), league, category=category):
                last_status = "identity_league_mismatch"
                continue
            ok, why = freshness_ok(row, run_date)
            if not ok:
                last_status = why
                continue
            row["identity"] = "verified"
            return name, league, slug, row, "hit"
        return name, league, last_slug, last_row, last_status
    if todo:
        with concurrent.futures.ThreadPoolExecutor(
                max_workers=max(1, cfg.get("concurrency", 4))) as ex:
            for name, league, slug, row, status in ex.map(work, todo):
                if row:
                    cache[slug] = row
                if status == "hit":
                    results[name] = row
                elif status.startswith(("stale", "identity")):
                    rejects.append({
                        "team": name, "league": league,
                        "reason": status, "slug": slug,
                        "page_title": (row or {}).get("page_title")})
                else:
                    misses.append({"team": name, "league": league, "reason": status})
                time.sleep(cfg.get("pace_seconds", 0.5) / max(1, cfg.get("concurrency", 4)))
    try:
        json.dump(cache, open(cache_path, "w"))
    except Exception:
        pass
    # per-fixture sidecar + would-be lambda (shadow only)
    fx_out, both, any_side = {}, 0, 0
    _seen_fx = set()
    for f in fixtures:
        _eid = f.get("eventId") or f"{f.get('home')} v {f.get('away')}"
        if _eid in _seen_fx:
            continue
        _seen_fx.add(_eid)
        eid = f.get("eventId") or f"{f.get('home')} v {f.get('away')}"
        h, a = results.get(f.get("home")), results.get(f.get("away"))
        if h and a and h.get("slug") and h.get("slug") == a.get("slug") \
                and norm(f.get("home")) != norm(f.get("away")):
            rejects.append({
                "team": f.get("away"), "league": f.get("league"),
                "reason": "identity_same_slug_both_sides",
                "slug": h.get("slug"),
                "page_title": h.get("page_title"),
                "fixture": "%s v %s" % (f.get("home"), f.get("away"))})
            h = a = None
        if h and a:
            both += 1
        if h or a:
            any_side += 1
        row = {"home_team": f.get("home"), "away_team": f.get("away"),
               "league": f.get("league"),
               "category_name": f.get("category_name"),
               "home": _public(h), "away": _public(a)}
        if h and a:
            row["shadow_lambda_home"] = round(math.sqrt(h["apwin_xg"] * a["apwin_xga"]), 3)
            row["shadow_lambda_away"] = round(math.sqrt(a["apwin_xg"] * h["apwin_xga"]), 3)
        fx_out[eid] = row
    def cov(names):
        n = len(names)
        c = sum(1 for t in names if t in results)
        return {"teams": n, "covered": c, "pct": round(100 * c / n, 1) if n else 0.0}
    senior = [t for t in teams if seniority(t) == "senior"]
    nonsenior = [t for t in teams if seniority(t) != "senior"]
    miss_by_league = {}
    for m in misses + rejects:
        miss_by_league[m["league"]] = miss_by_league.get(m["league"], 0) + 1
    coverage = {
        "fixtures": len(fx_out), "fixtures_both_teams": both,
        "fixtures_any_team": any_side,
        "raw_fixture_rows": len(fixtures),
        "duplicate_fixture_rows": len(fixtures) - len(fx_out),
        "denominator_basis": "unique_event_id",
        "population": "full_fixtures",
        "fixtures_both_pct": round(100 * both / len(fx_out), 1) if fx_out else 0.0,
        "teams": len(teams), "teams_covered": len(results),
        "teams_pct": round(100 * len(results) / len(teams), 1) if teams else 0.0,
        "senior": cov(senior), "non_senior": cov(nonsenior),
        "identity_or_freshness_rejections": len(rejects),
        "misses": len(misses),
        "misses_by_league_top": dict(sorted(miss_by_league.items(),
                                            key=lambda kv: -kv[1])[:20]),
    }
    out = dict(base, status="ok", coverage=coverage, shadow_clock=shadow_day_report(run_date, coverage), fixtures=fx_out,
               misses=misses, rejections=rejects)
    json.dump(out, open(out_path, "w"), indent=1)
    return out


def _valid_shadow_value(value):
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value) and value > 0)


def _shadow_both(row):
    """Both teams carry valid APWin xG/xGA on this shadow row."""
    if not isinstance(row, dict):
        return False
    for side in ("home", "away"):
        block = row.get(side)
        if not isinstance(block, dict) or not (
                _valid_shadow_value(block.get("apwin_xg"))
                and _valid_shadow_value(block.get("apwin_xga"))):
            return False
    return True


def stamp_shadow_on_verdicts(verdicts, shadow):
    """Stamp APWin shadow onto verdicts; return reconciliation.

    B23: the shadow file counted full fixtures (5/164) while board
    honesty counted verdict fixtures with a stamp (0/158), because
    nothing ever stamped the shadow onto a verdict. Stamping here,
    shadow fields only, makes the honesty numerator count the same
    fixtures the shadow file found. The returned block names both
    populations on a unique-eventId basis so the full-fixtures denominator
    and the verdict denominator reconcile instead of conflicting.
    Selections, probabilities and confidence are never touched.
    """
    fixtures = shadow.get("fixtures") if isinstance(
        shadow, dict) else None
    fixtures = fixtures if isinstance(fixtures, dict) else {}
    raw = [v for v in verdicts or [] if isinstance(v, dict)]
    verdict_ids, seen = [], set()
    for i, v in enumerate(raw):
        key = v.get("eventId") or ("row", i)
        if key not in seen:
            seen.add(key)
            verdict_ids.append(v.get("eventId"))
    verdict_id_set = {e for e in verdict_ids if e}
    full_ids = set(fixtures)
    shadow_both = {e for e, r in fixtures.items() if _shadow_both(r)}
    # Identity recheck before printing: a stale or wrong shadow
    # row refuses by name here even if it entered the shadow file
    # under older gates. Wrong-team shadow never stamps.
    verdict_names = {}
    for v in raw:
        if not v.get("eventId"):
            continue
        entry = (v.get("home"), v.get("away"))
        prior = verdict_names.get(v.get("eventId"))
        if prior is not None and prior != entry:
            verdict_names[v.get("eventId")] = ("__conflict__",
                                               "__conflict__")
        else:
            verdict_names[v.get("eventId")] = entry
    verdict_leagues = {}
    for v in raw:
        if not v.get("eventId"):
            continue
        entry = (v.get("league"),
                 v.get("category_name") or v.get("category"))
        prior = verdict_leagues.get(v.get("eventId"))
        if prior is not None and prior != entry:
            verdict_leagues[v.get("eventId")] = ("__conflict__", None)
        else:
            verdict_leagues[v.get("eventId")] = entry
    aliases = load_aliases()
    refused, full_both = [], set()
    for eid in sorted(shadow_both, key=str):
        row = fixtures[eid]
        names = verdict_names.get(eid) or (row.get("home_team"),
                                           row.get("away_team"))
        fixture = "%s v %s" % names
        home_slug = (row.get("home") or {}).get("slug")
        away_slug = (row.get("away") or {}).get("slug")
        row_refused = False
        if home_slug and home_slug == away_slug \
                and norm(names[0]) != norm(names[1]):
            refused.append({
                "eventId": eid, "fixture": fixture, "side": "both",
                "team": names[1], "slug": away_slug,
                "reason": "identity_same_slug_both_sides"})
            row_refused = True
        for side, team in (("home", names[0]), ("away", names[1])):
            block = row.get(side) or {}
            ok, reason = identity_proof(
                team, block.get("slug"), block.get("page_title"),
                aliases=aliases)
            if ok:
                # Freshness and league recheck at print time: a
                # stale season or wrong league refuses by name.
                # Freshness judged against today, never a date
                # the shadow file supplies about itself. League
                # comes from the verdict first; a shadow row
                # declaring its own league proves nothing.
                fresh_ok, fresh_reason = freshness_ok(
                    block, datetime.date.today().isoformat())
                v_league, v_category = verdict_leagues.get(
                    eid, (None, None))
                # Rows outside the verdict population count for
                # coverage only and never stamp; their row league
                # may judge coverage. A verdict row stamps only
                # on verdict league evidence.
                if eid in verdict_leagues:
                    league, category = v_league, v_category
                else:
                    league = row.get("league")
                    category = row.get("category_name")
                if not fresh_ok:
                    ok, reason = False, "stale_shadow_" + fresh_reason
                elif not block.get("performance") or not league \
                        or league == "__conflict__":
                    ok, reason = False, "identity_provenance_incomplete"
                elif row.get("league") and \
                        norm(league) != norm(row.get("league")):
                    ok, reason = False, "identity_league_mismatch"
                elif not league_ok(block.get("performance"), league,
                                   category=category):
                    ok, reason = False, "identity_league_mismatch"
            if not ok:
                refused.append({
                    "eventId": eid, "fixture": fixture, "side": side,
                    "team": team, "slug": block.get("slug"),
                    "page_title": block.get("page_title"),
                    "reason": reason})
                row_refused = True
        if not row_refused:
            full_both.add(eid)
    for v in raw:
        row = fixtures.get(v.get("eventId"))
        if v.get("eventId") in full_both:
            v["apwin_xg"] = {
                "home": row["home"]["apwin_xg"],
                "away": row["away"]["apwin_xg"],
                "home_xga": row["home"]["apwin_xga"],
                "away_xga": row["away"]["apwin_xga"],
                "source": SOURCE, "label": "shadow_only_unpromoted",
                "affects_selections": False,
                "fallback_order": ["footystats", "fotmob",
                                   "apwin_shadow"],
                "provenance": {
                    side: dict(
                        {k: row[side].get(k) for k in
                         ("slug", "url", "as_of", "season",
                          "matches_played", "performance",
                          "page_title")},
                        source=SOURCE, method=METHOD,
                        identity="verified")
                    for side in ("home", "away")}}
            for key in ("shadow_lambda_home", "shadow_lambda_away"):
                if _valid_shadow_value(row.get(key)):
                    v[key] = row[key]
                else:
                    v.pop(key, None)
            # Shadow would-be lambda diff vs live lambda, logged per
            # fixture. Shadow only: selections never read this.
            for side in ("home", "away"):
                live = v.get("lambda_" + side)
                sh = row.get("shadow_lambda_" + side)
                if _valid_shadow_value(sh) and isinstance(
                        live, (int, float)):
                    v["shadow_lambda_diff_" + side] = round(sh - live, 3)
                else:
                    v.pop("shadow_lambda_diff_" + side, None)
        else:
            # No both-teams shadow for this fixture: a stale stamp
            # would mint coverage the shadow file does not hold.
            v.pop("apwin_xg", None)
            v.pop("shadow_lambda_home", None)
            v.pop("shadow_lambda_away", None)
            v.pop("shadow_lambda_diff_home", None)
            v.pop("shadow_lambda_diff_away", None)
    return {
        "denominator_basis": "unique_event_id",
        "full_fixtures": len(full_ids),
        "shadow_both_teams": len(shadow_both),
        "full_both_teams": len(full_both),
        "refused": refused,
        "refused_count": len(refused),
        "verdict_fixtures": len(verdict_ids),
        "verdict_rows_raw": len(raw),
        "duplicate_verdict_rows": len(raw) - len(verdict_ids),
        "verdict_both_teams": len(full_both & verdict_id_set),
        "full_not_in_verdicts": len(full_ids - verdict_id_set),
        "both_not_in_verdicts": len(full_both - verdict_id_set),
        "label": "shadow_only_unpromoted",
    }


def _public(row):
    if not row:
        return None
    return {k: row.get(k) for k in
            ("apwin_xg", "apwin_xga", "matches_played", "season",
             "performance", "slug", "url", "as_of", "source", "method",
             "page_title", "identity")}

def main(argv=None):
    ap = argparse.ArgumentParser(description="APWin xG shadow fetch (F-355)")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--fixtures", default=None)
    ap.add_argument("--budget-seconds", type=int, default=None)
    a = ap.parse_args(argv)
    fx_path = a.fixtures or os.path.join(a.run_dir, "fixtures.json")
    try:
        fixtures = json.load(open(fx_path))
        if isinstance(fixtures, dict):
            fixtures = fixtures.get("fixtures", [])
    except Exception as e:
        print(f"apwin_xg: fixtures unreadable ({e}); disclosed unavailable")
        return 0  # never block prep/board
    out = run_shadow(fixtures, a.run_dir, a.date, budget_s=a.budget_seconds)
    print("apwin_xg shadow:", json.dumps(out.get("coverage", {})))
    return 0

SHADOW_CLOCK_START = "2026-12-19"
def shadow_day_report(run_date, coverage, clock_start=SHADOW_CLOCK_START):
    """Daily shadow coverage record. Promotion needs 7 days, senior
    coverage at least 40 percent, both-teams at least 25 percent, and
    Peter decision. Nothing auto-promotes, selections never change."""
    senior = (coverage or {}).get("senior") or {}
    pct = senior.get("pct", 0.0)
    try:
        day = (datetime.date.fromisoformat(str(run_date)[:10]) -
               datetime.date.fromisoformat(clock_start)).days + 1
    except Exception:
        day = None
    bar = pct >= 40.0 and (coverage or {}).get("fixtures_both_pct", 0.0) >= 25.0
    return {"run_date": str(run_date), "clock_start": clock_start,
            "clock_day": day, "shadow": True, "affects_selections": False,
            "senior_pct": pct, "senior_bar_met": bar,
            "promotion_ready": bool(day and day >= 7 and bar),
            "promotion": "Peter decision after 7 shadow days, never auto"}


if __name__ == "__main__":
    sys.exit(main())
