# Security checklist touchpoints — Slice A (27-point)
2 Keys: Verified design — private key core-zone, dev keys gitignored, public verify key only in app.
3 Data lockdown: Verified — allowlist by construction, engine internals cannot publish.
8 Logging: Verified stub — publish/fail-closed/kill-switch log + alert hooks; live channel later.
10 Parameterized queries: N/A local slice — no SQL; in-query authorisation stub present.
20 Debug off: N/A — library, no debug endpoints.
26/27 Review+test: reviewer tests separate from author tests; see test/reviewer.test.js.
Open: Peter — production key custody, live alert channel, repo creation to push.
