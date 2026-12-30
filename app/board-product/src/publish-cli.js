// Thin CLI for the bundle publish gate, slice O, 19 Dec 2026 WAT.
// Usage: node publish-cli.js <run-folder> [--sequence-store <path>]
// Reads codes.json and verdicts.json from the run folder and writes
// bundle_envelope.json plus bundle_publish_record.json beside them.
// Signing material comes from the Secure Vault route by environment
// name only. Values are never printed, logged or recorded. When the
// key configuration is incomplete the gate records
// signing_key_unavailable and this process exits non-zero. The
// board may still ship labelled ungated under the standing rule,
// and that day proves nothing for the bundle gate line. The gate
// is never bypassed silently.
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { publishBoardBundle } from './publish-gate.js';
import { createFileSequenceStore } from '../../board-chat/src/sequence-store.js';

const args = process.argv.slice(2);
const runDir = args.find((a) => !a.startsWith('--'));
const storeFlag = args.indexOf('--sequence-store');
const storePath = storeFlag >= 0 ? args[storeFlag + 1]
  : process.env.BUNDLE_PUBLISH_SEQUENCE_STORE
    || (runDir ? join(dirname(runDir), 'bundle_publish_sequence.json') : null);

if (!runDir) {
  console.error('usage: node publish-cli.js <run-folder> [--sequence-store <path>]');
  process.exit(2);
}

const readJson = (name) => {
  try { return JSON.parse(readFileSync(join(runDir, name), 'utf8')); }
  catch { return null; }
};
const codesJson = readJson('codes.json');
const verdictsDoc = readJson('verdicts.json') ?? {};
const selections = (Array.isArray(verdictsDoc.verdicts) ? verdictsDoc.verdicts : [])
  .filter((v) => v?.verdict === 'SELECTION')
  .map((v) => ({ fixtureId: v.eventId ?? null, rationale: v.rationale ?? null }));

const env = process.env;
const configured = [
  env.BUNDLE_PUBLISH_PRIVATE_KEY_PEM, env.BUNDLE_PUBLISH_KEY_ID,
  env.BUNDLE_PUBLISH_PUBLIC_KEY_PEM, env.BUNDLE_PUBLISH_KEY_NOT_BEFORE,
  env.BUNDLE_PUBLISH_KEY_NOT_AFTER,
].every((v) => typeof v === 'string' && v.trim().length > 0);

const now = new Date();
const issuedAt = now.toISOString();
// Expiry: end of the WAT day after the board date, so the early
// Overnight row stays readable. Stated in the publish record.
const boardMs = Date.parse(`${codesJson?.date ?? ''}T00:00:00Z`);
const expiresAt = new Date((Number.isNaN(boardMs) ? now.getTime() : boardMs)
  + 47 * 3600e3).toISOString();

const out = publishBoardBundle({
  codesJson, selections,
  privateKeyPem: configured ? env.BUNDLE_PUBLISH_PRIVATE_KEY_PEM : null,
  keyId: configured ? env.BUNDLE_PUBLISH_KEY_ID : null,
  keyring: configured ? [{
    keyId: env.BUNDLE_PUBLISH_KEY_ID,
    publicKeyPem: env.BUNDLE_PUBLISH_PUBLIC_KEY_PEM,
    notBefore: env.BUNDLE_PUBLISH_KEY_NOT_BEFORE,
    notAfter: env.BUNDLE_PUBLISH_KEY_NOT_AFTER,
  }] : [],
  sequenceStore: createFileSequenceStore(storePath),
  issuedAt, expiresAt,
  killSwitch: { enabled: env.BUNDLE_PUBLISH_KILL_SWITCH === '1' },
  envelopePath: join(runDir, 'bundle_envelope.json'),
  recordPath: join(runDir, 'bundle_publish_record.json'),
  now: () => now,
});

console.log(JSON.stringify({
  gate_result: out.record.gate_result,
  sequence: out.record.sequence,
  key_id: out.record.key_id,
  expires_at: out.record.expires_at,
  empty_categories: out.record.empty_categories,
  reasons: out.record.reasons,
}));
process.exit(out.published ? 0 : 1);
