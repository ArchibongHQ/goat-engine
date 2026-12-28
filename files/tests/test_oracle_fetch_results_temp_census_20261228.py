"""Reference-only Oracle copy stays out of the fixed temp census.

Purpose: prove oracle_fetch_results.py, a verbatim reference-only
Oracle copy that no live module imports, is excluded from the fixed
temp census by name instead of being edited, and that the exclusion
stays honest: the reference-only header remains and no production
file imports it. If either stops holding, this test fails loud and
the exclusion must be revisited.
Inputs: the files directory beside this test.
Outputs: assertions only.
Failure behaviour: a live import or a missing header fails here,
never a silent census shrink.
"""

import re
import sys
import unittest
from pathlib import Path

FILES = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FILES))

import fixed_temp_census

NAME = "oracle_fetch_results.py"
IMPORT = re.compile(
    r"^\s*(?:from|import)\s+(?:files\.)?oracle_fetch_results\b",
    re.MULTILINE)


class OracleFetchResultsCensusTests(unittest.TestCase):
    def test_excluded_by_name(self):
        self.assertIn(NAME, fixed_temp_census.EXCLUDED_FILES)

    def test_census_ratchet_shrunk(self):
        self.assertNotIn(NAME, fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(sum(fixed_temp_census.FROZEN_COUNTS.values()), 38)

    def test_live_census_has_no_entry(self):
        self.assertNotIn(NAME, fixed_temp_census.census(FILES))

    def test_reference_only_header_remains(self):
        head = (FILES / NAME).read_text(
            encoding="utf-8").splitlines()[:5]
        joined = "\n".join(head)
        self.assertIn("REFERENCE-ONLY", joined)
        self.assertIn("verbatim ORACLE copy", joined)
        self.assertIn("NOT imported by any live", joined)

    def test_no_production_import(self):
        offenders = []
        for path in sorted(FILES.rglob("*.py")):
            rel = path.relative_to(FILES)
            if rel.name == NAME or "tests" in rel.parts:
                continue
            if IMPORT.search(path.read_text(
                    encoding="utf-8", errors="strict")):
                offenders.append(rel.as_posix())
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
