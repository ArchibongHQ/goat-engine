"""DS19 Slice B: board presentation truth (Q1 Q2 Q5 Q6 Q7 Q10 Q14 Q15 Q16)."""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_presentation as bp  # noqa: E402

NOW = datetime(2026, 12, 19, 6, 0, tzinfo=timezone.utc)


def v(**kw):
    base = {"eventId": "e1", "home": "A", "away": "B", "verdict": "SELECTION",
            "market": "Over/Under", "outcome": "Over", "specifier": "1.5",
            "odds": 1.80, "confidence": 65.0, "implied_prob": 52.0,
            "value_edge": 13.0, "raw_edge": 15.0, "raw_prob": 67.0,
            "kickoff_wat": "2026-12-19T15:00:00+01:00",
            "odds_retrieved_at": "2026-12-19T05:30:00+00:00",
            "evidence_audit_accepted_verdict": "SUPPORTED",
            "story_aligned": True}
    base.update(kw)
    return base


# Q1 split labels
def test_gate_pass_is_slip_eligible():
    assert bp.pick_label(v(), NOW) == "Slip-eligible"


def test_gate_failed_is_watchlist_never_selection_recommendation():
    # One rule with the slip builder clean pool (20 Dec 2026):
    # hard fences watchlist a pick; ranking labels do not.
    for bad in (v(slip_eligible=False), v(thin_data=True),
                v(evidence_audit_accepted_verdict="NOT_SUPPORTED"),
                v(lb_ev=-0.30, ev_value=17.0)):
        label = bp.pick_label(bad, NOW)
        assert label == "Analysis pick (watchlist)", label
        assert "Selection recommendation" not in label
    for ranked in (v(gate_labels=["negative_ev"]),
                   v(labels=["story_unaligned"])):
        assert bp.pick_label(ranked, NOW) == "Slip-eligible"


def test_no_bet_label():
    assert bp.pick_label(v(verdict="NO_BET"), NOW) == "No bet"


# Q6 started / bookable buffer
def test_started_not_bookable_and_never_slip_eligible():
    started = v(kickoff_wat="2026-12-19T06:05:00+01:00")  # 05:05 UTC < NOW
    assert bp.bookable(started, NOW) is False
    assert bp.pick_label(started, NOW) == "Started, not bookable"
    inside = v(kickoff_wat="2026-12-19T07:05:00+01:00")  # 06:05 UTC, 5m
    assert bp.bookable(inside, NOW) is False
    ok = v(kickoff_wat="2026-12-19T07:11:00+01:00")  # 11m after
    assert bp.bookable(ok, NOW) is True


# Q2 headline EV from GOAT probability, wording guard
def test_headline_ev_recomputed_not_stamped():
    # confidence 65 at 1.80: 65*0.8 - 35 = 17.0, stamped ev lies
    assert bp.headline_ev(v(ev_value=-99.0)) == 17.0


def test_no_positive_value_wording_at_or_below_zero():
    assert "positive value" not in bp.value_wording(0.0)
    assert "positive value" not in bp.value_wording(-3.0)
    assert "positive value" in bp.value_wording(3.0)
    neg = v(confidence=40.0, odds=2.0, value_edge=5.0)
    assert bp.headline_ev(neg) < 0
    assert "positive value" not in bp.value_wording(bp.headline_ev(neg))


# Q5 odds age stats and per-leg flag
def test_odds_age_stats_truthful():
    vs = [v(odds_retrieved_at=(NOW - timedelta(hours=h)).isoformat())
          for h in (1, 2, 5, 9)]
    s = bp.odds_age_stats(vs, NOW)
    assert s["n"] == 4 and s["max_minutes"] == 540
    assert s["median_minutes"] == 210  # (120+300)/2
    assert s["p90_minutes"] >= 300
    assert s["share_over_4h"] == 0.5
    line = bp.odds_age_header(vs, NOW)
    for token in ("median", "p90", "max", "over 4h"):
        assert token in line


def test_per_leg_age_over_4h_flagged_for_reprice():
    old = v(odds_retrieved_at=(NOW - timedelta(hours=5)).isoformat())
    age = bp.leg_odds_age(old, NOW)
    assert age["over_4h"] is True and "reprice" in age["text"]
    fresh = bp.leg_odds_age(v(), NOW)
    assert fresh["over_4h"] is False


# Q7 reason codes from actual state, truth asserted
def test_no_bet_reason_codes_match_state():
    cases = [
        (v(verdict="NO_BET", kickoff_wat="2026-12-19T06:00:00+01:00"),
         "kicked_off"),
        (v(verdict="NO_BET", market=None, odds=None), "no_odds"),
        (v(verdict="NO_BET", pivot_failed=True, pivot_attempted=True), "pivot_failed"),
        (v(verdict="NO_BET",
           evidence_audit_accepted_verdict="NOT_SUPPORTED"),
         "audit_blocked"),
        (v(verdict="NO_BET", thin_data=True), "thin_data"),
        (v(verdict="NO_BET", market_unmodeled=True), "market_unmodeled"),
        (v(verdict="NO_BET", gate_labels=["negative_ev"]), "gate_blocked"),
    ]
    for verdict, code in cases:
        got = bp.no_bet_reason(verdict, NOW)
        assert got["code"] == code, (code, got)
        assert "Assigned market" not in got["text"]
        assert "doctrine" not in got["text"]


def test_false_recorded_reason_is_corrected_by_state():
    # Recorded kicked_off but kickoff is hours away and data is thin:
    # state wins over the stale recorded code.
    lying = v(verdict="NO_BET", no_bet_reason_code="kicked_off",
              thin_data=True)
    assert bp.no_bet_reason(lying, NOW)["code"] == "thin_data"


# Q10 interim wording
def test_interim_confidence_wording_no_calibrated_claim():
    line = bp.interim_confidence_line(scored_days=12, sample_size=340)
    assert "interim confidence" in line
    assert "not yet fitted calibration" in line
    assert "12 scored days" in line and "340" in line
    assert "calibrated" not in line.replace("not yet fitted calibration", "")


# Q14 counts assertion
def test_count_assertion_catches_mismatch():
    vs = [v(), v(eventId="e2", verdict="NO_BET")]
    bp.assert_board_counts({"fixtures": 2, "selections": 1,
                            "no_bets": 1}, vs)
    try:
        bp.assert_board_counts({"fixtures": 549}, vs)
    except AssertionError:
        pass
    else:
        raise AssertionError("mismatch not caught")


def test_postmortem_label_is_dynamic():
    assert bp.postmortem_label("2026-12-19") == "Yesterday (18 Dec)"
    assert bp.postmortem_label("2027-01-01") == "Yesterday (31 Dec)"


# Q15 coverage vector, tier, cap, thin mapping
def test_coverage_vector_and_tier():
    full = v(xg_kind="real", xg_source="fotmob", elo_home=1500,
             elo_away=1400, availability="known", weather="clear",
             news_rows_verified=3)
    cov = bp.coverage_vector(full, NOW)
    assert cov["tier"] == "full"
    assert all(cov["vector"][k] == "present" for k in
               ("xG", "Elo", "availability", "weather", "news", "odds age"))
    bare = v(xg_kind="none", data_score=95)
    cov2 = bp.coverage_vector(bare, NOW)
    assert cov2["tier"] == "thin"
    assert cov2["capped_quality"] <= 40  # core missing caps quality
    assert bp.is_thin_tier(bare, NOW) is True
    assert "Data score" not in cov2["text"]


def test_dashboard_counts_from_same_feature_table():
    vs = [v(xg_kind="real", xg_source="x", elo_home=1, elo_away=2,
            availability="known", weather="clear", news_rows_verified=1),
          v(eventId="e2", xg_kind="none")]
    counts = bp.coverage_counts(vs, NOW)
    assert counts["fixtures"] == 2
    assert counts["tiers"]["full"] == 1 and counts["tiers"]["thin"] == 1
    assert counts["present"]["xG"] == 1


# Q16 story conflict
def test_story_conflict_line_both_audit_labels():
    conflict = v(labels=["story_unaligned"],
                 evidence_audit_accepted_verdict="SUPPORTED",
                 verifier_label="VERIFIER_FLAG",
                 story_pick={"market": "BTTS", "outcome": "Yes",
                             "slip_eligible": False})
    line = bp.story_conflict_line(conflict)
    assert "story_unaligned" in line
    assert "SUPPORTED" in line and "VERIFIER_FLAG" in line
    assert "BTTS" not in line  # story pick hidden: gate failed
    assert "ranking penalty" in line
    # Story disagreement ranks, it does not fence the clean pool.
    assert bp.pick_label(conflict, NOW) == "Slip-eligible"
    assert bp.headline_pass(conflict, NOW) is False


def test_story_pick_shown_only_if_gate_pass():
    conflict = v(labels=["story_unaligned"],
                 story_pick={"market": "BTTS", "outcome": "Yes",
                             "slip_eligible": True})
    assert "BTTS" in bp.story_conflict_line(conflict)
    assert bp.story_conflict_line(v()) == ""


def test_slip_eligible_is_clean_pool_headline_needs_proof():
    # Slip-eligible follows the clean pool; headlines keep the
    # stricter positive-proof bar.
    bare = v()
    del bare["evidence_audit_accepted_verdict"], bare["story_aligned"]
    assert bp.pick_label(bare, NOW) == "Slip-eligible"
    assert bp.headline_pass(bare, NOW) is False
    neg = v(confidence=40.0, odds=2.0)
    assert bp.pick_label(neg, NOW) == "Analysis pick (watchlist)"
    stamped_neg = v(confidence=40.0, odds=2.0, slip_eligible=True,
                    lb_ev=-0.10, ev_value=-20.0,
                    gate_labels=["negative_ev"])
    assert bp.pick_label(stamped_neg, NOW) == "Slip-eligible"
    assert "positive value" not in bp.value_wording(bp.headline_ev(stamped_neg))
    # Expected value ranks categories inside the clean band. A
    # stamped pick whose lower bound expected value falls below
    # the clean band floor of minus twenty one point eight points
    # per one hundred staked is outside the clean slips, so the
    # card stays on the watchlist and agrees with the slip pool.
    stamped_out = v(confidence=40.0, odds=2.0, slip_eligible=True,
                    lb_ev=-0.30, ev_value=-20.0)
    assert bp.pick_label(stamped_out, NOW) == "Analysis pick (watchlist)"
    assert "positive value" not in bp.value_wording(
        bp.headline_ev(stamped_out))


def test_board_data_structured_fields_and_counts_sum():
    vs = [v(), v(eventId="e2", verdict="NO_BET", thin_data=True),
          v(eventId="e3", kickoff_wat="2026-12-19T06:30:00+01:00")]
    data = bp.board_data(vs, NOW, delivery_time="2026-12-19T06:05:00Z",
                         cutoff_time=NOW, scored_days=12, sample_size=340)
    card = data["cards"][0]
    assert card["card_label"] == "Slip-eligible"
    assert "Slip-eligible:" in card["card_text"]
    assert card["data_tier"] in ("full", "partial", "thin")
    assert set(card["coverage_vector"]) == {
        "xG", "Elo", "availability", "weather", "news", "odds age"}
    assert data["cards"][1]["reason_code"] == "thin_data"
    assert card["confidence_pct"] == 65.0
    assert card["confidence_fraction"] == 0.65
    assert card["headline_ev_fraction"] == card["headline_ev_pts"] / 100
    h = data["header"]
    assert h["build_time"] and h["delivery_time"] and h["cutoff_time"]
    assert h["scored_days"] == 12 and h["sample_size"] == 340
    c = h["counts"]
    assert c["slip_eligible"] + c["watchlist"] + c["no_bets"] \
        + c["started"] == c["fixtures"] == 3


def test_scrub_rationale_and_future_stamp():
    txt = bp.scrub_rationale(
        "Assigned market: X Home. Real reason here. "
        "This ships under the every-fixture doctrine: stuff.")
    assert "Assigned market" not in txt and "doctrine" not in txt
    assert "Real reason here" in txt
    future = v(odds_retrieved_at="2026-12-19T07:00:00+00:00")
    assert "stamp error" in bp.leg_odds_age(future, NOW)["text"]


# Owner decisions D1/D2/D4 (19 Dec 2026): approved labels on board.
# Queued, not run in the implementing slice (load queue).
def test_d1_d4_approved_slip_score_names():
    assert bp.slip_display_name(
        "top_3_slip_score", "Top 3 by Slip Score") == \
        "Top 3 by Slip Score (provisional)"
    assert bp.slip_display_name(
        "top_5_slip_score", "Top 5 by Slip Score") == \
        "Short 5 by Slip Score (provisional)"
    assert bp.slip_display_name(
        "top_8_slip_score", "Top 8 by Slip Score (step-up only)") == \
        "Top 8 by Slip Score (provisional, step-up only)"
    # Short slips keep their achieved count; existing Top 5 is
    # a different slip and keeps its name.
    assert bp.slip_display_name(
        "top_5_slip_score", "Top 5 by Slip Score (3 legs)") == \
        "Short 5 by Slip Score (provisional) (3 legs)"
    assert bp.slip_display_name("top_5", "Top 5") == "Top 5"


def test_d1_provisional_explained_and_d2_trial_label():
    for cat in ("single_pick", "steady_2", "top_3_slip_score",
                "top_5_slip_score", "top_8_slip_score",
                "non_under_three", "singles_basket"):
        lines = bp.slip_label_lines(cat)
        assert bp.TRIAL_SLIP_LINE in lines, cat
        assert "14 scored days" in bp.TRIAL_SLIP_LINE
        assert "not approved permanent" in bp.TRIAL_SLIP_LINE
    for cat in ("top_3_slip_score", "top_5_slip_score",
                "top_8_slip_score"):
        lines = bp.slip_label_lines(cat)
        assert bp.SLIP_SCORE_PROVISIONAL_LINE in lines, cat
    assert "weights are confirmed" in bp.SLIP_SCORE_PROVISIONAL_LINE
    assert "does not yet prove the ranking" in \
        bp.SLIP_SCORE_PROVISIONAL_LINE
    # A stale unapproved-weights note is not the D1 explanation.
    stale = "Slip Score v1.0 weights provisional pending owner approval"
    assert bp.SLIP_SCORE_PROVISIONAL_LINE in bp.slip_label_lines(
        "top_5_slip_score", existing=stale)
    assert bp.slip_label_lines("goal_rush", "Goal Rush") == []


def test_board_slip_table_prints_approved_labels():
    import build_report
    legs = [dict(v(eventId="e%d" % i), confidence=80, odds=1.4)
            for i in range(5)]
    slip = {"name": "Top 5 by Slip Score",
            "category": "top_5_slip_score", "legs": legs,
            "leg_summaries": [], "combined_odds": 5.378,
            "hit_rate": 0.327, "note": "", "empty_reason": None,
            "joint_honesty": None,
            "metrics_line": "joint hit probability 32.7%"}
    html = build_report.slip_table([slip], {}, display={})
    assert "Short 5 by Slip Score (provisional)" in html
    assert "Top 5 by Slip Score" not in html
    assert bp.SLIP_SCORE_PROVISIONAL_LINE in html
    assert bp.TRIAL_SLIP_LINE in html
    assert "joint hit probability 32.7%" in html


def test_telegram_booking_keys_use_approved_names():
    # Load the repo copy by path: test_e4_telegram imports the live
    # copy at collection and caches it in sys.modules, so a plain
    # import here would assert against live, not this branch.
    import importlib.util
    path = os.path.normpath(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..",
        "build_telegram_codes_message.py"))
    spec = importlib.util.spec_from_file_location(
        "build_telegram_codes_message_repo_ds19", path)
    bcm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bcm)
    assert bcm.BOOKING_KEYS[
        "Short 5 by Slip Score (provisional)"] == "top_5_slip_score"
    assert bcm.BOOKING_KEYS[
        "Top 3 by Slip Score (provisional)"] == "top_3_slip_score"
    assert "Top 5 by Slip Score" not in bcm.BOOKING_KEYS
