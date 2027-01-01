"""Arbiter booking guard, live.

Arbiter books final picks, plus the five Best 40 categories
Peter named on 28 Dec 2026, whose engine legs book only inside
their own category pool. Every other engine pick prints
unbooked and refuses here.
Every leg rebinds and reprices at booking. Drift is recorded
and flagged, never a drop (Peter, 24 Dec 2026).
The loser leg is never substituted. Withheld or stale boards
refuse with zero codes. The manifest hash is a fingerprint for
idempotency, never a signature. Codes load slips only. No stakes.
"""
import hashlib
import json
from datetime import datetime, timezone

import booking_links
from arbiter_slips import leg_identity, load_config, split_for_booking

# Best 40 booking exception, slice 4, Peter 28 Dec 2026. The
# engine a leg may carry inside each Best 40 category. Arbiter
# Best 40 takes signed Arbiter finals only, never an unsigned
# engine leg. A leg outside this table refuses the board.
BEST40_LEG_ENGINES = {
    "oracle_best_40": frozenset(["oracle"]),
    "goat_best_40": frozenset(["goat"]),
    "oracle_goat_best_40": frozenset(["oracle", "goat"]),
    "agreement_best_40": frozenset(["agreement"]),
    "arbiter_best_40": frozenset(["arbiter"]),
}


def _leg_bookable(slip, leg):
    """True when this leg may book inside this slip.

    Arbiter finals book anywhere. A Best 40 engine leg books
    only in its own category with its pool engine named."""
    if slip.get("key") == "arbiter_best_40":
        return leg.get("source") == "arbiter_final"
    if leg.get("source") == "arbiter_final":
        return True
    allowed = BEST40_LEG_ENGINES.get(slip.get("key"))
    return bool(allowed) and leg.get("engine") in allowed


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
    basket_indexes = []
    for slip in bookable:
        if slip.get("key") == "singles_basket":
            for pos, leg in enumerate(slip["legs"], 1):
                idx = leg.get("subentry_index")
                if idx is None:
                    idx = leg.get("subentryIndex")
                if idx is None:
                    idx = slip.get("subentry_index")
                    if idx is None:
                        idx = slip.get("subentryIndex")
                    if idx is None:
                        idx = pos
                if isinstance(idx, bool) or not isinstance(idx, int) \
                        or idx < 1 or idx > 10:
                    return _refuse("adopted_basket_index_invalid_zero_codes")
                basket_indexes.append(idx)
    if len(basket_indexes) != len(set(basket_indexes)):
        return _refuse("adopted_basket_duplicate_index_zero_codes")
    if sum(len(s["legs"]) for s in bookable
           if s.get("key") == "singles_basket") > 10:
        return _refuse("adopted_basket_cap_10_exceeded_zero_codes")
    for slip in bookable:
        for leg in slip["legs"]:
            if not _leg_bookable(slip, leg):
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

    codes, dropped, slip_records = [], [], []
    # Identical leg sets alias to one code, Peter 28 Dec 2026:
    # the first category in board order mints, every later
    # category with the same bound leg identity set is named
    # on that code record as an alias, never minted again.
    minted_by_identity = {}
    for slip in bookable:
        bound = []
        for leg_index, leg in enumerate(slip["legs"], 1):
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
            # Drift magnitude never drops an open market; the
            # threshold below only sets drift_flagged.
            bound_leg = dict(leg)
            bound_leg["_subentry_index"] = leg.get("subentry_index") \
                or leg.get("subentryIndex") \
                or slip.get("subentry_index") or slip.get("subentryIndex") \
                or leg_index
            bound_leg["odds"] = bound_odds
            bound_leg["analysed_odds"] = analysed
            bound_leg["drift_fraction"] = drift
            bound_leg["drift_flagged"] = abs(drift) >= float(
                booking_cfg["bind_drift_max_fraction"])
            bound.append(bound_leg)
        if not bound:
            slip_records.append({
                "slip_key": slip["slip_key"], "display": slip["display"],
                "code": None, "sportybet_link": None,
                "state": "named_exception",
                "reason": "all_legs_dropped_at_rebind",
                "legs": [], "bound_odds": [],
                "ships_short": True, "load_only_no_stake": True})
            continue
        chunks = [[leg] for leg in bound] \
            if slip["key"] == "singles_basket" \
            else split_for_booking(bound, cfg)
        for chunk_pos, chunk in enumerate(chunks, 1):
            chunk_index = chunk[0].get("_subentry_index") or chunk_pos
            identity_set = tuple(sorted(leg_identity(l) for l in chunk))
            if identity_set in minted_by_identity:
                prior = minted_by_identity[identity_set]
                prior.setdefault("alias_categories", []).append(slip["key"])
                slip_records.append({
                    "slip_key": slip["slip_key"],
                    "display": slip["display"], "code": prior["code"],
                    "sportybet_link": prior.get("sportybet_link"),
                    "state": "alias",
                    "alias_target": prior.get("subentry_id")
                    or prior["slip_key"],
                    "subentry_index": chunk_index
                    if slip["key"] == "singles_basket" else None,
                    "subentry_id": "singles_basket:%02d" % chunk_index
                    if slip["key"] == "singles_basket" else None,
                    "legs": [leg_identity(l) for l in chunk],
                    "bound_odds": [l["odds"] for l in chunk],
                    "ships_short": len(bound) < len(slip["legs"]),
                    "load_only_no_stake": True})
                continue
            code = mint_code(chunk)
            try:
                code = booking_links.validate_share_code(code)
            except ValueError:
                code = None
            # A minted code is already live; a link build
            # failure must never crash and lose its record.
            # The failure is named on the record by shape.
            try:
                link = booking_links.load_url(code)
                link_error = None
            except ValueError as exc:
                link, link_error = None, str(exc)
            record = {
                "slip_key": slip["slip_key"],
                "display": slip["display"],
                "state": "bookable" if code else "named_exception",
                "reason": None if code else "mint_returned_no_valid_code",
                "subentry_index": chunk_index
                if slip["key"] == "singles_basket" else None,
                "subentry_id": "singles_basket:%02d" % chunk_index
                if slip["key"] == "singles_basket" else None,
                "alias_target": None,
                "code": code,
                # SportyBet load link beside every booked code,
                # Peter 28 Dec 2026, built and validated by
                # booking_links, never invented codeless.
                "sportybet_link": link,
                "sportybet_link_error": link_error,
                "legs": [leg_identity(l) for l in chunk],
                "bound_odds": [l["odds"] for l in chunk],
                "ships_short": len(bound) < len(slip["legs"]),
                "load_only_no_stake": True,
            }
            if code and any(r.get("code") == code for r in codes):
                record = {**record, "failed_code": code, "code": None,
                          "sportybet_link": None, "state": "named_exception",
                          "reason": "duplicate_minted_code"}
                slip_records.append(record)
            elif code:
                codes.append(record)
                minted_by_identity.setdefault(identity_set, record)
            else:
                slip_records.append(record)
    manifest["codes"] = codes
    return {"status": "booked" if codes else "empty", "codes": codes,
            "minted": bool(codes),
            "dropped": dropped, "slip_records": slip_records,
            "manifest": manifest}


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


def _dropped_record(result):
    """Dropped legs plus hash for journal and frozen receipt."""
    dropped = result.get("dropped") or []
    return dropped, _canonical_hash({"dropped": dropped})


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
        dropped, dropped_hash = _dropped_record(result)
        result["dropped"] = dropped
        result["dropped_hash"] = dropped_hash
        result["manifest"] = record
        if result.get("slip_records"):
            journal[manifest_hash] = {
                "status": result["status"],
                "signing_record_hash": record["signing_record_hash"],
                "codes": result.get("codes") or [],
                "dropped": dropped, "dropped_hash": dropped_hash,
                "slip_records": result["slip_records"],
            }
        return result
    failed = None
    for code in result["codes"]:
        if not code.get("code"):
            continue
        try:
            reloaded = [tuple(leg) for leg in reload_code(code["code"])]
        except Exception:
            reloaded = []
        booked = [tuple(leg) for leg in code["legs"]]
        code["reload_verified"] = sorted(reloaded) == sorted(booked)
        if not code["reload_verified"] and failed is None:
            failed = code
    if failed is not None:
        code = failed
        if True:
            dropped, dropped_hash = _dropped_record(result)
            safe_codes = []
            for item in result["codes"]:
                item = dict(item)
                if item.get("code") and item.get("reload_verified") is False:
                    item["failed_code"] = item["code"]
                    item["code"] = None
                    item["sportybet_link"] = None
                    item["state"] = "named_exception"
                    item["reason"] = "exact_reload_mismatch"
                safe_codes.append(item)
            journal[manifest_hash] = {
                "status": "reload_failed",
                "signing_record_hash": record["signing_record_hash"],
                "codes": safe_codes,
                "failed_code": code["code"],
                "dropped": dropped, "dropped_hash": dropped_hash,
                "slip_records": [
                    {**item, "failed_code": item.get("code"),
                     "code": None, "sportybet_link": None,
                     "state": "named_exception",
                     "reason": "exact_reload_mismatch"}
                    if item.get("code") in {
                        r.get("code") for r in result["codes"]
                        if r.get("reload_verified") is False} else item
                    for item in result.get("slip_records") or []],
            }
            return {"status": "reload_failed", "codes": safe_codes,
                    "minted": True, "failed_code": code["code"],
                    "dropped": dropped, "dropped_hash": dropped_hash,
                    "slip_records": journal[manifest_hash]["slip_records"],
                    "manifest": record}
    try:
        import basket_contract as _basket
        adopted = [r for r in result["codes"] + result.get("slip_records", [])
                   if "singlesbasket" in "".join(ch for ch in str(r.get("slip_key") or r.get("key") or "").lower() if ch.isalnum())]
        featured = []
        for slip in (board.get("featured12") or {}).get("slips") or []:
            if "singlesbasket" in "".join(ch for ch in str(slip.get("key") or slip.get("category") or "").lower() if ch.isalnum()):
                featured.extend(slip.get("subentries") or [])
        result["basket_denominators"] = _basket.denominators(
            len(featured), len(adopted),
            booked_claims=sum(1 for r in adopted + featured
                              if r.get("state") == "bookable" and r.get("code")),
            verified_aliases=sum(1 for r in adopted + featured
                                 if r.get("state") == "alias" and r.get("code")),
            featured_aliases=sum(1 for r in featured
                                 if r.get("state") == "alias" and r.get("code")),
            featured_exceptions=sum(1 for r in featured if r.get("state") == "named_exception"),
            adopted_aliases=sum(1 for r in adopted
                                if r.get("state") == "alias" and r.get("code")),
            adopted_exceptions=sum(1 for r in adopted
                                   if r.get("state") == "named_exception"))
    except Exception as exc:
        result["basket_denominators"] = {"error": "basket_denominators_failed:%s" % exc}
        result["status"] = "denominator_failed"
    dropped, dropped_hash = _dropped_record(result)
    journal[manifest_hash] = {
        "status": result.get("status") if result.get("status") == "denominator_failed" else "booked",
        "signing_record_hash": record["signing_record_hash"],
        "codes": result["codes"],
        "dropped": dropped, "dropped_hash": dropped_hash,
        "slip_records": result.get("slip_records") or [],
        "basket_denominators": result.get("basket_denominators"),
    }
    result["dropped"] = dropped
    result["dropped_hash"] = dropped_hash
    result["manifest"] = record
    result["reload_verified"] = True
    return result


def book_featured12_board(board, live_lookup, mint_code, now=None,
                          reload_code=None):
    """Book featured12 through same withheld/stale gate; seams injected.

    live_lookup(leg) returns live dict with odds or None. Featured
    drift rules apply inside featured12_builder. Empty mints nothing.
    """
    if reload_code is None:
        return _refuse("featured_reload_seam_required_zero_codes")
    if not isinstance(board, dict) or board.get("withheld") \
            or board.get("gate_passed") is not True:
        return _refuse("board_withheld_zero_codes")
    featured = board.get("featured12") or {}
    try:
        import featured12_builder
    except Exception:
        return _refuse("featured12_unavailable_zero_codes")
    receipts = board.get("booking_receipts") or board.get("receipts")
    if receipts:
        featured = featured12_builder.attach_reload_records(
            {**featured,
             "generation_id": featured.get("generation_id")
             or board.get("generation_id") or board.get("generationId")},
            receipts)
    booked = featured12_builder.book_featured12(
        featured, live_lookup, mint_code, now=now,
        link_builder=booking_links.load_url, reload_code=reload_code,
        reload_records=featured.get("booking_reload_records")
            or featured.get("reload_records")
            or board.get("booking_reload_records")
            or board.get("reload_records"))
    return {"status": "booked" if booked.get("booking_codes") else "empty",
            "codes": booked.get("booking_codes") or [],
            "minted": bool(booked.get("booking_codes")),
            "featured12": booked}
