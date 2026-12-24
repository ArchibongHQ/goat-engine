"""Slice A (20 Dec 2026): audit, label and coverage truth.

Arsenal v Man Utd shape: a rich Premier League corners pick
audited at 1.45, shipped at 1.46 after an odds refresh. The
stale audit made the card watchlist and the header count zero
slip-eligible while the verdict stamp said eligible, and the
coverage vector read thin because it never read enrichment.
Fix: fresh exact audit at the final price before slips build,
one accepted label for header, cards, headline pool and slip
pool, coverage populated from the enrichment record. Q4 is
not weakened: NOT_SUPPORTED hard-blocks every slip including
Lottery, UNVERIFIABLE is watchlist only.
"""
import copy
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_presentation as bp  # noqa: E402
import build_report as br  # noqa: E402
import slip_builder as sb  # noqa: E402

NOW = datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc)
EID = "sr:match:arsenal-manutd"


def verdict(**kw):
    base = {
        "eventId": EID, "home": "Arsenal", "away": "Man Utd",
        "league": "Premier League", "verdict": "SELECTION",
        "market": "Away Team Total Corners",
        "market_family": "corners", "outcome": "Over 2.5",
        "specifier": "total=2.5", "odds": 1.46,
        "confidence": 69.2, "raw_prob": 84.0,
        "implied_prob": 66.0, "value_edge": 3.2,
        "raw_edge": 18.0, "lb_ev": 0.01, "ev_value": 1.03,
        "data_score_published": 65.0, "story_aligned": True,
        "slip_eligible": True,
        "kickoff_wat": "2026-12-20T17:30:00+01:00",
        "odds_retrieved_at": "2026-12-20T05:30:00+00:00",
        "corners_lambda": {"source": "non_goal_rates last 5",
                           "home": 5.0, "away": 4.65,
                           "total": 9.65},
        "evidence_audit_stale": True,
        "evidence_audit_accepted_verdict": "NOT_SUPPORTED",
        "gate_labels": ["audit_not_supported",
                        "evidence_audit_stale"],
        "goal_verifier": {"action": "KEEP", "evidence_audit": {
            "verdict": "NOT_SUPPORTED",
            "recomputed_prob": 84.0, "delta_pts": 0.0,
            "audited_market": "Away Team Total Corners",
            "audited_outcome": "Over 2.5",
            "audited_specifier": "total=2.5",
            "audited_odds": 1.45,
            "evidence_key": {
                "eventId": EID,
                "market": "Away Team Total Corners",
                "outcome": "Over 2.5",
                "specifier": "total=2.5", "odds": 1.45}}},
    }
    base.update(kw)
    return base


def enrichment(away_for=5.6, home_against=4.65):
    cell = lambda value: {"value": value, "source": "test"}  # noqa: E731
    return {EID: {
        "retrieved_at": "2026-12-20T05:00:00+00:00",
        "previews_found": 5,
        "previews": [{"title": "preview %d" % i}
                     for i in range(5)],
        "news": {"home": {"rows": [{"title": "team news"}]},
                 "away": {"rows": []}},
        "non_goal_rates": {
            "home": {"corners": {"for_avg": 6.0,
                                 "against_avg": home_against,
                                 "for_n": 5},
                     "matches_with_data": 5},
            "away": {"corners": {"for_avg": away_for,
                                 "against_avg": 4.0,
                                 "for_n": 5},
                     "matches_with_data": 5}},
        "enrichment": {
            "attacking": {"home": {"xg": cell(1.9)},
                          "away": {"xg": cell(1.6)}},
            "elo": {"home": cell(1900), "away": cell(1750)},
            "squad_availability": {
                "home": {"confirmed_injuries_fotmob":
                         cell(["Player A"])},
                "away": {"confirmed_injuries_fotmob":
                         cell(["Player B"])}},
            "match_context": {"weather": cell(
                {"temperature_c": 8.0})}},
    }}


def test_stale_audit_one_truth_before_reaudit():
    v = verdict()
    assert bp.accepted_audit_label(v) == "NOT_SUPPORTED"
    assert sb.audit_verdict(v) == "NOT_SUPPORTED"
    assert br._audit_verdict(v) == "NOT_SUPPORTED"
    assert bp.pick_label(v, NOW) == "Analysis pick (watchlist)"
    data = bp.board_data([v], NOW, enrichment=enrichment())
    assert data["header"]["counts"]["slip_eligible"] == 0
    assert data["header"]["counts"]["watchlist"] == 1
    assert data["cards"][0]["slip_eligible"] is False
    assert br.headline_pool([v], NOW) == []
    ok, reasons = sb.slip_admission(v, {}, "lottery_ticket")
    assert ok is False and "audit_not_supported" in reasons
    reason = bp.watchlist_reason(v, NOW)
    assert "NOT_SUPPORTED" in reason and "stale" in reason
    assert "1.45" in reason and "1.46" in reason
    assert "hard block" in reason


def test_fresh_exact_audit_restores_agreement():
    # Arsenal confidence 69.2 against recomputed 84.3: the
    # fresh audit is WEAKLY_SUPPORTED (confidence formula
    # mismatch), so every surface agrees on watchlist and the
    # card names why. Nothing is buried silently.
    verdicts, stats = br.reaudit_stale_verdicts(
        [verdict()], enrichment())
    assert stats["reaudited"] == 1, stats
    v = verdicts[0]
    audit = v["goal_verifier"]["evidence_audit"]
    assert audit["audited_odds"] == 1.46
    assert audit["audited_market"] == "Away Team Total Corners"
    assert audit["audited_specifier"] == "total=2.5"
    assert audit["audited_outcome"] == "Over 2.5"
    assert bp.accepted_audit_label(v) == "WEAKLY_SUPPORTED"
    assert sb.audit_verdict(v) == "WEAKLY_SUPPORTED"
    assert bp.pick_label(v, NOW) == "Analysis pick (watchlist)"
    data = bp.board_data([v], NOW, enrichment=enrichment())
    assert data["header"]["counts"]["slip_eligible"] == 0
    assert data["cards"][0]["audit_stale"] is False
    assert br.headline_pool([v], NOW) == []
    # Test-change-reason (24 Dec 2026 corners funnel fix): weak
    # exact-leg audit labels and penalty-ranks a corners leg; it
    # no longer fences slip admission. The board surfaces above
    # still count the pick watchlist and not slip-eligible.
    ok, reasons = sb.slip_admission(v, {}, None)
    assert ok is True, reasons
    assert "corners_audit_weakly_supported" in v["gate_labels"]
    assert ok is True and reasons == []
    assert "audit_weakly_supported" in sb.slip_ranking_labels(v, {}, None)
    assert "WEAKLY_SUPPORTED" in bp.watchlist_reason(v, NOW)


def test_fresh_supported_audit_is_eligible_everywhere():
    # Formula-consistent confidence: fresh audit SUPPORTED at
    # the final price, and header, card, headline pool and
    # slip pool all admit the pick.
    verdicts, stats = br.reaudit_stale_verdicts(
        [verdict(confidence=83.1, value_edge=17.1)],
        enrichment())
    assert stats["reaudited"] == 1, stats
    v = verdicts[0]
    assert bp.accepted_audit_label(v) == "SUPPORTED"
    assert sb.audit_verdict(v) == "SUPPORTED"
    assert bp.pick_label(v, NOW) == "Slip-eligible"
    data = bp.board_data([v], NOW, enrichment=enrichment())
    assert data["header"]["counts"]["slip_eligible"] == 1
    assert data["cards"][0]["slip_eligible"] is True
    assert br.headline_pool([v], NOW) == [v]
    ok, reasons = sb.slip_admission(v, {}, None)
    assert ok is True, reasons


def test_fresh_not_supported_still_hard_blocks():
    # Same fixture, corner rates contradict the pick: the
    # fresh audit says NOT_SUPPORTED at the final price and
    # Q4 blocks every slip, Lottery included, with the reason
    # printed instead of a silent burial.
    verdicts, stats = br.reaudit_stale_verdicts(
        [verdict()], enrichment(away_for=2.0, home_against=2.0))
    assert stats["reaudited"] == 1, stats
    v = verdicts[0]
    assert bp.accepted_audit_label(v) == "NOT_SUPPORTED"
    assert bp.pick_label(v, NOW) == "Analysis pick (watchlist)"
    for category in (None, "lottery_ticket"):
        ok, reasons = sb.slip_admission(v, {}, category)
        assert ok is False and "audit_not_supported" in reasons
    reason = bp.watchlist_reason(v, NOW)
    assert "NOT_SUPPORTED" in reason and "hard block" in reason


def test_unverifiable_watchlist_when_no_enrichment():
    v = verdict(evidence_audit_accepted_verdict="UNVERIFIABLE",
                gate_labels=["audit_unverifiable",
                             "evidence_audit_stale"])
    v["goal_verifier"]["evidence_audit"]["verdict"] = "SUPPORTED"
    verdicts, stats = br.reaudit_stale_verdicts([v], {})
    assert stats["reaudited"] == 0, stats
    v = verdicts[0]
    assert bp.accepted_audit_label(v) == "UNVERIFIABLE"
    assert sb.audit_verdict(v) == "UNVERIFIABLE"
    assert bp.pick_label(v, NOW) == "Analysis pick (watchlist)"
    ok, reasons = sb.slip_admission(v, {}, "lottery_ticket")
    assert ok is False and reasons
    assert "UNVERIFIABLE" in bp.watchlist_reason(v, NOW)


def test_coverage_vector_from_enrichment_not_thin():
    v = verdict()
    bare = bp.coverage_vector(v, NOW)
    assert bare["tier"] == "thin"  # verdict fields alone
    cov = bp.coverage_vector(
        v, NOW, enrich=enrichment()[EID])
    assert cov["tier"] == "full", cov
    assert all(state == "present"
               for state in cov["vector"].values()), cov
    assert cov["quality"] == 65.0
    assert cov["capped_quality"] == 65.0
    counts = bp.coverage_counts([v], NOW,
                                enrichment=enrichment())
    assert counts["tiers"]["full"] == 1
    data = bp.board_data([v], NOW, enrichment=enrichment())
    assert data["cards"][0]["data_tier"] == "full"
    assert data["cards"][0]["coverage_vector"]["news"] \
        == "present"


def test_fixture_card_prints_coverage_and_reason():
    v = verdict()
    event = {"eventId": EID, "home": "Arsenal",
             "away": "Man Utd", "stats": {}, "external": {},
             "odds": {"markets": [], "retrieved_at":
                      "2026-12-20T05:30:00+00:00"}}
    html = br.fixture_card(
        1, copy.deepcopy(v), event, None,
        enrich=enrichment()[EID], now=NOW)
    assert "Coverage tier: full" in html
    assert "Watchlist reason:" in html
    assert "NOT_SUPPORTED" in html


def test_audit_blocked_reads_every_location():
    # 20 Dec drift port: an exact-leg UNVERIFIABLE in any
    # recorded location blocks, even behind a supported stamp.
    for holder in ("top", "goal_verifier", "engine_selfcheck"):
        v = {"evidence_audit_accepted_verdict": "WEAKLY_SUPPORTED"}
        audit = {"verdict": "UNVERIFIABLE"}
        if holder == "top":
            v["evidence_audit"] = audit
        else:
            v[holder] = {"evidence_audit": audit}
        assert bp.accepted_audit_label(v) == "UNVERIFIABLE", holder
        assert bp.audit_blocked(v) is True, holder
    v = {"evidence_audit_accepted_verdict": "SUPPORTED",
         "engine_selfcheck": {"swap_target_audit": {
             "verdict": "NOT_SUPPORTED"}}}
    assert bp.accepted_audit_label(v) == "NOT_SUPPORTED"
    assert bp.audit_blocked(v) is True
