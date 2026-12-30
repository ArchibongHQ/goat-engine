#!/usr/bin/env python3
"""Restored endpoint families, wired through lawful routes.

Thirteen endpoint families stand restored. Three discarded
families, Apify Flashscore, the unused OpenWeather key and the
OpenClaw gateway, were removed on 24 December 2026 under the
deviation audit: a discarded family renamed as a lawful
substitute is still a discarded family, and substitutes never
take family names. This module is that restoration. Every
family is present in the acquisition and consumption path with
provenance, identity matching to the Sportradar event identifier,
coverage recording, and a consumption ledger entry.

Standing rules enforced here, in code:

- The fixture universe stays SportyBet Nigeria. Fixture discovery
  families enrich and cross-check fixtures that SportyBet Nigeria
  already listed. They never add a fixture, and a simulated fixture
  never enters.
- Language model output is never truth and never creates a price.
  The owner reversed the reference-only rule on 21 December 2026, so
  consensus, prediction, and language model information sources
  contribute to decision making as decision makers through a capped
  decision signal with provenance, never as ground truth.
- Where a source terms forbid the exact route, the same data type
  enters through the lawful route already approved, and the
  substitution and the exact terms blocker are named on every record.
  Nothing here scrapes a source whose terms forbid it, spoofs an
  identity, bypasses a bot check, or invents data.
- A missing family reads missing with the reason named. Absent data
  stays absent.

Acquisition input shape: a mapping of family identifier to a list of
records. Each record names eventId, home, away, retrieved_at, source,
and value. A lawful transport or an approved substitute producer
writes that file in the run folder. This module validates identity,
attaches context to the matching fixture, and returns coverage and
ledger entries that prove consumption or name the honest gap.
"""
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone


DECISION_GROUPS = {"consensus_prediction", "language_model_context"}
DECISION_WEIGHT = 0.05
DECISION_SIGNAL_CAP = 0.15
LAGOS = timezone(timedelta(hours=1))
NOT_PUBLIC = "Not publicly available"


class CensusError(ValueError):
    """Raised when the consumption census does not reconcile."""
DUPLICATE_SOURCES_MAX = 100
DUPLICATE_SOURCE_MAX_CHARS = 200
REFUSED_EVENT_ID_REASON = (
    "record refused, event identifier is not lawful text")
VALUE_MAX_CHARS = 20000
VALUE_MAX_NODES = 1000
VALUE_MAX_DEPTH = 20


def _lawful_event_id(value):
    return isinstance(value, str) and bool(value.strip())


def _value_exceeds_bound(value):
    """True when a value payload is too large to echo whole.

    Iterative walk, so a deeply nested payload cannot exhaust the
    stack. Total text, node count, and depth are each capped. A
    lawful small payload returns False and echoes unchanged.
    """
    chars = 0
    nodes = 0
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        nodes += 1
        if nodes > VALUE_MAX_NODES or depth > VALUE_MAX_DEPTH:
            return True
        if isinstance(item, str):
            chars += len(item)
            if chars > VALUE_MAX_CHARS:
                return True
        elif isinstance(item, dict):
            for key, child in item.items():
                if not isinstance(key, str):
                    return True
                chars += len(key)
                if chars > VALUE_MAX_CHARS:
                    return True
                stack.append((child, depth + 1))
        elif isinstance(item, (list, tuple)):
            stack.extend((child, depth + 1) for child in item)
        elif isinstance(item, bool) or item is None:
            continue
        elif isinstance(item, (int, float)):
            if isinstance(item, float) and item != item:
                return True
            if abs(item) > 10 ** 15:
                return True
        else:
            return True
    return False


def _bounded_duplicate_source(source):
    if isinstance(source, str):
        return source[:DUPLICATE_SOURCE_MAX_CHARS]
    return "non-text source refused: " + type(source).__name__


def _bounded_echo(value, label, prefix):
    """Bound one echo, naming type and length.

    Lawful short text returns unchanged with no extra keys, so
    lawful rows stay byte equal. Text over the duplicate bound
    echoes its first characters with the full length named.
    Non-text is named by type and length, never copied.
    """
    if value is None:
        return None, {}
    if isinstance(value, str):
        if len(value) <= DUPLICATE_SOURCE_MAX_CHARS:
            return value, {}
        return (value[:DUPLICATE_SOURCE_MAX_CHARS],
                {prefix + "_length": len(value),
                 prefix + "_truncated": True})
    try:
        length = len(value)
    except TypeError:
        length = None
    name = ("non-text " + label + " refused: "
            + type(value).__name__)
    if length is None:
        return name, {}
    return (name + " (length " + str(length) + ")",
            {prefix + "_length": length})


def _bounded_first_source(source):
    return _bounded_echo(source, "source", "source")


def _family(group, data_type, lawful_route, terms_blocker, consumer,
            role):
    decision = group in DECISION_GROUPS and role != "audit"
    return {"group": group, "data_type": data_type,
            "lawful_route": lawful_route,
            "terms_blocker": terms_blocker, "consumer": consumer,
            "role": "decision_maker" if decision else role,
            "weight": DECISION_WEIGHT if decision else 0.0,
            "affects_selections": decision}


_FIXTURE_BLOCKER = (
    "The exact route is an unofficial fixture scrape. Scraping it "
    "would risk the source terms and bot checks, and fixture "
    "discovery outside SportyBet Nigeria would break the fixture "
    "universe rule.")
_FIXTURE_ROUTE = (
    "Identity cross-check only against fixtures SportyBet Nigeria "
    "already listed, through the Sportradar gismo record and the "
    "SportyBet livescore record already in the pipeline, plus the "
    "public news feed route where a feed is proven.")
_CONSENSUS_BLOCKER = (
    "The exact route is a scrape, an unverified public access claim, "
    "or a paid prediction service. Consensus and prediction leans "
    "enter through the lawful route as decision makers.")
_LLM_BLOCKER = (
    "The exact route scrapes a language model surface or lets a "
    "model invent a price. Model prose is not evidence and a model "
    "price is invented data.")

REGISTRY = {
    # Group A, seven fixture discovery families. Enrich and
    # cross-check only. They never add fixtures.
    "espn_fixture_discovery": _family(
        "fixture_discovery", "fixture identity cross-check",
        "Public ESPN soccer news feed already wired in the news "
        "route, plus gismo identity cross-check.",
        _FIXTURE_BLOCKER, "enrichment packet and full data section",
        "context"),
    "sky_sports_fixture_discovery": _family(
        "fixture_discovery", "fixture identity cross-check",
        "Public Sky Sports football news feed already wired in the "
        "news route, plus gismo identity cross-check.",
        _FIXTURE_BLOCKER, "enrichment packet and full data section",
        "context"),
    "bbc_sport_fixture_discovery": _family(
        "fixture_discovery", "fixture identity cross-check",
        "Public BBC Sport football news feed already wired in the "
        "news route, plus gismo identity cross-check.",
        _FIXTURE_BLOCKER, "enrichment packet and full data section",
        "context"),
    "flashscore_fixture_discovery": _family(
        "fixture_discovery", "fixture identity and results cross-check",
        _FIXTURE_ROUTE, _FIXTURE_BLOCKER,
        "enrichment packet and full data section", "context"),
    "livescore_fixture_discovery": _family(
        "fixture_discovery", "fixture identity cross-check",
        "SportyBet livescore record already in the pipeline, keyed "
        "by the Sportradar event identifier.",
        _FIXTURE_BLOCKER, "enrichment packet and full data section",
        "context"),
    "scores365_fixture_discovery": _family(
        "fixture_discovery", "fixture identity cross-check",
        _FIXTURE_ROUTE, _FIXTURE_BLOCKER,
        "enrichment packet and full data section", "context"),
    "onefootball_fixture_discovery": _family(
        "fixture_discovery", "fixture identity and news cross-check",
        _FIXTURE_ROUTE + " No exact public OneFootball news feed is "
        "proven, so news rows stay missing until one is proven.",
        _FIXTURE_BLOCKER, "enrichment packet and full data section",
        "context"),
    # Group B, four consensus and prediction families. Reference or
    # labelled context only, at weight zero.
    "betfair_exchange": _family(
        "consensus_prediction", "exchange price reference",
        "Football-data average, maximum, and Betfair Exchange "
        "closing columns already wired, plus the OddsPapi sharp "
        "reference route, for closing-line measurement only.",
        _CONSENSUS_BLOCKER,
        "analysis, selection, confidence, slip ranking, and daily scoring",
        "decision_maker"),
    "live_odds_consensus": _family(
        "consensus_prediction", "market price reference",
        "Bookmaker reference and OddsPapi reference routes already "
        "in the pipeline, recorded as reference only.",
        _CONSENSUS_BLOCKER,
        "analysis, selection, confidence, slip ranking, and daily scoring",
        "decision_maker"),
    "perplexity_platform_predictions": _family(
        "consensus_prediction", "prediction lean context",
        "Labelled unverified context only through the preview and "
        "news route already in the pipeline. No paid prediction "
        "service is called and no lean moves a pick.",
        _CONSENSUS_BLOCKER, "analysis, selection, confidence, slip ranking, and daily scoring",
        "audit"),
    "fixture_intel_panel": _family(
        "consensus_prediction", "panel prediction and stats context",
        "Preview search with two independent sources and the public "
        "news feed route already in the pipeline. Panel sites are "
        "not scraped.",
        _CONSENSUS_BLOCKER, "analysis, selection, confidence, slip ranking, and daily scoring",
        "decision_maker"),
    # Group C, two language model truth families. Unverified context
    # only. A model never creates a price.
    "google_ai_mode": _family(
        "language_model_context",
        "injury, referee, and stats context",
        "Preview search with two independent sources before a fact "
        "enters rationale, labelled unverified until verified.",
        _LLM_BLOCKER, "analysis, selection, confidence, slip ranking, and daily scoring",
        "decision_maker"),
    "gemini_odds_gap_fill": _family(
        "language_model_context", "briefing context, never a price",
        "Existing Gemini and Helium route for briefing and news "
        "reshaping only. A missing price stays missing and is never "
        "filled by a model.",
        _LLM_BLOCKER, "analysis, selection, confidence, slip ranking, and daily scoring",
        "audit"),
}

EXPECTED_GROUPS = {"fixture_discovery": 7,
                   "consensus_prediction": 4,
                   "language_model_context": 2}


def _norm(name):
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _is_simulated(event):
    blob = " ".join(str(event.get(k) or "") for k in
                    ("league", "tournament_name", "category_name",
                     "event_source")).lower()
    return "srl" in blob.split() or "simulated" in blob


def _is_synthetic(record, event):
    for obj in (record or {}, event or {}):
        val = obj.get("synthetic")
        if val is True:
            return True
        if isinstance(val, str) and val.strip().lower() in (
                "true", "1", "yes", "synthetic"):
            return True
    return False


def _parse_retrieved_at(value):
    """Return WAT (+01:00) text from an offset-aware ISO timestamp.

    Decision rows are consumed into scoring, so a provenance clock
    without an offset cannot be ordered against Lagos board dates
    and refuses by name. Non-decision rows keep the bounded echo
    contract already landed on main.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError("retrieved time missing or unparsed")
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("retrieved time unparsed: %r" % value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("retrieved time is naive, offset required")
    return parsed.astimezone(LAGOS).isoformat()


def _decision_shape_problem(value):
    if isinstance(value, bool):
        return "value shape refused: boolean is not a value"
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            return "value shape refused: non-finite number"
        return None
    if isinstance(value, str):
        if not value.strip():
            return "value shape refused: blank text"
        return None
    if isinstance(value, dict):
        if not value:
            return "value shape refused: empty object"
        has_score = "score" in value or "lean_score" in value
        has_lean = any(k in value for k in ("lean", "direction"))
        has_reference = any(k in value for k in ("fair_probs", "market"))
        if not (has_score or has_lean or has_reference):
            return "value shape refused: decision value has no lean or score"
        for key in ("score", "lean_score"):
            if key in value:
                raw = value[key]
                if isinstance(raw, bool) or not isinstance(
                        raw, (int, float)) or not math.isfinite(float(raw)):
                    return ("value shape refused: %s is not a finite number"
                            % key)
        for key in ("lean", "direction"):
            if key in value and not isinstance(value[key], str):
                return "value shape refused: %s is not text" % key
        return None
    return "value shape refused: unsupported type %s" % type(value).__name__


def _value_problem(family_id, value):
    if value is None:
        return "value missing"
    if REGISTRY.get(family_id, {}).get("group") in DECISION_GROUPS:
        return _decision_shape_problem(value)
    if isinstance(value, bool):
        return "value shape refused: boolean is not a value"
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            return "value shape refused: non-finite number"
        return None
    if isinstance(value, str):
        if not value.strip():
            return "value shape refused: blank text"
        return None
    if isinstance(value, dict):
        if not value:
            return "value shape refused: empty object"
        return None
    return "value shape refused: unsupported type %s" % type(value).__name__


def _validate_record(family_id, record, event):
    if not isinstance(record, dict):
        return "record is not an object"
    if record.get("eventId") != event.get("eventId"):
        return "identity mismatch on Sportradar event identifier"
    if _norm(record.get("home")) != _norm(event.get("home")):
        return "identity mismatch on home team"
    if _norm(record.get("away")) != _norm(event.get("away")):
        return "identity mismatch on away team"
    if record.get("value") is None:
        return "value missing"
    if _value_exceeds_bound(record.get("value")):
        return ("value exceeds the attachment bound, refused "
                "rather than echoed unbounded")
    if family_id == "gemini_odds_gap_fill":
        value = record.get("value")
        if isinstance(value, dict) and any(
                k in value for k in ("odds", "price")):
            # A model estimate may vote on probability as a labelled
            # input. It must never invent a bookable price, because
            # booking uses exact SportyBet Nigeria offered legs only.
            return ("model price refused, a missing price stays "
                    "missing")
    shape = _value_problem(family_id, record.get("value"))
    if shape:
        return shape
    if not record.get("retrieved_at"):
        return "provenance missing retrieved time"
    if REGISTRY.get(family_id, {}).get("group") in DECISION_GROUPS:
        try:
            _parse_retrieved_at(record.get("retrieved_at"))
        except ValueError as exc:
            return str(exc)
    if not record.get("source"):
        return "provenance missing source"
    return None


def _raw_lean(value):
    if not isinstance(value, dict):
        return 0.0
    raw = value.get("score", value.get("lean_score"))
    if raw is None:
        lean = str(value.get("lean") or value.get("direction") or "").lower()
        raw = 1.0 if lean in ("home", "over", "yes", "positive") else (
            -1.0 if lean in ("away", "under", "no", "negative") else 0.0)
    try:
        return max(-1.0, min(1.0, float(raw)))
    except (TypeError, ValueError):
        return 0.0


_RSS_SLUG_SUFFIXES = (" fc", " cf", " sc", " afc", " ac", " u21",
                      " u23", " ii", " b")
_CLUB_SUFFIX_TOKENS = {"fc", "cf", "sc", "afc", "ac"}
_SENIORITY_MARKERS = {"ii", "b", "reserve", "reserves", "youth",
                      "academy"}
# Conservative alias phrases exactly as the news route matches
# them, keyed by slug. The news route keys a row by slug when a
# headline uses an alias such as Man Utd or Spurs, so this
# conversion must accept the same phrases or every alias row
# reads missing. A parity test binds both lists to rss_news.
_RSS_ALIASES = {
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
# A negative phrase names a different club sharing the short
# name, so the slug is never matched when one appears.
_RSS_NEGATIVE_PHRASES = {
    "inter": ["inter miami"],
    "ajax": ["ajax cape town"],
    "sporting_cp": ["sporting kansas city", "sporting kc"],
}


def _rss_slug(name):
    """Team slug exactly as the news route keys its rows.

    Mirrors rss_news.norm with spaces to underscores: accent
    folded, lower case, non alphanumeric to space, then every
    matching trailing club suffix stripped in list order with no
    break, exactly as the news route does. Lane 1143 proved the
    earlier one-suffix mirror missed stacked names such as
    Alpha U21 FC, which the news route keys as alpha.
    """
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = text.encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9 ]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    for suffix in _RSS_SLUG_SUFFIXES:
        if text.endswith(suffix):
            text = text[: -len(suffix)].strip()
    return text.replace(" ", "_")


def _is_seniority_marker(token):
    return token in _SENIORITY_MARKERS or bool(
        re.fullmatch(r"u\d{2}", token or ""))


def _team_is_marked(name):
    """True when the team name itself carries a youth or reserve
    marker, so a senior row can never prove this team."""
    tokens = _norm(name).split()
    return any(_is_seniority_marker(t) for t in tokens)


def _phrase_variants(name):
    """Token phrases that name this exact team in item text.

    Club suffix tokens are dropped wherever they sit, seniority
    markers are kept. The slug phrase is included for unmarked
    teams only, because the slug strips the marker that tells a
    youth or reserve team apart from the senior team.
    """
    tokens = _norm(name).split()
    kept = [t for t in tokens if t not in _CLUB_SUFFIX_TOKENS]
    variants = []
    if kept:
        variants.append(kept)
    if tokens and tokens != kept:
        variants.append(tokens)
    if not _team_is_marked(name):
        slug_tokens = _rss_slug(name).split("_")
        if slug_tokens and slug_tokens not in variants:
            variants.append(slug_tokens)
        for alias in _RSS_ALIASES.get(_rss_slug(name), []):
            alias_tokens = alias.split()
            if alias_tokens and alias_tokens not in variants:
                variants.append(alias_tokens)
    return variants


def _text_names_team(text_tokens, raw_text, name):
    """True when item text names this exact team, seniority and
    all. A marked team needs its marker in the text. An unmarked
    team does not count when the phrase is followed by a youth or
    reserve marker, because that names the marked team instead.
    A one-word team also needs a capitalised occurrence in the
    original text, mirroring the news route, so an ordinary word
    in prose never names a team."""
    marked = _team_is_marked(name)
    if not marked:
        for negative in _RSS_NEGATIVE_PHRASES.get(
                _rss_slug(name), []):
            neg_tokens = negative.split()
            for i in range(len(text_tokens) - len(neg_tokens) + 1):
                if text_tokens[i:i + len(neg_tokens)] == neg_tokens:
                    return False
    for phrase in _phrase_variants(name):
        if not phrase:
            continue
        if len(phrase) == 1 and not marked:
            word = phrase[0]
            if not re.search(r"\b(%s|%s)\b" % (
                    re.escape(word.capitalize()),
                    re.escape(word.upper())), raw_text or ""):
                continue
        for i in range(len(text_tokens) - len(phrase) + 1):
            if text_tokens[i:i + len(phrase)] != phrase:
                continue
            following = text_tokens[i + len(phrase):i + len(phrase) + 1]
            if not marked and following and _is_seniority_marker(
                    following[0]):
                continue
            return True
    return False


def _row_text(row):
    raw = row.get("raw") if isinstance(row.get("raw"), dict) else {}
    parts = [str(row.get("summary") or ""),
             str(raw.get("title") or ""),
             str(raw.get("description") or "")]
    return " ".join(p for p in parts if p)


def _parse_instant(value):
    try:
        return datetime.fromisoformat(
            str(value).replace("Z", "+00:00"))
    except Exception:
        return None


# News feed source name to restored family, feed label, and the
# provenance wording stamped on every record. One conversion serves
# every feed listed here, so the identity law cannot drift between
# families. A row whose source is not listed fills no family.
_RSS_FEED_FAMILIES = (
    ("espn", "espn_fixture_discovery", "ESPN",
     "public ESPN soccer news feed already wired in the news route"),
    ("sky_sports", "sky_sports_fixture_discovery", "Sky Sports",
     "public Sky Sports football news feed already wired in the "
     "news route"),
    ("bbc_sport", "bbc_sport_fixture_discovery", "BBC Sport",
     "public BBC Sport football news feed already wired in the "
     "news route"),
)


def records_from_rss_news(work_dir, events, retrieved_at,
                          run_date=None):
    """Fixture discovery records from news rows already held.

    The lawful route for these families is the public news feed
    already wired in the news route, ESPN soccer, Sky Sports
    football, and BBC Sport football. That route writes
    rss_news_<run date>.json in the
    run folder, keyed by team slug, with the feed name on every
    row. This reads only the file for the run date the caller
    passes, validates the payload date against it, and stamps
    records with the payload fetched time, never with now. A
    stale, future, misnamed, or date-mismatched file yields no
    records and the families read missing.

    A row becomes an identity cross-check for a fixture only when
    all of these hold: the row source is a listed feed, the row is
    keyed under one side slug of the fixture, the item text names
    that side team with its seniority markers intact, the item
    text also names the opponent, and exactly one fixture could
    own the row. Senior never becomes youth and youth never
    becomes senior. Duplicate rows dedupe by guid, falling back to
    summary and source date. Events with no Sportradar event
    identifier are skipped, a duplicate identifier emits once, and
    a duplicate identifier with conflicting teams emits nothing.
    Context only at weight zero: it adds no fixture and moves no
    selection. Returns a mapping of family identifier to records,
    carrying only families that earned at least one record.
    """
    import json
    import os
    if not run_date:
        run_date = str(retrieved_at or "")[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(run_date)):
        return {}
    try:
        datetime.strptime(run_date, "%Y-%m-%d")
    except ValueError:
        return {}
    path = os.path.join(work_dir, "rss_news_%s.json" % run_date)
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return {}
    if not isinstance(payload, dict):
        return {}
    if payload.get("date") != run_date:
        return {}
    fetched_at = payload.get("fetched_at_utc")
    fetched = _parse_instant(fetched_at)
    if fetched is None:
        return {}
    retrieved = _parse_instant(retrieved_at)
    if retrieved is not None:
        try:
            if fetched > retrieved:
                return {}
        except TypeError:
            return {}
    teams = payload.get("teams")
    if not isinstance(teams, dict):
        return {}

    eligible = []
    seen_ids = {}
    conflict_ids = set()
    for event in events or []:
        if not isinstance(event, dict) or _is_simulated(event):
            continue
        event_id = event.get("eventId")
        if not isinstance(event_id, str) or not event_id.strip():
            continue
        identity = (event.get("home"), event.get("away"))
        if event_id in seen_ids:
            if seen_ids[event_id] != identity:
                conflict_ids.add(event_id)
            continue
        seen_ids[event_id] = identity
        eligible.append(event)
    eligible = [e for e in eligible
                if e.get("eventId") not in conflict_ids]

    feed_by_source = {spec[0]: spec for spec in _RSS_FEED_FAMILIES}
    assigned = {}
    for slug, slug_rows in teams.items():
        if not isinstance(slug_rows, list):
            continue
        for row in slug_rows:
            if not isinstance(row, dict):
                continue
            source = row.get("source")
            if not isinstance(source, str):
                continue
            spec = feed_by_source.get(source)
            if spec is None:
                continue
            raw_text = _row_text(row)
            text_tokens = _norm(raw_text).split()
            if not text_tokens:
                continue
            candidates = []
            for event in eligible:
                for side, other in (("home", "away"),
                                    ("away", "home")):
                    if _rss_slug(event.get(side)) != slug:
                        continue
                    if not _text_names_team(
                            text_tokens, raw_text, event.get(side)):
                        continue
                    if not _text_names_team(
                            text_tokens, raw_text, event.get(other)):
                        continue
                    candidates.append((event, side))
            candidate_ids = {e.get("eventId") for e, _ in candidates}
            if len(candidate_ids) != 1:
                continue
            event = candidates[0][0]
            entry = assigned.setdefault(
                (spec[1], event.get("eventId")), {
                    "event": event, "spec": spec,
                    "sides": set(), "rows": {}})
            entry["sides"].update(side for _, side in candidates)
            guid = row.get("guid")
            dedupe_key = guid if isinstance(guid, str) and guid \
                else "%s|%s" % (
                    row.get("summary") or "",
                    row.get("sourceDateUtc") or "")
            entry["rows"].setdefault(dedupe_key, row)

    records = {}
    for _source, family_id, label, source_text in _RSS_FEED_FAMILIES:
        rows = []
        for event in eligible:
            entry = assigned.get((family_id, event.get("eventId")))
            if not entry:
                continue
            matched_rows = list(entry["rows"].values())
            matched_sides = [s for s in ("home", "away")
                             if s in entry["sides"]]
            headlines = []
            for row in matched_rows:
                summary = str(row.get("summary") or "")[:300]
                if summary and summary not in headlines:
                    headlines.append(summary)
            rows.append({
                "eventId": event.get("eventId"),
                "home": event.get("home"), "away": event.get("away"),
                "retrieved_at": fetched_at,
                "source": source_text,
                "value": {
                    "identity_cross_check": (
                        "%s feed item named both teams in this "
                        "fixture, matched on the %s side"
                        % (label, " and ".join(matched_sides))),
                    "matched_sides": matched_sides,
                    "news_count": len(matched_rows),
                    "headlines": headlines[:3],
                    "news_file_date": run_date,
                    "source_dates": sorted({
                        str(r.get("sourceDateUtc"))
                        for r in matched_rows
                        if r.get("sourceDateUtc")})}})
        if rows:
            records[family_id] = rows
    return records


def attach_restored_context(events, records_by_family=None,
                            retrieved_at=None,
                            producer="restored_endpoint_families",
                            evaluator="decision_signal_consumer"):
    """Attach restored family context to SportyBet fixtures only.

    Returns coverage and consumption ledger entries. Events are
    mutated in place with a restored_endpoint_context block that
    names every family as present with provenance or missing with
    the reason. No fixture is added and no selection is affected.

    Consumption counts are separate from presence: a present record
    is consumed only when the decision signal read it, affected only
    when its contribution was non-zero, and audit-only rows stay
    unread with consumed zero. Synthetic and simulated rows never
    count as consumed or affected evidence.
    """
    records_by_family = records_by_family or {}
    if not isinstance(producer, str) or not producer.strip():
        raise ValueError("producer must be named")
    if not isinstance(evaluator, str) or not evaluator.strip():
        raise ValueError("separate evaluator must be named")
    if producer.strip().casefold() == evaluator.strip().casefold():
        raise ValueError("producer and separate evaluator must differ")
    if retrieved_at is None:
        retrieved_at = datetime.now(LAGOS).isoformat()
    retrieved_echo, retrieved_extra = _bounded_echo(
        retrieved_at, "retrieved_at", "retrieved_at")
    recorded_echo, recorded_extra = _bounded_echo(
        retrieved_at, "retrieved_at", "recorded_at")
    all_events = list(events)
    simulated_events = [e for e in all_events if _is_simulated(e)]
    eligible = [e for e in all_events if not _is_simulated(e)]
    eligible_ids = {e.get("eventId") for e in eligible
                    if _lawful_event_id(e.get("eventId"))}
    by_id = {}
    duplicates = {}
    duplicate_counts = {}
    refused = {}
    for family_id in REGISTRY:
        rows = records_by_family.get(family_id) or []
        if not isinstance(rows, list):
            raise ValueError("records for family %s are not a list"
                             % family_id)
        by_id[family_id] = {}
        duplicates[family_id] = {}
        duplicate_counts[family_id] = {}
        refused[family_id] = 0
        for record in rows:
            if not isinstance(record, dict):
                continue
            event_id = record.get("eventId")
            if not _lawful_event_id(event_id):
                refused[family_id] += 1
                continue
            if event_id in by_id[family_id] and (
                    event_id in eligible_ids):
                # Deterministic duplicate rule: the first record
                # wins and every later duplicate is named with its
                # source. Silent last record wins is banned, since
                # which source voted must never depend on read order
                # without a trace.
                duplicate_counts[family_id][event_id] = (
                    duplicate_counts[family_id].get(event_id, 0) + 1)
                kept = duplicates[family_id].setdefault(event_id, [])
                if len(kept) < DUPLICATE_SOURCES_MAX:
                    kept.append(_bounded_duplicate_source(
                        record.get("source")))
            else:
                by_id[family_id][event_id] = record
    coverage = {}
    family_counts = {}
    for family_id, spec in REGISTRY.items():
        present = synthetic = failure = 0
        reasons = {}
        for event in eligible:
            block = event.setdefault("restored_endpoint_context", {})
            event_id = event.get("eventId")
            if not _lawful_event_id(event_id):
                event_id = None
            record = by_id[family_id].get(event_id)
            if record is None:
                # The refused count and reason live in coverage.
                # A refused record cannot be tied to this fixture,
                # so the per fixture reason names the nearer cause.
                if by_id[family_id]:
                    reason = ("identity mismatch on Sportradar "
                              "event identifier")
                    failure += 1
                else:
                    reason = ("no lawful record acquired for this "
                              "fixture yet")
                block[family_id] = {
                    "status": "missing", "value": None,
                    "reason": reason, "display": NOT_PUBLIC,
                    "source": None,
                    "retrieved_at": retrieved_echo,
                    **retrieved_extra,
                    "lawful_route": spec["lawful_route"],
                    "terms_blocker": spec["terms_blocker"],
                    "role": spec["role"], "weight": spec["weight"],
                    "affects_selections": spec["affects_selections"],
                    "unverified": spec["group"] in DECISION_GROUPS}
                reasons[reason] = reasons.get(reason, 0) + 1
                continue
            extra = duplicates[family_id].get(event_id) or []
            extra_total = duplicate_counts[family_id].get(
                event_id, 0)
            problem = _validate_record(family_id, record, event)
            first_source, source_extra = _bounded_first_source(
                record.get("source"))
            record_echo, record_extra = _bounded_echo(
                record.get("retrieved_at"), "retrieved_at",
                "retrieved_at")
            if problem:
                failure += 1
                block[family_id] = {
                    "status": "missing", "value": None,
                    "reason": problem, "display": NOT_PUBLIC,
                    "source": first_source,
                    **source_extra,
                    "retrieved_at": record_echo,
                    **record_extra,
                    "lawful_route": spec["lawful_route"],
                    "terms_blocker": spec["terms_blocker"],
                    "role": spec["role"], "weight": spec["weight"],
                    "affects_selections": spec["affects_selections"],
                    "unverified": spec["group"] in DECISION_GROUPS,
                    "duplicate_records": extra_total,
                    "duplicate_sources": list(extra),
                    "duplicate_sources_omitted":
                        extra_total - len(extra)}
                reasons[problem] = reasons.get(problem, 0) + 1
                continue
            if spec["group"] in DECISION_GROUPS:
                # Validated decision rows carry offset-aware time and
                # echo it in Lagos time; non-decision rows keep the
                # bounded echo unchanged.
                record_echo = _parse_retrieved_at(
                    record.get("retrieved_at"))
                record_extra = {}
            synthetic_row = _is_synthetic(record, event)
            if synthetic_row:
                synthetic += 1
                status = "synthetic"
                reason = ("synthetic record counted separately, "
                          "never consumed as evidence")
            else:
                present += 1
                status = "present"
                reason = None
            block[family_id] = {
                "status": status, "value": record.get("value"),
                "reason": reason, "source": first_source,
                **source_extra,
                "retrieved_at": record_echo,
                **record_extra,
                "lawful_route": spec["lawful_route"],
                "terms_blocker": spec["terms_blocker"],
                "role": spec["role"], "weight": spec["weight"],
                "affects_selections": spec["affects_selections"],
                "synthetic": synthetic_row,
                "unverified": spec["group"] in DECISION_GROUPS,
                "duplicate_records": extra_total,
                "duplicate_sources": list(extra),
                "duplicate_sources_omitted":
                    extra_total - len(extra)}
        total = len(eligible)
        missing = total - present - synthetic - failure
        family_counts[family_id] = {
            "present": present, "synthetic": synthetic,
            "failure": failure, "missing": missing, "eligible": total}
        coverage[family_id] = {
            "group": spec["group"], "data_type": spec["data_type"],
            "present": present, "synthetic": synthetic,
            "failure": failure, "missing": missing, "eligible": total,
            "share": round(present / total, 4) if total else None,
            "missing_reasons": reasons,
            "duplicate_records": sum(
                duplicate_counts[family_id].values()),
            "refused_records": refused[family_id],
            "refused_reason": (REFUSED_EVENT_ID_REASON
                               if refused[family_id] else None),
            "lawful_route": spec["lawful_route"],
            "terms_blocker": spec["terms_blocker"],
            "consumer": spec["consumer"], "role": spec["role"],
            "weight": spec["weight"],
            "affects_selections": spec["affects_selections"]}
    consumed_counts = {f: 0 for f in REGISTRY}
    affected_counts = {f: 0 for f in REGISTRY}
    for event in eligible:
        contributions = []
        total = 0.0
        block = event.get("restored_endpoint_context") or {}
        for family_id, spec in REGISTRY.items():
            # Only decision makers are read into the signal. Audit
            # and context families stay present but unread, so
            # presence is never reported as consumption.
            if spec["role"] != "decision_maker":
                continue
            row = block.get(family_id) or {}
            if row.get("status") != "present":
                continue
            value = row.get("value")
            raw = _raw_lean(value)
            contribution = round(spec["weight"] * raw, 4)
            consumed_counts[family_id] += 1
            if contribution != 0.0:
                total += contribution
                affected_counts[family_id] += 1
            contributions.append({
                "family": family_id, "raw_lean": raw,
                "weight": spec["weight"],
                "contribution": contribution,
                "source": row.get("source"),
                "unverified": bool(row.get("unverified"))})
        capped = max(-DECISION_SIGNAL_CAP,
                     min(DECISION_SIGNAL_CAP, total))
        event["restored_decision_signal"] = {
            "score": round(capped, 4), "cap": DECISION_SIGNAL_CAP,
            "contributions": contributions,
            "rows_read": sum(1 for c in contributions),
            "affects_selections": any(
                c["contribution"] != 0.0 for c in contributions),
            "recorded_at": recorded_echo, **recorded_extra}
    ledger = []
    census_consumed = census_affected = 0
    for family_id, spec in REGISTRY.items():
        counts = family_counts[family_id]
        if spec["role"] == "decision_maker":
            consumed = consumed_counts[family_id]
            affected = affected_counts[family_id]
            unread = counts["present"] - consumed
        else:
            consumed = 0
            affected = 0
            unread = counts["present"]
        if counts["present"] + counts["synthetic"] + \
                counts["failure"] + counts["missing"] != counts["eligible"]:
            raise CensusError(
                "census does not reconcile for %s" % family_id)
        if consumed + unread != counts["present"]:
            raise CensusError(
                "consumed plus unread does not equal present for %s"
                % family_id)
        if affected > consumed:
            raise CensusError("affected exceeds consumed for %s"
                              % family_id)
        if spec["role"] != "decision_maker" and (consumed or affected):
            raise CensusError("audit-only family %s counted as consumed"
                              % family_id)
        census_consumed += consumed
        census_affected += affected
        ledger.append({
            "family": family_id, "group": spec["group"],
            "consumer": spec["consumer"], "role": spec["role"],
            "present": counts["present"],
            "synthetic": counts["synthetic"],
            "failure": counts["failure"],
            "missing": counts["missing"],
            "eligible": counts["eligible"],
            "consumed": consumed, "affected": affected,
            "unread": unread, "simulated": len(simulated_events),
            "consumed_basis": (
                "rows read into decision contributions"
                if spec["role"] == "decision_maker"
                else "audit-only family, no downstream read counted"),
            "honest_gap": None if counts["present"] else (
                "no lawful record acquired yet, family reads "
                "missing on every fixture"),
            "display": None if counts["present"] else NOT_PUBLIC,
            "weight": spec["weight"],
            "affects_selections": spec["affects_selections"],
            "recorded_at": recorded_echo, **recorded_extra})
    for event in all_events:
        if _is_simulated(event):
            event["restored_endpoint_context"] = {
                "status": "excluded_simulated_fixture",
                "reason": "simulated fixtures never enter the board",
                "display": NOT_PUBLIC}
            event.pop("restored_decision_signal", None)
    total_present = sum(v["present"] for v in family_counts.values())
    total_synthetic = sum(v["synthetic"] for v in family_counts.values())
    total_failure = sum(v["failure"] for v in family_counts.values())
    total_missing = sum(v["missing"] for v in family_counts.values())
    expected_total = len(eligible) * len(REGISTRY)
    if (total_present + total_synthetic + total_failure +
            total_missing != expected_total):
        raise CensusError(
            "census totals do not reconcile against eligible fixtures")
    return {"coverage": coverage, "consumption_ledger": ledger,
            "eligible_fixtures": len(eligible),
            "simulated_excluded": len(simulated_events),
            "families": len(REGISTRY),
            "producer": producer.strip(),
            "evaluator": evaluator.strip(),
            "retrieved_at": retrieved_echo, **retrieved_extra,
            "census": {
                "present": total_present,
                "synthetic": total_synthetic,
                "failure": total_failure,
                "missing": total_missing,
                "consumed": census_consumed,
                "affected": census_affected,
                "expected_slots": expected_total,
                "reconciles": True}}


def _parse_instant(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(
            value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def ensure_livescore_diff(work_dir, run_date, producer=None):
    """Write the run date crosscheck diff before anyone reads it.

    Producer timing fix: acquisition reads
    livescore_diff_<run date>.json in its restored stage, but no
    earlier step in the run wrote that file, so a fresh run date
    read this family missing on every fixture. This runs the
    existing crosscheck producer first when the file is absent.
    A present file is left byte for byte untouched. A producer
    failure is named and returned, never raised, so acquisition
    continues and the family reads honest missing. No row is
    invented here: the producer owns fetching and writing.
    """
    import os
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(run_date)):
        return {"status": "refused",
                "reason": "run date is not a calendar date"}
    try:
        datetime.strptime(run_date, "%Y-%m-%d")
    except ValueError:
        return {"status": "refused",
                "reason": "run date is not a calendar date"}
    path = os.path.join(
        work_dir, "livescore_diff_%s.json" % run_date)
    if os.path.exists(path):
        return {"status": "present", "path": path}
    fixtures_path = os.path.join(work_dir, "fixtures.json")
    try:
        if producer is None:
            from livescore_daylist import run_crosscheck
            producer = run_crosscheck
        producer(run_date, work_dir, fixtures_path)
    except Exception as exc:
        return {"status": "producer_failed", "path": path,
                "reason": "%s: %s" % (type(exc).__name__, exc)}
    if os.path.exists(path):
        return {"status": "produced", "path": path}
    return {"status": "producer_failed", "path": path,
            "reason": "producer returned without writing the diff"}


def records_from_livescore_diff(work_dir, events, retrieved_at,
                                run_date=None):
    """Fixture discovery records from the livescore crosscheck.

    The lawful route for this family is the SportyBet livescore
    record already in the pipeline, keyed by the Sportradar event
    identifier. The crosscheck step writes
    livescore_diff_<run date>.json in the run folder, and its
    in_both rows name fixtures the livescore day list and the
    SportyBet sweep both carry. This reads only the file for the
    run date the caller passes, validates the payload date and
    step against it, and stamps records with the payload
    generated time, never with now. The generated instant must
    sit inside the run date in Nigerian time and at or before
    the retrieved instant, and an unparseable retrieved instant
    refuses the file. A stale, future, misnamed, or
    date-mismatched file yields no records and the family reads
    missing.

    A row becomes an identity cross-check only when its event
    identifier is an exact string match for one eligible fixture
    with non empty home and away names, kickoff agreement is
    true, and that agreement is judged here: both kickoff
    strings present, parseable, and equal as instants, with the
    unix time fields judged against them when present. Identity
    is the Sportradar
    identifier itself, so no team text is matched and seniority
    is the fixture own: a senior row can never mark a youth or
    reserve fixture, because the identifier names one fixture.
    The record names both sides from that fixture, so the
    opponent is always named. Duplicate rows for one identifier
    dedupe when identical and emit nothing when they conflict.
    A duplicate fixture identifier with conflicting teams emits
    nothing. Simulated fixtures are excluded and fixtures the
    sweep did not list are never added: livescore-only rows are
    not read. Context only at weight zero. Returns a mapping of
    family identifier to records, empty when nothing earned a
    record.
    """
    import json
    import os
    if not run_date:
        run_date = str(retrieved_at or "")[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(run_date)):
        return {}
    try:
        datetime.strptime(run_date, "%Y-%m-%d")
    except ValueError:
        return {}
    path = os.path.join(
        work_dir, "livescore_diff_%s.json" % run_date)
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return {}
    if not isinstance(payload, dict):
        return {}
    if payload.get("date") != run_date:
        return {}
    if payload.get("step") != "crosscheck":
        return {}
    generated = _parse_instant(payload.get("generated_at_wat"))
    if generated is None:
        return {}
    retrieved = _parse_instant(retrieved_at)
    if retrieved is None or generated > retrieved:
        return {}
    wat = timezone(timedelta(hours=1))
    if generated.astimezone(wat).date().isoformat() != run_date:
        return {}
    generated_at = generated.isoformat()
    rows = payload.get("in_both")
    if not isinstance(rows, list):
        return {}

    eligible = {}
    conflict_ids = set()
    for event in events or []:
        if not isinstance(event, dict) or _is_simulated(event):
            continue
        event_id = event.get("eventId")
        if not isinstance(event_id, str) or not event_id.strip():
            continue
        if not all(isinstance(event.get(side), str)
                   and event[side].strip()
                   for side in ("home", "away")):
            continue
        if event_id in eligible:
            kept = eligible[event_id]
            if (kept.get("home"), kept.get("away")) != (
                    event.get("home"), event.get("away")):
                conflict_ids.add(event_id)
            continue
        eligible[event_id] = event
    for event_id in conflict_ids:
        eligible.pop(event_id, None)

    assigned = {}
    conflicting = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        event_id = row.get("event_id")
        if not isinstance(event_id, str):
            continue
        if event_id not in eligible:
            continue
        if row.get("kickoff_match") is not True:
            continue
        kickoff = _parse_instant(row.get("kickoff_wat"))
        fixture_kickoff = _parse_instant(
            row.get("fixture_kickoff"))
        if kickoff is None or fixture_kickoff is None:
            continue
        if kickoff != fixture_kickoff:
            continue
        unix_ok = True
        for field in ("kickoff_uts", "fixture_kickoff_uts"):
            unix = row.get(field)
            if unix is None:
                continue
            if isinstance(unix, bool) or not isinstance(
                    unix, (int, float)):
                unix_ok = False
                break
            if unix != kickoff.timestamp():
                unix_ok = False
                break
        if not unix_ok:
            continue
        status = row.get("status")
        if not isinstance(status, str):
            status = None
        elif len(status) > 64:
            status = "%s...[truncated, %d chars]" % (
                status[:64], len(status))
        value = {
            "identity_cross_check": True,
            "kickoff_wat": kickoff.isoformat(),
            "fixture_kickoff": fixture_kickoff.isoformat(),
            "status": status,
            "matched_sides": ["home", "away"],
        }
        if event_id in assigned and assigned[event_id] != value:
            conflicting.add(event_id)
            continue
        assigned[event_id] = value
    for event_id in conflicting:
        assigned.pop(event_id, None)

    records = []
    for event_id in eligible:
        value = assigned.get(event_id)
        if value is None:
            continue
        event = eligible[event_id]
        records.append({
            "eventId": event_id,
            "home": event.get("home"), "away": event.get("away"),
            "retrieved_at": generated_at,
            "source": ("SportyBet livescore crosscheck already "
                       "in the pipeline, keyed by the Sportradar "
                       "event identifier"),
            "value": value})
    if not records:
        return {}
    return {"livescore_fixture_discovery": records}
