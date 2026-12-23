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

    def test_withheld_notice_is_channel_fixtures_fingerprint(self):
        # 23 Dec 2026: the all-fixtures file passed its checks but
        # was over the WhatsApp and Telegram document limits, so
        # the size withheld notice was the delivery on those
        # channels while the full file stayed on disk. The sender
        # auto-detects the notice when it exists, so the checker
        # must expect the notice hash there, not the file hash.
        # Main chat still binds the full file first, matching the
        # presentation recorder.
        with tempfile.TemporaryDirectory() as td:
            hashes = {}
            for name, data in (
                    (f"all_fixtures_{DATE}.html", b"full file"),
                    (f"all_fixtures_withheld_{DATE}.txt", b"notice")):
                with open(os.path.join(td, name), "wb") as fh:
                    fh.write(data)
                hashes[name] = hashlib.sha256(data).hexdigest()
            wanted = health._expected_fingerprints(td, DATE)
        notice = hashes[f"all_fixtures_withheld_{DATE}.txt"]
        full = hashes[f"all_fixtures_{DATE}.html"]
        self.assertEqual(wanted[("whatsapp", "all_fixtures")], notice)
        self.assertEqual(wanted[("telegram", "all_fixtures")], notice)
        self.assertEqual(wanted[("main", "all_fixtures")], full)

    def test_latest_sent_uses_absolute_time_and_attempt(self):
        # A mismatched re-send later in absolute time but with a
        # smaller local-time string must not hide behind the older
        # matching send; same-timestamp ties break by attempt.
        book = led(
            entry("codes_text", sha=GOOD,
                  when="2026-12-16T05:00:00+00:00"),
            entry("codes_text", sha=BAD,
                  when="2026-12-16T04:30:00-01:00", attempt=2),
            entry("report.html"), entry("all_fixtures"))
        r = self.completeness(book, {"codes": GOOD, "report": GOOD,
                                     "all_fixtures": GOOD})
        self.assertFalse(r["ok"], r)
        book = led(
            entry("codes_text", sha=GOOD, when=FRESH, attempt=2),
            entry("codes_text", sha=BAD, when=FRESH, attempt=10),
            entry("report.html"), entry("all_fixtures"))
        r = self.completeness(book, {"codes": GOOD, "report": GOOD,
                                     "all_fixtures": GOOD})
        self.assertFalse(r["ok"], r)

    def test_withheld_notice_does_not_hide_fingerprint_mismatch(self):
        book = led(entry("withheld.html", sha=BAD),
                   entry("codes_text", sha=BAD))
        r = ledger.delivery_completeness(
            book, DATE, expected_fingerprints={"codes": GOOD})
        self.assertFalse(r["ok"], r)

    def test_main_codes_binds_first_package_candidate_only(self):
        with tempfile.TemporaryDirectory() as td:
            hashes = {}
            for name in ("main_chat_fresh_board_delivery.txt",
                         "main_chat_board_delivery.txt"):
                data = name.encode()
                with open(os.path.join(td, name), "wb") as fh:
                    fh.write(data)
                hashes[name] = hashlib.sha256(data).hexdigest()
            wanted = health._expected_fingerprints(td, DATE)
            # The fresh package exists, so the stale package hash
            # must not satisfy codes: one canonical candidate.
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
        self.assertFalse(r["ok"], r["missing"])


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
        self.assertIn(
            "3 odds - 4 of 3 intended legs - 3.10 odds\n"
            "SportyBet code: ABCDEF - Load: "
            "https://www.sportybet.com/ng/?shareCode=ABCDEF", text)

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
        self.assertIn(
            "3 odds - 2 of 3 intended legs - 3.10 odds\n"
            "SportyBet code: ABCDEF - Load: "
            "https://www.sportybet.com/ng/?shareCode=ABCDEF", text)

    def test_stale_artefact_dates_refuse(self):
        for fname, mutate in (
                ("slips.json", lambda d: d.update(date="2026-12-15")),
                ("verdicts.json",
                 lambda d: d.update(date="2026-12-15"))):
            with tempfile.TemporaryDirectory() as td:
                run = write_run(td, booked=2, codes_legs=2)
                path = os.path.join(run, fname)
                with open(path, encoding="utf-8") as fh:
                    doc = json.load(fh)
                mutate(doc)
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(doc, fh)
                with self.assertRaises(SystemExit, msg=fname):
                    builder.build(run, DATE)
        with tempfile.TemporaryDirectory() as td:
            run = write_run(td, booked=2, codes_legs=2)
            path = os.path.join(run, "booking_%s.json" % DATE)
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
            doc["date"] = "2026-12-15"
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            with self.assertRaises(SystemExit):
                builder.build(run, DATE)

    def test_impossible_booked_leg_counts_refuse(self):
        for legs in (0, 51):
            with tempfile.TemporaryDirectory() as td:
                run = write_run(td, booked=legs, codes_legs=legs)
                with self.assertRaises(SystemExit, msg=str(legs)):
                    builder.build(run, DATE)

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
        # A known board label over an unclassifiable or differently
        # classified file refuses; display names classify.
        with self.assertRaises(send.TelegramError):
            send.validate_artifact_family(
                "report.html", "telegram_codes_message.txt")
        with self.assertRaises(send.TelegramError):
            send.validate_artifact_family("codes_text", "notes.txt")
        with self.assertRaises(send.TelegramError):
            send.validate_artifact_family("correction", "report.html")
        send.validate_artifact_family(
            "all_fixtures",
            "G.O.A.T. All Fixtures - Wednesday - 16-12-2026.html")
        send.validate_artifact_family(
            "report.html",
            "G.O.A.T. Punter Report - Wednesday - 16-12-2026.html")


def directive(check, status="live", did="D-TEST"):
    return {"directives": [{"id": did, "status": status,
                            "directive": "test directive",
                            "artefact_checks": [check]}]}


class DirectiveTraceRegisterTest(unittest.TestCase):
    def test_empty_register_fails(self):
        self.assertEqual(gate.trace({"directives": []}, {})["verdict"],
                         "FAIL")
        self.assertEqual(gate.trace({}, {})["verdict"], "FAIL")

    def test_duplicate_ids_fail(self):
        check = {"kind": "artefact_present", "artefact": "board"}
        register = {"directives": [
            {"id": "D-X", "status": "live", "directive": "x",
             "artefact_checks": [check]},
            {"id": "D-X", "status": "live", "directive": "x",
             "artefact_checks": [check]}]}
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

    def test_malformed_register_entries_fail_not_crash(self):
        check = {"kind": "artefact_present", "artefact": "board"}
        registers = [
            {"directives": [{"status": "live",
                             "directive": "x",
                             "artefact_checks": [check]}]},
            {"directives": [{"id": "D-X", "directive": "x",
                             "artefact_checks": [check]}]},
            {"directives": [{"id": "D-X", "status": "live",
                             "artefact_checks": [check]}]},
            {"directives": [{"id": "D-X", "status": "live",
                             "directive": "x",
                             "artefact_checks": ["x"]}]},
            {"directives": [{"id": "D-X", "status": "live",
                             "directive": "x",
                             "artefact_checks": "x"}]},
            {"directives": [{"id": "D-X", "status": "live",
                             "directive": "x",
                             "artefact_checks": [
                                 {"kind": "artefact_present"}]}]},
        ]
        for register in registers:
            with self.subTest(register=register):
                r = gate.trace(register, {"board": {"x": 1}})
                self.assertEqual(r["verdict"], "FAIL", r)

    def test_more_vacuous_checks_fail(self):
        cases = [
            ({"kind": "text_contains", "artefact": "r",
              "contains": " "}, {"r": "a b"}),
            ({"kind": "json_path_sha256", "artefact": "b",
              "path": "a.sha"}, {"b": {"a": {"sha": None}}}),
            ({"kind": "json_path_sha256", "artefact": "b",
              "path": "a.sha"}, {"b": {"a": {"sha": "xyz"}}}),
            ({"kind": "json_path_equals", "artefact": "b",
              "path": "ok"}, {"b": {"ok": None}}),
            ({"kind": "artefact_count_at_least", "artefact": "b",
              "count": 1}, {"b": {"verdicts": "nope", "x": 1}}),
            ({"kind": "artefact_count_at_least", "artefact": "b",
              "count": True}, {"b": [1]}),
            ({"kind": "slip_priority_audit", "artefact": "s",
              "pool_artefact": "pool"},
             {"s": {"slips": []}}),
            ({"kind": "slip_priority_audit", "artefact": "s",
              "pool_artefact": "pool"},
             {"s": {"slips": []}, "pool": []}),
            ({"kind": "board_verdicts_sound", "artefact": "b"},
             {"b": {"verdicts": [{"eventId": "1",
                                  "verdict": "SELECTION"},
                                 {"eventId": "1",
                                  "verdict": "NO_BET"}]}}),
        ]
        for check, artefacts in cases:
            with self.subTest(check=check):
                reg = {"directives": [{
                    "id": "D-X", "status": "live", "directive": "x",
                    "artefact_checks": [check]}]}
                r = gate.trace(reg, artefacts)
                self.assertEqual(r["verdict"], "FAIL", r)

    def test_under_market_forms_detected(self):
        slips = {"slips": [{"name": "3 odds", "legs": [
            {"eventId": "1", "market": "Both Halves Under 1.5",
             "outcome": "Yes"},
            {"eventId": "2", "market": "GG/NG", "outcome": "No"}]}]}
        reg = {"directives": [{
            "id": "D-X", "status": "live", "directive": "x",
            "artefact_checks": [{"kind": "no_under_legs",
                                 "artefact": "s"}]}]}
        self.assertEqual(gate.trace(reg, {"s": slips})["verdict"],
                         "FAIL")

    def test_register_entries_are_strengthened(self):
        with open(os.path.join(FILES, "directive_trace_register.json"),
                  encoding="utf-8") as fh:
            register = json.load(fh)
        by_id = {d["id"]: d for d in register["directives"]}
        checklist = by_id["D-CHECKLIST-WITHHOLD-2026-12-15"]
        kinds = {(c["kind"], c.get("path"))
                 for c in checklist["artefact_checks"]}
        self.assertIn(("json_path_sha256",
                       "board_fingerprint.verdicts.sha256"), kinds)
        self.assertIn(("json_path_sha256",
                       "board_fingerprint.slips.sha256"), kinds)
        writing = by_id["D-WRITING-SCAN"]["artefact_checks"][0]
        self.assertEqual(writing["contains"],
                         "writing-scan: prose clean")
        every = by_id["D-EVERY-FIXTURE-ANALYSED"]["artefact_checks"]
        self.assertIn("board_verdicts_sound",
                      {c["kind"] for c in every})

    def test_under_outcome_forms_detected(self):
        slips = {"slips": [{"name": "3 odds", "legs": [
            {"eventId": "1", "outcome": "Under_2.5"},
            {"eventId": "2", "outcome": "under-1.5"}]}]}
        r = gate.trace(directive({"kind": "no_under_legs",
                                  "artefact": "s"}), {"s": slips})
        self.assertEqual(r["verdict"], "FAIL", r)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class PostDeliveryAuditTest(unittest.TestCase):
    def test_missing_artefacts_fail_by_name_and_write_audit(self):
        audit_mod = load("post_delivery_audit")
        with tempfile.TemporaryDirectory() as td:
            run = os.path.join(td, DATE)
            os.makedirs(run)
            # A stale completeness file in the run folder must
            # never be read as proof.
            with open(os.path.join(run, "delivery_completeness.json"),
                      "w", encoding="utf-8") as fh:
                json.dump({"ok": True, "missing": []}, fh)
            doc = audit_mod.audit(
                run, DATE,
                ledger_path=os.path.join(td, "no_ledger.json"),
                repo_root=td)
            self.assertEqual(doc["verdict"], "FAIL", doc)
            self.assertFalse(
                doc["artefacts_present"]["delivery_completeness"])
            self.assertFalse(doc["artefacts_present"]["pool"])
            codes = {f["code"] for f in doc["findings"]}
            self.assertIn("artefact_missing", codes)
            rc = audit_mod.main([
                "--run-dir", run, "--date", DATE,
                "--ledger", os.path.join(td, "no_ledger.json"),
                "--repo-root", td])
            self.assertEqual(rc, 1)
            with open(os.path.join(run, "post_delivery_audit.json"),
                      encoding="utf-8") as fh:
                written = json.load(fh)
            self.assertEqual(written["verdict"], "FAIL")
            self.assertEqual(written["date"], DATE)
