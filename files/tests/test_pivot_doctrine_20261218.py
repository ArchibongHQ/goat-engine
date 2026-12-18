"""Pivot doctrine reword (Peter, 18 Dec 2026 18:45 WAT).

Never Under or GG-No. A pivot lands on the best dominant-team
market the story supports. Asian Handicap is preferred when it is
that market, not by default. Evidence: 60 of 62 pivots on the
shipped 18 Dec board landed non-handicap, 2 landed handicap.
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))

GOVERNING = (
    "files/DIRECTIVE_REGISTER.md",
    "docs/audit-reconciliation-2026-12-16.md",
    "crons/daily/daily-oracle-pipeline__daily@01:00:00.md",
    "crons/daily/daily-oracle-early-pass__daily@22:00:00.md",
    "crons/daily/daily-oracle-midday-refresh__daily@12:00:00.md",
)

STALE = (
    "pivot to Asian Handicap for the dominant team, then",
    "pivots to the dominant team Asian Handicap, then",
    "pivots to the dominant team Asian Handicap, with",
    "pivot to Asian Handicap for the dominant team when",
    "take the highest-probability Asian Handicap line",
)


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class TestPivotDoctrine20261218(unittest.TestCase):
    def test_governing_docs_state_best_dominant_team_market(self):
        for rel in GOVERNING:
            text = " ".join(_read(rel).split())
            assert "best dominant-team market" in text, rel
            assert "Asian Handicap" in text, rel
            for stale in STALE:
                assert stale not in text, (rel, stale)


    def test_register_records_evidence_and_date(self):
        reg = _read("files/DIRECTIVE_REGISTER.md")
        assert "18 Dec 2026 18:45 WAT" in reg
        assert "60 of 62" in reg


    def test_verifier_no_longer_flags_non_handicap_pivot(self):
        src = _read("files/engine/goal_verifier_evidence.py")
        assert 'flags.append("PIVOT_NOT_AH")' not in src
        assert "PIVOT_UNAUDITABLE" in src


if __name__ == "__main__":
    unittest.main()
