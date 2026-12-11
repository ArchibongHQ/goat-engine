import gzip, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import scoring

class TestGzipVerdicts(unittest.TestCase):
    def test_load_gzipped_verdicts(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "verdicts.json.gz")
            with gzip.open(p, "wt") as f:
                json.dump({"verdicts": [{"eventId": "sr:match:1"}]}, f)
            self.assertEqual(scoring.load_verdicts(p)[0]["eventId"], "sr:match:1")

if __name__ == "__main__":
    unittest.main()
