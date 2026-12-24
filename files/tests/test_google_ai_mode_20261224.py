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


if __name__ == "__main__":
    unittest.main()
