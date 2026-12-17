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


if __name__ == "__main__":
    unittest.main()
