"""Archive partials, 21 Dec 2026.

Five items: emitter scoped ledger extraction, extra high signal
shadow fields with registered bars, the missing three odds shadow
test supersession record, normal display families from held data,
and the live file presence checks that the sequencer proves after
merge. No board is booked or delivered by any of this.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
import consumption_ledger as cl
import extra_signal_shadow as extra
import fixture_full_data as ffd
import gismo_missing_fields as gmf
import promotion_bars as pb

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _write(directory, name, text):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


class TestEmitterScopedExtraction(unittest.TestCase):
    def test_only_emitter_code_contributes_keys(self):
        builders = "\n".join(
            "def %s():\n    return {'builder_key': 1}\n" % name
            for name in cl.EMITTER_BUILDER_FUNCTIONS)
        source = builders + """
HEADERS = {"User-Agent": "x", "fetch_only_key": 1}
coverage = {"coverage_only_key": 1}

def parse_payload():
    return {"parser_only_key": 1}

for ev in events:
    rec = {"eventId": ev["eventId"]}
    fam = {}
    internal = {"assembly_internal_key": 1}
    fam["commentary"] = {"commentary_facts": internal}
    rec["enrichment"] = fam
    enrichment[ev["eventId"]] = rec
"""
        with tempfile.TemporaryDirectory() as td:
            keys = cl.broad_extract_output_keys(
                _write(td, "enrich_v2.py", source))
        self.assertIn("commentary", keys)
        self.assertIn("commentary_facts", keys)
        self.assertIn("builder_key", keys)
        self.assertNotIn("fetch_only_key", keys)
        self.assertNotIn("coverage_only_key", keys)
        self.assertNotIn("parser_only_key", keys)
        self.assertNotIn("assembly_internal_key", keys)
        self.assertNotIn("User-Agent", keys)

    def test_missing_builder_fails_closed(self):
        source = """
for ev in events:
    rec = {}
    enrichment[ev["eventId"]] = rec
"""
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                cl.broad_extract_output_keys(
                    _write(td, "enrich_v2.py", source))

    def test_missing_assembly_loop_fails_closed(self):
        builders = "\n".join(
            "def %s():\n    return {}\n" % name
            for name in cl.EMITTER_BUILDER_FUNCTIONS)
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                cl.broad_extract_output_keys(
                    _write(td, "enrich_v2.py", builders))

    def test_real_ledger_has_zero_unexplained_dead_keys(self):
        payload = cl.build_broad_ledger(FILES)
        self.assertEqual(payload["_unexplained_dead"], [])
        self.assertEqual(cl.validate_broad_ledger(payload, FILES), [])
        self.assertEqual(payload["_status_counts"].get("dead", 0), 0)
        for key in ("commentary", "league_context", "match_stats",
                    "goal_minutes", "lineups", "transfers",
                    "confirmed_lineup"):
            self.assertIn(key, payload, key)
            self.assertNotIn(key, payload["_unexplained_dead"], key)

    def test_dead_key_still_fails_validation(self):
        payload = {"_unexplained_dead": ["orphan_key"],
                   "_status_counts": {"dead": 1},
                   "_parse_failures": [], "_shadow_candidates": {},
                   "orphan_key": []}
        self.assertTrue(cl.validate_broad_ledger(payload))


class TestExtraSignalShadow(unittest.TestCase):
    def test_every_field_has_a_registered_bar(self):
        bars = {b["id"]: b for b in pb.load()["bars"]}
        self.assertEqual(pb.check_registry(), [])
        for field, _family, bar_id in extra.EXTRA_SIGNAL_FIELDS:
            self.assertIn(bar_id, bars, field)
            bar = bars[bar_id]
            self.assertEqual(bar["consumption_keys"], [field])
            self.assertGreaterEqual(bar["min_days"], 7, field)
            self.assertGreaterEqual(bar["min_paired_picks"], 3000,
                                    field)
            self.assertLessEqual(bar["max_family_share"], 0.35, field)
            self.assertFalse(bar["roi_is_gate"], field)
            self.assertTrue(bar["doctrine_change"], field)

    def test_shadow_record_is_record_only(self):
        fam = {
            "tactical": {
                "home": {"possession_pct": {"value": 55.0},
                         "passing_accuracy_pct": {"value": None}},
                "away": {"possession_pct": {"value": 45.0},
                         "passing_accuracy_pct": {"value": None}},
            },
            "attacking": {
                "home": {"field_tilt_pct": {"value": None},
                         "first_half_corners": {"value": 2.4}},
                "away": {"field_tilt_pct": {"value": None},
                         "first_half_corners": {"value": 1.8}},
            },
            "match_performance": {
                "home": {"clean_sheet_pct": {"value": 40.0},
                         "failed_to_score_pct_last10":
                             {"value": 20.0}},
                "away": {"clean_sheet_pct": {"value": 30.0},
                         "failed_to_score_pct_last10":
                             {"value": 10.0}},
            },
        }
        record = extra.shadow_record(fam)
        self.assertTrue(record["shadow_only"])
        self.assertFalse(record["pricing_use"])
        fields = record["fields"]
        self.assertEqual(fields["possession_pct"]["home"], 55.0)
        self.assertIsNone(fields["passing_accuracy_pct"]["home"])
        self.assertIsNone(fields["field_tilt_pct"]["away"])
        self.assertEqual(fields["first_half_corners"]["away"], 1.8)
        for entry in fields.values():
            self.assertTrue(entry["shadow_only"])
            self.assertFalse(entry["pricing_use"])
            self.assertFalse(entry["promoted"])

    def test_no_pricing_reader_and_bar_not_cleared_by_default(self):
        payload = cl.build_broad_ledger(FILES)
        decision = set(cl.BROAD_DECISION_MODULES)
        for field, _family, bar_id in extra.EXTRA_SIGNAL_FIELDS:
            readers = payload.get(field) or []
            self.assertEqual(
                [r for r in readers if r in decision], [], field)
            self.assertEqual(
                payload["_shadow_candidates"].get(field), bar_id,
                field)
            bar = next(b for b in pb.load()["bars"]
                       if b["id"] == bar_id)
            ok, reasons = pb.evaluate(bar, {})
            self.assertFalse(ok, field)
            self.assertTrue(reasons, field)

    def test_full_data_renderer_shows_shadow_fields(self):
        event = {"enrichment": {"tactical": {
            "home": {"possession_pct": {"value": 55.0}},
            "away": {"possession_pct": {"value": 45.0}}}}}
        html = ffd.render_full_fixture_data(event)
        self.assertIn("Extra high signal fields, shadow only", html)
        self.assertIn("possession", html.lower())


class TestThreeOddsShadowSupersession(unittest.TestCase):
    def test_supersession_is_recorded_with_evidence(self):
        with open(os.path.join(FILES, "three_odds_shadow.py"),
                  encoding="utf-8") as fh:
            source = fh.read()
        self.assertIn("test_three_odds_shadow.py", source)
        self.assertIn("test_three_odds_enhanced.py", source)
        self.assertIn("supersedes it", source)
        self.assertTrue(os.path.isfile(os.path.join(
            FILES, "tests", "test_three_odds_enhanced.py")))
        self.assertFalse(os.path.isfile(os.path.join(
            FILES, "tests", "test_three_odds_shadow.py")))


class TestDisplayFamilies(unittest.TestCase):
    def _mf(self):
        return {"routes": {
            "match_insights": [{"status": "ok", "value":
                                {"facts": ["held fact"]}}],
            "league_summary": [{"status": "ok", "value":
                                {"goals_avg": 2.5}}],
            "form_table": [{"status": "failed", "value": None}],
            "season_meta": [{"status": "ok", "value":
                             {"summary_only": True}}],
            "match_player_stats": [{"status": "ok", "value":
                                    {"home": [{"name": "A"}]}}],
            "goal_minutes": [{"status": "ok", "value":
                              {"all": [12, 44]}}],
            "match_lineup": [{"status": "ok", "value": {
                "home": [{"name": "A"}], "away": []}}],
            "transfers": [{"status": "ok", "value":
                           [{"player": "B"}]}],
        }}

    def test_families_emitted_display_only_from_held_data(self):
        families = gmf.display_families(
            self._mf(), commentary={"facts": ["held fact"]},
            usual_by_side={"home": {"players": ["A"]}, "away": None},
            retrieved_at="2026-12-21T00:00:00Z")
        self.assertEqual(tuple(families), gmf.DISPLAY_FAMILY_NAMES)
        self.assertEqual(
            families["commentary"]["commentary_facts"]["value"],
            {"facts": ["held fact"]})
        self.assertEqual(
            families["league_context"]["league_summary"]["status"],
            "Verified")
        self.assertEqual(families["match_stats"]["status"],
                         "Verified")
        self.assertEqual(families["goal_minutes"]["status"],
                         "Verified")
        self.assertEqual(
            families["lineups"]["confirmed"]["status"], "Verified")
        self.assertEqual(families["transfers"]["status"], "Verified")
        for family in families.values():
            cells = family.values() if isinstance(family, dict) \
                and "value" not in family else [family]
            for cell in cells:
                if isinstance(cell, dict) and "value" in cell:
                    self.assertTrue(cell["display_only"])
                    self.assertEqual(cell["pricing_promotion"], "none")

    def test_unusable_family_names_exact_limit(self):
        families = gmf.display_families(
            self._mf(), retrieved_at="2026-12-21T00:00:00Z")
        form = families["league_context"]["first_half_table"]
        self.assertIsNone(form["value"])
        self.assertEqual(form["status"], "Not publicly available")
        self.assertIn("form_table", form["note"])
        self.assertIn("failed", form["note"])
        meta = families["league_context"]["season_meta"]
        self.assertIsNone(meta["value"])
        self.assertIn("summary only", meta["note"])

    def test_confirmed_lineup_never_relabels_usual(self):
        confirmed = gmf.confirmed_lineup_by_side(
            self._mf(), retrieved_at="2026-12-21T00:00:00Z")
        self.assertEqual(confirmed["home"]["value"],
                         [{"name": "A"}])
        self.assertIsNone(confirmed["away"]["value"])
        self.assertIn("away", confirmed["away"]["note"])
        empty = gmf.confirmed_lineup_by_side({})
        self.assertIsNone(empty["home"]["value"])
        self.assertIn("match_lineup", empty["home"]["note"])

    def test_enrichment_wiring_is_present(self):
        with open(os.path.join(FILES, "enrich_v2.py"),
                  encoding="utf-8") as fh:
            source = fh.read()
        for name in gmf.DISPLAY_FAMILY_NAMES:
            self.assertIn('fam["%s"]' % name, source, name)
        self.assertIn('tac[_side]["confirmed_lineup"]', source)
        self.assertIn('"first_half_corners"', source)


class TestLiveFilePresence(unittest.TestCase):
    def test_renderer_and_stats_extras_modules_exist(self):
        for name in ("fixture_full_data.py", "stats_extras.py",
                     "extra_signal_shadow.py"):
            self.assertTrue(os.path.isfile(os.path.join(FILES, name)),
                            name)
        self.assertTrue(callable(ffd.render_full_fixture_data))


if __name__ == "__main__":
    unittest.main()
