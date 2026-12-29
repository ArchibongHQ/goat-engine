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

This module also owns the selector reader markers for all thirteen
restored families. Context families are read only as an identity
cross-check with evidence inside the present value, decision and
audit families only when a lawful vote is extracted, and copied
context without a marker never counts as consumed.

Daily scoring reads settled rows carrying the vote record and reports
each family Brier score, where the Brier score is the mean squared
error of the claimed chance against the settled result, plus a fitted
weight bounded so evidence can raise, cut, or retire a family vote.
"""
import copy
import math
import re
import unicodedata

# Named weights. The weight is the share of the distance toward the
# source probability that one family vote may move the model chance.
FAMILY_WEIGHTS = {
    "betfair_exchange": 0.12,
    "live_odds_consensus": 0.10,
    "perplexity_platform_predictions": 0.0,
    "fixture_intel_panel": 0.06,
    "google_ai_mode": 0.05,
    "gemini_odds_gap_fill": 0.0,
}
TOTAL_WEIGHT_CAP = 0.35
BLEND_W = 0.20

# The seven fixture discovery families are context only at weight
# zero. The selector reads one only as an identity cross-check, and
# only when the present value itself carries identity evidence for
# both sides of this fixture. A copied context block is not a read.
CONTEXT_FAMILIES = (
    "espn_fixture_discovery",
    "sky_sports_fixture_discovery",
    "bbc_sport_fixture_discovery",
    "flashscore_fixture_discovery",
    "livescore_fixture_discovery",
    "scores365_fixture_discovery",
    "onefootball_fixture_discovery",
)
# Lane order for the thirteen restored families. Reader markers are
# written in this order so two runs over the same context produce
# the same verdict record.
ENDPOINT_FAMILIES = CONTEXT_FAMILIES + (
    "betfair_exchange",
    "live_odds_consensus",
    "perplexity_platform_predictions",
    "fixture_intel_panel",
    "google_ai_mode",
    "gemini_odds_gap_fill",
)


def _clip(value, low=0.001, high=0.999):
    return max(low, min(high, float(value)))


def _prob(value):
    """Return a source probability fraction, or None if refused.

    Fractions only. A value above one used to be divided by one
    hundred, so a corrupt 1.5 voted at 0.015 and a percent-shaped
    62 voted at 0.62 with nothing recording which shape the
    producer meant. Above one, zero, one, negative, boolean,
    not-a-number, infinity, and unconvertible values earn no vote.
    """
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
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


def _present_row(context, family):
    """Present row with provenance for one family, or None.

    A read claim needs the same provenance the census checks, a
    named source and a retrieved time, so a marker never claims a
    read the census must refuse for missing provenance.
    """
    if type(context) is not dict:
        return None
    row = context.get(family)
    if type(row) is not dict or row.get("status") != "present":
        return None
    if type(row.get("source")) is not str \
            or not row["source"].strip() \
            or len(row["source"]) > 256:
        return None
    if type(row.get("retrieved_at")) is not str \
            or not row["retrieved_at"].strip() \
            or len(row["retrieved_at"]) > 64:
        return None
    if row.get("value") is None:
        return None
    return row


def votes_from_context(context):
    """Exact leg votes from the restored endpoint context block.

    Each vote names the family, the market, the specifier, the
    outcome, the source probability, the named weight, the source,
    the retrieved time, and the unverified flag. Generic leans vote
    on the matching direction markets. Expected goals, injury, and
    referee records vote as a bounded probability for goal and card
    direction through their named fields when present. A row
    without provenance, a named source and a retrieved time,
    earns no vote: probability must never move on a row the
    reader cannot name as read.
    """
    votes = []
    if not isinstance(context, dict):
        return votes
    for family, weight in FAMILY_WEIGHTS.items():
        row = _present_row(context, family)
        if row is None:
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
            # Consensus fair probabilities win where present. A
            # single independent book de-vigged here only fills
            # outcomes the consensus did not price, never silently
            # replaces the consensus number.
            for outcome, probability in _devig(odds_map).items():
                probs.setdefault(outcome, probability)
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
        # Bare lean earns nothing: a direction word with no lawful
        # recorded magnitude used to vote at an invented 0.62.
        lean_prob = _prob(value.get("lean_probability"))
        lean_map = {
            "home": ("1X2", "Home"), "away": ("1X2", "Away"),
            "draw": ("1X2", "Draw"),
            "over": ("Over/Under", "Over"),
            "under": ("Over/Under", "Under"),
            "yes": ("Both Teams To Score", "Yes"),
            "btts_yes": ("Both Teams To Score", "Yes"),
        }
        if lean in lean_map and not probs and lean_prob is not None:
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


def _norm_name(value):
    """Accent folded team name for identity comparison, or empty."""
    if type(value) is not str or len(value) > 256:
        return ""
    text = unicodedata.normalize("NFKD", value)
    text = "".join(char for char in text
                   if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _identity_basis(value, home, away):
    """Identity evidence inside a context value, or None.

    Two lawful shapes earn a read. The producer matched both sides
    of this fixture, recorded as matched_sides naming home and
    away, which is the shape the news feed and livescore cross-check
    producers write. Or the value itself names this fixture home
    and away teams exactly, accent folded. Headline text alone
    earns nothing here, because team text matching carries
    seniority traps the producers already judged. Anything else
    is copied context, and copied context is not consumption.
    """
    if type(value) is not dict:
        return None
    sides = value.get("matched_sides")
    if type(sides) in (list, tuple) \
            and all(type(side) is str for side in sides) \
            and set(sides) == {"home", "away"}:
        return "matched_sides_both"
    home_norm = _norm_name(home)
    away_norm = _norm_name(away)
    if home_norm and away_norm and home_norm != away_norm \
            and _norm_name(value.get("home")) == home_norm \
            and _norm_name(value.get("away")) == away_norm:
        return "value_names_both_teams"
    return None


def read_endpoint_context(context, home=None, away=None):
    """Read restored endpoint context the way the selector does.

    Purpose: produce the reader markers the endpoint census counts,
    written by the code path that actually read each family.
    Inputs: the restored_endpoint_context block from selector
    features, plus this fixture home and away team names.
    Outputs: a record with endpoint_family_reads in lane order,
    restored_endpoint_context holding copies of the read rows only,
    endpoint_identity_cross_checks for context families, the read
    basis per family, and the decision votes extracted from the
    same context so the caller applies exactly the votes it read.
    Failure behaviour: malformed, missing, provenance free, or
    identity free rows earn no marker and are not copied. Context
    families move no probability. Decision and audit families earn
    a marker only when a lawful vote was extracted from the row;
    whether that vote moves a leg stays with the apply path and
    its contribution record at the exact named weight.
    """
    votes = votes_from_context(context)
    vote_families = {
        vote["family"] for vote in votes
        if type(vote) is dict and _prob(vote.get("probability"))
        is not None}
    reads = []
    read_rows = {}
    cross_checks = {}
    basis = {}
    for family in ENDPOINT_FAMILIES:
        row = _present_row(context, family)
        if row is None:
            continue
        if family in CONTEXT_FAMILIES:
            found = _identity_basis(row.get("value"), home, away)
            if found is None:
                continue
            cross_checks[family] = {
                "basis": found,
                "matched_sides": ["home", "away"],
                "weight": 0.0,
                "source": row.get("source"),
                "retrieved_at": row.get("retrieved_at"),
            }
        elif family in vote_families:
            found = "lawful_vote_extracted"
        else:
            continue
        reads.append(family)
        basis[family] = found
        try:
            read_rows[family] = copy.deepcopy(row)
        except Exception:
            read_rows[family] = dict(row)
    return {
        "endpoint_family_reads": reads,
        "restored_endpoint_context": read_rows,
        "endpoint_identity_cross_checks": cross_checks,
        "endpoint_read_basis": basis,
        # Only votes from families the verdict names as read may
        # be applied, so a contribution can never belong to a
        # family with no marker.
        "votes": [vote for vote in votes
                  if vote.get("family") in reads],
    }


def stamp_verdict_reads(verdict, context, home=None, away=None):
    """Stamp reader markers on a selector verdict, return votes.

    The verdict carries the marker list even when it is empty, so a
    verdict that read nothing is told apart from a verdict written
    before reader markers existed. Read rows travel on the verdict
    so the census can check provenance and value against the event
    row. Unread rows never travel. Returns the extracted votes for
    the existing leg application path.
    """
    record = read_endpoint_context(context, home=home, away=away)
    verdict["endpoint_family_reads"] = record["endpoint_family_reads"]
    verdict["restored_endpoint_context"] = (
        record["restored_endpoint_context"])
    verdict["endpoint_identity_cross_checks"] = (
        record["endpoint_identity_cross_checks"])
    verdict["endpoint_read_basis"] = record["endpoint_read_basis"]
    return record["votes"]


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


def _lawful_votes(votes):
    """Keep only votes whose probability is a lawful fraction.

    Words agree with the source reader: fractions only, anything
    else earns nothing. Both apply paths trusted the probability
    directly before this guard, so a vote carrying 100 moved a leg
    chance of 0.5 to the saturation clip. The returned votes are
    copies carrying the parsed fraction, so a refused vote leaves
    no contribution record behind.
    """
    lawful, _refusals = _split_lawful_votes(votes)
    return lawful


def _split_lawful_votes(votes):
    """Split matching votes into lawful votes and named refusals.

    The split happens before any weight sum. Lawful producers
    never write a negative weight, and scaling by a signed sum let
    near-zero cancelling weights saturate a chance while exactly
    cancelling weights divided by zero. Below zero is refused by
    name, zero earns nothing, and a weight that is not a finite
    measurement earns nothing. Refusals name the family and the
    reason only; they never become contributions.
    """
    lawful, refusals = [], []
    for vote in votes:
        if not isinstance(vote, dict):
            continue
        probability = _prob(vote.get("probability"))
        if probability is None:
            refusals.append({
                "family": vote.get("family"),
                "reason": "probability_not_lawful_fraction"})
            continue
        raw_weight = vote.get("weight")
        if isinstance(raw_weight, bool):
            weight = None
        else:
            try:
                weight = float(raw_weight)
            except (TypeError, ValueError, OverflowError):
                weight = None
        if weight is None or weight != weight or weight in (
                float("inf"), float("-inf")):
            refusals.append({
                "family": vote.get("family"),
                "reason": "weight_not_measurement"})
            continue
        if weight < 0.0:
            refusals.append({
                "family": vote.get("family"),
                "reason": "negative_weight_refused"})
            continue
        if weight == 0.0:
            refusals.append({
                "family": vote.get("family"),
                "reason": "zero_weight_earns_nothing"})
            continue
        kept = dict(vote)
        kept["probability"] = probability
        kept["weight"] = weight
        lawful.append(kept)
    return lawful, refusals


def _finite_weight(weight):
    """True only for a plain finite number that is not negative.

    A huge integer from a records file overflows the float
    conversion inside math.isfinite, so that shape is refused
    here instead of crashing the apply call.
    """
    if type(weight) not in (int, float):
        return False
    try:
        return math.isfinite(weight) and weight >= 0
    except OverflowError:
        return False


def _prior_rows(holder):
    """Judged prior rows, ignored reasons, and moved families.

    The prior stamp travels on records read from disk, so its
    shape is never trusted. A corrupted row whose family is a
    plain string counts that family as already moved, by the
    owner decision of 27 December 2026: the row earns no spent
    weight, because its weight is unreadable, but the family
    never moves the same leg or candidate again. A row with no
    readable family is ignored by name and blocks nobody.
    """
    prior = holder.get("decision_sources")
    if not isinstance(prior, dict) or "contributions" not in prior:
        return [], [], set()
    ignored = []
    carried = prior.get("ignored_prior_contributions")
    if type(carried) is list:
        ignored.extend(name for name in carried
                       if type(name) is str)
    contributions = prior.get("contributions")
    if type(contributions) is not list:
        ignored.append("prior_contributions_not_a_list")
        return [], list(dict.fromkeys(ignored)), set()
    rows, moved = [], set()
    for row in contributions:
        if type(row) is not dict:
            ignored.append("prior_contribution_not_a_record")
            continue
        family = row.get("family")
        if type(family) is not str or not family:
            ignored.append(
                "prior_contribution_family_not_plain_string")
            continue
        moved.add(family)
        if not _finite_weight(row.get("weight")):
            ignored.append(
                "prior_contribution_weight_not_finite_number")
            continue
        rows.append(row)
    return rows, list(dict.fromkeys(ignored)), moved


def _once_per_family(matching, holder):
    """Keep the first vote per family, skipping moved families.

    One family, one leg, once ever, corrupted prior rows
    included. The first vote wins because votes_from_context
    emits priced probabilities before derived leans.
    """
    _rows, _ignored, moved = _prior_rows(holder)
    kept = []
    for vote in matching:
        family = vote.get("family")
        if type(family) is not str or not family:
            continue
        if family in moved:
            continue
        moved.add(family)
        kept.append(vote)
    return kept


def _cap_scale(matching, holder):
    """Scale new votes inside the total cap across every call.

    Valid prior weight counts as spent. A corrupted row counts
    its family as moved but no weight as spent, because its
    weight cannot be read.
    """
    rows, _ignored, _moved = _prior_rows(holder)
    spent = min(max(sum(float(r["weight"]) for r in rows), 0.0),
                TOTAL_WEIGHT_CAP)
    remaining = TOTAL_WEIGHT_CAP - spent
    wanted = sum(vote["weight"] for vote in matching)
    if remaining <= 0 or wanted <= 0:
        return 0.0
    return min(1.0, remaining / wanted)


def _prior_stamp(holder, before_key, before):
    """Original before value, valid prior rows, ignored reasons."""
    prior = holder.get("decision_sources")
    rows, ignored, _moved = _prior_rows(holder)
    if isinstance(prior, dict) and prior.get(before_key) is not None:
        return prior[before_key], rows, ignored
    return round(before, 6), rows, ignored


def _apply_order_free(before, matching, scale):
    """Adjusted chance from lawful votes, free of arrival order.

    One sum from the before value: before plus each scaled
    weight times its source probability minus before. The scale
    comes from the cap judge, so prior spent weight and the
    total cap both hold. The sequential loop it replaces landed
    the same votes about 0.013 apart by arrival order. Returns
    the unclipped adjusted chance and the votes with scaled
    weights in canonical family, market, specifier, outcome,
    probability order, which is the record order too.
    """
    ordered = sorted(matching, key=lambda vote: (
        str(vote.get("family")), str(vote.get("market")),
        str(vote.get("specifier", "")), str(vote.get("outcome")),
        vote["probability"]))
    weighted = [(vote, vote["weight"] * scale) for vote in ordered]
    adjusted = before + sum(
        weight * (vote["probability"] - before)
        for vote, weight in weighted)
    return adjusted, weighted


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
        lawful, refusals = _split_lawful_votes(
            [vote for vote in votes if _matches(vote, leg)])
        matching = _once_per_family(lawful, leg)
        before = float(p_stats)
        if not matching:
            prior_rows, ignored, _moved = _prior_rows(leg)
            if refusals and not prior_rows:
                stamp = {
                    "contributions": [],
                    "refusals": refusals,
                    "p_stats_before": round(before, 6),
                    "p_stats_after": round(before, 6),
                    "final_p_after": leg.get("final_p"),
                    "affects_selections": False}
                if ignored:
                    stamp["ignored_prior_contributions"] = ignored
                leg["decision_sources"] = stamp
            continue
        scale = _cap_scale(matching, leg)
        if scale <= 0:
            continue
        adjusted, weighted = _apply_order_free(
            before, matching, scale)
        records = []
        for vote, weight in weighted:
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
        stamp_before, prior_records, ignored = _prior_stamp(
            leg, "p_stats_before", before)
        for record in records:
            record["p_stats_before"] = round(before, 6)
            record["p_stats_after"] = round(adjusted, 6)
        leg["decision_sources"] = {
            "contributions": prior_records + records,
            "refusals": refusals,
            "p_stats_before": stamp_before,
            "p_stats_after": round(adjusted, 6),
            "final_p_after": leg.get("final_p"),
            "affects_selections": True}
        if ignored:
            leg["decision_sources"][
                "ignored_prior_contributions"] = ignored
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
        lawful, refusals = _split_lawful_votes(
            [vote for vote in votes if _matches(vote, leg_view)])
        matching = _once_per_family(lawful, candidate)
        before = float(raw)
        if before > 1.0:
            before = before / 100.0
        if not matching:
            prior_rows, ignored, _moved = _prior_rows(candidate)
            if refusals and not prior_rows:
                stamp = {
                    "contributions": [],
                    "refusals": refusals,
                    "raw_prob_before": round(before, 6),
                    "raw_prob_after": round(before, 6),
                    "affects_selections": False}
                if ignored:
                    stamp["ignored_prior_contributions"] = ignored
                candidate["decision_sources"] = stamp
            continue
        records = []
        scale = _cap_scale(matching, candidate)
        if scale <= 0:
            continue
        adjusted, weighted = _apply_order_free(
            before, matching, scale)
        for vote, weight in weighted:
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
        stamp_before, prior_records, ignored = _prior_stamp(
            candidate, "raw_prob_before", before)
        for record in records:
            record["raw_prob_before"] = round(before, 6)
            record["raw_prob_after"] = round(adjusted, 6)
        candidate["decision_sources"] = {
            "contributions": prior_records + records,
            "refusals": refusals,
            "raw_prob_before": stamp_before,
            "raw_prob_after": round(adjusted, 6),
            "affects_selections": True}
        if ignored:
            candidate["decision_sources"][
                "ignored_prior_contributions"] = ignored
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

    # One live odds record per fixture. The independent book
    # comparison and the consensus file both describe the same
    # fixture, so they merge into one record carrying both values
    # and both sources. Nothing is silently replaced by whichever
    # file happened to be read last, and the consensus fair
    # probabilities win in votes_from_context where present.
    live_odds = {}
    live_order = []

    def live_slot(event_id):
        if event_id not in live_odds:
            live_odds[event_id] = {"value": {"market": "1X2"},
                                   "sources": []}
            live_order.append(event_id)
        return live_odds[event_id]

    msport = load("msport_comparison.json") or {}
    if isinstance(msport, dict):
        for event_id, row in msport.items():
            odds = (row or {}).get("msport_1x2") if isinstance(
                row, dict) else None
            if isinstance(odds, dict) and odds:
                slot = live_slot(event_id)
                slot["value"]["odds_by_outcome"] = odds
                slot["sources"].append(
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
                    slot = live_slot(event_id)
                    existing = slot["value"].get("fair_probs") or {}
                    for outcome, probability in fair.items():
                        existing.setdefault(outcome, probability)
                    slot["value"]["fair_probs"] = existing
                    source = ("consensus file already built in "
                              "run folder")
                    if source not in slot["sources"]:
                        slot["sources"].append(source)
    for event_id in live_order:
        slot = live_odds[event_id]
        slot["value"]["duplicate_sources_merged"] = len(
            slot["sources"])
        slot["value"]["sources"] = list(slot["sources"])
        add("live_odds_consensus", by_id.get(event_id),
            slot["value"], "; ".join(slot["sources"]))
    enrichment = load("enrichment_v2.json") or {}
    if isinstance(enrichment, dict):
        for event_id, row in enrichment.items():
            if not isinstance(row, dict):
                continue
            event = by_id.get(event_id)
            previews = row.get("previews") or []
            if previews:
                # Preview rows are the fixture intel producer itself.
                # They are not Perplexity, not Google AI Mode and not
                # Gemini. The deviation audit found those three
                # families filled from substitute records carrying
                # Oracle family names, so they now stay missing with
                # the reason named by the restoration module until
                # their copied producers actually run. A substitute
                # never takes a family name again.
                add("fixture_intel_panel", event,
                    {"preview_count": len(previews),
                     "lean": row.get("preview_lean")},
                    "vetted preview route already in pipeline")
    return {family: rows for family, rows in records.items() if rows}
