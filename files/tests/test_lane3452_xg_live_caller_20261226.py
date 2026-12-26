"""Lane 3452: expected goals must land through the live caller.

The lane 3241 limit: the parser-shape writer trusted accepted
status, and the live caller excluded xg from its gap fields, so
an accepted expected-goals gap entry landed nowhere and an
unvalidated one would have written unchecked. These tests pin
both halves: the writer revalidates before writing, and the
live caller admits xg entries, counts consumption once, and
names rejections instead of dropping them silently.
"""
import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_gapfill as agf  # noqa: E402
import google_ai_mode as gam  # noqa: E402


def _event():
    return {"eventId": "sr:match:3452001", "home": "Alpha FC",
            "away": "Beta FC", "league": "Synthetic League",
            "kickoff_wat": "2026-12-27T18:00:00+01:00", "stats": {}}


def _xg_entry(side, team, xgf=1.62, xga=0.94, n=12):
    return {"eventId": "sr:match:3452001", "field": "xg",
            "side": side, "team": team, "status": "accepted",
            "value": {"team": team, "xg_for_per_match": xgf,
                      "xg_against_per_match": xga,
                      "matches_sample": n}}


class WriterDefenceTest(unittest.TestCase):
    def test_out_of_bounds_accepted_value_never_writes(self):
        ev = _event()
        trace = agf.apply_gapfill(ev, [
            _xg_entry("home", "Alpha FC", xgf=9.9)])
        self.assertNotIn("xg", ev)
        self.assertEqual(trace[0]["status"], "quarantined")
        self.assertFalse(trace[0]["consumed"])
        self.assertEqual(trace[0]["written_to"], [])

    def test_wrong_team_accepted_value_never_writes(self):
        ev = _event()
        trace = agf.apply_gapfill(ev, [
            _xg_entry("home", "Gamma FC")])
        self.assertNotIn("xg", ev)
        self.assertEqual(trace[0]["status"], "quarantined")

    def test_thin_sample_accepted_value_never_writes(self):
        ev = _event()
        trace = agf.apply_gapfill(ev, [
            _xg_entry("home", "Alpha FC", n=2)])
        self.assertNotIn("xg", ev)
        self.assertEqual(trace[0]["status"], "quarantined")

    def test_boolean_values_never_write(self):
        # Lane 3482: True converts to 1.0 through float(), which
        # sits inside the lawful bounds, so without an explicit
        # boolean refusal a flag would write as a measurement.
        for kwargs in ({"xgf": True}, {"xga": True}, {"n": True}):
            with self.subTest(**kwargs):
                ev = _event()
                trace = agf.apply_gapfill(ev, [
                    _xg_entry("home", "Alpha FC", **kwargs)])
                self.assertNotIn("xg", ev)
                self.assertEqual(trace[0]["status"], "quarantined")
                self.assertEqual(trace[0]["quarantine_reasons"],
                                 ["xg_value_not_measurement"])
                self.assertFalse(trace[0]["consumed"])

    def test_huge_integer_values_quarantine_not_crash(self):
        # Lane 3482: float() on a huge integer raises
        # OverflowError. The writer must refuse by name, never
        # crash the gap landing.
        for kwargs in ({"xgf": 10 ** 400}, {"xga": 10 ** 400},
                       {"n": 10 ** 400}):
            with self.subTest(field=list(kwargs)[0]):
                ev = _event()
                trace = agf.apply_gapfill(ev, [
                    _xg_entry("home", "Alpha FC", **kwargs)])
                self.assertNotIn("xg", ev)
                self.assertEqual(trace[0]["status"], "quarantined")
                self.assertFalse(trace[0]["consumed"])

    def test_nonfinite_values_quarantine_not_crash(self):
        # Lane 3675 review: json.loads accepts NaN and Infinity,
        # and float("nan") parses too. A non-finite sample size
        # crashed int(n) instead of quarantining by name, in
        # both the legacy shape and the proof shape.
        bad = [math.nan, math.inf, -math.inf, "nan", "inf"]
        for value in bad:
            for kwargs in ({"xgf": value}, {"xga": value},
                           {"n": value}):
                with self.subTest(**kwargs):
                    ev = _event()
                    trace = agf.apply_gapfill(ev, [
                        _xg_entry("home", "Alpha FC", **kwargs)])
                    self.assertNotIn("xg", ev)
                    self.assertEqual(trace[0]["status"],
                                     "quarantined")
                    self.assertEqual(
                        trace[0]["quarantine_reasons"],
                        ["xg_value_not_measurement"])
                    self.assertFalse(trace[0]["consumed"])
        for value in bad:
            with self.subTest(proof_n=value):
                ev = _event()
                entry = _xg_entry("home", "Alpha FC", n=value)
                entry["value"]["competition"] = "Synthetic League"
                entry["value"]["season"] = "2026"
                entry["value"]["as_of"] = "2026-12-26"
                trace = agf.apply_gapfill(ev, [entry])
                self.assertNotIn("xg", ev)
                self.assertEqual(trace[0]["status"], "quarantined")
                self.assertEqual(trace[0]["quarantine_reasons"],
                                 ["xg_value_not_measurement"])
                self.assertFalse(trace[0]["consumed"])

    def test_valid_parser_shape_still_writes(self):
        ev = _event()
        agf.apply_gapfill(ev, [
            _xg_entry("home", "Alpha FC"),
            _xg_entry("away", "Beta FC", xgf=1.21, xga=1.35)])
        self.assertEqual(ev["oracle_xg"]["home"]["xgf"], 1.62)
        self.assertTrue(ev["statscoverage"]["xg_present"])


class LiveCallerTest(unittest.TestCase):
    def _run(self, entries, event=None):
        tmp = tempfile.mkdtemp()
        root = gam.cache_root(tmp)
        root.mkdir(parents=True, exist_ok=True)
        with open(root / "gapfill_answers.json", "w") as fh:
            json.dump({"entries": entries}, fh)
        return gam.apply_backfill_to_events(
            [event or _event()], "2026-12-27", tmp)

    def test_corrupt_existing_xg_never_crashes_or_false_counts(self):
        # Lane 3675 review: existing xg as a string or list
        # crashed the writer, and a junk side counted
        # consumption for a value that landed nowhere readable.
        # The validated value replaces the unusable shape, so
        # the count is honest and the figure is readable.
        for existing in ("junk", 42, ["x"],
                         {"home": "junk"},
                         {"home": {"xgf": None}}):
            with self.subTest(existing=repr(existing)):
                ev = _event()
                ev["xg"] = existing
                result = self._run(
                    [_xg_entry("home", "Alpha FC")], event=ev)
                row = result["events"][0]
                self.assertEqual(row["xg"]["home"]["xgf"], 1.62)
                self.assertEqual(result["consumed"]["xg"], 1)

    def test_junk_other_side_never_claims_xg_present(self):
        # Lane 3675 review: a junk xgf on the other side still
        # copied into oracle_xg and set xg_present, claiming
        # presence no reader can use as a number.
        for junk in ("junk", True, math.nan, math.inf, 10 ** 400):
            with self.subTest(junk=repr(junk)):
                ev = _event()
                ev["xg"] = {"away": {"xgf": junk, "xga": 1.0,
                                      "n": 10}}
                result = self._run(
                    [_xg_entry("home", "Alpha FC"),
                     _xg_entry("away", "Beta FC",
                               xgf=1.21, xga=1.35)], event=ev)
                row = result["events"][0]
                self.assertEqual(row["xg"]["home"]["xgf"], 1.62)
                self.assertNotIn("oracle_xg", row)
                self.assertFalse(
                    (row.get("statscoverage") or {}).get(
                        "xg_present"))

        ev = _event()
        ev["xg"] = {"away": {"xgf": 1.0, "xga": 10 ** 400,
                              "n": 10}}
        result = self._run([_xg_entry("home", "Alpha FC")],
                           event=ev)
        row = result["events"][0]
        self.assertNotIn("oracle_xg", row)
        self.assertFalse(
            (row.get("statscoverage") or {}).get("xg_present"))

    def test_live_caller_lands_xg_and_counts_once(self):
        result = self._run([
            _xg_entry("home", "Alpha FC"),
            _xg_entry("away", "Beta FC", xgf=1.21, xga=1.35)])
        row = result["events"][0]
        self.assertEqual(row["xg"]["home"]["xgf"], 1.62)
        self.assertEqual(row["xg"]["home"]["src"], "backfill_xg")
        self.assertIn("xg", row["backfill_fields"])
        self.assertEqual(result["consumed"]["xg"], 1)

    def test_live_caller_names_rejected_xg(self):
        result = self._run([
            _xg_entry("home", "Alpha FC", xgf=9.9)])
        row = result["events"][0]
        self.assertNotIn("xg", row.get("xg") or {})
        self.assertIn("xg", row.get("gapfill_rejected_fields") or [])
        self.assertEqual(result["consumed"]["xg"], 0)


if __name__ == "__main__":
    unittest.main()
