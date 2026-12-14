"""F-332: NO_BET reason-code enum completeness.

board_gate emitted "coherence_gate" (F-326) while neither
validate_board.NO_BET_CODES nor merge_main.PERMITTED_NB_CODES listed
it, so coherence-blocked NO_BETs failed R21/merge permanently. The
enum now lives in no_bet_codes.py only. This test statically scans
every emitter in files/*.py (literal assignments that can land in
no_bet_reason_code) and fails if any emitted code is missing from
the enum, or if a consumer (validator, merge, scorecard reasons)
drifts from it. A new gate code must be registered in
no_bet_codes.py in the same change that emits it.

Run: python3 -m unittest tests.test_no_bet_codes_enum -v (from files/)
"""
import ast
import datetime
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

from no_bet_codes import NO_BET_CODES  # noqa: E402

# Names whose literal string value can land in no_bet_reason_code:
# direct field, batch-driver _nb_code, board_gate code/bucket (bucket
# is copied into the code at board_gate apply_board_gate), and the
# D-42 module constants.
_EMITTER_NAMES = {"no_bet_reason_code", "_nb_code", "code", "bucket",
                  "D42_NON_SENIOR_CODE", "D42_NO_STORY_CODE"}


def _literal_str(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def emitted_codes():
    """{code: [file:line]} for every literal emitter in files/*.py."""
    found = {}
    for name in sorted(os.listdir(PARENT)):
        if not name.endswith(".py"):
            continue
        path = os.path.join(PARENT, name)
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), path)
        for node in ast.walk(tree):
            targets, value = [], None
            if isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            elif isinstance(node, ast.AnnAssign):
                targets, value = [node.target], node.value
            elif isinstance(node, ast.Dict):
                for k, v in zip(node.keys, node.values):
                    if _literal_str(k) == "no_bet_reason_code":
                        code = _literal_str(v)
                        if code:
                            found.setdefault(code, []).append(
                                "%s:%d" % (name, v.lineno))
                continue
            else:
                continue
            if value is None:
                continue
            # bucket, code = "no_value", "coherence_gate" tuple form.
            if (len(targets) == 1 and isinstance(targets[0], ast.Tuple)
                    and isinstance(value, ast.Tuple)):
                pairs = zip(targets[0].elts, value.elts)
            else:
                pairs = [(t, value) for t in targets]
            for target, val in pairs:
                tname = None
                if isinstance(target, ast.Name):
                    tname = target.id
                elif (isinstance(target, ast.Subscript)
                      and _literal_str(target.slice)
                      == "no_bet_reason_code"):
                    tname = "no_bet_reason_code"
                elif isinstance(target, ast.keyword):
                    tname = target.arg
                if tname not in _EMITTER_NAMES:
                    continue
                # Only gate modules assign bare code/bucket; elsewhere
                # those names are unrelated locals.
                if tname in ("code", "bucket") and name != "board_gate.py":
                    continue
                code = _literal_str(val)
                if code:
                    found.setdefault(code, []).append(
                        "%s:%d" % (name, val.lineno))
            # Keyword form: verdict(..., no_bet_reason_code="x").
            for kw in getattr(node, "keywords", []) or []:
                if kw.arg == "no_bet_reason_code":
                    code = _literal_str(kw.value)
                    if code:
                        found.setdefault(code, []).append(
                            "%s:%d" % (name, kw.value.lineno))
        # classify_bucket returns become codes (board_gate line ~684).
        if name == "board_gate.py":
            for node in ast.walk(tree):
                if (isinstance(node, ast.FunctionDef)
                        and node.name == "classify_bucket"):
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Return):
                            code = _literal_str(sub.value)
                            if code:
                                found.setdefault(code, []).append(
                                    "%s:%d" % (name, sub.lineno))
    return found


class EnumCompletenessTests(unittest.TestCase):
    def test_coherence_gate_registered(self):
        self.assertIn("coherence_gate", NO_BET_CODES)

    def test_every_emitted_code_is_registered(self):
        emitted = emitted_codes()
        # The scan must actually see the known emitters, or it is
        # vacuously green.
        for known in ("coherence_gate", "edge_quarantine",
                      "longshot_watch", "story_value_conflict",
                      "d42_non_senior",
                      "d42_no_story", "kicked_off", "data_void",
                      "no_markets", "no_data", "no_value",
                      "nonsenior_thin", "data_honesty_gate"):
            self.assertIn(known, emitted, "scan missed emitter %s" % known)
        # F-351 C-plus: the Phase-3 edge gate is removed upstream,
        # so no_positive_edge is no longer emitted anywhere (it
        # stays registered in the enum for historical boards).
        self.assertNotIn("no_positive_edge", emitted)
        self.assertIn("no_positive_edge", NO_BET_CODES)
        # 14 Dec 2026: a gone shipped market gets a replacement
        # assigned (C-plus); odds_check_gate is no longer emitted
        # anywhere and stays registered for historical boards.
        self.assertNotIn("odds_check_gate", emitted)
        self.assertIn("odds_check_gate", NO_BET_CODES)
        missing = {c: where for c, where in emitted.items()
                   if c not in NO_BET_CODES}
        self.assertEqual(missing, {},
                         "emitted NO_BET codes missing from "
                         "no_bet_codes.NO_BET_CODES: %r" % missing)

    def test_validator_enum_is_single_source(self):
        import validate_board
        self.assertEqual(set(validate_board.NO_BET_CODES),
                         set(NO_BET_CODES))

    def test_merge_enum_is_single_source(self):
        # merge_main runs merge code at import; read its source
        # instead of importing it.
        with open(os.path.join(PARENT, "merge_main.py"),
                  encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("from no_bet_codes import NO_BET_CODES as "
                      "PERMITTED_NB_CODES", src)
        self.assertNotIn("PERMITTED_NB_CODES = {", src)

    def test_scorecard_reasons_cover_enum(self):
        import build_scorecard
        self.assertEqual(set(build_scorecard.NO_BET_REASONS),
                         set(NO_BET_CODES))

    def test_board_gate_coherence_labels_not_no_bet(self):
        # F-351 C-plus dynamic: a coherence-violating selection
        # with data and markets is labelled and penalty-ranked,
        # never NO_BET, so it carries no no-bet code at all.
        import board_gate
        v = {"eventId": "sr:match:12345678", "home": "A", "away": "B",
             "verdict": "SELECTION", "level": "Senior",
             "market": "1X2", "outcome": "Home", "odds": 1.50,
             "market_family": "1x2", "confidence": 80.0,
             "raw_prob": 60.0, "implied_prob": 66.7,
             "value_edge": 13.3, "raw_edge": -6.7,
             "thin_data": False, "data_score": 90,
             "score_breakdown": {"data": 90, "news": 100},
             "story_data_100": 90, "story_thin_data": False,
             "story_pick": {"market": "1X2", "outcome": "Home"},
             "odds_check": {"market": "1X2", "outcome": "Home",
                            "book_odds": 1.50},
             "odds_retrieved_at": datetime.datetime.now(
                 datetime.timezone.utc).isoformat()}
        board_gate.apply_board_gate([v])
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertIn("raw_edge_nonpositive", v["gate_labels"])
        self.assertIn("negative_ev", v["gate_labels"])
        self.assertGreater(v["ranking_penalty_pts"], 0)
        self.assertIsNone(v["no_bet_reason_code"])
        # The genuine no-data exception still emits a registered
        # code: strip every data score and the fixture is NO_BET.
        v2 = dict(v, score_breakdown=None, story_data_100=None,
                  data_score_published=None, verdict_data_score=None)
        v2.pop("gate_labels", None)
        board_gate.apply_board_gate([v2])
        self.assertEqual(v2["verdict"], "NO_BET")
        self.assertIn(v2["no_bet_reason_code"], NO_BET_CODES)


if __name__ == "__main__":
    unittest.main()
