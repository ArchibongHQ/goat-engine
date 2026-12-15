import os, sys, unittest
from datetime import datetime, timezone, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import data_honesty as dh
import board_gate as bg

NOW = datetime.now(timezone.utc)

def sel(**kw):
    v = {"eventId": "sr:match:1", "home": "A", "away": "B",
         "verdict": "SELECTION", "market": "Over/Under",
         "outcome": "Over 2.5", "odds": 1.8, "confidence": 65,
         "value_edge": 5, "raw_edge": 8, "thin_data": False,
         "score_breakdown": {"data": 85, "news": 100},
         "story_data_100": 75, "story_thin_data": False,
         "story_pick": {"market": "Over/Under", "outcome": "Over 2.5"},
         "odds_check": {"book_odds": 1.8},
         "odds_retrieved_at": (NOW - timedelta(minutes=30)).isoformat(),
         "news_rows_verified": 3, "xg_kind": "none"}
    v.update(kw); return v

def gate(v):
    bg.apply_board_gate([v])
    return v

class TestBatchC(unittest.TestCase):
    def test_published_is_lower_and_both_preserved(self):
        v = sel(); dh.reconcile(v, now=NOW)
        assert v["data_score_published"] == 75
        assert v["score_breakdown"]["data"] == 75
        assert v["verdict_data_score"] == 85 and v["story_data_100"] == 75

    def test_divergence_20_labelled_not_gated_when_lower_clears_40(self):
        # Rubrics differ by construction (replay medians 85 vs 55);
        # divergence alone blocked 40/51. Lower score gates, gap labels.
        v = sel(story_data_100=55)
        v["odds_retrieved_at"] = datetime.now(timezone.utc).isoformat()
        v = gate(v)
        assert v["verdict"] == "SELECTION"
        assert v["data_score_divergence"] == 30
        assert v["data_score_divergence_label"] is True
        assert v["data_score_published"] == 55
        # F-351 C-plus: divergence with a thin lower score labels
        # (data_thin) and penalty-ranks; still assigned and
        # slip-eligible, never gated to No bet / ineligible.
        thin = gate(sel(story_data_100=35, story_thin_data=True))
        assert thin["verdict"] == "SELECTION"
        assert thin["slip_eligible"] is True
        assert "data_thin" in thin["gate_labels"]
        assert thin["ranking_penalty_pts"] > 0

    def test_story_thin_propagates_and_labels(self):
        # F-351 C-plus: thin propagates truthfully, labels and
        # penalty-ranks; assignment and slip eligibility stand.
        v = gate(sel(story_data_100=39, story_thin_data=True,
                     score_breakdown={"data": 45, "news": 50}))
        assert v["thin_data"] is True and v["verdict"] == "SELECTION"
        assert v["slip_eligible"] is True
        assert "data_thin" in v["gate_labels"]
        assert v["ranking_penalty_pts"] > 0

    def test_story_disagrees_truthful_unaligned_gates(self):
        v = sel(story_pick={"market": "1X2", "outcome": "Home"})
        dh.reconcile(v, now=NOW)
        assert v["story_disagrees"] is True and v["story_exact_match"] is False
        assert gate(v)["verdict"] == "SELECTION"

    def test_aligned_fallthrough_ships_but_disagrees_recorded(self):
        v = sel(story_pick={"market": "1X2", "outcome": "Home"},
                story_fallthrough=[{"chosen": True, "matched": True,
                                    "market": "Over/Under"}])
        # board_gate reconciles with wall-clock now; use fresh odds stamp
        v["odds_retrieved_at"] = datetime.now(timezone.utc).isoformat()
        assert gate(v)["verdict"] == "SELECTION"
        assert v["story_disagrees"] is True

    def test_missing_or_stale_odds_check_no_longer_gates_f346(self):
        # Peter 12 Dec: stale-odds gate removed; acquired day odds
        # ship, booking live-verifies gone/buffer only.
        v = gate(sel(odds_check=None))
        assert v["verdict"] == "SELECTION"
        assert "needs_odds_refresh" not in v
        assert not bg.remaining_violations([v])
        stale = sel(odds_retrieved_at=(datetime.now(timezone.utc)
                                       - timedelta(hours=18)).isoformat())
        v = gate(stale)
        assert v["verdict"] == "SELECTION"
        assert v["odds_age_hours"] > 17  # age still recorded truthfully

    def test_xg_basis_and_news_cap(self):
        v = sel(news_rows_verified=0); dh.reconcile(v, now=NOW)
        assert "Not publicly available" in v["xg_basis"]
        assert v["score_breakdown"]["news"] == 40

    def test_board_rates(self):
        # Truth slice 15 Dec 2026: counts recompute from shipped
        # market/outcome, so the non-exact fixture ships a
        # different outcome, not only a False stored flag.
        vs = [sel(story_exact_match=True,
                  engine_selfcheck={"outcome": "CONTRADICTED"}),
              sel(story_exact_match=False, outcome="Over 1.5",
                  engine_selfcheck={"outcome": "UNVERIFIED"})]
        r = dh.board_rates(vs)
        assert r["story_exact_match"] == 1 and r["selfcheck_agree"] == 0
        assert r["label"] == "engine picks, story-unconfirmed"


if __name__ == "__main__":
    unittest.main()
