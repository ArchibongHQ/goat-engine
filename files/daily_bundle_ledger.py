"""H6: hash-chained daily bundle ledger — shadow/flag only (14 Dec 2026).

Commit-before-kickoff / reveal-after: ``commit`` records only the SHA-256 of
the canonical daily bundle plus the previous entry's hash (the chain), so
the picks cannot be altered after results are known without breaking the
chain; ``reveal`` publishes the bundle and anyone can re-hash and verify.

Flag: GOAT_BUNDLE_LEDGER=shadow|on enables writing; anything else (default)
is a no-op. This module never blocks the board and is not wired into the
pipeline yet — wiring is a separate, reviewed step.

Signing: reuses the existing Ed25519 bundle signing (app/bundle-bridge,
Node) when a signer is supplied. In Python, ``ed25519_signer(pem_bytes)``
uses the ``cryptography`` package if installed; without it entries are
hash-chained but unsigned and say so (algorithm "none") — never silently
pretend to be signed. No key material is read from disk or committed here.
"""
import hashlib
import json
import os

GENESIS = "0" * 64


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


def commit(bundle, prev_hash=GENESIS, committed_at=None, signer=None):
    """Build a commitment entry. committed_at is an ISO timestamp (WAT);
    the caller must commit before the earliest kickoff in the bundle."""
    entry = {
        "date": bundle.get("date"),
        "bundle_hash": bundle_hash(bundle),
        "prev_hash": prev_hash,
        "committed_at": committed_at,
        "algorithm": "Ed25519" if signer else "none",
    }
    entry["entry_hash"] = hashlib.sha256(canonical(entry)).hexdigest()
    if signer:
        entry["signature"] = signer(bytes.fromhex(entry["entry_hash"]))
    return entry


def reveal(entry, bundle):
    """Verify a revealed bundle against its commitment."""
    return bundle_hash(bundle) == entry["bundle_hash"]


def verify_chain(entries):
    """Return a list of chain problems (empty = intact, in order)."""
    problems, prev = [], GENESIS
    for i, entry in enumerate(entries):
        if entry.get("prev_hash") != prev:
            problems.append(f"entry {i} ({entry.get('date')}): prev_hash break")
        body = {k: v for k, v in entry.items()
                if k not in ("entry_hash", "signature")}
        if hashlib.sha256(canonical(body)).hexdigest() != entry.get("entry_hash"):
            problems.append(f"entry {i} ({entry.get('date')}): entry_hash mismatch")
        prev = entry.get("entry_hash", prev)
    return problems


def append_entry(path, entry, env=None):
    """Append one entry as a JSON line. No-op (returns False) when the
    flag is off, so shadow wiring can never affect a live run by accident."""
    if not enabled(env):
        return False
    with open(path, "a") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")
    return True
