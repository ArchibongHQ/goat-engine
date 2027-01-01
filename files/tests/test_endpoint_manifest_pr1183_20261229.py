"""Guard: endpoint census modules ride the gate manifest exactly once.

Purpose: PR1183 adds a re-attach stage entry point and sixteen census
closure modules, the census caller joins core beside it, and the
unavailable-reasons producer joins core as the stage entry point the
pipeline body runs immediately before the census. A module a
production caller imports but the manifest omits is a module live
sync and run folder sync never carry, so the
caller would fail on import or run stale code in the run folder.
Inputs: files/gate_modules_manifest.json beside this test tree.
Outputs: pass or fail only. Nothing is written.
Failure behaviour: a missing name, a duplicate, an overlap between core
and closure, or a recount drift fails by name.
"""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = ROOT / "files"
CORE_NAME = "endpoint_reattach.py"
CALLER_NAME = "endpoint_census_caller.py"
REASONS_NAME = "endpoint_unavailable_reasons.py"
CLOSURE_NAMES = (
    "bbc_sport_consumption.py",
    "betfair_exchange_consumption.py",
    "endpoint_consumption_census.py",
    "endpoint_family_census.py",
    "endpoint_pipeline_wiring.py",
    "espn_consumption.py",
    "fixture_intel_panel_consumption.py",
    "flashscore_consumption.py",
    "gemini_odds_gap_fill_consumption.py",
    "google_ai_mode_consumption.py",
    "live_odds_consensus_consumption.py",
    "livescore_consumption.py",
    "onefootball_consumption.py",
    "perplexity_platform_predictions_consumption.py",
    "scores365_consumption.py",
    "sky_sports_consumption.py",
)


class EndpointManifestPr1183Test(unittest.TestCase):
    """The nineteen endpoint names are synced exactly once."""

    def test_endpoint_names_present_exactly_once(self):
        """Core holds three entry points, closure holds sixteen modules."""
        manifest = json.loads(
            (FILES / "gate_modules_manifest.json").read_text(
                encoding="utf-8"))
        core = manifest["modules"]
        closure = manifest["import_closure"]
        self.assertEqual(core.count(CORE_NAME), 1)
        self.assertNotIn(CORE_NAME, closure)
        self.assertEqual(len(CLOSURE_NAMES), 16)
        for name in CLOSURE_NAMES:
            self.assertEqual(closure.count(name), 1, name)
            self.assertNotIn(name, core)
            self.assertTrue((FILES / name).is_file(), name)
        self.assertTrue((FILES / CORE_NAME).is_file())
        self.assertEqual(core.count(CALLER_NAME), 1)
        self.assertNotIn(CALLER_NAME, closure)
        self.assertTrue((FILES / CALLER_NAME).is_file())
        self.assertEqual(core.count(REASONS_NAME), 1)
        self.assertNotIn(REASONS_NAME, closure)
        self.assertTrue((FILES / REASONS_NAME).is_file())
        self.assertEqual(len(core), 64)
        # Test-change-reason: withheld entrypoints joined the manifest 30 Dec 2026, recount 64 core, 845 closure, 909 unique.
        # Test-change-reason: frozen_booking_receipt joined closure 1 Jan 2027 PR 1309, recount 64 core, 853 closure, 918 unique.
        self.assertEqual(len(closure), 856)  # Test-change-reason: board_emit_delivery joined closure 1 Jan 2027, recount 64 core, 856 closure, 920 unique.  # Test-change-reason: board_emit63 joined closure 1 Jan 2027 stacked emit delivery branch, recount 64 core, 855 closure, 919 unique.  # dns_bootstrap shim and diagnostic joined closure 31 Dec 2026; arbiter census and ledger closure joined 31 Dec 2026
        self.assertEqual(len(set(core) & set(closure)), 0)
        self.assertEqual(len(set(core + closure)), 920)


if __name__ == "__main__":
    unittest.main()
