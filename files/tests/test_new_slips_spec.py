"""Spec test: audit section 5 new slips (18 Dec 2026).

Loads the slip_builder.py beside this file. No booking.
The today-board recompute reads the recorded 18 Dec 2026 board,
an external artefact by design: archival gzips it in place
(20 Dec 2026 nightly, flags on, FileNotFoundError on the plain
path), so the read is gzip-aware and the test skips by name
only when neither the plain nor the archived form exists.
"""
import copy
import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE_FILES = os.path.dirname(HERE)
sys.path.insert(0, ENGINE_FILES)
sys.path.insert(0, HERE)
from ci_skip import load_json_file, requires_path  # noqa: E402
spec = importlib.util.spec_from_file_location(
    "slip_builder_patched", os.path.join(ENGINE_FILES, "slip_builder.py"))
sb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sb)

CFG_PATH = os.path.join(ENGINE_FILES, "slips_config.json")
VERDICTS = "/home/hatch/workspace/daily-runs/2026-12-18/verdicts.json"


def leg(**kw):
    base = {"eventId": "sr:match:1", "home": "H", "away": "A",
            "market": "Handicap", "outcome": "Away (+1.5)",
            "odds": 1.5, "ev_value": 2.0, "confidence": 70.0,
            "thin_data": False, "gate_labels": [],
            "data_score_published": 65.0, "plus_line": True,
            "side": "away", "story_exact_match": True,
            "story_disagrees": False, "kickoff_wat": "2026-12-18",
            "goal_verifier": {"action": "KEEP_LABELLED",
                              "evidence_audit": {"verdict": "SUPPORTED"},
                              "swap_target_audit": None}}
    base.update(kw)
    return base


def test_config_valid_and_categories_present():
    cfg = sb.load_config(CFG_PATH)
    # Test-change-reason: Peter retired Verified Three and
    # Plus-Line Away Five on 23 Dec 2026 at 18:22 WAT. They
    # must be absent from the active board, while their
    # historical definitions stay readable in retired config.
    assert "ev_plus_six" in cfg["approved_slips"]
    cats = {c["name"]: c for c in cfg["categories"]}
    retired = {c["name"]: c
               for c in cfg.get("retired_categories") or []}
    for name in ("verified_three", "plus_line_away_five"):
        assert name not in cfg["approved_slips"], name
        assert name not in cats, name
        assert name in retired, name
    assert cats["value_picks"]["build"]["filters"] == {
        "min_ev_exclusive": 0}
    assert cats["ev_plus_six"]["build"]["n"] == 6
    assert retired["verified_three"]["build"]["n"] == 3
    assert retired["plus_line_away_five"]["build"]["n"] == 5


def test_unknown_filter_key_fails_closed(tmp_path=None):
    cfg = json.load(open(CFG_PATH))
    cfg = copy.deepcopy(cfg)
    for c in cfg["categories"]:
        if c["name"] == "ev_plus_six":
            c["build"]["filters"]["min_ev_typo"] = 0
    # A fixed name in the tests folder races any other process
    # running this module at the same time; use a private file.
    fd, path = tempfile.mkstemp(prefix="bad-config-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh)
    try:
        sb.load_config(path)
        raise AssertionError("unknown filter key accepted")
    except sb.SlipConfigError:
        pass
    finally:
        os.remove(path)


def test_filter_semantics():
    f_ev = {"min_ev_exclusive": 0}
    assert sb._leg_filters_ok(leg(ev_value=0.1), f_ev)
    assert not sb._leg_filters_ok(leg(ev_value=0.0), f_ev)
    assert not sb._leg_filters_ok(leg(ev_value=-1.0), f_ev)
    assert not sb._leg_filters_ok(leg(ev_value=None), f_ev)
    f_ver = {"audit_in": ["SUPPORTED"], "story_exact": True,
             "min_data_score": 55}
    assert sb._leg_filters_ok(leg(), f_ver)
    weak = leg(goal_verifier={"action": "KEEP",
                              "evidence_audit": {"verdict": "WEAKLY_SUPPORTED"},
                              "swap_target_audit": {"verdict": "SUPPORTED"}})
    assert not sb._leg_filters_ok(weak, f_ver), "target audit leaked"
    assert not sb._leg_filters_ok(leg(story_exact_match=False), f_ver)
    assert not sb._leg_filters_ok(leg(data_score_published=45.0), f_ver)
    f_plus = {"plus_line": True, "side": "away"}
    assert sb._leg_filters_ok(leg(), f_plus)
    assert not sb._leg_filters_ok(leg(side="home"), f_plus)
    assert not sb._leg_filters_ok(leg(plus_line=None), f_plus)
    f_gate = {"exclude_gate_labels": ["raw_edge_quarantine"]}
    assert not sb._leg_filters_ok(
        leg(gate_labels=["raw_edge_quarantine"]), f_gate)


@requires_path(VERDICTS)
def test_today_board_recompute():
    cfg = sb.load_config(CFG_PATH)
    verdicts = load_json_file(VERDICTS)["verdicts"]
    by_name = sb.build_slips(copy.deepcopy(verdicts), cfg=cfg)
    out = {}
    # Test-change-reason: retired categories must not build
    # on a new board (Peter, 23 Dec 2026 18:22 WAT).
    for name in ("verified_three", "plus_line_away_five"):
        assert name not in by_name, (name, sorted(by_name))
    for name in ("ev_plus_six", "value_picks"):
        slip = by_name.get(name)
        assert slip is not None, (name, sorted(by_name))
        legs = slip.get("legs") or []
        out[name] = [(l.get("home"), l.get("market"), l.get("outcome"),
                      l.get("odds"), l.get("ev_value")) for l in legs]
        print(name, len(legs), slip.get("combined_odds") or slip.get("product"))
        for row in out[name]:
            print("  ", row)
    assert all((row[4] or 0) > 0 for row in out["ev_plus_six"])
    assert all((row[4] or 0) > 0 for row in out["value_picks"]), \
        "Value Picks shipped a leg without EV above 0"
    return out


if __name__ == "__main__":
    test_config_valid_and_categories_present()
    test_unknown_filter_key_fails_closed()
    test_filter_semantics()
    test_today_board_recompute()
    print("ALL SPEC TESTS PASS")

import unittest as _unittest
class _PlainFunctionTests(_unittest.TestCase):
    pass
def _register_plain_tests():
    # Register inside a function: a module-level loop leaves its
    # last value bound in globals, and that value is this class
    # itself, so the unittest loader finds the same TestCase
    # under two names and runs every test twice (20 Dec 2026
    # nightly: today_board_recompute errored twice).
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            setattr(_PlainFunctionTests, name,
                    lambda self, f=fn: f())
_register_plain_tests()
del _register_plain_tests
