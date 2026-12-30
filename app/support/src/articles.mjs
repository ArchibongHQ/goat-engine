// Q31 support content, one source. Public app serves the articles at
// GET /api/help; admin shows the same list with macros and queues.
// Neither side imports the other: both import this module. Real
// inboxes stay gated on the domain. Drafts are human reviewed before
// sending; nothing auto-sends.
export const SUPPORT_TAGS = Object.freeze(['payment', 'conversion', 'board', 'account']);
export const SUPPORT_ARTICLES = Object.freeze([
  ['how-billing-works', 'payment', 'How billing works', 'You pay for a pass. There is no auto-renew. When the pass ends, access ends until you pay again. Prices and renewal terms show before you pay.'],
  ['paid-but-no-access', 'payment', 'Paid but no access yet', 'Access starts when the payment provider confirms your payment. If it takes over 2 minutes, report a problem with your payment reference. Never send card details.'],
  ['referral-days', 'account', 'Referral days', 'Give 3 days, get 3 days: an invited friend claims the code before starting a first paid pass. The claim stays pending for 30 days and grants nothing by itself. When that first paid pass starts within 30 days, you each receive 3 days of access. Referral credit is available for up to 10 friends per account, with at most 3 friends rewarded in one rolling day. It is access time only, never cash, and it cannot be withdrawn or transferred. If that first paid pass is refunded or disputed, the referral days from it are removed.'],
  ['convert-a-code', 'conversion', 'Conversion routes and their limits', 'SportyBet is the source. Bet9ja, 1xBet, BetKing, MSport, Betano and Premier Bet are built in local shape only, so no live conversion code is minted yet and 0 live routes are proven. Betway conversion is refused and no Betway link is offered. A leg that cannot be matched is left out and named, never swapped in silently.'],
  ['board-withheld', 'board', 'Why a board was withheld', 'A withheld board means a safety check failed. We would rather send nothing than send a board we cannot stand behind. Your pass day is credited for a missed board.'],
  ['reading-a-rationale', 'board', 'Reading a pick rationale', 'Every pick shows the market, the odds, the confidence and the reasons from the match data. Confidence is judgement until enough scored days allow fitted calibration. Nothing is a guarantee.'],
  ['challenge-rules', 'account', 'Challenge rules', 'Five categories a day. Winners are verified before any prize is fulfilled.'],
  ['code-hub-rules', 'account', 'Code Hub rules', 'Shared codes must name the bookmaker. Posts that break the rules are removed with a reason recorded.'],
  ['pause-and-self-exclusion', 'account', 'Pause, limits and self-exclusion', 'You can pause or self-exclude at any time. A self-exclusion cannot be reversed early, by anyone, including support.'],
  ['refunds', 'payment', 'Refunds and duplicate charges', 'Send the payment reference. A duplicate charge is refunded to the payment method used. Refund terms follow the billing policy page.'],
  ['account-sign-in', 'account', 'Account and sign-in help', 'Use the sign-in route for your account. Support will never ask for your password or a one-time code. You can export or delete your conversation in settings.'],
].map(([slug, tag, title, body]) => Object.freeze({ slug, tag, title, body, status: 'published' })));
export const SUPPORT_MACROS = Object.freeze([
  { id: 'payment-confirming', tag: 'payment', text: 'Thanks. Your payment is still confirming with the provider. Access starts as soon as it confirms. Your reference is noted here.' },
  { id: 'payment-reference-ask', tag: 'payment', text: 'Please send the payment reference from your receipt so we can trace it. Never send card details.' },
  { id: 'referral-pending', tag: 'account', text: 'Your referral claim is pending. Give 3 days, get 3 days only when the invited friend starts a first paid pass within 30 days of claiming. Claiming alone grants no days. Referral credit covers up to 10 friends per account and is access time only, never cash.' },
  { id: 'conversion-failed-leg', tag: 'conversion', text: 'One leg could not be matched at the target bookmaker, so it was left out and named. No live conversion code is minted yet, so check the named legs before you stake.' },
  { id: 'board-withheld', tag: 'board', text: 'Today board was withheld because a safety check failed. No code was issued. Your pass day is credited.' },
  { id: 'account-signin', tag: 'account', text: 'Use the sign-in link for your account. We will never ask for your password or a one-time code.' },
  { id: 'harm-self-exclude', tag: 'account', text: 'Your self-exclusion is recorded. It cannot be reversed early, even by support. Help links are on the responsible betting page.' },
].map((m) => Object.freeze(m)));
// Asked once, after a ticket is resolved. One question, three answers,
// no free text required. The answer is stored with the ticket tag only.
export const SATISFACTION_QUESTION = Object.freeze({
  id: 'satisfaction-after-resolution',
  question: 'Did this solve your problem?',
  answers: Object.freeze(['yes', 'partly', 'no']),
  when: 'after-resolution',
});
export const REPORT_PROBLEM = Object.freeze({
  fields: Object.freeze(['tag', 'summary', 'paymentReference']),
  tags: SUPPORT_TAGS,
  paymentReferenceRequiredFor: 'payment',
  acknowledgement: 'instant, with a reference ID, receipt only, not a resolution promise',
});
