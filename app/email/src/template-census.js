// Account email template census. Purpose: name, in one frozen record,
// which registry templates have a real sender caller and which have none,
// so an unwired template can never ship silently and the unwired list can
// only shrink. Wired means a caller renders the template on a real event.
// Wired is not delivered: sender domain proof is a separate gate, and no
// template here carries a pick or a booking code.
import { TEMPLATE_REGISTRY } from './email.js';

// Templates with a sender caller in app/public-app/server.mjs, plus
// support_reply and self_exclusion_confirmed in
// app/admin-ui/server.mjs, where a staff reply is posted and a
// self-exclusion is set. The census test extracts every renderTemplate name from
// both files and asserts the set equals this list exactly, so this
// record cannot drift from the code.
export const WIRED_TEMPLATES = Object.freeze([
  'welcome',
  'trial_started',
  'payment_receipt',
  'pass_activated',
  'referral_credit',
  'pass_expiring',
  'pass_expired',
  'support_ack',
  'support_reply',
  'self_exclusion_confirmed',
]);

// Templates with no caller anywhere in app production code. Each entry
// names the registry event that must one day send it. Wiring one means
// deleting its entry here and adding it to WIRED_TEMPLATES in the same
// change; adding a new unwired template fails the census test.
export const UNWIRED_TEMPLATES = Object.freeze({
  export_ready: 'data export ready',
  account_deleted: 'account deleted',
  legal_notice: 'legal document version published',
});

// templateCensus: counts and name lists derived from the registry itself.
// Inputs: none. Output: frozen record with total, wired and unwired counts
// and sorted name lists. Failure: throws when the census and the registry
// disagree, naming every offending template, never a silent partial count.
export function templateCensus() {
  const registry = Object.keys(TEMPLATE_REGISTRY).sort();
  const wired = [...WIRED_TEMPLATES].sort();
  const unwired = Object.keys(UNWIRED_TEMPLATES).sort();
  const problems = [];
  for (const name of registry) {
    const inWired = wired.includes(name);
    const inUnwired = unwired.includes(name);
    if (inWired && inUnwired) problems.push(`${name} is in both lists`);
    if (!inWired && !inUnwired) problems.push(`${name} is in neither list`);
  }
  for (const name of [...wired, ...unwired]) {
    if (!registry.includes(name)) problems.push(`${name} is not in the registry`);
  }
  for (const [name, event] of Object.entries(UNWIRED_TEMPLATES)) {
    if (typeof event !== 'string' || event.length === 0) {
      problems.push(`${name} has no named sending event`);
    } else if (TEMPLATE_REGISTRY[name] && TEMPLATE_REGISTRY[name].event !== event) {
      problems.push(`${name} event disagrees with the registry`);
    }
  }
  if (problems.length > 0) {
    throw new Error(`template census disagrees with registry: ${problems.join('; ')}`);
  }
  return Object.freeze({
    total: registry.length,
    wiredCount: wired.length,
    unwiredCount: unwired.length,
    wired: Object.freeze(wired),
    unwired: Object.freeze(unwired),
  });
}
