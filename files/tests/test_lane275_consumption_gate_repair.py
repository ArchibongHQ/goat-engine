"""Lane 275: lane 267 re-review probes, failing first.

The record checker must never forward a done list beside a failed
verdict, never judge without the expected generation and head pair,
and never underreport absent proof under a ruling. The gate file
verdict recomputes every hash and readback from files on disk, pins
the producer and ledger path, and refuses a forged stamp.
"""
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from consumption_proof import (  # noqa: E402
    check_consumption_ledger, main, stamp_ledger,
    verify_consumption_gate)

GEN = "2026-12-25-main-134957-470e9ec4"
HEAD = "2337c32b"
TODAY = date(2026, 12, 25)
HASH = "a" * 64
HASH2 = "b" * 64
PRODUCER = "board_producer.py"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def row(**over):
    base = {
        "mechanism_id": "synthetic_consumed",
        "status": "consumed_proven",
        "claimed_done": True,
        "generation_id": GEN,
        "head": HEAD,
        "unit": "team_sides",
        "caller_trace": {
            "entrypoint": "regenerate_board.py",
            "production_path": ["regenerate_board.py", "story_selector.py"],
            "evidence_kind": "runtime_trace",
            "evidence_artefact": "runtime_trace.json",
            "evidence_sha256": HASH,
        },
        "artefact": {"path": "verdicts.json", "field": "xg.home",
                     "sha256": HASH, "readback_value": "1.42"},
        "board_reflection": {
            "artefact": "board.json", "field": "card.expected_goals",
            "sha256": HASH2, "value": "1.42",
        },
        "counts": {
            "gap": 10, "queried": 10, "answered": 9, "returned": 9,
            "preserved": 8, "parsed": 8, "accepted": 7, "joined": 7,
            "consumed": 6, "affected": 4, "missing": 4,
        },
        "mutation_control": {
            "kind": "removal", "target": "xg.home",
            "expected_effect": "selection stamp disappears",
            "observed_effect": "selection stamp disappeared on replay",
            "passed": True,
            "replay_artefact": "mutation_replay.json",
            "replay_sha256": HASH,
            "before_artefact": "before.json",
            "before_sha256": HASH,
            "after_artefact": "after.json",
            "after_sha256": HASH2,
        },
    }
    base.update(over)
    return base


def ledger(rows, stamp=True, producer=PRODUCER):
    book = {"schema": "consumption-ledger-v1", "generation_id": GEN,
            "head": HEAD, "rows": rows}
    if stamp:
        book = stamp_ledger(book, producer=producer,
                            generated_from=[
                                {"path": "verdicts.json", "sha256": HASH},
                                {"path": "board.json", "sha256": HASH2}])
    return book


def check(book, **kw):
    kw.setdefault("_today_for_tests", TODAY)
    kw.setdefault("expected_generation_id", GEN)
    kw.setdefault("expected_head", HEAD)
    return check_consumption_ledger(book, **kw)


def codes(result, mechanism_id="synthetic_consumed"):
    return {f["code"] for f in result["failures"]
            if f["mechanism_id"] == mechanism_id}


def ruling(**over):
    base = {"mechanism_id": "synthetic_consumed",
            "decided_by": "Peter Archibong",
            "date": "2026-12-25",
            "scope": "generation %s ships with this gap disclosed" % GEN,
            "expiry": "2026-12-26"}
    base.update(over)
    return base


def zero_row(**over):
    counts = {"gap": 118, "queried": 118, "answered": 48,
              "returned": 48, "preserved": 40, "parsed": 40,
              "accepted": 0, "joined": 0, "consumed": 0,
              "affected": 0, "missing": 118}
    base = row(status="present", claimed_done=False, counts=counts,
               ruling=ruling(),
               disclosed_sentence="Expected goals were not consumed "
                                  "for this generation and the gap "
                                  "is printed on the board.")
    base.update(over)
    return base


class Lane275RecordRepairTest(unittest.TestCase):
    def test_failed_verdict_forwards_no_done_or_ruled(self):
        hand_written = check(ledger([row()], stamp=False))
        self.assertFalse(hand_written["passed"])
        self.assertEqual(hand_written["done"], [])
        self.assertEqual(hand_written["ruled"], [])
        mismatch = check(ledger([row()]),
                         expected_generation_id="other-generation")
        self.assertFalse(mismatch["passed"])
        self.assertEqual(mismatch["done"], [])
        mixed = check(ledger([row(), zero_row(
            mechanism_id="zero_gap",
            ruling=ruling(mechanism_id="zero_gap", expiry="2020-01-01"))]))
        self.assertFalse(mixed["passed"])
        self.assertEqual(mixed["done"], [])
        self.assertEqual(mixed["ruled"], [])

    def test_expected_pair_is_mandatory(self):
        for kw in ({}, {"expected_generation_id": GEN},
                   {"expected_head": HEAD},
                   {"expected_generation_id": "", "expected_head": HEAD},
                   {"expected_generation_id": GEN, "expected_head": "  "}):
            result = check_consumption_ledger(
                ledger([row()]), _today_for_tests=TODAY, **kw)
            self.assertFalse(result["passed"], kw)
            self.assertEqual(result["done"], [], kw)
            self.assertIn("expected_binding_missing", codes(result, ""), kw)

    def test_ruled_absent_fields_name_partial_junk(self):
        r = zero_row(
            caller_trace={"entrypoint": "regenerate_board.py"},
            artefact={"path": "verdicts.json"},
            board_reflection={"artefact": "board.json"},
            mutation_control={})
        result = check(ledger([r]))
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(
            result["ruled_absent_proof_fields"]["synthetic_consumed"],
            ["caller_trace", "artefact", "board_reflection",
             "mutation_control"])

    def test_ruling_scope_negation_bounded_token_and_structure(self):
        for scope in ("does NOT cover %s, everything forever" % GEN,
                      "%s-extra ships with this gap disclosed" % GEN,
                      GEN,
                      "this generation is not covered and ships anyway"):
            result = check(ledger([zero_row(ruling=ruling(scope=scope))]))
            self.assertFalse(result["passed"], scope)
            self.assertIn("zero_consumed", codes(result), scope)
        structured = ruling(
            generation_id=GEN,
            scope="this generation ships with the gap disclosed")
        result = check(ledger([zero_row(ruling=structured)]))
        self.assertTrue(result["passed"], result["failures"])
        wrong = ruling(generation_id="other-generation")
        result = check(ledger([zero_row(ruling=wrong)]))
        self.assertFalse(result["passed"])
        self.assertIn("ruling_scope_unbound", codes(result))

    def test_dates_are_full_iso_and_expiry_is_bounded(self):
        for bad in (ruling(expiry="2026-12-26garbage"),
                    ruling(date="2026-12-25garbage"),
                    ruling(expiry="9999-12-31")):
            result = check(ledger([zero_row(ruling=bad)]))
            self.assertFalse(result["passed"], bad)
            self.assertIn("zero_consumed", codes(result), bad)

    def test_empty_containers_and_path_shape_refuse(self):
        cases = (
            row(board_reflection={"artefact": "board.json", "field": "x",
                                  "sha256": HASH2, "value": []}),
            row(artefact={"path": "verdicts.json", "field": "xg.home",
                          "sha256": HASH, "readback_value": []}),
            row(artefact={"path": "verdicts.json", "field": "xg.home",
                          "sha256": HASH, "readback_value": {}}),
            row(caller_trace={"entrypoint": "regenerate_board.py",
                              "production_path": "story_selector.py",
                              "evidence_kind": "runtime_trace",
                              "evidence_sha256": HASH}),
            row(caller_trace={"entrypoint": "regenerate_board.py",
                              "production_path": [""],
                              "evidence_kind": "runtime_trace",
                              "evidence_sha256": HASH}),
        )
        for r in cases:
            result = check(ledger([r]))
            self.assertFalse(result["passed"], r)
            self.assertEqual(result["done"], [], r)

    def test_requeries_need_a_census_source(self):
        counts = {**row()["counts"], "gap": 0, "queried": 10000,
                  "answered": 0, "returned": 0, "preserved": 0,
                  "parsed": 0, "accepted": 0, "joined": 0,
                  "consumed": 0, "affected": 0, "missing": 0,
                  "requeries": 10000}
        r = row(status="present", claimed_done=False, counts=counts,
                ruling=ruling(),
                disclosed_sentence="The gap is printed on the board.")
        result = check(ledger([r]))
        self.assertFalse(result["passed"])
        self.assertIn("requeries_source_missing", codes(result))
        sourced = dict(r, requeries_source={
            "path": "verdicts.json", "field": "census.requeries",
            "sha256": HASH})
        result = check(ledger([sourced]))
        self.assertTrue(result["passed"], result["failures"])


class Lane275GateBoundaryTest(unittest.TestCase):
    def write_packet(self, folder, rows=None, producer=PRODUCER,
                     mutate_ledger=None):
        files = {
            "board_generation.json": {
                "schema": "board-generation-v1", "generation_id": GEN,
                "pass": "main", "state": "promoted"},
            "verdicts.json": {"xg": {"home": "1.42"},
                              "census": {"requeries": 2}},
            "board.json": {"card": {"expected_goals": "1.42"}},
            # Lane 300: trace evidence names entrypoint and path,
            # replay records follow the replay content schema, and
            # before and after artefacts carry the target field.
            "runtime_trace.json": {
                "entrypoint": "regenerate_board.py",
                "production_path": ["regenerate_board.py",
                                    "story_selector.py"],
                "called": ["story_selector.py"]},
            "mutation_replay.json": {
                "mechanism_id": "synthetic_consumed",
                "kind": "removal", "target": "xg.home",
                "passed": True, "before_value": "1.42",
                "after_value": "absent"},
            "before.json": {"xg": {"home": "1.42"}},
            "after.json": {"xg": {"home": "absent"}},
        }
        raw = {}
        for name, doc in files.items():
            raw[name] = (json.dumps(doc, sort_keys=True) + "\n").encode()
            with open(os.path.join(folder, name), "wb") as handle:
                handle.write(raw[name])
        r = row()
        r["caller_trace"]["evidence_sha256"] = sha(raw["runtime_trace.json"])
        r["artefact"]["sha256"] = sha(raw["verdicts.json"])
        r["board_reflection"]["sha256"] = sha(raw["board.json"])
        control = r["mutation_control"]
        control["replay_sha256"] = sha(raw["mutation_replay.json"])
        control["before_sha256"] = sha(raw["before.json"])
        control["after_sha256"] = sha(raw["after.json"])
        book = {"schema": "consumption-ledger-v1",
                "generation_id": GEN, "head": HEAD,
                "rows": rows if rows is not None else [r]}
        book = stamp_ledger(book, producer=producer, generated_from=[
            {"path": "verdicts.json", "sha256": sha(raw["verdicts.json"])},
            {"path": "board.json", "sha256": sha(raw["board.json"])}])
        if mutate_ledger is not None:
            book = mutate_ledger(book, raw)
        with open(os.path.join(folder, "consumption_ledger.json"),
                  "w", encoding="utf-8") as handle:
            json.dump(book, handle, sort_keys=True)
        return book

    def gate(self, folder, **kw):
        kw.setdefault("_today_for_tests", TODAY)
        return verify_consumption_gate(
            folder, expected_generation_id=GEN, expected_head=HEAD,
            expected_producer=PRODUCER, **kw)

    def test_synthetic_fresh_held_packet_passes_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            self.write_packet(folder)
            result = self.gate(folder)
            self.assertTrue(result["passed"], result["failures"])
            self.assertEqual(result["done"], ["synthetic_consumed"])
            self.assertTrue(result["ledger_sha256"])
            self.assertEqual(
                os.path.basename(result["ledger_path"]),
                "consumption_ledger.json")

    def test_forged_stamp_invented_hashes_refuse_at_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            def forge(book, raw):
                book["rows"][0]["artefact"]["path"] = "nope.json"
                book["rows"][0]["artefact"]["sha256"] = "9" * 64
                book["rows"][0]["board_reflection"]["artefact"] = "nope.html"
                book["rows"][0]["board_reflection"]["sha256"] = "8" * 64
                return stamp_ledger(
                    {k: v for k, v in book.items()
                     if k != "producer_stamp"},
                    producer=PRODUCER,
                    generated_from=[{"path": "frozen.json",
                                     "sha256": "9" * 64}])
            self.write_packet(folder, mutate_ledger=forge)
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            self.assertEqual(result["done"], [])
            got = {f["code"] for f in result["failures"]}
            self.assertTrue(
                {"gate_hash_mismatch", "gate_file_missing"} & got, got)

    def test_gate_pins_producer_ledger_path_and_expected_pair(self):
        with tempfile.TemporaryDirectory() as folder:
            self.write_packet(folder, producer="someone_else.py")
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            self.assertIn("producer_identity_mismatch",
                          {f["code"] for f in result["failures"]})
        with tempfile.TemporaryDirectory() as folder:
            self.write_packet(folder)
            os.rename(os.path.join(folder, "consumption_ledger.json"),
                      os.path.join(folder, "elsewhere.json"))
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            self.assertIn("gate_ledger_missing",
                          {f["code"] for f in result["failures"]})
            result = verify_consumption_gate(
                folder, expected_generation_id=None, expected_head=None,
                expected_producer=PRODUCER, _today_for_tests=TODAY)
            self.assertFalse(result["passed"])
            self.assertIn("expected_binding_missing",
                          {f["code"] for f in result["failures"]})

    def test_shadow_expired_and_today_zero_refuse_at_gate(self):
        shadow = row(status="shadow")
        expired = zero_row(ruling=ruling(expiry="2020-01-01"))
        today_zero = zero_row()
        del today_zero["ruling"]
        for rows in ([shadow], [expired], [today_zero]):
            with tempfile.TemporaryDirectory() as folder:
                self.write_packet(folder, rows=rows)
                result = self.gate(folder)
                self.assertFalse(result["passed"], rows)
                self.assertEqual(result["done"], [], rows)

    def test_gate_extracts_readback_reflection_and_requeries(self):
        with tempfile.TemporaryDirectory() as folder:
            def lie(book, raw):
                book["rows"][0]["artefact"]["readback_value"] = "9.99"
                book["rows"][0]["board_reflection"]["value"] = "9.99"
                counts = dict(book["rows"][0]["counts"], queried=12,
                              requeries=2)
                book["rows"][0]["counts"] = counts
                book["rows"][0]["requeries_source"] = {
                    "path": "verdicts.json", "field": "census.requeries",
                    "sha256": sha(raw["verdicts.json"])}
                return stamp_ledger(
                    {k: v for k, v in book.items()
                     if k != "producer_stamp"},
                    producer=PRODUCER,
                    generated_from=book["producer_stamp"]["generated_from"])
            self.write_packet(folder, mutate_ledger=lie)
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            got = {f["code"] for f in result["failures"]}
            self.assertIn("gate_readback_mismatch", got)
            self.assertIn("gate_reflection_mismatch", got)

    def test_ruled_packet_passes_gate_disclosed_never_done(self):
        with tempfile.TemporaryDirectory() as folder:
            r = zero_row()
            for field in ("caller_trace", "artefact",
                          "board_reflection", "mutation_control"):
                del r[field]
            self.write_packet(folder, rows=[r])
            result = self.gate(folder)
            self.assertTrue(result["passed"], result["failures"])
            self.assertEqual(result["done"], [])
            self.assertEqual(result["ruled"], ["synthetic_consumed"])
            self.assertEqual(
                result["ruled_absent_proof_fields"]["synthetic_consumed"],
                ["caller_trace", "artefact", "board_reflection",
                 "mutation_control"])

    def test_four_today_shapes_refuse_at_gate_by_name(self):
        def counts(gap, consumed=0):
            return {"gap": gap, "queried": gap, "answered": 0,
                    "returned": 0, "preserved": 0, "parsed": 0,
                    "accepted": 0, "joined": 0, "consumed": consumed,
                    "affected": 0, "missing": gap - consumed}
        shapes = (
            ("google_expected_goals", "present", counts(118),
             "zero_consumed"),
            ("endpoint_families", "present", counts(12),
             "zero_consumed"),
            ("oracle_views", "shadow", counts(10), "status_not_done"),
            ("three_odds_lawful_pool", "wired", counts(4),
             "board_reflection_null"),
        )
        for mechanism, status, row_counts, code in shapes:
            r = {"mechanism_id": mechanism, "status": status,
                 "claimed_done": False, "generation_id": GEN,
                 "head": HEAD, "unit": "fixtures",
                 "counts": row_counts,
                 "board_reflection": {
                     "artefact": "board.json",
                     "field": "manifest.three_odds", "value": None}}
            with tempfile.TemporaryDirectory() as folder:
                self.write_packet(folder, rows=[r])
                result = self.gate(folder)
                self.assertFalse(result["passed"], mechanism)
                self.assertEqual(result["done"], [], mechanism)
                self.assertIn(code, codes(result, mechanism), mechanism)

    def test_gate_paths_stay_inside_run_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            def escape(book, raw):
                book["rows"][0]["artefact"]["path"] = "../outside.json"
                return stamp_ledger(
                    {k: v for k, v in book.items()
                     if k != "producer_stamp"},
                    producer=PRODUCER,
                    generated_from=book["producer_stamp"]["generated_from"])
            self.write_packet(folder, mutate_ledger=escape)
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            self.assertIn("gate_path_outside_run_folder",
                          {f["code"] for f in result["failures"]})

    def test_gate_requeries_value_comes_from_census_field(self):
        with tempfile.TemporaryDirectory() as folder:
            def inflate(book, raw):
                book["rows"][0]["counts"] = dict(
                    book["rows"][0]["counts"], queried=13, requeries=3)
                book["rows"][0]["requeries_source"] = {
                    "path": "verdicts.json", "field": "census.requeries",
                    "sha256": sha(raw["verdicts.json"])}
                return stamp_ledger(
                    {k: v for k, v in book.items()
                     if k != "producer_stamp"},
                    producer=PRODUCER,
                    generated_from=book["producer_stamp"]["generated_from"])
            self.write_packet(folder, mutate_ledger=inflate)
            result = self.gate(folder)
            self.assertFalse(result["passed"])
            self.assertIn("gate_requeries_mismatch",
                          {f["code"] for f in result["failures"]})


    def test_cli_requires_gate_arguments(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["consumption_proof.py", "ledger.json"]), 2)
        with tempfile.TemporaryDirectory() as folder:
            self.write_packet(folder)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["consumption_proof.py", folder, GEN, HEAD,
                             PRODUCER])
            self.assertEqual(code, 0, out.getvalue())
            self.assertIn("Consumption gate passed", out.getvalue())


if __name__ == "__main__":
    unittest.main()
