# Group A fragments — Guarani, Central, Defence Force, Carolina, from the Group A agent.

MODEL_FRAG = {
 "sr:match:77363068": dict(lh=1.14, la=1.27, ph=0.36, pd=0.28, pa=0.36,
    h1f=0.6, h1a=0.4, h2f=0.7, h2a=0.6, a1f=0.5, a1a=0.6, a2f=1.0, a2a=0.6,
    p1_o05=0.60, p2_o05=0.90, bhu_no_direct=0.50, corners=(4.4, 5.4, 9.8),
    data=60, news_note="9 previews; tight low-scoring final-day clash, models split with Trinidense a slight edge"),
 "sr:match:77474902": dict(lh=1.80, la=1.60, ph=0.46, pd=0.23, pa=0.31,
    h1f=0.9, h1a=0.8, h2f=0.9, h2a=0.8, a1f=0.8, a1a=0.9, a2f=0.8, a2a=0.9,
    p1_o05=None, p2_o05=None, bhu_no_direct=None, corners=None,
    data=25, news_note="4 previews; goals-heavy H2H, no draw in 12 meetings, home lean on last-season table"),
 "sr:match:77474906": dict(lh=2.00, la=1.00, ph=0.54, pd=0.22, pa=0.24,
    h1f=1.0, h1a=0.5, h2f=1.0, h2a=0.5, a1f=0.5, a1a=1.0, a2f=0.5, a2a=1.0,
    p1_o05=None, p2_o05=None, bhu_no_direct=None, corners=None,
    data=25, news_note="4 previews; Defence Force H2H-dominant favourite, San Juan in better form"),
 "sr:match:77317860": dict(lh=1.30, la=0.95, ph=0.44, pd=0.26, pa=0.30,
    h1f=0.65, h1a=0.475, h2f=0.65, h2a=0.475, a1f=0.475, a1a=0.65, a2f=0.475, a2a=0.65,
    p1_o05=None, p2_o05=None, bhu_no_direct=None, corners=None,
    data=50, news_note="3 previews; league leaders at home in the semifinal, tight low-scoring lean"),
}

META_FRAG = {
 "sr:match:77363068": dict(home="Club Guarani Asuncion", away="Sportivo Trinidense", league="Division de Honor",
    kickoff="00:00", previews=9, thin=False),
 "sr:match:77474902": dict(home="Central FC", away="Point Fortin FC", league="TT Premier League",
    kickoff="01:00", previews=4, thin=True),
 "sr:match:77474906": dict(home="Defence Force FC", away="San Juan Jabloteh", league="TT Premier League",
    kickoff="01:00", previews=4, thin=True),
 "sr:match:77317860": dict(home="Carolina Ascent USLW", away="Lexington SC", league="USL Super League, Women",
    kickoff="01:00", previews=3, thin=False),
}

PICK_META_FRAG = {
 "sr:match:77363068": dict(market="2nd Half - Total", specifier="total=0.5", outcome="Over 0.5",
    edge_basis="implied",
    rationale=("Both teams score heavily after the break: Guarani 2H 0.70/match and Trinidense 1.00/match over the last 10 "
      "(gismo stats_match_timeline, retrieved 4 Dec 2026 21:08 UTC); 2H Over 0.5 landed in 10/10 Guarani and 8/10 Trinidense "
      "last-10 matches (measured 0.90 vs Poisson cross-check 0.817), against a margin-removed implied 74.5% at the live 1.23. "
      "Contradiction: the last 5 H2H meetings produced just 3 goals (1-0, 0-0, 0-0, 1-1, 0-0) — but that is 5 meetings against a "
      "24-meeting 2.21 goals/match average, and the pick is halves-scoped, not full-time goals. Sensitivity: on the Poisson-only "
      "2H figure the pick ties AH Away +1.0 on combined score; the measured rate is what puts it first.")),
 "sr:match:77474902": dict(market="Double Chance", specifier="", outcome="Home or Away",
    edge_basis="EV",
    rationale=("No current-season data exists — TTPFL 26/27 started 2 Dec 2026 with 0 matches played (gismo, retrieved 4 Dec 2026 "
      "21:04 UTC) — so the pick rests on last season + H2H + market. H2H: 12 meetings, 6-0-6, never a draw, 3.58 goals/match "
      "(gismo stats_team_versusrecent); Over 2.5 landed in 10/12 H2H and FootyStats' 9-meeting H2H shows 0 draws with Over 2.5 at "
      "78%, cross-verified by golsinyali's Central last-10 all Over 2.5. With no draw in 12 H2H and the draw priced 3.60, "
      "'Home or Away' (not draw) is the highest-probability eligible line at 1.23. Contradiction: tips.gg's H2H (4-3-1 with a draw) "
      "conflicts with gismo's 6-0-6 and is rejected as stale (its 'last match' is dated 02.04.2023). NOTE: raw EV is -5.3 — a "
      "combined-score lean, not a value edge; Over 2.5 is not offered (only Over 3.5 @ 2.15).")),
 "sr:match:77474906": dict(market="Double Chance", specifier="", outcome="Home or Away",
    edge_basis="EV",
    rationale=("H2H dominance: Defence Force won 7 of 9, drew 2, never lost to San Juan (gismo stats_team_versusrecent, retrieved "
      "4 Dec 2026 21:04 UTC), winning the last 4 — 3-1, 3-1, 3-1, 2-1 — and soccerpunter has Defence Force winning 18 of the past "
      "26 meetings. 'Home or Away' @ 1.16 covers the two results H2H says happen and dodges the 22% draw. Contradiction: San Juan "
      "are in the better form (LWWWW vs Defence Force WLLDW, gismo stats_match_form) and xpect's model gives the home side only 48% "
      "against the market's 62.9% implied — so the blended home win is 54%, not the market's 63%. Also noted: soccerpunter's claim "
      "that Defence Force 'won the last five matches' conflicts with gismo's WLLDW and is not used. Near-tie: DNB Home @ 1.17.")),
 "sr:match:77317860": dict(market="Double Chance", specifier="", outcome="Home or Away",
    edge_basis="EV",
    rationale=("Playoff semifinal, 1st v 4th: Carolina (30 pts, league-best defence, 9 conceded in 14, 7 clean sheets in the last 10) "
      "host Lexington (23 pts, ended the season on 3 straight wins with GK Josephson's 3 straight shutouts; gismo tables + season "
      "fixtures, retrieved 4 Dec 2026 21:05 UTC; Gainbridge Super League official semifinal preview, 1 Dec 2026). H2H: Carolina "
      "3-1-2 in 6, both fall meetings 1-0 Carolina. A draw (26%) is the main threat to either side winning — Lexington took June's "
      "final 3-1 after extra time — so 'Home or Away' @ 1.29 is the highest-probability eligible line. Contradiction: oddsfilter's "
      "45/45/10 1X2 split (draw 45%) is rejected as implausible against the market (draw implied 27.8%) and the H2H (1 draw in 6). "
      "NOTE: raw EV is -3.2 — a combined-score lean; Over 1.5 (65.7%) and DNB Home @ 1.54 are eligible but score lower.")),
}
