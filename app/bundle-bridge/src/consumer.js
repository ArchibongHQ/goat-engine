// P1-23 Consumer: verify before any read; authorisation inside the query.
import { verify } from 'node:crypto';
import { validateBundle, canonicalJson } from './schema.js';
export function verifyEnvelope(envelope, publicKeyPem) {
  if (!envelope?.bundle || !envelope?.signature) throw new Error('missing envelope/signature');
  if (envelope.algorithm !== 'Ed25519') throw new Error('unsupported signature algorithm');
  validateBundle(envelope.bundle);
  const ok = verify(null, Buffer.from(canonicalJson(envelope.bundle)), publicKeyPem,
    Buffer.from(envelope.signature, 'base64'));
  if (!ok) throw new Error('signature verification failed');
  return envelope.bundle;
}
export function queryFixture(envelope, publicKeyPem, fixtureId, auth) {
  // Authorisation inside the retrieval query (guardrails 9-10 stub):
  // no authenticated principal, no data — checked before any bundle read.
  if (!auth?.userId) throw new Error('authorisation required');
  const bundle = verifyEnvelope(envelope, publicKeyPem);
  const fixture = bundle.fixtures.find(f => f.id === fixtureId);
  if (!fixture) return { status: 'not_in_catalogue', message: "Not in today's catalogue." };
  return {
    status: 'ok', fixture: structuredClone(fixture),
    selections: structuredClone(bundle.selections.filter(s => s.fixtureId === fixtureId)),
  };
}
