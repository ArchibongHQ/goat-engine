#!/usr/bin/env python3
"""goat_verifier_void.py — G.O.A.T.'s own void rule (C1 §9, correction C8).

ORACLE supplies no void rule to copy ("void" in ORACLE settlement means
push, letter P). This module defines G.O.A.T.'s void rule from scratch:

- Void is an EXPLICIT FEED SIGNAL, never an inference. A fixture or
  market is void only when a feed SAYS so: postponed, abandoned,
  cancelled, awarded, or the market's line withdrawn with a voided
  status — from either score source (gismo or BetExplorer) or from the
  live SportyBet inventory. Absence of a score is NOT void; it is
  `unplayed` / `unsettled`, retried next run, never scored.
- Void BEFORE analysis: the fixture is excluded from the analysis
  universe (like SRL — it is not analyzable), noted in the acquisition
  log, and does not count toward the day's fixture total or the
  data-void allowance.
- Void AFTER booking: the leg grades as a PUSH (stake returned, letter
  P) in settlement — consistent with ORACLE's settlement meaning of void.
  It counts as neither a win nor a loss in hit rate or ROI, and its CLV
  is still recorded (odds taken vs closing) because the price signal is
  real even though the stake returned.
- Void AFTER verification but BEFORE booking: the market is gone (S4) —
  swap to the best gated alternative in the fixture; if the whole fixture
  is voided, the fixture becomes a NO_BET with code `no_markets` and a
  recorded reason (it is not a data void and does not consume that
  allowance).
- A voided row is NEVER scored as a loss. A leg graded push on a void is
  final; the settlement code must not re-grade it when a score later
  appears for a voided fixture (the feed signal governs, not the
  scoreline).
"""

VOID_SIGNALS = ("postponed", "abandoned", "cancelled", "canceled",
                "awarded", "voided", "void", "suspended")


def void_status(record):
    """Classify a fixture/market record's void state from explicit feed
    signals. Returns (status, signal) where status is one of:
    'void' (explicit void signal present), 'unplayed' (no score, no void
    signal — retry next run, never score), 'played' (a score exists).
    `record` may be an event dict, a gismo match_info dict, or a leg
    dict; the function only reads status-like fields, never infers from
    absence of a score."""
    if not isinstance(record, dict):
        return "unplayed", None
    text_fields = []
    for key in ("status", "match_status", "state", "void_reason",
                "result_status", "event_status"):
        value = record.get(key)
        if isinstance(value, str):
            text_fields.append(value)
    # A score source's explicit status field wins over everything else.
    for text in text_fields:
        lowered = text.strip().lower()
        for signal in VOID_SIGNALS:
            if signal in lowered:
                return "void", signal
    # A final score present means played (the feed signal governs, but a
    # score with no void signal is a played fixture).
    score = record.get("score") or record.get("final_score")
    if isinstance(score, dict) and (score.get("home") is not None or score.get("away") is not None):
        return "played", None
    if record.get("home_goals") is not None or record.get("away_goals") is not None:
        return "played", None
    return "unplayed", None


def grade_void_leg():
    """Settlement grade for a void-after-booking leg: push (letter P),
    stake fraction 0.0. Final — never re-graded as a loss, even if a
    score later appears (the feed signal governs, not the scoreline)."""
    return {"letter": "P", "outcome": "push", "stake_fraction": 0.0,
            "decided": False, "settled": True, "clv_recorded": True}


def void_before_analysis_action(event_id, fixture, signal):
    """The acquisition-log note for a void-before-analysis fixture: it is
    excluded from the analysis universe and counts toward neither the
    fixture total nor the data-void allowance."""
    return {
        "eventId": event_id, "fixture": fixture,
        "action": "excluded_from_universe",
        "reason": "void before analysis (explicit feed signal: %s)" % signal,
        "counts_toward_fixture_total": False,
        "counts_toward_data_void_allowance": False,
    }


def void_after_verification_action(event_id, fixture, whole_fixture_void):
    """Void after verification but before booking (S4): swap to the best
    gated alternative in the fixture; if the whole fixture is voided, the
    fixture becomes a NO_BET with code `no_markets` (not a data void)."""
    if whole_fixture_void:
        return {
            "eventId": event_id, "fixture": fixture,
            "action": "no_bet",
            "no_bet_reason_code": "no_markets",
            "reason": "fixture voided after verification (explicit feed signal)",
            "counts_toward_data_void_allowance": False,
        }
    return {
        "eventId": event_id, "fixture": fixture,
        "action": "swap_to_gated_alternative",
        "reason": "market voided after verification (explicit feed signal) — S4",
    }
