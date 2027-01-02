"""Arbiter live wiring: frozen bucket to record, slips, manifest.

This is the seam between the card contract, the deterministic core,
the final slip set and the booking guard. It is live. It chooses GOAT or Oracle for every fixture and
feeds final picks to slips and booking. It never places a stake.

Input is one bundle dict:
  packet        arbiter_card bucket packet, hash verified
  goat_cards    one card per fixture, card contract shape
  oracle_cards  one raw or contract card per fixture, untrusted
  now_ts        evaluation time, epoch seconds
  booking_ts    booking time used for the kickoff buffer
  board_id      manifest identity for the live record

Each card may carry a core dict with the evidence the scorecard
needs: engine version, odds age, raw probability, story and
coherence readings, honesty prior, evidence ids, fresh audit,
lower bound EV, slip score and pool tags. Missing evidence is not
invented. The core hard gates name it and that card cannot stand.
Fair probability is derived only from the frozen raw market odds
by removing the bookmaker margin across that market outcomes.

CLI: python3 arbiter_live.py bundle.json [out.json]
Default output is arbiter_live.json beside the bundle. No checker
is injected by the CLI, so a judge trigger falls back to the
deterministic evidence checker and scorecard and still chooses
GOAT or Oracle. That fallback is named on every record, in the
summary counts and in the presentation words, and no model fact
check is claimed. A caller with a registered checker route may
pass one to run_live. Keys stay in the Secure Vault, never in a
bundle.
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import arbiter_booking
import claimed_probability
import leg_parity
import arbiter_card
import arbiter_core
import arbiter_slips

CORE_FIELDS = (
    "engine_version", "odds_age_s", "raw_probability", "fair_probability",
    "ev_pct", "raw_edge_points", "claim_mismatch_points", "story_code",
    "story_alignment", "coherence", "honesty_prior", "pick_stable",
    "evidence_ids", "pivot_record", "lower_bound_ev", "slip_score", "tags",
    "probability_source", "p_push", "lb_basis", "oracle_imported_revision", "oracle_status",
    "lb_ev", "p_push_pct", "lb_chance", "lb_sd", "lb_shrink_weight",
    "lb_rank_score", "lb_proof_fault",
    "oracle_no_bet_reason", "oracle_missing_features", "oracle_warnings",
    "oracle_stats_src", "oracle_fixture_class",
    "oracle_data_tier", "oracle_story_family", "oracle_story_strength",
    "oracle_p_stats", "oracle_delta_p",
)
SECRET_KEY = re.compile(r"(key|token|secret|password|credential|auth)", re.I)


def _clean_core(raw):
    if not isinstance(raw, dict):
        return {}
    out = {}
    for name in CORE_FIELDS:
        if name in raw and not SECRET_KEY.search(name):
            out[name] = raw[name]
    audit = raw.get("audit")
    if isinstance(audit, dict):
        out["audit"] = {k: audit[k] for k in (
            "status", "ts", "leg", "odds", "evidence_ids", "method",
            "faults") if k in audit and not SECRET_KEY.search(k)}
    for name in ("thin_data", "data_tier", "evidence_source",
                 "market_family", "dc_odds"):
        if name in raw:
            out[name] = raw[name]
    return out


def _kickoff_ts(fixture):
    value = fixture.get("kickoff")
    if isinstance(value, (int, float)):
        return float(value)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _core_bucket(packet, fixture):
    legs = []
    for market in fixture["raw_markets"]:
        for outcome in market["outcomes"]:
            legs.append({"market": market["market_name"],
                         "specifier": market["specifier"],
                         "outcome": outcome["outcome"]})
    return {
        "event_id": str(fixture["event_id"]),
        "home": fixture["home"], "away": fixture["away"],
        "kickoff_ts": _kickoff_ts(fixture),
        "bucket_hash": packet["bucket_hash"],
        "legs": legs,
        "evidence_ids": list(fixture.get("evidence_ids") or []),
        # The full frozen fixture is the one common evidence
        # source for both cards. Arbiter core reads it and
        # never mutates it.
        "fixture": fixture,
    }


def _fair_probability(fixture, leg):
    """One fair-price definition, in arbiter_card.

    Overlapping outcomes are never normalised as a partition.
    """
    return arbiter_card.fair_probability(fixture, leg)

def _coverage_for_core(coverage):
    out = {}
    for name, value in (coverage or {}).items():
        try:
            number = float(value)
        except (TypeError, ValueError):
            out[name] = "missing"
            continue
        out[name] = "fresh" if number >= 0.75 else (
            "proxy" if number >= 0.25 else "missing")
    return out


def _core_card(clean, fixture, core):
    leg = clean.get("leg")
    core_leg = None
    if leg:
        # A missing specifier key is a named claimed fault at
        # signing, never a crash here and never empty string.
        core_leg = {"market": leg["market_name"],
                    "specifier": leg.get("specifier"),
                    "outcome": leg["outcome"]}
    # The audit leg is never invented here. An audit that does not
    # name the exact leg it judged stays unbound, and the core gate
    # names that fault instead of the joining layer hiding it.
    audit = dict(core.get("audit") or {})
    out = {
        "engine": clean["engine"],
        "engine_version": core.get("engine_version"),
        "event_id": clean["event_id"],
        "home": fixture["home"], "away": fixture["away"],
        "kickoff_ts": _kickoff_ts(fixture),
        "bucket_hash": clean["bucket_hash"],
        "verdict": clean["decision"],
        "leg": core_leg,
        "odds": clean.get("odds"),
        "odds_age_s": core.get("odds_age_s"),
        "raw_probability": core.get("raw_probability"),
        "interim_probability": clean.get("probability"),
        "fair_probability": core.get("fair_probability")
        or _fair_probability(fixture, leg),
        "story_code": core.get("story_code"),
        "story_alignment": core.get("story_alignment"),
        "coherence": core.get("coherence"),
        "honesty_prior": core.get("honesty_prior"),
        "pick_stable": core.get("pick_stable"),
        "coverage": _coverage_for_core(clean.get("coverage")),
        "evidence_ids": list(core.get("evidence_ids") or []),
        "audit": audit,
        "no_bet_reason": clean.get("no_bet_reason"),
        "pivot_from": clean.get("pivot_from"),
        "pivot_record": core.get("pivot_record"),
        "rationale": clean.get("rationale"),
        "probability_source": core.get("probability_source"),
        "p_push": core.get("p_push"),
        "market_family": core.get("market_family"),
    }
    for name in ("ev_pct", "raw_edge_points", "claim_mismatch_points"):
        if name in core:
            out[name] = core[name]
    return out


def _cards_by_event(cards, engine, packet, verified=None):
    out = {}
    for raw in cards or []:
        if not isinstance(raw, dict):
            raise ValueError("%s card is not an object" % engine)
        core = _clean_core(raw.get("core"))
        if engine == "oracle":
            clean = arbiter_card.adapt_oracle_card(
                raw, packet, verified=verified)
        else:
            clean = arbiter_card.validate_card(
                raw, packet, engine, verified=verified)
        event_id = clean["event_id"]
        if event_id in out:
            raise ValueError("duplicate %s card for event %s" % (engine, event_id))
        out[event_id] = (clean, core)
    return out


KNOWN_TAGS = {
    "verified", "singles", "over_1_5", "paired_scoring", "goals",
    "corners", "halves", "clean_sheet_yes", "plus_line_away", "value",
    "ev_plus", "lottery", "nonsenior", "overnight", "xg",
}


def _tags(clean, core, record):
    tags = {str(t) for t in (core.get("tags") or [])} & KNOWN_TAGS
    leg = clean.get("leg") or {}
    market = str(leg.get("market_name") or "").lower()
    specifier = str(leg.get("specifier") or "").lower()
    outcome = str(leg.get("outcome") or "").lower()
    tags.update(("singles", "lottery"))
    if (core.get("audit") or {}).get("status") == "SUPPORTED":
        tags.add("verified")
    if outcome == "over" and "1.5" in specifier:
        tags.update(("over_1_5", "paired_scoring"))
    if any(word in market for word in (
            "over/under", "total goals", "both teams to score", "btts", "gg")):
        tags.add("goals")
    if "corner" in market:
        tags.add("corners")
    if "half" in market:
        tags.add("halves")
    if "clean sheet" in market and outcome == "yes":
        tags.add("clean_sheet_yes")
    lower = core.get("lower_bound_ev")
    if isinstance(lower, (int, float)) and lower > 0:
        tags.update(("value", "ev_plus"))
    if record.get("badge") == "agreement":
        tags.add("verified")
    return sorted(tags)


def _bound_market_id(fixture, leg):
    """Exact market identifier for one offered leg, or None.

    Booking identity is market name, specifier and outcome. The
    identifier that books that identity lives on the frozen bucket
    market row. It is carried through only when exactly one
    identifier binds the exact market, specifier and outcome. No
    identifier, or two different identifiers for the same exact
    leg, binds nothing: the caller names the fault and the leg
    fails closed instead of booking a guessed market. On
    24 Dec 2026 the identifier was dropped here, the promotion
    writer nulled the booking identity, and Baku SC v Cabrayil
    shipped Double Chance with no market identifier at all.
    """
    ids = set()
    source_carries_ids = any(
        str(market.get("id") or market.get("market_id") or "").strip()
        for market in fixture.get("raw_markets") or [])
    for market in fixture.get("raw_markets") or []:
        if (market.get("market_name"), market.get("specifier")) != (
                leg.get("market_name"), leg.get("specifier")):
            continue
        if leg.get("outcome") not in {
                row.get("outcome")
                for row in market.get("outcomes") or []}:
            continue
        market_id = str(market.get("id")
                        or market.get("market_id") or "").strip()
        if market_id:
            ids.add(market_id)
    if len(ids) == 1:
        return ids.pop(), None
    if not source_carries_ids:
        # A slim source that carries no identifiers at all has
        # absent data, not a broken binding. The identifier stays
        # empty and the board validator still fences any board
        # that ships it. A source that carries identifiers, where
        # this exact leg binds none or binds two, is the broken
        # identity that fails closed by name.
        return None, None
    return None, (
        "booking_identity_unbindable: no exact market "
        "identifier in the frozen bucket for %s %s %s"
        % (leg.get("market_name"), leg.get("specifier"),
           leg.get("outcome")))


def _is_number(value):
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and value == value and abs(float(value)) != float("inf"))


def _stamp_leg_proof(out, core):
    """Atomic lower bound proof on one persisted leg.

    Producer proof stamp, 30 Dec 2026: the persisted engine
    leg and the Arbiter final are where Best 40 reads proof,
    and both carried a bare core lower_bound_ev that Oracle
    chosen legs never had, so the categories emptied as
    lb_proof_missing. Stamp from this exact leg identity,
    probability and odds only, never the other engine leg.
    The card core syncs to the same stamp, so the record,
    the final pick and the engine leg cannot disagree. A
    missing probability or odds fails closed on the leg
    with lb_proof_fault named and no partial triple.
    """
    fault = leg_parity.stamp_lb_proof(out)
    if isinstance(core, dict):
        for key in ("lower_bound_ev", "lb_ev", "lb_basis",
                    "p_push", "p_push_pct", "lb_chance", "lb_sd",
                    "lb_shrink_weight", "lb_rank_score"):
            core[key] = out.get(key)
        if fault:
            core["lb_proof_fault"] = fault
        else:
            core.pop("lb_proof_fault", None)
    return out


def _persisted_engine_leg(clean, core, fixture):
    """One full engine leg for the board record, or None.

    Best 40 slice 1. A pick card persists its exact identity,
    market identifier, frozen odds, engine probability, the
    de-vigged fair implied probability slip admission judges
    coherence against, kickoff and engine name. Without the
    implied probability coherence reads unproven and admission
    fails closed on every Best 40 leg, as on 29 Dec 2026. An
    Oracle leg also persists its rank fields
    and names itself unrankable, with each missing field named,
    when any rank field is absent. It is never ranked on
    probability as a quiet fallback. A no bet card persists
    None, never a substitute leg.
    """
    if not isinstance(clean, dict) or clean.get("decision") != "pick":
        return None
    leg = clean.get("leg") or {}
    if not leg.get("market_name") or not leg.get("outcome"):
        return None
    market_id, identity_fault = _bound_market_id(fixture, leg)
    out = {
        "engine": clean.get("engine"),
        # Source is the engine origin, 30 Dec 2026, so every
        # downstream Best 40 leg prints where it came from
        # without dressing an engine leg as a signed final.
        "source": clean.get("engine"),
        "event_id": str(clean.get("event_id")),
        "market": leg.get("market_name"),
        "specifier": leg.get("specifier") or "",
        "outcome": leg.get("outcome"),
        "market_id": market_id,
        "booking_identity_fault": identity_fault,
        "odds": clean.get("odds"),
        "probability": clean.get("probability"),
        # Same fair price source the core card and the arm
        # record use. Absent stays absent, never invented from
        # the odds inverse, and admission then fails closed.
        "implied_prob": (core or {}).get("fair_probability")
        or _fair_probability(fixture, leg),
        "kickoff": fixture.get("kickoff"),
        "lower_bound_ev": (core or {}).get("lower_bound_ev"),
        "lb_ev": (core or {}).get("lower_bound_ev"),
        "lb_basis": (core or {}).get("lb_basis"),
        "p_push": (core or {}).get("p_push"),
    }
    # Exact-leg audit and odds age carry, 2 Jan 2027: the card
    # core holds a fresh audit re-derived for this exact leg,
    # but the persisted leg dropped it, so the slip contract
    # judged every Best 40 leg audit_missing and all five
    # categories shipped empty. Stamp the bound audit in the
    # shape the release gate reads, naming the audited event,
    # market, specifier, outcome and odds from the audit
    # itself. A failed re-derivation stays NOT_SUPPORTED with
    # its faults named, an audit of a different leg or price
    # is never dressed as supported, and no leg borrows the
    # signed final audit. Odds age rides from the same core
    # so the next exclusion is not odds_age_missing.
    core = core or {}
    audit = core.get("audit")
    if isinstance(audit, dict) and audit:
        audit_leg = audit.get("leg") \
            if isinstance(audit.get("leg"), dict) else {}
        audited = (
            str(audit_leg.get("market_name")
                or audit_leg.get("market") or ""),
            str(audit_leg.get("specifier") or ""),
            str(audit_leg.get("outcome") or ""))
        _raw_faults = audit.get("faults")
        faults = [str(f)[:128] for f in _raw_faults
                  if type(f) is str and len(f) <= 128][:20] \
            if isinstance(_raw_faults, (list, tuple)) else []
        if "faults" in audit and (
                not isinstance(_raw_faults, (list, tuple))
                or len(faults) != len(_raw_faults or [])):
            # Malformed faults shape fails closed, 2 Jan
            # 2027 security review.
            faults.append("faults_unreadable")
        audit_event = audit_leg.get("eventId") \
            or audit_leg.get("event_id") \
            or audit.get("eventId") or audit.get("event_id")
        identity_ok = audited == (
            str(out["market"]), str(out["specifier"]),
            str(out["outcome"])) and (
                audit_event is None
                or str(audit_event) == str(out["event_id"]))
        odds_ok = _is_number(audit.get("odds")) \
            and _is_number(out.get("odds")) \
            and abs(float(audit["odds"])
                    - float(out["odds"])) <= 1e-9
        if not identity_ok and \
                "audit_identity_mismatch" not in faults:
            faults.append("audit_identity_mismatch")
        if not odds_ok and "audit_odds_mismatch" not in faults:
            faults.append("audit_odds_mismatch")
        supported = audit.get("status") == "SUPPORTED" \
            and identity_ok and odds_ok and not faults
        out["goal_verifier"] = {"evidence_audit": {
            "verdict": "SUPPORTED" if supported
            else "NOT_SUPPORTED",
            "faults": faults,
            "audited_eventId": out["event_id"],
            "audited_market": audited[0] or None,
            "audited_specifier": audited[1],
            "audited_outcome": audited[2] or None,
            "audited_odds": audit.get("odds"),
            "method": audit.get("method"),
            "evidence_ids": [
                str(e)[:128]
                for e in audit.get("evidence_ids")
                if type(e) is str][:20]
            if isinstance(audit.get("evidence_ids"),
                          (list, tuple)) else [],
            "audited_at_ts": audit.get("ts"),
            "evidence_key": {
                "eventId": out["event_id"],
                "market": audited[0] or None,
                "specifier": audited[1],
                "outcome": audited[2] or None,
                "odds": audit.get("odds")},
        }}
    age_s = core.get("odds_age_s")
    if _is_number(age_s) and float(age_s) >= 0:
        out["odds_age_hours"] = round(float(age_s) / 3600.0, 6)
    if clean.get("engine") == "oracle":
        core = core or {}
        rank = {
            "data_tier": core.get("oracle_data_tier"),
            "story_family": core.get("oracle_story_family"),
            "story_strength": core.get("oracle_story_strength"),
            "p_stats": core.get("oracle_p_stats"),
            "delta_p": core.get("oracle_delta_p"),
        }
        # Story strength may be absent by design. The Oracle
        # rank method then falls back to data tier, stats chance
        # and delta, so only the other four fields gate rankable.
        missing = [name for name in
                   ("data_tier", "story_family", "p_stats", "delta_p")
                   if rank[name] is None
                   or (name != "story_family"
                       and not _is_number(rank[name]))]
        out.update(rank)
        out["rankable"] = not missing
        out["unrankable_reason"] = (
            None if not missing else
            "oracle_rank_fields_missing: " + ", ".join(missing))
    return _stamp_leg_proof(out, core)


def engine_legs(goat_clean, goat_core, oracle_clean, oracle_core,
                fixture, record):
    """Both persisted engine legs plus agreement detail.

    Exact agreement means identical market, specifier and
    outcome on both pick cards, whatever the chance gap. The
    stamped flag keeps its current meaning from the Arbiter
    record, same leg with chances within ten points, and both
    chances plus the gap persist so a weak exact agreement
    prints its weakness instead of hiding behind the label.
    """
    goat = _persisted_engine_leg(goat_clean, goat_core, fixture)
    oracle = _persisted_engine_leg(oracle_clean, oracle_core, fixture)
    exact = bool(
        goat and oracle
        and (goat["market"], goat["specifier"], goat["outcome"])
        == (oracle["market"], oracle["specifier"], oracle["outcome"]))
    goat_p = goat.get("probability") if goat else None
    oracle_p = oracle.get("probability") if oracle else None
    gap = (abs(float(goat_p) - float(oracle_p))
           if _is_number(goat_p) and _is_number(oracle_p) else None)
    record = record or {}
    return {
        "goat": goat,
        "oracle": oracle,
        "agreement": {
            "exact": exact,
            "goat_probability": goat_p,
            "oracle_probability": oracle_p,
            "gap": gap,
            "stamped": bool(arbiter_core.agreement_fact(record)),
            "strong": record.get("strong_agreement") is True,
        },
    }


def _final_pick(clean, core, record, fixture, bucket_hash=None,
                signing=None):
    if not record.get("chosen") or clean.get("decision") != "pick":
        return None
    leg = clean["leg"]
    market_id, identity_fault = _bound_market_id(fixture, leg)
    score = core.get("slip_score")
    if not isinstance(score, (int, float)):
        chosen = record["chosen"]
        score = record["scores"][chosen]["total"]
    # Odds provenance, stamped where the final pick is made. The
    # odds are the exact frozen bucket odds, so the bucket hash
    # is a truthful snapshot identity when acquisition recorded
    # no snapshot of its own. Retrieval time is carried only
    # when the bucket fixture recorded it. It is never invented
    # from the Arbiter run time.
    provenance = {}
    if fixture.get("odds_retrieved_at"):
        provenance["odds_retrieved_at"] = str(
            fixture["odds_retrieved_at"])
    if fixture.get("odds_snapshot_id"):
        provenance["odds_snapshot_id"] = str(
            fixture["odds_snapshot_id"])
    elif bucket_hash:
        provenance["odds_snapshot_id"] = "bucket:%s" % bucket_hash
    provenance["odds_source"] = str(
        fixture.get("odds_source") or "frozen_bucket")
    # Claimed probability v1 is created at signing from the chosen
    # clean card probability only. Verdict confidence, fair price,
    # and odds inverse never fill it. Without a signing context the
    # claim is absent by name, never invented.
    claimed = None
    claimed_status = "missing"
    claimed_reason = "claimed_probability_signing_context_absent"
    if signing:
        _identity = {"event_id": clean.get("event_id"),
                     "market": leg.get("market_name"),
                     "outcome": leg.get("outcome")}
        if "specifier" in leg:
            _identity["specifier"] = leg.get("specifier")
        try:
            claimed = claimed_probability.build_claimed_probability(
                probability_fraction=clean.get("probability"),
                chosen_engine=clean.get("engine"),
                identity=_identity,
                board_date=signing.get("board_date"),
                generation_id=signing.get("generation_id"),
                generation_binding_limit=signing.get(
                    "generation_binding_limit"),
                signed_at_wat=signing.get("signed_at_wat"),
                source_card_field="clean.probability",
                probability_source=core.get("probability_source"),
                push_probability_fraction=core.get("p_push"),
                odds_snapshot_id=provenance.get("odds_snapshot_id"))
        except ValueError as exc:
            # Signing fails closed by name. A malformed leg or
            # signing context prints missing claim with the reason;
            # it never crashes the run and never invents a value.
            claimed = None
            claimed_status = "missing"
            claimed_reason = str(exc)
        else:
            claimed_status, claimed_reason = (
                claimed_probability.validate_claimed_probability(
                    claimed, _identity, clean.get("engine")))
    out = dict({
        "source": "arbiter_final",
        "event_id": clean["event_id"],
        "market": leg["market_name"],
        "specifier": leg.get("specifier"),
        "outcome": leg["outcome"], "odds": clean["odds"],
        "market_id": market_id,
        "booking_identity_fault": identity_fault,
        "probability": clean["probability"],
        # Fair implied probability for slip admission coherence,
        # same source as the persisted engine leg. Arbiter Best
        # 40 builds from final picks on one path, so the stamp
        # must ride here too, never invented from the odds.
        "implied_prob": core.get("fair_probability")
        or _fair_probability(fixture, leg),
        "lower_bound_ev": core.get("lower_bound_ev"),
        # Both spellings, one recorded number, 30 Dec 2026.
        "lb_ev": core.get("lower_bound_ev"),
        "lb_basis": core.get("lb_basis"),
        "p_push": core.get("p_push"),
        "slip_score": score,
        "tags": _tags(clean, core, record),
        "kickoff": fixture.get("kickoff"),
        "chosen_engine": clean["engine"],
        "agreement": record.get("badge") == "agreement",
        "taxonomy": record.get("taxonomy"),
        "thin_data": bool(core.get("thin_data")),
        "data_tier": core.get("data_tier") or (
            "thin" if core.get("thin_data") else "full"),
        "evidence_source": core.get("evidence_source"),
        "market_family": core.get("market_family"),
        "support_label": record.get("support_label"),
        "evidence_confidence": record.get("evidence_confidence"),
        "slip_eligible": bool(record.get("slip_eligible")),
        "booking_allowed": bool(record.get("booking_allowed")),
        "claimed_probability": claimed,
        "claimed_probability_status": claimed_status,
        "claimed_probability_reason": claimed_reason,
    }, **provenance)
    # The signed final carries the same atomic proof stamp
    # as its engine leg, computed from the chosen leg alone.
    # Tags judge the stamped value, never the bare core copy
    # an Oracle chosen leg arrived without.
    _stamp_leg_proof(out, core)
    out["tags"] = _tags(clean, core, record)
    return out


def _arm(clean, core, fixture):
    if clean.get("decision") != "pick":
        return None
    return {
        "probability": clean["probability"], "odds": clean["odds"],
        "closing_odds": None, "result": None,
        "fair_probability": core.get("fair_probability")
        or _fair_probability(fixture, clean.get("leg")),
    }


def _reason(record):
    path = record.get("path")
    factcheck = record.get("factcheck") or {}
    attempts = factcheck.get("attempts")
    ran = isinstance(attempts, int) and attempts > 0
    safe = arbiter_core.sanitise_judge_labels(record)
    if safe["decision_cohort"] == \
            "deterministic_fallback_degraded" or \
            path == "deterministic_fallback":
        return ("The degraded deterministic fallback decided this "
                "fixture because %s. That fallback is not judge "
                "approval. No model fact check ran to decide this "
                "fixture."
                % (safe["judge_error_kind"]
                   or safe["judge_fallback_cause"]
                   or "the judge did not decide"))
    if path == "agreement":
        if ran:
            return ("Both engines chose the same exact leg from the same "
                    "frozen bucket, and the sampled fact check ran.")
        return "Both engines chose the same exact leg from the same frozen bucket."
    if path == "agreement_no_bet":
        return "Both engines said No bet from the same frozen bucket."
    if path == "deterministic":
        if record.get("reason") == "only_exact_pick_stands":
            return "Only one exact offered pick stood, so that pick stands."
        return "The deterministic scorecard separated the two cards past the margin."
    if safe["decision_cohort"] == "judge" and ran:
        return ("The model judge fact checked the premises against "
                "the bucket evidence through the %s route, and the "
                "card that aligns best with the data stands."
                % (safe["judge_route"] or "judge"))
    return "Producer fault, no exact pick to choose: %s." % (
        record.get("reason") or "producer_contract_fault")


def slip_support_composition(slips, final_picks):
    """Exact-leg support counts for slip leg instances.

    A leg inherits the Arbiter support label only when event,
    market, specifier and outcome all match the final pick.
    An alternative market for the same fixture is a leg
    mismatch and reads unverifiable. It never inherits support
    from a different leg. Missing final pick is named too.
    """
    picks = {}
    for pick in final_picks or []:
        if isinstance(pick, dict):
            event = pick.get("event_id") or pick.get("eventId")
            if event:
                picks[str(event)] = pick
    counts = {"legs": 0, "supported": 0, "weakly_supported": 0,
              "unverifiable": 0, "not_supported": 0,
              "missing_verdict": 0, "leg_mismatch": 0}
    if isinstance(slips, dict):
        slip_rows = slips.get("slips") or []
    else:
        slip_rows = slips or []
    for slip in slip_rows:
        if not isinstance(slip, dict):
            continue
        for leg in slip.get("legs") or []:
            if not isinstance(leg, dict):
                continue
            counts["legs"] += 1
            event = leg.get("event_id") or leg.get("eventId")
            pick = picks.get(str(event)) if event else None
            if pick is None:
                counts["missing_verdict"] += 1
                continue
            leg_key = (leg.get("market") or leg.get("market_name"),
                       str(leg.get("specifier") or ""),
                       leg.get("outcome"))
            pick_key = (pick.get("market") or pick.get("market_name"),
                        str(pick.get("specifier") or ""),
                        pick.get("outcome"))
            if leg_key != pick_key:
                counts["leg_mismatch"] += 1
                counts["unverifiable"] += 1
                continue
            label = pick.get("support_label")
            if label in counts and label != "legs":
                counts[label] += 1
            else:
                counts["unverifiable"] += 1
    return counts


def _signed_at_wat(now_ts):
    """Signing time in Nigerian time, whole seconds only.

    Input is epoch seconds and may carry a fraction. Output
    is the claimed probability timestamp shape. The claim
    validator accepts whole seconds only, so a fractional
    isoformat stamp made every signed claim read missing.
    """
    return datetime.fromtimestamp(
        now_ts, timezone(timedelta(hours=1))).isoformat(
            timespec="seconds")


def run_live(bundle, checker=None, routes=None):
    """Run one frozen bucket through live Arbiter. Must pick one.

    The bundle packet is copied and verified once at the start.
    Both card validations read that verified snapshot, so the
    whole packet is not hashed again for every fixture. The
    snapshot is verified once more before the result returns, so
    mutation inside the run still refuses and no result is
    returned. Tampering with the caller's packet after the first
    verify cannot change the picks, because the run reads only
    the private snapshot.
    """
    if not isinstance(bundle, dict):
        raise ValueError("live bundle is not an object")
    verified = arbiter_card.verified_bucket_snapshot(bundle.get("packet"))
    packet = verified.packet
    goat = _cards_by_event(
        bundle.get("goat_cards"), "goat", packet, verified)
    oracle = _cards_by_event(
        bundle.get("oracle_cards"), "oracle", packet, verified)
    now_ts = bundle.get("now_ts")
    booking_ts = bundle.get("booking_ts", now_ts)
    if not isinstance(now_ts, (int, float)):
        raise ValueError("live bundle needs numeric now_ts")
    if not isinstance(booking_ts, (int, float)):
        raise ValueError("live bundle needs numeric booking_ts")

    fixtures, final_picks, engine_picks, scored_rows = [], [], [], []
    core_fixtures = []
    prepared = []
    for fixture in packet["fixtures"]:
        event_id = str(fixture["event_id"])
        if event_id not in goat:
            raise ValueError("goat card missing for event %s" % event_id)
        if event_id not in oracle:
            raise ValueError("oracle card missing for event %s" % event_id)
        goat_clean, goat_core = goat[event_id]
        oracle_clean, oracle_core = oracle[event_id]
        bucket = _core_bucket(packet, fixture)
        a = _core_card(goat_clean, fixture, goat_core)
        b = _core_card(oracle_clean, fixture, oracle_core)
        prepared.append((fixture, goat_clean, goat_core,
                         oracle_clean, oracle_core, bucket, a, b))
        core_fixtures.append({
            "bucket": bucket, "a": a, "b": b,
            "now_ts": now_ts, "booking_ts": booking_ts,
            "seed": "%s:%s" % (packet["bucket_hash"], event_id),
        })

    board = arbiter_core.arbitrate_board(core_fixtures, checker, routes=routes)
    for item, record in zip(prepared, board["records"]):
        fixture, goat_clean, goat_core, oracle_clean, oracle_core = item[:5]
        chosen_engine = {"a": "goat", "b": "oracle"}.get(record.get("chosen"))
        presentation = (arbiter_card.render_presentation(
            goat_clean, oracle_clean, chosen_engine, _reason(record))
            if chosen_engine else {
                "chosen": None, "producer_fault": True,
                "one_line": _reason(record), "paragraph": _reason(record),
                "tabs": {}, "agreement_badge": False})
        chosen_clean = goat_clean if chosen_engine == "goat" else oracle_clean
        chosen_core = goat_core if chosen_engine == "goat" else oracle_core
        _signed = datetime.fromtimestamp(
            now_ts, timezone(timedelta(hours=1)))
        final_pick = (_final_pick(
            chosen_clean, chosen_core, record, fixture,
            bucket_hash=packet.get("bucket_hash"),
            signing={
                "board_date": _signed.date().isoformat(),
                "signed_at_wat": _signed_at_wat(now_ts),
                "generation_id": bundle.get("generation_id"),
                "generation_binding_limit": (
                    None if bundle.get("generation_id")
                    else "generation_not_minted_at_signing"),
            })
            if chosen_engine else None)
        if final_pick and final_pick.get("thin_data"):
            note = ("Thin data: this fixture had no statistics enrichment "
                    "before ranking, so the pick is named thin and is not "
                    "a full analysis headline selection.")
            presentation["data_tier"] = "thin"
            presentation["thin_data_note"] = note
            presentation["paragraph"] = (
                str(presentation.get("paragraph") or "") + " " + note).strip()
        if final_pick:
            final_picks.append(final_pick)
        for clean in (goat_clean, oracle_clean):
            if clean.get("decision") == "pick":
                leg = clean["leg"]
                engine_picks.append({
                    "source": clean["engine"], "event_id": clean["event_id"],
                    "market": leg["market_name"], "outcome": leg["outcome"],
                    "odds": clean["odds"],
                })
        goat_arm = _arm(goat_clean, goat_core, fixture)
        oracle_arm = _arm(oracle_clean, oracle_core, fixture)
        arbiter_arm = None
        if final_pick:
            arbiter_arm = {
                "probability": final_pick["probability"],
                "odds": final_pick["odds"], "closing_odds": None,
                "result": None,
            }
        fair_arm = None
        fair_source = (goat_arm if chosen_engine == "goat" else
                       oracle_arm if chosen_engine == "oracle" else
                       goat_arm or oracle_arm)
        if fair_source and fair_source.get("fair_probability"):
            fair_arm = {
                "probability": fair_source["fair_probability"],
                "odds": fair_source["odds"], "closing_odds": None,
                "result": None,
            }
        _safe = arbiter_core.sanitise_judge_labels(record)
        _safe["decision_cohort"] = \
            arbiter_core.coherent_judge_cohort(record)
        # Agreement counts only where a usable exact pick stood
        # under a coherent judge, degraded fallback, or
        # no-trigger cohort. A producer fault or an incoherent
        # stamp can never inflate the agreement rate here while
        # the census and report count none.
        _agreement = bool(
            arbiter_core.agreement_fact(record)
            and _safe["decision_cohort"] in (
                "judge", "deterministic_fallback_degraded",
                "no_trigger"))
        scored_rows.append({
            "event_id": str(fixture["event_id"]),
            "taxonomy": record.get("taxonomy"),
            "market_family": (final_pick or {}).get("market"),
            "cost": (record.get("judge_attempt_log") or {}).get(
                "cost", (record.get("factcheck") or {}).get("cost", 0.0)),
            "decision_cohort": _safe["decision_cohort"],
            "judge_route": _safe["judge_route"],
            "judge_provider": _safe["judge_provider"],
            "judge_model": _safe["judge_model"],
            "intended_judge_model": _safe["intended_judge_model"],
            "judge_triggers": _safe["judge_triggers"],
            "judge_margin": record.get("margin"),
            "judge_verdict_engine": record.get("judge_verdict_engine"),
            "deterministic_winner_engine": record.get(
                "deterministic_winner_engine"),
            "judge_overrode_deterministic":
                _safe["judge_overrode_deterministic"],
            "judge_degraded": _safe["judge_degraded"],
            "judge_route_attempted": _safe["judge_route_attempted"],
            "judge_fallback_cause": _safe["judge_fallback_cause"],
            "model_fact_check_ran": _safe["model_fact_check_ran"],
            "agreement_audit_due": _safe["agreement_audit_due"],
            "agreement": _agreement,
            "agreement_case": _agreement,
            "strong_agreement": bool(
                _agreement
                and record.get("strong_agreement") is True),
            "judge_model_attempted": _safe["judge_model_attempted"],
            "judge_model_response_received":
                _safe["judge_model_response_received"],
            "judge_model_decided": _safe["judge_model_decided"],
            "judge_error_kind": _safe["judge_error_kind"],
            "judge_latency_ms": record.get("judge_latency_ms"),
            "judge_attempts": record.get("judge_attempts"),
            "judge_transport_attempts": record.get(
                "judge_transport_attempts"),
            "claimed_probability": (
                arbiter_arm.get("probability") if arbiter_arm else None),
            "fair_probability": (
                fair_arm.get("probability") if fair_arm else None),
            "odds": arbiter_arm.get("odds") if arbiter_arm else None,
            "closing_odds": None,
            "result": None,
            "calibration_fields": {
                "claimed_probability": (
                    arbiter_arm.get("probability")
                    if arbiter_arm else None),
                "fair_probability": (
                    fair_arm.get("probability") if fair_arm else None),
                "odds": arbiter_arm.get("odds") if arbiter_arm else None,
                "closing_odds": None,
                "result": None,
                "decision_cohort": _safe["decision_cohort"],
            },
            "goat": goat_arm, "oracle": oracle_arm,
            "arbiter": arbiter_arm, "fair": fair_arm,
        })
        for _attempt_field in (
                "judge_latency_ms", "judge_attempts",
                "judge_transport_attempts"):
            if scored_rows[-1][_attempt_field] is None:
                del scored_rows[-1][_attempt_field]
        fixtures.append({
            "event_id": str(fixture["event_id"]),
            "home": fixture.get("home"), "away": fixture.get("away"),
            "kickoff": fixture.get("kickoff"),
            "record": record, "presentation": presentation,
            "goat_card": dict(goat_clean, core=goat_core),
            "oracle_card": dict(oracle_clean, core=oracle_core),
            "engine_legs": engine_legs(
                goat_clean, goat_core, oracle_clean, oracle_core,
                fixture, record),
            "final_pick": final_pick,
        })

    # Best 40 slice 3: the persisted per fixture engine legs
    # feed the five engine pool categories. Plumbing only.
    slips = arbiter_slips.build_slips(
        final_picks,
        engine_legs=[f.get("engine_legs") for f in fixtures])
    bookable = [s for s in slips if s.get("bookable") and s["legs"]]
    manifest = arbiter_booking.manifest_for(
        bookable, bundle.get("board_id") or packet["bucket_hash"])
    summary = {
        "fixtures": len(fixtures),
        "chosen": sum(1 for f in fixtures if f["final_pick"]),
        "agreements": sum(
            1 for f in fixtures
            if arbiter_core.agreement_fact(f["record"])
            and arbiter_core.coherent_judge_cohort(f["record"]) in (
                "judge", "deterministic_fallback_degraded",
                "no_trigger")),
        "disagreements": sum(1 for f in fixtures
                             if f["record"].get("taxonomy") not in (
                                 "agreement", "both_no_bet")),
        "producer_faults": sum(1 for f in fixtures if not f["final_pick"]),
        "reject_both": 0,
        "chosen_goat": sum(1 for f in fixtures
                           if f["record"].get("chosen_engine") == "goat"),
        "chosen_oracle": sum(1 for f in fixtures
                             if f["record"].get("chosen_engine") == "oracle"),
        "factcheck_needed": board["factcheck_needed"],
        "factcheck_ran": board.get("factcheck_ran", 0),
        "factcheck_failed": board["factcheck_failed"],
        "factcheck_cost": board["factcheck_cost"],
        "judge_routed": board.get("judge_routed", 0),
        "model_fact_checks_ran": board.get(
            "model_fact_checks_ran", 0),
        "deterministic_fallbacks": board.get(
            "deterministic_fallbacks", 0),
        "judge_routes": {
            route: sum(
                1 for f in fixtures
                if arbiter_core.sanitise_judge_labels(
                    f["record"])["judge_route"] == route)
            for route in sorted({
                arbiter_core.sanitise_judge_labels(
                    f["record"])["judge_route"] for f in fixtures
                if arbiter_core.sanitise_judge_labels(
                    f["record"])["judge_route"]})},
        "judge_census": board.get("judge_census"),
        "judge_present_class_census": board.get(
            "judge_present_class_census"),
        "judge_trigger_counts": (
            board.get("judge_census") or {}).get("trigger_counts", {}),
        "judge_error_counts": (
            board.get("judge_census") or {}).get("error_counts", {}),
        "judge_fallback_rate": (
            board.get("judge_census") or {}).get("fallback_rate"),
        "judge_agreement_rate": (
            board.get("judge_census") or {}).get("agreement_rate"),
        "judge_override_rate": (
            board.get("judge_census") or {}).get("override_rate"),
        "judge_latency_ms": (
            board.get("judge_census") or {}).get("latency_ms"),
        "decision_cohorts": (
            board.get("judge_census") or {}).get("decision_cohorts", {}),
        "judge_fallback_causes": {
            cause: sum(
                1 for f in fixtures
                if arbiter_core.sanitise_judge_labels(
                    f["record"])["judge_fallback_cause"] == cause)
            for cause in sorted({
                arbiter_core.sanitise_judge_labels(
                    f["record"])["judge_fallback_cause"]
                for f in fixtures
                if arbiter_core.sanitise_judge_labels(
                    f["record"])["judge_fallback_cause"]})},
        "oracle_picks": sum(1 for f in fixtures
                            if f["oracle_card"].get(
                                "decision") == "pick"),
        "oracle_no_picks": sum(1 for f in fixtures
                               if f["oracle_card"].get(
                                   "decision") == "no_bet"),
        "checker_decisive": sum(
            1 for f in fixtures
            if (f["record"].get("evidence_measurements") or {})
            .get("checker_decisive")),
        "checker_abstained": sum(
            1 for f in fixtures
            if (f["record"].get("evidence_measurements") or {})
            .get("checker_abstained")),
        "support_composition": {
            label: sum(1 for pick in final_picks
                       if pick.get("support_label") == label)
            for label in sorted({
                pick.get("support_label") for pick in final_picks
                if pick.get("support_label")})},
        "slip_support_composition": slip_support_composition(
            slips, final_picks),
        "withheld": board["withheld"],
    }
    result = {
        "schema": "arbiter-live-v1", "mode": "live",
        "booking_allowed": board["booking_allowed"],
        "withheld": board["withheld"],
        "bucket_hash": packet["bucket_hash"],
        "board_id": bundle.get("board_id"),
        "summary": summary, "fixtures": fixtures,
        "final_picks": final_picks,
        "engine_picks": arbiter_slips.print_engine_picks(engine_picks),
        "slips": slips, "scored_rows": scored_rows,
        "booking": {
            "status": "ready" if board["booking_allowed"] else "withheld",
            "reason": "arbiter_final_picks_ready" if board["booking_allowed"] else "producer_contract_fault_zero_codes",
            "codes": [], "minted": False, "manifest": manifest,
        },
    }
    arbiter_card.verify_bucket_packet(packet)
    return result


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) not in (1, 2):
        print("usage: arbiter_live.py bundle.json [out.json]",
              file=sys.stderr)
        return 2
    bundle_path = os.path.abspath(argv[0])
    out_path = os.path.abspath(argv[1]) if len(argv) == 2 else os.path.join(
        os.path.dirname(bundle_path), "arbiter_live.json")
    with open(bundle_path, encoding="utf-8") as fh:
        bundle = json.load(fh)
    result = run_live(bundle)
    tmp_path = out_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp_path, out_path)
    print(json.dumps(result["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
