"""Run the whole G.O.A.T. gate/booking/report regression suite.

Usage:
    python3 tests/run_tests.py        # from the pipeline files dir
    python3 -m unittest discover -s tests -v

Exit code is non-zero on any failure. The pipeline cron's validation
step runs this before booking: a failure means the gate code changed
behaviour and the run must stop.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

# CI guardrails: the suite must actually run. unittest reports success
# with zero tests run and with every test skipped, so a systematic guard
# failure (or a broken discovery pattern) would turn CI green while
# running nothing. Bounds recalibrated 11 Dec 2026 from a CI-mimic run
# of combined main (clean tree, no VM fixtures, LFS fixture present:
# Ran 4203, skipped 219 once the item4 setUp-guard errors became proper
# skips) with slack for normal suite growth; revisit them when the
# suite grows. The ceiling still catches a guard going over-broad.
MIN_TESTS_RUN = 3000
MAX_SKIPPED = 245

if __name__ == "__main__":
    loader = unittest.TestLoader()
    suite = loader.discover(HERE, pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    ok = result.wasSuccessful()
    if result.testsRun < MIN_TESTS_RUN:
        print("FAIL: only %d tests ran (floor %d) -- "
              "discovery or guards may have skipped the suite"
              % (result.testsRun, MIN_TESTS_RUN))
        ok = False
    if len(result.skipped) > MAX_SKIPPED:
        print("FAIL: %d tests skipped (ceiling %d) -- "
              "a guard may be over-broad"
              % (len(result.skipped), MAX_SKIPPED))
        ok = False
    sys.exit(0 if ok else 1)
