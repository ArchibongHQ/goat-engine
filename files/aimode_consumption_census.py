#!/usr/bin/env python3
"""AI Mode backfill consumption census (24 Dec 2026).

Peter rule: accepted backfill data is used as data. It carries no
source tag and no confidence penalty in analysis, slips or the
board face. Provenance stays in the audit appendix only, so a value
can still be traced to its query and cache record.

This census proves the chain per field instead of counting blocks
that were merely attached:

    gap before -> queried -> answered -> parsed -> accepted ->
    joined into the analysis bucket -> consumed by a verdict or
    the Arbiter -> present on an affected selection

Attachment never counts as joined or consumed. Joined needs an
explicit joined stamp or a matching non-empty bucket value.
Consumed needs an explicit consumption stamp, a matching verdict
value, or Arbiter evidence naming the field. Affected selections
need the consumed fixture to appear on a slip leg, or an explicit
affected stamp.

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
import html
import json

__all__ = [
    "build_aimode_consumption_census",
    "format_aimode_consumption_census",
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
# the field and denominator this census prints.
_SUMMARY_FIELDS = {
    "aimode_xg_teams": ("expected_goals", "teams"),
    "aimode_referee": ("referee", "fixtures"),
    "aimode_injuries": ("injuries", "fixtures"),
    "aimode_stats": ("recent_results", "fixtures"),
}

_ABSENT = (None, "", "none", "unknown", "not publicly available")


def _count(value):
    if value is True:
        return 1
    if value is False or value is None:
        return 0
    if isinstance(value, (int, float)):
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
        "aimode_xg": "expected_goals",
        "aimode_xg_teams": "expected_goals",
        "xg_teams": "expected_goals",
        "aimode_referee": "referee",
        "aimode_injuries": "injuries",
        "aimode_stats": "recent_results",
        "recent_form": "recent_results",
        "form": "recent_results",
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


def _summary_records(summary):
    """Stage records from a google_ai_mode.json summary.

    Only counts the summary actually records are carried. A count
    the summary does not record stays unrecorded, never invented
    as zero proof of consumption.
    """
    if not isinstance(summary, dict):
        return []
    rows = []
    explicit = summary.get("consumption_records") \
        or summary.get("records")
    rows.extend(_records_from_input(explicit))
    if rows:
        # Explicit per-unit records are the census. Summary counts
        # beside them would double-count every stage.
        return rows
    census = summary.get("census") or {}
    detailed = set()
    if isinstance(summary.get("xg"), dict) and summary["xg"]:
        detailed.add("aimode_xg_teams")
    if isinstance(summary.get("stats"), dict) and summary["stats"]:
        detailed.add("aimode_stats")
    if isinstance(census, dict):
        for key, rec in census.items():
            if key not in _SUMMARY_FIELDS or key in detailed \
                    or not isinstance(rec, dict):
                continue
            field, denominator = _SUMMARY_FIELDS[key]
            present = _count(rec.get("present"))
            rows.append({
                "field": field,
                "denominator_type": denominator,
                "denominator": _count(rec.get("of")),
                "gap_before": _count(rec.get("gap_before")
                                     or rec.get("residual")
                                     or rec.get("of")),
                "queried": rec.get("queried"),
                "answered": rec.get("answered"),
                "parsed": rec.get("parsed"),
                "accepted": rec.get("accepted", present),
                "joined_bucket": rec.get("joined_bucket",
                                         rec.get("joined")),
                "consumed": rec.get("consumed"),
                "still_missing": _count(rec.get("absent")),
                "still_missing_reason": rec.get(
                    "still_missing_reason"),
                "provenance": rec.get("provenance"),
                "_summary_count": True,
            })
    stats = summary.get("stats") or {}
    if isinstance(stats, dict) and stats:
        rows.append({
            "field": "recent_results",
            "denominator_type": "fixtures",
            "denominator": _count(stats.get("gap_fixtures")),
            "gap_before": _count(stats.get("gap_fixtures")),
            "queried": stats.get("queried"),
            "answered": stats.get("answered"),
            "parsed": stats.get("parsed"),
            "accepted": stats.get("ok"),
            "joined_bucket": (summary.get("stats_applied")
                              or {}).get("filled"),
            "consumed": stats.get("consumed"),
            "still_missing_reason": (
                "answer blocked by captcha on this egress"
                if stats.get("blocked") else None),
            "_summary_count": True,
        })
    xg = summary.get("xg") or {}
    if isinstance(xg, dict) and xg:
        rows.append({
            "field": "expected_goals",
            "denominator_type": "teams",
            "denominator": _count(xg.get("teams")),
            "gap_before": _count(xg.get("residual")
                                 or xg.get("teams")),
            "queried": xg.get("queried"),
            "answered": xg.get("answered"),
            "parsed": xg.get("parsed"),
            "accepted": xg.get("accepted", xg.get("filled")),
            "joined_bucket": xg.get("joined_bucket",
                                  xg.get("joined")),
            "consumed": xg.get("consumed"),
            "still_missing_reason": (
                "answer blocked by captcha on this egress"
                if xg.get("blocked") else None),
            "_summary_count": True,
        })
    return rows


def _verdict_rows(verdicts):
    if isinstance(verdicts, dict):
        verdicts = verdicts.get("verdicts") or []
    return [v for v in (verdicts or []) if isinstance(v, dict)]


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


def _verdict_value(verdict, field):
    if field == "expected_goals":
        split = verdict.get("expected_goals_split") or {}
        if isinstance(split, dict) and split.get("kind") not in (
                None, "none") and split.get("total") is not None:
            return split.get("total")
        return verdict.get("xg_total") or verdict.get("combined_xg")
    if field == "referee":
        referee = verdict.get("referee")
        if isinstance(referee, dict):
            return referee.get("name") or referee.get(
                "cards_per_match")
        return referee
    if field == "injuries":
        for key in ("injuries", "live_injuries", "availability"):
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
        "unique_consumed_values": None,
        "constant": False,
        "_units": set(),
        "_values": [],
        "_provenance": [],
    }


def build_aimode_consumption_census(records=None, verdicts=None,
                                    events=None, slips=None,
                                    summary=None):
    """Build the per-field consumption census.

    Denominators come from the records when they carry them, else
    from the verdict and event rows: fixtures for fixture fields,
    teams for team fields. A stage count is never raised to match
    a later stage. If answered is positive and consumed is zero,
    that is a funnel alarm, not a data gap.
    """
    rows = _records_from_input(records) + _summary_records(summary)
    verdict_rows = _verdict_rows(verdicts)
    event_rows = _event_rows(events)
    verdict_by_id = {_event_id(v): v for v in verdict_rows
                     if _event_id(v)}
    event_by_id = {_event_id(e): e for e in event_rows
                   if _event_id(e)}
    slip_ids = _slip_event_ids(slips)
    fixture_total = len(verdict_rows) or len(event_rows)
    team_total = 0
    teams = set()
    for row in verdict_rows + event_rows:
        for side in ("home", "away"):
            if row.get(side):
                teams.add(str(row[side]))
    team_total = len(teams) or (fixture_total * 2)

    fields = {}
    for record in rows:
        field = _field_name(record.get("field")
                            or record.get("name"))
        denominator = _denominator(record, field)
        key = (field, denominator)
        rec = fields.setdefault(key, _new_field(field, denominator))
        unit = _unit_id(record, field)
        if unit:
            rec["_units"].add(unit)
        if record.get("denominator") is not None:
            rec["denominator"] = max(rec["denominator"],
                                     _count(record["denominator"]))
        for stage in STAGES:
            if stage == "affected_selections":
                value = record.get("affected_selection")
                if value is None:
                    value = record.get("affected_selections")
            elif stage == "consumed":
                value = record.get("consumed")
                if value is None and (record.get("consumed_verdict")
                                      or record.get(
                                          "consumed_arbiter")):
                    value = True
            else:
                value = record.get(stage)
            if value is not None:
                rec[stage] += _count(value)
        rec["consumed_verdict"] += _count(
            record.get("consumed_verdict"))
        rec["consumed_arbiter"] += _count(
            record.get("consumed_arbiter"))
        if record.get("still_missing") is not None:
            rec["still_missing"] += _count(record["still_missing"])
        reason = record.get("still_missing_reason") \
            or record.get("missing_reason")
        if reason:
            reason = str(reason).strip()
            rec["still_missing_reasons"][reason] = \
                rec["still_missing_reasons"].get(reason, 0) + max(
                    1, _count(record.get("still_missing")))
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

        # Join and consumption proof from the board artefacts.
        # Only for accepted units, and only on a matching value or
        # an explicit stamp. Attachment alone proves nothing.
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
        consumed_here = bool(record.get("consumed")
                             or record.get("consumed_verdict")
                             or record.get("consumed_arbiter"))
        if verdict is not None and not consumed_here:
            verdict_value = _verdict_value(verdict, field)
            if _explicit_consumed(verdict, field) or (
                    _present(verdict_value)
                    and _present(record.get("value"))
                    and _same_value(verdict_value,
                                    record.get("value"))):
                rec["consumed"] += 1
                rec["consumed_verdict"] += 1
                consumed_here = True
                if _present(verdict_value):
                    rec["_values"].append(verdict_value)
        if consumed_here and record.get("affected_selection") is None \
                and record.get("affected_selections") is None \
                and event_id in slip_ids:
            rec["affected_selections"] += 1

    alarms = []
    warnings = []
    out_fields = []
    for (field, denominator), rec in sorted(fields.items()):
        if not rec["denominator"]:
            if rec["_units"]:
                rec["denominator"] = len(rec["_units"])
            elif denominator == "teams":
                rec["denominator"] = team_total
            elif denominator == "sides":
                rec["denominator"] = fixture_total * 2
            else:
                rec["denominator"] = fixture_total
        if not rec["still_missing"] and rec["gap_before"]:
            rec["still_missing"] = max(
                0, rec["gap_before"] - rec["accepted"])
        values = rec.pop("_values")
        rec.pop("_units")
        provenance = rec.pop("_provenance")
        if values:
            unique = {json.dumps(v, sort_keys=True, default=str)
                      for v in values}
            rec["unique_consumed_values"] = len(unique)
            rec["constant"] = len(values) > 1 and len(unique) == 1
        rec["provenance"] = provenance
        label = rec["label"]
        if rec["answered"] > 0 and rec["accepted"] > 0 and \
                rec["consumed"] == 0:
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
        elif rec["accepted"] > 0 and rec["joined_bucket"] == 0:
            alarms.append({
                "code": "aimode_accepted_not_joined",
                "field": field,
                "message": (
                    "%s: %d accepted value(s) never joined the "
                    "analysis bucket, so analysis could not "
                    "consume them." % (label, rec["accepted"])),
            })
        elif rec["joined_bucket"] > 0 and rec["consumed"] == 0:
            alarms.append({
                "code": "aimode_joined_not_consumed",
                "field": field,
                "message": (
                    "%s: %d value(s) joined the bucket and "
                    "analysis consumed 0." % (
                        label, rec["joined_bucket"])),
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

    return {
        "fields": out_fields,
        "alarms": alarms,
        "warnings": warnings,
        "passed": not alarms,
        "fixtures": fixture_total,
        "teams": team_total,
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
        "selections %d, still missing %d.%s"
        % (rec["label"], rec["gap_before"], rec["denominator"],
           rec["denominator_type"], rec["queried"],
           rec["answered"], rec["parsed"], rec["accepted"],
           rec["joined_bucket"], rec["consumed"],
           rec["consumed_verdict"], rec["consumed_arbiter"],
           rec["affected_selections"], rec["still_missing"],
           reason_text))


def format_aimode_consumption_census(census):
    """Plain lines for the board face, checklist and release gate.

    No source tag and no confidence wording rides on these lines.
    Provenance is rendered separately as an audit appendix.
    """
    census = census or {}
    fields = census.get("fields") or []
    if not fields:
        return ["AI Mode backfill census: no backfill record in "
                "this run, so no consumption count is claimed."]
    lines = ["AI Mode backfill census. Counts prove consumption, "
             "not attachment. Accepted values are used as data."]
    lines.extend(_field_line(rec) for rec in fields)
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
    census = census or {}
    fields = census.get("fields") or []
    if not fields:
        return ("<p>AI Mode backfill census: no backfill record "
                "in this run, so no consumption count is "
                "claimed.</p>")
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
            missing += " (" + "; ".join(
                "%s: %d" % (reason, count)
                for reason, count in sorted(reasons.items())) + ")"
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
            "<td style='padding:4px 8px;vertical-align:top'>%s</td>" % html.escape(str(cell))
            for cell in cells) + "</tr>")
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
        + alarms + warnings)


def render_provenance_appendix_html(census):
    """Audit appendix only. Query and cache provenance lives here,
    never on the board face beside a selection."""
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
