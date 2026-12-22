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
        # Test-change-reason: weather moved out of the acquire
        # monolith into batched provider modules on 20 December
        # 2026. Forecasts batch fifty points per call with bounded
        # retries and a per call timeout, and every missing fixture
        # records weather unavailable instead of stalling the
        # stage. The pin follows that contract: the provider
        # attach call, the named missing state and the progress
        # summary line.
        src = read("acquire.py")
        self.assertIn("attach_weather(", src)
        self.assertIn("weather_unavailable", src)
        self.assertIn('print(f"  weather {weather_summary', src)


if __name__ == "__main__":
    unittest.main()
