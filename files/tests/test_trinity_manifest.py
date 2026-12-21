"""Trinity change three tests: Arbiter slip manifest signing.

The Arbiter decides and signs. Deterministic code books once
through the journal, reload verifies, and duplicates are refused.
No bookmaker in tests, no stakes, no credential in any record.
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import arbiter_booking as booking
import arbiter_slips as slips_mod

NOW = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
ALL_TAGS = ["verified", "singles", "over_1_5", "paired_scoring",
            "goals", "corners", "halves", "clean_sheet_yes",
            "plus_line_away", "value", "ev_plus", "lottery",
            "nonsenior", "overnight", "xg"]


def pick(i, **kw):
    leg = {"source": "arbiter_final", "event_id": "ev%d" % i,
           "market": "Over/Under", "specifier": "2.5",
           "outcome": "Over", "odds": 1.50, "probability": 0.70,
           "lower_bound_ev": -0.05, "slip_score": 100 - i,
           "tags": list(ALL_TAGS),
           "kickoff": (NOW + timedelta(hours=5)).isoformat()}
    leg.update(kw)
    return leg


def signed_board(n=12):
    picks = [pick(i) for i in range(n)]
    slips = slips_mod.build_slips(picks)
    record = booking.sign_manifest(
        slips, picks, "2026-12-21", "arbiter-v2.0.0",
        "kimi-k3.1-pro", "2026-12-21", "scorecard-v2")
    board = {"board_id": "2026-12-21", "gate_passed": True,
             "withheld": False, "built_at": NOW.isoformat()}
    return picks, slips, record, board


def live_from(picks):
    by_id = {slips_mod.leg_identity(p): p for p in picks}
    return lambda identity: dict(by_id[identity])


def test_signing_record_names_every_required_field():
    _, _, record, _ = signed_board()
    for field in ("arbiter_version", "judge_model", "judge_version",
                  "scorecard_version", "config_fingerprint",
                  "final_pick_set_hash", "slip_manifest_hash",
                  "signing_record_hash"):
        assert record[field], field
    assert record["accountability"] == \
        "arbiter_decides_and_signs_code_books"
    assert "not_cryptographic_signature" in \
        record["signing_record_kind"]


def test_verify_manifest_passes_for_the_signed_board():
    picks, slips, record, _ = signed_board()
    verdict = booking.verify_manifest(record, slips, picks)
    assert verdict == {"verified": True, "reasons": []}


def test_verify_manifest_fails_when_a_pick_changes():
    picks, slips, record, _ = signed_board()
    changed = [dict(p) for p in picks]
    changed[0]["odds"] = 9.99
    verdict = booking.verify_manifest(record, slips, changed)
    assert verdict["verified"] is False
    assert "final_pick_set_hash_mismatch" in verdict["reasons"]


def test_verify_manifest_fails_when_a_version_is_rewritten():
    picks, slips, record, _ = signed_board()
    forged = dict(record, judge_model="some-other-model")
    verdict = booking.verify_manifest(forged, slips, picks)
    assert verdict["verified"] is False
    assert "signing_record_hash_mismatch" in verdict["reasons"]


def test_final_pick_set_refuses_engine_picks():
    engine_pick = pick(99, source="goat")
    try:
        booking.final_pick_set_hash([engine_pick])
    except ValueError as error:
        assert "non Arbiter pick" in str(error)
    else:
        raise AssertionError("engine pick entered the signed set")


def test_book_signed_manifest_books_once_and_reload_verifies():
    picks, slips, record, board = signed_board()
    journal, minted = {}, []
    legs_by_code = {}

    def mint(chunk):
        code = "CODE%d" % len(minted)
        minted.append(code)
        legs_by_code[code] = [slips_mod.leg_identity(l) for l in chunk]
        return code

    result = booking.book_signed_manifest(
        record, slips, picks, board, live_from(picks), mint, journal,
        lambda code: legs_by_code[code], now=NOW)
    assert result["status"] == "booked"
    assert result["reload_verified"] is True
    assert journal[record["slip_manifest_hash"]]["status"] == "booked"

    again = booking.book_signed_manifest(
        record, slips, picks, board, live_from(picks), mint, journal,
        lambda code: legs_by_code[code], now=NOW)
    assert again["status"] == "duplicate_booking_refused"
    assert again["minted"] is False
    assert len(minted) == len(result["codes"])


def test_reload_mismatch_is_journalled_and_blocks_reminting():
    picks, slips, record, board = signed_board()
    journal = {}
    result = booking.book_signed_manifest(
        record, slips, picks, board, live_from(picks),
        lambda chunk: "WRONGCODE", journal,
        lambda code: [("other", "market", "", "outcome")], now=NOW)
    assert result["status"] == "reload_failed"
    assert journal[record["slip_manifest_hash"]]["status"] == \
        "reload_failed"
    again = booking.book_signed_manifest(
        record, slips, picks, board, live_from(picks),
        lambda chunk: "SECOND", journal, lambda code: [], now=NOW)
    assert again["status"] == "duplicate_booking_refused"
    assert again["existing_status"] == "reload_failed"


def test_unverified_manifest_never_books():
    picks, slips, record, board = signed_board()
    forged = dict(record, arbiter_version="arbiter-v9.9.9")
    result = booking.book_signed_manifest(
        forged, slips, picks, board, live_from(picks),
        lambda chunk: "NEVER", {}, lambda code: [], now=NOW)
    assert result["status"] == "refused"
    assert result["reason"] == "manifest_not_verified"
    assert result["codes"] == []


def test_credential_field_in_record_fails_verification():
    picks, slips, record, _ = signed_board()
    poisoned = dict(record, api_key="x")
    verdict = booking.verify_manifest(poisoned, slips, picks)
    assert verdict["verified"] is False
    assert any("credential_or_stake_field" in reason
               for reason in verdict["reasons"])
