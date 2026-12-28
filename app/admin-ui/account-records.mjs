// Read-only account record join for the local admin screens.
//
// The public app keeps users, local checkouts, local entitlements,
// founding rows, and trial rows in GOAT_LOCAL_DB. The billing service
// keeps its checkouts, entitlements, and mismatch queue in
// GOAT_PAYMENTS_STORE_PATH. This reader joins both stores for display
// only. It never writes either file, and it copies only the fields an
// operator needs. Password material, session hashes, provider event
// identifiers, and private account link identifiers stay out.
import { existsSync, readFileSync } from 'node:fs';

const DAY_MS = 24 * 3600e3;
const TIER_RANK = { 'free-trial': 0, jjc: 1, 'obong-owo': 2, odogwu: 3 };

export class AccountStoreCorrupt extends Error {}

const isRecord = (value) => Boolean(value && typeof value === 'object' && !Array.isArray(value));
const text = (value) => (typeof value === 'string' && value ? value : null);
const finite = (value) => (Number.isFinite(value) ? value : null);
const iso = (value) => {
  const ms = finite(value);
  return ms === null ? text(value) : new Date(ms).toISOString();
};

function readJson(path, label) {
  if (!path || !existsSync(path)) return null;
  let parsed;
  try {
    parsed = JSON.parse(readFileSync(path, 'utf8'));
  } catch {
    throw new AccountStoreCorrupt(`${label} is not readable JSON`);
  }
  if (!isRecord(parsed)) throw new AccountStoreCorrupt(`${label} shape is not an object`);
  return parsed;
}

function collection(data, key, label) {
  if (data[key] === undefined) return [];
  if (!Array.isArray(data[key])) throw new AccountStoreCorrupt(`${label} collection ${key} is not an array`);
  return data[key];
}

function pairs(data, key) {
  const value = collection(data, key, 'billing store');
  if (!value.every((entry) => Array.isArray(entry) && entry.length === 2
    && typeof entry[0] === 'string' && isRecord(entry[1]))) {
    throw new AccountStoreCorrupt(`billing store collection ${key} is not a list of key and record pairs`);
  }
  return value.map(([, record]) => record);
}

// Contribution slices name which checkout bought which slice of a
// stacked or converted pass. The view carries the references only,
// so the reconciliation report can explain every settled checkout
// behind the pass instead of reading the earlier ones as orphans.
// A malformed slice fails closed: dropping it would invent an
// orphan, and trusting a junk reference would explain money that
// was never explained. Absent slices read as an empty list, so
// records written before contributions existed keep working.
function contributionReferences(entry, label) {
  if (entry.contributions === undefined) return [];
  if (!Array.isArray(entry.contributions)
    || !entry.contributions.every((slice) => isRecord(slice)
      && text(slice.reference) && finite(slice.ms) !== null && slice.ms > 0)) {
    throw new AccountStoreCorrupt(`${label} entitlement contribution shape is wrong`);
  }
  return [...new Set(entry.contributions.map((slice) => slice.reference))];
}

function localEntitlementView(entry, nowMs) {
  if (!isRecord(entry) || !text(entry.userId) || !text(entry.tier)) {
    throw new AccountStoreCorrupt('public app entitlement record shape is wrong');
  }
  const expiresAtMs = finite(entry.expiresAt);
  const graceEndsAtMs = expiresAtMs === null ? null : expiresAtMs + 7 * DAY_MS;
  const status = entry.revoked
    ? 'revoked'
    : expiresAtMs !== null && nowMs < expiresAtMs
      ? 'active'
      : graceEndsAtMs !== null && nowMs < graceEndsAtMs
        ? 'grace'
        : 'expired';
  return {
    id: text(entry.id) || text(entry.reference) || `local-entitlement-${entry.userId}`,
    userId: entry.userId,
    tier: entry.tier,
    status,
    provider: text(entry.provider),
    reference: text(entry.reference),
    grantedAt: iso(entry.grantedAt),
    startsAt: iso(entry.startsAt ?? entry.grantedAt),
    expiresAt: iso(entry.expiresAt),
    graceEndsAt: status === 'grace' ? iso(graceEndsAtMs) : null,
    source: 'public_app_store',
    entitlementSource: text(entry.source),
    contributionReferences: contributionReferences(entry, 'public app'),
    readOnly: true,
  };
}

function billingEntitlementViews(entry, nowMs, views = []) {
  if (!isRecord(entry) || !text(entry.userId) || !text(entry.tier) || !text(entry.reference)) {
    throw new AccountStoreCorrupt('billing entitlement record shape is wrong');
  }
  const startsAtMs = finite(entry.startsAtMs);
  const expiresAtMs = finite(entry.expiresAtMs);
  const status = entry.revoked
    ? 'revoked'
    : startsAtMs !== null && nowMs < startsAtMs
      ? 'queued'
      : expiresAtMs !== null && nowMs < expiresAtMs
        ? 'active'
        : 'expired';
  views.push({
    id: entry.reference,
    userId: entry.userId,
    tier: entry.tier,
    status,
    provider: null,
    reference: entry.reference,
    grantedAt: iso(entry.grantedAtMs),
    startsAt: iso(entry.startsAtMs),
    expiresAt: iso(entry.expiresAtMs),
    graceEndsAt: null,
    source: 'billing_store',
    entitlementSource: text(entry.source),
    contributionReferences: contributionReferences(entry, 'billing'),
    readOnly: true,
  });
  if (entry.queued !== undefined) {
    if (!isRecord(entry.queued)) throw new AccountStoreCorrupt('billing queued entitlement shape is wrong');
    billingEntitlementViews(entry.queued, nowMs, views);
  }
  return views;
}

function paymentView(entry, source, mismatchReasons) {
  if (!isRecord(entry) || !text(entry.reference) || !text(entry.userId)) {
    throw new AccountStoreCorrupt(`${source} checkout record shape is wrong`);
  }
  const amountMinor = finite(entry.amountMinor);
  const status = text(entry.status) || 'unknown';
  const reasons = mismatchReasons.get(entry.reference) || [];
  return {
    id: entry.reference,
    userId: entry.userId,
    tier: text(entry.tier),
    days: finite(entry.days),
    provider: text(entry.provider),
    amount: amountMinor === null ? null : amountMinor / 100,
    amountMinor,
    paidMinor: finite(entry.paidMinor),
    currency: text(entry.currency) || 'NGN',
    status,
    reconciled: status === 'paid' && reasons.length === 0,
    reconciliationStatus: reasons.length
      ? 'mismatch'
      : status === 'paid'
        ? 'reconciled'
        : ['pending', 'underpaid'].includes(status)
          ? 'awaiting_provider'
          : status,
    mismatchReasons: reasons,
    createdAt: iso(entry.createdAtMs ?? entry.createdAt),
    paidAt: iso(entry.paidAtMs ?? entry.paidAt),
    source,
    readOnly: true,
  };
}

export function loadAccountRecords({ localDbPath = null, paymentsStorePath = null, nowMs = Date.now() } = {}) {
  const joined = Boolean(localDbPath);
  const billingJoined = Boolean(paymentsStorePath);
  const local = readJson(localDbPath, 'public app store') || {};
  const billing = readJson(paymentsStorePath, 'billing store');

  const localUsers = collection(local, 'users', 'public app store');
  const localCheckouts = collection(local, 'checkouts', 'public app store');
  const localEntitlements = collection(local, 'entitlements', 'public app store');
  const founding = collection(local, 'founding', 'public app store');
  const trials = collection(local, 'trials', 'public app store');

  let billingCheckouts = [];
  let billingEntitlements = [];
  let mismatchQueue = [];
  if (billing) {
    if (billing.version !== 1) throw new AccountStoreCorrupt('billing store version is not supported');
    billingCheckouts = pairs(billing, 'checkouts');
    billingEntitlements = pairs(billing, 'entitlements')
      .flatMap((entry) => billingEntitlementViews(entry, nowMs));
    mismatchQueue = collection(billing, 'mismatches', 'billing store').map((entry) => {
      if (!isRecord(entry)) throw new AccountStoreCorrupt('billing mismatch record shape is wrong');
      return {
        reference: text(entry.reference),
        reason: text(entry.reason) || 'unknown',
        at: iso(entry.atMs ?? entry.at),
        source: 'billing_store',
        readOnly: true,
      };
    });
  }

  const entitlements = [
    ...billingEntitlements,
    ...localEntitlements.map((entry) => localEntitlementView(entry, nowMs)),
  ].sort((a, b) => String(b.grantedAt || '').localeCompare(String(a.grantedAt || '')));

  const activeTierByUser = new Map();
  for (const entitlement of entitlements) {
    if (!['active', 'grace'].includes(entitlement.status)) continue;
    const current = activeTierByUser.get(entitlement.userId);
    const rank = TIER_RANK[entitlement.tier] ?? 0;
    const currentRank = current ? (TIER_RANK[current.tier] ?? 0) : -1;
    if (!current || rank > currentRank
      || (rank === currentRank && String(entitlement.expiresAt || '') > String(current.expiresAt || ''))) {
      activeTierByUser.set(entitlement.userId, entitlement);
    }
  }

  const foundingByUser = new Map();
  for (const entry of founding) {
    if (!isRecord(entry) || !text(entry.userId)) {
      throw new AccountStoreCorrupt('public app founding record shape is wrong');
    }
    foundingByUser.set(entry.userId, entry);
  }
  const trialByUser = new Map();
  for (const entry of trials) {
    if (!isRecord(entry) || !text(entry.userId)) {
      throw new AccountStoreCorrupt('public app trial record shape is wrong');
    }
    trialByUser.set(entry.userId, entry);
  }

  const users = localUsers.map((entry) => {
    if (!isRecord(entry) || !text(entry.id)) {
      throw new AccountStoreCorrupt('public app user record shape is wrong');
    }
    const foundingRow = foundingByUser.get(entry.id);
    const trial = trialByUser.get(entry.id);
    return {
      id: entry.id,
      email: text(entry.email),
      displayName: text(entry.displayName) || '',
      authProvider: text(entry.authProvider) || 'local',
      roles: Array.isArray(entry.roles) ? entry.roles.filter((role) => typeof role === 'string') : ['viewer'],
      tier: activeTierByUser.get(entry.id)?.tier || 'free-trial',
      status: entry.excluded ? 'excluded' : entry.paused ? 'paused' : 'active',
      betaCohort: foundingRow ? 'founding' : null,
      foundingBadge: Boolean(foundingRow),
      foundingSequence: finite(foundingRow?.seq),
      trialActive: Boolean(trial && finite(trial.expiresAt) !== null && nowMs < trial.expiresAt),
      trialExpiresAt: trial ? iso(trial.expiresAt) : null,
      emailConfirmed: Boolean(entry.emailConfirmedAt),
      legalVersion: text(entry.legalVersion),
      legalAcceptedAt: iso(entry.legalAcceptedAt),
      createdAt: iso(entry.createdAt),
      source: 'public_app_store',
      readOnly: true,
    };
  }).sort((a, b) => String(b.createdAt || '').localeCompare(String(a.createdAt || '')));

  const consentRecords = users
    .filter((user) => user.legalVersion && user.legalAcceptedAt)
    .map((user) => ({
      id: `legal-consent-${user.id}`,
      userId: user.id,
      version: user.legalVersion,
      legalAccept: true,
      oneTickBox: true,
      at: user.legalAcceptedAt,
      source: 'public_app_store',
      readOnly: true,
    }));

  const mismatchReasons = new Map();
  for (const mismatch of mismatchQueue) {
    if (!mismatch.reference) continue;
    const reasons = mismatchReasons.get(mismatch.reference) || [];
    reasons.push(mismatch.reason);
    mismatchReasons.set(mismatch.reference, reasons);
  }
  const payments = [
    ...billingCheckouts.map((entry) => paymentView(entry, 'billing_store', mismatchReasons)),
    ...localCheckouts.map((entry) => paymentView(entry, 'public_app_store', mismatchReasons)),
  ].sort((a, b) => String(b.createdAt || '').localeCompare(String(a.createdAt || '')));

  const note = joined && billingJoined
    ? 'Real account records from the public app store and the billing store, plus any local placeholder items. Real records are read only until write-through proof exists.'
    : joined
      ? 'Real account records from the public app store, plus any local placeholder items. The billing store is not joined, so billing checkouts and billing entitlements are not in this view. Real records are read only until write-through proof exists.'
      : billingJoined
        ? 'Billing records are joined, but the public app store is not joined, so real users are not in this view. Real records are read only until write-through proof exists.'
        : 'Not joined: GOAT_LOCAL_DB and GOAT_PAYMENTS_STORE_PATH are not set for admin, so real account records are not in this view.';

  return {
    joined,
    billingJoined,
    note,
    users,
    entitlements,
    payments,
    consentRecords,
    mismatchQueue,
    betaCohort: { target: 50, founding: foundingByUser.size },
  };
}
