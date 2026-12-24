#!/usr/bin/env python3
"""Google AI Mode wiring tests, 24 Dec 2026.

Offline only. A fake asker stands in for the browser. The copied
Oracle parsers and validators do the real work, so these tests
prove the GOAT plumbing around them: residual order, cache
preservation, captcha stop, gap-only stats, remerge transform,
shared referee and injuries cache, census labels.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import google_ai_mode as gam  # noqa: E402

DATE = "2026-12-24"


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


def gap_event(eid="sr:match:1", home="Alpha FC", away="Beta FC"):
    return {"eventId": eid, "home": home, "away": away,
            "league": "Test League", "kickoff_wat": DATE + "T20:00:00",
            "marketCount_listing": 120, "stats": {"error": "no docs"}}


def covered_event(eid="sr:match:2"):
    ev = gap_event(eid, "Gamma FC", "Delta FC")
    ev["stats"] = {"stats_season_tables": {"home": {"pos": 1}},
                   "stats_season_goals": {"home": {"gf": 20}}}
    return ev


class XgResidualTest(unittest.TestCase):
    def test_structured_wins_ai_last(self):
        structured = {"arsenal": {"xgf": 2.1, "xga": 0.9, "src": "fotmob"}}
        ai = {"arsenal": {"xgf": 9.9, "xga": 9.9, "src": "google_ai"},
              "alpha fc": {"xgf": 1.4, "xga": 1.1, "src": "google_ai"}}
        merged = gam.merge_xg_tables(structured, ai)
        self.assertEqual(merged["arsenal"]["src"], "fotmob")
        self.assertEqual(merged["alpha fc"]["confidence"], "low")
        self.assertEqual(merged["alpha fc"]["penalty_points"], 1)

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
                return "Alpha FC xG stands at approximately 1.42 per " \
                       "game, xGA 1.08 per game this season."

            stats = gam.collect_xg(
                ["Arsenal", "Alpha FC", "Old Team"], structured, cache,
                ask, sleep_s=0, sleep=lambda s: None)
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
            self.assertEqual(len(calls), 1)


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
            self.assertEqual(filled["stats"]["source"], "aimode")
            self.assertEqual(filled["stats_confidence"], "low")
            details = filled["stats"]["recentMatchDetails"]["home"]
            self.assertEqual(len(details), 5)
            self.assertEqual(details[0]["src"], "aimode")
            self.assertEqual(
                filled["stats"]["recentGoals"]["home"]["scored_avg"], 2.0)
            self.assertEqual(
                filled["stats"]["recentGoals"]["home"]["n"], 6)
            self.assertEqual(filled["stats"]["form"]["home"]["last5"],
                             "WWWWW")
            # Covered fixture stats untouched, input list untouched.
            self.assertIn("stats_season_tables",
                          applied["events"][1]["stats"])
            self.assertEqual(events[0]["stats"], {"error": "no docs"})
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
            self.assertEqual(store["assignments"][0]["source"],
                             "google_ai_mode")
            # Second pass offline: zero new queries, same referee.
            again = gam.collect_referee_injuries(
                events, DATE, tmp, None, sleep_s=0)
            self.assertEqual(again["collect"]["cached"], 1)
            self.assertEqual(again["referee_found"], 1)


class CensusTest(unittest.TestCase):
    def test_census_labels_low_confidence_sources(self):
        events = [gap_event()]
        events[0]["stats"] = {"source": "aimode"}
        census = gam.census_fields(
            events,
            xg_stats={"table": {"alpha fc": {}}, "teams": 2,
                      "residual": 1},
            shared={"referee_found": 1, "fixtures": 1,
                    "injuries": [{"status": "found"}]})
        self.assertEqual(census["aimode_stats"]["present"], 1)
        self.assertEqual(census["aimode_stats"]["confidence"], "low")
        self.assertEqual(census["aimode_xg_teams"]["penalty_points"], 1)
        self.assertEqual(census["aimode_referee"]["sources"],
                         {"google_ai_mode": 1})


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

    def test_xg_live_invokes_oracle_table_directly_serial(self):
        xg_tool = gam.oracle_tool("fetch_xg_fallback")
        calls = []

        async def fake_table(teams, max_workers=None, wait_ms=4000):
            calls.append((list(teams), max_workers, wait_ms))
            return {"alpha fc": {"xgf": 1.4, "xga": 1.1, "n": None,
                                 "div": "", "src": "google_ai",
                                 "fetched_at": DATE}}

        original = xg_tool.fetch_xg_fallback_table
        xg_tool.fetch_xg_fallback_table = fake_table
        try:
            with tempfile.TemporaryDirectory() as tmp:
                cache = Path(tmp) / "ai_mode_xg.json"
                structured = {"arsenal": {"xgf": 2.1, "xga": 0.9,
                                          "src": "fotmob"}}
                stats = gam.collect_xg(
                    ["Arsenal", "Alpha FC"], structured, cache, None,
                    sleep_s=0, live=True)
        finally:
            xg_tool.fetch_xg_fallback_table = original
        self.assertEqual(calls, [(["Alpha FC"], 1, 4000)])
        self.assertEqual(stats["queried"], 1)
        self.assertEqual(stats["matched"], 1)
        self.assertEqual(stats["merged"]["arsenal"]["src"], "fotmob")
        self.assertEqual(stats["merged"]["alpha fc"]["confidence"],
                         "low")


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
    def test_preflight_sets_proxy_env_when_relay_and_trust_pass(self):
        env = {"no_proxy": "example.org"}
        runner = fake_runner_factory()
        record = gam.vm_egress_preflight(env=env, runner=runner)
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
        trust = gam._trust_egress_ca(runner=runner)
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
            self.assertEqual(out["census"]["aimode_referee"],
                             {"present": 1, "of": 1,
                              "sources": {"google_ai_mode": 1},
                              "confidence": "low"})
            self.assertEqual(out["census"]["aimode_injuries"]
                             ["present"], 1)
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

    def test_cloud_pack_priority_caps_templates_and_paths(self):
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
                answered_shared_event_ids=[events[0]["eventId"]],
                max_queries=40)
            tiers = {t["tier"]: t for t in pack["tiers"]}
            stats = tiers["stats_true_gap"]
            self.assertEqual(stats["fixtures"], 1)
            self.assertEqual(stats["queries"], 2)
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
            xg = tiers["xg_residual"]
            teams = [e["team"] for e in xg["entries"]]
            self.assertNotIn("Kappa FC", teams)
            self.assertIn("Lambda FC", teams)
            self.assertIn("football xG and xGA",
                          xg["entries"][0]["query"])
            self.assertEqual(pack["caps"]["sleep_s"], 6.0)
            self.assertEqual(pack["caps"]["max_queries_per_tier"], 40)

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
            self.assertEqual(out["confidence"], "low")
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
            self.assertEqual(out["census"]["aimode_referee"],
                             {"present": 5, "of": 13,
                              "sources": {"google_ai_mode": 5},
                              "confidence": "low"})
            self.assertEqual(
                out["census"]["aimode_injuries"]["present"], 10)
            self.assertEqual(
                out["census"]["aimode_injuries"]["of"], 13)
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


if __name__ == "__main__":
    unittest.main()
