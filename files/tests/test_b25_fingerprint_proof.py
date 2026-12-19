"""B25 / A58 / Q10: signed pre-kickoff public fingerprint proof.

Real Ed25519 signing with a key supplied only through a 0600 file
outside the repo (Secure Vault route), a public receipt record, and a
score-against-fingerprint record. Unsigned or late boards must never
verify as proof.

Run: python3 -m unittest tests.test_b25_fingerprint_proof (from files/)
"""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daily_bundle_ledger as ledger  # noqa: E402
import p0_live  # noqa: E402

ON = {"GOAT_BUNDLE_LEDGER": "on"}


def bundle(date="2026-12-19"):
    return {"date": date,
            "picks": [{"eventId": "sr:match:1", "market": "1X2",
                       "outcome": "Home", "odds": 1.8}]}


def keypair():
    out = subprocess.run(
        ["node", "-e",
         "const {generateKeyPairSync}=require('node:crypto');"
         "const k=generateKeyPairSync('ed25519');"
         "process.stdout.write(JSON.stringify({"
         "priv:k.privateKey.export({type:'pkcs8',format:'pem'}),"
         "pub:k.publicKey.export({type:'spki',format:'pem'})}))"],
        capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    doc = json.loads(out.stdout)
    return doc["priv"].encode(), doc["pub"]


class FingerprintProofTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = self.tmp.name
        self.ledger_path = os.path.join(self.run_dir, "bundle_ledger.jsonl")
        self.priv, self.pub = keypair()
        # The signer guard refuses key files inside the repo, and the
        # suite runner points TMPDIR at tests/tmp inside the tree.
        # The test key therefore lives outside the repo, like the
        # real Secure Vault route, but not on /tmp: that tmpfs is
        # 512MB and other work fills it (19 Dec 2026 ENOSPC, 7
        # errors). A private cache dir on home disk serves instead.
        key_base = os.path.join(os.path.expanduser("~"), ".cache",
                                "goat-test-keys")
        os.makedirs(key_base, mode=0o700, exist_ok=True)
        self.key_tmp = tempfile.TemporaryDirectory(
            prefix="goat-test-key-", dir=key_base)
        self.key_file = os.path.join(self.key_tmp.name, "signing-key.pem")
        with open(self.key_file, "wb") as f:
            f.write(self.priv)
        os.chmod(self.key_file, 0o600)
        self.env = dict(ON, GOAT_BUNDLE_SIGNING_KEY_FILE=self.key_file)

    def tearDown(self):
        self.key_tmp.cleanup()
        self.tmp.cleanup()

    def commit_signed(self):
        signer, pub, status = ledger.signer_from_env(self.env)
        self.assertEqual(status, "signed")
        self.assertEqual(pub.strip(), self.pub.strip())
        entry, written = ledger.append_commitment(
            self.ledger_path, bundle(),
            committed_at="2026-12-19T05:00:00+01:00", signer=signer,
            env=ON, earliest_kickoff="2026-12-19T12:00:00+01:00")
        self.assertTrue(written)
        return entry, pub

    def test_real_ed25519_sign_and_verify(self):
        entry, pub = self.commit_signed()
        self.assertEqual(entry["algorithm"], "Ed25519")
        self.assertTrue(entry["signature"])
        verifier = ledger.ed25519_verifier(pub.encode())
        self.assertEqual(
            ledger.verify_chain(ledger.load_entries(self.ledger_path),
                                verifier=verifier), [])
        forged = dict(entry, picks=99)
        self.assertTrue(ledger.verify_chain([forged], verifier=verifier))

    def test_public_receipt_verifies_only_with_pinned_key(self):
        entry, pub = self.commit_signed()
        path, receipt = ledger.write_receipt(self.run_dir, entry, pub)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(receipt["proof_status"], "signed_pre_kickoff")
        self.assertEqual(receipt["entry_hash"], entry["entry_hash"])
        self.assertNotIn("PRIVATE KEY", json.dumps(receipt))
        self.assertEqual(ledger.verify_receipt(receipt, pub), [])
        # Embedded key alone is self-asserted: fail closed unpinned.
        self.assertTrue(ledger.verify_receipt(receipt))
        _priv2, pub2 = keypair()
        self.assertTrue(ledger.verify_receipt(receipt, pub2))
        tampered = json.loads(json.dumps(receipt))
        tampered["entry"]["picks"] = 99
        self.assertTrue(ledger.verify_receipt(tampered, pub))

    def test_unsigned_and_late_never_verify_as_proof(self):
        entry, _ = ledger.append_commitment(
            self.ledger_path, bundle(),
            committed_at="2026-12-19T05:00:00+01:00", env=ON,
            earliest_kickoff="2026-12-19T12:00:00+01:00")
        self.assertEqual(entry["algorithm"], "none")
        receipt = ledger.public_receipt(entry)
        self.assertEqual(receipt["proof_status"],
                         "unsigned_no_public_proof")
        self.assertTrue(ledger.verify_receipt(receipt, self.pub))
        signer, pub, _ = ledger.signer_from_env(self.env)
        late = ledger.commit(
            bundle(), committed_at="2026-12-19T13:00:00+01:00",
            signer=signer, earliest_kickoff="2026-12-19T12:00:00+01:00")
        late_receipt = ledger.public_receipt(late, pub)
        self.assertNotEqual(late_receipt["proof_status"],
                            "signed_pre_kickoff")
        self.assertTrue(ledger.verify_receipt(late_receipt, pub))

    def test_key_gate_fails_closed(self):
        signer, pub, status = ledger.signer_from_env(dict(ON))
        self.assertIsNone(signer)
        self.assertEqual(status, "unsigned_key_missing")
        with self.assertRaises(ledger.SigningError):
            ledger.signer_from_env(
                dict(ON, GOAT_BUNDLE_SIGNING="required"))
        with self.assertRaises(ledger.SigningError):
            ledger.signer_from_env(dict(
                ON, GOAT_BUNDLE_SIGNING_KEY_FILE="/nonexistent/key.pem"))
        os.chmod(self.key_file, 0o644)
        with self.assertRaises(ledger.SigningError):
            ledger.signer_from_env(self.env)
        os.chmod(self.key_file, 0o600)
        with open(self.key_file, "wb") as f:
            f.write(b"not a key")
        with self.assertRaises(ledger.SigningError):
            ledger.signer_from_env(self.env)

    def test_score_against_fingerprint_record(self):
        entry, pub = self.commit_signed()
        scores = {"date": "2026-12-19",
                  "summary": {"overall": {"n_graded": 1, "n_win": 1}}}
        with open(os.path.join(self.run_dir, "scores.json"), "w") as f:
            json.dump(scores, f)
        record = ledger.score_against_fingerprint(
            self.run_dir, "2026-12-19", env=self.env,
            committed_at="2026-12-20T01:00:00+01:00")
        self.assertEqual(record["commitment_entry_hash"],
                         entry["entry_hash"])
        self.assertEqual(record["bundle_hash"], entry["bundle_hash"])
        self.assertTrue(record["signed"])
        self.assertTrue(os.path.exists(
            os.path.join(self.run_dir, "fingerprint_score.json")))
        entries = ledger.load_entries(self.ledger_path)
        self.assertEqual([e["kind"] for e in entries],
                         ["bundle_commitment", "results"])
        verifier = ledger.ed25519_verifier(pub.encode())
        self.assertEqual(ledger.verify_chain(entries, verifier), [])
        again = ledger.score_against_fingerprint(
            self.run_dir, "2026-12-19", env=self.env)
        self.assertEqual(again["results_entry_hash"],
                         record["results_entry_hash"])
        self.assertEqual(len(ledger.load_entries(self.ledger_path)), 2)

    def test_score_without_commitment_or_scores_refused(self):
        with self.assertRaises((ValueError, FileNotFoundError)):
            ledger.score_against_fingerprint(
                self.run_dir, "2026-12-19", env=self.env)
        self.commit_signed()
        with self.assertRaises((ValueError, FileNotFoundError)):
            ledger.score_against_fingerprint(
                self.run_dir, "2026-12-19", env=self.env)

    def test_board_commit_writes_receipt_and_signs_with_key(self):
        verdicts = [{"verdict": "SELECTION", "eventId": "sr:match:1",
                     "market": "1X2", "outcome": "Home", "odds": 1.8,
                     "kickoff_wat": "2999-01-01 12:00:00+01:00"}]
        old = os.environ.get("GOAT_BUNDLE_SIGNING_KEY_FILE")
        os.environ["GOAT_BUNDLE_SIGNING_KEY_FILE"] = self.key_file
        try:
            rep = p0_live.bundle_commit(verdicts, "2026-12-19",
                                        self.run_dir)
        finally:
            if old is None:
                os.environ.pop("GOAT_BUNDLE_SIGNING_KEY_FILE", None)
            else:
                os.environ["GOAT_BUNDLE_SIGNING_KEY_FILE"] = old
        self.assertEqual(rep["entry"]["algorithm"], "Ed25519")
        self.assertEqual(rep["proof_status"], "signed_pre_kickoff")
        with open(rep["receipt_path"]) as f:
            receipt = json.load(f)
        self.assertEqual(ledger.verify_receipt(receipt, self.pub), [])
        mode = stat.S_IMODE(os.stat(self.key_file).st_mode)
        self.assertEqual(mode, 0o600)




class SignedUpgradeTest(unittest.TestCase):
    def test_unsigned_prior_upgrades_to_signed_superseding(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "bundle_ledger.jsonl")
            first, _ = ledger.append_commitment(
                path, bundle(), env=ON,
                committed_at="2026-12-19T05:00:00+01:00",
                earliest_kickoff="2026-12-19T12:00:00+01:00")
            self.assertEqual(first["algorithm"], "none")
            priv, pub = keypair()
            signer = ledger.ed25519_signer(priv)
            second, written = ledger.append_commitment(
                path, bundle(), env=ON, signer=signer,
                committed_at="2026-12-19T05:05:00+01:00",
                earliest_kickoff="2026-12-19T12:00:00+01:00")
            self.assertTrue(written)
            self.assertEqual(second["algorithm"], "Ed25519")
            self.assertEqual(second["supersedes"], first["entry_hash"])
            receipt = ledger.public_receipt(second, pub)
            self.assertEqual(ledger.verify_receipt(receipt, pub), [])

if __name__ == "__main__":
    unittest.main()
