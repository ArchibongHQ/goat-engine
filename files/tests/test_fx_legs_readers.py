"""FX: codes.json legs array readers (19 Dec 2026).

PR 837 makes slips[].legs a leg detail array, with the count in
leg_count and booked_legs. Every count reader must take the count
by the legacy rule and must never print the detail itself:
leg_count int, else booked_legs int, else legs int, else the
length of leg_detail or legs when either is an array, else None.
Booleans never count as ints. Fixtures are fake and local only.
"""
import importlib.util
import io
import json
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import build_scorecard as scorecard  # noqa: E402
import build_telegram_codes_message as telegram  # noqa: E402
import create_whatsapp_jobs as whatsapp  # noqa: E402

MARKER = "FXDETAILMARKER"
DETAIL = [{"eventId": "sr:match:91", "confidence": 91, "marker": MARKER},
          {"eventId": "sr:match:92", "confidence": 92, "marker": MARKER}]
ARRAY_ENTRY = {"category": "three_odds", "display_name": "3 odds",
               "code": "FXTEST", "status": "booked", "legs": DETAIL,
               "leg_detail": DETAIL, "leg_count": 2, "booked_legs": 2,
               "combined_odds": 3.10}
DATE = "2026-12-19"

_SAVED = {}


def _stub(name, **attrs):
    _SAVED.setdefault(name, sys.modules.get(name))
    mod = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(mod, key, value)
    sys.modules.setdefault(name, mod)
    return sys.modules[name]


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name + "_fx", os.path.join(FILES, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# book_main_slips imports the real slip_builder; load it before the
# book_slips_api stubs below replace that module.
MAIN = _load("book_main_slips")
_stub("market_register", is_gg_no=lambda *a, **k: False)
_stub("reprice")
_stub("lineup_feed")
_SAVED.setdefault("slip_builder", sys.modules.get("slip_builder"))
sys.modules["slip_builder"] = types.ModuleType("slip_builder")
for _attr, _fn in {
        "achieved_display_name": lambda cat, total, cfg: (cat, False, None),
        "odds_target_band": lambda cat: None,
        "category_rank_key": lambda cat, leg: 0}.items():
    setattr(sys.modules["slip_builder"], _attr, _fn)
_stub("slip_gate", leg_definition_ok=lambda cat, leg, cfg: True,
      _family_name=lambda leg: "x",
      _max_capped_legs=lambda n, cap: n,
      family_cap_for=lambda cat, cfg: {},
      _is_handicap=lambda leg: False,
      handicap_cap_for=lambda cfg: 1.0)
_stub("leg_parity",
      bound_admission_reason=lambda *a, **k: None,
      parity_required=lambda leg: False,
      ensure_lb_fields=lambda leg, odds=None: None,
      shippable_proof_ok=lambda leg: True,
      slip_admission_ok=lambda cat, leg: True,
      admission_reasons=lambda *a, **k: [],
      bind_drift=lambda leg, odds: (None, leg.get("odds"), odds),
      normalize_category=lambda cat: cat)
_stub("slip_eligibility")
BSA = _load("book_slips_api")
# Restore real modules: stubs left in sys.modules poison later
# test modules in the same suite worker.
for _name, _saved in _SAVED.items():
    if _saved is None:
        sys.modules.pop(_name, None)
    else:
        sys.modules[_name] = _saved


def _write(run, name, doc):
    with open(os.path.join(run, name), "w", encoding="utf-8") as f:
        json.dump(doc, f)


class CountRule(unittest.TestCase):
    def test_rule_in_every_copied_script(self):
        cases = [
            (dict(ARRAY_ENTRY), 2),
            ({"legs": 3}, 3),
            ({"legs": DETAIL, "booked_legs": 4}, 4),
            ({"legs": DETAIL}, 2),
            ({"leg_detail": DETAIL}, 2),
            ({"legs": 3, "leg_detail": []}, 3),
            ({"leg_count": True, "booked_legs": False, "legs": True,
             "leg_detail": DETAIL[:1]}, 1),
            ({"leg_count": "2", "legs": "2"}, None),
            ({}, None),
            ({"legs": [], "leg_detail": []}, 0),
        ]
        for mod in (telegram, whatsapp, scorecard, BSA, MAIN):
            fn = getattr(mod, "codes_leg_count", None)
            self.assertIsNotNone(fn, mod.__name__)
            for entry, want in cases:
                self.assertEqual(fn(entry), want, (mod.__name__, entry))


class Readers(unittest.TestCase):
    def _run_dir(self, tmp):
        run = os.path.join(tmp, DATE)
        os.makedirs(run)
        _write(run, "codes.json",
               {"date": DATE, "codes": {"3 odds": "FXTEST"},
                "slips": [dict(ARRAY_ENTRY)]})
        return run

    def test_telegram_array_legs_prints_count_not_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run_dir(tmp)
            _write(run, "slips.json", {"date": DATE, "slips": [
                {"name": "3 odds", "category": "three_odds",
                 "legs": ["sr:match:91", "sr:match:92"],
                 "combined_odds": 3.10, "hit_rate": 0.5}]})
            _write(run, "verdicts.json", {"date": DATE, "verdicts": []})
            text = telegram.build(run, DATE)
            # Test-change-reason: current main prints the count and
            # odds in this exact form; count and no-detail assertions
            # are unchanged.
            self.assertTrue("2 legs - 3.10 odds" in text)
            self.assertTrue(MARKER not in text)

    def test_whatsapp_array_legs_prints_count_not_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run_dir(tmp)
            _write(run, "slips_config.json",
                   {"global": {"board_order": ["3 odds"]}})
            lines = whatsapp.slip_lines(run, DATE)
            joined = "\n".join(lines)
            self.assertTrue("2 legs @3.10" in joined)
            self.assertTrue(MARKER not in joined)

    def test_scorecard_array_legs_count_not_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run_dir(tmp)
            _write(run, "verdicts.json", {"verdicts": []})
            data = scorecard.gather(run, "main")
            self.assertEqual(data["booked_legs_for"]("three_odds"), 2)
            cell = scorecard.booked_str(
                3, data["booked_legs_for"]("three_odds"))
            self.assertEqual(cell, "2 booked of 3 planned")
            self.assertTrue(MARKER not in cell)

    def test_verify_want_legs_is_count_not_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run_dir(tmp)
            _write(run, "codes.json",
                   {"date": DATE, "codes": {}, "slips": [dict(ARRAY_ENTRY)]})
            seen = {}

            def fake_verify(code, want_legs, want_total, **kw):
                seen["want_legs"] = want_legs
                return True, {"reload_legs": want_legs,
                              "reload_total": want_total}

            real_verify, real_argv = BSA.verify_code, sys.argv
            BSA.verify_code = fake_verify
            sys.argv = ["book_slips_api.py", "--verify-codes",
                        "--run-dir", run]
            out = io.StringIO()
            try:
                with redirect_stdout(out):
                    rc = BSA.main()
            finally:
                BSA.verify_code, sys.argv = real_verify, real_argv
            self.assertEqual(rc, 0)
            self.assertEqual(seen.get("want_legs"), 2)
            self.assertTrue(MARKER not in out.getvalue())

    def test_fallback_writer_carries_count_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = {"slips": {"three_odds": {
                "code": "FXTEST", "display_name": "3 odds",
                "loadUrl": None, "booked": 2, "totalOdds": 3.10}}}
            doc, _path, _had = MAIN.merge_codes_doc(
                log, ["three_odds"], {"three_odds": "3 odds"}, {},
                None, [], DATE, tmp, tmp, set())
            entry = doc["slips"][0]
            self.assertEqual(entry["legs"], 2)
            self.assertEqual(entry.get("leg_count"), 2)
            self.assertEqual(entry.get("booked_legs"), 2)
            self.assertEqual(entry.get("leg_detail"), [])


if __name__ == "__main__":
    unittest.main()
