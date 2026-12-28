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
export function registerChannel(registry, { channel, consent,
  destinationLabel, destinationVerified, credentialRef, actor }) {
  if (!CHANNELS.includes(channel)) return { ok: false, error: 'unknown_channel' };
  if (channel === 'sound') {
    return { ok: false, error: 'sound_is_per_user_section_scoped' };
  }
  if (channel !== 'slack') {
    return { ok: false, error: 'channel_inactive_slack_only' };
  }
  if (!consent) return { ok: false, error: 'consent_required' };
  if (!destinationLabel) return { ok: false, error: 'destination_required' };
  if (credentialRef && !String(credentialRef).startsWith('vault:')) {
    return { ok: false, error: 'credential_must_be_vault_reference' };
  }
  const next = { ...registry, [channel]: { ...registry[channel],
    consent, destinationLabel: String(destinationLabel).slice(0, 80),
    destinationVerified: destinationVerified === true,
    credentialRef: credentialRef || null,
    state: destinationVerified === true && credentialRef ? 'wired' : 'registered',
    registeredBy: actor || null } };
  return { ok: true, registry: next };
}

const FORBIDDEN_PAYLOAD_KEYS = ['subscriber', 'subscriberId', 'userId',
  'email', 'phoneNumber', 'slipCode', 'code', 'pick', 'selection',
  'odds', 'identity'];
// Stored alert identity and time are corrupt state until they
// match the shapes this module mints. An honest generated id
// reads unchanged. Any other id reads a bounded unknown name
// with a short hash, so records stay distinct and dedupe still
// works, and the raw text, which can carry a secret or a link,
// never rides a payload, a dead letter or a sweep result. A
// parseable time reads normalised, anything else reads unknown.
// Hash input for a corrupt id. The digest walks the full
// stable canonical form, streamed into the hash with an
// explicit stack, so no depth, entry count or string length
// bound truncates a difference away: plain scalars carry type
// and value, so numeric 111 and 222, and true and the text
// true, never collide, and deep nested, long string and long
// array ids stay distinct. A repeated reference reads as a
// cycle marker, so circular ids terminate. Each field read
// and each container level read, tag, special case content,
// length and key list, runs inside its own guard, so one
// throwing read hashes as a fixed marker beside the readable
// content and never poisons the whole digest into one shared
// name or crashes the sweep. No raw text rides the record,
// only the short digest.
// Enumerable own keys of a stored value, string and symbol
// apart. Reflect.ownKeys runs inside its guard and each key
// descriptor inside its own guard, so one throwing descriptor
// never drops the whole key list. With keepThrowing the
// throwing key stays in the walk beside a throws marker, so
// the digest still hashes its readable value; without it the
// throwing entry drops, so a hidden entry can never grant
// sound or permission. An ownKeys read that throws for the
// whole value leaves no enumerable content, named ok false
// beside the marker.
const enumerableKeys = (current, keepThrowing) => {
  let own;
  try { own = Reflect.ownKeys(current); }
  catch { return { ok: false, keys: [], symbols: [], throwing: [] }; }
  const keys = []; const symbols = []; const throwing = [];
  const seenKeys = new Set();
  for (const key of own) {
    if (seenKeys.has(key)) continue;
    seenKeys.add(key);
    let enumerable;
    try {
      enumerable = Object.getOwnPropertyDescriptor(current, key)
        ?.enumerable;
    } catch {
      throwing.push(key);
      if (!keepThrowing) continue;
      enumerable = true;
    }
    if (!enumerable) continue;
    (typeof key === 'symbol' ? symbols : keys).push(key);
  }
  return { ok: true, keys, symbols, throwing };
};
const canonicalDigest = (value) => {
  const hash = createHash('sha256');
  const seen = new Set();
  const stack = [{ read: () => value }];
  const guarded = (read, fallback) => {
    try { return { ok: true, value: read() }; }
    catch { return { ok: false, value: fallback }; }
  };
  const count = (read) => (read.ok ? read.value.length : 'throws');
  // Generic key walk for plain objects, arrays and any special
  // case whose own content read throws. Enumeration guards
  // each key descriptor apart, so one throwing descriptor
  // hashes as a marker beside the readable keys and symbols,
  // and its own readable value still hashes.
  const walk = (current, makePrefix, close, sortKeys) => {
    const found = enumerableKeys(current, true);
    const keys = { ok: found.ok, value: sortKeys(found.keys) };
    const symbols = { ok: found.ok, value: found.symbols
      .sort((a, b) => String(a).localeCompare(String(b))) };
    hash.update(makePrefix(keys, symbols));
    if (!found.ok) hash.update('ownKeys:throws;');
    // Markers sort by text, so an ownKeys order that flips
    // between reads still hashes one stable name and dedupe
    // holds on repeat sweep.
    const markers = found.throwing.map((key) => (typeof key === 'symbol'
      ? `descriptor:throws:symbol:${String(key)};`
      : `descriptor:throws:key:${key.length}:${key};`)).sort();
    for (const marker of markers) hash.update(marker);
    stack.push({ text: close });
    for (let index = symbols.value.length - 1; index >= 0; index -= 1) {
      const key = symbols.value[index];
      stack.push({ read: () => current[key] });
      stack.push({ text: `symbol:${String(key)}=` });
    }
    for (let index = keys.value.length - 1; index >= 0; index -= 1) {
      const key = keys.value[index];
      stack.push({ read: () => current[key] });
      stack.push({ text: `key:${key.length}:${key}=` });
    }
  };
  const byName = (keys) => keys.sort();
  const byIndex = (keys) => keys.sort((a, b) =>
    (Number(a) - Number(b)) || a.localeCompare(b));
  while (stack.length) {
    const item = stack.pop();
    if (item.text !== undefined) { hash.update(item.text); continue; }
    try {
      const current = item.read();
      if (typeof current === 'string') {
        hash.update(`string:${current.length}:`);
        hash.update(current);
        hash.update(';');
        continue;
      }
      if (current === null || typeof current !== 'object') {
        const text = typeof current === 'number'
          && Object.is(current, -0) ? '-0'
          : guarded(() => String(current), 'throws').value;
        hash.update(`${typeof current}:${text};`);
        continue;
      }
      if (seen.has(current)) { hash.update('cycle;'); continue; }
      seen.add(current);
      const tag = guarded(
        () => Object.prototype.toString.call(current), '[object Throws]');
      const is = (ctor) => guarded(() => current instanceof ctor,
        false).value;
      if (is(Date)) {
        // Intrinsic read, so a shadowing getTime getter cannot
        // hide the real time. A fake date falls back to the
        // generic walk beside a throws marker.
        const time = guarded(() => Date.prototype.getTime.call(current),
          null);
        if (time.ok) { hash.update(`date:${time.value};`); continue; }
        walk(current, (keys, symbols) =>
          `date:throws:${count(keys)}+${count(symbols)}:{`, '};', byName);
        continue;
      }
      if (is(RegExp)) {
        const source = guarded(() => Object
          .getOwnPropertyDescriptor(RegExp.prototype, 'source')
          .get.call(current), null);
        const flags = guarded(() => Object
          .getOwnPropertyDescriptor(RegExp.prototype, 'flags')
          .get.call(current), null);
        if (source.ok && flags.ok) {
          hash.update(`regexp:${source.value.length}:`);
          hash.update(source.value);
          hash.update(`/${flags.value};`);
          continue;
        }
        walk(current, (keys, symbols) => 'regexp:'
          + `${source.ok ? `${source.value.length}:${source.value}` : 'throws'}`
          + `/${flags.ok ? flags.value : 'throws'}`
          + `:${count(keys)}+${count(symbols)}:{`, '};', byName);
        continue;
      }
      if (is(Map) || is(Set)) {
        const kind = is(Map) ? 'Map' : 'Set';
        const entries = guarded(() => [...(kind === 'Map'
          ? Map.prototype.entries.call(current)
          : Set.prototype.entries.call(current))], null);
        if (entries.ok) {
          const label = tag.ok ? tag.value : `[object ${kind}]`;
          hash.update(`${label}:${entries.value.length}:{`);
          stack.push({ text: '};' });
          for (let index = entries.value.length - 1; index >= 0;
            index -= 1) {
            const [key, entryValue] = entries.value[index];
            stack.push({ read: () => entryValue });
            stack.push({ text: '=' });
            stack.push({ read: () => key });
          }
          continue;
        }
        walk(current, (keys, symbols) =>
          `${kind.toLowerCase()}:throws:${count(keys)}+${count(symbols)}:{`,
        '};', byName);
        continue;
      }
      const isView = guarded(() => ArrayBuffer.isView(current),
        false).value;
      if (isView || is(ArrayBuffer)) {
        const bytes = guarded(() => (isView
          ? new Uint8Array(current.buffer, current.byteOffset,
            current.byteLength)
          : new Uint8Array(current)), null);
        if (bytes.ok) {
          const label = tag.ok ? tag.value : '[object View]';
          hash.update(`${label}:${bytes.value.length}:`);
          hash.update(bytes.value);
          hash.update(';');
          continue;
        }
        walk(current, (keys, symbols) =>
          `view:throws:${count(keys)}+${count(symbols)}:{`, '};', byIndex);
        continue;
      }
      if (guarded(() => Array.isArray(current), false).value) {
        // Present keys only, length hashed apart, so a sparse
        // array costs its stored entries, never its length. A
        // throwing length read hashes as a marker beside the
        // readable entries.
        const length = guarded(() => current.length, null);
        walk(current, (keys, symbols) => (length.ok && keys.ok
          && symbols.ok
          ? `array:${length.value}:`
            + `${keys.value.length + symbols.value.length}:[`
          : `array:${length.ok ? length.value : 'throws'}:`
            + `${count(keys)}+${count(symbols)}:[`),
        '];', byIndex);
        continue;
      }
      walk(current, (keys, symbols) => (tag.ok && keys.ok && symbols.ok
        ? `${tag.value}:${keys.value.length + symbols.value.length}:{`
        : `${tag.value}:${count(keys)}+${count(symbols)}:{`),
      '};', byName);
    } catch { hash.update('throws;'); }
  }
  return hash.digest('hex').slice(0, 16);
};
const unknownName = (value) => `unknown-${canonicalDigest(value)}`;
const safeAlertId = (id) => (typeof id === 'string'
  && /^alert-[0-9]{1,15}$/.test(id) ? id : unknownName(id));
// Stored sound user identity is corrupt state until it matches
// a bounded honest id shape. Any other recipient reads a
// bounded unknown name, so a secret or a link stored as a user
// id never rides a dead letter, a receipt or a sent result.
const safeRecipient = (value) => {
  try {
    if (typeof value === 'string'
      && /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(value)) return value;
    if (typeof value === 'number' && Number.isFinite(value)) {
      return String(value);
    }
    return unknownName(value);
  } catch { return unknownName(null); }
};
const recipientOf = (user) => {
  try { return safeRecipient(user?.id || user?.userId); }
  catch { return unknownName(null); }
};
// Tool result text is untrusted, like tool error text. A
// receipt id reads bounded clean text or null, so a secret or
// a link returned by a tool never rides a receipt record.
const receiptIdOf = (result) => {
  try {
    const value = result?.receiptId;
    if (typeof value === 'string'
      && /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(value)) return value;
    if (typeof value === 'number' && Number.isFinite(value)) {
      return String(value);
    }
    return null;
  } catch { return null; }
};
const alertIdOf = (alert) => {
  try { return safeAlertId(alert?.id); } catch { return safeAlertId(null); }
};
const safeTimestamp = (value) => {
  try {
    const ms = typeof value === 'number' ? value
      : typeof value === 'string' && value.length <= 64
        ? Date.parse(value) : NaN;
    return Number.isFinite(ms) && Math.abs(ms) <= 8640000000000000
      ? new Date(ms).toISOString() : 'unknown';
  } catch { return 'unknown'; }
};
const timestampOf = (alert) => {
  try { return safeTimestamp(alert?.at); } catch { return 'unknown'; }
};
export function lockScreenPayload(alert) {
  // A stored severity outside the list is corrupt state, never
  // payload text. It can carry a secret, a code or a link, and
  // unbounded, so the payload severity reads a fixed word.
  let severity = null;
  try { severity = alert?.severity; } catch { severity = null; }
  const safe = { severity: SEVERITIES.includes(severity)
      ? severity : 'unknown',
    title: fixedAlertTitle(severity),
    summary: 'Open the operations console for detail.',
    alertId: alertIdOf(alert), at: timestampOf(alert) };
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
export const fixedAlertTitle = (severity) => ALERT_TITLES[severity] || 'Operations alert';
const safeSource = (source) => {
  const value = String(source || 'operations').trim().toLowerCase()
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
export const canonicalSection = (section) => SECTION_ALIASES[section] || section;
// Sound eligibility for one individual user and one section. The
// user must hold view permission for that section through role
// or a live grant, must not have muted sound, and, where the user
// named sound sections, the alert section must be among them.
// No section or no named user means no sound, never global sound.
// Present index keys of a stored list, in index order. A fake
// huge sparse length costs its stored entries only, never the
// full length, so a hostile list cannot hang escalation after
// Slack sent or lose the sweep result. One throwing entry
// descriptor drops only that entry, never the whole list, so
// a valid entry after the hostile entry still reads. A
// throwing length read throws here and the caller guards it.
const presentIndices = (list) => {
  const length = list.length;
  return enumerableKeys(list, false).keys
    .filter((key) => /^(0|[1-9][0-9]*)$/.test(key)
      && Number(key) < length)
    .sort((a, b) => Number(a) - Number(b));
};
export function soundEligibleUsers(section, users = [], now = Date.now()) {
  const canonical = typeof section === 'string'
    ? canonicalSection(section) : null;
  if (!canonical || !SECTIONS.includes(canonical)) return [];
  // Stored state comes back from disk. A non-array user list
  // reads as no sound users, never a crash after Slack sent.
  // Present entries only, each row read once inside its own
  // guard, by index, so a fake huge sparse length cannot hang
  // the sweep. A row whose element or field read throws, id,
  // userId, role, soundEnabled, soundSections or grants,
  // drops by shape and never crashes escalation or loses the
  // sweep result, and a
  // valid user after the hostile row still hears sound.
  if (!Array.isArray(users)) return [];
  const eligible = [];
  let indices = [];
  try { indices = presentIndices(users); } catch { return []; }
  for (const index of indices) {
    try {
      const user = users[index];
      if (!user?.id && !user?.userId) continue;
      if (user.soundEnabled === false) continue;
      const sections = user.soundSections;
      if (Array.isArray(sections)) {
        // Present entries only, early exit on the match, so a
        // fake huge sparse section list cannot hang the sweep.
        let matched = false;
        for (const entry of presentIndices(sections)) {
          const name = sections[entry];
          if (typeof name === 'string'
            && canonicalSection(name) === canonical) {
            matched = true;
            break;
          }
        }
        if (!matched) continue;
      }
      const grants = user.grants;
      if (checkPermission({ role: user.role,
        grants: Array.isArray(grants) ? grants : [],
        section: canonical, action: 'view', now }).ok) {
        eligible.push(user);
      }
    } catch { continue; }
  }
  return eligible;
}

// The router. Sending goes through injected Model Context
// Protocol tool callers, one per channel, so tests inject fakes
// and production injects real tools with Secure Vault credentials.
// Every attempt writes a receipt or a dead letter record, and the
// caller writes the audit trail entry from the returned record.
export function createNotificationRouter({ registry = defaultToolRegistry(),
  tools = {}, now = () => Date.now(), initialState = null } = {}) {
  const alerts = new Map((initialState?.alerts || [])
    .filter((a) => a && a.id).map((a) => [a.id, { ...a }]));
  const receipts = [...(initialState?.receipts || [])];
  const deadLetters = [...(initialState?.deadLetters || [])];
  const quietQueue = [...(initialState?.quietQueue || [])];
  // Only an honest generated id advances the sequence. A
  // corrupt stored id is never stringified here, so a throwing
  // tag or conversion read cannot crash construction before
  // the sweep names the row.
  let seq = 0;
  for (const id of alerts.keys()) {
    const match = typeof id === 'string'
      && /^alert-([0-9]{1,15})$/.exec(id);
    if (match) seq = Math.max(seq, Number(match[1]));
  }
  async function route({ severity, source, section = null,
    soundUsers = [], force = false, existingAlert = null }) {
    const title = fixedAlertTitle(severity);
    source = safeSource(source);
    if (!SEVERITIES.includes(severity)) return { ok: false, error: 'unknown_severity' };
    const at = now();
    const canonical = canonicalSection(section);
    const key = dedupeKey({ severity, source, section: canonical, title });
    const existing = [...alerts.values()].find((a) => a.dedupeKey === key
      && !a.acknowledgedAt && at - a.createdMs < 3600000);
    if (existing) {
      existing.occurrences += 1;
      return { ok: true, delivered: false, state: 'deduplicated', deduplicated: true, alert: existing, receipts: [] };
    }
    if (existingAlert) {
      const alert = existingAlert;
      alert.quietReleaseAt = null;
      return deliver(alert, at, false);
    }
    seq += 1;
    const alert = { id: `alert-${seq}`, severity, source,
      title, detail: null,
      at: new Date(at).toISOString(), createdMs: at, dedupeKey: key,
      occurrences: 1, section: canonical || null,
      soundUsers: Array.isArray(soundUsers) ? soundUsers : [],
      acknowledgedAt: null, acknowledgedBy: null,
      ackDeadlineAt: new Date(at + ACK_DEADLINE_MINUTES[severity] * 60000).toISOString(),
      escalations: 0 };
    alerts.set(alert.id, alert);
    return deliver(alert, at, !force && severity !== 'board_blocking'
      && inQuietHours(at));
  }
  async function deliver(alert, at, quiet) {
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
      const entry = registry[channel];
      const payload = lockScreenPayload(alert);
      if (!entry || entry.state !== 'wired' || typeof tools[channel] !== 'function') {
        const dead = { alertId: alertIdOf(alert), channel, at: timestampOf(alert),
          reason: !entry || entry.state !== 'wired' ? 'channel_not_wired' : 'tool_not_injected',
          payload };
        deadLetters.push(dead); sent.push({ channel, state: 'dead_letter', reason: dead.reason });
        continue;
      }
      try {
        const result = await tools[channel]({ tool: entry.tool, scope: entry.scope,
          credentialRef: entry.credentialRef, payload });
        const receipt = { alertId: alertIdOf(alert), channel, at: new Date(now()).toISOString(),
          receiptId: receiptIdOf(result), state: 'delivered' };
        receipts.push(receipt); sent.push({ channel, state: 'delivered', receiptId: receipt.receiptId });
      } catch {
        // Tool error text never rides the result or the dead
        // letter record. It can carry a secret or a slip code,
        // so the reason reads shape only, like escalation.
        const dead = { alertId: alertIdOf(alert), channel, at: timestampOf(alert),
          reason: 'tool_failed', payload };
        deadLetters.push(dead); sent.push({ channel, state: 'dead_letter', reason: dead.reason });
      }
    }
    // Sound, per individual user and per section only. Quiet
    // hours hold sound with the non blocking alert. A user with
    // no permission for this section hears nothing.
    if (!quiet) {
      for (const user of soundEligibleUsers(alert.section, alert.soundUsers, at)) {
        const recipient = recipientOf(user);
        const payload = { ...lockScreenPayload(alert), section: alert.section };
        if (typeof tools.sound !== 'function') {
          const dead = { alertId: alertIdOf(alert), channel: 'sound', recipient,
            section: alert.section, at: timestampOf(alert),
            reason: 'tool_not_injected', payload };
          deadLetters.push(dead);
          sent.push({ channel: 'sound', recipient, section: alert.section,
            state: 'dead_letter', reason: dead.reason });
          continue;
        }
        try {
          const result = await tools.sound({ tool: 'notify_sound',
            scope: 'notify:sound:send', recipient, section: alert.section,
            payload });
          const receipt = { alertId: alertIdOf(alert), channel: 'sound', recipient,
            section: alert.section, at: new Date(now()).toISOString(),
            receiptId: receiptIdOf(result), state: 'delivered' };
          receipts.push(receipt);
          sent.push({ channel: 'sound', recipient, section: alert.section,
            state: 'delivered', receiptId: receipt.receiptId });
        } catch {
          const dead = { alertId: alertIdOf(alert), channel: 'sound', recipient,
            section: alert.section, at: timestampOf(alert),
            reason: 'tool_failed', payload };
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
      deduplicated: false, quietHoursHeld: quiet, alert, receipts: sent };
  }
  async function releaseQuietQueue() {
    const at = now();
    const due = quietQueue.filter((q) => Date.parse(q.releaseAt) <= at);
    const released = [];
    for (const item of due) {
      const alert = alerts.get(item.alertId);
      quietQueue.splice(quietQueue.indexOf(item), 1);
      if (!alert || alert.acknowledgedAt) continue;
      await deliver(alert, at, false);
      released.push(alertIdOf(alert));
    }
    return { ok: true, released, queued: quietQueue.length };
  }
  function acknowledge(id, actor) {
    const alert = alerts.get(id);
    if (!alert) return { ok: false, error: 'alert_not_found' };
    alert.acknowledgedAt = new Date(now()).toISOString();
    alert.acknowledgedBy = actor;
    return { ok: true, alert };
  }
  // Escalation sweep. An unacknowledged alert past its deadline
  // escalates once per sweep to Slack, with sound only to the
  // same section scoped users, and acknowledgement stops
  // escalation for good. Inactive channels are never called.
  async function escalateOverdue() {
    const at = now();
    const escalated = []; const deadLettered = []; const held = [];
    for (const alert of alerts.values()) {
      if (alert.acknowledgedAt || Date.parse(alert.ackDeadlineAt) > at) continue;
      const alertId = alertIdOf(alert);
      // A stored row with an unknown severity has no deadline
      // rule. Dead-letter it by name once, with no mutation of
      // the row, and keep sweeping, so one corrupt row never
      // blocks the rest and repeat sweeps never grow the dead
      // letter store at timer rate. The first record stands.
      if (!SEVERITIES.includes(alert.severity)) {
        if (!deadLetters.some((d) => {
          try {
            return d && d.alertId === alertId
              && d.reason === 'invalid_stored_alert';
          } catch { return false; }
        })) {
          deadLetters.push({ alertId, channel: 'slack',
            at: new Date(at).toISOString(), reason: 'invalid_stored_alert',
            payload: lockScreenPayload(alert) });
        }
        deadLettered.push(alertId); continue;
      }
      if (!Number.isFinite(alert.escalations) || alert.escalations < 0) {
        alert.escalations = 0;
      }
      // Quiet hours hold escalation exactly like first delivery for
      // non board blocking severities, sound included.
      if (alert.severity !== 'board_blocking' && inQuietHours(at)) {
        held.push(alertId); continue;
      }
      alert.escalations += 1;
      alert.ackDeadlineAt = new Date(at + ACK_DEADLINE_MINUTES[alert.severity] * 60000).toISOString();
      let delivered = false; let dead = false;
      for (const channel of SEVERITY_ROUTES.board_blocking
        .filter((name) => ACTIVE_PUSH_CHANNELS.includes(name))) {
        const entry = registry[channel];
        if (!entry || entry.state !== 'wired' || typeof tools[channel] !== 'function') {
          deadLetters.push({ alertId, channel,
            at: new Date(at).toISOString(), escalation: alert.escalations,
            reason: !entry || entry.state !== 'wired' ? 'channel_not_wired' : 'tool_not_injected',
            payload: lockScreenPayload(alert) }); dead = true; continue;
        }
        try {
          const result = await tools[channel]({ tool: entry.tool, scope: entry.scope,
            credentialRef: entry.credentialRef, payload: lockScreenPayload(alert),
            escalation: alert.escalations });
          receipts.push({ alertId, channel, at: new Date(now()).toISOString(),
            receiptId: receiptIdOf(result), state: 'escalated' });
          delivered = true;
        } catch { deadLetters.push({ alertId, channel,
          at: new Date(at).toISOString(), reason: 'escalation_tool_failed',
          payload: lockScreenPayload(alert) }); dead = true; }
      }
      for (const user of soundEligibleUsers(alert.section,
        alert.soundUsers || [], at)) {
        const recipient = recipientOf(user);
        if (typeof tools.sound !== 'function') {
          deadLetters.push({ alertId, channel: 'sound', recipient,
            section: alert.section, at: new Date(at).toISOString(),
            escalation: alert.escalations, reason: 'tool_not_injected',
            payload: lockScreenPayload(alert) }); dead = true; continue;
        }
        try {
          const result = await tools.sound({ tool: 'notify_sound',
            scope: 'notify:sound:send', recipient,
            section: alert.section,
            payload: { ...lockScreenPayload(alert), section: alert.section },
            escalation: alert.escalations });
          receipts.push({ alertId, channel: 'sound', recipient,
            section: alert.section, at: new Date(now()).toISOString(),
            receiptId: receiptIdOf(result), state: 'escalated' });
          delivered = true;
        } catch { deadLetters.push({ alertId, channel: 'sound',
          recipient, section: alert.section,
          at: new Date(at).toISOString(), reason: 'escalation_tool_failed',
          payload: lockScreenPayload(alert) }); dead = true; }
      }
      if (delivered) escalated.push(alertId);
      if (dead) deadLettered.push(alertId);
    }
    return { ok: true, delivered: escalated.length > 0, escalated, deadLettered, held };
  }
  return { route, acknowledge, escalateOverdue, releaseQuietQueue,
    state: () => ({ alerts: [...alerts.values()], receipts: [...receipts],
      deadLetters: [...deadLetters], quietQueue: [...quietQueue], registry }) };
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
export function checkPermission({ role, grants = [], section, action,
  purpose = null, caseReference = null, steppedUpAt = null, now = Date.now() }) {
  const permission = `${section}:${action}`;
  // The owner is unfettered in every section and action, with no
  // purpose gate, no case reference gate, no second approval
  // gate, and no step-up gate in this permission check. The
  // caller still writes the audit trail entry.
  if (isOwner(role)) return { ok: true, permission, via: 'owner_unfettered' };
  if (!PERMISSION_CATALOGUE.includes(permission)) {
    return { ok: false, error: 'unknown_permission', permission };
  }
  const rolePerms = ROLE_PERMISSIONS[role] || [];
  // Stored grants come back from disk. A non-array list reads
  // as no grants. Each row is read once inside its own guard,
  // so a row that is not a plain object, or whose field read
  // throws, drops by shape and never crashes the check, and
  // later rows and alerts still run.
  const grantRows = [];
  const rows = Array.isArray(grants) ? grants : [];
  const timeValue = (value) => {
    try { return Date.parse(value); } catch { return NaN; }
  };
  // Present entries only, so a fake huge sparse grant list
  // costs its stored rows, never its length.
  let indices = [];
  try { indices = presentIndices(rows); } catch { indices = []; }
  for (const index of indices) {
    try {
      const g = rows[index];
      if (!g || typeof g !== 'object' || Array.isArray(g)) continue;
      const row = { permission: g.permission, revokedAt: g.revokedAt,
        expiresAt: g.expiresAt, suspendedAt: g.suspendedAt,
        recertifyBy: g.recertifyBy, recertifiedAt: g.recertifiedAt };
      if (row.permission !== permission || row.revokedAt
        || (row.expiresAt && !(timeValue(row.expiresAt) > now))) continue;
      row.suspended = Boolean(row.suspendedAt
        || (row.recertifyBy && timeValue(row.recertifyBy) <= now
          && !(row.recertifiedAt
            && timeValue(row.recertifiedAt) > now - 30 * 86400000)));
      grantRows.push(row);
    } catch { continue; }
  }
  const suspended = grantRows.filter((g) => g.suspended);
  const liveGrants = grantRows.filter((g) => !suspended.includes(g));
  if (!rolePerms.includes(permission) && !liveGrants.length
    && suspended.length) {
    return { ok: false, error: 'recertification_overdue', permission, role };
  }
  if (!rolePerms.includes(permission) && !liveGrants.length) {
    return { ok: false, error: 'permission_denied', permission, role };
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
