"""GOAT v2 independent verifier, live. Stdlib only.

Re-derives chance, value and joint hit from frozen inputs. It
imports no engine selection, ranking or slip code. Any hard
failure means withheld and zero codes. There is no fallback.
"""
import hashlib
import json
from datetime import datetime, timezone

CUTOFF_SECONDS = 600
DRIFT_MAX = 0.25
AUDIT_MAX_AGE_SECONDS = 900
RICH_MARKETS_MIN = 20


def bookable(kickoff, now):
    """Strict rule: more than 600 seconds to kickoff. 600 is refused."""
    if kickoff.tzinfo is None or now.tzinfo is None:
        return False
    return (kickoff - now).total_seconds() > CUTOFF_SECONDS


def manifest_hash(body):
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


def verify_run(frozen_legs, card_legs, slip_legs, manifest, now):
    """Return verdict. codes is always empty here: minting is elsewhere
    and may only proceed when verdict is pass. Seeded faults in tests
    prove each hard failure lands in withheld with zero codes."""
    failures = []
    if manifest is None or manifest.get("manifest_hash") != manifest_hash(
            {k: v for k, v in (manifest or {}).items() if k != "manifest_hash"}):
        failures.append("manifest_mismatch")
    frozen = {leg["identity"]: leg for leg in frozen_legs}
    card = {leg["identity"]: leg for leg in card_legs}
    slip = {leg["identity"]: leg for leg in slip_legs}
    if set(card) != set(slip):
        failures.append("card_slip_identity_mismatch")
    # Fresh exact audit: manifest must name exactly the slip legs
    # and carry a fresh audit time. Stale or partial audit withholds.
    manifest_legs = set((manifest or {}).get("legs") or [])
    if manifest_legs != set(slip):
        failures.append("manifest_legs_not_exact")
    audited_raw = (manifest or {}).get("audited_at")
    audited_at = None
    if isinstance(audited_raw, str):
        try:
            audited_at = datetime.fromisoformat(audited_raw)
        except ValueError:
            audited_at = None
    elif audited_raw is not None:
        audited_at = audited_raw
    if audited_at is None:
        failures.append("audit_time_missing")
    elif audited_at.tzinfo is None or now.tzinfo is None:
        failures.append("audit_time_naive")
    elif not (0 <= (now - audited_at).total_seconds()
              <= AUDIT_MAX_AGE_SECONDS):
        failures.append("audit_stale")
    # A rich fixture cannot be buried: every frozen leg marked rich
    # (many markets offered) must reach card and slip, or withhold.
    for identity, leg in frozen.items():
        rich = leg.get("rich") or (leg.get("markets_offered") or 0) >= RICH_MARKETS_MIN
        if rich and identity not in slip:
            failures.append("rich_fixture_buried:" + identity)
    joint = 1.0
    for identity, leg in slip.items():
        src = frozen.get(identity)
        if src is None:
            failures.append("leg_not_in_frozen_inputs:" + identity)
            continue
        strength = src.get("source_strength")
        if strength is None:
            chance = 0.20 * src["model_p"] + 0.80 * src["fair_p"]
        else:
            w = 0.05 + 0.45 * min(1.0, max(0.0, float(strength)))
            chance = w * src["model_p"] + (1 - w) * src["fair_p"]
        if abs(chance - leg["chance"]) > 1e-9:
            failures.append("rederivation_mismatch:" + identity)
        if leg["odds"] != card.get(identity, {}).get("odds"):
            failures.append("card_slip_odds_parity:" + identity)
        if leg["chance"] != card.get(identity, {}).get("chance"):
            failures.append("card_slip_chance_parity:" + identity)
        value = chance * leg["odds"] - 1.0
        if "value" in leg and abs(value - leg["value"]) > 1e-9:
            failures.append("value_mismatch:" + identity)
        if not (0 < chance < 1):
            failures.append("impossible_chance:" + identity)
        kickoff = leg.get("kickoff")
        if kickoff is not None and not bookable(kickoff, now):
            failures.append("cutoff_refused:" + identity)
        bound = leg.get("bound_odds")
        if bound is not None:
            drift = (leg["odds"] - bound) / leg["odds"]
            if drift > DRIFT_MAX:
                failures.append("drift_drop:" + identity)
        joint *= chance
    if failures:
        return {"verdict": "withheld", "failures": failures, "codes": [],
                "joint_hit": None}
    return {"verdict": "pass", "failures": [], "codes": [],
            "joint_hit": joint, "checked_at": now.astimezone(timezone.utc).isoformat()}
