# Decision 7 proof wiring, 17 Dec 2026 WAT

All 62 decisions approved by the owner. The seven items that sat under the
decision blocker in the 215 ongoing list are now decided and wired to one
source of truth: app/beta-ops/src/decisions.mjs, proven by
app/beta-ops/test/decisions.test.mjs.

| Item | Decision | Next real blocker |
|---|---|---|
| xG | No paid credit, no real xG in free endpoints, APWin shadow labelled, absent data reads Not publicly available | live data/board |
| Q11 beta cut | Live scores in from day one, superseding the earlier deferral. Audio, community, direct X posting, heavy strategy search deferred | deploy/hosting |
| Q12 exit scorecard | Thresholds in scorecard.mjs stand as approved, unknown blocks exit | money/beta (real metrics) |
| Q18 basketball | Football only until 30 scored days positive closing-line value, calibration fitted, licensed source | live data/board |
| Q21 moat | Honesty in public, honest billing, no affiliate income | ops proof |
| Q66 admin access | Cloudflare Tunnel plus Access, never public, Headscale fallback | deploy/hosting |
| Q118 delivery order | Phase 0a, local rails, conversion spike offline, beta, crypto Phase 2b | ops proof |

Count movement, honest: decision blocker 7 to 0. The 215 total does not
fall. Each item moves to its next blocker: live data/board +2,
deploy/hosting +2, ops proof +2, money/beta +1. Approved is not done,
merged, live or proven. Live proof still needs a deployed surface and real
board days.
