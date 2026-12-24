"""Combined reports gate decisions measurement tests.

The research grounding read and the Engine and verifier
implementation Space set gate decisions that may only enter the live
engine after scored evidence clears a pre-registered promotion bar.
These tests prove every gate decision has a bar, the registry hash
matches, zero lawful expected goals coverage is reported loudly,
tactical profiles and the staged shot model report their free feed
blocker, decision twenty two stays closed and unbuilt, and the
board builder wiring is present.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import gate_measurement_registry as gate
import promotion_bars


def _row(report, decision):
    return next(r for r in report["decisions"]
                if r["decision"] == decision)


def test_every_gate_decision_has_a_registered_bar():
    registry = promotion_bars.load()
    assert promotion_bars.check_registry(registry) == []
    bar_ids = {bar["id"] for bar in registry["bars"]}
    for entry in gate.GATE_DECISIONS:
        if entry.get("closed"):
            assert entry["bar_id"] is None
        else:
            assert entry["bar_id"] in bar_ids, entry


def test_registry_is_a_new_dated_version_with_matching_hash():
    registry = promotion_bars.load()
    # Test-change-reason: the registry moved to version nine dated
    # 24 December 2026 when the all-markets shadow bars were
    # pre-registered. The pin follows the shipped registry, and
    # the hash and bar checks below stay at the same strength.
    assert registry["version"] == 9
    assert registry["dated"] == "2026-12-24"
    assert registry["registry_hash"] == \
        promotion_bars.registry_hash(registry)
    gate_bars = [b for b in registry["bars"]
                 if b["id"].startswith("gate-d")]
    assert len(gate_bars) == 12
    for bar in gate_bars:
        assert bar["min_days"] == 30
        assert bar["roi_is_gate"] is False
        assert bar["doctrine_change"] is True


def test_zero_expected_goals_coverage_is_reported_loudly():
    report = gate.gate_report(scored_days=19,
                              expected_goals_coverage=0.0)
    for decision in (9, 32):
        row = _row(report, decision)
        assert row["status"] == "blocked"
        assert "zero percent" in row["reason"]
        assert "licence" in row["reason"]


def test_only_real_expected_goals_count_toward_lawful_coverage():
    # The lawful definition counts real expected goals only. The
    # measured spelling is real. Proxy and mirrored values, with
    # their alias spellings, are named separately. A shadow source
    # value never counts in either share.
    selections = [
        {"xg_kind": "real", "xg_source": "fotmob"},
        {"xg_kind": "measured", "xg_source": "football-data"},
        {"xg_kind": "proxy", "xg_source": "shots"},
        {"xg_kind": "proxy_shots", "xg_source": "shots"},
        {"xg_kind": "mirrored", "xg_source": "venue"},
        {"xg_kind": "copied", "xg_source": "venue"},
        {"xg_kind": "none", "xg_source": ""},
        {"xg_kind": "real", "xg_source": "apwin"},
    ]
    counts = gate.expected_goals_coverage_counts(selections)
    assert counts["selection_count"] == 8
    assert counts["real_count"] == 2
    assert counts["proxy_or_mirrored_count"] == 4
    assert counts["lawful_share"] == 0.25
    assert counts["proxy_or_mirrored_share"] == 0.5
    assert gate.expected_goals_coverage_counts([])[
        "lawful_share"] is None


def test_proxy_only_board_still_reports_zero_lawful_coverage():
    # A future board carrying only proxy or mirrored values must
    # still print lawful real coverage at zero percent, name the
    # weaker values separately, and keep the expected goals gate
    # decisions blocked.
    selections = [
        {"xg_kind": "proxy", "xg_source": "shots"},
        {"xg_kind": "mirrored", "xg_source": "venue"},
    ]
    counts = gate.expected_goals_coverage_counts(selections)
    assert counts["lawful_share"] == 0.0
    assert counts["proxy_or_mirrored_share"] == 1.0
    report = gate.gate_report(
        scored_days=30,
        expected_goals_coverage=counts["lawful_share"],
        proxy_or_mirrored_coverage=counts["proxy_or_mirrored_share"],
        free_feed_coverage=0.5)
    for decision in (9, 32):
        row = _row(report, decision)
        assert row["status"] == "blocked"
        assert "zero percent" in row["reason"]
        assert "named separately" in row["reason"]
        assert "do not count toward lawful real coverage" in \
            row["reason"]
    section = gate.gate_section_html(
        scored_days=30,
        expected_goals_coverage=counts["lawful_share"],
        proxy_or_mirrored_coverage=counts["proxy_or_mirrored_share"])
    assert "lawful real expected goals coverage is 0.0 percent" \
        in section
    assert "Proxy or mirrored values cover 100.0 percent" in section


def test_missing_expected_goals_coverage_is_never_invented():
    report = gate.gate_report(scored_days=19)
    row = _row(report, 9)
    assert row["status"] == "blocked"
    assert "not recorded" in row["reason"]
    assert report["expected_goals_coverage"] is None


def test_tactical_and_staged_shot_report_free_feed_blocker():
    report = gate.gate_report(scored_days=19,
                              expected_goals_coverage=0.5)
    for decision in (13, 29, 30):
        row = _row(report, decision)
        assert row["status"] == "blocked"
        assert "free feed" in row["reason"]


def test_waiting_before_the_scored_days_gate():
    report = gate.gate_report(scored_days=19,
                              expected_goals_coverage=0.5,
                              free_feed_coverage=0.5)
    for decision in (10, 11, 12, 14, 26, 27, 28):
        row = _row(report, decision)
        assert row["status"] == "waiting"
        assert "19 scored days" in row["reason"]


def test_ready_only_at_the_gate_and_owner_gate_held():
    report = gate.gate_report(scored_days=30,
                              expected_goals_coverage=0.5,
                              free_feed_coverage=0.5)
    assert _row(report, 11)["status"] == "ready for validation"
    row = _row(report, 31)
    assert row["status"] == "ready for validation"
    assert "owner approval" in row["reason"]


def test_decision_twenty_two_stays_closed_and_unbuilt():
    report = gate.gate_report(scored_days=99,
                              expected_goals_coverage=1.0,
                              free_feed_coverage=1.0)
    row = _row(report, 22)
    assert row["status"] == "closed by measurement"
    assert row["bar_id"] is None


def test_board_section_names_status_and_reason():
    section = gate.gate_section_html(scored_days=19,
                                     expected_goals_coverage=0.0)
    assert "Gate decisions measurement" in section
    assert "19 scored days recorded" in section
    assert "zero" in section.lower()
    assert "interim agent judgement" in section
    assert "Decision 29" in section


def test_board_builder_and_staging_wiring_present():
    here = os.path.dirname(__file__)
    builder = open(os.path.join(here, "..", "build_report.py"),
                   encoding="utf-8").read()
    assert "import gate_measurement_registry" in builder
    assert "expected_goals_coverage_counts" in builder
    assert "proxy_or_mirrored_coverage" in builder
    assert "gate_section_html" in builder
    assert "{gate_html}" in builder
    chain = open(os.path.join(here, "..", "stage_run_chain.py"),
                 encoding="utf-8").read()
    assert '"gate_measurement_registry.py"' in chain
    assert '"promotion_bars.py"' in chain
    import json
    manifest = json.load(open(os.path.join(
        here, "..", "gate_modules_manifest.json")))
    assert "gate_measurement_registry.py" in manifest["import_closure"]
    assert "promotion_bars.py" in manifest["import_closure"]


def test_suite_collects_each_case_once():
    # Regression, 24 Dec 2026: the registration loop below left
    # its loop variable bound to this TestCase class, so the
    # loader saw the same class under two module names and ran
    # every case in this file twice. Collection must yield each
    # case exactly once.
    import unittest
    suite = unittest.TestLoader().loadTestsFromName(__name__)
    ids = []

    def collect(node):
        for child in node:
            if isinstance(child, unittest.TestSuite):
                collect(child)
            else:
                ids.append(child.id())

    collect(suite)
    assert len(ids) == len(set(ids)), ids


import unittest


class CombinedReportsGateDecisionsTests(unittest.TestCase):
    """The same targeted tests, runnable through the standard
    test runner that the serial sequencer uses."""


for _name, _fn in list(globals().items()):
    if _name.startswith("test_") and callable(_fn):
        setattr(CombinedReportsGateDecisionsTests, _name,
                lambda self, fn=_fn: fn())

# The loop variable ends bound to the TestCase class itself, the
# last entry in the globals snapshot. Left in place, the loader
# finds the same class under that second name and runs every
# case in this file twice. Remove both loop variables.
del _name, _fn


if __name__ == "__main__":
    unittest.main()
