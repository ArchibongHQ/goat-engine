// GOAT beta UX core: pure copy and rules shared by screens and tests.
// Local only. No money, no hosting, no live data in this slice.

export const TIERS = [
  { id: 'free-trial', name: 'Free Trial', prices: [{ days: 1, naira: 0 }], chatDelaySeconds: null, note: 'One day, one trial pick, no chat.' },
  { id: 'jjc', name: 'JJC', prices: [{ days: 1, naira: 200 }], chatDelaySeconds: 60, note: 'Day pass. Chat answers after 60 seconds.' },
  { id: 'obong-owo', name: 'Ọbọñg Owo', prices: [{ days: 7, naira: 1899 }, { days: 30, naira: 5999 }], chatDelaySeconds: 10, note: 'Chat answers after 10 seconds.' },
  { id: 'odogwu', name: 'Òdógwú', prices: [{ days: 1, naira: 599 }, { days: 7, naira: 3499 }, { days: 30, naira: 9999 }], chatDelaySeconds: 0, note: 'Instant chat answers.' },
];

export const COUNTRIES = [
  { code: 'NG', name: 'Nigeria', status: 'open' },
  { code: 'GH', name: 'Ghana', status: 'waitlist' },
  { code: 'KE', name: 'Kenya', status: 'waitlist' },
  { code: 'ZA', name: 'South Africa', status: 'waitlist' },
  { code: 'GB', name: 'United Kingdom', status: 'waitlist' },
  { code: 'US', name: 'United States', status: 'waitlist' },
];
export const normalizeCountryCode = (code) => {
  if (typeof code !== 'string') return null;
  const c = code.trim().toUpperCase();
  return /^[A-Z]{2}$/.test(c) ? c : null;
};
export const isCountryAllowed = (code) => COUNTRIES.some(c => c.code === normalizeCountryCode(code) && c.status === 'open');

// Checkout gate: required consent ticked by the user (marketing optional,
// never required) and an open country. Anything missing fails closed.
export const REQUIRED_CONSENT = ['age-18', 'terms', 'beta'];
export const canCheckout = ({ consent, country } = {}) =>
  Boolean(consent) && REQUIRED_CONSENT.every(id => consent[id] === true) && isCountryAllowed(country);

// A pass turns on only on provider confirmation. Pending grants nothing.
export const paymentGrantsPass = (status) => status === 'confirmed';

export const CONSENT = [
  { id: 'age-18', label: 'I am 18 or older.', defaultChecked: false },
  { id: 'terms', label: 'I agree to the terms draft and privacy draft.', defaultChecked: false },
  { id: 'marketing', label: 'Send me product news. Optional, off unless I tick it.', defaultChecked: false },
  { id: 'beta', label: 'I understand this is a beta and picks can lose.', defaultChecked: false },
];

export const STATES = {
  void: { title: 'Match void', body: 'This match will not be played as scheduled, so the pick is void.', nextAction: 'See today board for other fixtures.' },
  postponed: { title: 'Match postponed', body: 'Kickoff moved. The pick stays listed with its new date once confirmed.', nextAction: 'Check back after the new date is confirmed.' },
  'code-expired': { title: 'Code expired', body: 'This slip code is too old to load. Odds may have moved.', nextAction: 'Load today board and copy a fresh code.' },
  withheld: { title: 'Board withheld today', body: 'Quality checks did not pass, so no board was published. We do not pad or guess.', nextAction: 'You get a credit day if your pass was active. See billing.' },
  offline: { title: 'You are offline', body: 'Offline: showing your last report. It may be stale.', nextAction: 'Reconnect to load today board.' },
  'pending-payment': { title: 'Confirming your payment', body: 'Your pass turns on when the payment provider confirms.', nextAction: 'Keep this screen open or check subscription in a few minutes.' },
  'quota-empty': { title: 'Queries used up', body: 'Your plan queries for today are finished. They reset at 00:00 WAT.', nextAction: 'Wait for reset or upgrade your pass.' },
  'season-break': { title: 'Season break', body: 'Fewer fixtures are scheduled in this period, so boards are shorter.', nextAction: 'See the score card for recent scored days.' },
  'country-closed': { title: 'Not open here yet', body: 'GOAT is not open in your country yet. Regions open one by one after checks.', nextAction: 'Join the waitlist and we will tell you when it opens.' },
  'self-excluded': { title: 'Self-exclusion active', body: 'Your account is paused by your own request. Support cannot reverse it early.', nextAction: 'See responsible betting help links.' },
};

export const EVENTS = [
  'signup_completed', 'trial_pick_viewed', 'billing_trust_viewed',
  'checkout_started', 'payment_confirmed', 'first_code_copied',
  'board_viewed', 'weekly_engaged_paying',
];
// North star: weekly engaged paying subscribers. Activation: payment to first code copied.

export const billingTrustCopy = () =>
  'How billing works: you buy a pass for a set number of days. It does not auto-renew. ' +
  'You pay again only if you choose to buy another pass. No card is charged in the background. ' +
  'Your pass turns on only after the payment provider confirms. If a board is withheld on a day ' +
  'your pass is active, you get a credit day.';

export const pendingCopy = (secondsWaiting) => {
  if (Number.isFinite(secondsWaiting) && secondsWaiting >= 0 && secondsWaiting < 120) return 'Confirming your payment. This usually takes under a minute. Do not pay again.';
  return 'Still confirming your payment. This is not an error and you have not been charged twice. ' +
    'Keep your payment reference and check subscription again in a few minutes. ' +
    'If it stays pending, contact help with the reference.';
};

export const trialPick = ({ signedUpAt } = {}) => ({
  shownImmediately: true,
  cardRequired: false,
  signedUpAt,
  headline: 'Your trial pick',
  body: 'Here is today strongest clean pick with its reasoning. No card needed to see it.',
});

// Share cards carry the pick label only. Account data embedded in the
// label text (email, user id, balance, payment reference, phone) is
// stripped, and any non-text label falls back to a generic title.
const stripAccountData = (text) => text
  .replace(/[\w.+-]+@[\w-]+(\.[\w-]+)+/g, ' ')
  .replace(/\+?\d[\d\s-]{7,}\d/g, ' ')
  .replace(/\b(balance|ref|reference|user|userid|account)\b\s*[:#]?\s*\S+/gi, ' ')
  .replace(/\b[A-Za-z]{2,}[-_]\d+\b/g, ' ')
  .replace(/\b[a-z]\d{4,}\b/g, ' ')
  .replace(/\b\d{4,}\b/g, ' ')
  .replace(/\s+/g, ' ').trim();
export const shareCard = (input) => {
  const { pick } = input ?? {};
  const raw = typeof pick === 'string' ? pick : (typeof pick?.label === 'string' ? pick.label : '');
  const clean = stripAccountData(raw).slice(0, 120).trim();
  return { pick: clean || 'Shared pick', footer: 'Shared pick. No account data on this card. 18+. Picks can lose.' };
};

export const claimsPolicy = () =>
  'Claims policy: we publish a number only with its date range, minimum sample, coverage, ' +
  'hit rate against claimed confidence, and closing-line value where measured. ' +
  'No number ships from a small sample. Testimonials render only from a written permission log; empty slots do not render.';

export const neverList = () => [
  'Never bookmaker affiliate income. Subscriptions only.',
  'Never guaranteed wins or guaranteed profit.',
  'Never padded slips to fill a quota.',
  'Never invented testimonials, users, or winning cards.',
  'Never sell subscriber personal data.',
  'Never auto-renew a pass.',
];
