# Vendor exit table

Free tiers must not become traps. An export path counts as proven
only after a real export was taken and read back. Until then the
Proof column says untested, honestly.

The per-vendor table lives in `app/beta-ops/docs/VENDOR-EXIT-TABLE.md`
and the machine-checkable copy in `app/qqueue/infra-obs/src/ops.mjs`
(`VENDOR_EXIT`, every entry `exportTested: false` at 17 Dec 2026).
This file is the proof log that closes the gap between the two.

## Export proof log

| Vendor | Export taken (WAT) | Read back how | Rows or objects | Proof |
|---|---|---|---|---|
| Host provider | - | - | - | untested |
| Cloudflare R2 | - | - | - | untested |
| Database (Neon) | - | - | - | untested |
| Clerk | - | - | - | untested |
| Paystack | - | - | - | untested |
| Bachs | - | - | - | untested |
| Resend | - | - | - | untested |
| Upstash | - | no durable data by design | - | untested |
| Sentry | - | - | - | untested |
| Umami | - | - | - | untested |
| Gemini | - | prompts and eval set in repo | - | untested |
| DeepSeek | - | same prompts, route log | - | untested |
| Telegram | - | - | - | untested |

Rule: flip `exportTested` to true in code only in the same change
that adds the dated row here. One without the other is not proof.
