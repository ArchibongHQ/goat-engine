// PROD-022 rewards and ledger proof, PROD-023 trust surface proof.
//
// Fake user, fake entries, fixed clock in Nigerian time. The checks
// run the real loyalty ledger, the real subscriber ledger maths and
// the real trust pages. What they cannot prove is named blocked:
// live settled history, final challenge rules and prize budget
// (Peter), final legal text and a verified help line (Peter and
// lawyer), and one canonical support desk staffed in practice.
import { LoyaltyLedger, EARN_RULES, REDEEM_CATALOGUE }
  from '../backend/loyalty/src/loyalty.js';
import { bankrollSummary } from '../public-app/subscriber-ledger.mjs';
import { trustIndex, trustPage, responsiblePlayPage, termsPage,
  privacyPage, refundsPage } from '../public-app/trust-pages.mjs';

export function runRewardsTrustProof() {
  const checks = {};
  let clock = Date.parse('2026-12-20T09:00:00+01:00');
  const ledger = new LoyaltyLedger({ now: () => clock });
  const userId = 'fake-user-wave1b';
  const refused = (fn) => { try { fn(); return null; }
    catch (error) { return error.code || error.message; } };

  // Earn only for participation. Betting, caller-set amounts and
  // money metadata refuse.
  checks.bettingEarnRefused = refused(() => ledger.earn({
    userId, action: 'bet_placed', idempotencyKey: 'fake-bet-1' })) !== null;
  checks.callerSetPointsRefused = refused(() => ledger.earn({
    userId, action: 'daily_checkin', points: 99999,
    idempotencyKey: 'fake-amount-1' })) !== null;
  checks.moneyMetadataRefused = refused(() => ledger.earn({
    userId, action: 'daily_checkin', meta: { stake: 1000 },
    idempotencyKey: 'fake-meta-1' })) !== null;
  checks.earnRulesHaveNoBettingSource = Object.keys(EARN_RULES)
    .every((action) => !/bet|stake|wager|deposit|loss/i.test(action));
  checks.catalogueHasNoCashOrBettingCredit = REDEEM_CATALOGUE
    .every((item) => !/cash|betting|free_bet|odds/i
      .test(`${item.id} ${item.kind}`));

  // Earn across four Lagos days to the cheapest redeem, redeem once,
  // replay the same request free, and verify the hash chain. A
  // tampered copy of the chain must fail verification.
  const actions = ['daily_checkin', 'read_rationale', 'read_rationale',
    'read_rationale', 'challenge_submission'];
  for (let day = 0; day < 4; day += 1) {
    actions.forEach((action, index) => ledger.earn({ userId, action,
      idempotencyKey: `fake-earn-${day}-${index}` }));
    clock += 86400000;
  }
  const before = ledger.getAccount(userId).balance;
  const redeemed = ledger.redeem({ userId, itemId: 'chat_priority_pass',
    idempotencyKey: 'fake-redeem-1' });
  const replay = ledger.redeem({ userId, itemId: 'chat_priority_pass',
    idempotencyKey: 'fake-redeem-1' });
  const after = ledger.getAccount(userId).balance;
  checks.redeemDebitsCatalogueCostOnce = before >= 1000
    && after === before - 1000
    && (replay.balanceAfter ?? after) === after
    && ledger.verify().ok === true;
  const tampered = ledger.entries().map((entry, index) => index === 0
    ? { ...entry, points: entry.points + 500 } : entry);
  checks.tamperedChainFails = LoyaltyLedger.verifyChain(tampered).ok === false;
  checks.insufficientPointsRefused = refused(() => ledger.redeem({
    userId: 'fake-user-with-nothing', itemId: 'chat_priority_pass',
    idempotencyKey: 'fake-poor-1' })) === 'INSUFFICIENT_POINTS';
  checks.cashRedeemRefused = refused(() => ledger.redeem({
    userId, itemId: 'cash_out',
    idempotencyKey: 'fake-cash-1' })) !== null;

  // Subscriber ledger maths on fake settled entries. An empty
  // sample reads null rates, never zero dressed as proof.
  const summary = bankrollSummary([
    { status: 'won', stakeNaira: 1000, returnedNaira: 2500 },
    { status: 'lost', stakeNaira: 1000, returnedNaira: 0 },
    { status: 'open', stakeNaira: 500 },
  ]);
  const empty = bankrollSummary([]);
  checks.ledgerMathsAndEmptySample = summary.profitNaira === 500
    && summary.roiPct === 25 && summary.winRatePct === 50
    && summary.openStakeNaira === 500
    && empty.roiPct === null && empty.winRatePct === null;

  // Trust surface: draft legal text labelled draft on every page,
  // eighteen plus stated, no unverified help line number printed,
  // betting losses never refunded, no profit promise.
  const pages = { trust: trustPage(), responsible: responsiblePlayPage(),
    terms: termsPage(), privacy: privacyPage(), refunds: refundsPage() };
  const index = trustIndex();
  const phoneLike = /(\+?234|0)[789][01]\d{8}\b/;
  checks.trustPagesLabelDraftAndAgeGate = Object.values(pages)
    .every((html) => html.includes('Draft text.') && html.includes('18+'));
  checks.noUnverifiedHelpLinePrinted = index.helpLine === null
    && /No help line number is published yet/.test(index.helpLineNote)
    && Object.values(pages).every((html) => !phoneLike.test(html));
  checks.noProfitPromiseOrLossRefund =
    pages.responsible.includes('does not promise winnings')
    && pages.refunds.includes('Betting losses. These are never refunded');
  checks.legalStatusReadsDraftNotFinal =
    /draft/i.test(index.legalStatus);

  return { fake: true, checks,
    balances: { before, after, redeemed: Boolean(redeemed) },
    harnessOk: Object.values(checks).every(Boolean),
    blocked: [
      'PROD-022 live proof with real settled history: blocked, no live subscribers in this lane',
      'PROD-022 final challenge rules and prize budget: Peter decision',
      'PROD-023 final legal text: Peter and lawyer',
      'PROD-023 verified help line: Peter to verify a real contact before any number prints',
      'PROD-023 one canonical support desk staffed and answering: Peter staffing decision, then deployed drill',
    ] };
}
