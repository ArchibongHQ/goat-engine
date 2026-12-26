"""Lane 254: lane 242 review bypass probes as failing-first tests.

Each probe that passed the lane 233 checker without the proof S2
exists to demand must now refuse by name. A synthetic consumed row
passes only with producer stamp, artefact hashes and readback.
"""
import copy
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from consumption_proof import (  # noqa: E402
    check_consumption_ledger, stamp_ledger)

GEN = "2026-12-25-main-134957-470e9ec4"
HEAD = "2337c32b"
TODAY = date(2026, 12, 25)
HASH = "a" * 64
HASH2 = "b" * 64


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
            "evidence_sha256": HASH,
        },
        "artefact": {"path": "verdicts.json", "field": "xg.home",
                     "sha256": HASH, "readback_value": "1.42"},
        "board_reflection": {
            "artefact": "board.html", "field": "card.expected_goals",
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
            "before_sha256": HASH, "after_sha256": HASH2,
        },
    }
    base.update(over)
    return base


def ledger(rows, stamp=True):
    book = {"schema": "consumption-ledger-v1", "generation_id": GEN,
            "head": HEAD, "rows": rows}
    if stamp:
        book = stamp_ledger(book, producer="board_producer.py",
                            generated_from=[
                                {"path": "verdicts.json", "sha256": HASH},
                                {"path": "board.html", "sha256": HASH2}])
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


def zero_counts(**over):
    counts = {"gap": 118, "queried": 118, "answered": 48,
              "returned": 48, "preserved": 40, "parsed": 40,
              "accepted": 0, "joined": 0, "consumed": 0,
              "affected": 0, "missing": 118}
    counts.update(over)
    return counts


class Lane254RepairTest(unittest.TestCase):
    def test_synthetic_stamped_row_passes(self):
        result = check(ledger([row()]))
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["done"], ["synthetic_consumed"])

    def test_stage_status_never_done_without_claimed_done(self):
        for status in ("present", "merged", "shadow", "wired",
                       "not_done"):
            r = row(status=status)
            del r["claimed_done"]
            result = check(ledger([r]))
            self.assertFalse(result["passed"], status)
            self.assertEqual(result["done"], [], status)
            self.assertIn("status_not_done", codes(result), status)

    def test_hand_written_ledger_without_producer_stamp_refused(self):
        result = check(ledger([row()], stamp=False))
        self.assertIn("producer_stamp_missing", codes(result, ""))
        tampered = ledger([row()])
        tampered["rows"][0]["counts"]["consumed"] = 7
        tampered["rows"][0]["counts"]["missing"] = 3
        result = check(tampered)
        self.assertIn("producer_stamp_mismatch", codes(result, ""))

    def test_self_asserted_evidence_without_hashes_refused(self):
        r = row(artefact={"path": "nope.json", "field": "x"},
                board_reflection={"artefact": "nope.html",
                                  "field": "y", "value": "fake"},
                caller_trace={"entrypoint": "x.py",
                              "production_path": ["x.py"]},
                mutation_control={
                    "kind": "removal", "target": "x",
                    "expected_effect": "moves",
                    "observed_effect": "it moved, trust me",
                    "passed": True})
        got = codes(check(ledger([r])))
        self.assertIn("artefact_hash_missing", got)
        self.assertIn("board_reflection_hash_missing", got)
        self.assertIn("caller_trace_evidence_missing", got)
        self.assertIn("mutation_replay_hash_missing", got)

    def test_expired_or_forged_ruling_never_excuses_zero(self):
        for bad in (ruling(expiry="2020-01-01"),
                    ruling(decided_by="not Peter, a lane"),
                    ruling(date="whenever"),
                    ruling(date="2027-01-01"),
                    ruling(scope="everything forever")):
            r = row(status="present", claimed_done=False,
                    counts=zero_counts(), ruling=bad,
                    disclosed_sentence="Expected goals missing, "
                                       "disclosed to the reader.")
            result = check(ledger([r]))
            self.assertFalse(result["passed"], bad)
            self.assertIn("zero_consumed", codes(result), bad)

    def test_ruled_zero_row_passes_without_proof_fields(self):
        r = {"mechanism_id": "synthetic_consumed", "status": "present",
             "claimed_done": False, "generation_id": GEN, "head": HEAD,
             "unit": "team_sides", "counts": zero_counts(),
             "ruling": ruling(),
             "disclosed_sentence": "Expected goals were not consumed "
                                   "for this generation and the gap "
                                   "is printed on the board."}
        result = check(ledger([r]))
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["done"], [])
        self.assertEqual(result["ruled"], ["synthetic_consumed"])
        absent = result["ruled_absent_proof_fields"]["synthetic_consumed"]
        self.assertIn("caller_trace", absent)
        self.assertIn("board_reflection", absent)
        self.assertIn("mutation_control", absent)

    def test_denominator_equations(self):
        for counts in (zero_counts(gap=0, queried=10, missing=999),
                       zero_counts(consumed=1, joined=1, accepted=1,
                                   missing=0),
                       {**row()["counts"], "queried": 11}):
            result = check(ledger([row(counts=counts)]))
            self.assertFalse(result["passed"], counts)
        requeries = {**row()["counts"], "queried": 12, "requeries": 2}
        sourced = row(counts=requeries, requeries_source={
            "path": "verdicts.json", "field": "census.requeries",
            "sha256": HASH})
        self.assertTrue(check(ledger([sourced]))["passed"])
        no_unit = row()
        del no_unit["unit"]
        self.assertIn("unit_missing", codes(check(ledger([no_unit]))))

    def test_reflection_zero_false_and_claimed_done_type(self):
        for value in (0, False):
            r = row(board_reflection={
                "artefact": "board.html", "field": "x",
                "sha256": HASH2, "value": value})
            self.assertIn("board_reflection_null",
                          codes(check(ledger([r]))), value)
        r = row(claimed_done="false")
        self.assertIn("claimed_done_not_boolean",
                      codes(check(ledger([r]))))

    def test_expected_generation_and_head_from_caller(self):
        result = check(ledger([row()]),
                       expected_generation_id="other-generation",
                       expected_head="deadbeef")
        got = codes(result, "")
        self.assertIn("expected_generation_mismatch", got)
        self.assertIn("expected_head_mismatch", got)


if __name__ == "__main__":
    unittest.main()
