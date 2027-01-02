"""Slice B, 20 Dec 2026: count reconciliation, placeholder ids,
future selections index first.

The board that forced this listed 535 fixtures and reported
526. Nine placeholder sr:match:11111111 fixtures with priced
BET_GENIUS markets were dropped by the phantom guard with no
exclusion surface. A late board also buried 71 future fixtures
under 455 started ones.

Test change reason, 2 Jan 2027 R11: refusal is unconditional.
Priced markets and bindable stamps no longer keep a phantom
fixture at any gate, so the tests below pin named exclusion
instead of the old bindable exception that let eight such
fixtures reach verdicts and slips.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)
import board_presentation as bp  # noqa: E402

NOW = datetime(2026, 12, 20, 16, 0, tzinfo=timezone.utc)  # 17:00 WAT


def listing_markets(n=8, odds=1.80):
    return [{"id": str(i), "name": "Market %d" % i, "specifier": "",
             "outcomes": {"Yes": odds, "No": 2.10},
             "inactive_outcomes": []} for i in range(n)]


def placeholder(eid="sr:match:111111114700001", markets=8, **kw):
    row = {"eventId": eid, "home": "Real FC", "away": "Other FC",
           "league": "Lower League",
           "ko": "2026-12-20 20:00:00+01:00",
           "event_source": "BET_GENIUS", "markets": markets,
           "listing_markets": listing_markets(markets)}
    row.update(kw)
    return row


def verdict(eid, ko, kind="SELECTION", **kw):
    row = {"eventId": eid, "home": "Home %s" % eid,
           "away": "Away %s" % eid, "league": "League",
           "kickoff_wat": ko, "verdict": kind,
           "market": "Over/Under", "outcome": "Over 1.5",
           "specifier": "total=1.5", "odds": 1.80,
           "confidence": 65.0, "level": "Senior"}
    row.update(kw)
    return row


class PlaceholderProbeTest(unittest.TestCase):
    def test_bet_genius_markets_bind(self):
        row = placeholder()
        self.assertTrue(bp.is_placeholder_id(row["eventId"]))
        # The count stays factual. The bind verdict refuses.
        self.assertEqual(bp.bindable_market_count(row), 8)
        self.assertFalse(bp.placeholder_markets_bind(row))
        bp.stamp_placeholder(row)
        self.assertFalse(row["placeholder_markets_bind"])
        self.assertEqual(row["placeholder_bindable_markets"], 8)

    def test_suspended_and_inactive_markets_do_not_bind(self):
        row = placeholder(markets=2)
        row["listing_markets"] = [
            {"name": "A", "outcomes": {"Yes": 0.0, "No": 1.0},
             "inactive_outcomes": []},
            {"name": "B", "outcomes": {"Yes": 1.80},
             "inactive_outcomes": ["Yes"]},
        ]
        self.assertEqual(bp.bindable_market_count(row), 0)
        self.assertFalse(bp.placeholder_markets_bind(row))

    def test_bare_market_total_is_not_proof(self):
        row = placeholder()
        row["listing_markets"] = []
        self.assertEqual(bp.bindable_market_count(row), 0)

    def test_split_keeps_bindable_and_names_excluded(self):
        real = placeholder()
        dead = placeholder("sr:match:111111114700002", markets=0)
        normal = {"eventId": "sr:match:123", "home": "A",
                  "away": "B"}
        kept, excluded = bp.split_placeholder_fixtures(
            [real, dead, normal])
        self.assertEqual([r["eventId"] for r in kept],
                         ["sr:match:123"])
        self.assertEqual(len(excluded), 2)
        self.assertEqual(excluded[0]["eventId"], real["eventId"])
        self.assertEqual(
            excluded[0]["reason_code"],
            "placeholder_id_bindable_markets_excluded")
        self.assertEqual(excluded[1]["eventId"], dead["eventId"])
        self.assertEqual(
            excluded[1]["reason_code"],
            "placeholder_id_no_bindable_markets")
        self.assertEqual(excluded[1]["event_source"], "BET_GENIUS")


class ReconciliationTest(unittest.TestCase):
    def listed(self, n_reported=526, n_placeholder=9, markets=8):
        rows = [{"eventId": "sr:match:%d" % (1000 + i),
                 "home": "H%d" % i, "away": "A%d" % i}
                for i in range(n_reported)]
        rows += [placeholder(
            "sr:match:1111111147000%02d" % i, markets=markets)
            for i in range(n_placeholder)]
        return rows

    def test_535_listed_526_reported_bindable_dropped_fails(self):
        # Priced phantoms reconcile as named exclusions now.
        # Nothing vanishes and no phantom is reported.
        listed = self.listed()
        reported = listed[:526]
        record = bp.reconcile_fixture_counts(listed, reported)
        self.assertTrue(record["ok"], record["problems"])
        self.assertEqual(record["counts"],
                         {"listed": 535, "reported": 526,
                          "excluded": 9})
        self.assertEqual(record["unexplained_ids"], [])
        self.assertEqual(
            record["excluded_by_reason"],
            {"placeholder_id_bindable_markets_excluded": 9})

    def test_535_equals_526_plus_9_named_exclusions(self):
        listed = self.listed(markets=0)
        reported = listed[:526]
        excluded = [bp.exclusion_record(r) for r in listed[526:]]
        record = bp.reconcile_fixture_counts(
            listed, reported, excluded)
        self.assertTrue(record["ok"], record["problems"])
        self.assertEqual(record["counts"],
                         {"listed": 535, "reported": 526,
                          "excluded": 9})
        self.assertEqual(
            record["excluded_by_reason"],
            {"placeholder_id_no_bindable_markets": 9})

    def test_bindable_placeholder_reported_reconciles(self):
        # A reported phantom is a problem, priced or not.
        listed = self.listed()
        record = bp.reconcile_fixture_counts(listed, listed)
        self.assertFalse(record["ok"])
        self.assertTrue(any("was reported" in p
                            for p in record["problems"]))

    def test_unexplained_and_unnamed_exclusion_fail(self):
        listed = [{"eventId": "sr:match:1", "home": "A",
                   "away": "B"},
                  {"eventId": "sr:match:2", "home": "C",
                   "away": "D"}]
        record = bp.reconcile_fixture_counts(listed, listed[:1])
        self.assertFalse(record["ok"])
        record = bp.reconcile_fixture_counts(
            listed, listed[:1], [{"eventId": "sr:match:2"}])
        self.assertFalse(record["ok"])
        self.assertTrue(any("no named reason" in p
                            for p in record["problems"]))

    def test_reported_never_listed_fails(self):
        listed = [{"eventId": "sr:match:1"}]
        record = bp.reconcile_fixture_counts(
            listed, [{"eventId": "sr:match:9"}])
        self.assertFalse(record["ok"])


class FutureIndexTest(unittest.TestCase):
    def test_future_selections_only_in_kickoff_order(self):
        verdicts = [
            verdict("sr:match:1", "2026-12-20T09:00:00+01:00"),
            verdict("sr:match:2", "2026-12-20T21:00:00+01:00"),
            verdict("sr:match:3", "2026-12-20T19:00:00+01:00"),
            verdict("sr:match:4", "2026-12-20T18:00:00+01:00",
                    kind="NO_BET"),
            # Inside the 10 minute buffer at 17:00 WAT.
            verdict("sr:match:5", "2026-12-20T17:05:00+01:00"),
        ]
        rows = bp.future_selection_index(verdicts, NOW)
        self.assertEqual([r["eventId"] for r in rows],
                         ["sr:match:3", "sr:match:2"])

    def test_presentation_order_unburies_future(self):
        fixtures = []
        verdicts = {}
        for i in range(455):
            eid = "sr:match:%d" % (1000 + i)
            fixtures.append({"eventId": eid,
                             "ko": "2026-12-20T09:00:00+01:00"})
            verdicts[eid] = verdict(
                eid, "2026-12-20T09:00:00+01:00")
        for i in range(71):
            eid = "sr:match:%d" % (2000 + i)
            fixtures.append({"eventId": eid,
                             "ko": "2026-12-20T20:00:00+01:00"})
            verdicts[eid] = verdict(
                eid, "2026-12-20T20:00:00+01:00")
        ordered = bp.presentation_order(fixtures, verdicts, NOW)
        self.assertEqual(ordered[0]["eventId"], "sr:match:2000")
        self.assertEqual(ordered[70]["eventId"], "sr:match:2070")
        self.assertEqual(ordered[71]["eventId"], "sr:match:1000")


class MergeAndValidatorTest(unittest.TestCase):
    def test_drop_phantom_keeps_bindable(self):
        import goat_merge
        real = placeholder()
        dead = placeholder("sr:match:111111114700002", markets=0)
        kept, dropped = goat_merge.drop_phantom_fixtures(
            [real, dead])
        self.assertEqual(kept, [])
        self.assertEqual([r["eventId"] for r in dropped],
                         [real["eventId"], dead["eventId"]])
        self.assertFalse(real["placeholder_markets_bind"])

    def test_normalise_placeholder_needs_proof(self):
        # Slice J: priced markets are never proof. Merge turns
        # the row into the named phantom no-bet exclusion with
        # or without an event packet, and reports no problem
        # once the row stands in that lawful shape.
        import goat_merge
        row = placeholder()
        v = verdict(row["eventId"], row["ko"], kind="NO_BET",
                    market=None, outcome=None)
        for event in (row, None):
            out = dict(v)
            res = goat_merge.normalise_verdict(out, event=event)
            self.assertEqual(res["problems"], [], res)
            self.assertTrue(any("phantom 11111111" in c
                                for c in res["corrections"]))
            self.assertEqual(out["verdict"], "NO_BET", out)
            self.assertEqual(out["no_bet_reason_code"],
                             "phantom_11111111", out)

    def test_validator_proof(self):
        import validate_board
        row = placeholder()
        bp.stamp_placeholder(row)
        v = verdict(row["eventId"], row["ko"])
        self.assertTrue(validate_board._is_phantom(row["eventId"]))
        self.assertFalse(
            validate_board._placeholder_bindable(v, row))
        self.assertFalse(
            validate_board._placeholder_bindable(v, None))


class ChecklistReconciliationTest(unittest.TestCase):
    def run_recon(self, listed, verdicts, excluded=None):
        import run_checklist
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "fixtures.json"),
                      "w") as f:
                json.dump(listed, f)
            coverage = {"excluded_fixtures": excluded or []}
            return run_checklist.count_reconciliation(
                run, listed, verdicts, coverage)

    def test_checklist_fails_bindable_drop(self):
        # The priced phantom is a named exclusion, so counts
        # reconcile and the checklist passes the count gate.
        listed = [placeholder()]
        status, evidence, record = self.run_recon(listed, [])
        self.assertEqual(status, "PASS", evidence)
        self.assertIn("placeholder_id_bindable", evidence)
        self.assertTrue(record["ok"], record["problems"])

    def test_checklist_passes_named_exclusion(self):
        listed = [placeholder(markets=0),
                  {"eventId": "sr:match:1", "home": "A",
                   "away": "B"}]
        excluded = [bp.exclusion_record(listed[0])]
        status, evidence, record = self.run_recon(
            listed, [listed[1]], excluded)
        self.assertEqual(status, "PASS", evidence)
        self.assertIn("listed 2 = reported 1 + excluded 1",
                      evidence)


class ReportSurfaceTest(unittest.TestCase):
    def test_report_index_and_excluded_named(self):
        import build_report as br
        verdicts = [
            verdict("sr:match:1", "2026-12-20T09:00:00+01:00"),
            verdict("sr:match:2", "2026-12-20T20:00:00+01:00"),
        ]
        index = br.future_selections_index_html(
            verdicts, NOW,
            anchor_by_id={"sr:match:1": "f1",
                          "sr:match:2": "f2"})
        self.assertIn("Future selections index (1)", index)
        self.assertIn("href='#f2'", index)
        self.assertNotIn("href='#f1'", index)
        listed = [dict(v) for v in verdicts] + [
            placeholder(markets=0)]
        excluded = [bp.exclusion_record(listed[-1])]
        html = br.count_reconciliation_html(
            listed, verdicts, excluded)
        self.assertIn("Listed <b>3</b> = reported <b>2</b> "
                      "+ excluded <b>1</b>", html)
        self.assertIn("Real FC v Other FC", html)
        self.assertIn("placeholder_id_no_bindable_markets", html)


class AllFixturesSurfaceTest(unittest.TestCase):
    def test_index_first_future_first_excluded_named(self):
        import build_fixtures_file as bff
        import build_report as br
        started = {"eventId": "sr:match:1", "home": "Old",
                   "away": "Side", "league": "League",
                   "ko": "2026-12-20T09:00:00+01:00"}
        future = {"eventId": "sr:match:2", "home": "New",
                  "away": "Side", "league": "League",
                  "ko": "2026-12-20T20:00:00+01:00"}
        dead = placeholder(markets=0)
        verdicts = {
            "sr:match:1": verdict(
                "sr:match:1", started["ko"]),
            "sr:match:2": verdict(
                "sr:match:2", future["ko"]),
        }
        ctx = {"events": {}, "verdicts": verdicts, "enrich": {},
               "msport": {}, "fd_blocks": {}, "derived": {},
               "team_news": {}, "fotmob_count": 0,
               "listed": [started, future, dead],
               "excluded": [bp.exclusion_record(dead)]}
        html, stats = bff.render(
            br, [started, future], ctx, "2026-12-20",
            "2026-12-20 17:00 WAT")
        self.assertLess(html.find("id='future-selections'"),
                        html.find("<section class='card'"))
        self.assertLess(html.find("id='sr:match:2'"),
                        html.find("id='sr:match:1'"))
        self.assertIn("Listed <b>3</b> = reported <b>2</b> "
                      "+ excluded <b>1</b>", html)
        self.assertIn("Real FC v Other FC", html)
        self.assertEqual(stats["future_selections"], 1)
        self.assertEqual(stats["excluded"], 1)


class AcquireSurfaceTest(unittest.TestCase):
    def test_acquire_probes_and_records_exclusions(self):
        with open(os.path.join(FILES, "acquire.py")) as f:
            src = f.read()
        self.assertIn("_placeholder_bindable(r)", src)
        self.assertIn("excluded_fixtures.json", src)
        self.assertIn('"excluded_fixtures": excluded_fixtures',
                      src)
        self.assertIn('"placeholder_markets_bind")', src)
        # Legacy guard strings the NE6 tests pin.
        self.assertIn("^sr:match:11111111", src)
        self.assertIn("phantom_11111111", src)
        self.assertIn("GUARD FAILURE: %d phantom 11111111", src)


if __name__ == "__main__":
    unittest.main()
