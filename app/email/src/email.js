// Defter transactional email. Injected transport only: no key, no sender
// and no network in this module. The sender address is blocked until the
// domain is bought and its mail records are verified, so `from` must be
// supplied by the caller once that proof exists. Nothing here invents a
// sender, and no template carries a pick or a booking code.
const WINDOWS = {
  odogwu: 'instant response',
  obong_owo: 'response within 4 hours',
  jjc: 'response within 24 hours',
  free_trial: 'response within 24 hours',
};
const FOOT = '\n\nDefter. Football analysis for Nigerian punters. No pick is a guaranteed win. 18+. Bet responsibly.';
const thread = (ref) =>
  ref && /^SUP-\d{8}-\d{4}$/.test(ref)
    ? ` Your in-app support thread reference is ${ref}. Replies stay in that thread.`
    : ' Replies stay in your in-app support thread, reference shape SUP-YYYYMMDD-0000.';

export const TEMPLATES = Object.freeze({
  support_ack: ({ tier, threadRef } = {}) => {
    const w = WINDOWS[tier];
    if (!w) throw new Error('unknown tier');
    return {
      subject: 'Defter support: message received',
      text: `Thanks, we received your message. Your tier: ${w}. This confirms receipt only.${thread(threadRef)}${FOOT}`,
    };
  },
  support_reply: ({ threadRef } = {}) => ({
    subject: 'Defter support: a reply is waiting in the app',
    text: `Support replied in the app.${thread(threadRef)} Open Defter to read it. The reply itself is not sent by email.${FOOT}`,
  }),
  welcome: () => ({
    subject: 'Welcome to Defter',
    text: `Your Defter account is ready. Open the app to see today's fixtures, the reasoning behind each pick, and your in-app support thread.${FOOT}`,
  }),
  trial_started: () => ({
    subject: 'Your Defter Free Trial has started',
    text: `Your Free Trial is active. Free Trial is simple: sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it. It stays visible for 24 hours, then disappears. The code is shown inside the app. It is not sent by email.${FOOT}`,
  }),
  pass_activated: ({ plan, endsOn } = {}) => ({
    subject: 'Your Defter pass is active',
    text: `Your ${plan || 'Defter'} pass is active${endsOn ? ` until ${endsOn}` : ''}. Open the app for the daily report and your account history.${FOOT}`,
  }),
  pass_expiring: ({ plan, endsOn } = {}) => ({
    subject: 'Your Defter pass ends soon',
    text: `Your ${plan || 'Defter'} pass ends${endsOn ? ` on ${endsOn}` : ' soon'}. Nothing renews on its own. Choose a new pass in the app only if you want one.${FOOT}`,
  }),
  pass_expired: ({ plan } = {}) => ({
    subject: 'Your Defter pass has ended',
    text: `Your ${plan || 'Defter'} pass has ended and access has stopped. Your account and history stay in the app if you return.${FOOT}`,
  }),
  payment_receipt: ({ plan, amountLabel } = {}) => ({
    subject: 'Defter receipt',
    text: `Receipt for your ${plan || 'Defter'} pass${amountLabel ? `: ${amountLabel}` : ''}. Payments are final once access starts. If payment succeeded but access did not start, open your in-app support thread and support will fix it or credit your account.${FOOT}`,
  }),
  referral_credit: ({ days } = {}) => ({
    subject: 'Referral days added to your Defter account',
    text: `${days || 3} referral days were added to your account. Give 3 days, get 3 days, available for up to 10 friends per account. Referral credit is access time only, never cash.${FOOT}`,
  }),
  self_exclusion_confirmed: ({ until } = {}) => ({
    subject: 'Your Defter self-exclusion is set',
    text: `Self-exclusion is set${until ? ` until ${until}` : ''} and cannot be lifted early. Export, deletion and support stay available in the app.${FOOT}`,
  }),
  export_ready: () => ({
    subject: 'Your Defter data export is ready',
    text: `Your data export is ready inside the app. For your safety it is not attached to this email. Sign in to download it.${FOOT}`,
  }),
  account_deleted: () => ({
    subject: 'Your Defter account is deleted',
    text: `Your Defter account and personal data were deleted, apart from records the law requires us to keep. This email confirms the deletion only.${FOOT}`,
  }),
  legal_notice: ({ documentName, version } = {}) => ({
    subject: 'Defter legal update',
    text: `The Defter ${documentName || 'legal pages'} changed${version ? ` (version ${version})` : ''}. Read the current dated record on the website before your next pass.${FOOT}`,
  }),
});

// Template registry: one record per template naming the caller event that
// may send it, the variables it needs, and the stable idempotency basis a
// retry must reuse. Wiring slices read this record instead of inventing a
// caller or a fresh random key per attempt. No entry carries a pick or a
// booking code, and trial_started never carries the trial code itself.
const reg = (name, purpose, event, requiredVars, optionalVars, idempotencyBasis) =>
  Object.freeze({ name, purpose, event, requiredVars, optionalVars, idempotencyBasis, carriesCode: false });
export const TEMPLATE_REGISTRY = Object.freeze({
  support_ack: reg('support_ack', 'Confirm a support message was received and name the response window', 'support message created', ['tier'], ['threadRef'], 'support thread reference'),
  support_reply: reg('support_reply', 'Tell the user a support reply is waiting in the app', 'support reply posted', [], ['threadRef'], 'support thread reference plus reply id'),
  welcome: reg('welcome', 'Confirm the account is ready after signup', 'account created', [], [], 'account id'),
  trial_started: reg('trial_started', 'Confirm the Free Trial started and the code shows on the dashboard, never by email', 'trial started', [], [], 'account id plus trial start date'),
  pass_activated: reg('pass_activated', 'Confirm a paid pass is active and when it ends', 'pass activated', [], ['plan', 'endsOn'], 'pass id'),
  pass_expiring: reg('pass_expiring', 'Warn a pass ends soon, nothing renews on its own', 'pass expiry warning due', [], ['plan', 'endsOn'], 'pass id plus expiry date'),
  pass_expired: reg('pass_expired', 'Confirm a pass ended and access stopped', 'pass expired', [], ['plan'], 'pass id plus expiry date'),
  payment_receipt: reg('payment_receipt', 'Receipt for a paid pass', 'payment settled', [], ['plan', 'amountLabel'], 'receipt number'),
  referral_credit: reg('referral_credit', 'Confirm referral days were added, access time only, never cash', 'referral credit granted', [], ['days'], 'referral grant id'),
  self_exclusion_confirmed: reg('self_exclusion_confirmed', 'Confirm self-exclusion is set and cannot be lifted early', 'self-exclusion set', [], ['until'], 'account id plus exclusion start date'),
  export_ready: reg('export_ready', 'Tell the user a data export is ready inside the app, never attached', 'data export ready', [], [], 'export id'),
  account_deleted: reg('account_deleted', 'Confirm the account and personal data were deleted', 'account deleted', [], [], 'account id plus deletion date'),
  legal_notice: reg('legal_notice', 'Tell the user a legal document changed and where to read it', 'legal document version published', [], ['documentName', 'version'], 'document name plus version plus account id'),
});

export function templateInfo(name) {
  const info = TEMPLATE_REGISTRY[name];
  if (!info) throw new Error('unknown template');
  return info;
}

export function renderTemplate(name, vars = {}) {
  const make = TEMPLATES[name];
  if (!make) throw new Error('unknown template');
  const { subject, text } = make(vars);
  if (/\bGOAT\b|booking code is|your code is/i.test(subject + text))
    throw new Error('template carries banned content');
  return { subject, text };
}

export function ackTemplate(tier, threadRef) {
  return renderTemplate('support_ack', { tier, threadRef });
}

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
export function createEmailer({ transport, from } = {}) {
  const send = async ({ to, template, vars, mailbox } = {}) => {
    if (mailbox === 'legal') return { status: 'owner-only' };
    if (!EMAIL.test(to ?? '')) return { status: 'invalid' };
    if (!transport || !EMAIL.test(from ?? ''))
      return { status: 'unavailable', reason: 'sender domain proof blocked until the domain is bought and verified' };
    await transport({ to, from, ...renderTemplate(template, vars) });
    return { status: 'queued' };
  };
  return {
    send,
    sendAck: ({ to, tier, mailbox, threadRef } = {}) =>
      send({ to, template: 'support_ack', vars: { tier, threadRef }, mailbox }),
  };
}
