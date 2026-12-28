#!/usr/bin/env python3
"""Synthetic tests for the Livescore family consumption census.

Family 5 of 13 in lane 4368 order. Every payload is synthetic. Run
from files: python -m unittest tests.test_livescore_consumption_consumption
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import livescore_consumption as mod
from family_census_contract import census_contract_tests

TestLivescoreConsumption = census_contract_tests(mod)

if __name__ == "__main__":
    import unittest
    unittest.main()
