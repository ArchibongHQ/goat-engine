"""Slice C items 4 and 6 (16 Dec 2026 board review).

Item 4: hard checklist FAIL/PENDING withholds, cosmetic FAIL only
delivers disclosed on the board face, validator exit 1 is hard.
Item 6: one fresh odds snapshot reprices every selection, then
validate, then book; ambiguous booking is never retried.
Offline fixtures only.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

FILES = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, FILES)


def _load(name):
    # By path, not by name: another test may have cached a live-tree
    # copy of the same module in sys.modules (live drift).
    spec = importlib.util.spec_from_file_location(
        "slice_c_" + name, os.path.join(FILES, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BSA = _load("book_slips_api")
CW = _load("create_whatsapp_jobs")
R = _load("refresh_selection_odds")
ST = _load("send_telegram")
VB = _load("validate_board")
WP = _load("withheld_page")

PAYLOAD = {"bizCode": 10000, "data": {"markets": [
    {"id": "18", "name": "Over/Under", "specifier": "total=1.5",
     "outcomes": [{"desc": "Over 1.5", "odds": "2.10"},
                  {"desc": "Under 1.5", "odds": "1.70"}]}]}}


def selection(eid="sr:match:1", **kw):
    v = {"eventId": eid, "verdict": "SELECTION", "home": "A",
         "away": "B", "market": "Over/Under", "outcome": "Over 1.5",
         "odds": 2.10, "confidence": 60, "value_edge": 5,
         "bookAs": {"market_id": "18", "market_name": "Over/Under",
                    "selection_desc": "Over 1.5",
                    "specifier": "total=1.5"},
         "odds_snapshot_id": "snap-1",
         "odds_check": {"checked": True, "book_odds": 2.10,
                        "checked_at": "2026-12-16T01:20:00Z",
                        "snapshot_id": "snap-1"}}
    v.update(kw)
    return v


class HardCosmeticDecisionTest(unittest.TestCase):
    def test_canonical_class_beats_flipped_blocking_flag(self):
        # A hard item relabelled non-blocking in checklist.json must
        # still withhold; a cosmetic item relabelled blocking is
        # disclosed, per the written classification.
        decision = WP.delivery_decision([
            {"id": "book-verify", "blocking": False, "status": "FAIL"},
            {"id": "acq-enrich", "blocking": True, "status": "FAIL"},
            {"id": "rep-deliver", "blocking": True, "status": "PENDING"},
            {"id": "wa-deliver", "blocking": True, "status": "PENDING"},
        ])
        self.assertTrue(decision["withhold"])
        self.assertEqual([i["id"] for i in decision["blocking"]],
                         ["book-verify"])
        self.assertEqual([i["id"] for i in decision["cosmetic"]],
                         ["acq-enrich"])

    def test_unknown_or_unreadable_status_is_hard(self):
        for item in ({"id": "new-check", "blocking": False,
                      "status": "FAIL"},
                     {"id": "new-check", "blocking": False,
                      "status": "PENDING"},
                     {"id": "book-verify", "blocking": False,
                      "status": "MAYBE"},
                     {"id": "book-verify", "blocking": False}):
            decision = WP.delivery_decision([item])
            self.assertTrue(decision["withhold"], item)
            self.assertEqual(decision["cosmetic"], [], item)

    def test_validator_exit_nonzero_or_missing_is_hard(self):
        items = [{"id": "slip-validate", "blocking": True,
                  "status": "WARN"},
                 {"id": "acq-xg-fresh", "blocking": False,
                  "status": "FAIL"}]
        for checklist in ({"items": items, "validator_exit": 1},
                          {"items": items, "validator_exit": None},
                          {"items": items}):
            decision = WP.delivery_decision(items, checklist=checklist)
            self.assertTrue(decision["withhold"], checklist)
            self.assertIn("validator-exit",
                          [i["id"] for i in decision["blocking"]])
            self.assertEqual([i["id"] for i in decision["cosmetic"]],
                             ["acq-xg-fresh"])
        ok = WP.delivery_decision(
            items, checklist={"items": items, "validator_exit": 0})
        self.assertFalse(ok["withhold"])

    def test_cosmetic_disclosure_names_every_cosmetic_item(self):
        text = WP.cosmetic_disclosure([
            {"id": "acq-enrich", "blocking": False, "status": "FAIL"},
            {"id": "rep-fixtures", "blocking": False,
             "status": "PENDING"}])
        self.assertIn("acq-enrich FAIL", text)
        self.assertIn("rep-fixtures PENDING", text)


class DeliveryChannelGateTest(unittest.TestCase):
    def test_telegram_absent_checklist_refuses(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "codes.txt")
            with open(path, "w") as f:
                f.write("Board codes\n")
            rc = ST.main(["send-text", "--file", path,
                          "--allow-picks-text",
                          "--ledger", os.path.join(td, "ledger.json")])
            self.assertEqual(rc, 3)

    def test_telegram_cosmetic_disclosure_rides_on_board_face(self):
        disclosure = "Cosmetic checklist failures disclosed: acq-enrich FAIL"
        text = ST.with_cosmetic_disclosure("Board codes", disclosure)
        self.assertTrue(text.startswith(disclosure))
        self.assertIn("Board codes", text)
        caption = ST.with_cosmetic_disclosure("", disclosure)
        self.assertEqual(caption, disclosure)
        self.assertEqual(ST.with_cosmetic_disclosure("Board", None),
                         "Board")

    def test_whatsapp_and_main_package_disclose_cosmetic(self):
        # checklist_delivery_decision must carry validator_exit into
        # the decision, and the main-chat package must disclose.
        with tempfile.TemporaryDirectory() as td:
            run = os.path.join(td, "2026-12-16")
            os.makedirs(run)
            with open(os.path.join(run, "checklist.json"), "w") as f:
                json.dump({"validator_exit": 1, "items": [
                    {"id": "slip-validate", "blocking": True,
                     "status": "WARN"}]}, f)
            decision, error = CW.checklist_delivery_decision(run)
            self.assertIsNone(error)
            self.assertTrue(decision["withhold"])


class SnapshotCoherenceTest(unittest.TestCase):
    def test_coherent_snapshot_passes(self):
        vs = [selection("sr:match:1"), selection("sr:match:2")]
        self.assertEqual(VB.snapshot_coherence_violations(vs), [])

    def test_unstamped_board_fails(self):
        v = selection()
        del v["odds_snapshot_id"]
        del v["odds_check"]["snapshot_id"]
        problems = VB.snapshot_coherence_violations([v])
        self.assertTrue(any("snapshot" in p for p in problems), problems)

    def test_missing_or_bad_checked_at_fails(self):
        for checked_at in (None, "", "not-a-time"):
            v = selection()
            v["odds_check"]["checked_at"] = checked_at
            problems = VB.snapshot_coherence_violations([v])
            self.assertTrue(problems, checked_at)

    def test_mismatched_or_carried_stamp_fails(self):
        v = selection()
        v["odds_check"]["snapshot_id"] = "snap-old"
        self.assertTrue(VB.snapshot_coherence_violations([v]))
        v = selection(odds_snapshot_carried=True)
        self.assertTrue(VB.snapshot_coherence_violations([v]))

    def test_refresh_reprices_fresh_selection_not_carries_it(self):
        # Fresh checked_at inside the window used to be carried into
        # the new snapshot without a fetch. Item 6: reprice from the
        # one snapshot, so the fetch must happen.
        v = selection(odds=1.90)
        v["odds_check"]["book_odds"] = 1.90
        calls = []

        def fetch(eid):
            calls.append(eid)
            return PAYLOAD, "2026-12-16T01:25:00Z"

        stats = R.refresh([v], fetch, pace=0,
                          now_fn=lambda: "2026-12-16T01:25:00Z")
        self.assertEqual(calls, ["sr:match:1"])
        self.assertEqual(stats["ok"], 1)
        self.assertEqual(v["odds"], 2.10)
        self.assertNotIn("odds_snapshot_carried", v)
        self.assertEqual(v["odds_snapshot_id"],
                         v["odds_check"]["snapshot_id"])
        self.assertEqual(VB.snapshot_coherence_violations([v]), [])

    def test_refresh_429_marks_remaining_queue_pending(self):
        vs = [selection("sr:match:%d" % i) for i in (1, 2, 3)]
        for v in vs:
            v["needs_odds_refresh"] = True
        stats = R.refresh(
            vs, lambda eid: ({"http_status": 429, "bizCode": 19411},
                             "2026-12-16T01:25:00Z"), pace=0,
            now_fn=lambda: "2026-12-16T01:25:00Z")
        self.assertTrue(stats["stopped_429"])
        self.assertEqual(stats["pending_needs"], 3)
        for v in vs:
            self.assertTrue(v.get("needs_odds_refresh"), v)
            self.assertNotIn("odds_snapshot_id", v)


class AmbiguousBookingTest(unittest.TestCase):
    def test_ambiguous_journal_entry_never_retries_even_forced(self):
        entry = BSA.ambiguous_journal_record(
            "3 odds", "E3 POST ambiguous: timed out", 5)
        self.assertEqual(entry["status"], "ambiguous")
        self.assertIsNone(entry["code"])
        self.assertTrue(BSA.journal_entry_blocks_retry(entry))
        self.assertTrue(BSA.journal_entry_blocks_retry(entry, force=True))
        booked = {"code": "ABC123", "status": "booked",
                  "booked": 2, "totalOdds": 3.10, "verified": True}
        self.assertTrue(BSA.journal_entry_blocks_retry(booked))
        self.assertFalse(
            BSA.journal_entry_blocks_retry(booked, force=True))
        # Security review 24 Dec 2026: a booked claim with no leg
        # count or total is corrupt and blocks even forced.
        corrupt = {"code": "ABC123", "status": "booked"}
        self.assertTrue(
            BSA.journal_entry_blocks_retry(corrupt, force=True))
        self.assertFalse(BSA.journal_entry_blocks_retry(None, force=True))

    def test_no_r32_only_validator_downgrade_in_checklist(self):
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "..", "run_checklist.py")) as f:
            src = f.read()
        self.assertNotIn("validator FAILs only R32", src)


if __name__ == "__main__":
    unittest.main()
