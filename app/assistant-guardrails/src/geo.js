// Geo-fence routing stub. Gemini free tier is fenced out of the
// EEA/UK/Switzerland (plan decision): those users route to the prepaid
// fallback, and NO personal data may go to the fallback. Unknown
// geography fails closed to the fallback. No live model calls here —
// this only decides which provider a later adapter would use.

const FENCED = new Set([
  'AT','BE','BG','HR','CY','CZ','DK','EE','FI','FR','DE','GR','HU','IE','IT',
  'LV','LT','LU','MT','NL','PL','PT','RO','SK','SI','ES','SE', // EU27
  'IS','LI','NO', // EEA non-EU
  'GB','CH',      // UK + Switzerland
]);

// Exported read-only view: mutation attempts throw, internal set private.
export const EEA_UK_CH = Object.freeze({
  has: (c) => FENCED.has(c),
  get size() { return FENCED.size; },
  delete() { return false; },
  add() { return EEA_UK_CH; },
  clear() { return undefined; },
  [Symbol.iterator]: () => FENCED[Symbol.iterator](),
});

// Recognised geography; anything else is unknown and fails closed.
const KNOWN = new Set([...FENCED,
  'NG','GH','KE','ZA','EG','MA','US','CA','BR','IN','AE','SA','TR','JP','AU','NZ','SG','MX','AR','CO','ID','PH','VN','TH','MY','PK','BD','LK','NP','ET','TZ','UG','CI','CM','SN','AO','ZM','ZW','BW','MU','RW']);

const PII_PATTERNS = [
  /[\w.+-]+\s*(?:@|\(at\)|\[at\])\s*[\w-]+(?:\.[\w-]+)*/i,        // email incl. obfuscated / no-TLD
  /\b(password|pwd|otp|pin)\b\s*(is|:|=)?\s*\S+/i,                 // credential disclosure
];

function hasPhone(text) {
  // Digit runs with common separators; >=10 digits total counts as phone.
  for (const m of text.matchAll(/\+?\d[\d\s()./-]{7,}\d/g))
    if (m[0].replace(/\D/g, '').length >= 10) return true;
  return /\b\d{11}\b/.test(text);
}

export function containsPersonalData(text) {
  return typeof text === 'string' &&
    (PII_PATTERNS.some((re) => re.test(text)) || hasPhone(text));
}

// Redact personal data from text destined for the fallback provider.
export function redactPersonalData(text) {
  if (typeof text !== 'string') return text;
  return text
    .replace(/[\w.+-]+\s*(?:@|\(at\)|\[at\])\s*[\w-]+(?:\.[\w-]+)*/gi, '[redacted]')
    .replace(/\+?\d[\d\s()./-]{7,}\d/g, (m) => m.replace(/\D/g, '').length >= 10 ? '[redacted]' : m)
    .replace(/\b(password|pwd|otp|pin)\b\s*(is|:|=)?\s*\S+/gi, '[redacted]');
}

export function routeProvider({ countryCode, text = '', disabled = [] } = {}) {
  const cc = typeof countryCode === 'string' ? countryCode.trim().toUpperCase() : null;
  const disabledSet = new Set(Array.isArray(disabled) ? disabled.filter((d) => typeof d === 'string') : []);
  const fenced = !cc || !KNOWN.has(cc) || FENCED.has(cc);
  let provider = fenced ? 'deepseek_fallback' : 'gemini_free';
  let reason = fenced ? 'geo_fence' : 'primary_region';
  if (disabledSet.has(provider)) {
    const other = provider === 'gemini_free' ? 'deepseek_fallback' : 'gemini_free';
    if (fenced || disabledSet.has(other)) return { provider: null, reason: 'provider_unavailable' };
    provider = other; reason = 'primary_disabled_fallback';
  }
  if (provider === 'deepseek_fallback' && containsPersonalData(text))
    return { provider: null, reason: 'personal_data_to_fallback_blocked' };
  return { provider, reason, countryCode: cc };
}
