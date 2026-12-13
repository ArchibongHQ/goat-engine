# GOAT AI app — 27-point security checklist tracker (P1-35)

States: Fixed / Verified / Open / Open: Peter / N/A with reason. Target 0 critical open at Phase 1 exit. Updated 13 Dec 2026 (WAT), Agent 5 foundations. Never mark Verified from memory — evidence column required.

| # | Check | State | Evidence / next |
|---|---|---|---|
| 1 | Proper authentication | Open: Peter | Clerk account/keys pending; design: server-side rules via Clerk, home-page sign-in (Slice C/D) |
| 2 | API keys hidden | Verified (Slice A) | Private signing key core-zone only, dev keys gitignored, public verify key in app; Secure Vault route for all keys |
| 3 | Database locked down | Open | Neon pending; Drizzle schema + RLS local design (Slice B); bundle allowlist verified Slice A |
| 4 | HTTPS enforced | Open | Live-only: Cloudflare/domain pending (Peter buys usegoatai.com later) |
| 5 | Passwords hashed | N/A (design) | Clerk-managed; no passwords stored by app — verify at Clerk setup |
| 6 | Server-side form validation | Open | Slice C design; bundle schema validation verified Slice A |
| 7 | XSS blocked | Open | Slice C: output escaping, no unsanitised HTML; legal shells are static markdown, no raw HTML injection path |
| 8 | Suspicious activity logged | Verified stub | Slice A publish/fail/kill-switch log + alert hooks; live channel later |
| 9 | Admin routes locked | Open | Slice C admin skeleton auth+role every route, mock locally |
| 10 | Parameterized queries | N/A local | No SQL in Slice A/legal; Drizzle parameterized by construction (Slice B) |
| 11 | Env vars checked | Open | Slice B .env.example names-only + secret scan |
| 12 | Rate limiting | Open | Design: auth/sensitive endpoints; live at hosting |
| 13 | CORS restricted | Open | Live-only; never * with credentials |
| 14 | Security headers | Open | P1-13 edge config as code (Slice B/C) |
| 15 | Session cookies secure | Open | HttpOnly/Secure/SameSite design with Clerk (Slice C/D) |
| 16 | CSRF protection | Open | Slice C design for state-changing requests |
| 17 | Password reset expiry | N/A (design) | Clerk-managed; verify short-lived single-use at setup |
| 18 | File uploads restricted | N/A | No uploads in Phase 1 foundations scope; revisit if added |
| 19 | Prices verified server-side | Open: Peter | Phase 2 money, gated on counsel/registration/Paystack/Bachs; never trust browser amounts |
| 20 | Debug mode off | Verified (Slice A) | Library, no debug endpoints; prod config check at hosting |
| 21 | Vulnerable dependencies updated | Open | Slice B CI dep scan; Slice A zero dependencies |
| 22 | Unused packages removed | Verified (Slice A) | Zero dependencies in bundle-bridge |
| 23 | No exposed files | Open | Slice B secret/exposed-file scan in CI; .gitignore covers keys/env |
| 24 | Git history secret scan | Open | Slice B CI; no private keys in Slice A tree (verified) |
| 25 | Leaked key revoked/rotated | Open: Peter | Rule recorded; rotation is Peter's step for his accounts, flag immediately |
| 26 | Full security review | Open | This tracker + Slice A touchpoints; full pass at P1-35 exit |
| 27 | Test every fix and report | Verified (partial) | Slice A 76/76; exit-suite skeleton in app/exit-suite; full suite at P1-34 |

Critical open at foundations stage: none live (no money, no subscriber data, site private, waivers W1–W6). All Open items gate Phase 1 exit / live wiring, not local foundations.
