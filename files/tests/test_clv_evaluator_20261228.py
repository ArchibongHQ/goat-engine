"""Slice R3 evaluator tests (lane 5007). Producer tables are built with
the producer modules only to prove agreement; the evaluator itself
imports neither producer module and takes no producer input."""
import copy
import hashlib
import inspect
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import clv_booked_legs
import clv_era_recompute
import clv_evaluator

STAMP = {("field%d" % i): "v%d" % i for i in range(8)}


def closing(event, odds, **extra):
    row = {"eventId": event, "market": "1X2", "specifier": "",
           "outcome": "home", "odds": odds, "usable": True,
           "retrieved_at": "2026-12-10T10:00:00Z",
           "kickoff_utc": "2026-12-10T15:00:00Z",
           "outcome_set_complete": True}
    row.update(extra)
    return row


def pick(event, odds):
    return {"eventId": event, "market": "1X2", "specifier": "",
            "outcome": "home", "odds": odds}


DAYS = {
    "2026-12-10": ([pick("e1", 2.2), pick("e2", 1.8), pick("e3", 3.0)],
                   [closing("e1", 2.0), closing("e2", 1.9)]),
    "2026-12-11": ([pick("e4", 2.5)],
                   [closing("e4", 2.5, usable=False,
                            unusable_reason="stale")]),
}
RECORDED = {"2026-12-10": {"mean_log": round(
    (math.log(2.2 / 2.0) + math.log(1.8 / 1.9)) / 2, 4),
    "n_with_closing": 2, "denominator": 3, "decimals": 4}}
BOOKED = {"2026-12-10": (
    [{"eventId": "e1", "market": "1X2", "specifier": "",
      "outcome": "home", "booked": True, "reload_odds": 2.2},
     {"eventId": "e1", "market": "1X2", "specifier": "",
      "outcome": "home", "booked": True, "reload_odds": 2.2},
     {"eventId": "e9", "market": "1X2", "specifier": "",
      "outcome": "home", "booked": False, "reload_odds": 2.0}],
    [closing("e1", 2.0)])}


def producer_tables(era="A"):
    tables = clv_era_recompute.recompute_era(DAYS, era, STAMP, RECORDED)
    tables["booked_legs"] = {
        date: clv_booked_legs.recompute_booked_legs(legs, rows, STAMP)
        for date, (legs, rows) in BOOKED.items()}
    return tables


class EvaluatorTest(unittest.TestCase):
    def evaluate(self, era="A"):
        return clv_evaluator.evaluate(DAYS, era, STAMP, RECORDED, BOOKED)

    def test_agrees_with_honest_producer_tables(self):
        verdict = clv_evaluator.compare_tables(
            self.evaluate(), producer_tables())
        self.assertEqual(verdict["status"], "agree")
        self.assertEqual(verdict["cells_disagreed"], 0)
        self.assertGreater(verdict["cells_compared"], 20)
        self.assertEqual(verdict["cells_agreed"],
                         verdict["cells_compared"])

    def test_tampered_cell_disagrees_by_path(self):
        producer = producer_tables()
        producer["per_day"]["2026-12-10"]["mean_log"] += 0.01
        verdict = clv_evaluator.compare_tables(self.evaluate(), producer)
        self.assertEqual(verdict["status"], "disagree")
        paths = [d["path"] for d in verdict["disagreements"]]
        self.assertIn("per_day.2026-12-10.mean_log", paths)

    def test_producer_summary_cannot_change_verdict(self):
        producer = producer_tables()
        producer["summary"] = "all agreed, trust me"
        verdict = clv_evaluator.compare_tables(self.evaluate(), producer)
        self.assertEqual(verdict["status"], "agree")

    def test_era_b_pooled_key_disagrees_as_extra(self):
        producer = producer_tables("B")
        producer["pooled"] = {"mean_log": 0.5}
        verdict = clv_evaluator.compare_tables(
            self.evaluate("B"), producer)
        self.assertEqual(verdict["status"], "disagree")
        self.assertTrue(any(d["path"].startswith("pooled")
                            for d in verdict["disagreements"]))

    def test_missing_cell_and_bool_int_disagree(self):
        producer = producer_tables()
        del producer["per_day"]["2026-12-11"]["median_log"]
        producer["per_day"]["2026-12-10"]["coverage"]["consumed"] = True
        verdict = clv_evaluator.compare_tables(self.evaluate(), producer)
        self.assertEqual(verdict["status"], "disagree")
        self.assertEqual(verdict["cells_disagreed"], 2)

    def test_hash_table_match_mismatch_missing(self):
        contents = {"a.json": b"{}", "b.json.gz": b"bytes"}
        expected = {name: hashlib.sha256(data).hexdigest()
                    for name, data in contents.items()}
        ok = clv_evaluator.check_hash_table(expected, contents)
        self.assertEqual(ok["status"], "match")
        bad = dict(contents, **{"a.json": b"{ }"})
        verdict = clv_evaluator.check_hash_table(expected, bad)
        self.assertEqual(verdict["status"], "stop")
        self.assertEqual(verdict["mismatched"], ["a.json"])
        verdict = clv_evaluator.check_hash_table(expected, {})
        self.assertEqual(verdict["status"], "stop")
        self.assertEqual(sorted(verdict["missing"]),
                         ["a.json", "b.json.gz"])

    def test_producer_unread_by_construction(self):
        source = inspect.getsource(clv_evaluator)
        self.assertNotIn("clv_era_recompute", source)
        self.assertNotIn("clv_booked_legs", source)
        params = inspect.signature(clv_evaluator.evaluate).parameters
        self.assertFalse(any("producer" in name for name in params))

    def test_denominators_separate_and_sums_hold(self):
        result = self.evaluate()
        day = result["per_day"]["2026-12-10"]
        self.assertEqual(sum(day["dispositions"].values()), 3)
        booked = result["booked_legs"]["2026-12-10"]
        self.assertEqual(sum(booked["dispositions"].values()), 1)
        self.assertEqual(booked["duplicate_legs_counted_once"], 1)
        self.assertEqual(booked["unbooked_rows_named"], 1)
        self.assertIn("pooled", result)
        self.assertNotIn("pooled", self.evaluate("B"))

    def test_dotted_keys_do_not_false_agree(self):
        # Lane 5015 blocker: a nested table and a flat table whose
        # keys carry dots are different tables and must disagree,
        # even when every value matches under the joined path.
        verdict = clv_evaluator.compare_tables(
            {"a": {"b": 1, "c": 2}}, {"a.b": 1, "a.c": 2})
        self.assertEqual(verdict["status"], "disagree")
        self.assertEqual(verdict["cells_compared"], 4)
        self.assertEqual(verdict["cells_agreed"], 0)
        # Same root: an integer key is not its string spelling.
        verdict = clv_evaluator.compare_tables(
            {"a": {1: "x"}}, {"a": {"1": "x"}})
        self.assertEqual(verdict["status"], "disagree")
        # Honest dotted keys on both sides still agree.
        verdict = clv_evaluator.compare_tables(
            {"a.b": 1}, {"a.b": 1})
        self.assertEqual(verdict["status"], "agree")

    def test_huge_numbers_disagree_without_crash(self):
        # Lane 5043 blocker 1: a huge integer cell against a float
        # crashed compare_tables with OverflowError, both directions,
        # so a tampered producer table produced no verdict at all.
        huge = 10 ** 400
        for mine, theirs in (({"a": 1.0}, {"a": huge}),
                             ({"a": huge}, {"a": 1.0}),
                             ({"a": huge}, {"a": -huge})):
            verdict = clv_evaluator.compare_tables(mine, theirs)
            self.assertEqual(verdict["status"], "disagree")
        # Same root in evaluate: huge integer odds count unusable
        # by name instead of crashing the conversion.
        days = {"2026-12-10": ([pick("e1", huge)],
                               [closing("e1", 2.0)])}
        result = clv_evaluator.evaluate(days, "B", STAMP)
        day = result["per_day"]["2026-12-10"]
        self.assertEqual(day["dispositions"]["closing_unusable"], 1)
        self.assertEqual(day["unusable_reasons"]["odds_not_lawful"], 1)

    def test_recorded_decimals_and_counts_validated(self):
        # Lane 5043 blocker 1: unvalidated decimals widened the
        # reconciliation tolerance until a wrong mean matched, and
        # boolean counts matched a count of 1.
        days = {"2026-12-10": ([pick("e1", 2.2)],
                               [closing("e1", 2.0)])}
        honest = {"mean_log": round(math.log(2.2 / 2.0), 4),
                  "n_with_closing": 1, "denominator": 1, "decimals": 4}
        result = clv_evaluator.evaluate(
            days, "B", STAMP, {"2026-12-10": honest})
        self.assertEqual(
            result["per_day"]["2026-12-10"]["reconciliation"]["status"],
            "match")
        for recorded in (
                dict(honest, mean_log=99.0, decimals=-3),
                dict(honest, mean_log=honest["mean_log"] + 0.04,
                     decimals=True),
                dict(honest, decimals="4"),
                dict(honest, decimals=-(10 ** 6)),
                dict(honest, decimals=10 ** 6),
                dict(honest, n_with_closing=True),
                dict(honest, denominator=True),
                dict(honest, mean_log=10 ** 400)):
            result = clv_evaluator.evaluate(
                days, "B", STAMP, {"2026-12-10": recorded})
            self.assertEqual(
                result["per_day"]["2026-12-10"]["reconciliation"]
                ["status"], "finding", recorded)

    def test_hash_gate_malformed_contents_stop(self):
        # Lane 5043 blocker 2: contents as text or None raised
        # TypeError instead of the promised stop finding.
        expected = {"a.json": hashlib.sha256(b"{}").hexdigest()}
        for contents in ({"a.json": "{}"}, {"a.json": None},
                         {"a.json": 123}):
            verdict = clv_evaluator.check_hash_table(expected, contents)
            self.assertEqual(verdict["status"], "stop")
            self.assertEqual(verdict["mismatched"], ["a.json"])
        verdict = clv_evaluator.check_hash_table(expected, None)
        self.assertEqual(verdict["status"], "stop")
        self.assertEqual(verdict["missing"], ["a.json"])
        verdict = clv_evaluator.check_hash_table(None, {"a.json": b"{}"})
        self.assertEqual(verdict["status"], "stop")
        # Honest bytes-like contents still match.
        verdict = clv_evaluator.check_hash_table(
            expected, {"a.json": bytearray(b"{}")})
        self.assertEqual(verdict["status"], "match")

    def test_display_path_bounded_and_sanitised(self):
        # Lane 5043 blocker 3: the disagreement path echoed a
        # recorded key unbounded and raw, a log injection shape.
        verdict = clv_evaluator.compare_tables(
            {"a": 1}, {"x" * 100000: 1})
        path = [d["path"] for d in verdict["disagreements"]
                if d["kind"] == "extra"][0]
        self.assertLessEqual(len(path), 160)
        verdict = clv_evaluator.compare_tables(
            {"a": 1}, {"a\nb\rc\x00d": 1})
        path = [d["path"] for d in verdict["disagreements"]
                if d["kind"] == "extra"][0]
        self.assertNotIn("\n", path)
        self.assertNotIn("\r", path)
        self.assertNotIn("\x00", path)
        # Honest short paths read exactly as before.
        verdict = clv_evaluator.compare_tables(
            {"per_day": {"2026-12-10": {"mean_log": 1.0}}},
            {"per_day": {"2026-12-10": {"mean_log": 2.0}}})
        self.assertEqual(verdict["disagreements"][0]["path"],
                         "per_day.2026-12-10.mean_log")

    def test_hostile_producer_shapes_do_not_crash(self):
        for hostile in (None, [], "x", {"per_day": []},
                        {"a": {"b": {"c": 1}}}):
            verdict = clv_evaluator.compare_tables(
                self.evaluate(), hostile)
            self.assertEqual(verdict["status"], "disagree")
        deep = current = {}
        for _ in range(50):
            current["x"] = {}
            current = current["x"]
        with self.assertRaises(ValueError):
            clv_evaluator.compare_tables(self.evaluate(), deep)


if __name__ == "__main__":
    unittest.main()
