# Group C fragments — JEF, Iwate, Vonds, Broadmeadow, from the Group C agent.
# Babuza FC is phantom-dropped (no fragments).

MODEL_FRAG = {
 "sr:match:72149938": dict(lh=1.44, la=1.89, ph=0.25, pd=0.24, pa=0.51,
    h1f=0.6, h1a=0.3, h2f=0.7, h2a=1.0, a1f=0.8, a1a=0.5, a2f=1.0, a2a=1.0,
    p1_o05=0.650, p2_o05=0.900, bhu_no_direct=0.750, corners=(2.7, 6.8, 9.5),
    data=60, news_note="8 previews; Kashima win + goals"),
 "sr:match:72665130": dict(lh=1.05, la=1.42, ph=0.29, pd=0.28, pa=0.43,
    h1f=0.3, h1a=0.6, h2f=0.7, h2a=0.6, a1f=0.8, a1a=0.4, a2f=0.7, a2a=0.8,
    p1_o05=0.650, p2_o05=0.650, bhu_no_direct=0.650, corners=None,
    data=60, news_note="5 previews; near-even, slight away lean"),
 "sr:match:72665134": dict(lh=1.06, la=1.08, ph=0.36, pd=0.29, pa=0.35,
    h1f=0.5, h1a=0.3, h2f=0.5, h2a=0.5, a1f=0.3, a1a=0.7, a2f=0.8, a2a=1.0,
    p1_o05=0.650, p2_o05=0.750, bhu_no_direct=0.550, corners=None,
    data=60, news_note="4 previews; dead even, draw-heavy"),
 "sr:match:77321692": dict(lh=1.30, la=1.32, ph=0.33, pd=0.25, pa=0.42,
    h1f=0.57, h1a=0.57, h2f=1.43, h2a=0.43, a1f=0.71, a1a=0.71, a2f=1.0, a2a=0.29,
    p1_o05=0.643, p2_o05=0.857, bhu_no_direct=0.500, corners=None,
    data=60, news_note="9 previews; South Melbourne win, goals contested"),
}

META_FRAG = {
 "sr:match:72149938": dict(home="JEF United Chiba", away="Kashima Antlers",
    league="J1 League", kickoff="05:00", previews=8, thin=False),
 "sr:match:72665130": dict(home="Iwate Grulla Morioka", away="Briobecca Urayasu",
    league="Japan Football League", kickoff="05:00", previews=5, thin=False),
 "sr:match:72665134": dict(home="Vonds Ichihara FC", away="Verspah Oita",
    league="Japan Football League", kickoff="05:00", previews=4, thin=False),
 "sr:match:77321692": dict(home="Broadmeadow Magic FC", away="South Melbourne FC",
    league="Australian Championship", kickoff="05:00", previews=9, thin=False),
}

PICK_META_FRAG = {
 "sr:match:72149938": dict(market="Away O/U", specifier="total=0.5",
    outcome="Over 0.5", edge_basis="implied",
    rationale=("Kashima scored 18 in their last 10 (1.8/match) and 14 in 7 away (2.0/match) "
      "(gismo stats_match_timeline + stats_season_tables, retrieved 4 Dec 2026 21:08 UTC); "
      "model lambda_a 1.89 gives P(Kashima score >=1)=84.9% vs margin-removed implied 82.7%. "
      "All 8 previews make Kashima favourites (SportsMole 50.6%, Forepitch 48%, Accurena 59%, "
      "Pitchside 52%), most likely score 1-2, and Kashima won 4 of the last 5 H2H (gismo funfacts, "
      "cross-verified by Futbol24). Caveat: 1.15 short price, calibrated value edge -9.8 — a "
      "combined-score pick (55.87) in a near-tie with Over 1.5 (55.75) and 2H Over 0.5 (55.38); "
      "Home Team Total Over 0.5 scored higher (63.49) but its 1.56 odds exceed the 1.55 "
      "eligibility cap. MSport 1X2 (5.10/3.96/1.66) agrees with SportyBet's away lean.")),
 "sr:match:72665130": dict(market="Double Chance", specifier="",
    outcome="Draw or Away", edge_basis="EV",
    rationale=("Briobecca 11th (1.29ppg, form WWLWL) over Iwate 14th (1.07ppg, form DWDLL) "
      "(gismo stats_season_tables/form, retrieved 4 Dec 2026 21:08 UTC); model P(not home win) "
      "=71.0% vs margin-removed implied 64.7%, and the JFL shows no home advantage this season "
      "(1.15 home vs 1.48 away goals/match). ScoreBat AI leans away 40%/draw 30%/home 30%. "
      "Contradiction noted: H2H is 1-1-1 over 3 meetings (Tips.GG, cross-verified by PGLive) "
      "vs gismo's 2 meetings (0-1-1) — small samples either way. Caveat: calibrated EV edge "
      "-12.0, a combined-score pick (50.35) just ahead of DC 12 (49.75) and Over 1.5 (49.33); "
      "MSport 1X2 (2.55/3.15/2.50) agrees it is near-even.")),
 "sr:match:72665134": dict(market="Goal Bounds", specifier="",
    outcome="1-3", edge_basis="implied",
    rationale=("Both sides on 21 points, 5th vs 6th, Vonds WDWWD vs Verspah WLWLD (gismo "
      "stats_season_tables/form, retrieved 4 Dec 2026 21:08 UTC); expected total 2.14 gives "
      "P(1-3 goals)=71.3% vs 60.2% implied by the book's own exact-total partition ('0','1','2',"
      "'3','4','5+'). ScoreBat AI is dead even (35/32/33) and Statarea's goal bands put 2-3 "
      "goals at 50-60%; no H2H meetings exist (gismo). Verspah lost their last two 2-5 and 0-3 "
      "(Global Sports Archive) but Vonds failed to score in 30% of their last 10. This is the "
      "only eligible pick with a positive calibrated edge (+2.1) and the top combined score "
      "(50.63) ahead of DC 12 (49.45); MSport 1X2 (2.36/3.35/2.60) agrees.")),
 "sr:match:77321692": dict(market="Double Chance", specifier="",
    outcome="Home or Away", edge_basis="EV",
    rationale=("Semifinal, single match with penalties possible (gismo match_info); both group "
      "winners — Broadmeadow Group B 1st (14 pts, 2.17 GF/match) vs South Melbourne Group A 1st "
      "(13 pts, 0.67 GA/match) (gismo stats_season_tables, retrieved 4 Dec 2026 21:08 UTC). "
      "The board does not buy the book's 1.46 away price (model P(A)=42% vs 62.0% implied), so "
      "it takes the not-draw at 75.0% rather than a side. Previews agree South Melbourne win "
      "~45-51% (9 previews) but split on goals (Oddsmith Under 2.5 58% vs Betimate Over 2.5 "
      "72.5%). Contradiction noted: H2H is 2 meetings, both South Melbourne wins (gismo) vs "
      "OddVora's 'no meetings on file' — gismo match records preferred. Caveat: 1.17 short "
      "price, calibrated EV edge -26.3; combined-score pick (52.90) ahead of Home Team Total "
      "Over 0.5 (50.86). AH Home +1.5 @1.59 scored higher (77.91) but is out of the rule-19 set "
      "(driver: only Away +1.5/+1.0 in_set) and its 1.59 odds exceed the 1.55 cap.")),
}
