# Refill slice 2 proof, 17 Dec 2026

Owner: Peter Archibong (ArchibongHQ)
Strict DONE governs. Nothing here moves the count: total 273, DONE 34,
BUILT 219, BLOCKED 20. Localhost proof stays BUILT.

Claimed after PR 574 to 579, avoiding the running board, ticket
verbs, onboarding, conversion and dashboard slices. Seven items,
each wired into the localhost app on 8788, not a new placeholder:

- Ref 76 Promise 19 priority queue. Chat job status now carries
  lane, position, queued total, ETA and a five minute starvation
  cap flag. The chat page shows lane and position. Gate left:
  measured queue times under real load after deploy.
- Ref 77 Promise 20 community. Read-only announcements at
  /community and /api/community/announcements. Posting returns 405.
  No invented winners or counts. Gate left: discussion only if it
  earns its place after beta.
- Ref 97 Q17 never list. Served at /never and /api/never-list with
  the same words as docs/never-list.md. Status stays draft unsigned
  on the page. Gate left: owner signature.
- Ref 124 Q46 safe rendering. Every innerHTML interpolation of
  server or user data in the app page now passes through esc, and
  copy and report buttons use data attributes instead of inline
  code built from a slip code or entry id. Gate left: browser
  device check on the deployed surface.
- Ref 134 Q56 security headers. Content Security Policy now ships
  on every response, locked to this origin, object and framing
  denied. Inline handlers still need unsafe-inline, named in code.
  A test scans the client page for secret-shaped strings. Gate
  left: move inline handlers to addEventListener, then drop
  unsafe-inline, and prove headers at the edge after deploy.
- Ref 163 Q86 PWA. Manifest, icon and service worker served.
  The worker caches only the shell and public pages. API traffic
  is network only, so private and money data is never cached.
  Gate left: throttled Android and install proof on a real device,
  web push after deploy.
- Ref 184 Q109 OpenAPI. OpenAPI 3.1 catalogue generated from one
  route table, served at /api/openapi.json behind auth. A test pins
  every listed path to a route in server.mjs. Gate left: schema
  level request and response bodies, validated in CI at deploy.

No spend, no secrets, no vendor call was made for this slice.
