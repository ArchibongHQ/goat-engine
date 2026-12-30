# Slice A — Signed-bundle bridge (P1-21 to P1-24)
Local only, foundations waiver scope. No accounts, spend, subscriber data.
- src/schema.js — versioned allowlist, canonical JSON (P1-21)
- src/publisher.js — Ed25519 sign, fail-closed, kill switch (P1-22/P1-24)
- src/consumer.js — verify-before-read, in-query authorisation stub (P1-23)
- src/freshness.js — stale detection, watchdog (P1-24)
Dev keypair: generate locally, never commit (*.pem gitignored). Production
private key stays core-zone; app holds BUNDLE_SIGNING_PUBLIC_KEY only.
Run: node --test

This is the api allowlist contract, not the Q43 publish gate.
The canonical Q43 contract is the board-product envelope.
