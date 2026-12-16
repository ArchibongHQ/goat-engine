# Deploy runbook placeholder

Decided stack, recorded only: Hetzner VPS Frankfurt plus storage,
Coolify or Dokploy deploys, Umami analytics, Microsoft Clarity,
Metabase dashboards. Vendors: Neon, Clerk, Resend, Upstash, Sentry,
R2. Gemini free Nigeria primary, DeepSeek fallback with no personal
data. Paystack and Bachs hosted checkout after rebrand name.

Order at deploy, after Peter picks the rebrand name:
1. Provision host, private admin access, firewall, backups to R2.
2. Inject every key from Secure Vault into the platform secret store.
3. Run database migration and row level security proof on Neon.
4. Deploy app and worker, check /ready is green before traffic.
5. Telegram webhook mode with secret, test /link and billing gate.
6. Smoke test chat per tier, payments webhook, Challenge, Code Hub.
7. Turn on Sentry alerts, Umami, Clarity, Metabase, cost alerts.
8. Restore test from R2 backup before beta invites go out.

Until then: local beta only, $0 spend, placeholders labelled.
