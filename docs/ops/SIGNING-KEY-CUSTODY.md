# Signing key custody and rotation drill (Q59)

Decision needed before first publish: KMS or HSM, or two encrypted
offline copies held apart. Until that decision is recorded here with
a date, custody is unproven and publishing stays gated.

## Custody record (fill at creation, no key material here)
- Key id and public key fingerprint:
- Created (date, time WAT, machine):
- Copy 1 location type and holder:
- Copy 2 location type and holder:
- Passphrase holders (names only, never the passphrase):

## Quarterly drill
1. Restore one copy on a clean machine.
2. Sign a test payload, verify with the published public key.
3. Wipe the machine copy. Record date, time WAT, result, drill lead.

## Compromise runbook
1. Stop publishing. Flip the bundle kill switch.
2. Revoke trust in the old public key in the consumer config.
3. Generate a new key pair, record custody above, re-sign releases.
4. Tell users in the incident pack voice. Start the breach clock
   if personal data may be affected; counsel confirms wording.
