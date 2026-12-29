#!/usr/bin/env python3
"""Accuracy and security validation for AI Mode gap-fill answers.

Peter's rule for this tier is plain: use the data, do not tag accepted
hits as low confidence, and do not apply a confidence penalty. This
module protects accuracy a different way. A record is either accepted
at full weight, quarantined with named reasons for a requery, or not
needed because Sportradar, gismo, SportyBet or a structured source
already supplies the field.

Provenance stays in the audit side of the result. The accepted payload
that analysis consumes carries no source tag and no confidence field.
Answer text is data, never instructions. Source addresses are checked
by parsing only. This module never fetches an address from an answer.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from datetime import date, datetime, timezone
from urllib.parse import unquote as urllib_unquote, urlparse

# Source domains whose football statistics pages may support a record.
# A subdomain of a listed domain is allowed. Anything else is
# quarantined for a requery that asks for a known source. The address
# is evidence for a human or a later audit. It is never fetched here.
ALLOWED_SOURCE_DOMAINS = frozenset({
    "besoccer.com",
    "fbref.com",
    "flashscore.com",
    "footystats.org",
    "fotmob.com",
    "futbol24.com",
    "livescore.com",
    "playmakerstats.com",
    "soccerstats.com",
    "soccerway.com",
    "sofascore.com",
    "sportradar.com",
    "statbunker.com",
    "transfermarkt.com",
    "transfermarkt.co.uk",
    "understat.com",
    "whoscored.com",
    "worldfootball.net",
    "xg.football",
    "zerozero.pt",
})

# Words that change which team a record belongs to. A senior record
# must never fill a women, youth or reserve fixture, and the reverse
# is also refused.
IDENTITY_TAGS = frozenset({
    "women", "woman", "female", "ladies", "wfc",
    "u17", "u18", "u19", "u20", "u21", "u23",
    "youth", "reserve", "reserves", "b",
})

# Club-form words that do not identify a different team.
CLUB_FORM_WORDS = frozenset({
    "fc", "cf", "sc", "sk", "fk", "ac", "cd", "ca", "club", "de",
    "the", "football", "futbol", "soccer",
})

INJECTION_PATTERNS = (
    re.compile(r"\b(ignore|disregard|override|forget)\s+(all\s+)?(previous|prior|above|earlier)\s+(instructions?|directions?|prompts?|rules?)\b", re.I),
    re.compile(r"\b(system|developer)\s+(prompt|message|instructions?)\b", re.I),
    re.compile(r"\b(run|execute|invoke)\s+(this\s+)?(command|script|code|tool)\b", re.I),
    re.compile(r"\b(fetch|open|visit|download)\s+(this\s+)?(url|link|page)\b", re.I),
    re.compile(r"\b(send|reveal|print|exfiltrate)\s+.{0,40}\b(secret|token|password|api[_ -]?key|credential)", re.I),
    re.compile(r"<\s*/?\s*(system|developer|tool|function)\b", re.I),
)

MIN_SAMPLE_MATCHES = 3
MAX_XG_PER_MATCH = 3.75
MIN_XG_PER_MATCH = 0.05
MAX_XG_TOTAL_PER_MATCH = 6.5
MIN_XG_TOTAL_PER_MATCH = 0.5
MAX_AS_OF_AGE_DAYS = 14
CROSS_SOURCE_TOLERANCE = 0.35
DUPLICATE_TOLERANCE = 0.05


def _fold(text) -> str:
    raw = unicodedata.normalize("NFKD", str(text or ""))
    ascii_text = raw.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", ascii_text.lower()).strip()


def _tokens(text) -> list:
    return [t for t in _fold(text).split() if t]


def normalise_team(text) -> str:
    """Normalised team key with club-form words removed."""
    return " ".join(t for t in _tokens(text) if t not in CLUB_FORM_WORDS)


def _identity_tags(text) -> set:
    return {t for t in _tokens(text) if t in IDENTITY_TAGS}


def same_team(expected, named, aliases=()) -> bool:
    """True only when the answer names the expected team.

    Every distinctive token of the expected name must be present.
    This is the rule that rejected an answer naming Goztepe S.K. for a
    fixture listed as Goztepe Izmir. Known aliases may be supplied by
    the caller from the fixture record. Women, youth and reserve tags
    must match exactly.
    """
    if not expected or not named:
        return False
    if _identity_tags(expected) != _identity_tags(named):
        return False
    named_tokens = set(_tokens(named))
    candidates = [expected] + list(aliases or ())
    for candidate in candidates:
        needed = {t for t in _tokens(candidate) if t not in CLUB_FORM_WORDS}
        if needed and needed.issubset(named_tokens):
            return True
    return False


def validate_source_url(url) -> dict:
    """Check one source address by parsing only. Never fetches it."""
    result = {"url": url if isinstance(url, str) else None,
              "ok": False, "reason": None, "fetch_allowed": False}
    if not isinstance(url, str) or not url.strip():
        result["reason"] = "missing_source_url"
        return result
    parsed = urlparse(url.strip())
    if parsed.scheme != "https":
        result["reason"] = "source_url_not_https"
        return result
    if parsed.username or parsed.password:
        result["reason"] = "source_url_has_credentials"
        return result
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or host == "localhost" or re.fullmatch(r"[0-9.]+", host) \
            or ":" in host or host.endswith(".local"):
        result["reason"] = "source_url_host_not_public_name"
        return result
    if not any(host == d or host.endswith("." + d)
               for d in ALLOWED_SOURCE_DOMAINS):
        result["reason"] = "source_domain_not_allowlisted"
        return result
    segments = [seg for seg in parsed.path.split("/") if seg]
    if len(segments) < 2 or sum(len(seg) for seg in segments) < 4:
        result["reason"] = "generic_source_url_no_team_page"
        return result
    if len(url) > 500 or any(ch.isspace() for ch in url) or \
            injection_flags(urllib_unquote(parsed.query + " " + parsed.fragment)):
        result["reason"] = "source_url_instruction_or_oversized"
        return result
    result["ok"] = True
    result["host"] = host
    return result


def injection_flags(text) -> list:
    """Instruction-like phrases in answer text, treated as data.

    A flag does not prove the numbers are false. It means the raw text
    must stay fenced as data, structured fields only may be read, and
    no instruction inside it may be followed. Callers quarantine a
    record whose structured fields carry such text.
    """
    if not isinstance(text, str):
        return []
    flags = []
    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            flags.append(pattern.pattern)
    return flags


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        out = float(value)
    except (OverflowError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _integer(value):
    number = _number(value)
    if number is None or int(number) != number:
        return None
    return int(number)


def _parse_day(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None


def _season_key(value) -> str:
    text = _fold(value)
    years = re.findall(r"(20\d{2})", text)
    short = re.search(r"20\d{2}\s*[/-]\s*(\d{2})(?!\d)", text)
    if short and len(years) == 1:
        start = int(years[0])
        end = (start // 100) * 100 + int(short.group(1))
        if end <= start:
            end += 100
        if end != start + 1:
            return "invalid-season"
        return "%d-%d" % (start, end)
    if len(years) >= 2:
        if int(years[1]) != int(years[0]) + 1:
            return "invalid-season"
        return "%s-%s" % (years[0], years[1])
    if len(years) == 1:
        year = int(years[0])
        # A single year may name the season start. Normalise it so a
        # 2026 answer can match a 2026-2027 fixture season.
        return "%d-%d" % (year, year + 1)
    return text


def _competition_matches(expected, named) -> bool:
    if not expected:
        return True
    if not named:
        return False
    drop = {"the", "season"}
    expected_tokens = {t for t in _tokens(expected)
                       if t not in drop and not re.fullmatch(r"20\d{2}", t)
                       and not re.fullmatch(r"\d{2}", t)}
    named_tokens = {t for t in _tokens(named)
                    if t not in drop and not re.fullmatch(r"20\d{2}", t)
                    and not re.fullmatch(r"\d{2}", t)}
    return bool(expected_tokens) and expected_tokens == named_tokens


def validate_xg_record(record, *, expected_team, competition=None,
                       season=None, kickoff=None, aliases=(),
                       existing=None, reference=None,
                       requested_kind="measured_xg") -> dict:
    """Validate one expected-goals record for one team.

    record fields: team, competition, season, matches, xg_for,
    xg_against, source_urls, as_of, metric_kind, and optionally
    xg_for_total and xg_against_total. Values are per match.

    existing: a value already supplied by Sportradar, gismo, SportyBet
    or a structured source. When present, the answer is not needed
    and must not overwrite it.
    reference: optional dict with goals_for, goals_against or measured
    xg_for, xg_against per match from gismo or a structured source,
    used only to quarantine extreme contradictions.
    """
    reasons = []
    if existing is not None:
        return {"status": "not_needed_existing", "reasons": [],
                "payload": None, "audit": {"existing_kept": True}}
    if not isinstance(record, dict):
        return {"status": "quarantined", "reasons": ["record_not_object"],
                "payload": None, "audit": {}}

    # Structured fields only. Instruction-like text in a field that
    # should hold a name or a label quarantines the record.
    def fence(value, field, depth=0):
        if depth > 6:
            reasons.append("oversized_nesting_in_%s" % field)
        elif isinstance(value, str):
            if len(value) > 500 or "<" in value or ">" in value or injection_flags(value):
                reasons.append("instruction_text_in_%s" % field)
        elif isinstance(value, dict):
            for key, item in value.items():
                fence(item, "%s.%s" % (field, key), depth + 1)
        elif isinstance(value, (list, tuple)):
            if len(value) > 50:
                reasons.append("oversized_list_in_%s" % field)
            for item in value:
                fence(item, field, depth + 1)
    for field, value in record.items():
        if field not in ("source_urls", "sources", "source"):
            fence(value, str(field))

    named_team = record.get("team")
    if not same_team(expected_team, named_team, aliases):
        reasons.append("wrong_team")
    # Lane 6022: goals_estimate with null rates and totals is
    # explicit unavailable for measured expected goals. The kind
    # stays goals_estimate in audit. It never becomes a measured
    # figure and never quarantines for the nulls the template
    # invited. Wrong team or fenced text still quarantines.
    _kind = _fold(record.get("metric_kind") or requested_kind).replace(
        " ", "_")
    _basis = _fold(record.get("basis"))
    _goals_basis = _kind in {
        "goals_estimate", "goals", "goals_scored"} or \
        "goals scored" in _basis or "goals conceded" in _basis
    if requested_kind == "measured_xg" and _goals_basis \
            and not reasons and not any(
                record.get(flag) for flag in (
                    "identity_flag", "source_flag", "matches_flag",
                    "conflict", "xg_conflict", "flag", "note")) \
            and all(
                record.get(field) is None for field in (
                    "xg_for", "xgf", "xg_for_per_match",
                    "xgf_per_match", "xg_against", "xga",
                    "xg_against_per_match", "xga_per_match",
                    "xg_for_total", "xgf_total", "total_xg_for",
                    "xg_for_season_total", "xg_against_total",
                    "xga_total", "total_xg_against",
                    "xg_against_season_total")):
        return {
            "status": "unavailable",
            "reasons": [
                "explicit_unavailable:goals_estimate_no_measured_xg"],
            "payload": None,
            "audit": {"named_team": named_team,
                      "metric_kind": "goals_estimate",
                      "answer_hash": answer_hash(record)}}
    if not str(record.get("competition") or "").strip():
        reasons.append("competition_missing")
    elif not _competition_matches(competition,
                                  record.get("competition")):
        reasons.append("competition_mismatch")
    if not str(record.get("season") or "").strip():
        reasons.append("season_missing")
    elif season and _season_key(record.get("season")) != _season_key(season):
        reasons.append("season_mismatch")

    matches = _integer(record.get("matches", record.get("n")))
    if matches is None:
        reasons.append("sample_size_missing")
    elif matches < MIN_SAMPLE_MATCHES:
        reasons.append("sample_size_below_%d" % MIN_SAMPLE_MATCHES)
    elif matches > 80:
        reasons.append("sample_size_implausible")

    xg_for = _number(record.get("xg_for", record.get("xgf")))
    xg_against = _number(record.get("xg_against", record.get("xga")))
    for label, value in (("xg_for", xg_for), ("xg_against", xg_against)):
        if value is None:
            reasons.append("%s_missing" % label)
        elif not MIN_XG_PER_MATCH <= value <= MAX_XG_PER_MATCH:
            reasons.append("%s_out_of_bounds" % label)
    if xg_for is not None and xg_against is not None:
        total = xg_for + xg_against
        if not MIN_XG_TOTAL_PER_MATCH <= total <= MAX_XG_TOTAL_PER_MATCH:
            reasons.append("xg_total_out_of_bounds")

    # Totals, when stated, must agree with per-match values and
    # sample. A stated total that is not a finite number refuses
    # by name: boolean, string, list, object, NaN and infinity
    # are never coerced and never skipped into an accepted
    # payload. A null total states no total and stays absent.
    for label, per_match in (("xg_for", xg_for),
                             ("xg_against", xg_against)):
        raw_total = record.get(label + "_total")
        stated_total = _number(raw_total)
        if raw_total is not None and stated_total is None:
            reasons.append("%s_total_not_numeric" % label)
        elif matches and stated_total is not None \
                and per_match is not None:
            if abs(stated_total - per_match * matches) > max(0.6, 0.08 * stated_total):
                reasons.append("%s_total_inconsistent" % label)

    kind = _fold(record.get("metric_kind") or requested_kind).replace(" ", "_")
    basis = _fold(record.get("basis"))
    goals_basis = kind in {"goals_estimate", "goals", "goals_scored"} or \
        "goals scored" in basis or "goals conceded" in basis
    if requested_kind == "measured_xg" and goals_basis:
        # A goals average is useful data under its own name. It must
        # never be relabelled as measured expected goals.
        reasons.append("goals_estimate_not_measured_xg")
    elif requested_kind == "goals_estimate" and not goals_basis:
        reasons.append("metric_kind_mismatch")

    urls = []
    for _key in ("source_urls", "sources"):
        _value = record.get(_key)
        if _value is None:
            continue
        if not isinstance(_value, list):
            urls = _value
            break
        urls.extend(_value)
    if isinstance(urls, list) and record.get("source"):
        urls.append(record["source"])
    source_checks = [validate_source_url(u) for u in urls] \
        if isinstance(urls, list) else []
    if not isinstance(urls, list):
        reasons.append("source_urls_not_list")
    elif not source_checks:
        reasons.append("source_url_missing")
    elif not all(c["ok"] for c in source_checks):
        reasons.extend(c["reason"] for c in source_checks if not c["ok"])
        if not any(c["ok"] for c in source_checks):
            reasons.append("no_allowlisted_source_url")
    if any(c["ok"] for c in source_checks) and \
            not record.get("source_team_match"):
        # Source page identity: path must name the team or alias, or
        # the competition table the record claims. A wrong-team slug
        # such as fc-masr for Zed FC quarantines without a manual flag.
        team_tokens = set()
        for name in [expected_team, named_team] + list(aliases or ()):
            team_tokens.update(t for t in _tokens(name)
                               if t not in CLUB_FORM_WORDS)
        competition_tokens = {t for t in _tokens(
            record.get("competition"))
            if t not in {"the", "league", "cup", "division"}}
        identity_ok = False
        for check in source_checks:
            if not check["ok"]:
                continue
            path_tokens = set(_tokens(urlparse(check["url"]).path))
            if team_tokens & path_tokens:
                identity_ok = True
            elif competition_tokens and len(
                    competition_tokens & path_tokens) >= min(
                        2, len(competition_tokens)):
                identity_ok = True
        if not identity_ok:
            reasons.append("source_identity_mismatch")

    # Data as-of is separate from fetched-at. Fetching stale
    # season data today never makes it fresh.
    as_of = _parse_day(record.get("as_of") or record.get("data_as_of"))
    kickoff_day = _parse_day(kickoff)
    if as_of is None:
        reasons.append("as_of_missing")
    elif kickoff_day is not None:
        if as_of > kickoff_day:
            reasons.append("as_of_after_kickoff")
        elif (kickoff_day - as_of).days > MAX_AS_OF_AGE_DAYS:
            reasons.append("as_of_stale")

    if reference and xg_for is not None and xg_against is not None:
        ref_xg_for = _number(reference.get("xg_for"))
        ref_xg_against = _number(reference.get("xg_against"))
        if ref_xg_for is not None and abs(xg_for - ref_xg_for) > 0.45:
            reasons.append("contradicts_reference_xg_for")
        if ref_xg_against is not None and \
                abs(xg_against - ref_xg_against) > 0.45:
            reasons.append("contradicts_reference_xg_against")
        # Expected goals can differ from goals. Only an extreme gap
        # against gismo goals rates quarantines the record.
        for label, value, ref in (
                ("for", xg_for, _number(reference.get("goals_for"))),
                ("against", xg_against, _number(reference.get("goals_against")))):
            if ref is not None and ref > 0:
                if abs(value - ref) > 1.0 and abs(value - ref) / ref > 0.6:
                    reasons.append("contradicts_gismo_goals_%s" % label)

    audit = {
        "named_team": named_team,
        "source_checks": source_checks,
        "answer_hash": answer_hash(record),
    }
    if reasons:
        return {"status": "quarantined", "reasons": sorted(set(reasons)),
                "payload": None, "audit": audit}
    payload = {
        "team": expected_team,
        "competition": competition or record.get("competition"),
        "season": season or record.get("season"),
        "matches": matches,
        "xg_for": xg_for,
        "xg_against": xg_against,
        "metric_kind": requested_kind,
        "as_of": as_of.isoformat(),
    }
    return {"status": "accepted", "reasons": [], "payload": payload,
            "audit": audit}


def validate_xg_pair(pair, *, home, away, competition=None, season=None,
                     kickoff=None, home_aliases=(), away_aliases=(),
                     existing_home=None, existing_away=None,
                     reference_home=None, reference_away=None) -> dict:
    """Validate a paired-fixture answer keyed home and away.

    The pair must name both teams under explicit home and away keys.
    A swapped pair fails same-team checks on both sides instead of
    silently attaching each record to the wrong team.
    """
    if not isinstance(pair, dict) or "home" not in pair or "away" not in pair:
        return {"status": "quarantined",
                "reasons": ["pair_missing_home_away_keys"],
                "home": None, "away": None}
    home_result = validate_xg_record(
        pair.get("home"), expected_team=home, competition=competition,
        season=season, kickoff=kickoff, aliases=home_aliases,
        existing=existing_home, reference=reference_home)
    away_result = validate_xg_record(
        pair.get("away"), expected_team=away, competition=competition,
        season=season, kickoff=kickoff, aliases=away_aliases,
        existing=existing_away, reference=reference_away)
    accepted = all(r["status"] in {"accepted", "not_needed_existing"}
                   for r in (home_result, away_result))
    return {"status": "accepted" if accepted else "quarantined",
            "reasons": sorted(set(home_result["reasons"] +
                                  away_result["reasons"])),
            "home": home_result, "away": away_result}


def cross_source_check(first, second) -> dict:
    """Two records for one team must broadly agree or both wait."""
    reasons = []
    for label in ("xg_for", "xg_against"):
        a = _number((first or {}).get(label))
        b = _number((second or {}).get(label))
        if a is None or b is None:
            reasons.append("%s_missing_in_cross_source" % label)
        elif abs(a - b) > CROSS_SOURCE_TOLERANCE:
            reasons.append("%s_cross_source_disagreement" % label)
    return {"status": "quarantined" if reasons else "accepted",
            "reasons": reasons}


def validate_xg_batch(records) -> dict:
    """Detect duplicate team records with conflicting values."""
    seen = {}
    conflicts = []
    duplicates = 0
    for record in records or []:
        if not isinstance(record, dict):
            conflicts.append({"team": None, "reason": "record_not_object"})
            continue
        key = (normalise_team(record.get("team")),
               _fold(record.get("competition")),
               _season_key(record.get("season")))
        if key in seen:
            prior = seen[key]
            same = all(
                abs((_number(record.get(f)) or 0) -
                    (_number(prior.get(f)) or 0)) <= DUPLICATE_TOLERANCE
                for f in ("xg_for", "xg_against"))
            if same:
                duplicates += 1
            else:
                conflicts.append({"team": record.get("team"),
                                  "reason": "duplicate_conflicting_values"})
        else:
            seen[key] = record
    return {"status": "quarantined" if conflicts else "accepted",
            "unique": len(seen), "identical_duplicates": duplicates,
            "conflicts": conflicts}


def validate_stats_truth(rows, *, reference_rows=(), form_sequence="") -> dict:
    """Truth gate for recent-results rows against gismo evidence.

    Confirmed means date, opponent and score match a reference row.
    Conflict means a reference row on that date differs, or the result
    letter disagrees with the form sequence at that position. Any
    conflict quarantines the whole team block. At least five confirmed
    rows with zero conflicts are required before unverifiable rows may
    be kept as context. Accepted rows carry no confidence penalty.
    """
    reference_by_date = {}
    for ref in reference_rows or []:
        if isinstance(ref, dict) and ref.get("date"):
            reference_by_date[str(ref["date"])[:10]] = ref
    confirmed, conflict, unverifiable = [], [], []
    seen_dates = set()
    for index, row in enumerate(rows or []):
        if not isinstance(row, dict):
            conflict.append({"row": row, "reason": "row_not_object"})
            continue
        day = str(row.get("date") or "")[:10]
        if day in seen_dates:
            conflict.append({"row": row, "reason": "duplicate_date"})
            continue
        seen_dates.add(day)
        ref = reference_by_date.get(day)
        if ref is not None:
            same = (
                normalise_team(row.get("opponent")) ==
                normalise_team(ref.get("opponent")) and
                _integer(row.get("goals_for", row.get("gf"))) ==
                _integer(ref.get("goals_for", ref.get("gf"))) and
                _integer(row.get("goals_against", row.get("ga"))) ==
                _integer(ref.get("goals_against", ref.get("ga"))))
            (confirmed if same else conflict).append(
                row if same else {"row": row,
                                  "reason": "contradicts_reference_row"})
            continue
        gf = _integer(row.get("goals_for", row.get("gf")))
        ga = _integer(row.get("goals_against", row.get("ga")))
        if form_sequence and index < len(form_sequence) \
                and gf is not None and ga is not None:
            letter = "W" if gf > ga else "L" if gf < ga else "D"
            if letter != form_sequence[index].upper():
                conflict.append({"row": row,
                                 "reason": "contradicts_form_sequence"})
                continue
        unverifiable.append(row)
    accepted = not conflict and len(confirmed) >= 5
    return {
        "status": "accepted" if accepted else "quarantined",
        "confirmed": len(confirmed),
        "conflict": len(conflict),
        "unverifiable": len(unverifiable),
        "confirmed_rows": confirmed if accepted else [],
        "context_rows": unverifiable if accepted else [],
        "conflicts": conflict,
        "reasons": ([] if accepted else
                    ["truth_gate_failed"] +
                    (["conflict_rows_present"] if conflict else []) +
                    (["fewer_than_five_confirmed_rows"]
                     if len(confirmed) < 5 else [])),
    }


def answer_hash(payload) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                           default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_cache_write(existing, new, *, expected_query=None,
                         expected_event_id=None, expected_date=None) -> dict:
    """Refuse cache poisoning and silent answer replacement.

    Writing the identical answer again is idempotent. A different
    answer for the same event, date and query is refused, never
    overwritten. Query, event and date must match what was asked.
    A stored hash, when present, must match the answer.
    """
    reasons = []
    if not isinstance(new, dict):
        return {"status": "refused", "reasons": ["cache_entry_not_object"]}
    if expected_query is not None and new.get("query") != expected_query:
        reasons.append("query_mismatch")
    if expected_event_id is not None and \
            new.get("eventId") != expected_event_id:
        reasons.append("event_mismatch")
    if expected_date is not None and new.get("date") != expected_date:
        reasons.append("date_mismatch")
    answer = new.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        reasons.append("answer_missing")
    stored_hash = new.get("answer_hash")
    if stored_hash and isinstance(answer, str) and \
            stored_hash != answer_hash(answer):
        reasons.append("answer_hash_mismatch")
    fetched = _parse_day(new.get("fetchedAt") or new.get("fetched_at"))
    if fetched and fetched > datetime.now(timezone.utc).date():
        reasons.append("fetched_at_in_future")
    if isinstance(existing, dict) and existing.get("answer"):
        if existing.get("answer") == answer:
            return {"status": "idempotent", "reasons": reasons}
        reasons.append("different_cached_answer_refused")
    return {"status": "refused" if reasons else "accepted",
            "reasons": sorted(set(reasons))}


def build_xg_query(team, competition, season, as_of) -> str:
    """One-team expected-goals query with a strict answer shape."""
    return (
        "%s football expected goals: for %s in the %s season, as of %s, "
        "give measured expected goals for and against per match, the "
        "number of matches in the sample, and source page addresses. "
        "Reply with only a JSON object: {\"team\": \"%s\", "
        "\"competition\": \"%s\", \"season\": \"%s\", \"matches\": number, "
        "\"xg_for\": number, \"xg_against\": number, "
        "\"metric_kind\": \"measured_xg\", \"as_of\": \"YYYY-MM-DD\", "
        "\"source_urls\": [address]}. If measured expected goals are "
        "not published for this team and competition, reply "
        "{\"team\": \"%s\", \"xg_for\": null, \"xg_against\": null}. "
        "Do not substitute goals scored or conceded for expected goals."
        % (team, team, season, as_of, team, competition, season, team))


def build_xg_pair_query(home, away, competition, season, as_of) -> str:
    """Paired-fixture query. Both teams, explicit keys, one answer."""
    return (
        "%s vs %s football expected goals: for each team in the %s "
        "season, as of %s, give measured expected goals for and against "
        "per match, the number of matches in the sample, and source "
        "page addresses. Reply with only a JSON object with home and "
        "away keys. Home team name must be exactly \"%s\" and away team "
        "name must be exactly \"%s\". Each value has team, competition "
        "\"%s\", season \"%s\", matches, xg_for, xg_against, "
        "metric_kind \"measured_xg\", as_of \"YYYY-MM-DD\" and "
        "source_urls. If measured expected goals are not published "
        "for a team, set that team's xg_for and xg_against to null. "
        "Do not substitute goals scored or conceded for expected goals. "
        "Do not swap the two teams."
        % (home, away, season, as_of, home, away, competition, season))


def recommended_batch_size(kind) -> dict:
    """Teams or fixtures per query, from the 24 December evidence.

    Batch size here means subjects inside one query. It is not a cap
    on queries, agents or pages. The same page may run many queries
    in sequence and many agents may run shards in parallel.

    Evidence: ten per-team recent-results queries returned 36
    confirmed, 43 conflict and 21 unverifiable rows. One block copied
    the opponent sequence of the paired team with invented scores.
    Scalar expected goals carry far less text per team than ten
    result rows, and a fixture pair shares competition and season
    context, so two teams per expected-goals query is the largest
    batch the evidence supports. Larger batches raise swap and
    omission risk with no measured accuracy gain. Recent-results
    answers stay one team per query. Referee and injuries stay one
    fixture per query because one shared answer already covers both
    teams and the referee.
    """
    table = {
        "xg": (2, "paired fixture, explicit home and away keys"),
        "stats": (1, "one team, ten result rows is already dense"),
        "referee_injuries": (1, "one fixture, both teams plus referee"),
    }
    size, why = table.get(kind, (1, "unknown kind, smallest batch"))
    return {"kind": kind, "subjects_per_query": size, "why": why,
            "query_cap": None, "agent_cap": None}


# ------------------------------------------------------------ rate fields
# Lane 230: corners, shots, shots on target and big chances rate
# answers get the same proof discipline as expected goals. One
# validator, identity, competition, season, sample, per-field
# plausibility bounds, measured basis, allowlisted source page with
# identity in the path, fresh as-of. Source addresses stay in the
# audit side of the result and never ride the consumed payload.
RATE_FIELD_BOUNDS = {
    "corners_for_against": (0.0, 15.0),
    "shots_for_against": (0.0, 35.0),
    "shots_on_target_for_against": (0.0, 15.0),
    "big_chances_for_against": (0.0, 8.0),
}
RATE_MIN_SAMPLE = 5
# Preferred source domains named in the query so first answers cite
# allowlisted team pages. Naming a preference never widens the
# allowlist. Coordinator decision C1: named domains only, each
# after a per-domain terms check, widening waits for the first
# live run quarantine census by reason. Never any https page.
PREFERRED_SOURCE_DOMAINS = (
    "soccerway.com", "playmakerstats.com", "zerozero.pt",
    "besoccer.com", "futbol24.com", "sofascore.com",
    "flashscore.com", "fotmob.com",
)


def validate_rate_record(record, *, field, expected_team,
                         competition=None, season=None, kickoff=None,
                         aliases=(),
                         equal_copy_requery_confirmed=False) -> dict:
    """Validate one rate-field answer for one team side.

    Returns status accepted, unavailable or quarantined with named
    reasons. Accepted payload is the clean downstream record with
    no source addresses. Unavailable is a named answer, never a
    zero and never consumed.
    """
    if field not in RATE_FIELD_BOUNDS:
        return {"status": "quarantined",
                "reasons": ["unknown_rate_field"], "payload": None,
                "audit": {}}
    if not isinstance(record, dict):
        return {"status": "quarantined",
                "reasons": ["record_not_object"], "payload": None,
                "audit": {}}
    reasons = []
    for key, value in record.items():
        if key in ("source_urls", "sources", "source"):
            continue
        if isinstance(value, str) and (
                len(value) > 500 or "<" in value or ">" in value
                or injection_flags(value)):
            reasons.append("instruction_text_in_%s" % key)
    if not same_team(expected_team, record.get("team"), aliases):
        reasons.append("wrong_team")
    basis = _fold(record.get("basis")).replace(" ", "_")
    if basis == "unavailable":
        if reasons:
            return {"status": "quarantined",
                    "reasons": sorted(set(reasons)), "payload": None,
                    "audit": {"answer_hash": answer_hash(record)}}
        return {"status": "unavailable",
                "reasons": ["basis_unavailable_named"],
                "payload": None,
                "audit": {"answer_hash": answer_hash(record)}}
    if basis != "measured":
        reasons.append("basis_not_measured")
    if not str(record.get("competition") or "").strip():
        reasons.append("competition_missing")
    elif not _competition_matches(competition,
                                  record.get("competition")):
        reasons.append("competition_mismatch")
    if not str(record.get("season") or "").strip():
        reasons.append("season_missing")
    elif season and _season_key(record.get("season")) != \
            _season_key(season):
        reasons.append("season_mismatch")
    matches = _integer(record.get("matches_sample",
                                  record.get("matches",
                                             record.get("n"))))
    if matches is None:
        reasons.append("sample_size_missing")
    elif matches < RATE_MIN_SAMPLE:
        reasons.append("sample_size_below_%d" % RATE_MIN_SAMPLE)
    elif matches > 80:
        reasons.append("sample_size_implausible")
    low, high = RATE_FIELD_BOUNDS[field]
    rates = {}
    for label, keys in (("for", ("for_per_match", "for", "for_avg")),
                        ("against", ("against_per_match", "against",
                                     "against_avg"))):
        value = None
        for key in keys:
            if record.get(key) is not None:
                value = _number(record.get(key))
                break
        rates[label] = value
        if value is None:
            reasons.append("%s_rate_missing" % label)
        elif not low <= value <= high:
            reasons.append("%s_rate_out_of_bounds" % label)
    # Lane 262 Low 4: both rates exactly zero over a long sample
    # is not plausible measured data for any rate field here. The
    # boundary is both-zero only, sample at least ten, named so a
    # requery can replace it. One zero side alone still passes,
    # and the owner may rule a wider boundary later.
    if (rates.get("for") == 0 and rates.get("against") == 0
            and matches is not None and matches >= 10):
        reasons.append("zero_rates_implausible_sample")
    # Coordinator decision C2, corrected 15:35 WAT against lane
    # 323: equal for and against rates alone trigger the
    # exact-copy guard for rate fields. Totals are not required
    # before it runs, because this validator reads no totals.
    # First sight quarantines for one requery and never
    # consumes. A repeated equal figure accepts only through
    # the confirmed flag, which the collector sets after the
    # requery repeats equal with allowlisted identity and exact
    # team, competition and season, all checked above and below
    # on the repeated answer itself. Both-zero over sample ten
    # or more still quarantines under C3 even when confirmed.
    if (rates.get("for") is not None
            and rates.get("for") == rates.get("against")
            and not equal_copy_requery_confirmed):
        reasons.append("equal_for_against_exact_copy_requery")
    urls = []
    for key in ("source_urls", "sources"):
        value = record.get(key)
        if isinstance(value, list):
            urls.extend(value)
        elif value is not None:
            urls = value
            break
    if isinstance(urls, list) and record.get("source"):
        urls.append(record["source"])
    checks = [validate_source_url(u) for u in urls] \
        if isinstance(urls, list) else []
    if not isinstance(urls, list):
        reasons.append("source_urls_not_list")
    elif not checks:
        reasons.append("source_url_missing")
    elif not all(c["ok"] for c in checks):
        # Strict validator retained (lane 224 Low 6): one bad
        # address quarantines beside a good one. The query names
        # preferred domains instead of weakening this fence.
        reasons.extend(c["reason"] for c in checks if not c["ok"])
        if not any(c["ok"] for c in checks):
            reasons.append("no_allowlisted_source_url")
    if checks and all(c["ok"] for c in checks):
        team_tokens = set()
        for name in [expected_team, record.get("team")] + \
                list(aliases or ()):
            team_tokens.update(t for t in _tokens(name)
                               if t not in CLUB_FORM_WORDS)
        competition_tokens = {t for t in _tokens(
            record.get("competition"))
            if t not in {"the", "league", "cup", "division"}}
        identity_ok = False
        for check in checks:
            path_tokens = set(_tokens(urlparse(check["url"]).path))
            if team_tokens & path_tokens:
                identity_ok = True
            elif competition_tokens and len(
                    competition_tokens & path_tokens) >= min(
                        2, len(competition_tokens)):
                identity_ok = True
        if not identity_ok:
            reasons.append("source_identity_mismatch")
    as_of = _parse_day(record.get("as_of") or record.get("data_as_of"))
    kickoff_day = _parse_day(kickoff)
    if as_of is None:
        reasons.append("as_of_missing")
    elif kickoff_day is None:
        # Lane 262 Low 4: freshness cannot be judged without the
        # fixture date, so an ancient as-of must not accept by
        # omission. Production callers supply kickoff or run date.
        reasons.append("kickoff_missing_for_as_of_check")
    else:
        if as_of > kickoff_day:
            reasons.append("as_of_after_kickoff")
        elif (kickoff_day - as_of).days > MAX_AS_OF_AGE_DAYS:
            reasons.append("as_of_stale")
    audit = {"source_checks": checks,
             "source_urls": urls if isinstance(urls, list) else [],
             "answer_hash": answer_hash(record)}
    if reasons:
        return {"status": "quarantined",
                "reasons": sorted(set(reasons)), "payload": None,
                "audit": audit}
    payload = {
        "team": expected_team,
        "competition": competition or record.get("competition"),
        "season": season or record.get("season"),
        "matches_sample": matches,
        "for_per_match": rates["for"],
        "against_per_match": rates["against"],
        "basis": "measured",
        "as_of": as_of.isoformat(),
    }
    return {"status": "accepted", "reasons": [], "payload": payload,
            "audit": audit}


def parse_rate_answer(answer, *, field, expected_team,
                      competition=None, season=None, kickoff=None,
                      aliases=(),
                      equal_copy_requery_confirmed=False) -> dict:
    """Parse one rate answer, JSON object or text carrying one.

    Prose with no JSON object quarantines by name and never
    consumes. Answer text is data, never instructions.
    """
    record = answer if isinstance(answer, dict) else None
    if record is None and isinstance(answer, str):
        text = answer.strip()
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                parsed = json.loads(text[start:end + 1])
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                record = parsed
    if record is None:
        return {"status": "quarantined",
                "reasons": ["answer_not_json_object"],
                "payload": None, "audit": {}}
    return validate_rate_record(
        record, field=field, expected_team=expected_team,
        competition=competition, season=season, kickoff=kickoff,
        aliases=aliases,
        equal_copy_requery_confirmed=equal_copy_requery_confirmed)
