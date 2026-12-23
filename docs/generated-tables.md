# Generated tables: families and slips

Generated 2026-12-23 WAT by `files/generate_docs_tables.py` from `files/goat_merge.py` and `files/slips_config.json`. Do not hand-edit; regenerate instead. Counts reflect the code/config at generation time. Regenerate after batches land.

## Family register (22 keys: 21 whitelist + 1 cut)

| Family key | Status |
|---|---|
| `1x2` | whitelist |
| `anytime_goalscorer` | whitelist |
| `asian_handicap` | whitelist |
| `asian_totals` | whitelist |
| `both_halves` | whitelist |
| `btts` | whitelist |
| `clean_sheet` | whitelist |
| `corners` | whitelist |
| `double_chance` | whitelist |
| `draw_no_bet` | whitelist |
| `draw_or_btts` | whitelist |
| `excluded_number_of_goals` | whitelist |
| `goal_bounds` | whitelist |
| `halves` | whitelist |
| `handicap_3way` | whitelist |
| `result_and_totals` | whitelist |
| `second_half_goals` | whitelist |
| `shots_on_target` | whitelist |
| `team_totals` | whitelist |
| `to_qualify` | whitelist |
| `totals` | whitelist |
| `cards_shots_fouls_offsides` | cut (recorded, never selected) |

## Slip categories (21 approved)

| Slip | Display | Max legs | Rank key | Odds band |
|---|---|---|---|---|
| `three_odds` | 3 odds | 5 | `calibrated_p` | [3, 4) |
| `three_odds_enhanced` | 3.0 Odds Enhanced | 5 | `calibrated_p` | [3, 4) |
| `steady_2` | Double Pick | 2 | `confidence` | [2, 3) |
| `steady_5` | Steady 5 | 8 | `confidence` | [5, 10) |
| `bold_10` | Bold 10 | 12 | `edge` | [10, 20) |
| `bold_20` | Bold 20 | 16 | `edge` | [20, 50) |
| `long_50` | Long 50 | 20 | `edge` | [50, 100) |
| `long_100` | Long 100+ | 30 | `edge` | none |
| `goal_rush` | Goal Rush | 8 | `edge` | none |
| `corners_10` | Corners Rush 10 | 10 | `edge` | none |
| `halves_10` | Halves 10 | 10 | `edge` | none |
| `value_picks` | Value Picks | 6 | `edge` | none |
| `banker_treble` | Banker Treble | 3 | `confidence` | none |
| `clean_sheet` | Clean Sheet | 5 | `edge` | none |
| `single_pick` | Single Pick | 1 | `confidence` | none |
| `singles_basket` | Singles Basket (separate codes) | 10 | `confidence` | none |
| `ev_plus_six` | EV+ Six | 6 | `ev` | none |
| `lottery_ticket` | Lottery ticket | 50 | `edge` | none |
| `xg_10` | xG 10 | 10 | `edge` | none |
| `nonsenior` | NONSENIOR | 40 | `edge` | none |
| `overnight` | Overnight | 40 | `edge` | none |

Odds bands are the leading-digit bands decided 11 Dec 2026 (`3 odds` = [3, 4), `100 odds` = [100, 200), `1000 odds` = [1000, 2000), `20,000 odds` = [20000, 30000)), read from each category's build fields in `slips_config.json` (floor/product_floor/target + ceiling). No band value is hardcoded in the generator.
