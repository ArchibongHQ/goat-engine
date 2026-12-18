# Backup encryption scope proof (B32, 18 Dec 2026)

Items in scope: A45, Q07, Q40, Q73, Q75, F282 and G307, mostly
BUILT. The gap this closes is narrow. Restore evidence so far is
list only, encryption of the real off-machine backup is unproven,
and everything still sits in one bucket. This change builds and
tests the non-secret parts. It downloads nothing and it provisions
nothing.

What landed in `files/backup_to_r2.py`:

- Encryption gate, fail closed. `encryption_problems` accepts only
  AES-256-GCM with the key arriving through the secure route
  (Secure Vault) and a recorded key id. Any other key source, a
  missing key id, a weaker algorithm, or key material sitting in
  config or a manifest is refused. With
  `GOAT_BACKUP_REQUIRE_ENCRYPTION=1`, `upload_split` refuses before
  it mints any token unless valid encryption metadata is supplied
  for the already encrypted file, so plaintext cannot ship by
  accident once the key step is done. The daily job does not set
  that flag yet, because the key step is Peter's. Until he does it,
  the real backup stays unencrypted and this proof does not claim
  otherwise.
- Bucket and prefix split, checked in code. `validate_backup_config`
  requires separate buckets for backups, bundles and uploads,
  non-overlapping plain prefixes, and one token per bucket scoped
  to that bucket alone. Delete and admin rights are refused, token
  life is capped at 7200 seconds, and presigned GET is capped at
  900 seconds. The live single-bucket layout fails this check, as
  it should, until the split is provisioned.
- Restore check without downloading. `restore_manifest_problems`
  judges the manifest before any download: key inside the
  goat-backup prefix, whole-file and per-part sha256 shape, part
  order and naming, part sizes summing to the whole, encryption
  metadata when required, and every part plus the manifest object
  present in the object list at the recorded size and etag.
  `--restore-check <key>` runs it against the live list only. It
  downloads nothing and extracts nothing.

Proof: red first, 8 new tests failing on the missing functions and
on an upload that minted a token with encryption required. Then
green, the full backup suite at 22 tests. No secret was read, no
bucket was created, no token was minted by the tests, and no backup
data was downloaded.

Still gated, count 0 done here: Peter's yes for a real download and
extract restore, the encryption key through the secure route, and
provisioning the split buckets and scoped tokens. Counts stay as
Peter stated them: 37 DONE, 216 BUILT, 20 BLOCKED. This slice is
BUILT until merged and rerun on main, and the items stay mostly
BUILT until the gated live proof happens.
