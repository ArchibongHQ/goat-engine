# Defter transactional email

Recorded 23 December 2026. Templates live in `src/email.js` as one named
set: `support_ack`, `support_reply`, `welcome`, `trial_started`,
`pass_activated`, `pass_expiring`, `pass_expired`, `payment_receipt`,
`referral_credit`, `self_exclusion_confirmed`, `export_ready`,
`account_deleted` and `legal_notice`.

Rules:

- Defter brand in every subject and footer. No pick and no booking code
  ever travels by email; the Free Trial slip shows one time in the app.
- Support replies stay in the in-app support thread, reference shape
  `SUP-YYYYMMDD-0000`. Email only says a reply is waiting.
- Instant acknowledgement for all tiers: Odogwu instant, Obong Owo
  within 4 hours. JJC and Free Trial have no support. The legal mailbox
  is owner only and never auto-acknowledged.
- Sender domain proof is blocked: the domain is not bought yet, so no
  sender address is claimed in code. The caller supplies `from` only
  after the domain is bought and its mail records (SPF, DKIM, DMARC) are
  verified with the provider. Without transport or a verified sender the
  emailer returns `unavailable` and sends nothing.
- Transport is injected. No key and no network live in this module; the
  provider key stays in the Secure Vault when live wiring lands.
