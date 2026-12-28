"""Tamper-evident results ledger (H6 / P2-3, 14 Dec 2026).

Hash-chained, append-only, record-only: nothing here publishes to
subscribers. Two entry kinds share one chain in ``bundle_ledger.jsonl``:

- ``bundle_commitment`` — written pre-kickoff on board build. Records
  only the SHA-256 of the canonical daily bundle, the previous entry's
  hash, the earliest kickoff in the bundle and whether the commitment
  landed before it, so picks cannot be altered after results are known
  without breaking the chain. A same-date re-commit of a *different*
  bundle is a new entry naming the entry it ``supersedes`` (the
  correction trail stays visible); re-committing the identical bundle
  is idempotent and appends nothing.
- ``results`` — written after settlement. Records the SHA-256 of the
  canonical results payload and the ``bundle_entry_hash`` it settles,
  so the revealed results are chained to the pre-kickoff commitment.

Reveal/verify tooling (CLI, read-only):

    python3 daily_bundle_ledger.py verify <ledger.jsonl> [--public-key pem]
    python3 daily_bundle_ledger.py reveal <ledger.jsonl> <bundle.json>
    python3 daily_bundle_ledger.py reveal-results <ledger.jsonl> <results.json> --date YYYY-MM-DD

Signing is real Ed25519 (B25 / A58 / Q10). The private key is never in
code, chat or git: it arrives only through the Secure Vault route as a
0600 file outside the repo, named by ``GOAT_BUNDLE_SIGNING_KEY_FILE``.
``signer_from_env`` refuses a missing, world-readable, in-repo or
non-Ed25519 key, and ``GOAT_BUNDLE_SIGNING=required`` refuses to commit
unsigned at all. Without a key (and without required mode) entries are
hash-chained but unsigned and say so (algorithm "none"); they never
verify as public proof. The signing itself uses the ``cryptography``
package when installed, else Node stdlib crypto (the same runtime the
bundle bridge signs with); the key reaches Node on stdin only, never
argv, env or a file this module writes.

Public proof records, written next to the ledger in the run folder:

- ``fingerprint_receipt.json`` (``write_receipt``): the commitment
  entry, its signature and the public key, safe to publish before
  kickoff. ``verify_receipt`` fails closed: unsigned, late or unknown
  kickoff, a tampered entry, a bad signature, or no pinned public key
  supplied by the checker all fail. The embedded public key alone is
  self-asserted, so a checker must pin the published key.
- ``fingerprint_score.json`` (``score_against_fingerprint``): binds the
  day's ``scores.json`` hash to the pre-kickoff commitment through a
  chained ``results`` entry, so the score can be checked against the
  fingerprint that was published before kickoff.

Peter step to turn signing on: store an Ed25519 private key through
the Secure Vault capture, place it as a 0600 file outside the repo,
set ``GOAT_BUNDLE_SIGNING_KEY_FILE`` to that path in the pipeline
environment, publish the matching public key where checkers can pin
it, then set ``GOAT_BUNDLE_SIGNING=required`` so an unsigned board
fails instead of shipping.

Known limit: a hash chain detects edits, reordering and mid-chain
deletion, but not truncation of the tail. Publishing the receipt
before kickoff is the anchor; until a public surface carries it, the
receipt file plus the board render are the record.
"""
import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

GENESIS = "0" * 64
COMMITMENT = "bundle_commitment"
RESULTS = "results"
RECEIPT_FILE = "fingerprint_receipt.json"
SCORE_FILE = "fingerprint_score.json"
KEY_FILE_ENV = "GOAT_BUNDLE_SIGNING_KEY_FILE"
SIGNING_ENV = "GOAT_BUNDLE_SIGNING"
PETER_STEP = (
    "store an Ed25519 private key through the Secure Vault capture, "
    "place it as a 0600 file outside the repo, set "
    "GOAT_BUNDLE_SIGNING_KEY_FILE to that path in the pipeline "
    "environment, and publish the matching public key for pinning")


class SigningError(ValueError):
    """Signing was required or configured but cannot be done safely."""


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def bundle_hash(bundle):
    return hashlib.sha256(canonical(bundle)).hexdigest()


def enabled(env=None):
    return (env or os.environ).get("GOAT_BUNDLE_LEDGER", "off") in ("shadow", "on")


_NODE_CRYPTO = r"""
const {createPrivateKey, createPublicKey, sign, verify} =
  require('node:crypto');
let input = '';
process.stdin.on('data', d => input += d);
process.stdin.on('end', () => {
  try {
    const req = JSON.parse(input);
    const data = Buffer.from(req.data_hex || '', 'hex');
    if (req.mode === 'sign') {
      const key = createPrivateKey(req.pem);
      if (key.asymmetricKeyType !== 'ed25519') throw new Error('key type');
      process.stdout.write(JSON.stringify({
        signature: sign(null, data, key).toString('hex'),
        public_key_pem: createPublicKey(key).export(
          {type: 'spki', format: 'pem'})}));
    } else if (req.mode === 'verify') {
      const key = createPublicKey(req.pem);
      if (key.asymmetricKeyType !== 'ed25519') throw new Error('key type');
      const sig = Buffer.from(req.signature_hex || '', 'hex');
      process.stdout.write(JSON.stringify(
        {valid: verify(null, data, key, sig)}));
    } else if (req.mode === 'public') {
      const key = createPrivateKey(req.pem);
      if (key.asymmetricKeyType !== 'ed25519') throw new Error('key type');
      process.stdout.write(JSON.stringify({public_key_pem:
        createPublicKey(key).export({type: 'spki', format: 'pem'})}));
    } else {
      throw new Error('mode');
    }
  } catch (e) {
    process.stderr.write('ed25519 operation refused\n');
    process.exit(3);
  }
});
"""


def _node_ed25519(mode, pem, data=b"", signature_hex=""):
    """One Ed25519 operation through Node stdlib crypto. The key PEM
    travels on stdin only. Any failure raises SigningError with no key
    material in the message (fail closed, never a silent unsigned)."""
    if isinstance(pem, bytes):
        pem = pem.decode("utf-8", "strict")
    payload = json.dumps({"mode": mode, "pem": pem,
                          "data_hex": data.hex(),
                          "signature_hex": signature_hex})
    try:
        out = subprocess.run(["node", "-e", _NODE_CRYPTO], input=payload,
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        raise SigningError(
            "Ed25519 runtime unavailable (node): %s" % type(e).__name__)
    if out.returncode != 0:
        raise SigningError(
            "Ed25519 %s refused: key is missing, malformed or not "
            "Ed25519" % mode)
    try:
        return json.loads(out.stdout)
    except ValueError:
        raise SigningError("Ed25519 %s returned no usable result" % mode)


def _cryptography_key(private_key_pem):
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey)
    except ImportError:
        return None
    try:
        key = serialization.load_pem_private_key(
            private_key_pem, password=None)
    except Exception:
        raise SigningError(
            "signing key is malformed or not an unencrypted PEM key")
    if not isinstance(key, Ed25519PrivateKey):
        raise SigningError("signing key is not Ed25519")
    return key


def ed25519_signer(private_key_pem):
    """Return signer(data_bytes) -> signature hex. Raises SigningError
    on a bad or non-Ed25519 key; never returns a pretend signer."""
    key = _cryptography_key(private_key_pem)
    if key is not None:
        return lambda data: key.sign(data).hex()
    # Prove the key works now, not at board time.
    _node_ed25519("public", private_key_pem)
    return lambda data: _node_ed25519(
        "sign", private_key_pem, data)["signature"]


def ed25519_verifier(public_key_pem):
    """Return verifier(data_bytes, signature_hex) -> bool. Raises
    SigningError on a bad or non-Ed25519 public key, so a checker can
    never mistake an unchecked signature for a checked one."""
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PublicKey)
        from cryptography.exceptions import InvalidSignature
    except ImportError:
        # Prove the key parses now; a bad signature is False, not raise.
        _node_ed25519("verify", public_key_pem, b"probe", "00" * 64)

        def verify_node(data, signature_hex):
            try:
                return bool(_node_ed25519(
                    "verify", public_key_pem, data,
                    signature_hex)["valid"])
            except SigningError:
                return False

        return verify_node
    try:
        key = serialization.load_pem_public_key(public_key_pem)
    except Exception:
        raise SigningError("public key is malformed PEM")
    if not isinstance(key, Ed25519PublicKey):
        raise SigningError("public key is not Ed25519")

    def verify(data, signature_hex):
        try:
            key.verify(bytes.fromhex(signature_hex), data)
            return True
        except (InvalidSignature, ValueError):
            return False

    return verify


def public_key_pem(private_key_pem):
    """Matching public key PEM (safe to publish) for a private key."""
    key = _cryptography_key(private_key_pem)
    if key is not None:
        from cryptography.hazmat.primitives import serialization
        return key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return _node_ed25519("public", private_key_pem)["public_key_pem"]


def signer_from_env(env=None):
    """(signer, public_key_pem, status) from the secure key route.

    No key file named: unsigned, unless GOAT_BUNDLE_SIGNING=required,
    which raises with the exact Peter step. A key file named but
    missing, readable by group/other, inside the repo, or not Ed25519
    always raises: a configured signer that silently goes unsigned is
    the failure this gate exists to stop."""
    env = os.environ if env is None else env
    path = (env.get(KEY_FILE_ENV) or "").strip()
    if not path:
        if (env.get(SIGNING_ENV) or "").strip().lower() == "required":
            raise SigningError(
                "GOAT_BUNDLE_SIGNING=required but %s is unset; Peter "
                "step: %s" % (KEY_FILE_ENV, PETER_STEP))
        return None, None, "unsigned_key_missing"
    path = os.path.expanduser(path)
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.abspath(path).startswith(repo + os.sep):
        raise SigningError(
            "signing key file is inside the repo; it must live outside "
            "the repo as a 0600 file from the Secure Vault route")
    try:
        mode = stat.S_IMODE(os.stat(path).st_mode)
    except OSError:
        raise SigningError(
            "signing key file named by %s does not exist; Peter step: %s"
            % (KEY_FILE_ENV, PETER_STEP))
    if mode & 0o077:
        raise SigningError(
            "signing key file permissions are %04o; chmod 600 it "
            "(owner only) before signing" % mode)
    with open(path, "rb") as f:
        pem = f.read()
    return ed25519_signer(pem), public_key_pem(pem), "signed"


def _parse_ts(value):
    """ISO timestamp -> aware datetime, or None. Naive values are read
    as WAT (UTC+1, the pipeline's clock) rather than guessed as UTC."""
    if not value or not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        from datetime import timedelta
        dt = dt.replace(tzinfo=timezone(timedelta(hours=1)))
    return dt


def _seal(entry, signer):
    entry["entry_hash"] = hashlib.sha256(canonical(entry)).hexdigest()
    if signer:
        entry["signature"] = signer(bytes.fromhex(entry["entry_hash"]))
    return entry


def commit(bundle, prev_hash=GENESIS, committed_at=None, signer=None,
           earliest_kickoff=None, supersedes=None):
    """Build a pre-kickoff commitment entry. ``committed_before_kickoff``
    is True/False when both timestamps parse, else None (unknown is
    recorded as unknown, never as a pass)."""
    committed, kickoff = _parse_ts(committed_at), _parse_ts(earliest_kickoff)
    entry = {
        "kind": COMMITMENT,
        "date": bundle.get("date"),
        "bundle_hash": bundle_hash(bundle),
        "picks": len(bundle.get("picks") or []),
        "prev_hash": prev_hash,
        "committed_at": committed_at,
        "earliest_kickoff": earliest_kickoff,
        "committed_before_kickoff": (
            committed < kickoff if committed and kickoff else None),
        "supersedes": supersedes,
        "algorithm": "Ed25519" if signer else "none",
    }
    return _seal(entry, signer)


def results_entry(date, results, bundle_entry_hash, prev_hash=GENESIS,
                  committed_at=None, signer=None):
    """Build a results entry chained to the commitment it settles."""
    entry = {
        "kind": RESULTS,
        "date": date,
        "results_hash": bundle_hash(results),
        "bundle_entry_hash": bundle_entry_hash,
        "prev_hash": prev_hash,
        "committed_at": committed_at,
        "algorithm": "Ed25519" if signer else "none",
    }
    return _seal(entry, signer)


def reveal(entry, bundle):
    """Verify a revealed bundle against its commitment."""
    return bundle_hash(bundle) == entry.get("bundle_hash")


def reveal_results(entry, results):
    """Verify revealed results against their results entry."""
    return bundle_hash(results) == entry.get("results_hash")


def verify_chain(entries, verifier=None):
    """Return a list of chain problems (empty = intact, in order).

    Detects edited fields, reordering, mid-chain deletion, duplicate
    entry hashes, dangling supersedes/results references, and — when a
    verifier callable is supplied — bad or missing Ed25519 signatures.
    Entries written before entry kinds existed count as commitments."""
    problems, prev, seen = [], GENESIS, {}
    for i, entry in enumerate(entries):
        label = f"entry {i} ({entry.get('date')}, {entry.get('kind', COMMITMENT)})"
        if entry.get("prev_hash") != prev:
            problems.append(f"{label}: prev_hash break")
        body = {k: v for k, v in entry.items()
                if k not in ("entry_hash", "signature")}
        if hashlib.sha256(canonical(body)).hexdigest() != entry.get("entry_hash"):
            problems.append(f"{label}: entry_hash mismatch (tampered field?)")
        if entry.get("entry_hash") in seen:
            problems.append(f"{label}: duplicate entry_hash")
        if entry.get("supersedes") and entry["supersedes"] not in seen:
            problems.append(f"{label}: supersedes unknown entry")
        if entry.get("kind") == RESULTS:
            ref = seen.get(entry.get("bundle_entry_hash"))
            if ref is None:
                problems.append(f"{label}: results settle unknown commitment")
            elif ref.get("date") != entry.get("date"):
                problems.append(f"{label}: results date != commitment date")
        if verifier is not None and entry.get("algorithm") == "Ed25519":
            sig = entry.get("signature")
            if not sig:
                problems.append(f"{label}: Ed25519 entry missing signature")
            elif not verifier(bytes.fromhex(entry["entry_hash"]), sig):
                problems.append(f"{label}: Ed25519 signature invalid")
        seen[entry.get("entry_hash")] = entry
        prev = entry.get("entry_hash", prev)
    return problems


def load_entries(path):
    """Strict JSONL load: a corrupt line raises, never silently skips
    (a skipped line is exactly how a deletion would hide)."""
    if not os.path.exists(path):
        return []
    entries = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if line.strip():
                try:
                    entries.append(json.loads(line))
                except ValueError as e:
                    raise ValueError(f"{path}:{n}: corrupt ledger line: {e}")
    return entries


def append_entry(path, entry, env=None):
    """Append one entry as a JSON line. No-op (returns False) when the
    flag is off, so shadow wiring can never affect a live run by accident."""
    if not enabled(env):
        return False
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")
    return True


def _append_chained(path, build, env):
    """Verify the existing chain before extending it: appending to a
    broken chain would launder the tamper into a valid-looking head."""
    entries = load_entries(path)
    problems = verify_chain(entries)
    if problems:
        raise ValueError("refusing to append to a broken ledger chain: "
                         + "; ".join(problems))
    entry, duplicate = build(entries)
    if duplicate is not None:
        return duplicate, False
    return entry, append_entry(path, entry, env=env)


def append_commitment(path, bundle, committed_at=None, signer=None,
                      env=None, earliest_kickoff=None):
    """Commit a bundle to the ledger file. Returns (entry, written).
    Identical same-date re-commit returns the existing entry unwritten;
    a different same-date bundle supersedes the previous commitment."""
    def build(entries):
        prev = entries[-1]["entry_hash"] if entries else GENESIS
        prior = [e for e in entries
                 if e.get("kind", COMMITMENT) == COMMITMENT
                 and e.get("date") == bundle.get("date")]
        if prior and prior[-1].get("bundle_hash") == bundle_hash(bundle):
            # Idempotent, unless this run can sign and the prior entry
            # could not: then a signed superseding entry is the proof
            # upgrade, never a silent unsigned pass.
            if not signer or prior[-1].get("algorithm") == "Ed25519":
                return None, prior[-1]
        return commit(bundle, prev_hash=prev, committed_at=committed_at,
                      signer=signer, earliest_kickoff=earliest_kickoff,
                      supersedes=prior[-1]["entry_hash"] if prior else None), None
    return _append_chained(path, build, env)


def append_results(path, date, results, committed_at=None, signer=None,
                   env=None):
    """Chain settled results to the latest commitment for ``date``.
    Returns (entry, written); identical re-append is idempotent, and
    results with no commitment to settle are refused."""
    def build(entries):
        prior = [e for e in entries
                 if e.get("kind", COMMITMENT) == COMMITMENT
                 and e.get("date") == date]
        if not prior:
            raise ValueError(f"no bundle commitment for {date} to settle")
        done = [e for e in entries if e.get("kind") == RESULTS
                and e.get("date") == date
                and e.get("results_hash") == bundle_hash(results)]
        if done and (not signer
                     or done[-1].get("algorithm") == "Ed25519"):
            return None, done[-1]
        prev = entries[-1]["entry_hash"] if entries else GENESIS
        return results_entry(date, results, prior[-1]["entry_hash"],
                             prev_hash=prev, committed_at=committed_at,
                             signer=signer), None
    return _append_chained(path, build, env)


def latest(entries, kind, date):
    hits = [e for e in entries if e.get("kind", COMMITMENT) == kind
            and e.get("date") == date]
    return hits[-1] if hits else None


def public_receipt(entry, public_key=None):
    """Publishable receipt for one commitment entry. Carries no secret:
    hashes, times, the signature and the public key only. An unsigned
    or late entry gets an honest status, never a proof claim."""
    signed = (entry.get("algorithm") == "Ed25519"
              and bool(entry.get("signature")))
    if signed and entry.get("committed_before_kickoff") is True:
        status = "signed_pre_kickoff"
    elif signed:
        status = "signed_not_proven_pre_kickoff"
    else:
        status = "unsigned_no_public_proof"
    receipt = {
        "kind": "public_fingerprint_receipt",
        "date": entry.get("date"),
        "bundle_hash": entry.get("bundle_hash"),
        "entry_hash": entry.get("entry_hash"),
        "prev_hash": entry.get("prev_hash"),
        "picks": entry.get("picks"),
        "committed_at": entry.get("committed_at"),
        "earliest_kickoff": entry.get("earliest_kickoff"),
        "committed_before_kickoff": entry.get("committed_before_kickoff"),
        "algorithm": entry.get("algorithm"),
        "signed": signed,
        "proof_status": status,
        "public_key_pem": public_key,
        "entry": dict(entry),
        "verify": ("pin the published public key, recompute entry_hash "
                   "as sha256 of the canonical entry without entry_hash "
                   "and signature, then check the Ed25519 signature "
                   "over the entry_hash bytes"),
    }
    if not signed:
        receipt["peter_step"] = PETER_STEP
    return receipt


def verify_receipt(receipt, pinned_public_key=None):
    """Problems list for a public receipt; empty means signed proof.
    Fails closed on unsigned, late, tampered, bad signature, and on a
    missing pinned key (the embedded key is self-asserted)."""
    problems = []
    entry = receipt.get("entry") if isinstance(receipt, dict) else None
    if not isinstance(entry, dict):
        return ["receipt has no entry"]
    body = {k: v for k, v in entry.items()
            if k not in ("entry_hash", "signature")}
    if hashlib.sha256(canonical(body)).hexdigest() != entry.get("entry_hash"):
        problems.append("entry_hash mismatch (tampered entry?)")
    if receipt.get("entry_hash") != entry.get("entry_hash"):
        problems.append("receipt entry_hash does not match entry")
    if entry.get("algorithm") != "Ed25519" or not entry.get("signature"):
        problems.append("entry is unsigned (algorithm %s); no public proof"
                        % entry.get("algorithm"))
    if entry.get("committed_before_kickoff") is not True:
        problems.append("commitment not proven before earliest kickoff")
    if not pinned_public_key:
        problems.append(
            "no pinned public key supplied; the embedded key alone "
            "proves nothing")
    elif entry.get("signature"):
        pinned = (pinned_public_key.encode()
                  if isinstance(pinned_public_key, str)
                  else pinned_public_key)
        embedded = receipt.get("public_key_pem")
        if embedded and embedded.strip() != pinned.decode().strip():
            problems.append("embedded public key != pinned public key")
        try:
            verifier = ed25519_verifier(pinned)
        except SigningError as e:
            problems.append(str(e))
        else:
            try:
                ok = verifier(bytes.fromhex(entry["entry_hash"]),
                              entry["signature"])
            except (ValueError, TypeError):
                ok = False
            if not ok:
                problems.append("Ed25519 signature invalid")
    return problems


def _write_json_atomic(path, doc):
    """Write doc as JSON to path through an exclusive temp inode.

    Inputs: target path and the JSON document. Outputs: none.
    Failure behaviour: the temp is an exclusive mkstemp inode in
    the target folder, so a planted link at the old fixed temp
    name or at the target is never written through. Existing
    permission bits are preserved with special bits masked, a new
    file gets 0o644, and a failed write removes only its own
    temp, keeps the old target, and re-raises. Bytes stay exactly
    as before: json indent 1, sort_keys, one trailing newline.
    No folder is created, so a missing target folder raises as
    the old fixed name open did.
    """
    text = json.dumps(doc, indent=1, sort_keys=True) + "\n"
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder,
                               prefix=".daily-bundle-ledger-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_receipt(run_dir, entry, public_key=None):
    """Write fingerprint_receipt.json in the run folder. Returns
    (path, receipt)."""
    receipt = public_receipt(entry, public_key)
    path = os.path.join(run_dir, RECEIPT_FILE)
    _write_json_atomic(path, receipt)
    return path, receipt


def score_against_fingerprint(run_dir, date, env=None, committed_at=None):
    """Bind the day's scores.json to its pre-kickoff commitment.

    Appends (idempotently) a chained results entry signed the same way
    as the commitment, and writes fingerprint_score.json naming both
    hashes. Refuses when scores or the commitment are missing, or the
    scores are for another date: a score with no fingerprint to check
    against is not recorded as checked."""
    env = dict(os.environ if env is None else env)
    env.setdefault("GOAT_BUNDLE_LEDGER", "on")
    scores_path = os.path.join(run_dir, "scores.json")
    if not os.path.exists(scores_path):
        raise FileNotFoundError(
            "no scores.json in %s; nothing to score against the "
            "fingerprint" % run_dir)
    with open(scores_path, encoding="utf-8") as f:
        scores = json.load(f)
    if isinstance(scores, dict) and scores.get("date") not in (None, date):
        raise ValueError("scores.json is for %s, not %s"
                         % (scores.get("date"), date))
    ledger_path = os.path.join(run_dir, "bundle_ledger.jsonl")
    entries = load_entries(ledger_path)
    commitment = latest(entries, COMMITMENT, date)
    if commitment is None:
        raise ValueError(
            "no bundle commitment for %s in %s; the score cannot be "
            "checked against a fingerprint that was never committed"
            % (date, ledger_path))
    signer, public_key, status = signer_from_env(env)
    entry, written = append_results(
        ledger_path, date, scores,
        committed_at=committed_at or datetime.now(timezone.utc).isoformat(),
        signer=signer, env=env)
    signed = entry.get("algorithm") == "Ed25519" and bool(
        entry.get("signature"))
    record = {
        "kind": "score_against_fingerprint",
        "date": date,
        "scores_file": "scores.json",
        "scores_hash": entry.get("results_hash"),
        "commitment_entry_hash": commitment.get("entry_hash"),
        "bundle_hash": commitment.get("bundle_hash"),
        "commitment_algorithm": commitment.get("algorithm"),
        "committed_before_kickoff":
            commitment.get("committed_before_kickoff"),
        "results_entry_hash": entry.get("entry_hash"),
        "results_written": written,
        "algorithm": entry.get("algorithm"),
        "signed": signed,
        "signing_status": status,
        "proof_status": (
            "signed_pre_kickoff"
            if signed and commitment.get("algorithm") == "Ed25519"
            and commitment.get("committed_before_kickoff") is True
            else "unsigned_no_public_proof"),
        "public_key_pem": public_key,
        "scored_at": entry.get("committed_at"),
    }
    if record["proof_status"] != "signed_pre_kickoff":
        record["peter_step"] = PETER_STEP
    _write_json_atomic(os.path.join(run_dir, SCORE_FILE), record)
    return record



def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify", help="verify the whole chain")
    v.add_argument("ledger")
    v.add_argument("--public-key", help="Ed25519 public key PEM file")
    v.add_argument("--require-signed", action="store_true",
                   help="fail if any entry is unsigned")
    for name in ("reveal", "reveal-results"):
        r = sub.add_parser(name, help="check a revealed payload (%s)" % name)
        r.add_argument("ledger")
        r.add_argument("payload", help="JSON file: bundle or results")
        r.add_argument("--date", help="entry date (default: payload date)")
    rc = sub.add_parser("receipt", help="write the public receipt record")
    rc.add_argument("--run-dir", required=True)
    rc.add_argument("--date", required=True)
    vr = sub.add_parser("verify-receipt",
                        help="verify a public receipt against a pinned key")
    vr.add_argument("receipt")
    vr.add_argument("--public-key", required=True,
                    help="pinned Ed25519 public key PEM file")
    sc = sub.add_parser("score",
                        help="score scores.json against the fingerprint")
    sc.add_argument("--run-dir", required=True)
    sc.add_argument("--date", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "receipt":
            entries = load_entries(
                os.path.join(args.run_dir, "bundle_ledger.jsonl"))
            entry = latest(entries, COMMITMENT, args.date)
            if entry is None:
                print("LEDGER: FAIL - no commitment for %s" % args.date,
                      file=sys.stderr)
                return 1
            _signer, public_key, _status = signer_from_env()
            path, receipt = write_receipt(args.run_dir, entry, public_key)
            print("LEDGER: receipt %s proof_status=%s"
                  % (path, receipt["proof_status"]))
            return 0 if receipt["proof_status"] == "signed_pre_kickoff" else 1
        if args.cmd == "verify-receipt":
            with open(args.receipt, encoding="utf-8") as f:
                receipt = json.load(f)
            with open(args.public_key, "rb") as f:
                pinned = f.read()
            problems = verify_receipt(receipt, pinned)
            for problem in problems:
                print("LEDGER: FAIL - %s" % problem, file=sys.stderr)
            if problems:
                return 1
            print("LEDGER: OK - receipt signed pre-kickoff, entry %s"
                  % receipt["entry_hash"][:12])
            return 0
        if args.cmd == "score":
            record = score_against_fingerprint(args.run_dir, args.date)
            print("LEDGER: score record proof_status=%s commitment=%s"
                  % (record["proof_status"],
                     record["commitment_entry_hash"][:12]))
            return 0 if record["proof_status"] == "signed_pre_kickoff" else 1
        entries = load_entries(args.ledger)
    except (ValueError, OSError) as e:
        print("LEDGER: FAIL - %s" % e, file=sys.stderr)
        return 1
    if args.cmd == "verify":
        verifier = None
        try:
            if args.public_key:
                with open(args.public_key, "rb") as f:
                    verifier = ed25519_verifier(f.read())
        except (ValueError, OSError) as e:
            print("LEDGER: FAIL - %s" % e, file=sys.stderr)
            return 1
        problems = verify_chain(entries, verifier=verifier)
        signed = sum(1 for e in entries if e.get("algorithm") == "Ed25519")
        if signed and verifier is None:
            problems.append(
                "%d Ed25519 entries but no --public-key supplied; "
                "signatures unchecked is not a pass" % signed)
        if args.require_signed and signed != len(entries):
            problems.append(
                "%d of %d entries unsigned; --require-signed fails closed"
                % (len(entries) - signed, len(entries)))
        if problems:
            for problem in problems:
                print("LEDGER: FAIL - %s" % problem, file=sys.stderr)
            return 1
        print("LEDGER: OK - %d entries, chain intact, %d Ed25519-signed"
              % (len(entries), signed))
        return 0
    with open(args.payload, encoding="utf-8") as f:
        payload = json.load(f)
    date = args.date or (payload.get("date")
                         if isinstance(payload, dict) else None)
    kind = COMMITMENT if args.cmd == "reveal" else RESULTS
    entry = latest(entries, kind, date)
    if entry is None:
        print("LEDGER: FAIL - no %s entry for %s" % (kind, date),
              file=sys.stderr)
        return 1
    ok = (reveal(entry, payload) if kind == COMMITMENT
          else reveal_results(entry, payload))
    print("LEDGER: %s - %s %s %s entry %s"
          % ("OK" if ok else "FAIL", kind, date,
             "matches" if ok else "does NOT match",
             entry["entry_hash"][:12]))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
