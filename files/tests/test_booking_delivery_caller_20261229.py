"""Booking and delivery caller with reload proof.

Failing first: before this slice there is no caller that gates
booking and delivery on AI Mode enrichment readiness, calls the
Oracle native caller and the existing GOAT booking once per
distinct leg set, journals intent before mint, proves exact reload
identity before exposing a code or SportyBet link, records delivery
receipts once with no resend, and declares a corrected board that
supersedes withheld content. Every mint, reload and send here is an
injected fake; nothing calls a bookmaker, mints a code or delivers.
"""
import ast
import hashlib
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

import booking_delivery_caller as caller  # noqa: E402
import booking_journal  # noqa: E402
import booking_links  # noqa: E402
import delivery_receipts  # noqa: E402
import frozen_booking_receipt  # noqa: E402
import oracle_native_booking as native_booking  # noqa: E402
import oracle_native_slips as native  # noqa: E402

GEN = "2026-12-29-main-000001-abcd1234"
DATE = "2026-12-29"

def freeze_test_receipt(run_dir):
    """Frozen receipt fixture: board sends refuse without one."""
    files = {"journal": "booking_%s_journal.json" % DATE,
             "booking_file": "booking_%s.json" % DATE,
             "codes": "codes.json", "slips": "slips.json",
             "report": "report.html", "verdicts": "verdicts.json",
             "enrichment_census": "aimode_enrichment_census.json",
             "checklist": "checklist.json"}
    paths = {}
    for name, filename in files.items():
        path = os.path.join(run_dir, filename)
        if not os.path.exists(path):
            with open(path, "w") as fh:
                if filename in ("verdicts.json", "slips.json"):
                    json.dump({"generation_id": GEN}, fh)
                else:
                    fh.write(filename + " bytes\n")
        paths[name] = path
    rows = []
    for slot in range(1, 13):
        rows.append({"section": "featured12", "slot": slot,
                     "source_key": "featured12_%d" % slot,
                     "display_name": "Featured %d" % slot,
                     "state": "lawful_empty",
                     "reason": "no lawful sharp source named"})
    for order in range(1, 52):
        rows.append({"section": "adopted", "slot": order,
                     "source_key": "adopted_%d" % order,
                     "display_name": "Adopted %d" % order,
                     "state": "lawful_empty",
                     "reason": "thin pool, ships short"})
    head = "a" * 40
    # Trusted release binding: environment pair only, never the
    # run folder record beside the receipt.
    os.environ["GOAT_RELEASE_SHA"] = head
    os.environ["GOAT_RELEASE_DIGEST"] = "d" * 64
    os.environ.pop("GOAT_RELEASE_RECORD", None)
    doc = frozen_booking_receipt.build_receipt(
        board_date=DATE, generation_id=GEN, settled_head=head,
        live_head=head, manifest_digest="d" * 64,
        owner_claim="test-board-owner",
        created_at="2026-12-29T10:30:00+01:00", rows=rows,
        artefact_paths=paths, reload_calls=0,
        signed_final_coverage={"signed_finals": 0,
                               "exact_covered": 0,
                               "exact_exceptions": 0,
                               "uncovered": 0, "recount_ok": True},
        arbiter={"degraded": True, "decided": 0, "routed": 0,
                 "degraded_count": 0, "judge_claim_allowed": False,
                 "label": "degraded deterministic Arbiter, "
                          "no judge claim"},
        enrichment={"generation_id": GEN, "queried": 0,
                    "answered": 0, "consumed": 0, "pending": 0,
                    "unavailable": 0},
        run_dir=run_dir)
    return frozen_booking_receipt.freeze_receipt(run_dir, doc)


def leg(i=1, market="Draw No Bet", spec="", outcome="Home",
        odds=1.50, provenance=None):
    row = {
        "eventId": "sr:match:%d" % i,
        "fixture": "H%d v A%d" % (i, i),
        "home": "H%d" % i, "away": "A%d" % i,
        "key": "%s|%s|%s" % (market, spec, outcome),
        "odds": odds,
        "book_as": {"market_name": market, "specifier": spec,
                    "selection_desc": outcome},
        "booking_identity": {"market_name": market,
                             "specifier": spec,
                             "selection_desc": outcome},
    }
    if provenance:
        row["chance_provenance"] = provenance
    return row


def entry(category, legs, name=None, **extra):
    row = {"category": category, "name": name or category,
           "legs": list(legs), "combined_odds": None,
           "empty_reason": None, "booked_surface": False,
           "booking_eligible": False}
    row.update(extra)
    return row


def reload_leg(item, odds=None, market=None, outcome=None,
               specifier=None):
    book = item["book_as"]
    return {"eventId": item["eventId"],
            "market": market or book["market_name"],
            "specifier": (book["specifier"] if specifier is None
                          else specifier),
            "outcome": outcome or book["selection_desc"],
            "odds": item["odds"] if odds is None else odds}


def share_read(legs):
    """Raw share-read response shape resolved through outcomes."""
    selections = []
    outcomes = {}
    for index, item in enumerate(legs):
        eid = item["eventId"]
        mid = str(item.get("market_id") or 100 + index)
        oid = str(item.get("outcome_id") or 1)
        spec = item["book_as"]["specifier"]
        selections.append({"eventId": eid, "marketId": mid,
                           "specifier": spec, "outcomeId": oid})
        ev = outcomes.setdefault(eid, {"eventId": eid, "markets": []})
        ev["markets"].append({
            "id": mid, "name": item["book_as"]["market_name"],
            "specifier": spec,
            "outcomes": [{"id": oid,
                          "desc": item["book_as"]["selection_desc"],
                          "odds": str(item["odds"])}]})
    return {"bizCode": 10000, "data": {
        "ticket": {"selections": selections},
        "outcomes": list(outcomes.values())}}


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def base_census(**overrides):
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


class TempDirCase(unittest.TestCase):
    def temp_dir(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        return td.name

    def journal(self):
        return os.path.join(self.temp_dir(),
                            "booking_2026-12-29_journal.json")

    def ready_run(self, **overrides):
        run_dir = self.temp_dir()
        write_json(os.path.join(run_dir, "aimode_enrichment_census.json"),
                   base_census(**overrides))
        return run_dir

    def write_job(self, run_dir, tasks, answers=None, **extra):
        job = {"board_date": DATE, "generation_id": GEN,
               "tasks": tasks}
        job.update(extra)
        write_json(os.path.join(run_dir, "aimode_owner_job.json"), job)
        if answers is not None:
            write_json(os.path.join(run_dir,
                                    "aimode_owner_answers.json"),
                       answers)


def task(event_id, field="xg_home", state="consumed", query=None,
         reason=None, milestones=None):
    row = {"task_id": "%s:%s" % (field, event_id),
           "event_id": event_id,
           "field": field,
           "side": "home",
           "query": query or "query %s %s" % (event_id, field),
           "state": state,
           "milestones": list(
               milestones if milestones is not None else
               (["answered", "accepted", "joined", "consumed"]
                if state == "consumed" else []))}
    if reason is not None:
        row["reason"] = reason
    return row


class EnrichmentGateTest(TempDirCase):
    def test_missing_census_refuses_booking_and_delivery_no_side_effects(
            self):
        run_dir = self.temp_dir()
        journal = os.path.join(run_dir, "journal.json")
        minted = []
        sent = []
        result = caller.book_board(
            run_dir, board_date=DATE, generation_id=GEN,
            acquired_event_ids=["sr:match:1"],
            native_entries=[entry("STATS_GOALS", [leg(1)])],
            journal_path=journal,
            mint=lambda legs, cat: minted.append(cat) or {
                "code": "NOPE12", "loadUrl": None},
            reload=lambda code: {"legs": []})
        self.assertFalse(result["ready"])
        self.assertTrue(result["refused"])
        self.assertTrue(result["reasons"])
        self.assertIn("census", " ".join(result["reasons"]).lower())
        self.assertEqual(minted, [])
        self.assertFalse(os.path.exists(journal))
        sent_result = caller.send_board_once(
            run_dir, channel="telegram", kind="board",
            text="board text", recipient="chat", run_date=DATE,
            artifact="board.html", size_bytes=10,
            board_date=DATE, generation_id=GEN,
            sender=lambda text, channel, recipient: sent.append(
                channel) or "m1")
        self.assertFalse(sent_result["sent"])
        self.assertTrue(sent_result["refused"])
        self.assertEqual(sent, [])
        self.assertFalse(os.path.exists(
            os.path.join(run_dir, "delivery_receipts.json")))
        decl = caller.declare_corrected_board(
            run_dir, correction_id="corr-1",
            prior_withheld_message_id=77,
            cancelled_codes=["OLD123"],
            board_date=DATE, generation_id=GEN)
        self.assertFalse(decl["declared"])
        self.assertTrue(decl["refused"])
        self.assertFalse(os.path.exists(
            os.path.join(run_dir, "delivery_receipts.json")))

    def test_pending_and_consumed_zero_proceed_with_named_gaps(self):
        run_dir = self.ready_run(
            queried=10, answered=1, accepted=1, joined=1,
            consumed=0, unavailable=0, pending=9,
            reader_stamped=0)
        report = caller.enrichment_readiness(
            run_dir, board_date=DATE, generation_id=GEN,
            acquired_event_ids=["sr:match:1", "sr:match:2"])
        self.assertTrue(report["ready"], report["reasons"])
        self.assertTrue(report["proceed_with_gaps"])
        self.assertEqual(report["gaps"]["pending"], 9)
        self.assertEqual(report["gaps"]["label"],
                         "Not publicly available")
        self.assertEqual(report["gaps"]["weight"], 0)
        self.assertEqual(report["consumed_claim"], 0)
        self.assertFalse(report["pending_zero_claim"])

    def test_today_census_shape_proceeds_only_when_bound(self):
        census = base_census(
            queried=None, bundle_universe_fields=1255,
            answered=65, accepted=65, joined=0, consumed=None,
            owner_applied_joined_reader_stamp_consumed=0,
            unavailable=None, unavailable_terminal_named_gap=495,
            quarantined_excluded_named_gap=695, pending=0,
            reader_stamped=0)
        census.pop("queried"); census.pop("consumed")
        census.pop("unavailable")
        run_dir = self.temp_dir()
        write_json(os.path.join(
            run_dir, "aimode_enrichment_census.json"), census)
        report = caller.enrichment_readiness(
            run_dir, board_date=DATE, generation_id=GEN,
            acquired_event_ids=["sr:match:1", "sr:match:2"])
        self.assertTrue(report["ready"], report["reasons"])
        self.assertEqual(report["gaps"]["total"], 1190)
        self.assertEqual(report["consumed_claim"], 0)
        # Same counts without generation/fixture binding refuse.
        census.pop("generation_id"); census["fixture_event_ids"] = []
        write_json(os.path.join(
            run_dir, "aimode_enrichment_census.json"), census)
        unbound = caller.enrichment_readiness(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertFalse(unbound["ready"])
        self.assertIn("generation", " ".join(
            unbound["reasons"]).lower())

    def test_gap_shortfalls_proceed_impossible_or_unbound_refuse(self):
        proceed = [
            ("reader_missing", base_census(reader_stamped=None)),
            ("reader_short", base_census(reader_stamped=2)),
            ("joined_gap", base_census(joined=2, consumed=2,
                                       reader_stamped=2)),
            ("expired_gap", base_census(expired=1, unavailable=0)),
            ("rejected_gap", base_census(rejected=1, unavailable=0)),
        ]
        for label, census in proceed:
            with self.subTest(label=label):
                if census.get("reader_stamped") is None:
                    census.pop("reader_stamped", None)
                run_dir = self.temp_dir()
                write_json(os.path.join(
                    run_dir, "aimode_enrichment_census.json"), census)
                report = caller.enrichment_readiness(
                    run_dir, board_date=DATE, generation_id=GEN)
                self.assertTrue(report["ready"], (label,
                                                  report["reasons"]))
        refuse = [
            ("accepted_unreconciled", base_census(accepted=2)),
            ("answered_not_consumed_unreconciled",
             base_census(answered=3, consumed=2, unavailable=2)),
            ("coverage_gap_unreconciled",
             base_census(unavailable=0)),
            ("unnamed_gaps", base_census(gaps_named=False)),
            ("run_not_proven",
             base_census(enrichment_run_completed=False)),
            ("reader_overclaim", base_census(reader_stamped=4)),
            ("zero_queried",
             base_census(queried=0, answered=0, accepted=0,
                         joined=0, consumed=0, unavailable=0,
                         reader_stamped=0)),
        ]
        for label, census in refuse:
            with self.subTest(label=label):
                run_dir = self.temp_dir()
                write_json(os.path.join(
                    run_dir, "aimode_enrichment_census.json"), census)
                report = caller.enrichment_readiness(
                    run_dir, board_date=DATE, generation_id=GEN)
                self.assertFalse(report["ready"], label)
                self.assertTrue(report["reasons"], label)

    def test_wrong_board_date_or_generation_refuses(self):
        run_dir = self.ready_run()
        wrong_date = caller.enrichment_readiness(
            run_dir, board_date="2026-12-30", generation_id=GEN)
        self.assertFalse(wrong_date["ready"])
        self.assertIn("2026-12-30", " ".join(wrong_date["reasons"]))
        wrong_gen = caller.enrichment_readiness(
            run_dir, board_date=DATE,
            generation_id="2026-12-29-main-000002-deadbeef")
        self.assertFalse(wrong_gen["ready"])
        self.assertTrue(wrong_gen["reasons"])
        ok = caller.enrichment_readiness(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertTrue(ok["ready"])
        self.assertEqual(ok["reasons"], [])
        self.assertTrue(caller.require_enrichment_ready(
            run_dir, board_date=DATE, generation_id=GEN)["ready"])

    def test_acquired_fixture_coverage_and_job_tasks(self):
        run_dir = self.ready_run(
            fixture_event_ids=[],
            queried=4, answered=3, accepted=3, joined=3,
            consumed=3, unavailable=1, pending=0, reader_stamped=3)
        tasks = [
            task("sr:match:1", "xg_home"),
            task("sr:match:1", "xg_away"),
            task("sr:match:2", "xg_home"),
            task("sr:match:2", "cards", state="unavailable_named",
                 reason="market not published verbatim today"),
        ]
        answers = {tasks[0]["query"]: "1.72",
                   tasks[1]["query"]: "1.15",
                   tasks[2]["query"]: "1.48"}
        self.write_job(run_dir, tasks, answers)
        report = caller.enrichment_readiness(
            run_dir, board_date=DATE, generation_id=GEN,
            acquired_event_ids=["sr:match:1", "sr:match:2"])
        self.assertTrue(report["ready"], report["reasons"])
        self.assertEqual(report["coverage"]["missing"], [])
        missing = caller.enrichment_readiness(
            run_dir, board_date=DATE, generation_id=GEN,
            acquired_event_ids=["sr:match:1", "sr:match:2",
                                "sr:match:3"])
        self.assertFalse(missing["ready"])
        self.assertEqual(missing["coverage"]["missing"],
                         ["sr:match:3"])
        self.assertIn("sr:match:3", " ".join(missing["reasons"]))
        no_answers_dir = self.temp_dir()
        write_json(os.path.join(
            no_answers_dir, "aimode_enrichment_census.json"),
            base_census(fixture_event_ids=[]))
        self.write_job(no_answers_dir, tasks, answers=None)
        no_answers = caller.enrichment_readiness(
            no_answers_dir, board_date=DATE, generation_id=GEN)
        self.assertFalse(no_answers["ready"])
        self.assertIn("verbatim", " ".join(
            no_answers["reasons"]).lower())
        unnamed_dir = self.temp_dir()
        write_json(os.path.join(
            unnamed_dir, "aimode_enrichment_census.json"),
            base_census(fixture_event_ids=[]))
        bad_tasks = [
            task("sr:match:1", "xg_home"),
            task("sr:match:1", "xg_away"),
            task("sr:match:2", "xg_home"),
            task("sr:match:2", "cards", state="unavailable_named",
                 reason=""),
        ]
        self.write_job(unnamed_dir, bad_tasks, answers)
        unnamed = caller.enrichment_readiness(
            unnamed_dir, board_date=DATE, generation_id=GEN)
        self.assertFalse(unnamed["ready"])
        self.assertIn("unavailable", " ".join(
            unnamed["reasons"]).lower())
        pending_dir = self.temp_dir()
        write_json(os.path.join(
            pending_dir, "aimode_enrichment_census.json"),
            base_census(fixture_event_ids=[]))
        pending_tasks = list(tasks[:3]) + [
            task("sr:match:2", "cards", state="claimed")]
        self.write_job(pending_dir, pending_tasks, answers)
        pending = caller.enrichment_readiness(
            pending_dir, board_date=DATE, generation_id=GEN)
        self.assertFalse(pending["ready"])


class NativeCallerTest(TempDirCase):
    def test_former_print_only_mint_empty_never_mints(self):
        entries = [
            entry("NONSENIOR", [leg(1)]),
            entry("TOP39_PRICE_ONLY", [leg(2)]),
            entry("STATS_CORNERS", [], "no corners qualified"),
        ]
        calls = []
        path = self.journal()
        result = caller.book_native_entries(
            entries, path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "NOPE12", "loadUrl": None},
            reload=lambda code: {"legs": []})
        # Test-change-reason: Peter, 1 Jan 2027, both book.
        self.assertEqual(calls, ["NONSENIOR", "TOP39_PRICE_ONLY"])
        self.assertEqual(result["minted"], 2)
        self.assertEqual(result["verified"], 0)
        by = {r["category"]: r for r in result["rows"]}
        self.assertEqual(by["NONSENIOR"]["decision"],
                         "reload_failed")
        self.assertEqual(by["TOP39_PRICE_ONLY"]["decision"],
                         "reload_failed")
        self.assertEqual(by["STATS_CORNERS"]["decision"], "empty")
        self.assertTrue(by["STATS_CORNERS"]["reason"])
        for row in result["rows"]:
            self.assertIsNone(row["code"])
            self.assertIsNone(row["loadUrl"])
    def test_mapped_provenance_awaits_a7_and_hostile_and_mapped_hold(
            self):
        mapped_leg = leg(1, provenance=caller.MAPPED_PROVENANCE_PREFIX
                         + ", not native stats story chance")
        mapped_entry = entry(
            "STATS_GOALS", [mapped_leg],
            chance_provenance=caller.MAPPED_PROVENANCE_PREFIX)
        clean = entry("STATS_SHOTS", [leg(2, "Shots on Target",
                                          "total=4.5", "Over", 1.90)])
        calls = []
        path = self.journal()
        result = caller.book_native_entries(
            [mapped_entry, clean], path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "CLEAN1", "loadUrl": None},
            reload=lambda code: {"legs": [
                reload_leg(leg(2, "Shots on Target", "total=4.5",
                               "Over", 1.90))]})
        self.assertEqual(calls, ["STATS_SHOTS"])
        by = {r["category"]: r for r in result["rows"]}
        self.assertEqual(by["STATS_GOALS"]["decision"],
                         "awaiting_a7")
        self.assertFalse(by["STATS_GOALS"]["bookable"])
        self.assertIn("A7", by["STATS_GOALS"]["reason"])
        self.assertIsNone(by["STATS_GOALS"]["code"])
        self.assertIsNone(by["STATS_GOALS"]["loadUrl"])
        self.assertEqual(by["STATS_SHOTS"]["decision"], "booked")
        self.assertEqual(by["STATS_SHOTS"]["code"], "CLEAN1")
        self.assertEqual(result["minted"], 1)
        self.assertEqual(result["verified"], 1)
        hostile = ["not a record", entry("UNKNOWN_KIND", [leg(1)]),
                   entry("STATS_GOALS", [leg(1, odds=0)])]
        hostile_calls = []
        hostile_path = self.journal()
        hostile_result = caller.book_native_entries(
            hostile, hostile_path,
            mint=lambda legs, cat: hostile_calls.append(cat) or {
                "code": "NOPE12", "loadUrl": None})
        self.assertEqual(hostile_calls, [])
        for row in hostile_result["rows"]:
            self.assertEqual(row["decision"], "held")
            self.assertIsNone(row["code"])
            self.assertTrue(row["reason"])

    def test_specials_exact_book_once_alias_and_reload_proof(self):
        specials = [
            leg(10, "Player Shots On Target", "player=42",
                "Over 0.5", 2.00),
            leg(11, "Draw No Bet", "", "Home", 1.40),
        ]
        entries = [
            entry("STATS_PLAYER_SHOTS", specials,
                  "Stats: Player shots"),
            entry("STATS_BEST", specials, "Stats Best 40"),
        ]
        minted = []

        def mint(booked_legs, category):
            minted.append((category, booked_legs))
            return {"code": "SPCL12",
                    "loadUrl": "https://evil.example/x?c=ZZZZ"}

        path = self.journal()
        result = caller.book_native_entries(
            entries, path, mint=mint,
            reload=lambda code: share_read(list(reversed(specials))))
        self.assertEqual([c for c, _ in minted],
                         ["STATS_PLAYER_SHOTS"])
        handed = minted[0][1]
        self.assertEqual(handed[0]["market"],
                         "Player Shots On Target")
        self.assertEqual(handed[0]["specifier"], "player=42")
        self.assertEqual(handed[0]["outcome"], "Over 0.5")
        self.assertEqual(handed[0]["odds"], 2.0)
        self.assertNotIn("chance_provenance", handed[0])
        self.assertNotIn("book_as", handed[0])
        by = {r["category"]: r for r in result["rows"]}
        self.assertEqual(by["STATS_PLAYER_SHOTS"]["decision"],
                         "booked")
        self.assertEqual(by["STATS_PLAYER_SHOTS"]["code"], "SPCL12")
        self.assertEqual(by["STATS_PLAYER_SHOTS"]["loadUrl"],
                         booking_links.load_url("SPCL12"))
        self.assertEqual(by["STATS_PLAYER_SHOTS"]["bookmaker"],
                         booking_links.BOOKMAKER)
        self.assertEqual(by["STATS_BEST"]["decision"], "alias")
        self.assertEqual(by["STATS_BEST"]["alias_of"],
                         "STATS_PLAYER_SHOTS")
        self.assertEqual(by["STATS_BEST"]["code"], "SPCL12")
        self.assertEqual(by["STATS_BEST"]["loadUrl"],
                         booking_links.load_url("SPCL12"))
        self.assertEqual(result["minted"], 1)
        self.assertEqual(result["verified"], 1)
        doc = booking_journal.load_journal_file(path)
        rec = doc["slips"]["STATS_PLAYER_SHOTS"]
        self.assertEqual(rec["code"], "SPCL12")
        self.assertTrue(rec["verified"])
        self.assertEqual(rec["booked"], 2)
        self.assertEqual(rec["totalOdds"], 2.8)
        self.assertEqual(rec["leg_set_hash"],
                         native_booking.journal_record_for(
                             entries[0], "SPCL12")["leg_set_hash"])
        with open(path, "rb") as fh:
            self.assertEqual(caller.journal_digest(path),
                             hashlib.sha256(fh.read()).hexdigest())
        self.assertIsNone(caller.journal_digest(path + ".absent"))

    def test_intent_journaled_before_mint_and_crash_leaves_hold(self):
        item = leg(1)
        path = self.journal()
        seen = []

        class Crash(BaseException):
            pass

        def crash_mint(booked_legs, category):
            doc = booking_journal.load_journal_file(path)
            seen.append(dict(doc["slips"][category]))
            raise Crash("process died mid mint")

        with self.assertRaises(Crash):
            caller.book_native_entries(
                [entry("STATS_GOALS", [item])], path,
                mint=crash_mint,
                reload=lambda code: {"legs": [reload_leg(item)]})
        self.assertEqual(seen[0]["status"], "intent")
        self.assertIsNone(seen[0]["code"])
        self.assertEqual(seen[0]["booked"], 0)
        doc = booking_journal.load_journal_file(path)
        self.assertEqual(doc["slips"]["STATS_GOALS"]["status"],
                         "intent")
        calls = []
        again = caller.book_native_entries(
            [entry("STATS_GOALS", [item])], path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "ZZZZ12", "loadUrl": None},
            reload=lambda code: {"legs": [reload_leg(item)]})
        self.assertEqual(calls, [])
        self.assertEqual(again["minted"], 0)
        self.assertEqual(again["rows"][0]["decision"],
                         "blocked_ambiguous")
        self.assertIsNone(again["rows"][0]["code"])
        self.assertIn("intent", again["rows"][0]["reason"].lower())

    def test_reload_mismatch_masks_code_and_never_remints(self):
        item = leg(1, "Shots on Target", "total=4.5", "Over", 1.90)
        data = share_read([item])
        data["data"]["outcomes"][0]["markets"][0]["outcomes"][0][
            "desc"] = "Under"
        calls = []
        path = self.journal()
        result = caller.book_native_entries(
            [entry("STATS_SHOTS", [item])], path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "FAIL12", "loadUrl": None},
            reload=lambda code: data)
        row = result["rows"][0]
        self.assertEqual(row["decision"], "reload_failed")
        self.assertIsNone(row["code"])
        self.assertIsNone(row["loadUrl"])
        self.assertIsNone(row["sportybet_link"])
        self.assertIn("reload", row["reason"])
        rec = booking_journal.load_journal_file(
            path)["slips"]["STATS_SHOTS"]
        self.assertEqual(rec["code"], "FAIL12")
        self.assertFalse(rec["verified"])
        self.assertTrue(rec["error"])
        self.assertEqual(result["minted"], 1)
        self.assertEqual(result["verified"], 0)
        again = caller.book_native_entries(
            [entry("STATS_SHOTS", [item])], path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "FAIL12", "loadUrl": None},
            reload=lambda code: data)
        self.assertEqual(calls, ["STATS_SHOTS"])
        self.assertEqual(again["minted"], 0)
        self.assertEqual(again["rows"][0]["decision"],
                         "reload_failed")
        self.assertIsNone(again["rows"][0]["code"])

    def test_odds_drift_recorded_never_drops_open_market(self):
        item = leg(1, odds=1.50)
        path = self.journal()
        result = caller.book_native_entries(
            [entry("STATS_GOALS", [item])], path,
            mint=lambda legs, cat: {"code": "DRIFT1",
                                    "loadUrl": None},
            reload=lambda code: {"legs": [
                reload_leg(item, odds=1.80)]})
        row = result["rows"][0]
        self.assertEqual(row["decision"], "booked")
        self.assertTrue(row["reload_verified"])
        self.assertEqual(row["code"], "DRIFT1")
        self.assertEqual(len(row["reload_drift"]), 1)
        self.assertEqual(row["reload_drift"][0]["analysed_odds"],
                         1.50)
        self.assertEqual(row["reload_drift"][0]["reload_odds"], 1.80)
        self.assertTrue(booking_journal.load_journal_file(
            path)["slips"]["STATS_GOALS"]["verified"])

    def test_special_specifier_mismatch_is_named_reload_refusal(self):
        item = leg(1, "Player Shots On Target", "player=42",
                   "Over 0.5", 2.00)
        path = self.journal()
        result = caller.book_native_entries(
            [entry("STATS_PLAYER_SHOTS", [item])], path,
            mint=lambda legs, cat: {"code": "SPEC12",
                                    "loadUrl": None},
            reload=lambda code: {"legs": [reload_leg(
                item, specifier="player=99")]})
        row = result["rows"][0]
        self.assertEqual(row["decision"], "reload_failed")
        self.assertIsNone(row["code"])
        self.assertIn("reload", row["reason"])
        self.assertFalse(booking_journal.load_journal_file(
            path)["slips"]["STATS_PLAYER_SHOTS"]["verified"])

    def test_ambiguous_mint_held_and_rerun_blocks(self):
        item = leg(1)
        path = self.journal()
        calls = []

        def boom(legs, cat):
            calls.append("boom")
            raise RuntimeError("timeout after request sent")

        result = caller.book_native_entries(
            [entry("STATS_GOALS", [item])], path, mint=boom,
            reload=lambda code: {"legs": []})
        rec = booking_journal.load_journal_file(
            path)["slips"]["STATS_GOALS"]
        self.assertEqual(rec["status"], "ambiguous")
        self.assertIsNone(rec["code"])
        self.assertEqual(result["rows"][0]["decision"],
                         "mint_ambiguous")
        self.assertIsNone(result["rows"][0]["code"])
        again_calls = []
        again = caller.book_native_entries(
            [entry("STATS_GOALS", [item])], path,
            mint=lambda legs, cat: again_calls.append(cat) or {
                "code": "ZZZZ12", "loadUrl": None},
            reload=lambda code: {"legs": [reload_leg(item)]})
        self.assertEqual(again_calls, [])
        self.assertEqual(again["minted"], 0)
        self.assertEqual(again["rows"][0]["decision"],
                         "blocked_ambiguous")
        self.assertIsNone(again["rows"][0]["code"])

    def test_bind_refusal_pre_mint_distinct_from_ambiguous(self):
        created = []
        bind_calls = []

        def bind(item):
            bind_calls.append(item["eventId"])
            if item["eventId"] == "sr:match:2":
                return None, "BOOK_AS_NOT_OFFERED", {}
            return ({"eventId": item["eventId"], "marketId": "1",
                     "outcomeId": "2", "odds": item["odds"]}, None, {})

        def create(selections):
            created.append(list(selections))
            return {"code": "BOOK12", "loadUrl": None}, {
                "bizCode": 10000}

        mint = caller.make_booker_mint(bind, create)
        with self.assertRaises(caller.BindRefused) as ctx:
            mint([leg(1), leg(2)], "STATS_GOALS")
        self.assertIn("BOOK_AS_NOT_OFFERED", str(ctx.exception))
        self.assertEqual(created, [])
        self.assertEqual(bind_calls, ["sr:match:1", "sr:match:2"])
        path = self.journal()
        result = caller.book_native_entries(
            [entry("STATS_GOALS", [leg(1), leg(2)])], path,
            mint=mint)
        self.assertEqual(created, [])
        row = result["rows"][0]
        self.assertEqual(row["decision"], "bind_refused")
        self.assertIsNone(row["code"])
        rec = booking_journal.load_journal_file(
            path)["slips"]["STATS_GOALS"]
        self.assertEqual(rec["status"], "failed")
        again_calls = []
        again = caller.book_native_entries(
            [entry("STATS_GOALS", [leg(1), leg(2)])], path,
            mint=lambda legs, cat: again_calls.append(cat) or {
                "code": "OTHER2", "loadUrl": None},
            reload=lambda code: {"legs": [
                reload_leg(leg(1)), reload_leg(leg(2))]})
        self.assertEqual(again_calls, ["STATS_GOALS"])
        self.assertEqual(again["rows"][0]["decision"], "booked")
        self.assertEqual(again["rows"][0]["code"], "OTHER2")

    def test_failed_mint_retryable_and_invalid_code_ambiguous(self):
        path = self.journal()
        result = caller.book_native_entries(
            [entry("STATS_GOALS", [leg(1)])], path,
            mint=lambda legs, cat: None,
            reload=lambda code: {"legs": []})
        self.assertEqual(result["rows"][0]["decision"],
                         "mint_failed")
        self.assertIsNone(result["rows"][0]["code"])
        rec = booking_journal.load_journal_file(
            path)["slips"]["STATS_GOALS"]
        self.assertEqual(rec["status"], "failed")
        retry_calls = []
        retry = caller.book_native_entries(
            [entry("STATS_GOALS", [leg(1)])], path,
            mint=lambda legs, cat: retry_calls.append(cat) or {
                "code": "OTHER2", "loadUrl": None},
            reload=lambda code: {"legs": [reload_leg(leg(1))]})
        self.assertEqual(retry_calls, ["STATS_GOALS"])
        self.assertEqual(retry["rows"][0]["decision"], "booked")
        self.assertEqual(retry["rows"][0]["code"], "OTHER2")
        path2 = self.journal()
        bad = caller.book_native_entries(
            [entry("STATS_GOALS", [leg(1)])], path2,
            mint=lambda legs, cat: {"code": "bad code!",
                                    "loadUrl": None},
            reload=lambda code: {"legs": []})
        self.assertEqual(bad["rows"][0]["decision"],
                         "mint_ambiguous")
        self.assertIsNone(bad["rows"][0]["code"])
        self.assertEqual(booking_journal.load_journal_file(path2)[
            "slips"]["STATS_GOALS"]["status"], "ambiguous")

    def test_rerun_idempotent_reload_rechecked_corrupt_aborts_and_tombstone(
            self):
        item = leg(1)
        entries = [entry("STATS_GOALS", [item])]
        calls = []
        good = lambda code: {"legs": [reload_leg(item)]}  # noqa: E731
        path = self.journal()
        first = caller.book_native_entries(
            entries, path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "ONCE22", "loadUrl": None},
            reload=good)
        self.assertEqual(first["verified"], 1)
        second = caller.book_native_entries(
            entries, path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "OTHER2", "loadUrl": None},
            reload=good)
        self.assertEqual(calls, ["STATS_GOALS"])
        self.assertEqual(second["minted"], 0)
        self.assertEqual(second["rows"][0]["decision"], "booked")
        self.assertEqual(second["rows"][0]["code"], "ONCE22")
        third = caller.book_native_entries(
            entries, path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "OTHER2", "loadUrl": None},
            reload=lambda code: {"legs": []})
        self.assertEqual(calls, ["STATS_GOALS"])
        self.assertEqual(third["minted"], 0)
        self.assertEqual(third["rows"][0]["decision"],
                         "reload_failed")
        self.assertIsNone(third["rows"][0]["code"])
        self.assertEqual(booking_journal.load_journal_file(path)[
            "slips"]["STATS_GOALS"]["code"], "ONCE22")
        corrupt = self.journal()
        write_json(corrupt, {"slips": {"STATS_GOALS": {
            "status": "booked", "code": None}}})
        corrupt_calls = []
        with self.assertRaises(ValueError):
            caller.book_native_entries(
                entries, corrupt,
                mint=lambda legs, cat: corrupt_calls.append(cat),
                reload=good)
        self.assertEqual(corrupt_calls, [])
        tomb_path = self.journal()
        caller.book_native_entries(
            entries, tomb_path,
            mint=lambda legs, cat: {"code": "TOMB12",
                                    "loadUrl": None},
            reload=good)
        doc = booking_journal.load_journal_file(tomb_path)
        kind = "STATS_GOALS"
        rec = doc["slips"][kind]
        booking_journal.record_cancelled_tombstone(
            tomb_path, "TOMB12", kind, GEN, rec["leg_set_hash"],
            reason="test cancellation")
        doc = booking_journal.load_journal_file(tomb_path)
        doc["slips"].pop(kind)
        booking_journal.atomic_write_json(tomb_path, doc)
        tomb_calls = []
        tomb_result = caller.book_native_entries(
            entries, tomb_path,
            mint=lambda legs, cat: tomb_calls.append(cat) or {
                "code": "NEW123", "loadUrl": None},
            reload=good)
        self.assertEqual(tomb_calls, [])
        self.assertEqual(tomb_result["rows"][0]["decision"], "held")
        self.assertIn("tombstone",
                      tomb_result["rows"][0]["reason"].lower())
        self.assertIsNone(tomb_result["rows"][0]["code"])

    def test_raw_share_read_normaliser(self):
        item = leg(1, "Draw No Bet", "", "Home", 1.50)
        legs, err = caller.normalise_reload_legs(share_read([item]))
        self.assertIsNone(err)
        self.assertEqual(len(legs), 1)
        self.assertEqual(legs[0]["market"], "Draw No Bet")
        self.assertEqual(legs[0]["outcome"], "Home")
        self.assertEqual(legs[0]["specifier"], "")
        self.assertEqual(legs[0]["odds"], 1.50)
        legs, err = caller.normalise_reload_legs({"bizCode": 40000})
        self.assertEqual(legs, [])
        self.assertIn("share_read_failed", err)
        legs, err = caller.normalise_reload_legs(
            {"legs": [reload_leg(item)]})
        self.assertIsNone(err)
        self.assertEqual(legs[0]["odds"], 1.50)
        legs, err = caller.normalise_reload_legs("junk")
        self.assertEqual(legs, [])
        self.assertTrue(err)
        data = share_read([leg(1)])
        data["data"]["outcomes"] = []
        legs, err = caller.normalise_reload_legs(data)
        self.assertIsNone(err)
        self.assertEqual(len(legs), 1)
        self.assertIsNone(legs[0]["odds"])
        self.assertIsNone(legs[0]["market"])


class GoatAndBoardTest(TempDirCase):
    def test_book_board_once_per_distinct_leg_set_with_reload_proof(
            self):
        run_dir = self.ready_run()
        journal = os.path.join(run_dir, "journal.json")
        specials = [
            leg(10, "Player Shots On Target", "player=42",
                "Over 0.5", 2.00),
            leg(11, "Draw No Bet", "", "Home", 1.40),
        ]
        native_entries = [
            entry("STATS_PLAYER_SHOTS", specials),
            entry("STATS_BEST", specials),
            entry("STATS_GOALS", [leg(20, "Over 2.5", "total=2.5",
                                      "Over", 1.90)]),
        ]
        goat_specials = [dict(item) for item in specials]
        goat_new = [leg(30, "Both Teams To Score", "", "Yes", 1.75),
                    leg(31, "Draw No Bet", "", "Away", 2.10)]
        goat_entries = [
            {"category": "three_odds", "name": "Three Odds",
             "legs": goat_new},
            {"category": "value_picks", "name": "Value Picks",
             "legs": goat_new},
            {"category": "banker_treble", "name": "Banker Treble",
             "legs": goat_specials},
            {"category": "steady_2", "name": "Steady 2",
             "legs": [leg(40, "Over 1.5", "total=1.5", "Over", 1.30)]},
        ]
        native_codes = {"STATS_PLAYER_SHOTS": "NAT123",
                        "STATS_GOALS": "NAT456"}
        goat_codes = {"three_odds": "GOT123",
                      "steady_2": "GOT456"}
        native_mints = []
        goat_mints = []
        reload_seen = []

        def native_mint(legs, category):
            native_mints.append((category, legs))
            return {"code": native_codes[category], "loadUrl": None}

        def goat_mint(legs, category):
            goat_mints.append((category, legs))
            return {"code": goat_codes[category], "loadUrl": None}

        payload_by_code = {
            "NAT123": share_read(list(reversed(specials))),
            "NAT456": share_read([leg(20, "Over 2.5", "total=2.5",
                                      "Over", 1.90)]),
            "GOT123": share_read(list(reversed(goat_new))),
            "GOT456": share_read([leg(40, "Over 1.5", "total=1.5",
                                      "Over", 1.30)]),
        }

        def reload(code):
            # Journal is written before reload for every minted code.
            doc = booking_journal.load_journal_file(journal)
            codes = [rec.get("code")
                     for rec in doc["slips"].values()
                     if isinstance(rec, dict)]
            self.assertIn(code, codes)
            reload_seen.append(code)
            return payload_by_code[code]

        result = caller.book_board(
            run_dir, board_date=DATE, generation_id=GEN,
            acquired_event_ids=["sr:match:1", "sr:match:2"],
            native_entries=native_entries,
            goat_entries=goat_entries, journal_path=journal,
            mint=native_mint, goat_mint=goat_mint, reload=reload)
        self.assertTrue(result["ready"], result["reasons"])
        self.assertFalse(result["refused"])
        self.assertEqual([c for c, _ in native_mints],
                         ["STATS_PLAYER_SHOTS", "STATS_GOALS"])
        self.assertEqual([c for c, _ in goat_mints],
                         ["three_odds", "steady_2"])
        handed = native_mints[0][1]
        self.assertEqual(handed[0]["market"],
                         "Player Shots On Target")
        self.assertEqual(handed[0]["specifier"], "player=42")
        self.assertEqual(handed[0]["outcome"], "Over 0.5")
        self.assertEqual(result["minted"], 4)
        self.assertEqual(result["verified"], 4)
        rows = result["rows"]
        by = {}
        for row in rows:
            by.setdefault(row["category"], row)
        self.assertEqual(by["STATS_PLAYER_SHOTS"]["decision"],
                         "booked")
        self.assertEqual(by["STATS_PLAYER_SHOTS"]["code"], "NAT123")
        self.assertEqual(by["STATS_PLAYER_SHOTS"]["loadUrl"],
                         booking_links.load_url("NAT123"))
        self.assertEqual(by["STATS_BEST"]["decision"], "alias")
        self.assertEqual(by["STATS_BEST"]["alias_of"],
                         "STATS_PLAYER_SHOTS")
        self.assertEqual(by["STATS_BEST"]["code"], "NAT123")
        self.assertEqual(by["STATS_GOALS"]["decision"], "booked")
        self.assertEqual(by["three_odds"]["decision"], "booked")
        self.assertEqual(by["three_odds"]["code"], "GOT123")
        self.assertEqual(by["three_odds"]["loadUrl"],
                         booking_links.load_url("GOT123"))
        self.assertEqual(by["value_picks"]["decision"], "alias")
        self.assertEqual(by["value_picks"]["alias_of"],
                         "three_odds")
        self.assertEqual(by["value_picks"]["code"], "GOT123")
        self.assertEqual(by["banker_treble"]["decision"], "alias")
        self.assertEqual(by["banker_treble"]["alias_of"],
                         "STATS_PLAYER_SHOTS")
        self.assertEqual(by["banker_treble"]["code"], "NAT123")
        self.assertEqual(len(goat_mints), 2)
        self.assertEqual(len(native_mints), 2)
        self.assertEqual(sorted(reload_seen),
                         ["GOT123", "GOT456", "NAT123", "NAT456"])
        doc = booking_journal.load_journal_file(journal)
        for name in ("STATS_PLAYER_SHOTS", "STATS_GOALS",
                     "three_odds", "steady_2"):
            self.assertTrue(doc["slips"][name]["verified"], name)
        self.assertEqual(doc["slips"]["three_odds"]["booked"], 2)
        self.assertNotIn("value_picks", doc["slips"])
        self.assertNotIn("banker_treble", doc["slips"])

    def test_book_board_refuses_without_ready_enrichment(self):
        run_dir = self.temp_dir()
        native_mints = []
        goat_mints = []
        journal = os.path.join(run_dir, "journal.json")
        result = caller.book_board(
            run_dir, board_date=DATE, generation_id=GEN,
            native_entries=[entry("STATS_GOALS", [leg(1)])],
            goat_entries=[{"category": "three_odds", "legs": [
                leg(2)]}],
            journal_path=journal,
            mint=lambda legs, cat: native_mints.append(cat) or {
                "code": "NOPE12", "loadUrl": None},
            goat_mint=lambda legs, cat: goat_mints.append(cat) or {
                "code": "NOPE12", "loadUrl": None},
            reload=lambda code: {"legs": []})
        self.assertFalse(result["ready"])
        self.assertTrue(result["refused"])
        self.assertEqual(native_mints, [])
        self.assertEqual(goat_mints, [])
        self.assertFalse(os.path.exists(journal))

    def test_goat_reload_failure_masks_code_and_bind_ambiguous_hold(
            self):
        run_dir = self.ready_run()
        journal = os.path.join(run_dir, "journal.json")
        item = leg(1, "Shots on Target", "total=4.5", "Over", 1.90)
        bad_payload = share_read([item])
        bad_payload["data"]["outcomes"][0]["markets"][0]["outcomes"][
            0]["desc"] = "Under"
        result = caller.book_board(
            run_dir, board_date=DATE, generation_id=GEN,
            goat_entries=[{"category": "three_odds", "legs": [item]}],
            journal_path=journal,
            mint=lambda legs, cat: {"code": "NOPE12",
                                    "loadUrl": None},
            goat_mint=lambda legs, cat: {"code": "GOT123",
                                         "loadUrl": None},
            reload=lambda code: bad_payload)
        row = result["rows"][0]
        self.assertEqual(row["decision"], "reload_failed")
        self.assertIsNone(row["code"])
        self.assertIsNone(row["loadUrl"])
        self.assertIsNone(row["sportybet_link"])
        rec = booking_journal.load_journal_file(
            journal)["slips"]["three_odds"]
        self.assertEqual(rec["code"], "GOT123")
        self.assertFalse(rec["verified"])
        run_dir2 = self.ready_run()
        journal2 = os.path.join(run_dir2, "journal.json")
        bind_calls = []
        created = []

        def bind(item_row):
            bind_calls.append(item_row["eventId"])
            return None, "BOOK_AS_NOT_OFFERED", {}

        def create(selections):
            created.append(list(selections))
            return {"code": "GOT999", "loadUrl": None}, {
                "bizCode": 10000}

        bound = caller.book_board(
            run_dir2, board_date=DATE, generation_id=GEN,
            goat_entries=[{"category": "three_odds", "legs": [
                item]}],
            journal_path=journal2,
            mint=lambda legs, cat: {"code": "NOPE12",
                                    "loadUrl": None},
            goat_mint=caller.make_booker_mint(bind, create),
            reload=lambda code: share_read([item]))
        self.assertEqual(created, [])
        self.assertEqual(bound["rows"][0]["decision"],
                         "bind_refused")
        self.assertIsNone(bound["rows"][0]["code"])
        self.assertEqual(booking_journal.load_journal_file(
            journal2)["slips"]["three_odds"]["status"], "failed")
        run_dir3 = self.ready_run()
        journal3 = os.path.join(run_dir3, "journal.json")
        calls = []

        def boom(legs, cat):
            calls.append(cat)
            raise RuntimeError("timeout after request sent")

        amb = caller.book_board(
            run_dir3, board_date=DATE, generation_id=GEN,
            goat_entries=[{"category": "three_odds", "legs": [
                leg(2)]}],
            journal_path=journal3,
            mint=lambda legs, cat: {"code": "NOPE12",
                                    "loadUrl": None},
            goat_mint=boom,
            reload=lambda code: share_read([leg(2)]))
        self.assertEqual(amb["rows"][0]["decision"],
                         "mint_ambiguous")
        self.assertEqual(booking_journal.load_journal_file(
            journal3)["slips"]["three_odds"]["status"], "ambiguous")
        again = caller.book_board(
            run_dir3, board_date=DATE, generation_id=GEN,
            goat_entries=[{"category": "three_odds", "legs": [
                leg(2)]}],
            journal_path=journal3,
            mint=lambda legs, cat: {"code": "NOPE12",
                                    "loadUrl": None},
            goat_mint=lambda legs, cat: calls.append(cat) or {
                "code": "GOT789", "loadUrl": None},
            reload=lambda code: share_read([leg(2)]))
        self.assertEqual(calls, ["three_odds"])
        self.assertEqual(again["rows"][0]["decision"],
                         "blocked_ambiguous")
        self.assertIsNone(again["rows"][0]["code"])

    def test_signed_final_exact_identity_never_watchlisted_split_erased(
            self):
        run_dir = self.ready_run()
        journal = os.path.join(run_dir, "journal.json")
        verdict = {
            "eventId": "sr:match:10",
            "market": "Player Shots On Target",
            "specifier": "player=42",
            "outcome": "Over 0.5",
            "arbiter_final": True,
            "verdict": "SELECTION",
            "source": "arbiter_final",
        }
        exact = leg(10, "Player Shots On Target", "player=42",
                    "Over 0.5", 2.00)
        exact["eventId"] = "sr:match:10"
        exact["arbiter_final"] = True
        report = caller.guard_signed_final([exact], [verdict])
        self.assertTrue(report["ok"], report["issues"])
        calls = []
        ok = caller.book_board(
            run_dir, board_date=DATE, generation_id=GEN,
            native_entries=[entry("STATS_PLAYER_SHOTS", [exact])],
            signed_finals=[verdict],
            journal_path=journal,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "SIGN12", "loadUrl": None},
            reload=lambda code: share_read([exact]))
        self.assertTrue(ok["ready"], ok["reasons"])
        self.assertFalse(ok["refused"])
        self.assertEqual(calls, ["STATS_PLAYER_SHOTS"])
        self.assertEqual(ok["rows"][0]["code"], "SIGN12")
        bad_runs = [
            ("renamed_special",
             [leg(10, "Player Shots On Target", "player=99",
                  "Over 0.5", 2.00)]),
            ("watchlisted",
             [dict(leg(10, "Player Shots On Target", "player=42",
                       "Over 0.5", 2.00), watchlisted=True)]),
            ("split",
             [leg(10, "Player Shots On Target", "player=42",
                  "Over 0.5", 2.00),
              leg(10, "Player Shots On Target", "player=42",
                  "Over 0.5", 2.00)]),
            ("erased", []),
        ]
        for label, legs in bad_runs:
            with self.subTest(label=label):
                bad_dir = self.ready_run()
                bad_journal = os.path.join(bad_dir, "journal.json")
                bad_calls = []
                entries = ([entry("STATS_PLAYER_SHOTS", legs)]
                           if legs else
                           [entry("STATS_GOALS", [leg(1)])])
                for row_item in legs:
                    row_item["eventId"] = "sr:match:10"
                refused = caller.book_board(
                    bad_dir, board_date=DATE, generation_id=GEN,
                    native_entries=entries,
                    signed_finals=[verdict],
                    journal_path=bad_journal,
                    mint=lambda legs2, cat: bad_calls.append(cat) or {
                        "code": "NOPE12", "loadUrl": None},
                    reload=lambda code: share_read([exact]))
                self.assertTrue(refused["refused"], label)
                self.assertFalse(refused["ready"])
                self.assertEqual(bad_calls, [], label)
                self.assertFalse(os.path.exists(bad_journal), label)
                self.assertIn("signed final", " ".join(
                    refused["reasons"]).lower())
        with self.assertRaises(caller.SignedFinalError):
            caller.guard_signed_final([], [verdict])


class DeliveryCallerTest(TempDirCase):
    def test_send_board_once_refuses_without_ready_census(self):
        run_dir = self.temp_dir()
        sent = []
        result = caller.send_board_once(
            run_dir, channel="telegram", kind="board",
            text="board text", recipient="chat", run_date=DATE,
            artifact="board.html", size_bytes=10,
            board_date=DATE, generation_id=GEN,
            sender=lambda text, channel, recipient: sent.append(
                channel) or "m1")
        self.assertFalse(result["sent"])
        self.assertTrue(result["refused"])
        self.assertEqual(sent, [])
        self.assertFalse(os.path.exists(
            os.path.join(run_dir, "delivery_receipts.json")))

    def test_send_board_once_records_once_and_never_resends(self):
        run_dir = self.ready_run()
        freeze_test_receipt(run_dir)
        delivery_receipts.declare_correction(
            run_dir, correction_id="board-2026-12-29",
            generation_id=GEN)
        sent = []

        def sender(text, channel, recipient):
            sent.append((channel, recipient, text))
            return "501"

        args = dict(
            channel="telegram", kind="board", text="final board",
            recipient="chat", run_date=DATE, artifact="board.html",
            size_bytes=10, board_date=DATE, generation_id=GEN,
            correction_id="board-2026-12-29")
        first = caller.send_board_once(
            run_dir, sender=sender, **args)
        self.assertTrue(first["sent"], first)
        self.assertFalse(first["resend"])
        self.assertEqual(len(sent), 1)
        self.assertEqual(first["receipt"]["message_id"], "501")
        self.assertEqual(first["receipt"]["correction_id"],
                         "board-2026-12-29")
        second = caller.send_board_once(
            run_dir, sender=sender, **args)
        self.assertFalse(second["sent"])
        self.assertFalse(second["resend"])
        self.assertTrue(second["already_recorded"])
        self.assertEqual(len(sent), 1)
        doc = delivery_receipts.load_delivery_receipts(run_dir)
        self.assertEqual(len(doc["receipts"]), 1)
        conflict = caller.send_board_once(
            run_dir, channel="telegram", kind="board",
            text="different board text", recipient="chat",
            run_date=DATE, artifact="board.html", size_bytes=10,
            board_date=DATE, generation_id=GEN,
            correction_id="board-2026-12-29", sender=sender)
        self.assertFalse(conflict["sent"])
        self.assertFalse(conflict["allowed"])
        self.assertEqual(len(sent), 1)
        self.assertEqual(len(delivery_receipts.load_delivery_receipts(
            run_dir)["receipts"]), 1)
        guarded_run = self.ready_run()
        freeze_test_receipt(guarded_run)
        delivery_receipts.declare_correction(
            guarded_run, correction_id="board-2026-12-29",
            generation_id=GEN)
        guarded = caller.send_board_once(
            guarded_run, channel="telegram", kind="board",
            text="final board", recipient="chat", run_date=DATE,
            artifact="board.html", size_bytes=10,
            board_date=DATE, generation_id=GEN,
            correction_id="board-2026-12-29",
            prior_receipts=[{
                "run_date": DATE, "artifact": "board.html",
                "channel": "telegram", "recipient": "chat",
                "status": "SENT"}],
            sender=sender)
        self.assertFalse(guarded["sent"])
        self.assertTrue(guarded["refused"])
        self.assertEqual(len(sent), 1)

    def test_corrected_board_must_supersede_withheld_content(self):
        run_dir = self.ready_run()
        delivery_receipts.record_receipt(
            run_dir, channel="whatsapp", kind="withheld",
            status="sent", text="withheld page", message_id="777")
        no_withheld = caller.declare_corrected_board(
            run_dir, correction_id="corr-0",
            prior_withheld_message_id=9,
            cancelled_codes=["OLD123"],
            board_date=DATE, generation_id=GEN)
        self.assertFalse(no_withheld["declared"])
        self.assertTrue(no_withheld["refused"])
        self.assertIn("withheld", " ".join(
            no_withheld["reasons"]).lower())
        decl = caller.declare_corrected_board(
            run_dir, correction_id="corr-1",
            prior_withheld_message_id=777,
            cancelled_codes=["OLD123"],
            board_date=DATE, generation_id=GEN)
        self.assertTrue(decl["declared"], decl)
        doc = delivery_receipts.load_delivery_receipts(run_dir)
        self.assertEqual(doc["correction_id"], "corr-1")
        self.assertEqual(doc["prior_withheld_message_id"], 777)
        self.assertEqual(doc["cancelled_codes"], ["OLD123"])
        sent = []

        def sender(text, channel, recipient):
            sent.append((channel, recipient, text))
            return "888"

        base = dict(
            channel="telegram", kind="board",
            text="corrected board", recipient="chat", run_date=DATE,
            artifact="board.html", size_bytes=10, board_date=DATE,
            generation_id=GEN, correction_id="corr-1")
        missing = caller.send_board_once(
            run_dir, sender=sender, **base)
        self.assertFalse(missing["sent"])
        self.assertTrue(missing["refused"])
        self.assertEqual(sent, [])
        freeze_test_receipt(run_dir)
        good = caller.send_board_once(
            run_dir, sender=sender, supersedes_message_id=777,
            **base)
        self.assertTrue(good["sent"], good)
        self.assertEqual(len(sent), 1)
        self.assertEqual(good["receipt"]["supersedes_message_id"],
                         777)
        again = caller.send_board_once(
            run_dir, sender=sender, supersedes_message_id=777,
            **base)
        self.assertFalse(again["sent"])
        self.assertTrue(again["already_recorded"])
        self.assertEqual(len(sent), 1)
        withheld_receipts = [
            r for r in delivery_receipts.load_delivery_receipts(
                run_dir)["receipts"] if r["kind"] == "withheld"]
        self.assertEqual(len(withheld_receipts), 1)
        self.assertEqual(withheld_receipts[0]["message_id"], "777")

    def test_corrected_board_refuses_without_ready_census(self):
        run_dir = self.temp_dir()
        delivery_receipts.record_receipt(
            run_dir, channel="whatsapp", kind="withheld",
            status="sent", text="withheld page", message_id="777")
        before = open(os.path.join(
            run_dir, "delivery_receipts.json"), "rb").read()
        decl = caller.declare_corrected_board(
            run_dir, correction_id="corr-1",
            prior_withheld_message_id=777,
            cancelled_codes=["OLD123"],
            board_date=DATE, generation_id=GEN)
        self.assertFalse(decl["declared"])
        self.assertTrue(decl["refused"])
        after = open(os.path.join(
            run_dir, "delivery_receipts.json"), "rb").read()
        self.assertEqual(before, after)


def journal_record(kind, legs, code, hash_category, status="booked"):
    checked = [native_booking.journal_leg(item) for item in legs]
    combined = 1.0
    for item in checked:
        combined *= item["odds"]
    return {
        "category": kind, "name": kind, "status": status,
        "verified": False, "code": code,
        "loadUrl": booking_links.load_url(code) if code else None,
        "booked": len(checked) if code else 0,
        "requested": len(checked), "requested_legs": len(checked),
        "totalOdds": round(combined, 4) if code else None,
        "leg_identity_hash": booking_journal.leg_identity_hash(
            checked, hash_category),
        "leg_set_hash": booking_journal.leg_set_hash(
            checked, hash_category),
        "error": None if code else "intent journaled before mint",
        "superseded": [], "booked_at_utc": "2026-12-29T00:00:00+00:00",
    }


class ReviewFixesTest(TempDirCase):
    SECRET = "secretlowercasevalue"

    def test_generic_errors_drop_untrusted_text_whole(self):
        mint = caller.make_booker_mint(
            lambda item: (_ for _ in ()).throw(
                RuntimeError(self.SECRET)),
            lambda selections: {"code": "BOOK12"})
        with self.assertRaises(caller.BindRefused) as ctx:
            mint([leg(1)], "STATS_GOALS")
        self.assertNotIn(self.SECRET, str(ctx.exception))
        self.assertIn("bind_refused", str(ctx.exception))
        mint2 = caller.make_booker_mint(
            lambda item: (None, self.SECRET, {}),
            lambda selections: {"code": "BOOK12"})
        with self.assertRaises(caller.BindRefused) as ctx2:
            mint2([leg(1)], "STATS_GOALS")
        self.assertNotIn(self.SECRET, str(ctx2.exception))
        for label, bad_mint, decision in (
                ("raise", lambda legs, cat: (_ for _ in ()).throw(
                    RuntimeError(self.SECRET)), "mint_ambiguous"),
                ("error", lambda legs, cat: {
                    "code": None, "error": self.SECRET},
                 "mint_failed")):
            with self.subTest(label=label):
                path = self.journal()
                result = caller.book_native_entries(
                    [entry("STATS_GOALS", [leg(1)])], path,
                    mint=bad_mint,
                    reload=lambda code: {"legs": []})
                self.assertEqual(result["rows"][0]["decision"],
                                 decision)
                self.assertNotIn(self.SECRET, str(result))
                with open(path, encoding="utf-8") as fh:
                    self.assertNotIn(self.SECRET, fh.read())
        path = self.journal()
        item = leg(1)
        result = caller.book_native_entries(
            [entry("STATS_GOALS", [item])], path,
            mint=lambda legs, cat: {"code": "BOOK12",
                                    "loadUrl": None},
            reload=lambda code: (_ for _ in ()).throw(
                RuntimeError(self.SECRET)))
        self.assertEqual(result["rows"][0]["decision"],
                         "reload_failed")
        self.assertNotIn(self.SECRET, str(result))
        with open(path, encoding="utf-8") as fh:
            self.assertNotIn(self.SECRET, fh.read())

    def test_sound_failed_retryable_native_and_goat(self):
        path = self.journal()
        item = leg(1)
        first = caller.book_native_entries(
            [entry("STATS_GOALS", [item])], path,
            mint=lambda legs, cat: None,
            reload=lambda code: {"legs": []})
        self.assertEqual(first["rows"][0]["decision"], "mint_failed")
        rec = booking_journal.load_journal_file(
            path)["slips"]["STATS_GOALS"]
        self.assertEqual(rec["status"], "failed")
        self.assertTrue(rec["retryable"])
        calls = []
        retry = caller.book_native_entries(
            [entry("STATS_GOALS", [item])], path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "BOOK12", "loadUrl": None},
            reload=lambda code: {"legs": [reload_leg(item)]})
        self.assertEqual(calls, ["STATS_GOALS"])
        self.assertEqual(retry["rows"][0]["decision"], "booked")
        self.assertEqual(retry["rows"][0]["code"], "BOOK12")
        run_dir = self.ready_run()
        journal = os.path.join(run_dir, "journal.json")
        goat = [{"category": "three_odds", "legs": [item]}]
        bound = caller.book_board(
            run_dir, board_date=DATE, generation_id=GEN,
            goat_entries=goat, journal_path=journal,
            mint=lambda legs, cat: {"code": "NOPE12"},
            goat_mint=caller.make_booker_mint(
                lambda row: (None, "BOOK_AS_NOT_OFFERED", {}),
                lambda selections: {"code": "GOT999"}),
            reload=lambda code: share_read([item]))
        self.assertEqual(bound["rows"][0]["decision"],
                         "bind_refused")
        again = caller.book_board(
            run_dir, board_date=DATE, generation_id=GEN,
            goat_entries=goat, journal_path=journal,
            mint=lambda legs, cat: {"code": "NOPE12"},
            goat_mint=lambda legs, cat: {"code": "GOT123",
                                         "loadUrl": None},
            reload=lambda code: share_read([item]))
        self.assertEqual(again["rows"][0]["decision"], "booked")
        self.assertEqual(again["rows"][0]["code"], "GOT123")

    def test_duplicate_mint_journal_scan_goat_and_native(self):
        item = leg(1)
        for label, other, hash_cat, code in (
                ("goat", "value_picks", None, "GOT123"),
                ("native", "STATS_GOALS", "STATS_GOALS", "NAT123")):
            with self.subTest(label=label):
                run_dir = self.ready_run()
                journal = os.path.join(run_dir, "journal.json")
                write_json(journal, {"slips": {other: journal_record(
                    other, [item], code, hash_cat)}})
                calls = []
                result = caller.book_board(
                    run_dir, board_date=DATE, generation_id=GEN,
                    goat_entries=[{"category": "three_odds",
                                   "legs": [item]}],
                    journal_path=journal,
                    mint=lambda legs, cat: calls.append(cat) or {
                        "code": "NOPE12"},
                    goat_mint=lambda legs, cat: calls.append(cat)
                    or {"code": "DUP123"},
                    reload=lambda code2: share_read([item]))
                self.assertEqual(calls, [])
                self.assertEqual(result["minted"], 0)
                self.assertEqual(result["rows"][0]["decision"],
                                 "alias")
                self.assertEqual(result["rows"][0]["code"], code)
                self.assertEqual(result["rows"][0]["alias_of"],
                                 other)
        run_dir = self.ready_run()
        journal = os.path.join(run_dir, "journal.json")
        write_json(journal, {"slips": {"value_picks": journal_record(
            "value_picks", [item], None, None, status="intent")}})
        calls = []
        blocked = caller.book_board(
            run_dir, board_date=DATE, generation_id=GEN,
            goat_entries=[{"category": "three_odds",
                           "legs": [item]}],
            journal_path=journal,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "NOPE12"},
            goat_mint=lambda legs, cat: calls.append(cat) or {
                "code": "DUP123"},
            reload=lambda code: share_read([item]))
        self.assertEqual(calls, [])
        self.assertEqual(blocked["rows"][0]["decision"],
                         "blocked_ambiguous")
        run_dir2 = self.ready_run()
        journal2 = os.path.join(run_dir2, "journal.json")
        write_json(journal2, {"slips": {"three_odds": journal_record(
            "three_odds", [item], "GOT123", None)}})
        calls2 = []
        native_result = caller.book_board(
            run_dir2, board_date=DATE, generation_id=GEN,
            native_entries=[entry("STATS_GOALS", [item])],
            journal_path=journal2,
            mint=lambda legs, cat: calls2.append(cat) or {
                "code": "DUP123"},
            reload=lambda code: share_read([item]))
        self.assertEqual(calls2, [])
        self.assertEqual(native_result["rows"][0]["decision"],
                         "alias")
        self.assertEqual(native_result["rows"][0]["code"], "GOT123")

    def test_signed_final_guard_is_per_entry(self):
        verdict = {
            "eventId": "sr:match:10",
            "market": "Player Shots On Target",
            "specifier": "player=42", "outcome": "Over 0.5",
            "arbiter_final": True, "source": "arbiter_final",
        }
        exact = leg(10, "Player Shots On Target", "player=42",
                    "Over 0.5", 2.00)
        exact["eventId"] = "sr:match:10"
        entries = [entry("STATS_PLAYER_SHOTS", [exact]),
                   {"category": "three_odds",
                    "legs": [dict(exact)]}]
        report = caller.guard_signed_final(entries, [verdict])
        self.assertTrue(report["ok"], report)
        run_dir = self.ready_run()
        journal = os.path.join(run_dir, "journal.json")
        calls = []
        result = caller.book_board(
            run_dir, board_date=DATE, generation_id=GEN,
            native_entries=entries[:1], goat_entries=entries[1:],
            signed_finals=[verdict], journal_path=journal,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "SIGN12", "loadUrl": None},
            goat_mint=lambda legs, cat: calls.append(cat) or {
                "code": "DUP123", "loadUrl": None},
            reload=lambda code: share_read([exact]))
        self.assertTrue(result["ready"], result["reasons"])
        self.assertEqual(calls, ["STATS_PLAYER_SHOTS"])
        self.assertEqual(result["rows"][1]["decision"], "alias")

    def test_goat_leg_checks_reuse_native_rules(self):
        cases = [
            ("under", [leg(1, "Total Goals", "total=2.5",
                           "Under", 1.90)]),
            ("gg_no", [leg(1, "Both Teams To Score", "",
                           "No", 1.90)]),
            ("duplicate", [leg(1), leg(1)]),
            ("simulated", [dict(leg(1),
                                league="Simulated Reality League")]),
        ]
        for label, legs in cases:
            with self.subTest(label=label):
                run_dir = self.ready_run()
                journal = os.path.join(run_dir, "journal.json")
                calls = []
                result = caller.book_board(
                    run_dir, board_date=DATE, generation_id=GEN,
                    goat_entries=[{"category": "three_odds",
                                   "legs": legs}],
                    journal_path=journal,
                    mint=lambda rows, cat: calls.append(cat) or {
                        "code": "NOPE12"},
                    goat_mint=lambda rows, cat: calls.append(cat)
                    or {"code": "GOT123"},
                    reload=lambda code: share_read(legs))
                self.assertEqual(calls, [])
                self.assertEqual(result["rows"][0]["decision"],
                                 "held")
                self.assertIsNone(result["rows"][0]["code"])

    def test_seam_checks_before_any_mint(self):
        item = leg(1)
        for label, kwargs in (
                ("goat_mint", {"goat_mint": object(),
                               "reload": lambda code: {
                                   "legs": [reload_leg(item)]}}),
                ("reload_missing", {"goat_mint": lambda legs, cat: {
                    "code": "GOT123"}, "reload": None}),
                ("reload_bad", {"goat_mint": lambda legs, cat: {
                    "code": "GOT123"}, "reload": object()})):
            with self.subTest(label=label):
                run_dir = self.ready_run()
                journal = os.path.join(run_dir, "journal.json")
                calls = []
                result = caller.book_board(
                    run_dir, board_date=DATE, generation_id=GEN,
                    native_entries=[entry("STATS_GOALS", [item])],
                    goat_entries=[{"category": "three_odds",
                                   "legs": [leg(2)]}],
                    journal_path=journal,
                    mint=lambda legs, cat: calls.append(cat) or {
                        "code": "NAT123"},
                    **kwargs)
                self.assertTrue(result["refused"], result)
                self.assertEqual(calls, [])
                self.assertFalse(os.path.exists(journal))
        path = self.journal()
        with self.assertRaises(ValueError):
            caller.book_native_entries(
                [entry("STATS_GOALS", [item])], path, mint=None)
        self.assertFalse(os.path.exists(path))

    def test_delivery_send_lock_and_bad_id_sent_unrecorded(self):
        import threading
        import time
        run_dir = self.ready_run()
        freeze_test_receipt(run_dir)
        delivery_receipts.declare_correction(
            run_dir, correction_id="board-2026-12-29",
            generation_id=GEN)
        sent = []

        def sender(text, channel, recipient):
            sent.append(channel)
            time.sleep(0.3)
            return "501"

        args = dict(
            channel="telegram", kind="board", text="final board",
            recipient="chat", run_date=DATE, artifact="board.html",
            size_bytes=10, board_date=DATE, generation_id=GEN,
            correction_id="board-2026-12-29", sender=sender)
        results = []
        threads = [threading.Thread(
            target=lambda: results.append(
                caller.send_board_once(run_dir, **args)))
            for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(sent), 1)
        self.assertEqual(sorted(bool(r["sent"]) for r in results),
                         [False, True])
        self.assertEqual(len(delivery_receipts.load_delivery_receipts(
            run_dir)["receipts"]), 1)
        for bad_id in (None, "", "  ", 0, True, {"id": "x"}, 1.5):
            with self.subTest(bad_id=repr(bad_id)):
                bad_dir = self.ready_run()
                # Test-change-reason: board sends refuse without a
                # frozen receipt from 1 Jan 2027, so the bad-id
                # sender path needs the receipt fixture first.
                freeze_test_receipt(bad_dir)
                delivery_receipts.declare_correction(
                    bad_dir, correction_id="board-2026-12-29",
                    generation_id=GEN)
                calls = []
                result = caller.send_board_once(
                    bad_dir, channel="telegram", kind="board",
                    text="final board", recipient="chat",
                    run_date=DATE, artifact="board.html",
                    size_bytes=10, board_date=DATE,
                    generation_id=GEN,
                    correction_id="board-2026-12-29",
                    sender=lambda text, channel, recipient:
                    calls.append(channel) or bad_id)
                self.assertEqual(len(calls), 1)
                self.assertTrue(result["sent"], result)
                self.assertFalse(result["resend"])
                self.assertFalse(result["already_recorded"])
                self.assertIn("unrecorded",
                              " ".join(result["reasons"]))
                self.assertEqual(
                    delivery_receipts.load_delivery_receipts(
                        bad_dir)["receipts"], [])


class ManifestWiringTest(unittest.TestCase):
    def test_manifest_registers_caller_and_imports(self):
        manifest_path = os.path.join(FILES, "gate_modules_manifest.json")
        manifest = read_json(manifest_path)
        self.assertIn("booking_delivery_caller.py",
                      manifest["modules"])
        names = set(manifest["modules"]) | set(
            manifest["import_closure"])
        local = set()
        for filename in os.listdir(FILES):
            if filename.endswith(".py"):
                local.add(filename)
        with open(os.path.join(FILES,
                               "booking_delivery_caller.py"),
                  encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported = [node.module]
            else:
                continue
            for name in imported:
                top = name.split(".")[0] + ".py"
                if top in local:
                    self.assertIn(top, names, name)
        joined = " ".join(manifest["notes"])
        self.assertIn("booking_delivery_caller.py", joined)
        self.assertEqual(len(manifest["modules"]), 64)
        # Test-change-reason: withheld entrypoints joined the manifest 30 Dec 2026, recount 64 core, 845 closure, 909 unique.
        # Test-change-reason: arbiter census closure joined 31 Dec 2026, recount 64 core, 852 closure, 916 unique; score_matrix_pricing joined 31 Dec 2026 PR 1292.
        # Test-change-reason: frozen_booking_receipt joined closure 1 Jan 2027 PR 1309, recount 64 core, 853 closure, 918 unique.
        self.assertEqual(len(manifest["import_closure"]), 856)  # Test-change-reason: board_emit_delivery joined closure 1 Jan 2027, recount 64 core, 856 closure, 920 unique.  # Test-change-reason: board_emit63 joined closure 1 Jan 2027 stacked emit delivery branch, recount 64 core, 855 closure, 919 unique.  # dns_bootstrap shim and diagnostic joined closure 31 Dec 2026; arbiter census and ledger closure joined 31 Dec 2026
        self.assertEqual(len(names), 920)
        self.assertIn("55 core plus 365 import closure equals 420",
                      joined)


if __name__ == "__main__":
    unittest.main()
