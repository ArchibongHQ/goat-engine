import engine_selfcheck as es


def _result():
    return {
        "summary": {"swaps": 11, "corrections": 0, "labels": 75, "keep": 72},
        "reverted_swaps": ["sr:match:1"] * 11,
        "legs": [
            {"goal_verifier": {"action": "SWAP",
                               "evidence_audit": {"verdict": "SUPPORTED"}}},
            {"goal_verifier": {"action": "KEEP_LABELLED",
                               "reason": "GOAL_TARGET_AUDIT: swap target X "
                                         "audited WEAKLY_SUPPORTED "
                                         "(CONF_FORMULA_MISMATCH) - swap "
                                         "reverted, leg kept with flag",
                               "evidence_audit": {"verdict": "NOT_SUPPORTED",
                                                  "flags": ["LAMBDA_NO_SOURCE"]}}},
            {"goal_verifier": {"action": "KEEP_LABELLED",
                               "reason": "swap reverted",
                               "evidence_audit": {"verdict": "WEAKLY_SUPPORTED"}}},
        ],
    }


def test_counts_side_by_side_include_reverts():
    c = es.verifier_reporting_counts(_result())
    assert c["swaps"] == 11 and c["corrections"] == 0
    assert c["labels"] == 75 and c["reverts"] == 2
    assert c["reverted_swap_ids"] == 11
    line = es.format_verifier_counts(c)
    for token in ("swaps proposed=11", "corrections=0", "labels=75", "target-audit reverts=2"):
        assert token in line


def _kasimpasa():
    # Shipped pick is corners Over 3.5; the evidence audit was run on
    # Away Team Or Over X.5 Yes total=2.5 before the board gate swap.
    audit = {"verdict": "SUPPORTED", "flags": [],
             "evidence": "away or Over 2.5: lambda 1.00/2.21 -> 81.0%"}
    es.bind_evidence_audit(audit, "sr:match:72723396",
                           "Away Team Or Over X.5", "total=2.5", "Yes")
    return {"eventId": "sr:match:72723396",
            "home": "Kasimpasa Istanbul", "away": "Fenerbahce Istanbul",
            "market": "Home Team Total Corners", "specifier": "total=3.5",
            "outcome": "Over 3.5", "market_family": "corners",
            "evidence_audit_stale": False,
            "goal_verifier": {"action": "KEEP", "evidence_audit": audit}}


def test_kasimpasa_evidence_not_bound_to_shipped_corners_pick():
    v = _kasimpasa()
    status = es.evidence_binding_status(v)
    assert status["bound"] is False
    assert status["status"] == "EVIDENCE_KEY_MISMATCH"
    # Label is checked against the key before it is accepted.
    assert es.accepted_audit_label(v) == "UNVERIFIABLE"
    data = es.corners_slip_eligibility_data(v)
    assert data["is_corners"] is True
    assert data["audit_supported"] is False
    assert data["evidence_bound"] is False


def test_unbound_legacy_audit_label_not_accepted():
    v = _kasimpasa()
    audit = v["goal_verifier"]["evidence_audit"]
    for key in list(audit):
        if key == "evidence_key" or key.startswith("audited_"):
            del audit[key]
    assert es.evidence_binding_status(v)["status"] == "EVIDENCE_UNBOUND"
    assert es.accepted_audit_label(v) == "UNVERIFIABLE"


def _cardiff():
    audit = {"verdict": "NOT_SUPPORTED",
             "flags": ["CORNERS_FOR_CONTRADICTS", "LAMBDA_NO_SOURCE"],
             "evidence": "corners Over 2.5: expected 2.53, P=46.4%"}
    es.bind_evidence_audit(audit, "sr:match:cardiff",
                           "Home Team Total Corners", "total=2.5", "Over 2.5")
    return {"eventId": "sr:match:cardiff",
            "market": "Home Team Total Corners", "specifier": "total=2.5",
            "outcome": "Over 2.5", "market_family": "corners",
            "slip_eligible": True,
            "goal_verifier": {"action": "KEEP_LABELLED",
                              "evidence_audit": audit}}


def test_corners_not_supported_and_lambda_unsourced_exposed_not_frozen():
    v = _cardiff()
    assert es.accepted_audit_label(v) == "NOT_SUPPORTED"
    data = es.corners_slip_eligibility_data(v)
    assert data["audit_supported"] is False
    assert data["lambda_sourced"] is False
    assert data["evidence_bound"] is True
    assert data["slip_eligibility_data_complete"] is False
    # Exposing the data must not freeze corners by itself.
    assert v["slip_eligible"] is True
    assert "slip_eligible" not in data


def test_corners_supported_with_lambda_source_is_complete():
    v = _cardiff()
    v["goal_verifier"]["evidence_audit"] = {
        "verdict": "SUPPORTED", "flags": [],
        "lambda_source": "corners_for_against season rates n=10"}
    es.bind_evidence_audit(v["goal_verifier"]["evidence_audit"],
                           "sr:match:cardiff", "Home Team Total Corners",
                           "total=2.5", "Over 2.5")
    data = es.corners_slip_eligibility_data(v)
    assert data["audit_supported"] is True
    assert data["lambda_sourced"] is True
    assert data["slip_eligibility_data_complete"] is True


def test_line_change_breaks_binding():
    v = _cardiff()
    v["specifier"] = "total=3.5"
    v["outcome"] = "Over 3.5"
    assert es.evidence_binding_status(v)["bound"] is False


def test_audit_found_when_engine_selfcheck_block_present():
    v = _cardiff()
    v["engine_selfcheck"] = {"outcome": "SUPPORTED"}
    data = es.corners_slip_eligibility_data(v)
    assert data["audit_label"] == "NOT_SUPPORTED"
    assert data["lambda_sourced"] is False

import unittest as _unittest
class _PlainFunctionTests(_unittest.TestCase):
    pass
def _register_plain_tests():
    # Register inside a function: a module-level loop leaves its
    # last value bound in globals, and that value is this class
    # itself, so the unittest loader finds the same TestCase
    # under two names and runs every test twice (20 Dec 2026
    # nightly: today_board_recompute errored twice).
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            setattr(_PlainFunctionTests, name,
                    lambda self, f=fn: f())
_register_plain_tests()
del _register_plain_tests
