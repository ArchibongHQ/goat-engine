#!/usr/bin/env python3
"""F-265 (10 Dec 2026): send-document records the ACTUAL filename as
the ledger artifact instead of hardcoding "report.html", so a WITHHELD
page send does not masquerade as a report send.

On 10 Dec the early-pass WITHHELD page (withheld.html, message 25)
was sent through send-document and recorded under report.html, so the
ledger blocked the main board's report.html send as "already SENT"
and the delivery needed a --ledger-override. The fix keys the ledger
entry by os.path.basename(args.file): withheld.html keys
"withheld.html", report.html still keys "report.html".

The transport is faked (no network, no real token, ledger in a temp
dir) — the same pattern as test_e4_telegram.py, but importing the REPO
modules under test, not the live ones.

Run targeted only:
    cd files && python3 -m unittest tests.test_f265_send_document_artifact -v
"""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
sys.path.insert(0, STAGE)

import delivery_ledger as dl

spec = importlib.util.spec_from_file_location(
    "send_telegram", os.path.join(STAGE, "send_telegram.py"))
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)


class TestSendDocumentArtifact(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self._real = st.api_post_multipart

        def fake_multipart(method, fields, token_override=None):
            self.calls.append(method)
            return {"message_id": 42}

        st.api_post_multipart = fake_multipart

    def tearDown(self):
        st.api_post_multipart = self._real

    def _send(self, tmp, ledger, filename):
        # Hard gate: a report send needs a passing checklist beside
        # the file (validator_exit 0); withheld is exempt but the
        # fixture is the same run folder either way.
        # Test-change-reason: the send-boundary gate fails closed
        # without a board fingerprint, so bind the checklist to
        # verdicts.json and slips.json like run_checklist.py does.
        for _name, _doc in (("verdicts.json", {"verdicts": []}),
                            ("slips.json", {"slips": []})):
            with open(os.path.join(tmp, _name), "w",
                      encoding="utf-8") as f:
                json.dump(_doc, f)
        def _sha(_name):
            with open(os.path.join(tmp, _name), "rb") as fh:
                return hashlib.sha256(fh.read()).hexdigest()
        _fp = {"verdicts": {"file": "verdicts.json",
                            "sha256": _sha("verdicts.json")},
               "slips": {"file": "slips.json",
                         "sha256": _sha("slips.json")}}
        with open(os.path.join(tmp, "checklist.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"validator_exit": 0, "board_fingerprint": _fp, "items": [{"id": "book-verify", "status": "PASS", "blocking": True}]}, f)
        # Lane 269: fresh manifest beside the checklist, as
        # run_checklist.py leaves a passed board.
        sys.path.insert(0, HERE)
        from manifest_fixture import write_fresh_manifest
        write_fresh_manifest(tmp)
        path = os.path.join(tmp, filename)
        with open(path, "w", encoding="utf-8") as f:
            f.write("<html>%s</html>" % filename)
        return st.main(["send-document", "--file", path,
                        "--chat-id", "123", "--ledger", ledger,
                        "--run-date", "2026-12-10"])

    def test_withheld_page_keys_withheld_not_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            self.assertEqual(self._send(tmp, ledger, "withheld.html"), 0)
            entries = dl.load_ledger(ledger)["entries"]
            self.assertIn(dl.make_key("2026-12-10", "withheld.html", "123"),
                          entries)
            self.assertEqual(
                entries[dl.make_key("2026-12-10", "withheld.html", "123")]["status"],
                dl.SENT)
            self.assertNotIn(
                dl.make_key("2026-12-10", dl.ARTIFACT_REPORT, "123"), entries)

    def test_withheld_send_does_not_block_report_send(self):
        # The 10 Dec failure mode, verbatim: WITHHELD page first, then
        # the main board's report.html must still send without override.
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            self.assertEqual(self._send(tmp, ledger, "withheld.html"), 0)
            self.assertEqual(self._send(tmp, ledger, "report.html"), 0)
            self.assertEqual(len(self.calls), 2)
            entries = dl.load_ledger(ledger)["entries"]
            self.assertEqual(
                entries[dl.make_key("2026-12-10", dl.ARTIFACT_REPORT, "123")]["status"],
                dl.SENT)

    def test_same_document_twice_still_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            dl.init_ledger(ledger)
            self.assertEqual(self._send(tmp, ledger, "report.html"), 0)
            self.assertEqual(self._send(tmp, ledger, "report.html"), 1)
            self.assertEqual(len(self.calls), 1,
                             "second send must not hit the network")
