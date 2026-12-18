# Board tier and coverage fail closed (CP-19, 18 Dec 2026)

Gap: `boardForTier` in `app/public-app/board-feed.mjs` granted the
full board to any non-empty tier string that was not `free-trial`.
A corrupt, renamed or hand built entitlement tier such as `admin`
or `ODOGWU` would unlock every slip code. The tier normally comes
from a paid entitlement, so this was a fence gap, not a known live
leak. The CP-19 coverage audit had the same shape. A non-list
fixture set was judged as empty, invalid universe ids were filtered
away in silence, whitespace counted as a pick and a story, infinite
odds passed, and event ids were cut at 64 characters, so two long
ids with one prefix read as one fixture. Each path could print
complete coverage for a board nobody had really audited.

Fix: tiers are an allowlist. Only `free-trial`, `jjc`, `obong-owo`
and `odogwu` keep their access, and anything else falls to the free
summary with no slips, no fixtures and no codes in the report. A
malformed board returns the honest empty shape instead of throwing.
The coverage audit names bad shapes as problems: fixtures or
universe not a list, invalid universe ids, hollow pick, story or
no-bet reason, non-finite odds, and event ids over 64 characters.
Ids are never truncated, so distinct fixtures stay distinct.

Proof: `app/public-app/test/board-tier-coverage-failclosed.test.mjs`
was red first (1 pass, 6 fail), then green with the board suites
around it (32 pass, 0 fail). Known paid tiers still get their board
and Overnight still rides only for Odogwu.

Stage: built locally. Live proof is still owed, and no count in the
273 item ledger changes on this slice alone.
