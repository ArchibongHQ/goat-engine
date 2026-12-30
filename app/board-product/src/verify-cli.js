// Verify a published bundle envelope cryptographically.
// Usage: node verify-cli.js <run-folder>
// Public key slots only, values never printed. Verifies at issue
// time so a checklist rerun after expiry does not fail a bundle
// valid when published. Scope: legacy Q43 13 categories plus early
// Overnight; featured 12 and the 51 surface are not in the bundle.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { createBundleConsumer } from './index.js';
const runDir = process.argv[2];
if (!runDir) { console.error('usage: node verify-cli.js <run-folder>'); process.exit(2); }
const env = process.env;
const configured = [env.BUNDLE_PUBLISH_PUBLIC_KEY_PEM, env.BUNDLE_PUBLISH_KEY_ID,
  env.BUNDLE_PUBLISH_KEY_NOT_BEFORE, env.BUNDLE_PUBLISH_KEY_NOT_AFTER]
  .every((v) => typeof v === 'string' && v.trim().length > 0);
if (!configured) { console.log(JSON.stringify({ ok: false, reason: 'public_key_unavailable' })); process.exit(1); }
let envelope;
try { envelope = JSON.parse(readFileSync(join(runDir, 'bundle_envelope.json'), 'utf8')); }
catch { console.log(JSON.stringify({ ok: false, reason: 'envelope_unreadable' })); process.exit(1); }
try {
  const out = createBundleConsumer({ keyring: [{
    keyId: env.BUNDLE_PUBLISH_KEY_ID,
    publicKeyPem: env.BUNDLE_PUBLISH_PUBLIC_KEY_PEM,
    notBefore: env.BUNDLE_PUBLISH_KEY_NOT_BEFORE,
    notAfter: env.BUNDLE_PUBLISH_KEY_NOT_AFTER,
  }] }).consume(envelope, { now: envelope.issuedAt });
  console.log(JSON.stringify({ ok: true, key_id: envelope.keyId,
    sequence: envelope.sequence, fingerprint: envelope.fingerprint,
    categories: out?.payload?.categories?.length ?? envelope.payload?.categories?.length ?? null }));
} catch (e) {
  console.log(JSON.stringify({ ok: false, reason: String(e.message || e).slice(0, 200) }));
  process.exit(1);
}
