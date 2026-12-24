"""Arbiter bucket packet, engine card contract, presentation, scored card.

Live slice. Pure standard library. No engine code is imported here:
cards from any engine, Oracle included, arrive as plain data and are
treated as untrusted input that code validates before anything uses it.
Nothing in this module stakes. Final picks feed live slips.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from collections import Counter, defaultdict

SCHEMA = "arbiter-card-v1"
UNIVERSE = "sportybet_nigeria"
DISPOSITIONS = {
    "priced_selectable", "priced_not_selected", "banned_direction",
    "record_only", "market_unmodeled", "invalid",
}
SECRET_KEY = re.compile(r"(?i)(secret|token|password|api[_-]?key|cookie|credential)")
EPS = 1e-6


class CardError(ValueError):
    """Raised with every contract fault named, never a silent fallback."""


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def bucket_hash(packet_body: dict) -> str:
    return hashlib.sha256(canonical(packet_body).encode("utf-8")).hexdigest()


def make_bucket_packet(fixtures: list[dict], created_at: str) -> dict:
    """Freeze one fixture universe and its raw data into a hashed packet.

    Both engines read this exact packet. The hash covers the fixture
    universe and every raw market row, so different data cannot hide
    behind the same fixture list.
    """
    if not fixtures:
        raise CardError("bucket packet needs at least one fixture")
    seen = set()
    frozen = []
    for fx in fixtures:
        event_id = str(fx.get("event_id") or "")
        if not event_id:
            raise CardError("fixture missing Sportradar event_id")
        if event_id in seen:
            raise CardError(f"duplicate event_id in bucket: {event_id}")
        seen.add(event_id)
        if not fx.get("kickoff") or not fx.get("home") or not fx.get("away"):
            raise CardError(f"fixture {event_id} missing kickoff, home or away")
        markets = fx.get("raw_markets")
        if not isinstance(markets, list) or not markets:
            raise CardError(f"fixture {event_id} missing raw_markets")
        for m in markets:
            if not m.get("market_name") or "specifier" not in m:
                raise CardError(f"fixture {event_id} raw market missing name or specifier")
            if not isinstance(m.get("outcomes"), list) or not m["outcomes"]:
                raise CardError(f"fixture {event_id} raw market missing outcomes")
            for o in m["outcomes"]:
                if not o.get("outcome") or not _is_number(o.get("odds")) or o["odds"] <= 1:
                    raise CardError(f"fixture {event_id} outcome missing name or valid odds")
        frozen.append(copy.deepcopy(fx))
    body = {
        "schema": SCHEMA, "universe": UNIVERSE, "created_at": created_at,
        "fixtures": frozen,
    }
    packet = dict(body)
    packet["bucket_hash"] = bucket_hash(body)
    packet["fixture_ids"] = sorted(seen)
    return packet


def verify_bucket_packet(packet: dict) -> None:
    body = {k: packet.get(k) for k in ("schema", "universe", "created_at", "fixtures")}
    if packet.get("schema") != SCHEMA or packet.get("universe") != UNIVERSE:
        raise CardError("bucket packet schema or universe mismatch, not arbitrated")
    if bucket_hash(body) != packet.get("bucket_hash"):
        raise CardError("bucket hash mismatch, fixture is not arbitrated")
    ids = sorted(str(f["event_id"]) for f in packet["fixtures"])
    if ids != packet.get("fixture_ids"):
        raise CardError("bucket fixture universe mismatch, not arbitrated")


_VERIFIED_SENTINEL = object()


class VerifiedBucketPacket:
    """One bucket packet snapshot that passed verification once.

    The snapshot is a private deep copy, so later mutation of the
    caller's packet cannot change what a produce run reads. Only
    verified_bucket_snapshot can create one. Callers pass this
    object down instead of re-hashing the whole packet for every
    fixture, and the run re-verifies the snapshot once at the end
    so mutation inside the run still refuses.
    """

    __slots__ = ("packet", "bucket_hash")

    def __init__(self, packet: dict, _sentinel=None):
        if _sentinel is not _VERIFIED_SENTINEL:
            raise CardError(
                "verified bucket snapshot must come from "
                "verified_bucket_snapshot")
        self.packet = packet
        self.bucket_hash = packet["bucket_hash"]


def verified_bucket_snapshot(packet: dict) -> VerifiedBucketPacket:
    """Copy the packet, then verify the copy exactly once.

    A tampered, stale or mismatched packet refuses with the same
    CardError verify_bucket_packet raises today, because the copy
    carries the same bytes. The returned snapshot is the only
    packet the run reads, so tampering with the original after
    this point has no effect on the picks.
    """
    snapshot = copy.deepcopy(packet)
    verify_bucket_packet(snapshot)
    return VerifiedBucketPacket(snapshot, _VERIFIED_SENTINEL)


def check_verified_snapshot(packet: dict, verified) -> None:
    """Refuse a verified snapshot that is not this exact packet."""
    if not isinstance(verified, VerifiedBucketPacket) \
            or verified.packet is not packet:
        raise CardError(
            "verified bucket snapshot does not match this packet, "
            "not arbitrated")


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _fixture(packet: dict, event_id: str) -> dict:
    for fx in packet["fixtures"]:
        if str(fx["event_id"]) == event_id:
            return fx
    raise CardError(f"event_id {event_id} is not in the bucket universe")


def _leg_key(leg: dict) -> tuple:
    return (leg.get("market_name"), leg.get("specifier"), leg.get("outcome"))


_OVERLAPPING_MARKET_MARKERS = (
    "goal bounds", "excluded goal", "excluded number of goals",
    "multi goals", "multigoals",
)


def fair_probability(fixture: dict, leg: dict):
    """Market fair chance for one exact leg, or None.

    De-vigging by dividing one outcome implied chance by the sum
    over every outcome is valid only when the outcomes form a
    partition: exactly one outcome can win. Goal Bounds ranges
    overlap, Excluded Goals outcomes overlap, and Double Chance
    outcomes overlap. Normalising those markets made a Goal
    Bounds leg at odds 1.05 read as fair chance 0.096 on
    24 Dec 2026, so Arbiter faulted a sound claim as price
    implausible. Overlapping or incomplete markets therefore use
    the leg own implied chance as the fair proxy. The margin is
    not removed there, because no partition exists to remove it
    from, and the record never claims otherwise. Double Chance
    is derived from the de-vigged 1X2 partition when offered.
    """
    if not isinstance(fixture, dict) or not isinstance(leg, dict):
        return None
    market_name = str(leg.get("market_name") or leg.get("market")
                      or "")
    specifier = str(leg.get("specifier") or "")
    outcome = str(leg.get("outcome") or "")
    markets = fixture.get("raw_markets") or []
    if "double chance" in market_name.lower():
        for market in markets:
            if str(market.get("market_name") or "").strip().lower() \
                    not in ("1x2", "match winner"):
                continue
            implied = {}
            for row in market.get("outcomes") or []:
                odds = row.get("odds")
                if _is_number(odds) and odds > 1:
                    implied[str(row.get("outcome") or "")
                            .strip().lower()] = 1.0 / float(odds)
            total = sum(implied.values())
            if not 0.9 <= total <= 1.35:
                continue
            fair = {name: value / total
                    for name, value in implied.items()}
            combos = {"1x": ("home", "draw"),
                      "home or draw": ("home", "draw"),
                      "12": ("home", "away"),
                      "home or away": ("home", "away"),
                      "x2": ("draw", "away"),
                      "draw or away": ("draw", "away")}
            parts = combos.get(outcome.strip().lower())
            if parts and all(part in fair for part in parts):
                return sum(fair[part] for part in parts)
    for market in markets:
        if (str(market.get("market_name") or ""),
                str(market.get("specifier") or "")) != (
                    market_name, specifier):
            continue
        implied = {}
        for row in market.get("outcomes") or []:
            odds = row.get("odds")
            name = str(row.get("outcome") or "")
            if name and _is_number(odds) and odds > 1:
                implied[name] = 1.0 / float(odds)
        if outcome not in implied:
            return None
        total = sum(implied.values())
        overlapping = any(marker in market_name.lower()
                          for marker in _OVERLAPPING_MARKET_MARKERS)
        if overlapping or not 0.9 <= total <= 1.35:
            return min(0.99, implied[outcome])
        return implied[outcome] / total
    return None


def fair_probability_detail(fixture: dict, leg: dict):
    """Fair chance plus the exact method that produced it.

    The method name matters. A partition de-vig, a Double Chance
    chance derived from 1X2, and an overlapping-market implied
    chance proxy are three different strengths of price evidence.
    Arbiter records must never call the proxy a de-vigged fair
    price.
    """
    probability = fair_probability(fixture, leg)
    if probability is None or not isinstance(leg, dict):
        return {"probability": None, "method": "unmeasured"}
    market_name = str(leg.get("market_name") or leg.get("market")
                      or "")
    specifier = str(leg.get("specifier") or "")
    outcome = str(leg.get("outcome") or "")
    markets = (fixture or {}).get("raw_markets") or []
    if "double chance" in market_name.lower():
        combos = {"1x", "home or draw", "12", "home or away",
                  "x2", "draw or away"}
        has_1x2 = any(
            str(market.get("market_name") or "").strip().lower()
            in ("1x2", "match winner") for market in markets)
        if has_1x2 and outcome.strip().lower() in combos:
            return {"probability": probability,
                    "method": "double_chance_from_1x2"}
    for market in markets:
        if (str(market.get("market_name") or ""),
                str(market.get("specifier") or "")) != (
                    market_name, specifier):
            continue
        implied = [1.0 / float(row["odds"])
                   for row in market.get("outcomes") or []
                   if _is_number(row.get("odds"))
                   and row.get("odds") > 1]
        overlapping = any(marker in market_name.lower()
                          for marker in _OVERLAPPING_MARKET_MARKERS)
        if overlapping or not 0.9 <= sum(implied) <= 1.35:
            return {"probability": probability,
                    "method": "overlapping_implied_proxy"}
        return {"probability": probability,
                "method": "partition_devig"}
    return {"probability": probability, "method": "unmeasured"}




_LOW_GOAL_BOUNDS = ("0-1", "0-2", "0", "1-2")
_GG_MARKERS = ("gg/ng", "btts", "both teams to score", "both teams")


def is_banned_leg(leg: dict) -> bool:
    """Standing fence: never Under, never GG-No. Pivot instead, recorded.

    This is the one Arbiter copy of the fence and it must match the
    board validator under direction rule (validate_board.is_under
    plus market_register.is_gg_no) shape for shape, or Arbiter can
    choose a leg the board can never book. It missed that bar twice:
    Both Halves Over X.5 No and Goal Bounds Away 0-2 shipped on
    23 Dec 2026, and Home To Score In Both Halves No shipped on
    24 Dec 2026 and hard failed validation. The market name alone
    cannot ban: Over/Under with outcome Over is the allowed side,
    and GG/NG with outcome Yes is the allowed side. The chosen
    outcome carries the direction. Half GG/NG mixed outcomes
    (Yes/No, No/Yes) are not banned, the same call the validator
    makes, because one half is GG.
    """
    if not isinstance(leg, dict):
        return False
    market = str(leg.get("market_name") or leg.get("market")
                 or "").strip().lower()
    outcome = str(leg.get("outcome") or "").strip().lower()
    family = str(leg.get("market_family") or leg.get("family")
                 or "").strip().lower()
    if outcome.startswith("under") or outcome == "u":
        return True
    # Or Under combos win on the Under leg alone, so the
    # market name bans them for every outcome. The totals
    # market named Over or Under is not a combo: its Over
    # side is lawful and its Under side is banned by the
    # outcome arm above. Only that exact pairing is exempt.
    if ("or under" in market and not (
            "over or under" in market
            and outcome.startswith("over"))) \
            or "or under" in outcome:
        return True
    if "both halves under" in market and outcome == "yes":
        return True
    if "both halves over" in market and outcome == "no":
        return True
    # To Score In Both Halves No: the team fails to score in at
    # least one half, a low goals outcome. This is the Dodoma
    # shape of 24 Dec 2026.
    if "to score in both halves" in market and outcome == "no":
        return True
    if "to win either half" in market and outcome == "no":
        return True
    if "goal bounds" in market and outcome.replace(
            " ", "").replace("\u2013", "-") in _LOW_GOAL_BOUNDS:
        return True
    # Exact-count low shapes and tail exclusions are Under by
    # another name, matching market_register.is_under_direction.
    if ("exact goals" in market or "multigoals" in market
            or "goal range" in market) and (
            outcome == "no goal"
            or outcome.replace(" ", "") in _LOW_GOAL_BOUNDS):
        return True
    if "excluded" in market and outcome.replace(
            " ", "").endswith("+"):
        return True
    if family in ("totals", "asian_totals", "team_totals") \
            and outcome.startswith("under"):
        return True
    if ("total" in market or "over/under" in market
            or "o/u" in market) and "under" in outcome:
        return True
    if family in ("btts", "gg_ng", "both_teams_to_score") \
            and outcome in ("no", "n"):
        return True
    # The outcome naming GG-No itself is banned whatever label
    # the market carries, including a bare GG market name the
    # validator name markers do not see.
    if outcome.replace(" ", "").replace("-", "") in (
            "ggno", "bttsno") or (
            market in ("gg", "btts") and outcome in ("no", "ng")):
        return True
    if not any(marker in market for marker in _GG_MARKERS):
        return False
    compact = outcome.replace(" ", "")
    return (compact in ("no", "n", "ng", "ggno", "bttsno")
            or compact.startswith("no(")
            or compact.endswith(("&no", "&ggno", "&bttsno")))


def validate_card(card: dict, packet: dict, engine: str,
                  verified=None) -> dict:
    """Validate one engine card against the frozen bucket. Returns a
    cleaned copy with only contract fields. Raises CardError listing
    every fault found.

    With no verified snapshot the packet is hashed and checked
    here, exactly as before. A verified snapshot skips only that
    repeated hash, and only when it wraps this exact packet object.
    Every card check below still runs for every card.
    """
    if verified is None:
        verify_bucket_packet(packet)
    else:
        check_verified_snapshot(packet, verified)
    errors: list[str] = []
    if not isinstance(card, dict):
        raise CardError("card is not an object")
    if card.get("engine") != engine:
        errors.append(f"engine must be {engine}")
    if card.get("bucket_hash") != packet["bucket_hash"]:
        errors.append("card bucket_hash does not match the frozen bucket")
    event_id = str(card.get("event_id") or "")
    try:
        fx = _fixture(packet, event_id)
    except CardError as exc:
        errors.append(str(exc))
        fx = None
    decision = card.get("decision")
    if decision not in ("pick", "no_bet"):
        errors.append("decision must be pick or no_bet")
    rationale = card.get("rationale")
    if not isinstance(rationale, str) or len(rationale.strip()) < 20:
        errors.append("rationale must be plain English, at least 20 characters")
    coverage = card.get("coverage")
    if not isinstance(coverage, dict) or not coverage:
        errors.append("coverage vector is required")
    else:
        for name, value in coverage.items():
            if not _is_number(value) or not 0 <= value <= 1:
                errors.append(f"coverage {name} must be a number from 0 to 1")
    gates = card.get("gates")
    if not isinstance(gates, dict) or not gates:
        errors.append("gates record is required")
    elif not all(isinstance(v, bool) for v in gates.values()):
        errors.append("every gate value must be true or false")
    if fx is not None:
        errors.extend(_manifest_errors(card.get("market_manifest"), fx))
    leg = card.get("leg")
    probability = card.get("probability")
    odds = card.get("odds")
    if decision == "no_bet":
        if leg is not None:
            errors.append("no_bet card must carry no leg")
        if not card.get("no_bet_reason"):
            errors.append("no_bet card must name its reason code")
    elif decision == "pick":
        if not isinstance(leg, dict) or not (
                isinstance(leg.get("market_name"), str) and leg["market_name"]
                and isinstance(leg.get("specifier"), str)
                and isinstance(leg.get("outcome"), str) and leg["outcome"]):
            errors.append("pick leg needs exact market_name, specifier and outcome")
        elif fx is not None:
            raw_odds = _raw_odds(fx, leg)
            if raw_odds is None:
                errors.append("pick leg is not an exact raw market outcome in the bucket")
            elif not _is_number(odds) or abs(odds - raw_odds) > 1e-9:
                errors.append("pick odds must equal the frozen raw odds exactly")
            if is_banned_leg(leg):
                errors.append("banned direction pick: never Under or GG-No, pivot instead")
        if not _is_number(probability) or not 0 < probability < 1:
            errors.append("probability must be a number between 0 and 1, interim claim")
        if gates and not all(gates.values()):
            errors.append("pick card has a failed gate, it cannot be a selection")
    if errors:
        raise CardError("; ".join(errors))
    clean = {
        "schema": SCHEMA, "engine": engine, "event_id": event_id,
        "bucket_hash": packet["bucket_hash"], "decision": decision,
        "leg": copy.deepcopy(leg) if decision == "pick" else None,
        "odds": odds if decision == "pick" else None,
        "probability": probability if decision == "pick" else None,
        "rationale": rationale.strip(),
        "coverage": dict(coverage), "gates": dict(gates),
        "market_manifest": copy.deepcopy(card["market_manifest"]),
        "no_bet_reason": card.get("no_bet_reason") if decision == "no_bet" else None,
        "pivot_from": copy.deepcopy(card.get("pivot_from")),
    }
    return clean


def _raw_odds(fx: dict, leg: dict):
    for m in fx["raw_markets"]:
        if (m["market_name"], m["specifier"]) != (leg["market_name"], leg["specifier"]):
            continue
        for o in m["outcomes"]:
            if o["outcome"] == leg["outcome"]:
                return o["odds"]
    return None


def _manifest_errors(manifest, fx: dict) -> list[str]:
    if not isinstance(manifest, list):
        return ["market_manifest is required, one row per raw market"]
    raw = {(m["market_name"], m["specifier"]) for m in fx["raw_markets"]}
    seen = set()
    errors = []
    for row in manifest:
        if not isinstance(row, dict):
            errors.append("market_manifest row is not an object")
            continue
        key = (row.get("market_name"), row.get("specifier"))
        if key in seen:
            errors.append(f"market_manifest duplicate row {key}")
        seen.add(key)
        if row.get("disposition") not in DISPOSITIONS:
            errors.append(f"market_manifest row {key} has unknown disposition")
        if not row.get("reason"):
            errors.append(f"market_manifest row {key} missing reason")
    if seen != raw:
        errors.append(
            "market_manifest must cover every raw market exactly: "
            f"missing {sorted(raw - seen)}, extra {sorted(seen - raw)}")
    return errors


# Oracle adapter. Maps Oracle card shape into the card contract.
# No secret field is carried across.
_ORACLE_ALIASES = {
    "eventId": "event_id", "event_id": "event_id",
    "bucketHash": "bucket_hash", "bucket_hash": "bucket_hash",
    "market": "market_name", "market_name": "market_name",
    "specifier": "specifier", "outcome": "outcome",
    "odds": "odds", "price": "odds",
    "probability": "probability", "confidence": "probability",
    "rationale": "rationale", "reasoning": "rationale",
    "coverage": "coverage", "gates": "gates",
    "market_manifest": "market_manifest", "manifest": "market_manifest",
    "no_bet_reason": "no_bet_reason", "pivot_from": "pivot_from",
}


def adapt_oracle_card(raw: dict, packet: dict, verified=None) -> dict:
    if not isinstance(raw, dict):
        raise CardError("oracle card is not an object")
    mapped: dict = {}
    leg: dict = {}
    for key, value in raw.items():
        if SECRET_KEY.search(str(key)):
            continue
        target = _ORACLE_ALIASES.get(key)
        if target in ("market_name", "specifier", "outcome"):
            leg[target] = value
        elif target:
            mapped[target] = value
    if isinstance(raw.get("leg"), dict):
        for key, value in raw["leg"].items():
            target = _ORACLE_ALIASES.get(key)
            if target in ("market_name", "specifier", "outcome"):
                leg[target] = value
    mapped["engine"] = "oracle"
    mapped["decision"] = "pick" if leg else "no_bet"
    mapped["leg"] = leg or None
    return validate_card(mapped, packet, "oracle", verified=verified)


def classify_disagreement(goat: dict, oracle: dict) -> str:
    if goat["decision"] == "no_bet" and oracle["decision"] == "no_bet":
        return "both_no_bet"
    if "no_bet" in (goat["decision"], oracle["decision"]):
        return "no_bet_vs_pick"
    if _leg_key(goat["leg"]) == _leg_key(oracle["leg"]):
        return "agreement"
    g, o = goat["leg"], oracle["leg"]
    if g["market_name"] == o["market_name"]:
        return "different_line_same_family"
    return "different_family"


def _pick_line(card: dict) -> str:
    if card["decision"] == "no_bet":
        return f"No bet ({card['no_bet_reason']})"
    leg = card["leg"]
    return (f"{leg['market_name']} {leg['specifier']} {leg['outcome']} "
            f"at {card['odds']:.2f}, interim chance {card['probability']:.0%}")


def render_presentation(goat: dict, oracle: dict, chosen: str,
                        arbiter_reason: str) -> dict:
    """One line verdict, short paragraph, expandable tabs. Final pick is
    bold. Agreement carries a badge and never raises confidence.
    Peter order: chosen is goat or oracle, never none."""
    if chosen not in ("goat", "oracle"):
        raise CardError("chosen must be goat or oracle")
    code = classify_disagreement(goat, oracle)
    agreement = code == "agreement"
    cards = {"goat": goat, "oracle": oracle}
    final = f"**Final: {_pick_line(cards[chosen])}**"
    badge = " [Both engines agree]" if agreement else ""
    one_line = final + badge
    paragraph = (
        f"{arbiter_reason.strip()} GOAT said {_pick_line(goat)}. "
        f"Oracle said {_pick_line(oracle)}. "
        "The final pick above is the only one that can be booked. "
        "Open a tab below to read each engine in plain English.")
    tabs = {
        "arbiter": {"title": "Why the Arbiter chose this", "body": arbiter_reason.strip(),
                    "expandable": True},
        "goat": {"title": "GOAT reasoning", "body": goat["rationale"], "expandable": True},
        "oracle": {"title": "Oracle reasoning", "body": oracle["rationale"],
                   "expandable": True},
    }
    markdown = "\n\n".join(
        [one_line, paragraph] +
        [f"<details><summary>{t['title']}</summary>\n\n{t['body']}\n\n</details>"
         for t in tabs.values()])
    return {"one_line": one_line, "paragraph": paragraph, "tabs": tabs,
            "agreement": agreement, "disagreement_code": code,
            "chosen": chosen, "markdown": markdown}


def _arm_metrics(rows: list[dict], arm: str) -> dict:
    decided = [r for r in rows if r.get(arm) and r[arm].get("result") in ("win", "loss")]
    n = len(decided)
    out = {"decided": n, "hits": sum(r[arm]["result"] == "win" for r in decided)}
    if not n:
        out.update(hit_rate=None, mean_claim=None, calibration_gap=None,
                   brier=None, log_loss=None, clv=None, clv_coverage=0.0)
        return out
    claims = [min(max(r[arm]["probability"], EPS), 1 - EPS) for r in decided]
    wins = [1.0 if r[arm]["result"] == "win" else 0.0 for r in decided]
    clv_rows = [r[arm] for r in decided
                if _is_number(r[arm].get("odds")) and _is_number(r[arm].get("closing_odds"))
                and r[arm]["closing_odds"] > 1]
    out.update(
        hit_rate=sum(wins) / n,
        mean_claim=sum(claims) / n,
        calibration_gap=sum(claims) / n - sum(wins) / n,
        brier=sum((c - w) ** 2 for c, w in zip(claims, wins)) / n,
        log_loss=-sum(w * math.log(c) + (1 - w) * math.log(1 - c)
                      for c, w in zip(claims, wins)) / n,
        clv=(sum(a["odds"] / a["closing_odds"] - 1 for a in clv_rows) / len(clv_rows)
             if clv_rows else None),
        clv_coverage=len(clv_rows) / n,
    )
    return out


def _odds_band(odds) -> str:
    if not _is_number(odds):
        return "no_pick"
    for edge, label in ((1.5, "1.01-1.49"), (2.0, "1.50-1.99"),
                        (3.0, "2.00-2.99"), (5.0, "3.00-4.99")):
        if odds < edge:
            return label
    return "5.00+"


def score_day(rows: list[dict]) -> dict:
    """Daily scored card. Each row: event_id, taxonomy, market_family,
    cost, and goat, oracle, arbiter, fair arms. An arm is None for
    No bet, else probability, odds, closing_odds, result."""
    arms = {arm: _arm_metrics(rows, arm) for arm in ("goat", "oracle", "arbiter", "fair")}
    regret = reject_both_wins = chosen_beats_rejected = splits = 0
    for r in rows:
        g, o, a = r.get("goat"), r.get("oracle"), r.get("arbiter")
        if g and o and g.get("result") in ("win", "loss") and o.get("result") in ("win", "loss"):
            if g["result"] != o["result"]:
                splits += 1
        if a is None:
            if (g and g.get("result") == "win") or (o and o.get("result") == "win"):
                reject_both_wins += 1
                regret += 1
        else:
            loser_won = any(x and x.get("result") == "win" and x is not a
                            for x in (g, o))
            if a.get("result") == "loss" and loser_won:
                regret += 1
            if a.get("result") == "win" and any(
                    x and x.get("result") == "loss" for x in (g, o)):
                chosen_beats_rejected += 1
    def _coherent_cohort(row):
        # The shared coherent judge group validator decides the
        # slice. A missing or incoherent group is unknown, never
        # credited from the raw cohort label alone.
        try:
            import arbiter_core
        except ImportError:
            from files import arbiter_core
        return arbiter_core.coherent_judge_cohort(row) or "unknown"
    slices = {}
    for key_name, key_fn in (
            ("taxonomy", lambda r: r.get("taxonomy") or "unknown"),
            ("decision_cohort", _coherent_cohort),
            ("market_family", lambda r: r.get("market_family") or "unknown"),
            ("odds_band", lambda r: _odds_band((r.get("arbiter") or {}).get("odds")))):
        groups: dict[str, list] = defaultdict(list)
        for r in rows:
            groups[key_fn(r)].append(r)
        slices[key_name] = {
            k: {arm: _arm_metrics(v, arm) for arm in ("goat", "oracle", "arbiter")}
            for k, v in sorted(groups.items())}
    taxonomy_counts = Counter(r.get("taxonomy") or "unknown" for r in rows)
    findings = []
    for code, count in taxonomy_counts.most_common():
        if code in ("different_family", "different_line_same_family"):
            findings.append(
                f"{count} fixtures split on market selection ({code}). "
                "Check which family the story supported.")
        elif code == "no_bet_vs_pick":
            findings.append(
                f"{count} fixtures split No bet against pick. "
                "Check whether the analysis or the fence was wrong.")
    if regret:
        findings.append(
            f"Arbiter regret on {regret} fixtures: a rejected pick won "
            "while the final pick lost or no pick was made.")
    return {
        "fixtures": len(rows), "arms": arms, "splits_decided": splits,
        "arbiter_regret": regret, "reject_both_counterfactual_wins": reject_both_wins,
        "chosen_beats_rejected": chosen_beats_rejected,
        "taxonomy_counts": dict(taxonomy_counts), "slices": slices,
        "cost_total": (lambda total: total
                       if math.isfinite(total) else None)(sum(
            r.get("cost") for r in rows
            if isinstance(r.get("cost"), (int, float))
            and not isinstance(r.get("cost"), bool)
            and math.isfinite(r.get("cost"))
            and 0 <= r.get("cost") <= 1e12)),
        "cost_per_fixture": (sum(
            r.get("cost") for r in rows
            if isinstance(r.get("cost"), (int, float))
            and not isinstance(r.get("cost"), bool)
            and math.isfinite(r.get("cost"))
            and 0 <= r.get("cost") <= 1e12) / len(rows)
                             if rows else 0.0),
        "findings": findings,
    }
