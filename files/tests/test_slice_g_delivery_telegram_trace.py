#!/usr/bin/env python3
"""Slice G items 12-14 (16 Dec 2026 WAT): delivery fingerprint,
Telegram leg count / filename, directive trace register.

Audit findings under test, each a vacuous-ok or wrong-truth path:
12. A supplied fingerprint map with a missing current artefact, an
    empty map, or an older matching SENT hiding a newer mismatched
    SENT must not read complete.
13. Telegram codes text must not print an impossible or
    source-disagreeing booked leg count, must use the codes.json
    booked leg count when the booking file is absent, must refuse a
    date that disagrees with codes.json (wrong booking filename),
    and a send must not label one artefact family as another.
14. The directive trace gate must not pass an empty register,
    duplicate ids, an unknown status, or a check that proves
    nothing (empty needle/path, zero count, no shipped legs).
"""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
DATE = "2026-12-16"
BOARD_AT = "2026-12-16T04:00:00+00:00"
FRESH = "2026-12-16T05:00:00+00:00"
LATER = "2026-12-16T06:00:00+00:00"
GOOD = hashlib.sha256(b"board").hexdigest()
BAD = "0" * 64


def load(name):
    spec = importlib.util.spec_from_file_location(
        name + "_slice_g", os.path.join(FILES, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


ledger = load("delivery_ledger")
health = load("pipeline_health")
builder = load("build_telegram_codes_message")
gate = load("directive_trace_gate")


def entry(artifact, chat="111", when=FRESH, sha=GOOD, attempt=1,
          evidence=None):
    key = ledger.make_key(DATE, artifact, chat, attempt=attempt)
    doc = {"run_date": DATE, "artifact": artifact,
           "status": "SENT", "updated_at_utc": when,
           "content_sha256": sha, "attempts": []}
    if evidence:
        doc["evidence"] = evidence
    return key, doc


def led(*entries):
    return {"version": 1, "entries": dict(entries), "notices": []}


def full_board(codes_sha=GOOD, report_sha=GOOD, fixtures_sha=GOOD):
    return led(entry("codes_text", sha=codes_sha),
               entry("report.html", sha=report_sha),
               entry("all_fixtures", sha=fixtures_sha))


class DeliveryFingerprintTest(unittest.TestCase):
    def completeness(self, book, fingerprints):
        return ledger.delivery_completeness(
            book, DATE, board_generated_at=BOARD_AT,
            expected_channel_kinds=["telegram"],
            expected_fingerprints=fingerprints)

    def test_missing_current_artefact_is_not_vacuous_ok(self):
        # Key present, hash None: the current artefact file is
        # missing, so no SENT can match it.
        r = self.completeness(full_board(), {
            ("telegram", "codes"): None,
            ("telegram", "report"): GOOD,
            ("telegram", "all_fixtures"): GOOD})
        self.assertFalse(r["ok"], r)
        by_family = {m["family"]: m["status"] for m in r["missing"]}
        self.assertEqual(by_family.get("codes"), "FINGERPRINT_MISSING")

    def test_empty_fingerprint_map_binds_nothing_and_fails(self):
        r = self.completeness(full_board(codes_sha=None), {})
        self.assertFalse(r["ok"], r)

    def test_latest_sent_wins_over_older_matching_sent(self):
        book = led(
            entry("codes_text", sha=GOOD, when=FRESH),
            entry("codes_text", sha=BAD, when=LATER, attempt=2),
            entry("report.html"), entry("all_fixtures"))
        r = self.completeness(book, {"codes": GOOD, "report": GOOD,
                                     "all_fixtures": GOOD})
        self.assertFalse(r["ok"], r)
        by_family = {m["family"]: m["status"] for m in r["missing"]}
        self.assertEqual(by_family.get("codes"),
                         "FINGERPRINT_MISMATCH")

    def test_latest_matching_sent_clears_older_mismatch(self):
        book = led(
            entry("codes_text", sha=BAD, when=FRESH),
            entry("codes_text", sha=GOOD, when=LATER, attempt=2),
            entry("report.html"), entry("all_fixtures"))
        r = self.completeness(book, {"codes": GOOD, "report": GOOD,
                                     "all_fixtures": GOOD})
        self.assertTrue(r["ok"], r["missing"])

    def test_expected_fingerprints_name_missing_files(self):
        with tempfile.TemporaryDirectory() as td:
            wanted = health._expected_fingerprints(td, DATE)
        self.assertIn(("telegram", "codes"), wanted)
        self.assertIsNone(wanted[("telegram", "codes")])
        self.assertIsNone(wanted[("main", "report")])

    def test_main_codes_accepts_any_package_candidate(self):
        with tempfile.TemporaryDirectory() as td:
            hashes = {}
            for name in ("main_chat_fresh_board_delivery.txt",
                         "main_chat_board_delivery.txt"):
                data = name.encode()
                with open(os.path.join(td, name), "wb") as fh:
                    fh.write(data)
                hashes[name] = hashlib.sha256(data).hexdigest()
            wanted = health._expected_fingerprints(td, DATE)
            second = hashes["main_chat_board_delivery.txt"]
            book = led(
                entry("codes_text", chat="main:1", sha=second,
                      evidence="presented [presentation_id: p1]"),
                entry("report.html", chat="main:1", sha=GOOD,
                      evidence="presented [presentation_id: p1]"),
                entry("all_fixtures", chat="main:1", sha=GOOD,
                      evidence="presented [presentation_id: p1]"))
            wanted[("main", "report")] = GOOD
            wanted[("main", "all_fixtures")] = GOOD
            r = ledger.delivery_completeness(
                book, DATE, board_generated_at=BOARD_AT,
                expected_channel_kinds=["main"],
                expected_fingerprints=wanted)
        self.assertTrue(r["ok"], r["missing"])


def write_run(td, codes_date=DATE, booked=None, codes_legs=None,
              intended=3):
    run = os.path.join(td, DATE)
    os.makedirs(run)
    codes = {"date": codes_date, "codes": {"3 odds": "ABCDEF"}}
    if codes_legs is not None:
        codes["slips"] = [{"category": "three_odds",
                           "display_name": "3 odds", "code": "ABCDEF",
                           "status": "booked", "legs": codes_legs,
                           "requested_legs": intended}]
    slips = {"date": DATE, "slips": [
        {"name": "3 odds", "category": "three_odds",
         "legs": [{"eventId": "sr:match:%d" % i}
                  for i in range(intended)],
         "combined_odds": 3.1, "hit_rate": 0.5}]}
    verdicts = {"date": DATE, "verdicts": [
        {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta",
         "verdict": "SELECTION", "market": "1X2", "outcome": "Home",
         "odds": 1.6, "confidence": 77, "combined_score": 80.0}]}
    for name, doc in (("codes.json", codes), ("slips.json", slips),
                      ("verdicts.json", verdicts)):
        with open(os.path.join(run, name), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
    if booked is not None:
        doc = {"slips": {"three_odds": {
            "code": "ABCDEF", "booked": booked, "requested": intended,
            "totalOdds": 3.1}}}
        with open(os.path.join(run, "booking_%s.json" % DATE),
                  "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
    return run


class TelegramLegCountFilenameTest(unittest.TestCase):
    def test_codes_date_mismatch_refuses_wrong_booking_filename(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(td, codes_date="2026-12-15", booked=2)
            with self.assertRaises(SystemExit):
                builder.build(run, DATE)

    def test_booked_above_intended_prints_visible_anomaly(self):
        # Both sources agreeing above intended can follow a
        # backfill; print booked/intended, never hide it and
        # never block the codes delivery for the label alone.
        with tempfile.TemporaryDirectory() as td:
            run = write_run(td, booked=4, codes_legs=4, intended=3)
            text = builder.build(run, DATE)
        self.assertIn("4/3 legs", text)

    def test_booked_sources_disagreeing_refuses(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(td, booked=2, codes_legs=3)
            with self.assertRaises(SystemExit):
                builder.build(run, DATE)

    def test_stale_booking_code_refuses(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(td, booked=2)
            path = os.path.join(run, "booking_%s.json" % DATE)
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
            doc["slips"]["three_odds"]["code"] = "ZZZZZZ"
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            with self.assertRaises(SystemExit):
                builder.build(run, DATE)

    def test_codes_legs_used_when_booking_file_absent(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(td, booked=None, codes_legs=2)
            text = builder.build(run, DATE)
        self.assertIn("2/3 legs", text)

    def test_artifact_family_mismatch_refused(self):
        send = load("send_telegram")
        with self.assertRaises(send.TelegramError):
            send.validate_artifact_family(
                "report.html", "withheld.html")
        with self.assertRaises(send.TelegramError):
            send.validate_artifact_family(
                "codes_text", "feeling_lucky_message.txt")
        # Matching and unclassifiable names stay allowed.
        send.validate_artifact_family("report.html", "report.html")
        send.validate_artifact_family(
            "codes_text", "telegram_codes_message.txt")
        send.validate_artifact_family(
            "all_fixtures", "all_fixtures_%s.html" % DATE)


def directive(check, status="live", did="D-TEST"):
    return {"directives": [{"id": did, "status": status,
                            "artefact_checks": [check]}]}


class DirectiveTraceRegisterTest(unittest.TestCase):
    def test_empty_register_fails(self):
        self.assertEqual(gate.trace({"directives": []}, {})["verdict"],
                         "FAIL")
        self.assertEqual(gate.trace({}, {})["verdict"], "FAIL")

    def test_duplicate_ids_fail(self):
        check = {"kind": "artefact_present", "artefact": "board"}
        register = {"directives": [
            {"id": "D-X", "status": "live", "artefact_checks": [check]},
            {"id": "D-X", "status": "live", "artefact_checks": [check]}]}
        r = gate.trace(register, {"board": {"verdicts": [1]}})
        self.assertEqual(r["verdict"], "FAIL", r)

    def test_unknown_status_fails_not_warns(self):
        check = {"kind": "artefact_present", "artefact": "board"}
        r = gate.trace(directive(check, status="done"),
                       {"board": {"verdicts": [1]}})
        self.assertEqual(r["verdict"], "FAIL", r)

    def test_vacuous_checks_fail(self):
        cases = [
            ({"kind": "text_contains", "artefact": "r",
              "contains": ""}, {"r": "anything"}),
            ({"kind": "artefact_count_at_least", "artefact": "b",
              "count": 0}, {"b": []}),
            ({"kind": "json_path_exists", "artefact": "b",
              "path": ""}, {"b": {}}),
            ({"kind": "no_under_legs", "artefact": "s"},
             {"s": {"slips": []}}),
            ({"kind": "slip_max_legs", "artefact": "s", "max": 0},
             {"s": {"slips": [{"name": "3 odds", "legs": [{}]}]}}),
            ({"kind": "slip_leg_stamp", "artefact": "s",
              "slips": ["three_odds"]},
             {"s": {"slips": [{"name": "3 odds", "legs": []}]}}),
        ]
        for check, artefacts in cases:
            with self.subTest(check=check):
                r = gate.trace(directive(check), artefacts)
                self.assertEqual(r["verdict"], "FAIL", r)

    def test_under_outcome_forms_detected(self):
        slips = {"slips": [{"name": "3 odds", "legs": [
            {"eventId": "1", "outcome": "Under_2.5"},
            {"eventId": "2", "outcome": "under-1.5"}]}]}
        r = gate.trace(directive({"kind": "no_under_legs",
                                  "artefact": "s"}), {"s": slips})
        self.assertEqual(r["verdict"], "FAIL", r)


if __name__ == "__main__":
    unittest.main(verbosity=2)
