"""Idempotent pipeline steps (Item 7).

Every step writes to a staging name, validates, then promotes
atomically with os.replace, and records a receipt carrying
input and output hashes. A rerun skips a finished step only
when its inputs are unchanged and the promoted output still
hashes to the receipt value, so a hand edited output is
redone instead of trusted. Booking carries an idempotency
key derived from the signed manifest hash, so a repeated
call returns the first result instead of a second code. The
booking seam receives the same key, so a provider that
honours idempotency keys also dedupes a crash between the
provider call and the ledger write. This module never books
anything by itself; the caller supplies the booking seam.
"""
from __future__ import annotations

import hashlib
import json
import os


class ReceiptError(ValueError):
    """A receipt, manifest, or signature did not verify."""


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def canonical_hash(obj):
    return hashlib.sha256(
        canonical_json(obj).encode("utf-8")).hexdigest()


def _unsigned(manifest):
    return {key: value for key, value in manifest.items()
            if key not in ("signature", "signer", "manifest_hash")}


def manifest_hash(manifest):
    return canonical_hash(_unsigned(manifest))


def sign_manifest(manifest, signer):
    """Stamp a content signature over the manifest hash.

    This binds the exact content to the named signer seat. It
    is a tamper evident content signature, not a public key
    signature; wiring a real signing key is a coordinator
    decision at the booking seam.
    """
    signed = dict(_unsigned(manifest))
    digest = manifest_hash(signed)
    signed["manifest_hash"] = digest
    signed["signer"] = signer
    signed["signature"] = hashlib.sha256(
        (digest + ":" + str(signer)).encode("utf-8")).hexdigest()
    return signed


def verify_signed_manifest(manifest):
    digest = manifest_hash(manifest)
    if manifest.get("manifest_hash") != digest:
        raise ReceiptError(
            "manifest content changed after signing; refusing")
    expected = hashlib.sha256(
        (digest + ":" + str(manifest.get("signer")))
        .encode("utf-8")).hexdigest()
    if manifest.get("signature") != expected:
        raise ReceiptError("manifest signature does not verify")
    return digest


def _write_atomic(path, payload):
    staging = path + ".staging"
    with open(staging, "w", encoding="utf-8") as handle:
        handle.write(canonical_json(payload))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(staging, path)


def _read_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


class StepRunner:
    """Run named steps with receipts under one root folder."""

    def __init__(self, root):
        self.root = root
        os.makedirs(os.path.join(root, "receipts"), exist_ok=True)

    def _output_path(self, name):
        return os.path.join(self.root, name + ".json")

    def _receipt_path(self, name):
        return os.path.join(self.root, "receipts", name + ".json")

    def run_step(self, name, inputs, fn, validate=None):
        """Return (output, skipped). Redo on changed inputs,
        missing output, or output that no longer matches its
        receipt. A step that raises leaves no receipt and no
        promoted output, so a resume redoes exactly that step.
        """
        input_hash = canonical_hash(inputs)
        output_path = self._output_path(name)
        receipt_path = self._receipt_path(name)
        if os.path.exists(receipt_path) \
                and os.path.exists(output_path):
            try:
                receipt = _read_json(receipt_path)
                output = _read_json(output_path)
            except (OSError, ValueError):
                receipt, output = None, None
            if receipt and receipt.get("input_hash") == input_hash \
                    and receipt.get("output_hash") \
                    == canonical_hash(output):
                return output, True
        output = fn(inputs)
        if not isinstance(output, dict):
            raise ReceiptError(
                "step %s must return a dict, got %s"
                % (name, type(output).__name__))
        json.loads(canonical_json(output))
        if validate is not None:
            validate(output)
        _write_atomic(output_path, output)
        _write_atomic(receipt_path, {
            "step": name,
            "input_hash": input_hash,
            "output_hash": canonical_hash(output),
            "scope": "board",
        })
        return output, False


class BookingLedger:
    """Exactly one booking result per signed manifest hash."""

    def __init__(self, path):
        self.path = path
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)

    def _load(self):
        if not os.path.exists(self.path):
            return {}
        try:
            return _read_json(self.path)
        except (OSError, ValueError) as error:
            raise ReceiptError(
                "booking ledger unreadable, refusing to book "
                "blind: %s" % error)

    def book(self, signed_manifest, book_fn):
        """Return (result, replayed). book_fn receives the
        idempotency key, which is the signed manifest hash,
        and the manifest. A repeat call for the same signed
        manifest returns the first result and never calls
        book_fn again. A changed manifest is a new manifest
        and needs its own signature."""
        key = verify_signed_manifest(signed_manifest)
        ledger = self._load()
        if key in ledger:
            return ledger[key], True
        result = book_fn(key, signed_manifest)
        ledger[key] = result
        _write_atomic(self.path, ledger)
        return result, False
