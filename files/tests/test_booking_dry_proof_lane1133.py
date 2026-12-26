"""Lane 1133 booking dry proof runner.

Fakes and disposable files only. This runner never calls a
provider, mints a real code, books, delivers, changes a job, or
prints a synthetic marker. Marker absence is asserted as a
boolean so a failure cannot echo the marker into a log.
"""
import contextlib
import copy
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_early_slips  # noqa: E402
import book_feeling_lucky  # noqa: E402
import book_main_slips as BMS  # noqa: E402
import book_slips_api as BSA  # noqa: E402
import booking_journal  # noqa: E402
import delivery_receipts  # noqa: E402
import release_gate_composition  # noqa: E402
import suite_gate  # noqa: E402

MARKER = "LANE1133-SYNTHETIC-MARKER-9f27"
CATEGORY = "three_odds"
GENERATION = "2026-12-26-main-010000-abcdef12"


def bound_leg(event="sr:match:113301", market="Over/Under",
              specifier="total=1.5", outcome="Over 1.5",
              built_odds=1.50, current_odds=1.55):
    return {
        "eventId": event,
        "match": "Home v Away",
        "home": "Home",
        "away": "Away",
        "bound_market": market,
        "bound_market_id": 18,
        "bound_specifier": specifier,
        "bound_outcome": outcome,
        "bound_outcome_id": 12,
        "bound_odds": current_odds,
        "analysed_odds": built_odds,
        "specifier": specifier,
        "odds": current_odds,
        "_match": "Home v Away",
        "_market": market,
        "_market_id": 18,
        "_outcome": outcome,
        "_outcome_id": 12,
        "_analysed_odds": built_odds,
        "outcomeId": 12,
    }


def clean_legs():
    return [
        bound_leg(),
        bound_leg(
            event="sr:match:113302", market="1X2", specifier="",
            outcome="Home", built_odds=2.10, current_odds=2.00),
    ]


class FakeMint:
    def __init__(self):
        self.calls = 0
        self.seen = []

    def __call__(self, legs):
        self.calls += 1
        self.seen.append([
            (leg["eventId"], leg["bound_market"],
             leg["bound_specifier"], leg["bound_outcome"],
             leg["bound_odds"])
            for leg in legs
        ])
        return {"code": "DRY1133", "ticket_legs": len(legs)}


class BookingDryProofLane1133Test(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.journal_path = os.path.join(self.td.name, "journal.json")

    def assert_marker_absent(self, *surfaces):
        for surface in surfaces:
            if isinstance(surface, bytes):
                absent = MARKER.encode() not in surface
            else:
                absent = MARKER not in str(surface)
            self.assertTrue(absent, "synthetic marker leaked")

    def write_json(self, path, doc):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    def booked_journal(self, legs=None):
        legs = legs or clean_legs()
        fake = FakeMint()
        code_info = fake(legs)
        total = BSA.achieved_odds(legs)
        entry = BSA.journal_code_record(
            None, code_info, len(legs), total, "3 odds", CATEGORY,
            verified=True, booked_legs=legs)
        booking_journal.atomic_write_json(
            self.journal_path, {"slips": {"3 odds": entry}})
        return fake, entry, total

    def test_clean_dry_run_exact_identity_drift_reload_and_dedupe(self):
        legs = clean_legs()
        ids_only = copy.deepcopy(legs)
        ids_only[0]["bound_market_id"] = 999
        ids_only[0]["bound_outcome_id"] = 888
        ids_only[0]["_market_id"] = 999
        ids_only[0]["outcomeId"] = 888
        self.assertEqual(
            booking_journal.leg_set_hash(legs, category=CATEGORY),
            booking_journal.leg_set_hash(ids_only, category=CATEGORY))

        other_fixture = copy.deepcopy(legs)
        other_fixture[0]["eventId"] = "sr:match:113399"
        self.assertNotEqual(
            booking_journal.leg_set_hash(legs, category=CATEGORY),
            booking_journal.leg_set_hash(
                other_fixture, category=CATEGORY))

        built = copy.deepcopy(legs)
        for leg in built:
            leg["bound_odds"] = leg["analysed_odds"]
            leg["odds"] = leg["analysed_odds"]
        self.assertEqual(
            booking_journal.leg_set_hash(built, category=CATEGORY),
            booking_journal.leg_set_hash(legs, category=CATEGORY))
        self.assertNotEqual(
            booking_journal.leg_identity_hash(built, category=CATEGORY),
            booking_journal.leg_identity_hash(legs, category=CATEGORY))

        fake, entry, total = self.booked_journal(legs)
        self.assertEqual(fake.calls, 1)
        self.assertEqual(fake.seen[0][0][1:],
                         ("Over/Under", "total=1.5", "Over 1.5", 1.55))
        records = BSA.booked_leg_records(legs)
        self.assertEqual(records[0]["analysed_odds"], 1.50)
        self.assertEqual(records[0]["bound_odds"], 1.55)
        self.assertEqual(total, 3.10)
        self.assertEqual(BSA.achieved_odds(records), 3.10)

        reloaded = BSA.load_journal(self.journal_path)
        booked_surface = copy.deepcopy(reloaded["slips"]["3 odds"])
        entry["code"] = "MUTATED1"
        legs[0]["bound_outcome"] = "Under 1.5"
        fake.seen[0][0] = ("mutated",)
        reloaded_again = BSA.load_journal(self.journal_path)
        self.assertEqual(reloaded_again["slips"]["3 odds"],
                         booked_surface)

        # Simulated restart: a fresh reload, not memory, decides
        # that the same slip must not mint again.
        restart_entry = reloaded_again["slips"]["3 odds"]
        self.assertTrue(
            booking_journal.journal_entry_blocks_retry(restart_entry))
        ok, why = booking_journal.journal_skip_proof(
            restart_entry, clean_legs(), clean_legs(),
            category=CATEGORY)
        self.assertTrue(ok, why)
        self.assertEqual(fake.calls, 1)

    def test_ambiguous_intent_and_cancelled_tombstone_block(self):
        ambiguous = {
            "status": "ambiguous", "code": None, "booked": 0,
            "totalOdds": None, "verified": False,
            "error": "fake timeout after mint request",
        }
        self.assertTrue(booking_journal.journal_entry_blocks_retry(
            ambiguous, force=True))

        legs = clean_legs()
        leg_hash = booking_journal.leg_set_hash(
            legs, category=CATEGORY)
        first = booking_journal.record_cancelled_tombstone(
            self.journal_path, "CANCEL1133", CATEGORY, GENERATION,
            leg_hash, "cancelled in dry proof",
            cancelled_at_utc="2026-12-26T00:33:00+00:00")
        second = booking_journal.record_cancelled_tombstone(
            self.journal_path, "CANCEL1134", CATEGORY, GENERATION,
            leg_hash, "second cancelled code in dry proof",
            cancelled_at_utc="2026-12-26T00:34:00+00:00")
        with open(self.journal_path, encoding="utf-8") as fh:
            doc = json.load(fh)
        self.assertEqual(doc["cancelled_tombstones"][0], first)
        self.assertEqual(doc["cancelled_tombstones"][1], second)
        match = booking_journal.tombstone_match(
            doc, CATEGORY, GENERATION, leg_hash,
            recorded_code="CANCEL1133")
        self.assertIsNotNone(match)
        refusal = booking_journal.tombstone_refusal(
            match, CATEGORY, GENERATION)
        self.assertIn("cancelled-code tombstone match", refusal)
        self.assertTrue("CANCEL1133" not in refusal)

    def mutation_results(self):
        results = {}
        legs = clean_legs()
        _fake, entry, _total = self.booked_journal(legs)

        def identity_mutation(name, mutate):
            changed = copy.deepcopy(legs)
            mutate(changed)
            ok, why = booking_journal.journal_skip_proof(
                entry, changed, legs, category=CATEGORY)
            results[name] = (
                "identity_mismatch" if not ok and "identity" in why
                else "not_refused",
                why)

        identity_mutation(
            "specifier_deleted",
            lambda rows: (rows[0].pop("bound_specifier"),
                          rows[0].pop("specifier")))
        identity_mutation(
            "specifier_emptied",
            lambda rows: rows[0].update(
                bound_specifier="", specifier=""))
        identity_mutation(
            "outcome_swapped",
            lambda rows: rows[0].update(
                bound_outcome="Under 1.5", _outcome="Under 1.5"))
        identity_mutation(
            "market_variant_spelling",
            lambda rows: rows[0].update(
                bound_market="Over-Under", _market="Over-Under"))

        duplicate_path = os.path.join(self.td.name, "duplicate.json")
        with open(duplicate_path, "w", encoding="utf-8") as fh:
            fh.write(
                '{"slips": {"3 odds": {"status": "failed", '
                '"error": "first"}, "3 odds": {"status": "failed", '
                '"error": "%s"}}}' % MARKER)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            with self.assertRaises(SystemExit):
                BSA.load_journal(duplicate_path)
        results["journal_entry_duplicated"] = (
            "duplicate_json_key"
            if "duplicate JSON key" in out.getvalue()
            else "not_refused",
            out.getvalue())

        truncated_path = os.path.join(self.td.name, "truncated.json")
        with open(truncated_path, "w", encoding="utf-8") as fh:
            fh.write('{"slips": {"3 odds": {"status": "ambig')
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            with self.assertRaises(SystemExit):
                BSA.load_journal(truncated_path)
        results["journal_entry_truncated"] = (
            "journal_corrupt"
            if "booking journal corrupt" in out.getvalue()
            else "not_refused",
            out.getvalue())

        receipts_dir = os.path.join(self.td.name, "receipts")
        os.makedirs(receipts_dir)
        self.write_json(
            os.path.join(receipts_dir, "delivery_receipts.json"),
            delivery_receipts.empty_doc())
        sibling = delivery_receipts.empty_doc()
        sibling["correction_id"] = "corr-1133"
        sibling["corrections"] = [{
            "correction_id": "corr-1133",
            "prior_withheld_message_id": None,
            "cancelled_codes": [],
            "generation_id": None,
            "audit": {"generation_conflict": MARKER},
        }]
        self.write_json(
            os.path.join(
                receipts_dir, "delivery_receipts_correction2.json"),
            sibling)
        merged = delivery_receipts.load_delivery_receipts_set(
            receipts_dir)
        results["receipts_sibling_nested_conflict"] = (
            "generation_conflict"
            if merged.get("generation_conflict") else "not_refused",
            json.dumps(merged, sort_keys=True))

        tomb_path = os.path.join(self.td.name, "tombstone.json")
        leg_hash = booking_journal.leg_set_hash(
            legs, category=CATEGORY)
        booking_journal.record_cancelled_tombstone(
            tomb_path, "CANCEL1133", CATEGORY, GENERATION, leg_hash,
            "cancelled in dry proof",
            cancelled_at_utc="2026-12-26T00:33:00+00:00")
        with open(tomb_path, encoding="utf-8") as fh:
            tomb_doc = json.load(fh)
        tomb_doc["cancelled_tombstones"][0]["leg_set_hash"] = \
            hashlib.sha256(MARKER.encode()).hexdigest()
        self.write_json(tomb_path, tomb_doc)
        with open(tomb_path, "rb") as fh:
            before = fh.read()
        try:
            booking_journal.record_cancelled_tombstone(
                tomb_path, "CANCEL1133", CATEGORY, GENERATION,
                leg_hash, "cancelled in dry proof",
                cancelled_at_utc="2026-12-26T00:33:00+00:00")
            refusal = "not_refused"
            surface = ""
        except ValueError as exc:
            refusal = ("tombstone_edit_refused"
                       if "refusing to edit a tombstone" in str(exc)
                       else "wrong_refusal")
            surface = str(exc)
        with open(tomb_path, "rb") as fh:
            self.assertEqual(fh.read(), before)
        results["tombstone_entry_edited"] = (refusal, surface)

        lock_path = os.path.join(self.td.name, "locked-journal.json")
        held = booking_journal.acquire_journal_lock(lock_path)
        try:
            try:
                second = booking_journal.acquire_journal_lock(lock_path)
                second.close()
                refusal = "not_refused"
            except BlockingIOError:
                refusal = "journal_lock_held"
        finally:
            held.close()
        results["lock_file_held"] = (refusal, refusal)

        code_path = os.path.join(
            self.td.name, "feeling_lucky_code.json")
        self.write_json(code_path, {
            "code": "DRY1133", "generation_id": GENERATION,
            "board_fingerprint": "fingerprint-1133",
            "marker": MARKER,
        })
        refusal = book_feeling_lucky.orphan_code_record_refusal(
            None, code_path)
        results["intent_record_removed_after_mint"] = (
            "orphan_code_record"
            if refusal and "missing journal entry" in refusal
            else "not_refused",
            refusal or "")

        with open(tomb_path, encoding="utf-8") as fh:
            cancelled_doc = json.load(fh)
        # Restore the lawful tombstone row for the resubmission
        # case. The edited-row case above already proved the
        # writer refuses to repair it in place.
        cancelled_doc["cancelled_tombstones"][0]["leg_set_hash"] = \
            leg_hash
        match = booking_journal.tombstone_match(
            cancelled_doc, CATEGORY, GENERATION, leg_hash,
            recorded_code="CANCEL1133")
        refusal = booking_journal.tombstone_refusal(
            match, CATEGORY, GENERATION) if match else ""
        results["cancelled_code_resubmitted"] = (
            "cancelled_code_tombstone"
            if "cancelled-code tombstone match" in refusal
            else "not_refused",
            refusal)

        unbound = {"status": "intent", "error": "intent unbound"}
        decision = book_feeling_lucky.journal_decision(
            unbound, {"board_fingerprint": "fingerprint-1133"},
            force=True)
        refusal = book_feeling_lucky.blocking_refusal(unbound)
        results["feeling_intent_unbound"] = (
            "feeling_intent_blocked"
            if decision == "blocked" and "REFUSED" in refusal
            else "not_refused",
            refusal)

        now = datetime.now(timezone.utc)
        suite_doc = {
            "status": "PASS", "exit_code": 0, "result_line": "OK",
            "repo_head": "a" * 40,
            "run_date": "2026-12-26",
            "recorded_at_utc": now.isoformat(),
            "log_completed_at_utc": now.isoformat(),
        }
        failures = []
        release_gate_composition._check_suite(
            os.path.join(self.td.name, "2026-12-26"), suite_doc,
            failures, "b" + "a" * 39, now)
        results["release_sha_altered"] = (
            "executing_head_mismatch"
            if any("does not equal the executing head" in row
                   for row in failures) else "not_refused",
            "\n".join(failures))

        exec_dir = os.path.join(self.td.name, "executing")
        os.makedirs(exec_dir)
        for name in ("a.py", "b.py"):
            with open(os.path.join(exec_dir, name), "w",
                      encoding="utf-8") as fh:
                fh.write("# dry proof\n")
        manifest_path = os.path.join(
            exec_dir, "gate_modules_manifest.json")
        self.write_json(manifest_path, {
            "modules": ["a.py", "b.py"], "import_closure": []})
        digest = suite_gate._manifest_digest(exec_dir)
        self.write_json(os.path.join(exec_dir, "release_sha.json"), {
            "sha": "a" * 40, "manifest_digest": digest})
        self.write_json(manifest_path, {
            "modules": ["a.py"], "import_closure": []})
        head, detail = suite_gate.executing_head(exec_dir)
        results["manifest_name_removed"] = (
            "manifest_digest_mismatch"
            if head is None and "manifest digest mismatch" in detail
            else "not_refused",
            detail)

        labels = []
        for position in ("inside", "straddling", "after"):
            if position == "inside":
                message = MARKER
            elif position == "straddling":
                message = "x" * 295 + MARKER
            else:
                message = "x" * 320 + MARKER
            labels.append(booking_journal.safe_response_label({
                "bizCode": 19411, "message": message}))
        results["echo_marker_across_300"] = (
            "parsed_rejection_shape_only"
            if all("bizCode=19411" in label for label in labels)
            else "not_refused",
            "\n".join(labels))

        return results

    def test_fifteen_one_field_mutations_refuse_by_name(self):
        results = self.mutation_results()
        expected = {
            "specifier_deleted": "identity_mismatch",
            "specifier_emptied": "identity_mismatch",
            "outcome_swapped": "identity_mismatch",
            "market_variant_spelling": "identity_mismatch",
            "journal_entry_duplicated": "duplicate_json_key",
            "journal_entry_truncated": "journal_corrupt",
            "receipts_sibling_nested_conflict": "generation_conflict",
            "tombstone_entry_edited": "tombstone_edit_refused",
            "lock_file_held": "journal_lock_held",
            "intent_record_removed_after_mint": "orphan_code_record",
            "cancelled_code_resubmitted": "cancelled_code_tombstone",
            "feeling_intent_unbound": "feeling_intent_blocked",
            "release_sha_altered": "executing_head_mismatch",
            "manifest_name_removed": "manifest_digest_mismatch",
            "echo_marker_across_300": "parsed_rejection_shape_only",
        }
        self.assertEqual(set(results), set(expected))
        self.assertEqual(len(results), 15)
        for name, refusal in expected.items():
            actual, surface = results[name]
            self.assertEqual(actual, refusal, name)
            self.assert_marker_absent(surface)

    def test_bookers_do_not_echo_raw_parsed_rejection(self):
        for name in ("book_main_slips.py", "book_slips_api.py",
                     "book_feeling_lucky.py", "book_early_slips.py"):
            with open(os.path.join(FILES, name),
                      encoding="utf-8") as fh:
                source = fh.read()
            self.assertTrue("str(resp)[:300]" not in source, name)
            self.assertTrue(
                "json.dumps(resp)[:400]" not in source, name)
            self.assertTrue("bizCode={resp.get" not in source, name)
            self.assertTrue("bizCode_{d.get" not in source, name)
            self.assertTrue("bizCode={d.get" not in source, name)

    def test_duplicate_keys_refuse_in_code_bearing_loaders(self):
        dup = '{"slips": {"a": {"code": "x"}}, "slips": {}}'
        path = os.path.join(self.td.name, "codes.json")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(dup)
        for loader in (lambda: BSA._load_existing_json(path),
                       lambda: BMS._load_existing_json(path)):
            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit):
                    loader()
        with open(os.path.join(self.td.name, "early_codes.json"),
                  "w", encoding="utf-8") as fh:
            fh.write(dup)
        with self.assertRaises(ValueError):
            BSA.load_early_codes(self.td.name)
        with open(os.path.join(self.td.name, "early_booking.json"),
                  "w", encoding="utf-8") as fh:
            fh.write(dup)
        with self.assertRaises(ValueError):
            BSA.load_early_booking(self.td.name)
        # Tombstone writer must not erase a hidden booked entry.
        with open(self.journal_path, "w", encoding="utf-8") as fh:
            fh.write(dup)
        with self.assertRaises(ValueError):
            booking_journal.record_cancelled_tombstone(
                self.journal_path, "DRY1133", CATEGORY, GENERATION,
                "a" * 64, "synthetic")
        with open(self.journal_path, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), dup)
        # Feeling code record duplicate generation refuses.
        record = os.path.join(self.td.name, "feeling_code.json")
        with open(record, "w", encoding="utf-8") as fh:
            fh.write('{"generation_id": "old", '
                     '"generation_id": "%s", '
                     '"board_fingerprint": "fp"}' % GENERATION)
        entry = {"generation_id": GENERATION,
                 "board_fingerprint": "fp"}
        refusal = book_feeling_lucky.code_record_refusal(
            entry, record)
        self.assertTrue(refusal is not None)

    def test_safe_response_label_bounds_business_code(self):
        for response in ({"bizCode": MARKER},
                         {"bizCode": 10 ** 5000},
                         [MARKER],
                         {"bizCode": True}):
            label = booking_journal.safe_response_label(response)
            self.assert_marker_absent(label)
            self.assertTrue(len(label) < 200, label)
            self.assertTrue("bizCode=unrecorded" in label, label)

    def test_orphan_and_standing_code_record_guards(self):
        dangling = os.path.join(self.td.name, "dangling.json")
        os.symlink(os.path.join(self.td.name, "missing.json"),
                   dangling)
        refusal = book_feeling_lucky.orphan_code_record_refusal(
            None, dangling)
        self.assertTrue(refusal is not None)
        record = os.path.join(self.td.name, "standing.json")
        self.write_json(record, {
            "generation_id": "newer-generation",
            "board_fingerprint": "newer-fingerprint"})
        entry = {"code": "DRY1133", "generation_id": GENERATION,
                 "board_fingerprint": "older-fingerprint"}
        refusal = book_feeling_lucky.standing_code_record_refusal(
            entry, record)
        self.assertTrue(refusal is not None)
        self.assert_marker_absent(refusal)


if __name__ == "__main__":
    unittest.main()
