"""R2 backup: split manifest hashes and remote size/etag verification.

No network: mint, upload and list_r2 are faked. The live upload route
(worker plus Cloudflare connector) is proven by the r2_backup.log
evidence, not by this suite.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(FILES)
sys.path.insert(0, FILES)

import backup_to_r2 as r2


def entry():
    return {
        "key": "goat-backup/goat_history.db.xz",
        "size": 120,
        "sha256": "whole",
        "parts": [
            {"key": "goat-backup/goat_history.db.xz.part000", "size": 50,
             "sha256": "a", "etag": "e0"},
            {"key": "goat-backup/goat_history.db.xz.part001", "size": 70,
             "sha256": "b", "etag": "e1"},
        ],
        "manifest_size": 10,
        "manifest_etag": "em",
    }


def objects():
    return [
        {"key": "goat-backup/goat_history.db.xz.part000", "size": 50,
         "etag": '"e0"'},
        {"key": "goat-backup/goat_history.db.xz.part001", "size": 70,
         "etag": "e1"},
        {"key": "goat-backup/goat_history.db.xz.manifest.json", "size": 10,
         "etag": "em"},
    ]


class VerifyRemote(unittest.TestCase):
    def test_matching_size_and_etag_verifies(self):
        self.assertEqual(r2.verify_remote(entry(), objects()), [])

    def test_missing_part_fails(self):
        problems = r2.verify_remote(entry(), objects()[:1])
        self.assertTrue(any("missing" in p for p in problems))

    def test_size_mismatch_fails(self):
        objs = objects()
        objs[0]["size"] = 49
        problems = r2.verify_remote(entry(), objs)
        self.assertTrue(any("size" in p for p in problems))

    def test_etag_mismatch_fails(self):
        objs = objects()
        objs[1]["etag"] = "other"
        problems = r2.verify_remote(entry(), objs)
        self.assertTrue(any("etag" in p for p in problems))

    def test_no_parts_recorded_fails(self):
        self.assertTrue(r2.verify_remote({"key": "k", "parts": []}, []))


class UploadSplit(unittest.TestCase):
    def test_split_parts_manifest_and_verify(self):
        data = bytes(range(256)) * 1  # 256 bytes, PART faked to 100
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "blob.xz"
            src.write_bytes(data)
            uploaded = {}

            def fake_upload(path, key, token):
                blob = Path(path).read_bytes()
                uploaded[key] = blob
                return {"size": len(blob),
                        "etag": hashlib.md5(blob).hexdigest()}

            def fake_list():
                return [{"key": k, "size": len(v),
                         "etag": hashlib.md5(v).hexdigest()}
                        for k, v in uploaded.items()]

            manifest_path = td / "r2_backup_manifest.jsonl"
            with mock.patch.object(r2, "PART", 100), \
                    mock.patch.object(r2.base, "STAGING", td), \
                    mock.patch.object(r2, "MANIFEST", manifest_path), \
                    mock.patch.object(r2, "mint",
                                      lambda keys: {k: "t" for k in keys}), \
                    mock.patch.object(r2, "upload", fake_upload), \
                    mock.patch.object(r2, "list_r2", fake_list), \
                    mock.patch.object(r2, "log", lambda m: None):
                man = r2.upload_split(src, "goat-backup/blob.xz")

            self.assertEqual([p["size"] for p in man["parts"]],
                             [100, 100, 56])
            self.assertEqual(man["size"], 256)
            self.assertEqual(man["sha256"],
                             hashlib.sha256(data).hexdigest())
            joined = b"".join(
                uploaded[f"goat-backup/blob.xz.part{i:03d}"]
                for i in range(3))
            self.assertEqual(joined, data)
            for i, part in enumerate(man["parts"]):
                chunk = data[i * 100:(i + 1) * 100]
                self.assertEqual(part["sha256"],
                                 hashlib.sha256(chunk).hexdigest())
            self.assertIn("goat-backup/blob.xz.manifest.json", uploaded)
            recorded = json.loads(manifest_path.read_text().strip())
            self.assertEqual(recorded["key"], "goat-backup/blob.xz")
            self.assertEqual(recorded["manifest_etag"],
                             man["manifest_etag"])

    def test_small_file_uploads_unsplit(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "small.tar.xz"
            src.write_bytes(b"hello")
            uploaded = {}

            def fake_upload(path, key, token):
                blob = Path(path).read_bytes()
                uploaded[key] = blob
                return {"size": len(blob),
                        "etag": hashlib.md5(blob).hexdigest()}

            def fake_list():
                return [{"key": k, "size": len(v),
                         "etag": hashlib.md5(v).hexdigest()}
                        for k, v in uploaded.items()]

            with mock.patch.object(r2.base, "STAGING", td), \
                    mock.patch.object(r2, "MANIFEST",
                                      td / "r2_backup_manifest.jsonl"), \
                    mock.patch.object(r2, "mint",
                                      lambda keys: {k: "t" for k in keys}), \
                    mock.patch.object(r2, "upload", fake_upload), \
                    mock.patch.object(r2, "list_r2", fake_list), \
                    mock.patch.object(r2, "log", lambda m: None):
                man = r2.upload_split(src, "goat-backup/runs/x.tar.xz")
            self.assertEqual([p["key"] for p in man["parts"]],
                             ["goat-backup/runs/x.tar.xz"])


class EngineSnapshot(unittest.TestCase):
    def test_refuses_head_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            os.system(f"cd {td} && git init -q && git config user.email t@t && "
                      "git config user.name t && echo x > f && git add f && "
                      "git commit -qm init")
            with self.assertRaises(RuntimeError):
                r2.engine_snapshot(td, "0" * 40)

    def test_snapshot_records_head_sha_in_manifest(self):
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            repo = td / "repo"; repo.mkdir()
            def git(*a):
                return subprocess.run(["git", "-C", str(repo), *a],
                                      capture_output=True, text=True,
                                      check=True).stdout.strip()
            git("init", "-q"); git("config", "user.email", "t@t")
            git("config", "user.name", "t")
            (repo / "engine.py").write_text("x = 1\n")
            git("add", "engine.py"); git("commit", "-qm", "init")
            head = git("rev-parse", "HEAD")
            uploaded = {}
            def fake_upload(path, key, token):
                blob = Path(path).read_bytes(); uploaded[key] = blob
                return {"size": len(blob),
                        "etag": hashlib.md5(blob).hexdigest()}
            def fake_list():
                return [{"key": k, "size": len(v),
                         "etag": hashlib.md5(v).hexdigest()}
                        for k, v in uploaded.items()]
            with mock.patch.object(r2.base, "STAGING", td), \
                    mock.patch.object(r2, "MANIFEST",
                                      td / "r2_backup_manifest.jsonl"), \
                    mock.patch.object(r2, "mint",
                                      lambda keys: {k: "t" for k in keys}), \
                    mock.patch.object(r2, "upload", fake_upload), \
                    mock.patch.object(r2, "list_r2", fake_list), \
                    mock.patch.object(r2, "log", lambda m: None):
                man = r2.engine_snapshot(str(repo), head)
            self.assertEqual(man["repo_head_sha"], head)
            self.assertEqual(man["snapshot_kind"], "engine-final")
            self.assertTrue(man["key"].startswith("goat-backup/engine/"))
            self.assertIn(head[:12], man["key"])


class RepoBundle(unittest.TestCase):
    def test_secret_and_junk_paths_excluded(self):
        for p in [".env", "files/.env.local", "x/credentials.json",
                  "id_rsa", "a.pem", "worktrees/w/f.py", "~/f",
                  "node_modules/x.js"]:
            self.assertTrue(r2._backup_excluded(p), p)
        for p in ["files/engine.py", "notes.md", "data/ledger.json"]:
            self.assertFalse(r2._backup_excluded(p), p)

    def test_bundle_key_dated_with_head(self):
        key = r2.repo_bundle_key("2026-12-17", "08dfd2e1234567")
        self.assertEqual(
            key, "goat-backup/repo/2026-12-17-08dfd2e12345.tar.xz")


class Policy(unittest.TestCase):
    def test_warn_below_free_tier(self):
        self.assertLess(r2.WARN_BYTES, r2.FREE_TIER_BYTES)
        self.assertEqual(r2.WARN_BYTES, 8_000_000_000)

    def test_no_dropbox_upload_route(self):
        src = Path(FILES, "backup_to_r2.py").read_text()
        self.assertNotIn("dropbox create-file", src)
        self.assertNotIn("REMOTE_ROOT", src)

    def test_r2_cron_mirror_and_dropbox_disabled(self):
        cron = Path(ROOT, "crons", "daily",
                    "goat-r2-backup__daily@11:00:00.md").read_text()
        self.assertIn("id: goat-r2-backup", cron)
        self.assertIn("backup_to_r2.py", cron)
        self.assertIn("Africa/Lagos", cron)
        dropbox = Path(ROOT, "crons", "daily",
                       "goat-dropbox-backup__daily@11:00:00.md").read_text()
        self.assertIn("enabled: false", dropbox)


def good_config():
    return {
        "buckets": {
            "backups": {"bucket": "goat-backups", "prefix": "goat-backup/",
                        "token": {"bucket": "goat-backups",
                                  "permissions": ["put", "get"],
                                  "ttl_seconds": 3600,
                                  "presign_get_seconds": 900}},
            "bundles": {"bucket": "goat-bundles", "prefix": "bundles/",
                        "token": {"bucket": "goat-bundles",
                                  "permissions": ["put"],
                                  "ttl_seconds": 3600,
                                  "presign_get_seconds": 900}},
            "uploads": {"bucket": "goat-uploads", "prefix": "uploads/",
                        "token": {"bucket": "goat-uploads",
                                  "permissions": ["put"],
                                  "ttl_seconds": 3600,
                                  "presign_get_seconds": 900}},
        },
        "encryption": {"algorithm": "aes-256-gcm",
                       "key_source": "secure-vault",
                       "key_id": "backup-key-2026"},
    }


def good_entry():
    e = entry()
    e["sha256"] = "a" * 64
    e["parts"][0]["sha256"] = "b" * 64
    e["parts"][1]["sha256"] = "c" * 64
    e["encryption"] = {"algorithm": "aes-256-gcm",
                       "key_source": "secure-vault",
                       "key_id": "backup-key-2026"}
    return e


class BackupEncryptionScope(unittest.TestCase):
    def test_good_split_config_passes(self):
        self.assertEqual(r2.validate_backup_config(good_config()), [])

    def test_one_bucket_for_all_fails(self):
        c = good_config()
        for v in c["buckets"].values():
            v["bucket"] = "goat-ai-bundles"
            v["token"]["bucket"] = "goat-ai-bundles"
        self.assertTrue(any("distinct" in p
                            for p in r2.validate_backup_config(c)))

    def test_overlapping_prefix_and_wildcard_fail(self):
        c = good_config()
        c["buckets"]["bundles"]["prefix"] = "goat-backup/bundles/"
        self.assertTrue(r2.validate_backup_config(c))
        c = good_config()
        c["buckets"]["uploads"]["prefix"] = "*"
        self.assertTrue(r2.validate_backup_config(c))

    def test_token_scope_mismatch_delete_and_long_life_fail(self):
        for mutate in (
                lambda t: t.update(bucket="other"),
                lambda t: t.update(permissions=["put", "delete"]),
                lambda t: t.update(permissions=["admin"]),
                lambda t: t.update(ttl_seconds=86400),
                lambda t: t.update(presign_get_seconds=3600)):
            c = good_config()
            mutate(c["buckets"]["backups"]["token"])
            self.assertTrue(r2.validate_backup_config(c), c)

    def test_encryption_key_only_via_secure_route(self):
        self.assertEqual(r2.encryption_problems(good_config()["encryption"]), [])
        for bad in (None, {}, {"algorithm": "aes-256-gcm",
                               "key_source": "env", "key_id": "k"},
                    {"algorithm": "aes-256-gcm",
                     "key_source": "secure-vault"},
                    {"algorithm": "aes-128-gcm",
                     "key_source": "secure-vault", "key_id": "k"},
                    {"algorithm": "aes-256-gcm",
                     "key_source": "secure-vault", "key_id": "k",
                     "key": "material-must-never-sit-in-config"}):
            self.assertTrue(r2.encryption_problems(bad), bad)

    def test_upload_refuses_when_encryption_required_but_unproven(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "x.tar.xz"; src.write_bytes(b"plain")
            with mock.patch.dict(os.environ,
                                 {"GOAT_BACKUP_REQUIRE_ENCRYPTION": "1"}), \
                    mock.patch.object(r2, "mint") as mint:
                with self.assertRaises(RuntimeError):
                    r2.upload_split(src, "goat-backup/runs/x.tar.xz")
                mint.assert_not_called()

    def test_restore_manifest_check_without_download(self):
        self.assertEqual(
            r2.restore_manifest_problems(good_entry(), objects(),
                                         require_encryption=True), [])

    def test_restore_manifest_check_catches_bad_shape(self):
        e = good_entry(); e["size"] = 999
        self.assertTrue(any("size" in p for p in
                            r2.restore_manifest_problems(e, objects())))
        e = good_entry(); e["parts"] = list(reversed(e["parts"]))
        self.assertTrue(r2.restore_manifest_problems(e, objects()))
        e = good_entry(); del e["encryption"]
        self.assertTrue(r2.restore_manifest_problems(
            e, objects(), require_encryption=True))
        e = good_entry(); e["key"] = "elsewhere/x.tar.xz"
        self.assertTrue(r2.restore_manifest_problems(e, objects()))
        e = good_entry(); e["sha256"] = "short"
        self.assertTrue(r2.restore_manifest_problems(e, objects()))


class BackupEncryptionBuild(unittest.TestCase):
    KEY = bytes(range(32))

    def test_round_trip_and_manifest_block(self):
        data = b"synthetic backup bytes" * 100
        ct, block = r2.encrypt_backup_bytes(
            data, self.KEY, "backup-key-2026",
            "goat-backup/runs/2026-12-19.tar.xz")
        self.assertNotIn(b"synthetic backup", ct)
        self.assertEqual(block["algorithm"], "aes-256-gcm")
        self.assertEqual(block["key_source"], "secure-vault")
        self.assertEqual(block["key_id"], "backup-key-2026")
        self.assertEqual(len(__import__("base64").b64decode(
            block["nonce"])), 12)
        self.assertEqual(block["plaintext_sha256"],
                         hashlib.sha256(data).hexdigest())
        self.assertEqual(r2.encryption_problems(block), [])
        self.assertEqual(r2.decrypt_backup_bytes(
            ct, self.KEY, block,
            "goat-backup/runs/2026-12-19.tar.xz"), data)

    def test_random_nonce_per_file(self):
        _, a = r2.encrypt_backup_bytes(b"x", self.KEY, "k", "goat-backup/a")
        _, b = r2.encrypt_backup_bytes(b"x", self.KEY, "k", "goat-backup/a")
        self.assertNotEqual(a["nonce"], b["nonce"])

    def test_wrong_key_tamper_and_swapped_object_fail(self):
        ct, block = r2.encrypt_backup_bytes(
            b"payload", self.KEY, "k", "goat-backup/runs/a.tar.xz")
        with self.assertRaises(Exception):
            r2.decrypt_backup_bytes(ct, bytes([9]) * 32, block,
                                    "goat-backup/runs/a.tar.xz")
        bad = bytearray(ct); bad[0] ^= 1
        with self.assertRaises(Exception):
            r2.decrypt_backup_bytes(bytes(bad), self.KEY, block,
                                    "goat-backup/runs/a.tar.xz")
        with self.assertRaises(Exception):
            r2.decrypt_backup_bytes(ct, self.KEY, block,
                                    "goat-backup/runs/b.tar.xz")

    def test_missing_key_id_and_short_key_fail_closed(self):
        with self.assertRaises(Exception):
            r2.encrypt_backup_bytes(b"x", self.KEY, "", "goat-backup/a")
        with self.assertRaises(Exception):
            r2.encrypt_backup_bytes(b"x", b"short", "k", "goat-backup/a")

    def test_file_round_trip(self):
        data = os.urandom(200_000)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src, enc, out = td / "a.xz", td / "a.enc", td / "a.out"
            src.write_bytes(data)
            block = r2.encrypt_backup_file(
                src, enc, self.KEY, "k", "goat-backup/runs/a.tar.xz")
            self.assertNotEqual(enc.read_bytes(), data)
            r2.decrypt_backup_file(
                enc, out, self.KEY, block, "goat-backup/runs/a.tar.xz")
            self.assertEqual(out.read_bytes(), data)

    def test_upload_with_require_flag_encrypts_before_mint(self):
        data = b"plain archive bytes" * 50
        captured = {}
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "x.tar.xz"; src.write_bytes(data)
            def fake_upload(path, key, token):
                body = Path(path).read_bytes()
                captured[key] = body
                return {"size": len(body), "etag": "e-" + key}
            def fake_list():
                return [{"key": k, "size": len(v),
                         "etag": "e-" + k} for k, v in captured.items()]
            with mock.patch.dict(os.environ,
                                 {"GOAT_BACKUP_REQUIRE_ENCRYPTION": "1"}), \
                    mock.patch.object(r2, "mint",
                                      side_effect=lambda keys:
                                      {k: "t" for k in keys}), \
                    mock.patch.object(r2, "upload", fake_upload), \
                    mock.patch.object(r2, "list_r2", fake_list), \
                    mock.patch.object(r2.base, "STAGING", td), \
                    mock.patch.object(r2, "MANIFEST", td / "man.jsonl"):
                man = r2.upload_split(
                    src, "goat-backup/runs/x.tar.xz",
                    encryption_key=self.KEY, encryption_key_id="k1")
            body = captured["goat-backup/runs/x.tar.xz"]
            self.assertNotIn(b"plain archive", body)
            self.assertIn("nonce", man["encryption"])
            self.assertEqual(r2.decrypt_backup_bytes(
                body, self.KEY, man["encryption"],
                "goat-backup/runs/x.tar.xz"), data)

    def test_upload_require_flag_key_without_id_fails_before_mint(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "x.tar.xz"; src.write_bytes(b"plain")
            with mock.patch.dict(os.environ,
                                 {"GOAT_BACKUP_REQUIRE_ENCRYPTION": "1"}), \
                    mock.patch.object(r2, "mint") as mint:
                with self.assertRaises(RuntimeError):
                    r2.upload_split(src, "goat-backup/runs/x.tar.xz",
                                    encryption_key=self.KEY)
                mint.assert_not_called()


if __name__ == "__main__":
    unittest.main()
