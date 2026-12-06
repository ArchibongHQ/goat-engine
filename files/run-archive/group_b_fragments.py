# Group B fragments — Universitario (sr:match:77112602), from the Group B agent.
# The 4 TDP fixtures are phantom-dropped (no fragments).

MODEL_FRAG = {
 "sr:match:77112602": dict(lh=1.85, la=1.05, ph=0.58, pd=0.23, pa=0.19,
    h1f=0.6, h1a=1.0, h2f=1.3, h2a=0.7, a1f=1.1, a1a=0.3, a2f=0.8, a2a=0.5,
    p1_o05=None, p2_o05=None, bhu_no_direct=None, corners=(6.4, 2.6, 9.0),
    data=60, news_note="9 previews; semifinal 2nd leg after 0-0 first leg, home favourite + goals lean"),
}

META_FRAG = {
 "sr:match:77112602": dict(home="Universitario de Deportes", away="Sport Huancayo", league="Liga 1",
    kickoff="02:30", previews=9, thin=False),
}

PICK_META_FRAG = {
 "sr:match:77112602": dict(market="1st Half - Over/Under", specifier="total=0.5", outcome="Over 0.5",
    edge_basis="implied",
    rationale=("Liga 1 semifinal 2nd leg at the Monumental after a 0-0 first leg on 29 Nov (BetMines, xg.football, "
      "Futbol24, Scorewave — cross-verified). Measured 1H rates 0.6 home + 1.1 away = 1.7 goals (gismo "
      "goal_timing_halves, last 10, retrieved 4 Dec 2026 21:08 UTC) give P(1H Over 0.5)=81.7% vs margin-removed "
      "implied 69.1% at 1.34; previews agree on goals (Forepitch xG 1.8-1.1, Over 2.5 55%; OddVora/SteadyPredict "
      "Over 1.5 78-79%). Contradiction noted: gismo's season table has Huancayo 16th on 16 pts, but previews put "
      "Huancayo 1st in the Clausura on 37 pts (Scorewave) — the table gap is NOT relied on; the pick rests on "
      "half-level scoring rates. Runner-up: Home Team Total Over 0.5 (55.69); 1X2 Home is ineligible only on "
      "odds (1.56 > 1.55 cap).")),
}
