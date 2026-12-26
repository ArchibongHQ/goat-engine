"""Arbiter booking guard, live.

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
    so tests never touch a bookmaker.
    """
    from halt_gate import require_booking_allowed
    require_booking_allowed()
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
        if slip["key"] == "singles_basket":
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


# Trinity change three, 21 December 2026: Arbiter slip manifest
# signing and booking accountability. The Arbiter decides and signs
# the manifest record. Deterministic code populates slips under the
# approved fences, books once through the journal, reload verifies
# every code, and refuses duplicates. No model calls the bookmaker,
# holds a credential, or decides a stake. The signing record hash is
# a fingerprint that binds the named versions and hashes together.
# It is not a cryptographic signature and it is never named as one.

_SIGNING_FIELDS = (
    "board_id", "arbiter_version", "judge_model", "judge_version",
    "scorecard_version", "config_fingerprint", "final_pick_set_hash",
    "slip_manifest_hash",
)

_CREDENTIAL_WORDS = ("key", "token", "secret", "password",
                     "credential", "auth", "stake")


def _canonical_hash(payload):
    canonical = json.dumps(payload, sort_keys=True,
                           separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def config_fingerprint(cfg=None):
    """Fingerprint of the exact configuration the Arbiter signed under."""
    return _canonical_hash(cfg or load_config())


def final_pick_set_hash(final_picks):
    """Hash of the Arbiter final pick set, and nothing else.

    Engine picks that were not chosen by the Arbiter must never enter
    the signed set, so any pick whose source is not the Arbiter final
    source is refused loudly instead of being hashed quietly.
    """
    rows = []
    for pick in final_picks:
        if pick.get("source") != "arbiter_final":
            raise ValueError(
                "final pick set holds a non Arbiter pick: %s"
                % (leg_identity(pick),))
        rows.append(list(leg_identity(pick))
                    + [round(float(pick["odds"]), 6)])
    return _canonical_hash({"final_picks": sorted(rows)})


def sign_manifest(slips, final_picks, board_id, arbiter_version,
                  judge_model, judge_version, scorecard_version,
                  cfg=None):
    """Build the Arbiter signing record for one board slip manifest.

    The record names the Arbiter version, the judge model and its
    version, the deterministic scorecard version, the configuration
    fingerprint, the final pick set hash, and the slip manifest hash.
    The signing record hash binds those named fields together so any
    later change to a version, a pick, a slip leg, or the
    configuration breaks verification.
    """
    cfg = cfg or load_config()
    bookable = [s for s in slips if s.get("bookable") and s["legs"]]
    record = {
        "board_id": board_id,
        "arbiter_version": arbiter_version,
        "judge_model": judge_model,
        "judge_version": judge_version,
        "scorecard_version": scorecard_version,
        "config_fingerprint": config_fingerprint(cfg),
        "final_pick_set_hash": final_pick_set_hash(final_picks),
        "slip_manifest_hash": manifest_for(bookable, board_id)[
            "manifest_hash"],
        "signing_record_kind":
            "sha256_signing_record_not_cryptographic_signature",
        "accountability": "arbiter_decides_and_signs_code_books",
    }
    record["signing_record_hash"] = _canonical_hash(
        {field: record[field] for field in _SIGNING_FIELDS})
    return record


def verify_manifest(record, slips, final_picks, cfg=None):
    """Recompute every signed hash and name every mismatch plainly."""
    cfg = cfg or load_config()
    reasons = []
    for field in _SIGNING_FIELDS + ("signing_record_hash",):
        if not record.get(field):
            reasons.append("missing_field_%s" % field)
    for key in record:
        lowered = str(key).lower()
        if any(word in lowered for word in _CREDENTIAL_WORDS):
            reasons.append("credential_or_stake_field_%s" % key)
    if reasons:
        return {"verified": False, "reasons": reasons}
    bookable = [s for s in slips if s.get("bookable") and s["legs"]]
    expected = {
        "config_fingerprint": config_fingerprint(cfg),
        "final_pick_set_hash": final_pick_set_hash(final_picks),
        "slip_manifest_hash": manifest_for(
            bookable, record["board_id"])["manifest_hash"],
    }
    for field, value in expected.items():
        if record[field] != value:
            reasons.append("%s_mismatch" % field)
    bound = _canonical_hash(
        {field: record[field] for field in _SIGNING_FIELDS})
    if record["signing_record_hash"] != bound:
        reasons.append("signing_record_hash_mismatch")
    return {"verified": not reasons, "reasons": reasons}


def book_signed_manifest(record, slips, final_picks, board, live_lookup,
                         mint_code, journal, reload_code, now=None,
                         cfg=None):
    """Book one signed manifest exactly once through the journal.

    The journal is a plain mapping from slip manifest hash to the
    booking entry, owned and persisted by the caller. A manifest hash
    already in the journal is refused as a duplicate and no code is
    minted again. After minting, every code is reloaded through the
    injected reload seam and its legs must match the booked legs
    exactly. A reload mismatch is journalled as a failure so the same
    manifest can never be minted a second time while the failure is
    investigated. The mint and reload seams belong to deterministic
    code. No model receives them.
    """
    from halt_gate import require_booking_allowed
    require_booking_allowed()
    manifest_hash = record.get("slip_manifest_hash")
    if manifest_hash in journal:
        return {"status": "duplicate_booking_refused", "codes": [],
                "minted": False,
                "existing_status": journal[manifest_hash].get("status"),
                "manifest": record}
    verdict = verify_manifest(record, slips, final_picks, cfg)
    if not verdict["verified"]:
        return {"status": "refused", "reason": "manifest_not_verified",
                "reasons": verdict["reasons"], "codes": [],
                "minted": False, "manifest": record}
    result = book_final_slips(slips, board, live_lookup, mint_code,
                              now=now, cfg=cfg)
    if result["status"] != "booked":
        result["manifest"] = record
        return result
    for code in result["codes"]:
        reloaded = [tuple(leg) for leg in reload_code(code["code"])]
        booked = [tuple(leg) for leg in code["legs"]]
        if sorted(reloaded) != sorted(booked):
            journal[manifest_hash] = {
                "status": "reload_failed",
                "signing_record_hash": record["signing_record_hash"],
                "codes": result["codes"],
                "failed_code": code["code"],
            }
            return {"status": "reload_failed", "codes": result["codes"],
                    "minted": True, "failed_code": code["code"],
                    "manifest": record}
    journal[manifest_hash] = {
        "status": "booked",
        "signing_record_hash": record["signing_record_hash"],
        "codes": result["codes"],
    }
    result["manifest"] = record
    result["reload_verified"] = True
    return result
