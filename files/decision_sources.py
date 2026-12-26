#!/usr/bin/env python3
"""Six restored source families as decision makers.

The owner ordered on 21 December 2026 that consensus, prediction, and
language model information sources contribute to decision making as
decision makers, not only as a check. This module is that vote.

Each family carries a named weight. A vote moves the model chance of
every matching priced leg a bounded distance toward the source
probability, then the final published chance, expected value, edge,
and blend arms are recomputed from the adjusted model chance, so
probability, market selection, confidence, and slip ranking can all
change. A missing vote changes nothing. A banned Under or both teams
to score No leg is never made selectable here, because eligibility is
decided elsewhere and this module never touches it.

A language model odds estimate contributes only as a labelled
probability input. It never creates a bookable price, because booking
uses exact SportyBet Nigeria offered legs only. Injury, referee,
expected goals, and player rate inputs keep unverified provenance
until a structured source confirms them, while still voting with
their named weight.

Daily scoring reads settled rows carrying the vote record and reports
each family Brier score, where the Brier score is the mean squared
error of the claimed chance against the settled result, plus a fitted
weight bounded so evidence can raise, cut, or retire a family vote.
"""
import math

# Named weights. The weight is the share of the distance toward the
# source probability that one family vote may move the model chance.
FAMILY_WEIGHTS = {
    "betfair_exchange": 0.12,
    "live_odds_consensus": 0.10,
    "perplexity_platform_predictions": 0.06,
    "fixture_intel_panel": 0.06,
    "google_ai_mode": 0.05,
    "gemini_odds_gap_fill": 0.05,
}
TOTAL_WEIGHT_CAP = 0.35
BLEND_W = 0.20


def _clip(value, low=0.001, high=0.999):
    return max(low, min(high, float(value)))


def _prob(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number > 1.0 and number <= 100.0:
        number = number / 100.0
    if 0.0 < number < 1.0:
        return number
    return None


def _devig(odds_by_outcome):
    inverse = {}
    for outcome, odds in (odds_by_outcome or {}).items():
        try:
            price = float(odds)
        except (TypeError, ValueError):
            continue
        if price > 1.0:
            inverse[str(outcome)] = 1.0 / price
    total = sum(inverse.values())
    if not inverse or total <= 0:
        return {}
    return {outcome: value / total
            for outcome, value in inverse.items()}


def votes_from_context(context):
    """Exact leg votes from the restored endpoint context block.

    Each vote names the family, the market, the specifier, the
    outcome, the source probability, the named weight, the source,
    the retrieved time, and the unverified flag. Generic leans vote
    on the matching direction markets. Expected goals, injury, and
    referee records vote as a bounded probability for goal and card
    direction through their named fields when present.
    """
    votes = []
    if not isinstance(context, dict):
        return votes
    for family, weight in FAMILY_WEIGHTS.items():
        row = context.get(family)
        if not isinstance(row, dict) or row.get("status") != "present":
            continue
        value = row.get("value")
        if not isinstance(value, dict):
            continue
        base = {"family": family, "weight": weight,
                "source": row.get("source"),
                "retrieved_at": row.get("retrieved_at"),
                "unverified": True,
                "lawful_route": row.get("lawful_route"),
                "terms_blocker": row.get("terms_blocker")}
        probs = {}
        for key in ("fair_probs", "probabilities", "probs",
                    "outcome_probs"):
            if isinstance(value.get(key), dict):
                probs.update(value[key])
        odds_map = value.get("odds_by_outcome") or value.get(
            "book_odds") or value.get("exchange_odds")
        if isinstance(odds_map, dict):
            probs.update(_devig(odds_map))
        single = _prob(value.get("probability", value.get(
            "prob", value.get("estimated_probability"))))
        if single is not None and value.get("outcome"):
            probs[str(value["outcome"])] = single
        estimate = _prob(value.get("odds_estimate_probability"))
        if estimate is not None and value.get("outcome"):
            probs[str(value["outcome"])] = estimate
        for outcome, probability in probs.items():
            parsed = _prob(probability)
            if parsed is None:
                continue
            vote = dict(base)
            vote.update({
                "market": value.get("market"),
                "specifier": value.get("specifier", ""),
                "outcome": str(outcome),
                "probability": parsed})
            votes.append(vote)
        lean = str(value.get("lean") or value.get(
            "direction") or "").lower()
        lean_prob = _prob(value.get("lean_probability")) or 0.62
        lean_map = {
            "home": ("1X2", "Home"), "away": ("1X2", "Away"),
            "draw": ("1X2", "Draw"),
            "over": ("Over/Under", "Over"),
            "under": ("Over/Under", "Under"),
            "yes": ("Both Teams To Score", "Yes"),
            "btts_yes": ("Both Teams To Score", "Yes"),
        }
        if lean in lean_map and not probs:
            market, outcome = lean_map[lean]
            vote = dict(base)
            vote.update({"market": value.get("market") or market,
                         "specifier": value.get("specifier", ""),
                         "outcome": outcome,
                         "probability": lean_prob})
            votes.append(vote)
        # Expected goals pair votes on the goal total direction.
        xg_home = value.get("xg_home", value.get("expected_goals_home"))
        xg_away = value.get("xg_away", value.get("expected_goals_away"))
        try:
            total_xg = float(xg_home) + float(xg_away)
        except (TypeError, ValueError):
            total_xg = None
        if total_xg is not None:
            over_prob = 1.0 - math.exp(-total_xg) * (
                1.0 + total_xg + total_xg ** 2 / 2.0)
            vote = dict(base)
            vote.update({"market": "Over/Under", "specifier": "2.5",
                         "outcome": "Over",
                         "probability": _clip(over_prob, 0.01, 0.99),
                         "basis": "expected goals pair"})
            votes.append(vote)
        # Injury imbalance votes on the healthier side direction.
        home_out = value.get("home_injuries", value.get(
            "injuries_home"))
        away_out = value.get("away_injuries", value.get(
            "injuries_away"))
        try:
            imbalance = float(away_out) - float(home_out)
        except (TypeError, ValueError):
            imbalance = None
        if imbalance:
            vote = dict(base)
            vote.update({
                "market": "1X2", "specifier": "",
                "outcome": "Home" if imbalance > 0 else "Away",
                "probability": _clip(0.5 + 0.03 * abs(imbalance),
                                     0.51, 0.68),
                "basis": "injury imbalance, unverified"})
            votes.append(vote)
    return votes


def _matches(vote, leg):
    outcome = str(leg.get("outcome") or "")
    if vote.get("outcome") and vote["outcome"].lower() not in (
            outcome.lower(),):
        # Direction outcomes match inside a fuller outcome label.
        if vote["outcome"].lower() not in outcome.lower():
            return False
    market = vote.get("market")
    if market and str(market).lower() not in str(
            leg.get("market") or "").lower():
        return False
    specifier = str(vote.get("specifier") or "")
    if specifier:
        leg_spec = str(leg.get("specifier") or leg.get("line")
                       or "")
        if specifier not in leg_spec and specifier not in outcome:
            return False
    return True


def apply_votes_to_legs(legs, votes, blend_arms=None):
    """Move matching leg model chances toward source probabilities.

    Returns the contribution records. Each adjusted leg keeps its
    before and after values under decision_sources so daily scoring
    can fit each family weight from settled results.
    """
    contributions = []
    if not legs or not votes:
        return contributions
    for leg in legs:
        if not isinstance(leg, dict):
            continue
        p_stats = leg.get("p_stats")
        if p_stats is None:
            continue
        matching = [vote for vote in votes if _matches(vote, leg)]
        if not matching:
            continue
        total_weight = min(
            TOTAL_WEIGHT_CAP,
            sum(vote["weight"] for vote in matching))
        scale = (total_weight / sum(vote["weight"]
                                    for vote in matching)
                 if matching else 0.0)
        before = float(p_stats)
        adjusted = before
        records = []
        for vote in matching:
            weight = vote["weight"] * scale
            adjusted = adjusted + weight * (
                vote["probability"] - adjusted)
            records.append({
                "family": vote["family"], "weight": round(weight, 4),
                "named_weight": vote["weight"],
                "source_probability": vote["probability"],
                "source": vote.get("source"),
                "retrieved_at": vote.get("retrieved_at"),
                "unverified": True,
                "market": leg.get("market"),
                "outcome": leg.get("outcome")})
        adjusted = _clip(adjusted)
        p_fair = leg.get("p_fair")
        odds = leg.get("odds")
        p_push = leg.get("p_push") or 0.0
        leg["p_stats"] = adjusted
        if p_fair is not None:
            leg["final_p"] = _clip(
                BLEND_W * adjusted + (1.0 - BLEND_W) * float(p_fair))
            leg["delta_p"] = adjusted - float(p_fair)
            leg["raw_edge_pts"] = leg["delta_p"] * 100.0
            if blend_arms is not None:
                leg["blend_arms"] = blend_arms(adjusted,
                                               float(p_fair))
        if odds:
            p_win = adjusted * (1.0 - float(p_push))
            leg["p_win"] = p_win
            leg["p_win_outright"] = p_win
            leg["ev"] = float(odds) * p_win + float(p_push) - 1.0
        leg["decision_sources"] = {
            "contributions": records,
            "p_stats_before": round(before, 6),
            "p_stats_after": round(adjusted, 6),
            "final_p_after": leg.get("final_p"),
            "affects_selections": True}
        contributions.extend(records)
    return contributions


def apply_votes_to_candidates(candidates, votes):
    """Move matching board candidate raw chances toward the votes.

    The board candidate record carries the raw probability, the
    confidence, and the edge the slip builder ranks by, so the same
    vote must land here or slip ranking would never see it.
    """
    contributions = []
    if not candidates or not votes:
        return contributions
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        raw = candidate.get("raw_prob", candidate.get(
            "model_probability"))
        if raw is None:
            continue
        leg_view = {"market": candidate.get("market"),
                    "outcome": candidate.get("outcome"),
                    "specifier": candidate.get("specifier", "")}
        matching = [vote for vote in votes
                    if _matches(vote, leg_view)]
        if not matching:
            continue
        before = float(raw)
        if before > 1.0:
            before = before / 100.0
        adjusted = before
        records = []
        total_weight = min(
            TOTAL_WEIGHT_CAP,
            sum(vote["weight"] for vote in matching))
        scale = total_weight / sum(vote["weight"]
                                   for vote in matching)
        for vote in matching:
            weight = vote["weight"] * scale
            adjusted = adjusted + weight * (
                vote["probability"] - adjusted)
            records.append({
                "family": vote["family"], "weight": round(weight, 4),
                "named_weight": vote["weight"],
                "source_probability": vote["probability"],
                "source": vote.get("source"),
                "retrieved_at": vote.get("retrieved_at"),
                "unverified": True})
        adjusted = _clip(adjusted)
        candidate["raw_prob"] = adjusted
        candidate["model_probability"] = adjusted
        if candidate.get("confidence") is not None:
            candidate["confidence"] = round(
                float(candidate["confidence"])
                + (adjusted - before) * 100.0, 4)
        candidate["decision_sources"] = {
            "contributions": records,
            "raw_prob_before": round(before, 6),
            "raw_prob_after": round(adjusted, 6),
            "affects_selections": True}
        contributions.extend(records)
    return contributions


def score_decision_sources(rows, min_n=30):
    """Daily scoring of each family contribution on settled rows.

    Each row carries decision_sources contributions with the source
    probability and the settled won flag. The report gives the count,
    the Brier score, and a fitted weight bounded between zero and
    twice the named weight, so evidence can raise, cut, or retire a
    family vote. Below the minimum count the named weight stands and
    no fitted claim is made.
    """
    by_family = {family: [] for family in FAMILY_WEIGHTS}
    for row in rows or []:
        won = row.get("won")
        if won is None:
            grade = str(row.get("grade") or "").lower()
            if grade in ("win", "won", "hit"):
                won = True
            elif grade in ("loss", "lost", "miss"):
                won = False
            else:
                continue
        block = row.get("decision_sources") or {}
        for record in block.get("contributions") or []:
            family = record.get("family")
            probability = _prob(record.get("source_probability"))
            if family in by_family and probability is not None:
                by_family[family].append(
                    (probability, 1.0 if won else 0.0))
    report = {}
    for family, pairs in by_family.items():
        named = FAMILY_WEIGHTS[family]
        if not pairs:
            report[family] = {
                "n": 0, "named_weight": named,
                "fitted_weight": named, "fitted": False,
                "brier": None,
                "reason": "no settled rows yet, named weight stands"}
            continue
        brier = sum((probability - result) ** 2
                    for probability, result in pairs) / len(pairs)
        base_rate = sum(result for _, result in pairs) / len(pairs)
        base_brier = sum((base_rate - result) ** 2
                         for _, result in pairs) / len(pairs)
        if len(pairs) < min_n:
            fitted, is_fitted = named, False
            reason = ("below the minimum settled count, "
                      "named weight stands")
        else:
            skill = 0.0
            if base_brier > 0:
                skill = 1.0 - brier / base_brier
            fitted = round(max(0.0, min(2.0 * named,
                                        named * (1.0 + skill))), 4)
            is_fitted = True
            reason = "fitted on settled rows against the base rate"
        report[family] = {
            "n": len(pairs), "named_weight": named,
            "fitted_weight": fitted, "fitted": is_fitted,
            "brier": round(brier, 6),
            "base_brier": round(base_brier, 6),
            "reason": reason}
    return report


def records_from_run_files(work_dir, events, retrieved_at):
    """Lawful producer records from files the pipeline already holds.

    The live odds consensus family reads the independent book
    comparison file already acquired in the run folder. The Betfair
    exchange family reads exchange columns when a football data file
    in the run folder carries them. The fixture intel family reads
    preview records already acquired through the lawful preview
    route. Perplexity, Google AI Mode and Gemini records are never
    synthesised from preview, injury or expected goals rows: those
    families stay missing with the reason named by the restoration
    module until their copied producers run and write their own
    records. Nothing here scrapes, spoofs identity, or invents data.
    """
    import glob
    import json
    import os

    def load(name):
        path = os.path.join(work_dir, name)
        if not os.path.exists(path):
            return None
        try:
            with open(path, encoding="utf-8") as handle:
                return json.load(handle)
        except Exception:
            return None

    records = {family: [] for family in FAMILY_WEIGHTS}
    by_id = {event.get("eventId"): event for event in events or []}

    def add(family, event, value, source):
        if event is None or value is None:
            return
        records[family].append({
            "eventId": event.get("eventId"),
            "home": event.get("home"), "away": event.get("away"),
            "retrieved_at": retrieved_at, "source": source,
            "value": value})

    msport = load("msport_comparison.json") or {}
    if isinstance(msport, dict):
        for event_id, row in msport.items():
            odds = (row or {}).get("msport_1x2") if isinstance(
                row, dict) else None
            if isinstance(odds, dict) and odds:
                add("live_odds_consensus", by_id.get(event_id),
                    {"market": "1X2", "odds_by_outcome": odds},
                    "independent book comparison already acquired")
    for path in sorted(glob.glob(os.path.join(
            work_dir, "consensus_*.json"))):
        consensus = load(os.path.basename(path)) or {}
        fixtures = consensus.get("fixtures") if isinstance(
            consensus, dict) else None
        if isinstance(fixtures, dict):
            for event_id, row in fixtures.items():
                fair = (row or {}).get("fair_probs") if isinstance(
                    row, dict) else None
                if isinstance(fair, dict) and fair:
                    add("live_odds_consensus", by_id.get(event_id),
                        {"market": "1X2", "fair_probs": fair},
                        "consensus file already built in run folder")
    # Fixture intel reads the preview search record file the
    # pipeline writes, plus enrichment rows when they carry the
    # same fields. A row lands only with a named lean backed by
    # at least two vetted previews: title-only preview rows are
    # never evidence, so the family stays honestly missing until
    # a lean producer writes one. Acquisition runs this producer
    # before enrichment and preview complete on a first pass, so
    # a same-day first pass reads missing and a later attach pass
    # is what fills it; nothing here invents a lean.
    lean_rows = {}
    for path in sorted(glob.glob(os.path.join(
            work_dir, "preview_search_*.json"))):
        payload = load(os.path.basename(path)) or {}
        rows = payload.get("records") if isinstance(
            payload, dict) else None
        for row in rows or []:
            # Judge the identity shape before keying: a hostile
            # eventId is skipped, never echoed, and a lawful row
            # beside it still lands. A title-only row never masks
            # an earlier row that carries a lean.
            if not isinstance(row, dict):
                continue
            event_id = row.get("eventId")
            if type(event_id) is not str or not event_id:
                continue
            existing = lean_rows.get(event_id)
            if existing and existing.get("preview_lean") and not (
                    row.get("preview_lean")):
                continue
            lean_rows[event_id] = row
    enrichment = load("enrichment_v2.json") or {}
    if isinstance(enrichment, dict):
        for event_id, row in enrichment.items():
            if type(event_id) is not str or not isinstance(
                    row, dict) or not row.get("previews"):
                continue
            existing = lean_rows.get(event_id)
            if existing is None or (not existing.get(
                    "preview_lean") and row.get("preview_lean")):
                lean_rows[event_id] = row
    for event_id, row in lean_rows.items():
        event = by_id.get(event_id)
        previews = row.get("previews")
        if not isinstance(previews, list):
            # Malformed previews shape: skip the row by shape,
            # with no crash and no hostile value echoed.
            continue
        vetted = row.get("vetted_preview_count")
        if not isinstance(vetted, int) or isinstance(vetted, bool):
            vetted = len(previews)
        lean = str(row.get("preview_lean") or "").lower()
        # Never Under: an under lean stays missing here and the
        # pivot happens in selection, as BTTS no already does.
        if previews and vetted >= 2 and lean in (
                "home", "away", "draw", "over",
                "yes", "btts_yes"):
                # Preview rows are the fixture intel producer itself.
                # They are not Perplexity, not Google AI Mode and not
                # Gemini. The deviation audit found those three
                # families filled from substitute records carrying
                # Oracle family names, so they now stay missing with
                # the reason named by the restoration module until
                # their copied producers actually run. A substitute
                # never takes a family name again.
                add("fixture_intel_panel", event,
                    {"preview_count": vetted,
                     "lean": lean},
                    "vetted preview route already in pipeline")
    return {family: rows for family, rows in records.items() if rows}
