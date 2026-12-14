"""R19 halves best-line raw_prob (14 Dec 2026 P0 LIVE refill).

Live defect: Halves 10 legs for Chrobry Glogow (leg raw_prob 56.3 vs
recorded halves best_line 70.1) and Psim Yogyakarta (50.8 vs 60.5)
failed validator R19. Root cause: those best_lines were never
normalised at merge (no raw_prob_unshrunk stamped -- the family was
not the selected one, and the P0 global-argmax swap does not
normalise evaluated_families), so _leg_truth's coherence normalise
applied the F-351 halves shrink to the leg copy only, silently
rewriting the recorded source probability. R19's contract is that a
best-line leg's raw_prob is an exact copy of the recorded best_line;
the shrink belongs in confidence/value_edge/halves_shrunk_prob,
never in a silent rewrite of the source field. The per-fixture
option ranking likewise used the stale claimed best_line edge
instead of the leg's post-normalise edge.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slip_builder


def verdict(**kw):
    v = {"verdict": "SELECTION", "home": "Home FC", "away": "Away FC",
         "eventId": "sr:match:72230936", "league": "Premier League",
         "level": "Senior", "kickoff_wat": "2026-12-14 18:00:00+01:00",
         "market": "Away To Win Either Half", "outcome": "Yes",
         "market_family": "halves", "market_id": "51", "specifier": "",
         "odds": 1.85, "raw_prob": 70.1, "implied_prob": 48.8,
         "confidence": 65.4, "value_edge": 16.6, "raw_edge": 21.4,
         "combined_score": 74.22, "thin_data": False,
         "gate_labels": ["negative_ev", "m1_hard_trigger",
                         "story_unaligned"],
         "ranking_penalty_pts": 75.0,
         "rationale": "verdict rationale"}
    v.update(kw)
    return v


# The two live recorded best_lines, verbatim numbers (14 Dec board).
CHROBRY_LINE = {"market": "Away To Win Either Half", "outcome": "Yes",
                "specifier": "", "market_id": "51", "odds": 1.85,
                "raw_prob": 70.1, "confidence": 65.4, "value_edge": 16.6,
                "raw_edge": 21.4, "implied_prob": 48.8,
                "combined_score": 59.98}
PSIM_LINE = {"market": "Away To Win Either Half", "outcome": "Yes",
             "specifier": "", "market_id": "51", "odds": 1.98,
             "raw_prob": 60.5, "confidence": 55.8, "value_edge": 10.2,
             "raw_edge": 14.9, "implied_prob": 45.6,
             "combined_score": 51.61}


class TestHalvesBestLineRawProb(unittest.TestCase):
    def test_unnormalised_halves_best_line_raw_prob_is_exact_copy(self):
        for line, shrunk in ((CHROBRY_LINE, 56.3), (PSIM_LINE, 50.8)):
            leg = slip_builder._family_synthetic_leg(
                verdict(), "halves", dict(line))
            # R19: exact copy of the recorded best_line raw_prob.
            self.assertEqual(leg["raw_prob"], line["raw_prob"], line)
            # Shrink is preserved and disclosed, not hidden: the
            # claimed prob and the shrunk prob both ride on the leg,
            # and confidence/edge stay on the shrunk basis.
            self.assertEqual(leg["raw_prob_unshrunk"], line["raw_prob"])
            self.assertEqual(leg["halves_shrunk_prob"], shrunk)
            self.assertEqual(leg["confidence"], shrunk)
            self.assertEqual(
                leg["value_edge"],
                round(shrunk - line["implied_prob"], 1))

    def test_already_shrunk_best_line_stays_shrunk(self):
        # A best_line normalised at merge records the shrunk raw_prob
        # plus raw_prob_unshrunk; the leg must copy it exactly and
        # never shrink twice.
        line = dict(CHROBRY_LINE, raw_prob=56.3, raw_prob_unshrunk=70.1,
                    confidence=56.3, value_edge=7.5, raw_edge=7.5)
        leg = slip_builder._family_synthetic_leg(
            verdict(), "halves", line)
        self.assertEqual(leg["raw_prob"], 56.3)
        self.assertEqual(leg["raw_prob_unshrunk"], 70.1)
        self.assertEqual(leg["confidence"], 56.3)

    def test_family_option_ranking_uses_post_normalise_edge(self):
        # The best_line option must compete on its leg's normalised
        # edge (7.5), not the stale claimed edge (16.6): with equal
        # penalty, a final selection at edge 10.0 must win the fixture.
        # Equal penalty (25: final gate label vs leg quarantine
        # label) so the edge alone decides the fixture.
        v = verdict(gate_labels=["negative_ev"],
                    ranking_penalty_pts=25.0,
                    value_edge=10.0, raw_prob=58.8, confidence=58.8,
                    implied_prob=48.8, raw_edge=10.0,
                    evaluated_families={
                        "halves": {"best_line": dict(CHROBRY_LINE),
                                   "combined_score": 59.98,
                                   "selected": True}})
        cat = {"name": "Halves 10",
               "build": {"family": "halves",
                         "best_line_families": ["halves", "both_halves"]}}
        import json
        with open(os.path.join(os.path.dirname(__file__), "..",
                               "slips_config.json")) as fh:
            cfg = json.load(fh)
        candidates, _counts = slip_builder._family_candidates(
            cat, [v], [v], cfg)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["sourced_from"],
                         "family_final_selection")


if __name__ == "__main__":
    unittest.main()
