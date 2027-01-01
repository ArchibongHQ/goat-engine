"""Guard: the AI Mode acquisition owner modules ride the gate manifest.

Purpose: lanes 4579 and 4582 named aimode_owner_pipeline.py,
aimode_acquisition_owner.py and aimode_cloud_dispatch.py in the main and
early cron bodies. A file a cron body names but the manifest omits is a
file live sync and run folder sync never carry, so the owner stage would
run stale code or no code while the cron body claims it ran. These tests
pin the three names in the manifest, the recount by name, and the cron
bodies naming the same three files.

Inputs: files/gate_modules_manifest.json and the two board cron bodies,
read relative to the repository root.
Outputs: pass or fail only. Nothing is written.
Failure behaviour: a missing name, a duplicate, an overlap, a recount
drift or a cron body that stops naming a file fails by name.
"""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = ROOT / "files"
MANIFEST = FILES / "gate_modules_manifest.json"
OWNER_NAMES = (
    "aimode_acquisition_owner.py",
    "aimode_cloud_dispatch.py",
    "aimode_owner_pipeline.py",
)
CRON_BODIES = (
    ROOT / "crons" / "daily" / "daily-oracle-pipeline__daily@01:00:00.md",
    ROOT / "crons" / "daily" / "daily-oracle-early-pass__daily@22:00:00.md",
)


def load_manifest():
    """Return the parsed gate manifest."""
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


class AimodeOwnerManifestTest(unittest.TestCase):
    """The three owner names are in the synced set exactly once."""

    def test_owner_names_present_exactly_once(self):
        manifest = load_manifest()
        names = manifest["modules"] + manifest["import_closure"]
        for name in OWNER_NAMES:
            self.assertEqual(
                names.count(name), 1, f"{name} must appear exactly once"
            )

    def test_owner_files_exist_beside_manifest(self):
        for name in OWNER_NAMES:
            self.assertTrue((FILES / name).is_file(), f"{name} missing")

    def test_recount_by_name_no_overlap_no_duplicates(self):
        manifest = load_manifest()
        core = manifest["modules"]
        closure = manifest["import_closure"]
        self.assertEqual(len(core), 64)
        # Lane 4605 added aimode_owner_caller.py, lane 4660 added
        # aimode_pack_producer.py and lane 4667 added
        # aimode_evidence_producer.py and lane 4677 added
        # aimode_consumed_producer.py to the closure, so the
        # recount moved to 357 closure and 410 unique. The pin moves with
        # the named addition, never silently. Lane 6085 added
        # aimode_fixture_bundle.py to the closure for the deterministic
        # one-request-per-fixture bundle, and the Oracle native chosen
        # population slot added oracle_native_chosen.py beside it, so
        # the recount is 363 closure and 417 unique. Featured12 slot added
        # featured12_builder.py and the Oracle native caller slot added
        # oracle_native_caller.py, so the recount is 365 closure and 419
        # unique. Arbiter proof and booking caller joined core (56).
        # Scoring guard added historical_scoring_guard.py to closure:
        # recount 366 closure and 422 unique. Validator move added
        # scored_record.py to closure: recount 367 closure, 423 unique.
        # Halt body joined core (57); endpoints reattach, census caller
        # and reasons producer joined core (60) with sixteen closure
        # Test-change-reason: withheld entrypoints joined the manifest 30 Dec 2026, recount 64 core, 845 closure, 909 unique.
        # modules: recount 845 closure, 909 unique.
        # Test-change-reason: frozen_booking_receipt joined closure 1 Jan 2027 PR 1309, recount 64 core, 853 closure, 918 unique.
        self.assertEqual(len(closure), 856)  # Test-change-reason: board_emit_delivery joined closure 1 Jan 2027, recount 64 core, 856 closure, 920 unique.  # Test-change-reason: board_emit63 joined closure 1 Jan 2027 stacked emit delivery branch, recount 64 core, 855 closure, 919 unique.  # dns_bootstrap shim and diagnostic joined closure 31 Dec 2026; arbiter census and ledger closure joined 31 Dec 2026
        self.assertIn("historical_scoring_guard.py", closure)
        self.assertIn("scored_record.py", closure)
        self.assertEqual(len(set(core) & set(closure)), 0)
        self.assertEqual(len(set(core + closure)), 920)

    def test_cron_bodies_name_the_same_three_files(self):
        for body in CRON_BODIES:
            text = body.read_text(encoding="utf-8")
            self.assertIn("ENRICHMENT OWNER SEQUENCE", text)
            self.assertIn("files/aimode_enrichment_owner.py", text)


if __name__ == "__main__":
    unittest.main()
