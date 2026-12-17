// CP-17: responsible play and trust pages. The legal text behind
// these pages is still draft, lawyer later, so every page says so
// in plain words. No help line number is printed here: the draft
// policy allows verified contacts only, and none is verified yet.
// Static pages, no account, no user data, nothing stored.
const esc = (v) => String(v ?? '').replace(/[&<>"]/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

export const TRUST_PAGES = Object.freeze([
  { path: '/responsible-play', title: 'Responsible play',
    blurb: '18+ only, warning signs, pause and self-exclusion.' },
  { path: '/terms', title: 'Terms',
    blurb: 'What the service is, who can use it, and the rules.' },
  { path: '/privacy', title: 'Privacy',
    blurb: 'What data is kept, for how long, and your rights.' },
  { path: '/refunds', title: 'Refunds and credit',
    blurb: 'No refunds, credit only, and the cases that earn credit.' },
  { path: '/cancel', title: 'How to cancel',
    blurb: 'Cancel in support chat. Your pass runs to its end.' },
]);

const DRAFT = '<p><strong>Draft text.</strong> A lawyer reviews this '
  + 'before live money. It is not legal advice, and the company name, '
  + 'registration number and support address join the page once they '
  + 'are verified.</p>';

const page = (title, body) => '<!doctype html><html lang="en"><head>'
  + '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
  + `<title>${esc(title)}</title></head><body><main>${body}`
  + '<p><a href="/trust">Trust pages</a> · <a href="/">Home</a></p>'
  + '<p>18+ only. Analysis only, no profit promise.</p>'
  + '</main></body></html>';

export function trustIndex() {
  return { ok: true, ageGate: '18+ only', legalStatus: 'draft, lawyer later',
    helpLine: null,
    helpLineNote: 'No help line number is published yet. Only verified '
      + 'support contacts will be listed, and none is verified today. '
      + 'Use pause or self-exclusion in account settings, or open '
      + 'support chat in the app.',
    pages: TRUST_PAGES.map((p) => ({ ...p })) };
}

export function trustPage() {
  const rows = TRUST_PAGES.map((p) => '<li><a href="' + p.path + '">'
    + esc(p.title) + '</a>. ' + esc(p.blurb) + '</li>').join('');
  return page('Trust pages', '<h1>Trust pages</h1>'
    + '<p>Adults only. You must be 18 or older to use this service, '
    + 'and you declare that before you pay. There is no identity '
    + 'check on top of that declaration.</p>'
    + '<ul>' + rows + '</ul>' + DRAFT);
}

export function responsiblePlayPage() {
  return page('Responsible play', '<h1>Responsible play</h1>'
    + '<p>This service is for adults aged 18 and over. Analysis '
    + 'supports your own decisions. It does not promise winnings '
    + 'and it does not tell you how much to stake.</p>'
    + '<h2>Warning signs</h2><p>Chasing losses, staking money you '
    + 'cannot afford to lose, hiding betting from family, or feeling '
    + 'unable to stop. Any of these is a reason to pause and seek '
    + 'support.</p>'
    + '<h2>Pause and self-exclusion</h2><p>Pause or self-exclude '
    + 'any time in account settings. Both sign you out everywhere '
    + 'at once. Self-exclusion cannot be lifted early. Export, '
    + 'delete and unsubscribe stay available while you are out.</p>'
    + '<h2>Help</h2><p>No help line number is published yet. Only '
    + 'verified support contacts will be listed here, and none is '
    + 'verified today, so no number is printed rather than a wrong '
    + 'one. Until then, pause or self-exclude in account settings, '
    + 'or open support chat in the app and say you need help '
    + 'stopping.</p>' + DRAFT);
}

export function termsPage() {
  return page('Terms', '<h1>Terms</h1>'
    + '<p>This is football analysis software. It is not a '
    + 'bookmaker, it takes no stakes, it places no bets for you, '
    + 'and it is not a financial service.</p><ul>'
    + '<li>You must be 18 or older. One account per person. Do not '
    + 'share or resell access.</li>'
    + '<li>No tier is unlimited. Quotas are stated per tier before '
    + 'you pay.</li>'
    + '<li>Payment runs on the provider checkout. No card details '
    + 'touch our servers. A pass starts only after the provider '
    + 'confirms payment. No auto-renew unless you agree to it.</li>'
    + '<li>Outcomes are uncertain. No winnings, profit or accuracy '
    + 'level is guaranteed, and past results do not guarantee '
    + 'future results.</li>'
    + '<li>Conversion can be partial. Skipped games are named with '
    + 'a reason. Quota is charged on an attempt, including a failed '
    + 'or partial one, and that is printed before the button.</li>'
    + '<li>You may pause, self-exclude, export your data and delete '
    + 'your account. Self-exclusion cannot be lifted early.</li>'
    + '<li>Worldwide except the blocked list. Do not use the '
    + 'service where betting analysis is unlawful for you.</li></ul>'
    + DRAFT);
}

export function privacyPage() {
  return page('Privacy', '<h1>Privacy</h1><ul>'
    + '<li>Kept data covers your account, pass, usage quotas, '
    + 'conversion inputs and support messages. Beta chats are '
    + 'logged, and the terms you accept say so before you pay.</li>'
    + '<li>No card details touch our servers.</li>'
    + '<li>Records are kept for 2 years, then deleted or '
    + 'anonymised, except records the law requires for longer.</li>'
    + '<li>You can ask for access, correction, export, deletion '
    + 'and objection through support chat.</li>'
    + '<li>Never send secrets or payment details to the '
    + 'assistant.</li>'
    + '<li>The service is 18+ only. Children data is not collected '
    + 'on purpose.</li></ul>' + DRAFT);
}

export function refundsPage() {
  return page('Refunds and credit', '<h1>Refunds and credit</h1>'
    + '<p>There are no refunds. Unused value becomes credit where '
    + 'the terms allow it. Cash goes back only where the law '
    + 'requires a refund.</p>'
    + '<h2>Cases that earn credit</h2><ul>'
    + '<li>A duplicate or wrong charge.</li>'
    + '<li>You paid and the pass never started.</li>'
    + '<li>A material failure of the service.</li>'
    + '<li>We close the service without cause.</li></ul>'
    + '<h2>Cases that do not</h2><ul>'
    + '<li>Betting losses. These are never refunded or credited.</li>'
    + '<li>A partial conversion that was reported to you.</li>'
    + '<li>Quota used up, pause, or self-exclusion.</li>'
    + '<li>Closure for fraud or abuse, or a change of mind after '
    + 'the pass has started.</li></ul>'
    + '<p>To claim, open support chat with your receipt. To stop a '
    + 'pass instead, see <a href="/cancel">how to cancel</a>.</p>'
    + DRAFT);
}
