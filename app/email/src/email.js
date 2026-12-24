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
    text: `Your Free Trial is active. Free Trial is one coded 3 odds opportunity in total. Days with no code before your first coded day do not use it up. Your first coded day is your only chance to reveal it, and it expires at the end of that Lagos board date. If you miss that day, there is no second chance. A replacement board on the same date is the same coded day. The code is shown inside the app. It is not sent by email.${FOOT}`,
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
    text: `${days ?? 3} referral days were added to your account because a first paid pass started.${days !== undefined && days < 3 ? ' That is the net amount after a partial refund of that first paid pass.' : ''} Give 3 days, get 3 days: a claim stays pending for 30 days and grants nothing by itself, then both sides receive 3 days when the invited friend starts a first paid pass within 30 days. Referral credit is available for up to 10 friends per account. It is access time only, never cash. If that first paid pass is refunded or disputed, the referral days from it are removed.${FOOT}`,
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
