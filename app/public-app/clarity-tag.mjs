// Microsoft Clarity public tag injection point.
//
// The tag loads on public pages only when two gates both pass. The
// first gate is the visitor consent state: analytics consent must
// read as granted, checked before any configuration fetch or script
// injection, so no Clarity script, cookie, or recording exists
// before consent. The second gate is configuration: a valid project
// identifier must arrive through the secure configuration route as
// CLARITY_PROJECT_ID, or through the owner dashboard setting that
// feeds the same setting at deploy. No identifier is hard coded.
//
// Masking rules protect subscriber personal data, slip codes, and
// account fields from session recording. The loader stamps the
// Clarity masking attribute on every matched element before the tag
// loads, and the Clarity project masking mode stays on strict.

export const MASKING_SELECTORS = Object.freeze([
  '[data-clarity-mask]',
  'input[type="password"]',
  '[data-personal-data]',
  '[data-slip-code]',
  '[data-copy]',
  '[data-account-field]',
  'input[type="email"]',
  'input[type="tel"]',
  '[data-payment-field]',
  'input[autocomplete^="cc-"]',
]);

export function validClarityProjectId(value) {
  return typeof value === 'string' && /^[A-Za-z0-9]{6,20}$/.test(value.trim());
}

export function clarityPublicConfig(env = {}) {
  const projectId = validClarityProjectId(env.CLARITY_PROJECT_ID)
    ? env.CLARITY_PROJECT_ID.trim() : null;
  return { enabled: Boolean(projectId), projectId, consentRequired: true };
}

// The browser loader, kept as one source string so the public page
// script and the tests read the same words. Consent is read first.
// Masking is stamped second. The tag is injected last, with the
// consent signal naming analytics storage granted and advertising
// storage denied.
export function clarityLoaderSource() {
  return `(async()=>{try{
if(localStorage.getItem('goatAnalyticsConsent')!=='granted')return;
const r=await fetch('/api/analytics/clarity-config');const c=await r.json();
if(!c.enabled||!/^[A-Za-z0-9]{6,20}$/.test(c.projectId||''))return;
const selectors=${JSON.stringify(MASKING_SELECTORS)};
const mask=()=>selectors.forEach((s)=>document.querySelectorAll(s).forEach((el)=>el.setAttribute('data-clarity-mask','true')));
mask();new MutationObserver(mask).observe(document.body,{childList:true,subtree:true});
window.clarity=window.clarity||function(){(window.clarity.q=window.clarity.q||[]).push(arguments)};
window.clarity('consentv2',{ad_Storage:'denied',analytics_Storage:'granted'});
const t=document.createElement('script');t.async=1;
t.src='https://www.clarity.ms/tag/'+c.projectId;
document.head.appendChild(t);
}catch{}})();`;
}
