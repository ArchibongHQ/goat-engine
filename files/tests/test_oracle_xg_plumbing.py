import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import oracle_xg_plumbing as o
class T(unittest.TestCase):
    def test_src_preserved_google_ai_low(self):
        ev=[{"eventId":"1","home":"Arsenal","away":"Chelsea"}]
        c=o.apply_table(ev,{"Arsenal":{"xgf":2.1,"xga":.9,"src":"understat"},
                            "Chelsea":{"xgf":1.4,"xga":1.2,"src":"google_ai"}})
        self.assertEqual(c["fixtures_both_sides"],1)
        self.assertEqual(ev[0]["xg"]["away"]["confidence"],"low")
        self.assertEqual(c["by_src"],{"understat":1,"google_ai":1})
    def test_missing_named(self):
        ev=[{"eventId":"2","home":"A","away":"B"}]
        c=o.apply_table(ev,{})
        self.assertEqual(len(c["missing"]),2)
    def test_cap25(self): self.assertEqual(o.CAP,25)
if __name__=="__main__": unittest.main()
class T2(unittest.TestCase):
    def test_bad_values_rejected(self):
        ev=[{"eventId":"3","home":"A","away":"B"}]
        c=o.apply_table(ev,{"A":{"xgf":float("nan"),"xga":1,"src":"x"},"B":{"xgf":99,"xga":-5,"src":"y"}})
        self.assertEqual(c["fixtures_both_sides"],0)
    def test_manifest_covers_lib(self):
        import json,pathlib
        m=json.loads((pathlib.Path(o.TOOLS)/"HASH_MANIFEST.json").read_text())
        self.assertEqual(o.hash_manifest(),m)

class FootballDataTests(unittest.TestCase):
    def test_stale_catchup_mirrors_oracle(self):
        import time
        now = time.time() * 1000
        self.assertTrue(o.fd_needs_fetch({}, now))
        self.assertFalse(o.fd_needs_fetch(
            {"at": "2999-01-01T00:00:00Z", "complete": True}, now) is False)
    def test_apply_preserves_source(self):
        events = [{"eventId": "sr:match:1", "home": "A", "away": "B"}]
        payload = {"features": {"sr:match:1": {
            "fd_home": {"xg_for": 1.5, "xg_against": 1.1, "elo": 1500},
            "fd_away": {"xg_for": 1.2, "xg_against": 1.4, "elo": 1490}}}}
        counts = o.apply_football_data(events, payload)
        self.assertEqual(counts["matched"], 1)
        self.assertEqual(events[0]["xg"]["home"]["src"], "football-data")
class T3Malformed(unittest.TestCase):
    def test_apply_table_unhashable_src(self):
        ev=[{"eventId":"1","home":"Arsenal","away":"Chelsea"}]
        c=o.apply_table(ev,{"Arsenal":{"xgf":2.1,"xga":.9,"src":["fotmob"]},
                            "Chelsea":{"xgf":1.4,"xga":1.2,"src":{"x":1}}})
        self.assertEqual(c["by_src"],{"unknown":2})
    def test_apply_fd_malformed_shapes(self):
        ev=[{"eventId":"1","home":"A","away":"B"},"bad"]
        c=o.apply_football_data(ev,{"features":{"1":{"fd_home":["bad"],"fd_away":{}}}})
        self.assertEqual(c["matched"],0)
        self.assertNotIn("oracle_football_data",ev[0])
        self.assertEqual(o.apply_football_data(ev,["bad"])["matched"],0)
        self.assertEqual(o.apply_football_data(ev,{"features":["bad"]})["matched"],0)
