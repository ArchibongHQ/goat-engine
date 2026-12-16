// Q59: signing custody. Roles and ceremony rules, plus sign and verify
// helpers that take keys as arguments. Production keys live in the vault
// or core zone; this module never generates or stores a production key.
import { sign as cryptoSign, verify as cryptoVerify } from "node:crypto";

export const CUSTODY_POLICY = Object.freeze({
  algorithm: "Ed25519",
  privateKeyLocation: "core zone or Secure Vault only; never in repo, app bundle or chat",
  publicKeyLocation: "app bundle and published verification page",
  custodians: ["Peter (owner)"],
  ceremony: [
    "Generate on an offline or vault-managed device, witnessed",
    "Record fingerprint, date and custodian in the custody log",
    "Publish the public key and fingerprint before first signed board",
    "Back up encrypted; test restore before relying on it",
    "Rotate on schedule (Q53) or immediately on suspected exposure",
    "Revoke by publishing a signed revocation note and the successor fingerprint",
  ],
  gated: "production key generation and custody are owner steps",
});
export function signPayload(payload, privateKey) {
  return cryptoSign(null, Buffer.from(JSON.stringify(payload)), privateKey).toString("base64url");
}
export function verifyPayload(payload, signatureB64, publicKey) {
  try {
    return cryptoVerify(null, Buffer.from(JSON.stringify(payload)), publicKey, Buffer.from(signatureB64, "base64url"));
  } catch { return false; }
}
