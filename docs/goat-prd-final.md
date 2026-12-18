# GOAT final PRD

Date: 17 December 2026, WAT. Owner: Peter Archibong (ArchibongHQ).
Companion: docs/implementation-plan-final.md. Milestone IDs CP-01 to CP-48 are stable across both files. Acceptance tests are AT-CP-01 to AT-CP-48.

## Product in one sentence

Defter is a football analysis and slip software service to help Nigerian football punters and the crypto diaspora analyse every fixture, convert and edit booking codes, and track honest scored results with story directed market selection and public calibration.

Defter sells analysis and software. It does not take bets, hold stakes or pay winnings. Age gate 18+, responsible play, no profit promise, advertising approval and legal opinion remain launch gates. Match rival functions only. Never copy rival branding, names, text, logos, images or layout. Bookmaker access terms are checked per bookmaker before any adapter ships. A rival doing something does not prove it is allowed.

## Competitor parity fold-in

Source: competitor parity milestones checked 17 December 2026 against Manage Bet Codes, PunditNG and BetRelay public pages. Counts folded in full: Must match 18 (CP-01 to CP-18), Must beat 12 (CP-19 to CP-30), Technical 10 (CP-31 to CP-40, specified in the implementation plan), Skip 8 (CP-41 to CP-48). Total 48. No item is dropped. Priority key: P0 launch blocking parity, P1 needed to beat rivals in the first release after launch, P2 later expansion, Skip never with reason.

Proven wording rule: SportyBet is the source. 6 conversion targets are built in local shape only: Bet9ja, 1xBet, BetKing, MSport, Betano and Premier Bet. Betway is listed, conversion to Betway is refused and no Betway link is offered. 0 live routes are proven. That wording stays until more routes pass pair fixtures (CP-15, CP-48). Built locally is not live proof. Stage words recorded, built, merged, live, delivered and proven stay separate in every status report.

## Must match, 18

| ID | Priority | Requirement | Acceptance test | Status at fold-in |
|---|---|---|---|---|
| CP-01 | P0 | Convert one code between core Nigerian bookmakers with skipped reasons | AT-CP-01: paste a SportyBet code, get a Bet9ja code, every missing game named with a reason, odds both sides shown. | partial, SportyBet source with 6 local shape targets, Betway refused with no link, 0 live routes proven, needs parity proof per pair. |
| CP-02 | P0 | Free guest conversion with a daily cap and no sign up | AT-CP-02: a new visitor converts one code with no account and sees the cap. | guest tool built locally 17 Dec 2026, 1 a day, cap shown before and after, live proof and code-to-legs resolution owed. See docs/GUEST-CONVERSION-CP02-2026-12-17.md. |
| CP-03 | P0 | View any code as a readable slip | AT-CP-03: paste a code, see games, markets, odds, kick off and status in text. | viewer built locally 18 Dec 2026 on supplied legs, kick off in WAT and status per leg, live proof and code-to-legs resolution owed. See docs/SLIP-VIEW-COMPARE-CP03-CP06-2026-12-18.md. |
| CP-04 | P0 | Shareable slip image | AT-CP-04: one tap makes a clean PNG with code, games and odds, fit for WhatsApp. | share card built locally 17 Dec 2026, 1080 pixel PNG, code and odds as supplied and labelled not verified, live proof and phone share check owed. See docs/SHARE-CARD-CP04-2026-12-17.md. |
| CP-05 | P0 | Telegram converter bot | AT-CP-05: send a code in chat or group, get converted code back in the same chat. | converter command built locally 18 Dec 2026 on supplied legs, same chat and group reply, shared quota charged on any attempt, no code minted, live proof and code-to-legs resolution owed. See docs/TELEGRAM-CONVERT-CP05-2026-12-18.md. |
| CP-06 | P0 | Odds comparison on conversion | AT-CP-06: result shows source odds, target odds and difference per slip. | side by side comparison built locally 18 Dec 2026 on supplied legs, per leg and total difference with unmatched legs named, live prices and proof owed. See docs/SLIP-VIEW-COMPARE-CP03-CP06-2026-12-18.md. |
| CP-07 | P0 | Public scored record | AT-CP-07: every daily pick frozen before kick off, settled after, misses shown, hit rate against claimed confidence, flat stake result. | record page built locally 18 Dec 2026 from scored records only, misses shown, flat stake result, interim claim until 30 scored days, live proof owed. See docs/PUBLIC-RECORD-CP07-CP20-2026-12-18.md. |
| CP-08 | P0 | Daily slips by risk level with booking codes | AT-CP-08: each morning, slips at named odds bands with codes that load. | has, daily board slips, needs risk band naming parity. |
| CP-09 | P0 | Merge codes with duplicates removed | AT-CP-09: merge 3 codes, duplicate game appears once, skipped games listed. | merge tool built locally 18 Dec 2026 on supplied legs, duplicates removed and conflicts listed, no code minted, live code resolution and proof owed. See docs/MERGE-SPLIT-CP09-CP10-2026-12-18.md. |
| CP-10 | P0 | Split a code into smaller codes | AT-CP-10: split by equal count and by target odds, each part loads. | split tool built locally 18 Dec 2026 on supplied legs, by equal count and by target odds, no code minted so parts do not load yet, live proof owed. See docs/MERGE-SPLIT-CP09-CP10-2026-12-18.md. |
| CP-11 | P0 | Live tracking with alerts | AT-CP-11: track a code, get kick off, goal, cut and full time alerts on Telegram and WhatsApp. | tracking alerts built locally 18 Dec 2026 on supplied legs, kick-off, goal, cut, stale and full-time alerts fire once per sourced change, no sender wired so delivery records not sent, live provider, sender and proof owed. See docs/LIVE-TRACKING-ALERTS-CP11-2026-12-18.md. |
| CP-12 | P0 | Bankroll and results ledger | AT-CP-12: log a placed code and stake, see settled result, profit and loss, ROI and win rate. Ledger never holds money. | bankroll ledger built locally 17 Dec 2026, live proof owed. See docs/SUBSCRIBER-LEDGER-SUPPORT-2026-12-17.md. |
| CP-13 | P0 | Plain words slip editing | AT-CP-13: say remove the risky games or switch wins to double chance, get a new verified code with changes listed. | chat exists, verified edit and rebook flow missing. |
| CP-14 | P0 | Slip photo input | AT-CP-14: send a screenshot, get the selections read back and a converted code. | photo text read back built locally 18 Dec 2026: selections confirmed leg by leg, unread lines named, ready legs hand to the convert tools, no image stored and no code minted. Live OCR wiring and proof owed. See docs/SLIP-PHOTO-CP14-2026-12-18.md. |
| CP-15 | P0 | Bookmaker coverage roadmap to 19, then 61 | AT-CP-15: supported list page shows per bookmaker convert, book, view and track flags, count matches proven routes only. | supported list built locally 17 Dec 2026 with per route flags, live proof and route growth to 19, then 61, owed. See docs/BOOKMAKER-COVERAGE-CP15-CP16-2026-12-17.md. |
| CP-16 | P0 | Market coverage list per route | AT-CP-16: each route page lists markets that carry over and markets that stay behind. | route level list built locally 17 Dec 2026, only 1x2 carries today, live proof owed. See docs/BOOKMAKER-COVERAGE-CP15-CP16-2026-12-17.md. |
| CP-17 | P0 | Responsible play and trust pages | AT-CP-17: 18+ gate, help line, self exclusion signpost, terms, privacy, refund and cancel rules, all reachable in two taps. | trust pages built locally 18 Dec 2026, two taps from home nav, draft legal text labelled draft, no help line printed until a contact is verified, live proof owed. See docs/TRUST-PAGES-CP17-2026-12-18.md. |
| CP-18 | P0 | Support that answers in thread | AT-CP-18: user reports a wrong conversion in app, support replies in same thread with a reference number. | in app thread built locally 17 Dec 2026 with reference, admin queue joined so staff reply lands in the same thread, live proof owed. See docs/SUPPORT-THREAD-JOIN-2026-12-17.md. |

## Must beat, 12

| ID | Priority | Requirement | Acceptance test | Status at fold-in |
|---|---|---|---|---|
| CP-19 | P0 | Every fixture analysis with story and reasoning | AT-CP-19: daily board covers every fixture offered, each pick shows market, odds, confidence, value edge and reasoning, No bet where weak. | coverage audit built locally 18 Dec 2026: every universe fixture accounted once, hollow picks and reasonless No bets named, no universe means not proven. Daily merge writes the fixture universe into verdicts.json (batch ids plus early verdicts, deduplicated); live proof owed. See docs/BOARD-COVERAGE-CP19-2026-12-18.md. |
| CP-20 | P0 | Confidence calibration in public | AT-CP-20: record page shows claimed confidence against actual hit rate by band, sample size and period, updated after settlement. | calibration bands built locally 18 Dec 2026 on the record page, claimed against hit rate with sample size, interim until 30 scored days, live proof owed. See docs/PUBLIC-RECORD-CP07-CP20-2026-12-18.md. Beats BetRelay confidence claims with no record found. |
| CP-21 | P1 | Best price routing | AT-CP-21: converted slip also shows which supported bookmaker pays most for the same selections. | missing. PunditNG shows best price per prediction, Manage Bet Codes converts to all. |
| CP-22 | P1 | Convert to all in one run | AT-CP-22: one code in, codes for every eligible bookmaker out, failures listed, no silent drops. | missing. |
| CP-23 | P1 | Bulk and tipster fan out | AT-CP-23: tipster pastes one code, gets codes and share cards for every bookmaker, plus Telegram and X reply text. | fan out pack built locally 18 Dec 2026 on supplied legs: share card payload per listed bookmaker plus Telegram, WhatsApp and X text, no code minted so target codes do not load yet, live proof owed. See docs/TIPSTER-FANOUT-CP23-2026-12-18.md. |
| CP-24 | P1 | X bot replies | AT-CP-24: tag the bot under a code on X, get verified alternatives in the reply thread within plan limits. | missing. |
| CP-25 | P1 | Most loaded codes of the day, converted | AT-CP-25: morning page lists popular codes from bookmaker lists, converted, labelled as other players slips. | popular list built locally 18 Dec 2026 on supplied slips: ranked by supplied loads, labelled other players slips, conversion pack per slip, no code minted. Bookmaker terms check, fetched list and live proof owed. See docs/POPULAR-CODES-CP25-2026-12-18.md. |
| CP-26 | P1 | Research and margin transparency | AT-CP-26: publish data stories with method and source, plus what each bookmaker margin costs per ₦1,000. | margin pack built locally 18 Dec 2026 on supplied prices: quotes ranked by margin cost per ₦1,000, method and source in every result, publishable lines, live prices and proof owed. See docs/MARGIN-TRANSPARENCY-CP26-2026-12-18.md. |
| CP-27 | P1 | Bookmaker finder and help guides | AT-CP-27: filter bookmakers by USSD, minimum stake, app and licence, with withdrawal and customer care guides. | missing. |
| CP-28 | P1 | Challenge, Code Hub and loyalty live | AT-CP-28: user submits a code, leaderboard updates after settlement, loyalty points earn and redeem by published rules. | built locally, live proof owed. Loyalty redeem and own balance wired locally 18 Dec 2026: catalogue cost fixed, window limits and replay with no second debit, session identity only. See docs/REWARDS-REDEEM-CP28-2026-12-18.md. Challenge settlement from scored records wired locally 18 Dec 2026 (B51): exact market, specifier and outcome only, pending stays pending at 0 points with the reason named, own status behind auth, admin detail carries points and settlement state. See docs/CHALLENGE-SETTLEMENT-B51-2026-12-18.md. No rival in this audit has this bundle. |
| CP-29 | P1 | WhatsApp parity with Telegram | AT-CP-29: every Telegram bot action also works on WhatsApp, board, convert, track alerts. | board to WhatsApp exists, tools missing. Rivals are Telegram first, WhatsApp is the Nigeria edge. |
| CP-30 | P2 | API, SDKs and MCP for developers and agents | AT-CP-30: outside developer converts a code with a key in under 10 minutes from docs, credits and limits clear, failed targets not charged. | JavaScript SDK and MCP handler built locally 18 Dec 2026 over CP-35, header only key, idempotency on convert, typed error envelope, not published and not sellable while CP-35 keys and idempotency stay in local memory, durable storage and outside developer proof owed. See docs/DEVELOPER-SDK-MCP-CP30-2026-12-18.md. |

## Technical requirements, 10

Specified with architecture and acceptance tests in docs/implementation-plan-final.md, section Technical milestones: CP-31 adapter architecture, CP-32 identity matching, CP-33 pair test fixtures, CP-34 credit metering, CP-35 public API, CP-36 queueing, CP-37 caching, CP-38 observability, CP-39 security and abuse control, CP-40 webhooks. CP-35 public API design is built locally 18 Dec 2026 under /api/v1 (docs/PUBLIC-API-CP35-2026-12-18.md), live proof owed. CP-33 saved synthetic pair fixture pack is built locally 18 Dec 2026 with exact replay in the conversion suite (docs/PAIR-FIXTURES-CP33-2026-12-18.md), saved real codes and live proof owed. They are PRD requirements, not optional engineering preferences. P0 technical items block launch the same way P0 product items do.

## Skip, 8, with reason

| ID | Priority | Requirement | Acceptance test | Status at fold-in |
|---|---|---|---|---|
| CP-41 | Skip | dollar pricing for Nigerian users | AT-CP-41: Not built. Guardrail test: release checklist confirms absence and copy scan finds no claim. | Reason: naira pricing fits local budgets and Paystack rails. BetRelay dollar plans are a weakness to beat, not copy. |
| CP-42 | Skip | rating claims with no named source | AT-CP-42: Not built. Guardrail test: release checklist confirms absence and copy scan finds no claim. | Reason: proof discipline, empty proof slots do not render. |
| CP-43 | Skip | safe bet naming that implies safety | AT-CP-43: Not built. Guardrail test: release checklist confirms absence and copy scan finds no claim. | Reason: no slip is safe, use risk bands and honest confidence instead. |
| CP-44 | Skip | multi sport conversion before football parity | AT-CP-44: Not built. Guardrail test: release checklist confirms absence and copy scan finds no claim. | Reason: GOAT is football first, breadth after depth. |
| CP-45 | Skip | affiliate only revenue with no subscription | AT-CP-45: Not built. Guardrail test: release checklist confirms absence and copy scan finds no claim. | Reason: Defter model is subscription, affiliate links only with disclosure and ad approval. |
| CP-46 | Skip | watermarked free slips as the main upgrade lever | AT-CP-46: Not built. Guardrail test: release checklist confirms absence and copy scan finds no claim. | Reason: gate by volume and depth, keep sharing clean for growth. |
| CP-47 | Skip | copying rival plan names, credit prices or page copy | AT-CP-47: Not built. Guardrail test: release checklist confirms absence and copy scan finds no claim. | Reason: trademark and originality, match functions only. |
| CP-48 | Skip | claiming bookmaker counts before routes are tested | AT-CP-48: Not built. Guardrail test: release checklist confirms absence and copy scan finds no claim. | Reason: proven count wording only, 8 plus Betway link until more routes pass fixtures. |

## Launch gates outside parity

Entity and name reservation, domain, legal opinion, privacy and terms final text, advertising approval, payment compliance and public deploy remain gated as recorded in the beta checklist. Parity P0 scope does not override those gates. No public claim ships without the claims and proof policy: sample size, period, hit rate against claimed confidence and closing line value with coverage, dated.

## Definition of done for a milestone

A CP item is done only when its AT-CP acceptance test passes on the live surface a user can open, evidence is dated and linked from the milestone record, and the status word used is proven. Merged code, a local build or a rival claim is not done.
