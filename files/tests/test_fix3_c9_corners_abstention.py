#!/usr/bin/env python3
"""Targeted tests: fix round 3, slice D (criterion C9, Corners 10).

The story selector never picks corners, so every corners engine pick
carries story_disagrees=true and the D-d block keeps Corners 10 empty
for the third run running (proof run 3: 7 corners picks, all blocked).
Diagnosis (verified from the proof's own story output,
proof-rerun3/story_out/story_verdicts.json):

- The story DOES have a corners arm and DOES price corner legs: corner
  rates are fed from last-5 counts (story_selector.build_features
  counts), priced by the compound-Poisson / NB count model, and the
  handoff CAN express a corners pick (ENGINE_MARKET_FOR_STORY maps
  "Team Home/Away Corners" to "Home/Away Team Total Corners").
- Its single pick is chosen by combined score, and the only corner legs
  that outscore the winner are below the story's distance line,
  excluded from selection by the V-L1 distance-line rule — while the
  selectable distance-line corner legs always lose (story_selector
  §3(d): median gap 15.6 pts, min 3.5; 0 corner picks in 533 story
  picks over three days). On the 7 proof fixtures the story's pick is
  a goals-model pick (Double Chance / GG/NG / Away Team Or Over X.5)
  on every one.
- So a corners pick "disagreeing" with the story is disagreeing with a
  goals-model pick about a question the story never answered: an
  ABSTENTION, not a disagreement. An abstention must not block booking.

Fix (staging only):
- goat_merge._resolve_story records "story_abstains:corners_no_view"
  for a corners pick whose story pick is not a corners pick (corners
  ONLY; a recorded corners story pick still falls through to
  "unresolved", and an explicit engine_stands reason still wins).
- slip_builder.story_check releases "story_abstains:..." exactly like
  a re-pick. Genuine disagreements (every non-corners family, and
  corners-vs-corners) still block with story_disagrees_unresolved.

Expected effect on the 7 proof-run-3 corners picks (synthetic copies
of their exact shapes below): 4 book into Corners 10 (KEEP +
SUPPORTED + edge >= -5); 3 stay out for reasons untouched by this
fix — 2 KEEP_LABELLED (verifier label, never eligible) and 1 KEEP
but WEAKLY_SUPPORTED (audit gate, not the story block).

Phase 2 (story-first, 10 Dec 2026): the abstention is REMOVED under
GOAT_PHASE2_STORY_FIRST. The tests that pin it are flag-aware: flag
OFF pins the behaviour above, flag ON pins the removal (a corners
disagreement is genuine and fail-closed like any other family's).

Run from the slice staging dir:
    python3 -m unittest test_fix3_c9_corners_abstention -v
Stdlib only; synthetic verdicts throughout — no live files, no proof
files, no booking.
"""
import copy
import json
import os
import sys
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import goat_merge  # noqa: E402
import slip_builder  # noqa: E402

ABSTAIN = "story_abstains:corners_no_view"

FLAG = "GOAT_PHASE2_STORY_FIRST"


def flag_on():
    return mock.patch.dict(os.environ, {FLAG: "1"})


def flag_off():
    return mock.patch.dict(os.environ, {FLAG: ""})


def _corners_verdict(event_id="sr:match:72723370",
                     market="Away Team Total Corners",
                     outcome="Over 3.5", odds=2.05, edge=2.6,
                     story_pick=None, story_disagrees=True,
                     action="KEEP", audit="SUPPORTED", combined=68.08):
    """One synthetic corners verdict in the proof-run-3 shape: the
    batch drivers never record story_pick (it is null on all 229
    merged verdicts), so story_pick defaults to None here."""
    v = {
        "eventId": event_id, "home": "Home", "away": "Away",
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": "2026-12-04 12:00:00+01:00",
        "verdict": "SELECTION", "market": market,
        "market_id": "5", "specifier": "total=3.5",
        "market_family": "corners", "outcome": outcome,
        "odds": odds, "raw_prob": 63.2, "combined_score": combined,
        "confidence": 65, "implied_prob": 100.0 / odds,
        "value_edge": edge, "thin_data": False,
        "early_pass_done": None, "pivoted": False,
        "story_disagrees": story_disagrees,
        "story_pick": story_pick,
        # Audit 18 Dec 2026: corners legs need a sourced lambda.
        "corners_lambda": {"home": 5.8, "away": 3.7, "total": 9.5,
                           "source": "last-5, n=5, synthetic"},
        "goal_verifier": {
            "action": action,
            "agreement": {"agree": False, "distance_pts": -34.0,
                          "evidence": "synthetic",
                          "story_pick": {"market": "GG/NG",
                                         "outcome": "Yes", "odds": 1.57,
                                         "specifier": ""}},
            "evidence_audit": {"verdict": audit, "delta_pts": 1.3,
                               "evidence": "synthetic", "flags": [],
                               "recomputed_prob": 64.5},
            "reason": "synthetic",
        },
    }
    return v


# The 7 proof-run-3 corners picks, exact shapes (market/outcome/odds/
# calibrated edge / verifier action / audit verdict), from PROOF3.md.
PROOF3_CORNERS = [
    # (eventId, market, outcome, odds, edge, action, audit, combined)
    ("sr:match:72796152", "Home Team Total Corners", "Over 3.5",
     1.81, 6.7, "KEEP_LABELLED", "SUPPORTED", 78.05),
    ("sr:match:72723370", "Away Team Total Corners", "Over 3.5",
     2.05, 2.6, "KEEP", "SUPPORTED", 68.08),
    ("sr:match:72514030", "Away Team Total Corners", "Over 3.5",
     1.39, -4.0, "KEEP", "WEAKLY_SUPPORTED", 56.62),
    ("sr:match:72345614", "Home Team Total Corners", "Over 3.5",
     1.68, -2.5, "KEEP_LABELLED", "SUPPORTED", 51.52),
    ("sr:match:73093196", "Home Team Total Corners", "Over 4.5",
     1.41, 3.8, "KEEP", "SUPPORTED", 70.14),
    ("sr:match:71945446", "Home Team Total Corners", "Over 4.5",
     2.15, 15.2, "KEEP", "SUPPORTED", 82.5),
    ("sr:match:72036342", "Home Team Total Corners", "Over 2.5",
     1.48, 4.8, "KEEP", "SUPPORTED", 73.89),
]


class TestMergeAbstention(unittest.TestCase):
    # Phase 2 (story-first, 10 Dec 2026): the abstention tests below
    # are flag-aware. Flag OFF pins the fix-round-3 behaviour (a
    # corners pick vs a non-corners story abstains, never disagrees).
    # Flag ON pins the removal: the same pick is a genuine
    # disagreement ("unresolved", fail-closed like any other family)
    # unless an explicit reason records engine_stands.
    def test_corners_pick_with_no_story_pick_on_record_abstains(self):
        # The live pipeline shape: story_pick is null on every merged
        # verdict (drivers never write it).
        with flag_off():
            v = _corners_verdict(story_pick=None)
            self.assertEqual(goat_merge._resolve_story(v), ABSTAIN)
            self.assertEqual(v["story_resolution"], ABSTAIN)
        with flag_on():
            v = _corners_verdict(story_pick=None)
            self.assertEqual(goat_merge._resolve_story(v), "unresolved")
            self.assertEqual(v["story_resolution"], "unresolved")

    def test_corners_pick_vs_non_corners_story_pick_abstains(self):
        with flag_off():
            v = _corners_verdict(
                story_pick={"market": "Double Chance",
                            "outcome": "Draw or Away"})
            self.assertEqual(goat_merge._resolve_story(v), ABSTAIN)
        with flag_on():
            v = _corners_verdict(
                story_pick={"market": "Double Chance",
                            "outcome": "Draw or Away"})
            self.assertEqual(goat_merge._resolve_story(v), "unresolved")

    def test_corners_pick_vs_corners_story_pick_stays_unresolved(self):
        # Genuine corners-vs-corners disagreement: the story DID have
        # a corners view, so this must NOT abstain.
        v = _corners_verdict(
            story_pick={"market": "Away Team Total Corners",
                        "outcome": "Over 4.5"})
        self.assertEqual(goat_merge._resolve_story(v), "unresolved")

    def test_corners_pick_matching_story_pick_still_moves_to_story(self):
        v = _corners_verdict(
            story_pick={"market": "Away Team Total Corners",
                        "outcome": "Over 3.5"})
        self.assertEqual(goat_merge._resolve_story(v), "moved_to_story")

    def test_non_corners_pick_never_abstains(self):
        # D-d unchanged for genuine disagreements: a totals pick with
        # no story pick on record still blocks.
        v = _corners_verdict()
        v["market"] = "Over/Under"
        v["outcome"] = "Over 1.5"
        v["market_family"] = "totals"
        self.assertEqual(goat_merge._resolve_story(v), "unresolved")

    def test_corners_family_inferred_from_market_name(self):
        # market_family missing: _infer_family must still find corners.
        # Flag OFF: the inferred corners pick abstains. Flag ON: the
        # inference still finds corners, but the resolution is a
        # genuine disagreement ("unresolved") — the abstention is gone.
        with flag_off():
            v = _corners_verdict()
            del v["market_family"]
            self.assertEqual(goat_merge._resolve_story(v), ABSTAIN)
        with flag_on():
            v = _corners_verdict()
            del v["market_family"]
            self.assertEqual(goat_merge._resolve_story(v), "unresolved")

    def test_explicit_reason_still_wins_over_abstention(self):
        v = _corners_verdict()
        v["story_resolution_reason"] = "market disagrees with story"
        self.assertEqual(
            goat_merge._resolve_story(v),
            "engine_stands:market disagrees with story")

    def test_existing_resolution_never_overwritten(self):
        v = _corners_verdict()
        v["story_resolution"] = "engine_stands:already decided"
        self.assertEqual(goat_merge._resolve_story(v),
                         "engine_stands:already decided")

    def test_no_flag_is_none(self):
        v = _corners_verdict(story_disagrees=False)
        self.assertIsNone(goat_merge._resolve_story(v))
        self.assertNotIn("story_resolution", v)

    def test_normalise_does_not_flag_abstention_for_review(self):
        # The merge flag ("story disagreement unresolved") fires only
        # for "unresolved"; an abstention is not a disagreement.
        # Flag ON: the same pick IS an unresolved disagreement, so
        # the flag fires — the abstention no longer shields it.
        with flag_off():
            v = _corners_verdict()
            out = goat_merge.normalise_verdict(v, event=None, enrichment=None)
            self.assertEqual(v["story_resolution"], ABSTAIN)
            self.assertFalse(
                any("story disagreement unresolved" in f
                    for f in out["flags"]), out["flags"])
        with flag_on():
            v = _corners_verdict()
            out = goat_merge.normalise_verdict(v, event=None, enrichment=None)
            self.assertEqual(v["story_resolution"], "unresolved")
            self.assertTrue(
                any("story disagreement unresolved" in f
                    for f in out["flags"]), out["flags"])


class TestSlipBuilderAbstention(unittest.TestCase):
    def test_abstention_releases_the_story_block(self):
        # Flag OFF: the merge records the abstention and the slip
        # builder releases the block. Flag ON (Phase 2): the merge
        # records "unresolved" instead, so the block stands — the
        # abstention release is gone with the abstention.
        with flag_off():
            ok, reason = slip_builder.story_check(
                _corners_verdict(story_pick=None))
            # No resolution yet: still blocked (the merge must record it).
            self.assertFalse(ok)
            self.assertEqual(reason, "story_disagrees_unresolved")
            v = _corners_verdict(story_pick=None)
            goat_merge._resolve_story(v)
            ok, reason = slip_builder.story_check(v)
            self.assertTrue(ok)
            self.assertIsNone(reason)
        with flag_on():
            v = _corners_verdict(story_pick=None)
            goat_merge._resolve_story(v)
            self.assertEqual(v["story_resolution"], "unresolved")
            ok, reason = slip_builder.story_check(v)
            self.assertFalse(ok)
            self.assertEqual(reason, "story_disagrees_unresolved")

    def test_abstention_prefix_is_the_release_word(self):
        self.assertEqual(slip_builder.STORY_RESOLUTION_ABSTAINS_PREFIX,
                         "story_abstains:")
        v = _corners_verdict()
        v["story_resolution"] = ABSTAIN
        ok, _ = slip_builder.story_check(v)
        self.assertTrue(ok)

    def test_genuine_disagreements_still_block(self):
        # Non-corners pick, unresolved: blocked, honest reason.
        v = _corners_verdict()
        v["market"] = "Over/Under"
        v["outcome"] = "Over 1.5"
        v["market_family"] = "totals"
        goat_merge._resolve_story(v)
        ok, reason = slip_builder.story_check(v)
        self.assertFalse(ok)
        self.assertEqual(reason, "story_disagrees_unresolved")
        # Corners-vs-corners, unresolved: blocked too.
        v2 = _corners_verdict(
            story_pick={"market": "Away Team Total Corners",
                        "outcome": "Over 4.5"})
        goat_merge._resolve_story(v2)
        ok, reason = slip_builder.story_check(v2)
        self.assertFalse(ok)
        self.assertEqual(reason, "story_disagrees_unresolved")

    def test_other_resolutions_unchanged(self):
        v = _corners_verdict()
        v["story_resolution"] = "moved_to_story"
        self.assertTrue(slip_builder.story_check(v)[0])
        v["story_resolution"] = "engine_stands: stale story"
        self.assertTrue(slip_builder.story_check(v)[0])
        v["story_resolution"] = "pending"
        ok, reason = slip_builder.story_check(v)
        self.assertFalse(ok)
        self.assertEqual(reason, "story_resolution_unrecognised:pending")

    def test_no_flag_still_passes(self):
        v = _corners_verdict(story_disagrees=False)
        self.assertTrue(slip_builder.story_check(v)[0])


class TestProof3CornersEndToEnd(unittest.TestCase):
    """Merge -> eligibility, on synthetic copies of the 7 proof-run-3
    corners picks. Labels penalty-rank the legs. They do not fence
    a leg out on their own."""

    # Corners eligibility mechanism: corners legs are eligible only
    # while the corners flag is ON (14 Dec 2026 flag-OFF exclusion
    # returns corners_flag_off / zero corners legs, pinned in
    # test_board_fix_14dec). The story-first flag varies inside
    # each test; the corners flag is ON throughout this class.
    def setUp(self):
        self._corners_env = mock.patch.dict(
            os.environ, {"GOAT_BATCHC_CORNERS_NB": "1",
             "GOAT_CORNERS_PROOF_FILE": os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "corners_proof_passing.json")})
        self._corners_env.start()
        self.addCleanup(self._corners_env.stop)

    def _run(self, row):
        eid, market, outcome, odds, edge, action, audit, combined = row
        v = _corners_verdict(
            event_id=eid, market=market, outcome=outcome, odds=odds,
            edge=edge, action=action, audit=audit,
            story_pick=None, combined=combined)
        v["specifier"] = "total=%s" % outcome.split()[-1]
        goat_merge._resolve_story(v)
        return v, slip_builder.eligibility(v, {})

    def test_four_bookable_corners_legs_become_eligible(self):
        # Phase 5 eligibility (11 Dec 2026): an unresolved story
        # disagreement is a model label, not a veto — the bookable
        # legs are eligible flag OFF (abstention) and ON alike.
        for flag_ctx, resolution in ((flag_off(), ABSTAIN),
                                     (flag_on(), "unresolved")):
            with flag_ctx:
                for row in [PROOF3_CORNERS[i] for i in (1, 4, 5, 6)]:
                    v, (ok, reason) = self._run(row)
                    self.assertEqual(v["story_resolution"], resolution, row)
                    self.assertTrue(ok, (row, reason))
                    self.assertEqual(reason, "eligible")

    def test_labelled_and_weakly_supported_legs_stay_out(self):
        # Phase 5 alignment: KEEP_LABELLED model labels and
        # WEAKLY_SUPPORTED audits are labelled-but-eligible.
        for flag_ctx, resolution in ((flag_off(), ABSTAIN),
                                     (flag_on(), "unresolved")):
            with flag_ctx:
                for row in PROOF3_CORNERS:
                    if row[0] not in ("sr:match:72796152",
                                      "sr:match:72345614",
                                      "sr:match:72514030"):
                        continue
                    v, (ok, reason) = self._run(row)
                    self.assertEqual(v["story_resolution"], resolution, row)
                    self.assertTrue(ok, (row, reason))

    def test_corners_10_takes_the_four_eligible_legs(self):
        # All 7 proof corners legs are eligible under Phase 5
        # eligibility; Corners 10 fills ranked by calibrated edge.
        # Test-change-reason: Peter discarded the clean floor
        # fence on 24 Dec 2026 at 11:22 WAT. The leg
        # sr:match:72514030 stamps lb_ev -0.2189, just below
        # the former -0.218 floor, so it now qualifies with a
        # below-floor label and a small ranking penalty. It
        # ranks last. It is not Lottery-only any more.
        with open(os.path.join(STAGE, "slips_config.json")) as f:
            cfg = json.load(f)
        cat = [c for c in cfg["categories"]
               if c["name"] == "corners_10"][0]
        for flag_ctx in (flag_off(), flag_on()):
            with flag_ctx:
                eligible = []
                for row in PROOF3_CORNERS:
                    v, (ok, _reason) = self._run(row)
                    if ok:
                        eligible.append(v)
                self.assertEqual(len(eligible), 7)
                legs, qualified, shortfall, _notes = \
                    slip_builder._build_top_n(cat, eligible, cfg)
                self.assertEqual(qualified, 7)
                self.assertEqual(len(legs), 7)
                self.assertTrue(all(l["market_family"] == "corners"
                                    for l in legs))
                self.assertEqual(legs[0]["eventId"], "sr:match:71945446")
                below = legs[-1]
                self.assertEqual(below["eventId"], "sr:match:72514030")
                self.assertAlmostEqual(below["lb_ev"], -0.2189,
                                       places=4)
                self.assertTrue(below["below_clean_floor"])
                self.assertAlmostEqual(
                    below["clean_floor_penalty_pts"], 0.09, places=4)
                self.assertTrue(all(
                    not leg["below_clean_floor"] for leg in legs[:-1]))


if __name__ == "__main__":
    unittest.main()
