# Secret handling (P1-06)

- Values live only in Muse Secure Vault capture -> server secret storage on the
  box (0600, outside repo, outside web root). Never in chat, git, logs, or
  client bundles.
- `.env.example` lists names only. `NEXT_PUBLIC_*` is public by definition.
- Bundle signing private key stays in the core zone; app holds only
  `BUNDLE_SIGNING_PUBLIC_KEY` (verify).
- Board fingerprint signing (B25): the Ed25519 private key is a 0600
  file outside the repo, named only by `GOAT_BUNDLE_SIGNING_KEY_FILE`
  in the pipeline environment. `GOAT_BUNDLE_SIGNING=required` makes an
  unsigned board fail closed. The public key is published for pinning;
  receipts carry it but checkers must pin the published copy.
- CI secret scan: `scripts/lint.mjs` pattern gate now; dedicated scanner joins
  when dependencies land. Findings are triaged, never silently ignored (P1-07).
- Any key that appears in chat/logs/git is revoked and rotated immediately
  (security checklist item 25); deletion alone is never the fix.
