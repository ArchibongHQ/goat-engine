// Publish gate for the Q43 board-product envelope, slice O,
// 19 Dec 2026 WAT. This is the caller the shipped path was missing:
// signBundle and the consumer existed, but nothing on the publish
// path invoked them, so empty booked codes shipped unsigned.
// Reuses boardFromCodes, signBundle, createBundleConsumer and the
// board-chat sequence store interface. No new dependency. The
// publish record never carries a booking code or key material.
import { renameSync, writeFileSync } from 'node:fs';
import { randomUUID } from 'node:crypto';
import {
  boardFromCodes, signBundle, createBundleConsumer, CATEGORY_DEFS, CATEGORIES_13,
} from './index.js';

const text = (v) => typeof v === 'string' && v.trim().length > 0;
const legCount = (slip) => Array.isArray(slip?.legs) ? slip.legs.length
  : Number.isInteger(slip?.legs) ? slip.legs : null;
const APPROVED_IDS = new Set([...CATEGORY_DEFS.map((c) => c.category), 'overnight']);
const APPROVED_NAMES = new Set([...CATEGORIES_13, 'Overnight']);

// Raw slip pre-check, before boardFromCodes can turn a slip with
// legs and an empty code into an honest empty row and hide the
// fault. Shadow and retired slips are stripped by the payload
// builder, so they never block a publish here.
function rawSlipProblems(codesJson) {
  const problems = [];
  const codeMap = codesJson?.codes ?? {};
  for (const slip of codesJson?.slips ?? []) {
    const name = slip?.display_name ?? slip?.name ?? slip?.category ?? 'unnamed slip';
    if (!APPROVED_IDS.has(slip?.category) && !APPROVED_NAMES.has(name)) continue;
    const legs = legCount(slip);
    const code = text(slip?.code) ? slip.code
      : codeMap[slip?.category] ?? codeMap[name] ?? slip?.code;
    if (legs === null) problems.push(`${name}: legs missing or not a count`);
    else if (legs > 0 && !text(code))
      problems.push(`${name}: ${legs} legs with empty code`);
    else if (legs === 0 && text(code))
      problems.push(`${name}: code present with zero legs`);
  }
  return problems;
}

function writeAtomic(path, body) {
  const tmp = `${path}.tmp-${process.pid}-${randomUUID()}`;
  writeFileSync(tmp, body);
  renameSync(tmp, path);
}

export function publishBoardBundle({
  codesJson, selections = [], feelingLucky = null,
  privateKeyPem, keyId, keyring, sequenceStore,
  issuedAt, expiresAt, killSwitch = { enabled: false },
  envelopePath, recordPath, now = () => new Date(),
} = {}) {
  const record = {
    attempted_at_wat: new Date(now().getTime() + 3600e3)
      .toISOString().replace('Z', '+01:00'),
    sequence: null, key_id: text(keyId) ? keyId : null,
    issued_at: issuedAt ?? null, expires_at: expiresAt ?? null,
    fingerprint: null, gate_result: 'rejected',
    empty_categories: [], stripped: [], reasons: [],
  };
  const reject = (reasons) => {
    record.reasons = reasons;
    if (recordPath) writeAtomic(recordPath, `${JSON.stringify(record, null, 2)}\n`);
    return { published: false, record };
  };

  if (!killSwitch || killSwitch.enabled)
    return reject(['kill switch bundle:publish engaged']);
  if (!text(privateKeyPem) || !text(keyId) || !Array.isArray(keyring) || !keyring.length)
    return reject(['signing_key_unavailable']);
  if (!sequenceStore?.readLastSequence || !sequenceStore?.claimSequence)
    return reject(['sequence store required, failing closed']);

  const problems = rawSlipProblems(codesJson);
  if (problems.length) return reject(problems);

  let payload;
  try {
    payload = boardFromCodes(codesJson, { selections, feelingLucky });
  } catch (e) {
    return reject([`board build failed: ${e.message}`]);
  }
  record.empty_categories = payload.categories
    .filter((c) => c.status === 'empty').map((c) => c.name);
  record.stripped = [...(payload.shadowStripped ?? []),
    ...(payload.retiredStripped ?? [])].map((c) => c.name);

  let envelope;
  try {
    const sequence = sequenceStore.readLastSequence() + 1;
    envelope = signBundle({ payload, privateKeyPem, keyId, sequence,
      issuedAt, expiresAt, now: now().toISOString() });
    // Self-check through the real consumer before anything is
    // written. A bundle our own consumer rejects never publishes.
    createBundleConsumer({ keyring }).consume(envelope, { now: issuedAt });
    record.sequence = sequence;
    record.fingerprint = envelope.fingerprint;
    if (!sequenceStore.claimSequence(sequence))
      return reject([`replay or out-of-order sequence ${sequence}`]);
  } catch (e) {
    return reject([e.message]);
  }

  try {
    if (envelopePath)
      writeAtomic(envelopePath, `${JSON.stringify(envelope, null, 2)}\n`);
  } catch (e) {
    // Sequence is burned. That is safe: the next publish takes the
    // next number and consumers accept any greater sequence.
    return reject([`envelope write failed: ${e.message}`]);
  }
  record.gate_result = 'published';
  if (recordPath) writeAtomic(recordPath, `${JSON.stringify(record, null, 2)}\n`);
  return { published: true, envelope, record };
}
