// P1-22 Signed publisher, fail-closed. P1-24 kill switch.
import { sign } from 'node:crypto';
import { validateBundle, canonicalJson } from './schema.js';
export function createStore() { return { current: null, publishCount: 0 }; }
const safe = fn => { try { fn(); } catch { /* alert/log failure must not crash publisher */ } };
export function publishBundle({ bundle, privateKeyPem, store, alert = () => {}, killSwitch = { enabled: false }, log = () => {} }) {
  if (!killSwitch || killSwitch.enabled) { safe(() => log('publish blocked: kill switch')); return { published: false, reason: 'kill_switch' }; }
  try { validateBundle(bundle); }
  catch (e) {
    safe(() => alert({ type: 'allowlist_violation', error: e.message }));
    safe(() => log(`publish failed closed: ${e.message}`));
    return { published: false, reason: 'allowlist_violation', error: e.message };
  }
  let signature;
  try { signature = sign(null, Buffer.from(canonicalJson(bundle)), privateKeyPem).toString('base64'); }
  catch (e) {
    safe(() => alert({ type: 'signing_failure', error: e.message }));
    safe(() => log(`publish failed closed: signing ${e.message}`));
    return { published: false, reason: 'signing_failure', error: e.message };
  }
  store.current = { bundle: structuredClone(bundle), signature, algorithm: 'Ed25519' };
  store.publishCount += 1;
  safe(() => log(`published bundle ${bundle.validForDate} v${bundle.schemaVersion}`));
  return { published: true };
}
