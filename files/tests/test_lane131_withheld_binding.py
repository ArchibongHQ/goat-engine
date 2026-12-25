"""Lane 131: withheld page template dashes and hash binding.

The live withheld page of 25 December 2026 carried seven banned
dash characters from its template, and the ledger notice hash
named stable dedupe fields rather than the page bytes, so an
edited page drifted away from its notice and from any receipt
declared against it. These tests pin three things. The template
itself carries no banned dash, so the page is clean at source
and not only after the reader wording cleaner. The event, the
ledger notice and a withheld receipt all bind the exact current
page bytes. A page edited after emit is re-emitted with a fresh
binding instead of being waved through as already emitted.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import delivery_ledger as dl  # noqa: E402
import delivery_receipts  # noqa: E402
import emit_withheld  # noqa: E402
from withheld_page import build_withheld_html  # noqa: E402

EM_DASH = chr(0x2014)
EN_DASH = chr(0x2013)
RUN_DATE = "2026-12-25"


def _item(iid, title, evidence):
    return {"id": iid, "stage": "B", "title": title,
            "rule": "Release gate", "blocking": True,
            "status": "FAIL", "evidence": evidence}


def _remaining_blockers():
    """Fixture after Peter's ruling was received.

    The repetition warning ruling and the Double Chance combined
    cover ruling are settled, so neither may be named as a
    pending ruling. The remaining blockers are the red exact
    head suite and the report wording fixes.
    """
    return [
        _item("exact-head-suite", "Exact head suite green",
              "The suite on the merged head finished red with "
              "three failures, so no suite gate stands."),
        _item("report-wording", "Report wording clean",
              "Two wording blockers remain in the report "
              "builder, so the fresh report is not proven."),
    ]


def _checklist(items):
    fp = {k: {"file": k + ".json",
              "sha256": hashlib.sha256(b.encode()).hexdigest()}
          for k, b in (("verdicts", "[]"), ("slips", "{}"))}
    return {"run_dir": RUN_DATE, "version": "2",
            "validator_exit": 0, "board_fingerprint": fp,
            "summary": {"PASS": 19, "FAIL": 2, "WARN": 8,
                        "N/A": 2, "PENDING": 7},
            "items": items}


class TestTemplateDashes(unittest.TestCase):
    def test_template_source_carries_no_banned_dash_in_reader_text(self):
        page = build_withheld_html(
            run_date=RUN_DATE, run_dir_name=RUN_DATE,
            artifact="report.html", failing=_remaining_blockers())
        self.assertEqual(page.count(EM_DASH), 0, page)
        self.assertEqual(page.count(EN_DASH), 0, page)

    def test_ruling_received_page_names_remaining_blockers_only(self):
        page = build_withheld_html(
            run_date=RUN_DATE, run_dir_name=RUN_DATE,
            artifact="report.html", failing=_remaining_blockers(),
            fix_note=("Peter's ruling was received at 04:30 "
                      "Nigerian time. Repetition above the "
                      "ceiling now prints as a warning, and "
                      "Double Chance Arbiter finals may book "
                      "with the combined cover probability "
                      "named. The board still waits on the "
                      "remaining checks below. The next watcher "
                      "window runs at 06:25 Nigerian time, and "
                      "the board will follow if the checks "
                      "pass."))
        self.assertIn("Board withheld: 2 failing checks", page)
        self.assertIn("Exact head suite green", page)
        self.assertIn("Report wording clean", page)
        self.assertIn("ruling was received", page)
        self.assertNotIn("pending ruling", page.lower())
        self.assertNotIn("awaiting ruling", page.lower())
        self.assertEqual(page.count(EM_DASH), 0)
        self.assertEqual(page.count(EN_DASH), 0)
        # Meaning preserved: the fix note still promises the
        # board follows when the gate clears, and the page
        # still carries no selections or slip codes.
        self.assertIn("next watcher window runs at 06:25", page)
        self.assertIn("no selections or slip codes", page)

    def test_recorded_evidence_dash_is_cleaned_not_shipped(self):
        item = _item("exact-head-suite", "Exact head suite green",
                     "Suite red " + EM_DASH + " three failures "
                     + EN_DASH + " named in the ledger.")
        page = build_withheld_html(
            run_date=RUN_DATE, run_dir_name=RUN_DATE,
            artifact="report.html", failing=[item])
        self.assertEqual(page.count(EM_DASH), 0)
        self.assertEqual(page.count(EN_DASH), 0)
        self.assertIn("three failures", page)

    def test_nothing_withheld_page_has_no_banned_dash(self):
        page = build_withheld_html(
            run_date=RUN_DATE, run_dir_name=RUN_DATE,
            artifact="report.html", failing=[])
        self.assertIn("Nothing withheld: no failing checks", page)
        self.assertEqual(page.count(EM_DASH), 0)
        self.assertEqual(page.count(EN_DASH), 0)


class TestHashBinding(unittest.TestCase):
    def _run_dir(self):
        d = tempfile.mkdtemp(prefix="lane131_")
        for name, body in (("verdicts.json", "[]"),
                           ("slips.json", "{}")):
            with open(os.path.join(d, name), "w") as f:
                f.write(body)
        with open(os.path.join(d, "checklist.json"), "w") as f:
            json.dump(_checklist(_remaining_blockers()), f)
        dl.init_ledger(os.path.join(d, "ledger.json"))
        return d

    def _emit(self, d):
        return emit_withheld.main(
            [d, "--run-date", RUN_DATE, "--ledger",
             os.path.join(d, "ledger.json")])

    def _page_bytes(self, d):
        with open(os.path.join(d, "withheld.html"), "rb") as f:
            return f.read()

    def _event(self, d):
        with open(os.path.join(
                d, "withheld_%s.json" % RUN_DATE)) as f:
            return json.load(f)

    def _notices(self, d):
        with open(os.path.join(d, "ledger.json")) as f:
            return json.load(f).get("notices", [])

    def test_event_notice_and_page_hashes_bind_current_bytes(self):
        d = self._run_dir()
        self.assertEqual(self._emit(d), 0)
        page = self._page_bytes(d)
        digest = hashlib.sha256(page).hexdigest()
        event = self._event(d)
        self.assertEqual(event.get("page"), "withheld.html")
        self.assertEqual(event.get("page_sha256"), digest)
        self.assertEqual(event.get("page_byte_length"), len(page))
        notices = self._notices(d)
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0].get("source_sha256"), digest)
        self.assertEqual(notices[0].get("source_byte_length"),
                         len(page))
        self.assertEqual(page.decode("utf-8").count(EM_DASH), 0)

    def test_unchanged_reemit_is_already_emitted_no_new_notice(self):
        d = self._run_dir()
        self.assertEqual(self._emit(d), 0)
        self.assertEqual(self._emit(d), 4)
        self.assertEqual(len(self._notices(d)), 1)

    def test_edited_page_reemits_and_rebinds_notice(self):
        d = self._run_dir()
        self.assertEqual(self._emit(d), 0)
        first = hashlib.sha256(self._page_bytes(d)).hexdigest()
        # The owner edits the page after emit, as happened on
        # 25 December 2026. The stale binding must not wave
        # the edited bytes through as already emitted.
        with open(os.path.join(d, "withheld.html"), "ab") as f:
            f.write(b"<!-- owner edit -->\n")
        self.assertEqual(self._emit(d), 0)
        page = self._page_bytes(d)
        digest = hashlib.sha256(page).hexdigest()
        self.assertNotEqual(digest, first)
        self.assertEqual(self._event(d).get("page_sha256"), digest)
        notices = self._notices(d)
        self.assertEqual(len(notices), 2)
        self.assertEqual(notices[0].get("source_sha256"), first)
        self.assertEqual(notices[1].get("source_sha256"), digest)
        # The rebound page is bound again, so a third emit is
        # already emitted and adds no third notice.
        self.assertEqual(self._emit(d), 4)
        self.assertEqual(len(self._notices(d)), 2)

    def test_withheld_receipt_hash_binds_page_bytes(self):
        d = self._run_dir()
        self.assertEqual(self._emit(d), 0)
        page_text = self._page_bytes(d).decode("utf-8")
        digest = hashlib.sha256(
            page_text.encode("utf-8")).hexdigest()
        receipt = delivery_receipts.record_receipt(
            d, channel="telegram", kind="withheld",
            status="sent", message_id=210, text=page_text)
        self.assertEqual(receipt.get("text_sha256"), digest)
        # Hash only: the page text itself is never stored.
        self.assertIsNone(receipt.get("text"))
        # An exact repeat returns the recorded receipt.
        again = delivery_receipts.record_receipt(
            d, channel="telegram", kind="withheld",
            status="sent", message_id=210, text=page_text)
        self.assertEqual(again.get("sequence"),
                         receipt.get("sequence"))
        # A different page under the same channel is refused,
        # so a receipt can never be re-pointed at edited bytes.
        with self.assertRaises(delivery_receipts.ReceiptError):
            delivery_receipts.record_receipt(
                d, channel="telegram", kind="withheld",
                status="sent", message_id=211,
                text=page_text + "<!-- edited -->")
        doc = delivery_receipts.load_delivery_receipts(d)
        self.assertEqual(len(doc["receipts"]), 1)

    def test_sent_withheld_receipt_needs_message_and_page(self):
        d = self._run_dir()
        with self.assertRaises(delivery_receipts.ReceiptError):
            delivery_receipts.record_receipt(
                d, channel="main", kind="withheld", status="sent",
                text="<html>page</html>")
        with self.assertRaises(delivery_receipts.ReceiptError):
            delivery_receipts.record_receipt(
                d, channel="main", kind="withheld", status="sent",
                message_id=7)


if __name__ == "__main__":
    unittest.main()


class TestReviewBlockers(unittest.TestCase):
    def _run_dir(self, items=None):
        d = tempfile.mkdtemp(prefix="lane131_review_")
        for name, body in (("verdicts.json", "[]"),
                           ("slips.json", "{}")):
            with open(os.path.join(d, name), "w") as f:
                f.write(body)
        with open(os.path.join(d, "checklist.json"), "w") as f:
            json.dump(_checklist(items or _remaining_blockers()), f)
        dl.init_ledger(os.path.join(d, "ledger.json"))
        return d

    def _emit(self, d, *extra):
        return emit_withheld.main(
            [d, "--run-date", RUN_DATE, "--ledger",
             os.path.join(d, "ledger.json"), *extra])

    def test_receipt_identity_holds_across_declaration(self):
        d = self._run_dir()
        self.assertEqual(self._emit(d), 0)
        with open(os.path.join(d, "withheld.html"),
                  encoding="utf-8") as f:
            page_text = f.read()
        first = delivery_receipts.record_receipt(
            d, channel="telegram", kind="withheld",
            status="sent", message_id=205, text=page_text)
        self.assertIsNone(first.get("correction_id"))
        delivery_receipts.declare_correction(
            d, correction_id="2026-12-25-correction-1",
            prior_withheld_message_id=205, cancelled_codes=[])
        again = delivery_receipts.record_receipt(
            d, channel="telegram", kind="withheld",
            status="sent", message_id=205, text=page_text)
        self.assertEqual(again.get("sequence"),
                         first.get("sequence"))
        with self.assertRaises(delivery_receipts.ReceiptError):
            delivery_receipts.record_receipt(
                d, channel="telegram", kind="withheld",
                status="sent", message_id=206,
                text=page_text + "<!-- edited -->")
        doc = delivery_receipts.load_delivery_receipts(d)
        withheld = [r for r in doc["receipts"]
                    if r.get("kind") == "withheld"]
        self.assertEqual(len(withheld), 1)

    def test_arbitrary_correction_name_refused_before_declaration(self):
        d = self._run_dir()
        with self.assertRaises(delivery_receipts.ReceiptError):
            delivery_receipts.record_receipt(
                d, channel="main", kind="withheld", status="sent",
                message_id=7, text="<html>page</html>",
                correction_id="invented-name")

    def test_planted_withheld_receipts_are_rejected(self):
        good_hash = hashlib.sha256(b"page").hexdigest()
        base = {"channel": "telegram", "kind": "withheld",
                "status": "sent", "correction_id": None,
                "message_id": "205", "supersedes_message_id": None,
                "text": None, "text_sha256": good_hash,
                "sent_at": "2026-12-25T06:00:00+01:00",
                "sequence": 1}
        variants = [
            [dict(base, text_sha256="not-a-hash")],
            [dict(base, correction_id="invented-name")],
            [dict(base, supersedes_message_id=204)],
            [dict(base), dict(base, sequence=2,
                              message_id="206")],
        ]
        for receipts in variants:
            d = self._run_dir()
            doc = {"schema": delivery_receipts.SCHEMA,
                   "correction_id": None,
                   "prior_withheld_message_id": None,
                   "cancelled_codes": [], "receipts": receipts}
            with open(os.path.join(d, "delivery_receipts.json"),
                      "w") as f:
                json.dump(doc, f)
            with self.assertRaises(
                    delivery_receipts.ReceiptError):
                delivery_receipts.load_delivery_receipts(d)

    def test_unsafe_emit_removes_stale_page_and_binds_record(self):
        d = self._run_dir()
        self.assertEqual(self._emit(d), 0)
        page_path = os.path.join(d, "withheld.html")
        self.assertTrue(os.path.isfile(page_path))
        # A changed failing set re-emits, and the artifact name
        # carries a code-like token, so the page is unsafe.
        items = [_item("new-check", "New check",
                       "Fresh evidence.")]
        with open(os.path.join(d, "checklist.json"), "w") as f:
            json.dump(_checklist(items), f)
        self.assertEqual(
            self._emit(d, "--artifact", "ABC123.html"), 3)
        self.assertFalse(os.path.exists(page_path))
        with open(os.path.join(
                d, "withheld_%s.json" % RUN_DATE)) as f:
            event = json.load(f)
        self.assertEqual(event.get("event_type"),
                         "WITHHELD_PAGE_UNSAFE")
        self.assertIsNone(event.get("page"))
        self.assertTrue(event.get("stale_page_removed"))
        with open(os.path.join(d, "ledger.json")) as f:
            notices = json.load(f).get("notices", [])
        unsafe = [n for n in notices
                  if n.get("source_sha256")
                  == event.get("bound_sha256")]
        self.assertEqual(len(unsafe), 1)
        self.assertEqual(unsafe[0].get("source_byte_length"),
                         event.get("bound_byte_length"))
        # A repeated unsafe emit rewrites nothing and adds no
        # second notice.
        with open(os.path.join(
                d, "withheld_%s.json" % RUN_DATE), "rb") as f:
            before = f.read()
        self.assertEqual(
            self._emit(d, "--artifact", "ABC123.html"), 4)
        with open(os.path.join(
                d, "withheld_%s.json" % RUN_DATE), "rb") as f:
            self.assertEqual(f.read(), before)
        with open(os.path.join(d, "ledger.json")) as f:
            self.assertEqual(
                len(json.load(f).get("notices", [])), len(notices))

    def test_unsafe_repeat_on_new_generation_reemits_and_rebinds(self):
        d = self._run_dir()
        for name in ("verdicts.json", "slips.json"):
            with open(os.path.join(d, name), "w") as f:
                json.dump({"generation_id": "generation-one"}, f)
        items = [_item("new-check", "New check",
                       "Fresh evidence.")]
        with open(os.path.join(d, "checklist.json"), "w") as f:
            json.dump(_checklist(items), f)
        self.assertEqual(
            self._emit(d, "--artifact", "ABC123.html"), 3)
        with open(os.path.join(
                d, "withheld_%s.json" % RUN_DATE)) as f:
            first = json.load(f)
        self.assertEqual(first.get("generation_id"),
                         "generation-one")
        for name in ("verdicts.json", "slips.json"):
            with open(os.path.join(d, name), "w") as f:
                json.dump({"generation_id": "generation-two"}, f)
        self.assertEqual(
            self._emit(d, "--artifact", "ABC123.html"), 3)
        with open(os.path.join(
                d, "withheld_%s.json" % RUN_DATE)) as f:
            second = json.load(f)
        self.assertEqual(second.get("generation_id"),
                         "generation-two")
        self.assertNotEqual(second.get("bound_sha256"),
                            first.get("bound_sha256"))
        with open(os.path.join(d, "ledger.json")) as f:
            notices = json.load(f).get("notices", [])
        unsafe = [n for n in notices
                  if n.get("source_sha256") in (
                      first.get("bound_sha256"),
                      second.get("bound_sha256"))]
        self.assertEqual(len(unsafe), 2)
        self.assertEqual(
            self._emit(d, "--artifact", "ABC123.html"), 4)

    def test_older_event_without_page_hash_migrates_once(self):
        d = self._run_dir()
        self.assertEqual(self._emit(d), 0)
        event_path = os.path.join(d, "withheld_%s.json" % RUN_DATE)
        with open(event_path) as f:
            event = json.load(f)
        for key in ("page", "page_sha256", "page_byte_length"):
            event.pop(key, None)
        with open(event_path, "w") as f:
            json.dump(event, f)
        self.assertEqual(self._emit(d), 0)
        with open(event_path) as f:
            self.assertTrue(json.load(f).get("page_sha256"))
        self.assertEqual(self._emit(d), 4)

    def test_template_source_reader_strings_carry_no_banned_dash(self):
        source_path = os.path.join(
            os.path.dirname(HERE), "withheld_page.py")
        with open(source_path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        reader_lines = [
            line for line in lines
            if "headline =" in line or "<title>" in line
            or "gate clears" in line]
        self.assertGreaterEqual(len(reader_lines), 4)
        for line in reader_lines:
            self.assertNotIn(EM_DASH, line)
            self.assertNotIn(EN_DASH, line)
