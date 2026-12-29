# AI Mode consumed record HMAC signing

Approved by Peter 29 December 2026, Option B. The consumed
producer signs the provenance record with HMAC-SHA256, binding
board date, generation, acquired fixture identities, required
field universe, pack, evidence and apply digests, the consumed
record digest and the census counts. The caller verifies the
signature before opening the analysis gate. Enforced from the
first signed board. There is no warn-only mode and no
sign-anything command: the producer signs only a record it
derived from validated files.

## Credential placement, needed before merge goes live

1. Peter sets one secret, at least 32 random characters,
   through the Secure Vault capture page. Nobody pastes it in
   chat and nobody writes it into a file, the repo, a plan or
   a log.
2. This machine only. The HP computer and external coding
   agents do not hold it. A future server gets its own
   separate secret at deploy time.
3. The launcher injects it at run time as the
   GOAT_AIMODE_HMAC_SECRET environment value for the producer
   and caller processes only. Code reads that value and never
   prints it.
4. Missing, short or wrong secret refuses by name and the
   board waits. That is fail closed and correct.

## Rotation

Create the new secret in Secure Vault, switch producer and
caller together in one window, prove one isolated one-fixture
run with no subscriber codes, no stake and no bet, then retire
the old secret. A half-rotated pair refuses by name and never
opens the gate.

## Limit

Any process allowed to run the real producer with the secret
can sign. Trust narrows to the producer path. It does not
disappear. HMAC proves the consumed record came from that
path. It does not create missing data and it does not change
the hard gate: pending fields still block analysis.
