# Live-proof engine harness (Section A)

Deterministic contract checks for the Section A engine checklist items
that were local or placeholder. It validates one shipped-run bundle
(JSON) per board day and reports PASS, INSUFFICIENT or FAIL per item,
with the exact live gate still owed. It calls no vendor, books nothing,
sends nothing, and stores no key. Only a bundle with
`fixtureOnly: false` exactly can be `proven`; `true`, a string, or a
missing flag can pass contracts but `proven` stays false. Missing or
malformed evidence fails closed and never crashes the harness: types
are strict (a string `"true"` or `"-0.5"` is malformed, not coerced),
day fields must be real `YYYY-MM-DD` calendar days, stamps must be
ISO instants with a timezone and are compared as instants, and
probabilities must lie in [0, 1].

Run:

```bash
LEDGER_KEY=<from Secure Vault at run time> node src/cli.mjs <bundle.json>
node --test --test-concurrency=1 test/engine.test.mjs test/review.test.mjs
```

Exit 1 if any item FAILs. INSUFFICIENT exits 0 with `proven: false`;
that means the harness is ready and the live gate has not happened yet.

## Bundle contract

Top level: `boardDate`, `fixtures` (eventId list), `slips` (id, kind,
labelled, legs with fixtureId, market, lbEv), plus one block per item:
`xg`, `presentation`, `calibration`, `shadow`, `harm`, `nbCorners`,
`dixonColes`, `registry`, `karpathy`, `signedLedger`, `scoredShare`,
`boardReview`. `fixtures/bundle.json` is the worked example and the
test fixture; it is synthetic and labelled as such.

Guards on every bundle: a slips block must be present; never an
Under leg in any spelling (`Under2.5`, `UNDER_2.5`, `under-2.5-goals`
all count); negative lower-bound EV legs only on a labelled Lottery
slip; at most 50 legs per slip; a leg with missing or mistyped
fields fails the guard.

## Per item: what is checked, exact live gate

| Item | Harness check | Live gate still owed |
| --- | --- | --- |
| xG join | Coverage by eventId, report date equals board date, stale or missing FAILs, failed-and-disclosed is INSUFFICIENT, invented, duplicate, unknown-fixture or negative-xG rows FAIL, picks hashes present and unchanged | Peter decision: credit top-up or free source promotion. Then one real shipped run, coverage above 0, same-day report |
| Main-chat presentation | Exactly one ledger record for the board date, non-empty hash matches presented bundle | Next real final board presented once in main chat, record written by the delivery path and read back |
| Calibration | Brier, log loss, ECE over scored picks; probabilities in [0, 1], real calendar days counted, fitted claim refused below 30 scored days | About 30 scored days of real picks. Until then interim band map only, no proven edge |
| Corners and APWin shadow | Corners flag OFF, rows labelled shadow with real days, no shadow fixture on a live slip under any leg label, scored days counted | 7 scored shadow days plus the other promotion bars, then Peter promotion decision |
| Goals-rich harm monitor | Real pairs only, synthetic and duplicate quarantined, verdict refused below 30 | Paired feed flowing daily until 30 real pairs |
| Harm paired feed | Same ingestion path as harm monitor; board line `harm paired n/30` in evidence | Daily real pairs, count printed on the board each day |
| NB corners rows | Negative binomial pmf recomputed from shipped mean and dispersion, numeric entries matching to 1e-6 and covering at least 95 percent of the distribution | Rows present in one real shipped run audit file, harness run on that file |
| Dixon-Coles rows | Tau-corrected square matrix recomputed from positive lambdas and a rho that keeps probabilities non-negative, must match to 1e-9 and sum to 1 | Rows present in one real shipped run audit file, harness run on that file |
| Hypothesis registry | File-backed registry, atomic write via unique temp file and rename, non-negative integer keeps, valid instant stamps, every hypothesis revalidated | Registry read and written by one real nightly run |
| Karpathy Loop | Nightly runs stamped with valid instant, non-negative revalidated count and registry write-back; verifier role refused in any capitalisation; a refused run mutates nothing and duplicate results count once | One real nightly cycle in the run log, no verifier role |
| Signed pre-kickoff ledger | HMAC over the canonical (key-sorted) entry verifies, entry board date matches, bundle hash matches, publishedAt before earliest kickoff as instants | Signing key in Secure Vault, fingerprint published before kickoff on a real board day |
| Scored-share coverage | Daily percent, floor 95 percent held 7 consecutive calendar days; repeated or gapped days do not count | Percent reported daily on real boards until the floor holds |
| Board review loop | Every withheld day has cause, fix, regression test and gateWeakened exactly false; any truthy gateWeakened FAILs | Each real withheld day closed in the run record, gate never weakened |

## Wiring owed by coordinator

The daily run must emit the bundle JSON from the shipped run folder
and call the CLI before delivery, treating FAIL as withheld. That
wiring touches shared pipeline files and is deliberately not done in
this slice. Until it lands, these items are harness-ready, not proven.
