# 27-point pre-launch security checklist, local build evidence

Run 16 Dec 2026 WAT against the local beta-ops pack and App CI shape.
States: Verified, Fixed, Open: Peter, N/A with reason. Target 0 critical
open locally. Staging and production points stay open until deploy, and
are named, not smoothed over.

1. Authentication: N/A in this pack, owned by auth slice. Clerk shape only.
2. API keys hidden: Verified. Env names only in status, logs and docs,
   adversarial tests prove configured values never print.
3. Database locked down: Open: Peter. Neon RLS proof at deploy, gated.
4. HTTPS enforced: Verified in shape. R2 presign refuses http endpoints,
   HSTS header present. Live redirect proof gated on domain.
5. Passwords hashed: N/A here, no password storage in this pack.
6. Server-side validation: Verified locally. Email shape, synthetic seed
   and OpenAPI validators reject bad input in tests.
7. XSS blocked: Verified in shape. CSP without unsafe-inline or wildcard,
   frame-ancestors none, validator fails otherwise.
8. Suspicious activity logged: Verified locally. Allowlist structured logs
   with trace ids; review surface at deploy.
9. Admin routes locked: Open: Peter. CODEOWNERS plus Tunnel and Access
   decision recorded; live admin auth proof gated on deploy.
10. Parameterized queries: Verified in metrics SQL, no string-built SQL
    in this pack.
11. Environment variables checked: Verified in scope. Secret scan in CI
    covers app/ source files (source extensions listed in
    OPS-SECURITY.md Q56, tests included, short named fixture allowlist);
    examples are names only. Files outside app/ and git history are not
    covered, see item 24.
12. Rate limiting: Verified locally. Limiter denies over limit with retry
    time; Upstash shape recorded for deploy.
13. CORS restricted: Open: Peter. No server in this pack; policy is
    same-origin only, proven when the app server is wired at deploy.
14. Security headers: Verified. DAST prep scan passes, missing headers fail.
15. Session cookies: N/A here, owned by auth slice.
16. CSRF: N/A here, no state-changing routes in this pack.
17. Password reset expiry: N/A here, owned by auth slice.
18. File uploads restricted: Verified in shape. R2 presign capped at 900
    seconds, bucket split and EXIF strip recorded in Q73.
19. Prices verified server-side: N/A here, owned by payments slice.
    Claims gate and cost caps are the local money guards.
20. Debug off in production: Verified in shape. Sentry envelope carries
    redacted message and route only, no stack or context dump.
21. Vulnerable dependencies: Verified. Zero dependencies in this package,
    SBOM emitted in scan from every package.json under app/.
22. Unused packages removed: Verified. Nothing to remove, zero deps.
23. No exposed files: Verified locally in scope. Scan covers app/
    source files as item 11; in host compose the app service is read-only,
    cap-dropped and no-new-privileges, while the db service is local shape
    only (floating tag, no digest pin, no hardening flags) and the default
    app digest is a placeholder, not a valid digest. Deployed file
    exposure is unproven until deploy.
24. Git history scanned: Open, not done. The CI scan blocks new leaks in
    app/ source; no history scan has run. Full history scan is owed at
    the staging gate. Known limit: the pattern scan misses space-split
    or concatenated secrets in source.
25. Leaked key revoked and rotated: Open: Peter. Rotation calendar check
    built; any real leak is his revocation step, flagged at once.
26. Full review across auth, secrets, data, inputs, files, payments,
    headers, packages: Verified for this pack scope, gaps named above.
27. Test every fix and report: Verified locally. 32 ops-security tests
    plus the package suite, this file is the report. Hosted CI must
    pass on the exact head before merge, so CI green is not claimed
    from local proof alone.

Critical open locally: 0. Open: Peter items are deploy, domain, keys and
settings steps, listed in OPS-SECURITY.md gated section.
