# Secret handling (P1-06)

- Values live only in Muse Secure Vault capture -> server secret storage on the
  box (0600, outside repo, outside web root). Never in chat, git, logs, or
  client bundles.
- `.env.example` lists names only. `NEXT_PUBLIC_*` is public by definition.
- Bundle signing private key stays in the core zone; app holds only
  `BUNDLE_SIGNING_PUBLIC_KEY` (verify).
- CI secret scan: `scripts/lint.mjs` pattern gate now; dedicated scanner joins
  when dependencies land. Findings are triaged, never silently ignored (P1-07).
- Any key that appears in chat/logs/git is revoked and rotated immediately
  (security checklist item 25) — deletion alone is never the fix.
