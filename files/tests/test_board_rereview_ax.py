"""Slice AX board re-review: High A/B and Medium fixes."""
import html
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_presentation as bp  # noqa: E402
import build_report as br  # noqa: E402

NOW = datetime(2026, 12, 19, 6, 0, tzinfo=timezone.utc)


def pick(home, **kw):
    v = {"eventId": "e-" + home, "home": home, "away": "Away",
         "league": "League", "verdict": "SELECTION",
         "market": "Over/Under", "outcome": "Over", "specifier": "1.5",
         "odds": 1.80, "confidence": 65.0, "implied_prob": 52.0,
         "value_edge": 13.0, "raw_edge": 15.0, "lb_ev": -0.05,
         "kickoff_wat": "2026-12-19T15:00:00+01:00",
         "odds_retrieved_at": "2026-12-19T05:30:00+00:00",
         "evidence_audit_accepted_verdict": "SUPPORTED",
         "story_aligned": True, "rationale": "story"}
    v.update(kw)
    return v


def _write_hard_gate_ready(folder):
    """Ready hard AI Mode enrichment gate record for fixtures.

    Test-change-reason lane 6009: board entry refuses without
    enrichment for all acquired fixtures, so report fixtures
    carry a named zero-fixture empty-pack provenance
    census and matching owner job identity.
    """
    provenance = {
        "basis": "empty_pack_provenance_zero_acquired_fixtures",
        "proven_empty": True, "board_date": "2026-12-01",
        "generation_id": "gen1", "fixture_count": 0,
        "total_queries": 0, "task_count": 0}
    census = {"board_date": "2026-12-01", "generation_id": "gen1",
              "queried": 0, "answered": 0, "accepted": 0,
              "joined": 0, "consumed": 0, "rejected": 0,
              "pending": 0, "unavailable": 0, "expired": 0,
              "stop_reason": None, "structured_present": [],
              "acquired_fixture_count": 0,
              "acquired_fixture_coverage": dict(provenance),
              "empty_pack_provenance": dict(provenance)}
    for name, payload in (
            ("aimode_enrichment_census.json", census),
            ("aimode_owner_job.json",
             {"board_date": "2026-12-01",
              "generation_id": "gen1", "tasks": []}),
            ("aimode_owner_answers.json", {})):
        with open(os.path.join(folder, name), "w") as handle:
            json.dump(payload, handle)
def test_headline_pool_positive_proof_only():
    good = pick("Good")
    watch_neg = pick("WatchNeg", confidence=40.0, odds=2.0,
                     value_edge=5.0)
    del watch_neg["evidence_audit_accepted_verdict"]
    del watch_neg["story_aligned"]
    bare = pick("Bare")
    del bare["evidence_audit_accepted_verdict"], bare["story_aligned"]
    stamped_neg = pick("StampedNeg", confidence=40.0, odds=2.0,
                       slip_eligible=True, lb_ev=-0.10,
                       gate_labels=["negative_ev"])
    board = [good, watch_neg, bare, stamped_neg]
    pool = br.headline_pool(board, NOW)
    assert [v["home"] for v in pool] == ["Good", "StampedNeg"]
    h = br.headline_picks(board, NOW)
    assert [v["home"] for v in h["strongest"]] == ["Good", "StampedNeg"]
    assert h["best_value"]["home"] == "Good"
    assert "WatchNeg" not in [v["home"] for v in h["top10"]]
    html_out = br.dashboard_honesty_html(board, NOW)
    assert "WatchNeg" not in html_out.split("Headline pool:")[1] \
        .split("</p>")[0]
    # Printed claim accounts for every excluded selection once.
    assert sum(h["excluded"].values()) == len(board) - len(pool)
    assert "no positive gate proof" in html_out


def test_two_picks_ev_uses_headline_not_stamped():
    v = pick("Two", two_picks={
        "first": {"market": "Over/Under", "outcome": "Over",
                  "odds": 1.80, "confidence": 65.0, "ev_value": -99.0},
        "runner_up": {"market": "BTTS", "outcome": "Yes", "odds": 2.0,
                      "confidence": 40.0, "ev_value": 99.0,
                      "clean": True},
        "why_first_won": "story"})
    out = br.render_two_picks(v)
    # Test-change-reason (lane 114): the two picks value line
    # prints full words, value margin and points, at source.
    assert "value margin <b>+17.0 points</b>" in out
    assert "value margin <b>-20.0 points</b>" in out
    assert "99" not in out


def test_card_text_is_exact_printed_line():
    v = pick("Card")
    card = br.fixture_card(1, v, {}, None, membership={}, now=NOW)
    m = re.search(r"<p class='market-line'>(.*?)</p>", card, re.S)
    printed = html.unescape(re.sub(r"<[^>]+>", "", m.group(1)))
    assert printed == bp.card_text(v, NOW)
    assert "Cautious value margin -5.0" in printed


def test_newest_frozen_calibration_selected(tmp_path, monkeypatch):
    for date, n in (("2026-12-18", 111), ("2026-12-19", 222)):
        (tmp_path / ("calibration_frozen_%s.json" % date)).write_text(
            json.dumps({"map": "map-" + date,
                        "frozen_at_wat": date + " 05:00 WAT",
                        "table_sha256": "abc123",
                        "fit": {"fit_n": n}}))
    assert br._newest_frozen_path(str(tmp_path)).endswith(
        "calibration_frozen_2026-12-19.json")
    monkeypatch.setattr(br, "calibration_freeze", None)
    line = br._calibration_line_html(str(tmp_path))
    assert "n=222" in line and "map-2026-12-19" in line


def test_main_writes_report_and_board_data_counts_match(
        tmp_path, monkeypatch):
    now = datetime.now(timezone.utc)
    future = (now + timedelta(hours=5)).isoformat()
    fresh = (now - timedelta(minutes=5)).isoformat()
    good = pick("Good", kickoff_wat=future, odds_retrieved_at=fresh)
    watch = pick("Watch", confidence=40.0, odds=2.0,
                 kickoff_wat=future, odds_retrieved_at=fresh)
    del watch["evidence_audit_accepted_verdict"], watch["story_aligned"]
    nobet = pick("NoBet", verdict="NO_BET", market=None, outcome=None,
                 odds=None, confidence=None, thin_data=True,
                 kickoff_wat=future, odds_retrieved_at=fresh)
    verdicts = [good, watch, nobet]
    (tmp_path / "verdicts.json").write_text(json.dumps(
        {"date": now.strftime("%Y-%m-%d"), "verdicts": verdicts,
         "scored_days": 3, "graded_sample_size": 40}))
    (tmp_path / "events.json").write_text(json.dumps(
        [{"eventId": v["eventId"], "odds": {"markets": []}}
         for v in verdicts]))
    (tmp_path / "slips.json").write_text(json.dumps(
        {"slips": [{"name": "Steady", "legs": []}]}))
    _write_hard_gate_ready(str(tmp_path))
    monkeypatch.setattr(br, "BASE", str(tmp_path))
    assert br.main(["--use-existing-slips"]) in (None, 0)
    report = (tmp_path / "report.html").read_text(encoding="utf-8")
    data = json.loads((tmp_path / "board_data.json").read_text())
    counts = data["header"]["counts"]
    assert counts == {"fixtures": 3, "slip_eligible": 1, "watchlist": 1,
                      "no_bets": 1, "started": 0}
    for key, label in (("slip_eligible", "Slip-eligible"),
                       ("watchlist", "Analysis pick (watchlist)"),
                       ("started", "Started, not bookable"),
                       ("no_bets", "No bets")):
        assert ("<b>%d</b>%s" % (counts[key], label)) in report
    # Structured cutoff is the real bookable cutoff, not build repeat.
    build = bp.parse_time(data["header"]["build_time"])
    cutoff = bp.parse_time(data["header"]["cutoff_time"])
    assert cutoff == build + timedelta(
        minutes=bp.BOOKABLE_BUFFER_MINUTES)
    # Structured card text copies the printed market line exactly.
    printed = [html.unescape(re.sub(r"<[^>]+>", "", m)) for m in
               re.findall(r"<p class='market-line'>(.*?)</p>",
                          report, re.S)]
    assert [c["card_text"] for c in data["cards"]] == printed
