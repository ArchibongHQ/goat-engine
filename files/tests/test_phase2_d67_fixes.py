"""Phase 2 story-first tests for D-67 (W5 piece): Fix-9 prose-keyed
eligibility + the early-pass story gap.

Fix-9 (files/story_selector.py, flag-gated on GOAT_PHASE2_STORY_FIRST,
default OFF): the story-candidate lookup in
apply_story_verdict_to_candidates() and the moved_to_story leg lookup
in resolve_story_disagreement() matched outcomes (and, in resolve,
markets) by EXACT STRING. A wording-only difference -- "Over 2.5
goals" vs "Over 2.5", "Home Win" vs "Home" -- made the story
candidate ineligible and the engine fell back to max-EDGE. Under the
flag the lookups key off MEANING (_outcomes_agree canonicalises
each outcome to its side / line / set; markets_agree for markets),
so same meaning + different wording is treated the same and a
wording-only difference cannot mis-fire. Flag OFF keeps exact
matching.

Early-pass gap (files/build_early_analysis.py, same flag): on
8 Dec 2026 the 3 Bolivian Division Profesional verdicts shipped
with no event record and no story record (the verdict flattened a
few event fields but never attached the event record, and the story
step runs over the main events only, so fixtures the fresh morning
sweep drops never get a story record). Under the flag every
early-pass verdict carries its event record (attached at build
time) and its story record when early_story/story_verdicts.json
carries one; a verdict with no story record is flagged on the
verdict (story_record_missing) and recorded in
early_story_gaps.json, so it ships flagged, never silently
complete. Flag OFF: today's verdict shape, byte-identical.

Run targeted only (the coordinator runs the full suite serialized):
  cd files && python3 -m unittest tests.test_phase2_d67_fixes -v
The end-to-end class runs the early driver as a subprocess on a
scratch copy of the 2 Dec early events (read-only source); it
writes only into tempfile run dirs. No network, no randomness.
"""
import ast
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

FLAG = "GOAT_PHASE2_STORY_FIRST"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ss = _load("story_selector_phase2_d67", os.path.join(PARENT, "story_selector.py"))

DRIVER = os.path.join(PARENT, "build_early_analysis.py")
DEC02_EVENTS = "/home/hatch/workspace/daily-runs/2026-12-02/early_events.json"


class _FlagCase(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.get(FLAG)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop(FLAG, None)
        else:
            os.environ[FLAG] = self._saved

    def _set_flag(self, value):
        if value is None:
            os.environ.pop(FLAG, None)
        else:
            os.environ[FLAG] = value


# ---------------------------------------------------------------- Fix-9
class TestCanonicalOutcome(_FlagCase):
    """_outcomes_agree: same meaning + different wording agrees;
    different meaning disagrees. (Flag-independent pure helper.)"""

    def test_same_meaning_different_wording_agrees(self):
        pairs = [
            ("Over 2.5", "Over 2.5 goals"),
            ("Over 2.5", "Over 2.50"),
            ("Over 2.5", "over 2.5"),
            ("Over 2.5", "o 2.5"),
            ("Home", "Home Win"),
            ("Home", "1"),
            ("Away", "Away Win"),
            ("Draw", "X"),
            ("Home or Draw", "1X"),
            ("Home or Draw", "Home/Draw"),
            ("Draw or Away", "X2"),
            ("Yes", "GG Yes"),
            ("Yes", "BTTS Yes"),
            ("Away (+1.0)", "Away +1.0"),
            ("Home (-0.5)", "Home -0.5"),
            ("1-3", "1 - 3"),
            ("  Over  2.5  ", "Over 2.5"),
        ]
        for a, b in pairs:
            with self.subTest(a=a, b=b):
                self.assertTrue(ss._outcomes_agree(a, b))
                self.assertTrue(ss._outcomes_agree(b, a))

    def test_different_meaning_disagrees(self):
        pairs = [
            ("Over 2.5", "Over 3.5"),
            ("Over 2.5", "Under 2.5"),
            ("Home", "Away"),
            ("Home", "Draw"),
            ("Home or Draw", "Draw or Away"),
            ("Home or Draw", "Home or Away"),
            ("Yes", "No"),
            ("Away (+1.0)", "Away (+1.5)"),
            ("Away (+1.0)", "Home (+1.0)"),
            ("1-3", "2-4"),
        ]
        for a, b in pairs:
            with self.subTest(a=a, b=b):
                self.assertFalse(ss._outcomes_agree(a, b))
                self.assertFalse(ss._outcomes_agree(b, a))

    def test_missing_outcome_never_agrees(self):
        self.assertFalse(ss._outcomes_agree(None, "Over 2.5"))
        self.assertFalse(ss._outcomes_agree("Over 2.5", None))
        self.assertFalse(ss._outcomes_agree("", "Over 2.5"))


class TestFix9Apply(_FlagCase):
    """apply_story_verdict_to_candidates: a wording-only outcome
    difference must not make the story candidate ineligible."""

    def _cands(self, story_outcome_wording):
        # Max-EDGE candidate first (edge 6.0), story candidate second
        # (edge 4.0): 2 pts behind, inside the 5-pt near-tie window,
        # so the story candidate wins IFF it is found eligible.
        return [
            {"market": "Over/Under", "outcome": "Over 1.5",
             "value_edge": 6.0, "raw_prob": 60.0},
            {"market": "Over/Under", "outcome": "Over 2.5",
             "value_edge": 4.0, "raw_prob": 65.0},
        ]

    def _verdict(self, wording):
        return {"market": "Over/Under", "outcome": wording}

    def test_wording_difference_misfires_off(self):
        self._set_flag(None)
        winner, expl = ss.apply_story_verdict_to_candidates(
            self._cands("Over 2.5 goals"), self._verdict("Over 2.5 goals"))
        # Exact-string match: "Over 2.5 goals" != "Over 2.5", so the
        # story candidate is not found and max-EDGE wins.
        self.assertEqual(winner["outcome"], "Over 1.5")
        self.assertEqual(expl["rule"], "max_edge")
        self.assertEqual(expl["note"],
                         "story market has no eligible candidate")

    def test_same_meaning_different_wording_wins_on(self):
        self._set_flag("1")
        winner, expl = ss.apply_story_verdict_to_candidates(
            self._cands("Over 2.5 goals"), self._verdict("Over 2.5 goals"))
        self.assertEqual(winner["outcome"], "Over 2.5")
        self.assertEqual(expl["rule"], "story_pick")
        self.assertAlmostEqual(expl["gap_pts"], 2.0, places=6)

    def test_wording_variants_give_same_winner_on(self):
        self._set_flag("true")
        winners = []
        for wording in ("Over 2.5", "Over 2.5 goals", "Over 2.50",
                        "over 2.5"):
            winner, expl = ss.apply_story_verdict_to_candidates(
                self._cands(wording), self._verdict(wording))
            winners.append((winner["outcome"], expl["rule"]))
        self.assertTrue(all(w == ("Over 2.5", "story_pick")
                            for w in winners),
                        winners)

    def test_genuinely_different_outcome_still_not_matched_on(self):
        self._set_flag("1")
        winner, expl = ss.apply_story_verdict_to_candidates(
            self._cands("Over 3.5"), self._verdict("Over 3.5"))
        # Over 3.5 is a different line, not a wording variant: the
        # story candidate is still not found.
        self.assertEqual(winner["outcome"], "Over 1.5")
        self.assertEqual(expl["rule"], "max_edge")
        self.assertEqual(expl["note"],
                         "story market has no eligible candidate")

    def test_exact_wording_unchanged_on(self):
        # The old exact-match case still works under the flag.
        self._set_flag("yes")
        winner, expl = ss.apply_story_verdict_to_candidates(
            self._cands("Over 2.5"), self._verdict("Over 2.5"))
        self.assertEqual(winner["outcome"], "Over 2.5")
        self.assertEqual(expl["rule"], "story_pick")


class TestFix9Resolve(_FlagCase):
    """resolve_story_disagreement moved_to_story: the leg lookup keys
    off meaning under the flag, exact wording when OFF."""

    def _verdict(self, story_market, story_outcome):
        return {
            "story_verdict": {"market": story_market,
                              "outcome": story_outcome},
            "selection": {"market": "Over/Under", "outcome": "Over 1.5",
                          "story": "GOALS"},
            "legs": [
                {"market": "Over/Under", "outcome": "Over 1.5",
                 "story": "GOALS"},
                {"market": "Over/Under", "outcome": "Over 2.5",
                 "story": "GOALS"},
            ],
        }

    def test_wording_difference_raises_off(self):
        self._set_flag(None)
        v = self._verdict("Over/Under", "Over 2.5 goals")
        with self.assertRaises(ValueError):
            ss.resolve_story_disagreement(v, "moved_to_story")

    def test_wording_difference_moves_on(self):
        self._set_flag("1")
        v = self._verdict("Over/Under", "Over 2.5 goals")
        out = ss.resolve_story_disagreement(v, "moved_to_story")
        self.assertEqual(out["selection"]["outcome"], "Over 2.5")
        self.assertEqual(out["story_resolution"], "moved_to_story")
        # Input untouched (resolve returns a NEW verdict).
        self.assertEqual(v["selection"]["outcome"], "Over 1.5")

    def test_market_family_agreement_moves_on(self):
        # Goal Bounds story covers the Excluded Goals engine market
        # (markets_agree) -- exact matching can never find that leg.
        self._set_flag("1")
        v = {
            "story_verdict": {"market": "Goal Bounds", "outcome": "1-3"},
            "selection": {"market": "Over/Under", "outcome": "Over 1.5",
                          "story": "GOALS"},
            "legs": [
                {"market": "Over/Under", "outcome": "Over 1.5",
                 "story": "GOALS"},
                {"market": "Excluded Goals", "outcome": "1-3",
                 "story": "GOAL_BOUNDS"},
            ],
        }
        out = ss.resolve_story_disagreement(v, "moved_to_story")
        self.assertEqual(out["selection"]["market"], "Excluded Goals")
        self.assertEqual(out["selection"]["outcome"], "1-3")

    def test_market_family_agreement_raises_off(self):
        self._set_flag(None)
        v = {
            "story_verdict": {"market": "Goal Bounds", "outcome": "1-3"},
            "selection": {"market": "Over/Under", "outcome": "Over 1.5",
                          "story": "GOALS"},
            "legs": [
                {"market": "Excluded Goals", "outcome": "1-3",
                 "story": "GOAL_BOUNDS"},
            ],
        }
        with self.assertRaises(ValueError):
            ss.resolve_story_disagreement(v, "moved_to_story")


# ------------------------------------------------------- early-pass gap
def _read_driver():
    with open(DRIVER) as f:
        return f.read()


def _early_helpers():
    """Exec only the two pure D-67 helpers out of the driver source
    (the driver is a script: importing it would run the whole
    analysis) -- the test_fix2_f8.py pattern."""
    tree = ast.parse(_read_driver())
    ns = {"os": os, "json": json}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in (
                "load_early_story_verdicts",
                "attach_early_verdict_records"):
            exec(compile(ast.Module(body=[node], type_ignores=[]),
                         DRIVER, "exec"), ns)
    assert "load_early_story_verdicts" in ns, (
        "load_early_story_verdicts missing from build_early_analysis.py")
    assert "attach_early_verdict_records" in ns, (
        "attach_early_verdict_records missing from build_early_analysis.py")
    return ns["load_early_story_verdicts"], ns["attach_early_verdict_records"]


class TestAttachHelper(unittest.TestCase):
    """attach_early_verdict_records: event attached, story attached
    when present, missing story flagged + returned in the gap list."""

    def test_event_and_story_attached_when_present(self):
        _, attach = _early_helpers()
        verdicts = [{"eventId": "sr:match:1", "market": "1X2"}]
        events = {"sr:match:1": {"eventId": "sr:match:1",
                                 "home": "A", "away": "B"}}
        stories = {"sr:match:1": {"eventId": "sr:match:1",
                                  "market": "1X2", "outcome": "Home"}}
        gaps = attach(verdicts, events, stories)
        self.assertEqual(gaps, [])
        self.assertEqual(verdicts[0]["event"], events["sr:match:1"])
        self.assertEqual(verdicts[0]["story_verdict"],
                         stories["sr:match:1"])
        self.assertNotIn("story_record_missing", verdicts[0])

    def _attach_with_story_pick(self, verdict, story_pick):
        _, attach = _early_helpers()
        verdicts = [dict(verdict, eventId="sr:match:1")]
        stories = {"sr:match:1": {"eventId": "sr:match:1",
                                  "story_pick": story_pick}}
        self.assertEqual(attach(verdicts, {}, stories), [])
        return verdicts[0]

    def test_story_pick_lifted_exact_match(self):
        # Board gate reads story_pick and alignment flags at verdict
        # top level, not nested under story_verdict.
        v = self._attach_with_story_pick(
            {"market": "1X2", "outcome": "Home"},
            {"market": "1x2", "outcome": " home "})
        self.assertEqual(v["story_pick"],
                         {"market": "1x2", "outcome": " home "})
        self.assertIs(v["story_exact_match"], True)
        self.assertIs(v["story_aligned_fallthrough"], False)
        self.assertIs(v["story_disagrees"], False)

    def test_story_pick_lifted_aligned_fallthrough(self):
        v = self._attach_with_story_pick(
            {"market": "Over/Under", "outcome": "Over 1.5",
             "story_fallthrough": [
                 {"chosen": True, "matched": True,
                  "market": "Over/Under", "outcome": "Over 1.5"}]},
            {"market": "1X2", "outcome": "Home"})
        self.assertEqual(v["story_pick"]["market"], "1X2")
        self.assertIs(v["story_exact_match"], False)
        self.assertIs(v["story_aligned_fallthrough"], True)
        self.assertIs(v["story_disagrees"], False)

    def test_story_pick_lifted_disagrees(self):
        v = self._attach_with_story_pick(
            {"market": "Over/Under", "outcome": "Over 1.5"},
            {"market": "1X2", "outcome": "Home"})
        self.assertEqual(v["story_pick"]["outcome"], "Home")
        self.assertIs(v["story_exact_match"], False)
        self.assertIs(v["story_aligned_fallthrough"], False)
        self.assertIs(v["story_disagrees"], True)
        self.assertEqual(v["story_fallthrough"], [])

    def test_opposite_side_fallthrough_disagrees(self):
        # Canonical story_gate.aligned_fallthrough requires the
        # fall-through leg on the same side as the story pick; an
        # opposite-side chosen+matched entry is unaligned, and the
        # printed flags must not read aligned (validator truthfulness).
        import story_gate
        v = self._attach_with_story_pick(
            {"verdict": "SELECTION", "market": "1X2", "outcome": "Away",
             "story_fallthrough": [
                 {"chosen": True, "matched": True,
                  "market": "1X2", "outcome": "Away"}]},
            {"market": "1X2", "outcome": "Home"})
        self.assertIs(v["story_exact_match"], False)
        self.assertIs(v["story_aligned_fallthrough"], False)
        self.assertIs(v["story_disagrees"], True)
        self.assertEqual(story_gate.violations(v), ["story_unaligned"])

    def test_exact_with_fallthrough_not_double_counted(self):
        # story_aligned_fallthrough is fallthrough-only (aligned and
        # not exact), matching story_gate.violations truthfulness and
        # the exact + fallthrough-only counts reconciliation.
        import story_gate
        v = self._attach_with_story_pick(
            {"verdict": "SELECTION", "market": "1X2", "outcome": "Home",
             "story_fallthrough": [
                 {"chosen": True, "matched": True,
                  "market": "1X2", "outcome": "Home"}]},
            {"market": "1X2", "outcome": "Home"})
        self.assertIs(v["story_exact_match"], True)
        self.assertIs(v["story_aligned_fallthrough"], False)
        self.assertIs(v["story_disagrees"], False)
        self.assertEqual(story_gate.violations(v), [])

    def test_chosen_unmatched_fallthrough_not_aligned(self):
        v = self._attach_with_story_pick(
            {"market": "Over/Under", "outcome": "Over 1.5",
             "story_fallthrough": [
                 {"chosen": True, "matched": False,
                  "market": "Over/Under", "outcome": "Over 1.5"}]},
            {"market": "1X2", "outcome": "Home"})
        self.assertIs(v["story_exact_match"], False)
        self.assertIs(v["story_aligned_fallthrough"], False)
        self.assertIs(v["story_disagrees"], True)

    def test_internal_double_space_exact_match(self):
        v = self._attach_with_story_pick(
            {"market": "Over  /  Under", "outcome": "Over  1.5"},
            {"market": "over / under", "outcome": "over 1.5"})
        self.assertIs(v["story_exact_match"], True)
        self.assertIs(v["story_aligned_fallthrough"], False)
        self.assertIs(v["story_disagrees"], False)

    def test_stale_top_level_cleared_when_pick_missing(self):
        # No nested pick (marketless) or no story record at all: a
        # stale top-level story_pick/flags from an earlier attach must
        # not survive to be read as this verdict's story state.
        _, attach = _early_helpers()
        stale = {"story_pick": {"market": "1X2", "outcome": "Home"},
                 "story_exact_match": True,
                 "story_aligned_fallthrough": False,
                 "story_disagrees": False}
        verdicts = [dict(stale, eventId="sr:match:1",
                         market="1X2", outcome="Away"),
                    dict(stale, eventId="sr:match:2",
                         market="1X2", outcome="Away")]
        stories = {"sr:match:1": {"eventId": "sr:match:1",
                                  "story_pick": {"outcome": "Home"}}}
        gaps = attach(verdicts, {}, stories)
        self.assertEqual(gaps, ["sr:match:2"])
        for v in verdicts:
            for key in stale:
                self.assertNotIn(key, v)
        self.assertNotIn("story_record_missing", verdicts[0])
        self.assertIs(verdicts[1]["story_record_missing"], True)

    def test_missing_story_flagged_and_listed(self):
        _, attach = _early_helpers()
        verdicts = [{"eventId": "sr:match:1", "market": "1X2"},
                    {"eventId": "sr:match:2", "market": "1X2"}]
        events = {"sr:match:1": {"eventId": "sr:match:1"},
                  "sr:match:2": {"eventId": "sr:match:2"}}
        gaps = attach(verdicts, events, {})
        self.assertEqual(gaps, ["sr:match:1", "sr:match:2"])
        for v in verdicts:
            self.assertIs(v["story_record_missing"], True)
            self.assertIn("sr:match:", v["story_record_missing_reason"])
            # The event record still attaches even when the story
            # record is missing.
            self.assertEqual(v["event"]["eventId"], v["eventId"])
            self.assertNotIn("story_verdict", v)

    def test_missing_event_tolerated(self):
        _, attach = _early_helpers()
        verdicts = [{"eventId": "sr:match:9", "market": "1X2"}]
        gaps = attach(verdicts, {}, {})
        self.assertEqual(gaps, ["sr:match:9"])
        self.assertNotIn("event", verdicts[0])
        self.assertIs(verdicts[0]["story_record_missing"], True)


class TestLoadEarlyStoryVerdicts(unittest.TestCase):
    def test_missing_file_reports_missing(self):
        load, _ = _early_helpers()
        with tempfile.TemporaryDirectory() as tmp:
            by_id, note = load(tmp)
            self.assertEqual(by_id, {})
            self.assertEqual(note, "missing")

    def test_present_file_indexed_by_event(self):
        load, _ = _early_helpers()
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "early_story"))
            doc = {"verdicts": [
                {"eventId": "sr:match:1", "market": "1X2"},
                {"eventId": "sr:match:2", "market": "Over/Under"},
            ]}
            with open(os.path.join(tmp, "early_story",
                                   "story_verdicts.json"), "w") as f:
                json.dump(doc, f)
            by_id, note = load(tmp)
            self.assertIsNone(note)
            self.assertEqual(set(by_id), {"sr:match:1", "sr:match:2"})
            self.assertEqual(by_id["sr:match:1"]["market"], "1X2")

    def test_corrupt_file_reports_unreadable(self):
        load, _ = _early_helpers()
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "early_story"))
            with open(os.path.join(tmp, "early_story",
                                   "story_verdicts.json"), "w") as f:
                f.write("{not json")
            by_id, note = load(tmp)
            self.assertEqual(by_id, {})
            self.assertTrue(note.startswith("unreadable:"), note)


@unittest.skipIf(not os.path.exists(DEC02_EVENTS),
                 "2 Dec early events not present (read-only fixture)")
class _EarlyDriverCase(unittest.TestCase):
    """One subprocess run of the early driver on the 2 Dec overnight
    fixtures, in a scratch run dir. Subclasses set FLAG_VALUE and
    optionally seed an early story file."""

    FLAG_VALUE = None
    SEED_STORY_FOR = None  # eventId to seed a story record for, or None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="phase2_d67_e2e_")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.run_dir = os.path.join(cls.tmp, "run")
        cls.tmpdir = os.path.join(cls.tmp, "tmp")
        os.makedirs(cls.run_dir)
        os.makedirs(cls.tmpdir)
        shutil.copy(DEC02_EVENTS,
                    os.path.join(cls.run_dir, "early_events.json"))
        # Hard gate fixture: the early driver now fails closed
        # without a ready AI Mode enrichment record, so the
        # staged run carries the positive ready fixture. The
        # gate itself is unchanged.
        sys.path.insert(0, HERE)
        from hard_gate_fixture import write_ready_gate
        write_ready_gate(cls.run_dir, board_date="2026-12-02",
                         generation_id="gen1")
        if cls.SEED_STORY_FOR is not None:
            os.makedirs(os.path.join(cls.run_dir, "early_story"))
            with open(os.path.join(cls.run_dir, "early_story",
                                   "story_verdicts.json"), "w") as f:
                json.dump({"verdicts": [
                    {"eventId": cls.SEED_STORY_FOR,
                     "market": "Draw No Bet", "outcome": "Home",
                     "confidence": 70.0}]}, f)
        env = dict(os.environ, GOAT_RUN_DIR=cls.run_dir,
                   TMPDIR=cls.tmpdir)
        if cls.FLAG_VALUE is None:
            env.pop(FLAG, None)
        else:
            env[FLAG] = cls.FLAG_VALUE
        proc = subprocess.run([sys.executable, DRIVER], env=env,
                              capture_output=True, text=True, timeout=300)
        cls.proc = proc
        assert proc.returncode == 0, "driver failed:\n%s\n%s" % (
            proc.stdout[-3000:], proc.stderr[-3000:])
        assert "VALIDATION: OK - 0 errors" in proc.stdout, (
            "driver self-validation failed:\n%s" % proc.stdout[-3000:])
        with open(os.path.join(cls.run_dir,
                               "early_analysis.json")) as f:
            cls.out = json.load(f)
        with open(DEC02_EVENTS) as f:
            ev = json.load(f)
        cls.events = {e["eventId"]: e for e in (
            ev["events"] if isinstance(ev, dict) else ev)}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)


class TestEarlyDriverFlagOff(_EarlyDriverCase):
    FLAG_VALUE = None

    def test_six_verdicts_and_no_new_keys(self):
        self.assertEqual(len(self.out["verdicts"]), 6)
        for v in self.out["verdicts"]:
            with self.subTest(fixture=v["eventId"]):
                self.assertNotIn("event", v)
                self.assertNotIn("story_verdict", v)
                self.assertNotIn("story_record_missing", v)

    def test_no_gap_file_written(self):
        self.assertFalse(
            os.path.exists(os.path.join(self.run_dir,
                                        "early_story_gaps.json")))
        self.assertNotIn("D-67", self.proc.stdout)


class TestEarlyDriverFlagOnNoStory(_EarlyDriverCase):
    FLAG_VALUE = "1"

    def test_every_verdict_carries_its_event_record(self):
        self.assertEqual(len(self.out["verdicts"]), 6)
        for v in self.out["verdicts"]:
            with self.subTest(fixture=v["eventId"]):
                self.assertEqual(v["event"],
                                 self.events[v["eventId"]])

    def test_every_verdict_flagged_missing_story_and_gaps_filed(self):
        for v in self.out["verdicts"]:
            with self.subTest(fixture=v["eventId"]):
                self.assertIs(v["story_record_missing"], True)
                self.assertIn(v["eventId"],
                              v["story_record_missing_reason"])
                self.assertNotIn("story_verdict", v)
                # The verdict still ships (a SELECTION) -- flagged,
                # never silently complete.
                self.assertEqual(v["verdict"], "SELECTION")
        with open(os.path.join(self.run_dir,
                               "early_story_gaps.json")) as f:
            gaps = json.load(f)
        self.assertEqual(sorted(gaps["eventIds"]),
                         sorted(self.events))
        self.assertEqual(gaps["story_file_note"], "missing")
        self.assertIn("D-67 STORY GAP", self.proc.stdout)


class TestEarlyDriverFlagOnSeededStory(_EarlyDriverCase):
    FLAG_VALUE = "1"
    SEED_STORY_FOR = "sr:match:76990444"

    def test_seeded_verdict_carries_story_others_flagged(self):
        self.assertEqual(len(self.out["verdicts"]), 6)
        for v in self.out["verdicts"]:
            with self.subTest(fixture=v["eventId"]):
                self.assertEqual(v["event"],
                                 self.events[v["eventId"]])
                if v["eventId"] == "sr:match:76990444":
                    self.assertEqual(v["story_verdict"]["market"],
                                     "Draw No Bet")
                    self.assertNotIn("story_record_missing", v)
                else:
                    self.assertIs(v["story_record_missing"], True)
        with open(os.path.join(self.run_dir,
                               "early_story_gaps.json")) as f:
            gaps = json.load(f)
        self.assertEqual(len(gaps["eventIds"]), 5)
        self.assertNotIn("sr:match:76990444", gaps["eventIds"])
        self.assertIsNone(gaps["story_file_note"])


if __name__ == "__main__":
    unittest.main()
