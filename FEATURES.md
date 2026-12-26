# Features inventory, Defter

Status of this file: landed at the repository root as FEATURES.md beside SECURITY-CHECKLIST.md, through its own serial slot after fresh review and Peter approval of these exact bytes. The approval record binds the file hash, landing date, and slot. Inventory only, taken from lane478 and lane701 packets, with inventory state dated 25 December 2026, except the Arbiter row updated 26 December 2026. Vendor states and other rows stale after their dates and must be re-read before audit reliance. Landing closes no checklist item.

This inventory records what surfaces exist in the repository and what state the packets prove. It claims nothing live, nothing deployed, nothing launched, and nothing proven for subscribers. Production does not exist, the domain is not bought, vendor proof is development, test, or local seam scope only, and launch is no-go with zero of 133 audit findings proven closed. The eight-issue halt stands and codes stay zero.

## Surfaces in the repository

| Surface | Where it sits | State the packets prove |
|---|---|---|
| Board pipeline and slip building | Repository engine files | Built and merged in parts, held reflection and board proof still owed, no shippable board generated under the halt |
| Arbiter reconciliation | Repository engine files | Exact-final coverage proven landed at 9199374f on 26 December 2026, held fixture and exact-final coverage 27 of 27 with codes zero. That closes no checklist row here. Zero of the eight gated issues are fully done, and the halt stands |
| Website and public app | app/web-home, app/public-app | Repository copy only, no deployed surface, no public link byte proof, domain not bought |
| Subscriber dashboard | app/user-dashboard | Repository surface only, no production readback, subscriber proof owed |
| Admin and God Mode | app/admin, app/admin-ui, app/liveproof-admin | Repository surfaces only, owner route refusal proof owed at the security audit |
| API and backend | app/api, app/backend | Local seams only, no deployed production API |
| Auth | app/auth, Clerk | Clerk development scope, decided shape social plus phone and username, production configuration readback owed |
| Payments | app/payments, Paystack | Paystack test scope ping only, no live money, test chain transcripts owed |
| Database | app/db, Neon | Migration run, Data API off, policy readback and second-account proof owed |
| Email | app/email, Resend | Send-only key scope, domain verification owed |
| Deploy shapes | deploy, Coolify and local compose | Shapes recorded, not deployed production, hosting and domain decisions still Peter gates |
| Security tooling | .security scanner and baseline, root SECURITY.md, docs threat model | Presence recorded only. SECURITY-CHECKLIST.md and FEATURES.md landed at the repository root in the same serial slot. That presence proves no checklist item passes, and all 47 checklist rows stay Unknown Open |

## Vendor state, development and test scope only

| Vendor | Recorded state | What it does not prove |
|---|---|---|
| Clerk | Development app, social plus phone and username shape decided | Production auth, cookie flags, rate limits, or bot protection |
| Neon | Migration run, Data API off | Row policies deny by default or second-account isolation |
| Resend | Send-only key | Domain verified sending in production |
| Upstash | Local seam | Production rate limiting on auth endpoints |
| Sentry | Local seam proof event | Production error handling or debug mode off |
| Umami | Local seam | Production analytics behaviour |
| Cloudflare R2 | Scoped bucket seam, archives recorded unencrypted | Encrypted backup or restore proof |
| Paystack | Test scope ping | Live payment, webhook, refund, or reconciliation proof |
| Gemini | Naming and testing route | Judge accuracy, quota, or launch model proof |
| Token Pass | Decided, nothing bought | Kimi judge availability or any paid route |
| Cloudflare DNS | Chosen, domain not bought | HTTPS, headers, or any live readback |

## What this inventory is for

When the closeout audit runs, each surface above maps to checklist rows in SECURITY-CHECKLIST.md beside this file at the repository root. A surface appearing here proves existence in the repository only. It never proves the surface is live, secure, or ready to sell. Rows move out of Unknown Open only on named evidence graded by an Audit lane separate from the Builder, or on a Peter waiver naming the exact item and an expiry. No waiver is recorded today.
