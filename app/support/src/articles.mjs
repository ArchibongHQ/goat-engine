// Q31 support content, one source. Public app serves the articles at
// GET /api/help; admin shows the same list with macros and queues.
// Neither side imports the other: both import this module. Real
// inboxes stay gated on the domain.
export const SUPPORT_TAGS = Object.freeze(['payment', 'conversion', 'board', 'account']);
export const SUPPORT_ARTICLES = Object.freeze([
  ['How billing works', 'You pay for a pass. There is no auto-renew. When the pass ends, access ends until you pay again.'],
  ['Paid but no access yet', 'Access starts when the payment provider confirms your payment. If it takes over 2 minutes, send your payment reference.'],
  ['Convert a code between bookmakers', 'Paste the code, pick the bookmaker it came from and the one you want. Bookmaker choice is compulsory.'],
  ['Why a board was withheld', 'A withheld board means a safety check failed. We would rather send nothing than send a board we cannot stand behind.'],
  ['Reading a pick rationale', 'Every pick shows the market, the odds, the confidence and the reasons from the match data.'],
  ['Challenge rules', 'Five categories a day. Winners are verified before any prize is fulfilled.'],
  ['Code Hub rules', 'Shared codes must name the bookmaker. Posts that break the rules are removed with a reason recorded.'],
  ['Pause, limits and self-exclusion', 'You can pause or self-exclude at any time. A self-exclusion cannot be reversed early, by anyone.'],
  ['Refunds and duplicate charges', 'Send the payment reference. A duplicate charge is refunded to the payment method used.'],
  ['Account and sign-in help', 'Use the sign-in route for your account. Support will never ask for your password or a one-time code.'],
].map(([title, body]) => Object.freeze({ title, body, status: 'published' })));
