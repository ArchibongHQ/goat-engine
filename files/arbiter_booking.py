"""Arbiter booking guard, shadow.

Arbiter books final picks only. Engine picks print unbooked.
Every leg rebinds and reprices at booking. Drift drops the leg.
The loser leg is never substituted. Withheld or stale boards
refuse with zero codes. The manifest hash is a fingerprint for
idempotency, never a signature. Codes load slips only. No stakes.
"""
import hashlib
import json
from datetime import datetime, timezone

from arbiter_slips import leg_identity, load_config, split_for_booking


def _parse_time(value):
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def manifest_for(slips, board_id):
    rows = []
    for slip in slips:
        for leg in slip["legs"]:
            rows.append([slip["slip_key"]] + list(leg_identity(leg))
                        + [round(float(leg["odds"]), 6)])
    canonical = json.dumps({"board_id": board_id, "rows": sorted(rows)},
                           sort_keys=True, separators=(",", ":"))
    return {
        "board_id": board_id,
        "manifest_hash": hashlib.sha256(canonical.encode()).hexdigest(),
        "manifest_hash_kind": "sha256_fingerprint_not_signature",
    }


def _refuse(reason):
    return {"status": "refused", "reason": reason, "codes": [],
            "minted": False, "dropped": []}


def book_final_slips(slips, board, live_lookup, mint_code, now=None,
                     existing_manifest=None, cfg=None):
    """Book bookable Arbiter slips through injected live seams.

    live_lookup(identity) returns the live leg dict or None.
    mint_code(legs) returns one load code string. Both are seams
    so shadow tests never touch a bookmaker.
    """
    cfg = cfg or load_config()
    booking_cfg = cfg["booking"]
    now = _parse_time(now) if now else datetime.now(timezone.utc)

    if board.get("withheld") or board.get("gate_passed") is not True:
        return _refuse("board_withheld_zero_codes")
    built_at = board.get("built_at")
    if not built_at:
        return _refuse("board_stale_zero_codes")
    age_minutes = (now - _parse_time(built_at)).total_seconds() / 60.0
    if age_minutes > float(booking_cfg["stale_after_minutes"]):
        return _refuse("board_stale_zero_codes")

    bookable = [s for s in slips if s.get("bookable") and s["legs"]]
    for slip in bookable:
        for leg in slip["legs"]:
            if leg.get("source") != "arbiter_final":
                return _refuse("engine_pick_not_bookable_zero_codes")
            if "stake" in leg or "stake" in slip:
                return _refuse("stakes_not_allowed_zero_codes")

    manifest = manifest_for(bookable, board.get("board_id"))
    if (existing_manifest
            and existing_manifest.get("manifest_hash")
            == manifest["manifest_hash"]
            and existing_manifest.get("codes")):
        return {"status": "already_booked", "codes": existing_manifest["codes"],
                "minted": False, "dropped": [], "manifest": manifest}

    codes, dropped = [], []
    for slip in bookable:
        bound = []
        for leg in slip["legs"]:
            identity = leg_identity(leg)
            live = live_lookup(identity)
            if not live or leg_identity(live) != identity:
                dropped.append({"slip_key": slip["slip_key"],
                                "leg": identity, "reason": "rebind_missing"})
                continue
            kickoff = live.get("kickoff") or leg.get("kickoff")
            if kickoff:
                buffer_s = (_parse_time(kickoff) - now).total_seconds()
                if buffer_s <= float(booking_cfg["kickoff_buffer_seconds"]):
                    dropped.append({"slip_key": slip["slip_key"],
                                    "leg": identity,
                                    "reason": "kickoff_inside_buffer"})
                    continue
            analysed = float(leg["odds"])
            bound_odds = float(live["odds"])
            drift = (bound_odds - analysed) / analysed
            if drift < -float(booking_cfg["bind_drift_max_fraction"]):
                dropped.append({"slip_key": slip["slip_key"],
                                "leg": identity, "reason": "drift_drop",
                                "drift_fraction": drift})
                continue
            bound_leg = dict(leg)
            bound_leg["odds"] = bound_odds
            bound_leg["analysed_odds"] = analysed
            bound_leg["drift_fraction"] = drift
            bound_leg["drift_flagged"] = abs(drift) >= float(
                booking_cfg["bind_drift_max_fraction"])
            bound.append(bound_leg)
        if not bound:
            continue
        if slip["key"] == "singles_basket_10":
            chunks = [[leg] for leg in bound]
        else:
            chunks = split_for_booking(bound, cfg)
        for chunk in chunks:
            codes.append({
                "slip_key": slip["slip_key"],
                "display": slip["display"],
                "code": mint_code(chunk),
                "legs": [leg_identity(l) for l in chunk],
                "bound_odds": [l["odds"] for l in chunk],
                "ships_short": len(bound) < len(slip["legs"]),
                "load_only_no_stake": True,
            })
    manifest["codes"] = codes
    return {"status": "booked", "codes": codes, "minted": bool(codes),
            "dropped": dropped, "manifest": manifest}
