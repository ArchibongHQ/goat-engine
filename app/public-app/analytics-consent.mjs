// Umami consent surface, dormant by design. No analytics script,
// tag or cookie ships from here, and no event is sent before a
// stored accept choice. Two gates must both open before one event
// can leave: vendor config present (exact gateway origin plus
// website ID, checked by validateVendorEnv) and consent wording
// approved. The wording below is a labelled draft placeholder, not
// legal wording and not live: MEASUREMENT.md waits for approved
// consent and privacy wording, and none is on record yet. Replacing
// the draft text and flipping approved belong in the same future
// change, after approval. Env alone can never turn this on.
import { validateVendorEnv } from './local-services.mjs';

export const ANALYTICS_CONSENT_KEY = 'defterAnalyticsConsent';

export const CONSENT_WORDING = Object.freeze({
  approved: false,
  draft: true,
  text: 'Draft wording, not live. Analytics consent wording is '
    + 'waiting for approval, so this banner stays off and no '
    + 'analytics event is sent.',
});

// Event names from app/web-home/MEASUREMENT.md. The route accepts
// these names only and no event properties, so no personal data,
// slip, booking code or free text can ride along.
export const ANALYTICS_EVENTS = Object.freeze([
  'page_view', 'hero_cta_click', 'secondary_click', 'ticker_pause',
  'phone_pause', 'pricing_toggle', 'plan_click', 'faq_open',
  'bookie_section_view', 'challenge_click', 'code_hub_click',
  'telegram_copy', 'theme_toggle',
]);

export function analyticsConfigured(env = {}) {
  if (!env.UMAMI_URL || !env.UMAMI_WEBSITE_ID) return false;
  return !validateVendorEnv(env).issues
    .some((i) => i.vendor === 'analytics');
}

// Names and state only, never values: the website ID and gateway
// URL stay server side.
export function consentSurfaceConfig(env = {}) {
  return {
    configured: analyticsConfigured(env),
    wordingApproved: CONSENT_WORDING.approved,
    draft: CONSENT_WORDING.draft,
    storageKey: ANALYTICS_CONSENT_KEY,
    events: [...ANALYTICS_EVENTS],
  };
}

export function consentBannerHtml() {
  return '<section role="region" aria-label="Analytics consent" '
    + 'data-analytics-consent-banner>'
    + `<p>${CONSENT_WORDING.text}</p>`
    + '<button type="button" data-analytics-consent="accept">Accept</button>'
    + '<button type="button" data-analytics-consent="decline">Decline</button>'
    + '</section>';
}

// Client choice logic. Storage is the browser localStorage shape;
// sendEvent is the one route call. Every path that is not a stored
// accept with both gates open makes zero sendEvent calls, and a
// storage failure fails closed instead of sending unrecorded.
export function createAnalyticsConsent({
  storage, sendEvent, configured = false,
  wordingApproved = CONSENT_WORDING.approved,
} = {}) {
  const choice = () => {
    try {
      const v = storage?.getItem(ANALYTICS_CONSENT_KEY);
      return v === 'accepted' || v === 'declined' ? v : null;
    } catch { return null; }
  };
  const store = (v) => {
    try { storage.setItem(ANALYTICS_CONSENT_KEY, v); return true; }
    catch { return false; }
  };
  const gateReason = () => (!configured ? 'not_configured'
    : !wordingApproved ? 'wording_not_approved' : null);
  const send = async ({ name = 'page_view', url = '/' } = {}) => {
    const reason = gateReason();
    if (reason) return { tracked: false, reason };
    const r = await sendEvent({ name, url, consent: true });
    return { tracked: r?.tracked === true, ...(r?.reason ? { reason: r.reason } : {}) };
  };
  return {
    choice,
    shouldShow: () => choice() === null && gateReason() === null,
    decline() {
      store('declined');
      return { choice: 'declined', tracked: false };
    },
    async accept(event) {
      if (!store('accepted'))
        return { choice: null, tracked: false, reason: 'storage_unavailable' };
      return { choice: 'accepted', ...(await send(event)) };
    },
    async track(event) {
      if (choice() !== 'accepted')
        return { tracked: false, reason: 'consent_required' };
      return send(event);
    },
    withdraw() {
      try { storage.removeItem(ANALYTICS_CONSENT_KEY); } catch { /* already off */ }
      return { choice: null, tracked: false };
    },
  };
}

// Server side of the one event route. Consent must be boolean true,
// config must be present and valid, wording must be approved, and
// the event name must be on the measurement list with a same site
// path. Anything else returns before track is touched, so the
// vendor sees zero calls. One accepted request, one track call.
export async function handleAnalyticsEvent({
  body = {}, env = {}, track,
  wordingApproved = CONSENT_WORDING.approved,
} = {}) {
  const refuse = (status, reason) => ({ status, body: { tracked: false, reason } });
  if (body.consent !== true) return refuse(403, 'consent_required');
  if (!ANALYTICS_EVENTS.includes(body.name)
    || typeof body.url !== 'string'
    || !body.url.startsWith('/') || body.url.startsWith('//')
    || body.url.length > 512)
    return refuse(422, 'invalid_event');
  if (!analyticsConfigured(env)) return refuse(503, 'not_configured');
  if (!wordingApproved) return refuse(503, 'wording_not_approved');
  const r = await track({ name: body.name, url: body.url, consent: true });
  return {
    status: r?.tracked === true ? 200 : 502,
    body: { tracked: r?.tracked === true, ...(r?.reason ? { reason: r.reason } : {}) },
  };
}
