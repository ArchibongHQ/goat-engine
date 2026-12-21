"""NE10 — Engine self-check block in the board (GOAT Neural Engine).

Tests render_goal_verifier() and fixture_card() from the staged patched
build_report.py. The schema under test is exactly the one NE5 produces:

{"agreement": {"story_pick": {market, outcome, odds, specifier}|None,
               "agree": bool, "distance_pts": float|None, "evidence": str},
 "evidence_audit": {"recomputed_prob": float|None, "delta_pts": float|None,
                    "verdict": "SUPPORTED"|"WEAKLY_SUPPORTED"|"NOT_SUPPORTED"
                               |"UNVERIFIABLE",
                    "flags": [str], "evidence": str},
 "action": "KEEP"|"SWAP"|"KEEP_LABELLED",
 "swap": {"market","outcome","odds","specifier","reason"}|None}

Run: TMPDIR=<scratch> python3 -m unittest test_ne10_board_presentation -v
from this directory (the staged build_report.py lives beside this file).
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
# INTEGRATION: build_report.py lives at the tree root, not in tests/.
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location(
    "build_report_ne10", os.path.join(ROOT, "build_report.py"))
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)


def verdict(**over):
    v = {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
         "league": "Test League", "kickoff_wat": "2026-12-02 13:00:00+01:00",
         "verdict": "SELECTION", "market": "Over/Under",
         "outcome": "Over 2.5", "odds": 1.85, "confidence": 68,
         "implied_prob": 54.1, "value_edge": 13.9,
         "rationale": "Test rationale.", "specifier": "total=2.5",
         "edge_basis": "implied",
         # A real verdict carries the time its odds were retrieved
         # and its story alignment record. The card gate fails
         # closed without that gate proof, so the fixture carries
         # both fields exactly as a real slip-eligible pick does.
         "odds_retrieved_at": "2026-12-02T08:00:00+00:00",
         "story_aligned": True}
    v.update(over)
    return v


def full_gv(**over):
    gv = {"agreement": {"story_pick": {"market": "Over/Under",
                                       "outcome": "Over 2.5", "odds": 1.85,
                                       "specifier": "total=2.5"},
                        "agree": True, "distance_pts": 2.5,
                        "evidence": "Story engine independently priced Over 2.5 at 65.5%."},
          # Audit 18 Dec 2026: the audit must be bound to the
          # shipped selection, or SUPPORTED downgrades to
          # UNVERIFIABLE as stale or unbound.
          "evidence_audit": {"recomputed_prob": 66.0, "delta_pts": -2.0,
                             "verdict": "SUPPORTED", "flags": [],
                             "audited_eventId": "sr:match:100",
                             "audited_market": "Over/Under",
                             "audited_outcome": "Over 2.5",
                             "audited_specifier": "total=2.5",
                             "audited_odds": 1.85,
                             "evidence": "Poisson recompute from cited lambdas 1.90/1.10 gives 66.0%."},
          "action": "KEEP", "swap": None}
    gv.update(over)
    return gv


def card(v):
    # raw_rows() needs the event's home/away names; nothing else.
    return br.fixture_card(1, v, {"home": v["home"], "away": v["away"]}, None)


class FullVerifierCase(unittest.TestCase):
    def test_full_goal_verifier_renders_both_answers_with_evidence(self):
        out = br.render_goal_verifier(verdict(goal_verifier=full_gv()))
        self.assertIn("Engine self-check", out)
        # (a) story agreement: story pick, agree, distance, evidence
        self.assertIn("Story match", out)
        self.assertIn("Over/Under Over 2.5 (total=2.5) @ 1.85", out)
        self.assertIn("matches", out)
        self.assertIn("+2.5 pts", out)
        self.assertIn("Story engine independently priced Over 2.5 at 65.5%.", out)
        # (b) evidence audit: verdict, recomputed vs claimed, delta, evidence
        self.assertIn("Evidence audit", out)
        self.assertIn("SUPPORTED", out)
        self.assertIn("66.0%", out)   # recomputed
        self.assertIn("68.0%", out)   # claimed (verdict confidence)
        self.assertIn("-2.0 pts", out)
        self.assertIn("Poisson recompute from cited lambdas 1.90/1.10 gives 66.0%.", out)
        # KEEP: no extra line beyond the action itself
        self.assertIn("kept as selected", out)
        self.assertNotIn("swapped", out)

    def test_disagreement_renders_disagrees(self):
        gv = full_gv()
        gv["agreement"] = {"story_pick": {"market": "1X2", "outcome": "Home",
                                          "odds": 2.10, "specifier": None},
                           "agree": False, "distance_pts": 18.0,
                           "evidence": "Story engine picked Home at 41%."}
        out = br.render_goal_verifier(verdict(goal_verifier=gv))
        self.assertIn("does not match", out)
        self.assertIn("1X2 Home @ 2.10", out)
        self.assertIn("+18.0 pts", out)

    def test_selection_display_unchanged_by_verifier_block(self):
        plain = card(verdict())
        with_gv = card(verdict(goal_verifier=full_gv()))
        # Market, odds and confidence are identical with and
        # without the block. The label differs on purpose since
        # 20 December 2026. The fixture carries the odds retrieval
        # time and the story alignment record that a real verdict
        # carries, and the supported audit bound to the exact
        # selection completes the positive gate proof for the
        # slip-eligible label. No audit means the proof is
        # incomplete, so the plain card stays on the watchlist.
        # One pool truth for card, header and slips.
        sel_suffix = ("Over/Under (total=2.5) \u2014 Over 2.5 @ "
                      "1.85 · Confidence 68%")
        self.assertIn("Analysis pick (watchlist): " + sel_suffix,
                      plain)
        self.assertIn("Slip-eligible: " + sel_suffix, with_gv)
        # A card with no goal_verifier degrades to the "not run" line;
        # a card with one shows the two answers instead.
        self.assertIn("Engine self-check: not run for this board.", plain)
        self.assertIn("Story match", with_gv)
        self.assertIn("Evidence audit", with_gv)
        self.assertNotIn("not run for this board", with_gv)


class SwapCase(unittest.TestCase):
    def test_swap_renders_before_arrow_after_with_reason(self):
        # The verdict already carries the FINAL (post-swap) market; the
        # swap record carries the original pick and the reason.
        gv = full_gv(action="SWAP",
                     swap={"market": "Handicap", "outcome": "Away (+2.0)",
                           "odds": 1.34, "specifier": "hcp=-2",
                           "reason": "Skellam recompute gives ~65%, not 91.8% claimed."})
        v = verdict(goal_verifier=gv, market="Over/Under", outcome="Over 2.5",
                    odds=1.85, specifier="total=2.5")
        out = br.render_goal_verifier(v)
        self.assertIn("swapped:", out)
        self.assertIn("Handicap Away (+2.0) (hcp=-2) @ 1.34", out)
        self.assertIn("&rarr;", out)
        self.assertIn("Over/Under Over 2.5 (total=2.5) @ 1.85", out)
        self.assertIn("Skellam recompute gives ~65%, not 91.8% claimed.", out)
        # Before comes before after in the string.
        self.assertLess(out.index("Handicap Away (+2.0)"),
                        out.index("Over/Under Over 2.5 (total=2.5) @ 1.85", out.index("swapped:")))

    def test_swap_record_matching_final_selection_does_not_print_empty_arrow(self):
        gv = full_gv(action="SWAP",
                     swap={"market": "Over/Under", "outcome": "Over 2.5",
                           "odds": 1.85, "specifier": "total=2.5",
                           "reason": "Replacement pick recorded."})
        out = br.render_goal_verifier(verdict(goal_verifier=gv))
        self.assertIn("swapped to Over/Under Over 2.5 (total=2.5) @ 1.85", out)
        self.assertIn("Original pick: not available.", out)
        self.assertNotIn("&rarr;", out)


class KeepLabelledCase(unittest.TestCase):
    def test_keep_labelled_renders_flag_and_reason(self):
        gv = full_gv(action="KEEP_LABELLED")
        gv["evidence_audit"] = {"recomputed_prob": 61.0, "delta_pts": -12.9,
                                "verdict": "WEAKLY_SUPPORTED",
                                "flags": ["AH_DERIVATION_CHECK"],
                                "evidence": "Skellam recompute 61% vs 73.9% claimed; lambda rests on 1-2 matches."}
        out = br.render_goal_verifier(verdict(goal_verifier=gv))
        self.assertIn("kept with flag:", out)
        self.assertIn("AH_DERIVATION_CHECK", out)
        self.assertIn("Skellam recompute 61% vs 73.9% claimed", out)


class MissingAndPartialCase(unittest.TestCase):
    def test_no_goal_verifier_renders_not_run_line(self):
        out = br.render_goal_verifier(verdict())
        self.assertIn("Engine self-check: not run for this board.", out)
        out2 = card(verdict())
        self.assertIn("Engine self-check: not run for this board.", out2)

    def test_partial_goal_verifier_does_not_crash_and_shows_not_available(self):
        # agreement present but story_pick None and no distance; audit
        # present but unverifiable with no recompute; no action, no swap.
        gv = {"agreement": {"story_pick": None, "agree": None,
                            "distance_pts": None, "evidence": ""},
              "evidence_audit": {"recomputed_prob": None, "delta_pts": None,
                                 "verdict": "UNVERIFIABLE", "flags": [],
                                 "evidence": "Cited lambda has no source; halves data empty (0 matches)."},
              "action": None, "swap": None}
        out = br.render_goal_verifier(verdict(goal_verifier=gv))
        self.assertIn("UNVERIFIABLE", out)
        self.assertIn("Cited lambda has no source", out)
        self.assertIn("not available", out)
        # No invented numbers: no percent or points figure is rendered for
        # the missing recompute/distance.
        self.assertNotIn("None", out)
        self.assertNotIn("nan", out)

    def test_missing_subsections_render_not_available(self):
        out = br.render_goal_verifier(verdict(goal_verifier={"action": "KEEP"}))
        self.assertIn("Story match:</b> not available.", out)
        self.assertIn("Evidence audit:</b> not available.", out)
        self.assertIn("kept as selected", out)

    def test_empty_goal_verifier_dict_does_not_crash(self):
        out = br.render_goal_verifier(verdict(goal_verifier={}))
        self.assertIn("not available", out)
        self.assertNotIn("None", out)

    def test_evidence_html_is_escaped(self):
        gv = full_gv()
        gv["agreement"]["evidence"] = "<script>alert(1)</script> & 'quotes'"
        out = br.render_goal_verifier(verdict(goal_verifier=gv))
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", out)


class NoLabelsCase(unittest.TestCase):
    def test_no_agree_modify_reject_label_text_anywhere_in_output(self):
        cards = [
            card(verdict(goal_verifier=full_gv())),
            card(verdict(goal_verifier=full_gv(
                action="SWAP",
                swap={"market": "Handicap", "outcome": "Away (+2.0)",
                      "odds": 1.34, "specifier": "hcp=-2",
                      "reason": "Recompute disagrees."}))),
            card(verdict(goal_verifier=full_gv(action="KEEP_LABELLED"))),
            card(verdict()),
            card(verdict(verdict="NO_BET", market=None, odds=None,
                         confidence=None, implied_prob=None, value_edge=None)),
        ]
        for out in cards:
            for token in ("AGREE", "MODIFY", "REJECT"):
                self.assertNotIn(token, out,
                                 f"label token {token} found in card output")

    def test_verifier_block_is_visually_subordinate(self):
        out = card(verdict(goal_verifier=full_gv()))
        self.assertIn("class='verifier'", out)
        self.assertIn(".verifier{", br.CSS)
        self.assertIn("font-size:13px", br.CSS)


if __name__ == "__main__":
    unittest.main()
