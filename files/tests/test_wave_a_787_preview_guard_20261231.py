"""Wave A 787: stale outer preview status never marks fixture searched."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import goat_merge as gm

def carry(sv, rec):
    return gm._with_odds_check(sv, rec)

class PreviewGuardTests(unittest.TestCase):
    def test_stale_date_refused(self):
        out = carry({"eventId":"sr:match:1","board_date":"2027-01-01"},
                    {"eventId":"sr:match:1","board_date":"2026-12-31",
                     "preview_status":"searched","previews_found":0,"preview_note":"old"})
        self.assertNotEqual(out.get("preview_status"), "searched")
    def test_stale_generation_refused(self):
        out = carry({"eventId":"sr:match:1","generation_id":"g2"},
                    {"eventId":"sr:match:1","generation_id":"g1",
                     "preview_status":"searched","previews_found":0})
        self.assertNotEqual(out.get("preview_status"), "searched")
    def test_wrong_identity_refused(self):
        out = carry({"eventId":"sr:match:1"},
                    {"eventId":"sr:match:2","preview_status":"searched","previews_found":3})
        self.assertNotEqual(out.get("preview_status"), "searched")
    def test_fresher_handoff_wins(self):
        out = carry({"eventId":"sr:match:1","run_date":"2027-01-01","preview_status":"searched","previews_found":3,"preview_note":"fresh"},
                    {"eventId":"sr:match:1","run_date":"2027-01-01","preview_status":"searched","previews_found":0,"preview_note":"stale"})
        self.assertEqual((out["previews_found"], out["preview_note"]), (3, "fresh"))
    def test_same_run_searched_zero_carries_as_set(self):
        out = carry({"eventId":"sr:match:1","board_date":"2027-01-01","generation_id":"g2"},
                    {"eventId":"sr:match:1","board_date":"2027-01-01","generation_id":"g2",
                     "preview_status":"searched","previews_found":0,"preview_note":"none found"})
        self.assertEqual((out["preview_status"], out["previews_found"], out["preview_note"]),
                         ("searched", 0, "none found"))
    def test_unknown_stays_unknown(self):
        out = carry({"eventId":"sr:match:1"}, {"eventId":"sr:match:1"})
        self.assertFalse(out.get("preview_status"))

if __name__ == "__main__":
    unittest.main()

class ForgedPreviewTests(unittest.TestCase):
    def test_omission_never_carries(self):
        out = carry({"eventId":"sr:match:1","board_date":"2027-01-01","generation_id":"g2"},
                    {"preview_status":"searched","previews_found":0})
        self.assertNotEqual(out.get("preview_status"), "searched")
    def test_alias_mismatch_refused(self):
        out = carry({"eventId":"sr:match:1","board_date":"2027-01-01"},
                    {"eventId":"sr:match:1","date":"2020-01-01",
                     "preview_status":"searched","previews_found":0})
        self.assertNotEqual(out.get("preview_status"), "searched")
    def test_invalid_status_count_note_refused(self):
        for rec in ({"preview_status":"searched<script>","previews_found":0},
                    {"preview_status":"searched","previews_found":"999"},
                    {"preview_status":"searched","previews_found":True},
                    {"preview_status":"searched","previews_found":0,"preview_note":123}):
            rec["eventId"]="sr:match:1"
            out = carry({"eventId":"sr:match:1"}, rec)
            self.assertNotEqual(out.get("preview_status"), rec["preview_status"])
    def test_stale_handoff_not_attempted_yields_to_fresh_searched(self):
        out = carry({"eventId":"sr:match:1","run_date":"2027-01-01","preview_status":"not-attempted","previews_found":0},
                    {"eventId":"sr:match:1","run_date":"2027-01-01","preview_status":"searched","previews_found":7})
        self.assertEqual(out["previews_found"], 7)
