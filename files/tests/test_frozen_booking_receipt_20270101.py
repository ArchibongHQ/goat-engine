"""Frozen booking receipt contract tests, 1 January 2027.

Failing-first for the packet in FROZEN-RECEIPT-CLAIM-1029.md:
delivery must refuse without a frozen receipt, and one immutable
artefact binds date, generation, heads, 63 ordered rows, unique
codes, alias groups, exact reload proof and raw artefact hashes
before any send. Fake codes only; nothing books or sends.
"""
import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import frozen_booking_receipt as receipt_mod

DATE = "2027-01-01"
GEN = "2027-01-01-main-103000-abcdef01"
HEAD = "76d3313454df73d76b6f69f6a04f6a184971038b"
LEG = {"eventId": "sr:match:1", "market": "1X2",
       "specifier": "", "outcome": "Home", "odds": 1.8}
LEG2 = {"eventId": "sr:match:2", "market": "Over/Under",
        "specifier": "total=2.5", "outcome": "Over", "odds": 1.9}


def rows63():
    """63 ordered rows: one booked, one alias, rest lawful empty."""
    rows = []
    for slot in range(1, 13):
        rows.append({
            "section": "featured12", "slot": slot,
            "source_key": "featured12_row%d" % slot,
            "display_name": "Featured %d" % slot,
            "state": "lawful_empty",
            "reason": "no lawful sharp source named"})
    rows[11] = {
        "section": "featured12", "slot": 12,
        "source_key": "slot12_pending_category",
        "display_name": "Featured Slot 12",
        "state": "named_exception",
        "reason": "slot12_pending_category"}
    for order in range(1, 52):
        rows.append({
            "section": "adopted", "slot": order,
            "source_key": "adopted_%d" % order,
            "display_name": "Adopted %d" % order,
            "state": "lawful_empty", "reason": "thin pool, ships short"})
    rows[12] = {
        "section": "adopted", "slot": 1, "source_key": "adopted_1",
        "display_name": "Adopted 1", "state": "booked",
        "code": "ABC123", "legs": [LEG, LEG2],
        "combined_odds": 3.42, "reload_verified": True,
        "reload_leg_count": 2, "reload_drift": [],
        "journal_entry_id": "journal:adopted_1"}
    rows[13] = {
        "section": "adopted", "slot": 2, "source_key": "adopted_2",
        "display_name": "Adopted 2", "state": "alias",
        "code": "ABC123", "legs": [LEG, LEG2],
        "canonical_row_id": "adopted:1:adopted_1",
        "combined_odds": 3.42, "reload_verified": True,
        "reload_leg_count": 2, "reload_drift": [],
        "journal_entry_id": "journal:adopted_1"}
    return rows


def artefacts(run_dir):
    out = {}
    files = {"journal": "booking_%s_journal.json" % DATE,
             "booking_file": "booking_%s.json" % DATE,
             "codes": "codes.json", "slips": "slips.json",
             "report": "report.html", "verdicts": "verdicts.json",
             "enrichment_census": "aimode_enrichment_census.json",
             "checklist": "checklist.json"}
    for name, filename in files.items():
        path = os.path.join(run_dir, filename)
        with open(path, "wb") as fh:
            fh.write((name + " bytes\n").encode())
        out[name] = path
    return out


def build(run_dir, **over):
    with open(os.path.join(run_dir, "release_sha.json"), "w") as fh:
        json.dump({"sha": HEAD, "manifest_digest": "d" * 64}, fh)
    kw = dict(
        board_date=DATE, generation_id=GEN, settled_head=HEAD,
        live_head=HEAD, manifest_digest="d" * 64,
        owner_claim="board-owner-2027-01-01",
        created_at="2027-01-01T10:30:00+01:00",
        rows=rows63(), artefact_paths=artefacts(run_dir),
        reload_calls=1,
        signed_final_coverage={
            "signed_finals": 2, "exact_covered": 2,
            "exact_exceptions": 0, "uncovered": 0, "recount_ok": True},
        arbiter={"degraded": True, "decided": 0, "routed": 70,
                 "degraded_count": 70, "judge_claim_allowed": False,
                 "label": "degraded deterministic Arbiter, no judge claim"},
        enrichment={"generation_id": GEN, "queried": 10,
                    "answered": 4, "consumed": 2, "pending": 6,
                    "unavailable": 4})
    kw.update(over)
    kw.setdefault("run_dir", run_dir)
    return receipt_mod.build_receipt(**kw)


class FrozenReceiptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self._env = {k: os.environ.get(k) for k in
                     ("GOAT_RELEASE_SHA", "GOAT_RELEASE_DIGEST",
                      "GOAT_RELEASE_RECORD")}
        os.environ["GOAT_RELEASE_SHA"] = HEAD
        os.environ["GOAT_RELEASE_DIGEST"] = "d" * 64
        os.environ.pop("GOAT_RELEASE_RECORD", None)

    def tearDown(self):
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    def test_01_delivery_refuses_without_receipt(self):
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(any("absent" in p for p in problems), problems)

    def test_02_mismatches_named(self):
        receipt_mod.freeze_receipt(self.dir, build(self.dir))
        for kw, word in [
                (dict(generation_id="other-gen"), "generation"),
                (dict(board_date="2027-01-02"), "board date"),
                (dict(settled_head="a" * 40), "settled head"),
                (dict(live_head="b" * 40), "live head")]:
            base = dict(board_date=DATE, generation_id=GEN)
            base.update(kw)
            problems = receipt_mod.delivery_receipt_problems(
                self.dir, **base)
            self.assertTrue(any(word in p for p in problems),
                            (word, problems))
        with open(os.path.join(self.dir, "codes.json"), "ab") as fh:
            fh.write(b"tamper")
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(any("codes" in p for p in problems),
                        problems)

    def test_03_identical_freeze_zero_writes(self):
        first = receipt_mod.freeze_receipt(self.dir, build(self.dir))
        path = receipt_mod.receipt_path(self.dir, DATE)
        before = open(path, "rb").read()
        again = receipt_mod.freeze_receipt(self.dir, build(self.dir))
        self.assertEqual(first["content_hash"], again["content_hash"])
        self.assertEqual(before, open(path, "rb").read())

    def test_04_different_content_refuses_old_byte_identical(self):
        receipt_mod.freeze_receipt(self.dir, build(self.dir))
        path = receipt_mod.receipt_path(self.dir, DATE)
        before = open(path, "rb").read()
        changed = build(self.dir, owner_claim="another-owner")
        with self.assertRaises(receipt_mod.ReceiptRefused):
            receipt_mod.freeze_receipt(self.dir, changed)
        self.assertEqual(before, open(path, "rb").read())

    def test_05_concurrent_freeze_one_winner(self):
        one, two = build(self.dir), build(
            self.dir, owner_claim="second-owner")
        results = []

        def attempt(doc):
            try:
                receipt_mod.freeze_receipt(self.dir, doc)
                results.append("ok")
            except receipt_mod.ReceiptRefused:
                results.append("refused")
        threads = [threading.Thread(target=attempt, args=(d,))
                   for d in (one, two)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), ["ok", "refused"])

    def test_06_torn_staging_never_accepted(self):
        path = receipt_mod.receipt_path(self.dir, DATE)
        with open(path + ".staging", "w") as fh:
            fh.write("{partial")
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(any("absent" in p for p in problems), problems)

    def test_07_rows_reconcile_63(self):
        doc = build(self.dir)
        self.assertEqual(len(doc["rows"]), 63)
        self.assertEqual(sum(doc["state_counts"].values()), 63)
        self.assertEqual(doc["rows"][0]["section"], "featured12")
        self.assertEqual(doc["rows"][12]["section"], "adopted")
        rows = rows63()
        rows[1] = dict(rows[0])
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, rows=rows)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, rows=rows63()[:62])

    def test_08_alias_one_code_one_reload(self):
        doc = build(self.dir)
        self.assertEqual(doc["unique_codes"], ["ABC123"])
        self.assertEqual(doc["reload_calls"], 1)
        self.assertEqual(len(doc["alias_groups"]), 1)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, reload_calls=2)
        rows = rows63()
        rows[13] = dict(rows[13], legs=[])
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, rows=rows)

    def test_09_codeless_rows_carry_no_code_or_link(self):
        doc = build(self.dir)
        for row in doc["rows"]:
            if row["state"] in ("lawful_empty", "named_exception"):
                self.assertNotIn("code", row)
                self.assertNotIn("link", row)
                self.assertTrue(row["reason"])
        rows = rows63()
        rows[0] = dict(rows[0], code="XYZ789")
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, rows=rows)

    def test_10_reload_identity_mismatch_refuses(self):
        rows = rows63()
        rows[12] = dict(rows[12], reload_verified=False)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, rows=rows)
        rows = rows63()
        rows[12] = dict(rows[12], reload_leg_count=1)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, rows=rows)
        # Odds drift alone records, never blocks exact identity.
        # Drift records carry the production identity shape only.
        rows = rows63()
        rows[12] = dict(rows[12], reload_drift=[{
            "eventId": "sr:match:1", "analysed_odds": 1.8,
            "reload_odds": 1.75}])
        self.assertEqual(build(self.dir, rows=rows)["unique_codes"],
                         ["ABC123"])

    def test_11_early_carried_provenance_kept(self):
        doc = build(self.dir, early_carried=[{
            "code": "EARLY1", "source_generation": "early-gen",
            "reason": "never rebook", "reload_verified": True}])
        self.assertEqual(doc["early_carried"][0]["source_generation"],
                         "early-gen")
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, early_carried=[{
                "code": "EARLY1", "source_generation": GEN,
                "reason": "restamped", "reload_verified": True}])

    def test_12_degraded_forged_judge_claim_refuses(self):
        doc = build(self.dir)
        self.assertFalse(doc["arbiter"]["judge_claim_allowed"])
        forged = dict(doc["arbiter"], judge_claim_allowed=True)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, arbiter=forged)

    def test_13_enrichment_generation_and_gaps(self):
        doc = build(self.dir)
        self.assertEqual(doc["enrichment"]["pending"], 6)
        bad = dict(doc["enrichment"], generation_id="other")
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, enrichment=bad)

    def test_14_malformed_and_unsafe_refuse_by_name(self):
        path = receipt_mod.receipt_path(self.dir, DATE)
        with open(path, "w") as fh:
            fh.write('{"a": 1, "a": 2}')
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(any("duplicate" in p for p in problems),
                        problems)
        os.unlink(path)
        os.symlink("/etc/passwd", path)
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(any("symlink" in p for p in problems), problems)
        rows = rows63()
        rows[0] = dict(rows[0], state="mystery")
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, rows=rows)

    def test_15_crash_resume_never_remints_or_resends(self):
        state = receipt_mod.resume_state(
            self.dir, board_date=DATE, journal_exists=True,
            codes_exists=False, report_exists=False,
            sent_unrecorded_channels=())
        self.assertEqual(state["action"], "resume_from_journal")
        self.assertFalse(state["remint"])
        state = receipt_mod.resume_state(
            self.dir, board_date=DATE, journal_exists=True,
            codes_exists=True, report_exists=True,
            sent_unrecorded_channels=())
        self.assertEqual(state["action"], "freeze_from_same_bytes")
        receipt_mod.freeze_receipt(self.dir, build(self.dir))
        state = receipt_mod.resume_state(
            self.dir, board_date=DATE, journal_exists=True,
            codes_exists=True, report_exists=True,
            sent_unrecorded_channels=("telegram",))
        self.assertEqual(state["action"], "unknown_channel_stop")
        self.assertFalse(state["resend"])

    def test_16_withheld_no_receipt(self):
        state = receipt_mod.resume_state(
            self.dir, board_date=DATE, journal_exists=False,
            codes_exists=False, report_exists=False,
            sent_unrecorded_channels=(), withheld=True)
        self.assertEqual(state["action"], "withheld_no_receipt")
        self.assertFalse(os.path.exists(
            receipt_mod.receipt_path(self.dir, DATE)))

    def test_17_parity_pass_and_partial_incomplete(self):
        doc = receipt_mod.freeze_receipt(self.dir, build(self.dir))
        channels = ("dashboard", "telegram", "whatsapp", "main_chat")
        full = {c: {"ABC123"} for c in channels}
        self.assertEqual(receipt_mod.parity_problems(
            doc, full, expected_channels=channels), [])
        partial = dict(full)
        del partial["whatsapp"]
        problems = receipt_mod.parity_problems(
            doc, partial, expected_channels=channels)
        self.assertTrue(any("incomplete" in p for p in problems),
                        problems)
        wrong = dict(full, telegram={"ZZZ999"})
        problems = receipt_mod.parity_problems(
            doc, wrong, expected_channels=channels)
        self.assertTrue(any("telegram" in p for p in problems),
                        problems)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            receipt_mod.parity_problems(doc, full,
                                        expected_channels=())

    def test_18_feeling_lucky_never_a_row(self):
        doc = build(self.dir)
        blob = json.dumps(doc).lower()
        self.assertNotIn("feeling", blob)
        rows = rows63()
        rows[0] = dict(rows[0], source_key="feeling_lucky",
                       display_name="Feeling Lucky")
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, rows=rows)

    def test_19_content_hash_and_raw_artefact_hashes(self):
        doc = build(self.dir)
        self.assertEqual(
            doc["content_hash"],
            receipt_mod.content_hash(doc))
        entry = doc["artefacts"]["codes"]
        raw = open(os.path.join(self.dir, "codes.json"), "rb").read()
        self.assertEqual(entry["sha256"],
                         hashlib.sha256(raw).hexdigest())
        self.assertEqual(entry["bytes"], len(raw))

    def test_21_forged_receipt_refuses_at_delivery(self):
        doc = build(self.dir)
        doc["rows"] = [dict(r, state="invented") for r in doc["rows"]]
        doc["state_counts"] = {"invented": 63}
        doc["artefacts"] = {}
        doc["content_hash"] = receipt_mod.content_hash(doc)
        path = receipt_mod.receipt_path(self.dir, DATE)
        with open(path, "w") as fh:
            json.dump(doc, fh)
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(problems)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            receipt_mod.freeze_receipt(self.dir, doc)

    def test_22_alias_different_legs_refuses(self):
        rows = rows63()
        rows[13] = dict(rows[13], legs=[
            dict(LEG, eventId="sr:match:99", outcome="Away"), LEG2])
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, rows=rows)

    def test_23_freeze_seam_then_parity(self):
        build(self.dir)
        doc = receipt_mod.freeze_board_receipt(
            self.dir, board_date=DATE, generation_id=GEN,
            owner_claim="board-owner-2027-01-01",
            created_at="2027-01-01T10:30:00+01:00",
            rows=rows63(), reload_calls=1,
            signed_final_coverage={
                "signed_finals": 2, "exact_covered": 2,
                "exact_exceptions": 0, "uncovered": 0,
                "recount_ok": True},
            arbiter={"degraded": True, "decided": 0, "routed": 70,
                     "degraded_count": 70,
                     "judge_claim_allowed": False,
                     "label": "degraded deterministic Arbiter, "
                              "no judge claim"},
            enrichment={"generation_id": GEN, "queried": 10,
                        "answered": 4, "consumed": 2,
                        "pending": 6, "unavailable": 4})
        self.assertEqual(receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN), [])
        channels = ("dashboard", "telegram", "whatsapp",
                    "main_chat")
        self.assertEqual(receipt_mod.parity_problems(
            doc, {c: {"ABC123"} for c in channels},
            expected_channels=channels), [])

    def test_20_heads_must_agree(self):
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, live_head="a" * 40)

    def _forged_problems(self, mutate):
        doc = build(self.dir)
        mutate(doc)
        doc["content_hash"] = receipt_mod.content_hash(doc)
        path = receipt_mod.receipt_path(self.dir, DATE)
        with open(path, "w") as fh:
            json.dump(doc, fh)
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            receipt_mod.freeze_receipt(self.dir, doc)
        return problems

    def test_24_crash_shapes_refuse_by_name(self):
        cases = [
            lambda d: d["artefacts"]["codes"].update(sha256=12345),
            lambda d: d["rows"][13].update(
                canonical_row_id=["adopted:1:adopted_1"]),
            lambda d: d["rows"][12].pop("code"),
            lambda d: d["rows"][12].pop("link"),
        ]
        for mutate in cases:
            problems = self._forged_problems(mutate)
            self.assertTrue(problems, mutate)
        doc = build(self.dir)
        doc["supersedes"] = {}
        doc["supersedes"]["self"] = doc["supersedes"]
        with self.assertRaises(receipt_mod.ReceiptRefused):
            receipt_mod.freeze_receipt(self.dir, doc)

    def test_25_copied_text_and_extra_fields_refuse(self):
        big = "Feeling Lucky " + "x" * 5000
        cases = [
            lambda d: d.update(extra=big),
            lambda d: d["rows"][0].update(extra=big),
            lambda d: d["signed_final_coverage"].update(extra=big),
            lambda d: d["arbiter"].update(extra=big),
            lambda d: d["enrichment"].update(extra=big),
            lambda d: d["rows"][12].update(reload_drift=[big]),
            lambda d: d.update(supersedes={"note": big}),
            lambda d: d.update(early_carried=[{
                "code": "XYZ789", "source_generation": "early-gen",
                "reason": big, "reload_verified": True}]),
            lambda d: d.update(early_carried=[{
                "code": "XYZ789", "source_generation": ["early"],
                "reason": "carried", "reload_verified": True}]),
            lambda d: d["rows"][0].update(
                reason="Feeling Lucky route"),
            lambda d: d.update(arbiter={"x": 1}),
        ]
        for mutate in cases:
            problems = self._forged_problems(mutate)
            self.assertTrue(problems, mutate)

    def test_26_loose_shapes_refuse(self):
        cases = [
            lambda d: d["rows"][12].update(
                booked_leg_count=1, requested_leg_count=True,
                reload_leg_count=True),
            lambda d: d.update(reload_calls=True),
            lambda d: d["rows"][0].update(code=False, link=0),
            lambda d: d["signed_final_coverage"].update(
                uncovered=False),
            lambda d: d.update(board_date="2027-02-99"),
            lambda d: d["artefacts"]["codes"].update(bytes=True),
        ]
        for mutate in cases:
            problems = self._forged_problems(mutate)
            self.assertTrue(problems, mutate)

    def test_27_builder_refuses_duplicate_sets_and_bad_odds(self):
        rows = rows63()
        rows[13] = dict(rows[13], state="alias")
        rows[14] = dict(rows[14], state="booked", code="XYZ789",
                        legs=[LEG, LEG2], combined_odds=3.42,
                        reload_verified=True, reload_leg_count=2,
                        reload_drift=[], journal_entry_id="j2")
        rows[14].pop("reason", None)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, rows=rows, reload_calls=2)
        rows = rows63()
        rows[12] = dict(rows[12], combined_odds="3.42")
        rows[13] = dict(rows[13], combined_odds="3.42")
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, rows=rows)

    def test_28_builder_artefact_identity_and_size(self):
        paths = artefacts(self.dir)
        outside = os.path.join(self.dir, "elsewhere.json")
        with open(outside, "wb") as fh:
            fh.write(b"outside\n")
        paths["codes"] = outside
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, artefact_paths=paths)

    def test_29_release_binding_never_run_folder_alone(self):
        doc = build(self.dir)
        receipt_mod.freeze_receipt(self.dir, doc)
        os.environ.pop("GOAT_RELEASE_SHA", None)
        os.environ.pop("GOAT_RELEASE_DIGEST", None)
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(any("unproven" in p for p in problems),
                        problems)
        os.environ["GOAT_RELEASE_SHA"] = HEAD
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(problems, problems)

    def test_30_symlinked_run_folder_and_fifo_refuse(self):
        doc = build(self.dir)
        link = os.path.join(self.dir, "linkdir")
        os.symlink(self.dir, link)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            receipt_mod.freeze_receipt(link, doc)
        path = receipt_mod.receipt_path(self.dir, DATE)
        os.mkfifo(path)
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(problems)

    def test_31_state_inapplicable_row_fields_refuse(self):
        big = "Feeling Lucky " + "x" * 5000
        cases = [
            lambda d: d["rows"][12].update(reason=big),
            lambda d: d["rows"][12].update(canonical_row_id=big),
            lambda d: d["rows"][0].update(
                combined_odds=big, journal_entry_id=big,
                reload_drift=[big], requested_leg_count=big,
                leg_set_hash=big, canonical_row_id=[big]),
            lambda d: d["rows"][13].pop("canonical_row_id"),
            lambda d: d["rows"][0].pop("reason"),
        ]
        for mutate in cases:
            self.assertTrue(self._forged_problems(mutate), mutate)

    def test_32_authority_exact_fields_and_counts(self):
        cases = [
            lambda d: d["arbiter"].update(note="invented"),
            lambda d: d["arbiter"].update(routed="seventy"),
            lambda d: d["arbiter"].update(routed=-1),
            lambda d: d["arbiter"].update(decided=10 ** 4000),
            lambda d: d["signed_final_coverage"].update(
                signed_finals="two"),
            lambda d: d["signed_final_coverage"].update(
                exact_covered=-1),
            lambda d: d["signed_final_coverage"].update(
                uncovered=0.0),
            lambda d: d["enrichment"].update(queried="ten"),
            lambda d: d["enrichment"].update(pending=-1),
            lambda d: d["enrichment"].update(consumed=99999,
                                              extra=1),
            lambda d: d.update(supersedes={"note": "invented"}),
            lambda d: d.update(schema_version=True),
            lambda d: d.update(created_at="not-a-time"),
            lambda d: d["rows"][12].update(
                combined_odds=10 ** 4000),
            lambda d: d.update(early_carried=[{
                "code": "ABC123", "source_generation": "early",
                "reason": "carried", "reload_verified": True}]),
            lambda d: d.update(early_carried=[{
                "code": "XYZ789", "source_generation": "early",
                "reason": None, "reload_verified": True}]),
        ]
        for mutate in cases:
            self.assertTrue(self._forged_problems(mutate), mutate)
        doc = build(self.dir, supersedes={
            "generation_id": "2027-01-01-early-000000-abcdef01",
            "content_hash": "e" * 64})
        self.assertEqual(doc["supersedes"]["generation_id"],
                         "2027-01-01-early-000000-abcdef01")

    def test_33_deep_nesting_refuses_by_name(self):
        doc = build(self.dir)
        receipt_mod.freeze_receipt(self.dir, doc)
        path = receipt_mod.receipt_path(self.dir, DATE)
        nested = "[" * 60000 + "]" * 60000
        with open(path, "w") as fh:
            fh.write('{"schema": "%s", "extra": %s}'
                     % (receipt_mod.SCHEMA, nested))
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(problems)
        record = os.path.join(tempfile.mkdtemp(),
                              "deep_release.json")
        with open(record, "w") as fh:
            fh.write('{"sha": %s}' % nested)
        os.environ.pop("GOAT_RELEASE_SHA", None)
        os.environ.pop("GOAT_RELEASE_DIGEST", None)
        os.environ["GOAT_RELEASE_RECORD"] = record
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(problems)

    def test_34_symlink_spellings_refuse(self):
        doc = build(self.dir)
        receipt_mod.freeze_receipt(self.dir, doc)
        link = os.path.join(self.dir, "linkdir")
        os.symlink(self.dir, link)
        for spelling in (link, link + "/", os.path.join(link, ".")):
            problems = receipt_mod.delivery_receipt_problems(
                spelling, board_date=DATE, generation_id=GEN)
            self.assertTrue(problems, spelling)
            with self.assertRaises(receipt_mod.ReceiptRefused):
                receipt_mod.freeze_receipt(spelling, doc)

    def test_35_builder_bound_and_named_refusals(self):
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, early_carried=[{
                "code": "not a code!", "source_generation": "early",
                "reason": "carried", "reload_verified": True}])
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, created_at="not-a-time")
        paths = artefacts(self.dir)
        other = tempfile.mkdtemp()
        for name, path in list(paths.items()):
            moved = os.path.join(other, os.path.basename(path))
            with open(path, "rb") as src, open(moved, "wb") as dst:
                dst.write(src.read())
            paths[name] = moved
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, artefact_paths=paths)

    def test_36_unhashable_state_and_leg_count_cap(self):
        cases = [
            lambda d: d["rows"][0].update(state=["lawful_empty"]),
            lambda d: d["rows"][0].update(state={"s": "lawful"}),
            lambda d: d["rows"][12].update(
                requested_leg_count=999999,
                booked_leg_count=999999,
                reload_leg_count=999999),
            lambda d: d["arbiter"].update(decided=999999),
            lambda d: d["signed_final_coverage"].update(
                exact_covered=999999),
            lambda d: d["enrichment"].update(answered=999999),
            lambda d: d.update(created_at="9999-01-01T00:00:00+01:00"),
            lambda d: d.update(supersedes={"generation_id": ""}),
            lambda d: d.update(supersedes={"generation_id": GEN}),
        ]
        for mutate in cases:
            self.assertTrue(self._forged_problems(mutate), mutate)

    def test_37_symlink_dotdot_spellings_refuse(self):
        doc = build(self.dir)
        receipt_mod.freeze_receipt(self.dir, doc)
        parent = tempfile.mkdtemp()
        link = os.path.join(parent, "link")
        os.symlink(self.dir, link)
        spelling = os.path.join(link, "..", os.path.basename(self.dir))
        # link/../<dir> resolves through the symlink target parent,
        # a different folder than the spelling names.
        problems = receipt_mod.delivery_receipt_problems(
            spelling, board_date=DATE, generation_id=GEN)
        self.assertTrue(problems, spelling)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            receipt_mod.freeze_receipt(spelling, doc)
        # Release record inside the run folder, dot-dot spelling.
        with open(os.path.join(self.dir, "release_sha.json"),
                  "w") as fh:
            json.dump({"sha": HEAD, "manifest_digest": "d" * 64}, fh)
        os.environ.pop("GOAT_RELEASE_SHA", None)
        os.environ.pop("GOAT_RELEASE_DIGEST", None)
        os.environ["GOAT_RELEASE_RECORD"] = os.path.join(
            link, "..", os.path.basename(self.dir),
            "release_sha.json")
        problems = receipt_mod.delivery_receipt_problems(
            self.dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(problems, problems)
        # Artefact spelled through a symlink out of the run folder.
        outside = tempfile.mkdtemp()
        os.makedirs(os.path.join(outside, "sub"))
        with open(os.path.join(outside, "codes.json"), "wb") as fh:
            fh.write(b"outside codes\n")
        escape = os.path.join(self.dir, "escape")
        os.symlink(os.path.join(outside, "sub"), escape)
        paths = artefacts(self.dir)
        paths["codes"] = os.path.join(escape, "..", "codes.json")
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, artefact_paths=paths)

    def test_38_freeze_filesystem_shapes_refuse_by_name(self):
        doc = build(self.dir)
        lock = receipt_mod.receipt_path(self.dir, DATE) + ".lock"
        os.makedirs(lock)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            receipt_mod.freeze_receipt(self.dir, doc)
        plain = os.path.join(self.dir, "plain_file")
        with open(plain, "w") as fh:
            fh.write("not a folder\n")
        with self.assertRaises(receipt_mod.ReceiptRefused):
            receipt_mod.freeze_receipt(plain, doc)

    def test_39_supersedes_generation_and_run_folder_text(self):
        hash_only = {"content_hash": "a" * 64}
        problems = self._forged_problems(
            lambda d: d.update(supersedes=hash_only))
        self.assertTrue(problems, problems)
        with self.assertRaises(receipt_mod.ReceiptRefused):
            build(self.dir, supersedes=hash_only)
        doc = build(self.dir)
        cwd = os.getcwd()
        tmp = tempfile.mkdtemp()
        try:
            os.chdir(tmp)
            for bad in (None, "", 12345):
                with self.assertRaises(receipt_mod.ReceiptRefused):
                    receipt_mod.freeze_receipt(bad, doc)
            self.assertEqual(os.listdir(tmp), [])
        finally:
            os.chdir(cwd)

    def test_40_nul_run_folder_and_resume_folder_checks(self):
        doc = build(self.dir)
        for bad in ("\x00", self.dir + "\x00"):
            with self.assertRaises(receipt_mod.ReceiptRefused):
                receipt_mod.freeze_receipt(bad, doc)
            problems = receipt_mod.delivery_receipt_problems(
                bad, board_date=DATE, generation_id=GEN)
            self.assertTrue(problems, bad)
            state = receipt_mod.resume_state(
                bad, board_date=DATE, journal_exists=True,
                codes_exists=True, report_exists=True,
                sent_unrecorded_channels=())
            self.assertEqual(state["action"], "unknown_folder_stop")
        for bad in (None, 12345, ""):
            state = receipt_mod.resume_state(
                bad, board_date=DATE, journal_exists=True,
                codes_exists=True, report_exists=True,
                sent_unrecorded_channels=())
            self.assertEqual(state["action"], "unknown_folder_stop")
        padded = self._forged_problems(lambda d: d.update(
            supersedes={"generation_id": " " + GEN + " "}))
        self.assertTrue(padded, padded)

    def test_41_surrogate_run_folder_refuses_by_name(self):
        doc = build(self.dir)
        for bad in ("\ud800", self.dir + "\ud800"):
            with self.assertRaises(receipt_mod.ReceiptRefused):
                receipt_mod.freeze_receipt(bad, doc)
            problems = receipt_mod.delivery_receipt_problems(
                bad, board_date=DATE, generation_id=GEN)
            self.assertTrue(problems, bad)
            state = receipt_mod.resume_state(
                bad, board_date=DATE, journal_exists=True,
                codes_exists=True, report_exists=True,
                sent_unrecorded_channels=())
            self.assertEqual(state["action"], "unknown_folder_stop")
            with self.assertRaises(receipt_mod.ReceiptRefused):
                receipt_mod.receipt_path(bad, DATE)
            self.assertEqual(
                receipt_mod.expected_release(bad), (None, None))


if __name__ == "__main__":
    unittest.main()
