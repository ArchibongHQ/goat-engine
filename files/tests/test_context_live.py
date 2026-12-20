import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import context_live as cs


def test_config_defaults_live_and_shadow_refused():
    cfg = cs.default_config()
    assert cfg["mode"] == "live"
    assert cfg["live_pick_effect"] is True
    assert cfg["sources"]["weather"]["mode"] == "live"
    assert cfg["sources"]["weather"]["source"] == "met_norway"
    assert cfg["sources"]["news_rss"]["mode"] == "blocked_by_licence"
    assert cfg["sources"]["thesportsdb_results"]["mode"] == "blocked_by_licence"
    assert cs.validate_config(cfg) is True
    try:
        cs.validate_config({"mode": "shadow", "sources": {}})
        raise AssertionError("shadow config accepted")
    except ValueError:
        pass


def test_met_norway_licence_record_live():
    out = cs.weather_context({"rain_mm": 1, "source": "met_norway"},
                             cs.MET_NORWAY_LICENCE)
    assert out["status"] == "present"
    assert "MET Norway" in out["attribution"]


def test_rejected_sources_never_fetchable():
    for src in ("betexplorer", "fbref", "clubelo", "understat",
                "open_meteo_free", "premier_league_articles"):
        row = cs.fetch_guard(src, licence_record={"allowed": True})
        assert row["status"] == "blocked_by_licence"
        assert row["value"] is None


def test_weather_needs_verified_licence_or_held_forecast():
    assert cs.weather_context(None, None)["status"] == "blocked_by_licence"
    held = cs.weather_context({"rain_mm": 4, "source": "held_forecast"}, None)
    assert held["status"] == "present" and held["provenance"] == "held_forecast"
    rec = {"source_id": "weather_api", "allowed": True,
           "commercial_use": True, "attribution": "Weather Co"}
    ok = cs.weather_context({"rain_mm": 1, "source": "weather_api"}, rec)
    assert ok["status"] == "present" and ok["attribution"] == "Weather Co"


def test_own_elo_from_held_results_before_kickoff_only():
    results = [
        {"date": "2026-12-01", "home": "a", "away": "b",
         "home_goals": 2, "away_goals": 0},
        {"date": "2026-12-20", "home": "b", "away": "a",
         "home_goals": 5, "away_goals": 0},
    ]
    snap = cs.own_elo(results, before="2026-12-19")
    assert snap["label"] == "own_elo_held_results"
    assert snap["ratings"]["a"] > snap["ratings"]["b"]
    assert snap["matches"] == 1


def test_xg_proxy_labelled_and_missing_honest():
    shots = [{"team": "a", "shots": 10, "shots_on_target": 4, "goals": 2},
             {"team": "a", "shots": 8, "shots_on_target": 3, "goals": 1}]
    out = cs.xg_proxy(shots, "a")
    assert out["kind"] == "proxy" and out["sample_size"] == 2
    assert out["value"] > 0
    assert cs.xg_proxy([], "a")["status"] == "missing"
    assert cs.xg_proxy([], "a")["value"] is None


def test_rest_congestion_travel_altitude_arithmetic():
    ctx = cs.schedule_context(
        kickoff="2026-12-19", prior_dates=["2026-12-16", "2026-12-10"],
        venue=(51.5, -0.12), prior_venue=(53.48, -2.24),
        altitude_m=25, prior_altitude_m=80)
    assert ctx["rest_days"] == 3
    assert ctx["congestion_14d"] == 2
    assert 240 < ctx["travel_km"] < 280
    assert ctx["altitude_delta_m"] == -55
    miss = cs.schedule_context(kickoff="2026-12-19", prior_dates=[],
                               venue=None, prior_venue=None,
                               altitude_m=None, prior_altitude_m=None)
    assert miss["rest_days"] is None and miss["travel_km"] is None


def test_news_per_feed_licence_and_fields_only():
    item = {"headline": "Team news", "link": "https://example.com/x",
            "publisher": "Pub", "published_at": "2026-12-19T08:00:00+01:00",
            "full_text": "body text", "image": "x.png"}
    assert cs.news_record(item, None)["status"] == "blocked_by_licence"
    rec = {"source_id": "pub_rss", "allowed": True, "commercial_use": True,
           "attribution": "Pub"}
    out = cs.news_record(item, rec)
    assert out["status"] == "present"
    assert "full_text" not in out["value"] and "image" not in out["value"]


def test_referee_rate_needs_ten_held_matches():
    recs = [{"referee": "r", "competition": "pl", "cards": 4}] * 9
    assert cs.referee_rate(recs, "r", "pl")["status"] == "missing"
    recs.append({"referee": "r", "competition": "pl", "cards": 6})
    out = cs.referee_rate(recs, "r", "pl")
    assert out["status"] == "present" and out["sample_size"] == 10
    assert abs(out["cards_per_match"] - 4.2) < 1e-9


def test_results_cross_check_flags_never_overwrites():
    core = {"home_goals": 2, "away_goals": 1}
    same = cs.results_cross_check(core, {"home_goals": 2, "away_goals": 1})
    assert same["status"] == "present" and same["result"] == core
    diff = cs.results_cross_check(core, {"home_goals": 2, "away_goals": 2})
    assert diff["status"] == "disagreement" and diff["result"] == core
    assert diff["needs_human"] is True


def test_provenance_row_hash_chain_and_coverage():
    r1 = cs.provenance_row(event_id="e1", source_id="own_elo",
                           licence_id="held_data", fetched_at_wat="2026-12-19T21:00:00+01:00",
                           valid_for="2026-12-19", eligible=True,
                           status="present", join_method="canonical_team_id",
                           sample_size=12, value={"a": 1510},
                           attribution="", consumer="live_decision")
    r2 = cs.provenance_row(event_id="e2", source_id="own_elo",
                           licence_id="held_data", fetched_at_wat="2026-12-19T21:00:00+01:00",
                           valid_for="2026-12-19", eligible=True,
                           status="missing", join_method="canonical_team_id",
                           sample_size=None, value=None,
                           attribution="", consumer="live_decision",
                           prev_hash=r1["row_hash"])
    assert r1["row_hash"] != r2["row_hash"] and r2["prev_hash"] == r1["row_hash"]
    cov = cs.coverage_manifest([r1, r2])
    assert cov["own_elo"]["eligible"] == 2
    assert cov["own_elo"]["present"] == 1
    assert cov["own_elo"]["coverage"] == 0.5
    try:
        cs.provenance_row(event_id="e3", source_id="x", licence_id="",
                          fetched_at_wat="", valid_for="", eligible=True,
                          status="present", join_method="", sample_size=None,
                          value=1, attribution="", consumer="")
        raise AssertionError("incomplete provenance accepted")
    except ValueError:
        pass


def test_live_packet_explicit_missing_and_blocked():
    packet = cs.build_live_context(
        weather={"status": "present", "value": {"rain_mm": 0}},
        xg={"status": "present", "kind": "apwin_labelled", "value": 1.4,
            "provenance": "APWin season xG, method unknown, labelled"})
    assert packet["mode"] == "live"
    assert "weather" in packet["present_families"]
    assert packet["news_rss"]["status"] == "blocked_by_licence"
    assert packet["results_cross_check"]["status"] == "blocked_by_licence"
    assert packet["own_elo"]["status"] == "missing"
    assert packet["xg"]["kind"] == "apwin_labelled"


def test_live_context_consumed_bounded_never_under():
    picks = [{"event_id": "e1", "market": "Over 1.5 Goals", "confidence": 0.70},
             {"event_id": "e2", "market": "Under 2.5 Goals", "confidence": 0.70},
             {"event_id": "e3", "market": "GG No", "confidence": 0.70}]
    packet = cs.build_live_context(
        schedule={"status": "present", "value": {"rest_edge_days": 4}},
        elo={"status": "present", "value": {"edge": 200}})
    out = cs.apply_live(picks, packet)
    assert out["mode"] == "live" and out["live_pick_changes"] == 1
    assert out["picks"][0]["confidence"] > 0.70
    assert out["picks"][0]["confidence"] <= 0.72
    assert out["picks"][1]["confidence"] == 0.70
    assert out["picks"][2]["confidence"] == 0.70
    assert out["blocked_under_pushes"] == 2
    assert picks[0]["confidence"] == 0.70
