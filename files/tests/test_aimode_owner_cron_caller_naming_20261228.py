"""Cron bodies and manifest must name the AI Mode owner caller.

Lane 4597 built files/aimode_owner_caller.py but left two companions:
the cron owner steps named only modules in prose, with no runnable
command or exit code contract, and the gate manifest did not carry the
caller, so sync would never carry it to live or the run folder. These
tests pin the naming so neither gap can silently reopen.
"""

import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
PIPELINE_CRON = ROOT / "crons" / "daily" / "daily-oracle-pipeline__daily@01:00:00.md"
EARLY_CRON = ROOT / "crons" / "daily" / "daily-oracle-early-pass__daily@22:00:00.md"
MANIFEST = ROOT / "files" / "gate_modules_manifest.json"

CALLER_COMMAND = (
    "python3 files/aimode_owner_caller.py --run-dir <run folder> "
    "--date <board date> --generation <generation> "
    "--pack <run folder>/aimode_cloud_query_pack.json "
    "--agent <agent identity> "
    "--evidence <run folder>/aimode_owner_evidence.json "
    "--consumed <run folder>/aimode_owner_consumed.json"
)
GATE_ONLY_COMMAND = (
    "python3 files/aimode_owner_caller.py --run-dir <run folder> --gate-only"
)


def owner_step(path):
    """Return the AI MODE OWNER STEP paragraph from a cron body."""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("AI MODE OWNER STEP"):
            return line
    raise AssertionError(f"no AI MODE OWNER STEP in {path.name}")


class CronCallerNamingTest(unittest.TestCase):
    """Both cron owner steps name the exact caller and its contract."""

    def check_cron(self, path):
        step = owner_step(path)
        self.assertIn(CALLER_COMMAND, step)
        self.assertIn(GATE_ONLY_COMMAND, step)
        # Exit code contract: ready, waiting, live lease held elsewhere.
        self.assertIn("Exit 0", step)
        self.assertIn("Exit 2", step)
        self.assertIn("Exit 3", step)
        # Nonzero stops analysis by name, never a silent pass.
        self.assertIn("never a silent pass", step)
        # Agent-agnostic: identity is an argument, no product baked in.
        self.assertIn("--agent <agent identity>", step)

    def test_pipeline_cron_names_caller(self):
        self.check_cron(PIPELINE_CRON)

    def test_early_cron_names_caller(self):
        self.check_cron(EARLY_CRON)

    def test_gate_only_check_before_analysis(self):
        for path in (PIPELINE_CRON, EARLY_CRON):
            step = owner_step(path)
            self.assertLess(
                step.index(GATE_ONLY_COMMAND),
                step.index("never a silent pass"),
            )
            self.assertIn("before slimming", step)


class ManifestCallerNamingTest(unittest.TestCase):
    """The gate manifest carries the caller exactly once, recount true."""

    def test_manifest_carries_caller_once(self):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        names = manifest["modules"] + manifest["import_closure"]
        self.assertEqual(names.count("aimode_owner_caller.py"), 1)
        for module in (
            "aimode_acquisition_owner.py",
            "aimode_cloud_dispatch.py",
            "aimode_owner_pipeline.py",
        ):
            self.assertEqual(names.count(module), 1)

    def test_manifest_recount_matches_lists(self):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        modules = manifest["modules"]
        closure = manifest["import_closure"]
        unique = set(modules) | set(closure)
        self.assertEqual(len(unique), len(modules) + len(closure))
        owner_notes = [n for n in manifest["notes"] if "acquisition owner" in n]
        self.assertEqual(len(owner_notes), 1)
        self.assertIn("aimode_owner_caller.py", owner_notes[0])
        self.assertIn(
            f"{len(modules)} core plus {len(closure)} import closure "
            f"equals {len(unique)} unique names",
            owner_notes[0],
        )


if __name__ == "__main__":
    unittest.main()
