// One Analytics tab in God Mode, with two sub-tabs inside it.
//
// Peter settled the layout on 21 December 2026. Umami and Microsoft
// Clarity both live under one Analytics tab, with different sub-tabs
// inside it: one sub-tab for Umami counting and one sub-tab for
// Clarity behaviour. Umami counts visits, pages, referrers, and
// events as light aggregate numbers. Clarity shows session
// recordings, heatmaps, rage clicks, dead clicks, excessive
// scrolling, and JavaScript errors as heavy behaviour evidence.
// Session recordings carry higher privacy sensitivity than aggregate
// counts, so counting access and recording access are separate
// section permissions inside the one tab. The owner is unfettered on
// both sub-tabs and assigns what an admin sees.
//
// No Clarity project identifier is hard coded anywhere. It arrives
// through the secure configuration route as the CLARITY_PROJECT_ID
// setting, or through the owner dashboard setting on this tab. Until
// the owner creates the Clarity project and supplies the identifier,
// the Clarity sub-tab shows an honest not connected state naming his
// exact step, and every summary number reads as unknown rather than
// invented. Umami stays beside Clarity. Neither replaces the other.

export const ANALYTICS_SECTION = 'analytics';
export const UMAMI_VIEW_PERMISSION = 'analytics.umami.read';
export const CLARITY_VIEW_PERMISSION = 'analytics.clarity.read';
export const CLARITY_CONFIGURE_PERMISSION = 'analytics.clarity.configure';

export const ANALYTICS_SUB_TABS = Object.freeze([
  Object.freeze({
    id: 'umami', label: 'Umami counting',
    permission: UMAMI_VIEW_PERMISSION,
    plainDescription: 'Light aggregate counts of visits, pages, referrers, and events, scanned quickly.',
  }),
  Object.freeze({
    id: 'clarity', label: 'Clarity behaviour',
    permission: CLARITY_VIEW_PERMISSION,
    plainDescription: 'Heavy behaviour evidence opened deliberately: session recordings, heatmaps, rage clicks, dead clicks, excessive scrolling, and JavaScript errors.',
  }),
]);

export const CLARITY_NOT_CONNECTED_STEP =
  'Not connected yet. The owner step is this: open https://clarity.microsoft.com/, '
  + 'sign in, add a new project for this site, copy the project identifier from '
  + 'the project settings, then paste that identifier into the owner setting on '
  + 'this Clarity sub-tab, or set it through the secure configuration route as '
  + 'CLARITY_PROJECT_ID. Nothing records until that identifier exists and a '
  + 'visitor has given analytics consent.';

// Masking rules protect subscriber personal data, slip codes, and
// account fields from session recording. Every rule stamps the
// Clarity masking attribute on the matched element before the tag
// loads, and the Clarity project masking mode stays on strict, so
// text and inputs are masked by default and these rules name the
// fields that must never appear in a recording even if the project
// masking mode is later relaxed by mistake.
export const MASKING_RULES = Object.freeze([
  Object.freeze({ name: 'already masked elements', selector: '[data-clarity-mask]', attribute: 'data-clarity-mask', value: 'true' }),
  Object.freeze({ name: 'password fields', selector: 'input[type="password"]', attribute: 'data-clarity-mask', value: 'true' }),
  Object.freeze({ name: 'subscriber personal data', selector: '[data-personal-data]', attribute: 'data-clarity-mask', value: 'true' }),
  Object.freeze({ name: 'slip codes', selector: '[data-slip-code], [data-copy]', attribute: 'data-clarity-mask', value: 'true' }),
  Object.freeze({ name: 'account fields', selector: '[data-account-field], input[type="email"], input[type="tel"]', attribute: 'data-clarity-mask', value: 'true' }),
  Object.freeze({ name: 'payment fields', selector: '[data-payment-field], input[autocomplete^="cc-"]', attribute: 'data-clarity-mask', value: 'true' }),
]);

// The owner is unfettered. An admin may act only where the owner
// assigned the named permission in the assignment store. Admin
// alone never stands in for the owner, and every other role is
// refused even if a permission string is present.
export function canUseAnalytics(actor, permission) {
  if (!actor || typeof actor !== 'object') return false;
  if (actor.role === 'owner') return true;
  if (actor.role !== 'admin') return false;
  return Array.isArray(actor.permissions) && actor.permissions.includes(permission);
}

// A Clarity project identifier is a short alphanumeric string from
// the project settings. Anything else is refused, so a pasted script
// or address can never ride into the tag address.
export function validClarityProjectId(value) {
  return typeof value === 'string' && /^[A-Za-z0-9]{6,20}$/.test(value.trim());
}

export function clarityDeepLinks(projectId) {
  if (!validClarityProjectId(projectId)) return [];
  const base = `https://clarity.microsoft.com/projects/view/${projectId.trim()}`;
  return [
    { id: 'dashboard', label: 'Clarity dashboard', url: `${base}/dashboard` },
    { id: 'recordings', label: 'Session recordings', url: `${base}/recordings` },
    { id: 'heatmaps', label: 'Heatmaps', url: `${base}/heatmaps` },
    { id: 'insights', label: 'Insights: rage clicks, dead clicks, excessive scrolling, JavaScript errors', url: `${base}/insights` },
  ];
}

// The public tag injection decision. The tag loads only when the
// visitor consent state is granted and the project is configured.
// Consent is checked first, so no Clarity script, cookie, or
// recording exists before consent.
export function clarityTag({ consent, projectId } = {}) {
  if (consent !== true) {
    return { script: null, consentGated: true, masking: 'strict',
      label: 'No Clarity before analytics consent.' };
  }
  if (!validClarityProjectId(projectId)) {
    return { script: null, consentGated: true, masking: 'strict',
      label: 'Clarity is not connected. The owner project identifier is still owed.' };
  }
  return {
    script: `https://www.clarity.ms/tag/${projectId.trim()}`,
    consentGated: true, masking: 'strict',
    consentSignal: { ad_Storage: 'denied', analytics_Storage: 'granted' },
    maskingRules: MASKING_RULES.map((rule) => rule.name),
  };
}

const CLARITY_SUMMARY_KEYS = ['sessionRecordings', 'heatmaps', 'rageClicks',
  'deadClicks', 'excessiveScrolling', 'javascriptErrors'];

// Umami state for the counting sub-tab. A website identifier alone
// is configuration, not proof an event arrived, so it never earns
// connected on its own. Connected needs a dated readback record for
// that exact website: a successful read, the same identifier, and a
// valid date that is not in the future. The caller supplies that
// record from a registered read route or a dated dashboard proof.
// This function makes no Umami call and copies no count. Every
// weaker shape reads configured, not verified, with the reason
// named, and a mismatched identifier is never echoed back.
function umamiView(env, readback, now) {
  const websiteId = typeof env.UMAMI_WEBSITE_ID === 'string'
    ? env.UMAMI_WEBSITE_ID.trim() : '';
  const base = {
    permission: UMAMI_VIEW_PERMISSION,
    counts: ['visits', 'pages', 'referrers', 'events'],
  };
  if (!websiteId) {
    return {
      ...base,
      state: 'not_connected',
      configured: false,
      verified: false,
      lastVerifiedAt: null,
      verification: { status: 'not_configured', reason: null },
      note: 'Umami counting is not connected on this server yet. The UMAMI_WEBSITE_ID setting arrives through the secure configuration route, and no visit numbers are invented here.',
    };
  }
  let reason = 'readback_missing';
  let lastVerifiedAt = null;
  if (readback && typeof readback === 'object') {
    if (readback.ok !== true) {
      reason = 'readback_failed';
    } else if (readback.websiteId !== websiteId) {
      reason = 'readback_website_mismatch';
    } else {
      const verifiedMs = typeof readback.verifiedAt === 'string'
        ? Date.parse(readback.verifiedAt) : Number.NaN;
      const nowMs = Number.isFinite(now) ? now : Date.now();
      if (!Number.isFinite(verifiedMs)) {
        reason = 'readback_date_invalid';
      } else if (verifiedMs > nowMs) {
        reason = 'readback_date_future';
      } else {
        reason = null;
        lastVerifiedAt = new Date(verifiedMs).toISOString();
      }
    }
  }
  if (reason !== null) {
    return {
      ...base,
      state: 'configured_not_verified',
      configured: true,
      verified: false,
      lastVerifiedAt: null,
      verification: { status: 'not_verified', reason },
      note: 'Umami counting is configured through the secure route, but no dated readback has proved an event arrived for this website yet, so it reads configured, not verified. Aggregate counts live in Umami, and this sub-tab copies no numbers it did not read.',
    };
  }
  return {
    ...base,
    state: 'connected',
    configured: true,
    verified: true,
    lastVerifiedAt,
    verification: { status: 'verified', reason: null },
    note: `Umami counting is connected. A dated readback last verified this website on ${lastVerifiedAt.slice(0, 10)}. Aggregate counts live in Umami, and this sub-tab copies no numbers it did not read.`,
  };
}

export function buildAnalytics({
  env = {}, clarityProjectId = null, umamiReadback = null, now = null,
} = {}) {
  const projectId = validClarityProjectId(clarityProjectId)
    ? clarityProjectId.trim()
    : validClarityProjectId(env.CLARITY_PROJECT_ID)
      ? env.CLARITY_PROJECT_ID.trim() : null;
  return {
    section: ANALYTICS_SECTION,
    subTabs: ANALYTICS_SUB_TABS.map((tab) => ({ ...tab })),
    layoutNote: 'One Analytics tab with two sub-tabs inside it. '
      + 'Counting access and recording access are granted separately, '
      + 'and the owner is unfettered on both.',
    umami: umamiView(env, umamiReadback, now),
    clarity: {
      state: projectId ? 'connected' : 'not_connected',
      permission: CLARITY_VIEW_PERMISSION,
      configurePermission: CLARITY_CONFIGURE_PERMISSION,
      ownerStep: projectId ? null : CLARITY_NOT_CONNECTED_STEP,
      // Summary numbers are unknown until Clarity itself is read.
      // Unknown reads as unknown, never as a guessed count.
      summary: Object.fromEntries(CLARITY_SUMMARY_KEYS.map((key) => [key, null])),
      summaryNote: projectId
        ? 'Open the deep links into Clarity for the live recordings, heatmaps, and insight counts. This tab does not copy numbers it did not read.'
        : 'Session recordings, heatmaps, rage clicks, dead clicks, excessive scrolling, and JavaScript errors all read as unknown until the project is connected.',
      deepLinks: clarityDeepLinks(projectId),
      masking: {
        mode: 'strict',
        rules: MASKING_RULES.map((rule) => ({ ...rule })),
        note: 'Strict masking stays on in the Clarity project, and subscriber personal data, slip codes, and account fields are masked by name before the tag loads.',
      },
      consentNote: 'The Clarity tag loads on public pages only after analytics consent is granted and the project identifier is configured. No consent means no script, no cookie, and no recording.',
    },
  };
}

// Permission filtering for the dashboard route. A sub-tab the actor
// may not open is replaced by a not permitted state with no summary,
// no deep links, and no owner step, so recording access cannot leak
// through the counting grant or the other way round.
export function analyticsForActor(actor, options = {}) {
  const view = buildAnalytics(options);
  if (!canUseAnalytics(actor, UMAMI_VIEW_PERMISSION)) {
    view.umami = { state: 'not_permitted', permission: UMAMI_VIEW_PERMISSION };
  }
  if (!canUseAnalytics(actor, CLARITY_VIEW_PERMISSION)) {
    view.clarity = { state: 'not_permitted', permission: CLARITY_VIEW_PERMISSION };
  }
  view.canConfigureClarity = canUseAnalytics(actor, CLARITY_CONFIGURE_PERMISSION);
  return view;
}
