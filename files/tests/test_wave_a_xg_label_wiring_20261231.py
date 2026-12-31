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
