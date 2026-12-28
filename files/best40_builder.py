"""Best 40 five category builder, lane 4659 slice 3.

Peter settled all four Best 40 decisions on 28 December 2026, Nigerian
time, WAT. Ranking is hybrid: Oracle rank method for Oracle only and the
Oracle half, probability first for GOAT only, weaker chance for exact
agreement, and probability first for Arbiter Best 40. Combined holds one
leg per fixture with refill from the same half. Gate class is optional,
so a short or empty Best 40 row prints its reason and never withholds
the board. Agreement membership is exact identity only, with both engine
chances and the gap printed.

This module is a pure builder over the persisted engine legs and Arbiter
finals. It books nothing, calls nothing, and never invents a code, a
link, or a padded leg. Short means short with the reason named. The
seventeen policy constants below are the settled rules written once so
the slice 2 category definitions and the slice 3 tests read one source.
"""

import json

import empty_majority_gate

ORACLE_ONLY = "oracle_best_40"
GOAT_ONLY = "goat_best_40"
COMBINED = "oracle_goat_best_40"
AGREEMENT = "agreement_best_40"
ARBITER = "arbiter_best_40"

CATEGORY_ORDER = (ORACLE_ONLY, GOAT_ONLY, COMBINED, AGREEMENT, ARBITER)
CATEGORY_DISPLAY = {
    ORACLE_ONLY: "Oracle only Best 40",
    GOAT_ONLY: "GOAT only Best 40",
    COMBINED: "Oracle and GOAT Best 40",
    AGREEMENT: "Oracle and GOAT Agreement 40",
    ARBITER: "Arbiter Best 40",
}
CATEGORY_KEYS = {
    ORACLE_ONLY: "oracle_best_40",
    GOAT_ONLY: "goat_best_40",
    COMBINED: "oracle_goat_best_40",
    AGREEMENT: "agreement_best_40",
    ARBITER: "arbiter_best_40",
}

# All five are optional gate class, settled 5:41am WAT 28 Dec 2026 and
# confirmed by lane 4681. Optional rows never enter the empty majority
# gate numerator or denominator.
GATE_CLASS = "optional"
CAP = 40
HALF_CAP = 20
MAX_LEGS_PER_SLIP = 50

# Ranking rule labels printed on every row so no reader guesses which
# order produced the legs.
RANK_RULES = {
    ORACLE_ONLY: "oracle rank: data tier, story strength percentile inside "
                  "its own story family, stats chance, event identity; "
                  "fallback without strength: data tier, stats chance, "
                  "delta, event identity",
    GOAT_ONLY: "goat probability, then edge, kickoff, event identity",
    COMBINED: "oracle best 20 by oracle rank plus goat best 20 by "
              "probability, one leg per fixture with refill from the "
              "same half",
    AGREEMENT: "weaker engine probability, then mean chance, edge, "
               "kickoff, event identity; exact identity only",
    ARBITER: "arbiter final probability, then edge, kickoff, event "
             "identity",
}


def _is_number(value):
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and value == value and abs(float(value)) != float("inf"))


def _probability(value):
    """Chance in (0, 1) on the persisted scale, or None."""
    if not _is_number(value):
        return None
    number = float(value)
    return number if 0.0 < number < 1.0 else None


def _tier(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 1 else None


def _text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def _event_id(leg, fallback=None):
    if isinstance(leg, dict):
        found = _text(str(leg.get("event_id") or leg.get("eventId") or ""))
        if found:
            return found
    return str(fallback) if fallback is not None else ""


def _identity(leg):
    """Exact selection identity: fixture, market, specifier, outcome."""
    return (
        _event_id(leg),
        _text(leg.get("market") or leg.get("market_name")) or "",
        str(leg.get("specifier") or ""),
        _text(leg.get("outcome")) or "",
    )


def _edge(leg):
    """Model edge, persisted value first, else probability minus implied.

    The persisted leg from slice 1 has no edge field, so the builder
    derives it from the two persisted numbers: engine chance in (0, 1)
    minus one over the frozen odds. Nothing outside the leg is read.
    """
    if not isinstance(leg, dict):
        return None
    if _is_number(leg.get("edge")):
        return float(leg["edge"])
    probability = _probability(leg.get("probability"))
    odds = leg.get("odds")
    if probability is None or not _is_number(odds) or float(odds) <= 1.0:
        return None
    return probability - (1.0 / float(odds))


def _kickoff_key(leg):
    kickoff = _text(leg.get("kickoff")) if isinstance(leg, dict) else None
    return kickoff or "\uffff"


def _oracle_problem(leg):
    """Name why an Oracle leg cannot sit in the Oracle rank queue.

    Slice 1 persisted rankable and unrankable_reason; this function
    recomputes the same gate from the leg fields so a leg cannot become
    rankable by a stale flag. Story strength is optional by design.
    """
    if not isinstance(leg, dict):
        return "oracle_leg_absent"
    if leg.get("rankable") is False:
        return (_text(leg.get("unrankable_reason"))
                or "oracle_rank_fields_missing")
    missing = []
    if _tier(leg.get("data_tier")) is None:
        missing.append("data_tier")
    if _text(leg.get("story_family")) is None:
        missing.append("story_family")
    if _probability(leg.get("p_stats")) is None:
        missing.append("p_stats")
    if not _is_number(leg.get("delta_p")):
        missing.append("delta_p")
    if missing:
        return "oracle_rank_fields_missing: " + ", ".join(missing)
    return None


def _story_strength(leg):
    value = leg.get("story_strength") if isinstance(leg, dict) else None
    return float(value) if _is_number(value) else None


def _story_percentiles(oracle_legs):
    """Midrank percentile of story strength inside each story family.

    Higher strength gives a higher percentile. Equal strengths inside a
    family share one percentile. Only measured strengths count, and a
    family with one measured leg gives it 0.5. Ordering by this number
    is identical to ordering by strength inside the family; the
    percentile exists so families compare on one 0 to 1 scale.
    """
    by_family = {}
    for leg in oracle_legs:
        strength = _story_strength(leg)
        if strength is None:
            continue
        family = _text(leg.get("story_family"))
        if family is None:
            continue
        by_family.setdefault(family, []).append(strength)
    percentiles = {}
    for family, values in by_family.items():
        ordered = sorted(values)
        total = len(ordered)
        for value in set(ordered):
            below = sum(1 for v in ordered if v < value)
            equal = sum(1 for v in ordered if v == value)
            percentiles[(family, value)] = (below + 0.5 * equal) / total
    out = []
    for leg in oracle_legs:
        strength = _story_strength(leg)
        family = _text(leg.get("story_family"))
        out.append(None if strength is None or family is None
                   else percentiles[(family, strength)])
    return out


def oracle_rank_key(leg, percentile=None):
    """Total order for Oracle only and the Oracle half.

    Primary key when story strength is present:
        (data tier, 0, -percentile, -stats chance, event identity)
    Fallback when story strength is absent:
        (data tier, 1, -stats chance, -delta, event identity)
    A smaller tuple ranks higher. Probability never replaces the story
    rank for a leg that carries strength.
    """
    tier = _tier(leg.get("data_tier"))
    if tier is None:
        raise ValueError("oracle leg without data tier is unrankable")
    identity = _event_id(leg)
    stats = _probability(leg.get("p_stats"))
    if stats is None:
        raise ValueError("oracle leg without stats chance is unrankable")
    if percentile is not None:
        return (tier, 0, -float(percentile), -stats, identity)
    delta = float(leg.get("delta_p"))
    return (tier, 1, -stats, -delta, identity)


def goat_rank_key(leg):
    """GOAT only order: probability, edge, kickoff, event identity."""
    probability = _probability(leg.get("probability"))
    if probability is None:
        raise ValueError("goat leg without probability cannot be ranked")
    edge = _edge(leg)
    return (-probability,
            -(edge if edge is not None else float("-inf")),
            _kickoff_key(leg), _event_id(leg))


def arbiter_rank_key(leg):
    """Arbiter Best 40 order: probability, edge, kickoff, event identity."""
    probability = _probability(leg.get("probability"))
    if probability is None:
        raise ValueError("arbiter final without probability cannot be ranked")
    edge = _edge(leg)
    return (-probability,
            -(edge if edge is not None else float("-inf")),
            _kickoff_key(leg), _event_id(leg))


def _agreement_rank_key(pair):
    goat, oracle = pair["goat"], pair["oracle"]
    goat_p = _probability(goat.get("probability"))
    oracle_p = _probability(oracle.get("probability"))
    weaker = min(goat_p, oracle_p)
    mean = (goat_p + oracle_p) / 2.0
    edges = [e for e in (_edge(goat), _edge(oracle)) if e is not None]
    edge = sum(edges) / len(edges) if edges else None
    return (-weaker, -mean,
            -(edge if edge is not None else float("-inf")),
            _kickoff_key(goat), _event_id(goat))


def _identifier(leg):
    """Plain copy of the identity and price fields a leg carries.

    No code, no link, no booking claim is added here. Engine origin is
    always printed. Unknown origin is refused by name upstream.
    """
    out = {
        "engine": leg.get("engine"),
        "event_id": _event_id(leg),
        "market": leg.get("market") or leg.get("market_name"),
        "specifier": leg.get("specifier") or "",
        "outcome": leg.get("outcome"),
        "market_id": leg.get("market_id"),
        "odds": leg.get("odds"),
        "probability": leg.get("probability"),
        "kickoff": leg.get("kickoff"),
    }
    for key in ("booking_identity_fault",):
        if key in leg:
            out[key] = leg.get(key)
    return out


def _excluded(event_id, reason, **extra):
    record = {"event_id": event_id, "reason": reason}
    record.update(extra)
    return record


def _normalise(fixtures):
    """Sort fixtures by event identity and report duplicate fixtures.

    Duplicate fixture rows would allow one fixture twice in one code, so
    the first row in sorted event order is kept and the repeats are
    named. Input order never changes the result.
    """
    rows = [f for f in (fixtures or []) if isinstance(f, dict)]
    # Tie-break equal event identities by canonical content, never by
    # input position, so a shuffled input with a duplicate fixture
    # keeps the same row and reports the same exclusion.
    rows.sort(key=lambda f: (
        _event_id(f, ""), json.dumps(f, sort_keys=True, default=str)))
    kept, duplicates = [], []
    seen = set()
    for fixture in rows:
        event = _event_id(None, fixture.get("event_id")
                          or fixture.get("eventId") or "")
        if not event:
            duplicates.append(_excluded("", "fixture_missing_event_id"))
            continue
        if event in seen:
            duplicates.append(_excluded(event, "duplicate_fixture"))
            continue
        seen.add(event)
        kept.append((event, fixture))
    return kept, duplicates


def _engine_leg(fixture, engine):
    legs = fixture.get("engine_legs")
    if not isinstance(legs, dict):
        return None
    leg = legs.get(engine)
    return leg if isinstance(leg, dict) else None


def _build_oracle(kept, duplicate_excluded):
    candidates, excluded = [], []
    for event, fixture in kept:
        leg = _engine_leg(fixture, "oracle")
        if leg is None:
            continue
        engine = leg.get("engine")
        if engine not in (None, "oracle"):
            excluded.append(_excluded(event, "unknown_engine_origin: %s"
                                      % engine))
            continue
        problem = _oracle_problem(leg)
        if problem:
            excluded.append(_excluded(event, problem))
            continue
        candidates.append(dict(leg, event_id=event, engine="oracle"))
    percentiles = _story_percentiles(candidates)
    ranked = sorted(
        [(candidates[i], percentiles[i]) for i in range(len(candidates))],
        key=lambda pair: oracle_rank_key(pair[0], pair[1]))
    legs = []
    for leg, percentile in ranked[:CAP]:
        item = _identifier(leg)
        item["origin"] = "oracle"
        item["rank"] = {
            "data_tier": _tier(leg.get("data_tier")),
            "story_family": _text(leg.get("story_family")),
            "story_strength": _story_strength(leg),
            "story_percentile": percentile,
            "p_stats": _probability(leg.get("p_stats")),
            "delta_p": float(leg.get("delta_p")),
            "fallback_no_strength": percentile is None,
        }
        legs.append(item)
    return legs, excluded + duplicate_excluded


def _build_goat(kept, duplicate_excluded):
    candidates, excluded = [], []
    for event, fixture in kept:
        leg = _engine_leg(fixture, "goat")
        if leg is None:
            continue
        engine = leg.get("engine")
        if engine not in (None, "goat"):
            excluded.append(_excluded(event, "unknown_engine_origin: %s"
                                      % engine))
            continue
        if _probability(leg.get("probability")) is None:
            excluded.append(_excluded(event, "goat_probability_missing"))
            continue
        candidates.append(dict(leg, event_id=event, engine="goat"))
    ranked = sorted(candidates, key=goat_rank_key)
    legs = []
    for leg in ranked[:CAP]:
        item = _identifier(leg)
        item["origin"] = "goat"
        item["edge"] = _edge(leg)
        legs.append(item)
    return legs, excluded + duplicate_excluded


def _ranked_oracle_ordered(kept):
    candidates = []
    for event, fixture in kept:
        leg = _engine_leg(fixture, "oracle")
        if leg is None or leg.get("engine") not in (None, "oracle"):
            continue
        if _oracle_problem(leg):
            continue
        candidates.append(dict(leg, event_id=event, engine="oracle"))
    percentiles = _story_percentiles(candidates)
    pairs = [(candidates[i], percentiles[i]) for i in range(len(candidates))]
    pairs.sort(key=lambda pair: oracle_rank_key(pair[0], pair[1]))
    return [pair[0] for pair in pairs]


def _ranked_goat_ordered(kept):
    candidates = []
    for event, fixture in kept:
        leg = _engine_leg(fixture, "goat")
        if leg is None or leg.get("engine") not in (None, "goat"):
            continue
        if _probability(leg.get("probability")) is None:
            continue
        candidates.append(dict(leg, event_id=event, engine="goat"))
    return sorted(candidates, key=goat_rank_key)


def _build_combined(kept, duplicate_excluded):
    """Oracle best 20 plus GOAT best 20, one leg per fixture, refill.

    Shared fixtures are decided by each leg's position inside its own
    half, smaller position keeping the fixture. An exact position tie
    keeps the Oracle leg because Oracle is the primary layer, and the
    tie is printed in the census so it is never silent. Refill walks
    both halves in rank order and skips every fixture already in the
    slip. A half that runs out ships short with the count named.
    """
    oracle_all = _ranked_oracle_ordered(kept)
    goat_all = _ranked_goat_ordered(kept)
    oracle_top = oracle_all[:HALF_CAP]
    goat_top = goat_all[:HALF_CAP]
    oracle_pos = {_event_id(leg): index
                  for index, leg in enumerate(oracle_top)}
    goat_pos = {_event_id(leg): index for index, leg in enumerate(goat_top)}
    census = {"rank_ties_kept_by_oracle": [], "shared_fixtures": [],
              "refills": {"oracle": [], "goat": []},
              "collisions_skipped": {"oracle": [], "goat": []}}
    chosen = {"oracle": [], "goat": []}
    used = set()
    for leg in oracle_top:
        event = _event_id(leg)
        if event in goat_pos and event in oracle_pos:
            census["shared_fixtures"].append(event)
            oracle_rank = oracle_pos[event]
            goat_rank = goat_pos[event]
            if oracle_rank <= goat_rank:
                if oracle_rank == goat_rank:
                    census["rank_ties_kept_by_oracle"].append(event)
                chosen["oracle"].append(dict(leg, _refilled=False))
                used.add(event)
            else:
                chosen["goat"].append(dict(goat_top[goat_rank],
                                           _refilled=False))
                used.add(event)
        elif event not in used:
            chosen["oracle"].append(dict(leg, _refilled=False))
            used.add(event)
    for leg in goat_top:
        event = _event_id(leg)
        if event in oracle_pos:
            continue
        if event not in used:
            chosen["goat"].append(dict(leg, _refilled=False))
            used.add(event)
    # Refill both halves from rank HALF_CAP onward. At each step the
    # next candidate with the smaller position within its own half
    # claims first; a taken fixture is skipped and named.
    oracle_next = list(range(HALF_CAP, len(oracle_all)))
    goat_next = list(range(HALF_CAP, len(goat_all)))
    while (len(chosen["oracle"]) < HALF_CAP and oracle_next) or \
            (len(chosen["goat"]) < HALF_CAP and goat_next):
        pending = []
        if len(chosen["oracle"]) < HALF_CAP and oracle_next:
            pending.append(("oracle", oracle_next[0]))
        if len(chosen["goat"]) < HALF_CAP and goat_next:
            pending.append(("goat", goat_next[0]))
        if not pending:
            break
        pending.sort(key=lambda item: (item[1], 0 if item[0] == "oracle"
                                       else 1))
        half, index = pending[0]
        pool = oracle_all if half == "oracle" else goat_all
        leg = pool[index]
        if half == "oracle":
            oracle_next.pop(0)
        else:
            goat_next.pop(0)
        event = _event_id(leg)
        if event in used:
            census["collisions_skipped"][half].append(event)
            continue
        chosen[half].append(dict(leg, _refilled=True))
        used.add(event)
        census["refills"][half].append(event)
    legs = []
    for half in ("oracle", "goat"):
        for leg in chosen[half]:
            item = _identifier(leg)
            item["origin"] = half
            item["half"] = half
            item["refilled"] = bool(leg.get("_refilled"))
            if half == "oracle":
                item["rank"] = {
                    "data_tier": _tier(leg.get("data_tier")),
                    "story_family": _text(leg.get("story_family")),
                    "story_strength": _story_strength(leg),
                    "p_stats": _probability(leg.get("p_stats")),
                    "delta_p": float(leg.get("delta_p")),
                }
            else:
                item["edge"] = _edge(leg)
            legs.append(item)
    shortfalls = {}
    if len(chosen["oracle"]) < HALF_CAP:
        shortfalls["oracle"] = (
            "Oracle half short: %d of %d legs; %d rankable Oracle "
            "legs in pool, no non-colliding refill left"
            % (len(chosen["oracle"]), HALF_CAP, len(oracle_all)))
    if len(chosen["goat"]) < HALF_CAP:
        shortfalls["goat"] = (
            "GOAT half short: %d of %d legs; %d GOAT legs in pool, "
            "no non-colliding refill left"
            % (len(chosen["goat"]), HALF_CAP, len(goat_all)))
    return legs, list(duplicate_excluded), census, shortfalls


def _build_agreement(kept, duplicate_excluded):
    """Exact agreement only, near agreements excluded and named.

    Membership needs both engine legs with identical fixture, market,
    specifier, and outcome. Every other fixture is reported in the
    exclusion census with its reason, including Oracle No bet beside a
    GOAT pick and the engine the Arbiter chose where they differed.
    """
    pairs, excluded = [], []
    for event, fixture in kept:
        goat = _engine_leg(fixture, "goat")
        oracle = _engine_leg(fixture, "oracle")
        final = fixture.get("final") if isinstance(
            fixture.get("final"), dict) else {}
        chosen_engine = final.get("chosen_engine")
        if goat is not None and goat.get("engine") not in (None, "goat"):
            excluded.append(_excluded(
                event, "unknown_engine_origin: %s" % goat.get("engine")))
            continue
        if oracle is not None and oracle.get("engine") not in (
                None, "oracle"):
            excluded.append(_excluded(
                event, "unknown_engine_origin: %s" % oracle.get("engine")))
            continue
        if goat is None and oracle is None:
            excluded.append(_excluded(event, "no_engine_pick",
                                      arbiter_chosen=chosen_engine))
            continue
        if oracle is None:
            excluded.append(_excluded(event, "oracle_no_bet",
                                      arbiter_chosen=chosen_engine))
            continue
        if goat is None:
            excluded.append(_excluded(event, "no_goat_pick",
                                      arbiter_chosen=chosen_engine))
            continue
        goat_leg = dict(goat, event_id=event, engine="goat")
        oracle_leg = dict(oracle, event_id=event, engine="oracle")
        goat_id, oracle_id = _identity(goat_leg), _identity(oracle_leg)
        if goat_id[1:] != oracle_id[1:] or goat_id[0] != event \
                or oracle_id[0] != event:
            if goat_id[1] != oracle_id[1]:
                reason = "same_fixture_different_market"
            elif goat_id[2] != oracle_id[2]:
                reason = "same_market_different_line"
            elif goat_id[3] != oracle_id[3]:
                reason = "same_market_different_outcome"
            else:
                reason = "near_agreement_other"
            excluded.append(_excluded(event, reason,
                                      arbiter_chosen=chosen_engine,
                                      goat=_identity(goat)[1:],
                                      oracle=_identity(oracle)[1:]))
            continue
        if _probability(goat.get("probability")) is None or \
                _probability(oracle.get("probability")) is None:
            excluded.append(_excluded(
                event, "agreement_probability_missing",
                arbiter_chosen=chosen_engine))
            continue
        pairs.append({"goat": goat_leg, "oracle": oracle_leg,
                      "event": event, "fixture": fixture})
    pairs.sort(key=_agreement_rank_key)
    legs = []
    for pair in pairs[:CAP]:
        goat, oracle = pair["goat"], pair["oracle"]
        goat_p = _probability(goat.get("probability"))
        oracle_p = _probability(oracle.get("probability"))
        gap = abs(oracle_p - goat_p)
        goat_odds, oracle_odds = goat.get("odds"), oracle.get("odds")
        if _is_number(goat_odds) and _is_number(oracle_odds) \
                and float(goat_odds) == float(oracle_odds):
            odds = goat_odds
            odds_mismatch = None
        else:
            odds = None
            odds_mismatch = [goat_odds, oracle_odds]
        agreement = pair["fixture"].get("engine_legs", {}).get(
            "agreement") or {}
        item = {
            "engine": "agreement",
            "origin": "oracle+goat",
            "event_id": pair["event"],
            "market": oracle.get("market") or oracle.get("market_name"),
            "specifier": oracle.get("specifier") or "",
            "outcome": oracle.get("outcome"),
            "market_id": oracle.get("market_id")
            if oracle.get("market_id") == goat.get("market_id")
            else None,
            "odds": odds,
            "odds_mismatch": odds_mismatch,
            "probability": min(goat_p, oracle_p),
            "goat_probability": goat_p,
            "oracle_probability": oracle_p,
            "weaker_probability": min(goat_p, oracle_p),
            "mean_probability": (goat_p + oracle_p) / 2.0,
            "gap": gap,
            "stamped": bool(agreement.get("stamped")),
            "strong": bool(agreement.get("strong")),
            "kickoff": goat.get("kickoff") or oracle.get("kickoff"),
        }
        legs.append(item)
    return legs, excluded + duplicate_excluded


def _build_arbiter(kept, duplicate_excluded):
    """Arbiter final signed selections only, probability first."""
    candidates, excluded = [], []
    for event, fixture in kept:
        final = fixture.get("final")
        if not isinstance(final, dict):
            excluded.append(_excluded(event, "no_signed_arbiter_final"))
            continue
        if fixture.get("arbiter_final") is False or \
                final.get("source") != "arbiter_final":
            excluded.append(_excluded(event, "unsigned_arbiter_leg_refused"))
            continue
        leg = dict(final, event_id=event)
        if _text(leg.get("market") or leg.get("market_name")) is None or \
                _text(leg.get("outcome")) is None:
            excluded.append(_excluded(event, "arbiter_final_identity_missing"))
            continue
        if _probability(leg.get("probability")) is None:
            excluded.append(_excluded(event, "arbiter_probability_missing"))
            continue
        candidates.append(leg)
    ranked = sorted(candidates, key=arbiter_rank_key)
    legs, chosen_split = [], {"goat": 0, "oracle": 0, "unknown": 0}
    for leg in ranked[:CAP]:
        item = _identifier(leg)
        item["origin"] = "arbiter"
        item["chosen_engine"] = leg.get("chosen_engine")
        item["edge"] = _edge(leg)
        if "claimed_probability_status" in leg:
            item["claimed_probability_status"] = leg[
                "claimed_probability_status"]
        chosen = leg.get("chosen_engine")
        chosen_split[chosen if chosen in ("goat", "oracle")
                     else "unknown"] += 1
        legs.append(item)
    return legs, excluded + duplicate_excluded, chosen_split


def _row(key, legs, excluded, shortfalls=None, pool_note=None):
    """One Best 40 slip row in report shape, never padded, no code."""
    shortfalls = shortfalls or {}
    reasons = [shortfalls[k] for k in sorted(shortfalls)]
    if len(legs) < CAP:
        if not reasons:
            if not legs:
                text = "no lawful selection in pool (cap %d)" % CAP
            else:
                text = ("short: %d of %d legs; pool exhausted (cap %d)"
                        % (len(legs), CAP, CAP))
            if pool_note:
                text = text + "; " + pool_note
            reasons.append(text)
        reason = ("empty: " if not legs else "") + "; ".join(reasons)
    else:
        reason = None
    return {
        "category": key,
        "name": CATEGORY_DISPLAY[key],
        "key": CATEGORY_KEYS[key],
        "gate_class": GATE_CLASS,
        "cap": CAP,
        "rank_rule": RANK_RULES[key],
        "legs": legs,
        "leg_count": len(legs),
        "short": len(legs) < CAP,
        "shortfall_reason": reason,
        "empty_reason": reason if not legs else None,
        "excluded": excluded,
        "excluded_count": len(excluded),
        # A codeless row carries no code and no link, ever.
        "code": None,
        "load_url": None,
        "status": "ready" if legs else "empty",
    }


def _alias_groups(rows):
    """Identical non-empty leg sets alias to one code, named by key."""
    by_set = {}
    for key in CATEGORY_ORDER:
        legs = rows[key]["legs"]
        if not legs:
            continue
        signature = tuple(sorted(
            (leg["event_id"], leg["market"], leg.get("specifier") or "",
             leg["outcome"]) for leg in legs))
        by_set.setdefault(signature, []).append(key)
    groups = []
    primary_of = {}
    for keys in by_set.values():
        if len(keys) > 1:
            ordered = [k for k in CATEGORY_ORDER if k in keys]
            for key in ordered[1:]:
                primary_of[key] = ordered[0]
            groups.append({"categories": ordered,
                           "leg_count": rows[ordered[0]]["leg_count"]})
    groups.sort(key=lambda g: CATEGORY_ORDER.index(g["categories"][0]))
    return groups, primary_of


def build_best40(fixtures, cap=CAP):
    """Build all five Best 40 rows from persisted engine legs.

    Every row is optional gate class. Short or empty rows print their
    reason and carry no code and no link. The returned census prints
    pool counts, every excluded leg with its reason, the agreement
    exclusion counts, the combined refill and collision details, the
    Arbiter chosen engine split, and alias groups. No booking happens
    here and odds are read from the frozen legs, never refetched.
    """
    if isinstance(cap, bool) or not isinstance(cap, int) or \
            cap < 1 or cap > MAX_LEGS_PER_SLIP or cap != CAP:
        raise ValueError("Best 40 cap is settled at 40, never above 50")
    kept, duplicates = _normalise(fixtures)
    oracle_legs, oracle_excluded = _build_oracle(kept, duplicates)
    goat_legs, goat_excluded = _build_goat(kept, duplicates)
    combined_legs, combined_excluded, combined_census, combined_short = \
        _build_combined(kept, duplicates)
    agreement_legs, agreement_excluded = _build_agreement(kept, duplicates)
    arbiter_legs, arbiter_excluded, split = _build_arbiter(kept, duplicates)
    oracle_present = sum(1 for _, f in kept
                         if _engine_leg(f, "oracle") is not None)
    oracle_note = ("Oracle pool %d rankable, %d present, %d No bet"
                   % (len(_ranked_oracle_ordered(kept)), oracle_present,
                      len(kept) - oracle_present))
    rows = {
        ORACLE_ONLY: _row(ORACLE_ONLY, oracle_legs, oracle_excluded,
                          pool_note=oracle_note),
        GOAT_ONLY: _row(GOAT_ONLY, goat_legs, goat_excluded,
                        pool_note="GOAT pool %d lawful legs"
                        % len(_ranked_goat_ordered(kept))),
        COMBINED: _row(COMBINED, combined_legs, combined_excluded,
                       combined_short),
        AGREEMENT: _row(AGREEMENT, agreement_legs, agreement_excluded,
                        pool_note="agreement exact count %d of %d fixtures; "
                        "%s" % (len(agreement_legs), len(kept),
                                 oracle_note)),
        ARBITER: _row(ARBITER, arbiter_legs, arbiter_excluded,
                      pool_note="signed Arbiter finals %d"
                      % len(arbiter_legs)),
    }
    rows[ARBITER]["chosen_engine_split"] = split
    alias_groups, primary_of = _alias_groups(rows)
    for key in CATEGORY_ORDER:
        rows[key]["alias_of"] = primary_of.get(key)
    agreement_counts = {}
    for item in agreement_excluded:
        reason = item["reason"]
        agreement_counts[reason] = agreement_counts.get(reason, 0) + 1
    census = {
        "category_order": list(CATEGORY_ORDER),
        "gate_class": GATE_CLASS,
        "cap": CAP,
        "half_cap": HALF_CAP,
        "max_legs_per_slip": MAX_LEGS_PER_SLIP,
        "fixtures_read": len(kept),
        "pool_counts": {
            "goat_legs": len(_ranked_goat_ordered(kept)),
            "oracle_legs": sum(
                1 for _, f in kept
                if _engine_leg(f, "oracle") is not None),
            "oracle_rankable": len(_ranked_oracle_ordered(kept)),
            "oracle_unrankable": sum(
                1 for item in oracle_excluded
                if str(item.get("reason", "")).startswith(
                    "oracle_rank_fields_missing")),
            "agreement_exact": len(agreement_legs),
            "arbiter_final": len(arbiter_legs),
        },
        "category_counts": {
            key: {"legs": rows[key]["leg_count"],
                  "short": rows[key]["short"],
                  "reason": rows[key]["shortfall_reason"],
                  "excluded": rows[key]["excluded_count"]}
            for key in CATEGORY_ORDER},
        "agreement_exclusions": agreement_counts,
        "agreement_exclusion_detail": agreement_excluded,
        "combined": combined_census,
        "arbiter_chosen_engine_split": split,
        "alias_groups": alias_groups,
    }
    return {"policy": {
        "categories": list(CATEGORY_ORDER),
        "gate_class": GATE_CLASS,
        "cap": CAP,
        "half_cap": HALF_CAP,
        "rank_rules": dict(RANK_RULES),
    }, "categories": rows, "census": census}


def empty_majority_inputs(result):
    """Names for slice 2 gate tests: optional rows never enter the gate.

    The empty majority gate denominator is exactly the thirteen core
    categories. This helper returns the five Best 40 names on the
    optional side and the core list unchanged, so a board with all five
    empty and core populated still ships.
    """
    rows = result["categories"] if isinstance(result, dict) else {}
    optional_names = [rows[k]["key"] for k in CATEGORY_ORDER
                      if k in rows]
    core_names = list(empty_majority_gate.CORE_CATEGORIES)
    return {
        "core_names": core_names,
        "core_denominator": len(core_names),
        "optional_names": optional_names,
        "optional_empty": [rows[k]["key"] for k in CATEGORY_ORDER
                           if k in rows and not rows[k]["legs"]],
        "overlap_with_core": sorted(set(optional_names) & set(core_names)),
        "gate_class": GATE_CLASS,
    }
