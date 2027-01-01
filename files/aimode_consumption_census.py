#!/usr/bin/env python3
"""AI Mode backfill consumption census (24 Dec 2026).

Accepted backfill data is used as data with truthful provenance.
Google AI Mode expected goals carry the google_ai proxy label at
weight 0.5, measured false, and reader consumed counts only from
a same-generation verdict carrying that label.

This census proves the chain per field instead of counting blocks
that were merely attached:

    gap before -> queried -> answered -> parsed -> accepted ->
    joined into the analysis bucket -> consumed by a verdict or
    the Arbiter -> present on an affected selection

Attachment never counts as joined or consumed. Joined needs an
explicit joined stamp or a matching non-empty bucket value.
Expected-goals consumed needs joined readback or same-generation
reader proof; explicit stamps alone never prove it. Affected
selections need reader proof for expected goals.

Input records are plain dicts, one per field unit. A unit is a
fixture for referee and injuries, a team for expected goals and
corners, or a fixture side for recent results. Recognised keys:
field, unit_id, eventId, team, denominator_type, gap_before,
queried, answered, parsed, accepted, joined_bucket, consumed,
consumed_verdict, consumed_arbiter, affected_selection,
still_missing_reason, value and provenance. Stage values may be
booleans or counts. The google_ai_mode.json summary shape from the
acquisition lane is also read, so the report, checklist and
release gate can build the same census from the run folder.
"""
import datetime
import html
import math
import json
import re

__all__ = [
    "build_aimode_consumption_census",
    "evaluate_aimode_entry_breach",
    "format_aimode_consumption_census",
    "format_aimode_entry_breach_block",
    "render_aimode_consumption_html",
    "render_provenance_appendix_html",
]

STAGES = (
    "gap_before", "queried", "answered", "parsed", "accepted",
    "joined_bucket", "consumed", "affected_selections",
)

FIELD_LABELS = {
    "expected_goals": "Expected goals",
    "xg": "Expected goals",
    "referee": "Referee",
    "injuries": "Injuries and suspensions",
    "recent_results": "Recent results",
    "stats": "Recent results",
    "corners": "Corners",
    "halves": "Half goals",
    "clean_sheet": "Clean sheet",
    "btts": "Both teams to score",
    "home_away_splits": "Home and away splits",
    "rest_congestion": "Rest and congestion",
    "lineups_availability": "Lineups and availability",
}

# Summary census keys written by the acquisition lane, mapped to
# the field and denominator this census prints. The denominator
# type names the unit. The denominator count itself must be in
# the summary record. It is never invented from verdicts, events
# or unique team names.
_SUMMARY_FIELDS = {
    "aimode_xg_teams": ("expected_goals", "teams"),
    "backfill_xg_teams": ("expected_goals", "teams"),
    "expected_goals": ("expected_goals", "teams"),
    "aimode_referee": ("referee", "fixtures"),
    "backfill_referee": ("referee", "fixtures"),
    "referee": ("referee", "fixtures"),
    "aimode_injuries": ("injuries", "fixtures"),
    "backfill_injuries": ("injuries", "fixtures"),
    "injuries": ("injuries", "fixtures"),
    "aimode_stats": ("recent_results", "fixtures"),
    "backfill_stats": ("recent_results", "fixtures"),
    "recent_results": ("recent_results", "fixtures"),
    "aimode_corners": ("corners", "teams"),
    "backfill_corners": ("corners", "teams"),
    "corners": ("corners", "teams"),
    "aimode_halves": ("halves", "sides"),
    "backfill_halves": ("halves", "sides"),
    "halves": ("halves", "sides"),
    "aimode_clean_sheet": ("clean_sheet", "sides"),
    "backfill_clean_sheet": ("clean_sheet", "sides"),
    "clean_sheet": ("clean_sheet", "sides"),
    "aimode_btts": ("btts", "fixtures"),
    "backfill_btts": ("btts", "fixtures"),
    "btts": ("btts", "fixtures"),
    "aimode_home_away_splits": ("home_away_splits", "sides"),
    "backfill_home_away_splits": ("home_away_splits", "sides"),
    "home_away_splits": ("home_away_splits", "sides"),
    "aimode_splits": ("home_away_splits", "sides"),
    "aimode_rest_congestion": ("rest_congestion", "sides"),
    "backfill_rest_congestion": ("rest_congestion", "sides"),
    "rest_congestion": ("rest_congestion", "sides"),
    "aimode_rest": ("rest_congestion", "sides"),
    "aimode_lineups_availability": (
        "lineups_availability", "fixtures"),
    "backfill_lineups_availability": (
        "lineups_availability", "fixtures"),
    "lineups_availability": ("lineups_availability", "fixtures"),
    "aimode_lineups": ("lineups_availability", "fixtures"),
}

# Reasons that lawfully stop an answered or accepted unit before
# the next stage. Anything else is a defect count, not silence.
_LAWFUL_REASON_WORDS = (
    "truth_quarantine", "identity_quarantine", "quarantine",
    "kickoff", "expired", "supplied", "already_present",
    "not_publicly_available", "not publicly available",
    "none_reported", "evidence_only", "reader_not_applicable",
    "captcha", "route_blocked", "unknown_not_none",
    "no_card_sample", "card_sample_below", "names_no_proven",
    "generic_source", "source_flag", "identity_flag",
    "not_publicly_announced", "truth_gate",
    "not_matched_to_acquired", "fixture_not_matched",
    "team_not_matched", "competition_missing",
    "prose_xg_no_sample_source_as_of", "sample_size_missing",
    "sample_missing", "source_url_missing", "source_missing",
    "team_missing", "wrong_team", "xg_against_missing",
    "xg_for_missing", "season_missing", "as_of_missing",
    "no_json", "unparsed", "parser",
    "no_expected_goals_record", "explicit_unavailable",
    "unavailable", "malformed",
)

_CLASSIFICATION_KEYS = (
    "lawful_quarantined_count", "quarantined_count",
    "quarantined", "quarantine_reasons",
    "lawful_quarantined_reasons", "lawful_quarantined_reason",
    "xg_quarantined", "joined_quarantine_records",
    "unparsed_count", "unparsed", "unparsed_reasons",
    "unparsed_reason", "explicit_unavailable_count",
    "unavailable_count", "explicit_unavailable", "unavailable",
    "explicit_unavailable_reasons", "unavailable_reasons",
    "explicit_unavailable_reason",
)

_ABSENT = (None, "", "none", "unknown", "not publicly available")


def _count(value):
    if value is True:
        return 1
    if value is False or value is None:
        return 0
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return 0
        return max(0, int(value))
    if isinstance(value, (list, tuple, set, dict)):
        return len(value)
    return 1 if str(value).strip() else 0


def _present(value):
    if isinstance(value, dict):
        return any(_present(v) for v in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_present(v) for v in value)
    if isinstance(value, str):
        return value.strip().lower() not in _ABSENT
    return value is not None


def _field_name(raw):
    name = str(raw or "").strip().lower().replace("-", "_")
    name = name.replace(" ", "_")
    aliases = {
        "xg": "expected_goals",
        "aimode_xg": "expected_goals",
        "aimode_xg_teams": "expected_goals",
        "xg_teams": "expected_goals",
        "aimode_referee": "referee",
        "aimode_injuries": "injuries",
        "aimode_stats": "recent_results",
        "recent_form": "recent_results",
        "form": "recent_results",
        "aimode_corners": "corners",
        "aimode_halves": "halves",
        "aimode_clean_sheet": "clean_sheet",
        "aimode_btts": "btts",
        "both_teams_to_score": "btts",
        "aimode_home_away_splits": "home_away_splits",
        "aimode_splits": "home_away_splits",
        "splits": "home_away_splits",
        "aimode_rest_congestion": "rest_congestion",
        "aimode_rest": "rest_congestion",
        "rest": "rest_congestion",
        "aimode_lineups_availability": "lineups_availability",
        "aimode_lineups": "lineups_availability",
        "lineups": "lineups_availability",
    }
    return aliases.get(name, name or "unnamed_field")


def _denominator(record, field):
    kind = str(record.get("denominator_type")
               or record.get("unit_type") or "").strip().lower()
    if kind in ("team", "teams", "side", "sides"):
        return "teams" if kind.startswith("team") else "sides"
    if kind in ("fixture", "fixtures", "match", "matches"):
        return "fixtures"
    if field in ("expected_goals", "corners"):
        return "teams"
    return "fixtures"


def _event_id(record):
    for key in ("eventId", "event_id", "fixture_id"):
        if record.get(key):
            return str(record[key])
    return None


def _unit_id(record, field):
    for key in ("unit_id", "team", "eventId", "event_id",
                "fixture_id", "fixture"):
        if record.get(key):
            return str(record[key])
    return None


_BREACH_DISPOSITION = "entry_breach_no_credit"
_BREACH_CREDIT_KEYS = (
    "parsed", "accepted", "joined_bucket", "joined", "consumed",
    "reader_consumed", "consumed_verdict", "consumed_arbiter",
    "affected_selection", "affected_selections", "lawful_requery",
    "requery_credit", "exact_unavailable",
    "exact_unavailable_count", "explicit_unavailable",
    "explicit_unavailable_count", "unavailable",
    "unavailable_count",
)


def _breach_marker_state(record):
    """Classify a row entry_breach marker.

    Recognised breach: true, or the strings true, yes, 1.
    Recognised absence: missing, false, none, or the strings
    false, no, 0. Every other present shape, integer 1, a list,
    a record, an empty string, or any other string, is malformed
    breach evidence. Malformed evidence refuses by name and
    earns no credit. It never reads as lawful silence.
    """
    if "entry_breach" not in record:
        return "absent"
    marker = record.get("entry_breach")
    if marker is True or (isinstance(marker, str) and marker
                          .strip().casefold() in ("true", "yes", "1")):
        return "breach"
    if marker is False or marker is None or (
            isinstance(marker, str)
            and marker.strip().casefold() in ("false", "no", "0")):
        return "absent"
    return "malformed"


def _is_breach_record(record):
    disposition = re.sub(
        r"[\s-]+", "_",
        str(record.get("disposition") or "").strip().casefold())
    return bool(_breach_marker_state(record) in ("breach", "malformed")
                or disposition == _BREACH_DISPOSITION)


def _canonical_identifier(value):
    return re.sub(r"\s+", "_", str(value).strip()).casefold()


def _breach_identifier(record):
    field = _field_name(record.get("field") or record.get("name"))
    event_id = _event_id(record)
    unit = _unit_id(record, field)
    if not event_id or not unit:
        return None
    return _canonical_identifier(
        "%s:%s:%s" % (field, event_id, unit))


_CLUB_SUFFIX_TOKENS = frozenset((
    "fc", "afc", "sc", "cf", "fk", "sk", "bk", "if", "ff", "sv",
    "tsv", "vfl", "vfb"))


def _unit_variant_key(unit):
    tokens = [token for token in
              _canonical_identifier(unit).split("_") if token]
    while len(tokens) > 1 and tokens[-1] in _CLUB_SUFFIX_TOKENS:
        tokens.pop()
    while len(tokens) > 1 and tokens[0] in _CLUB_SUFFIX_TOKENS:
        tokens.pop(0)
    return "_".join(tokens)


def _variant_key(field, event_id, unit):
    """Identity key tolerant of producer spelling variants.

    Unit club suffixes and event identifier prefixes vary between
    producer streams, so Breach and Breach FC on sr:breach and
    breach are one unit beside a breach cohort. Seniority
    markers such as u21 or b are never stripped, so a senior
    breach row never swallows a youth or reserve row.
    """
    if not event_id or not unit:
        return None
    event_tail = _canonical_identifier(event_id).rsplit(":", 1)[-1]
    return (_canonical_identifier(field), event_tail,
            _unit_variant_key(unit))


def _identifier_variant_key(identifier):
    parts = str(identifier).split(":")
    if len(parts) < 3:
        return None
    return _variant_key(parts[0], ":".join(parts[1:-1]), parts[-1])


def _identifier_list(value):
    if isinstance(value, (list, tuple, set)):
        return [_canonical_identifier(item) for item in value
                if isinstance(item, str) and item.strip()]
    if isinstance(value, str) and value.strip():
        return [_canonical_identifier(value)]
    return []


def _has_invalid_identifier(value):
    if isinstance(value, (list, tuple, set)):
        return any(not isinstance(item, str) or not item.strip()
                   for item in value)
    return value is not None and not (
        isinstance(value, str) and value.strip())


def _summary_breach(summary):
    """Merge breach records from the summary and its nested blocks.

    Conflicting values for one key are kept as a conflict marker so the
    evaluator refuses by name instead of trusting either copy. Returns an
    empty mapping when the summary is not a mapping.
    """
    if not isinstance(summary, dict):
        return {}
    merged = {}
    conflicts = []
    for container in (summary, summary.get("xg"),
                      summary.get("google_ai_mode")):
        if not isinstance(container, dict):
            continue
        breach = container.get("entry_breach")
        if breach is None or breach is False:
            continue
        if not isinstance(breach, dict):
            # Malformed summary breach evidence: integer, true, a
            # string, or a list of identifiers where a record
            # belongs. It refuses by name in the evaluator.
            # Identifier strings inside it still name the cohort,
            # so those rows earn no credit while it refuses.
            merged["_malformed"] = True
            named = _identifier_list(breach)
            if named:
                existing = merged.get("identifiers")
                merged["identifiers"] = (
                    existing + named
                    if isinstance(existing, list) else named)
            continue
        for key, value in breach.items():
            if key in ("identifiers", "cohort_identifiers",
                       "cohort", "lawful_requeries",
                       "lawful_requery_identifiers"):
                existing = merged.get(key)
                if isinstance(existing, list) and isinstance(
                        value, list):
                    merged[key] = existing + value
                elif key not in merged:
                    merged[key] = value
                elif existing != value:
                    conflicts.append(key)
            elif key not in merged or merged[key] in (None, {}, []):
                merged[key] = value
            elif merged[key] != value:
                conflicts.append(key)
    if conflicts:
        merged["_conflicts"] = sorted(set(conflicts))
    return merged


def _parse_breach_time(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.datetime.fromisoformat(
            value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def evaluate_aimode_entry_breach(
        breach_records=None, summary=None, duplicate_records=None,
        structured_beside_breach=0, consumed_count=0,
        aggregate_claims=None, lawful_counts=None):
    """Judge entry breach accounting without granting credit.

    Checks BE1 to BE8 cover evidence, seal timeline, cohort,
    denial, partition, structured rows beside breach, headline
    counts, and resume. A passing verdict means the accounting
    is coherent. It never closes Issue 5 and never grants ship
    permission.
    """
    malformed_inputs = [
        name for name, value in (
            ("breach_records", breach_records),
            ("duplicate_records", duplicate_records),
            ("aggregate_claims", aggregate_claims))
        if _malformed_top_level(value, kinds=(list, tuple))]
    if _malformed_top_level(lawful_counts, kinds=(dict,)):
        malformed_inputs.append("lawful_counts")
    if _malformed_top_level(summary, kinds=(dict,)):
        malformed_inputs.append("summary")
    breach_records = [r for r in (breach_records or [])
                      if isinstance(r, dict)] \
        if isinstance(breach_records, (list, tuple)) else []
    duplicate_records = [r for r in (duplicate_records or [])
                         if isinstance(r, dict)] \
        if isinstance(duplicate_records, (list, tuple)) else []
    if not isinstance(aggregate_claims, (list, tuple)):
        aggregate_claims = []
    if lawful_counts is not None \
            and not isinstance(lawful_counts, dict):
        lawful_counts = {}
    breach_summary = _summary_breach(summary)
    findings = []

    if malformed_inputs:
        findings.append({
            "code": "BE1_malformed_breach_evidence",
            "message": (
                "Breach evaluator input %s is in a malformed "
                "top-level shape, refused by name "
                "(aimode_malformed_input) with no credit granted."
                % ", ".join(malformed_inputs)),
        })

    def fail(code, message):
        findings.append({"code": code, "message": message})

    if breach_summary.get("_conflicts"):
        fail("BE1_conflicting_summary_breach",
             "Breach summary evidence conflicts on: %s."
             % ", ".join(breach_summary["_conflicts"]))
    if breach_summary.get("_malformed"):
        fail("BE1_malformed_breach_evidence",
             "Summary entry_breach evidence is not a record, so "
             "the breach cohort cannot be trusted and no credit "
             "is granted beside it.")
    if any(_breach_marker_state(record) == "malformed"
           for record in breach_records):
        fail("BE1_malformed_breach_evidence",
             "A breach row entry_breach marker is in a malformed "
             "shape, so the row earns no credit and the cohort "
             "cannot be trusted.")

    record_ids = []
    for record in breach_records:
        identifier = _breach_identifier(record)
        if identifier is None:
            fail("BE1_missing_identifier",
                 "A breach record has no field, event and unit "
                 "identifier, so its cohort cannot be recomputed.")
        else:
            record_ids.append(identifier)
    summary_ids = _identifier_list(
        breach_summary.get("identifiers")
        or breach_summary.get("cohort_identifiers")
        or breach_summary.get("cohort"))
    def match_identifier(value, known):
        if value in known:
            return value
        matches = [item for item in known
                   if item.split(":", 1)[-1] == value]
        return matches[0] if len(matches) == 1 else value

    summary_ids = [match_identifier(item, set(record_ids))
                   for item in summary_ids]
    identifier_sources = [
        breach_summary.get("identifiers"),
        breach_summary.get("cohort_identifiers"),
        breach_summary.get("cohort"),
        breach_summary.get("lawful_requeries"),
        breach_summary.get("lawful_requery_identifiers"),
    ]
    partition_raw = breach_summary.get("partition")
    if isinstance(partition_raw, dict):
        identifier_sources.extend(partition_raw.values())
    resume_raw = breach_summary.get("resume")
    if isinstance(resume_raw, dict):
        identifier_sources.extend(
            resume_raw.get(key) for key in ("excluded", "carried"))
    if any(_has_invalid_identifier(value)
           for value in identifier_sources):
        fail("BE1_invalid_identifier",
             "Breach evidence carries a non-string or empty "
             "identifier, so the cohort cannot be trusted.")
    for source, identifiers in (("record", record_ids),
                                ("summary", summary_ids)):
        duplicates = sorted({
            item for item in identifiers
            if identifiers.count(item) > 1})
        if duplicates:
            fail("BE1_duplicate_identifier",
                 "Duplicate breach identifier in %s evidence: %s."
                 % (source, ", ".join(duplicates)))
    identifiers = sorted(set(record_ids) | set(summary_ids))
    claimed_count = breach_summary.get("claimed_count")
    if claimed_count is None:
        claimed_count = breach_summary.get("breach_count")
    if claimed_count is not None and _count(claimed_count) > 0 \
            and not identifiers:
        fail("BE1_missing_identifier",
             "The summary claims breach units but prints no "
             "identifier for the cohort.")

    seal_at = _parse_breach_time(breach_summary.get("seal_at"))
    started_at = _parse_breach_time(
        breach_summary.get("started_at")
        or breach_summary.get("first_query_at"))
    if not seal_at or not started_at:
        for record in breach_records:
            seal_at = seal_at or _parse_breach_time(
                record.get("seal_at"))
            started_at = started_at or _parse_breach_time(
                record.get("started_at")
                or record.get("first_query_at"))
    void_at = _parse_breach_time(
        breach_summary.get("void_at")
        or breach_summary.get("expires_at")
        or breach_summary.get("expiry_at"))
    timeline_evidenced = bool(seal_at and started_at)
    if identifiers and not timeline_evidenced:
        fail("BE2_timeline_missing",
             "Breach evidence has no parseable seal and start "
             "time with timezone offsets.")
    elif timeline_evidenced and started_at >= seal_at and not (
            void_at and started_at >= void_at):
        fail("BE2_timeline_not_breach",
             "The start time is at or after the seal and before "
             "any proved void or expiry time, so the breach "
             "timeline does not recompute. Equal seal and start "
             "timestamps fail, because a query at the seal "
             "instant is not proved after the seal.")

    for record in breach_records:
        disposition = re.sub(
            r"[\s-]+", "_",
            str(record.get("disposition") or "").strip().casefold())
        if disposition != _BREACH_DISPOSITION:
            fail("BE3_wrong_disposition",
                 "A breach record does not carry disposition "
                 "entry_breach_no_credit.")
            break
    summary_disposition = breach_summary.get("disposition")
    if summary_disposition is not None and re.sub(
            r"[\s-]+", "_",
            str(summary_disposition).strip().casefold()) \
            != _BREACH_DISPOSITION:
        fail("BE3_wrong_disposition",
             "The breach summary disposition is not "
             "entry_breach_no_credit.")

    for record in breach_records:
        leaked = [key for key in _BREACH_CREDIT_KEYS
                  if _count(record.get(key)) > 0]
        if leaked:
            fail("BE4_breach_credit",
                 "Breach identifier %s claims credit through %s. "
                 "No credit is granted."
                 % (_breach_identifier(record) or "unidentified",
                    ", ".join(leaked)))
    lawful_requeries = {
        match_identifier(item, set(identifiers))
        for item in _identifier_list(
            breach_summary.get("lawful_requeries")
            or breach_summary.get("lawful_requery_identifiers"))}
    if lawful_requeries & set(identifiers):
        fail("BE4_breach_credit",
             "A breach identifier also appears in the lawful "
             "requery set.")

    partition = breach_summary.get("partition")
    if identifiers and not isinstance(partition, dict):
        fail("BE5_partition_missing",
             "Breach cohort has no five-state partition, so "
             "deferred, buffer, dropped, and exact unavailable "
             "overlap cannot be recomputed.")
    if isinstance(partition, dict):
        states = {}
        for state in ("lawful", "breach", "deferred", "buffer",
                      "dropped"):
            states[state] = {
                match_identifier(item, set(identifiers))
                for item in _identifier_list(partition.get(state))}
        exact_unavailable = {
            match_identifier(item, set(identifiers))
            for item in _identifier_list(
                partition.get("exact_unavailable"))}
        overlaps = []
        state_names = sorted(states)
        for index, left in enumerate(state_names):
            for right in state_names[index + 1:]:
                overlap = states[left] & states[right]
                if overlap:
                    overlaps.extend(sorted(overlap))
        if overlaps:
            fail("BE5_partition_overlap",
                 "Partition states overlap for: %s."
                 % ", ".join(sorted(set(overlaps))))
        if states["breach"] != set(identifiers):
            fail("BE5_partition_breach_mismatch",
                 "The partition breach set does not equal the "
                 "recomputed breach cohort.")
        pack = {
            match_identifier(item, set(identifiers))
            for item in _identifier_list(partition.get("pack"))}
        if pack and set().union(*states.values()) != pack:
            fail("BE5_partition_pack_mismatch",
                 "The five partition states do not union to the "
                 "printed pack set.")
        if exact_unavailable & set(identifiers):
            fail("BE5_breach_exact_unavailable",
                 "A breach identifier also appears as exact "
                 "unavailable, which breach can never be.")

    for record in duplicate_records:
        leaked = [key for key in _BREACH_CREDIT_KEYS
                  if _count(record.get(key)) > 0]
        if leaked:
            fail("BE6_unmarked_duplicate_credit",
                 "An unmarked duplicate row for breach identifier "
                 "%s claims credit through %s. Only a structured "
                 "row may sit beside breach, and it earns no "
                 "acquisition credit."
                 % (_breach_identifier(record) or "unidentified",
                    ", ".join(leaked)))

    if claimed_count is not None and (
            isinstance(claimed_count, bool)
            or not isinstance(claimed_count, int)
            or claimed_count < 0):
        fail("BE7_claimed_count_invalid",
             "Claimed breach count is not a non-negative integer.")
    elif claimed_count is not None and claimed_count \
            != len(identifiers):
        fail("BE7_claimed_count_mismatch",
             "Claimed breach count %d does not equal recomputed "
             "cohort count %d."
             % (claimed_count, len(identifiers)))
    lawful_counts = lawful_counts if isinstance(
        lawful_counts, dict) else {"consumed": consumed_count}
    for claim in aggregate_claims or []:
        if not isinstance(claim, dict):
            fail("BE7_aggregate_claim_unbound",
                 "Aggregate claim is not a record, so breach "
                 "credit cannot be excluded.")
            break
        unbound = []
        for stage in ("parsed", "accepted", "joined_bucket",
                      "consumed"):
            claimed_stage = claim.get(stage)
            if claimed_stage is None and stage == "joined_bucket":
                claimed_stage = claim.get("joined")
            if identifiers and _count(claimed_stage) > _count(
                    lawful_counts.get(stage)):
                unbound.append(stage)
        if unbound:
            fail("BE7_aggregate_claim_unbound",
                 "Aggregate claim exceeds per-unit lawful counts "
                 "for %s beside a breach cohort, so breach "
                 "credit cannot be excluded."
                 % ", ".join(unbound))
            break

    resume = breach_summary.get("resume")
    if isinstance(resume, dict):
        excluded = {
            match_identifier(item, set(identifiers))
            for item in _identifier_list(resume.get("excluded"))}
        carried = {
            match_identifier(item, set(identifiers))
            for item in _identifier_list(resume.get("carried"))}
        if excluded & carried:
            fail("BE8_resume_overlap",
                 "Resume excluded and carried sets overlap.")
        if carried & set(identifiers):
            fail("BE8_resume_carries_breach",
                 "Resume carries a breach identifier forward.")
        if identifiers and not set(identifiers) <= excluded:
            fail("BE8_resume_does_not_exclude_breach",
                 "Resume does not exclude every breach identifier.")
        second = resume.get("second_breach")
        if second is True or (isinstance(second, str) and second
                               .strip().casefold()
                               in ("true", "yes", "1")):
            fail("BE8_second_breach",
                 "A second breach closes the board and needs new "
                 "owner approval naming both breaches.")

    checks = {}
    for number in range(1, 9):
        prefix = "BE%d_" % number
        if any(f["code"].startswith(prefix) for f in findings):
            checks["BE%d" % number] = "fail"
        elif number == 2 and identifiers and not timeline_evidenced:
            checks["BE2"] = "not_evidenced"
        elif number == 8 and identifiers and not isinstance(
                breach_summary.get("resume"), dict):
            checks["BE8"] = "not_evidenced"
        else:
            checks["BE%d" % number] = "pass"
    return {
        "passed": not findings,
        "findings": findings,
        "checks": checks,
        "breach_count": len(identifiers),
        "breach_identifiers": identifiers,
        "consumed_count": _count(consumed_count),
        "breach_joined": 0,
        "breach_consumed": 0,
        "breach_affected": 0,
        "structured_beside_breach": _count(
            structured_beside_breach),
        "netted": False,
        "closes_issue_5": False,
        "ship_permission": False,
    }


def _malformed_top_level(value, kinds=(dict, list, tuple)):
    """True when a present top-level input is the wrong shape.

    Absence (None) is lawful. Anything else outside the named
    kinds refuses by name instead of crashing or being silently
    ignored, and grants no credit.
    """
    return value is not None and not isinstance(value, kinds)


def _malformed_census_lines():
    return [
        "aimode_malformed_input: census is not a record, so it "
        "is refused by name and no consumption count is claimed. "
        "Entry breach block: consumed 0 beside breach 0, never "
        "netted. Breach joined 0, breach consumed 0, breach "
        "affected 0. Structured beside breach 0. Breach "
        "identifiers: none. Evaluator failed. "
        "closes Issue 5 false; ship permission false.",
    ]


def format_aimode_entry_breach_block(census):
    """Print breach beside consumed, even when breach is zero."""
    if _malformed_top_level(census, kinds=(dict,)):
        return _malformed_census_lines()
    census = census or {}
    verdict = census.get("breach_evaluation")
    if not isinstance(verdict, dict):
        consumed = sum(_count(field.get("consumed"))
                       for field in census.get("fields") or []
                       if isinstance(field, dict))
        verdict = evaluate_aimode_entry_breach(
            consumed_count=consumed)
    identifiers = _identifier_list(
        verdict.get("breach_identifiers"))
    identifier_text = ", ".join(identifiers) if identifiers else "none"
    # Recompute, never trust a supplied verdict. Breach count
    # comes from the identifiers, passed comes from findings,
    # and breach joined, consumed, and affected are invariants
    # of this design, so they print zero always.
    findings_value = verdict.get("findings")
    recomputed_passed = (isinstance(findings_value, list)
                         and not findings_value)
    lines = [
        "Entry breach block: consumed %d beside breach %d, "
        "never netted. Breach joined 0, breach consumed 0, "
        "breach affected 0. Structured beside breach %d. "
        "Breach identifiers: %s. Evaluator %s. "
        "closes Issue 5 false; ship permission false."
        % (_count(verdict.get("consumed_count")),
           len(set(identifiers)),
           _count(verdict.get("structured_beside_breach")),
           identifier_text,
           "passed" if recomputed_passed else "failed"),
    ]
    findings = verdict.get("findings")
    if isinstance(findings, list):
        for finding in findings:
            if not isinstance(finding, dict):
                continue
            code = re.sub(r"\s+", "_", str(
                finding.get("code") or "unknown").strip())
            message = re.sub(r"\s+", " ", str(
                finding.get("message") or "").strip())
            lines.append("Entry breach finding %s: %s"
                         % (code, message))
    return lines


def _record_fingerprint(record):
    try:
        return json.dumps(record, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return repr(record)


def _records_from_input(records):
    if isinstance(records, dict):
        rows = []
        for field, value in records.items():
            if isinstance(value, list):
                for row in value:
                    if isinstance(row, dict):
                        rows.append(dict(row, field=row.get("field")
                                         or field))
            elif isinstance(value, dict):
                rows.append(dict(value, field=value.get("field")
                                 or field))
        return rows
    return [r for r in (records or []) if isinstance(r, dict)]


def _aggregate_row(field, denominator_type, rec):
    """One summary count row. Counts the summary does not record
    stay None. The denominator count is explicit or absent."""
    if not isinstance(rec, dict):
        return None
    denominator = rec.get("denominator")
    if denominator is None:
        denominator = rec.get("of")
    if denominator is None:
        denominator = rec.get("denominator_count")
    gap = rec.get("gap_before")
    if gap is None:
        gap = rec.get("gap")
    if gap is None:
        gap = rec.get("residual")
    accepted = rec.get("accepted")
    if accepted is None:
        accepted = rec.get("ok")
    if accepted is None and "present" in rec and (
            "answered" in rec or "queried" in rec):
        accepted = rec.get("present")
    joined = rec.get("joined_bucket")
    if joined is None:
        joined = rec.get("joined")
    if joined is None and "present" in rec and (
            "consumed" in rec or "consumed_fixtures" in rec):
        # Producer census shape: present is coverage, consumed
        # there meant landed on the event. That is joined here.
        # Reader-proven consumption stays unrecorded.
        joined = rec.get("consumed", rec.get("consumed_fixtures"))
    consumed = rec.get("consumed")
    if "present" in rec and "answered" not in rec and \
            "queried" not in rec:
        consumed = rec.get("reader_consumed")
    return {
        "field": field,
        "denominator_type": rec.get("denominator_type")
        or denominator_type,
        "denominator": _count(denominator)
        if denominator is not None else None,
        "gap_before": _count(gap) if gap is not None else None,
        "queried": rec.get("queried"),
        "answered": rec.get("answered"),
        "parsed": rec.get("parsed"),
        "accepted": accepted,
        "joined_bucket": joined,
        "consumed": consumed,
        "still_missing": rec.get("still_missing", rec.get("absent")),
        "still_missing_reason": rec.get("still_missing_reason"),
        "lawful_not_joined_count": rec.get(
            "lawful_not_joined_count"),
        "lawful_not_joined_reason": rec.get(
            "lawful_not_joined_reason"),
        "lawful_not_consumed_count": rec.get(
            "lawful_not_consumed_count"),
        "lawful_not_consumed_reason": rec.get(
            "lawful_not_consumed_reason"),
        "lawful_quarantined_count": rec.get(
            "lawful_quarantined_count"),
        "quarantined": rec.get("quarantined"),
        "quarantine_reasons": rec.get("quarantine_reasons"),
        "lawful_quarantined_reasons": rec.get(
            "lawful_quarantined_reasons"),
        "lawful_quarantined_reason": rec.get(
            "lawful_quarantined_reason"),
        "xg_quarantined": rec.get("xg_quarantined"),
        "joined_quarantine_records": rec.get(
            "joined_quarantine_records"),
        "unparsed_count": rec.get("unparsed_count"),
        "unparsed": rec.get("unparsed"),
        "unparsed_reasons": rec.get("unparsed_reasons"),
        "unparsed_reason": rec.get("unparsed_reason"),
        "explicit_unavailable_count": rec.get(
            "explicit_unavailable_count"),
        "unavailable_count": rec.get("unavailable_count"),
        "explicit_unavailable": rec.get("explicit_unavailable"),
        "unavailable": rec.get("unavailable"),
        "explicit_unavailable_reasons": rec.get(
            "explicit_unavailable_reasons"),
        "unavailable_reasons": rec.get("unavailable_reasons"),
        "explicit_unavailable_reason": rec.get(
            "explicit_unavailable_reason"),
        "provenance": rec.get("provenance"),
        "_summary_count": True,
    }


def _summary_parts(summary):
    """Split a summary into per-unit records and count claims.

    Explicit records are one stream. Summary counts beside them
    are claims to reconcile against that stream, never a second
    stream to add and never a subset that can hide collector
    work. A field with no per-unit records is judged from its
    aggregate count row.
    """
    if not isinstance(summary, dict):
        return [], []
    explicit = _records_from_input(
        summary.get("consumption_records")
        or summary.get("records"))
    claims = []
    detailed = {}
    stats = summary.get("stats") or {}
    if isinstance(stats, dict) and stats:
        if isinstance(stats.get("census_counts"), dict):
            stats = dict(stats, **stats["census_counts"])
        row = _aggregate_row("recent_results", "fixtures", {
            "denominator": stats.get("denominator",
                                     stats.get("gap")),
            "gap_before": stats.get("gap_before", stats.get("gap")),
            "queried": stats.get("queried"),
            "answered": stats.get("answered"),
            "parsed": stats.get("parsed"),
            "accepted": stats.get("accepted", stats.get("ok")),
            "joined_bucket": stats.get("joined_bucket", (summary.get("stats_applied") or {}).get("filled")),
            "consumed": stats.get("consumed"),
            "still_missing_reason": (
                "answer blocked by captcha on this egress"
                if stats.get("blocked") else None),
        })
        if row:
            for key in _CLASSIFICATION_KEYS:
                if stats.get(key) is not None:
                    row[key] = stats.get(key)
            detailed["recent_results"] = row
    xg = summary.get("xg") or {}
    if isinstance(xg, dict) and xg:
        if isinstance(xg.get("census_counts"), dict):
            xg = dict(xg, **xg["census_counts"])
        row = _aggregate_row("expected_goals", "teams", {
            "denominator": xg.get("denominator", xg.get("teams")),
            "gap_before": xg.get("gap_before", xg.get("gap", xg.get("residual"))),
            "queried": xg.get("queried"),
            "answered": xg.get("answered"),
            "parsed": xg.get("parsed"),
            "accepted": xg.get("accepted", xg.get("matched")),
            "joined_bucket": xg.get("joined_bucket",
                                    xg.get("joined")),
            "consumed": xg.get("consumed"),
            "still_missing_reason": (
                "answer blocked by captcha on this egress"
                if xg.get("blocked") else None),
        })
        if row:
            for key in _CLASSIFICATION_KEYS:
                if xg.get(key) is not None:
                    row[key] = xg.get(key)
            if summary.get("xg_quarantined") is not None:
                row["xg_quarantined"] = summary.get(
                    "xg_quarantined")
            if summary.get("joined_quarantine_records") \
                    is not None:
                row["joined_quarantine_records"] = summary.get(
                    "joined_quarantine_records")
            detailed["expected_goals"] = row
    census = summary.get("census") or {}
    if isinstance(census, dict):
        for key, rec in census.items():
            mapped = _SUMMARY_FIELDS.get(key)
            if not mapped or not isinstance(rec, dict):
                continue
            field, denominator_type = mapped
            if field in detailed:
                continue
            row = _aggregate_row(field, denominator_type, rec)
            if row:
                detailed[field] = row
    # Top-level field summaries carry the same contract.
    for key, rec in summary.items():
        mapped = _SUMMARY_FIELDS.get(key)
        if not mapped or not isinstance(rec, dict):
            continue
        field, denominator_type = mapped
        if field in detailed:
            continue
        if not any(k in rec for k in (
                "denominator", "of", "gap_before", "gap",
                "answered", "accepted", "joined", "consumed")):
            continue
        row = _aggregate_row(field, denominator_type, rec)
        if row:
            detailed[field] = row
    claims = list(detailed.values())
    return explicit, claims


def _summary_records(summary):
    explicit, claims = _summary_parts(summary)
    return explicit + claims


def _verdict_rows(verdicts):
    """Verdict rows from a list or document dict.

    Inputs: verdict list or document dict. Outputs: row dicts.
    Document generation is kept apart as _doc_generation and
    counts only when it equals the record generation. Supplied
    private keys are stripped, never trusted.
    """
    doc_gen = None
    if isinstance(verdicts, dict):
        doc_gen = verdicts.get("generation_id") \
            or verdicts.get("generation")
        verdicts = verdicts.get("verdicts") or []
    rows = []
    for verdict in verdicts or []:
        if isinstance(verdict, dict):
            verdict = {k: v for k, v in verdict.items()
                       if not str(k).startswith("_")}
            if doc_gen and not (verdict.get("generation_id")
                                or verdict.get("generation")):
                verdict = dict(verdict, _doc_generation=doc_gen)
            rows.append(verdict)
    return rows


def _event_rows(events):
    if isinstance(events, dict):
        events = events.get("events") or events.get("fixtures") or []
    return [e for e in (events or []) if isinstance(e, dict)]


def _slip_event_ids(slips):
    if isinstance(slips, dict):
        rows = slips.get("slips") or slips.get("categories") or []
        if isinstance(rows, dict):
            rows = list(rows.values())
    else:
        rows = slips or []
    ids = set()
    for slip in rows:
        if not isinstance(slip, dict):
            continue
        for leg in slip.get("legs") or []:
            if isinstance(leg, dict):
                event_id = _event_id(leg)
                if event_id:
                    ids.add(event_id)
    return ids


def _explicit_consumed(verdict, field):
    for key in ("consumed_fields", "data_consumption",
                "consumption"):
        stamp = verdict.get(key)
        if isinstance(stamp, dict) and _present(stamp.get(field)):
            return True
        if isinstance(stamp, (list, tuple, set)) and field in stamp:
            return True
    arbiter = verdict.get("arbiter") or {}
    if isinstance(arbiter, dict):
        for key in ("consumed_fields", "evidence_fields",
                    "data_consumption"):
            stamp = arbiter.get(key)
            if isinstance(stamp, dict) and _present(stamp.get(field)):
                return True
            if isinstance(stamp, (list, tuple, set)) \
                    and field in stamp:
                return True
        evidence = arbiter.get("evidence")
        if isinstance(evidence, dict) and _present(evidence.get(field)):
            return True
    return False


def _xg_reader_consumed(verdict, record, field):
    """Reader proof for one expected-goals team record.

    The story and Tier 1 readers stamp the side weight they
    actually used on the verdict. A backfill side stamps xg_kind
    real with the backfill source label. A Google AI Mode side
    stamps xg_kind proxy, per-side source google_ai, and side
    weight above zero and at most 0.5, and counts only when the
    record and verdict carry the same non-empty generation, so
    a stale generation verdict never stamps reader consumed for
    this census. That stamp is reader output, not attachment.
    A side with weight zero was not consumed, and a record whose
    team matches neither side proves nothing.
    """
    if field != "expected_goals" or not isinstance(verdict, dict):
        return False
    team = str(record.get("team") or record.get("unit_id")
               or "").strip().lower()
    side = None
    if team and team == str(verdict.get("home") or "").strip().lower():
        side = "home"
    elif team and team == str(
            verdict.get("away") or "").strip().lower():
        side = "away"
    if side is None:
        return False
    try:
        weight = float(verdict.get("xg_w_" + side) or 0)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(weight) or weight <= 0:
        return False
    kind = str(verdict.get("xg_kind") or "").lower()
    source = str(verdict.get("xg_src")
                 or verdict.get("xg_source") or "").lower()
    side_source = str(verdict.get("xg_%s_source" % side)
                      or "").lower()
    if side_source == "google_ai" or (
            not side_source and source == "google_ai"):
        record_generation = str(
            record.get("generation_id")
            or record.get("generation") or "").strip()
        verdict_generation = str(
            verdict.get("generation_id")
            or verdict.get("generation") or "").strip()
        if not verdict_generation and str(
                verdict.get("_doc_generation") or "").strip() \
                == record_generation and record_generation:
            verdict_generation = record_generation
        return bool(record_generation
                    and record_generation == verdict_generation
                    and kind == "proxy" and weight <= 0.5)
    if kind != "real":
        return False
    if side_source:
        return side_source in ("backfill_xg", "backfill", "gapfill")
    return source in ("backfill_xg", "backfill", "gapfill")


def _verdict_value(verdict, field):
    if field == "expected_goals":
        split = verdict.get("expected_goals_split") or {}
        if isinstance(split, dict) and split.get("kind") not in (
                None, "none") and split.get("total") is not None:
            return split.get("total")
        return verdict.get("xg_total") or verdict.get("combined_xg")
    if field == "referee":
        # Identity present is not card-rate consumption. Only a
        # cards lambda built from a stated sample proves a reader.
        sample = verdict.get("referee_cards_sample")
        if sample is None:
            referee = verdict.get("referee") or {}
            if isinstance(referee, dict):
                sample = referee.get("cards_sample")
        try:
            sample = int(sample)
        except (TypeError, ValueError):
            sample = 0
        if sample >= 10:
            return verdict.get("referee_cards_lambda") or \
                verdict.get("cards_lambda")
        return None
    if field == "injuries":
        # Names and none-reported status are evidence. Only a
        # proven availability factor or missing-starter count
        # proves model consumption.
        for key in ("availability_factor",
                    "missing_usual_starters",
                    "injuries_availability_factor"):
            if _present(verdict.get(key)):
                return verdict.get(key)
        return None
    if field == "recent_results":
        for key in ("recent_results", "recent_goals", "form"):
            if _present(verdict.get(key)):
                return verdict.get(key)
        return None
    if field == "corners":
        return verdict.get("corner_lambda") or verdict.get("corners")
    return verdict.get(field)


def _bucket_value(event, field):
    if not isinstance(event, dict):
        return None
    bucket = event.get("bucket") or event.get("analysis_bucket") \
        or {}
    if isinstance(bucket, dict) and _present(bucket.get(field)):
        return bucket.get(field)
    if field == "expected_goals":
        xg = event.get("xg") or event.get("expected_goals") or {}
        if isinstance(xg, dict):
            return xg.get("total") or xg.get("home") or xg.get("away")
        return xg
    if field == "referee":
        referee = event.get("referee")
        if isinstance(referee, dict):
            return referee.get("name") or referee.get("cardsRate") \
                or referee.get("cards_per_match")
        return referee
    if field == "injuries":
        return event.get("liveInjuries") or event.get("injuries")
    if field == "recent_results":
        stats = event.get("stats") or {}
        if isinstance(stats, dict):
            return stats.get("recentGoals") or stats.get(
                "recentMatchDetails") or stats.get("form")
        return None
    if field == "corners":
        stats = event.get("stats") or {}
        if isinstance(stats, dict):
            return stats.get("recentCorners") or stats.get(
                "corners")
        return event.get("corners")
    return event.get(field)


def _same_value(left, right):
    if left is None or right is None:
        return False
    try:
        return abs(float(left) - float(right)) < 0.005
    except (TypeError, ValueError):
        return str(left).strip().lower() == str(right).strip().lower()


def _new_field(field, denominator):
    return {
        "field": field,
        "label": FIELD_LABELS.get(field, field.replace("_", " ")),
        "denominator_type": denominator,
        "denominator": 0,
        "gap_before": 0,
        "queried": 0,
        "answered": 0,
        "parsed": 0,
        "accepted": 0,
        "joined_bucket": 0,
        "consumed": 0,
        "consumed_verdict": 0,
        "consumed_arbiter": 0,
        "affected_selections": 0,
        "still_missing": 0,
        "still_missing_reasons": {},
        "lawful_missing": 0,
        "defect_missing": 0,
        "lawful_not_joined": 0,
        "lawful_not_consumed": 0,
        "lawful_quarantined": 0,
        "unparsed_quarantined": 0,
        "explicit_unavailable": 0,
        "identity_present": 0,
        "card_rate_consumed": 0,
        "availability_consumed": 0,
        "evidence_only": 0,
        "denominator_missing": False,
        "_summary_claim": None,
        "_aggregate_only": False,
        "unique_consumed_values": None,
        "constant": False,
        "_units": set(),
        "_conflicts": set(),
        "classification_conflicts": 0,
        "_values": [],
        "_provenance": [],
    }


# Generic class words are labels, not evidence. A bare count
# beside one of these tokens classified answered units with no
# per-unit reason at all (lane 186 finding 4). Reasons that
# record their own absence are anti-evidence and never count.
_GENERIC_REASONS = {
    "quarantine", "quarantined", "parser", "unparsed",
    "unavailable", "explicit_unavailable", "malformed",
    "validator", "reason", "unknown", "missing", "defect",
    "lawful_quarantine", "lawful_quarantined",
}
_ANTI_EVIDENCE = (
    "validator_reason_missing", "classification_reason_missing",
    "reason_missing", "no_reason_recorded",
)

# Named reason vocabulary per class. A validator reason cannot
# classify an unparsed unit, a parser reason cannot classify
# a quarantined unit, and only explicit unavailable evidence
# earns the unavailable class.
_CLASS_REASON_WORDS = {
    "quarantine": (
        "missing", "mismatch", "wrong_team", "out_of_bounds",
        "inconsistent", "below", "implausible", "stale",
        "after_kickoff", "contradicts", "disagreement",
        "not_list", "not_string", "no_allowlisted",
        "generic_source", "source_flag", "identity_flag",
        "identity_quarantine", "truth_quarantine", "truth_gate",
        "conflict", "prose_xg", "goals_estimate", "metric_kind",
        "instruction_text", "oversized", "quarantined_in_cache",
        "malformed_", "sample", "source", "as_of", "season",
        "competition", "basis", "unsourced", "duplicate_",
        "not_measured", "cross_source", "not_matched",
        "not_publicly_announced", "unknown_not_none",
        "no_card_sample", "card_sample_below", "names_no_proven",
        "record_missing", "oversized_nesting",
    ),
    "unparsed": (
        "no_json", "no json", "json_object",
        "no_expected_goals_record", "parser_exception",
        "parse_error", "unparsed_", "no_record_in_answer",
        "malformed_json", "answer_not_json",
        "no_parseable_record",
    ),
    "unavailable": (
        "explicit_unavailable:", "not_publicly_available",
        "not publicly available", "no publicly available",
        "unavailable:", "expected_goals_unavailable",
        "xg_unavailable", "data_unavailable",
        "figure_unavailable", "no_available_expected_goals",
        "not_available_for",
    ),
}


# Exact parser phrases from parse_answer in files/aimode_xg.py.
# collect_xg in files/google_ai_mode.py stamps an answer that
# fails parsing, yields no prose figures and carries no
# unavailable wording as unparsed with these reasons, so the
# unparsed class must accept each phrase exactly as the parser
# prints it (lane 188 finding A). The patterns are anchored to
# the full parser wording, so validator codes such as
# sample_size_missing, competition_missing and bare wrong_team
# still cannot classify an unparsed unit. The unavailable
# parser phrase is absent on purpose: the producer routes it
# to explicit unavailable, never to unparsed. The
# parser_exception shape is the producer wrapper around a
# parse_answer call that raised.
_UNPARSED_PARSER_PATTERNS = tuple(re.compile(pattern) for pattern in (
    r"no json object in answer",
    r"identity_quarantine: .+",
    r"xg_basis .+ is not expected_goals; goals figures "
    r"never enter as xg",
    r"wrong_team: answer named .+, listing says .+",
    r"xg_(?:for|against)_per_match missing",
    r"xg_(?:for|against)_per_match not a finite number; "
    r"never coerced",
    r"xg_(?:for|against)_per_match -?\d+\.\d{3} outside "
    r"plausible \d+\.\d{2} to \d+\.\d{2}",
    r"matches_sample (?:.+ )?below minimum \d+",
    r"matches_sample not a finite number; never coerced",
    r"xg_(?:for|against)_total/sample -?\d+\.\d{3} "
    r"disagrees with rate -?\d+\.\d{3}",
    r"xg_(?:for|against)_total_not_numeric: stated total is "
    r"not a finite number; never coerced",
    r"xg_name_conflict: stated total spellings disagree; "
    r"never first-wins",
    r"xg_name_conflict: stated spellings disagree; "
    r"never first-wins",
    r"xg_name_conflict: basis fields state different metric "
    r"kinds .+; never first-wins",
    r"no source url; unsourced figures never enter",
    r"competition missing",
    r"parser_exception:.+",
))


def _specific_reason(reason):
    """True for a named reason, false for a generic label."""
    text = str(reason or "").strip().lower()
    if not text or text in _GENERIC_REASONS:
        return False
    if any(marker in text for marker in _ANTI_EVIDENCE):
        return False
    return ("_" in text or ":" in text
            or len(text.split()) >= 3)


def _named_reason(reason, kind):
    """True when a reason names evidence for its own class."""
    text = str(reason or "").strip().lower()
    if not text or text in _GENERIC_REASONS:
        return False
    if any(marker in text for marker in _ANTI_EVIDENCE):
        return False
    if kind == "unparsed" and any(
            pattern.fullmatch(text)
            for pattern in _UNPARSED_PARSER_PATTERNS):
        # An exact parser phrase is named evidence even when
        # it is two plain words, such as competition missing,
        # which the specific reason shape test would reject.
        return True
    if not _specific_reason(reason):
        return False
    return any(word in text
               for word in _CLASS_REASON_WORDS[kind])


def _lawful_reason(reason):
    text = str(reason or "").strip().lower()
    return _specific_reason(reason) and any(
        word in text for word in _LAWFUL_REASON_WORDS)


def _reason_count(record, *keys):
    for key in keys:
        if record.get(key) is not None:
            return _count(record[key])
    return None


_CLASSIFICATION_SHAPES = {
    "quarantine": {
        "count_keys": ("lawful_quarantined_count",
                       "quarantined_count"),
        "unit_keys": ("quarantined", "lawful_quarantined",
                      "xg_quarantined",
                      "joined_quarantine_records"),
        "reason_keys": ("lawful_quarantined_reasons",
                        "quarantine_reasons",
                        "lawful_quarantined_reason"),
    },
    "unparsed": {
        "count_keys": ("unparsed_count",),
        "unit_keys": ("unparsed", "unparsed_teams"),
        "reason_keys": ("unparsed_reasons", "unparsed_reason"),
    },
    "unavailable": {
        "count_keys": ("explicit_unavailable_count",
                       "unavailable_count"),
        "unit_keys": ("explicit_unavailable", "unavailable"),
        "reason_keys": ("explicit_unavailable_reasons",
                        "unavailable_reasons",
                        "explicit_unavailable_reason"),
    },
}


def _reason_values(value):
    """Reason strings from a string, list or nested record."""
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, (list, tuple, set)):
        out = []
        for item in value:
            out.extend(_reason_values(item))
        return out
    if isinstance(value, dict):
        out = []
        for key in ("reasons", "reason", "quarantine_reasons",
                    "validation_reasons", "still_missing_reason"):
            out.extend(_reason_values(value.get(key)))
        return out
    return []


def _classified_evidence_all(record):
    """Classified counts with per-unit or count-bound evidence.

    Returns ({kind: (count, reason_counts)}, conflicts).

    A bare stamped count never counts, and neither does a bare
    count beside a generic class word. A unit counts when its
    own record or unit to reasons map carries a named reason
    for that class. An aggregate reason tally counts only
    when each tally name is a named reason for the class and
    the tally is bound by the stamped count when one stands.
    Classes are mutually exclusive per unit: the same unit in
    two classes counts once, in the first class in quarantine,
    unparsed, unavailable order, and the duplicate membership
    is named as a classification conflict instead of covering
    a second unclassified unit. The same team in the producer
    quarantined list and in joined quarantine records counts
    once, because both name the same answered unit.
    """
    kinds = ("quarantine", "unparsed", "unavailable")
    empty = {kind: (0, {}) for kind in kinds}
    if not isinstance(record, dict):
        return empty, []
    per_kind = {}
    for kind in kinds:
        shape = _CLASSIFICATION_SHAPES[kind]
        units = {}
        tally = {}

        def add_unit(unit, reasons, units=units, kind=kind):
            named = [str(reason).strip() for reason in reasons
                     if _named_reason(reason, kind)]
            if unit is None or not named:
                return
            key = str(unit).strip().lower()
            if key:
                units.setdefault(key, set()).update(named)

        for key in shape["unit_keys"]:
            value = record.get(key)
            if isinstance(value, dict):
                for unit, reasons in value.items():
                    add_unit(unit, _reason_values(reasons))
            elif isinstance(value, (list, tuple, set)):
                for entry in value:
                    if isinstance(entry, dict):
                        unit = (
                            entry.get("team") or entry.get("unit")
                            or entry.get("unit_id")
                            or entry.get("name"))
                        if not unit and entry.get("eventId"):
                            unit = "%s:%s" % (
                                entry.get("eventId"),
                                entry.get("side") or "")
                        add_unit(unit, _reason_values(entry))
        for key in shape["reason_keys"]:
            value = record.get(key)
            if not isinstance(value, dict):
                # A bare aggregate reason list beside a count
                # is not evidence for any unit. Only per-unit
                # maps and count-bound tallies count.
                continue
            for name, item in value.items():
                if isinstance(item, bool):
                    continue
                if isinstance(item, (int, float)):
                    if _named_reason(name, kind) \
                            and float(item).is_integer() \
                            and item > 0:
                        tally[str(name)] = (
                            tally.get(str(name), 0) + int(item))
                else:
                    add_unit(name, _reason_values(item))
        stamped = _reason_count(record, *shape["count_keys"])
        per_kind[kind] = (units, tally, stamped)
    seen = {}
    conflicts = []
    out = {}
    for kind in kinds:
        units, tally, stamped = per_kind[kind]
        counted = {}
        for unit, reasons in units.items():
            if unit in seen:
                conflicts.append(
                    "classification_conflict:%s:%s+%s"
                    % (unit, seen[unit], kind))
                continue
            seen[unit] = kind
            counted[unit] = reasons
        unit_count = len(counted)
        tally_total = sum(tally.values())
        count = max(unit_count, tally_total)
        if stamped:
            # The stamped count binds the evidence. Evidence
            # beyond it is a contradiction the census does not
            # spend, and a stamped count beyond the evidence
            # leaves the remainder as defect.
            count = min(count, stamped)
        if tally_total >= unit_count and tally:
            reason_counts = {}
            remaining = count
            for reason in sorted(tally):
                if remaining <= 0:
                    break
                amount = min(tally[reason], remaining)
                reason_counts[reason] = amount
                remaining -= amount
        else:
            reason_counts = {}
            for reasons in counted.values():
                for reason in reasons:
                    reason_counts[reason] = (
                        reason_counts.get(reason, 0) + 1)
        out[kind] = (count, reason_counts)
    return out, conflicts


def _classified_evidence(record, kind):
    """One class count and reason counts. See the all-class
    reader for the evidence rules and conflict handling."""
    evidence, _conflicts = _classified_evidence_all(record)
    return evidence[kind]


def build_aimode_consumption_census(records=None, verdicts=None,
                                    events=None, slips=None,
                                    summary=None):
    """Build the per-field consumption census.

    One per-unit record stream is the census. Summary counts are
    claims reconciled to that stream when records exist for the
    field, and aggregate evidence only when they do not.
    Denominators are explicit in records or summary, or the count
    of per-unit records. They are never invented from verdicts,
    events or unique team names. Joined means landed in the
    analysis bucket. Consumed means a reader stamp or a matching
    reader value proved use. Every accepted unit that does not
    join, and every joined unit that does not consume, needs a
    named lawful reason or it is a defect count and an alarm.
    """
    malformed = [
        name for name, value, kinds in (
            ("records", records, (dict, list, tuple)),
            ("verdicts", verdicts, (dict, list, tuple)),
            ("events", events, (dict, list, tuple)),
            ("slips", slips, (dict, list, tuple)),
            ("summary", summary, (dict,)))
        if _malformed_top_level(value, kinds=kinds)]
    if malformed:
        breach_evaluation = evaluate_aimode_entry_breach(
            consumed_count=0)
        return {
            "fields": [],
            "alarms": [{
                "code": "aimode_malformed_input",
                "field": "expected_goals",
                "message": (
                    "Census input %s is in a malformed top-level "
                    "shape, refused by name with no credit "
                    "granted and no consumption count claimed. "
                    "closes Issue 5 false; ship permission false."
                    % ", ".join(malformed)),
            }],
            "warnings": [],
            "passed": False,
            "fixtures": 0,
            "teams": 0,
            "breach_evaluation": breach_evaluation,
            "breach_block": format_aimode_entry_breach_block({
                "fields": [],
                "breach_evaluation": breach_evaluation,
            }),
        }
    explicit_summary, claims = _summary_parts(summary)
    raw_unit_rows = _records_from_input(records) + explicit_summary
    breach_rows = []
    seen_breach_rows = set()
    for record in raw_unit_rows:
        if not _is_breach_record(record):
            continue
        fingerprint = _record_fingerprint(record)
        if fingerprint in seen_breach_rows:
            continue
        seen_breach_rows.add(fingerprint)
        breach_rows.append(record)
    breach_summary = _summary_breach(summary)
    breach_ids = {
        identifier for identifier in (
            [_breach_identifier(r) for r in breach_rows]
            + _identifier_list(
                breach_summary.get("identifiers")
                or breach_summary.get("cohort_identifiers")
                or breach_summary.get("cohort")))
        if identifier}
    breach_variant_keys = {
        key for key in (
            [_variant_key(
                _field_name(r.get("field") or r.get("name")),
                _event_id(r),
                _unit_id(r, _field_name(r.get("field")
                                        or r.get("name"))))
             for r in breach_rows]
            + [_identifier_variant_key(identifier)
               for identifier in breach_ids])
        if key}
    duplicate_rows = []
    structured_beside_breach = 0
    seen_duplicate_rows = set()
    unit_rows = []
    for record in raw_unit_rows:
        if _is_breach_record(record):
            continue
        identifier = _breach_identifier(record)
        suffix = identifier.split(":", 1)[-1] if identifier else None
        field = _field_name(record.get("field")
                            or record.get("name"))
        variant = _variant_key(field, _event_id(record),
                               _unit_id(record, field))
        if identifier in breach_ids or suffix in breach_ids \
                or variant in breach_variant_keys:
            fingerprint = _record_fingerprint(record)
            if fingerprint in seen_duplicate_rows:
                continue
            seen_duplicate_rows.add(fingerprint)
            governing = str(
                record.get("governing_location")
                or record.get("governing_source")
                or "").strip().casefold()
            structured_proof = (
                record.get("structured_record_id")
                or record.get("structured_provenance")
                or record.get("governing_record_id"))
            if governing == "structured" and structured_proof:
                structured_beside_breach += 1
            else:
                duplicate_rows.append(record)
            # A structured row beside breach is real structured
            # evidence, never acquisition credit. An unmarked
            # duplicate is judged by the breach evaluator. Both
            # stay out of this acquisition census.
            continue
        unit_rows.append(record)
    # Deduplicate the one stream by field, event and unit. The
    # same record passed through slips and summary counts once.
    deduped = {}
    anonymous = []
    for record in unit_rows:
        field = _field_name(record.get("field")
                            or record.get("name"))
        record.pop("_xg_reader_proof", None)
        record.pop("_xg_claim_vetoed", None)
        unit = _unit_id(record, field)
        event_id = _event_id(record)
        if unit or event_id:
            key = (field, event_id, unit)
            old = deduped.get(key)
            if old is None:
                deduped[key] = record
            else:
                merged = dict(old)
                for name, value in record.items():
                    if merged.get(name) is None and value is not None:
                        merged[name] = value
                deduped[key] = merged
        else:
            anonymous.append(record)
    unit_rows = list(deduped.values()) + anonymous
    fields_with_units = {
        _field_name(r.get("field") or r.get("name"))
        for r in unit_rows}
    rows = list(unit_rows)
    claim_by_field = {}
    for claim in claims:
        field = _field_name(claim.get("field"))
        if field in fields_with_units:
            claim_by_field[field] = claim
        else:
            rows.append(claim)

    verdict_rows = _verdict_rows(verdicts)
    event_rows = _event_rows(events)
    verdict_by_id = {}
    for _v in verdict_rows:
        if _event_id(_v) and _event_id(_v) not in verdict_by_id:
            verdict_by_id[_event_id(_v)] = _v
    event_by_id = {}
    for _e in event_rows:
        if _event_id(_e) and _event_id(_e) not in event_by_id:
            event_by_id[_event_id(_e)] = _e
    slip_ids = _slip_event_ids(slips)
    fixture_total = len(verdict_rows) or len(event_rows)

    fields = {}
    for record in rows:
        field = _field_name(record.get("field")
                            or record.get("name"))
        denominator = _denominator(record, field)
        key = (field, denominator)
        rec = fields.setdefault(key, _new_field(field, denominator))
        record.pop("_xg_reader_proof", None)
        _v0 = verdict_by_id.get(_event_id(record))
        if field == "expected_goals" and _v0 is not None:
            record["_xg_reader_proof"] = bool(
                _xg_reader_consumed(_v0, record, field))
        if record.get("_summary_count") and field not in fields_with_units:
            rec["_aggregate_only"] = True
        if field in claim_by_field:
            rec["_summary_claim"] = claim_by_field[field]
        unit = _unit_id(record, field)
        if unit and not record.get("_summary_count"):
            rec["_units"].add((str(_event_id(record) or ""), unit))
        if record.get("denominator") is not None:
            rec["denominator"] = max(rec["denominator"],
                                     _count(record["denominator"]))
        for stage in STAGES:
            if stage == "affected_selections":
                value = record.get("affected_selection")
                if value is None:
                    value = record.get("affected_selections")
                if field == "expected_goals" and value and not \
                        record.get("_xg_reader_proof"):
                    value = 0
            elif stage == "consumed":
                value = record.get("consumed")
                if value is None and (record.get("consumed_verdict")
                                      or record.get(
                                          "consumed_arbiter")):
                    value = True
                _claim = value or record.get("consumed_verdict") \
                    or record.get("consumed_arbiter")
                if field == "expected_goals" and _claim:
                    # Writer claim alone never counts. Proof is a
                    # same-generation reader verdict or readback
                    # of the labelled side in the joined input.
                    _eid = _event_id(record)
                    _verdict = verdict_by_id.get(_eid)
                    _event = event_by_id.get(_eid) or {}
                    _pair = _event.get("xg") \
                        if isinstance(_event.get("xg"), dict) else {}
                    _team = str(record.get("team")
                                or record.get("unit_id")
                                or "").strip().lower()
                    _side = None
                    if _team and _team == str(
                            _event.get("home") or "").strip().lower():
                        _side = "home"
                    elif _team and _team == str(
                            _event.get("away") or "").strip().lower():
                        _side = "away"
                    _block = _pair.get(_side) if _side else None
                    _src = str((_block or {}).get("src")
                               or (_block or {}).get("source")
                               or "").lower() \
                        if isinstance(_block, dict) else ""
                    _readback = isinstance(_block, dict) and all(
                        isinstance(_block.get(k), (int, float))
                        and not isinstance(_block.get(k), bool)
                        and math.isfinite(_block[k])
                        and 0.05 <= _block[k] <= 4.5
                        for k in ("xgf", "xga")) and (
                        _src in ("backfill_xg", "gapfill",
                                 "backfill", "xg_gapfill")
                        or (_src == "google_ai"
                            and str(_block.get("kind") or "").lower()
                            == "proxy"
                            and isinstance(_block.get("weight"),
                                           (int, float))
                            and not isinstance(_block.get("weight"),
                                               bool)
                            and math.isfinite(_block["weight"])
                            and 0 < _block["weight"] <= 0.5
                            and _block.get("measured") is False))
                    _reader = _verdict is not None and \
                        _xg_reader_consumed(_verdict, record, field)
                    record["_xg_reader_proof"] = bool(_reader)
                    if record.get("_summary_count"):
                        _readback = _reader = False
                    if not (_readback or _reader):
                        value = 0
                        record["_xg_claim_vetoed"] = True
                        rec["_conflicts"].add(
                            "expected_goals_consumed_without_"
                            "readback_or_reader:%s" % (_eid or unit))
            else:
                value = record.get(stage)
            if value is not None:
                rec[stage] += _count(value)
        _proof_ok = not record.get("_xg_claim_vetoed")
        if _proof_ok:
            rec["consumed_verdict"] += _count(
                record.get("consumed_verdict"))
            rec["consumed_arbiter"] += _count(
                record.get("consumed_arbiter"))
        for name in ("identity_present", "card_rate_consumed",
                     "availability_consumed", "evidence_only"):
            rec[name] += _count(record.get(name))
        if record.get("still_missing") is not None:
            rec["still_missing"] += _count(record["still_missing"])
        # Lawful reasons, counted once per stopped unit.
        not_joined_reason = (
            record.get("lawful_not_joined_reason")
            or record.get("not_joined_reason"))
        not_joined_count = _reason_count(
            record, "lawful_not_joined_count",
            "not_joined_count")
        if not_joined_reason and _lawful_reason(not_joined_reason):
            count = not_joined_count
            if count is None:
                count = max(0, _count(record.get("accepted"))
                            - _count(record.get("joined_bucket")))
            rec["lawful_not_joined"] += count
            rec["still_missing_reasons"][str(not_joined_reason)] = \
                rec["still_missing_reasons"].get(
                    str(not_joined_reason), 0) + count
        not_consumed_reason = (
            record.get("lawful_not_consumed_reason")
            or record.get("not_consumed_reason")
            or record.get("evidence_only_reason"))
        not_consumed_count = _reason_count(
            record, "lawful_not_consumed_count",
            "not_consumed_count", "evidence_only_count")
        if not_consumed_reason and _lawful_reason(
                not_consumed_reason):
            count = not_consumed_count
            if count is None:
                count = max(0, _count(record.get("joined_bucket"))
                            - _count(record.get("consumed")))
            rec["lawful_not_consumed"] += count
            if "evidence_only" in str(not_consumed_reason):
                rec["evidence_only"] += count
            rec["still_missing_reasons"][str(not_consumed_reason)] = \
                rec["still_missing_reasons"].get(
                    str(not_consumed_reason), 0) + count
        reason = record.get("still_missing_reason") \
            or record.get("missing_reason")
        classified_reasons = set()
        classified_total = 0
        evidence, conflicts = _classified_evidence_all(record)
        for conflict in conflicts:
            if conflict not in rec["_conflicts"]:
                rec["_conflicts"].add(conflict)
                rec["still_missing_reasons"][conflict] = \
                    rec["still_missing_reasons"].get(
                        conflict, 0) + 1
        for kind, output_key in (
                ("quarantine", "lawful_quarantined"),
                ("unparsed", "unparsed_quarantined"),
                ("unavailable", "explicit_unavailable")):
            count, reason_counts = evidence[kind]
            if count:
                rec[output_key] += count
                classified_total += count
                for name, amount in reason_counts.items():
                    classified_reasons.add(name)
                    rec["still_missing_reasons"][name] = \
                        rec["still_missing_reasons"].get(
                            name, 0) + amount
        if not classified_total and reason \
                and _specific_reason(reason) and \
                _count(record.get("answered")) > \
                _count(record.get("accepted")):
            # One stopped unit record with one named reason.
            # Explicit unavailable and parser reasons keep
            # their own class instead of inflating quarantine.
            # An aggregate record with no unit identity can
            # evidence one unit from one reason string, or as
            # many as its explicit reason count binds. One
            # string never classifies a whole summary.
            stopped = max(
                0, _count(record.get("answered"))
                - _count(record.get("accepted")))
            bound = _reason_count(
                record, "still_missing_reason_count")
            if bound is not None:
                stopped = min(stopped, bound)
            elif not (unit or _event_id(record)):
                stopped = min(stopped, 1)
            if _named_reason(reason, "unavailable"):
                rec["explicit_unavailable"] += stopped
            elif _named_reason(reason, "unparsed"):
                rec["unparsed_quarantined"] += stopped
            elif _named_reason(reason, "quarantine") \
                    or _lawful_reason(reason):
                rec["lawful_quarantined"] += stopped
            else:
                stopped = 0
            if stopped:
                classified_reasons.add(str(reason).strip())
                rec["still_missing_reasons"][
                    str(reason).strip()] = \
                    rec["still_missing_reasons"].get(
                        str(reason).strip(), 0) + stopped
        if reason and reason not in (
                not_joined_reason, not_consumed_reason) \
                and str(reason).strip() not in classified_reasons \
                and not any(name in str(reason)
                            for name in classified_reasons):
            reason = str(reason).strip()
            count = _reason_count(record, "still_missing_reason_count")
            if count is None:
                count = _count(record.get("still_missing")) or 1
            rec["still_missing_reasons"][reason] = \
                rec["still_missing_reasons"].get(reason, 0) + count
        if _present(record.get("value")) and (
                record.get("consumed") or record.get(
                    "consumed_verdict") or record.get(
                        "consumed_arbiter")):
            rec["_values"].append(record["value"])
        if record.get("provenance"):
            rec["_provenance"].append({
                "field": field,
                "unit": unit,
                "provenance": record["provenance"],
            })

        # Join and consumption proof from board artefacts. Joined
        # needs a matching bucket value. Consumed needs an
        # explicit reader stamp or a matching reader value.
        # Attachment and identity presence prove neither.
        event_id = _event_id(record)
        accepted = _count(record.get("accepted")) > 0
        if not accepted or not event_id:
            continue
        event = event_by_id.get(event_id)
        verdict = verdict_by_id.get(event_id)
        if record.get("joined_bucket") is None and event is not None:
            bucket_value = _bucket_value(event, field)
            if _present(bucket_value) and (
                    not _present(record.get("value"))
                    or _same_value(bucket_value, record.get("value"))):
                rec["joined_bucket"] += 1
        if verdict is not None and field == "expected_goals":
            record["_xg_reader_proof"] = bool(
                record.get("_xg_reader_proof")
                or _xg_reader_consumed(verdict, record, field))
        consumed_here = bool(
            (record.get("consumed")
             or record.get("consumed_verdict")
             or record.get("consumed_arbiter"))
            and not record.get("_xg_claim_vetoed"))
        if verdict is not None and not consumed_here:
            verdict_value = _verdict_value(verdict, field)
            if _xg_reader_consumed(verdict, record, field) or (
                    field != "expected_goals"
                    and _explicit_consumed(verdict, field)) or (
                    field != "expected_goals" and
                    _present(verdict_value)
                    and _present(record.get("value"))
                    and _same_value(verdict_value,
                                    record.get("value"))):
                rec["consumed"] += 1
                rec["consumed_verdict"] += 1
                consumed_here = True
                if field == "referee":
                    rec["card_rate_consumed"] += 1
                if field == "injuries":
                    rec["availability_consumed"] += 1
                if _present(verdict_value):
                    rec["_values"].append(verdict_value)
                elif _present(record.get("value")):
                    rec["_values"].append(record.get("value"))
        if consumed_here and (
                field != "expected_goals"
                or record.get("_xg_reader_proof")) and \
                record.get("affected_selection") is None \
                and record.get("affected_selections") is None \
                and event_id in slip_ids:
            rec["affected_selections"] += 1

    alarms = []
    warnings = []
    out_fields = []
    for (field, denominator), rec in sorted(fields.items()):
        claim = rec.pop("_summary_claim")
        units = rec.pop("_units")
        conflicts = rec.pop("_conflicts")
        aggregate_only = rec.pop("_aggregate_only", False)
        rec["_aggregate_only"] = aggregate_only
        if claim is not None and claim.get("denominator") is not None:
            rec["denominator"] = max(
                rec["denominator"], _count(claim["denominator"]))
        if not rec["denominator"] and units:
            rec["denominator"] = len(units)
        claimed = any(rec[stage] for stage in STAGES) or \
            rec["gap_before"]
        rec["denominator_missing"] = bool(
            claimed and not rec["denominator"])
        if not rec["still_missing"] and rec["gap_before"]:
            rec["still_missing"] = max(
                0, rec["gap_before"] - rec["accepted"])
        values = rec.pop("_values")
        provenance = rec.pop("_provenance")
        if values:
            unique = {json.dumps(v, sort_keys=True, default=str)
                      for v in values}
            rec["unique_consumed_values"] = len(unique)
            rec["constant"] = len(values) > 1 and len(unique) == 1
        rec["provenance"] = provenance
        label = rec["label"]
        if claim is not None:
            # Collector records may name each stopped side while
            # the producer summary names each answered team.
            # Reason-backed summary classification can top the
            # record stream up to the answered unit count. It
            # never adds a second stream on top, and a bare
            # count with no reason evidence tops up nothing.
            evidence, claim_conflicts = \
                _classified_evidence_all(claim)
            for conflict in claim_conflicts:
                if conflict not in conflicts:
                    conflicts.add(conflict)
                    rec["still_missing_reasons"][conflict] = \
                        rec["still_missing_reasons"].get(
                            conflict, 0) + 1
            for kind, output_key in (
                    ("quarantine", "lawful_quarantined"),
                    ("unparsed", "unparsed_quarantined"),
                    ("unavailable", "explicit_unavailable")):
                count, reason_counts = evidence[kind]
                if count > rec[output_key]:
                    rec[output_key] = count
                    for name, amount in reason_counts.items():
                        rec["still_missing_reasons"][name] = max(
                            rec["still_missing_reasons"].get(
                                name, 0), amount)
        rec["classification_conflicts"] = len(conflicts)
        # Classified answered units cannot exceed the answered
        # units that were not accepted. Duplicate evidence for
        # one unit is capped here rather than hiding a defect
        # in another class.
        classifiable = max(0, rec["answered"] - rec["accepted"])
        for output_key in ("lawful_quarantined",
                           "unparsed_quarantined",
                           "explicit_unavailable"):
            rec[output_key] = min(rec[output_key], classifiable)
            classifiable -= rec[output_key]

        answered_not_accepted = max(
            0, rec["answered"] - rec["accepted"]
            - rec["lawful_quarantined"]
            - rec["unparsed_quarantined"]
            - rec["explicit_unavailable"])
        accepted_not_joined = max(
            0, rec["accepted"] - rec["joined_bucket"]
            - rec["lawful_not_joined"])
        joined_not_consumed = max(
            0, rec["joined_bucket"] - rec["consumed"]
            - rec["lawful_not_consumed"])
        rec["lawful_missing"] = (
            rec["lawful_quarantined"]
            + rec["unparsed_quarantined"]
            + rec["explicit_unavailable"]
            + rec["lawful_not_joined"]
            + rec["lawful_not_consumed"])
        rec["defect_missing"] = (
            answered_not_accepted + accepted_not_joined
            + joined_not_consumed)

        if claim is not None:
            mismatches = []
            for stage in ("queried", "answered", "parsed",
                          "accepted", "joined_bucket", "consumed"):
                claimed_value = claim.get(stage)
                if claimed_value is None:
                    continue
                # Joined and consumed proof is added by this
                # census from bucket values and verdict reader
                # stamps after the producer summary was written,
                # so records may lawfully exceed the claim there.
                # A claim above the record stream still alarms:
                # that is collector work the records cannot show.
                if stage in ("joined_bucket", "consumed"):
                    mismatch = _count(claimed_value) > rec[stage]
                else:
                    mismatch = _count(claimed_value) != rec[stage]
                if mismatch:
                    mismatches.append(
                        "%s summary %d against records %d"
                        % (stage, _count(claimed_value), rec[stage]))
            if mismatches:
                alarms.append({
                    "code": "aimode_summary_records_mismatch",
                    "field": field,
                    "message": (
                        "%s: summary counts do not reconcile to "
                        "the per-unit record stream (%s). The "
                        "record subset cannot hide collector "
                        "work." % (label, "; ".join(mismatches))),
                })
        if rec["denominator_missing"]:
            alarms.append({
                "code": "aimode_denominator_missing",
                "field": field,
                "message": (
                    "%s: counts are claimed with no explicit "
                    "denominator in %s. The census does not "
                    "invent one from verdicts, events or unique "
                    "team names." % (label, denominator)),
            })
        if rec["answered"] > 0 and rec["accepted"] > 0 and \
                rec["consumed"] == 0 and rec["defect_missing"]:
            alarms.append({
                "code": "aimode_answered_not_consumed",
                "field": field,
                "message": (
                    "%s: %d answer(s) received and %d accepted, "
                    "but analysis consumed 0. The backfill reached "
                    "the run and never reached a verdict or the "
                    "Arbiter." % (label, rec["answered"],
                                  rec["accepted"])),
            })
        elif accepted_not_joined:
            alarms.append({
                "code": "aimode_accepted_not_joined_defect"
                if rec["joined_bucket"] else
                "aimode_accepted_not_joined",
                "field": field,
                "message": (
                    "%s: %d accepted value(s) never joined the "
                    "analysis bucket with no named lawful reason, "
                    "so analysis could not consume them. Accepted "
                    "%d, joined %d, lawful missing %d, defect "
                    "missing %d." % (
                        label, accepted_not_joined, rec["accepted"],
                        rec["joined_bucket"],
                        rec["lawful_not_joined"],
                        accepted_not_joined)),
            })
        elif joined_not_consumed:
            alarms.append({
                "code": "aimode_joined_not_consumed_defect"
                if rec["consumed"] else
                "aimode_joined_not_consumed",
                "field": field,
                "message": (
                    "%s: %d joined value(s) were not consumed by "
                    "a reader with no named lawful reason. Joined "
                    "%d, consumed %d, lawful missing %d, defect "
                    "missing %d." % (
                        label, joined_not_consumed,
                        rec["joined_bucket"], rec["consumed"],
                        rec["lawful_not_consumed"],
                        joined_not_consumed)),
            })
        if answered_not_accepted:
            alarms.append({
                "code": "aimode_answered_not_accepted_defect",
                "field": field,
                "message": (
                    "%s: %d answered value(s) were not accepted "
                    "and carry no named lawful quarantine, "
                    "unparsed or explicit unavailable reason. "
                    "Answered %d, accepted %d, lawful quarantined "
                    "%d, unparsed quarantined %d, explicit "
                    "unavailable %d, defect missing %d." % (
                        label, answered_not_accepted,
                        rec["answered"], rec["accepted"],
                        rec["lawful_quarantined"],
                        rec["unparsed_quarantined"],
                        rec["explicit_unavailable"],
                        answered_not_accepted)),
            })
        if rec["classification_conflicts"]:
            alarms.append({
                "code": "aimode_classification_conflict",
                "field": field,
                "message": (
                    "%s: %d answered unit(s) carry two "
                    "classification classes at once (%s). Each "
                    "unit counts once and the duplicate "
                    "membership is a defect in the producer "
                    "record, never cover for another unit."
                    % (label, rec["classification_conflicts"],
                       "; ".join(sorted(conflicts)))),
            })
        if rec["constant"]:
            alarms.append({
                "code": "aimode_consumed_constant",
                "field": field,
                "message": (
                    "%s: every consumed value is identical "
                    "across %d unit(s). A constant is a prior "
                    "wearing team data clothes, not per-fixture "
                    "signal." % (label, rec["consumed"])),
            })
        if rec["gap_before"] and not rec["queried"] \
                and not rec["answered"]:
            warnings.append({
                "code": "aimode_gap_not_queried",
                "field": field,
                "message": (
                    "%s: gap on %d of %d %s and no query "
                    "recorded." % (label, rec["gap_before"],
                                   rec["denominator"],
                                   rec["denominator_type"])),
            })
        out_fields.append(rec)

    lawful_fields = [f for f in out_fields
                     if not f.pop("_aggregate_only", False)]
    lawful_counts = {
        stage: sum(f[stage] for f in lawful_fields)
        for stage in ("parsed", "accepted", "joined_bucket",
                      "consumed")}
    breach_evaluation = evaluate_aimode_entry_breach(
        breach_records=breach_rows,
        summary=summary,
        duplicate_records=duplicate_rows,
        structured_beside_breach=structured_beside_breach,
        consumed_count=lawful_counts["consumed"],
        aggregate_claims=claims,
        lawful_counts=lawful_counts)
    if breach_evaluation["breach_count"]:
        alarms.append({
            "code": "aimode_entry_breach_no_credit",
            "field": "expected_goals",
            "message": (
                "Entry breach cohort %d received no parsed, "
                "accepted, joined, consumed, affected, requery, "
                "or exact unavailable credit. Consumed %d is "
                "printed beside breach and never netted. "
                "closes Issue 5 false; ship permission false."
                % (breach_evaluation["breach_count"],
                   breach_evaluation["consumed_count"])),
        })
    for finding in breach_evaluation["findings"]:
        alarms.append({
            "code": "aimode_entry_breach_evaluation_failed",
            "field": "expected_goals",
            "message": "%s: %s" % (finding["code"],
                                   finding["message"]),
        })

    _xg_reconcile = None
    try:
        from aimode_xg import reconcile_xg_counts
        def _name(row):
            return str(row.get("fixture") or row.get("name")
                       or row.get("eventId")
                       or row.get("event_id") or "")
        def _fd_sources(row, keys):
            out = set()
            for key in keys:
                for part in str(row.get(key) or "").lower(
                        ).split("+"):
                    if part in ("football-data", "football_data",
                                "fd_xg_season", "backfill_xg"):
                        out.add(part)
            return out
        _vnames = [_name(v) for v in verdict_rows
                   if _fd_sources(v, ("xg_src", "xg_source",
                                      "xg_home_source",
                                      "xg_away_source"))]
        def _oracle_fd(event):
            pair = event.get("oracle_xg")
            if not isinstance(pair, dict):
                return False
            sides = [pair.get("home"), pair.get("away")]
            if not any(isinstance(x, dict) for x in sides):
                return bool(_fd_sources(pair, ("src", "source")))
            return any(isinstance(x, dict) and _fd_sources(
                x, ("src", "source")) for x in sides)
        _onames = [_name(e) for e in event_rows if _oracle_fd(e)]
        _vnames = [n for n in _vnames if n]
        _onames = [n for n in _onames if n]
        if _vnames or _onames:
            _xg_reconcile = reconcile_xg_counts(
                _vnames, _onames,
                [n for n in _vnames if n not in _onames])
    except Exception as _err:
        alarms.append({
            "code": "xg_count_reconcile_failed",
            "field": "expected_goals",
            "message": str(_err)})
    return {
        "xg_reconcile": _xg_reconcile,
        "fields": out_fields,
        "alarms": alarms,
        "warnings": warnings,
        "passed": not alarms,
        "fixtures": fixture_total,
        "teams": sum(f["denominator"] for f in out_fields
                     if f["denominator_type"] == "teams"),
        "breach_evaluation": breach_evaluation,
        "breach_block": format_aimode_entry_breach_block({
            "fields": out_fields,
            "breach_evaluation": breach_evaluation,
        }),
    }


def _field_line(rec):
    reasons = rec.get("still_missing_reasons") or {}
    reason_text = ""
    if reasons:
        reason_text = " Still missing because " + "; ".join(
            "%s (%d)" % (reason, count)
            for reason, count in sorted(reasons.items())) + "."
    return (
        "%s: gap before %d of %d %s, queried %d, answered %d, "
        "parsed %d, accepted %d, joined bucket %d, consumed by "
        "analysis %d (verdict %d, Arbiter %d), affected "
        "selections %d, still missing %d, lawful quarantined %d, "
        "unparsed quarantined %d, explicit unavailable %d, "
        "lawful missing %d, defect missing %d.%s"
        % (rec["label"], rec["gap_before"], rec["denominator"],
           rec["denominator_type"], rec["queried"],
           rec["answered"], rec["parsed"], rec["accepted"],
           rec["joined_bucket"], rec["consumed"],
           rec["consumed_verdict"], rec["consumed_arbiter"],
           rec["affected_selections"], rec["still_missing"],
           rec.get("lawful_quarantined", 0),
           rec.get("unparsed_quarantined", 0),
           rec.get("explicit_unavailable", 0),
           rec.get("lawful_missing", 0),
           rec.get("defect_missing", 0), reason_text))


def format_aimode_consumption_census(census):
    """Plain lines for the board face, checklist and release gate.

    No source tag and no confidence wording rides on these lines.
    Provenance is rendered separately as an audit appendix.
    """
    if _malformed_top_level(census, kinds=(dict,)):
        return (["AI Mode backfill census: no backfill record in "
                 "this run, so no consumption count is claimed."]
                + _malformed_census_lines())
    census = census or {}
    fields = census.get("fields") or []
    if not fields:
        return (["AI Mode backfill census: no backfill record in "
                 "this run, so no consumption count is claimed."]
                + format_aimode_entry_breach_block(census))
    lines = ["AI Mode backfill census. Counts prove consumption, "
             "not attachment. Accepted values are used as data."]
    lines.extend(_field_line(rec) for rec in fields)
    lines.extend(format_aimode_entry_breach_block(census))
    for entry in census.get("alarms") or []:
        lines.append("FUNNEL ALARM " + entry["code"] + ": "
                     + entry["message"])
    for entry in census.get("warnings") or []:
        lines.append("Backfill warning " + entry["code"] + ": "
                     + entry["message"])
    if not census.get("alarms"):
        lines.append("AI Mode backfill census: no funnel alarm.")
    return lines


def render_aimode_consumption_html(census):
    """Responsive report table. The wrapper scrolls sideways on a
    phone instead of pushing the page wide, and every count keeps
    its denominator in the same row."""
    if _malformed_top_level(census, kinds=(dict,)):
        return ("<p>AI Mode backfill census: no backfill record "
                "in this run, so no consumption count is "
                "claimed.</p>" + "".join(
                    "<p>%s</p>" % html.escape(line)
                    for line in _malformed_census_lines()))
    census = census or {}
    fields = census.get("fields") or []
    breach_block = "".join(
        "<p>%s</p>" % html.escape(line)
        for line in format_aimode_entry_breach_block(census))
    if not fields:
        return ("<p>AI Mode backfill census: no backfill record "
                "in this run, so no consumption count is "
                "claimed.</p>" + breach_block)
    head = "".join(
        "<th scope='col' style='padding:4px 8px;text-align:left'>%s</th>" % html.escape(name)
        for name in (
            "Field", "Gap before", "Queried", "Answered",
            "Parsed", "Accepted", "Joined bucket",
            "Consumed by analysis", "Affected selections",
            "Still missing"))
    rows = []
    for rec in fields:
        reasons = rec.get("still_missing_reasons") or {}
        missing = str(rec["still_missing"])
        if reasons:
            missing = (
                missing
                + " <details><summary>reasons</summary>"
                + html.escape("; ".join(
                    "%s: %d" % (reason, count)
                    for reason, count in sorted(reasons.items())))
                + "</details>")
        cells = [
            "%s (of %d %s)" % (rec["label"], rec["denominator"],
                                rec["denominator_type"]),
            rec["gap_before"], rec["queried"], rec["answered"],
            rec["parsed"], rec["accepted"], rec["joined_bucket"],
            "%d (verdict %d, Arbiter %d)" % (
                rec["consumed"], rec["consumed_verdict"],
                rec["consumed_arbiter"]),
            rec["affected_selections"], missing,
        ]
        rows.append("<tr>" + "".join(
            "<td style='padding:4px 8px;vertical-align:top'>%s</td>"
            % (cell if index == len(cells) - 1
               else html.escape(str(cell)))
            for index, cell in enumerate(cells)) + "</tr>")
    alarms = "".join(
        "<p><strong>Funnel alarm:</strong> %s</p>"
        % html.escape(entry["message"])
        for entry in census.get("alarms") or [])
    warnings = "".join(
        "<p>Backfill warning: %s</p>" % html.escape(entry["message"])
        for entry in census.get("warnings") or [])
    return (
        "<p>AI Mode backfill census. Counts prove consumption, "
        "not attachment. Accepted values are used as data, with "
        "no source tag and no confidence penalty on the board "
        "face.</p>"
        "<p>Backfill chain per field, with fixture and team "
        "denominators. The table scrolls sideways inside its "
        "box on a phone.</p>"
        "<div style='overflow-x:auto;max-width:100%'>"
        "<table style='border-collapse:collapse;min-width:720px;"
        "width:100%;font-size:0.9em'>"
        "<thead><tr>" + head + "</tr></thead>"
        "<tbody>" + "".join(rows) + "</tbody></table></div>"
        + breach_block + alarms + warnings)


def render_provenance_appendix_html(census):
    """Audit appendix only. Query and cache provenance lives here,
    never on the board face beside a selection."""
    if _malformed_top_level(census, kinds=(dict,)):
        return "".join(
            "<p>%s</p>" % html.escape(line)
            for line in _malformed_census_lines())
    entries = []
    for rec in (census or {}).get("fields") or []:
        for item in rec.get("provenance") or []:
            entries.append(item)
    if not entries:
        return ""
    rows = []
    for item in entries:
        provenance = item.get("provenance")
        text = provenance if isinstance(provenance, str) else \
            json.dumps(provenance, sort_keys=True, default=str)
        rows.append(
            "<li>%s, unit %s: %s</li>" % (
                html.escape(str(item.get("field") or "")),
                html.escape(str(item.get("unit") or "not recorded")),
                html.escape(text)))
    return (
        "<details><summary>Backfill provenance appendix "
        "(audit only)</summary><ul>" + "".join(rows)
        + "</ul></details>")
