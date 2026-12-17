# Deploy restore fail-closed proof, 17 Dec 2026 WAT

Owner: Peter Archibong (ArchibongHQ)

Counts unchanged: total 273, DONE 34, BUILT 219, BLOCKED 20.
Offline proof moves no count. Nothing was bought, deployed public,
reconnected or sent. No secret value was read or written.

## Real gap found and fixed

The payments store already refused corrupt state at boot. The local
database file did the opposite. createLocalDb caught any parse error
and booted with an empty database.

On the volume that file is the app state until Neon is live: users,
sessions, checkouts, entitlements and webhook dedupe memory. A torn
backup copy restored over it would have booted healthy and empty.
Health would stay green, every pass would vanish, and a replayed
webhook could grant twice because the dedupe list was gone. The
first save after boot would overwrite the bad copy, so the evidence
of what the backup held would be lost too.

The fresh-boot proof had a matching hole. It backed up only the
database file, and the restore boot reused the same payments path,
so the payments half of the backup was never restored or checked.

## Fix

- createLocalDb refuses a file that exists but is torn, empty, not
  an object, or carries a known collection that is not an array.
  The error names local_db_corrupt and the collection, never a
  value. The refused file is left byte for byte untouched. Only a
  missing file starts empty. Unknown keys survive a restore, so a
  backup from a newer build still loads.
- Saves are atomic and owner only, same shape as the payments
  store: unique temp file at mode 0600, fsync, rename, fsync the
  folder. A crash mid save leaves the old or the new state, never
  a torn file. The file holds password hashes and session hashes,
  so world readable was wrong on its own.
- deploy/proof-local.mjs now backs up both state files with
  checksums, restores them onto fresh paths, signs in on restored
  state, proves a torn copy exits at boot with local_db_corrupt,
  then rolls back to the previous good copy and checks counts.
- deploy/DEPLOY.md states the restore rule and the rollback order:
  stop, previous good copy back, boot, health and counts, keep the
  refused file until the good copy serves.

## Proof

node --test app/public-app/test/deploy-restore-failclosed.test.mjs

4 tests: corrupt shapes refuse and leave the file untouched, a
missing file starts empty and unknown keys survive, a restored
backup keeps sign in, entitlement and webhook dedupe so a replay
grants nothing twice, and the app boot itself refuses a corrupt
restored database. The tests failed before the fix and pass after.

node deploy/proof-local.mjs

14 steps green, exit 0: fresh staging boot, headers, register, sign
in, board, chat gates, billing 403 without legal acceptance,
checkout writes the payments store, backup of both files with
matching checksums, restore boot on fresh paths with envMode
staging, sign in on restored state, corrupt copy refused with exit
1, rollback to the previous good copy.

## Item mapping, all stay BUILT

Backup, restore and rollback items under Q07, Q37, Q40, Q65 and
Q75: the offline restore path now fails closed and the drill covers
both state files. Paystack test money and webhook items 17, 80,
102, 103, 111, 192: webhook dedupe memory survives a restore and a
replay after restore grants nothing. No item moves: each still
needs the real off-machine backup, a dated restore from it, the
public URL and live webhook delivery to prove.

## Exact blockers left, unchanged

Buy word for the domain and the Hetzner host. Docker image build on
the server, since this VM has no Docker. Real off-machine backup
and restore with measured recovery time. Public TLS, DNS, real
phone proof, Paystack and Telegram webhooks on the public URL.
Vendor keys and reconnects through Secure Vault for the production
flip. Each holds its items in BUILT.
