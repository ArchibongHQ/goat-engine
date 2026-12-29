#!/usr/bin/env python3
"""Synthetic tests for the Gemini Odds Gap Fill family consumption census.

Family 13 of 13 in lane 4368 order. Every payload is synthetic. Run
from files: python -m unittest tests.test_gemini_odds_gap_fill_consumption_consumption
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gemini_odds_gap_fill_consumption as mod
from family_census_contract import census_contract_tests

TestGeminiOddsGapFillConsumption = census_contract_tests(mod)

if __name__ == "__main__":
    import unittest
    unittest.main()
