// Counsel8 decisions, 17 Dec 2026. One home for the eight calls so code
// and copy cannot drift apart. Draft legal text, lawyer later. No
// lawyer opinion exists and none is claimed here.
export const COUNSEL8 = Object.freeze({
  legalStatus: 'draft_lawyer_later',
  regions: 'worldwide_except_blocked_list',
  refunds: 'no_refunds_credit_only_except_where_law_requires',
  kyc: 'none',
  signIn: 'clerk_google_apple_facebook_x_phone_username',
  passwordSignIn: false,
  emailCodeSignIn: false,
  retentionYears: 2,
  dataSources: 'any_public_data_operator_risk',
  consent: 'one_tick_box_for_all',
  betaChats: 'logged_terms_accepted_before_pay',
});

// Worldwide except this list. Empty today: no country was named as
// blocked in the decision, so none is invented here. Add a code here
// and signup, checkout and the UX gate all refuse it at once.
export const BLOCKED_COUNTRIES = Object.freeze([]);

export function countryGate({ country, blocked = BLOCKED_COUNTRIES } = {}) {
  const code = typeof country === 'string' ? country.trim().toUpperCase() : '';
  if (!/^[A-Z]{2}$/.test(code))
    return { allowed: false, code: code || null, reason: 'country missing or malformed, blocked' };
  if (blocked.map((c) => String(c).toUpperCase()).includes(code))
    return { allowed: false, code, reason: `region ${code} is on the blocked list` };
  return { allowed: true, code, reason: 'worldwide except blocked list' };
}

// One tick box covers 18 plus, Terms, Privacy and beta chat logging.
// Boolean true only: a truthy string is not consent.
export const oneTickBox = (value) => value === true;

export function retentionDueAt(createdAt) {
  const d = new Date(createdAt);
  if (Number.isNaN(d.getTime())) throw new Error('createdAt must be a valid date');
  d.setUTCFullYear(d.getUTCFullYear() + COUNSEL8.retentionYears);
  return d.toISOString();
}
