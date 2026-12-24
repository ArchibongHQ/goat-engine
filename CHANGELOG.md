# Changelog

Owner: Peter Archibong (ArchibongHQ)

Plain words, newest first. Notes for a release come from
`node scripts/release-notes.mjs vX.Y.Z`, which groups Conventional
Commits and prints a dry run. It never tags or publishes by itself.

## Unreleased

- Remaining Or Under fence copies, 24 Dec 2026, branch
  fix/integration-suite-fix-20261224. The directive trace
  gate banned any market whose name contains or under, so
  a lawful Over pick in a totals market named Over or
  Under read as an Under leg in the post delivery audit.
  It now exempts only that exact pairing, matching the
  market register fence. The slip contract and board
  presentation copies exempted any Over outcome beside an
  or under market name; both now exempt only the Over side
  of an Over or Under totals market, so Or Under combo
  markets stay banned for every outcome on those surfaces
  too. Capital Or Under copies in the board gate, merge
  and scoring modules never matched the totals market name
  and needed no change. No banned shape became lawful.

- Coverage contradiction fix, 24 Dec 2026, branch
  fix/coverage-contradiction-20261224. The selected leg
  candidate credit added for the genuine Handicap case was
  wider than its cause: any selected leg whose market
  belonged to its stamped family manufactured its own
  candidate line, so a fully priced totals family scored
  with no best line recorded stopped contradicting the
  checklist. The credit now applies only in partial stage
  families, where only some lines are priced and the
  evaluated record can honestly carry no best line for the
  chosen leg, as asian handicap did. A wrong family stamp
  still contradicts, and a fully priced family scored
  without a line still fails by name. No check, floor, or
  gate was weakened, and no existing test assertion was
  changed.

- Over in Over or Under market gate fix, 24 Dec 2026, branch
  fix/over-or-under-gate-20261224. The never Under fence
  banned any market whose name contains the words Or Under,
  so a lawful Over pick in a totals market named Over or
  Under failed the board gate. The market register, the
  board validator and the Arbiter card fence now exempt
  only that exact pairing, the Over side of an Over or
  Under totals market. The Under side of that market stays
  banned, and Or Under combo markets such as Home Team Or
  Under stay banned for every outcome, an Over outcome
  included. The slip builder and board presentation read
  the market register, so all five surfaces now judge the
  same shapes the same way. No banned shape became lawful
  and no selection or slip rule changed.

- Consumption ledger freshness fix, 24 Dec 2026, branch
  fix/ledger-fresh-20261224. The committed ledger in
  files/consumption_ledger.json no longer matched the ledger
  built from the current files, so the freshness test failed.
  The cause was the Arbiter banned direction merge, which
  added a check for the word total in files/arbiter_card.py.
  The ledger counts that word as a reader of the enrichment
  key named total. The ledger was regenerated with the
  existing generator, write_broad_ledger in
  files/consumption_ledger.py, with no hand written values.
  One line changed: arbiter_card.py joined the reader list
  for total, taking that list from eleven readers to twelve.
  No key was added or removed, and the counts stayed at
  298 keys, with 103 decision, 185 display only and
  10 shadow candidate keys and no dead keys. Running the
  generator a second time changed nothing. The freshness
  test must be checked again after the other two fix
  branches merge, because their code changes may move the
  ledger again, and it should be regenerated last if so.

- Arbiter banned direction and booking identity fix, 24 Dec
  2026, branch fix/arbiter-banned-identity-20261224. The
  24 Dec main board withheld because Dodoma FC v Young
  Africans SC shipped Home To Score In Both Halves No, an
  Under direction selection the standing fence bans, and
  because Baku SC v Cabrayil shipped Double Chance with no
  market identifier in its booking identity while five swap
  log finals carried a stale board identifier beside an
  empty booking identity. The fence now has one home in the
  card contract, matching the board validator shape for
  shape, and the core gate, slip builder and early merge
  fence delegate to it instead of restating it. A banned
  GOAT read pivots with the pivot recorded, a banned Oracle
  read becomes a no bet card naming the fence so the GOAT
  pick stands, and both banned still ends in one lawful
  final. The final pick now binds the exact market
  identifier from the frozen bucket and the promotion
  writer carries it to the top level and the booking
  identity together, never guessing from another market.
  An identity that truly cannot bind fails closed by name
  and reaches no slip as a bookable leg. Swap log finals
  carry the identifier through only from a record block
  naming the exact leg. No validator, verifier, checklist
  or fence was weakened.

- Promotion stamp carry fix, 24 Dec 2026, branch
  fix/promotion-stamp-carry-20261224. When the Arbiter chose
  a different leg, promotion now restamps every claim that
  leg carries: family inferred from the chosen market with
  no guessed family for unmapped markets, implied chance
  guarded against a fair stamp normalised across overlapping
  outcomes, push split named or suppressed by name, Double
  Chance priced from the actual triple with its structured
  split carried from the evaluated cover record, printed and
  stored expected value and live edge recomputed by the one
  canonical pricing repair, lower bound proof recomputed by
  the one lower bound definition, gate labels and story
  truth stamped by the board gate mechanism, family reason
  text reconciled to the shipped leg, and eligibility
  restamped under the C-plus rule with clean pool admission
  left to the slip builder and board cards. A slips rebuild
  from promoted finals keeps the promoted flag, promotion
  time, source and pool name with a true generated time.
  One existing assertion that pinned gate labels to the
  regate tag alone was strengthened to the labels the
  chosen leg proves, with the reason named in the test.
  The slip builder and board presentation under direction
  copies now delegate to one validator parity shape set in
  the market register, so Home To Score In Both Halves No
  and its neighbouring No shapes can no longer reach a slip
  or read slip eligible on a card, while lawful GG Yes,
  mixed half outcomes and Goal Bounds 0-3 stay lawful.
  That helper is the one place to point at the producer
  lane fence when the two branches meet. Booking identity
  failures remain with their own lane. Booking stays held
  until a fresh full suite passes on the final merged head.

- Coverage, census and all-fixtures stale artefact fix,
  24 Dec 2026, branch
  fix/coverage-census-allfixtures-20261224. The early pass
  writes the scored-share census and the all-fixtures file
  under the main board names, so when the main build steps
  never reran, the checklist read the early two fixture
  artefacts against the fifty six fixture main board. A
  census covering a different fixture total than the board
  is now regenerated for that board instead of quoted, and
  an all-fixtures file whose proof manifest counts a
  different fixture total is rebuilt from the main inputs
  before verification, with the rebuild named in the
  checklist evidence. A selected Handicap leg now counts as
  the concrete candidate line for the asian handicap family
  even when the evaluated family record carries no best
  line, while a Double Chance leg stamped asian handicap
  stays a named contradiction. No check, floor, or gate was
  weakened.
- Skip register rows fix, 24 Dec 2026, branch
  fix/skip-register-rows-20261224. The skipped test register
  now carries rows for the five scanned skip sites that had
  none, two in the rating rules tests where the live files
  folder can be absent and three in the suite gate red log
  tests where symbolic links can be unavailable. Each new row
  names the reason from the test code, an owner role, an
  expiry date of 23 January 2027, and the plain condition
  that stops the skip applying. The register scan count now
  reads seventy static skip sites. No skip, test, gate,
  fence, or scan was removed or weakened. Booking stays held
  until a fresh full suite passes on the final merged head.
- Board verifier claims fix, 24 Dec 2026, branch
  fix/board-verifier-claims-20261224. The Arbiter board
  verifier now judges every booked leg claim against the
  approved definitions, so a forged or unsupported claim
  fails closed under the booked_leg_not_eligible failure
  code instead of riding into a booked slip. Thin data,
  alternative legs, repetition, Tier 1 and labelled Lottery
  safety proof are bound to their rule sources, every
  labelled Lottery leg is judged against the shared
  admission fence, row claim fields win over leg copies, and
  the lowest row confidence field is the one judged.
  Calibrated only, disagreement and fraction shapes fail
  closed by name, a lawful supply control still passes, and
  coherence quarantine is not weakened. The producer
  projects alternative leg proof and lawful labels into the
  verifier view and stamps the explicit undecided gate state
  on No bet rows, so lawful legs are no longer refused for
  proof the canonical slips document already carried.
  Booking stays held until a fresh full suite passes on the
  final merged head.
- Batch split placeholder fix, 24 Dec 2026, branch
  fix/batch-split-placeholder-20261224. The batch split script
  now lives in the repository as files/main_split_batches.py
  and is named in the gate manifest, so live sync and run
  folder sync overwrite the stale run folder copy that
  excluded every placeholder fixture. The script reuses the
  shared placeholder probe in board_presentation.py, the same
  probe acquire uses, so a priced placeholder fixture with
  bindable markets is batched for analysis like any other
  fixture. Unpriced, unbindable, simulated, and early fixtures
  are excluded by name, and the counts reconcile to the whole
  fixture list. The manifest grows from 363 to 364 entries,
  with the core list growing from 46 to 47 and the import
  closure unchanged at 317. Booking stays held until a fresh
  full suite passes on the final merged head.
- Rating tripwire repin, 24 Dec 2026, branch
  fix/rating-tripwire-repin-20261224. This test only change
  repins the rating tripwire to the canonical live tree. The
  live story_selector.py now carries two league_position sites
  at lines 1866 and 1869, and the four citation lines moved
  unchanged into selector_data_scoring.py in commit ed53d1d9
  are pinned there. All eight selector modules are now pinned,
  with the seven modules that carry no site pinned empty, so a
  future extraction cannot silently drop tripwire coverage. No
  production behaviour changed. Booking stays held until a
  fresh full suite passes on the final merged head.
- Suite gate red log fix, 24 Dec 2026, branch
  fix/suite-gate-red-log-20261224. The booking suite gate now
  reads every lawful suite log name in the top of the run folder,
  not only the early and main names, so a newer red regression
  log beside a green suite record stops booking and is named.
  A green record must carry the real test runner result form,
  with the result line after the last line that states how many
  tests ran, so a hand written green claim cannot pass. Backup
  copies, older logs and logs in subfolders do not stop booking,
  and a symbolic link pointing outside the run folder fails
  closed as corrupt evidence. Booking stays held until a fresh
  full suite passes on the final merged head.
- Canonical executing tree fix, 24 Dec 2026, branch
  fix/canonical-manifest-closure-20261224 stacked on the manifest
  closure branch. The manifest grows from 298 to 363 entries and
  now carries the analysis entrypoints and every executed file
  reachable from the manifest modules, the staging list and the
  board cron bodies, because the board had been built by older
  live copies outside the manifest while the green suite proved
  only the manifest set. A regression test derives the executed
  set from code and cron bodies. The Arbiter promotion fix that
  existed only in the live tree is ported here with its tests, so
  no live only fix remains. Acquire and the early stats acquire
  derive their run folder from GOAT_RUN_DIR or the dated folder
  they were staged into, ending the hand edited date in run
  folder copies.
- Manifest closure fix, 24 Dec 2026, branch
  fix/v2-manifest-closure-20261224 in worktree
  ~/workspace/scratch/v2-manifest-closure-20261224. The gate
  manifest now carries the staging entrypoint and every file it
  stages, including v2_blend_live.py, v2_verifier.py and
  v2_front_desk.py, whose absence from the manifest made Phase A
  staging fail closed at about 01:02 Nigerian time. A regression
  test derives the required set from the staging list in code.
- Arbiter slip set, booking guard and Karpathy audit layer built in
  shadow with seeded tests. No live booking change.
- Arbiter shadow seam wires bucket, cards, core, presentation,
  slips and manifest with zero codes. No live caller or booking.
- Release gate wiring: the report build runs the Slice D
  release gate before slips.json is rewritten, fail closed
  with a WITHHELD page on failure, and the daily pipeline
  builds the report at step 7B before booking at step 8.

- Board copy carries the approved labels: Slip Score
  (provisional) explained on the slip row and in the Telegram
  notes, P4 as Short 5 by Slip Score (provisional), and the
  trial label on P1 to P7 slips.
- Wiring fix: a gate-set slip-ineligible leg no longer enters
  through the totals or Tier 1 pools, which read verdicts
  directly, or through refill and alternative pools. False wins
  everywhere, with the exclusion counted in the pool notes.

- Wiring: the booker refuses a withheld or ungated board,
  Slip Score reads its weights from the gate config with a
  drift guard, the manifest carries the full D A B C union,
  and slip building ranks the eligible pool by the published
  score with a gate-set false always winning.

- Owner decisions D1 to D5, D10, D12 and D13B applied 19 Dec 2026:
  Slip Score carries its provisional label in display names and on
  the metrics line, P4 is Short 5 by Slip Score (provisional),
  P1 to P7 print as trial slips (14 scored days, kill below
  minus 7 units, availability extension case by case only), build
  order and overlap priority are both recorded in config with the
  config hash on the board record, favourable drift over
  25 percent stays flagged when the band passes with no backfill,
  and the 1000 combined odds cap covers P3 to P6, dropping the
  lowest-ranked legs.

- Long-odds slips link to the accumulator variance explainer.
- Settings can export and delete stored conversations.
- Alert dispatcher records severity routing locally until a channel
  is wired at deploy.
- Screenshot import fixtures prove the local vision contract.
