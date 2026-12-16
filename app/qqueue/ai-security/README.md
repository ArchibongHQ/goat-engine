# Q-queue slice 3: AI and security (Q45 to Q63)

Local, beta-ready build. Zero dependencies, Node 22 or newer. Nothing here
calls a provider, stores a secret, or touches money. Keys are injected by
the caller from the Secure Vault at runtime. Placeholder and gated items
are labelled in code and in `docs/GATED.md`.

Run: `npm test` and `npm run check:no-secrets`.

| Q | Item | Module | State |
|---|---|---|---|
| Q45 | Eval harness plus Pidgin set | `src/eval.mjs` | Done local; provider candidate gated |
| Q46 | Safe rendering | `src/render.mjs` | Done local |
| Q47 | OWASP map | `src/owasp.mjs`, `docs/OWASP-MAP.md` | Done local |
| Q48 | Confirmation integrity | `src/confirm.mjs` | Done local; key injection gated |
| Q49 | Screenshot pipeline | `src/screenshot.mjs` | Placeholder; capture and storage gated |
| Q50 | Token ceilings | `src/tokens.mjs` | Done local |
| Q51 | AI disclosure and model card | `src/disclosure.mjs`, `docs/MODEL-CARD.md` | Done local; provider names gated on accounts |
| Q52 | Capability broker and red team | `src/broker.mjs` | Done local |
| Q53 | Secrets rotation plan | `src/secrets-rotation.mjs` | Done local; rotation itself is owner step |
| Q54 | Privileged actions | `src/privileged.mjs` | Done local; refunds gated on money phase |
| Q55 | Auth hardening and MFA | `src/auth-hardening.mjs` | Policy done; MFA placeholder, IdP gated |
| Q56 | Headers and no-secrets CI check | `src/headers.mjs`, `scripts/check-no-secrets.mjs` | Done local; edge wiring gated |
| Q57 | Human approval | `src/approval.mjs` | Done local |
| Q58 | Webhook replay guard | `src/webhook.mjs` | Done local; secret injection gated |
| Q59 | Signing custody | `src/signing.mjs` | Helpers done; production key ceremony is owner step |
| Q60 | Pen test and disclosure | `src/pentest.mjs`, `docs/PENTEST-DISCLOSURE.md` | Plan done; test gated on live target and budget |
| Q61 | Abuse rules | `src/abuse.mjs` | Done local; chargeback rule gated on money phase |
| Q62 | Incident pack | `src/incident.mjs`, `docs/INCIDENT-PACK.md` | Done local; alert channel gated |
| Q63 | Adapter sandbox | `src/sandbox.mjs` | Done local |

Note on sources: checklist E and AUDIT-DECISION-QUEUE.md were not found in
the goat-engine tree at build time (searched `app/` and `docs/`). The Q
mapping above follows the order of items in the slice brief, which lists
exactly 19 items for Q45 to Q63. Reconcile against the queue file when it
lands; module boundaries make renumbering a docs-only change.
