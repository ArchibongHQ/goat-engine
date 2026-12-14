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

Signing reuses the existing Ed25519 bundle signing (app/bundle-bridge,
Node) when a signer is supplied. In Python, ``ed25519_signer(pem)`` /
``ed25519_verifier(pem)`` use the ``cryptography`` package if installed;
without it entries are hash-chained but unsigned and say so (algorithm
"none") — never silently pretend to be signed. No key material is read
from disk by the library functions or committed here; the CLI reads a
public key only when the operator passes one.

Known limit: a hash chain detects edits, reordering and mid-chain
deletion, but not truncation of the tail. Anchoring the head hash
outside this file (the subscriber-publish step) is deliberately out of
scope here — record-only until that decision is taken.
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

GENESIS = "0" * 64
COMMITMENT = "bundle_commitment"
RESULTS = "results"


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def bundle_hash(bundle):
    return hashlib.sha256(canonical(bundle)).hexdigest()


def enabled(env=None):
    return (env or os.environ).get("GOAT_BUNDLE_LEDGER", "off") in ("shadow", "on")


def ed25519_signer(private_key_pem):
    """Return a signer callable using `cryptography` if present, else None."""
    try:
        from cryptography.hazmat.primitives import serialization
    except ImportError:
        return None
    key = serialization.load_pem_private_key(private_key_pem, password=None)
    return lambda data: key.sign(data).hex()


def ed25519_verifier(public_key_pem):
    """Return verifier(data_bytes, signature_hex) -> bool, or None when
    `cryptography` is unavailable (callers must say signatures were not
    checked, never imply they passed)."""
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.exceptions import InvalidSignature
    except ImportError:
        return None
    key = serialization.load_pem_public_key(public_key_pem)

    def verify(data, signature_hex):
        try:
            key.verify(bytes.fromhex(signature_hex), data)
            return True
        except (InvalidSignature, ValueError):
            return False

    return verify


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
        if done:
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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify", help="verify the whole chain")
    v.add_argument("ledger")
    v.add_argument("--public-key", help="Ed25519 public key PEM file")
    for name in ("reveal", "reveal-results"):
        r = sub.add_parser(name, help=f"check a revealed payload ({name})")
        r.add_argument("ledger")
        r.add_argument("payload", help="JSON file: bundle or results")
        r.add_argument("--date", help="entry date (default: payload date)")
    args = ap.parse_args(argv)
    try:
        entries = load_entries(args.ledger)
    except ValueError as e:
        print(f"LEDGER: FAIL — {e}", file=sys.stderr)
        return 1
    if args.cmd == "verify":
        verifier = None
        if args.public_key:
            verifier = ed25519_verifier(open(args.public_key, "rb").read())
            if verifier is None:
                print("LEDGER: FAIL — cryptography unavailable, signatures "
                      "cannot be checked", file=sys.stderr)
                return 1
        problems = verify_chain(entries, verifier=verifier)
        signed = sum(1 for e in entries if e.get("algorithm") == "Ed25519")
        if problems:
            for p in problems:
                print(f"LEDGER: FAIL — {p}", file=sys.stderr)
            return 1
        print(f"LEDGER: OK — {len(entries)} entries, chain intact, "
              f"{signed} Ed25519-signed"
              + ("" if verifier else " (signatures not checked)"))
        return 0
    with open(args.payload, encoding="utf-8") as f:
        payload = json.load(f)
    date = args.date or (payload.get("date") if isinstance(payload, dict) else None)
    kind = COMMITMENT if args.cmd == "reveal" else RESULTS
    entry = latest(entries, kind, date)
    if entry is None:
        print(f"LEDGER: FAIL — no {kind} entry for {date}", file=sys.stderr)
        return 1
    ok = reveal(entry, payload) if kind == COMMITMENT else reveal_results(entry, payload)
    print(f"LEDGER: {'OK' if ok else 'FAIL'} — {kind} {date} "
          f"{'matches' if ok else 'does NOT match'} entry {entry['entry_hash'][:12]}…")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
