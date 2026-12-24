#!/usr/bin/env python3
"""Unit tests for the xG fetcher (files/xg_fetcher.py). No live calls:
all fixtures are saved probe markdown (see tests/fixtures/xg_fetcher/);
the fetch function is injected where a test needs one.

Run (from files/):  python3 tests/test_xg_fetcher.py
or:  python3 -m unittest tests.test_xg_fetcher
"""
import os
import sys
import unittest
from datetime import date

# xg_fetcher.py lives in files/, one level up from this test file.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import xg_fetcher as xf

HERE = os.path.dirname(os.path.abspath(__file__))


def fixture(name):
    with open(os.path.join(HERE, "fixtures", "xg_fetcher", name)) as f:
        return f.read()


BOCA_DATE = date(2026, 11, 29)
BOCA_WANTED_FS = {"home": "CA Boca Juniors",
                  "away": "Gimnasia y Esgrima La Plata",
                  "fixture_date": BOCA_DATE, "score_home": 1, "score_away": 0}
BOCA_WANTED_FM = {"home": "Boca Juniors", "away": "Gimnasia LP",
                  "fixture_date": BOCA_DATE, "score_home": 1, "score_away": 0}


class TestFootyStatsParser(unittest.TestCase):
    def test_boca_nov29(self):
        p = xf.parse_footystats_match(fixture("footystats_boca_nov29.md"))
        self.assertEqual(p["home"], "CA Boca Juniors")
        self.assertEqual(p["away"], "Gimnasia y Esgrima La Plata")
        self.assertEqual(p["fixture_date"], BOCA_DATE)
        self.assertEqual((p["score_home"], p["score_away"]), (1, 0))
        self.assertEqual((p["home_xg"], p["away_xg"]), (2.24, 1.60))
        self.assertFalse(p["date_year_inferred"])

    def test_med_nov29(self):
        p = xf.parse_footystats_match(fixture("footystats_med_nov29.md"))
        self.assertEqual(p["fixture_date"], BOCA_DATE)
        self.assertEqual((p["score_home"], p["score_away"]), (1, 0))
        self.assertEqual((p["home_xg"], p["away_xg"]), (0.92, 1.85))

    def test_bad_xg_rejected(self):
        with self.assertRaises(xf.ParseError):
            xf.parse_footystats_match(fixture("footystats_boca_bad_xg.md"))


class TestFotMobParser(unittest.TestCase):
    def test_boca_nov29(self):
        p = xf.parse_fotmob_match(fixture("fotmob_boca_nov29.md"),
                                  fetch_year=2026)
        self.assertEqual(p["home"], "Boca Juniors")
        self.assertEqual(p["away"], "Gimnasia LP")
        self.assertEqual((p["fixture_date"].month, p["fixture_date"].day),
                         (11, 29))
        self.assertEqual((p["score_home"], p["score_away"]), (1, 0))
        self.assertEqual((p["home_xg"], p["away_xg"]), (2.53, 0.71))
        self.assertTrue(p["date_year_inferred"])

    def test_med_nov29(self):
        p = xf.parse_fotmob_match(fixture("fotmob_med_nov29.md"),
                                  fetch_year=2026)
        self.assertEqual((p["home_xg"], p["away_xg"]), (0.54, 1.47))


class TestVerifier(unittest.TestCase):
    """The fail-closed rule: date mismatch -> drop, score mismatch ->
    drop, match -> keep. (Task requirement.)"""

    def test_match_keeps(self):
        for name, wanted in (("footystats_boca_nov29.md", BOCA_WANTED_FS),
                             ("fotmob_boca_nov29.md", BOCA_WANTED_FM)):
            parser = (xf.parse_footystats_match if "footystats" in name
                      else lambda m: xf.parse_fotmob_match(m, fetch_year=2026))
            ok, reason = xf.verify(parser(fixture(name)), wanted)
            self.assertTrue(ok, f"{name}: {reason}")

    def test_date_mismatch_drops(self):
        for name, wanted in (("footystats_boca_wrong_date.md", BOCA_WANTED_FS),
                             ("fotmob_boca_wrong_date.md", BOCA_WANTED_FM)):
            parser = (xf.parse_footystats_match if "footystats" in name
                      else lambda m: xf.parse_fotmob_match(m, fetch_year=2026))
            ok, reason = xf.verify(parser(fixture(name)), wanted)
            self.assertFalse(ok)
            self.assertEqual(reason, "date_mismatch")

    def test_score_mismatch_drops(self):
        for name, wanted in (("footystats_boca_wrong_score.md", BOCA_WANTED_FS),
                             ("fotmob_boca_wrong_score.md", BOCA_WANTED_FM)):
            parser = (xf.parse_footystats_match if "footystats" in name
                      else lambda m: xf.parse_fotmob_match(m, fetch_year=2026))
            ok, reason = xf.verify(parser(fixture(name)), wanted)
            self.assertFalse(ok)
            self.assertEqual(reason, "score_mismatch")

    def test_team_mismatch_drops(self):
        parsed = xf.parse_footystats_match(fixture("footystats_boca_nov29.md"))
        wanted = dict(BOCA_WANTED_FS, away="River Plate")
        ok, reason = xf.verify(parsed, wanted)
        self.assertFalse(ok)
        self.assertEqual(reason, "team_mismatch")

    def test_unparseable_score_with_expected_score_drops(self):
        # Page with no score line at all + caller supplied a score.
        md = fixture("footystats_boca_nov29.md")
        md = md.replace("## Final Results\n\n1 - 0\n", "## Final Results\n\n")
        parsed = xf.parse_footystats_match(md)
        self.assertIsNone(parsed["score_home"])
        ok, reason = xf.verify(parsed, BOCA_WANTED_FS)
        self.assertFalse(ok)
        self.assertEqual(reason, "score_mismatch")


class TestDiscovery(unittest.TestCase):
    def test_footystats_team_page_links(self):
        cands = xf.parse_footystats_team_page(fixture("footystats_team_boca.md"))
        urls = [c["url"] for c in cands]
        self.assertIn(
            "https://footystats.org/argentina/ca-boca-juniors-vs-gimnasia-y-esgrima-la-plata-h2h-stats#8762328",
            urls)
        self.assertEqual(len(urls), len(set(urls)))  # deduped

    def test_fotmob_team_page_recent_list(self):
        cands = xf.parse_fotmob_team_page(fixture("fotmob_team_boca.md"))
        by_url = {c["url"]: c for c in cands}
        gim = by_url.get(
            "https://www.fotmob.com/matches/boca-juniors-vs-gimnasia-lp/3d8muh#1000024766")
        self.assertIsNotNone(gim, "Gimnasia match missing from discovery")
        self.assertEqual((gim["fixture_month"], gim["fixture_day"]), (11, 29))
        self.assertEqual((gim["score_home"], gim["score_away"]), (1, 0))
        self.assertEqual(gim["home"], "Boca Juniors")


class TestProvenanceAndNoMix(unittest.TestCase):
    """Every emitted value carries source + URL + timestamp; the two
    sources stay in separate fields and are never averaged."""

    def test_row_provenance(self):
        parsed = xf.parse_footystats_match(fixture("footystats_boca_nov29.md"))
        row = xf.make_row(parsed, "footystats", "https://example.invalid/m",
                          team="Boca Juniors")
        for key in ("source", "url", "fetched_at"):
            self.assertIn(key, row)
        self.assertEqual(row["source"], "footystats")
        self.assertEqual(row["url"], "https://example.invalid/m")
        self.assertEqual(row["home_xg"], 2.24)

    def test_merge_keeps_sources_separate(self):
        fs = xf.make_row(
            xf.parse_footystats_match(fixture("footystats_boca_nov29.md")),
            "footystats", "https://footystats.org/x")
        fm = xf.make_row(
            xf.parse_fotmob_match(fixture("fotmob_boca_nov29.md"), fetch_year=2026),
            "fotmob", "https://www.fotmob.com/y")
        merged = xf.merge_rows([fs, fm])
        self.assertEqual(len(merged), 1)
        rec = merged[0]
        self.assertEqual(rec["xg_footystats"]["home_xg"], 2.24)
        self.assertEqual(rec["xg_fotmob"]["home_xg"], 2.53)
        # No combined/blended xG field may exist anywhere in the record.
        for key in rec:
            self.assertNotIn("combined", key)
            self.assertNotIn("average", key)
            self.assertNotIn("blend", key)
        self.assertNotIn("home_xg", rec)
        self.assertNotIn("away_xg", rec)
        self.assertNotIn("xg", rec)

    def test_merge_single_source_leaves_other_null(self):
        fs = xf.make_row(
            xf.parse_footystats_match(fixture("footystats_boca_nov29.md")),
            "footystats", "https://footystats.org/x")
        rec = xf.merge_rows([fs])[0]
        self.assertIsNone(rec["xg_fotmob"])
        self.assertIsNotNone(rec["xg_footystats"])

    def test_merge_does_not_join_different_teams(self):
        # Same date + same scoreline, different clubs: must stay separate.
        fs = xf.make_row(
            xf.parse_footystats_match(fixture("footystats_boca_nov29.md")),
            "footystats", "https://footystats.org/x")
        other = dict(fs, home="CA River Plate", away="CA Talleres",
                     source="fotmob", url="https://www.fotmob.com/y")
        self.assertEqual(len(xf.merge_rows([fs, other])), 2)


class TestCreditGuard(unittest.TestCase):
    def test_estimate_footystats_team(self):
        # 1 team page + up to 10 match pages per team.
        self.assertEqual(xf.estimate_cost(1, n=5, sources=("footystats",)), 11)
        self.assertEqual(xf.estimate_cost(2, n=5, sources=("footystats",)), 22)

    def test_estimate_fotmob_team(self):
        # 1 team page + n match pages + 1 search fallback per team.
        self.assertEqual(xf.estimate_cost(1, n=5, sources=("fotmob",)), 8)

    def test_guard_refuses_when_below_estimate(self):
        real = xf.credit_usage
        xf.credit_usage = lambda: {"remainingCredits": 5, "planCredits": 1000}
        try:
            with self.assertRaises(xf.FetchRefused):
                xf.credit_guard(50)
        finally:
            xf.credit_usage = real

    def test_guard_refuses_when_over_budget(self):
        real = xf.credit_usage
        xf.credit_usage = lambda: {"remainingCredits": 1000, "planCredits": 1000}
        try:
            with self.assertRaises(xf.FetchRefused):
                xf.credit_guard(500, budget=300)
        finally:
            xf.credit_usage = real


class TestFetchMatchOffline(unittest.TestCase):
    """fetch_match with an injected fetch function (no live calls)."""

    def test_verified_match_kept(self):
        md = fixture("footystats_boca_nov29.md")
        row, drop = xf.fetch_match("footystats", "https://footystats.org/x",
                                   wanted=BOCA_WANTED_FS,
                                   fetch_fn=lambda url: md)
        self.assertIsNone(drop)
        self.assertEqual((row["home_xg"], row["away_xg"]), (2.24, 1.60))

    def test_wrong_date_dropped(self):
        md = fixture("footystats_boca_wrong_date.md")
        row, drop = xf.fetch_match("footystats", "https://footystats.org/x",
                                   wanted=BOCA_WANTED_FS,
                                   fetch_fn=lambda url: md)
        self.assertIsNone(row)
        self.assertEqual(drop["reason"], "date_mismatch")


class TestAttachXg(unittest.TestCase):
    """The enrich join: verdict["xg"] = {home, away, source} from the
    fetcher's team-mode rows. Mean of each team's own xG over its most
    recent rows from ONE source; never mixed, never invented."""

    def setUp(self):
        self.fs_boca = xf.make_row(
            xf.parse_footystats_match(fixture("footystats_boca_nov29.md")),
            "footystats", "https://footystats.org/x",
            team="CA Boca Juniors")
        med = xf.parse_footystats_match(fixture("footystats_med_nov29.md"))
        self.med_home = med["home"]  # FootyStats full name, as parsed
        self.fs_med = xf.make_row(
            med, "footystats", "https://footystats.org/y",
            team=self.med_home)
        self.fm_boca = xf.make_row(
            xf.parse_fotmob_match(fixture("fotmob_boca_nov29.md"),
                                  fetch_year=2026),
            "fotmob", "https://www.fotmob.com/y", team="Boca Juniors")

    def test_attach_both_sides(self):
        v = {"home": "CA Boca Juniors", "away": self.med_home}
        xf.attach_xg(v, [self.fs_boca, self.fs_med])
        self.assertEqual(v["xg"], {"home": 2.24, "away": 0.92,
                                   "source": "footystats",
                                   "home_n": 1, "away_n": 1})

    def test_mean_over_recent_matches(self):
        older = dict(self.fs_boca, fixture_date="2026-11-25", home_xg=1.96)
        v = {"home": "CA Boca Juniors", "away": "Nobody FC"}
        xf.attach_xg(v, [self.fs_boca, older])
        self.assertEqual(v["xg"]["home"], 2.1)  # (2.24 + 1.96) / 2
        self.assertIsNone(v["xg"]["away"])

    def test_invalid_rows_never_count_toward_sample_or_mean(self):
        rows = [dict(self.fs_boca, fixture_date="2026-11-27",
                     home_xg=99.0),
                dict(self.fs_boca, fixture_date="2026-11-26",
                     home_xg=-96.0),
                dict(self.fs_boca, fixture_date="2026-11-25",
                     home_xg=1.5)]
        v = {"home": "CA Boca Juniors", "away": "Nobody FC"}
        xf.attach_xg(v, rows)
        self.assertEqual(v["xg"]["home"], 1.5)
        self.assertEqual(v["xg"]["home_n"], 1)

    def test_missing_side_is_none(self):
        v = {"home": "CA Boca Juniors", "away": "Some Unknown FC"}
        xf.attach_xg(v, [self.fs_boca])
        self.assertEqual(v["xg"]["home"], 2.24)
        self.assertIsNone(v["xg"]["away"])
        self.assertEqual(v["xg"]["source"], "footystats")

    def test_no_mix_sources(self):
        rows = [self.fs_boca, self.fm_boca]
        v = {"home": "CA Boca Juniors", "away": "Some Unknown FC"}
        xf.attach_xg(v, rows, source="footystats")
        self.assertEqual(v["xg"]["home"], 2.24)
        xf.attach_xg(v, rows, source="fotmob")
        self.assertEqual(v["xg"]["home"], 2.53)
        self.assertEqual(v["xg"]["source"], "fotmob")

    def test_name_variant_match(self):
        # Verdict uses the short name; the row carries the full name.
        v = {"home": "Boca Juniors", "away": "Some Unknown FC"}
        xf.attach_xg(v, [self.fs_boca])
        self.assertEqual(v["xg"]["home"], 2.24)

    def test_other_keys_untouched(self):
        v = {"home": "CA Boca Juniors", "away": self.med_home,
             "market": "1x2", "odds": 1.64, "confidence": 77}
        before = dict(v)
        xf.attach_xg(v, [self.fs_boca, self.fs_med])
        for key in before:
            self.assertEqual(v[key], before[key])
        self.assertEqual(set(v) - set(before), {"xg"})

    def test_fixture_mode_rows_ignored(self):
        # A row with team=None describes the fixture itself (xG known
        # only after full time); it must never join as prior form.
        row = xf.make_row(
            xf.parse_footystats_match(fixture("footystats_boca_nov29.md")),
            "footystats", "https://footystats.org/x", team=None)
        v = {"home": "CA Boca Juniors",
             "away": "Gimnasia y Esgrima La Plata"}
        xf.attach_xg(v, [row])
        self.assertIsNone(v["xg"]["home"])
        self.assertIsNone(v["xg"]["away"])


class TestSlugify(unittest.TestCase):
    def test_slugs(self):
        self.assertEqual(xf.slugify("CA Boca Juniors"), "ca-boca-juniors")
        self.assertEqual(xf.slugify("Gimnasia y Esgrima La Plata"),
                         "gimnasia-y-esgrima-la-plata")
        self.assertEqual(xf.slugify("Deportivo Independiente Medellín"),
                         "deportivo-independiente-medellin")
        self.assertEqual(
            xf.footystats_h2h_url("argentina", "ca-boca-juniors",
                                  "gimnasia-y-esgrima-la-plata"),
            "https://footystats.org/argentina/ca-boca-juniors-vs-"
            "gimnasia-y-esgrima-la-plata-h2h-stats")


if __name__ == "__main__":
    unittest.main(verbosity=2)
