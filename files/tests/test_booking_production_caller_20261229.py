"""Booking production caller prep: check mode mints nothing.

Every artefact here is synthetic and local. No bookmaker call,
no code, no send, no journal write may happen in check mode.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

if sys.platform == "win32":
    _fcntl = types.ModuleType("fcntl")
    _fcntl.LOCK_EX = 2
    _fcntl.LOCK_NB = 4
    _fcntl.LOCK_UN = 8
    _fcntl.flock = lambda fd, op: None
    sys.modules.setdefault("fcntl", _fcntl)

import booking_production_caller as prod  # noqa: E402
import delivery_receipts  # noqa: E402

GEN = "2026-12-29-main-000001-abcd1234"
DATE = "2026-12-29"


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


def census(**overrides):
    row = {
        "board_date": DATE,
        "generation_id": GEN,
        "queried": 4,
        "answered": 3,
        "accepted": 3,
        "joined": 3,
        "consumed": 3,
        "rejected": 0,
        "pending": 0,
        "unavailable": 1,
        "expired": 0,
        "reader_stamped": 3,
        "by_field": {},
        "owner": "agent",
        "lease_expires_at": None,
        "stop_reason": None,
        "fixture_event_ids": ["sr:match:1", "sr:match:2"],
        "enrichment_run_completed": True,
        "gaps_named": True,
    }
    row.update(overrides)
    return row


def goat_entry():
    return {"category": "three_odds", "name": "3 odds", "legs": [{
        "eventId": "sr:match:1", "fixture": "H1 v A1",
        "home": "H1", "away": "A1", "odds": 1.5,
        "book_as": {"market_name": "Draw No Bet", "specifier": "",
                    "selection_desc": "Home"}}]}


class ProductionCallerCheckTest(unittest.TestCase):
    def run_dir(self, with_census=True, with_native=True,
                with_verdicts=True):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        if with_census:
            write_json(os.path.join(
                td.name, "aimode_enrichment_census.json"), census())
        write_json(os.path.join(td.name, "slips.json"),
                   {"slips": [goat_entry()]})
        if with_verdicts:
            write_json(os.path.join(td.name, "verdicts.json"), {
                "date": DATE, "run": "main",
                "generated_at_utc": "2026-12-29T00:00:00Z",
                "generation_id": GEN,
                "fixture_universe_event_ids": [
                    "sr:match:1", "sr:match:2"],
                "verdicts": [{
                    "eventId": "sr:match:1",
                    "market": "Draw No Bet",
                    "specifier": "",
                    "outcome": "Home",
                    "arbiter_final": True}]})
        if with_native:
            write_json(os.path.join(
                td.name, "oracle_native_categories.json"),
                {"generation_id": GEN,
                 "entries": [{"category": "STATS_GOALS",
                              "name": "Stats Goals",
                              "legs": goat_entry()["legs"]}]})
        return td.name

    def test_check_assembles_entries_and_refuses_at_mint_seam(self):
        run_dir = self.run_dir()
        plan = prod.check_production_booking(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertEqual(plan["goat_entries"], 1)
        self.assertEqual(plan["native_entries"], 1)
        self.assertIsNone(plan["native_blocker"])
        self.assertEqual(plan["minted"], 0)
        self.assertTrue(plan["refused"])
        self.assertTrue(any("mint seam" in reason
                            for reason in plan["reasons"]),
                        plan["reasons"])
        self.assertFalse(os.path.exists(plan["journal_path"]))

    def test_missing_census_refuses_before_seam_check(self):
        run_dir = self.run_dir(with_census=False)
        plan = prod.check_production_booking(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertEqual(plan["minted"], 0)
        self.assertTrue(plan["refused"])
        self.assertFalse(any("mint seam" in reason
                             for reason in plan["reasons"]),
                         plan["reasons"])
        self.assertFalse(os.path.exists(plan["journal_path"]))

    def test_absent_native_artefact_is_named_not_invented(self):
        run_dir = self.run_dir(with_native=False)
        plan = prod.check_production_booking(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertEqual(plan["native_entries"], 0)
        self.assertIn("oracle_native_categories.json absent",
                      plan["native_blocker"])
        self.assertEqual(plan["minted"], 0)

    def test_absent_slips_refuses_by_name(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        with self.assertRaises(prod.ArtefactRefused) as caught:
            prod.load_goat_entries(td.name)
        self.assertIn("slips.json absent", str(caught.exception))

    def test_book_flag_listing_failure_mints_nothing(self):
        # Test-change-reason: --book is wired live in the serial
        # slot; a listing failure must refuse by name, mint none.
        run_dir = self.run_dir()
        fake = types.ModuleType("book_slips_api")
        fake.fetch_listing = lambda: []
        fake.fetch_listing_or_error = (
            lambda fetch, dry_run: (None, "offline"))
        prior = sys.modules.get("book_slips_api")
        sys.modules["book_slips_api"] = fake
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                code = prod.main([
                    "--run-dir", run_dir, "--board-date", DATE,
                    "--generation-id", GEN, "--book"])
        finally:
            if prior is None:
                del sys.modules["book_slips_api"]
            else:
                sys.modules["book_slips_api"] = prior
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(
            prod.journal_path_for(run_dir)))

    def cli(self, run_dir):
        with contextlib.redirect_stdout(io.StringIO()):
            return prod.main([
                "--run-dir", run_dir, "--board-date", DATE,
                "--generation-id", GEN])

    def test_empty_population_refuses_and_cli_exits_nonzero(self):
        run_dir = self.run_dir(with_native=False)
        write_json(os.path.join(run_dir, "slips.json"),
                   {"slips": []})
        plan = prod.check_production_booking(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(plan["refused"])
        self.assertTrue(any("population is empty" in reason
                            for reason in plan["reasons"]),
                        plan["reasons"])
        self.assertEqual(self.cli(run_dir), 2)
        self.assertFalse(os.path.exists(plan["journal_path"]))

    def test_cli_exits_nonzero_on_every_refusal(self):
        for run_dir in (self.run_dir(with_census=False),
                        self.run_dir(with_native=False),
                        self.run_dir()):
            self.assertEqual(self.cli(run_dir), 2)

    def test_unmintable_entries_refuse_by_name_not_crash(self):
        for slips in ([{"category": "three_odds", "legs": []}],
                      ["not-a-record"],
                      [{"category": "three_odds",
                        "legs": ["not-a-record"]}]):
            run_dir = self.run_dir()
            write_json(os.path.join(run_dir, "slips.json"),
                       {"slips": slips})
            plan = prod.check_production_booking(
                run_dir, board_date=DATE, generation_id=GEN)
            self.assertTrue(plan["refused"], slips)
            self.assertEqual(plan["minted"], 0)
            self.assertFalse(os.path.exists(plan["journal_path"]))

    def test_absent_verdicts_signed_guard_refuses_by_name(self):
        run_dir = self.run_dir(with_verdicts=False)
        plan = prod.check_production_booking(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(plan["refused"])
        self.assertTrue(any("signed-final guard" in reason
                            for reason in plan["reasons"]),
                        plan["reasons"])
        self.assertEqual(self.cli(run_dir), 2)

    def test_signed_final_erased_from_entries_refuses(self):
        run_dir = self.run_dir()
        write_json(os.path.join(run_dir, "verdicts.json"), {
            "date": DATE, "run": "main",
            "generated_at_utc": "2026-12-29T00:00:00Z",
            "generation_id": GEN,
            "fixture_universe_event_ids": ["sr:match:1"],
            "verdicts": [{
                "eventId": "sr:match:1",
                "market": "Draw No Bet", "specifier": "",
                "outcome": "Away", "arbiter_final": True}]})
        plan = prod.check_production_booking(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(plan["refused"])
        self.assertTrue(any("signed final" in reason
                            for reason in plan["reasons"]),
                        plan["reasons"])
        self.assertFalse(any("mint seam" in reason
                             for reason in plan["reasons"]))

    def test_native_both_shapes_refuse_ambiguous(self):
        run_dir = self.run_dir()
        write_json(os.path.join(
            run_dir, "oracle_native_categories.json"),
            {"entries": [], "categories": [
                {"category": "STATS_GOALS",
                 "legs": goat_entry()["legs"]}]})
        with self.assertRaises(prod.ArtefactRefused) as caught:
            prod.load_native_entries(run_dir)
        self.assertIn("both entries and categories",
                      str(caught.exception))


    def real_envelope(self, **overrides):
        """The merge_main verdicts.json shape, exactly."""
        doc = {
            "date": DATE, "run": "main",
            "generated_at_utc": "2026-12-29T00:00:00Z",
            "generation_id": GEN,
            "fixture_universe_event_ids": [
                "sr:match:1", "sr:match:2"],
            "verdicts": [{
                "eventId": "sr:match:1",
                "market": "Draw No Bet", "specifier": "",
                "outcome": "Home", "arbiter_final": True}],
            "longshot_watch": [], "quarantined": []}
        doc.update(overrides)
        return doc

    def refused_plan(self, run_dir, **kwargs):
        plan = prod.check_production_booking(
            run_dir, board_date=DATE, generation_id=GEN,
            **kwargs)
        self.assertTrue(plan["refused"], plan)
        self.assertEqual(plan["minted"], 0)
        self.assertFalse(any("mint seam" in reason
                             for reason in plan["reasons"]),
                         plan["reasons"])
        self.assertFalse(os.path.exists(plan["journal_path"]))
        return plan

    def test_real_envelope_binds_date_and_generation(self):
        run_dir = self.run_dir()
        write_json(os.path.join(run_dir, "verdicts.json"),
                   self.real_envelope())
        plan = prod.check_production_booking(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(any("mint seam" in reason
                            for reason in plan["reasons"]),
                        plan["reasons"])

    def test_stale_or_missing_envelope_date_refuses(self):
        for doc in (self.real_envelope(date="2026-12-28"),
                    {k: v for k, v in
                     self.real_envelope().items()
                     if k != "date"}):
            run_dir = self.run_dir()
            write_json(os.path.join(run_dir, "verdicts.json"),
                       doc)
            plan = self.refused_plan(run_dir)
            self.assertTrue(any("date" in reason
                                for reason in plan["reasons"]),
                            plan["reasons"])
            self.assertEqual(self.cli(run_dir), 2)

    def test_unproven_or_mismatched_generation_refuses(self):
        docs = (
            {k: v for k, v in self.real_envelope().items()
             if k != "generation_id"},
            self.real_envelope(
                generation_id="2026-12-29-main-000002-efgh5678"))
        for doc in docs:
            run_dir = self.run_dir()
            write_json(os.path.join(run_dir, "verdicts.json"),
                       doc)
            plan = self.refused_plan(run_dir)
            self.assertTrue(any("generation" in reason
                                for reason in plan["reasons"]),
                            plan["reasons"])
            self.assertEqual(self.cli(run_dir), 2)

    def test_bare_list_verdicts_refuse_unbound_on_cli(self):
        run_dir = self.run_dir()
        write_json(os.path.join(run_dir, "verdicts.json"),
                   self.real_envelope()["verdicts"])
        plan = self.refused_plan(run_dir)
        self.assertTrue(any("bare" in reason
                            for reason in plan["reasons"]),
                        plan["reasons"])
        self.assertEqual(self.cli(run_dir), 2)

    def test_absent_empty_malformed_universe_refuses(self):
        universes = (None, [], "sr:match:1", [1], [""],
                     [" sr:match:1"],
                     ["sr:match:1", "sr:match:1"])
        for universe in universes:
            doc = self.real_envelope()
            if universe is None:
                del doc["fixture_universe_event_ids"]
            else:
                doc["fixture_universe_event_ids"] = universe
            run_dir = self.run_dir()
            write_json(os.path.join(run_dir, "verdicts.json"),
                       doc)
            plan = self.refused_plan(run_dir)
            self.assertTrue(any(
                "fixture_universe_event_ids" in reason
                for reason in plan["reasons"]), plan["reasons"])

    def test_explicitly_empty_signed_finals_refuse(self):
        for supplied in ([], [{"eventId": "sr:match:1"}]):
            run_dir = self.run_dir()
            plan = self.refused_plan(
                run_dir, signed_finals=supplied,
                acquired_event_ids=["sr:match:1"])
            self.assertTrue(any(
                "signed_finals" in reason
                for reason in plan["reasons"]), plan["reasons"])

    def test_manifest_carries_production_caller_recounted(self):
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        core = manifest["modules"]
        closure = manifest["import_closure"]
        self.assertIn("booking_production_caller.py", core)
        self.assertEqual(len(core), 64)
        # Test-change-reason: withheld entrypoints joined the manifest 30 Dec 2026, recount 64 core, 845 closure, 909 unique.
        # Test-change-reason: arbiter census closure joined 31 Dec 2026, recount 64 core, 853 closure, 917 unique; board_emit63 joined 1 Jan 2027; score_matrix_pricing joined 31 Dec 2026 PR 1292.
        self.assertEqual(len(closure), 853)  # dns_bootstrap shim and diagnostic joined closure 31 Dec 2026; arbiter census and ledger closure joined 31 Dec 2026
        self.assertEqual(len(set(core + closure)), 917)
        self.assertTrue(any(
            "61 core plus 383 import closure equals 444" in note
            for note in manifest["notes"]))




class ProductionBookingLoopReplacementTest(
        ProductionCallerCheckTest):
    def test_one_caller_alias_one_code_one_journal(self):
        run_dir = self.run_dir()
        mints = []

        def bind(leg):
            book = leg.get("book_as") or {}
            return ({"eventId": leg["eventId"],
                     "market": book.get("market_name"),
                     "specifier": book.get("specifier", ""),
                     "outcome": book.get("selection_desc"),
                     "odds": leg["odds"]}, None, {})

        def create(selections):
            mints.append(selections)
            return {"code": "ABC123", "loadUrl": None}

        def share(code):
            return {"legs": [{
                "eventId": "sr:match:1", "market": "Draw No Bet",
                "specifier": "", "outcome": "Home", "odds": 1.5}]}

        out = prod.run_production_booking(
            run_dir, board_date=DATE, generation_id=GEN, bind=bind,
            create_code=create, share_read=share)
        self.assertFalse(out["refused"], out["reasons"])
        self.assertEqual(len(mints), 1)  # identical sets, one code
        codes = {r["code"] for r in out["rows"] if r.get("code")}
        self.assertEqual(codes, {"ABC123"})
        self.assertTrue(all(
            r["reload_verified"] and r["loadUrl"]
            for r in out["rows"] if r["decision"] in
            ("booked", "alias")), out["rows"])
        self.assertTrue(os.path.exists(out["journal_path"]))
        self.assertEqual(prod.delivery_gate(out["rows"]), [])

    def test_no_live_seams_refuses_and_mints_nothing(self):
        run_dir = self.run_dir()
        out = prod.run_production_booking(
            run_dir, board_date=DATE, generation_id=GEN,
            bind=lambda leg: ({"x": 1}, None, {}))
        self.assertTrue(out["refused"])
        self.assertEqual(out["minted"], 0)

    def test_delivery_gate_and_receipt_reconciliation(self):
        rows = [{"name": "A", "decision": "booked", "code": "X1",
                 "loadUrl": "https://example.invalid/X1",
                 "reload_verified": False}]
        self.assertTrue(prod.delivery_gate(rows))
        receipts = [{"key": "k1", "status": "sent",
                     "message_id": 7}]
        ledger = [{"key": "k1", "status": "sent",
                   "message_id": 7}]
        self.assertEqual(prod.reconcile_receipts(receipts, ledger),
                         [])
        self.assertTrue(prod.reconcile_receipts(
            receipts, [{"key": "k1", "status": "sent",
                        "message_id": 9}]))
        self.assertTrue(prod.reconcile_receipts(receipts, []))


class BookingLoopBlockedFixesTest(ProductionCallerCheckTest):
    def test_native_absent_refuses_by_name(self):
        run_dir = self.run_dir(with_native=False)
        plan = prod.check_production_booking(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(plan["refused"])
        self.assertTrue(any("oracle_native_categories.json absent"
                            in r for r in plan["reasons"]))
        out = prod.run_production_booking(
            run_dir, board_date=DATE, generation_id=GEN,
            bind=lambda leg: ({}, None, {}),
            create_code=lambda s: {"code": "X"},
            share_read=lambda c: {})
        self.assertTrue(out["refused"])
        self.assertEqual(out["minted"], 0)

    def test_load_goat_absent_is_refusal_record(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        plan = prod.check_production_booking(
            td.name, board_date=DATE, generation_id=GEN)
        self.assertTrue(plan["refused"])
        self.assertIn("slips.json absent", plan["reasons"][0])
        out = prod.run_production_booking(
            td.name, board_date=DATE, generation_id=GEN,
            bind=lambda leg: ({}, None, {}),
            create_code=lambda s: {"code": "X"},
            share_read=lambda c: {})
        self.assertTrue(out["refused"])
        self.assertIn("slips.json absent", out["reasons"][0])

    def test_unknown_decision_gate_refuses(self):
        rows = [{"name": "A", "decision": "booked", "code": "X1",
                 "loadUrl": "https://example.invalid/X1",
                 "reload_verified": True},
                {"name": "B", "decision": "mystery"}]
        self.assertTrue(any("unknown decision" in r
                            for r in prod.delivery_gate(rows)))
        rows[1]["decision"] = None
        self.assertTrue(prod.delivery_gate(rows))

    def test_duplicate_ledger_and_missing_message_id(self):
        receipts = [{"key": "k1", "status": "sent"}]
        ledger = [{"key": "k1", "status": "sent"},
                  {"key": "k1", "status": "sent",
                   "message_id": 7}]
        problems = prod.reconcile_receipts(receipts, ledger)
        self.assertTrue(any("duplicate" in p for p in problems))
        self.assertTrue(any("no message id" in p
                            for p in problems))

    def _run_delivery(self, mode="real"):
        """Real send_board_once, stub sender, no ledger supplied.

        A bogus caller ledger_entries claim rides along to prove
        it is dropped: reconciliation must load the recorded
        ledger from the run folder after the send.
        """
        run_dir = self.run_dir()
        delivery_receipts.declare_correction(
            run_dir, correction_id="board-2026-12-29",
            generation_id=GEN)
        if mode in ("tamper", "no_receipt"):
            real_send = prod.caller.send_board_once

            def wrapped(rd, **kw):
                if mode == "no_receipt":
                    return {"sent": True}
                sent = real_send(rd, **kw)
                path = os.path.join(rd, "delivery_receipts.json")
                with open(path, encoding="utf-8") as fh:
                    doc = json.load(fh)
                doc["receipts"][0]["message_id"] = "999"
                write_json(path, doc)
                return sent

            prod.caller.send_board_once = wrapped
            self.addCleanup(
                setattr, prod.caller, "send_board_once", real_send)

        def bind(leg):
            book = leg.get("book_as") or {}
            return ({"eventId": leg["eventId"],
                     "market": book.get("market_name"),
                     "specifier": book.get("specifier", ""),
                     "outcome": book.get("selection_desc"),
                     "odds": leg["odds"]}, None, {})

        sent_calls = []
        return prod.run_production_booking(
            run_dir, board_date=DATE, generation_id=GEN, bind=bind,
            create_code=lambda s: {"code": "ABC123",
                                   "loadUrl": None},
            share_read=lambda code: {"legs": [{
                "eventId": "sr:match:1", "market": "Draw No Bet",
                "specifier": "", "outcome": "Home",
                "odds": 1.5}]},
            delivery={
                "channel": "telegram", "kind": "board",
                "text": "final board", "recipient": "chat",
                "run_date": DATE, "artifact": "board.html",
                "size_bytes": 10, "board_date": DATE,
                "generation_id": GEN,
                "correction_id": "board-2026-12-29",
                "sender": lambda text, channel, recipient:
                    sent_calls.append(channel) or "501",
                # Caller claims must be ignored; only the actual
                # receipt and the recorded run-folder ledger count.
                "receipts": [{"key": "k1", "status": "sent",
                              "message_id": 7}],
                "ledger_entries": [{"key": "k1", "status": "sent",
                                    "message_id": 7}]})

    def test_no_actual_receipt_fails_delivery(self):
        out = self._run_delivery(mode="no_receipt")
        self.assertEqual(out["receipts"], [])
        self.assertTrue(any("no actual sent receipt" in p
                            for p in out["receipt_problems"]))
        self.assertTrue(out["delivery"]["failed"])
        self.assertTrue(out["delivery"]["refused"])

    def test_tampered_recorded_message_id_fails(self):
        out = self._run_delivery(mode="tamper")
        self.assertEqual(out["receipts"][0]["message_id"], "501")
        self.assertTrue(any("disagrees with ledger" in p
                            for p in out["receipt_problems"]),
                        out["receipt_problems"])
        self.assertTrue(out["delivery"]["failed"])
        self.assertTrue(out["delivery"]["refused"])

    def test_real_send_no_ledger_supplied_passes(self):
        out = self._run_delivery()
        self.assertEqual(out["receipt_problems"], [],
                         out["receipt_problems"])
        self.assertTrue(out["delivery"]["sent"], out["delivery"])
        self.assertEqual(out["receipts"][0]["message_id"], "501")


if __name__ == "__main__":
    unittest.main()
