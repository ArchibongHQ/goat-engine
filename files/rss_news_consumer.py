#!/usr/bin/env python3
"""rss_news_consumer.py — G.O.A.T. RSS news consumer (Slice B of the RSS adapt).

Implements ORACLE's consumer rules VERBATIM, as proven in
~/workspace/scratch/oracle-rss-probe-2026-12-05/ORACLE-RSS-PROBE.md §1.3:

* Python consumer (hfpts_selection_engine.py:2870-2888, `_news_rows`):
  per-team rows keyed by slugified team name; drops bot-check pages
  (``_BOT_RX = re.compile(r'unusual traffic|detected unusual|not a robot|captcha', re.I)``)
  and drops ``source == 'transfermarkt'`` (squad dumps); max 6 rows per team;
  summary truncated to 300 chars; keeps
  ``{category, polarity, summary, source, sourceDateUtc}``.
* TS consumer spec (oracleBetMarketEngine.ts:2421-2512, `evaluateNewsIntel`):
  availability rows = category injury/suspension/availability, or summary
  matching ``/out|injured|ruled|doubt|suspended|returns|fitness/i``.
  Freshness Gate 2 (48h): an availability row is STALE unless it has a
  source AND ``kickoff - sourceDateUtc <= 48h``. Unparseable kickoff ->
  freshness unknowable -> treated as not fresh (fail-closed).
  Gate 9 (lineups): a lineup/tactics row without source or date counts as
  UNVERIFIED; an availability row with ``verified === false`` also counts
  unverified. Conflicts: same entity with opposed polarity
  (out/injured vs available/return/fit/starting). ``supportsRecommendation``
  requires >= 2 concrete rows (summary > 8 chars), 0 conflicts, 0 stale,
  0 unverified.
* Failure handling, as observed: fail-closed and non-blocking everywhere.
  Absent news = absent key; news can never block a board or invent a pick —
  it can only support one, or flag a conflict/stale/unverified state.

This module is PURE: dicts in, dicts out, no I/O, no network, stdlib only.
It does NOT import Slice A's rss_news.py (it consumes the already-parsed
``rss_news_<date>.json`` dict that rss_news.py writes); both files land
together in the run folder, and ``enrich_v2.py`` imports only this module.
The one shared rule (slug = norm(name) with spaces -> underscores) is
duplicated here in miniature so this module stays import-safe standalone.

Placement: enrichment phase, 03:00 join inside enrich_v2.py (see
ENRICH_PATCH.diff). The `news` block this module builds is soft context
only: it never changes a price or a pick (ORACLE-RSS-PROBE.md §5).
"""

import re
import unicodedata
from datetime import datetime, timezone

# ---------------------------------------------------------------- constants
MAX_ROWS_PER_TEAM = 6          # ORACLE _news_rows: max 6 rows per team
MAX_SUMMARY_CHARS = 300        # ORACLE _news_rows: summary truncated to 300 chars
FRESHNESS_HOURS = 48           # ORACLE Gate 2: availability rows stale after 48h
MIN_CONCRETE_SUMMARY = 8       # ORACLE: "concrete" row = summary > 8 chars
MIN_SUPPORT_ROWS = 2           # ORACLE: supportsRecommendation needs >= 2 concrete rows

AVAILABILITY_CATEGORIES = ("injury", "suspension", "availability")
LINEUP_CATEGORIES = ("lineup", "tactics")

# ORACLE _news_rows, verbatim: _BOT_RX = re.compile(
#   r'unusual traffic|detected unusual|not a robot|captcha', re.I)
_BOT_RX = re.compile(r"unusual traffic|detected unusual|not a robot|captcha", re.I)

# ORACLE lake squad dumps, e.g. "Transfermarkt squad: 37 players,
# 37 with market value". The consumer drops source == 'transfermarkt'
# AND any row whose summary matches this shape (defence in depth: the
# source label is the reliable signal, the text match is the backstop).
_SQUAD_DUMP_RX = re.compile(r"squad:\s*\d+\s*players", re.I)

# ORACLE TS availability-row detector (evaluateNewsIntel): summary
# matching /out|injured|ruled|doubt|suspended|returns|fitness/i.
_AVAILABILITY_TEXT_RX = re.compile(
    r"out|injured|ruled|doubt|suspended|returns|fitness", re.I)

# Polarity word lists for the conflict heuristic (Slice A classifies
# polarity with the same vocabulary; see rss_news.py _NEGATIVE_RX /
# _POSITIVE_RX). Used only to decide which rows are "availability"
# rows for the opposed-polarity check.
_NEGATIVE_RX = re.compile(
    r"\b(out|injured|injury|ruled out|sidelined|doubt|doubtful|suspended|banned|"
    r"misses|missing|unavailable|absence|setback)\b", re.I)
_POSITIVE_RX = re.compile(
    r"\b(returns?|returning|back from|available|fit to|passed fit|starting|"
    r"named in|cleared to play|recalled)\b", re.I)

# Tokens that are never an entity/surname for the conflict heuristic:
# months, weekdays, generic English words that happen to be capitalised
# at the start of a title, feed/competition words, and the words of the
# team name itself (handled separately — the caller's team slug words
# are added at evaluation time).
_STOPWORDS = {
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
    "sunday",
    "the", "a", "an", "and", "but", "for", "from", "with", "without",
    "after", "before", "when", "why", "how", "what", "who", "that",
    "this", "its", "his", "her", "their", "our", "your",
    "win", "wins", "won", "lose", "loses", "lost", "draw", "draws",
    "beat", "beats", "beaten", "top", "new", "first", "last", "next",
    "cup", "league", "premier", "champions", "europa", "world",
    "football", "soccer", "sport", "sports", "club", "team",
    "manager", "boss", "fans", "fan", "star", "stars",
    "bbc", "athletic", "sport",
    "transfer", "transfers", "sign", "signs", "signed", "deal",
    "goal", "goals", "match", "matches", "game", "games",
    "season", "week", "weekend", "today", "tomorrow", "tonight",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "oct",
    "nov", "dec",
}

_SUFFIXES = (" fc", " cf", " sc", " afc", " ac", " u21", " u23", " ii", " b")


# ---------------------------------------------------------------- slugify
def norm(name):
    """Pipeline name normaliser (mirrors enrich_v2.py norm() and
    Slice A rss_news.py norm()): NFKD ascii-fold, lowercase,
    non-alphanumerics -> space, strip trailing FC/CF/SC/AFC/AC/U21/U23/II/B."""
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


# ---------------------------------------------------------------- parsing
def _parse_iso(s):
    """ISO 8601 string (with 'Z' or an offset) -> aware datetime, or None
    when missing/unparseable. Fail-closed: callers treat None as stale /
    unverified, never as fresh."""
    if not s or not isinstance(s, str):
        return None
    try:
        dt = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _row_text(row):
    """Text the bot-check / squad-dump regexes run over: title + summary
    + description, as ORACLE's consumer ran them over the row's text."""
    raw = row.get("raw") or {}
    parts = [row.get("summary") or "", raw.get("title") or "",
             raw.get("description") or ""]
    return " ".join(p for p in parts if p)


# ---------------------------------------------------------------- filters
def drop_botcheck_and_dumps(rows):
    """ORACLE _news_rows, verbatim: drop rows whose title/description
    matches the bot-check regex (unusual traffic / detected unusual /
    not a robot / captcha, case-insensitive) and any squad-dump rows
    (source == 'transfermarkt' or summary matching 'squad: N players').

    Slice A fetches real RSS feeds only, so bot-check/squad rows should
    not occur in practice — this is the defence-in-depth consumer filter
    ORACLE proved, applied at consumption time regardless.
    Returns (kept_rows, dropped_count)."""
    kept = []
    dropped = 0
    for row in rows or []:
        if not isinstance(row, dict):
            dropped += 1
            continue
        if (row.get("source") or "") == "transfermarkt":
            dropped += 1
            continue
        text = _row_text(row)
        if _BOT_RX.search(text):
            dropped += 1
            continue
        if _SQUAD_DUMP_RX.search(row.get("summary") or ""):
            dropped += 1
            continue
        kept.append(row)
    return kept, dropped


def cap_and_truncate(rows):
    """ORACLE _news_rows, verbatim: max 6 rows per team, summary truncated
    to 300 chars. The `raw` sub-dict is kept whole (the verifier re-checks
    wording against it); only the consumer-facing `summary` is cut.
    Returns a new list of new row dicts (inputs are not mutated)."""
    out = []
    for row in (rows or [])[:MAX_ROWS_PER_TEAM]:
        r = dict(row)
        summary = r.get("summary") or ""
        if len(summary) > MAX_SUMMARY_CHARS:
            r["summary"] = summary[:MAX_SUMMARY_CHARS]
        out.append(r)
    return out


# ---------------------------------------------------------------- gates
def _is_availability_row(row):
    """ORACLE evaluateNewsIntel: an availability row is one whose category
    is injury/suspension/availability, OR whose summary matches
    /out|injured|ruled|doubt|suspended|returns|fitness/i."""
    if (row.get("category") or "") in AVAILABILITY_CATEGORIES:
        return True
    return bool(_AVAILABILITY_TEXT_RX.search(row.get("summary") or ""))


def _freshness_stale(row, kickoff_dt):
    """Gate 2 (48h), fail-closed. An availability row is STALE unless it
    has a source AND kickoff - sourceDateUtc <= 48h. If the kickoff is
    unparseable/missing, or the row has no source, or its sourceDateUtc
    is missing/unparseable, the row is stale. Non-availability rows are
    never stale for this gate."""
    if not _is_availability_row(row):
        return False
    if kickoff_dt is None:
        return True
    if not (row.get("source") or ""):
        return True
    src_dt = _parse_iso(row.get("sourceDateUtc") or "")
    if src_dt is None:
        return True
    return (kickoff_dt - src_dt).total_seconds() > FRESHNESS_HOURS * 3600


def _is_unverified(row):
    """Gate 9 (lineups), verbatim. A lineup/tactics row without source or
    date counts as unverified; an availability row with
    verified == False also counts unverified. (Slice A rows carry no
    `verified` field, so the second clause only fires on rows that
    explicitly carry verified: false.)"""
    cat = row.get("category") or ""
    if cat in LINEUP_CATEGORIES:
        if not (row.get("source") or "") or not (row.get("sourceDateUtc") or ""):
            return True
    if _is_availability_row(row) and row.get("verified") is False:
        return True
    return False


def _entity_tokens(row, team_words):
    """Candidate surname tokens for the conflict heuristic, from the
    row's summary (the item title): capitalised words of length >= 3
    in the ORIGINAL-case text, excluding stopwords and the team's own
    name words. Honest limitation (documented, not hidden): RSS text
    carries no structured player names, so this is a conservative
    token heuristic — it can MISS a conflict when the two rows name
    the same player in different forms, and it is deliberately kept
    narrow (shared token + opposed polarity + same team + both
    availability rows) so it does not manufacture conflicts."""
    summary = row.get("summary") or ""
    tokens = set()
    for tok in re.findall(r"\b[A-Z][a-z]{2,}\b", summary):
        low = tok.lower()
        if low in _STOPWORDS or low in team_words:
            continue
        tokens.add(low)
    return tokens


def _conflict_entities(rows, team_words):
    """Opposed polarity on the same entity, same team: a negative
    availability row and a positive availability row that share at
    least one surname token. Returns the sorted list of shared tokens
    (empty = no conflict). Polarity comes from the row's own
    `polarity` field (Slice A) — a row is negative iff polarity ==
    'negative' AND it carries negative availability language, positive
    iff polarity == 'positive' AND it carries positive availability
    language; 'neutral' rows (including mixed) never conflict."""
    neg_tokens, pos_tokens = {}, {}
    for row in rows or []:
        if not _is_availability_row(row):
            continue
        text = _row_text(row)
        toks = _entity_tokens(row, team_words)
        if not toks:
            continue
        if row.get("polarity") == "negative" and _NEGATIVE_RX.search(text):
            for t in toks:
                neg_tokens.setdefault(t, []).append(row)
        elif row.get("polarity") == "positive" and _POSITIVE_RX.search(text):
            for t in toks:
                pos_tokens.setdefault(t, []).append(row)
    return sorted(set(neg_tokens) & set(pos_tokens))


# ---------------------------------------------------------------- evaluation
def evaluate_news_intel(rows, kickoff_iso, team_words=()):
    """ORACLE evaluateNewsIntel, verbatim in structure:
    drop bot-check/squad rows, cap 6, truncate 300, then Gate 2 (48h
    freshness on availability rows, fail-closed), Gate 9 (lineup
    unverified), opposed-polarity conflict flag.

    Returns {rows, stale, unverified, conflicts, supports_recommendation}
    plus audit detail (conflict_entities, stale_summaries,
    unverified_summaries, dropped). supports_recommendation is True
    only when there are >= 2 concrete rows (summary > 8 chars) AND
    0 conflicts AND 0 stale AND 0 unverified.

    `rows` are the kept, capped, truncated rows (the consumer-facing
    rows, each still carrying category/polarity/summary/source/
    sourceDateUtc/raw/guid). `team_words` is the set of words in the
    team's own name (slug words) so a shared team name is never read
    as a shared player surname."""
    kept, dropped = drop_botcheck_and_dumps(rows)
    kept = cap_and_truncate(kept)
    kickoff_dt = _parse_iso(kickoff_iso)

    stale_rows = [r for r in kept if _freshness_stale(r, kickoff_dt)]
    unverified_rows = [r for r in kept if _is_unverified(r)]
    conflicts = _conflict_entities(kept, set(team_words))

    concrete = [r for r in kept if len(r.get("summary") or "") > MIN_CONCRETE_SUMMARY]
    supports = (len(concrete) >= MIN_SUPPORT_ROWS
                and not conflicts
                and not stale_rows
                and not unverified_rows)

    return {
        "rows": kept,
        "stale": len(stale_rows),
        "unverified": len(unverified_rows),
        "conflicts": len(conflicts),
        "supports_recommendation": supports,
        "conflict_entities": conflicts,
        "stale_summaries": [r.get("summary") or "" for r in stale_rows],
        "unverified_summaries": [r.get("summary") or "" for r in unverified_rows],
        "dropped": dropped,
    }


def empty_side_result():
    """The per-side result for a team with no rows — and the shape every
    zero-news side carries. supports_recommendation is False (fewer
    than 2 concrete rows), never a negative."""
    return {
        "rows": [],
        "stale": 0,
        "unverified": 0,
        "conflicts": 0,
        "supports_recommendation": False,
        "conflict_entities": [],
        "stale_summaries": [],
        "unverified_summaries": [],
        "dropped": 0,
    }


def empty_news_block(fetched_at=""):
    """The fixture `news` block when there is no RSS data at all
    (file missing/unparseable, or neither team has rows). Zero rows
    MUST produce status 'no_news' with empty lists — never an error,
    never a negative, never a fabricated row."""
    return {
        "source": "rss",
        "fetched_at": fetched_at or "",
        "home": empty_side_result(),
        "away": empty_side_result(),
        "total_rows": 0,
        "status": "no_news",
    }


# ---------------------------------------------------------------- join
def join_rss_news(packet_fixture, rss_teams, kickoff_iso, fetched_at=None):
    """Join the already-fetched RSS rows onto one fixture's packet block.

    packet_fixture: the enrichment `rec` dict (must carry `home` and
    `away` team names; `kickoff_wat` is NOT read here — the caller
    passes kickoff_iso explicitly so the join is testable on any
    fixture shape).
    rss_teams: the `teams` dict from rss_news_<date>.json
    ({slug: [rows]}); absent slug = no news for that team.
    kickoff_iso: kickoff as an ISO string (e.g. "2026-12-05 13:30:00+01:00"
    or "2026-12-05T13:30:00+01:00"); unparseable/missing -> every
    availability row on that fixture is stale (fail-closed).
    fetched_at: the rss file's fetched_at_utc ("" when unknown — never
    invented).

    Returns the fixture `news` block:
    {source: 'rss', fetched_at, home: {rows, stale, unverified,
    conflicts, supports_recommendation, ...}, away: {...},
    total_rows, status: 'has_news' | 'no_news'}.
    Zero rows -> status 'no_news', empty lists, supports False."""
    rss_teams = rss_teams or {}
    block = empty_news_block(fetched_at or "")
    total = 0
    for side in ("home", "away"):
        name = (packet_fixture or {}).get(side) or ""
        slug = slugify(name)
        team_words = set(slug.split("_")) if slug else set()
        rows = rss_teams.get(slug) or []
        if not rows:
            continue
        result = evaluate_news_intel(rows, kickoff_iso, team_words)
        block[side] = result
        total += len(result["rows"])
    block["total_rows"] = total
    block["status"] = "has_news" if total > 0 else "no_news"
    return block
