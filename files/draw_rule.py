#!/usr/bin/env python3
"""draw_rule.py — F9: the published draw rule (Week 3).

Argmax almost never picks draws (1X2 Draw is always out of set),
though draws land in about a quarter of all football matches
(26.08% on the football-data backtest corpus, 38,642 matches,
seasons 2122-2627). The rule (PredictLix form): an even match within
10 points of win probability AND draw probability >= 25% -> Draw is
eligible. Adopted ONLY because it beats argmax on held-out log-loss:
pooled +0.0130 nats, 95% CI [+0.0098, +0.0162], n=31,327 (blended
triple); +0.0135 [+0.0102, +0.0166] on the F6 Dixon-Coles grid triple.
Draw rate 23.25% vs base 26.08% (argmax 0.01%). Draw picks are well
calibrated (29.77% hit vs 27.61% stated) but still lose money
(CLV -5.28%, ROI -6.37%) — this is a calibration/selection fix, not
edge. Full record: week3/f9/LANDING-RECORD-F9.md.

FLAG — default OFF. The rule changes the selection distribution, so
activation is a Phase B/C + Peter decision, never this module. The
thresholds are Loop-tunable parameters (program.md item 3); the flag
flip is the activation decision. A threshold that picks draws at
~2x the base rate is NOT a draw rule (the train-fitted grid corner,
gap 0.20 / floor 0.20, picks draws 48.92% of the time with worse ROI)
— the Loop search carries a draw-rate guard: rate within ~5 pts of
the base rate.
"""

#: Gap between the win probabilities (fractions, 0..1) at or below
#: which a match counts as "even". Loop-tunable.
DRAW_RULE_GAP = 0.10
#: Minimum draw probability (fraction) for the rule to fire.
#: Loop-tunable.
DRAW_RULE_MIN_DRAW = 0.25
#: Activation flag. True = Draw is eligible when the rule fires (see
#: draw_rule_fires). Set True by D-60 (10 Dec 2026): Peter delegated
#: the activation decision — activate F9 and re-pin the golden master
#: together. Never by the Loop, never by environment.
DRAW_RULE_ENABLED = True


def draw_rule_fires(ph, pd, pa, gap=DRAW_RULE_GAP,
                    min_draw=DRAW_RULE_MIN_DRAW):
    """True when the Draw line is eligible: the match is even
    (|ph - pa| <= gap) and the draw is likely enough (pd >= min_draw).
    Probabilities are fractions (0..1), as md["ph"]/["pd"]/["pa"].
    The 1e-9 absorbs binary float error at the inclusive boundary
    (0.40 - 0.30 is 0.10000000000000003, not 0.10); it is far below
    the 0.001 rounding of recorded probabilities, so it changes no
    real decision."""
    return abs(float(ph) - float(pa)) <= float(gap) + 1e-9 \
        and float(pd) >= float(min_draw)


def draw_eligible(ph, pd, pa):
    """The in_set value for the 1X2 Draw candidate: False unless the
    flag is on AND the rule fires. Flag OFF = today's behaviour."""
    if not DRAW_RULE_ENABLED:
        return False
    return draw_rule_fires(ph, pd, pa)
