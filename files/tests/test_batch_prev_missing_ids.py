#!/usr/bin/env python3
"""Regression: batch drivers must not KeyError on a fixture id missing
from the baked preview table (PREV / PV).

14 Dec 2026 step-5 reanalysis: analyse_batch1-4 carried 5/6 Dec PREV
entries and indexed them directly (``PREV[eid]`` at four sites each:
build_model data score, news_for, NO_BET previews_found, rationale).
The 14 Dec fixture ids were absent, so the first such fixture raised
KeyError and killed the whole batch; the run copies were patched by
injecting a fresh PREV override, leaving live/repo untouched.
build_batch5 and analyze_batch6 already defaulted via ``.get``.

The permanent fix is an honest no-preview record, matching the
existing doctrine: previews_found=0 recorded on the verdict, news=50
(the neutral "none" component), preview-dependent facts recorded as
"Not publicly available" -- never invented, and the fixture is never
dropped silently (it stays in coverage with count 0).

Drivers execute on import, so these tests extract only the preview
table / helper nodes via AST and exec those, plus source checks that
no direct ``PREV[...]`` indexing survives.
"""
import ast
import os
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BATCHES_1_4 = ["analyse_batch1.py", "analyse_batch2.py",
               "analyse_batch3.py", "analyse_batch4.py"]
MISSING_ID = "sr:match:99999999"  # not a baked preview id in any driver


def _tree(name):
    with open(os.path.join(FILES, name)) as f:
        src = f.read()
    return src, ast.parse(src)


def _exec_nodes(name, wanted_assigns, wanted_funcs=()):
    """Exec only the named top-level assignments / function defs."""
    _, tree = _tree(name)
    nodes = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id in wanted_assigns
                for t in node.targets):
            nodes.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in wanted_funcs:
            nodes.append(node)
    found = set()
    for node in nodes:
        if isinstance(node, ast.Assign):
            found.update(t.id for t in node.targets
                         if isinstance(t, ast.Name))
        else:
            found.add(node.name)
    missing = (set(wanted_assigns) | set(wanted_funcs)) - found
    if missing:
        raise AssertionError("%s: nodes not found: %s" % (name, missing))
    ns = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), name, "exec"), ns)
    return ns


class TestBatch1To4MissingPrevId(unittest.TestCase):
    def test_missing_id_does_not_keyerror_and_records_zero(self):
        for name in BATCHES_1_4:
            with self.subTest(driver=name):
                ns = _exec_nodes(name, {"PREV", "_PREV_MISSING"},
                                 {"prev_for"})
                # The old direct indexing is the reproduced crash.
                with self.assertRaises(KeyError):
                    ns["PREV"][MISSING_ID]
                pv = ns["prev_for"](MISSING_ID)
                # Count/record: previews_found=0, neutral news, honest note.
                self.assertEqual(pv["n"], 0)
                self.assertEqual(pv["news"], 50)
                self.assertIn("previews_found=0 recorded", pv["note"])
                self.assertIn("Not publicly available", pv["note"])

    def test_known_id_is_returned_unchanged(self):
        for name in BATCHES_1_4:
            with self.subTest(driver=name):
                ns = _exec_nodes(name, {"PREV", "_PREV_MISSING"},
                                 {"prev_for"})
                known = next(iter(ns["PREV"]))
                self.assertIs(ns["prev_for"](known), ns["PREV"][known])

    def test_no_direct_prev_indexing_survives(self):
        for name in BATCHES_1_4:
            with self.subTest(driver=name):
                src, tree = _tree(name)
                self.assertNotIn("PREV[", src)
                # All four former crash sites go through prev_for:
                # build_model, news_for, NO_BET count, rationale.
                calls = [n for n in ast.walk(tree)
                         if isinstance(n, ast.Call)
                         and isinstance(n.func, ast.Name)
                         and n.func.id == "prev_for"]
                self.assertEqual(len(calls), 4)
                # The NO_BET verdict records the count from prev_for.
                self.assertIn('previews_found=prev_for(eid)["n"]', src)


class TestBatch5And6MissingPrevId(unittest.TestCase):
    def test_batch5_missing_record_is_honest_zero(self):
        ns = _exec_nodes("build_batch5.py", {"PREV", "_PREV_MISSING"})
        pv = ns["PREV"].get(MISSING_ID, ns["_PREV_MISSING"])
        self.assertEqual(pv["n"], 0)
        self.assertIn("previews_found=0 recorded", pv["note"])
        self.assertIn("Not publicly available", pv["note"])
        src, _ = _tree("build_batch5.py")
        self.assertNotIn("PREV[", src)
        self.assertEqual(src.count("PREV.get(eid, _PREV_MISSING)"), 5)

    def test_batch6_missing_default_is_honest_zero(self):
        src, tree = _tree("analyze_batch6.py")
        defaults = []
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "get"
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "PV"
                    and len(node.args) == 2):
                defaults.append(ast.literal_eval(node.args[1]))
        self.assertEqual(len(defaults), 1)
        pv_n, news, pv_xg, pv_note = defaults[0]
        self.assertEqual(pv_n, 0)
        self.assertEqual(news, 50)
        self.assertIsNone(pv_xg)
        self.assertIn("previews_found=0 recorded", pv_note)
        self.assertIn("Not publicly available", pv_note)
        # analyze_batch6 reads pv_note by substring for its injury
        # check ('injured' / 'missing' / 'out' in pv_note): the
        # no-preview note must never trip it.
        for needle in ("injured", "missing", "out"):
            self.assertNotIn(needle, pv_note)


if __name__ == "__main__":
    unittest.main()
