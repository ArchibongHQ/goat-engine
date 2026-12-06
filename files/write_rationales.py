#!/usr/bin/env python3
"""Write rationales_2026-12-06.json from early_candidates.json.

Market/specifier/outcome/edge_basis come straight from the live-derived
pass-1 dump (never retyped); the rationale text is written here. The driver
re-verifies market/specifier/outcome against the live inventory at run time.
Convention (5 Dec): edge_basis "EV" for EV picks, "implied" otherwise.
"""
import json, os

WORK = "/home/hatch/workspace/daily-runs/2026-12-06"

RAT = {
"sr:match:77363154": (
 "Plaza Amador have scored in each of their last 33 league matches, average 2.5 goals a game over their last 6, "
 "and hit Over 2.5 in each of their last 5; the model expects ~2.8 total goals (lam 1.55/0.63) and rates a two-goal "
 "half at 79.7% (SportyBet odds retrieved 5 Dec ~22:09 WAT; previews: 5 sources, 5 Dec ~22:50 WAT). "
 "Both Halves Under 1.5 - No needs one half with two or more goals, which Plaza's scoring rate makes the likeliest "
 "shape; the research pick was the plain Over 1.5 (74%) and Goal Bounds 1-3 @ 1.47 was the runner-up. "
 "The cap on confidence: BananaGoal flags possible rotation (Rose, Walder) in a play-off tie, and Arabe Unido are "
 "unbeaten in 7 of 8 away matches this season."),
"sr:match:77407190": (
 "This is the CONCACAF W Championship final on neutral ground in Houston, and the pick is Jamaica +1.0 - Jamaica "
 "win or draw, or lose by exactly one goal and the stake is refunded - at 2.05. Jamaica beat the USA 1-0 in the "
 "semi-final, a first-ever win over them, while Canada laboured to a 1-0 win over Mexico with only one shot on "
 "target; the model rates the teams near-even (lam 1.01/1.12), which gives the +1.0 line a 73.2% value including "
 "the half-push. Honest caveat: this is THIN DATA (data score 30, only 2 season matches in the model), the market "
 "prices Canada strong favourite at 1.46 and the research pick was DNB Canada (62%) - the model likely under-rates "
 "Canada, so the verifier must adjudicate. Runner-up was AH Home +1.5 @ 1.61."),
"sr:match:77389068": (
 "Bucaramanga are unbeaten in their last 5 home games (3W 2D) and average 2.2 goals a game in the group, while "
 "Millonarios have no away win in their last 3 (2D 1L); the model rates the home win at 72.0% (lam 2.34/0.80) "
 "and DNB Home at 1.68 carries a +38.0 EV edge (previews: 5 sources, 5 Dec ~22:50 WAT). Draw No Bet takes the "
 "draw cover at a fair price - the straight home win @ 2.40 was the runner-up. The research pick was Over 1.5 "
 "(70%): the goals angle is live, but the DNB outscored it on combined score (88.5). Note the counter: Millonarios "
 "won the reverse fixture 4-1 on 25 Nov and have conceded only 1 goal in 4 group games."),
"sr:match:77389070": (
 "In the Clasico Vallecaucano, Deportivo Cali are winless in 6 but the derby home advantage and the draw cover "
 "make DNB Home @ 1.65 the pick (model home win 66.2%, lam 1.65/0.49, +32.5 EV edge). The research pick agrees on "
 "direction - Double Chance 1X (68%) - and AH Home +0.5 @ 1.36 was the runner-up. Honest note: this pick leans on "
 "home advantage rather than form - America won the last meeting 2-1 on 24 Nov and have the better recent record "
 "in the fixture - and the models expect a low-scoring game (~2.0 total goals, most likely 1-0 or 1-1)."),
"sr:match:77369244": (
 "Inter are hard to beat at home (2 defeats in 10) and the model rates home-or-draw at 77.3%, which makes Double "
 "Chance 1X @ 1.35 the engine's pick - but this is the board's weakest leg (combined score 58.4, calibrated value "
 "edge -7.8) and the research pick is the OPPOSITE side, Double Chance X2 (68%). The case against: Firpo have won "
 "4 and drawn 2 of the last 6 meetings, TipStadium rates X2 at 76% confidence, and the Goalvio model has this "
 "near-even (Inter 32% / draw 32% / Firpo 36%) with 0-0 the most likely score. The verifier must adjudicate this "
 "one; Goal Bounds 1-3 @ 1.41 was the runner-up."),
"sr:match:76244864": (
 "This is the Caribbean Cup final second leg after a 1-1 first leg, and 1-3 total goals covers the likeliest "
 "shapes: a 1-1 draw sends Portmore through on away goals, a 2-1 Mount Pleasant win takes the title (model rates "
 "1-3 goals at 70.4%). The research pick agrees on goals - Over 1.5 (65%) - and Away Team Total Over 0.5 @ 1.41 "
 "was the runner-up. The cap: only 3 of the last 5 head-to-heads passed 1.5 goals, Portmore can advance with a "
 "scoring draw so they have an incentive to keep it tight, and the value edge is thin (+6.0, calibrated -3.0)."),
"sr:match:76760650": (
 "Both sides arrive in form - New England won 8 of their final 9 regular-season games and Columbus are on an "
 "eight-game winning streak, sweeping Miami 3-0 and 1-0 without conceding - but New England won the last three "
 "meetings (aggregate 7-3) and the Opta supercomputer gives them 40.7% to Columbus's 33.5%; DNB Home @ 1.81 takes "
 "the home side with the draw covered (+32.8 EV edge). The research pick was BTTS Yes (62%) and Home Team Total "
 "Over 1.5 @ 2.30 was the runner-up. Note the counter: Columbus kept Miami scoreless across both legs of Round One, "
 "New England are missing Campana, and To Qualify is offered on this single-elimination tie (priced in the family "
 "record)."),
"sr:match:77364224": (
 "Motagua won the first leg 3-2 away, are 7-1 at home this season, and lead the head-to-head 27-5 over 42 league "
 "meetings; the model rates the home win at 71.2% (lam 1.97/0.55) and the straight win @ 1.49 outscored the safer "
 "DC 1X @ 1.13. The research pick was Motagua team total Over 1.5 (68%) - the goals angle is the runner-up "
 "direction, with Motagua scoring 2+ in 7 of their last 10. Note the counter: UPNFM beat Motagua 1-0 as recently "
 "as 7 Nov, so this is not a one-way fixture."),
"sr:match:74873510": (
 "Auckland City score 3.50 goals a game at home and the model expects ~2.8-0.7 against a Ferrymead side conceding "
 "1.44 a game; Both Halves Under 1.5 - No needs one half with two or more goals, rated 78.1% by the model. The "
 "research pick agrees on the goals direction - Auckland City team total Over 1.5 (74%). Honest note: the price is "
 "short (1.23), the value edge is thin (+3.6) and the calibrated value edge is negative (-8.4) - this is a "
 "probability play, not a value play - and a draw is enough for Auckland to top the table, so there is a small "
 "risk they manage the game once ahead."),
"sr:match:74873512": (
 "Auckland United score 2.75 goals a game at home against a Birkenhead side that concedes 1.33 away, and the model "
 "rates the home side not losing at 71.5% - AH Home +0.5 @ 1.92 is the value line (+23.8 edge, +12.8 calibrated). "
 "The research pick was BTTS Yes (66%) and Double Chance 1X @ 1.81 was the runner-up. Honest note: this pick goes "
 "against the market, which prices Birkenhead favourite (1.80) and makes 1-2 the most likely score - Birkenhead "
 "must win to reach the Grand Final, so they will come forward."),
"sr:match:74873518": (
 "Auckland FC Reserves are bottom, winless in 10, and have conceded 27 goals in 9 games; Eastern Suburbs won the "
 "last meeting 3-0 and are W-W-W-D-L in their last 5. The straight home win @ 1.21 is a probability play (model "
 "78.3%) - the value edge is thin (+3.5) and the calibrated value edge is negative (-8.5). The research pick was "
 "Eastern Suburbs team total Over 1.5 (70%). Note: Suburbs themselves have scored only 10 goals in 9 games, so the "
 "goals depend on the Reserves' defending being as bad as the table suggests."),
"sr:match:74873514": (
 "Miramar are 6-2-2 at home over their last 10 (2.30 goals a game) against a Phoenix Reserves side winless in 10 "
 "away trips (0W 2D 8L, 2.50 conceded a game), with a Grand Final place at stake for the home side; the model "
 "rates the home win at 86.9% (lam 3.06/0.52). The research pick was Over 2.5 (62%) and AH Home -1.5 @ 1.64 was "
 "the runner-up. Note the 38.5 km/h wind at kickoff, which could suppress goal quality - part of why the result "
 "pick outscored the totals pick."),
"sr:match:74873516": (
 "Olympic score 2.75 goals a game at home against a Napier side conceding 2.44 a game, and the model rates the "
 "home side scoring 2+ at 85.9% - the strongest goals line on the board (combined score 84.6). The research pick "
 "agrees on goals - Over 2.5 (70%) - and the straight home win @ 1.83 was the runner-up. The team total is "
 "preferred over the outright because Napier have beaten Olympic twice this season (3-0 and 3-2, including at this "
 "ground in April); note the 38.5 km/h wind."),
"sr:match:76691964": (
 "Phoenix are 2nd (10 pts from 5) and Adelaide bottom (1 pt from 4), and Adelaide arrive two days after a "
 "Champions League Two trip to Thailand (~3,200 km to Wellington); the model rates the home win at 82.8% (lam "
 "3.22/0.85) and DNB Home @ 1.48 is the board's strongest leg (combined score 89.2, +33.3 EV edge). The research "
 "pick was Over 2.5 (72%) - the head-to-head is relentlessly high-scoring (3.7 goals a game, BTTS in all 6) - and "
 "the straight home win @ 1.94 was the runner-up. Note the counter: Adelaide's returning defender Bart Vriends "
 "could steady the back line, and Phoenix have kept clean sheets in 3 of 5."),
"sr:match:77406024": (
 "A low-scoring semi-final first leg: the Goalvio model expects only 2.06 total goals with 1-1, 1-0 and 0-0 the "
 "most likely scores, so 1-3 total goals covers the likely shapes (model 69.5%). The research pick was Double "
 "Chance 1X (70%) - the safety-first result cover - and DNB Home @ 1.31 was the runner-up. Note: FAS's coach "
 "admits the team lacks cutting edge, Metapan hold the aggregate advantage (they advance if level after the second "
 "leg), and the recent head-to-head favours Metapan (2-0 in July, 0-0 in October)."),
"sr:match:77357954": (
 "Cruz Azul trail 2-1 from the first leg and must win, so they have to attack; Toluca's attack is depleted because "
 "Paulinho, Alexis Vega, Helinho and Nicolas Castro flew to Qatar on 3 Dec for the Intercontinental Cup, and the "
 "model expects 3.6 total goals (lam 2.07/1.56). Both Halves Under 1.5 - No needs one half with two or more goals, "
 "rated 86.5% by the model. The research pick was the straight home win (68%) and Away Team Total Over 0.5 @ 1.45 "
 "was the runner-up. Honest note: three Toluca players (Gallardo, Pereira, Romero) stayed home after all - a "
 "single-sourced report - and Cruz Azul's midfield engine Amaury Garcia is out injured, so a 1-1 draw that sends "
 "Toluca through is live."),
"sr:match:72151430": (
 "The pick is Yamagata not losing by two or more goals at 1.22 - a safety play (model 90.7%), since the market "
 "prices Iwaki favourite (2.20) and the most likely scores are 0-1 or 1-2 to the visitors. The research pick was "
 "Over 1.5 (68%) and AH Home +0.5 @ 1.65 was the runner-up. Honest note: Yamagata's attack has dried up (0.7 "
 "goals a game, blanked 0-3 last time out), which caps the goals case and is why the cover, not the goals line, "
 "is the pick."),
"sr:match:72152268": (
 "Both sides are projected at ~1.3-1.5 expected goals and the models project ~2.7 total, so a first-half goal - "
 "rated 79.4% by the model - is the lowest-variance goals line. The research pick agrees on goals (Over 1.5, "
 "66%) and Goal Bounds 1-3 @ 1.54 was the runner-up. Note the counter: both teams' recent games have been "
 "low-scoring (Nagano over 2.5 in only 1 of their last 5), and Kanazawa are missing forward Hayato Otani "
 "(hamstring)."),
"sr:match:72665144": (
 "The league leaders are winless in 3 (all draws) and have conceded in 6 straight matches, while J-Lease arrive "
 "on a two-match winning streak and unbeaten in 4; the model rates the away side not losing at 76.3% (lam "
 "0.84/1.32), so AH Away +0.5 @ 1.71 is the value line (+22.6 edge). The research pick was BTTS Yes (62%) and "
 "Double Chance X2 @ 1.63 was the runner-up. Note: this is the first ever meeting between the two clubs, so there "
 "is no head-to-head history, and the market still prices Criacao favourite (2.00)."),
"sr:match:72665142": (
 "The market prices the bottom side as favourite (2.10) against a side unbeaten in 5 - Maruyasu have 7 points from "
 "14 games, are winless in 5 and concede 1.9 a game, while Yokogawa average 2.1 scored and 1.1 conceded; the model "
 "rates the away side not losing at 89.6%. Double Chance X2 @ 1.57 takes the draw cover (+40.7 EV edge). The "
 "research pick agrees on direction - Yokogawa team total Over 1.5 (63%). Note: the head-to-head sources contradict "
 "each other, so the outright away win was avoided in favour of the cover."),
"sr:match:72665140": (
 "This pick disagrees with the research pick (Okinawa home win, 62%) and the disagreement is stated plainly: the "
 "research claim that Okinawa are unbeaten at home (4-3-0, 14:4) is single-sourced and CONTRADICTED by the gismo "
 "season records, which show Okinawa scoring 0.86 goals a game at home and losing at home to Numazu (1-2) and "
 "Urayasu (0-2) (gismo retrieved 5 Dec 21:08-21:14 UTC). The model rates YSCC not losing at 79.8% (lam 0.91/1.68), "
 "the JFL's away-goals pattern (1.48 a game away vs 1.15 at home across 111 matches) supports it, and DC X2 @ 2.10 "
 "carries the board's biggest calibrated value edge (+44.5). The verifier must adjudicate."),
"sr:match:72665136": (
 "The model rates Minebea not losing at 88.1% (lam 0.91/2.46) - the away side's scoring against a Tiamo defence "
 "conceding 2.0 goals a game; Double Chance X2 @ 1.69 takes the draw cover (+48.9 EV edge). The research pick was "
 "BTTS Yes (64%) and the goals data supports the same direction - 8 of Tiamo's last 10 had BTTS and 7 went over "
 "2.5 - with AH Away +0.5 @ 1.77 the runner-up. Note: the head-to-head sources disagree, so no side is picked "
 "outright, and Minebea are on a two-match losing streak."),
"sr:match:72665138": (
 "Reinmeer sit 3rd, five points clear of Veertien, are unbeaten in 3 and scored 6 at Minebea on 22 Nov; the model "
 "rates the away side not losing at 80.0% (lam 1.16/2.12), so AH Away +0.5 @ 1.50 is the pick. The research pick is "
 "the OPPOSITE side - Double Chance 1X (60%), leaning on a head-to-head where Veertien have 5 wins and 7 draws in "
 "13 meetings - so the disagreement is flagged: this pick leans on current form over history. Note the head-to-head "
 "is heavily draw-weighted, which is why the +0.5 cover (not the outright) is the pick; DNB Away @ 1.90 was the "
 "runner-up."),
"sr:match:74459158": (
 "THIN DATA (data score 35, 0 previews found): the model expects 4.94 total goals in this U21 game - Verdy score "
 "2.5 a game but concede 2.6, Nagasaki have conceded 20 in 7 - so the home side scoring 2+ at 2.25 is the value "
 "line (model 71.9%, +31.9 edge). The research pick was the opposite direction - Tokyo Verdy U21 to win (65%) - "
 "and the market prices Verdy favourite (1.45), so this pick is on home goals, not the result. U21 sides rotate "
 "heavily and there is no head-to-head history; the verifier must adjudicate. Runner-up was AH Home +1.5 @ 1.67."),
}

cand = json.load(open(os.path.join(WORK, "early_candidates.json")))
model = json.load(open(os.path.join(WORK, "model_2026-12-06.json")))
out = {}
for eid in model["order"]:
    assert eid in RAT, f"no rationale for {eid}"
    assert eid in cand, f"no candidate dump for {eid}"
    v = cand[eid]
    out[eid] = {
        "market": v["market"],
        "specifier": v["specifier"],
        "outcome": v["outcome"],
        "edge_basis": "EV" if v["edge_basis"] == "ev" else "implied",
        "rationale": RAT[eid],
    }
path = os.path.join(WORK, "rationales_2026-12-06.json")
with open(path, "w") as f:
    json.dump(out, f, indent=1)
print(f"wrote {path}: {len(out)} rationales")
for eid, r in out.items():
    print(eid, "|", r["market"], repr(r["specifier"]), "|", r["outcome"], "|", r["edge_basis"])
