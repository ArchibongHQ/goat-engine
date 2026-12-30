#!/usr/bin/env python3
"""Google AI Mode wiring tests, 24 Dec 2026.

Offline only. A fake asker stands in for the browser. The copied
Oracle parsers and validators do the real work, so these tests
prove the GOAT plumbing around them: all-fixture expected-goals
queue, cache preservation, route switching after captcha, missing
or thin stats, remerge transform, shared referee and injuries
cache, source-neutral census and analysis consumption.
"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import google_ai_mode as gam  # noqa: E402

DATE = "2026-12-24"
# Midday Nigerian time on the fixture date, eight hours before the
# 20:00 kickoff in gap_event. Tests that drive the backfill stage
# inject this clock instead of reading the wall clock, so the
# fixture never becomes a started fixture as real time passes.
# Lane 58 full suite went red on 24 December 2026 evening for
# exactly that reason: the stage correctly skipped a fixture whose
# fixed kickoff had passed, and the census expected queries.
FIXED_NOW = datetime(2026, 12, 24, 11, 0, tzinfo=timezone.utc)


def stats_answer(team, rows=6):
    matches = []
    for i in range(rows):
        matches.append({
            "date": "2026-12-%02d" % (20 - i), "opponent": "Rivals %d" % i,
            "venue": "H" if i % 2 == 0 else "A",
            "goals_for": 2, "goals_against": 1,
            "ht_for": 1, "ht_against": 0,
            "source": "https://example.com/%d" % i})
    return json.dumps({"team": team, "matches": matches})


def gismo_fixtures(home="Alpha FC", away="Beta FC"):
    """Gismo season fixtures confirming stats_answer rows exactly."""
    matches = []
    for team in (home, away):
        for i in range(6):
            venue_home = i % 2 == 0
            matches.append({
                "_id": "%s-%d" % (team, i),
                "time": {"date": "%02d/12/26" % (20 - i)},
                "teams": {
                    "home": {"name": team if venue_home
                             else "Rivals %d" % i},
                    "away": {"name": "Rivals %d" % i
                             if venue_home else team}},
                "result": {"home": 2 if venue_home else 1,
                           "away": 1 if venue_home else 2}})
    return [{"data": {"matches": matches}}]


def xg_json_answer(query, xgf=1.42, xga=1.08):
    """Metadata JSON answer Lane H can validate and consume."""
    team = query.split(" football xG")[0].strip()
    return json.dumps({
        "team": team, "competition": "Test League 2026/27",
        "season": "2026/27", "matches_sample": 11,
        "xg_for_per_match": xgf, "xg_against_per_match": xga,
        "xg_basis": "expected_goals", "as_of": "2026-12-23",
        "source_urls": ["https://footystats.org/clubs/%s-1"
                        % team.split()[0].lower()]})


def xg_scopes(teams):
    return {team: ("Test League", "2026/27") for team in teams}


def gap_event(eid="sr:match:1", home="Alpha FC", away="Beta FC"):
    return {"eventId": eid, "home": home, "away": away,
            "league": "Test League", "kickoff_wat": DATE + "T20:00:00",
            "marketCount_listing": 120,
            "stats": {"error": "no docs",
                      "stats_season_fixtures": gismo_fixtures(
                          home, away)}}


def covered_event(eid="sr:match:2"):
    ev = gap_event(eid, "Gamma FC", "Delta FC")
    ev["stats"] = {
        "stats_season_tables": {"home": {"pos": 1}},
        "stats_season_goals": {"home": {"gf": 20}},
        "recentGoals": {
            "home": {"scored_avg": 1.8, "conceded_avg": 1.1, "n": 10},
            "away": {"scored_avg": 1.4, "conceded_avg": 1.3, "n": 10}},
        "form": {"home": {"last5": "WDWLW"},
                 "away": {"last5": "LDWDL"}}}
    return ev


class XgResidualTest(unittest.TestCase):
    def test_structured_wins_ai_last(self):
        structured = {"arsenal": {"xgf": 2.1, "xga": 0.9, "src": "fotmob"}}
        ai = {"arsenal": {"xgf": 9.9, "xga": 9.9, "src": "google_ai"},
              "alpha fc": {"xgf": 1.4, "xga": 1.1, "src": "google_ai"}}
        merged = gam.merge_xg_tables(structured, ai)
        self.assertEqual(merged["arsenal"]["src"], "fotmob")
        # Downstream is source-neutral: no tag, label or penalty.
        self.assertNotIn("src", merged["alpha fc"])
        self.assertNotIn("confidence", merged["alpha fc"])
        self.assertNotIn("penalty_points", merged["alpha fc"])
        self.assertEqual(merged["alpha fc"]["xgf"], 1.4)

    def test_residual_only_and_cache_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "ai_mode_xg.json"
            cache.write_text(json.dumps(
                {"old team": {"xgf": 1.0, "xga": 1.2,
                              "src": "google_ai"}}))
            structured = {"arsenal": {"xgf": 2.1, "xga": 0.9,
                                      "src": "fotmob"}}
            asked = []

            def ask(query):
                asked.append(query)
                return xg_json_answer(query)

            stats = gam.collect_xg(
                ["Arsenal", "Alpha FC", "Old Team"], structured, cache,
                ask, sleep_s=0, sleep=lambda s: None,
                team_scopes=xg_scopes(["Alpha FC"]), date=DATE)
            self.assertEqual(len(asked), 1)
            self.assertIn("Alpha FC", asked[0])
            self.assertEqual(stats["matched"], 1)
            table = json.loads(cache.read_text())
            self.assertIn("old team", table)
            alpha = [v for k, v in table.items() if "alpha" in k][0]
            self.assertEqual(alpha["src"], "google_ai")
            self.assertAlmostEqual(alpha["xgf"], 1.42)
            self.assertEqual(stats["merged"]["arsenal"]["src"], "fotmob")

    def test_captcha_stops_and_never_bypasses(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "ai_mode_xg.json"
            calls = []

            def ask(query):
                calls.append(query)
                return "Our systems have detected unusual traffic. " \
                       "I'm not a robot."

            stats = gam.collect_xg(["Alpha FC", "Beta FC"], {}, cache,
                                   ask, sleep_s=0, sleep=lambda s: None)
            self.assertTrue(stats["blocked"])
            self.assertTrue(stats["route_blocked"])
            # One route blocked, remaining queue named for another
            # route. The blocked route is not hammered again.
            self.assertEqual(len(calls), 1)
            self.assertEqual(stats["remaining_teams"],
                             ["Alpha FC", "Beta FC"])


class StatsGapTest(unittest.TestCase):
    def test_gap_only_and_remerge_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = [gap_event(), covered_event()]
            asked = []

            def ask(query):
                asked.append(query)
                team = "Alpha FC" if "Alpha FC" in query else "Beta FC"
                return stats_answer(team)

            result = gam.collect_stats(events, DATE, tmp, ask,
                                       sleep_s=0)
            self.assertEqual(result["gap_fixtures"], ["sr:match:1"])
            self.assertEqual(result["ok"], 1)
            self.assertEqual(len(asked), 2)
            applied = gam.apply_stats_cache(events, DATE, tmp)
            self.assertEqual(applied["filled"], 1)
            self.assertEqual(applied["already_covered"], 1)
            filled = applied["events"][0]
            self.assertNotIn("source", filled["stats"])
            self.assertNotIn("stats_confidence", filled)
            self.assertEqual(filled["backfill_fields"], ["stats"])
            details = filled["stats"]["recentMatchDetails"]["home"]
            self.assertEqual(len(details), 5)
            self.assertNotIn("src", details[0])
            self.assertEqual(
                filled["stats"]["recentGoals"]["home"]["scored_avg"], 2.0)
            self.assertEqual(
                filled["stats"]["recentGoals"]["home"]["n"], 6)
            self.assertEqual(filled["stats"]["form"]["home"]["last5"],
                             "WWWWW")
            # Covered fixture stats untouched, input list untouched.
            self.assertIn("stats_season_tables",
                          applied["events"][1]["stats"])
            self.assertEqual(events[0]["stats"]["error"], "no docs")
            self.assertNotIn("recentGoals", events[0]["stats"])
            # Cache lives under run folder, never repo .tmp.
            self.assertTrue((Path(tmp) / "google_ai_mode" /
                             "stats_aimode" / DATE).exists())

    def test_insufficient_rows_never_fill(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = [gap_event()]

            def ask(query):
                team = "Alpha FC" if "Alpha FC" in query else "Beta FC"
                return stats_answer(team, rows=3)

            result = gam.collect_stats(events, DATE, tmp, ask, sleep_s=0)
            self.assertEqual(result["ok"], 0)
            applied = gam.apply_stats_cache(events, DATE, tmp)
            self.assertEqual(applied["filled"], 0)
            self.assertEqual(applied["insufficient"], 1)

    def test_wrong_team_rejected_by_oracle_validator(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = [gap_event()]

            def ask(query):
                return stats_answer("Totally Different United")

            result = gam.collect_stats(events, DATE, tmp, ask, sleep_s=0)
            self.assertEqual(result["ok"], 0)
            applied = gam.apply_stats_cache(events, DATE, tmp)
            self.assertEqual(applied["filled"], 0)

    def test_stats_captcha_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = gam.collect_stats(
                [gap_event()], DATE, tmp,
                lambda q: "unusual traffic recaptcha", sleep_s=0)
            self.assertTrue(result["blocked"])


class SharedCacheTest(unittest.TestCase):
    def test_one_query_serves_referee_and_injuries(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = [gap_event()]
            asked = []

            def ask(query):
                asked.append(query)
                return ("Referee: John Brooks. He averages 4.2 yellow "
                        "cards per match. Alpha FC injuries: Jane Doe "
                        "is injured and ruled out. Beta FC have no "
                        "injuries reported.")

            shared = gam.collect_referee_injuries(
                events, DATE, tmp, ask, sleep_s=0)
            self.assertEqual(len(asked), 1)
            self.assertEqual(shared["referee_found"], 1)
            self.assertEqual(shared["referee"][0]["referee"], "John Brooks")
            self.assertAlmostEqual(
                shared["referee"][0]["avgYellowCards"], 4.2)
            store = json.loads((Path(tmp) / "google_ai_mode" /
                                "oracle-store" /
                                "referee_assignments.json").read_text())
            # Consumer store is source-neutral. Provenance stays in
            # the raw-answer cache and detail audit file.
            self.assertNotIn("source", store["assignments"][0])
            self.assertNotIn("confidence", store["assignments"][0])
            detail = json.loads((Path(tmp) / "google_ai_mode" /
                                 "aimode" /
                                 ("referee_%s.json" % DATE)).read_text())
            self.assertEqual(detail["source"], "google_ai_mode")
            # Second pass offline: zero new queries, same referee.
            again = gam.collect_referee_injuries(
                events, DATE, tmp, None, sleep_s=0)
            self.assertEqual(again["collect"]["cached"], 1)
            self.assertEqual(again["referee_found"], 1)


class CensusTest(unittest.TestCase):
    def test_census_source_neutral_with_funnel(self):
        events = [gap_event()]
        events[0]["stats"] = {
            "recentGoals": {
                "home": {"scored_avg": 2.0, "conceded_avg": 1.0,
                         "n": 10},
                "away": {"scored_avg": 1.5, "conceded_avg": 1.2,
                         "n": 10}}}
        events[0]["referee"] = {"name": "John Brooks",
                                "cards_avg": 4.2}
        events[0]["injuries"] = {"status": "found", "home": {},
                                 "away": {}}
        events[0]["backfill_fields"] = ["stats", "xg", "referee",
                                        "injuries"]
        census = gam.census_fields(
            events, xg_teams_present=2, xg_teams_total=2,
            funnel={"xg": {"gap": 2, "queried": 2, "answered": 2,
                           "parsed": 2, "consumed": 2,
                           "remaining": []}})
        self.assertEqual(census["backfill_stats"]["present"], 1)
        self.assertEqual(census["backfill_stats"]["consumed"], 1)
        self.assertEqual(census["backfill_xg_teams"]["present"], 2)
        self.assertEqual(census["backfill_referee"]["present"], 1)
        self.assertEqual(census["backfill_injuries"]["present"], 1)
        self.assertEqual(
            census["backfill_funnel"]["xg"]["consumed"], 2)
        text = json.dumps(census)
        self.assertNotIn("google_ai", text)
        self.assertNotIn("low", text)
        self.assertNotIn("penalty", text)

class PlumbingTest(unittest.TestCase):
    def test_oracle_tools_import_unmodified_with_shim(self):
        for name in ("scrape_google_ai", "fetch_injuries_aimode",
                     "fetch_stats_aimode", "fetch_referee_aimode",
                     "fetch_xg_fallback"):
            self.assertIsNotNone(gam.oracle_tool(name))

    def test_askers_are_imported_oracle_classes_verbatim(self):
        core = gam.oracle_tool("fetch_injuries_aimode")
        stats = gam.oracle_tool("fetch_stats_aimode")
        shared = gam.oracle_asker("shared")
        stats_asker = gam.oracle_asker("stats", timeout_s=45)
        self.assertIs(type(shared), core.LiveAsker)
        self.assertIs(type(stats_asker), stats.StatsAsker)
        self.assertTrue(issubclass(stats.StatsAsker, core.LiveAsker))

    def test_no_mirrored_browser_layer_remains(self):
        source = (Path(__file__).resolve().parents[1] /
                  "google_ai_mode.py").read_text()
        for forbidden in ("class SerialAsker", "proxy_from_env",
                          "find_chromium", "egress_ca_spki_pin",
                          "executable_path", "ignore-certificate",
                          "new_context(", "chromium.launch("):
            self.assertNotIn(forbidden, source)
        for required in ('fetch_injuries_aimode").LiveAsker',
                         'fetch_stats_aimode").StatsAsker',
                         "fetch_xg_fallback_table(",
                         "vm_egress_preflight", "ensure-relay.sh",
                         "certutil", "127.0.0.1:18080",
                         "Peter approved 24 Dec 2026 12:59 WAT"):
            self.assertIn(required, source)

    def test_xg_live_invokes_oracle_table_directly_queue_workers(self):
        xg_tool = gam.oracle_tool("fetch_xg_fallback")
        calls = []

        async def fake_table(teams, max_workers=None, wait_ms=4000):
            calls.append((list(teams), max_workers, wait_ms))
            return {"alpha fc": {
                "team": "Alpha FC", "xgf": 1.4, "xga": 1.1, "n": 11,
                "competition": "Test League", "season": "2026/27",
                "metric_kind": "measured_xg", "as_of": "2026-12-23",
                "source_urls": ["https://footystats.org/clubs/alpha-1"],
                "src": "google_ai", "fetched_at": DATE}}

        original = xg_tool.fetch_xg_fallback_table
        xg_tool.fetch_xg_fallback_table = fake_table
        try:
            with tempfile.TemporaryDirectory() as tmp:
                cache = Path(tmp) / "ai_mode_xg.json"
                structured = {"arsenal": {"xgf": 2.1, "xga": 0.9,
                                          "src": "fotmob"}}
                stats = gam.collect_xg(
                    ["Arsenal", "Alpha FC"], structured, cache, None,
                    sleep_s=0, live=True,
                    team_scopes=xg_scopes(["Alpha FC"]), date=DATE)
        finally:
            xg_tool.fetch_xg_fallback_table = original
        self.assertEqual(calls, [(["Alpha FC"], 1, 4000)])
        self.assertEqual(stats["queried"], 1)
        self.assertEqual(stats["matched"], 1)
        self.assertEqual(stats["merged"]["arsenal"]["src"], "fotmob")
        self.assertNotIn("src", stats["merged"]["alpha fc"])
        self.assertNotIn("confidence", stats["merged"]["alpha fc"])
        # Cache table keeps provenance for audit.
        self.assertEqual(stats["table"]["alpha fc"]["src"],
                         "google_ai")


class _Proc:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


FP = "AA:BB:CC:DD"


def fake_runner_factory(relay_ok=True, nss_fp=FP, ca_fp=FP):
    calls = []

    def runner(cmd, capture_output=True, text=True, timeout=None):
        calls.append(list(cmd))
        if cmd[0] == "bash":
            return _Proc(0 if relay_ok else 1,
                         "relay healthy on 127.0.0.1:18080\n")
        if cmd[0] == "openssl":
            return _Proc(0, "sha256 Fingerprint=%s\n" % ca_fp)
        if cmd[0] == "certutil" and "-L" in cmd:
            if nss_fp is None:
                return _Proc(1, "", "not found")
            return _Proc(0, "Fingerprint (SHA-256):\n    %s\n" % nss_fp)
        return _Proc(0)

    runner.calls = calls
    return runner


class EgressPlumbingTest(unittest.TestCase):
    # Test-change-reason: the fake runner fakes subprocess, but the
    # preflight also checks that the relay script and the egress CA
    # file exist, and those paths only exist on the VM. On a clean
    # hosted runner both checks failed before the fake runner ran
    # (hosted main run 52808072646, 30 Dec 2026). The tests now
    # create the files in a temporary directory and inject the
    # paths, so the same plumbing is proven on any machine. No
    # assertion is weakened; the missing-file refusal stays covered
    # by the relay-failure test below and the production defaults
    # are unchanged.
    def _vm_paths(self, tmp):
        script = Path(tmp) / "ensure-relay.sh"
        script.write_text("#!/bin/sh\n", encoding="utf-8")
        ca = Path(tmp) / "hatch-egress-ca.pem"
        ca.write_text("fake ca\n", encoding="utf-8")
        return script, ca, Path(tmp) / "nssdb"

    def test_preflight_sets_proxy_env_when_relay_and_trust_pass(self):
        env = {"no_proxy": "example.org"}
        runner = fake_runner_factory()
        with tempfile.TemporaryDirectory() as tmp:
            script, ca, nssdb = self._vm_paths(tmp)
            record = gam.vm_egress_preflight(
                env=env, runner=runner, relay_script=script,
                ca_path=ca, nssdb=nssdb)
        self.assertTrue(record["ok"])
        self.assertEqual(record["route"], "env-proxy-relay-nss")
        self.assertEqual(record["ca_trust"]["action"],
                         "already-trusted")
        for key in gam.PROXY_ENV_KEYS:
            self.assertEqual(env[key], "http://127.0.0.1:18080")
        self.assertIn("127.0.0.1", env["no_proxy"])
        self.assertIn("example.org", env["no_proxy"])
        # Idempotent trust: no certutil write when fingerprint matches.
        writes = [c for c in runner.calls
                  if c[0] == "certutil" and ("-A" in c or "-D" in c)]
        self.assertEqual(writes, [])

    def test_preflight_never_half_routes_on_relay_failure(self):
        env = {"https_proxy": "http://upstream.invalid:3128"}
        record = gam.vm_egress_preflight(
            env=env, runner=fake_runner_factory(relay_ok=False))
        self.assertFalse(record["ok"])
        self.assertIsNone(record["proxy_env"])
        self.assertEqual(env["https_proxy"],
                         "http://upstream.invalid:3128")

    def test_rotated_ca_replaced_under_named_entry(self):
        runner = fake_runner_factory(nss_fp="11:22:33:44")
        with tempfile.TemporaryDirectory() as tmp:
            _script, ca, nssdb = self._vm_paths(tmp)
            trust = gam._trust_egress_ca(
                runner=runner, ca_path=ca, nssdb=nssdb)
        # Fingerprint readback still shows the old fake value, so the
        # record honestly reports not-ok; the write path is proven.
        self.assertEqual(trust["action"], "replaced-rotated-ca")
        verbs = [c[1] for c in runner.calls if c[0] == "certutil"]
        self.assertIn("-D", verbs)
        self.assertIn("-A", verbs)
        add = [c for c in runner.calls
               if c[0] == "certutil" and "-A" in c][0]
        self.assertIn(gam.EGRESS_CA_NICKNAME, add)
        self.assertIn("C,,", add)

class CloudEgressTest(unittest.TestCase):
    def fixture_record(self):
        path = (Path(__file__).resolve().parent / "fixtures" /
                "cloud_ai_mode_goztepe_corum_2026-12-24.json")
        return json.loads(path.read_text())

    def goztepe_event(self):
        return {"eventId": "sr:match:77951350",
                "home": "Goztepe Izmir", "away": "Corum FK",
                "league": "Turkiye Kupasi",
                "kickoff_wat": DATE + "T15:00:00+01:00",
                "marketCount_listing": 223, "stats": {}}

    def test_cloud_summary_parses_through_oracle_parsers(self):
        record = self.fixture_record()
        self.assertFalse(record["verbatim"])
        self.assertEqual(record["evidence_kind"],
                         "cloud_browser_raw_summary")
        text = gam.render_cloud_summary_text(record)
        core = gam.oracle_tool("fetch_injuries_aimode")
        referee_tool = gam.oracle_tool("fetch_referee_aimode")
        injuries = core.parse_injuries_answer(
            text, record["home"], record["away"])
        self.assertEqual(injuries["status"], "found")
        self.assertEqual(len(injuries["home"]), 7)
        self.assertEqual(len(injuries["away"]), 6)
        self.assertEqual(injuries["home"][0],
                         {"name": "Furkan Bayir", "type": "out",
                          "reason": "cruciate"})
        self.assertEqual(injuries["away"][0]["type"], "suspended")
        self.assertEqual(injuries["away"][0]["reason"], "red card")
        referee = referee_tool.parse_referee_answer(text)
        self.assertEqual(referee["referee"], "Yucel Buyuk")
        self.assertEqual(referee["status"], "found")
        # No average was summarised, so none is invented.
        self.assertIsNone(referee["avgYellowCards"])
        self.assertIsNone(referee["penaltiesPerMatch"])

    def test_cloud_ingest_cache_shape_census_and_no_overwrite(self):
        record = self.fixture_record()
        text = gam.render_cloud_summary_text(record)
        with tempfile.TemporaryDirectory() as tmp:
            out = gam.ingest_cloud_shared_answer(
                [self.goztepe_event()], DATE, tmp, record["eventId"],
                text, fetched_at=record["fetched_at_utc"])
            self.assertTrue(out["seeded"])
            self.assertFalse(out["verbatim"])
            cache = json.loads(Path(out["cache_file"]).read_text())
            entry = cache[record["eventId"]]
            for key in ("home", "away", "league", "query", "answer",
                        "source", "fetchedAt"):
                self.assertIn(key, entry)
            self.assertEqual(entry["egress"], "cloud_browser")
            self.assertEqual(entry["evidence_kind"],
                             "cloud_browser_raw_summary")
            self.assertEqual(entry["source"], "google_ai_mode")
            self.assertEqual(out["census"]["backfill_referee"],
                             {"present": 1, "of": 1, "absent": 0,
                              "joined": 1, "consumed": 0})
            self.assertEqual(out["census"]["backfill_injuries"]
                             ["present"], 1)
            self.assertNotIn("google_ai", json.dumps(out["census"]))
            again = gam.ingest_cloud_shared_answer(
                [self.goztepe_event()], DATE, tmp, record["eventId"],
                text, fetched_at=record["fetched_at_utc"])
            self.assertFalse(again["seeded"])
            with self.assertRaises(ValueError):
                gam.ingest_cloud_shared_answer(
                    [self.goztepe_event()], DATE, tmp,
                    record["eventId"], "Referee: Someone Else.")

    def test_cloud_raw_text_ask_seam_exact_query_only(self):
        ask = gam.cloud_raw_text_ask({"exact query": "raw answer"})
        self.assertEqual(ask("exact query"), "raw answer")
        self.assertIsNone(ask("different query"))
        # The seam drives the normal shared collector unchanged.
        with tempfile.TemporaryDirectory() as tmp:
            core = gam.oracle_tool("fetch_injuries_aimode")
            shaped = gam.sidecar_shape([self.goztepe_event()], DATE)
            fixture = core.select_fixtures(shaped, DATE)[0]
            query = core.build_query(fixture, DATE)
            record = self.fixture_record()
            seam = gam.cloud_raw_text_ask(
                {query: gam.render_cloud_summary_text(record)})
            shared = gam.collect_referee_injuries(
                [self.goztepe_event()], DATE, tmp, seam, sleep_s=0)
            self.assertEqual(shared["collect"]["queried"], 1)
            self.assertEqual(shared["referee_found"], 1)
            self.assertEqual(shared["injuries"][0]["home_count"], 7)
            self.assertEqual(shared["injuries"][0]["away_count"], 6)

    def test_cloud_pack_priority_no_caps_templates_and_paths(self):
        events = [self.goztepe_event(),
                  gap_event("sr:match:9", "Kappa FC", "Lambda FC")]
        events[1]["marketCount_listing"] = 300
        events[1]["league"] = "Test League"
        with tempfile.TemporaryDirectory() as tmp:
            pack = gam.build_cloud_query_pack(
                events, DATE, tmp,
                structured_xg={"kappa fc": {"xgf": 1.5, "xga": 1.0,
                                            "src": "fotmob"}},
                true_gap_event_ids=[events[0]["eventId"]],
                answered_shared_event_ids=[events[0]["eventId"]])
            tiers = {t["tier"]: t for t in pack["tiers"]}
            stats = tiers["stats_gap_thin"]
            # Both fixtures lack recent-results data, so both queue.
            self.assertEqual(stats["fixtures"], 2)
            self.assertEqual(stats["queries"], 4)
            self.assertEqual(stats["deferred"], 0)
            self.assertIn("last 10 completed matches",
                          stats["entries"][0]["query"])
            self.assertIn("stats_aimode", stats["entries"][0]
                          ["cache_path"])
            shared = tiers["referee_injuries_shared"]
            self.assertEqual(shared["queries"], 1)
            self.assertEqual(shared["entries"][0]["eventId"],
                             "sr:match:9")
            self.assertIn("list each team's confirmed injured",
                          shared["entries"][0]["query"])
            self.assertTrue(shared["entries"][0]["cache_path"]
                            .endswith("raw_%s.json" % DATE))
            xg = tiers["xg_all_fixtures"]
            teams = [e["team"] for e in xg["entries"]]
            self.assertNotIn("Kappa FC", teams)
            self.assertIn("Lambda FC", teams)
            # Lane 215: pack query is the atomic exact JSON
            # template demanding every validator proof field.
            for _key in ("football expected goals", "competition",
                         "season", "matches_sample", "as_of",
                         "source_urls"):
                self.assertIn(_key, xg["entries"][0]["query"])
            self.assertIsNone(pack["execution"]["query_cap"])
            self.assertIsNone(pack["execution"]["budget_cap_s"])
            self.assertTrue(pack["execution"]["same_page_multi_query"])
            self.assertEqual(
                stats["entries"][0]["execution"]["sleep_s"], 0.0)

    def test_kickoff_offset_parsed_for_pack_order(self):
        shaped = gam.sidecar_shape([self.goztepe_event()], DATE)
        self.assertEqual(shaped[0]["kickoff_utc"],
                         DATE + "T14:00:00Z")


class CloudRefereeBatchTest(unittest.TestCase):
    """Transcribed cloud referee batch, 24 Dec 2026.

    Evidence fixture is the main agent transcription summary of
    the cloud browser answers: names, statuses and referee
    averages exact, prose omitted. Rendered text goes through
    the imported parse_referee_answer and parse_injuries_answer
    and their verdicts stand, including the two Sharjah away
    names the Oracle name pattern drops because they carry
    initials. None-reported notes stay unknown or none_reported
    exactly as the parser judges the transcribed words. Nothing
    is confirmed zero.
    """

    def batch(self):
        path = (Path(__file__).resolve().parent / "fixtures" /
                "cloud_referee_answers_2026-12-24.json")
        return json.loads(path.read_text())

    def events(self):
        events = []
        for i, record in enumerate(self.batch()["fixtures"]):
            home, away = [p.strip() for p in
                          record["fixture"].split(" vs ", 1)]
            events.append({
                "eventId": "sr:match:cloudref%d" % i,
                "home": home, "away": away, "league": "Test League",
                "kickoff_wat": DATE + "T20:00:00+01:00",
                "marketCount_listing": 200, "stats": {}})
        return events

    def test_render_parse_counts_and_parser_judgements(self):
        core = gam.oracle_tool("fetch_injuries_aimode")
        referee_tool = gam.oracle_tool("fetch_referee_aimode")
        rows = {}
        for record in self.batch()["fixtures"]:
            text = gam.render_cloud_referee_answer(record)
            home, away = [p.strip() for p in
                          record["fixture"].split(" vs ", 1)]
            self.assertIn(home + ":", text)
            self.assertIn(away + ":", text)
            rows[record["fixture"]] = (
                text, referee_tool.parse_referee_answer(text),
                core.parse_injuries_answer(text, home, away))
        self.assertEqual(len(rows), 12)
        found = [f for f, (_, r, _) in rows.items()
                 if r["status"] == "found"]
        self.assertEqual(len(found), 4)
        self.assertEqual(
            rows["Ceramica Cleopatra vs AL Ahly SC (EGY)"][1],
            {"referee": "Mahmoud Nagy", "avgYellowCards": 3.33,
             "penaltiesPerMatch": None, "status": "found"})
        # The transcribed range renders whole. The parser alone
        # takes the first number from it.
        petrojet_text, petrojet_ref, petrojet_inj = rows[
            "Suez Petrojet vs Modern Sport FC"]
        self.assertIn("3.00 to 3.25", petrojet_text)
        self.assertEqual(petrojet_ref["referee"], "Mohamed Maarouf")
        self.assertEqual(petrojet_ref["avgYellowCards"], 3.0)
        self.assertEqual(petrojet_inj["home_status"], "listed")
        self.assertEqual(petrojet_inj["away_status"], "unknown")
        besiktas = rows["Besiktas Istanbul vs Eskisehirspor"][1]
        self.assertEqual(besiktas["referee"], "Davut Dakul Çelik")
        self.assertEqual(besiktas["avgYellowCards"], 5.13)
        statuses = [i["status"] for (_, _, i) in rows.values()]
        self.assertEqual(statuses.count("found"), 7)
        self.assertEqual(statuses.count("none_reported"), 2)
        self.assertEqual(statuses.count("unknown"), 3)
        # Sharjah away names carry initials. Exact names render,
        # the Oracle name pattern drops both, side stays unknown.
        sharjah_text, _, sharjah = rows["Sharjah FC vs Al Ain FC"]
        self.assertIn("A. Sarshogh", sharjah_text)
        self.assertIn("J. Silva Oliveira Junior", sharjah_text)
        self.assertEqual(sharjah["away"], [])
        self.assertEqual(sharjah["status"], "unknown")
        # None-reported wording is judged, never upgraded: the
        # two fixture notes the parser reads as none reported,
        # the rest unknown, none confirmed zero anywhere.
        self.assertEqual(
            rows["Dunbeholden FC vs Arnett Gardens FC"][2]["status"],
            "none_reported")
        self.assertEqual(
            rows["Dodoma FC vs Young Africans SC"][2]["status"],
            "none_reported")
        self.assertEqual(
            rows["Racing United FC vs Mount Pleasant FC"][2]
            ["status"], "unknown")
        self.assertEqual(
            rows["Tru-Juice FC vs Montego Bay United"][2]["status"],
            "unknown")
        players = sum(len(i["home"]) + len(i["away"])
                      for (_, _, i) in rows.values())
        self.assertEqual(players, 40)

    def test_batch_ingest_cache_provenance_census_with_goztepe(self):
        goztepe_record = json.loads(
            (Path(__file__).resolve().parent / "fixtures" /
             "cloud_ai_mode_goztepe_corum_2026-12-24.json")
            .read_text())
        goztepe_event = {"eventId": "sr:match:77951350",
                         "home": "Goztepe Izmir", "away": "Corum FK",
                         "league": "Turkiye Kupasi",
                         "kickoff_wat": DATE + "T15:00:00+01:00",
                         "marketCount_listing": 223, "stats": {}}
        events = self.events() + [goztepe_event]
        with tempfile.TemporaryDirectory() as tmp:
            gam.ingest_cloud_shared_answer(
                events, DATE, tmp, goztepe_record["eventId"],
                gam.render_cloud_summary_text(goztepe_record),
                fetched_at=goztepe_record["fetched_at_utc"])
            out = gam.ingest_cloud_referee_batch(
                events, DATE, tmp, self.batch(),
                fetched_at="2026-12-24T12:16:00Z")
            counts = out["counts"]
            self.assertEqual(counts["fixtures"], 12)
            self.assertEqual(counts["seeded"], 12)
            self.assertEqual(counts["unmatched"], [])
            self.assertEqual(counts["referee_found"], 4)
            self.assertEqual(counts["referee_unknown"], 8)
            self.assertEqual(counts["injuries_found"], 7)
            self.assertEqual(counts["injuries_none_reported"], 2)
            self.assertEqual(counts["injuries_unknown"], 3)
            self.assertEqual(counts["players_transcribed"], 42)
            self.assertEqual(counts["players_parsed"], 40)
            self.assertEqual(
                counts["players_dropped_by_parser"], 2)
            self.assertFalse(out["verbatim"])
            self.assertNotIn("confidence", out)
            self.assertEqual(out["evidence_kind"],
                             "cloud_browser_transcription")
            cache = json.loads(Path(out["cache_file"]).read_text())
            self.assertEqual(len(cache), 13)
            entry = cache["sr:match:cloudref0"]
            for key in ("home", "away", "league", "query",
                        "answer", "source", "fetchedAt"):
                self.assertIn(key, entry)
            self.assertEqual(entry["egress"], "cloud_browser")
            self.assertEqual(entry["evidence_kind"],
                             "cloud_browser_transcription")
            self.assertFalse(entry["verbatim"])
            self.assertEqual(entry["confidence"], "low")
            self.assertEqual(entry["source"], "google_ai_mode")
            # Census covers the batch plus the earlier Goztepe
            # cloud answer: referee found five of thirteen,
            # injuries known on ten of thirteen, where known is
            # found plus none reported and never confirmed zero.
            self.assertEqual(out["census"]["backfill_referee"],
                             {"present": 5, "of": 13, "absent": 8,
                              "joined": 5, "consumed": 0})
            self.assertEqual(
                out["census"]["backfill_injuries"]["present"], 10)
            self.assertEqual(
                out["census"]["backfill_injuries"]["of"], 13)
            self.assertNotIn("google_ai", json.dumps(out["census"]))
            # Re-ingest seeds nothing. A changed answer refuses.
            again = gam.ingest_cloud_referee_batch(
                events, DATE, tmp, self.batch(),
                fetched_at="2026-12-24T12:16:00Z")
            self.assertEqual(again["counts"]["seeded"], 0)
            changed = self.batch()
            changed["fixtures"][0]["referee"] = "Someone Else"
            with self.assertRaises(ValueError):
                gam.ingest_cloud_referee_batch(
                    events, DATE, tmp, changed)

    def test_batch_unmatched_fixture_reported_not_seeded(self):
        batch = self.batch()
        batch["fixtures"] = batch["fixtures"][:1]
        with tempfile.TemporaryDirectory() as tmp:
            out = gam.ingest_cloud_referee_batch(
                self.events()[1:], DATE, tmp, batch)
            self.assertEqual(out["counts"]["seeded"], 0)
            self.assertEqual(
                out["counts"]["unmatched"],
                ["Ceramica Cleopatra vs AL Ahly SC (EGY)"])
            self.assertIsNone(out["fixtures"][0]["eventId"])
            self.assertEqual(
                out["fixtures"][0]["referee"]["status"], "found")


class CloudStatsIngestTest(unittest.TestCase):
    """Transcribed cloud stats answers, 24 Dec 2026 true gaps.

    Evidence fixture is the main agent transcription of the cloud
    browser handoff, source urls omitted and noted in the file.
    The imported Oracle parse_side, validate_rows and finalize
    judge every side. Nine sides validate ok with ten rows each.
    Goztepe is the honest exception: the answer named the club
    Göztepe S.K. while the fixture listing says Goztepe Izmir,
    and the imported same-team check wants every distinctive
    listing token in the answer name, so it returns wrong_team.
    The render keeps the transcribed name; nobody substitutes
    the query name to force a pass.
    """

    PAIRS = [
        ("sr:match:77951350", "Goztepe Izmir", "Corum FK",
         "Turkiye Kupasi", "15:00"),
        ("sr:match:76911514", "Shenavar Sazi Qeshm",
         "Ario Eslamshahr", "Azadegan League", "13:45"),
        ("sr:match:77499754", "Trabzonspor", "Sebat Genclik Spor",
         "Turkiye Kupasi", "17:00"),
        ("sr:match:76511120", "Maccabi Holon FC",
         "Maccabi Kishronot Hadera", "Liga Al, Women", "17:00"),
        ("sr:match:76511122", "Maccabi Tel Aviv WFC",
         "Bnot Netanya FC", "Liga Al, Women", "17:00"),
    ]

    def record(self):
        path = (Path(__file__).resolve().parent / "fixtures" /
                "cloud_stats_answers_2026-12-24.json")
        return json.loads(path.read_text())

    def events(self):
        return [{"eventId": eid, "home": home, "away": away,
                 "league": league,
                 "kickoff_wat": "%sT%s:00+01:00" % (DATE, ko),
                 "marketCount_listing": 200, "stats": {}}
                for eid, home, away, league, ko in self.PAIRS]

    def test_render_named_plus_matches_no_invented_url(self):
        record = self.record()
        self.assertEqual(len(record["teams"]), 10)
        for team in record["teams"]:
            rendered = json.loads(
                gam.render_cloud_stats_answer(team))
            self.assertEqual(rendered["team"], team["named"])
            self.assertEqual(len(rendered["matches"]), 10)
            for match in rendered["matches"]:
                self.assertNotIn("source", match)
        goztepe = json.loads(gam.render_cloud_stats_answer(
            record["teams"][0]))
        # Half-time was not transcribed for this side, so the
        # keys stay absent and the validator records null.
        self.assertNotIn("ht_for", goztepe["matches"][0])
        shenavar = json.loads(gam.render_cloud_stats_answer(
            record["teams"][2]))
        self.assertEqual(shenavar["matches"][0]["ht_for"], 0)
        self.assertEqual(shenavar["matches"][0]["ht_against"], 1)

    def test_ingest_finalize_status_rows_rejected_and_census(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = gam.ingest_cloud_stats_answers(
                self.events(), DATE, tmp, self.record(),
                fetched_at="2026-12-24T12:11:00Z")
            by_id = {f["eventId"]: f for f in out["fixtures"]}
            self.assertEqual(len(by_id), 5)
            goztepe = by_id["sr:match:77951350"]
            self.assertEqual(goztepe["status"], "insufficient")
            self.assertEqual(goztepe["sides"]["home"]["status"],
                             "wrong_team")
            self.assertEqual(
                goztepe["sides"]["home"]["team_named"],
                "Göztepe S.K.")
            self.assertEqual(goztepe["sides"]["home"]["rows"], 0)
            self.assertEqual(
                goztepe["sides"]["home"]["rejected"], 0)
            self.assertEqual(goztepe["sides"]["away"]["status"],
                             "ok")
            self.assertEqual(goztepe["sides"]["away"]["rows"], 10)
            for eid, fixture in by_id.items():
                if eid == "sr:match:77951350":
                    continue
                self.assertEqual(fixture["status"], "ok", eid)
                for side in ("home", "away"):
                    judged = fixture["sides"][side]
                    self.assertEqual(judged["status"], "ok", eid)
                    self.assertEqual(judged["rows"], 10, eid)
                    self.assertEqual(judged["rejected"], 0, eid)
            census = out["census"]
            self.assertEqual(census["cache_entries"], 5)
            self.assertEqual(census["cache_ok"], 4)
            self.assertEqual(census["cache_insufficient"], 1)
            self.assertEqual(census["sides"], 10)
            self.assertEqual(census["sides_ok"], 9)
            self.assertEqual(census["valid_rows"], 90)
            self.assertEqual(census["rejected_rows"], 0)
            self.assertEqual(census["seeded_sides"], 10)
            self.assertFalse(census["verbatim"])
            self.assertTrue(census["source_urls_omitted"])
            # Cache entry shape matches the Oracle collector.
            entry = json.loads(
                Path(goztepe["cache_file"]).read_text())
            self.assertEqual(entry["source"], "aimode")
            self.assertEqual(entry["egress"], "cloud_browser")
            self.assertEqual(entry["evidence_kind"],
                             "cloud_browser_transcription")
            corum_rows = entry["sides"]["away"]["rows"]
            self.assertEqual(len(corum_rows), 10)
            self.assertIsNone(corum_rows[0]["htGf"])
            self.assertIsNone(corum_rows[0]["url"])
            # Re-ingest of the same transcription seeds nothing.
            again = gam.ingest_cloud_stats_answers(
                self.events(), DATE, tmp, self.record(),
                fetched_at="2026-12-24T12:11:00Z")
            self.assertEqual(again["census"]["seeded_sides"], 0)
            self.assertEqual(again["census"]["cache_ok"], 4)

    def test_ingest_refuses_different_cached_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            gam.ingest_cloud_stats_answers(
                self.events(), DATE, tmp, self.record())
            changed = self.record()
            changed["teams"][1]["rows"][0][3] = 9
            with self.assertRaises(ValueError):
                gam.ingest_cloud_stats_answers(
                    self.events(), DATE, tmp, changed)

    def test_ingest_unmatched_team_refused(self):
        record = self.record()
        record["teams"] = record["teams"][:1]
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                gam.ingest_cloud_stats_answers(
                    self.events()[1:], DATE, tmp, record)



class BackfillPolicyTest(unittest.TestCase):
    """Peter policy 24 Dec 2026: no caps, no downstream tag."""

    def test_defaults_have_no_query_or_budget_cap(self):
        self.assertIsNone(gam.DEFAULT_MAX_QUERIES)
        self.assertIsNone(gam.DEFAULT_BUDGET_S)
        self.assertEqual(gam.DEFAULT_SLEEP_S, 0.0)

    def test_xg_queue_over_forty_teams_all_asked_neutral(self):
        teams = ["Team %02d FC" % i for i in range(55)]
        asked = []

        def ask(query):
            asked.append(query)
            return xg_json_answer(query)

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "ai_mode_xg.json"
            stats = gam.collect_xg(teams, {}, cache, ask, sleep_s=0,
                                   sleep=lambda s: None,
                                   team_scopes=xg_scopes(teams), date=DATE)
            self.assertEqual(len(asked), 55)
            self.assertEqual(stats["gap"], 55)
            self.assertEqual(stats["queried"], 55)
            self.assertEqual(stats["answered"], 55)
            self.assertEqual(stats["parsed"], 55)
            self.assertEqual(stats["consumed"], 55)
            self.assertEqual(stats["remaining_teams"], [])
            merged_text = json.dumps(stats["merged"])
            self.assertNotIn("google_ai", merged_text)
            self.assertNotIn("confidence", merged_text)
            self.assertNotIn("penalty", merged_text)
            cached = json.loads(cache.read_text())
            self.assertEqual(
                list(cached.values())[0]["src"], "google_ai")

    def test_captcha_switches_route_and_queue_continues(self):
        routes = [
            ("vm", lambda q: "unusual traffic recaptcha"),
            ("cloud", lambda q: xg_json_answer(q)),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            stats = gam.collect_xg(
                ["Alpha FC", "Beta FC"], {},
                Path(tmp) / "ai_mode_xg.json", None,
                ask_routes=routes, sleep_s=0, sleep=lambda s: None,
                team_scopes=xg_scopes(["Alpha FC", "Beta FC"]), date=DATE,
                now=FIXED_NOW)
            self.assertFalse(stats["blocked"])
            self.assertTrue(stats["route_blocked"])
            self.assertEqual(stats["blocked_routes"], ["vm"])
            self.assertEqual(stats["matched"], 2)
            self.assertEqual(stats["remaining_teams"], [])

    def test_run_query_queue_parallel_same_page_batches(self):
        entries = [{"query": "q%d" % i} for i in range(12)]
        batches = gam.same_page_batches(entries, workers=3)
        self.assertEqual([len(b) for b in batches], [4, 4, 4])
        seen = []

        def ask(query):
            seen.append(query)
            return "answer " + query

        result = gam.run_query_queue(entries, [("cloud", ask)],
                                     workers=3)
        self.assertEqual(result["queried"], 12)
        self.assertEqual(result["answered"], 12)
        self.assertEqual(result["workers"], 3)
        self.assertEqual(sorted(seen),
                         sorted(e["query"] for e in entries))

    def test_pack_queue_sized_from_gaps_over_forty(self):
        events = [gap_event("sr:match:%d" % i, "Home %d FC" % i,
                            "Away %d FC" % i) for i in range(30)]
        with tempfile.TemporaryDirectory() as tmp:
            pack = gam.build_cloud_query_pack(events, DATE, tmp)
            tiers = {t["tier"]: t for t in pack["tiers"]}
            self.assertEqual(tiers["stats_gap_thin"]["queries"], 60)
            self.assertEqual(
                tiers["referee_injuries_shared"]["queries"], 30)
            self.assertEqual(tiers["xg_all_fixtures"]["queries"], 60)
            self.assertEqual(tiers["xg_all_fixtures"]["teams"], 60)
            for tier in tiers.values():
                self.assertEqual(tier["deferred"], 0)
            self.assertIsNone(pack["execution"]["query_cap"])

    def test_thin_stats_fill_missing_side_never_overwrite(self):
        event = gap_event()
        event["stats"] = {
            "stats_season_fixtures": gismo_fixtures(),
            "stats_season_tables": {"home": {"pos": 3}},
            "recentGoals": {
                "home": {"scored_avg": 9.9, "conceded_avg": 0.1,
                         "n": 10}}}
        self.assertTrue(gam.stats_gap(event)["gap"])

        def ask(query):
            team = "Alpha FC" if "Alpha FC" in query else "Beta FC"
            return stats_answer(team)

        with tempfile.TemporaryDirectory() as tmp:
            result = gam.collect_stats([event], DATE, tmp, ask,
                                       sleep_s=0)
            self.assertEqual(result["ok"], 1)
            applied = gam.apply_stats_cache([event], DATE, tmp)
            filled = applied["events"][0]
            self.assertEqual(applied["filled"], 1)
            # Existing structured home rate wins.
            self.assertEqual(
                filled["stats"]["recentGoals"]["home"]["scored_avg"],
                9.9)
            # Missing away side and season block beside it fill.
            self.assertEqual(
                filled["stats"]["recentGoals"]["away"]["scored_avg"],
                2.0)
            self.assertIn("stats_season_tables", filled["stats"])
            self.assertNotIn("google_ai", json.dumps(filled))
            self.assertNotIn("aimode", json.dumps(filled["stats"]))

    def test_priority_future_kickoff_market_severity(self):
        early = gap_event("sr:match:early", "Early FC", "Soon FC")
        early["kickoff_wat"] = DATE + "T15:00:00+01:00"
        early["marketCount_listing"] = 50
        late = gap_event("sr:match:late", "Late FC", "Later FC")
        late["kickoff_wat"] = DATE + "T23:00:00+01:00"
        late["marketCount_listing"] = 500
        from datetime import datetime, timezone
        now = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)
        ordered = gam.sort_by_priority([late, early], DATE, now=now)
        self.assertEqual([e["eventId"] for e in ordered],
                         ["sr:match:early", "sr:match:late"])
        deadline = gam.stage_deadline_epoch([late, early], DATE,
                                            now=now)
        self.assertEqual(
            deadline,
            datetime(2026, 12, 24, 13, 30,
                     tzinfo=timezone.utc).timestamp())

    def test_backfill_consumed_by_story_and_tier1(self):
        import slim_events
        import story_selector
        import tier1_ratings
        event = gap_event()

        def shared_ask(query):
            return ("Referee: John Brooks. He averages 4.2 yellow "
                    "cards per match.\nAlpha FC:\n"
                    "- Jane Doe - injured (ruled out)\n"
                    "Beta FC:\nNo injuries reported.")

        def stats_ask(query):
            team = "Alpha FC" if "Alpha FC" in query else "Beta FC"
            return stats_answer(team)

        def xg_ask(query):
            return xg_json_answer(query, 1.80, 1.00)

        with tempfile.TemporaryDirectory() as tmp:
            gam.collect_referee_injuries([event], DATE, tmp,
                                         shared_ask, sleep_s=0)
            gam.collect_stats([event], DATE, tmp, stats_ask,
                              sleep_s=0)
            gam.collect_xg(
                ["Alpha FC", "Beta FC"], {},
                Path(tmp) / "google_ai_mode" / "xg" /
                "ai_mode_xg.json", xg_ask, sleep_s=0,
                sleep=lambda s: None,
                team_scopes=xg_scopes(["Alpha FC", "Beta FC"]), date=DATE,
                now=FIXED_NOW)
            applied = gam.apply_backfill_to_events([event], DATE, tmp)
            filled = applied["events"][0]
            self.assertEqual(applied["consumed"]["stats"], 1)
            self.assertEqual(applied["consumed"]["xg_teams"], 2)
            self.assertEqual(applied["consumed"]["referee"], 1)
            self.assertEqual(applied["consumed"]["injuries"], 1)
            text = json.dumps(filled)
            self.assertNotIn("google_ai", text)
            self.assertNotIn("confidence", text)
            slim = slim_events.slim_row(filled)
            self.assertIn("xg", slim)
            self.assertIn("referee", slim)
            self.assertIn("injuries", slim)
            self.assertIn("recentGoals", slim["stats"])
            feats = story_selector.build_features(slim)
            self.assertEqual(feats["xg_home_pg"], 1.8)
            self.assertEqual(feats["xg_away_pg"], 1.8)
            self.assertEqual(feats["xg_w_used"], 1.0)
            self.assertEqual(feats["last5_home"]["goals_for"], 2.0)
            self.assertEqual(feats["last5_away"]["goals_against"], 1.0)
            self.assertEqual(feats["referee"]["name"], "John Brooks")
            self.assertEqual(feats["referee"]["cards_per_match"], 4.2)
            self.assertIsNone(
                feats["injuries"]["home"]["missing_usual_starters"])
            self.assertEqual(filled["injuries"]["home_count"], 1)
            self.assertIsNone(filled["injuries"]["away_count"])
            split = tier1_ratings.expected_goals_split(filled, {})
            self.assertEqual(split["kind"], "xg")
            self.assertEqual(split["source"], "backfill_xg")
            self.assertEqual(split["total"], 2.8)

    def test_stage_census_funnel_and_resumable(self):
        events = [gap_event()]

        def cloud_ask(query):
            if "last 10 completed matches" in query:
                team = ("Alpha FC" if "Alpha FC" in query
                        else "Beta FC")
                return stats_answer(team)
            if "football expected goals" in query:
                return xg_json_answer(query, 1.80, 1.00)
            return ("Referee: John Brooks. He averages 4.2 yellow "
                    "cards per match.\nAlpha FC:\n"
                    "- Jane Doe - injured (ruled out)\n"
                    "Beta FC:\nNo injuries reported.")

        with tempfile.TemporaryDirectory() as tmp:
            result = gam.run_backfill_stage(
                events, DATE, tmp, cloud_ask=cloud_ask, live=False,
                deadline_epoch=4102444800, now=FIXED_NOW)
            funnel = result["funnel"]
            self.assertEqual(funnel["stats"]["gap"], 1)
            self.assertEqual(funnel["stats"]["queried"], 2)
            self.assertEqual(funnel["stats"]["consumed"], 1)
            self.assertEqual(funnel["xg"]["gap"], 2)
            self.assertEqual(funnel["xg"]["consumed"], 2)
            self.assertEqual(
                funnel["referee_injuries"]["joined"], 2)
            self.assertEqual(
                funnel["referee_injuries"]["consumed"], 0)
            self.assertEqual(result["events"][0]["xg"]["home"]["xgf"],
                             1.8)
            # Second pass resumes from cache and fills the same
            # fields with no cloud queries needed.
            again = gam.run_backfill_stage(
                events, DATE, tmp, cloud_ask=None, live=False,
                deadline_epoch=4102444800, now=FIXED_NOW)
            self.assertEqual(again["funnel"]["xg"]["queried"], 0)
            self.assertEqual(again["summary"]["consumed"]["xg_teams"],
                             2)

    def test_fixed_clock_error_queue_returns(self):
        # Independent review blocking case: a frozen injected
        # clock hung the cloud queue forever, because a failed
        # query sets a retry time seconds ahead and the wake time
        # never arrived. The stage clock must advance on sleep.
        def ask(query):
            raise RuntimeError("boom")

        entries = [{"eventId": "e1", "query": "q1",
                    "kickoff_utc": "2026-12-24T19:00:00+00:00"}]
        result = gam.run_query_queue(
            entries, [("cloud", ask)], now=FIXED_NOW)
        self.assertEqual(result["answers"], {})
        self.assertEqual(result["status"]["q1"]["status"], "error")
        self.assertGreaterEqual(result["queried"], 1)

    def test_started_fixture_is_not_queried(self):
        # The behaviour the wall clock accidentally triggered in
        # lane 58, kept as a named case: once kickoff is inside
        # the buffer, the stage asks nothing for that fixture.
        events = [gap_event()]
        asked = []

        def cloud_ask(query):
            asked.append(query)
            return stats_answer("Alpha FC")

        after_kickoff = datetime(2026, 12, 24, 20, 30,
                                 tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            result = gam.run_backfill_stage(
                events, DATE, tmp, cloud_ask=cloud_ask, live=False,
                deadline_epoch=4102444800, now=after_kickoff)
        self.assertEqual(asked, [])
        self.assertEqual(result["funnel"]["stats"]["queried"], 0)
        self.assertEqual(result["funnel"]["xg"]["queried"], 0)


class Lane185ProducerAccountingTest(unittest.TestCase):
    """Answered expected-goals units are classified at ingest.

    The 25 December 2026 summary said forty-eight answered,
    forty parsed and quarantined, and eight answered with no
    classification. The producer now stamps the reason for
    every quarantined, unparsed and explicitly unavailable
    team. No accepted value is invented.
    """

    def test_collect_xg_48_40_40_8_classification(self):
        teams = ["Team %02d FC" % i for i in range(48)]

        def ask(query):
            team = query.split(" football xG")[0].strip()
            index = int(team.split()[1])
            if index < 40:
                return ("%s xG is 1.42 and xGA is 1.08."
                        % team)
            return "No reliable figure was returned."

        with tempfile.TemporaryDirectory() as tmp:
            stats = gam.collect_xg(
                teams, {}, Path(tmp) / "ai_mode_xg.json",
                ask, sleep_s=0, sleep=lambda s: None,
                date=DATE)
        self.assertEqual(stats["answered"], 48)
        self.assertEqual(stats["parsed"], 40)
        self.assertEqual(stats["matched"], 0)
        self.assertEqual(stats["consumed"], 0)
        self.assertEqual(len(stats["quarantined"]), 40)
        self.assertEqual(stats["lawful_quarantined_count"], 40)
        self.assertEqual(
            set(stats["lawful_quarantined_reasons"]),
            set(stats["quarantined"]))
        self.assertTrue(all(
            reasons for reasons in
            stats["lawful_quarantined_reasons"].values()))
        self.assertEqual(len(stats["unparsed"]), 8)
        self.assertEqual(stats["unparsed_count"], 8)
        self.assertEqual(set(stats["unparsed_reasons"]),
                         set(stats["unparsed"]))
        self.assertTrue(all(
            reasons for reasons in
            stats["unparsed_reasons"].values()))
        self.assertEqual(stats["explicit_unavailable"], [])
        self.assertEqual(stats["explicit_unavailable_count"], 0)

    def test_collect_xg_explicit_unavailable_reason(self):
        def ask(query):
            team = query.split(" football xG")[0].strip()
            return json.dumps({
                "team": team, "competition": "Test League",
                "season": "2026/27", "matches_sample": None,
                "xg_for_per_match": None,
                "xg_against_per_match": None,
                "xg_basis": "unavailable", "as_of": DATE,
                "source_urls": []})

        with tempfile.TemporaryDirectory() as tmp:
            stats = gam.collect_xg(
                ["Alpha FC"], {}, Path(tmp) / "ai_mode_xg.json",
                ask, sleep_s=0, sleep=lambda s: None,
                date=DATE)
        self.assertEqual(stats["answered"], 1)
        self.assertEqual(stats["parsed"], 0)
        self.assertEqual(stats["matched"], 0)
        self.assertEqual(stats["explicit_unavailable"],
                         ["Alpha FC"])
        self.assertIn(
            "unavailable",
            stats["explicit_unavailable_reasons"]
            ["Alpha FC"][0])

    def test_route_continues_after_prose_quarantine_candidate(self):
        # Lane 187, lane 186 finding 1: a prose candidate from
        # the first route must not cap acquisition. The second
        # route carries a record that validates, so the team
        # ends accepted, and the rejected first candidate stays
        # named in the audit trail without counting as
        # quarantined beside the accepted unit.
        routes = [
            ("cloud", lambda q: "Alpha FC xG is 1.42 and "
                                "xGA is 1.08."),
            ("live", lambda q: xg_json_answer(q)),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            stats = gam.collect_xg(
                ["Alpha FC"], {}, Path(tmp) / "ai_mode_xg.json",
                None, ask_routes=routes, sleep_s=0,
                sleep=lambda s: None,
                team_scopes=xg_scopes(["Alpha FC"]), date=DATE)
        self.assertEqual(stats["queried"], 2)
        self.assertEqual(stats["answered"], 1)
        self.assertEqual(stats["parsed"], 1)
        self.assertEqual(stats["matched"], 1)
        self.assertEqual(stats["quarantined"], [])
        self.assertEqual(stats["lawful_quarantined_count"], 0)
        self.assertEqual(stats["unparsed"], [])
        self.assertEqual(stats["explicit_unavailable"], [])
        rejections = stats["route_rejections"]
        self.assertEqual(len(rejections), 1)
        self.assertEqual(rejections[0]["team"], "Alpha FC")
        self.assertEqual(rejections[0]["route"], "cloud")
        self.assertIn("prose_xg_no_sample_source_as_of",
                      rejections[0]["reasons"])
        accepted = list(stats["table"].values())[0]
        self.assertIn("prose_xg_no_sample_source_as_of",
                      accepted["prior_route_rejection_reasons"])

    def test_route_continues_after_validator_rejection(self):
        def rejected(query):
            team = query.split(" football xG")[0].strip()
            return json.dumps({
                "team": team, "competition": "Test League",
                "season": "2026/27", "matches_sample": None,
                "xg_for_per_match": 1.42,
                "xg_against_per_match": 1.08,
                "xg_basis": "expected_goals", "as_of": DATE,
                "source_urls": []})

        routes = [("cloud", rejected),
                  ("live", lambda q: xg_json_answer(q))]
        with tempfile.TemporaryDirectory() as tmp:
            stats = gam.collect_xg(
                ["Alpha FC"], {}, Path(tmp) / "ai_mode_xg.json",
                None, ask_routes=routes, sleep_s=0,
                sleep=lambda s: None,
                team_scopes=xg_scopes(["Alpha FC"]), date=DATE)
        self.assertEqual(stats["answered"], 1)
        self.assertEqual(stats["matched"], 1)
        self.assertEqual(stats["quarantined"], [])
        self.assertTrue(stats["route_rejections"][0]["reasons"])

    def test_all_routes_rejected_classifies_once_with_reasons(self):
        def rejected(query):
            team = query.split(" football xG")[0].strip()
            return json.dumps({
                "team": team, "competition": "Test League",
                "season": "2026/27", "matches_sample": None,
                "xg_for_per_match": 1.42,
                "xg_against_per_match": 1.08,
                "xg_basis": "expected_goals", "as_of": DATE,
                "source_urls": []})

        routes = [
            ("cloud", lambda q: "Alpha FC xG is 1.42 and "
                                "xGA is 1.08."),
            ("live", rejected),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            stats = gam.collect_xg(
                ["Alpha FC"], {}, Path(tmp) / "ai_mode_xg.json",
                None, ask_routes=routes, sleep_s=0,
                sleep=lambda s: None,
                team_scopes=xg_scopes(["Alpha FC"]), date=DATE)
        self.assertEqual(stats["queried"], 2)
        self.assertEqual(stats["answered"], 1)
        self.assertEqual(stats["parsed"], 1)
        self.assertEqual(stats["matched"], 0)
        self.assertEqual(stats["quarantined"], ["Alpha FC"])
        self.assertEqual(stats["lawful_quarantined_count"], 1)
        reasons = stats["lawful_quarantined_reasons"]["Alpha FC"]
        self.assertIn("prose_xg_no_sample_source_as_of", reasons)
        self.assertTrue(any(
            "sample" in reason or "source" in reason
            for reason in reasons), reasons)
        classified = (stats["matched"]
                      + stats["lawful_quarantined_count"]
                      + stats["unparsed_count"]
                      + stats["explicit_unavailable_count"])
        self.assertEqual(classified, stats["answered"])

    def test_collector_never_invents_classification_reasons(self):
        # Lane 187, lane 186 finding 4: a listed team with no
        # recorded reason stays reasonless in the collector
        # record stream, so the census counts it as a defect
        # instead of reading invented evidence as lawful.
        events = [{"eventId": "sr:match:1", "home": "Alpha FC",
                   "away": "Beta FC"}]
        xg = {"quarantined": ["Alpha FC"],
              "unparsed": ["Beta FC"],
              "explicit_unavailable": [],
              "quarantine_reasons": {},
              "unparsed_reasons": {},
              "explicit_unavailable_reasons": {}}
        records = gam.collector_consumption_records(
            {}, {}, xg, events)
        rows = {row["team"]: row for row in records
                if row["field"] == "expected_goals"}
        self.assertEqual(rows["Alpha FC"]["answered"], 1)
        self.assertNotIn("lawful_quarantined_count",
                         rows["Alpha FC"])
        self.assertNotIn("quarantine_reasons", rows["Alpha FC"])
        self.assertIsNone(
            rows["Alpha FC"]["still_missing_reason"])
        self.assertNotIn("unparsed_count", rows["Beta FC"])
        self.assertNotIn("unparsed_reasons", rows["Beta FC"])
        self.assertIsNone(rows["Beta FC"]["still_missing_reason"])

    def test_apply_stats_cache_form_shapes_fail_closed(self):
        shapes = [
            ("list", ["W", "W", "D"], False),
            ("string", "WWDLW", False),
            ("none", None, True),
            ("dict", {"home": {"last5": "WWWWW"},
                      "away": {"last5": "WWWWW"}}, True),
        ]
        for label, form, should_fill in shapes:
            with self.subTest(shape=label), \
                    tempfile.TemporaryDirectory() as tmp:
                event = gap_event()
                event["stats"]["form"] = form
                gam.collect_stats(
                    [event], DATE, tmp,
                    lambda q: stats_answer(
                        "Alpha FC" if "Alpha FC" in q
                        else "Beta FC"),
                    sleep_s=0)
                applied = gam.apply_stats_cache(
                    [event], DATE, tmp)
                row = applied["events"][0]
                if should_fill:
                    self.assertEqual(applied["filled"], 1)
                    self.assertEqual(
                        row["stats"]["form"]["home"]["last5"],
                        "WWWWW")
                else:
                    self.assertEqual(applied["filled"], 0)
                    self.assertEqual(row["stats"]["form"], form)
                    reasons = [
                        item.get("reason")
                        for item in applied["quarantined"]]
                    self.assertIn(
                        "malformed_existing_stats_form_%s"
                        % label, reasons)

    def test_apply_stats_cache_malformed_side_preserves_other(self):
        with tempfile.TemporaryDirectory() as tmp:
            event = gap_event()
            event["stats"]["form"] = {
                "home": ["W", "W"],
                "away": {"last5": "WWWWW"}}
            gam.collect_stats(
                [event], DATE, tmp,
                lambda q: stats_answer(
                    "Alpha FC" if "Alpha FC" in q
                    else "Beta FC"),
                sleep_s=0)
            applied = gam.apply_stats_cache([event], DATE, tmp)
        self.assertEqual(applied["filled"], 1)
        row = applied["events"][0]
        self.assertEqual(row["stats"]["form"]["home"],
                         ["W", "W"])
        self.assertEqual(row["stats"]["form"]["away"]["last5"],
                         "WWWWW")
        self.assertTrue(any(
            item.get("side") == "home"
            and item.get("reason") ==
            "malformed_existing_stats_form_home_list"
            for item in applied["quarantined"]))


if __name__ == "__main__":
    unittest.main()
