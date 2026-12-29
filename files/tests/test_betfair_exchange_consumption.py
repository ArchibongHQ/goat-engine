#!/usr/bin/env python3
"""Synthetic tests for the Betfair Exchange family consumption census.

Family 8 of 13 in lane 4368 order. Every payload is synthetic. Run
from files: python -m unittest tests.test_betfair_exchange_consumption_consumption
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import betfair_exchange_consumption as mod
from family_census_contract import census_contract_tests

TestBetfairExchangeConsumption = census_contract_tests(mod)

if __name__ == "__main__":
    import unittest
    unittest.main()
