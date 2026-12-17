import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calibration_website_feed as f

def test_interim_feed():
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "2026-12-16"))
        json.dump({"date": "2026-12-16", "summary": {"overall": {"n_graded": 3, "n_win": 2, "n_loss": 1},
                   "clv": {"n_picks": 4, "n_with_closing_price": 1, "mean_clv_pct": 2.0}},
                   "by_confidence_band": [{"claimed": 0.6, "n_win": 2, "n_loss": 1}]},
                  open(os.path.join(d, "2026-12-16", "scores.json"), "w"))
        feed = f.build(d)
        assert feed["scored_days"] == 1 and feed["status"] == "interim"
        assert feed["hit_rate_pct"] == 66.7 and feed["claimed_confidence_pct"] == 60.0
        assert feed["clv_coverage_pct"] == 25.0 and "No proven edge" in feed["claim"]
