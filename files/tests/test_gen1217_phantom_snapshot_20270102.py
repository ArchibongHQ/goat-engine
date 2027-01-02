"""Slice F hostile tests: phantom refusal and snapshot proof.

A sr:match:11111111 id has no Sportradar record. Priced markets
and a bindable stamp must never make it a board fixture again at
merge, validation, story or Arbiter. A snapshot stamp must prove
the captured time and the retrieved time sit inside one window,
with neither time in the future. A stamp with no proof is cleared.
"""
import ast
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
sys.path.insert(0, HERE)

PHANTOM = "sr:match:111111114210410"
PRICED = [{"name": "1X2",
           "outcomes": {"Home": 2.75, "Draw": 3.9, "Away": 2.1}}]
CAPTURED = "2027-01-02T11:00:00Z"
RETRIEVED = "2027-01-02T11:20:15Z"
NOW = datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)


def phantom_row(**extra):
    row = {"eventId": PHANTOM, "home": "A", "away": "B",
           "league": "L", "listing_markets": PRICED,
           "placeholder_id": True,
           "placeholder_markets_bind": True,
           "placeholder_bindable_markets": 9}
    row.update(extra)
    return row


def snapshot_event(**odds):
    base = {"retrieved_at": RETRIEVED, "snapshot_id": "snap-1",
            "snapshot_captured_at": CAPTURED,
            "markets": [{"name": "1X2", "specifier": "",
                         "outcomes": {"Home": 2.75}}]}
    base.update(odds)
    return {"eventId": "sr:match:73062486", "odds": base}


class PhantomRefusalTest(unittest.TestCase):
    def test_stamp_alone_is_not_bind_proof(self):
        import board_presentation as bp
        row = phantom_row(listing_markets=[])
        self.assertEqual(bp.bindable_market_count(row), 0)
        self.assertFalse(bp.placeholder_markets_bind(row))

    def test_priced_markets_do_not_make_phantom_bindable(self):
        import board_presentation as bp
        row = phantom_row()
        # The count stays factual for the exclusion record. The
        # bind verdict is refusal for this id class, always.
        self.assertEqual(bp.bindable_market_count(row), 1)
        self.assertFalse(bp.placeholder_markets_bind(row))
        bp.stamp_placeholder(row)
        self.assertTrue(row["placeholder_id"])
        self.assertFalse(row["placeholder_markets_bind"])
        kept, excluded = bp.split_placeholder_fixtures([row])
        self.assertEqual(kept, [])
        self.assertEqual([e["eventId"] for e in excluded],
                         [PHANTOM])

    def test_merge_drops_and_refuses_priced_stamped_phantom(self):
        import goat_merge
        kept, dropped = goat_merge.drop_phantom_fixtures(
            [phantom_row(),
             {"eventId": "sr:match:73062486"}])
        self.assertEqual([r["eventId"] for r in kept],
                         ["sr:match:73062486"])
        self.assertEqual([r["eventId"] for r in dropped],
                         [PHANTOM])
        verdict = phantom_row(
            verdict="SELECTION", market="1X2", outcome="Home",
            odds=2.75)
        event = phantom_row(
            odds={"markets": PRICED})
        result = goat_merge.normalise_verdict(verdict, event=event)
        # Slice J: a phantom already past acquisition becomes a
        # named no-bet exclusion at merge, never a selection
        # left standing behind a problem line.
        self.assertEqual(result["problems"], [], result)
        self.assertTrue(
            any("phantom 11111111" in c
                for c in result["corrections"]), result)
        self.assertEqual(verdict["verdict"], "NO_BET", verdict)
        self.assertEqual(verdict["no_bet_reason_code"],
                         "phantom_11111111", verdict)
        self.assertIsNone(verdict["market"], verdict)

    def test_validation_refuses_phantom_without_stamp_exception(self):
        import validate_board
        verdict = phantom_row(verdict="SELECTION")
        event = phantom_row(odds={"markets": PRICED})
        self.assertFalse(
            validate_board._placeholder_bindable(verdict, event))
        with open(os.path.join(FILES, "validate_board.py"),
                  encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotIn("and not _placeholder_bindable(", src)

    def test_story_selector_refuses_priced_stamped_phantom(self):
        import story_selector
        event = phantom_row(
            odds={"retrieved_at": RETRIEVED, "markets": PRICED})
        verdict = story_selector._select_fixture_impl(
            event, mode="shadow", config={}, env={})
        self.assertTrue(verdict["no_bet"], verdict)
        self.assertEqual(verdict["no_bet_reason_code"],
                         "phantom_11111111")
        self.assertIsNone(verdict["selection"])

    def test_story_merge_excludes_priced_phantom_both_passes(self):
        import story_selector
        main = {"verdicts": [
            {"eventId": "sr:match:73062486", "verdict": "NO_BET"},
            phantom_row(verdict="SELECTION", market="1X2",
                        odds=2.75)],
            "summary": {}, "pass": "main"}
        early = {"verdicts": [
            phantom_row(eventId="sr:match:111111114210411",
                        verdict="SELECTION", market="1X2",
                        odds=2.75)],
            "summary": {}, "pass": "early"}
        with tempfile.TemporaryDirectory() as tmp:
            main_path = os.path.join(tmp, "story_verdicts.json")
            early_path = os.path.join(tmp, "early.json")
            with open(main_path, "w", encoding="utf-8") as fh:
                json.dump(main, fh)
            with open(early_path, "w", encoding="utf-8") as fh:
                json.dump(early, fh)
            report = story_selector.merge_early_story_verdicts(
                main_path, early_path, out_dir=tmp,
                run_date="2027-01-02")
            with open(main_path, encoding="utf-8") as fh:
                merged = json.load(fh)
        ids = [v["eventId"] for v in merged["verdicts"]]
        self.assertEqual(ids, ["sr:match:73062486"])
        self.assertIn(PHANTOM, report["excluded_ids"])
        self.assertIn("sr:match:111111114210411",
                      report["excluded_ids"])

    def test_arbiter_stamp_and_apply_refuse_phantom(self):
        import arbiter_producer as ap
        row = phantom_row(
            verdict="SELECTION", market="1X2", outcome="Home",
            odds=2.75, odds_retrieved_at=RETRIEVED,
            event={"eventId": PHANTOM,
                   "odds": {"markets": PRICED}})
        ap.stamp_board_provenance([row], now=NOW)
        self.assertFalse(row["placeholder_markets_bind"])
        result = {"fixtures": [{
            "event_id": PHANTOM,
            "final_pick": {"chosen_engine": "goat",
                           "market": "1X2", "specifier": "",
                           "outcome": "Home", "odds": 2.75,
                           "probability": 0.4},
            "record": {}, "goat_card": {"leg": {}},
            "oracle_card": {"leg": {}}}]}
        applied = ap.apply_to_verdicts(result, [row], now=NOW)
        self.assertFalse(applied[0]["arbiter_final"])
        self.assertNotIn("arbiter", applied[0])


class SnapshotProofTest(unittest.TestCase):
    def _acquire_stamp(self):
        with open(os.path.join(FILES, "acquire.py"),
                  encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        fn = next(n for n in tree.body
                  if isinstance(n, ast.FunctionDef)
                  and n.name == "_snapshot_stamp")
        namespace = {
            "datetime": datetime, "timezone": timezone,
            "ODDS_SNAPSHOT_WINDOW_SECONDS": 3600.0,
            "ODDS_SNAPSHOT_CAPTURED_AT": CAPTURED,
            "ODDS_SNAPSHOT_ID": "snap-1"}
        exec(compile(ast.Module(body=[fn], type_ignores=[]),
                     "acquire.py", "exec"), namespace)
        return namespace["_snapshot_stamp"]

    def test_acquire_rejects_future_and_after_window(self):
        stamp = self._acquire_stamp()
        # Inside the window, before now: stamped, both sides of
        # the mint time, because fresh fetches follow the mint
        # and cached fetches precede it.
        self.assertEqual(
            stamp(RETRIEVED, now=NOW)["snapshot_id"], "snap-1")
        self.assertEqual(
            stamp("2027-01-02T10:30:00Z", now=NOW)["snapshot_id"],
            "snap-1")
        for fetched, now in (
                # Future fetch, inside the window span.
                ("2027-01-02T11:30:00Z",
                 datetime(2027, 1, 2, 11, 25,
                          tzinfo=timezone.utc)),
                # After the window end, not future.
                ("2027-01-02T12:00:01Z",
                 datetime(2027, 1, 2, 13, 0,
                          tzinfo=timezone.utc)),
                # Before the window start.
                ("2027-01-02T09:59:59Z", NOW),
                ("not-a-time", NOW)):
            with self.subTest(fetched=fetched):
                out = stamp(fetched, now=now)
                self.assertNotIn("snapshot_id", out)
                self.assertIn("odds_snapshot_missing_reason", out)

    def _honesty_verdict(self, event, **extra):
        import data_honesty
        verdict = {"eventId": "sr:match:73062486",
                   "verdict": "SELECTION", "market": "1X2",
                   "outcome": "Home", "specifier": "",
                   "odds": 2.75, "odds_snapshot_id": "snap-1"}
        verdict.update(extra)
        data_honesty.reconcile(verdict, event=event, now=NOW)
        return verdict

    def test_data_honesty_requires_captured_proof(self):
        good = self._honesty_verdict(snapshot_event())
        self.assertEqual(good["odds_snapshot_id"], "snap-1")
        self.assertEqual(good["odds_check"]["snapshot_id"],
                         "snap-1")
        bad_events = [
            snapshot_event(snapshot_captured_at=None),
            snapshot_event(
                snapshot_captured_at="2027-01-02T08:00:00Z"),
            snapshot_event(
                retrieved_at="2027-01-02T12:30:00Z",
                snapshot_captured_at="2027-01-02T12:20:00Z"),
            snapshot_event(snapshot_id=["snap-1"]),
            snapshot_event(snapshot_id="  "),
            snapshot_event(retrieved_at="not-a-time"),
        ]
        for event in bad_events:
            with self.subTest(event=event["odds"]):
                verdict = self._honesty_verdict(event)
                self.assertNotIn("odds_snapshot_id", verdict)
                self.assertNotIn(
                    "snapshot_id", verdict["odds_check"])

    def test_merge_propagation_requires_proof_and_clears(self):
        import goat_merge

        def run(event, **extra):
            verdict = {"eventId": "sr:match:73062486",
                       "verdict": "SELECTION",
                       "odds_retrieved_at": RETRIEVED,
                       "odds_snapshot_id": "snap-1"}
            verdict.update(extra)
            goat_merge.propagate_story_data(
                [verdict], {},
                {"sr:match:73062486": event})
            return verdict

        self.assertEqual(
            run(snapshot_event())["odds_snapshot_id"], "snap-1")
        for event in (
                snapshot_event(snapshot_captured_at=None),
                snapshot_event(
                    snapshot_captured_at="2027-01-02T08:00:00Z"),
                snapshot_event(snapshot_id=["snap-1"]),
                snapshot_event(
                    retrieved_at="2999-01-02T11:20:15Z",
                    snapshot_captured_at="2999-01-02T11:00:00Z")):
            with self.subTest(event=event["odds"]):
                verdict = run(
                    event,
                    odds_retrieved_at=(
                        event["odds"]["retrieved_at"]))
                self.assertNotIn("odds_snapshot_id", verdict)
        # Same stamp, different price time: no proof for this
        # price, so the claimed stamp clears.
        verdict = run(
            snapshot_event(),
            odds_retrieved_at="2027-01-01T21:00:58Z")
        self.assertNotIn("odds_snapshot_id", verdict)


if __name__ == "__main__":
    unittest.main()
