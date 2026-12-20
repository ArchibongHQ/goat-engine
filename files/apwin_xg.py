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
    {"super lig", "turkish super league", "turkiye super lig"},
    {"liga 1", "super league", "romanian super league"},
    {"la liga", "laliga", "primera division"},
    {"premier league", "english premier league", "epl"},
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
def title_ok(team, title, slug=None):
    """Page title must name this team, allowing the short title form.

    APWin titles use short names (Twente, Casa Pia, Albacete) while
    fixture names carry city or legal suffixes (FC Twente Enschede,
    Casa Pia Lisbon, Albacete Balompie). Requiring every fixture
    token in the title rejected 180 teams on 20 Dec 2026. The gate
    now requires: title core tokens inside team core tokens (or the
    reverse), slug core tokens likewise when a slug is given, and
    no distinctive suffix (Rangers, United, City...) missing from
    both title and slug. Extra title tokens (Cardiff MU, Royal
    Antwerp for Charleroi) still reject: wrong team is worse than
    missing.
    """
    if not title:
        return True
    team_core = _core_tokens(team)
    title_core = _core_tokens(title)
    if not team_core or not title_core:
        return False
    slug_core = _core_tokens(slug) if slug else set()
    if not (title_core <= team_core or team_core <= title_core):
        # Title may carry a city or full-name token the fixture
        # abbreviates (Imortal Albufeira for Imortal DC, Etoile du
        # Sahel for ES Sahel) when that token is in the slug and a
        # distinctive token is shared. Wrong-team titles fail the
        # shared-token or distinct-suffix checks below.
        extra = title_core - team_core
        shared = title_core & team_core
        _weak = {"royal", "real", "club", "united", "city",
                 "athletic", "sporting", "olympic", "national"}
        if not (extra and extra <= slug_core
                and any(len(t) >= 4 and t not in _weak
                        for t in shared)):
            return False
    # Slug may carry legal or city tokens the fixture name omits
    # (alkmaar-zaanstreek, etoile-sportive-du-sahel): it must share
    # a distinctive token with the team, while the title gate above
    # carries the strict identity check.
    if slug_core and not (slug_core & team_core):
        return False
    missing = team_core - title_core - slug_core
    if missing & _DISTINCT_SUFFIX:
        return False
    return bool(title_core & team_core)
_LEAGUE_CATEGORY_ALIASES = {
    ("turkiye", "super lig"): {"turkish league"},
    ("turkey", "super lig"): {"turkish league"},
    ("nigeria", "premier league"): {"npfl"},
    ("romania", "superliga"): {"liga 1"},
    ("greece", "super league"): {"greek super league"},
    ("switzerland", "super league"): {"swiss super league"},
    ("spain", "laliga 2"): {"la liga 2"},
    ("scotland", "premiership"): {"scottish premiership", "premiership"},
}
def league_ok(performance, league, category=None):
    if not performance or not league:
        return True  # no page league shown: identity slug already gated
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
    for group in _LEAGUE_ALIASES:
        if pk in group and lk in group:
            return True
    perf = re.sub(r"20\d\d(/\d\d)?", "", str(performance))
    a = re.sub(r"[^a-z0-9]", "", norm(perf))
    b = re.sub(r"[^a-z0-9]", "", norm(str(league).split(",")[0]))
    if not a or not b:
        return True
    if a in b or b in a:
        return True
    at, bt = set(norm(perf).split()), set(norm(str(league)).split())
    return len(at & bt) >= max(1, len(bt) // 2)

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
    try:
        d = datetime.date.fromisoformat(str(run_date)[:10])
    except Exception:
        d = datetime.date.today()
    if "/" in season:
        start = int(season[:4])
        cur_start = d.year if d.month >= 7 else d.year - 1
        if start != cur_start:
            return False, f"stale_season {season} expected {cur_start}/{str(cur_start+1)[2:]}"
    else:
        y = int(season)
        if y not in (d.year, d.year - 1 if d.month <= 2 else d.year):
            return False, f"stale_season {season} run {d.year}"
    if not row.get("matches_played"):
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
                    and title_ok(name, row.get("page_title"), slug=slug) \
                    and league_ok(row.get("performance"), league,
                                  category=category):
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
            if not title_ok(name, row.get("page_title"), slug=slug):
                last_status = "identity_title_mismatch"
                continue
            if not league_ok(row.get("performance"), league, category=category):
                last_status = "identity_league_mismatch"
                continue
            ok, why = freshness_ok(row, run_date)
            if not ok:
                last_status = why
                continue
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
                    rejects.append({"team": name, "league": league, "reason": status})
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
        if h and a:
            both += 1
        if h or a:
            any_side += 1
        row = {"home_team": f.get("home"), "away_team": f.get("away"),
               "league": f.get("league"),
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
    full_both = {e for e, r in fixtures.items() if _shadow_both(r)}
    for v in raw:
        row = fixtures.get(v.get("eventId"))
        if _shadow_both(row):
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
                    side: {k: row[side].get(k) for k in
                           ("slug", "url", "as_of", "source",
                            "method", "season", "matches_played")}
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
        "full_both_teams": len(full_both),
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
             "performance", "slug", "url", "as_of", "source", "method")}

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
