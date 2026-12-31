"""Failing-first regressions for E2 and L shared expected goals label.

One builder and one renderer produce the identical expected goals label
sentence for report, Telegram, WhatsApp and dashboard. Source split is
printed in funnel order with Google AI Mode gapfill last and never
measured, real weight 1.0, proxy 0.5, mirrored 0.25, unavailable zero,
and the runtime dependency is named before board start.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import xg_label as xl


COVERAGE = {
    "google_ai": {"count": 2, "kind": "real"},
    "understat": {"count": 4, "kind": "real"},
    "fbref": {"count": 1, "kind": "mirrored"},
    "football-data": {"count": 0, "kind": "unavailable"},
    "sofascore": {"count": 3, "kind": "proxy"},
    "fotmob": {"count": 59, "kind": "real"},
}


class FunnelOrderTests(unittest.TestCase):
    def test_sources_printed_in_funnel_order_with_gapfill_last(self):
        data = xl.label_data(COVERAGE)
        keys = [row["key"] for row in data["sources"]]
        self.assertEqual(keys, ["understat", "fotmob", "sofascore",
                                "fbref", "football-data", "google_ai"])
        self.assertEqual(xl.FUNNEL_ORDER[-1], "google_ai")
        self.assertIn("Understat 4, FotMob 59, Sofascore 3, FBref 1, "
                      "football-data 0, Google AI Mode gapfill 2",
                      data["source_split"])

    def test_gapfill_never_measured_and_never_first(self):
        data = xl.label_data(COVERAGE)
        gap = data["gapfill"]
        self.assertFalse(gap["measured"])
        self.assertEqual(data["measured_sources"][0], "understat")
        self.assertNotIn("google_ai", data["measured_sources"])
        self.assertEqual(data["measured_total"], 4 + 59)

    def test_google_ai_low_confidence_never_measured(self):
        data = xl.label_data({"google_ai": {"count": 10, "kind": "real",
                                            "low_confidence": True}})
        row = data["sources"][0]
        self.assertFalse(row["measured"])
        self.assertEqual(row["state"], "low_confidence_gapfill")
        self.assertEqual(data["measured_total"], 0)


class WeightTests(unittest.TestCase):
    def test_weights_fixed_values(self):
        self.assertEqual(xl.WEIGHTS, {"real": 1.0, "proxy": 0.5,
                                      "mirrored": 0.25, "unavailable": 0.0})
        data = xl.label_data(COVERAGE)
        self.assertEqual(data["weights"], xl.WEIGHTS)

    def test_proxy_and_mirrored_never_measured(self):
        data = xl.label_data({
            "understat": {"count": 5, "kind": "proxy"},
            "fotmob": {"count": 6, "kind": "mirrored"},
            "sofascore": {"count": 7, "kind": "real"},
        })
        by_key = {row["key"]: row for row in data["sources"]}
        self.assertEqual(by_key["understat"]["weight"], 0.5)
        self.assertEqual(by_key["understat"]["state"], "proxy")
        self.assertFalse(by_key["understat"]["measured"])
        self.assertEqual(by_key["fotmob"]["weight"], 0.25)
        self.assertFalse(by_key["fotmob"]["measured"])
        self.assertTrue(by_key["sofascore"]["measured"])
        self.assertEqual(data["measured_total"], 7)

    def test_unavailable_weight_zero_and_override_rejected(self):
        data = xl.label_data({"football-data": {"count": 9,
                                                "kind": "unavailable"}},
                             weights={"real": 9.0})
        row = data["sources"][0]
        self.assertEqual(row["weight"], 0.0)
        self.assertFalse(row["measured"])
        self.assertEqual(data["weights"]["real"], 1.0)


class SurfaceLabelTests(unittest.TestCase):
    def test_identical_sentence_on_all_four_surfaces(self):
        data = xl.label_data(COVERAGE, residuals=[
            {"team": "Home FC", "side": "home", "source": "fbref",
             "kind": "mirrored"},
            {"team": "Away FC", "side": "away", "source": "google_ai",
             "kind": "real"}])
        sentences = []
        for surface in ("report", "telegram", "whatsapp", "dashboard"):
            out = xl.surface_label(surface, data)
            self.assertEqual(out["surface"], surface)
            self.assertEqual(out["sentence"], xl.render_label(data))
            sentences.append(out["sentence"])
        self.assertEqual(len(set(sentences)), 1)
        self.assertIn("Expected goals: ", sentences[0])
        self.assertIn("never measured, never first", sentences[0])
        self.assertIn("Residuals: ", sentences[0])
        self.assertIn("Home FC (home) mirrored from fbref weight 0.25 "
                      "not measured", sentences[0])
        self.assertIn("Away FC (away) real from google_ai weight 1.00 "
                      "not measured", sentences[0])

    def test_real_residual_is_measured(self):
        data = xl.label_data({}, residuals=[
            {"team": "T", "side": "home", "source": "understat",
             "kind": "real"}])
        self.assertTrue(data["residuals"][0]["measured"])
        self.assertEqual(data["residuals"][0]["weight"], 1.0)

    def test_malformed_input_renders_safely(self):
        self.assertIn("Expected goals:", xl.render_label("bad"))
        data = xl.label_data("bad")
        self.assertEqual(data["measured_total"], 0)


class RuntimeDependencyTests(unittest.TestCase):
    def test_dependency_named_before_board(self):
        out = xl.runtime_dependency_check()
        self.assertTrue(out["dependency_named_before_board"])
        self.assertEqual(out["tier"], "non_browser_python_fetchers")
        self.assertFalse(out["browser_required"])
        self.assertIn("Understat, FotMob, Sofascore, FBref, "
                      "football-data, then Google AI Mode gapfill only, "
                      "never first", out["statement"])
        self.assertEqual(out["funnel_order"], list(xl.FUNNEL_ORDER))


if __name__ == "__main__":
    unittest.main()
