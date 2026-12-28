#!/usr/bin/env python3
"""rss_news.py — GOAT AI RSS news fetcher (Slice A of the RSS adapt).

Fetches the two public football RSS feeds (BBC Sport football, The Athletic
football/soccer), parses RSS 2.0 items, matches each item to the teams in a
run folder's fixtures.json, and writes per-team news rows to
``rss_news_<date>.json`` in that run folder.

Placement (per ORACLE-RSS-PROBE.md §5): enrichment phase — 22:00 prep fetch
+ 03:00 join, midday re-fetch for the delta. This module ONLY fetches,
parses, matches and stores. It never scores, never changes a price or a
pick, and never blocks a run: a failed feed is logged in the output file
(status "failed") and the other feed still runs; the process exits 0.

Consumer rules (ORACLE's _news_rows / evaluateNewsIntel gates — ≤6 rows per
team, 300-char summary truncation, 48h freshness gate, opposed-polarity
conflict flag, bot-check / squad-dump drops) live in Slice B, NOT here.
This module exposes a clean seam for Slice B: ``load_rss_news(path)``
and the row schema documented in RSS_SCHEMA.md.

Stdlib only: xml.etree.ElementTree + urllib. Browser User-Agent header
(pipeline transport lesson: bare requests get gated), timeout on every
request, retries with backoff.

Usage:
    python3 rss_news.py --run-dir <dir> --date YYYY-MM-DD
                        [--fixtures fixtures.json]
                        [--delta-from <previous rss_news_*.json>]

Delta mode: re-fetches, diffs by guid -> sha256 (ORACLE feed_state
pattern), writes rss_news_<date>_delta.json with only new/changed items
plus the full rss_news_<date>.json.

Output JSON is written atomically through an exclusive temp inode in
the target folder, moved onto the target with os.replace, so a name
planted at the old fixed temp path is never written through.
"""

import argparse
import hashlib
import html
import json
import os
import re
import stat
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
TIMEOUT = 25            # seconds, every request
RETRIES = 3             # attempts per feed
BACKOFF_BASE = 2.0      # seconds; sleeps 2, 4, ... between retries

# Verified live 5 Dec 2026 (see SLICE-A-REPORT.md for evidence).
# BBC: HTTP 200, RSS 2.0, channel "BBC Sport - Football".
# The Athletic: the legacy https://theathletic.com/football/?rss=1 now
# 301-redirects to the NYT-hosted feed below, which returns HTTP 200,
# RSS 2.0, channel "Soccer - The Athletic". The feed itself is NOT
# paywalled — full titles/descriptions are served with no login.
FEEDS = [
    {"name": "bbc_sport", "url": "https://feeds.bbci.co.uk/sport/football/rss.xml"},
    {"name": "the_athletic", "url": "https://www.nytimes.com/athletic/rss/football/"},
]

# Source list and per-source kill switches live in the user repo config
# beside this module (rss_sources_config.json). Verified public feeds
# (20 Dec 2026, one paced call each): ESPN soccer 200/18 items, Sky
# Sports football 200/20, Standard football 200/22. Goal candidate
# 404; OneFootball, FootballCritic and Ole have no exact public feed
# route proven, so they ship disabled with the reason recorded and
# become live only when a proven URL is put in the config. Env kill
# switch per source: GOAT_RSS_DISABLE_<NAME>=1.
CONFIG_NAME = "rss_sources_config.json"
PACE_SECONDS = 2.5


def load_source_config(path=None):
    """Config dict; falls back to the two original feeds when the
    config file is missing or malformed (never blocks a run)."""
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                CONFIG_NAME)
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
        if isinstance(cfg.get("sources"), list) and cfg["sources"]:
            return cfg
    except Exception:
        pass
    return {"pace_seconds_between_feeds": PACE_SECONDS,
            "sources": [dict(f, enabled=True) for f in FEEDS]}


def enabled_feeds(env=None, config=None):
    env = os.environ if env is None else env
    cfg = config or load_source_config()
    out = []
    for src in cfg.get("sources") or []:
        if not src.get("enabled") or not src.get("url"):
            continue
        kill = "GOAT_RSS_DISABLE_" + str(src["name"]).upper()
        if str(env.get(kill, "")).strip() in ("1", "true", "yes"):
            continue
        out.append({"name": src["name"], "url": src["url"]})
    return out

# ---------------------------------------------------------------- slugify
# Rule (documented): the pipeline has no gismo "slug" field — events.json
# carries plain team names, and enrich_v2.py's norm() is the pipeline's
# name normaliser (NFKD ascii-fold, lowercase, non-alphanumerics -> space,
# strip trailing FC/CF/SC/AFC/AC/U21/U23/II/B). ORACLE's consumer keyed by
# slugified name (lake slugs: crystal_palace, real_madrid, bayern_munich).
# So: slug = norm(name) with spaces -> underscores. One rule, both worlds.
_SUFFIXES = (" fc", " cf", " sc", " afc", " ac", " u21", " u23", " ii", " b")


def norm(name):
    """Pipeline name normaliser (mirrors enrich_v2.py norm())."""
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    s = s.lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for suf in _SUFFIXES:
        if s.endswith(suf):
            s = s[: -len(suf)].strip()
    return s


def slugify(name):
    """norm(name) with spaces -> underscores (ORACLE lake slug style)."""
    return norm(name).replace(" ", "_")


# ---------------------------------------------------------------- aliases
# Conservative extra match phrases for teams whose common name differs
# from the Bookie name. Only unambiguous forms: no bare "forest",
# "milan", "inter" or "real" (too many false positives). Keys are slugs.
ALIASES = {
    "manchester_united": ["man utd", "man united"],
    "manchester_city": ["man city"],
    "tottenham_hotspur": ["tottenham", "spurs"],
    "newcastle_united": ["newcastle"],
    "west_ham_united": ["west ham"],
    "wolverhampton_wanderers": ["wolves", "wolverhampton"],
    "brighton_and_hove_albion": ["brighton"],
    "nottingham_forest": ["nottm forest", "nottingham"],
    "athletic_club": ["athletic bilbao"],
    "inter": ["inter milan", "internazionale"],
    "ac_milan": ["ac milan"],
    "paris_saint_germain": ["psg", "paris sg"],
    "borussia_dortmund": ["dortmund"],
    "borussia_monchengladbach": ["monchengladbach", "gladbach"],
    "real_sociedad": ["la real"],
    "sporting_cp": ["sporting lisbon", "sporting"],
    "sl_benfica": ["benfica"],
    "fc_porto": ["porto"],
    "celtic": ["celtic"],
    "rangers": ["rangers"],
    "ajax": ["ajax"],
    "psv": ["psv eindhoven"],
    "feyenoord": ["feyenoord"],
    "galatasaray": ["galatasaray"],
    "fenerbahce": ["fenerbahce"],
    "besiktas": ["besiktas"],
    # Exact bookie display shape only. Prefix inheritance is banned:
    # inter_miami must never reach the inter aliases, ajax_cape_town
    # must never reach ajax, reserves sides never reach senior aliases.
    "besiktas_istanbul": ["besiktas"],
}

# Negative phrases: if one of these appears (normalised) the slug is NOT
# matched at all — it names a different club sharing the short name.
# e.g. fixtures carry "Inter" (Milan); "Inter Miami" is a different club.
NEGATIVE_PHRASES = {
    "inter": ["inter miami"],
    "ajax": ["ajax cape town"],
    "sporting_cp": ["sporting kansas city", "sporting kc"],
}


def _single_word_hit(phrase, raw_text):
    """Single-word team names that are also ordinary words (hope, reading,
    inter-as-a-verb, angers) false-positive on normalised prose. A
    single-word phrase therefore only counts when it appears in the
    ORIGINAL-case text capitalised (proper-noun use: 'Hope', 'Inter') or
    all-caps (acronyms: 'PSV') — never all-lowercase prose ('hope')."""
    cap = phrase[:1].upper() + phrase[1:]
    upper = phrase.upper()
    for form in {cap, upper}:
        if re.search(r"\b" + re.escape(form) + r"\b", raw_text):
            return True
    return False
# Keyword rules only — no model, no invented facts. Checked against the
# normalised (lowercased, punctuation-stripped) title + description.
_INJURY_RX = re.compile(
    r"\b(injur\w*|ruled out|sidelined|out for|doubt\w*|fitness|hamstring|knee|ankle|"
    r"groin|calf|shoulder|fracture|torn|sprain|setback|misses|miss |unavailable|"
    r"absence|scan|surgery|recovery|rehab)\b"
)
_SUSPENSION_RX = re.compile(r"\b(suspend\w*|suspension|banned|ban |red card|sent off)\b")
_AVAILABILITY_RX = re.compile(
    r"\b(returns?|returning|back from|available|availab\w*|fit to|passed fit|"
    r"in contention|starting|named in|in the squad|cleared to play|recalled)\b"
)
_LINEUP_RX = re.compile(r"\b(lineup|line-up|starting xi|team news|team sheet|named side)\b")
_TACTICS_RX = re.compile(r"\b(tactics?|tactical|formation|system|approach|game plan|set.?piece)\b")

_NEGATIVE_RX = re.compile(
    r"\b(out|injured|injury|ruled out|sidelined|doubt|doubtful|suspended|banned|"
    r"misses|missing|unavailable|absence|setback)\b"
)
_POSITIVE_RX = re.compile(
    r"\b(returns?|returning|back from|available|fit to|passed fit|starting|"
    r"named in|cleared to play|recalled)\b"
)


def classify(text_norm):
    """Category from keywords. Order matters: suspension > injury >
    availability > lineup > tactics > general. `text_norm` is the
    normalised title + ' ' + description."""
    if _SUSPENSION_RX.search(text_norm):
        return "suspension"
    if _INJURY_RX.search(text_norm):
        return "injury"
    if _AVAILABILITY_RX.search(text_norm):
        return "availability"
    if _LINEUP_RX.search(text_norm):
        return "lineup"
    if _TACTICS_RX.search(text_norm):
        return "tactics"
    return "general"


def polarity(text_norm):
    """negative if availability-loss language, positive if return/fit
    language, neutral otherwise. Mixed (both) -> neutral; Slice B's
    conflict flag is what adjudicates opposed rows."""
    neg = bool(_NEGATIVE_RX.search(text_norm))
    pos = bool(_POSITIVE_RX.search(text_norm))
    if neg and not pos:
        return "negative"
    if pos and not neg:
        return "positive"
    return "neutral"


# ---------------------------------------------------------------- fetching
def _http_get(url):
    """One GET with browser UA + timeout. Returns (status, bytes).
    Raises on network/HTTP error after the caller retries."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.status, resp.read()


_BOMS = (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff",  # UTF-32 LE, BE
         b"\xef\xbb\xbf",                          # UTF-8
         b"\xff\xfe", b"\xfe\xff")                 # UTF-16 LE, BE


def _body_is_empty(body):
    """True when a body holds only byte order marks and whitespace."""
    core = body or b""
    changed = True
    while changed:
        changed = False
        stripped = core.lstrip()
        if stripped != core:
            core = stripped
            changed = True
        for bom in _BOMS:
            if core.startswith(bom):
                core = core[len(bom):]
                changed = True
    return not core.strip()


def fetch_feed(feed):
    """GET a feed with retries + backoff. Returns (status, body, error).
    status is the HTTP status on success, else None; error is a short
    string (or None). Never raises."""
    last_error = "unknown error"
    status = None
    for attempt in range(1, RETRIES + 1):
        try:
            status, body = _http_get(feed["url"])
            if not _body_is_empty(body):
                return status, body, None
            # Empty, whitespace, or byte-order-mark-only body is not
            # a feed, whatever the status (ESPN answered HTTP 202
            # with no body). Retry inside the existing paced route,
            # then fail named.
            last_error = "HTTP %s empty body" % status
        except urllib.error.HTTPError as e:
            status, last_error = e.code, "HTTP %s %s" % (e.code, e.reason)
            if e.code == 429:
                # Rate limit is a hard stop for this host: no retry.
                return status, None, last_error + " (rate limited, not retried)"
        except urllib.error.URLError as e:
            status, last_error = None, "URLError: %s" % e.reason
        except Exception as e:  # timeout etc.
            status, last_error = None, "%s: %s" % (type(e).__name__, e)
        if attempt < RETRIES:
            time.sleep(BACKOFF_BASE * (2 ** (attempt - 1)))
    return status, None, last_error


# ---------------------------------------------------------------- parsing
def _clean_text(s):
    """Strip HTML tags/entities from a description; collapse whitespace."""
    if not s:
        return ""
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def _parse_pubdate(raw):
    """RFC 2822 pubDate -> ISO 8601 UTC string. Unparseable -> ''."""
    if not raw:
        return ""
    try:
        dt = parsedate_to_datetime(raw.strip())
        if dt is None:
            return ""
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except Exception:
        return ""


def parse_feed(body, source_name):
    """Parse RSS 2.0 bytes -> list of raw items:
    {title, link, guid, pubDate, description, source}.
    pubDate is the raw string as published; sourceDateUtc is added by
    the caller. Items missing both title and link are skipped."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        raise ValueError("XML parse error: %s" % e)
    items = []
    for el in root.iter("item"):
        title = _clean_text(el.findtext("title") or "")
        link = (el.findtext("link") or "").strip()
        guid = (el.findtext("guid") or link or title).strip()
        pub = (el.findtext("pubDate") or "").strip()
        desc = _clean_text(el.findtext("description") or "")
        if not desc:
            # The Athletic also ships content:encoded; use it as fallback.
            for child in el:
                if child.tag.endswith("}encoded") and child.text:
                    desc = _clean_text(child.text)
                    break
        if not title and not link:
            continue
        items.append({
            "title": title,
            "link": link,
            "guid": guid,
            "pubDate": pub,
            "description": desc,
            "source": source_name,
        })
    return items


# ---------------------------------------------------------------- matching
def build_team_index(fixtures):
    """fixtures: list of {home, away, ...} -> {slug: display_name}.
    Also returns {slug: [match phrases]} used by match_item()."""
    index = {}
    for fx in fixtures:
        for side in ("home", "away"):
            name = (fx.get(side) or "").strip()
            if not name:
                continue
            slug = slugify(name)
            if slug and slug not in index:
                index[slug] = name
    return index


_GENERIC_TOKENS = ("fc", "cf", "sc", "afc", "ac", "athletic", "club")


def match_phrases(slug, display_name):
    """Phrases that identify a team in normalised item text: the normed
    display name plus the conservative alias list.

    Bookie display names carry suffixes headlines never carry, so two
    widenings apply to phrases only, never to the slug key the consumer
    joins on: a parenthetical country tag is dropped (AL Ahly SC (EGY)
    also tries al ahly), a leading or trailing generic token is dropped
    (FC Machida Zelvia also tries machida zelvia, Raja Casablanca
    Athletic also tries raja casablanca). Aliases apply by exact slug
    only, never by slug prefix, so a distinct club sharing a prefix
    cannot inherit another club's aliases. Single word phrases still
    need a capitalised occurrence in match_item, so ordinary words
    stay safe."""
    core = norm(re.sub(r"\([^)]*\)", " ", str(display_name or "")))
    phrases = [norm(display_name), core]
    tokens = core.split()
    if len(tokens) > 2 and tokens[0] in _GENERIC_TOKENS:
        phrases.append(" ".join(tokens[1:]))
    if len(tokens) > 2 and tokens[-1] in _GENERIC_TOKENS:
        phrases.append(" ".join(tokens[:-1]))
    phrases += ALIASES.get(slug, [])
    # De-dup, drop empties and single 1-2 char phrases.
    seen = []
    for p in phrases:
        p = (p or "").strip()
        if p and len(p) > 2 and p not in seen:
            seen.append(p)
        elif p and p not in seen and " " in p:
            seen.append(p)
    return seen


def match_item(item, team_index):
    """Return the list of slugs this item is about.
    - Multi-word team names match on the full phrase in normalised
      title + description (no bare surname/short-form matching).
    - Single-word names additionally need a capitalised / all-caps
      occurrence in the original-case text (see _single_word_hit) so
      ordinary words (hope, reading, inter-as-a-verb) do not match.
    - A slug whose negative phrase appears (e.g. 'inter miami' for
      'inter') is never matched."""
    text = norm((item.get("title") or "") + " " + (item.get("description") or ""))
    if not text:
        return []
    raw_text = (item.get("title") or "") + " " + (item.get("description") or "")
    padded = " " + text + " "
    hits = []
    for slug, display in team_index.items():
        if any(" " + neg + " " in padded for neg in NEGATIVE_PHRASES.get(slug, [])):
            continue
        for phrase in match_phrases(slug, display):
            if " " in phrase:
                if " " + phrase + " " in padded:
                    hits.append(slug)
                    break
            else:
                if _single_word_hit(phrase, raw_text):
                    hits.append(slug)
                    break
    return hits


def item_to_row(item):
    """Raw item -> stored row. Summary is the full title here; Slice B
    truncates to 300 chars at the consumer stage (ORACLE rule)."""
    text_norm = norm((item.get("title") or "") + " " + (item.get("description") or ""))
    return {
        "category": classify(text_norm),
        "polarity": polarity(text_norm),
        "summary": item.get("title") or "",
        "source": item.get("source") or "",
        "sourceDateUtc": _parse_pubdate(item.get("pubDate") or ""),
        "raw": {
            "title": item.get("title") or "",
            "link": item.get("link") or "",
            "pubDate": item.get("pubDate") or "",
            "description": item.get("description") or "",
            "source": item.get("source") or "",
        },
        "guid": item.get("guid") or "",
    }


# ---------------------------------------------------------------- output
def load_rss_news(path):
    """Slice B seam: load a written rss_news_*.json file -> dict."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _row_hash(row):
    """guid -> sha256 identity for delta diffing (ORACLE feed_state
    pattern). Hash covers the fields a re-fetch could change."""
    raw = row.get("raw") or {}
    blob = "|".join([
        row.get("guid") or "",
        raw.get("title") or "",
        raw.get("link") or "",
        raw.get("pubDate") or "",
        raw.get("description") or "",
    ])
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _atomic_write(path, data):
    """Write data as JSON to path atomically.

    Inputs: target path and JSON-ready data. Output: none. Failure:
    any write or replace error propagates, the old target is kept,
    and only this call's own temp file is removed.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
        if os.path.islink(path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".rss-news-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def fetch_feeds(run_dir, date, fixtures_name="fixtures.json", delta_from=None):
    """Fetch both feeds, match to the run dir's fixtures, write
    rss_news_<date>.json (and rss_news_<date>_delta.json when
    delta_from is given). Always returns the output dict; exits 0
    even if every feed fails — failures are recorded in the file."""
    fixtures_path = os.path.join(run_dir, fixtures_name)
    with open(fixtures_path, encoding="utf-8") as f:
        fixtures = json.load(f)
    if isinstance(fixtures, dict):
        fixtures = fixtures.get("fixtures") or fixtures.get("events") or []
    team_index = build_team_index(fixtures)

    fetched_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    feed_reports = []
    teams = {}

    feeds = enabled_feeds()
    pace = load_source_config().get("pace_seconds_between_feeds", PACE_SECONDS)
    for i, feed in enumerate(feeds):
        if i:
            time.sleep(pace)
        status, body, error = fetch_feed(feed)
        report = {
            "name": feed["name"],
            "url": feed["url"],
            "status": "ok" if body is not None else "failed",
            "http_status": status,
            "items_seen": 0,
            "items_matched": 0,
            "error": error,
        }
        if body is None:
            feed_reports.append(report)
            continue
        try:
            items = parse_feed(body, feed["name"])
        except ValueError as e:
            report["status"] = "failed"
            report["error"] = str(e)
            feed_reports.append(report)
            continue
        report["items_seen"] = len(items)
        for item in items:
            slugs = match_item(item, team_index)
            if not slugs:
                continue
            report["items_matched"] += 1
            row = item_to_row(item)
            for slug in slugs:
                teams.setdefault(slug, []).append(row)
        feed_reports.append(report)

    output = {
        "fetched_at_utc": fetched_at,
        "date": date,
        "feeds": feed_reports,
        "teams": teams,
    }
    out_path = os.path.join(run_dir, "rss_news_%s.json" % date)
    _atomic_write(out_path, output)

    if delta_from:
        prev = load_rss_news(delta_from)
        prev_hashes = set()
        for rows in (prev.get("teams") or {}).values():
            for r in rows:
                prev_hashes.add(_row_hash(r))
        delta_teams = {}
        for slug, rows in teams.items():
            new_rows = [r for r in rows if _row_hash(r) not in prev_hashes]
            if new_rows:
                delta_teams[slug] = new_rows
        delta = {
            "fetched_at_utc": fetched_at,
            "date": date,
            "delta_from": os.path.basename(delta_from),
            "feeds": feed_reports,
            "teams": delta_teams,
        }
        delta_path = os.path.join(run_dir, "rss_news_%s_delta.json" % date)
        _atomic_write(delta_path, delta)
        output["_delta_path"] = delta_path
        output["_delta_teams"] = len(delta_teams)

    output["_out_path"] = out_path
    return output


def main(argv=None):
    ap = argparse.ArgumentParser(description="GOAT AI RSS news fetcher (Slice A).")
    ap.add_argument("--run-dir", required=True, help="Run folder holding fixtures.json")
    ap.add_argument("--date", required=True, help="Run date YYYY-MM-DD")
    ap.add_argument("--fixtures", default="fixtures.json",
                    help="Fixtures filename inside the run dir")
    ap.add_argument("--delta-from", default=None,
                    help="Previous rss_news_*.json to diff against")
    args = ap.parse_args(argv)

    result = fetch_feeds(args.run_dir, args.date, args.fixtures, args.delta_from)
    n_rows = sum(len(v) for v in result["teams"].values())
    for fr in result["feeds"]:
        print("  feed %-13s %-6s http=%s seen=%d matched=%d %s" % (
            fr["name"], fr["status"], fr["http_status"], fr["items_seen"],
            fr["items_matched"], ("error: " + fr["error"]) if fr["error"] else ""))
    print("  teams with rows: %d, total rows: %d" % (len(result["teams"]), n_rows))
    print("  wrote %s" % result["_out_path"])
    if "_delta_path" in result:
        print("  wrote %s (%d teams with new/changed rows)"
              % (result["_delta_path"], result["_delta_teams"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
