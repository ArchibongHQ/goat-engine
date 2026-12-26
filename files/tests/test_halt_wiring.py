"""Production wiring proof for the shipping halt gate.

Every shipping entry named in halt_gate.ENTRY_POINTS must call its
literal wrapper as the first statement, so the active halt refuses
before generation, booking, delivery, publication, or job writing.
Held diagnostic, record only, and library caller guarded entries
must carry no top guard, exactly as the inventory states.
"""
import ast
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import halt_gate as h

FILES = os.path.join(os.path.dirname(__file__), "..")
os.environ.setdefault("GOAT_SHA_GATE", "refuse")


def function_node(filename, qualname):
    with open(os.path.join(FILES, filename), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    if "." in qualname:
        cls_name, fn_name = qualname.split(".", 1)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == cls_name:
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef,
                                         ast.AsyncFunctionDef)) \
                            and item.name == fn_name:
                        return item
        return None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == qualname:
            return node
    return None


def body_without_docstring(node):
    body = list(node.body)
    if body and isinstance(body[0], ast.Expr) \
            and isinstance(body[0].value, ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]
    return body


def wrapper_calls(node):
    names = []
    for item in ast.walk(node):
        if isinstance(item, ast.Call) \
                and isinstance(item.func, ast.Name) \
                and item.func.id.startswith("require_") \
                and item.func.id.endswith("_allowed"):
            names.append(item.func.id)
    return names


class ShippingWiringTest(unittest.TestCase):
    def test_every_shipping_entry_guards_first(self):
        shipping = [e for e in h.ENTRY_POINTS if e[3] == "shipping"]
        self.assertGreaterEqual(len(shipping), 30)
        for filename, fn, action, _kind, _place in shipping:
            with self.subTest(entry="%s:%s" % (filename, fn)):
                node = function_node(filename, fn)
                self.assertIsNotNone(node)
                wrapper = "require_%s_allowed" % action
                body = body_without_docstring(node)
                # First statement imports the literal wrapper from
                # halt_gate, second statement calls it. Nothing in
                # the entry runs before the halt check.
                self.assertGreaterEqual(len(body), 2)
                first, second = body[0], body[1]
                self.assertIsInstance(first, ast.ImportFrom)
                self.assertEqual(first.module, "halt_gate")
                self.assertEqual([a.name for a in first.names],
                                 [wrapper])
                self.assertIsInstance(second, ast.Expr)
                self.assertIsInstance(second.value, ast.Call)
                self.assertEqual(second.value.func.id, wrapper)
                self.assertEqual(second.value.args, [])
                self.assertEqual(second.value.keywords, [])

    def test_held_record_and_library_entries_carry_no_guard(self):
        kinds = ("held_diagnostic", "record_only",
                 "library_caller_guarded")
        entries = [e for e in h.ENTRY_POINTS if e[3] in kinds]
        self.assertGreaterEqual(len(entries), 8)
        for filename, fn, _action, _kind, _place in entries:
            with self.subTest(entry="%s:%s" % (filename, fn)):
                node = function_node(filename, fn)
                self.assertIsNotNone(node)
                self.assertEqual(wrapper_calls(node), [])

    def test_sync_protection_entries_named_unwired_here(self):
        # Sync protection is a different mechanism: refuse dropping
        # a halt override or overwriting the canonical record with
        # an older hash. It is not a shipping guard call, and this
        # lane names it instead of silently claiming it wired.
        sync = {(e[0], e[1]) for e in h.ENTRY_POINTS
                if e[3] == "sync_protection"}
        self.assertEqual(sync, {
            ("sync_saved_crons.py", "apply_sync"),
            ("sync_live_from_repo.py", "sync_live"),
            ("sync_run_folder.py", "sync"),
            ("stage_run_chain.py", "stage_chain"),
        })


class ManifestWordingTest(unittest.TestCase):
    def test_manifest_opening_states_wiring_truth(self):
        # The manifest note must not claim the checker is unwired
        # now that every shipping entry imports it. A stale note
        # can mislead the slot into dropping the checker or its
        # record from the sync set.
        path = os.path.join(FILES, "gate_modules_manifest.json")
        with open(path, encoding="utf-8") as fh:
            manifest = json.load(fh)
        why = manifest["import_closure_why"]
        self.assertNotIn("neither is imported by a core module",
                         why)
        self.assertNotIn("named companion exception", why)
        self.assertIn(
            "halt_gate.py is imported inside every shipping "
            "entry", why)
        self.assertIn("halt_record.json", manifest["import_closure"])
        self.assertIn("halt_gate.py", manifest["import_closure"])


class BehaviourRefusalTest(unittest.TestCase):
    """Wired entries refuse under the active halt before any work."""

    def test_booking_entry_refuses(self):
        import arbiter_booking
        with self.assertRaises(h.HaltRefusal):
            arbiter_booking.book_final_slips(None, None, None, None)

    def test_promotion_entry_refuses(self):
        import board_generation
        with self.assertRaises(h.HaltRefusal):
            board_generation.promote_generation(None, None)

    def test_whatsapp_job_entry_refuses(self):
        import create_whatsapp_jobs
        with self.assertRaises(h.HaltRefusal):
            create_whatsapp_jobs.create_feeling_lucky_only(None)


if __name__ == "__main__":
    unittest.main()
