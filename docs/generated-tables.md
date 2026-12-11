# Generated tables — families and slips

Generated 2026-12-11 WAT by `files/generate_docs_tables.py` from `files/goat_merge.py` and `files/slips_config.json`. Do not hand-edit; regenerate instead. Counts reflect the branch base at generation time — regenerate after parallel batches land.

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

## Slip categories (13 approved)

| Slip | Display | Max legs | Rank key | Odds band |
|---|---|---|---|---|
| `three_odds` | 3 odds | 5 | `calibrated_p` | [3, 4) |
| `top_5` | Top 5 | 5 | `edge` | — |
| `hundred_odds` | 100 odds | 40 | `story_conviction` | [100, 200) |
| `thousand_odds` | 1000 odds | 40 | `story_conviction` | [1000, 2000) |
| `lottery_ticket` | Lottery ticket | 40 | `edge` | — |
| `twenty_thousand_odds` | 20,000 odds | 40 | `edge` | [20000, 30000) |
| `defensible_10` | Defensible 10 | 10 | `edge` | — |
| `match_result_10` | Match result 10 | 10 | `edge` | — |
| `halves_10` | Halves 10 | 10 | `edge` | — |
| `corners_10` | Corners 10 | 10 | `edge` | — |
| `xg_10` | xG 10 | 10 | `edge` | — |
| `nonsenior` | NONSENIOR | 40 | `edge` | — |
| `overnight` | Overnight | 40 | `edge` | — |

Odds bands are the leading-digit bands decided 11 Dec 2026 (`3 odds` = [3, 4), `100 odds` = [100, 200), `1000 odds` = [1000, 2000), `20,000 odds` = [20000, 30000)). `slips_config.json` still carries the older target/ceiling pairs; migrating the config to band fields is pending, and this table must be regenerated when it lands.
