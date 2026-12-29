"""Lane 4907: AI Mode entry security fix, lane 4900 blocker.

The pinned pipeline steps paragraph in each cron restates the
binding sequence. It must name the gate-only owner check after
backfill and before slimming, batch split and the analysis
drivers, so the pinned checklist alone cannot reach a driver
without the owner gate.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GATE = ("aimode_enrichment_owner.py --run-dir <run folder> "
        "--date <board date> --generation <generation> --gate-only")


def pinned_paragraph(name):
    text = (ROOT / "crons" / "daily" / name).read_text(
        encoding="utf-8")
    start = text.index("PINNED PIPELINE STEPS (restored")
    end = text.find("\n\n", start)
    return text[start:] if end == -1 else text[start:end]


class PinnedGateTest(unittest.TestCase):
    def test_main_pinned_names_gate_before_drivers(self):
        para = pinned_paragraph(
            "daily-oracle-pipeline__daily@01:00:00.md")
        self.assertIn(GATE, para)
        self.assertLess(para.index("ENRICHMENT OWNER SEQUENCE"),
                        para.index(GATE))
        self.assertLess(para.index(GATE),
                        para.index("events_story.json"))
        self.assertLess(para.index(GATE),
                        para.index("BATCH SPLIT STEP"))
        self.assertLess(para.index(GATE),
                        para.index("six analysis batch drivers"))
        self.assertIn("exits 0", para[para.index(GATE):])

    def test_early_pinned_names_gate_before_drivers(self):
        para = pinned_paragraph(
            "daily-oracle-early-pass__daily@22:00:00.md")
        self.assertIn(GATE, para)
        self.assertLess(para.index("ENRICHMENT OWNER SEQUENCE"),
                        para.index(GATE))
        self.assertLess(para.index(GATE),
                        para.index("events_story.json"))
        self.assertIn("exits 0", para[para.index(GATE):])


if __name__ == "__main__":
    unittest.main()
