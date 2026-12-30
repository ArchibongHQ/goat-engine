"""Free lawful Oracle-gap wiring: RSS sources, news consumption,
referee card rates, DNS diagnostic, bookmaker reference guard."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import rss_news
import story_selector as ss


class TestRssSources(unittest.TestCase):
    def test_config_lists_all_sources_with_kill_switches(self):
        cfg = rss_news.load_source_config()
        names = {s["name"] for s in cfg["sources"]}
        self.assertTrue({"bbc_sport", "the_athletic", "espn", "sky_sports",
                         "goal", "onefootball", "footballcritic",
                         "standard", "ole"} <= names)
        for s in cfg["sources"]:
            self.assertIn("enabled", s)
            if s["enabled"]:
                self.assertTrue(s["url"].startswith("https://"), s)
            else:
                self.assertTrue(s.get("disabled_reason"), s)

    def test_env_kill_switch_disables_one_source(self):
        feeds = rss_news.enabled_feeds(env={"GOAT_RSS_DISABLE_ESPN": "1"})
        self.assertNotIn("espn", {f["name"] for f in feeds})
        self.assertIn("sky_sports", {f["name"] for f in feeds})

    def test_429_is_not_retried(self):
        calls = []

        def boom(url):
            calls.append(url)
            raise rss_news.urllib.error.HTTPError(url, 429, "slow", {}, None)

        orig = rss_news._http_get
        rss_news._http_get = boom
        try:
            status, body, err = rss_news.fetch_feed(
                {"name": "x", "url": "https://example.invalid/feed"})
        finally:
            rss_news._http_get = orig
        self.assertEqual((status, body), (429, None))
        self.assertEqual(len(calls), 1)
        self.assertIn("429", err)


class TestNewsConsumption(unittest.TestCase):
    def _feats(self, news):
        return {"previews": [], "previews_found": 0, "injuries": {},
                "rss_news": news}

    def test_missing_news_is_neutral(self):
        self.assertEqual(ss.news_score(self._feats(None)), 0.5)
        self.assertEqual(ss.news_score(self._feats(
            {"status": "no_news", "home": {}, "away": {}})), 0.5)

    def test_supported_news_capped_bonus_conflict_penalty(self):
        good = {"status": "has_news",
                "home": {"supports_recommendation": True, "conflicts": 0,
                         "rows": [{}]},
                "away": {"supports_recommendation": True, "conflicts": 0,
                         "rows": [{}]}}
        self.assertAlmostEqual(ss.news_score(self._feats(good)), 0.6)
        bad = {"status": "has_news",
               "home": {"supports_recommendation": False, "conflicts": 2,
                        "rows": [{}]},
               "away": {}}
        self.assertAlmostEqual(ss.news_score(self._feats(bad)), 0.45)


class TestRefereeCards(unittest.TestCase):
    def test_usable_referee_moves_cards_total_capped(self):
        counts = {"home": 2.1, "away": 2.1}
        out, info = ss.apply_referee_card_rate(
            counts, {"cards_per_game": 6.0, "n_matches": 20,
                     "usable": True, "source": "gismo referee_seasonstats",
                     "fetched_at": "2026-12-19T00:00:00+01:00"})
        self.assertGreater(out["home"] + out["away"], 4.2)
        self.assertLessEqual(out["home"] + out["away"], 4.2 * 1.15 + 1e-9)
        self.assertTrue(info["applied"])
        self.assertEqual(info["n_matches"], 20)

    def test_weak_or_missing_referee_is_neutral(self):
        for row in (None, {}, {"cards_per_game": 6.0, "n_matches": 3,
                               "usable": False}):
            out, info = ss.apply_referee_card_rate(
                {"home": 2.1, "away": 2.1}, row)
            self.assertEqual(out, {"home": 2.1, "away": 2.1})
            self.assertFalse(info["applied"])


class TestReferenceGuardAndDns(unittest.TestCase):
    def test_banned_guard_fails_open_and_never_invents(self):
        import bookmaker_reference as br
        self.assertEqual(br.banned_event_ids(["sr:match:1"], None), set())
        self.assertEqual(
            br.banned_event_ids(["sr:match:1", "sr:match:2"],
                                ["sr:match:2", "junk"]),
            {"sr:match:2"})
        for kind in ("outright", "popular", "bonus", "cutbet", "getOddsKey"):
            rec = br.reference_record(kind)
            self.assertFalse(rec["pick_input"], kind)
            self.assertEqual(rec["disposition"], "reference_only", kind)

    def test_dns_diagnostic_never_rewrites_host(self):
        # Load the repo copy by path: files/oracle_xg also carries
        # a verbatim dns_bootstrap.py, and whichever test inserts
        # that tree first shadows this module in a shared worker
        # (QA hosted run 52824397475, 30 Dec 2026).
        import importlib.util
        path = os.path.join(os.path.dirname(__file__), "..",
                            "dns_bootstrap.py")
        spec = importlib.util.spec_from_file_location(
            "dns_bootstrap_repo", path)
        dns = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dns)
        rec = dns.diagnose("www.sportybet.com",
                           resolver=lambda h: (_ for _ in ()).throw(OSError("x")),
                           env={})
        self.assertEqual(rec["host"], "www.sportybet.com")
        self.assertFalse(rec["rewrites_host"])
        self.assertEqual(rec["status"], "unresolved")
        off = dns.diagnose("www.sportybet.com", env={"GOAT_DNS_DIAGNOSTIC": "0"})
        self.assertEqual(off["status"], "disabled")


if __name__ == "__main__":
    unittest.main()


class TestRefereeFill(unittest.TestCase):
    def _doc(self, ref=11, season=22):
        return {"doc": [{"event": "referee_seasonstats", "data": {
            "referee": {"_id": ref, "name": "Doe, John"},
            "season": {"_id": season},
            "refereestats": {"matches": 20, "totalcards": 100,
                             "yellow": 90, "red": 10, "penalties": 3}}}]}

    def test_fill_pending_dedupes_and_kill_switch(self):
        import livescore_referee as lr
        prep = {"livescore": {"referee_avg": {
            "sr:match:1": {"coverage": "referee_pending_enrich"},
            "sr:match:2": {"coverage": "referee_pending_enrich"}}}}
        ident = {e: {"referee": {"id": 11, "name": "Doe, John"},
                     "season_id": 22, "season_mismatch": False}
                 for e in prep["livescore"]["referee_avg"]}
        calls = []
        out, counts = lr.fill_pending_referee_rows(
            prep, ident, cache_dir=None,
            fetcher=lambda feed: calls.append(feed) or self._doc())
        self.assertEqual(len(calls), 1)  # deduped by referee+season
        self.assertEqual(counts["filled"], 2)
        row = out["livescore"]["referee_avg"]["sr:match:1"]
        self.assertEqual(row["cards_per_game"], 5.0)
        self.assertTrue(row["usable"])
        out2, counts2 = lr.fill_pending_referee_rows(
            prep, ident, cache_dir=None, fetcher=lambda f: self._doc(),
            env={"GOAT_REFEREE_FILL": "0"})
        self.assertEqual(counts2["filled"], 0)

    def test_morning_hook_wired_in_enrich(self):
        # enrich_v2 executes on import, so the hook is pinned by
        # source scan: morning fill called after prep load, fail-open.
        path = os.path.join(os.path.dirname(__file__), "..", "enrich_v2.py")
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("fill_pending_referee_rows", src)
        self.assertIn("extract_fixture_identity", src)
        self.assertLess(src.index("load_livescore_prep"),
                        src.index("fill_pending_referee_rows"))
