# Data processing agreement register, draft (Q111)

Owner: Peter Archibong (ArchibongHQ)
Status: DRAFT, 17 Dec 2026. No lawyer opinion exists yet. Counsel
verifies every line before live money or live personal data at scale.
Entity name, registration number and privacy contact are bracketed
until incorporation and counsel settle them.

Operating entity: [OPERATING ENTITY LEGAL NAME - to be completed from the verified CAC record before live money; no entity name is claimed in this draft].

One row per processor. Status stays draft or not signed until a real
contract or accepted terms exist. Counsel verifies each row.

| Processor | Purpose | Data | Region (draft) | DPA status |
|---|---|---|---|---|
| Clerk | Sign-in | Account identity | To confirm at contract | Not signed |
| Neon | Database | Account, entitlement, support records | To confirm at contract | Not signed |
| Hetzner (planned host) | Hosting | All service data | To confirm at purchase | Not signed, host not bought |
| Cloudflare | DNS, tunnel, access | Traffic metadata | Global edge | Not signed |
| Resend | Email | Email address, message | To confirm | Not signed |
| Upstash | Rate limits, queues | Counters, job payloads | To confirm | Not signed |
| PostHog | Analytics, consent gated | Usage events | To confirm | Not signed |
| Sentry | Error reports | Error context, redacted | To confirm | Not signed |
| Paystack | Payment | Payment reference, amount | Nigeria | Provider terms, counsel to verify |
| Bachs | Payment, second rail | Payment reference, amount | To confirm | Not signed |
| Gemini | Assistant model, primary | Chat text | To confirm, training terms apply | Provider terms, counsel to verify |
| DeepSeek | Assistant model, fallback | Chat text, no personal data | China storage, training opt-out | Provider terms, counsel to verify |
| Telegram | Board delivery | Channel id, board text | Global | Provider terms |

Change rule: a new processor, region or purpose updates this register,
the RoPA and the subprocessors page in the same change, before use.
