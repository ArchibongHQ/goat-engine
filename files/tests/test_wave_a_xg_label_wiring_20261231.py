"""Wave A xG: one canonical verdict label, identical on four surfaces."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import xg_label as xl

class VerdictLabelTests(unittest.TestCase):
    def test_google_ai_low_never_measured(self):
        s = xl.verdict_label({"xg_kind":"google_ai","xg_source":"google_ai"})
        self.assertIn("low confidence", s); self.assertIn("not measured", s)
        self.assertNotIn("measured real", s)
    def test_per_side_split(self):
        s = xl.verdict_label({"xg_kind":"real","xg_source":"understat",
            "xg_home_kind":"real","xg_home_source":"understat",
            "xg_away_kind":"google_ai","xg_away_source":"google_ai"})
        self.assertIn("home", s); self.assertIn("away", s); self.assertIn("Understat", s)
    def test_unavailable_not_publicly_available_weight_zero(self):
        s = xl.verdict_label({"xg_kind":"none"})
        self.assertIn("Not publicly available", s); self.assertIn("weight 0", s)
    def test_surface_parity(self):
        v = {"xg_kind":"proxy","xg_source":"fotmob"}
        sentences = {xl.surface_verdict_label(surface, v) for surface in xl.SURFACES}
        self.assertEqual(len(sentences), 1)

if __name__ == "__main__":
    unittest.main()

class ForgedLabelTests(unittest.TestCase):
    def test_google_spellings_never_measured(self):
        for src in ("Google AI Mode", "google ai", "AI Mode",
                    "googleaimode", "understat+google_ai"):
            s = xl.verdict_label({"xg_kind": "real", "xg_source": src})
            self.assertIn("not measured", s, src)
            self.assertNotIn("weight 1.00 measured", s, src)
    def test_unknown_and_injected_source_unavailable(self):
        for src in ("totally-unknown-source", "<script>alert(1)</script>",
                    {"x": 1}):
            s = xl.verdict_label({"xg_kind": "real", "xg_source": src})
            self.assertIn("Not publicly available", s, src)
            self.assertNotIn("script", s)
    def test_overall_google_downgrades_per_side_real(self):
        s = xl.verdict_label({"xg_kind": "google_ai",
            "xg_home_kind": "real", "xg_home_source": "understat",
            "xg_away_kind": "real", "xg_away_source": "understat"})
        self.assertIn("not measured", s)
        self.assertNotIn("weight 1.00", s)

class CapTests(unittest.TestCase):
    def test_overall_proxy_caps_per_side(self):
        s = xl.verdict_label({"xg_kind":"proxy","xg_source":"fotmob",
            "xg_home_kind":"real","xg_home_source":"understat",
            "xg_away_kind":"real","xg_away_source":"understat"})
        self.assertNotIn("weight 1.00", s)
    def test_per_side_google_source_without_kind(self):
        s = xl.verdict_label({"xg_kind":"real","xg_source":"understat",
            "xg_home_source":"google_ai","xg_away_source":"google_ai"})
        self.assertIn("low confidence", s)
    def test_low_confidence_flag_downgrades(self):
        s = xl.verdict_label({"xg_kind":"real","xg_source":"understat",
                              "low_confidence":True})
        self.assertIn("not measured", s)
