"""LLM reader — frozen per-leg evidence blocks.

The evidence block is the ONLY thing the model sees about a leg
(besides the fixed system prompt). It is built deterministically from
the pipeline's own artifacts — verdicts, slips, the enrichment
record, and the deterministic P2 outcome — and frozen before the
model call, so the grounding check can verify every citation
against it.

Line ids are stable per section:
  [V*] the verdict — the analysis's own claims (market, odds,
       confidence, rationale). A veto may never rest ONLY on V lines.
  [P*] the deterministic P2 re-derivation (AGREE / MISMATCH /
       UNVERIFIABLE, p_mm, ev_mm, D1–D12 check statuses).
  [E*] the enrichment record and the rule-16 preview trail.
  [S*] slip membership (which slips, rank, combined odds).

The first line of the block is a structured header:
  LEG: sr:match:<digits> | FIXTURE: <home> v <away> |
  LEAGUE: ... | ODDS: 1.50 | KICKOFF: ...
so a model (or the grounded FakeModel) can copy fixture and odds
verbatim without regexing team names — accents and digits in team
names break naive patterns.

Missing data is rendered as "not recorded" / "Not publicly
available" — never invented, never defaulted to a number. A
verdict field is evidence ABOUT the analysis; it is never evidence
FOR the reader's judgement (design §3.1 — the same rule the
verifier applies to itself).

The enrichment record's real shape (early 2 Dec board, verified
1 Dec 2026): top-level ``non_goal_rates`` (last-5 match statistics
with per-match ``corners_for``/``corners_against`` etc.),
``goal_timing`` / ``goal_timing_halves``, ``distill_additions``,
``sources_used``, and a nested ``enrichment`` dict of sections
(``match_performance``, ``attacking``, ``defensive``, ``elo``,
``match_context``, ``referee``, ``squad_availability``,
``tactical``, ``betting_market``) whose leaves are
``{value, source, retrieved_at, status}`` records. The summariser
walks THAT shape. Top-level ``h2h``/``last5``/``xg``/``elo``/
``referee``/``weather`` keys do not exist on real records, but a
tolerant fallback still renders them when a record does carry them
(synthetic legs in the test suite).
"""
from __future__ import annotations

import json

MAX_RATIONALE_CHARS = 1200

# Cap on enrichment lines per leg: the block must stay small enough
# to send ~180 times per board without drowning the model.
_MAX_ENRICHMENT_LINES = 16


def _no_dup_object(pairs):
    """object_pairs_hook: duplicate JSON keys are a validation
    failure, not a last-wins silent overwrite."""
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON key %r" % key)
        obj[key] = value
    return obj


def load_json(path, what):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh, object_pairs_hook=_no_dup_object)
    return data


def verdict_list(data):
    """Tolerate a bare list or a {"verdicts": [...]} wrapper."""
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        inner = data.get("verdicts")
        if isinstance(inner, list):
            return [x for x in inner if isinstance(x, dict)]
    raise ValueError("verdicts file has no verdict list")


def slip_legs_by_name(data):
    """Tolerate the real slips shapes.

    Returns {slip_name: [leg, ...]}. Accepts {"slips": [{"name",
    "legs": [...]}]}, {"categories": {name: [legs]}}, and a bare
    {name: [legs]} mapping.
    """
    out = {}
    if isinstance(data, dict) and isinstance(data.get("slips"), list):
        for slip in data["slips"]:
            if not isinstance(slip, dict):
                continue
            name = slip.get("name") or slip.get("category") or slip.get("display_name")
            legs = slip.get("legs")
            if name and isinstance(legs, list):
                out[name] = [x for x in legs if isinstance(x, dict)]
        return out
    if isinstance(data, dict) and isinstance(data.get("categories"), dict):
        for name, legs in data["categories"].items():
            if isinstance(legs, list):
                out[name] = [x for x in legs if isinstance(x, dict)]
        return out
    if isinstance(data, dict):
        for name, legs in data.items():
            if isinstance(legs, list):
                out[name] = [x for x in legs if isinstance(x, dict)]
        return out
    raise ValueError("slips file has no slip mapping")


def p2_outcomes_by_id(data):
    """Tolerate the C1 verdict file ({"results": [...]}) and the
    verify report ({"legs": [...]}) — keyed by eventId."""
    out = {}
    items = None
    if isinstance(data, dict):
        items = data.get("results") or data.get("legs")
    elif isinstance(data, list):
        items = data
    if not isinstance(items, list):
        return out
    for item in items:
        if isinstance(item, dict) and item.get("eventId"):
            out[item["eventId"]] = item
    return out


def team_names_from_verdicts(verdicts):
    names = set()
    for v in verdicts:
        for key in ("home", "away"):
            name = v.get(key)
            if isinstance(name, str) and name.strip():
                names.add(name.strip())
    return names


def _fmt(value, suffix=""):
    if value is None:
        return "not recorded"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return "%.2f%s" % (value, suffix)
    return "%s%s" % (value, suffix)


def _leaf(record):
    """A {value, source, retrieved_at, status} leaf -> (value, status).

    Returns (None, None) for anything that is not such a leaf."""
    if not isinstance(record, dict) or "value" not in record:
        return None, None
    return record.get("value"), record.get("status")


def _leaf_str(record, label):
    """'label: value (status)' or 'label: Not publicly available'."""
    value, status = _leaf(record)
    if value is None:
        return "%s: Not publicly available" % label
    if status:
        return "%s: %s (%s)" % (label, _fmt(value), status)
    return "%s: %s" % (label, _fmt(value))


def _side_line(section, side, fields):
    """One compact line for a home/away section.

    ``fields`` is a list of (key, label). Fields whose value is None
    are omitted; if every field is None the line says so once."""
    if not isinstance(section, dict):
        return None
    parts = []
    for key, label in fields:
        value, _status = _leaf(section.get(key))
        if value is not None:
            parts.append("%s %s" % (label, _fmt(value)))
    if not parts:
        return None
    return "%s: %s" % (side, ", ".join(parts))


def _summarise_enrichment(record):
    """Render the enrichment record (real shape, see module docstring).

    No number is computed here — the reader judges the analysis's
    numbers, it does not re-derive them (that is P2's job). A family
    is rendered "Not publicly available" ONLY when it is absent from
    both the top level and the nested ``enrichment`` dict."""
    if not isinstance(record, dict):
        return ["Enrichment record not recorded for this fixture."]
    lines = []

    sources = record.get("sources_used")
    if isinstance(sources, list) and sources:
        lines.append("sources used: %s" % ", ".join(str(s) for s in sources))

    # --- Last-5 non-goal rates (the corners/cards/shots source) ---
    rates = record.get("non_goal_rates")
    if isinstance(rates, dict):
        status = rates.get("status")
        if isinstance(status, str) and status.strip():
            lines.append("last-5 non-goal rates: %s" % status)
        source = rates.get("source")
        for side in ("home", "away"):
            side_data = rates.get(side)
            if not isinstance(side_data, dict):
                continue
            considered = side_data.get("matches_considered")
            with_data = side_data.get("matches_with_data")
            per_match = side_data.get("per_match")
            if isinstance(per_match, list) and per_match:
                corners_for = [m.get("corners_for") for m in per_match
                               if isinstance(m, dict)]
                corners_against = [m.get("corners_against") for m in per_match
                                   if isinstance(m, dict)]
                lines.append(
                    "last-5 %s: matches %s/%s, corners for [%s], "
                    "corners against [%s]" % (
                        side, _fmt(with_data), _fmt(considered),
                        ", ".join(_fmt(v) for v in corners_for),
                        ", ".join(_fmt(v) for v in corners_against)))
            elif considered is not None or with_data is not None:
                lines.append("last-5 %s: matches %s/%s, no per-match data"
                             % (side, _fmt(with_data), _fmt(considered)))
        if source:
            lines.append("last-5 source: %s" % source)

    # --- Goal timing ---
    timing = record.get("goal_timing")
    if isinstance(timing, dict):
        status = timing.get("status")
        if isinstance(status, str) and status.strip():
            lines.append("goal timing: %s" % status)
        elif timing.get("home") is not None or timing.get("away") is not None:
            lines.append("goal timing: recorded (see halves split)")
        source = timing.get("source")
        if source:
            lines.append("goal timing source: %s" % source)
    halves = record.get("goal_timing_halves")
    if isinstance(halves, dict):
        for side in ("home", "away"):
            side_data = halves.get(side)
            if not isinstance(side_data, dict):
                continue
            lines.append(
                "goal timing halves %s: matches %s, avg 1h goals for %s, "
                "avg 2h goals for %s, avg 1h goals against %s, "
                "avg 2h goals against %s (%s)" % (
                    side, _fmt(side_data.get("matches")),
                    _fmt(side_data.get("avg_1h_goals_for")),
                    _fmt(side_data.get("avg_2h_goals_for")),
                    _fmt(side_data.get("avg_1h_goals_against")),
                    _fmt(side_data.get("avg_2h_goals_against")),
                    side_data.get("status") or "not recorded"))

    # --- Nested enrichment sections (the real record's shape) ---
    nested = record.get("enrichment")
    if isinstance(nested, dict):
        perf = nested.get("match_performance")
        if isinstance(perf, dict):
            fields = [
                ("ppg", "ppg"), ("league_position", "pos"),
                ("points", "pts"), ("form_last5", "form"),
                ("rest_days", "rest"), ("over25_pct", "over25%"),
                ("over15_pct", "over15%"), ("over35_pct", "over35%"),
                ("clean_sheet_pct", "clean%"),
                ("failed_to_score_pct_last10", "failed-to-score%"),
            ]
            for side in ("home", "away"):
                line = _side_line(perf.get(side), side, fields)
                if line:
                    lines.append("season %s" % line)
                else:
                    lines.append("season %s: no verified season-table data"
                                 % side)
            h2h = perf.get("h2h")
            if isinstance(h2h, dict):
                value, status = _leaf(h2h)
                if isinstance(value, dict):
                    lines.append(
                        "h2h: %s meetings, %s-%s-%s (home-draw-away), "
                        "avg goals %s (%s)" % (
                            _fmt(value.get("meetings")),
                            _fmt(value.get("home_wins")),
                            _fmt(value.get("draws")),
                            _fmt(value.get("away_wins")),
                            _fmt(value.get("avg_goals")),
                            status or "not recorded"))
                elif value is None:
                    lines.append("h2h: Not publicly available")
        attacking = nested.get("attacking")
        if isinstance(attacking, dict):
            for side in ("home", "away"):
                side_data = attacking.get(side)
                if isinstance(side_data, dict):
                    lines.append(_leaf_str(side_data.get("xg"),
                                           "%s xg" % side))
        elo = nested.get("elo")
        if isinstance(elo, dict):
            for side in ("home", "away"):
                side_data = elo.get(side)
                if isinstance(side_data, dict):
                    lines.append(_leaf_str(side_data, "%s elo" % side))
                elif side_data is not None:
                    lines.append("%s elo: %s" % (side, _fmt(side_data)))
        referee = nested.get("referee")
        if isinstance(referee, dict):
            lines.append(_leaf_str(referee.get("referee"), "referee"))
        context = nested.get("match_context")
        if isinstance(context, dict):
            weather = context.get("weather")
            if isinstance(weather, dict):
                lines.append(_leaf_str(weather, "weather"))
            elif weather is not None:
                lines.append("weather: %s" % _fmt(weather))
            venue = context.get("venue")
            if venue is not None:
                lines.append("venue: %s" % _fmt(venue))
        market = nested.get("betting_market")
        if isinstance(market, dict):
            comparison = market.get("msport_1x2_comparison")
            if comparison is not None:
                lines.append("msport 1x2 comparison: %s" % _fmt(comparison))
            margin = market.get("market_margin_vig_pct")
            if margin is not None:
                lines.append("market margin (vig): %s" % _fmt(margin))

    # --- Tolerant fallback: top-level families (synthetic records) ---
    for key in ("h2h", "last5", "xg", "elo", "referee", "weather"):
        if key not in record:
            continue
        value = record.get(key)
        if value is None:
            lines.append("%s: Not publicly available" % key)
        elif isinstance(value, dict):
            status = value.get("status") or value.get("note") or "recorded"
            lines.append("%s: %s" % (key, status))
        else:
            lines.append("%s: %s" % (key, value))

    additions = record.get("distill_additions")
    if isinstance(additions, dict) and additions:
        lines.append("distill additions: %s"
                     % ", ".join(sorted(additions.keys())))

    if not lines:
        lines.append("Enrichment present; no summarised sections recorded.")
    if len(lines) > _MAX_ENRICHMENT_LINES:
        kept = lines[:_MAX_ENRICHMENT_LINES]
        kept.append("... enrichment truncated: %d further lines"
                    % (len(lines) - _MAX_ENRICHMENT_LINES))
        return kept
    return lines


def _summarise_p2(outcome):
    """Deterministic summary of the P2 outcome for one leg."""
    if not isinstance(outcome, dict):
        return ["P2 re-derivation: not recorded for this leg."]
    lines = []
    verdict = outcome.get("verdict", "not recorded")
    detail = outcome.get("reason") or outcome.get("detail") or ""
    lines.append("P2 verdict: %s%s" % (
        verdict, (" — %s" % detail) if detail else ""))
    for key in ("p_mm", "ev_mm", "rederived_probability", "rederived_edge"):
        if outcome.get(key) is not None:
            lines.append("P2 %s: %s" % (key, _fmt(outcome.get(key))))
    checks = outcome.get("checks")
    if isinstance(checks, dict) and checks:
        parts = []
        for code in sorted(checks):
            entry = checks[code]
            if isinstance(entry, dict):
                parts.append("%s %s" % (code, entry.get("status", "?")))
            else:
                parts.append("%s %s" % (code, entry))
        lines.append("P2 checks: %s" % ("; ".join(parts)))
    elif isinstance(checks, list) and checks:
        lines.append("P2 checks: %s" % ("; ".join(str(c) for c in checks)))
    label = outcome.get("verifier_label")
    if label:
        lines.append("P2 label: %s" % label)
    return lines


def leg_verdict_mismatch(leg, verdict):
    """Cross-check a slip leg against its verdict (contract pin).

    The reader reads the POST-SWAP board: the verdicts and slips
    files it is given must be the post-swap versions the gate wrote.
    If a leg's market/outcome/specifier/odds differ from the verdict
    for the same eventId, the reader must not judge the wrong market
    — the leg is recorded ``evidence_mismatch`` and keeps its
    deterministic verdict. Returns a list of mismatch descriptions
    (empty = the leg matches its verdict)."""
    mismatches = []
    if not isinstance(leg, dict) or not isinstance(verdict, dict):
        return ["leg or verdict is not a record"]
    for field in ("market", "outcome"):
        if leg.get(field) != verdict.get(field):
            mismatches.append(
                "%s: slip %r vs verdict %r"
                % (field, leg.get(field), verdict.get(field)))
    spec_leg = leg.get("specifier") or ""
    spec_verdict = verdict.get("specifier") or ""
    if spec_leg != spec_verdict:
        mismatches.append(
            "specifier: slip %r vs verdict %r" % (spec_leg, spec_verdict))
    try:
        leg_odds = float(leg.get("odds"))
        verdict_odds = float(verdict.get("odds"))
    except (TypeError, ValueError):
        if leg.get("odds") != verdict.get("odds"):
            mismatches.append(
                "odds: slip %r vs verdict %r"
                % (leg.get("odds"), verdict.get("odds")))
    else:
        if abs(leg_odds - verdict_odds) >= 0.005:
            mismatches.append(
                "odds: slip %.2f vs verdict %.2f"
                % (leg_odds, verdict_odds))
    return mismatches


def slip_combined_odds(slip):
    """Combined odds of a slip = product of its legs' odds, 2dp.

    The slips file carries no combined-odds field, so the reader
    computes it from the slip's own legs (the same product the
    booking file records). Returns None if any leg lacks odds."""
    legs = slip.get("legs") if isinstance(slip, dict) else None
    if not isinstance(legs, list) or not legs:
        return None
    product = 1.0
    for leg in legs:
        try:
            product *= float(leg.get("odds"))
        except (TypeError, ValueError):
            return None
    return round(product, 2)


def build_evidence(verdict, leg, enrichment_record, p2_outcome,
                   slip_membership):
    """Build the frozen evidence block for one leg.

    ``slip_membership`` is a list of (slip_name, rank, legs_in_slip,
    combined_odds) tuples. Returns a dict with the block text, the
    line map {line_id: text}, and the section line ids.
    """
    event_id = verdict.get("eventId") or (leg or {}).get("eventId") or ""
    home = verdict.get("home") or (leg or {}).get("home") or "?"
    away = verdict.get("away") or (leg or {}).get("away") or "?"
    fixture = "%s v %s" % (home, away)
    league = verdict.get("league") or (leg or {}).get("league") or "not recorded"
    kickoff = verdict.get("kickoff_wat") or (leg or {}).get("kickoff_wat") or "not recorded"

    lines = {}   # line_id -> text
    sections = {"V": [], "P": [], "E": [], "S": []}

    def add(section, text):
        line_id = "%s%d" % (section, len(sections[section]) + 1)
        lines[line_id] = text
        sections[section].append(line_id)
        return line_id

    # --- V: the verdict (the analysis's own claims) ---
    odds = verdict.get("odds")
    odds_text = ("%.2f" % odds) if isinstance(odds, (int, float)) else "not recorded"
    add("V", "Verdict: %s, %s, %s, outcome %s, specifier %s, odds %s, "
             "confidence %s%%, raw_prob %s%%, value_edge %s, raw_edge %s, "
             "combined_score %s."
        % (fixture, league, verdict.get("market", "not recorded"),
           verdict.get("outcome", "not recorded"),
           verdict.get("specifier", "not recorded"), odds_text,
           _fmt(verdict.get("confidence")),
           _fmt(verdict.get("raw_prob")),
           _fmt(verdict.get("value_edge")),
           _fmt(verdict.get("raw_edge")),
           _fmt(verdict.get("combined_score"))))
    rationale = verdict.get("rationale")
    if isinstance(rationale, str) and rationale.strip():
        text = rationale.strip()
        if len(text) > MAX_RATIONALE_CHARS:
            text = text[:MAX_RATIONALE_CHARS] + "… [truncated]"
        add("V", "Rationale (analysis's own words): %s" % text)
    else:
        add("V", "Rationale: not recorded.")
    flags = []
    if verdict.get("pivoted") is True:
        flags.append("pivoted from an Under-direction market")
    if verdict.get("thin_data") is True:
        flags.append("thin-data flag set")
    if verdict.get("pivoted") is False:
        flags.append("not pivoted")
    if flags:
        add("V", "Flags: %s." % ("; ".join(flags)))

    # --- P: deterministic P2 re-derivation ---
    for text in _summarise_p2(p2_outcome):
        add("P", text)

    # --- E: enrichment + the rule-16 preview trail ---
    # The preview trail lives in E (the evidence section), not V:
    # it is the trail the reader may judge a preview contradiction
    # against. The board artifacts record only the count — direction
    # and second-source confirmations are not recorded, and the block
    # says so honestly rather than inventing them.
    previews = verdict.get("previews_found")
    add("E", "Rule-16 previews found: %s; second-source confirmations: "
             "not recorded in the board artifacts; preview direction: "
             "not recorded in the board artifacts" % _fmt(previews))
    for text in _summarise_enrichment(enrichment_record):
        add("E", text)

    # --- S: slip membership ---
    if slip_membership:
        for slip_name, rank, legs_in_slip, combined_odds in slip_membership:
            add("S", "Slip %s: rank %s of %s legs, combined odds %s."
                % (slip_name, rank, legs_in_slip,
                   _fmt(combined_odds)))
    else:
        add("S", "Slip membership: not recorded (leg not in any slip).")

    # Structured header: machine-readable (fixture/odds copied
    # verbatim by the grounded FakeModel) and human-readable.
    header = ("EVIDENCE FOR LEG %s | FIXTURE: %s | LEAGUE: %s | "
              "ODDS: %s | KICKOFF: %s"
              % (event_id, fixture, league, odds_text, kickoff))
    body_lines = ["[%s] %s" % (line_id, lines[line_id])
                  for section in ("V", "P", "E", "S")
                  for line_id in sections[section]]
    text = header + "\n" + "\n".join(body_lines)
    return {
        "event_id": event_id,
        "fixture": fixture,
        "team_names": {home, away},
        "lines": lines,
        "sections": sections,
        "text": text,
    }
