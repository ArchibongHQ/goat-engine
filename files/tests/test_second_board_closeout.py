#!/usr/bin/env python3
"""Second-board close-out guards (11 Dec 2026).

Source-level pins for two monolith/driver behaviours that cannot be
exercised without a live run: the regen driver booker-path fallback
(run-folder layout) and acquire stage-3 checkpoint/progress/budget.
Functional behaviour is covered by test_regen_e2e / test_run_checklist
/ test_f10_opp1_dedup.
"""
import os
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(name):
    with open(os.path.join(FILES, name), encoding="utf-8") as f:
        return f.read()


class TestRegenBookerPathFallback(unittest.TestCase):
    def test_parent_dir_fallback_present(self):
        src = read("regenerate_board.py")
        self.assertIn('os.path.join(os.path.dirname(_here),', src)
        self.assertIn('"book_slips_api.py")', src)
        self.assertIn("if not os.path.isfile(_booker):", src)


class TestAcquireStage3Resilience(unittest.TestCase):
    def test_checkpoint_before_stage3(self):
        src = read("acquire.py")
        self.assertIn("events_checkpoint.json", src)
        self.assertLess(src.index("events_checkpoint.json"),
                        src.index("STAGE 3: external enrichment"))

    def test_weather_progress_and_budget(self):
        src = read("acquire.py")
        self.assertIn("GOAT_STAGE3_WEATHER_BUDGET_S", src)
        self.assertIn("weather skipped: stage-3 budget", src)
        self.assertIn('print(f"  weather {_wx_i+1}/{len(today)}"', src)


if __name__ == "__main__":
    unittest.main()
