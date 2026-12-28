// Notification router and role based access control for the
// operations console. Peter corrected the channel rule on
// 21 December 2026: Slack is the only active push channel, and
// phone, smart watch, email, Telegram, and WhatsApp stay inactive
// unless Peter later orders otherwise. Sound is not a push
// channel and never global. Sound goes only to an individual user
// whose role based access assignment permits the alert section,
// so accounts users hear account notifications and likewise for
// every section. Quiet hours run from
// 23:00 to 06:00 West Africa Time for non blocking alerts only.
// Acknowledgement deadlines are fifteen minutes for board
// blocking alerts and two hours for degraded quality alerts.
// Recertification is monthly for non-owner grants. Peter
// corrected the access rule on 21 December 2026: the Owner,
// also called Master Admin, has unfettered access to everything,
// every view, and every audience view, and assigns what an
// admin sees and does. Owner access bypasses section and action
// permission checks, purpose and case reference gates, second
// approval gates, and audience view restrictions, while every
// owner view and action still writes an audit trail entry. Credentials live only in Secure Vault,
// so this module holds credential references, never values. Lock
// screen payloads carry no subscriber identity, slip code, or
// pick, and that rule is enforced by stripping, not by trust.
import { createHash } from 'node:crypto';

export const SEVERITIES = Object.freeze(['board_blocking',
  'money_or_account', 'data_corrupting', 'degraded_quality', 'cosmetic']);
export const CHANNELS = Object.freeze(['phone', 'smart_watch',
  'email', 'sound', 'slack', 'telegram', 'whatsapp']);
// Slack is the only active push channel. Sound is handled apart
// from push, per user and per section, further down.
export const ACTIVE_PUSH_CHANNELS = Object.freeze(['slack']);
export const INACTIVE_CHANNELS = Object.freeze(CHANNELS.filter(
  (channel) => channel !== 'slack' && channel !== 'sound'));
export const ACK_DEADLINE_MINUTES = Object.freeze({
  board_blocking: 15, money_or_account: 30, data_corrupting: 30,
  degraded_quality: 120, cosmetic: 1440,
});
// Severity routing. Every severity pushes to Slack only. Sound
// is added per eligible user for the alert section, never as a
// global channel in this table.
export const SEVERITY_ROUTES = Object.freeze({
  board_blocking: Object.freeze(['slack']),
  money_or_account: Object.freeze(['slack']),
  data_corrupting: Object.freeze(['slack']),
  degraded_quality: Object.freeze(['slack']),
  cosmetic: Object.freeze(['slack']),
});
export const QUIET_HOURS = Object.freeze({ startHour: 23, endHour: 6,
  timezone: 'Africa/Lagos', appliesTo: 'non_blocking_only' });

// Model Context Protocol tool registry. One narrow send scope per
// channel, consent and destination verification recorded, and a
// Secure Vault credential reference only. A channel with no
// verified destination or no credential reference is registered
// but not sendable, and the router names it instead of pretending.
export function defaultToolRegistry() {
  return Object.fromEntries(CHANNELS.map((channel) => [channel, {
    channel, tool: `notify_${channel}`, scope: `notify:${channel}:send`,
    consent: null, destinationVerified: false, destinationLabel: null,
    credentialRef: null,
    state: channel === 'slack' ? 'not_wired'
      : channel === 'sound' ? 'per_user_section_scoped' : 'inactive',
    active: channel === 'slack',
    note: channel === 'slack'
      ? 'Register destination and Secure Vault credential to wire Slack.'
      : channel === 'sound'
        ? 'Per user and per section under role based access control, never global.'
        : 'Inactive. Slack is the only active push channel unless Peter later orders otherwise.',
  }]));
}
// A credential reference is a plain vault token only, never
// caller prose, and a dot segment never rides inside it. The
// shape is rechecked on every delivery and state read, so a
// hand built registry cannot pass an unchecked reference to a
// tool.
const validVaultRef = (value) => typeof value === 'string'
  && /^vault:[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}$/.test(value)
  && !value.slice(6).split('/').some((segment) => segment === '.'
    || segment === '..');
// One guarded field reader. A refused read is named apart from
// an absent field, so a throwing getter can never rebuild as
// absence and revive what it hid.
const readField = (object, key) => {
  try { return { ok: true, value: object?.[key] }; }
  catch { return { ok: false, value: undefined }; }
};
// A primitive field that answers differently on a second read
// is refused by name, so an inconsistent getter can never pass
// validation with one value and take effect with another.
const readFieldStable = (object, key) => {
  const first = readField(object, key);
  if (!first.ok) return first;
  const second = readField(object, key);
  return second.ok && Object.is(first.value, second.value)
    ? first : { ok: false, value: undefined };
};
// A registry entry is rebuilt from known fields only, the same
// way stored rows rebuild. Consent, destination label and
// actor echo cleaned, the tool and scope are the canonical
// names, the credential reference must keep the vault shape,
// and a wired state with an invalid reference or an unverified
// destination downgrades by name, never sends.
const cleanRegistryEntry = (channel, entry) => {
  const fallback = defaultToolRegistry()[channel];
  if (!plainRow(entry)) return fallback;
  const consent = readField(entry, 'consent');
  const destination = readField(entry, 'destinationLabel');
  const verified = readField(entry, 'destinationVerified');
  const credential = readField(entry, 'credentialRef');
  const registeredBy = readField(entry, 'registeredBy');
  const state = readField(entry, 'state');
  const credentialRef = consent.ok && destination.ok && verified.ok
    && credential.ok && registeredBy.ok && state.ok
    && validVaultRef(credential.value) ? credential.value : null;
  const destinationVerified = verified.ok && verified.value === true;
  let cleanState = fallback.state;
  if (channel === 'slack') {
    cleanState = state.ok && state.value === 'wired'
      && destinationVerified && credentialRef ? 'wired'
      : consent.ok && boundedCleanText(consent.value, 128)
        && destination.ok && boundedCleanText(destination.value, 80)
        ? 'registered' : 'not_wired';
  }
  return { channel, tool: fallback.tool, scope: fallback.scope,
    consent: consent.ok ? boundedCleanText(consent.value, 128) : null,
    destinationVerified,
    destinationLabel: destination.ok
      ? boundedCleanText(destination.value, 80) : null,
    credentialRef, state: cleanState, active: channel === 'slack',
    note: fallback.note,
    registeredBy: registeredBy.ok
      ? boundedCleanText(registeredBy.value, 128) : null };
};
// The whole registry rebuilds channel by channel from known
// names, so hostile text in a hand built registry can never
// echo in state. A registry whose keys cannot be read at all
// reads as empty in state, while delivery still reads the one
// channel entry through the same rebuild.
const cleanRegistry = (registry) => {
  try { Object.keys(registry); } catch { return {}; }
  if (!plainRow(registry)) return {};
  return Object.fromEntries(CHANNELS.map((channel) => {
    const entry = readField(registry, channel);
    return [channel, entry.ok
      ? cleanRegistryEntry(channel, entry.value)
      : defaultToolRegistry()[channel]];
  }));
};
export function registerChannel(registry, input) {
  // Every argument field is read once through the guarded
  // reader, so a throwing getter refuses by name instead of
  // crashing before cleaning runs.
  const fields = {};
  for (const key of ['channel', 'consent', 'destinationLabel',
    'destinationVerified', 'credentialRef', 'actor']) {
    const read = readFieldStable(input, key);
    if (!read.ok) return { ok: false, error: 'registration_unreadable' };
    fields[key] = read.value;
  }
  const { channel, consent, destinationLabel, destinationVerified,
    credentialRef, actor } = fields;
  if (!CHANNELS.includes(channel)) return { ok: false, error: 'unknown_channel' };
  if (channel === 'sound') {
    return { ok: false, error: 'sound_is_per_user_section_scoped' };
  }
  if (channel !== 'slack') {
    return { ok: false, error: 'channel_inactive_slack_only' };
  }
  if (!plainRow(registry)) return { ok: false, error: 'registry_required' };
  if (!readField(registry, channel).ok) {
    return { ok: false, error: 'registry_unreadable' };
  }
  // Registration echo is cleaned through the one bounded helper,
  // so consent, destination label and actor can never carry
  // control, format or bidi text into the registry.
  const cleanConsent = boundedCleanText(consent, 128);
  const cleanDestination = boundedCleanText(destinationLabel, 80);
  if (!cleanConsent) return { ok: false, error: 'consent_required' };
  if (!cleanDestination) return { ok: false, error: 'destination_required' };
  if (credentialRef && !validVaultRef(credentialRef)) {
    return { ok: false, error: 'credential_must_be_vault_reference' };
  }
  const next = cleanRegistry(registry);
  next[channel] = { ...defaultToolRegistry()[channel],
    consent: cleanConsent, destinationLabel: cleanDestination,
    destinationVerified: destinationVerified === true,
    credentialRef: credentialRef || null,
    state: destinationVerified === true && credentialRef ? 'wired' : 'registered',
    registeredBy: boundedCleanText(actor, 128) };
  return { ok: true, registry: next };
}

const FORBIDDEN_PAYLOAD_KEYS = ['subscriber', 'subscriberId', 'userId',
  'email', 'phoneNumber', 'slipCode', 'code', 'pick', 'selection',
  'odds', 'identity'];
export function lockScreenPayload(alert) {
  // The payload is the stripping boundary, so the alert id is
  // the plain bounded token shape and the time is the exact ISO
  // shape the router writes. Anything else reads as null, never
  // caller text riding to a lock screen or a tool. Each field
  // is read through the guarded stable reader, so a throwing
  // or inconsistent getter can never crash the call or pass
  // validation with one value and echo another.
  const severity = readFieldStable(alert, 'severity');
  const id = readFieldStable(alert, 'id');
  const at = readFieldStable(alert, 'at');
  const safeSeverity = severity.ok && SEVERITIES.includes(severity.value)
    ? severity.value : null;
  const safe = { severity: safeSeverity,
    title: fixedAlertTitle(safeSeverity),
    summary: 'Open the operations console for detail.',
    alertId: id.ok && validAlertId(id.value) ? id.value : null,
    at: at.ok ? lockIsoAt(at.value) : null };
  for (const key of FORBIDDEN_PAYLOAD_KEYS) delete safe[key];
  return safe;
}
export function inQuietHours(now = Date.now()) {
  const hour = Number(new Intl.DateTimeFormat('en-GB',
    { timeZone: 'Africa/Lagos', hour: 'numeric', hour12: false }).format(new Date(now)));
  return hour >= QUIET_HOURS.startHour || hour < QUIET_HOURS.endHour;
}
const dedupeKey = (alert) => createHash('sha256')
  .update([alert.severity, alert.source, alert.section || '', alert.title]
    .join('|')).digest('hex').slice(0, 16);
// Incident identity and state change (lane 4546 slice 2). One
// alert per incident state change: deduplication keys on the
// incident identity plus the state change, so distinct incidents
// from one source never collapse into each other. Identity is a
// plain bounded token from the detector, never caller prose.
export const INCIDENT_STATE_CHANGES = Object.freeze(['opened', 'updated',
  'worsened', 'acknowledged', 'escalated', 'resolved', 'healed', 'drill']);
const OPENING_STATE_CHANGES = Object.freeze(['opened', 'updated', 'worsened']);
// Lifecycle notices after an opening. A drill notice is exempt by
// name, because a drill must be able to send on its own.
const LIFECYCLE_STATE_CHANGES = Object.freeze(['acknowledged',
  'escalated', 'resolved', 'healed']);
// Stored state comes back from disk, so a corrupt collection or
// row must read as absent, never crash routing. Rows are copied
// through a safe reader: a collection, element or field whose
// read throws drops that row or field, and honest rows beside
// it survive. The copy is deep plain data only, bounded in
// depth and by one total node and character budget across the
// whole copy, with object keys charged against the character
// budget like string values, so a shared reference structure
// cannot expand without bound through long keys either, and a
// hostile nested value such as a throwing
// toString or toJSON can never ride into a later path or into
// the persisted state. Functions, symbols and bigints drop.
const plainRow = (value) => Boolean(value) && typeof value === 'object'
  && !Array.isArray(value);
const DROP = Symbol('drop');
const deepPlainCopy = (value, depth = 0, seen = new Set(),
  budget = { nodes: 10000, chars: 50000 }) => {
  if (budget.nodes <= 0) return DROP;
  budget.nodes -= 1;
  if (value === null || typeof value === 'boolean') return value;
  if (typeof value === 'string') {
    const text = value.slice(0, 10000);
    if (text.length > budget.chars) return DROP;
    budget.chars -= text.length;
    return text;
  }
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  if (typeof value !== 'object' || depth > 8 || seen.has(value)) return DROP;
  seen.add(value);
  try {
    if (Array.isArray(value)) {
      const out = [];
      let keys;
      try { keys = Object.keys(value); } catch { return DROP; }
      for (const key of keys.slice(0, 1000)) {
        if (!/^\d+$/.test(key)) continue;
        let item;
        try { item = value[key]; } catch { continue; }
        const copy = deepPlainCopy(item, depth + 1, seen, budget);
        if (copy !== DROP) out.push(copy);
      }
      return out;
    }
    if (!plainRow(value)) return DROP;
    let keys;
    try { keys = Object.keys(value); } catch { return DROP; }
    const out = {};
    for (const key of keys.slice(0, 1000)) {
      if (key === '__proto__' || key === 'constructor'
        || key === 'prototype') continue;
      // Keys repeat on every copied path of a shared structure,
      // so each kept key is charged against the character
      // budget and a field past the budget drops by name.
      if (key.length > budget.chars) continue;
      budget.chars -= key.length;
      let item;
      try { item = value[key]; } catch { continue; }
      const copy = deepPlainCopy(item, depth + 1, seen, budget);
      if (copy !== DROP) out[key] = copy;
    }
    return out;
  } finally { seen.delete(value); }
};
const safeCopy = (row) => {
  const copy = plainRow(row) ? deepPlainCopy(row) : DROP;
  return copy === DROP ? null : copy;
};
// Rows handed back to a caller are copies, so freezing or
// editing a returned row can never freeze or rewrite the
// stored row the router still has to mutate.
const copyRow = (row) => safeCopy(row) || {};
// A tool result is read after the send through a guarded
// reader, so a throwing receiptId getter can never rewrite a
// delivered call as a dead letter and invite a second send.
const guardedReceiptId = (result) => {
  try {
    const value = plainScalar(result?.receiptId);
    // A receipt identity that cleaning would change is dropped
    // by name as null, never echoed in a changed shape.
    return typeof value === 'string'
      && boundedCleanText(value, 256) !== value ? null : value;
  } catch { return null; }
};
// The injected clock is read through one guarded reader, so a
// clock that throws or returns a finite time outside the real
// Date range can never crash construction or routing, and can
// never rewrite a delivered call as a dead letter when the
// receipt is stamped after the send. The bound keeps a week
// of headroom inside the Date range, so deadline and quiet
// release arithmetic on a kept time stays a real Date. A
// refused reading falls back to the sane time the caller
// names: the real clock at construction and routing, and the
// alert time on a receipt.
const MAX_DATE_MS = 8640000000000000;
const usableClockMs = (value) => typeof value === 'number'
  && Number.isFinite(value) && value >= 0
  && value <= MAX_DATE_MS - 7 * 86400000;
const guardedClockMs = (now, fallbackMs) => {
  try {
    const value = now();
    return usableClockMs(value) ? value : fallbackMs;
  } catch { return fallbackMs; }
};
// Echoed identity and error text is bounded and cleaned
// through one helper, so control, separator, format, bidi,
// default ignorable, variation selector and tag characters
// can never ride a recipient, a dead letter reason, a returned
// reason or an actor name into a rendered or terminal read
// report and spoof it. The class is the full default ignorable
// set with both separators, the blank joiner shapes and lone
// surrogates, so ill formed text never passes the unchanged
// check and truncation never splits a surrogate pair. A
// variation selector is stripped with the class, so an emoji
// carrying one reads in its plain
// presentation in echoed text, echo shaping only. Honest
// accented and emoji text otherwise passes unchanged. Caller
// text is bounded before cleaning, so a huge message costs
// work proportional to the bound, never to its whole length.
const ECHO_UNSAFE = /[\u0000-\u001f\u007f-\u009f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u2028\u2029\u202a-\u202e\u2060-\u206f\u2800\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffd]|[\u{1bca0}-\u{1bca3}\u{1d173}-\u{1d17a}\u{e0001}\u{e0020}-\u{e007f}\u{e0100}-\u{e01ef}]|[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/gu;
const boundedCleanText = (value, max) => (typeof value === 'string'
  ? value.slice(0, Math.max(max * 4, 256))
    .replace(ECHO_UNSAFE, '').slice(0, max)
    .replace(ECHO_UNSAFE, '') : null);
// Sound recipient identity is bounded plain text only. An
// object id, an overlong id, or an id carrying control, format
// or bidi characters hears no sound, never rides to the sound
// tool as a recipient.
const boundedRecipient = (user) => {
  for (const key of ['id', 'userId']) {
    let value;
    try { value = user?.[key]; } catch { continue; }
    if (typeof value === 'string' && value.length > 0
      && value.length <= 256
      && boundedCleanText(value, 256) === value) {
      return value;
    }
  }
  return null;
};
const safeGet = (object, key) => {
  try { return object?.[key]; } catch { return undefined; }
};
const plainScalar = (value) => (typeof value === 'string'
  ? value.slice(0, 256)
  : typeof value === 'number' && Number.isFinite(value) ? value : null);
const safeErrorText = (error) => {
  try {
    const message = error?.message;
    return boundedCleanText(typeof message === 'string'
      ? message : String(error), 80) ?? 'unknown_error';
  } catch { return 'unknown_error'; }
};
// One guarded row list reader for caller collections. Length
// and each element are read through a guarded reader, so a
// proxy whose length get throws reads as unreadable and an
// element getter that throws is named as a refused read.
// Eligibility reads the first 1000 present caller rows, the
// same named limit route already applies to its soundUsers
// copy.
const guardedRowListState = (value, limit = 1000) => {
  let length;
  try {
    if (!Array.isArray(value)) {
      return { rows: [], refused: false, unreadable: false };
    }
    length = value.length;
  } catch { return { rows: [], refused: true, unreadable: true }; }
  if (!Number.isSafeInteger(length) || length < 0) {
    return { rows: [], refused: true, unreadable: true };
  }
  // Present rows are read by index in doubling windows under
  // a named total hole scanning budget of sixteen times the
  // limit, and the scan stops at the limit, so a dense head
  // or a dense tail behind a sparse head inside the budget
  // fills from the first present rows and costs work
  // proportional to the limit plus the sparse head inside
  // the budget, never to the whole present size or the
  // claimed length. A refused present row counts toward
  // the present row limit, in the window scan and the
  // enumeration alike, and a window whose present reads
  // refuse does not end the scan while the limit is
  // unfilled and budget remains, so one refused element
  // before a dense tail still fills from early rows and a
  // dense all refused collection stops at the limit. Past
  // the budget the scan extends in small windows, capped at
  // sixty four times the limit, only while the last window
  // density shows the limit filling within a bounded
  // further scan. Only when the window scan ends with the
  // limit still unfilled are own present keys enumerated
  // instead, in ascending index order, so an honest row at
  // the end of a sparse claimed length is still found,
  // including a non-enumerable present row, without
  // scanning the claimed length index by index, and sparse
  // nested collections cost work near the limit scale per
  // scan. That enumeration is the remaining named bound:
  // there is no early break own key enumeration that also
  // sees non-enumerable rows, so its work is proportional
  // to the number of own present keys, it runs only after
  // the bounded window scan left the limit unfilled, and a
  // dense tail behind a sparse head past the budget pays
  // that enumeration bound. An inherited index row past
  // the first window is not read, in the window scan or
  // the enumeration, a named limit carried from the
  // earlier segment. A
  // refused element read, a refused length read above, and
  // a refused key enumeration are each named in the result,
  // apart from an absent row. When the window scan reads
  // every index the enumeration does not run, so a refused
  // enumeration is not named there: no enumeration was
  // attempted and every index row was read directly.
  const rows = [];
  let refused = false;
  let refusedCount = 0;
  const readIndex = (index, ownOnly = false) => {
    try {
      const present = ownOnly
        ? Object.prototype.hasOwnProperty.call(value, index)
        : index in value;
      if (!present) return false;
      rows.push(value[index]);
      return true;
    } catch { refused = true; refusedCount += 1; return true; }
  };
  const presentCount = () => rows.length + refusedCount;
  const scanBudget = limit * 16;
  let cursor = 0;
  let windowSize = limit * 8;
  let extension = 0;
  while (presentCount() < limit && cursor < length) {
    const inBudget = cursor < scanBudget;
    if (!inBudget && extension >= limit * 64) break;
    const windowEnd = Math.min(length, inBudget
      ? Math.min(cursor + windowSize, scanBudget)
      : cursor + limit * 8);
    if (!inBudget) extension += windowEnd - cursor;
    const remainingBefore = limit - presentCount();
    const segmentStart = Math.max(cursor, windowEnd - limit);
    let present = 0;
    let segmentPresent = 0;
    for (let index = cursor; index < windowEnd
      && presentCount() < limit; index += 1) {
      if (readIndex(index, index >= limit * 8)) {
        present += 1;
        if (index >= segmentStart) segmentPresent += 1;
      }
    }
    cursor = windowEnd;
    windowSize *= 2;
    if (presentCount() >= limit || cursor >= length) break;
    if (cursor < scanBudget) continue;
    const segmentScanned = windowEnd - segmentStart;
    if (!(present * 2 >= remainingBefore
      || segmentPresent * 8 >= segmentScanned)) break;
  }
  if (presentCount() < limit && cursor < length) {
    let keys;
    try { keys = Object.getOwnPropertyNames(value); }
    catch { refused = true; keys = []; }
    for (const key of keys) {
      if (presentCount() >= limit) break;
      if (!/^\d+$/.test(key)) continue;
      const index = Number(key);
      if (!Number.isSafeInteger(index) || String(index) !== key
        || index < cursor || index >= length) continue;
      readIndex(index);
    }
  }
  return { rows, refused, unreadable: false };
};
const guardedRowList = (value, limit = 1000) =>
  guardedRowListState(value, limit).rows;
const storedRows = (state, key) => {
  let value;
  try { value = state?.[key]; } catch { return []; }
  let keys;
  try {
    if (!Array.isArray(value)) return [];
    keys = Object.keys(value);
  } catch { return []; }
  const rows = [];
  for (const index of keys) {
    if (!/^\d+$/.test(index)) continue;
    let row;
    try { row = value[index]; } catch { continue; }
    const copy = safeCopy(row);
    if (copy) rows.push(copy);
  }
  return rows;
};
// A suppressed record keeps its first seen time only in the exact
// shape the router itself writes, so stored text can never ride
// back out of the state as a time.
// A lock screen time keeps the ISO shape with or without
// milliseconds, validated by exact round trip the way the
// stored time check validates, else null.
const lockIsoAt = (value) => {
  if (typeof value !== 'string'
    || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{3})?Z$/.test(value)) {
    return null;
  }
  const parsed = Date.parse(value);
  if (!Number.isFinite(parsed)) return null;
  // Exact round trip, so an invalid calendar date that parsing
  // would roll into the next month reads as null, never echoes.
  const iso = new Date(parsed).toISOString();
  return iso === value || iso.replace(/\.000Z$/, 'Z') === value
    ? value : null;
};
const storedIsoAt = (value) => (typeof value === 'string'
  && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(value)
  && Number.isFinite(Date.parse(value))
  && new Date(Date.parse(value)).toISOString() === value ? value : null);
const validIncidentId = (value) => typeof value === 'string'
  && /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(value);
// A stored alert id is the same plain bounded token shape. A
// stored row whose id carries control, format or bidi
// characters drops by name at rebuild, so the id can never
// echo in state or ride a lock screen payload to a tool.
const validAlertId = validIncidentId;
const incidentDedupeKey = (incidentId, stateChange) => createHash('sha256')
  .update(['incident', incidentId, stateChange].join('|'))
  .digest('hex').slice(0, 16);
// Alert titles are fixed server words by severity. A caller title or
// detail never reaches Slack, sound, a lock screen or the audit
// summary, so identity, a slip code or a pick cannot ride an alert.
export const ALERT_TITLES = Object.freeze({
  board_blocking: 'Board blocking alert',
  money_or_account: 'Money or account alert',
  data_corrupting: 'Data integrity alert',
  degraded_quality: 'Degraded quality alert',
  cosmetic: 'Cosmetic alert',
});
export const fixedAlertTitle = (severity) => (typeof severity === 'string'
  && Object.hasOwn(ALERT_TITLES, severity)
  ? ALERT_TITLES[severity] : 'Operations alert');
const safeSource = (source) => {
  // Only plain text is coerced, bounded before cleaning, so a
  // throwing toString or a huge source can never crash or slow
  // routing. Anything else reads as the default source.
  if (typeof source !== 'string') return 'operations';
  const value = source.slice(0, 256).trim().toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 48);
  return value || 'operations';
};
function quietReleaseAt(at) {
  // Next 06:00 West Africa Time. WAT is UTC plus one, no daylight shift.
  const wat = new Date(at + 3600000);
  const releaseWat = Date.UTC(wat.getUTCFullYear(), wat.getUTCMonth(),
    wat.getUTCDate(), 6, 0, 0);
  const release = releaseWat - 3600000;
  return release > at ? release : release + 86400000;
}
// Section aliases in ordinary words. An accounts notification is
// the users section in the permission catalogue.
export const SECTION_ALIASES = Object.freeze({
  account: 'users', accounts: 'users', stepup: 'access',
  trinity: 'agents', analytics: 'vendors',
});
export const canonicalSection = (section) => (typeof section === 'string'
  ? (Object.hasOwn(SECTION_ALIASES, section)
    ? SECTION_ALIASES[section] : section)
  : null);
// Only a known section name is stored on an alert or a suppressed
// record. Caller text that names no section reads as null, so it
// can never ride a record the router keeps. A section that is not
// plain text reads as null too, never coerced, so a hostile object
// cannot crash routing through its string conversion.
const knownSection = (section) => {
  const canonical = canonicalSection(section);
  return SECTIONS.includes(canonical) ? canonical : null;
};
// Stored alerts and quiet rows are rebuilt from known fields
// with plain type checks, the way suppressed rows already
// rebuild, so no stored field shape can crash a later path.
// A row whose severity or release time cannot be read as the
// plain value the router writes drops, and honest rows beside
// it survive unchanged in every field that matters.
// Stored sound users are rebuilt from known eligibility fields
// only, so a stored identity or arbitrary field can never echo
// in state. Identity fields keep only the bounded clean shape
// the recipient check accepts, role keeps only a known role,
// grants keep only known permissions with plain date shapes,
// and sound sections keep only known section names. A refused
// read drops the user, and the stored grants and sections
// limit is the first 1000 of each, named here so the loss past
// that limit is stated, never silent.
const storedSoundUser = (user) => {
  if (!plainRow(user)) return null;
  // A refused field read drops the user by name. It never
  // rebuilds as absence, because absence would revive sound
  // the refusal hid: no expiry, not revoked, unmuted, or all
  // sections. The owner skips the grants read whole, the way
  // the permission check bypasses grants for the owner, so a
  // hostile grants shape can never mute the owner.
  const identity = (key) => {
    const read = readField(user, key);
    if (!read.ok) return { refused: true, value: null };
    const value = read.value;
    return { refused: false,
      value: typeof value === 'string' && value.length > 0
        && value.length <= 256
        && boundedCleanText(value, 256) === value ? value : null };
  };
  const id = identity('id');
  const userId = identity('userId');
  if (id.refused || userId.refused) return null;
  const role = readField(user, 'role');
  if (!role.ok) return null;
  const knownRole = typeof role.value === 'string'
    && Object.hasOwn(ROLE_PERMISSIONS, role.value) ? role.value : null;
  let grants = [];
  const grantsRead = readField(user, 'grants');
  if (!grantsRead.ok) return null;
  if (knownRole !== OWNER_ROLE) {
    if (grantsRead.value !== undefined && grantsRead.value !== null) {
      if (!Array.isArray(grantsRead.value)) return null;
      // The named stored limit is the first 1000 grants, the
      // same limit eligibility applies to caller rows, so an
      // honest grant past the old 100 slice survives.
      const grantState = guardedRowListState(grantsRead.value, 1000);
      if (grantState.refused || grantState.unreadable) return null;
      for (const grant of grantState.rows.filter(plainRow)) {
        const permission = readFieldStable(grant, 'permission');
        if (!permission.ok) return null;
        if (!PERMISSION_CATALOGUE.includes(permission.value)
          && !SPECIAL_PERMISSIONS.includes(permission.value)) continue;
        const row = { permission: permission.value };
        let dropGrant = false;
        for (const key of ['revokedAt', 'expiresAt', 'suspendedAt',
          'recertifyBy', 'recertifiedAt']) {
          const read = readFieldStable(grant, key);
          if (!read.ok) return null;
          // A date field present in any other shape drops the
          // grant, never reads as no expiry or not revoked.
          if (read.value !== undefined && read.value !== null
            && !storedIsoAt(read.value)) { dropGrant = true; break; }
          row[key] = storedIsoAt(read.value);
        }
        if (!dropGrant) grants.push(row);
      }
    }
  }
  const soundEnabled = readField(user, 'soundEnabled');
  if (!soundEnabled.ok) return null;
  const sectionsRead = readField(user, 'soundSections');
  if (!sectionsRead.ok) return null;
  let soundSections = null;
  if (sectionsRead.value !== undefined && sectionsRead.value !== null) {
    if (!Array.isArray(sectionsRead.value)) {
      // A present sections value in any other shape reads as
      // no sections, never as all sections.
      soundSections = [];
    } else {
      // The named stored limit is the first 1000 sections, so
      // an honest section past the old 100 slice survives. A
      // refused section element drops the user by name.
      const sectionState = guardedRowListState(sectionsRead.value, 1000);
      if (sectionState.refused || sectionState.unreadable) return null;
      soundSections = sectionState.rows.map(canonicalSection)
        .filter((name) => SECTIONS.includes(name));
    }
  }
  return { id: id.value, userId: userId.value, role: knownRole, grants,
    // A present mute value in any shape other than boolean
    // true or absent stays muted, never rebuilds as sound on.
    soundEnabled: soundEnabled.value === true
      || soundEnabled.value === undefined
      || soundEnabled.value === null,
    soundSections };
};
const boundedCount = (value, fallback) => (Number.isSafeInteger(value)
  && value >= fallback ? Math.min(value, 1000000000) : fallback);
const CLOCK_SKEW_MS = 300000;
const storedAlert = (row, referenceMs) => {
  if (!validAlertId(row.id) || !SEVERITIES.includes(row.severity)) return null;
  const atRaw = storedIsoAt(row.at);
  const atMs = atRaw ? Date.parse(atRaw) : null;
  const saneMs = (value) => typeof value === 'number'
    && Number.isFinite(value) && value >= 0
    && value <= referenceMs + CLOCK_SKEW_MS;
  // A created time far in the future or outside the real Date
  // range is corrupt: it must never crash the deadline rebuild
  // or suppress a fresh delivery through deduplication. Fall
  // back to a sane stored at time, else drop the row. Honest
  // rows beside it survive.
  let createdMs;
  if (saneMs(row.createdMs)) createdMs = row.createdMs;
  else if (typeof row.createdMs === 'number'
    && Number.isFinite(row.createdMs)
    && row.createdMs > referenceMs + CLOCK_SKEW_MS) return null;
  else if (atMs !== null && saneMs(atMs)) createdMs = atMs;
  else if (row.createdMs === undefined || row.createdMs === null) {
    createdMs = atMs !== null && saneMs(atMs) ? atMs : referenceMs;
  } else return null;
  const at = atMs !== null && saneMs(atMs) ? atRaw
    : new Date(createdMs).toISOString();
  const saneIso = (value) => {
    const iso = storedIsoAt(value);
    return iso && Date.parse(iso) <= referenceMs + CLOCK_SKEW_MS
      ? iso : null;
  };
  const deadlineRaw = storedIsoAt(row.ackDeadlineAt);
  const deadlineMs = deadlineRaw ? Date.parse(deadlineRaw) : null;
  const ackDeadlineAt = deadlineMs !== null
    && deadlineMs <= referenceMs
      + ACK_DEADLINE_MINUTES[row.severity] * 60000 + CLOCK_SKEW_MS
    ? deadlineRaw
    : new Date(createdMs
      + ACK_DEADLINE_MINUTES[row.severity] * 60000).toISOString();
  const alert = { id: row.id, severity: row.severity,
    source: safeSource(typeof row.source === 'string' ? row.source : null),
    title: fixedAlertTitle(row.severity), detail: null,
    at, createdMs,
    dedupeKey: validIncidentId(row.dedupeKey) ? row.dedupeKey : null,
    occurrences: boundedCount(row.occurrences, 1),
    section: knownSection(row.section),
    incidentId: validIncidentId(row.incidentId) ? row.incidentId : null,
    stateChange: INCIDENT_STATE_CHANGES.includes(row.stateChange)
      ? row.stateChange : null,
    firstSeenAt: saneIso(row.firstSeenAt),
    lastSeenAt: saneIso(row.lastSeenAt),
    soundUsers: guardedRowList(row.soundUsers, 1000)
      .map(storedSoundUser).filter(Boolean),
    acknowledgedAt: saneIso(row.acknowledgedAt),
    acknowledgedBy: boundedCleanText(row.acknowledgedBy, 128),
    ackDeadlineAt,
    escalations: boundedCount(row.escalations, 0) };
  if ('quietReleaseAt' in row) {
    alert.quietReleaseAt = saneIso(row.quietReleaseAt);
  }
  return alert;
};
const storedQuietRow = (row) => {
  const releaseAt = storedIsoAt(row.releaseAt);
  return validAlertId(row.alertId) && releaseAt
    ? { alertId: row.alertId, releaseAt } : null;
};
// Sound eligibility for one individual user and one section. The
// user must hold view permission for that section through role
// or a live grant, must not have muted sound, and, where the user
// named sound sections, the alert section must be among them.
// No section or no named user means no sound, never global sound.
export function soundEligibleUsers(section, users = [], now = Date.now()) {
  const canonical = canonicalSection(section);
  if (!canonical || !SECTIONS.includes(canonical)) return [];
  // Every eligibility field is read through a guarded reader,
  // so a throwing getter drops only that user and never loses
  // the honest users beside it. A refused read is not an
  // absent field: the user hears no sound.
  return guardedRowList(users).filter((user) => {
    try {
      if (!boundedRecipient(user)) return false;
      const soundEnabled = readField(user, 'soundEnabled');
      // Only boolean true or an absent value is unmuted. A
      // present mute value in any other shape stays muted.
      if (!soundEnabled.ok || !(soundEnabled.value === true
        || soundEnabled.value === undefined
        || soundEnabled.value === null)) return false;
      const soundSections = readField(user, 'soundSections');
      if (!soundSections.ok) return false;
      if (soundSections.value !== undefined
        && soundSections.value !== null) {
        if (!Array.isArray(soundSections.value)) return false;
        const sectionState = guardedRowListState(soundSections.value, 1000);
        if (sectionState.refused || sectionState.unreadable) return false;
        if (!sectionState.rows.map(canonicalSection)
          .includes(canonical)) return false;
      }
      const role = readField(user, 'role');
      if (!role.ok) return false;
      const grants = readField(user, 'grants');
      if (!grants.ok) return false;
      // The owner is unfettered, so the grants contents
      // pre-read skips the owner the way the permission check
      // does. A hostile grants element can never mute the
      // owner, while a refused grants field still drops.
      if (role.value === OWNER_ROLE) return true;
      // A grants collection that cannot be read whole drops
      // the user, never reads as no grants beside a role pass.
      // Length is read through the same guarded path, and a
      // refused element inside the first 1000 present rows
      // drops the user by name.
      if (grants.value !== undefined && grants.value !== null) {
        if (!Array.isArray(grants.value)) return false;
        const grantState = guardedRowListState(grants.value, 1000);
        if (grantState.refused || grantState.unreadable) return false;
        for (const grant of grantState.rows.filter(plainRow)) {
          for (const key of ['permission', 'revokedAt', 'expiresAt',
            'suspendedAt', 'recertifyBy', 'recertifiedAt']) {
            if (!readFieldStable(grant, key).ok) return false;
          }
        }
      }
      return checkPermission({ role: role.value,
        grants: grants.value || [],
        section: canonical, action: 'view', now }).ok;
    } catch { return false; }
  });
}

// The router. Sending goes through injected Model Context
// Protocol tool callers, one per channel, so tests inject fakes
// and production injects real tools with Secure Vault credentials.
// Every attempt writes a receipt or a dead letter record, and the
// caller writes the audit trail entry from the returned record.
export function createNotificationRouter(input = {}) {
  // Constructor fields are read once through the guarded
  // reader, so a throwing getter falls back by name instead
  // of crashing construction.
  const readInput = (key, fallback) => {
    const read = readField(input, key);
    return read.ok && read.value !== undefined ? read.value : fallback;
  };
  const registry = readInput('registry', defaultToolRegistry());
  const tools = readInput('tools', {});
  const now = readInput('now', () => Date.now());
  const initialState = readInput('initialState', null);
  const referenceMs = guardedClockMs(now, Date.now());
  // A receipt is stamped after the send through the guarded
  // clock reader, falling back to the alert time, so a hostile
  // clock shape can never rewrite a delivered call as a dead
  // letter and invite a second send.
  const receiptAt = (alert) => new Date(guardedClockMs(now,
    usableClockMs(alert.createdMs) ? alert.createdMs : Date.now()))
    .toISOString();
  const alerts = new Map(storedRows(initialState, 'alerts')
    .map((row) => storedAlert(row, referenceMs)).filter(Boolean)
    .map((a) => [a.id, a]));
  const receipts = storedRows(initialState, 'receipts');
  const deadLetters = storedRows(initialState, 'deadLetters');
  const quietQueue = storedRows(initialState, 'quietQueue')
    .map(storedQuietRow).filter(Boolean);
  // A stored row a caller somehow froze is swapped for a plain
  // copy before the router mutates it, never a crash.
  const mutableAlert = (alert) => {
    if (alert && !Object.isExtensible(alert)) {
      const copy = copyRow(alert);
      if (copy.id) { alerts.set(copy.id, copy); return copy; }
      return alert;
    }
    return alert;
  };
  // Suppressed records are rebuilt from known fields only, so a
  // stored row cannot echo caller text back out of the state.
  const suppressedEvents = [];
  for (const row of storedRows(initialState, 'suppressedEvents')
    .map((row) => ({
      incidentId: validIncidentId(row.incidentId) ? row.incidentId : null,
      stateChange: INCIDENT_STATE_CHANGES.includes(row.stateChange)
        ? row.stateChange : null,
      source: safeSource(row.source),
      section: knownSection(row.section),
      reason: row.reason === 'no_delivered_or_dead_lettered_opening'
        ? row.reason : 'suppressed',
      at: storedIsoAt(row.at),
      count: Number.isSafeInteger(row.count) && row.count > 0
        ? Math.min(row.count, 1000000000) : 1,
    }))) {
    const existing = suppressedEvents.find((kept) =>
      kept.incidentId === row.incidentId
      && kept.stateChange === row.stateChange
      && kept.reason === row.reason);
    if (existing) {
      existing.count = Math.min(existing.count + row.count, 1000000000);
    } else suppressedEvents.push(row);
  }
  // Seed only from bounded safe integer suffixes, so a corrupt
  // huge stored id can never make the next minted id collide
  // with and overwrite a stored alert.
  let seq = [...alerts.keys()].reduce((max, id) => {
    const match = /^alert-(\d{1,15})$/.exec(id);
    const value = match ? Number(match[1]) : 0;
    return Number.isSafeInteger(value) && value <= 1000000000
      ? Math.max(max, value) : max;
  }, 0);
  async function route(input) {
    // Route fields are read through the guarded stable reader,
    // so a throwing or inconsistent getter refuses or falls
    // back by name instead of crashing routing.
    const fields = {};
    for (const key of ['severity', 'source', 'section', 'soundUsers',
      'force', 'existingAlert', 'incidentId', 'stateChange']) {
      const read = ['soundUsers', 'existingAlert'].includes(key)
        ? readField(input, key) : readFieldStable(input, key);
      fields[key] = read.ok ? read.value : undefined;
    }
    const severity = fields.severity;
    const section = fields.section === undefined ? null : fields.section;
    const soundUsers = fields.soundUsers === undefined
      ? [] : fields.soundUsers;
    const force = Boolean(fields.force);
    const existingAlert = fields.existingAlert === undefined
      ? null : fields.existingAlert;
    const incidentId = fields.incidentId === undefined
      ? null : fields.incidentId;
    const stateChange = fields.stateChange === undefined
      ? 'opened' : fields.stateChange;
    const title = fixedAlertTitle(severity);
    const source = safeSource(fields.source);
    if (!SEVERITIES.includes(severity)) return { ok: false, error: 'unknown_severity' };
    if (incidentId !== null && !validIncidentId(incidentId)) {
      return { ok: false, error: 'invalid_incident_identity' };
    }
    if (!INCIDENT_STATE_CHANGES.includes(stateChange)) {
      return { ok: false, error: 'unknown_state_change' };
    }
    const at = guardedClockMs(now, Date.now());
    const canonical = knownSection(section);
    // A lifecycle notice routes only where an opening alert for
    // the same incident was delivered or dead-lettered by name.
    // Every opening state alert counts, so a quiet held opened
    // alert never hides a delivered worsened alert. A caller
    // supplied existingAlert earns no exemption: only a stored
    // opening alert with a receipt or dead letter opens the way.
    // Otherwise nothing sends and the reason is recorded once
    // with a rising count, so a lifecycle notice can never invent
    // an incident and a repeating detector cannot grow the store.
    if (LIFECYCLE_STATE_CHANGES.includes(stateChange)) {
      const routedIds = new Set([...receipts, ...deadLetters]
        .map((row) => row.alertId)
        .filter((id) => typeof id === 'string'));
      const openingRouted = Boolean(incidentId)
        && [...alerts.values()].some((a) => a.incidentId === incidentId
          && OPENING_STATE_CHANGES.includes(a.stateChange)
          && routedIds.has(a.id));
      if (!openingRouted) {
        const reason = 'no_delivered_or_dead_lettered_opening';
        let suppressed = suppressedEvents.find((row) =>
          row.incidentId === incidentId
          && row.stateChange === stateChange && row.reason === reason);
        if (suppressed && !Object.isExtensible(suppressed)) {
          suppressed = copyRow(suppressed);
          suppressedEvents[suppressedEvents.findIndex((row) =>
            row.incidentId === incidentId
            && row.stateChange === stateChange
            && row.reason === reason)] = suppressed;
        }
        if (suppressed) {
          suppressed.count = Math.min(suppressed.count + 1, 1000000000);
          suppressed.lastSeenAt = new Date(at).toISOString();
        } else {
          suppressed = { incidentId, stateChange, source,
            section: canonical, reason,
            at: new Date(at).toISOString(), count: 1,
            lastSeenAt: new Date(at).toISOString() };
          suppressedEvents.push(suppressed);
        }
        return { ok: true, delivered: false, state: 'suppressed_no_opening',
          deduplicated: false, alert: null, receipts: [],
          suppressed: copyRow(suppressed) };
      }
    }
    const key = incidentId ? incidentDedupeKey(incidentId, stateChange)
      : dedupeKey({ severity, source, section: canonical, title });
    let existing = [...alerts.values()].find((a) => a.dedupeKey === key
      && !a.acknowledgedAt && a.createdMs <= at + CLOCK_SKEW_MS
      && at - a.createdMs < 3600000);
    if (existing) {
      existing = mutableAlert(existing);
      existing.occurrences += 1;
      existing.lastSeenAt = new Date(at).toISOString();
      return { ok: true, delivered: false, state: 'deduplicated', deduplicated: true, alert: copyRow(existing), receipts: [] };
    }
    // Only the exact stored alert object can be delivered again
    // by reference. A caller built object with a borrowed id is
    // not a stored alert and earns nothing. An id that cannot be
    // read reads as no stored alert, never a crash.
    let existingId = null;
    try { existingId = existingAlert?.id; } catch { existingId = null; }
    if (existingId && alerts.get(existingId) === existingAlert) {
      const stored = mutableAlert(existingAlert);
      stored.quietReleaseAt = null;
      return deliver(stored, at, false);
    }
    do { seq += 1; } while (alerts.has(`alert-${seq}`));
    const alert = { id: `alert-${seq}`, severity, source,
      title, detail: null,
      at: new Date(at).toISOString(), createdMs: at, dedupeKey: key,
      occurrences: 1, section: canonical || null,
      incidentId, stateChange,
      firstSeenAt: new Date(at).toISOString(),
      lastSeenAt: new Date(at).toISOString(),
      soundUsers: guardedRowList(soundUsers, 1000)
        .map(storedSoundUser).filter(Boolean),
      acknowledgedAt: null, acknowledgedBy: null,
      ackDeadlineAt: new Date(at + ACK_DEADLINE_MINUTES[severity] * 60000).toISOString(),
      escalations: 0 };
    alerts.set(alert.id, alert);
    return deliver(alert, at, !force && severity !== 'board_blocking'
      && inQuietHours(at));
  }
  async function deliver(alert, at, quiet) {
    alert = mutableAlert(alert);
    const severity = alert.severity;
    if (quiet) {
      alert.quietReleaseAt = new Date(quietReleaseAt(at)).toISOString();
      quietQueue.push({ alertId: alert.id, releaseAt: alert.quietReleaseAt });
    }
    // Slack only, even if a caller injected tools or a hand built
    // registry for another channel. Inactive channels are never
    // called, so a stale wiring cannot resurrect them.
    const channels = quiet ? [] : SEVERITY_ROUTES[severity]
      .filter((channel) => ACTIVE_PUSH_CHANNELS.includes(channel));
    const sent = [];
    for (const channel of channels) {
      const entryRead = readField(registry, channel);
      const entry = entryRead.ok
        ? cleanRegistryEntry(channel, entryRead.value) : null;
      const payload = lockScreenPayload(alert);
      if (!entry || entry.state !== 'wired' || typeof safeGet(tools, channel) !== 'function') {
        const dead = { alertId: alert.id, channel, at: alert.at,
          reason: !entry || entry.state !== 'wired' ? 'channel_not_wired' : 'tool_not_injected',
          payload };
        deadLetters.push(dead); sent.push({ channel, state: 'dead_letter', reason: dead.reason });
        continue;
      }
      try {
        const result = await safeGet(tools, channel)({ tool: entry.tool, scope: entry.scope,
          credentialRef: entry.credentialRef, payload });
        const receipt = { alertId: alert.id, channel, at: receiptAt(alert),
          receiptId: guardedReceiptId(result), state: 'delivered' };
        receipts.push(receipt); sent.push({ channel, state: 'delivered', receiptId: receipt.receiptId });
      } catch (error) {
        const dead = { alertId: alert.id, channel, at: alert.at,
          reason: `tool_failed:${safeErrorText(error)}`, payload };
        deadLetters.push(dead); sent.push({ channel, state: 'dead_letter', reason: dead.reason });
      }
    }
    // Sound, per individual user and per section only. Quiet
    // hours hold sound with the non blocking alert. A user with
    // no permission for this section hears nothing.
    if (!quiet) {
      for (const user of soundEligibleUsers(alert.section, alert.soundUsers, at)) {
        const recipient = boundedRecipient(user);
        const payload = { ...lockScreenPayload(alert), section: alert.section };
        if (typeof safeGet(tools, 'sound') !== 'function') {
          const dead = { alertId: alert.id, channel: 'sound', recipient,
            section: alert.section, at: alert.at,
            reason: 'tool_not_injected', payload };
          deadLetters.push(dead);
          sent.push({ channel: 'sound', recipient, section: alert.section,
            state: 'dead_letter', reason: dead.reason });
          continue;
        }
        try {
          const result = await safeGet(tools, 'sound')({ tool: 'notify_sound',
            scope: 'notify:sound:send', recipient, section: alert.section,
            payload });
          const receipt = { alertId: alert.id, channel: 'sound', recipient,
            section: alert.section, at: receiptAt(alert),
            receiptId: guardedReceiptId(result), state: 'delivered' };
          receipts.push(receipt);
          sent.push({ channel: 'sound', recipient, section: alert.section,
            state: 'delivered', receiptId: receipt.receiptId });
        } catch (error) {
          const dead = { alertId: alert.id, channel: 'sound', recipient,
            section: alert.section, at: alert.at,
            reason: `tool_failed:${safeErrorText(error)}`,
            payload };
          deadLetters.push(dead);
          sent.push({ channel: 'sound', recipient, section: alert.section,
            state: 'dead_letter', reason: dead.reason });
        }
      }
    }
    const delivered = sent.some((r) => r.state === 'delivered');
    return { ok: true, delivered, state: quiet ? 'quiet_hours_held'
      : delivered ? 'delivered' : 'dead_letter',
      deadLetterReasons: sent.filter((r) => r.state === 'dead_letter')
        .map((r) => r.reason),
      deduplicated: false, quietHoursHeld: quiet, alert: copyRow(alert),
      receipts: sent };
  }
  async function releaseQuietQueue() {
    const at = guardedClockMs(now, Date.now());
    const due = quietQueue.filter((q) => Date.parse(q.releaseAt) <= at);
    const released = [];
    for (const item of due) {
      const alert = alerts.get(item.alertId);
      quietQueue.splice(quietQueue.indexOf(item), 1);
      if (!alert || alert.acknowledgedAt) continue;
      await deliver(alert, at, false);
      released.push(alert.id);
    }
    return { ok: true, released, queued: quietQueue.length };
  }
  function acknowledge(id, actor) {
    let alert = alerts.get(id);
    if (!alert) return { ok: false, error: 'alert_not_found' };
    alert = mutableAlert(alert);
    alert.acknowledgedAt = new Date(guardedClockMs(now, Date.now())).toISOString();
    alert.acknowledgedBy = boundedCleanText(actor, 128);
    return { ok: true, alert: copyRow(alert) };
  }
  // Escalation sweep. An unacknowledged alert past its deadline
  // escalates once per sweep to Slack, with sound only to the
  // same section scoped users, and acknowledgement stops
  // escalation for good. Inactive channels are never called.
  async function escalateOverdue() {
    const at = guardedClockMs(now, Date.now());
    const escalated = []; const deadLettered = []; const held = [];
    for (let alert of alerts.values()) {
      if (alert.acknowledgedAt || Date.parse(alert.ackDeadlineAt) > at) continue;
      alert = mutableAlert(alert);
      // Quiet hours hold escalation exactly like first delivery for
      // non board blocking severities, sound included.
      if (alert.severity !== 'board_blocking' && inQuietHours(at)) {
        held.push(alert.id); continue;
      }
      alert.escalations += 1;
      alert.ackDeadlineAt = new Date(at + ACK_DEADLINE_MINUTES[alert.severity] * 60000).toISOString();
      let delivered = false; let dead = false;
      for (const channel of SEVERITY_ROUTES.board_blocking
        .filter((name) => ACTIVE_PUSH_CHANNELS.includes(name))) {
        const entryRead = readField(registry, channel);
        const entry = entryRead.ok
          ? cleanRegistryEntry(channel, entryRead.value) : null;
        if (!entry || entry.state !== 'wired' || typeof safeGet(tools, channel) !== 'function') {
          deadLetters.push({ alertId: alert.id, channel,
            at: new Date(at).toISOString(), escalation: alert.escalations,
            reason: !entry || entry.state !== 'wired' ? 'channel_not_wired' : 'tool_not_injected',
            payload: lockScreenPayload(alert) }); dead = true; continue;
        }
        try {
          const result = await safeGet(tools, channel)({ tool: entry.tool, scope: entry.scope,
            credentialRef: entry.credentialRef, payload: lockScreenPayload(alert),
            escalation: alert.escalations });
          receipts.push({ alertId: alert.id, channel, at: receiptAt(alert),
            receiptId: guardedReceiptId(result), state: 'escalated' });
          delivered = true;
        } catch { deadLetters.push({ alertId: alert.id, channel,
          at: new Date(at).toISOString(), reason: 'escalation_tool_failed',
          payload: lockScreenPayload(alert) }); dead = true; }
      }
      for (const user of soundEligibleUsers(alert.section,
        alert.soundUsers || [], at)) {
        const recipient = boundedRecipient(user);
        if (typeof safeGet(tools, 'sound') !== 'function') {
          deadLetters.push({ alertId: alert.id, channel: 'sound', recipient,
            section: alert.section, at: new Date(at).toISOString(),
            escalation: alert.escalations, reason: 'tool_not_injected',
            payload: lockScreenPayload(alert) }); dead = true; continue;
        }
        try {
          const result = await safeGet(tools, 'sound')({ tool: 'notify_sound',
            scope: 'notify:sound:send', recipient,
            section: alert.section,
            payload: { ...lockScreenPayload(alert), section: alert.section },
            escalation: alert.escalations });
          receipts.push({ alertId: alert.id, channel: 'sound', recipient,
            section: alert.section, at: receiptAt(alert),
            receiptId: guardedReceiptId(result), state: 'escalated' });
          delivered = true;
        } catch { deadLetters.push({ alertId: alert.id, channel: 'sound',
          recipient, section: alert.section,
          at: new Date(at).toISOString(), reason: 'escalation_tool_failed',
          payload: lockScreenPayload(alert) }); dead = true; }
      }
      if (delivered) escalated.push(alert.id);
      if (dead) deadLettered.push(alert.id);
    }
    return { ok: true, delivered: escalated.length > 0, escalated, deadLettered, held };
  }
  return { route, acknowledge, escalateOverdue, releaseQuietQueue,
    state: () => ({ alerts: [...alerts.values()].map(copyRow),
      receipts: receipts.map(copyRow),
      deadLetters: deadLetters.map(copyRow),
      quietQueue: quietQueue.map(copyRow),
      suppressedEvents: suppressedEvents.map(copyRow),
      registry: cleanRegistry(registry) }) };
}

// Role based access control for every dashboard section and
// action. Sections mirror the dashboard screens. Permissions are
// section plus action. Roles are composed by job task, so a
// support role never inherits payment powers by rank alone.
export const SECTIONS = Object.freeze(['overview', 'operations',
  'agents', 'evaluations', 'notifications', 'access', 'users', 'entitlements',
  'payments', 'board', 'challenge', 'codehub', 'support', 'costs',
  'kill', 'audit', 'vendors', 'flags', 'abuse', 'harm',
  'announcements', 'milestones']);
export const ACTIONS = Object.freeze(['view', 'operate', 'administer', 'export']);
export const PERMISSION_CATALOGUE = Object.freeze(SECTIONS.flatMap(
  (section) => ACTIONS.map((action) => `${section}:${action}`)));
const perms = (sections, actions) => sections.flatMap(
  (s) => actions.map((a) => `${s}:${a}`));
export const ROLE_PERMISSIONS = Object.freeze({
  viewer: Object.freeze(perms(['overview', 'operations', 'evaluations',
    'notifications', 'board', 'vendors', 'milestones'], ['view'])),
  support: Object.freeze([...perms(['overview', 'support', 'users',
    'notifications'], ['view']), 'support:operate']),
  operator: Object.freeze([...perms(['overview', 'operations', 'agents',
    'evaluations', 'notifications', 'board', 'challenge', 'codehub',
    'support', 'vendors', 'flags', 'abuse', 'harm', 'announcements',
    'kill', 'users', 'milestones'], ['view']),
    ...perms(['operations', 'agents', 'evaluations', 'notifications', 'board',
      'challenge', 'codehub', 'support', 'abuse', 'harm', 'users',
      'milestones'], ['operate'])]),
  // Admin default assignment is masked account and operations
  // work. The owner assigns payments, support approval, access
  // administration, export, Trinity and Analytics through grants
  // with automatic expiry and recertification.
  admin: Object.freeze([...perms(['overview', 'operations', 'agents',
    'evaluations', 'notifications', 'board', 'challenge', 'codehub',
    'support', 'vendors', 'flags', 'abuse', 'harm', 'announcements',
    'kill', 'costs', 'users', 'entitlements', 'audit',
    'milestones'], ['view']),
    ...perms(['operations', 'agents', 'evaluations', 'notifications', 'board',
      'challenge', 'codehub', 'support', 'abuse', 'harm', 'announcements',
      'users', 'entitlements', 'milestones'], ['operate']),
    // Default admin assignment is masked account operations only.
    // Payments, access administration, export, support approval,
    // Trinity and Analytics stay owner assigned, never automatic.
    // Identity stays masked on the server for every non-owner.
    ...perms(['operations', 'agents', 'evaluations', 'notifications',
      'challenge', 'codehub', 'flags', 'abuse', 'harm', 'announcements',
      'kill', 'costs', 'users', 'entitlements'], ['administer']),
    'access:view']),
  owner: Object.freeze([...PERMISSION_CATALOGUE]),
});
export const SPECIAL_PERMISSIONS = Object.freeze([
  'trinity.allowance.read', 'trinity.chat-route.write',
  'trinity.token-pass-tier.write', 'trinity.model-pin.write',
  'analytics.umami.read', 'analytics.clarity.read',
  'analytics.clarity.configure',
]);
export const OWNER_ROLE = 'owner';
export const isOwner = (role) => role === OWNER_ROLE;
// Separation of duties. The actor who requests an export, a role
// grant, or an elevation can never be its approver, and money
// administration never combines with audit administration in one
// grant, so one compromised account cannot move money and erase
// the trail of having done it.
export const SEPARATION_OF_DUTIES = Object.freeze([
  Object.freeze(['payments:administer', 'audit:administer']),
  Object.freeze(['access:administer', 'audit:administer']),
  Object.freeze(['users:administer', 'payments:administer']),
]);
// A grant date keeps only a plain calendar date shape, with
// or without a time, validated as a real date. Any other
// present shape, an object with a throwing conversion, a
// symbol, or an invalid calendar date drops the grant by
// name, never crashes and never reads as no expiry.
const plainGrantDateMs = (value) => {
  if (typeof value !== 'string' || value.length > 64) return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$/
    .exec(value);
  if (!match) return null;
  const [, year, month, day] = match;
  const calendar = new Date(Date.UTC(Number(year), Number(month) - 1,
    Number(day)));
  if (calendar.getUTCFullYear() !== Number(year)
    || calendar.getUTCMonth() !== Number(month) - 1
    || calendar.getUTCDate() !== Number(day)) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
};
export function checkPermission(input) {
  // Every input field is read through the guarded stable
  // reader, and caller section, action and role text is
  // bounded before
  // echo: only a known permission and a known role ever ride a
  // return shape, anything else echoes as null.
  const fields = {};
  for (const key of ['role', 'grants', 'section', 'action', 'purpose',
    'caseReference', 'steppedUpAt', 'now']) {
    const read = key === 'grants' ? readField(input, key)
      : readFieldStable(input, key);
    fields[key] = read.ok ? read.value : undefined;
  }
  const { role, section, action, purpose, caseReference } = fields;
  const grants = fields.grants === undefined ? [] : fields.grants;
  const now = typeof fields.now === 'number'
    && Number.isFinite(fields.now) ? fields.now : Date.now();
  const steppedUpAt = typeof fields.steppedUpAt === 'number'
    && Number.isFinite(fields.steppedUpAt) ? fields.steppedUpAt : null;
  const knownPermission = SECTIONS.includes(section)
    && ACTIONS.includes(action) ? `${section}:${action}` : null;
  const permission = knownPermission;
  const echoRole = typeof role === 'string'
    && Object.hasOwn(ROLE_PERMISSIONS, role) ? role : null;
  // The owner is unfettered in every section and action, with no
  // purpose gate, no case reference gate, no second approval
  // gate, and no step-up gate in this permission check. The
  // caller still writes the audit trail entry.
  if (isOwner(role)) return { ok: true, permission, via: 'owner_unfettered' };
  if (!knownPermission
    || !PERMISSION_CATALOGUE.includes(knownPermission)) {
    return { ok: false, error: 'unknown_permission', permission };
  }
  const rolePerms = ROLE_PERMISSIONS[role] || [];
  // Grants are a caller collection, read through the guarded
  // row list reader. Each grant field is read into a plain
  // snapshot through the stable reader, so a getter that
  // changes its answer cannot flip a revoked or expired grant
  // into a live one, and a refused field read drops only that
  // grant.
  const grantRows = guardedRowList(grants, 1000).filter(plainRow)
    .map((grant) => {
      const snapshot = {};
      for (const key of ['permission', 'revokedAt', 'expiresAt',
        'suspendedAt', 'recertifyBy', 'recertifiedAt']) {
        const read = readFieldStable(grant, key);
        if (!read.ok) return null;
        snapshot[key] = read.value;
      }
      if (snapshot.permission !== permission) return null;
      for (const key of ['revokedAt', 'expiresAt', 'suspendedAt',
        'recertifyBy', 'recertifiedAt']) {
        const value = snapshot[key];
        snapshot[`${key}Ms`] = value === undefined || value === null
          ? null : plainGrantDateMs(value);
        if (value !== undefined && value !== null
          && snapshot[`${key}Ms`] === null) return null;
      }
      return snapshot;
    }).filter(Boolean)
    .filter((g) => g.revokedAtMs === null
      && (g.expiresAtMs === null || g.expiresAtMs > now));
  const suspended = grantRows.filter((g) => g.suspendedAtMs !== null
    || (g.recertifyByMs !== null && g.recertifyByMs <= now
      && !(g.recertifiedAtMs !== null
        && g.recertifiedAtMs > now - 30 * 86400000)));
  const liveGrants = grantRows.filter((g) => !suspended.includes(g));
  if (!rolePerms.includes(permission) && !liveGrants.length
    && suspended.length) {
    return { ok: false, error: 'recertification_overdue', permission,
      role: echoRole };
  }
  if (!rolePerms.includes(permission) && !liveGrants.length) {
    return { ok: false, error: 'permission_denied', permission,
      role: echoRole };
  }
  // Attribute conditions. Export and personal data actions need a
  // purpose and a case reference. Administer needs fresh step up.
  if (action === 'export' && (!purpose || !caseReference)) {
    return { ok: false, error: 'purpose_and_case_required', permission };
  }
  if (action === 'administer'
    && (!steppedUpAt || now - steppedUpAt > 5 * 60000)) {
    return { ok: false, error: 'step_up_required', permission };
  }
  return { ok: true, permission, via: rolePerms.includes(permission) ? 'role' : 'grant' };
}
// Just in time elevation. A grant names one permission, a reason,
// an approver who is not the requester, and an automatic expiry
// no later than eight hours out. Separation of duties is checked
// against the requester held permissions.
export function requestElevation({ requester, requesterPermissions = [],
  permission, reason, approver, hours = 1, now = Date.now() }) {
  if (!PERMISSION_CATALOGUE.includes(permission)) return { ok: false, error: 'unknown_permission' };
  if (!reason) return { ok: false, error: 'reason_required' };
  if (!approver || approver === requester) return { ok: false, error: 'second_approver_required' };
  if (!(hours > 0) || hours > 8) return { ok: false, error: 'expiry_out_of_bounds' };
  for (const [a, b] of SEPARATION_OF_DUTIES) {
    if ((permission === a && requesterPermissions.includes(b))
      || (permission === b && requesterPermissions.includes(a))) {
      return { ok: false, error: 'separation_of_duties', pair: [a, b] };
    }
  }
  return { ok: true, grant: { permission, subject: requester, requester, approver, reason,
    grantedAt: new Date(now).toISOString(),
    expiresAt: new Date(now + hours * 3600000).toISOString(),
    recertifyBy: new Date(now + 30 * 86400000).toISOString() } };
}
// Owner assignment control. Only the owner assigns or revokes
// what an admin, or any non-owner account, sees and does. Every
// assignment carries automatic expiry and a recertification
// date, so assigned access never rests forever by default.
export function assignPermission({ actor, actorRole, subject, permission,
  reason = null, days = 30, now = Date.now(), existingPermissions = [] }) {
  if (!isOwner(actorRole)) return { ok: false, error: 'owner_assignment_only' };
  if (!subject) return { ok: false, error: 'subject_required' };
  if (!PERMISSION_CATALOGUE.includes(permission)
    && !SPECIAL_PERMISSIONS.includes(permission)) {
    return { ok: false, error: 'unknown_permission' };
  }
  for (const [a, b] of SEPARATION_OF_DUTIES) {
    if ((permission === a && existingPermissions.includes(b))
      || (permission === b && existingPermissions.includes(a))) {
      return { ok: false, error: 'separation_of_duties', pair: [a, b] };
    }
  }
  if (!(days > 0) || days > 365) return { ok: false, error: 'expiry_out_of_bounds' };
  return { ok: true, grant: { permission, subject, requester: subject,
    assignedBy: actor || 'local-owner', approver: actor || 'local-owner',
    reason: reason || 'Owner assignment recorded for audit.',
    grantedAt: new Date(now).toISOString(),
    expiresAt: new Date(now + days * 86400000).toISOString(),
    recertifyBy: new Date(now + Math.min(days, 30) * 86400000).toISOString(),
    revokedAt: null } };
}
export function revokePermission({ actor, actorRole, grant,
  now = Date.now() }) {
  if (!isOwner(actorRole)) return { ok: false, error: 'owner_assignment_only' };
  if (!grant) return { ok: false, error: 'grant_required' };
  return { ok: true, grant: { ...grant,
    revokedAt: new Date(now).toISOString(),
    revokedBy: actor || 'local-owner' } };
}
// Monthly recertification. Every grant and role assignment older
// than thirty days without recertification reads overdue, never
// silently current. Peter is second approver while sole operator.
export function recertificationState(records = [], now = Date.now()) {
  return records.map((record) => {
    const last = Date.parse(record.recertifiedAt || record.grantedAt || '');
    const overdue = !Number.isFinite(last) || now - last > 30 * 86400000;
    return { ...record,
      recertification: record.revokedAt ? 'revoked'
        : overdue ? 'overdue' : 'current',
      secondApprover: 'Owner' };
  });
}
// Attempted misuse matrix. Every section and action is checked
// for every role with no grants, so the proof covers the whole
// catalogue and names every unexpected allowance.
export function attemptedMisuseMatrix() {
  const rows = [];
  for (const role of Object.keys(ROLE_PERMISSIONS)) {
    for (const section of SECTIONS) {
      for (const action of ACTIONS) {
        const result = checkPermission({ role, section, action,
          purpose: 'security_incident', caseReference: 'proof',
          steppedUpAt: Date.now() });
        rows.push({ role, section, action, allowed: result.ok });
      }
    }
  }
  const viewerAdminister = rows.filter((r) => r.role === 'viewer'
    && r.action !== 'view' && r.allowed);
  const supportPayments = rows.filter((r) => r.role === 'support'
    && r.section === 'payments' && r.allowed);
  // Owner allowance everywhere is the ordered rule, never an
  // unexpected allowance. Admin administer or export without an
  // owner assignment is unexpected, because admin is assignable.
  const ownerDenied = rows.filter((r) => r.role === 'owner' && !r.allowed);
  const adminUnassigned = rows.filter((r) => r.role === 'admin'
    && ((['payments', 'access']
      .includes(r.section) && r.action !== 'view')
      || r.action === 'export'
      || (r.section === 'support' && r.action === 'administer')) && r.allowed);
  const unexpected = [...viewerAdminister, ...supportPayments,
    ...ownerDenied, ...adminUnassigned];
  return { ok: unexpected.length === 0,
    checked: rows.length, rows, unexpected };
}
export function notificationAccessSummary(routerState = null) {
  const registry = routerState?.registry || defaultToolRegistry();
  return {
    activePushChannels: ACTIVE_PUSH_CHANNELS,
    inactiveChannels: INACTIVE_CHANNELS,
    soundRule: 'Sound is per individual user and per section under '
      + 'role based access control, never global.',
    channels: CHANNELS.map((channel) => ({ channel,
      active: channel === 'slack',
      state: registry[channel]?.state
        || (channel === 'sound' ? 'per_user_section_scoped'
          : channel === 'slack' ? 'not_wired' : 'inactive'),
      scope: registry[channel]?.scope || `notify:${channel}:send`,
      destinationVerified: registry[channel]?.destinationVerified === true,
      credential: registry[channel]?.credentialRef ? 'vault_reference' : 'not_registered' })),
    severityRoutes: SEVERITY_ROUTES, ackDeadlineMinutes: ACK_DEADLINE_MINUTES,
    quietHours: QUIET_HOURS,
    alerts: routerState?.alerts?.length ?? 0,
    receipts: routerState?.receipts?.length ?? 0,
    deadLetters: routerState?.deadLetters?.length ?? 0,
    quietQueued: routerState?.quietQueue?.length ?? 0,
    sections: SECTIONS, actions: ACTIONS,
    permissionCount: PERMISSION_CATALOGUE.length,
    roles: Object.fromEntries(Object.entries(ROLE_PERMISSIONS)
      .map(([role, list]) => [role, list.length])),
    separationOfDuties: SEPARATION_OF_DUTIES,
    recertification: 'monthly for non-owner grants, owner assigns and revokes',
    ownerRule: 'The Owner, also called Master Admin, has unfettered '
      + 'access to everything, every view, and every audience view, '
      + 'assigns what an admin sees and does, and every owner view '
      + 'and action still writes an audit trail entry.',
    lockScreenRule: 'No subscriber identity, slip code, or pick in any payload.',
    credentialRule: 'Secure Vault references only, never credential values.',
  };
}
