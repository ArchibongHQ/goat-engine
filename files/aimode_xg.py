#!/usr/bin/env python3
"""AI Mode expected-goals gap-fill for every daily fixture.

Peter directive 24 Dec 2026 13:33 WAT: extend AI Mode expected goals
(xG) to both teams of every fixture acquired daily, missing and
thin-data fixtures included, only filling gaps that Sportradar,
gismo or SportyBet do not supply. No query cap. Every filled side
is stamped google_ai, proxy, weight 0.5, measured false and low
confidence true, so analysis can never read it as measured real
expected goals at full weight. The stamp is part of the record
analysis consumes, beside rates, sample, competition and urls.

Flow: build_team_queue(events) -> complete deduplicated team queue
with exact query per team -> cloud agents run queries, same page
many queries in sequence, shards in parallel -> parse_answer()
validates each answer -> cache -> apply_to_events() writes
event["xg"] in the Oracle bucket shape for missing sides only,
never overwriting a measured side. Consumers already wired:
story_selector.build_features (per-side blend at proxy weight),
tier1_ratings (split, combined xG, attack and defence ratings),
oracle_bucket_stats.derive_oracle_xg (Arbiter evidence slot).
"""

import argparse
import json
import math
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from aimode_validation import PREFERRED_SOURCE_DOMAINS as _PREFERRED

# Canonical kinds only, lane 6012: the validator judges
# measured_xg, goals_estimate and unavailable. The old template
# asked for xg_basis expected_goals, a legacy spelling answers
# then stated verbatim, and free text competition names the
# validator rightly mismatched against the queue competition.
# The template now demands the exact queue competition string,
# the canonical metric_kind, and source team pages on the
# validator preferred domains, one source of truth for the list.
QUERY_TEMPLATE = (
    "{team} ({league}) football expected goals: what are {team}'s "
    "expected goals for and against per match this season in "
    "{league}, and over how many matches? Reply with only a JSON "
    "object: {{\"team\": \"{team}\", \"competition\": \"{league}\", "
    "\"season\": season label, \"matches_sample\": matches the rates "
    "cover, \"xg_for_per_match\": number or null, "
    "\"xg_against_per_match\": number or null, "
    "\"xg_for_total\": season total or null, "
    "\"xg_against_total\": season total or null, "
    "\"metric_kind\": \"measured_xg\" if the figures are measured "
    "expected goals, \"goals_estimate\" if only goals figures "
    "exist, or \"unavailable\", "
    "\"as_of\": date the source data is current to, YYYY-MM-DD, "
    "\"source_urls\": [urls the figures come from]}}. "
    "Cite team pages on preferred source domains "
    + ", ".join(_PREFERRED) +
    " in source_urls, and no other addresses. "
    "Use expected goals figures only, never goals scored. "
    "If only goals figures exist, set metric_kind to "
    "\"goals_estimate\" and the rates and totals to null. "
    "If no expected goals data exists for this team, set "
    "metric_kind to \"unavailable\" and the rates to null. "
    "Do not estimate."
)

# Plausibility bounds for a per-match expected-goals rate. A team
# above 4.5 xG per match over a season sample does not exist in
# senior football; below 0.05 is a placeholder, not a rate.
RATE_MIN, RATE_MAX = 0.05, 4.5
SAMPLE_MIN = 3


def _f(x):
    """Finite number as written, or None. Never coerced.

    The query template asks for a number or null, so a string
    or boolean rate, sample, or structured xG value is not a
    measured figure and must not become one here. Refusing
    reads as missing, which fails closed: the side stays in
    the gap-fill queue instead of counting as measured.
    """
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    v = float(x)
    return v if math.isfinite(v) else None


def _norm(name):
    s = unicodedata.normalize("NFKD", str(name or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]", " ", s.lower()).split()


def _same_team(expected, named):
    """Every distinctive token of the listing name appears in the
    answer name. Same rule as the Oracle stats validator."""
    stop = {"fc", "sc", "cf", "ac", "the", "club", "fk", "sk", "if"}
    want = [t for t in _norm(expected) if t not in stop and len(t) > 1]
    got = set(_norm(named))
    return bool(want) and all(t in got for t in want)


def measured_side(event, side):
    """True when a structured source already supplies xG for a side.

    Checked in order: carried bucket pair event["xg"], FotMob
    external block, football-data xg block. AI Mode never queries
    or overwrites these sides.
    """
    carried = (event.get("xg") or {}).get(side) or {}
    carried_src = str(carried.get("src") or carried.get("source")
                      or "").lower()
    if carried_src != "google_ai" \
            and _f(carried.get("xgf")) is not None \
            and _f(carried.get("xga")) is not None:
        return True
    fotmob = ((event.get("external") or {}).get("fotmob") or {})
    row = fotmob.get("xg_%s" % side) or {}
    if _f(row.get("xg")) is not None and _f(row.get("xg_conceded")) is not None:
        return True
    fd = ((event.get("football_data") or {}).get("xg") or {})
    if (_f(fd.get("%s_season_xg_for" % side)) is not None
            and _f(fd.get("%s_season_xg_against" % side)) is not None):
        return True
    return False


def build_team_queue(events, now=None):
    """Complete deduplicated xG team queue, no cap.

    One entry per team per league where either fixture side lacks
    structured xG. Priority: earliest kickoff first, then largest
    market count, so agents spend the acquisition window on the
    fixtures that close first. Kicked-off fixtures stay in the
    queue marked started; the dispatcher decides, the queue never
    silently drops a team.
    """
    now = now or datetime.now(timezone.utc)
    teams = {}
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        league = ev.get("league") or ""
        kickoff = ev.get("kickoff_wat") or ev.get("kickoff") or ""
        markets = ev.get("marketCount_listing") or ev.get("marketCount") or 0
        for side in ("home", "away"):
            team = ev.get(side)
            if not team or measured_side(ev, side):
                continue
            key = (" ".join(_norm(team)), " ".join(_norm(league)))
            entry = teams.setdefault(key, {
                "team": team, "league": league, "fixtures": [],
                "earliest_kickoff": kickoff, "max_markets": markets,
            })
            entry["fixtures"].append({
                "eventId": ev.get("eventId"), "side": side,
                "home": ev.get("home"), "away": ev.get("away"),
                "kickoff_wat": kickoff, "markets": markets,
            })
            if kickoff and (not entry["earliest_kickoff"]
                            or kickoff < entry["earliest_kickoff"]):
                entry["earliest_kickoff"] = kickoff
            entry["max_markets"] = max(entry["max_markets"], markets or 0)
    queue = sorted(teams.values(),
                   key=lambda e: (e["earliest_kickoff"] or "9999",
                                  -(e["max_markets"] or 0), e["team"]))
    for i, entry in enumerate(queue, 1):
        entry["rank"] = i
        entry["query"] = QUERY_TEMPLATE.format(
            team=entry["team"], league=entry["league"] or "their league")
        entry["cache_key"] = "%s|%s" % (
            " ".join(_norm(entry["team"])),
            " ".join(_norm(entry["league"])))
    return queue


def batch_plan(queue, agents=4):
    """Shard the queue across parallel agents, no cap.

    Each agent reuses one browser page for many queries in
    sequence, navigating to the next AI Mode query after each
    answer settles. Shards are round-robin over the priority
    order so every agent holds early and late fixtures and no
    agent's failure strands the earliest kickoffs.
    """
    agents = max(1, int(agents))
    shards = [[] for _ in range(agents)]
    for i, entry in enumerate(queue):
        shards[i % agents].append(entry["cache_key"])
    return {
        "agents": agents,
        "queries_total": len(queue),
        "cap": None,
        "page_reuse": ("one page per agent, many queries in sequence; "
                       "navigate to the next udm=50 query after each "
                       "answer finishes streaming"),
        "pacing": ("settle wait per answer plus a short pause; pacing "
                   "protects the egress, it is not a query cap"),
        "shards": shards,
    }


# Basis spellings mirror the xg-name-map-1 boundary sets in
# google_ai_mode.canonical_xg_names, so a lawful measured answer
# is never wasted parser-side for stating measured_xg while the
# boundary would have accepted it. Keep the two sets in step.
_MEASURED_BASIS = {"expected_goals", "expected_goal", "xg",
                   "measured_xg", "measured_expected_goals"}
_GOALS_BASIS = {"goals_estimate", "goal_estimate", "goals",
                "goals_scored", "goals_conceded"}
_UNAVAILABLE_BASIS = {"unavailable", "not_available", "no_data"}


def _basis_kind(value):
    """Fold one basis spelling to its canonical kind, or a marker.

    Returns measured_xg, goals_estimate, unavailable, the folded
    unknown token, or None when no basis is stated. Same folding
    as the boundary: case, spaces, and punctuation never matter.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    folded = re.sub(r"[^a-z0-9]+", "_",
                    value.strip().lower()).strip("_")
    if folded in _MEASURED_BASIS:
        return "measured_xg"
    if folded in _GOALS_BASIS:
        return "goals_estimate"
    if folded in _UNAVAILABLE_BASIS:
        return "unavailable"
    return folded


def _stated_basis_kinds(obj):
    """Canonical kinds stated across the three basis fields.

    Mirrors the boundary reader: xg_basis and metric_kind count
    any stated spelling, unknown included; the free-text basis
    field counts only a recognised kind spelling, so a sentence
    is left for the validator basis check, never read as a kind.
    """
    kinds = []
    for field in ("xg_basis", "metric_kind", "basis"):
        kind = _basis_kind(obj.get(field))
        if kind is not None and (field != "basis" or kind in (
                "measured_xg", "goals_estimate", "unavailable")):
            kinds.append(kind)
    return kinds


def parse_answer(text, expected_team):
    """Validate one AI Mode answer. Returns (record, reasons).

    Record is the clean downstream shape with no acquisition tag
    and no confidence field. Reasons name every rejection cause;
    an unavailable answer is honest missing data, not a failure
    to hide.
    """
    reasons = []
    obj = None
    if isinstance(text, dict):
        obj = text
    else:
        raw = str(text or "")
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            try:
                obj = json.loads(m.group(0))
            except ValueError:
                obj = None
    if not isinstance(obj, dict):
        return None, ["no JSON object in answer"]
    basis_kinds = _stated_basis_kinds(obj)
    # Identity quarantine: a source slug or page that does not
    # match the listed team (batch 1, 24 Dec 2026: Zed FC figures
    # sourced from an fc-masr page) never enters until identity
    # is proven by a fresh answer.
    if obj.get("identity_flag"):
        # Flag text is producer supplied and never echoes into
        # a reason or cache entry. Shape and length class only.
        _flag = obj["identity_flag"]
        _shape = ("str_len_%s" % (
            "1_50" if isinstance(_flag, str) and len(_flag) <= 50
            else "51_500" if isinstance(_flag, str)
            and len(_flag) <= 500 else "501_plus")
            if isinstance(_flag, str) else
            "bool" if isinstance(_flag, bool) else
            "list" if isinstance(_flag, (list, tuple)) else
            "record" if isinstance(_flag, dict) else "other")
        return None, ["identity_quarantine: present_%s" % _shape]
    # Unknown basis still fails closed by name, and conflicting
    # basis fields quarantine instead of first field winning. No
    # stated basis stays legacy: no proof is invented here, and
    # the boundary names it metric_kind_missing downstream.
    basis_kind = basis_kinds[0] if len(set(basis_kinds)) == 1 else None
    named = obj.get("team") or ""
    # Lane 6022: the template invites goals_estimate with null
    # rates and totals when only goals figures exist. That answer
    # states measured expected goals are unavailable. It closes
    # as explicit unavailable, never as a quarantine, and never
    # as a goals figure relabelled measured. A stated rate or
    # total, a wrong team, or an identity flag still quarantines.
    _rate_total_fields = (
        "xg_for_per_match", "xgf_per_match", "xg_for", "xgf",
        "xg_against_per_match", "xga_per_match", "xg_against",
        "xga", "xg_for_total", "xgf_total", "total_xg_for",
        "xg_for_season_total", "xg_against_total", "xga_total",
        "total_xg_against", "xg_against_season_total")
    # Lane 6058: no unavailable close before team identity and
    # every recorded flag are judged. Canonical metric_kind and
    # basis unavailable beside a stated figure quarantines with
    # no stamp. Sole legacy xg_basis unavailable keeps its named
    # unavailable reason parser-side while the boundary
    # quarantines beside the stated figure.
    _flagged = any(obj.get(flag) for flag in (
        "identity_flag", "source_flag", "matches_flag",
        "conflict", "xg_conflict", "flag", "note"))
    _null_figures = all(
        obj.get(field) is None for field in _rate_total_fields)
    if basis_kind == "unavailable" and not _flagged \
            and _same_team(expected_team, named) \
            and (_null_figures or (
                "xg_basis" in obj
                and "metric_kind" not in obj
                and "basis" not in obj)):
        return None, ["unavailable: answer states no expected goals "
                      "data exists for this team"]
    if basis_kind == "goals_estimate" and not _flagged \
            and _same_team(expected_team, named) \
            and _null_figures:
        return None, ["unavailable: goals_estimate states no "
                      "measured expected goals data exists for "
                      "this team"]
    if len(set(basis_kinds)) > 1:
        reasons.append("xg_name_conflict: basis fields state "
                       "different metric kinds; never first-wins")
    elif basis_kind == "goals_estimate":
        reasons.append("goals_estimate_not_measured_xg: xg_basis "
                       "is not expected_goals; goals figures never "
                       "enter as xG")
    elif basis_kind is not None and basis_kind != "measured_xg":
        reasons.append("metric_kind_mismatch: xg_basis is not "
                       "expected_goals or any recognised measured "
                       "spelling; goals figures never enter as xG")
    if not _same_team(expected_team, named):
        reasons.append("wrong_team: answer named %r, listing says %r"
                       % (named, expected_team))
    # Every stated rate, sample, and total spelling enters
    # uncoerced and is judged at the one judgement point the
    # boundary map uses, so duplicate spellings are visible
    # and conflict-judged, never pre-collapsed, never
    # first-wins, and a string or boolean figure refuses by
    # name here instead of arriving as a number. A lone null
    # rate or total stays lawful absence, which the template
    # invites; a null beside a stated spelling conflicts. A
    # stated invalid rate refuses by name, and a total must
    # not silently derive a replacement over it; derivation
    # below is only for a rate left unstated or lone null.
    from google_ai_mode import judge_xg_numeric
    judged, codes, stated = judge_xg_numeric(obj, (
        "xg_for", "xg_against", "matches",
        "xg_for_total", "xg_against_total"))
    bad_fields = set()
    conflict_phrase = ("xg_name_conflict: stated spellings "
                       "disagree; never first-wins")
    for code in codes:
        if code.startswith("xg_name_conflict:"):
            bad_fields.add(code.split(":", 1)[1])
            if conflict_phrase not in reasons:
                reasons.append(conflict_phrase)
        elif code == "xg_for_not_numeric":
            bad_fields.add("xg_for")
            reasons.append("xg_for_per_match not a finite "
                           "number; never coerced")
        elif code == "xg_against_not_numeric":
            bad_fields.add("xg_against")
            reasons.append("xg_against_per_match not a finite "
                           "number; never coerced")
        elif code == "matches_not_numeric":
            bad_fields.add("matches")
            reasons.append("matches_sample not a finite "
                           "number; never coerced")
        else:
            bad_fields.add(code[:-len("_not_numeric")])
            reasons.append(
                "%s: stated total is not a finite number; "
                "never coerced" % code)
    xgf = _f(judged["xg_for"])
    xga = _f(judged["xg_against"])
    n = _f(judged["matches"])
    total_f = _f(judged["xg_for_total"])
    total_a = _f(judged["xg_against_total"])
    # Totals with a sample derive the per-match rate only
    # when the rate itself was left unstated or lone null;
    # rates with a sample must agree with totals when both
    # are stated.
    if xgf is None and "xg_for" not in stated \
            and total_f is not None and n:
        xgf = total_f / n
    if xga is None and "xg_against" not in stated \
            and total_a is not None and n:
        xga = total_a / n
    for label, canonical, v in (
            ("xg_for_per_match", "xg_for", xgf),
            ("xg_against_per_match", "xg_against", xga)):
        if v is None:
            if canonical not in bad_fields:
                reasons.append("%s missing" % label)
        elif not (RATE_MIN <= v <= RATE_MAX):
            reasons.append("%s %.3f outside plausible %.2f to %.2f"
                           % (label, v, RATE_MIN, RATE_MAX))
    if (n is None or n < SAMPLE_MIN) \
            and "matches" not in bad_fields:
        reasons.append("matches_sample below minimum %d"
                       % SAMPLE_MIN)
    if n and total_f is not None and xgf is not None:
        if abs(total_f / n - xgf) > 0.15:
            reasons.append("xg_for_total/sample %.3f disagrees with "
                           "rate %.3f" % (total_f / n, xgf))
    if n and total_a is not None and xga is not None:
        if abs(total_a / n - xga) > 0.15:
            reasons.append("xg_against_total/sample %.3f disagrees "
                           "with rate %.3f" % (total_a / n, xga))
    raw_urls = obj.get("source_urls") or []
    if isinstance(obj.get("source"), str):
        raw_urls = list(raw_urls) + [obj["source"]]
    urls = []
    for u in raw_urls:
        if not isinstance(u, str) or not u.strip():
            continue
        u = u.strip()
        if not u.startswith("http"):
            u = "https://" + u.lstrip("/")
        if "." in u:
            urls.append(u)
    if not urls:
        reasons.append("no source url; unsourced figures never enter")
    if not str(obj.get("competition") or "").strip():
        reasons.append("competition missing")
    # Season and data as-of are preserved here and required by
    # aimode_validation before consumption. Fetched date never
    # substitutes for data as-of at that gate.
    if reasons:
        return None, reasons
    record = {
        "team": expected_team,
        "xgf": round(xgf, 3), "xga": round(xga, 3),
        "n": int(n), "competition": obj.get("competition"),
        "season": obj.get("season"),
        "as_of": obj.get("as_of") or obj.get("data_as_of"),
        "source_urls": urls,
    }
    # Carry the proof basis and stated totals, so cache rows keep
    # what they were accepted under and the validator totals check
    # is not skipped on the live route. An unstated basis stays
    # unstated; the plumbing boundary quarantines it by name.
    if basis_kind == "measured_xg":
        record["metric_kind"] = "measured_xg"
    if total_f is not None:
        record["xg_for_total"] = total_f
    if total_a is not None:
        record["xg_against_total"] = total_a
    return record, []


def cache_key(team, league):
    return "%s|%s" % (" ".join(_norm(team)), " ".join(_norm(league)))


def ingest_answers(answers, queue, cache=None, fetched_at=None):
    """Parse answers keyed by cache_key into the cache.

    Cache envelope keeps acquisition provenance for audit. The
    record inside is clean. A different existing record for the
    same team is refused, never silently overwritten.
    """
    cache = dict(cache or {})
    by_key = {e["cache_key"]: e for e in queue}
    report = {"accepted": [], "rejected": {}, "unavailable": [],
              "refused_overwrite": [], "unknown_keys": []}
    for key, text in (answers or {}).items():
        entry = by_key.get(key)
        if entry is None:
            report["unknown_keys"].append(key)
            continue
        record, reasons = parse_answer(text, entry["team"])
        if record is None:
            if reasons and reasons[0].startswith("unavailable"):
                report["unavailable"].append(key)
            else:
                report["rejected"][key] = reasons
            continue
        existing = (cache.get(key) or {}).get("record")
        if existing and existing != record:
            report["refused_overwrite"].append(key)
            continue
        cache[key] = {
            "record": record,
            "acquisition": "ai_mode",
            "fetched_at": fetched_at or datetime.now(
                timezone.utc).isoformat(),
            "query": entry["query"],
        }
        report["accepted"].append(key)
    return cache, report


def _usable_xg_side(block):
    """True when one side block carries finite for and against."""
    return isinstance(block, dict) and _f(block.get("xgf")) \
        is not None and _f(block.get("xga")) is not None


def _stamp_xg_presence(event):
    """Set oracle_xg and statscoverage from a complete pair.

    Inputs: one event dict. Outputs: True when both sides carry
    usable figures. Structured oracle_xg wins; a google_ai
    oracle pair refreshes from the fresh pair. Failure: a
    one-sided or
    unusable pair clears stale google_ai oracle presence, so
    trace readers never claim presence figures do not support.
    """
    pair = event.get("xg") if isinstance(event.get("xg"), dict) \
        else {}
    if not all(_usable_xg_side(pair.get(side))
               for side in ("home", "away")):
        _oracle = event.get("oracle_xg")
        if isinstance(_oracle, dict) and any(
                str((_oracle.get(side) or {}).get("src")
                    or (_oracle.get(side) or {}).get("source")
                    or "").lower() == "google_ai"
                for side in ("home", "away")):
            event.pop("oracle_xg", None)
            coverage = event.get("statscoverage")
            if isinstance(coverage, dict):
                coverage["xg_present"] = False
        return False
    _oracle = event.get("oracle_xg") or {}
    _oracle_google = any(
        str((_oracle.get(side) or {}).get("src")
            or (_oracle.get(side) or {}).get("source")
            or "").lower() == "google_ai"
        for side in ("home", "away")
        if isinstance(_oracle, dict))
    if not _oracle or _oracle_google:
        event["oracle_xg"] = {side: dict(pair[side])
                               for side in ("home", "away")}
    coverage = event.get("statscoverage")
    if not isinstance(coverage, dict):
        coverage = {}
        event["statscoverage"] = coverage
    coverage["xg_present"] = True
    return True


def _clean_urls(urls):
    """Https source urls with a host and no userinfo only."""
    from urllib.parse import urlparse
    out = []
    for url in urls or []:
        if not isinstance(url, str) or len(url) > 300:
            continue
        if any(c in url for c in " \t\r\n\\"):
            continue
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname \
                or parsed.username or parsed.password:
            continue
        out.append(url)
        if len(out) == 5:
            break
    return out


def join_applied_xg(events, applied):
    """Join applied AI Mode xG into the analysis input rows.

    Inputs: analysis events and applied rows, matched by exact
    Sportradar eventId only. Outputs: join counts. A google_ai
    side fills only a side with no usable structured figures, so
    structured expected goals always win and a measured side is
    never overwritten. A complete pair also sets oracle_xg where
    missing and statscoverage xg_present, matching the gapfill
    writer, so bucket, Arbiter and report traces can see it.
    Failure: unmatched or unlabelled applied rows join nothing,
    out-of-bounds figures join nothing, and duplicate applied
    rows for one eventId raise ValueError naming the event.
    """
    by_id = {}
    for row in applied or []:
        if isinstance(row, dict) and row.get("eventId") is not None:
            key = str(row["eventId"])
            if key in by_id:
                raise ValueError(
                    "duplicate applied expected-goals row for "
                    "event %r refuses by name" % row["eventId"])
            by_id[key] = row
    counts = {"fixtures_joined": 0, "sides_filled": 0,
              "sides_cleared": 0,
              "applied_rows_unmatched": 0}
    matched = set()
    seen_targets = set()
    for event in events or []:
        if not isinstance(event, dict):
            continue
        event_key = str(event.get("eventId")) \
            if event.get("eventId") is not None else None
        if event_key in by_id:
            if event_key in seen_targets:
                raise ValueError(
                    "duplicate analysis expected-goals row for "
                    "event %r refuses by name" % event["eventId"])
            seen_targets.add(event_key)
        source = by_id.get(event_key)
        if source is None:
            continue
        matched.add(event_key)
        pair = event.get("xg")
        if not isinstance(pair, dict):
            pair = {}
        applied_pair = source.get("xg") \
            if isinstance(source.get("xg"), dict) else {}
        filled = 0
        for side in ("home", "away"):
            block = applied_pair.get(side)
            existing = pair.get(side)
            existing_src = str(
                (existing or {}).get("src")
                or (existing or {}).get("source") or "").lower() \
                if isinstance(existing, dict) else ""
            if _usable_xg_side(existing) \
                    and existing_src != "google_ai":
                continue
            if not _usable_xg_side(block):
                if existing_src == "google_ai":
                    pair.pop(side, None)
                    event["xg"] = pair
                    counts["sides_cleared"] += 1
                continue
            if str(block.get("src") or block.get("source") or "") \
                    .lower() != "google_ai":
                if existing_src == "google_ai":
                    pair.pop(side, None)
                    event["xg"] = pair
                    counts["sides_cleared"] += 1
                continue
            # Rebuild from validated fields with the fixed stamp.
            # A forged kind, weight, measured flag or extra key in
            # the applied file never rides into analysis, and
            # figures outside ingest bounds join nothing.
            xgf, xga = _f(block.get("xgf")), _f(block.get("xga"))
            sample = _f(block.get("n"))
            if xgf is None or xga is None or sample is None \
                    or not RATE_MIN <= xgf <= RATE_MAX \
                    or not RATE_MIN <= xga <= RATE_MAX \
                    or sample < SAMPLE_MIN or sample > 200 \
                    or not _clean_urls(block.get("source_urls")):
                if existing_src == "google_ai":
                    pair.pop(side, None)
                    event["xg"] = pair
                    counts["sides_cleared"] += 1
                continue
            pair[side] = {
                "xgf": xgf, "xga": xga, "n": int(sample),
                "competition": str(block.get("competition") or "")[:120]
                or None,
                "season": str(block.get("season") or "")[:40] or None,
                "source_urls": _clean_urls(
                    block.get("source_urls")),
                "src": "google_ai", "kind": "proxy",
                "weight": 0.5, "measured": False,
                "low_confidence": True}
            filled += 1
        if filled:
            event["xg"] = pair
            counts["fixtures_joined"] += 1
            counts["sides_filled"] += filled
        event["xg"] = pair
        _stamp_xg_presence(event)
    counts["applied_rows_unmatched"] = len(
        [event_id for event_id in by_id if event_id not in matched])
    return counts


def reconcile_xg_counts(verdict_names, oracle_names, refused_names):
    """Reconcile verdict, oracle applied and refusal fixture names.

    Inputs: fixture name lists from the story verdicts carrying
    football-data xG, the oracle applied file, and the generic
    word refusal list. Outputs: the three counts with the refusal
    names in given order. Failure: any drift, a duplicate name,
    an oracle fixture outside the verdict set, or a refusal that
    is not exactly the verdict minus oracle difference raises
    ValueError naming the fixtures, so counts such as 32, 29 and
    the 3 named refusals cannot drift apart silently. The Oracle
    matcher itself is not changed here.
    """
    sets = {}
    for label, names in (("verdict", verdict_names),
                         ("oracle", oracle_names),
                         ("refused", refused_names)):
        values = [str(name) for name in names or []]
        if len(values) != len(set(values)):
            raise ValueError(
                "xG count reconciliation: duplicate %s fixture "
                "names" % label)
        sets[label] = set(values)
    if not sets["oracle"] <= sets["verdict"]:
        raise ValueError(
            "xG count reconciliation: oracle fixtures outside "
            "verdict set: %s" % ", ".join(
                sorted(sets["oracle"] - sets["verdict"])))
    difference = sets["verdict"] - sets["oracle"]
    if difference != sets["refused"]:
        raise ValueError(
            "xG count reconciliation: verdict minus oracle is %s, "
            "refusal list is %s" % (
                ", ".join(sorted(difference)) or "empty",
                ", ".join(sorted(sets["refused"])) or "empty"))
    return {"verdict_football_data": len(sets["verdict"]),
            "oracle_applied": len(sets["oracle"]),
            "generic_word_refused": list(refused_names or [])}


def apply_to_events(events, cache):
    """Write cached xG into event["xg"] for missing sides only.

    Measured sides are never overwritten. Each filled side is
    stamped google_ai proxy provenance at weight 0.5, measured
    false, low confidence true. A complete pair sets oracle_xg
    where missing and statscoverage xg_present. Returns a census
    with denominators: fixtures, sides needed, sides filled,
    sides still missing named by fixture.
    """
    census = {"fixtures": 0, "sides_needed": 0, "sides_filled": 0,
              "fixtures_both_sides": 0, "still_missing": []}
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        census["fixtures"] += 1
        pair = dict(ev.get("xg") or {})
        filled_here = 0
        for side in ("home", "away"):
            if measured_side(ev, side):
                filled_here += 1
                continue
            census["sides_needed"] += 1
            entry = (cache or {}).get(
                cache_key(ev.get(side), ev.get("league"))) or {}
            record = entry.get("record")
            if record:
                pair[side] = {
                    "xgf": record["xgf"], "xga": record["xga"],
                    "n": record["n"],
                    "competition": record.get("competition"),
                    "season": record.get("season"),
                    "source_urls": record.get("source_urls") or [],
                    "src": "google_ai", "kind": "proxy",
                    "weight": 0.5, "measured": False,
                    "low_confidence": True,
                }
                census["sides_filled"] += 1
                filled_here += 1
            else:
                _stale = pair.get(side)
                if isinstance(_stale, dict) and str(
                        _stale.get("src") or _stale.get("source")
                        or "").lower() == "google_ai":
                    pair.pop(side, None)
                census["still_missing"].append({
                    "eventId": ev.get("eventId"), "side": side,
                    "team": ev.get(side), "league": ev.get("league"),
                    "reason": "expected goals not publicly available "
                              "from structured sources or AI Mode yet",
                })
        ev["xg"] = pair
        _stamp_xg_presence(ev)
        if filled_here == 2:
            census["fixtures_both_sides"] += 1
    return census


def query_pack(events, agents=4, generated_at=None):
    """Complete dispatch pack for the cloud agents, no cap."""
    queue = build_team_queue(events)
    return {
        "generated_at": generated_at or datetime.now(
            timezone.utc).isoformat(),
        "purpose": ("AI Mode expected goals for both teams of every "
                    "fixture where structured xG is absent"),
        "fixtures": len(events or []),
        "teams_queued": len(queue),
        "cap": None,
        "batch_plan": batch_plan(queue, agents=agents),
        "validation": ("parse_answer in files/aimode_xg.py: same "
                       "team, expected-goals basis, plausible rates, "
                       "sample at least %d, totals agree with rates, "
                       "source url required" % SAMPLE_MIN),
        "entries": queue,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="AI Mode expected-goals queue, ingest and apply")
    ap.add_argument("--events", required=True,
                    help="events JSON list for the day")
    ap.add_argument("--pack-out", help="write the query pack here")
    ap.add_argument("--agents", type=int, default=4)
    ap.add_argument("--answers",
                    help="JSON object cache_key to raw answer text")
    ap.add_argument("--cache", help="cache JSON path, read and write")
    ap.add_argument("--apply-out",
                    help="write events with xG applied here")
    args = ap.parse_args(argv)
    with open(args.events) as f:
        events = json.load(f)
    if isinstance(events, dict):
        events = events.get("events") or events.get("fixtures") or []
    pack = query_pack(events, agents=args.agents)
    print("fixtures=%d teams_queued=%d cap=None agents=%d"
          % (pack["fixtures"], pack["teams_queued"], args.agents))
    if args.pack_out:
        with open(args.pack_out, "w") as f:
            json.dump(pack, f, indent=1, ensure_ascii=False)
        print("pack written:", args.pack_out)
    cache = {}
    if args.cache and os.path.exists(args.cache):
        with open(args.cache) as f:
            cache = json.load(f)
    if args.answers:
        with open(args.answers) as f:
            answers = json.load(f)
        cache, report = ingest_answers(answers, pack["entries"], cache)
        print(json.dumps(report, indent=1, ensure_ascii=False))
    if args.cache:
        tmp = args.cache + ".tmp"
        with open(tmp, "w") as f:
            json.dump(cache, f, indent=1, ensure_ascii=False)
        os.replace(tmp, args.cache)
    if args.apply_out:
        census = apply_to_events(events, cache)
        with open(args.apply_out, "w") as f:
            json.dump(events, f, indent=1, ensure_ascii=False)
        print(json.dumps(census, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
