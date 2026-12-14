"""Batch-5 validation-count regression tests (14 Dec 2026).

Batch 5 that day had 18 fixture ids, all 18 verdicts SELECTION
(batch totals 12+18+18+18+18+17 = 101, +6 early = 107), yet the run
log printed ``ERR: count 18 != 30`` and ``SELECTION 18 / NO_BET 12``.
Merged build_batch5.py hardcoded the expected batch size (30) and
derived NO_BET by subtraction from it, inventing 12 phantom NO_BET
verdicts. The expected count must come from the actual batch id list
and the NO_BET count from the actual verdicts.

build_batch5.py runs its full analysis on import, so it cannot be
imported; the pure ``validate_batch_counts`` helper is AST-extracted
and exec'd in isolation (same pattern as test_f227_classifier).

Run (targeted):  python3 -m unittest tests.test_batch5_validation -v
from the pipeline files dir. The full suite runs via tests/run_tests.py.
"""
import ast
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
BATCH5_PATH = os.path.join(PARENT, "build_batch5.py")


def _source():
    with open(BATCH5_PATH) as f:
        return f.read()


def _validate_batch_counts():
    tree = ast.parse(_source())
    node = next(n for n in tree.body
                if isinstance(n, ast.FunctionDef)
                and n.name == "validate_batch_counts")
    ns = {}
    exec(compile(ast.Module(body=[node], type_ignores=[]),
                 "build_batch5.py", "exec"), ns)
    return ns["validate_batch_counts"]


validate_batch_counts = _validate_batch_counts()


def _verdicts(ids, verdict="SELECTION"):
    return [{"eventId": eid, "verdict": verdict} for eid in ids]


IDS_18 = ["sr:match:%d" % (70000000 + i) for i in range(18)]


class TestBatch5ValidationCount(unittest.TestCase):
    def test_18_id_batch_validates_clean(self):
        errs, n_sel, n_no_bet = validate_batch_counts(
            IDS_18, _verdicts(IDS_18))
        self.assertEqual(errs, [])
        self.assertEqual(n_sel, 18)

    def test_all_selection_no_phantom_no_bet(self):
        # The 14 Dec failure: 18 SELECTION printed as NO_BET 12.
        errs, n_sel, n_no_bet = validate_batch_counts(
            IDS_18, _verdicts(IDS_18))
        self.assertEqual((n_sel, n_no_bet), (18, 0))

    def test_no_hardcoded_30_expected_count(self):
        src = _source()
        self.assertNotIn("len(verdicts) != 30", src)
        self.assertNotIn("30 - n_sel", src)
        # Any batch size validates against its own id list, 30 included
        # only when the batch really has 30 ids.
        for size in (1, 12, 17, 18, 30, 41):
            ids = ["sr:match:%d" % (71000000 + i) for i in range(size)]
            errs, n_sel, n_no_bet = validate_batch_counts(
                ids, _verdicts(ids))
            self.assertEqual(errs, [], "size %d" % size)
            self.assertEqual((n_sel, n_no_bet), (size, 0))

    def test_missing_id_named_with_expected_vs_actual(self):
        verdicts = _verdicts(IDS_18[:-1])
        errs, n_sel, n_no_bet = validate_batch_counts(IDS_18, verdicts)
        self.assertEqual(len(errs), 1)
        self.assertIn("count 17 != expected 18", errs[0])
        self.assertIn(IDS_18[-1], errs[0])
        self.assertIn("missing ids", errs[0])

    def test_extra_id_named_with_expected_vs_actual(self):
        verdicts = _verdicts(IDS_18 + ["sr:match:79999999"])
        errs, n_sel, n_no_bet = validate_batch_counts(IDS_18, verdicts)
        count_errs = [e for e in errs if e.startswith("count ")]
        self.assertEqual(len(count_errs), 1)
        self.assertIn("count 19 != expected 18", count_errs[0])
        self.assertIn("sr:match:79999999", count_errs[0])
        self.assertIn("extra ids", count_errs[0])

    def test_no_bet_count_from_actual_verdicts(self):
        verdicts = _verdicts(IDS_18[:15]) + _verdicts(IDS_18[15:], "NO_BET")
        errs, n_sel, n_no_bet = validate_batch_counts(IDS_18, verdicts)
        self.assertEqual(errs, [])
        self.assertEqual((n_sel, n_no_bet), (15, 3))

    def test_duplicate_id_named(self):
        verdicts = _verdicts(IDS_18[:-1] + [IDS_18[0]])
        errs, _, _ = validate_batch_counts(IDS_18, verdicts)
        self.assertTrue(any(IDS_18[0] in e and "duplicate" in e
                            for e in errs), errs)

    def test_order_mismatch_named_without_index_error(self):
        # More verdicts than ids must error, never crash on IDS[i].
        verdicts = _verdicts(list(reversed(IDS_18)) + ["sr:match:79999999"])
        errs, _, _ = validate_batch_counts(IDS_18, verdicts)
        self.assertTrue(any("order mismatch" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
